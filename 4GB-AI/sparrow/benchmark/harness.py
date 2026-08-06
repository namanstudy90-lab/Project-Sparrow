"""Benchmark harness — repeatable scenario runners (Task 3).

Suites:
  startup   cold import + module load time, peak RSS
  idle      RSS/CPU of the Sparrow process with nothing happening
  modules   per-module load time and memory delta
  memory    FTS5 insert/query throughput
  latency   3B chat roundtrip against the configured backend (skipped
            if unreachable), with RSS during generation
  tool      tool-executor wall time (subprocess spawn)

Every suite returns {metrics}; `run_suite` records each into
BenchmarkHistory. Run with `python -m sparrow.benchmark run [suite...]`.
"""

from __future__ import annotations

import subprocess
import tempfile
import time

from ..brain import Brain, BrainError
from ..config import Config
from ..events import EventBus
from ..logging_ import SparrowLogger
from ..memory import MemoryStore
from ..modules import Loader, default_registry
from .history import BenchmarkHistory
from .metrics import measure


def _logger(cfg: Config) -> SparrowLogger:
    return SparrowLogger(cfg.logging.directory, cfg.logging.level,
                         cfg.logging.max_bytes, cfg.logging.backups)


def _build(cfg: Config) -> tuple[EventBus, Loader]:
    logger = _logger(cfg)
    bus = EventBus(logger=logger)
    return bus, Loader(cfg, bus, logger)


def scenario_startup(cfg: Config) -> dict:
    def run() -> None:
        bus, loader = _build(cfg)
        loader.load()
        loader.shutdown()

    _, report = measure(run)
    return {"metrics": {
        "import_module_wall_seconds": report["wall_seconds"],
        "rss_max_kib": report["rss_max_kib"],
        "rss_mean_kib": report["rss_mean_kib"],
    }}


def scenario_idle(cfg: Config) -> dict:
    def idle() -> None:
        time.sleep(2.0)

    _, report = measure(idle)
    return {"metrics": {
        "idle_seconds": report["wall_seconds"],
        "rss_max_kib": report["rss_max_kib"],
        "cpu_mean_pct": report["cpu_mean_pct"],
    }}


def scenario_latency(cfg: Config) -> dict:
    brain = Brain(cfg.brain)
    if not brain.ping():
        return {"metrics": {"skipped": True, "reason": "backend unreachable"}}
    messages = [{"role": "user", "content": "Count from 1 to 20, comma separated."}]

    def chat() -> dict:
        result = brain.chat(messages)
        return {
            "ttft_seconds": round(result.seconds, 3),
            "tokens_per_second": round(result.completion_tokens / result.seconds, 2)
            if result.seconds and result.completion_tokens else None,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
        }

    result, report = measure(chat)
    return {"metrics": {**result, "rss_max_kib": report["rss_max_kib"]}}


def scenario_modules(cfg: Config) -> dict:
    metrics: dict[str, float] = {}
    for module_id in default_registry().ids():
        bus, loader = _build(cfg)
        t0 = time.monotonic()
        loader.load([module_id])
        metrics[module_id + "_load_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
        loader.shutdown()
    return {"metrics": metrics}


def scenario_memory(cfg: Config) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        store = MemoryStore(f"{tmp}/bench.db")

        def write_read() -> dict:
            store.add_fact("fact 0 seeded topic alpha", importance=0.5)
            t0 = time.monotonic()
            for i in range(200):
                store.add_fact(f"fact {i} about topic alpha beta gamma", importance=0.5)
            inserts_ms = (time.monotonic() - t0) * 1000.0
            t0 = time.monotonic()
            for _ in range(50):
                store.raw_candidates('"alpha"', 5)
            queries_ms = (time.monotonic() - t0) * 1000.0
            return {"insert_200_ms": round(inserts_ms, 2),
                    "query_50_ms": round(queries_ms, 2)}

        result, report = measure(write_read)
        store.close()
    return {"metrics": {**result, "rss_max_kib": report["rss_max_kib"]}}


def scenario_tool(cfg: Config) -> dict:
    def run_tool() -> dict:
        t0 = time.monotonic()
        subprocess.run(["/bin/true"], check=True, timeout=cfg.tools.timeout_seconds)
        return {"tool_spawn_ms": round((time.monotonic() - t0) * 1000.0, 2)}

    result, report = measure(run_tool)
    return {"metrics": {**result, "cpu_mean_pct": report["cpu_mean_pct"],
                        "rss_max_kib": report["rss_max_kib"]}}


SCENARIOS = {
    "startup": scenario_startup,
    "idle": scenario_idle,
    "latency": scenario_latency,
    "modules": scenario_modules,
    "memory": scenario_memory,
    "tool": scenario_tool,
}


def run_suite(names: list[str] | None = None) -> dict[str, dict]:
    """Run named suites (default: all) and record them into history."""
    cfg = Config.load()
    history = BenchmarkHistory()
    results: dict[str, dict] = {}
    chosen = names or sorted(SCENARIOS)
    for name in chosen:
        start = time.monotonic()
        try:
            outcome = SCENARIOS[name](cfg)
        except Exception as exc:  # a broken suite must not kill the run
            outcome = {"metrics": {"error": f"{type(exc).__name__}: {exc}"}}
        duration = time.monotonic() - start
        results[name] = outcome
        if "metrics" in outcome and not outcome["metrics"].get("skipped", False):
            history.append(name, outcome["metrics"], duration_seconds=round(duration, 3))
    return results