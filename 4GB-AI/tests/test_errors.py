"""Tests for errors (Sprint 2, Task 6)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.errors import (  # noqa: E402
    ConfigError,
    ErrorCategory,
    SecurityError,
    SparrowError,
    StorageError,
    wrap,
)


class TestSparrowError(unittest.TestCase):
    def test_categorization(self):
        err = StorageError("disk full")
        self.assertEqual(err.category, ErrorCategory.STORAGE)
        self.assertEqual(err.code, "storage.failed")
        self.assertTrue(err.recoverable)
        self.assertTrue(err.user_message)

    def test_custom_fields(self):
        e = SparrowError("boom", code="custom.code", recoverable=True,
                         category=ErrorCategory.TOOL, user_message="tool died",
                         debug={"cmd": "ls"})
        self.assertEqual(e.code, "custom.code")
        self.assertEqual(e.category.value, "tool")
        self.assertEqual(e.debug["cmd"], "ls")
        self.assertTrue(e.recoverable)

    def test_as_dict(self):
        e = ConfigError("bad")
        d = e.as_dict()
        self.assertEqual(d["category"], "config")
        self.assertEqual(d["code"], "config.invalid")
        self.assertFalse(d["recoverable"])
        self.assertIn("detail", d)

    def test_str_contains_code(self):
        e = SecurityError("not allowed")
        self.assertIn("security.denied", str(e))

    def test_wrap_unknown_exception(self):
        wrapped = wrap(ValueError("x"), code="internal.unhandled")
        self.assertIsInstance(wrapped, SparrowError)
        self.assertEqual(wrapped.code, "internal.unhandled")
        self.assertIn("ValueError", str(wrapped))

    def test_subclass_inherits(self):
        e = StorageError("full")
        self.assertIsInstance(e, SparrowError)


if __name__ == "__main__":
    unittest.main()