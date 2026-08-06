"""Sparrow v0.2 headless CLI — modules + Event Bus + Brain + Memory.

The CLI is the controller: it owns the turn loop, drives modules
through the bus (publishing the canonical events of the Sprint 2 flow:
input.received → memory.requested/retrieved → stored → llm.started →
llm.completed → response.generated) and uses only the module handles it
needs. Modules never call each other directly.
"""

from __future__ import annotations

import argparse
import time
import uuid

from .brain import BrainError
from .config import Config
from .errors import SparrowError
from .events import (
    E_INPUT_RECEIVED,
    E_LLM_COMPLETED,
    E_LLM_STARTED,
    E_MEMORY_RETRIEVED,
    E_MEMORY_STORED,
    E_RESPONSE_GENERATED,
    E_SESSION_ENDED,
    E_SESSION_STARTED,
    E_ERROR,
    Event,
    EventBus,
)
from .logging_ import SparrowLogger
from .memory import MemoryStore
from .modules import Loader


def _memory_block(hits) -> str:
    if not hits:
        return "No relevant memory notes for this conversation."
    lines = [f"{i+1}. {hit.text}" for i, hit in enumerate(hits)]
    return "Things you know about the user:\n" + "\n".join(lines)


def _build_messages(cfg: Config, hits, turns, user_text: str) -> list[dict]:
    system = cfg.brain.system_prompt + "\n\n" + _memory_block(hits)
    messages: list[dict] = [{"role": "system", "content": system}]
    for role, content in turns:
        messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


def _run(cfg: Config, args: argparse.Namespace) -> int:
    logger = SparrowLogger(cfg.logging.directory, cfg.logging.level,
                           cfg.logging.max_bytes, cfg.logging.backups)
    logger.info("cli", version="0.2.0", config_source=cfg.source,
                model=cfg.brain.model, modules=cfg.modules.enabled)

    bus = EventBus(logger=logger)
    bus.on(E_ERROR)(lambda event: logger.error(
        "bus.error", code=event.payload.get("code"), message=event.payload.get("message")))

    loader = Loader(cfg, bus, logger)
    loader.load()
    try:
        brain = loader.get("brain").handle
        store = loader.get("memory").handle
    except SparrowError as exc:
        logger.error("cli.node", code=exc.code, category=exc.category.value)
        print(f"Sparrow: {exc.user_message} ({exc.code})")
        loader.shutdown()
        bus.shutdown()
        return 1

    if not brain.ping():
        logger.error("cli.node", event="brain_unreachable", endpoint=cfg.brain.endpoint)
        print(f"Sparrow: backend not reachable at {cfg.brain.endpoint}")
        loader.shutdown()
        bus.shutdown()
        return 1

    session_id = uuid.uuid4().hex[:12]
    bus.emit(E_SESSION_STARTED, session_id=session_id)
    logger.info("session.start", session_id=session_id, source="cli")

    def run_turn(user_text: str) -> None:
        start = time.monotonic()
        bus.emit(E_INPUT_RECEIVED, session_id=session_id, text=user_text)

        memory = loader.get("memory")
        hits = memory.query(user_text)  # emits memory.requested/retrieved
        for hit in hits:
            store.touch(hit.id)
        bus.emit(E_MEMORY_RETRIEVED, session_id=session_id, hits=len(hits))
        memory.store_facts(user_text)  # emits memory.stored

        store.log_turn(session_id, "user", user_text)
        turns = [(row["role"], row["content"])
                 for row in store.recent_turns(session_id, cfg.brain.context_turns)]
        messages = _build_messages(cfg, hits, turns, user_text)

        bus.emit(E_LLM_STARTED, session_id=session_id)
        try:
            result = brain.chat(messages)
        except BrainError as exc:
            logger.error("brain.error", code=exc.code, category=exc.category.value)
            print(f"error: {exc}")
            return
        bus.emit(E_LLM_COMPLETED, session_id=session_id,
                 completion_tokens=result.completion_tokens, seconds=result.seconds)

        store.log_turn(session_id, "assistant", result.text)
        elapsed = time.monotonic() - start
        bus.emit(E_RESPONSE_GENERATED, session_id=session_id,
                 seconds=round(elapsed, 3), completion_tokens=result.completion_tokens)
        logger.timing("cli.turn", elapsed, completion_tokens=result.completion_tokens)
        print(f"\n{result.text}")
        print(f"\n[{result.completion_tokens} tokens, {elapsed:.1f}s]")

    if args.one_shot:
        run_turn(args.one_shot)
        bus.emit(E_SESSION_ENDED, session_id=session_id)
        loader.shutdown()
        bus.shutdown()
        return 0

    print("Sparrow v0.2 — type 'exit' to quit.")
    try:
        while True:
            line = input("\n> ").strip()
            if not line:
                continue
            if line.lower() in {"exit", "quit"}:
                break
            run_turn(line)
    except (EOFError, KeyboardInterrupt):
        print()

    logger.info("session.end", session_id=session_id)
    bus.emit(E_SESSION_ENDED, session_id=session_id)
    loader.shutdown()
    bus.shutdown()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Sparrow v0.2 — offline assistant (headless)")
    parser.add_argument("--config", help="path to a sparrow.toml")
    parser.add_argument("--one-shot", metavar="QUERY", help="single query, then exit")
    args = parser.parse_args(argv)

    try:
        cfg = Config.load(args.config)
    except SparrowError as exc:
        print(f"config error: {exc.user_message} [{exc.code}]")
        return 2
    return _run(cfg, args)


if __name__ == "__main__":
    raise SystemExit(main())