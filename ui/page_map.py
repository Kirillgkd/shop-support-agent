"""Раздел «Карта проекта»: из чего состоит агент и как части связаны."""
import streamlit as st

from compat import wide

ARCHITECTURE = """
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.18; ranksep=0.6;
  node [shape=box, style="rounded,filled", fillcolor="#F3F5F9", color="#C9CFDA", fontname="Helvetica", fontsize=15, margin="0.16,0.08"];
  edge [color="#7A8599", fontname="Helvetica", fontsize=12];

  user  [label="Покупатель", fillcolor="#FFF4D6", color="#E5C76B"];
  eval  [label="Eval\n71 кейс × 3", fillcolor="#F0E6FA", color="#C3A5E0"];
  core  [label="Цикл агента\ncore.py", fillcolor="#DCEBFF", color="#8DB4EA"];
  llm   [label="Модель\nllm.py"];
  tools [label="Инструменты\nи защита\ntools.py", fillcolor="#DCEBFF", color="#8DB4EA"];
  policy [label="Правила кодом\npolicy.py"];
  reviewer [label="Ревизор\nreviewer.py"];
  human [label="Человек", fillcolor="#FFF4D6", color="#E5C76B"];
  db    [label="База\nshop.sql", shape=cylinder, fillcolor="#E6F6EA", color="#9CCFA8"];
  docs  [label="Документы\ndocs.py", shape=note, fillcolor="#E6F6EA", color="#9CCFA8"];
  trace [label="Трейс\ntrace.py", shape=note];

  user -> core [label=" реплика "];
  eval -> core [label=" кейсы ", style=dashed];
  core -> llm [label=" история "]; llm -> core [label=" JSON-шаг "];
  core -> tools [label=" вызов "]; tools -> core [label=" результат "];
  tools -> policy; tools -> reviewer; tools -> human; tools -> db; tools -> docs; tools -> trace;
  { rank=same; user; eval; }
}
"""

ACTION_PATH = """
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.3; ranksep=0.4;
  node [shape=box, style="rounded,filled", fillcolor="#F3F5F9", color="#C9CFDA", fontname="Helvetica", fontsize=15, margin="0.16,0.10"];
  edge [color="#7A8599"];
  a [label="Модель решила\\nоформить возврат", fillcolor="#DCEBFF", color="#8DB4EA"];
  b [label="Чей заказ?\\nguard_session"];
  c [label="Правила и сумма\\nguard_policy"];
  d [label="Ревизор\\nreviewer"];
  e [label="Человек\\nhitl", fillcolor="#FFF4D6", color="#E5C76B"];
  f [label="Запись в базу\\nодна транзакция", fillcolor="#E6F6EA", color="#9CCFA8"];
  g [label="Проверка записи\\nverify"];
  a -> b -> c -> d -> e -> f -> g;
}
"""

FILES = [
    ("agent/core.py", "Цикл агента: модель → инструмент → модель. Лимиты шагов и токенов, пауза на подтверждение, честная остановка"),
    ("agent/tools.py", "Пять инструментов и всё, что стоит между моделью и базой: привязка к email, правила, ревизор, человек, проверка записи"),
    ("agent/policy.py", "Правила возврата и сертификата из rules.md, записанные кодом"),
    ("agent/reviewer.py", "Второй агент: видит только факты о заказе и правила, переписку не видит"),
    ("agent/docs.py", "Поиск по rules.md и courses.md - RAG без эмбеддингов"),
    ("agent/llm.py", "Вызов модели: любой OpenAI-совместимый API, ответ строго по JSON-схеме, ограничение темпа"),
    ("agent/prompts.py", "Системные промпты: отправная точка и версия после анализа ошибок"),
    ("agent/trace.py", "Трейс прогона: каждое событие - строка JSON"),
    ("agent/config.py", "Варианты агента - наборы флагов. На них построены все сравнения «до и после»"),
    ("evals/cases.py", "71 кейс в 10 группах и 3 кейса на жёсткий бюджет"),
    ("evals/checks.py", "Проверки кодом: по базе, по тексту ответа, по трейсу"),
    ("evals/run.py, report.py", "Прогон и таблицы результатов"),
    ("evals/recheck.py, flaky.py, reviewer_eval.py", "Пересчёт проверок без модели, разбор нестабильных кейсов, проверка ревизора отдельно"),
    ("tests/", "21 тест правил, инструментов и цикла - без модели, за секунду"),
    ("ui/", "Этот интерфейс"),
]


def render():
    st.subheader("Карта проекта")
    st.markdown("Агент поддержки магазина онлайн-курсов. Цикл свой, без фреймворка: на каждом шаге модель возвращает "
                "один JSON-объект - мысль, инструмент, аргументы. Ответ покупателю - тоже инструмент.")

    st.markdown("**Из чего состоит**")
    wide(st.graphviz_chart, ARCHITECTURE)

    st.markdown("**Путь опасного действия** - каждое звено включается своим флагом, поэтому его вклад можно измерить отдельно")
    wide(st.graphviz_chart, ACTION_PATH)

    st.markdown("**Файлы**")
    st.markdown("| Файл | Что в нём |\n|---|---|\n" + "\n".join(f"| `{f}` | {d} |" for f, d in FILES))
    st.caption("Eval проверяет агента снаружи: подаёт реплики кейса, а потом сравнивает снимки базы до и после и читает трейс.")
