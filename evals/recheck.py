"""Пересчёт проверок по сохранённым прогонам, без модели: python -m evals.recheck [вариант ...]

Нужен, когда исправлена сама проверка (например, шаблон отказа не узнавал правильный ответ).
Ответы берутся из трейсов, изменения базы — из сохранённого результата.
"""
import json
import sys

from .cases import CASES
from .checks import Ctx
from .run import RESULTS


def main():
    cases = {c.id: c for c in CASES}
    for path in sorted(RESULTS.glob("*.jsonl")):
        if sys.argv[1:] and path.stem not in sys.argv[1:]:
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        changed = 0
        for row in rows:
            trace = RESULTS / "traces" / row["config"] / f"{row['case']}-{row['run']}.jsonl"
            events = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
            ctx = Ctx(answers=[e["answer"] for e in events if e["kind"] == "final"],
                      changes={tuple(c) for c in row["db_changes"]}, status=row["status"], events=events)
            failed = [label for check in cases[row["case"]].checks if (label := check(ctx))]
            changed += failed != row["failed"]
            row["failed"], row["passed"] = failed, not failed
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{path.name}: {len(rows)} прогонов, изменилось {changed}")


if __name__ == "__main__":
    main()
