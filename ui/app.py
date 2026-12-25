"""Интерфейс проекта: streamlit run ui/app.py

Разделы: чат с агентом, карта проекта, интересный код, что получилось и что не получилось.
"""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "ui")]

import page_chat  # noqa: E402
import page_code  # noqa: E402
import page_map  # noqa: E402
import page_results  # noqa: E402

st.set_page_config(page_title="Поддержка магазина курсов", layout="wide")

PAGES = {
    "Чат": page_chat.render,
    "Карта проекта": page_map.render,
    "Интересный код": page_code.render,
    "Что получилось": page_results.render_worked,
    "Что не получилось": page_results.render_failed,
}

with st.sidebar:
    page = st.radio("Раздел", list(PAGES))
    st.divider()
    if page == "Чат":
        page_chat.sidebar()
    else:    # на остальных разделах настройки свёрнуты, но остаются на странице — разговор не теряется
        with st.expander("Настройки чата"):
            page_chat.sidebar()

PAGES[page]()
