"""Benchmark CLI — python -m sparrow.benchmark.

Commands:
  run [suite...]     run suites (startup idle latency modules memory tool)
  list               list known suites
  history [suite]    show recorded runs
  compare suite      diff the two most recent runs of a suite
"""

from __future__ import annotations

import argparse
import json
import sys

from .harness import SCENARIOS, run_suite
from .history import BenchmarkHistory


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sparrow-benchmark",
                                     description="Sparrow benchmark harness")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="run benchmark suites")
    run_p.add_argument("suites", nargs="*", help="suites; default: all")
    sub.add_parser("compare", help="compare latest two runs (takes suite)").add_argument(
        "suite", help="suite name")
    hist_p = sub.add_parser("history", help="show recorded runs")
    hist_p.add_argument("suite", nargs="?", help="filter by suite")
    sub.add_parser("list", help="list known suites")

    args = parser.parse_args(argv)
    if args.command == "list":
        for name in sorted(SCENARIOS):
            print(name)
        return 0
    if args.command == "run":
        unknown = [s for s in args.suites if s not in SCENARIOS]
        if unknown:
            print(f"unknown suites: {unknown}", file=sys.stderr)
            return 2
        results = run_suite(args.suites or None)
        print(json.dumps(results, indent=2))
        return 0
    history = BenchmarkHistory()
    if args.command == "history":
        for record in history.runs(args.suite):
            print(json.dumps(record, default=str))
        return 0
    if args.command == "compare":
        diff = history.compare(args.suite)
        print(json.dumps(diff if diff else {"note": "need >= 2 runs"},
                         default=str, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(_main())