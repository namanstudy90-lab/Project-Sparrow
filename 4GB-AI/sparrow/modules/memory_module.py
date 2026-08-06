"""Memory module wrapper — exposes MemoryStore + retrieval behind the
Module interface, publishing memory.* events (Sprint 2 example flow).

Keeps the whole memory subsystem behind one replaceable handle: a
future vector-backed store can swap in without touching callers.
"""

from __future__ import annotations

from typing import Any

from ..config import Config
from ..events import (
    E_MEMORY_REQUESTED,
    E_MEMORY_RETRIEVED,
    E_MEMORY_STORED,
    Event,
    EventBus,
)
from ..logging_ import SparrowLogger
from ..memory import MemoryStore, extract_facts, retrieve
from . import Module


class MemoryModule(Module):
    name = "memory"
    version = "0.1"
    dependencies: list[str] = []

    def __init__(self, config: Config, bus: EventBus, logger: SparrowLogger) -> None:
        super().__init__(config, bus, logger)
        self._store = MemoryStore(config.memory.path)

    @property
    def handle(self) -> MemoryStore:
        return self._store

    def query(self, text: str, top_k: int | None = None) -> list:
        """Retrieve through the wrapper, publishing memory.* events."""
        cfg = self.config.memory
        self.bus.emit(E_MEMORY_REQUESTED, source=self.name, text=text)
        hits = retrieve(
            self._store,
            text,
            top_k=top_k or cfg.top_k,
            candidate_k=cfg.candidate_k,
            lambda_base=cfg.lambda_base,
            reinforcement=cfg.reinforcement,
            recency_halflife_days=cfg.recency_halflife_days,
            w_rel=cfg.weight_relevance,
            w_rec=cfg.weight_recency,
            w_imp=cfg.weight_importance,
        )
        self.bus.emit(E_MEMORY_RETRIEVED, source=self.name, hits=len(hits),
                      top=top_k or cfg.top_k)
        return hits

    def store_facts(self, text: str, source: str = "user") -> list[int]:
        """Extract + store durable facts, publishing memory.stored."""
        ids: list[int] = []
        for fact in extract_facts(text):
            fid = self._store.add_fact(fact.text, importance=fact.importance,
                                       source=source)
            ids.append(fid)
        if ids:
            self.bus.emit(E_MEMORY_STORED, source=self.name, count=len(ids))
        return ids

    def on_memory_requested(self, event: Event) -> None:
        """Bus-driven retrieval for future planners."""
        text = event.payload.get("text", "")
        self.query(text)

    def stop(self) -> None:
        self._store.close()
        super().stop()