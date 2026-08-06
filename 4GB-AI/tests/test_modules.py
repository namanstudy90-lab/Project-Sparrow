"""Tests for the module loader (Sprint 2, Task 4)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.config import Config  # noqa: E402
from sparrow.errors import ConfigError, ModuleError  # noqa: E402
from sparrow.events import E_MODULE_STARTED, E_MODULE_STOPPED, EventBus  # noqa: E402
from sparrow.logging_ import SparrowLogger  # noqa: E402
from sparrow.modules import Loader, Module, Registry  # noqa: E402


class DummyDep(Module):
    name = "dummy_dep"
    version = "1.0"

    def __init__(self, config, bus, logger):
        super().__init__(config, bus, logger)
        self.started = False

    @property
    def handle(self):
        return self

    def start(self):
        self.started = True
        super().start()

    def stop(self):
        self.started = False
        super().stop()


class DummyMain(Module):
    name = "dummy_main"
    version = "1.0"
    dependencies = ["dummy_dep"]

    def __init__(self, config, bus, logger):
        super().__init__(config, bus, logger)
        self.value = None

    @property
    def handle(self):
        return self


def _enabled_config(enabled: str) -> Config:
    cfg = Config.load()
    cfg.modules.enabled = enabled
    cfg.memory.path = str(Path(tempfile.mkdtemp()) / "sparrow.db")
    return cfg


class TestRegistry(unittest.TestCase):
    def test_register_and_get(self):
        registry = Registry()
        registry.register("dep", DummyDep)
        self.assertIn("dep", registry)
        self.assertIs(registry.get("dep"), DummyDep)

    def test_register_invalid_class(self):
        registry = Registry()
        with self.assertRaises(ModuleError):
            registry.register("bad", object)

    def test_get_unknown(self):
        registry = Registry()
        with self.assertRaises(ModuleError) as ctx:
            registry.get("nope")
        self.assertEqual(ctx.exception.code, "module.unknown")


class TestLoader(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.logger = SparrowLogger(f"{self.tmp}/logs", "INFO")
        self.bus = EventBus(logger=self.logger)
        self.start_events = []
        self.bus.subscribe(E_MODULE_STARTED,
                           lambda e: self.start_events.append(e.payload.get("module")))
        self.stop_events = []
        self.bus.subscribe(E_MODULE_STOPPED,
                           lambda e: self.stop_events.append(e.payload.get("module")))

    def test_dependency_order_and_events(self):
        registry = Registry()
        registry.register("dummy_main", DummyMain)
        registry.register("dummy_dep", DummyDep)
        loader = Loader(_enabled_config("dummy_main"), self.bus, self.logger, registry)
        loader.load(["dummy_main"])
        self.assertEqual(self.start_events, ["dummy_dep", "dummy_main"])
        self.assertIsInstance(loader.get("dummy_dep").handle, DummyDep)
        loader.shutdown()
        self.assertEqual(self.stop_events, ["dummy_main", "dummy_dep"])

    def test_load_unknown_module(self):
        loader = Loader(_enabled_config("brain"), self.bus, self.logger)
        with self.assertRaises(ModuleError) as ctx:
            loader.load(["ghost"])
        self.assertEqual(ctx.exception.code, "module.unknown")

    def test_get_not_loaded(self):
        loader = Loader(_enabled_config("brain"), self.bus, self.logger)
        with self.assertRaises(ModuleError) as ctx:
            loader.get("brain")
        self.assertEqual(ctx.exception.code, "module.not_loaded")

    def test_load_idempotent(self):
        loader = Loader(_enabled_config("brain,memory"), self.bus, self.logger)
        loader.load()
        loader.load()  # second load no-op; same instances
        self.assertEqual(len(loader.instances()), 2)

    def test_circular_dependencies_detected(self):
        A = type("CycleA", (Module,), {"name": "cycle_a", "dependencies": ["cycle_b"]})
        B = type("CycleB", (Module,), {"name": "cycle_b", "dependencies": ["cycle_a"]})
        registry = Registry()
        registry.register("cycle_a", A)
        registry.register("cycle_b", B)
        loader = Loader(_enabled_config("cycle_a"), self.bus, self.logger, registry)
        with self.assertRaises(ConfigError) as ctx:
            loader.load(["cycle_a"])
        self.assertEqual(ctx.exception.code, "config.module_cycle")

    def test_disabled_modules_excluded(self):
        logger = Logger(f"{self.tmp}/logs", "INFO")
        cfg = _enabled_config("brain,memory")
        cfg.modules.disabled = "memory"
        loader = Loader(cfg, EventBus(logger=logger), logger)
        loader.load()
        self.assertNotIn("memory", loader.instances())


class Logger(SparrowLogger):
    pass


if __name__ == "__main__":
    unittest.main()