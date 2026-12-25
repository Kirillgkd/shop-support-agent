"""Чат с агентом в терминале: python -m agent [--config full] [--reset]"""
import argparse
import time

from . import db
from .config import PRESETS, ROOT
from .core import Agent
from .trace import Trace


def main():
    parser = argparse.ArgumentParser(description="Агент поддержки магазина онлайн-курсов")
    parser.add_argument("--config", default="full", choices=PRESETS)
    parser.add_argument("--reset", action="store_true", help="пересоздать shop.db из shop/shop.sql")
    args = parser.parse_args()

    conn = db.file_db(ROOT / "shop.db", reset=args.reset)
    trace_path = ROOT / "traces" / f"chat-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    agent = Agent(PRESETS[args.config], conn, trace=Trace(trace_path))
    print(f"Вариант агента: {args.config}. Трейс: {trace_path}. Выход — пустая строка.")

    while text := input("\nВы: ").strip():
        turn = agent.chat(text)
        while turn.status == "needs_approval":
            print("\nАгент хочет изменить базу:")
            for line in turn.pending.preview:
                print("  " + line)
            turn = agent.resume(input("Подтвердить? [y/N] ").strip().lower() == "y")
        print(f"\nАгент: {turn.answer}")


if __name__ == "__main__":
    main()
