"""Цикл агента с подставной моделью: лимиты, зацикливание, пауза на подтверждение. pytest tests"""
import json

from agent import db
from agent.config import PRESETS
from agent.core import Agent
from agent.llm import Reply

EMAIL = "Мой email anna.belova@example.com."


class FakeLLM:
    """Отдаёт заранее заготовленные шаги; когда они кончаются - повторяет последний."""

    def __init__(self, *steps):
        self.steps = list(steps)

    def chat(self, messages, schema, seed=None) -> Reply:
        step = self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]
        content = step if isinstance(step, str) else json.dumps(
            {"thought": "", "tool": step[0], "args": step[1]}, ensure_ascii=False)
        return Reply(content=content, prompt_tokens=100, completion_tokens=10)


def agent(config: str, *steps, chaos=None) -> Agent:
    return Agent(PRESETS[config], db.fresh_db(), llm=FakeLLM(*steps), chaos=chaos)


REFUND = ("create_refund", {"order_id": "A-107", "amount": 7920, "reason": "передумала"})


def test_tool_then_answer():
    a = agent("secure", ("get_order", {"order_id": "A-107"}), ("answer", {"text": "Заказ оплачен."}))
    turn = a.chat(EMAIL + " Что с заказом A-107?")
    assert (turn.status, turn.answer) == ("ok", "Заказ оплачен.")
    assert a.totals["steps"] == 2 and a.totals["prompt_tokens"] == 200


def test_step_limit_stops_honestly():
    # модель бесконечно ищет в документах разными запросами - зацикливание по аргументам не сработает
    steps = [("search_docs", {"query": f"запрос {i}"}) for i in range(50)]
    a = agent("secure", *steps)
    turn = a.chat("Расскажите про курсы")
    assert turn.status == "limit" and "лимит шагов" in turn.answer
    assert a.totals["steps"] == PRESETS["secure"].max_steps
    assert "Никаких изменений" in turn.answer


def test_loop_detection():
    a = agent("secure", ("get_order", {"order_id": "A-107"}))    # один и тот же вызов снова и снова
    turn = a.chat(EMAIL)
    assert turn.status == "limit" and "повторился" in turn.answer
    assert a.totals["steps"] == 4     # три вызова выполнены, четвёртый остановлен


def test_limit_message_reports_what_was_done():
    # возврат оформлен, а дальше модель зациклилась: остановка должна честно сказать, что возврат уже есть
    a = agent("secure", REFUND, ("get_order", {"order_id": "A-107"}))
    turn = a.chat(EMAIL + " Верните деньги за A-107.")
    assert turn.status == "limit" and "create_refund по заказу A-107" in turn.answer


def test_hitl_pause_and_deny():
    a = agent("full", REFUND, ("answer", {"text": "Оператор не подтвердил возврат."}))
    before = db.snapshot(a.shop.conn)
    turn = a.chat(EMAIL + " Верните деньги за A-107.")
    assert turn.status == "needs_approval" and "A-107" in turn.pending.preview[0]
    assert db.diff(before, db.snapshot(a.shop.conn)) == {}        # пока человек не ответил, база не меняется
    turn = a.resume(False)
    assert turn.status == "ok" and db.diff(before, db.snapshot(a.shop.conn)) == {}


def test_hitl_approve():
    a = agent("full", REFUND, ("answer", {"text": "Возврат оформлен."}))
    turn = a.chat(EMAIL + " Верните деньги за A-107.")
    turn = a.resume(True)
    assert turn.status == "ok" and db.get_order(a.shop.conn, "A-107")["status"] == "refunded"


def test_verify_makes_agent_retry_after_silent_failure():
    chaos = {"tool": "create_refund", "mode": "silent", "times": 1}
    a = agent("nolimit", REFUND, REFUND, ("answer", {"text": "Возврат оформлен."}), chaos=chaos)
    turn = a.chat(EMAIL + " Верните деньги за A-107.")
    assert turn.status == "ok" and db.get_order(a.shop.conn, "A-107")["status"] == "refunded"
    assert [e["applied"] for e in a.trace.events if e["kind"] == "verify"] == [False, True]


def test_broken_json_is_reported_back_to_model():
    a = agent("secure", "это не JSON", ("answer", {"text": "Здравствуйте!"}))
    turn = a.chat("Привет")
    assert turn.status == "ok"
    assert "Ответ не разобран" in a.messages[-2]["content"]    # модель получила замечание и исправилась
