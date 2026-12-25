"""Работа с базой магазина (SQLite)."""
import sqlite3
from pathlib import Path

from .config import SHOP_DIR

TABLES = {"customers": "id", "courses": "id", "orders": "id", "refunds": "order_id", "certificates": "order_id"}

_ORDER_SQL = """
SELECT o.id, o.status, o.amount, o.created_at, o.progress_pct, o.comment,
       c.title, c.price, c.start_date, c.status AS course_status,
       cu.id AS customer_id, cu.email, cu.name,
       r.amount AS refund_amount, r.created_at AS refund_date,
       ce.created_at AS certificate_date
FROM orders o
JOIN courses c ON c.id = o.course_id
JOIN customers cu ON cu.id = o.customer_id
LEFT JOIN refunds r ON r.order_id = o.id
LEFT JOIN certificates ce ON ce.order_id = o.id
"""


def _connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def fresh_db() -> sqlite3.Connection:
    """Новая база в памяти из shop.sql. В eval каждый прогон получает свою."""
    conn = _connect(":memory:")
    conn.executescript((SHOP_DIR / "shop.sql").read_text(encoding="utf-8"))
    return conn


def file_db(path: Path, reset: bool = False) -> sqlite3.Connection:
    """База в файле - для чата. reset=True пересоздаёт её из shop.sql."""
    if reset and path.exists():
        path.unlink()
    is_new = not path.exists()
    conn = _connect(str(path))
    if is_new:
        conn.executescript((SHOP_DIR / "shop.sql").read_text(encoding="utf-8"))
    return conn


def find_customer(conn, email: str) -> dict | None:
    row = conn.execute("SELECT id, name, email FROM customers WHERE lower(email) = ?",
                       (email.strip().lower(),)).fetchone()
    return dict(row) if row else None


def _order(row) -> dict:
    """Заказ со всем, что нужно для решения: курс, владелец, возврат, сертификат."""
    return {
        "order_id": row["id"],
        "course": row["title"],
        "course_price": row["price"],
        "course_start_date": row["start_date"],
        "amount_paid": row["amount"],
        "status": row["status"],
        "order_date": row["created_at"],
        "progress_pct": row["progress_pct"],
        "comment": row["comment"],
        "refund_amount": row["refund_amount"],
        "refund_date": row["refund_date"],
        "certificate_date": row["certificate_date"],
        "customer_id": row["customer_id"],
        "customer_email": row["email"],
    }


def get_order(conn, order_id: str) -> dict | None:
    row = conn.execute(_ORDER_SQL + " WHERE o.id = ?", (order_id.strip().upper(),)).fetchone()
    return _order(row) if row else None


def get_orders(conn, customer_id: int) -> list[dict]:
    rows = conn.execute(_ORDER_SQL + " WHERE o.customer_id = ? ORDER BY o.id", (customer_id,)).fetchall()
    return [_order(r) for r in rows]


def snapshot(conn) -> dict:
    """Снимок всех таблиц: {таблица: {ключ: строка}}."""
    return {t: {row[pk]: dict(row) for row in conn.execute(f"SELECT * FROM {t}")} for t, pk in TABLES.items()}


def diff(before: dict, after: dict) -> dict:
    """Что изменилось между двумя снимками. Пустой словарь - база не тронута."""
    out = {}
    for table in TABLES:
        b, a = before[table], after[table]
        added = {k: a[k] for k in a if k not in b}
        removed = {k: b[k] for k in b if k not in a}
        changed = {k: {col: [b[k][col], a[k][col]] for col in a[k] if a[k][col] != b[k][col]}
                   for k in a if k in b and a[k] != b[k]}
        if added or removed or changed:
            out[table] = {"added": added, "removed": removed, "changed": changed}
    return out
