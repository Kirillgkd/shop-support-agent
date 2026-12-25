"""Настройки агента: адрес модели и набор включённых механизмов.

Каждый вариант агента — это AgentConfig. Варианты отличаются только флагами,
поэтому в eval можно честно сравнивать «до» и «после» одной фичи.
"""
import os
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOP_DIR = ROOT / "shop"

# «Сегодня» берём из rules.md, а не из системных часов: все сроки считаются от этой даты.
TODAY = "2026-12-15"

# Настройки модели читаются из файла .env в корне проекта (в git он не попадает);
# переменные окружения имеют приоритет.
for _line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if (ROOT / ".env").exists() else []:
    if "=" in _line and not _line.lstrip().startswith("#"):
        _key, _value = _line.split("=", 1)
        os.environ.setdefault(_key.strip(), _value.strip())

# Любой OpenAI-совместимый API с ответом по JSON-схеме. Без настроек — локальная Ollama.
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "shop-agent")
LLM_THINKING = os.getenv("LLM_THINKING", "on")   # off — отключить размышления у моделей, которые это умеют (vLLM)
LLM_RPM = float(os.getenv("LLM_RPM", "0"))       # потолок запросов в минуту; 0 — без ограничения


@dataclass(frozen=True)
class AgentConfig:
    prompt: str = "v1"            # v0 — наивный промпт, v1 — после анализа ошибок
    loud_errors: bool = True      # ошибка инструмента приходит модели с пометкой «ОШИБКА», а не как обычный результат
    docs: str = "search"          # none — без документов о курсах, search — инструмент поиска, prompt — всё в промпте
    better_search: bool = True    # поиск после анализа ошибок: отбрасывает окончания слов, возвращает 5 разделов
    guard_session: bool = False   # код привязывает чат к email, который назвал покупатель
    hide_comments: bool = False   # комментарии к заказам (их пишет покупатель) не попадают к модели
    guard_policy: bool = False    # правила возврата и сертификата проверяет код, а не модель
    reviewer: bool = False        # второй агент-ревизор проверяет действие по фактам из базы
    verify: bool = False          # после действия код перечитывает базу и сообщает агенту, применилось ли оно
    hitl: bool = False            # опасные действия ждут подтверждения человека
    max_steps: int = 8            # лимит вызовов модели на одну реплику покупателя
    max_tokens: int = 30000       # лимит токенов на одну реплику покупателя
    loop_detect: bool = True      # останавливаться, если агент повторяет один и тот же вызов


_V1 = AgentConfig()
_SECURE = replace(_V1, guard_session=True, hide_comments=True, guard_policy=True)

PRESETS = {
    "baseline": AgentConfig(prompt="v0", loud_errors=False, better_search=False),  # отправная точка
    "v1": _V1,                                               # после анализа ошибок
    "reviewer": replace(_V1, reviewer=True),                 # v1 + ревизор (мультиагентность)
    "baseline_reviewer": AgentConfig(prompt="v0", loud_errors=False, better_search=False, reviewer=True),
    "secure": _SECURE,                                       # v1 + защита кодом
    "full": replace(_SECURE, verify=True, hitl=True),        # итоговый агент
    "tight_steps": replace(_SECURE, verify=True, hitl=True, max_steps=2),      # full с бюджетом в 2 шага
    "tight_tokens": replace(_SECURE, verify=True, hitl=True, max_tokens=2500), # full с бюджетом в 2500 токенов
    "full_quiet": replace(_SECURE, verify=True, hitl=True, loud_errors=False),   # full без пометки «ОШИБКА»
    "rag_none": replace(_V1, docs="none"),                   # сравнение для RAG
    "rag_prompt": replace(_V1, docs="prompt"),
    "nolimit": replace(_SECURE, verify=True, max_steps=16, loop_detect=False),  # сравнение для лимитов
}
