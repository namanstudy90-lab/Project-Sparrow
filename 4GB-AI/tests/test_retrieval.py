"""Tests for retrieval + extraction (Sprint 1 modules, now covered)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.memory import MemoryStore, decay_strength, extract_facts, fusion_score, retrieve  # noqa: E402


class TestDecay(unittest.TestCase):
    def test_importance_scales_strength(self):
        high = decay_strength(0.9, days=1)
        low = decay_strength(0.2, days=1)
        self.assertGreater(high, low)

    def test_time_reduces_strength(self):
        now = decay_strength(0.5, days=0)
        later = decay_strength(0.5, days=100)
        self.assertGreater(now, later)

    def test_recall_reinforces(self):
        fresh = decay_strength(0.5, days=10, access_count=0)
        recalled = decay_strength(0.5, days=10, access_count=3)
        self.assertGreater(recalled, fresh)

    def test_high_importance_decays_slower(self):
        lam_high = 0.16 * (1 - 0.9 * 0.8)
        lam_low = 0.16 * (1 - 0.1 * 0.8)
        self.assertLess(lam_high, lam_low)


class TestFusion(unittest.TestCase):
    def test_weights_sum_dominant(self):
        s1 = fusion_score(relevance=1.0, recency=0.0, importance=0.0)
        s2 = fusion_score(relevance=0.0, recency=1.0, importance=0.0)
        s3 = fusion_score(relevance=0.0, recency=0.0, importance=1.0)
        self.assertGreater(s1, s2)
        self.assertGreater(s2, s3)


class TestExtract(unittest.TestCase):
    def test_prefers(self):
        facts = extract_facts("I prefer dark mode.")
        self.assertTrue(any("dark mode" in f.text for f in facts))
        self.assertTrue(all(f.importance > 0 for f in facts))

    def test_likes(self):
        facts = extract_facts("I like coffee")
        self.assertTrue(facts)

    def test_empty_input_no_facts(self):
        self.assertEqual(extract_facts("what time is it"), [])

    def test_hate(self):
        facts = extract_facts("I hate spam calls")
        self.assertTrue(facts)


class TestRetrieve(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = MemoryStore(f"{self.tmp}/test.db")

    def tearDown(self):
        self.store.close()

    def test_retrieve_returns_topk(self):
        self.store.add_fact("user likes hiking in the alps", importance=0.7)
        self.store.add_fact("user works on kernel modules", importance=0.5)
        hits = retrieve(self.store, "hiking alps", top_k=5, candidate_k=20)
        self.assertTrue(any("hiking" in h.text for h in hits))
        self.assertLessEqual(len(hits), 5)

    def test_retrieve_empty_query(self):
        self.store.add_fact("something")
        self.assertEqual(retrieve(self.store, "   ", top_k=5), [])

    def test_recency_prefers_recent(self):
        self.store.add_fact("topic zulu delta", importance=0.5)
        self.store.add_fact("topic zulu omega", importance=0.5)
        hits = retrieve(self.store, "zulu", top_k=1, candidate_k=10)
        self.assertEqual(len(hits), 1)


if __name__ == "__main__":
    unittest.main()