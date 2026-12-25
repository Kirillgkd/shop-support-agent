"""Трейс прогона: каждое событие — одна строка JSON.

Виды событий: user, llm, tool, guard, reviewer, hitl, verify, chaos, error, final.
Посмотреть трейс: python -m agent.trace traces/файл.jsonl
"""
import json
import sys
import time
from pathlib import Path


class Trace:
    def __init__(self, path: Path | None = None):
        self.path = path
        self.events: list[dict] = []
        self._start = time.time()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def log(self, kind: str, **data) -> None:
        event = {"t": round(time.time() - self._start, 2), "kind": kind, **data}
        self.events.append(event)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def format_event(e: dict) -> str:
    """Одно событие — одна читаемая строка."""
    kind = e["kind"]
    if kind == "user":
        body = e["text"]
    elif kind == "llm":
        body = f"шаг {e['step']}, токены {e['prompt_tokens']}+{e['completion_tokens']}, {e['seconds']} с · " \
               f"{e['thought']} → {e['tool']}({json.dumps(e['args'], ensure_ascii=False)})"
    elif kind == "tool":
        body = f"{e['name']} → {json.dumps(e['result'], ensure_ascii=False)[:300]}"
    elif kind == "final":
        body = f"{e['status']}: {e['answer']}"
    else:
        body = json.dumps({k: v for k, v in e.items() if k not in ("t", "kind")}, ensure_ascii=False)[:300]
    return f"{e['t']:>7.2f}  {kind:<9} {body}"


if __name__ == "__main__":
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        print(format_event(json.loads(line)))
