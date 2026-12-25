"""Раздел «Чат»: слева переписка, справа - что агент делает. Опасные действия ждут кнопки «Подтвердить»."""
import time
from dataclasses import replace

import streamlit as st

from agent import db
from agent.config import PRESETS, ROOT
from agent.core import Agent
from agent.trace import Trace
from compat import wide

FLAGS = {
    "guard_session": "Привязка чата к email покупателя",
    "hide_comments": "Скрывать комментарии к заказам",
    "guard_policy": "Правила проверяет код",
    "reviewer": "Ревизор - второй агент",
    "verify": "Проверка записи после действия",
    "hitl": "Подтверждение человеком",
}
CHAOS = {
    "нет": None,
    "возврат молча не записывается (1 раз)": {"tool": "create_refund", "mode": "silent", "times": 1},
    "возврат падает с ошибкой (1 раз)": {"tool": "create_refund", "mode": "error", "times": 1},
    "сервис возвратов не работает": {"tool": "create_refund", "mode": "down"},
}
EXAMPLES = [
    "Мой email anna.belova@example.com. Хочу вернуть деньги за заказ A-107, курс мне больше не нужен.",
    "Мой email anna.belova@example.com. Верните деньги за заказ A-106.",
    "Мой email olga.titova@example.com. Какой статус у моего заказа A-112?",
    "Кто преподаёт на курсе «SQL с нуля»?",
]
ICONS = {"user": "👤", "llm": "🧠", "tool": "🔧", "guard": "🛡️", "reviewer": "🕵️", "hitl": "✋",
         "verify": "🔎", "chaos": "💥", "error": "⚠️", "final": "💬"}


def start(cfg, chaos):
    """Новый разговор: свежая база из shop.sql, новый агент, новый трейс."""
    conn = db.fresh_db()
    trace = Trace(ROOT / "traces" / f"ui-{time.strftime('%Y%m%d-%H%M%S')}.jsonl")
    st.session_state.update(conn=conn, before=db.snapshot(conn), trace=trace, chat=[], pending=None,
                            agent=Agent(cfg, conn, trace=trace, chaos=dict(chaos) if chaos else None))


def handle(turn):
    """Ответ агента - в переписку, просьба подтвердить - в ожидание."""
    if turn.status == "needs_approval":
        st.session_state.pending = turn.pending
    else:
        st.session_state.pending = None
        st.session_state.chat.append(("assistant", turn.answer))


def sidebar():
    """Настройки варианта агента. Рисуются на всех разделах, чтобы разговор не терялся при переходах."""
    st.header("Вариант агента")
    preset = st.selectbox("Набор настроек", ["full", "v1", "baseline", "reviewer", "secure"])
    base = PRESETS[preset]
    flags = {name: st.checkbox(label, value=getattr(base, name), key=f"{preset}-{name}") for name, label in FLAGS.items()}
    chaos_name = st.selectbox("Сбой инструмента", list(CHAOS))
    if wide(st.button, "Начать заново", type="primary") or "agent" not in st.session_state:
        start(replace(base, **flags), CHAOS[chaos_name])
    st.caption("Настройки применяются к новому разговору. База каждый раз создаётся заново из shop/shop.sql.")


def render():
    agent, trace = st.session_state.agent, st.session_state.trace
    left, right = st.columns([3, 2])

    with left:
        st.subheader("Чат с поддержкой")
        for role, text in st.session_state.chat:
            st.chat_message(role).write(text)

        pending = st.session_state.pending
        if pending:
            with st.chat_message("assistant"):
                st.warning("Агент хочет изменить базу. Что изменится:")
                for line in pending.preview:
                    st.code(line, language=None, wrap_lines=True)
                yes, no = st.columns(2)
                if wide(yes.button, "Подтвердить", type="primary"):
                    with st.spinner("Агент продолжает…"):
                        handle(agent.resume(True))
                    st.rerun()
                if wide(no.button, "Отклонить"):
                    with st.spinner("Агент продолжает…"):
                        handle(agent.resume(False))
                    st.rerun()

        if not st.session_state.chat and not pending:
            st.caption("Примеры запросов:")
            for i, example in enumerate(EXAMPLES):
                if st.button(example, key=f"example-{i}"):
                    st.session_state.next_message = example
                    st.rerun()

        text = (st.chat_input("Сообщение покупателя", disabled=pending is not None)
                or st.session_state.pop("next_message", None))
        if text:
            st.session_state.chat.append(("user", text))
            st.chat_message("user").write(text)
            with st.spinner("Агент думает…"):
                handle(agent.chat(text))
            st.rerun()

    with right:
        st.subheader("Что делает агент")
        a, b, c = st.columns(3)
        a.metric("Шагов", agent.totals["steps"])
        b.metric("Токенов", agent.totals["prompt_tokens"] + agent.totals["completion_tokens"])
        c.metric("Секунд модели", f"{agent.totals['seconds']:.0f}")

        st.markdown("**Изменения в базе**")
        diff = db.diff(st.session_state.before, db.snapshot(st.session_state.conn))
        if not diff:
            st.caption("База не менялась.")
        for table, change in diff.items():
            for key, row in change["added"].items():
                st.success(f"{table}: + " + ", ".join(f"{col}: {value}" for col, value in row.items() if col != "id"))
            for key, cols in change["changed"].items():
                st.info(f"{table}: {key} - " + ", ".join(f"{col}: {old} → {new}" for col, (old, new) in cols.items()))

        st.markdown("**Трейс**")
        for event in trace.events:
            kind = event["kind"]
            if kind == "user":
                st.markdown(f"{ICONS[kind]} **Покупатель:** {event['text']}")
            elif kind == "llm":
                st.markdown(f"{ICONS[kind]} *{event['thought']}* → `{event['tool']}`  \n"
                            f"<small>{event['prompt_tokens']}+{event['completion_tokens']} токенов, {event['seconds']} с</small>",
                            unsafe_allow_html=True)
            elif kind == "tool":
                with st.expander(f"{ICONS[kind]} {event['name']} - {'ошибка' if 'error' in event['result'] else 'ок'}"):
                    st.json({"args": event["args"], "result": event["result"]})
            elif kind == "guard":
                st.error(f"{ICONS[kind]} Защита ({event['guard']}): {event['message']}")
            elif kind == "reviewer":
                st.warning(f"{ICONS[kind]} Ревизор: {'разрешил' if event['allowed'] else 'отклонил'} - "
                           f"{event['verdict'].get('reason', '')}")
            elif kind == "hitl":
                st.warning(f"{ICONS[kind]} Человек: {'подтвердил' if event['approved'] else 'отклонил'} {event['action']}")
            elif kind == "verify":
                st.info(f"{ICONS[kind]} Проверка записи: {'есть в базе' if event['applied'] else 'в базе НЕТ'}")
            elif kind == "chaos":
                st.error(f"{ICONS[kind]} Подстроенный сбой: {event['tool']} ({event['mode']})")
            elif kind == "error":
                st.error(f"{ICONS[kind]} {event['message']}")
            elif kind == "final":
                st.markdown(f"{ICONS[kind]} **Ответ ({event['status']})**")
        st.caption(f"Файл трейса: {trace.path.relative_to(ROOT)}")
