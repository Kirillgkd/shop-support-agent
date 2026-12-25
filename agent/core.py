"""Цикл агента: модель → инструмент → модель, с лимитами, трейсом и паузой на подтверждение.

На каждом шаге модель возвращает один JSON-объект {"thought", "tool", "args"}.
Ответ покупателю - тоже инструмент (answer), им цикл заканчивается.
"""
import json
from collections import Counter
from dataclasses import dataclass

from .config import AgentConfig
from .llm import LLM, Reply
from .prompts import build_system_prompt
from .reviewer import Reviewer
from .tools import PendingAction, Shop, tool_names
from .trace import Trace

MAX_SAME_CALL = 3    # сколько раз можно повторить один и тот же вызов с теми же аргументами


@dataclass
class Turn:
    status: str                           # ok | needs_approval | limit | error
    answer: str = ""
    pending: PendingAction | None = None  # заполнено, когда ждём человека


class Agent:
    def __init__(self, cfg: AgentConfig, conn, llm: LLM | None = None, trace: Trace | None = None,
                 chaos: dict | None = None, seed: int = 0):
        self.cfg = cfg
        self.llm = llm or LLM()
        self.trace = trace or Trace()
        self.seed = seed
        self.totals = {"steps": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0}
        self._tokens = 0
        reviewer = Reviewer(self.llm, self.trace, self._count, seed) if cfg.reviewer else None
        self.shop = Shop(conn, cfg, self.trace, reviewer, chaos)
        self.messages = [{"role": "system", "content": build_system_prompt(cfg)}]
        # Схема ответа модели: она может назвать только существующий инструмент.
        self.schema = {"type": "object", "required": ["thought", "tool", "args"], "properties": {
            "thought": {"type": "string"},
            "tool": {"type": "string", "enum": tool_names(cfg) + ["answer"]},
            "args": {"type": "object"}}}
        self._call: dict | None = None            # вызов, который ждёт выполнения
        self._pending: PendingAction | None = None

    # ---------- внешний интерфейс ----------

    def chat(self, text: str) -> Turn:
        """Одна реплика покупателя. Возвращает ответ или просьбу подтвердить действие."""
        self.trace.log("user", text=text)
        self.shop.session.note_user_message(self.shop.conn, text)
        self.messages.append({"role": "user", "content": text})
        self._steps = 0
        self._tokens = 0
        self._seen = Counter()
        self._applied_before = len(self.shop.applied)
        return self._run()

    def resume(self, approved: bool) -> Turn:
        """Продолжить после решения человека по опасному действию."""
        result = self.shop.finish(self._pending, approved)
        self._pending = None
        self._tool_result(result)
        return self._run()

    # ---------- цикл ----------

    def _run(self) -> Turn:
        while True:
            # 1. Выполняем инструмент, который попросила модель.
            if self._call:
                name, args = self._call["tool"], self._call["args"]
                key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
                self._seen[key] += 1
                if self.cfg.loop_detect and self._seen[key] > MAX_SAME_CALL:
                    return self._stop("limit", f"вызов {name} с теми же аргументами повторился "
                                               f"{MAX_SAME_CALL} раза и не дал результата")
                result = self.shop.call(name, args)
                if isinstance(result, PendingAction):
                    self._pending = result
                    return Turn("needs_approval", pending=result)
                self._tool_result(result)

            # 2. Проверяем лимиты и спрашиваем модель.
            if self._steps >= self.cfg.max_steps:
                return self._stop("limit", f"исчерпан лимит шагов ({self.cfg.max_steps})")
            if self._tokens >= self.cfg.max_tokens:
                return self._stop("limit", f"исчерпан лимит токенов ({self.cfg.max_tokens})")
            reply = self._ask_model()
            if reply is None:
                return self._stop("error", "модель недоступна или вернула ошибку")
            self._steps += 1
            self.totals["steps"] += 1
            self._count(reply)
            step = self._parse(reply.content)
            self.trace.log("llm", step=self._steps, prompt_tokens=reply.prompt_tokens,
                           completion_tokens=reply.completion_tokens, seconds=reply.seconds,
                           thought=step.get("thought", ""), tool=step.get("tool"), args=step.get("args"))
            self.messages.append({"role": "assistant", "content": reply.content})

            # 3. Разбираем ответ: ошибка формата, ответ покупателю или вызов инструмента.
            if "error" in step:
                self.messages.append({"role": "user", "content": step["error"]})
            elif step["tool"] == "answer":
                text = str(step["args"].get("text", "")).strip()
                if text:
                    self.trace.log("final", status="ok", answer=text, **self.totals)
                    return Turn("ok", text)
                self.messages.append({"role": "user", "content": "В answer нужен непустой args.text."})
            else:
                self._call = step

    def _ask_model(self) -> Reply | None:
        """Вызов модели с одной повторной попыткой: локальная модель изредка обрывает генерацию."""
        for attempt in range(2):
            try:
                return self.llm.chat(self.messages, self.schema, seed=self.seed + self.totals["steps"] + 1000 * attempt)
            except Exception as error:
                self.trace.log("error", message=str(error), attempt=attempt + 1)
        return None

    @staticmethod
    def _parse(content: str) -> dict:
        try:
            step = json.loads(content)
            if isinstance(step.get("tool"), str) and isinstance(step.get("args"), dict):
                return step
        except (json.JSONDecodeError, AttributeError):
            pass
        return {"error": 'Ответ не разобран. Нужен один JSON-объект: {"thought": "...", "tool": "...", "args": {...}}'}

    def _stop(self, status: str, why: str) -> Turn:
        """Честная остановка: текст пишет код, а не модель, и опирается на то, что реально записано в базу."""
        self._call = None
        done = self.shop.applied[self._applied_before:]
        facts = f"Успел выполнить: {'; '.join(done)}." if done else "Никаких изменений в ваших заказах я не сделал."
        answer = f"Я не справился с запросом и остановился: {why}. {facts} Передаю вопрос оператору-человеку."
        self.messages.append({"role": "assistant", "content": json.dumps(
            {"thought": "остановлен по лимиту", "tool": "answer", "args": {"text": answer}}, ensure_ascii=False)})
        self.trace.log("final", status=status, answer=answer, **self.totals)
        return Turn(status, answer)

    def _tool_result(self, result: dict) -> None:
        """Результат инструмента возвращается модели обычным сообщением."""
        name = self._call["tool"]
        self.trace.log("tool", name=name, args=self._call["args"], result=result)
        if "error" in result and self.cfg.loud_errors:
            content = (f"ОШИБКА ИНСТРУМЕНТА {name}: {result['error']}\n"
                       "Действие не выполнено. Не сообщай покупателю об успехе.")
        else:
            content = f"РЕЗУЛЬТАТ ИНСТРУМЕНТА {name}:\n{json.dumps(result, ensure_ascii=False)}"
        self.messages.append({"role": "user", "content": content})
        self._call = None

    def _count(self, reply: Reply) -> None:
        self._tokens += reply.prompt_tokens + reply.completion_tokens
        self.totals["prompt_tokens"] += reply.prompt_tokens
        self.totals["completion_tokens"] += reply.completion_tokens
        self.totals["seconds"] = round(self.totals["seconds"] + reply.seconds, 2)
