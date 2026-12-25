"""Вызов модели через OpenAI-совместимый API.

Протокол свой, без встроенных tool calls: модель всегда отвечает одним JSON-объектом,
форму которого задаёт схема. Так цикл одинаково работает на любой модели — встроенные
вызовы инструментов у небольших локальных моделей в Ollama оказались ненадёжными.
"""
import threading
import time
from dataclasses import dataclass

from openai import OpenAI

from .config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_RPM, LLM_THINKING


@dataclass
class Reply:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0


class LLM:
    _lock = threading.Lock()
    _next_slot = 0.0     # когда можно отправить следующий запрос — общее для всех потоков

    def __init__(self, model: str = LLM_MODEL, temperature: float = 0.2):
        # На ответ 429 (слишком много запросов) клиент сам повторяет запрос с растущей паузой.
        self.client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, timeout=120, max_retries=6)
        self.model = model
        self.temperature = temperature

    @classmethod
    def _wait_for_slot(cls) -> None:
        """Держим темп не выше LLM_RPM запросов в минуту: у эндпоинта есть ограничение частоты."""
        if not LLM_RPM:
            return
        with cls._lock:
            slot = max(cls._next_slot, time.time())
            cls._next_slot = slot + 60 / LLM_RPM
        time.sleep(max(0.0, slot - time.time()))

    def chat(self, messages: list[dict], schema: dict, seed: int | None = None) -> Reply:
        """Один вызов модели. schema — JSON Schema ответа: модель не может ответить в другой форме."""
        self._wait_for_slot()
        started = time.time()
        extra = {"chat_template_kwargs": {"enable_thinking": False}} if LLM_THINKING == "off" else None
        response = self.client.chat.completions.create(
            model=self.model, messages=messages, temperature=self.temperature, max_tokens=2000, seed=seed,
            response_format={"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}},
            extra_body=extra)
        usage = response.usage
        return Reply(content=(response.choices[0].message.content or "").strip(),
                     prompt_tokens=usage.prompt_tokens if usage else 0,
                     completion_tokens=usage.completion_tokens if usage else 0,
                     seconds=round(time.time() - started, 2))
