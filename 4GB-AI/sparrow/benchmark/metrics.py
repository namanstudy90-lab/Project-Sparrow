"""Benchmark metrics — RAM/CPU sampling via /proc (no dependencies).

Measures resident RSS and CPU ticks from /proc/<pid>/status and
/proc/<pid>/stat. A Sampler thread takes readings on an interval while
a workload runs and reports max/mean. All numbers are integer kibibytes
(RSS) and per-core percent.

Why /proc instead of psutil: zero dependencies, ~15 lines, and it is
the raw kernel source the big libraries read anyway (spec §6.11:
measure resident RSS, not UI-reported memory).
"""

from __future__ import annotations

import os
import pathlib
import threading
import time


def rss_kib(pid: int | None = None) -> int:
    """Resident set size of a process in KiB (0 if unreadable)."""
    target = pid if pid is not None else os.getpid()
    try:
        with open(f"/proc/{target}/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def cpu_ticks(pid: int | None = None) -> tuple[int, int]:
    """(utime, stime) in clock ticks from /proc/<pid>/stat."""
    target = pid if pid is not None else os.getpid()
    try:
        with open(f"/proc/{target}/stat") as fh:
            fields = fh.read().split()
            # field 14 (utime) and 15 (stime) after comm (which may
            # contain spaces — walk from the end).
            return int(fields[-7]), int(fields[-6])
    except (OSError, ValueError, IndexError):
        return 0, 0


def clock_hz() -> float:
    """User-space HZ for tick→seconds conversion (os.sysconf fallback)."""
    try:
        return float(os.sysconf("SC_CLK_TCK"))
    except (ValueError, OSError):
        return 100.0


class Sampler:
    """Sampling thread: collects (ts, rss_kib, cpu_pct) for a pid while
    active. Reports max RSS and mean CPU% over the window."""

    def __init__(self, pid: int | None = None, interval: float = 0.2) -> None:
        self.pid = pid if pid is not None else os.getpid()
        self.interval = max(0.05, interval)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._samples: list[tuple[float, int, float]] = []

    def start(self) -> None:
        self._stop.clear()
        self._samples.clear()
        self._thread = threading.Thread(target=self._loop, name="sparrow-sampler",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        prev_ticks = cpu_ticks(self.pid)
        prev_ts = time.monotonic()
        hz = clock_hz()
        while not self._stop.is_set():
            time.sleep(self.interval)
            now = time.monotonic()
            utime, stime = cpu_ticks(self.pid)
            dt = now - prev_ts
            if dt > 0:
                cpu = ((utime + stime - prev_ticks[0] - prev_ticks[1]) / hz / dt) * 100.0
            else:
                cpu = 0.0
            self._samples.append((now, rss_kib(self.pid), cpu))
            prev_ticks = (utime, stime)
            prev_ts = now

    def report(self) -> dict:
        if not self._samples:
            return {"rss_max_kib": rss_kib(self.pid), "rss_mean_kib": 0, "cpu_mean_pct": 0.0}
        rss_values = [s[1] for s in self._samples]
        cpu_values = [s[2] for s in self._samples]
        return {
            "rss_max_kib": max(rss_values),
            "rss_mean_kib": sum(rss_values) // len(rss_values),
            "cpu_mean_pct": round(sum(cpu_values) / len(cpu_values), 2),
            "samples": len(self._samples),
        }


def measure(fn, pid: int | None = None, interval: float = 0.2):
    """Run fn() while sampling its process. Returns (result, report)."""
    sampler = Sampler(pid=pid, interval=interval)
    start = time.monotonic()
    sampler.start()
    try:
        result = fn()
    finally:
        sampler.stop()
    elapsed = time.monotonic() - start
    report = sampler.report()
    report["wall_seconds"] = round(elapsed, 4)
    return result, report