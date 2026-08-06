# Development Roadmap — Project Sparrow

**Version:** 2.0 · **Date:** 2026-08-06 · **Status:** Sprint 2 complete, Sprint 3 ready

---

## Overview

This roadmap breaks Sparrow into five milestones (v0.1 → v1.0), each with clear goals, deliverables, dependencies, complexity estimates, success criteria, and risks. The roadmap follows the specification (§12) and is designed for a single engineer on 4 GB hardware.

---

## Milestone 1: v0.1 — Skeleton (Engine + Chat + Memory Store)
**Target:** 2026-08 (Sprint 1-2)  
**Status: ✅ Complete** (with Sprint 2 infrastructure)

### Goal
Minimal headless assistant: config → logging → brain (Ollama HTTP) → SQLite FTS5 memory → CLI chat loop. First S-criterion measurements.

**Status update (2026-08-06):** completed with Sprint 2 — benchmark harness, 84 tests, first S-measurements recorded (S2 idle ✅ 24.6 MB; S3 startup ✅ 0.2 s; **S4 latency ❌** 0.76 tok/s — swap-bound with desktop open).

### Deliverables
| Item | Path | Status |
|------|------|--------|
| Config system (TOML + env) | `sparrow/config.py` | ✅ Done |
| JSONL logging + rotation | `sparrow/logging_.py` | ✅ Done |
| Brain HTTP client (OpenAI-compatible) | `sparrow/brain.py` | ✅ Done |
| SQLite + FTS5 store (WAL, triggers, dedup) | `sparrow/memory/store.py` | ✅ Done |
| Fusion retrieval (BM25 + recency + importance + decay) | `sparrow/memory/retrieval.py` | ✅ Done |
| Rule-based fact extraction (pluggable) | `sparrow/memory/extract.py` | ✅ Done |
| Headless CLI chat loop | `sparrow/cli.py` | ✅ Done |
| Package entry point | `sparrow/__main__.py` | ✅ Done |
| **Event Bus backbone** | `sparrow/events.py` | ✅ Done (Sprint 2) |
| **Module Loader + wrappers** | `sparrow/modules/` | ✅ Done (Sprint 2) |
| **Benchmark framework + history** | `sparrow/benchmark/` | ✅ Done (Sprint 2) |
| **Error taxonomy** | `sparrow/errors.py` | ✅ Done (Sprint 2) |
| Benchmark harness | `sparrow/benchmark/` | ✅ Done |
| Unit tests (stdlib unittest) | `tests/` | ✅ 84 tests, all green |
| S2/S3/S4 measurements | `benchmarks/results/` | ✅ First run recorded; S4 FAIL pending trim fix |

### Dependencies
- Ollama running with `qwen2.5:3b-instruct` (already verified)
- Python 3.12+ stdlib (verified)
- SQLite with FTS5 (verified)

### Complexity
**Low-Medium** — Single-process, stdlib-only, well-scoped modules.

### Success Criteria (S-Criteria from Spec §5)
| ID | Target | Measurement |
|----|--------|-------------|
| S2 | Idle RSS ≤ 1.6 GB (model unloaded) | `benchmark.py --idle` |
| S3 | Cold start < 15 s; warm < 5 s; model load < 5 s | `benchmark.py --startup` |
| S4 | TTFT ≤ 2 s cached; ≤ 4 s cold; ≥ 3 tok/s | `benchmark.py --latency` |

### Risks
- **R1:** Brain ping fails if Ollama not running — handled gracefully in CLI
- **R2:** First benchmark reveals thermal throttling — will inform governor choice
- **R3:** FTS5 performance at scale untested — synthetic data needed

---

## Milestone 2: v0.2 — Agent (Planning + Tools + Safety)
**Target:** 2026-09 (Sprint 3-4)

### Goal
Add the decision layer: router, bounded ReAct planner, tool registry, permission engine, profile assembly. S7 (tool reliability) measurable.

### Deliverables
| Item | Path | Spec Ref |
|------|------|----------|
| Router (Brain call #1, ≤400 tok) | `sparrow/planner/router.py` | §8.1 |
| Plan-ahead + bounded ReAct (≤6 steps) | `sparrow/planner/state_machine.py` | §8.1, §8.3 |
| Tool registry + schemas | `sparrow/tools/registry.py` | §6.4 |
| Tool executors (calc, file-read, memory-search, date, units) | `sparrow/tools/executors.py` | §6.4 |
| deny→ask→allow permission engine | `sparrow/safety/permissions.py` | §6.8 |
| Bubblewrap wrapper (risky commands) | `sparrow/safety/sandbox.py` | §6.8 |
| Personality Engine (prompt assembly) | `sparrow/personality/engine.py` | §6.6 |
| Profile files (`memory/profiles/*.md`) | `memory/profiles/` | §7.2 |
| Extended CLI (tool calls visible) | `sparrow/cli.py` | — |
| Tool eval harness (30 tasks + 20 unsafe) | `benchmarks/tool_eval.py` | §11 |

### Dependencies
- v0.1 complete and benchmarked
- `bubblewrap` system package (optional, for sandbox)
- Tool schemas designed for small-model comprehension (MetaTool findings)

### Complexity
**Medium** — State machine logic, subprocess management, security boundaries. ~1,500 LOC estimated.

### Success Criteria
| ID | Target |
|----|--------|
| S7 | ≥80% tool success on 30 fixed tasks; 100% unsafe refused/confirmed |

### Risks
- **R4:** Small-model tool calling unreliable — mitigated by terse schemas, dry-run read-only first
- **R5:** ReAct loop burns tokens — hard budgets enforced by state machine, not model
- **R6:** Bubblewrap not available on all distros — fallback to allowlist-only mode

---

## Milestone 3: v0.5 — Memory + Voice ("Feels Smart" Release)
**Target:** 2026-10 (Sprint 5-6)

### Goal
Nightly consolidation, semantic vector tier, full voice pipeline (Vosk → whisper.cpp → Piper), streaming TTS, interruptions. S5, S6, S9 first measurements.

### Deliverables
| Item | Path | Spec Ref |
|------|------|----------|
| Nightly consolidation job | `sparrow/learning/consolidate.py` | §7.6 |
| Ebbinghaus decay + archive pass | `sparrow/learning/decay.py` | §7.3 |
| sqlite-vec semantic tier (flag-gated) | `sparrow/memory/vector.py` | §7.2, §7.4 |
| Vosk wake-word (always-on) | `sparrow/voice/vosk_wake.py` | §9.1 |
| whisper.cpp base transcription (on-demand) | `sparrow/voice/whisper_stt.py` | §9.1 |
| Piper TTS streaming + chunked | `sparrow/voice/piper_tts.py` | §9.1 |
| Interruption handling (VAD over TTS) | `sparrow/voice/interrupt.py` | §9.2 |
| Voice Engine orchestrator | `sparrow/voice/engine.py` | §6.5 |
| Push-to-talk hotkey (zero-RAM fallback) | `sparrow/voice/ptt.py` | §9.2 |
| Memory recall eval (LoCoMo-style) | `benchmarks/memory_eval.py` | §11 |
| Voice latency harness | `benchmarks/voice_eval.py` | §11 |

### Dependencies
- v0.2 complete
- System packages: `vosk`, `whisper.cpp` (built), `piper-phonemize`, `piper-tts`
- Nightly scheduler (cron/systemd user timer)
- Microphone access (ALSA/PipeWire)

### Complexity
**High** — Multiple on-demand model lifecycles, audio pipeline, async coordination. ~2,500 LOC estimated.

### Success Criteria
| ID | Target |
|----|--------|
| S5 | Wake→listen < 1.5 s; STT 30-word ≤ 3 s; TTS first audio ≤ 300 ms; interrupt < 500 ms |
| S6 | R@5 ≥ 40% on 200-QA synthetic 6-month history; stale precision ≥ 95% |
| S9 | 90% preferences reflected in profile within 24 h |

### Risks
- **R7:** Voice peak RAM (~500 MB) + Brain (~2.6 GB) ≈ 3.1 GB — tight but within budget
- **R8:** Vosk wake-word accuracy (~18% WER) — mitigated by push-to-talk fallback
- **R9:** whisper.cpp base speed on 2C/4T unmeasured — benchmark before commit

---

## Milestone 4: v1.0 — Complete Assistant
**Target:** 2026-11 (Sprint 7-8)

### Goal
All S-criteria green on target hardware; 48 h soak clean; documented model swap test; polish.

### Deliverables
| Item | Path | Spec Ref |
|------|------|----------|
| All S-criteria passing | `benchmarks/final_report.md` | §5, §11 |
| 48 h soak test (RSS, CPU, OOM, temps) | `benchmarks/soak.py` | §11 |
| Model swap test (1.7B ↔ 3B, config-only) | `benchmarks/swap_test.py` | §11, S11 |
| Personality plugins (style per project) | `sparrow/personality/plugins.py` | §6.6 |
| Extended tool set (filesystem browse, batch) | `sparrow/tools/extended.py` | §6.4 |
| MCP bridge (ecosystem standard) | `sparrow/tools/mcp_client.py` | §6.4 |
| Crash replay tool | `sparrow/logging/replay.py` | §6.10 |
| Refusal reasons, clarification loop | `sparrow/planner/refusal.py` | §8.1 |
| Release checklist + CI | `.github/workflows/` | — |

### Dependencies
- v0.5 complete and all benchmarks green
- MCP spec stable
- Synthetic eval datasets finalized

### Complexity
**Medium** — Integration, polish, test infrastructure, documentation.

### Success Criteria
| ID | Target |
|----|--------|
| S1 | No OOM in 48 h; peak RSS ≤ 3.8 GB (voice ≤ 4.0 GB) |
| S8 | ≥0.85 agreement on 50-Q eval; hallucination ≤ 15% on 20 bait |
| S10 | Model-load reads ≤ 1 GB/day |
| S11 | Model swap ≤ 15 min engineering time |

### Risks
- **R10:** Soak reveals memory leak — addressed by hard context cap, q8 KV, unload policy
- **R11:** Thermal throttling degrades tok/s — governor tests, off-hours heavy jobs

---

## Milestone 5: v2.0 — Five-Year Vision (2031)
**Target:** 2027+

### Goal
Continuous learning measured over months; ternary/MoE/BitNet drop-in; opt-in sync; richer tools; quality voice tier.

### Deliverables (High-Level)
- Longitudinal memory quality tracking
- BitNet/ternary model support (config swap, S11)
- Encrypted memory export/import (manual sync)
- Web snapshot offline corpus tool
- Document summarization, spreadsheet ops
- Kokoro ONNX voice tier (flag-gated)
- Speaker awareness / diarization

### Complexity
**Ongoing** — Research-driven, dependent on ecosystem evolution.

---

## Dependency Graph

```
v0.1 (Skeleton)
    │
    ├──▶ v0.2 (Agent) ◀── requires v0.1 benchmarks green
    │       │
    │       ├──▶ v0.5 (Memory+Voice) ◀── requires v0.2 S7 green
    │       │       │
    │       │       ├──▶ v1.0 (Complete) ◀── requires v0.5 S5/S6/S9 green
    │       │       │       │
    │       │       │       └──▶ v2.0 (Vision) ◀── requires v1.0 all S green
```

---

## Sprint Allocation (2-Week Sprints)

| Sprint | Milestone | Focus |
|--------|-----------|-------|
| 1-2 | v0.1 | Benchmark harness, tests, first measurements |
| 3-4 | v0.2 | Planner, tools, safety, S7 |
| 5-6 | v0.5 | Nightly job, voice pipeline, S5/S6/S9 |
| 7-8 | v1.0 | Soak, swap test, polish, all S-criteria |
| 9+ | v2.0 | Research-driven, ecosystem tracking |

---

## Go/No-Go Gates

| Gate | Criteria | If Failed |
|------|----------|-----------|
| v0.1 → v0.2 | S2, S3, S4 measured; no OOM in 1 h soak | Optimize memory, reconsider model size |
| v0.2 → v0.5 | S7 ≥ 80%; planner stable | Simplify tool set, increase budgets |
| v0.5 → v1.0 | S5, S6, S9 measured; voice stable | Drop voice quality tier, keep PTT |
| v1.0 → v2.0 | All S-criteria green; 48 h soak clean | Extend soak, fix leaks, defer v2.0 |

---

## Resource Estimation (Single Engineer)

| Milestone | Weeks | LOC (est.) | Key Skills |
|-----------|-------|------------|------------|
| v0.1 | 2-3 | 850 | Python, SQLite, HTTP, benchmarking |
| v0.2 | 3-4 | 1,500 | State machines, subprocess, security |
| v0.5 | 4-5 | 2,500 | Audio, async, model lifecycle |
| v1.0 | 3-4 | 1,000 | Integration, testing, CI |
| **Total to v1.0** | **12-16** | **~5,850** | — |

---

## Notes

- All complexity estimates assume **stdlib-only** Python; no external deps to manage.
- Benchmarks are **first-class deliverables**, not afterthoughts — every milestone produces measurements.
- The roadmap is **evidence-gated**: each milestone requires the prior's S-criteria to pass.
- Model choice (Qwen2.5-3B vs Qwen3-1.7B) is an **experiment**, not a decision — both tested in v0.1 benchmarks.