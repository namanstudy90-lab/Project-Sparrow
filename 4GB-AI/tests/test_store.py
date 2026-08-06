"""Tests for the memory store (Sprint 1 module, now covered)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.memory import MemoryStore  # noqa: E402


class TestMemoryStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = MemoryStore(f"{self.tmp}/test.db")

    def tearDown(self):
        self.store.close()

    def test_add_and_count(self):
        fid = self.store.add_fact("user prefers dark mode", importance=0.7)
        self.assertGreater(fid, 0)
        self.assertEqual(self.store.count(), 1)

    def test_dedup_by_hash(self):
        a = self.store.add_fact("User prefers dark mode", importance=0.7)
        b = self.store.add_fact("user prefers dark mode", importance=0.3)
        self.assertEqual(a, b)
        self.assertEqual(self.store.count(), 1)

    def test_touch_increments_access(self):
        fid = self.store.add_fact("x is y")
        self.store.touch(fid)
        row = self.store.connection.execute(
            "SELECT access_count FROM semantic_memories WHERE id = ?", (fid,)
        ).fetchone()
        self.assertEqual(row["access_count"], 1)

    def test_archive_excludes_from_candidates(self):
        self.store.add_fact("secret project lambda")
        fid2 = self.store.add_fact("secret project omega")
        self.store.archive(fid2)
        rows = self.store.raw_candidates('"secret"', 10)
        ids = [row["id"] for row in rows]
        self.assertNotIn(fid2, ids)

    def test_fts_returns_bm25(self):
        self.store.add_fact("alpha beta gamma", importance=0.5)
        rows = self.store.raw_candidates('"alpha"', 5)
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0]["bm25"])

    def test_episodes_and_log(self):
        self.store.add_episode("query", "asked about TTS", turn_id="t1")
        self.store.log_turn("sess", "user", "hello")
        self.store.log_turn("sess", "assistant", "hi")
        turns = self.store.recent_turns("sess", 10)
        self.assertEqual([t["role"] for t in turns], ["user", "assistant"])

    def test_recent_turns_bounded(self):
        for i in range(10):
            self.store.log_turn("s", "user", f"turn {i}")
        turns = self.store.recent_turns("s", 3)
        self.assertEqual(len(turns), 3)
        self.assertEqual(turns[-1]["content"], "turn 9")

    def test_wal_mode_active(self):
        mode = self.store.connection.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

    def test_update_importance(self):
        fid = self.store.add_fact("temporary")
        self.store.update_importance(fid, 0.9)
        row = self.store.connection.execute(
            "SELECT importance FROM semantic_memories WHERE id = ?", (fid,)
        ).fetchone()
        self.assertAlmostEqual(row["importance"], 0.9)

    def test_clear(self):
        self.store.add_fact("gone")
        self.store.clear()
        self.assertEqual(self.store.count(), 0)


if __name__ == "__main__":
    unittest.main()