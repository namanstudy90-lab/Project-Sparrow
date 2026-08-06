"""Sparrow v0.1 headless CLI — chat loop over Brain + Memory.

Workflow per turn (spec §6, §12 v0.1):
  1. retrieve relevant memory (fusion ranking)
  2. log user turn; extract + store durable facts (rule-based, no LLM)
  3. build system prompt (persona + memory block) + bounded history
  4. call Brain
  5. log assistant turn
"""

from __future__ import annotations

import argparse
import time
import uuid

from .brain import Brain, BrainError
from .config import Config
from .logging_ import SparrowLogger
from .memory import MemoryStore, extract_facts, retrieve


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
    logger = SparrowLogger(
        cfg.logging.directory,
        cfg.logging.level,
        cfg.logging.max_bytes,
        cfg.logging.backups,
    )
    logger.info("cli", version="0.1.0", config_source=cfg.source, model=cfg.brain.model)

    store = MemoryStore(cfg.memory.path)
    brain = Brain(cfg.brain, logger)

    if not brain.ping():
        logger.error("cli.node", event="brain_unreachable", endpoint=cfg.brain.endpoint)
        print(f"Sparrow: backend not reachable at {cfg.brain.endpoint}")
        store.close()
        return 1

    session_id = uuid.uuid4().hex[:12]
    logger.info("session.start", session_id=session_id)

    def run_turn(user_text: str) -> None:
        start = time.monotonic()
        hits = retrieve(
            store,
            user_text,
            top_k=cfg.memory.top_k,
            candidate_k=cfg.memory.candidate_k,
            lambda_base=cfg.memory.lambda_base,
            reinforcement=cfg.memory.reinforcement,
            recency_halflife_days=cfg.memory.recency_halflife_days,
            w_rel=cfg.memory.weight_relevance,
            w_rec=cfg.memory.weight_recency,
            w_imp=cfg.memory.weight_importance,
        )
        for hit in hits:
            store.touch(hit.id)

        for fact in extract_facts(user_text):
            store.add_fact(fact.text, importance=fact.importance, source="user")

        store.log_turn(session_id, "user", user_text)
        turns = [
            (row["role"], row["content"])
            for row in store.recent_turns(session_id, cfg.brain.context_turns)
        ]
        messages = _build_messages(cfg, hits, turns, user_text)

        try:
            result = brain.chat(messages)
        except BrainError as exc:
            logger.error("brain.error", error=str(exc))
            print(f"error: {exc}")
            return

        store.log_turn(session_id, "assistant", result.text)
        elapsed = time.monotonic() - start
        logger.timing("cli.turn", elapsed, completion_tokens=result.completion_tokens)
        print(f"\n{result.text}")
        print(f"\n[{result.completion_tokens} tokens, {elapsed:.1f}s]")

    if args.one_shot:
        run_turn(args.one_shot)
        logger.info("session.end", session_id=session_id)
        store.close()
        return 0

    print("Sparrow v0.1 — type 'exit' to quit.")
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
    store.close()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Sparrow v0.1 — offline assistant (headless)")
    parser.add_argument("--config", help="path to a sparrow.toml")
    parser.add_argument("--one-shot", metavar="QUERY", help="single query, then exit")
    args = parser.parse_args(argv)

    cfg = Config.load(args.config)
    return _run(cfg, args)


if __name__ == "__main__":
    raise SystemExit(main())
