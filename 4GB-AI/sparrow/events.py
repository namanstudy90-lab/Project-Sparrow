"""Event Bus — the communication backbone of Sparrow (Sprint 2, Task 5).

Modules publish events and subscribe to topics; they never call each
other directly. This keeps every module independently loadable,
replaceable, and testable.

Design:
  - Synchronous dispatch by default (in-order, zero-copy payloads by
    reference) — the interactive path must not cross threads.
  - publish_async() enqueues to a lazily-started worker thread; the
    thread only exists when someone actually uses async (RAM discipline:
    idle Sparrow has zero extra threads).
  - Handler exceptions are caught, logged, and never break the bus.
  - Bounded queue: overflow drops the newest event and logs a warning
    (never blocks the producer, never grows unbounded).

Canonical event names (spec §6.0, Sprint 2 example flow):
  input.received → planning.started → memory.requested → memory.retrieved
  → tool.requested → tool.completed → llm.started → llm.completed
  → response.generated → voice.output
"""

from __future__ import annotations

import itertools
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .errors import SparrowError, wrap
from .logging_ import SparrowLogger

# Canonical event names -------------------------------------------------------

E_INPUT_RECEIVED = "input.received"
E_PLANNING_STARTED = "planning.started"
E_PLANNING_COMPLETED = "planning.completed"
E_MEMORY_REQUESTED = "memory.requested"
E_MEMORY_RETRIEVED = "memory.retrieved"
E_MEMORY_STORED = "memory.stored"
E_TOOL_REQUESTED = "tool.requested"
E_TOOL_COMPLETED = "tool.completed"
E_LLM_STARTED = "llm.started"
E_LLM_COMPLETED = "llm.completed"
E_RESPONSE_GENERATED = "response.generated"
E_VOICE_OUTPUT = "voice.output"
E_SESSION_STARTED = "session.started"
E_SESSION_ENDED = "session.ended"
E_MODULE_STARTED = "module.started"
E_MODULE_STOPPED = "module.stopped"
E_MODULE_ERROR = "module.error"
E_ERROR = "sparrow.error"


@dataclass
class Event:
    name: str
    payload: dict = field(default_factory=dict)
    source: str = "core"
    ts: float = field(default_factory=time.time)


Handler = Callable[[Event], None]
_ID = itertools.count(1)


class EventBus:
    """In-process publish/subscribe bus with optional async dispatch."""

    def __init__(
        self,
        logger: SparrowLogger | None = None,
        max_queue: int = 256,
    ) -> None:
        self.log = logger
        self.max_queue = max(1, max_queue)
        self._handlers: dict[str, dict[int, Handler]] = {}
        self._queue: queue.Queue = queue.Queue(maxsize=self.max_queue)
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()

    # --- subscription --------------------------------------------------------

    def subscribe(self, event_name: str, handler: Handler) -> int:
        """Register a handler for an event. Returns a token for unsubscribe."""
        token = next(_ID)
        with self._lock:
            self._handlers.setdefault(event_name, {})[token] = handler
        if self.log:
            self.log.debug("bus.subscribe", event_name=event_name, token=token)
        return token

    def unsubscribe(self, token: int) -> bool:
        with self._lock:
            for handlers in self._handlers.values():
                if token in handlers:
                    del handlers[token]
                    return True
        return False

    def on(self, event_name: str):
        """Decorator form: @bus.on('memory.retrieved')"""
        def register(handler: Handler) -> Handler:
            self.subscribe(event_name, handler)
            return handler
        return register

    def handler_count(self, event_name: str) -> int:
        return len(self._handlers.get(event_name, {}))

    # --- publishing ------------------------------------------------------------

    def emit(self, name: str, source: str = "core", **payload) -> None:
        """Publish an event synchronously (blocking, in order)."""
        self.publish(Event(name=name, payload=payload, source=source))

    def publish(self, event: Event) -> None:
        """Publish an event synchronously (blocking, in order)."""
        for handler in self._handlers_for(event.name):
            self._call(handler, event)

    def publish_async(self, event: Event) -> None:
        """Enqueue an event for the async worker thread (never blocks)."""
        if self._worker is None:
            self._start_worker()
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            if self.log:
                self.log.warning("bus.drop", event_name=event.name, queue_size=self.max_queue)
            return
        if self.log:
            self.log.debug("bus.queued", event_name=event.name)

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until the async queue is drained. True when drained."""
        deadline = time.monotonic() + timeout
        while not self._queue.empty() and time.monotonic() < deadline:
            time.sleep(0.001)
        return self._queue.empty()

    # --- lifecycle -------------------------------------------------------------

    def shutdown(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=2.0)
            self._worker = None
        self._queue = queue.Queue(maxsize=self.max_queue)
        self._stop = threading.Event()

    # --- internals --------------------------------------------------------------

    def _handlers_for(self, name: str) -> list[Handler]:
        with self._lock:
            return list(self._handlers.get(name, {}).values())

    def _call(self, handler: Handler, event: Event) -> None:
        try:
            handler(event)
        except SparrowError as exc:
            if self.log:
                self.log.error(
                    "bus.handler",
                    event_name=event.name,
                    code=exc.code,
                    category=exc.category.value,
                    recoverable=exc.recoverable,
                )
            self.publish(Event(E_ERROR, {
                "code": exc.code,
                "category": exc.category.value,
                "message": str(exc),
            }, source=event.name))
        except Exception as exc:  # noqa: BLE001 — the bus must never break
            wrapped = wrap(exc, code="bus.handler")
            if self.log:
                self.log.error(
                    "bus.handler",
                    event_name=event.name,
                    code=wrapped.code,
                    category=wrapped.category.value,
                )
            self.publish(Event(E_ERROR, {
                "code": wrapped.code,
                "category": wrapped.category.value,
                "message": str(wrapped),
            }, source=event.name))

    def _start_worker(self) -> None:
        with self._lock:
            if self._worker is not None:
                return
            if self.log:
                self.log.debug("bus.worker.start")
            self._worker = threading.Thread(
                target=self._worker_loop, name="sparrow-bus", daemon=True
            )
            self._worker.start()

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            try:
                event = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            for handler in self._handlers_for(event.name):
                self._call(handler, event)
            self._queue.task_done()