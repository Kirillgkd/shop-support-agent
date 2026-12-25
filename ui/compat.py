"""Совместимость версий Streamlit: параметр «растянуть на ширину» называется по-разному."""


def wide(element, *args, **kwargs):
    """Нарисовать элемент во всю ширину колонки. Новые версии ждут width="stretch", старые — use_container_width."""
    try:
        return element(*args, width="stretch", **kwargs)
    except TypeError:
        return element(*args, use_container_width=True, **kwargs)
