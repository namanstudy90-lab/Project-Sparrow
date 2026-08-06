"""Tests for the Event Bus (Sprint 2, Task 5)."""

import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sparrow.events import E_ERROR, Event, EventBus  # noqa: E402


class TestEventBusSync(unittest.TestCase):
    def setUp(self):
        self.bus = EventBus()

    def test_subscribe_and_emit_in_order(self):
        seen = []
        self.bus.subscribe("test.evt", lambda e: seen.append(e.payload["n"]))
        self.bus.subscribe("test.evt", lambda e: seen.append(e.payload["n"] * 10))
        self.bus.emit("test.evt", n=1)
        self.assertEqual(seen, [1, 10])

    def test_decorator_form(self):
        seen = []
        @self.bus.on("test.deco")
        def handler(event):
            seen.append(event.name)
        self.bus.emit("test.deco")
        self.assertEqual(seen, ["test.deco"])

    def test_unsubscribe(self):
        seen = []
        token = self.bus.subscribe("test.unsub", lambda e: seen.append(1))
        self.bus.emit("test.unsub")
        self.assertTrue(self.bus.unsubscribe(token))
        self.bus.emit("test.unsub")
        self.assertEqual(seen, [1])
        self.assertFalse(self.bus.unsubscribe(token))

    def test_unknown_event_is_noop(self):
        self.bus.emit("no.such.event", x=1)

    def test_payload_carried_by_reference(self):
        payload = {"list": [1, 2]}
        captured = []
        self.bus.subscribe("test.ref", lambda e: captured.append(e.payload))
        self.bus.publish(Event("test.ref", payload))
        payload["list"].append(3)
        self.assertIs(captured[0], payload)
        self.assertEqual(captured[0]["list"], [1, 2, 3])

    def test_event_defaults(self):
        captured = []
        self.bus.subscribe("test.dflt", lambda e: captured.append(e))
        self.bus.emit("test.dflt")
        event = captured[0]
        self.assertEqual(event.source, "core")
        self.assertTrue(event.ts > 0)


class TestEventBusErrors(unittest.TestCase):
    def setUp(self):
        self.bus = EventBus()

    def test_handler_exception_never_breaks_bus(self):
        received = []
        self.bus.subscribe("test.bad", lambda e: (_ for _ in ()).throw(ValueError("boom")))
        self.bus.subscribe("test.bad", lambda e: received.append("ok"))
        self.bus.emit("test.bad")  # must not raise
        self.assertEqual(received, ["ok"])

    def test_error_event_published_on_failure(self):
        from sparrow.errors import SparrowError
        errors = []
        self.bus.subscribe(E_ERROR, lambda e: errors.append(e.payload))
        self.bus.subscribe("test.bad2", lambda e: (_ for _ in ()).throw(ValueError("boom")))
        self.bus.emit("test.bad2")
        self.assertEqual(len(errors), 1)
        self.assertIn("code", errors[0])

    def test_sparrow_error_keeps_code(self):
        from sparrow.errors import StorageError
        errors = []
        self.bus.subscribe(E_ERROR, lambda e: errors.append(e.payload))
        self.bus.subscribe("test.bad3", lambda e: (_ for _ in ()).throw(
            StorageError("disk full")))
        self.bus.emit("test.bad3")
        self.assertEqual(errors[0]["code"], "storage.failed")
        self.assertEqual(errors[0]["category"], "storage")


class TestEventBusAsync(unittest.TestCase):
    def test_async_dispatches_and_flush(self):
        bus = EventBus()
        seen = []
        bus.subscribe("test.async", lambda e: seen.append(e.payload["n"]))
        bus.publish_async(Event("test.async", {"n": 42}))
        self.assertTrue(bus.flush(timeout=2.0))
        self.assertEqual(seen, [42])
        bus.shutdown()

    def test_worker_is_lazy(self):
        bus = EventBus()
        self.assertIsNone(bus._worker)
        bus.shutdown()

    def test_queue_bounded_no_raise(self):
        bus = EventBus(max_queue=2)
        bus.publish_async(Event("test.q", {"n": 1}))
        bus.publish_async(Event("test.q", {"n": 2}))
        bus.publish_async(Event("test.q", {"n": 3}))  # overflows, must not raise
        bus.shutdown()

    def test_async_concurrent_safety(self):
        bus = EventBus()
        count = 0
        lock = threading.Lock()

        def handler(event):
            nonlocal count
            with lock:
                count += 1

        bus.subscribe("test.race", handler)
        for i in range(50):
            bus.publish_async(Event("test.race", {"i": i}))
        self.assertTrue(bus.flush(timeout=5.0))
        self.assertEqual(count, 50)
        bus.shutdown()


if __name__ == "__main__":
    unittest.main()