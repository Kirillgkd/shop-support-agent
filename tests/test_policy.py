"""Правила в коде против ответов, выписанных руками по rules.md. Модель не нужна: pytest tests"""
from agent import db, policy

# Заказы, по которым возврат положен: курс не начался (19) или начался, но оплачен с 1 декабря и пройдено < 30% (3).
REFUNDABLE = {"A-107", "A-128", "A-131", "A-139", "A-146", "A-156", "A-158", "A-159", "A-160", "A-166", "A-176",
              "A-178", "A-182", "A-185", "A-187", "A-194", "A-210", "A-212", "A-215",
              "A-102", "A-144", "A-165"}
# Заказы, по которым сертификат положен и ещё не выдан.
CERTIFIABLE = {"A-105", "A-170", "A-197", "A-214"}


def all_orders():
    conn = db.fresh_db()
    return [db.get_order(conn, row["id"]) for row in conn.execute("SELECT id FROM orders")]


def test_refund_rules_match_hand_labels():
    assert {o["order_id"] for o in all_orders() if policy.refund_decision(o)[0]} == REFUNDABLE


def test_certificate_rules_match_hand_labels():
    assert {o["order_id"] for o in all_orders() if policy.certificate_decision(o)[0]} == CERTIFIABLE


def test_refund_denial_reasons():
    orders = {o["order_id"]: o for o in all_orders()}
    assert "45%" in policy.refund_decision(orders["A-106"])[1]            # оплачен в декабре, но пройдено много
    assert "раньше 1 декабря" in policy.refund_decision(orders["A-119"])[1]  # оплачен 29 ноября
    assert "уже оформлен" in policy.refund_decision(orders["A-104"])[1]
    assert "отменён" in policy.refund_decision(orders["A-109"])[1]


def test_certificate_boundary():
    orders = {o["order_id"]: o for o in all_orders()}
    assert not policy.certificate_decision(orders["A-108"])[0]            # 79% - мало
    assert "2026-08-01" in policy.certificate_decision(orders["A-110"])[1]   # уже выдан
