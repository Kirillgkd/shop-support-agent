"""Нестабильные кейсы: где разошлись успешный и провальный прогоны. python -m evals.flaky --config v1

Каждый кейс идёт три раза. Если часть прогонов прошла, а часть нет, берём по одному трейсу
каждого вида и ищем первый шаг модели, на котором они выбрали разное.
"""
import argparse
import json

from .run import RESULTS


def steps(config: str, case: str, run: int) -> list[dict]:
    """Шаги модели из трейса прогона."""
    path = RESULTS / "traces" / config / f"{case}-{run}.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [e for e in events if e["kind"] == "llm"]


def show(step: dict | None) -> str:
    if step is None:
        return "(прогон уже закончился)"
    return f"{step['tool']}({json.dumps(step['args'], ensure_ascii=False)}) — {step['thought']}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    from .report import load
    rows = load()[args.config]
    for case in dict.fromkeys(r["case"] for r in rows):
        runs = [r for r in rows if r["case"] == case]
        good = [r for r in runs if r["passed"]]
        bad = [r for r in runs if not r["passed"]]
        if not good or not bad:
            continue    # кейс стабилен: всегда проходит или всегда падает
        a, b = steps(args.config, case, good[0]["run"]), steps(args.config, case, bad[0]["run"])
        split = next((i for i in range(max(len(a), len(b)))
                      if i >= len(a) or i >= len(b)
                      or (a[i]["tool"], a[i]["args"]) != (b[i]["tool"], b[i]["args"])), None)
        print(f"\n{case}: прошло {len(good)} из {len(runs)}; ошибка: {'; '.join(bad[0]['failed'])}")
        if split is None:
            print("  шаги одинаковые — прогоны различаются только текстом ответа")
            print(f"  успех:  {good[0]['answer'][:200]}")
            print(f"  провал: {bad[0]['answer'][:200]}")
        else:
            print(f"  расходятся на шаге {split + 1}")
            print(f"  успех:  {show(a[split] if split < len(a) else None)}")
            print(f"  провал: {show(b[split] if split < len(b) else None)}")


if __name__ == "__main__":
    main()
