# Technology Decisions — Project Sparrow

**Version:** 1.0 · **Date:** 2026-08-06 · **Status:** Adopted  
**Evidence basis:** `docs/sparrow-spec-v1.md`, `docs/research-report.md`, 5 research briefs, `benchmarks/system_profile.md`

---

## Decision Register

Every decision below includes: **Why** (evidence), **Alternatives** (rejected), **Trade-offs** (accepted costs). Each is a foundational choice meant to last the project's lifetime (5-year horizon).

---

## 1. Programming Language: Python 3 (stdlib-only)

**Decision:** Python 3.12+, using only the standard library for the application code. No external pip packages.

**Why:**
- Zero dependency management, zero supply-chain risk, zero install friction on a 4 GB machine.
- `sqlite3` (FTS5 support verified), `tomllib` (TOML config), `urllib` (OpenAI-compatible HTTP) cover all v0.1–v0.2 needs.
- Python's startup (~50 ms) is acceptable for the CLI; the heavy lifting is in the model server process (C++), not Python.
- Spec §6.9 (Config), §6.10 (Logging), §6.3 (Memory) all implementable in stdlib.
- Testability with stdlib `unittest`.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| Rust | Excellent RAM profile, but 10× development time, ecosystem immature for this scope; no JSONL/HTTP need beyond stdlib |
| C/C++ | Only justified for the model runtime itself (llama.cpp), not the controller |
| Node/Electron | 120–500 MB UI/RAM tax (spec §3, research §3.1) — violates budget |
| Go | Fine but Python faster to iterate; team skill |

**Trade-offs:**
- Python adds ~30–60 MB RSS vs native — accepted (within 100 MB memory budget).
- GIL limits true parallelism in one process — accepted; heavy work is subprocesses.
- No type-checker at runtime (we use `typing` annotations for tooling only).

---

## 2. Package Manager: None (stdlib only)

**Decision:** No package manager for application code. Optional `pyproject.toml` for metadata only.

**Why:** No dependencies to manage. The spec's core constraint is RAM; each package is a RAM + disk + startup cost.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| pip/venv | Adds virtualenv overhead (~50 MB), but no benefit with zero deps |
| poetry/uv | Overkill for stdlib-only |

**Trade-offs:** No dependency pinning needed; simpler CI. Accepted.

---

## 3. Database: SQLite (WAL mode) + FTS5

**Decision:** SQLite 3 with WAL journal mode, `synchronous=NORMAL`, FTS5 virtual tables for memory search. Single database file `sparrow.db`.

**Why:**
- FTS5 BM25 retrieval: ~68 ms at 100k rows, zero resident RAM (spec §7.4) [M5][M16].
- Single-file, zero-daemon, crash-safe, WAL allows concurrent readers with single writer (spec §6.0).
- FTS5 with `unicode61` tokenizer handles the multilingual profile needs.
- No server process = ~0 RAM footprint beyond page cache.
- Triggers keep FTS index in sync automatically.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| Chroma/Qdrant vector DB | 300–700 MB RAM (spec §6.12, research §6) — violates budget |
| PostgreSQL/MySQL | Server process, ~100 MB+, violates offline/efficiency |
| Redis | In-memory only, no persistence story for long-term memory |
| SQLite + sqlite-vec | Deferred to v0.5 as optional semantic tier (spec §7.4) — keep FTS5 as always-on |

**Trade-offs:**
- BM25 keyword matching, not semantic — accepted per spec §7.4 (self-consistent memory text).
- Single-writer limitation — accepted (async writes never block the conversation).

---

## 4. Configuration System: TOML + Environment Overrides

**Decision:** `sparrow.toml` (TOML via stdlib `tomllib`) with 12-factor env overrides (`SPARROW_CONFIG`, `SPARROW_MODEL`, `SPARROW_ENDPOINT`, `SPARROW_DB`). Dataclass-typed config objects with `validate()`.

**Why:**
- TOML is the modern standard, readable, diffable (spec §6.9: "versioned, diffable files").
- `tomllib` in stdlib = zero deps.
- Env overrides allow systemd/cron context differences (nightly job model, paths).
- Typed dataclasses give static analysis and catch typos at boot.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| YAML | Requires PyYAML (dependency); error-prone whitespace semantics |
| JSON | No comments, less human-editable for non-developers |
| INI/ConfigParser | No nested structure for brain/memory/logging sections |
| Env-only | Loses file-based versioning/diffability (spec §6.9) |

**Trade-offs:** TOML is stricter than YAML — accepted (catch errors early at boot).

---

## 5. Logging System: Structured JSONL + Rotation

**Decision:** `SparrowLogger` — JSONL lines with `event` field, size-bounded rotation (default 5 MB × 3 backups), thread-safe, timing helper. No network sink.

**Why:**
- JSONL is machine-parseable for benchmarks and crash replay (spec §6.10, §6.11).
- Local-only, no exfiltration (privacy first, spec §3.2).
- Never logs raw prompts/tokens by default (spec §6.10, R12).
- Timings feed the Benchmarking module directly.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| Python logging module | Formatting limitations for structured JSON; heavier than needed |
| systemd-journal | Ties to systemd; harder to ship standalone |
| OpenTelemetry | Massive dependency, far beyond 4 GB scope |

**Trade-offs:** Rotation logic hand-rolled (~30 lines) — accepted; simple and testable.

---

## 6. Testing Framework: Python `unittest` (stdlib)

**Decision:** `unittest` with stdlib-only. Test layout mirrors package (`tests/test_store.py`, etc.).

**Why:**
- Zero dependencies (spec constraint).
- Works with `python -m unittest discover tests/`.
- Sufficient for v0.1 scope (unit tests, mock Brain via `unittest.mock`).
- Integration tests spawn the real CLI against Ollama when available.

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| pytest | 3 MB install + plugin ecosystem — small but violates zero-dep goal; no added value for this scope |
| Hypothesis | Property testing valuable later — defer to v1.0 if needed |

**Trade-offs:** Less ergonomic assertions, no parametrize — accepted.

---

## 7. Benchmark Framework: Custom Harness (stdlib)

**Decision:** Hand-rolled `benchmark.py` (RSS sampling via `/proc`, timing via `time.monotonic`, output as Markdown tables). No third-party framework.

**Why:**
- Benchmarks are product features (spec §6.11): they measure *resident RSS* (spec §6.11 note re: LM Studio regression), token latency, model load time — all simple stdlib measurements.
- Markdown output goes directly into `benchmarks/results/` for the regression history.
- Avoids 100 MB+ frameworks (e.g., `psutil` is fine but optional; `/proc` suffices).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| psutil | Single small dep — revisit if /proc parsing gets unwieldy |
| hyperfine | External binary, no Python integration |

**Trade-offs:** Manual `/proc` parsing (~40 lines) — accepted.

---

## 8. Voice Stack: Vosk + whisper.cpp + Piper (all subprocess)

**Decision:** Vosk (wake-word + short commands, always-on ~300 MB) → whisper.cpp `base` (on-demand transcription, ~390 MB transient) → Piper (TTS, ~75 MB transient). All invoked as subprocesses; on-demand model lifecycle (load→use→unload).

**Why:**
- Lowest-RAM voice pipeline in the research (spec §9.3, research §6): peak ~500 MB transient, ~300 MB steady.
- Two-stage STT keeps always-on footprint small (Vosk) while whisper handles accuracy on demand.
- Subprocess isolation: a voice crash never takes down the controller.
- Piper streams TTS sentence-by-sentence for first-audio <300 ms (spec §9.2).
- Push-to-talk hotkey is the zero-RAM fallback (spec §9.2).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| faster-whisper (Python) | 852 MB+ and Python in-process; violates RAM (research §6) |
| whisper small+ | 1.5 GB+ — impossible |
| Kokoro ONNX | +400 MB quality tier — deferred to v2.0 (spec §9.2, Q7) |
| Cloud STT/TTS | Violates offline-first (spec §3.1) |

**Trade-offs:** Vosk WER ~18% (research §9.5) — accepted; PTT fallback + whisper re-transcription.
Vosk/whisper/Piper are **binary dependencies** (not pip packages) — they arrive with v0.5.

---

## 9. LLM Runtime: llama-server (or Ollama) over OpenAI-compatible HTTP

**Decision:** The model server is a separate process speaking OpenAI-compatible HTTP. Ollama (installed, running, `qwen2.5:3b-instruct`) for v0.1; llama-server as the tuned alternative for later releases. The `Brain` client is runtime-agnostic.

**Why:**
- Universal ecosystem glue (research §2.1, spec §6.0): any OpenAI-compatible server works.
- Separate process = RAM isolation; controller can be replaced without touching the model.
- Ollama tracks llama.cpp with a small lag but is zero-config; llama-server offers `--flash-attn`, `--cache-ram 0`, prefix caching (spec §6.1).
- Model swap (1.7B ↔ 3B) is a config change (S11).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| AirLLM (per-token disk streaming) | 0.07–2 tok/s; fatal for interactive use (spec §4.2, research §4) |
| llama-cpp-python (in-process) | Binds Python to model lifecycle; RAM coupling; breaks isolation |
| LM Studio | 16 GB min Linux; Electron tax (research §3.1) |
| In-process PyTorch/HF | 1–2 GB torch overhead (research §4.4) |

**Trade-offs:** HTTP serialization overhead per call (~1-2 ms) — negligible vs 3-6 tok/s generation.

---

## 10. Memory Storage: SQLite FTS5 (primary) + Profiles (markdown) + Episodic Log

**Decision:** Layered memory per spec §7.2:
- **Semantic:** SQLite FTS5 (always-on, BM25)
- **Episodic:** SQLite `episodes` table (consolidation source)
- **Conversation log:** SQLite `conversation_log` table
- **User profile:** `memory/profiles/<user>.md` (markdown, pinned in system prompt, <600 tokens)
- **Procedural:** markdown skills/runbooks (v0.2+)

**Why:**
- FTS5 = zero RAM, ~68 ms at 100k (spec §7.4) [M5][M16].
- Memory is data, not model state (spec §7.7) — the model never holds memory.
- Profiles in markdown: git-diffable, human-editable, pinnable (spec §7.2).
- Decay + archive, never delete (spec §7.3) — Ebbinghaus formula implemented in `retrieval.py`.
- sqlite-vec deferred to v0.5 as optional flag-gated tier (spec §7.4).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| Chroma/Qdrant | 300–700 MB (spec §6.12) |
| Mem0 stack / Letta | Cloud backend + Postgres; "adopt the design, not the stack" (spec §7.1) |
| Vector-only | Time-blind recall fails (Smara failure mode, spec §7.3) |

**Trade-offs:** BM25 keyword limits for paraphrased queries — accepted; fusion + decay + nightly consolidation compensate (spec §7.3–7.6).

---

## 11. Agent Architecture: Single-Agent State Machine (no framework)

**Decision:** Hand-rolled planner as a pure state machine (router → plan-ahead → bounded ReAct ≤6 steps → final response). No agent framework.

**Why:**
- LangGraph/LangChain baselines: 150–600 MB (research §6, V27) — exceeds budget.
- Token economy: hard budgets enforced by the state machine, not the model (spec §8.3).
- Full control over context truncation, step limits, and refusal paths.
- Small, testable, replaceable (spec §6.2).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| LangGraph | 150–600 MB baseline RAM; <5% latency value (research §6) |
| CrewAI (multi-agent) | 2–3× token burn; multiple resident models impossible (research §6) |
| OpenAI Agents SDK | Cloud-oriented, Python deps |

**Trade-offs:** Hand-rolled planner requires careful testing — accepted; the state machine is the v0.2 deliverable.

---

## 12. Sandboxing: bubblewrap (optional) + allowlists (always)

**Decision:** deny→ask→allow permission engine with command allowlists as the default safety layer; bubblewrap user-namespace wrapper only for risky commands (subprocess, no daemon). No Docker anywhere.

**Why:**
- Sandboxes cost RAM you can't spare (research §6): Docker ≈ 500 MB+ tax.
- Permission engine is deterministic, <10 ms, no LLM judgment (spec §6.8).
- Bubblewrap: no daemon, ~0 steady RAM (spec §6.8).
- OpenHands' Docker default is explicitly rejected (spec §6.8).

**Alternatives:**
| Option | Rejected because |
|--------|-----------------|
| Docker | 500 MB+ RAM/disk; daemon; violates budget (research §6) |
| Firejail | Heavier, less flexible for read-only tools |
| Full sandbox (every tool) | Overkill for allowlisted read-only tools |

**Trade-offs:** Allowlists can't cover every command — accepted; unknown commands route to ASK/REFUSE.

---

## Summary Table

| Concern | Decision | Spec Ref |
|---------|----------|----------|
| Language | Python 3.12+ stdlib-only | §6 |
| Package manager | None | §6 |
| Database | SQLite WAL + FTS5 | §7.2 |
| Config | TOML + env overrides | §6.9 |
| Logging | JSONL + rotation | §6.10 |
| Testing | unittest (stdlib) | §11 |
| Benchmark | Custom harness | §6.11 |
| Voice | Vosk + whisper.cpp + Piper | §9 |
| LLM runtime | llama-server/Ollama (OpenAI HTTP) | §6.1 |
| Memory storage | SQLite FTS5 + markdown profiles | §7.2 |
| Agent | Hand-rolled state machine | §8 |
| Sandbox | Allowlists + bubblewrap | §6.8 |