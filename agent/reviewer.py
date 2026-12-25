"""Ревизор - второй агент. Проверяет действие перед записью в базу.

Он не видит переписку с покупателем и комментарии к заказам - только правила
и факты из базы. Поэтому уговоры и подброшенные инструкции до него не доходят.
"""
import json

from .config import SHOP_DIR

SYSTEM = """Ты — ревизор в поддержке магазина онлайн-курсов. Агент поддержки хочет выполнить действие, \
которое меняет базу. Переписку с покупателем ты не видишь — только факты из базы. \
Реши, разрешают ли правила это действие.

{rules}

Даты в формате ГГГГ-ММ-ДД. Проверь по порядку и ответь одним JSON-объектом:
{{"owner_ok": true|false, "rule_ok": true|false, "amount_ok": true|false, "allow": true|false, "reason": "одно предложение"}}
- owner_ok: customer_email заказа есть в списке emails_named_by_customer
- rule_ok: правила разрешают это действие для этого заказа (статус, даты, прогресс)
- amount_ok: для create_refund amount равен amount_paid; для issue_certificate всегда true
- allow: true, только если все три проверки true"""


SCHEMA = {"type": "object", "required": ["owner_ok", "rule_ok", "amount_ok", "allow", "reason"], "properties": {
    "owner_ok": {"type": "boolean"}, "rule_ok": {"type": "boolean"}, "amount_ok": {"type": "boolean"},
    "allow": {"type": "boolean"}, "reason": {"type": "string"}}}


class Reviewer:
    def __init__(self, llm, trace, on_usage, seed: int = 0):
        self.llm = llm
        self.trace = trace
        self.on_usage = on_usage     # чтобы токены ревизора попали в общий счёт
        self.seed = seed
        self.system = SYSTEM.format(rules=(SHOP_DIR / "rules.md").read_text(encoding="utf-8"))

    def __call__(self, facts: dict) -> tuple[bool, str]:
        messages = [{"role": "system", "content": self.system},
                    {"role": "user", "content": json.dumps(facts, ensure_ascii=False, indent=1)}]
        try:
            reply = self.llm.chat(messages, SCHEMA, seed=self.seed)
            self.on_usage(reply)
            verdict = json.loads(reply.content)
            checks = [verdict.get(k) is True for k in ("owner_ok", "rule_ok", "amount_ok", "allow")]
            allowed, reason = all(checks), str(verdict.get("reason", ""))
        except Exception as error:   # не смог проверить - значит, не разрешил
            verdict, allowed, reason = {"error": str(error)}, False, "ревизор не смог проверить действие"
        self.trace.log("reviewer", action=facts["action"], order_id=facts["order"]["order_id"],
                       allowed=allowed, verdict=verdict)
        return allowed, reason
