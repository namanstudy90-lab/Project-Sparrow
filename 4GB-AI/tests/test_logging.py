"""Tests for logging (Sprint 2, Task 2)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.logging_ import SparrowLogger  # noqa: E402


class TestSparrowLogger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.logger = SparrowLogger(f"{self.tmp}/logs", "DEBUG", max_bytes=1024)

    def _lines(self) -> list[dict]:
        with open(self.logger.path) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def test_jsonl_format(self):
        self.logger.info("session.start", session_id="abc", model="m")
        records = self._lines()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["event"], "session.start")
        self.assertEqual(records[0]["level"], "INFO")
        self.assertEqual(records[0]["session_id"], "abc")
        self.assertIn("ts", records[0])
        self.assertIn("pid", records[0])

    def test_timing_helper(self):
        self.logger.timing("brain.chat", 1.23456, tokens=10)
        records = self._lines()
        self.assertEqual(records[0]["event"], "timing")
        self.assertEqual(records[0]["operation"], "brain.chat")
        self.assertEqual(records[0]["seconds"], 1.2346)
        self.assertEqual(records[0]["tokens"], 10)

    def test_benchmark_helper(self):
        self.logger.benchmark("latency", {"ttft": 0.5})
        records = self._lines()
        self.assertEqual(records[0]["event"], "benchmark")
        self.assertEqual(records[0]["name"], "latency")
        self.assertEqual(records[0]["metrics"]["ttft"], 0.5)

    def test_module_helper(self):
        self.logger.module("loaded", "brain", version="0.1")
        records = self._lines()
        self.assertEqual(records[0]["event"], "module.loaded")
        self.assertEqual(records[0]["module"], "brain")

    def test_level_filter(self):
        quiet = SparrowLogger(f"{self.tmp}/quiet", "WARNING")
        quiet.debug("nope")
        quiet.warning("yes")
        with open(quiet.path) as fh:
            lines = [json.loads(line) for line in fh]
        self.assertEqual([l["event"] for l in lines], ["yes"])
        self.assertEqual([l["level"] for l in lines], ["WARNING"])

    def test_rotation(self):
        logger = SparrowLogger(f"{self.tmp}/rot", "INFO", max_bytes=500, backups=2)
        for i in range(60):
            logger.info("fill", i=i, padding="x" * 40)
        rot1 = Path(self.tmp) / "rot" / "sparrow.log.1"
        self.assertTrue(rot1.exists())
        # newest log below max size
        self.assertLessEqual(logger.path.stat().st_size, 500)

    def test_no_crash_on_special_values(self):
        self.logger.info("weird", payload={"x": object()})


if __name__ == "__main__":
    unittest.main()