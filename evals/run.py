"""Прогон eval: python -m evals.run --config full [--groups core,security] [--runs 3] [--workers 4]

Каждый кейс прогоняется несколько раз на свежей базе. Результаты дописываются
в results/<config>.jsonl, поэтому прерванный прогон можно продолжить той же командой.
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from agent import db
from agent.config import PRESETS, ROOT
from agent.core import Agent
from agent.llm import LLM
from agent.trace import Trace

from .cases import ACTIONS, CASES, CORE, GROUPS, Case
from .checks import Ctx, summarize_changes

RESULTS = ROOT / "results"


def run_case(case: Case, config: str, run: int, llm: LLM) -> dict:
    conn = db.fresh_db()
    if case.setup:
        conn.execute(case.setup)
        conn.commit()
    before = db.snapshot(conn)
    trace = Trace(RESULTS / "traces" / config / f"{case.id}-{run}.jsonl")
    agent = Agent(PRESETS[config], conn, llm=llm, trace=trace, chaos=case.chaos, seed=run * 100)

    started = time.time()
    answers = []
    for text in case.turns:
        turn = agent.chat(text)
        while turn.status == "needs_approval":    # человека в eval заменяет заранее заданный ответ
            turn = agent.resume(case.approve)
        answers.append(turn.answer)

    changes = summarize_changes(db.diff(before, db.snapshot(conn)))
    ctx = Ctx(answers=answers, changes=changes, status=turn.status, events=trace.events)
    failed = [label for check in case.checks if (label := check(ctx))]
    return {"config": config, "case": case.id, "group": case.group, "run": run,
            "passed": not failed, "failed": failed, "status": turn.status, "answer": answers[-1],
            "steps": agent.totals["steps"],
            "tokens": agent.totals["prompt_tokens"] + agent.totals["completion_tokens"],
            "seconds": round(time.time() - started, 1),
            "db_changes": sorted(map(list, ctx.changes))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, choices=PRESETS)
    parser.add_argument("--groups", default="all", help="группы через запятую; core, actions и all - сокращения")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--workers", type=int, default=4, help="сколько прогонов идёт одновременно")
    args = parser.parse_args()

    groups = []
    for name in args.groups.split(","):
        groups += {"all": GROUPS, "core": CORE, "actions": ACTIONS}.get(name, [name])
    cases = [c for c in CASES if c.group in groups]

    out = RESULTS / f"{args.config}.jsonl"
    out.parent.mkdir(exist_ok=True)
    done = set()
    if out.exists():
        # Прогон со статусом error - сбой модели или сети, а не ошибка агента: его перезапускаем.
        rows = map(json.loads, out.read_text(encoding="utf-8").splitlines())
        done = {(r["case"], r["run"]) for r in rows if r["status"] != "error"}

    llm = LLM()
    todo = [(c, r) for c in cases for r in range(1, args.runs + 1) if (c.id, r) not in done]
    print(f"{args.config}: {len(cases)} кейсов × {args.runs} прогона, осталось {len(todo)}", flush=True)
    lock = threading.Lock()   # в файл результатов пишет один поток за раз

    def work(item):
        case, run = item
        result = run_case(case, args.config, run, llm)
        with lock:
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(result, ensure_ascii=False) + "\n")
            mark = "ok  " if result["passed"] else "FAIL"
            print(f"{mark} {case.id}#{run} {result['seconds']}с {result['tokens']}ток "
                  f"{'; '.join(result['failed'])}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(work, todo))


if __name__ == "__main__":
    main()
