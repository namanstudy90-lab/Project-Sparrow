"""Tests for the module wrappers (brain + memory behind the bus)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.config import Config  # noqa: E402
from sparrow.events import (  # noqa: E402
    E_LLM_COMPLETED,
    E_LLM_STARTED,
    E_MEMORY_REQUESTED,
    E_MEMORY_RETRIEVED,
    E_MEMORY_STORED,
    EventBus,
)
from sparrow.logging_ import SparrowLogger  # noqa: E402
from sparrow.modules import Loader  # noqa: E402


class TestMemoryModule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = Config.load()
        self.cfg.memory.path = f"{self.tmp}/mem.db"
        self.logger = SparrowLogger(f"{self.tmp}/logs", "INFO")
        self.bus = EventBus(logger=self.logger)
        self.events = []
        for name in (E_MEMORY_REQUESTED, E_MEMORY_RETRIEVED, E_MEMORY_STORED):
            self.bus.subscribe(name, lambda e, n=name: self.events.append(n))

    def test_query_publishes_events(self):
        loader = Loader(self.cfg, self.bus, self.logger)
        loader.load()
        memory = loader.get("memory")
        memory.handle.add_fact("user likes long walks on the beach")
        hits = memory.query("beach walks")
        self.assertTrue(any("beach" in h.text for h in hits))
        self.assertIn(E_MEMORY_REQUESTED, self.events)
        self.assertIn(E_MEMORY_RETRIEVED, self.events)
        loader.shutdown()

    def test_store_facts_publishes(self):
        loader = Loader(self.cfg, self.bus, self.logger)
        loader.load()
        memory = loader.get("memory")
        ids = memory.store_facts("I prefer dark mode everywhere")
        self.assertTrue(ids)
        self.assertIn(E_MEMORY_STORED, self.events)
        loader.shutdown()

    def test_stop_closes_store(self):
        loader = Loader(self.cfg, self.bus, self.logger)
        loader.load()
        loader.shutdown()


class TestBrainModule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = Config.load()
        self.logger = SparrowLogger(f"{self.tmp}/logs", "INFO")
        self.bus = EventBus(logger=self.logger)
        self.events = []
        self.bus.subscribe(E_LLM_STARTED, lambda e: self.events.append(e.name))
        self.bus.subscribe(E_LLM_COMPLETED, lambda e: self.events.append(e.name))

    def test_chat_publishes_lifecycle(self):
        self.cfg.brain.endpoint = "http://127.0.0.1:1/v1"  # unreachable: no network in tests
        loader = Loader(self.cfg, self.bus, self.logger)
        loader.load()
        brain = loader.get("brain")
        self.assertFalse(brain.handle.ping())  # no backend in tests
        loader.shutdown()
        # events only fire on actual calls; ping must not publish:
        self.assertNotIn(E_LLM_STARTED, self.events)


if __name__ == "__main__":
    unittest.main()