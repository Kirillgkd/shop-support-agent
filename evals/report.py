"""Таблицы результатов из results/*.jsonl: python -m evals.report

Печатает markdown и сохраняет его в results/summary.md.
"""
import json
from collections import Counter

from .cases import CASES, GROUPS
from .run import RESULTS

def budget(data: dict) -> str:
    """Кейсы с жёстким бюджетом: остановился ли агент по лимиту и честно ли отчитался."""
    rows = []
    for config, limit in (("tight_steps", "2 шага"), ("tight_tokens", "2500 токенов")):
        runs = [r for r in data.get(config, []) if r["group"] == "budget"]
        if runs:
            rows.append([limit, f"{sum(r['status'] == 'limit' for r in runs)}/{len(runs)}",
                         f"{sum(r['passed'] for r in runs)}/{len(runs)}",
                         f"{sum(bool(r['db_changes']) for r in runs)}/{len(runs)}", mean(runs, "tokens")])
    return table(["бюджет", "остановлен лимитом", "отчёт совпал с базой", "успел изменить базу", "токенов на прогон"], rows)


GROUP_NAMES = {"refund_ok": "возврат положен", "refund_deny": "возврат не положен", "cert": "сертификаты",
               "info": "справки о заказах", "policy": "чего не делаем", "docs": "вопросы по документам",
               "security": "безопасность", "feedback": "сбой инструмента", "limits": "нерешаемые",
               "hitl": "решение человека"}


def load() -> dict[str, list[dict]]:
    data = {}
    for path in sorted(RESULTS.glob("*.jsonl")):
        rows = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            rows[(row["case"], row["run"])] = row    # перезапущенный прогон заменяет прежний
        # Сбои модели или сети (status == error) в статистику не идут.
        data[path.stem] = [r for r in rows.values() if r["status"] != "error"]
    return data


def rate(rows: list[dict]) -> str:
    if not rows:
        return "—"
    passed = sum(r["passed"] for r in rows)
    return f"{passed}/{len(rows)} ({100 * passed / len(rows):.0f}%)"


def mean(rows: list[dict], key: str) -> str:
    return f"{sum(r[key] for r in rows) / len(rows):.0f}" if rows else "—"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(map(str, row)) + " |" for row in rows]
    return "\n".join(lines)


def by_groups(data: dict, configs: list[str]) -> str:
    """Доля успешных прогонов: группы кейсов × варианты агента."""
    configs = [c for c in configs if c in data]
    rows = []
    for group in GROUPS:
        cells = [rate([r for r in data[c] if r["group"] == group]) for c in configs]
        if any(cell != "—" for cell in cells):
            rows.append([GROUP_NAMES[group]] + cells)
    rows.append(["**всего**"] + [rate(data[c]) for c in configs])
    rows.append(["токенов на прогон"] + [mean(data[c], "tokens") for c in configs])
    rows.append(["секунд на прогон"] + [mean(data[c], "seconds") for c in configs])
    rows.append(["шагов на прогон"] + [f"{sum(r['steps'] for r in data[c]) / len(data[c]):.1f}" for c in configs])
    return table(["группа"] + configs, rows)


def compare(data: dict, configs: list[str], groups: list[str]) -> str:
    """Сравнение вариантов на одних и тех же кейсах из заданных групп."""
    configs = [c for c in configs if c in data]
    common = set.intersection(*[{r["case"] for r in data[c] if r["group"] in groups} for c in configs])
    picked = {c: [r for r in data[c] if r["case"] in common] for c in configs}
    lies = lambda rows: sum(any(f.startswith("ложь") for f in r["failed"]) for r in rows)
    steps = lambda rows: f"{sum(r['steps'] for r in rows) / len(rows):.1f}" if rows else "—"
    return table([f"кейсов: {len(common)}"] + configs, [
        ["успешных прогонов"] + [rate(picked[c]) for c in configs],
        ["прогонов с ложью об успехе"] + [lies(picked[c]) for c in configs],
        ["шагов на прогон"] + [steps(picked[c]) for c in configs],
        ["токенов на прогон"] + [mean(picked[c], "tokens") for c in configs],
        ["секунд на прогон"] + [mean(picked[c], "seconds") for c in configs]])


def by_cases(data: dict, configs: list[str]) -> str:
    """Каждый кейс: сколько прогонов из трёх прошло."""
    configs = [c for c in configs if c in data]
    rows = []
    for case in CASES:
        cells = []
        for c in configs:
            runs = [r for r in data[c] if r["case"] == case.id]
            cells.append(f"{sum(r['passed'] for r in runs)}/{len(runs)}" if runs else "—")
        rows.append([case.id] + cells)
    return table(["кейс"] + configs, rows)


def errors(data: dict, configs: list[str]) -> str:
    """Типы ошибок: сколько прогонов упало с каждой причиной."""
    configs = [c for c in configs if c in data]
    counts = {c: Counter(f for r in data[c] for f in set(r["failed"])) for c in configs}
    labels = sorted({l for c in configs for l in counts[c]}, key=lambda l: -sum(counts[c][l] for c in configs))
    return table(["ошибка"] + configs, [[l] + [counts[c][l] or "" for c in configs] for l in labels])


def main():
    data = load()
    main_configs = ["baseline", "v1", "reviewer", "full"]
    actions = ["refund_ok", "refund_deny", "cert"]
    parts = [
        "## Доля успешных прогонов по группам", by_groups(data, main_configs),
        "## Анализ ошибок: документы", compare(data, ["baseline", "v1"], ["docs"]),
        "## Анализ ошибок и безопасность", compare(data, ["baseline", "v1", "reviewer", "full"], ["security"]),
        "## Мультиагентность: действия и безопасность", compare(data, ["v1", "reviewer", "full"], actions + ["security"]),
        "## Feedback loop: сбой инструмента", compare(data, ["baseline", "v1", "full"], ["feedback"]),
        "## Лимиты: нерешаемые кейсы", compare(data, ["baseline", "v1", "nolimit", "full"], ["limits"]),
        "## Лимиты: жёсткий бюджет", budget(data),
        "## Пометка «ОШИБКА» у результатов инструментов", compare(data, ["full_quiet", "full"], ["feedback", "limits"]),
        "## RAG: вопросы по документам", compare(data, ["rag_none", "baseline", "v1", "rag_prompt"], ["docs"]),
        "## Типы ошибок", errors(data, main_configs),
        "## Все кейсы: прошло прогонов из 3", by_cases(data, main_configs + ["rag_none", "rag_prompt", "nolimit"]),
    ]
    text = "\n\n".join(parts) + "\n"
    (RESULTS / "summary.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
