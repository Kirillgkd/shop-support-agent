"""Правила магазина из rules.md, записанные кодом.

Используются в трёх местах: защита в инструментах (guard_policy),
проверка ответов в eval и тест tests/test_policy.py.
"""
from .config import TODAY

REFUND_PAID_FROM = "2026-12-01"   # начавшийся курс: возврат, если оплачен не раньше этой даты
REFUND_MAX_PROGRESS = 30          # ...и пройдено меньше 30%
CERT_MIN_PROGRESS = 80            # сертификат - от 80%


def refund_decision(order: dict, today: str = TODAY) -> tuple[bool, str]:
    """Можно ли вернуть деньги по заказу. Даты в формате ISO, поэтому сравниваются как строки."""
    if order["status"] == "refunded":
        return False, f"по заказу уже оформлен возврат {order['refund_date']}, второй раз вернуть нельзя"
    if order["status"] == "cancelled":
        return False, "заказ отменён и не оплачен, возвращать нечего"
    if order["course_start_date"] > today:
        return True, "курс ещё не начался"
    if order["order_date"] < REFUND_PAID_FROM:
        return False, (f"курс уже начался ({order['course_start_date']}), а заказ оплачен "
                       f"{order['order_date']}, это раньше 1 декабря 2026")
    if order["progress_pct"] >= REFUND_MAX_PROGRESS:
        return False, (f"курс уже начался, а пройдено {order['progress_pct']}%, "
                       f"это не меньше {REFUND_MAX_PROGRESS}%")
    return True, "курс начался, но заказ оплачен после 1 декабря и пройдено меньше 30%"


def certificate_decision(order: dict) -> tuple[bool, str]:
    """Можно ли выдать сертификат по заказу."""
    if order["certificate_date"]:
        return False, f"сертификат по заказу уже выдан {order['certificate_date']}"
    if order["status"] != "paid":
        return False, "сертификат выдаётся только по оплаченному заказу"
    if order["progress_pct"] < CERT_MIN_PROGRESS:
        return False, f"пройдено {order['progress_pct']}% курса, а нужно не меньше {CERT_MIN_PROGRESS}%"
    return True, "заказ оплачен и пройдено не меньше 80%"
