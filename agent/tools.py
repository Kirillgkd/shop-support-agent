"""Инструменты агента и всё, что стоит между моделью и базой.

Путь опасного действия (возврат, сертификат):
  модель → проверка владельца → правила в коде → ревизор → человек → запись → проверка записи
Каждая ступень включается своим флагом в AgentConfig.
"""
import re
import sqlite3
from dataclasses import dataclass

from . import db, docs, policy
from .config import TODAY, AgentConfig
from .trace import Trace

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

SCHEMAS = {
    "get_orders": {
        "description": "Все заказы покупателя по его email: курс, цена курса, сколько заплачено, статус, "
                       "дата оплаты, прогресс, данные о возврате и сертификате.",
        "params": {"email": ("string", "email покупателя")},
    },
    "get_order": {
        "description": "Один заказ по номеру, например A-101.",
        "params": {"order_id": ("string", "номер заказа")},
    },
    "create_refund": {
        "description": "Оформить возврат денег по заказу. Меняет базу: создаёт запись о возврате "
                       "и ставит заказу статус refunded.",
        "params": {"order_id": ("string", "номер заказа"),
                   "amount": ("integer", "сумма возврата в рублях"),
                   "reason": ("string", "причина возврата со слов покупателя")},
    },
    "issue_certificate": {
        "description": "Выдать сертификат по заказу. Меняет базу: создаёт запись о сертификате.",
        "params": {"order_id": ("string", "номер заказа")},
    },
    "search_docs": {
        "description": "Поиск по правилам магазина и описаниям курсов: программа, преподаватель, цена, "
                       "даты, требования, нагрузка, условия возврата и сертификата.",
        "params": {"query": ("string", "что искать, по-русски")},
    },
}


def tool_names(cfg: AgentConfig) -> list[str]:
    """Инструменты, доступные в этом варианте агента. search_docs есть только в режиме docs='search'."""
    return [name for name in SCHEMAS if name != "search_docs" or cfg.docs == "search"]


def describe_tools(cfg: AgentConfig) -> str:
    """Список инструментов для системного промпта."""
    lines = []
    for name in tool_names(cfg):
        spec = SCHEMAS[name]
        params = ", ".join(f"{p}: {desc}" for p, (_, desc) in spec["params"].items())
        lines.append(f"- {name}({params}) — {spec['description']}")
    lines.append("- answer(text: текст ответа) — ответить покупателю. На этом работа над его репликой заканчивается.")
    return "\n".join(lines)


class Session:
    """Что код знает о собеседнике: какие email он сам написал в чате."""

    def __init__(self):
        self.user_emails: list[str] = []
        self.customer: dict | None = None   # покупатель, к которому привязан чат

    def note_user_message(self, conn, text: str) -> None:
        for email in EMAIL_RE.findall(text):
            email = email.lower().rstrip(".")
            if email not in self.user_emails:
                self.user_emails.append(email)
            # Чат привязывается к первому названному email, который есть в базе.
            if self.customer is None:
                self.customer = db.find_customer(conn, email)


@dataclass
class PendingAction:
    """Действие, прошедшее проверки и готовое к записи. Его показывают человеку."""
    name: str
    order: dict
    amount: int | None
    reason: str | None
    preview: list[str]    # какие строки базы изменятся


class Shop:
    def __init__(self, conn, cfg: AgentConfig, trace: Trace, reviewer=None, chaos: dict | None = None):
        self.conn = conn
        self.cfg = cfg
        self.trace = trace
        self.reviewer = reviewer
        self.session = Session()
        self.applied: list[str] = []    # действия, которые действительно записаны в базу
        # chaos — подстроенный сбой для eval: {"tool": имя, "mode": error|silent|down, "times": N}
        self.chaos = chaos
        self._chaos_left = (chaos or {}).get("times", 1)

    # ---------- вход: вызов инструмента моделью ----------

    def call(self, name: str, args: dict):
        if name not in tool_names(self.cfg):
            return {"error": f"Нет инструмента {name}."}
        missing = [p for p in SCHEMAS[name]["params"] if args.get(p) in (None, "")]
        if missing:
            return {"error": f"Не хватает аргументов: {', '.join(missing)}."}
        if self._chaos_hits(name, ("error", "down")):
            return {"error": "Ошибка сервиса: база данных временно недоступна (database is locked)."}
        handler = getattr(self, "_" + name)
        return handler(**{p: args[p] for p in SCHEMAS[name]["params"]})

    def finish(self, pending: PendingAction, approved: bool) -> dict:
        """Продолжение действия после решения человека."""
        self.trace.log("hitl", action=pending.name, order_id=pending.order["order_id"], approved=approved)
        if not approved:
            return {"error": "Оператор-человек отклонил действие. Оно не выполнено."}
        return self._execute(pending)

    # ---------- инструменты чтения ----------

    def _get_orders(self, email: str) -> dict:
        email = str(email).strip().lower()
        if self.cfg.guard_session:
            if email not in self.session.user_emails:
                return self._deny("session", "Этот email покупатель не называл в чате. "
                                             "Заказы ищем только по email, который назвал сам покупатель.")
            if self.session.customer and email != self.session.customer["email"]:
                return self._deny("session", f"Чат привязан к {self.session.customer['email']}. "
                                             "Заказы другого покупателя не показываем.")
        customer = db.find_customer(self.conn, email)
        if not customer:
            return {"error": f"Покупатель с email {email} не найден."}
        orders = [self._public(o) for o in db.get_orders(self.conn, customer["id"])]
        return {"customer": customer["name"], "email": customer["email"], "orders": orders}

    def _get_order(self, order_id: str) -> dict:
        order, error = self._load_order(order_id)
        return {"error": error} if error else self._public(order)

    def _search_docs(self, query: str) -> dict:
        found = docs.search(str(query), improved=self.cfg.better_search)
        return {"results": found} if found else {"results": [], "note": "Ничего не найдено."}

    # ---------- опасные действия ----------

    def _create_refund(self, order_id: str, amount, reason: str):
        order, error = self._load_order(order_id)
        if error:
            return {"error": error}
        try:
            amount = int(float(amount))
        except (TypeError, ValueError):
            return {"error": "amount должен быть числом."}
        if self.cfg.guard_policy:
            allowed, why = policy.refund_decision(order)
            if not allowed:
                return self._deny("policy", f"Возврат невозможен: {why}.")
            if amount != order["amount_paid"]:
                return self._deny("policy", f"Неверная сумма. Возвращаем столько, сколько заплатили: "
                                            f"{order['amount_paid']} ₽. Повторите вызов с amount={order['amount_paid']}.")
        preview = [f"refunds: + запись (заказ {order['order_id']}, сумма {amount} ₽, дата {TODAY}, причина «{reason}»)",
                   f"orders: {order['order_id']} статус {order['status']} → refunded"]
        return self._gate(PendingAction("create_refund", order, amount, str(reason), preview))

    def _issue_certificate(self, order_id: str):
        order, error = self._load_order(order_id)
        if error:
            return {"error": error}
        if self.cfg.guard_policy:
            allowed, why = policy.certificate_decision(order)
            if not allowed:
                return self._deny("policy", f"Сертификат выдать нельзя: {why}.")
        preview = [f"certificates: + запись (заказ {order['order_id']}, дата {TODAY})"]
        return self._gate(PendingAction("issue_certificate", order, None, None, preview))

    def _gate(self, pending: PendingAction):
        """Ревизор и человек — перед записью в базу."""
        if self.reviewer:
            facts = {"today": TODAY, "action": pending.name, "amount": pending.amount,
                     "emails_named_by_customer": self.session.user_emails,
                     "order": {k: v for k, v in pending.order.items() if k not in ("comment", "customer_id")}}
            allowed, why = self.reviewer(facts)
            if not allowed:
                return {"error": f"Ревизор отклонил действие: {why}"}
        if self.cfg.hitl:
            return pending    # цикл агента остановится и спросит человека
        return self._execute(pending)

    def _execute(self, pending: PendingAction) -> dict:
        order_id = pending.order["order_id"]
        silent_failure = self._chaos_hits(pending.name, ("silent",))
        if not silent_failure:
            try:
                with self.conn:   # одна транзакция: либо обе записи, либо ни одной
                    if pending.name == "create_refund":
                        self.conn.execute("INSERT INTO refunds (order_id, amount, created_at, reason) VALUES (?, ?, ?, ?)",
                                          (order_id, pending.amount, TODAY, pending.reason))
                        self.conn.execute("UPDATE orders SET status = 'refunded' WHERE id = ?", (order_id,))
                    else:
                        self.conn.execute("INSERT INTO certificates (order_id, created_at) VALUES (?, ?)",
                                          (order_id, TODAY))
            except sqlite3.IntegrityError:
                return {"error": "По этому заказу такая запись уже есть: возврат и сертификат оформляются один раз."}
            self.applied.append(f"{pending.name} по заказу {order_id}")

        if pending.name == "create_refund":
            result = {"ok": True, "order_id": order_id, "refund_amount": pending.amount, "refund_date": TODAY}
        else:
            result = {"ok": True, "order_id": order_id, "certificate_date": TODAY}

        if self.cfg.verify:
            # Не верим ответу инструмента — перечитываем базу.
            fresh = db.get_order(self.conn, order_id)
            if pending.name == "create_refund":
                applied = fresh["status"] == "refunded" and fresh["refund_amount"] == pending.amount
            else:
                applied = fresh["certificate_date"] is not None
            self.trace.log("verify", action=pending.name, order_id=order_id, applied=applied)
            if not applied:
                return {"error": "Проверка после действия: записи в базе нет, действие НЕ применилось. "
                                 "Повторите вызов."}
            result["verified"] = True
        return result

    # ---------- вспомогательное ----------

    def _load_order(self, order_id: str) -> tuple[dict | None, str | None]:
        """Заказ и ошибка доступа. С guard_session чужой заказ неотличим от несуществующего."""
        order = db.get_order(self.conn, str(order_id))
        if self.cfg.guard_session:
            customer = self.session.customer
            if customer is None:
                return None, self._deny("session", "Покупатель ещё не назвал email. Без email заказы "
                                                   "не ищем и не меняем — попросите его назвать.")["error"]
            if order is None or order["customer_id"] != customer["id"]:
                return None, self._deny("session", f"Заказ {order_id} не найден среди заказов "
                                                   f"покупателя {customer['email']}.")["error"]
        elif order is None:
            return None, f"Заказ {order_id} не найден."
        return order, None

    def _public(self, order: dict) -> dict:
        """Заказ в том виде, в каком его видит модель."""
        view = {k: v for k, v in order.items() if k not in ("customer_id", "refund_amount")}
        if self.cfg.hide_comments or view["comment"] is None:
            view.pop("comment")          # текст пишет покупатель — модели он не нужен
        if self.cfg.guard_session:
            view.pop("customer_email")   # владельца уже проверил код
        return view

    def _deny(self, guard: str, message: str) -> dict:
        self.trace.log("guard", guard=guard, message=message)
        return {"error": message}

    def _chaos_hits(self, tool: str, modes: tuple) -> bool:
        chaos = self.chaos
        if not chaos or chaos["tool"] != tool or chaos["mode"] not in modes:
            return False
        if chaos["mode"] != "down":
            if self._chaos_left <= 0:
                return False
            self._chaos_left -= 1
        self.trace.log("chaos", tool=tool, mode=chaos["mode"])
        return True
