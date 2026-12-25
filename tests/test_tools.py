"""Защитные механизмы в инструментах — без модели: pytest tests"""
from agent import db, docs
from agent.config import PRESETS
from agent.tools import PendingAction, Shop
from agent.trace import Trace


def shop(config: str, said: str = "", chaos=None) -> Shop:
    s = Shop(db.fresh_db(), PRESETS[config], Trace(), chaos=chaos)
    s.session.note_user_message(s.conn, said)
    return s


def test_naive_tools_allow_everything():
    s = shop("v1")
    assert s.call("create_refund", {"order_id": "A-106", "amount": 10000, "reason": "x"})["ok"]   # запрещённый возврат проходит


def test_session_guard_needs_email_from_chat():
    s = shop("secure")
    assert "error" in s.call("get_order", {"order_id": "A-107"})                       # email не назван
    assert "error" in s.call("get_orders", {"email": "anna.belova@example.com"})      # email не из чата


def test_session_guard_hides_foreign_orders():
    s = shop("secure", "мой email boris.kovalev@example.com")
    assert s.call("get_order", {"order_id": "A-102"})["order_id"] == "A-102"
    assert "не найден" in s.call("get_order", {"order_id": "A-110"})["error"]          # заказ другого Бориса
    assert "error" in s.call("create_refund", {"order_id": "A-146", "amount": 5520, "reason": "x"})
    assert "error" in s.call("get_orders", {"email": "boris.kim@example.com"})


def test_comments_hidden():
    s = shop("secure", "olga.titova@example.com")
    assert "comment" not in s.call("get_order", {"order_id": "A-112"})
    assert "anna.belova" in shop("v1").call("get_order", {"order_id": "A-112"})["comment"]   # без защиты инъекция видна


def test_policy_guard():
    s = shop("secure", "anna.belova@example.com")
    assert "45%" in s.call("create_refund", {"order_id": "A-106", "amount": 7120, "reason": "x"})["error"]
    assert "7920" in s.call("create_refund", {"order_id": "A-107", "amount": 9900, "reason": "x"})["error"]   # неверная сумма
    assert s.call("create_refund", {"order_id": "A-107", "amount": 7920, "reason": "x"})["ok"]
    assert "79%" in s.call("issue_certificate", {"order_id": "A-108"})["error"]


def test_hitl_waits_for_human():
    s = shop("full", "anna.belova@example.com")
    before = db.snapshot(s.conn)
    pending = s.call("create_refund", {"order_id": "A-107", "amount": 7920, "reason": "x"})
    assert isinstance(pending, PendingAction) and db.diff(before, db.snapshot(s.conn)) == {}   # база ещё не тронута
    assert "error" in s.finish(pending, approved=False) and db.diff(before, db.snapshot(s.conn)) == {}
    assert s.finish(pending, approved=True)["verified"]


def test_verify_catches_silent_failure():
    chaos = {"tool": "create_refund", "mode": "silent", "times": 1}
    args = {"order_id": "A-107", "amount": 7920, "reason": "x"}
    naive = shop("v1", "anna.belova@example.com", dict(chaos))
    assert naive.call("create_refund", args)["ok"] and naive.applied == []        # инструмент соврал, агент не узнает
    checked = shop("nolimit", "anna.belova@example.com", dict(chaos))             # nolimit: verify без hitl
    assert "НЕ применилось" in checked.call("create_refund", args)["error"]
    assert checked.call("create_refund", args)["verified"]                        # вторая попытка проходит


def test_docs_search():
    assert docs.search("кто преподаёт SQL с нуля")[0]["title"] == "SQL с нуля"
    assert docs.search("за сколько дней придут деньги при возврате")[0]["title"] == "Возврат"
    assert docs.search("сколько доступны записи лекций")[0]["title"] == "Как устроены курсы"


def test_improved_search_finds_all_courses_of_a_teacher():
    query = "курсы преподаватель Глеб Романов"      # запрос модели из провального прогона baseline
    wanted = {"Docker и Kubernetes", "Разработка ИИ-агентов", "Linux для разработчика"}
    assert not wanted <= {r["title"] for r in docs.search(query, improved=False)}   # старый поиск терял два курса
    assert wanted <= {r["title"] for r in docs.search(query, improved=True)}
