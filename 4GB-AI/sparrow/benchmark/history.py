"""Benchmark history — persistent comparison across runs (Task 3).

Each run appends one JSON line to `benchmarks/results/history.jsonl`
{suite, ts, duration, metrics, env}. `compare()` diffs the two latest
runs of a suite so improvements/regressions are visible over time.
"""

from __future__ import annotations

import json
import pathlib
import platform
import time
from typing import Any


class BenchmarkHistory:
    def __init__(self, path: str | pathlib.Path = "benchmarks/results/history.jsonl") -> None:
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def env() -> dict:
        return {
            "python": platform.python_version(),
            "kernel": platform.release(),
            "machine": platform.machine(),
            "cpu": platform.processor(),
            "hostname": platform.node(),
        }

    def append(self, suite: str, metrics: dict, duration_seconds: float | None = None) -> None:
        record = {
            "ts": time.time(),
            "iso": time.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3],
            "suite": suite,
            "duration_seconds": duration_seconds,
            "env": self.env(),
            "metrics": metrics,
        }
        with self.path.open("a") as fh:
            fh.write(json.dumps(record) + "\n")

    def runs(self, suite: str | None = None) -> list[dict]:
        rows: list[dict] = []
        if not self.path.exists():
            return rows
        with self.path.open() as fh:
            for line in fh:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if suite is None or record.get("suite") == suite:
                    rows.append(record)
        return rows

    def latest(self, suite: str) -> dict | None:
        runs = self.runs(suite)
        return runs[-1] if runs else None

    def compare(self, suite: str) -> dict | None:
        """Diff the two most recent runs of a suite. Returns
        {metric: {prev, cur, delta_pct}} or None when <2 runs."""
        runs = self.runs(suite)
        if len(runs) < 2:
            return None
        prev, cur = runs[-2], runs[-1]
        keys = set(prev["metrics"]) & set(cur["metrics"])
        diffs = {}
        for key in sorted(keys):
            p, c = prev["metrics"][key], cur["metrics"][key]
            try:
                delta = round((float(c) - float(p)) / float(p) * 100.0, 2) if float(p) else None
            except (TypeError, ValueError):
                delta = None
            diffs[key] = {"prev": p, "current": c, "delta_pct": delta}
        return {"suite": suite, "prev_ts": prev["iso"], "current_ts": cur["iso"],
                "metrics": diffs}