"""`claimlens` command line. Every documented step of the README runs through here."""

from __future__ import annotations

import argparse
import logging
import sys


def _setup_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv: list[str] | None = None) -> int:
    from claimlens.config import get_settings

    parser = argparse.ArgumentParser(prog="claimlens", description="ClaimLens expense claim adjudication")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup", help="create schema, load policy/employees/50k history, build indexes")
    p.add_argument("--reset", action="store_true", help="drop all tables first")

    sub.add_parser("explain", help="EXPLAIN ANALYZE before/after for every index -> docs/query_plans.md")

    p = sub.add_parser("predict", help="run the pipeline over a split and write predictions")
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--system", choices=["claimlens", "regex", "llm_judge", "majority"], default="claimlens")
    p.add_argument("--limit", type=int, default=None)

    p = sub.add_parser("evaluate", help="score committed predictions against labels")
    p.add_argument("--split", choices=["dev", "test"], required=True)

    p = sub.add_parser("serve", help="run the API + reviewer UI")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    _setup_logging(get_settings().log_level)

    if args.cmd == "setup":
        from claimlens.setup_db import setup

        setup(reset=args.reset)
    elif args.cmd == "explain":
        from claimlens.explain import main as explain_main

        explain_main()
    elif args.cmd == "predict":
        from claimlens.evaluation.predict import predict

        predict(args.split, args.system, args.limit)
    elif args.cmd == "evaluate":
        from claimlens.evaluation.evaluate import evaluate

        evaluate(args.split)
    elif args.cmd == "serve":
        import uvicorn

        uvicorn.run("claimlens.api.main:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
