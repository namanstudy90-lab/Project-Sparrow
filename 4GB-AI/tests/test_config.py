"""Tests for config (Sprint 2, Task 1)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.config import Config  # noqa: E402
from sparrow.errors import ConfigError  # noqa: E402


class TestConfigDefaults(unittest.TestCase):
    def test_defaults_populate_all_sections(self):
        cfg = Config.load()
        self.assertEqual(cfg.brain.model, "qwen2.5:3b-instruct")
        self.assertEqual(cfg.memory.top_k, 5)
        self.assertFalse(cfg.voice.enabled)
        self.assertEqual(cfg.planner.max_steps, 6)
        self.assertEqual(cfg.safety.mode, "ask")
        self.assertEqual(cfg.performance.context_cap_tokens, 8192)
        self.assertFalse(cfg.experimental.memory_vector)
        self.assertEqual(cfg.modules.enabled, "brain,memory")
        self.assertEqual(cfg.source, "<defaults>")

    def test_validate_rejects_bad_weights(self):
        cfg = Config.load()
        cfg.memory.weight_relevance = 0.9  # sum != 1.0 now
        with self.assertRaises(ConfigError) as ctx:
            cfg.validate()
        self.assertEqual(ctx.exception.code, "config.invalid_weights")

    def test_validate_rejects_bad_safety_mode(self):
        cfg = Config.load()
        cfg.safety.mode = "maybe"
        with self.assertRaises(ConfigError) as ctx:
            cfg.validate()
        self.assertEqual(ctx.exception.code, "config.invalid_value")


class TestConfigFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, content: str) -> str:
        path = Path(self.tmp.name) / "sparrow.toml"
        path.write_text(content)
        return str(path)

    def test_toml_overrides_section(self):
        path = self._write("[brain]\nmodel = 'qwen3:1.7b'\n[voyce]")
        cfg = Config.load(path)
        self.assertEqual(cfg.brain.model, "qwen3:1.7b")

    def test_missing_explicit_path_raises(self):
        with self.assertRaises(ConfigError) as ctx:
            Config.load("/nonexistent/sparrow.toml")
        self.assertEqual(ctx.exception.code, "config.not_found")

    def test_invalid_toml_raises(self):
        path = self._write("this is not = toml [")
        with self.assertRaises(ConfigError) as ctx:
            Config.load(path)
        self.assertEqual(ctx.exception.code, "config.toml_error")

    def test_unknown_key_raises(self):
        path = self._write("[brain]\nnosuchfield = 1\n")
        with self.assertRaises(ConfigError) as ctx:
            Config.load(path)
        self.assertEqual(ctx.exception.code, "config.unknown_key")

    def test_nested_sections_partial(self):
        path = self._write("[memory]\ntop_k = 3\n")
        cfg = Config.load(path)
        self.assertEqual(cfg.memory.top_k, 3)
        self.assertEqual(cfg.memory.candidate_k, 20)  # default preserved


class TestConfigEnv(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in
                       ("SPARROW_MODEL", "SPARROW_ENDPOINT", "SPARROW_DB",
                        "SPARROW_LOGLEVEL", "SPARROW_VOICE")}
        for k in self._saved:
            os.environ.pop(k, None)
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_env_overrides(self):
        os.environ["SPARROW_MODEL"] = "tiny:0.5b"
        os.environ["SPARROW_VOICE"] = "true"
        cfg = Config.load()
        self.assertEqual(cfg.brain.model, "tiny:0.5b")
        self.assertTrue(cfg.voice.enabled)


if __name__ == "__main__":
    unittest.main()