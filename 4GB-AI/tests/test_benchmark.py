"""Tests for the benchmark framework (Sprint 2, Task 3)."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.benchmark import BenchmarkHistory, Sampler, cpu_ticks, measure, rss_kib  # noqa: E402


class TestMetrics(unittest.TestCase):
    def test_rss_kib_reads_proc(self):
        value = rss_kib(os.getpid())
        self.assertGreater(value, 0)
        self.assertLess(value, 10_000_000)

    def test_cpu_ticks_reads_proc(self):
        utime, stime = cpu_ticks(os.getpid())
        self.assertGreaterEqual(utime, 0)
        self.assertGreaterEqual(stime, 0)

    def test_rss_unknown_pid_zero(self):
        self.assertEqual(rss_kib(999999), 0)

    def test_sampler_reports(self):
        sampler = Sampler(interval=0.05)
        sampler.start()
        time.sleep(0.3)
        sampler.stop()
        report = sampler.report()
        self.assertIn("rss_max_kib", report)
        self.assertGreaterEqual(report["rss_max_kib"], 0)
        self.assertGreaterEqual(report["cpu_mean_pct"], 0)

    def test_measure_wraps_and_times(self):
        result, report = measure(lambda: time.sleep(0.2))
        self.assertGreaterEqual(report["wall_seconds"], 0.19)
        self.assertIn("rss_max_kib", report)
        self.assertIsNone(result)


class TestHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.history = BenchmarkHistory(f"{self.tmp}/history.jsonl")

    def test_append_and_runs(self):
        self.history.append("latency", {"ttft": 1.0}, duration_seconds=2.0)
        self.history.append("idle", {"rss": 100})
        runs = self.history.runs("latency")
        self.assertEqual(len(runs), 1)
        self.assertEqual(self.history.runs("latency")[0]["metrics"]["ttft"], 1.0)
        self.assertEqual(len(self.history.runs()), 2)
        self.assertIn("env", runs[0])
        self.assertIn("python", runs[0]["env"])

    def test_latest(self):
        self.history.append("latency", {"ttft": 1.0})
        self.history.append("latency", {"ttft": 2.0})
        self.assertEqual(self.history.latest("latency")["metrics"]["ttft"], 2.0)
        self.assertIsNone(self.history.latest("nope"))

    def test_compare_deltas(self):
        self.history.append("latency", {"ttft": 2.0})
        self.history.append("latency", {"ttft": 1.5})
        diff = self.history.compare("latency")
        self.assertEqual(diff["metrics"]["ttft"]["delta_pct"], -25.0)
        self.assertEqual(diff["metrics"]["ttft"]["prev"], 2.0)
        self.assertEqual(diff["metrics"]["ttft"]["current"], 1.5)

    def test_compare_insufficient(self):
        self.history.append("latency", {"ttft": 1.0})
        self.assertIsNone(self.history.compare("latency"))

    def test_missing_file(self):
        h = BenchmarkHistory(f"{self.tmp}/absent.jsonl")
        self.assertEqual(h.runs(), [])


if __name__ == "__main__":
    unittest.main()