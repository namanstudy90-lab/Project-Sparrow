"""Brain module wrapper — exposes the Sprint 1 Brain behind the Module
interface and the Event Bus.

The module publishes lifecycle events but the actual Brain call remains
a direct method on the handle; the Planner (v0.2) will drive it through
events. Subscribes to llm.* intents lazily to avoid startup cost.
"""

from __future__ import annotations

from typing import Any

from ..brain import Brain, BrainError
from ..config import Config
from ..events import E_LLM_COMPLETED, E_LLM_STARTED, Event, EventBus
from ..logging_ import SparrowLogger
from . import Module


class BrainModule(Module):
    name = "brain"
    version = "0.1"
    dependencies: list[str] = []

    def __init__(self, config: Config, bus: EventBus, logger: SparrowLogger) -> None:
        super().__init__(config, bus, logger)
        self._brain = Brain(config.brain, logger)

    @property
    def handle(self) -> Brain:
        return self._brain

    def chat(self, messages: list[dict]) -> str:
        """Chat through the wrapper, publishing llm lifecycle events."""
        self.bus.emit(E_LLM_STARTED, source=self.name, tokens=sum(
            len(m.get("content", "")) // 4 for m in messages))
        try:
            result = self._brain.chat(messages)
        except BrainError as exc:
            self.bus.emit("llm.failed", source=self.name, code=exc.code)
            raise
        self.bus.emit(E_LLM_COMPLETED, source=self.name,
                      completion_tokens=result.completion_tokens,
                      seconds=result.seconds)
        return result.text

    def on_llm_request(self, event: Event) -> None:
        """Planner-issued intent; the v0.2 controller will call this."""
        messages = event.payload.get("messages", [])
        reply = self.chat(messages)
        self.bus.emit("llm.reply", source=self.name, text=reply)