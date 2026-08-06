# Sprint 2 — Core Infrastructure Architecture

**Version:** 1.0 · **Date:** 2026-08-06 · **Status:** Complete
**Scope:** config, logging, benchmark framework, module loader, event bus, error handling, testing — the OS layer beneath Sparrow.

---

## 1. Configuration System (`sparrow/config.py`)

### Why this design
- **Single source of truth** (spec §6.9): every tunable for every future module lives in one diffable TOML file with typed dataclasses. No module hard-codes anything.
- **10 sections** cover the whole roadmap: `brain`, `memory`, `logging`, `voice`, `planner`, `safety`, `tools`, `performance`, `experimental`, `modules`. Adding a future feature = one dataclass, no plumbing.
- **TOML + tomllib** (stdlib, zero deps) is human-readable, commentable, diffable.
- **12-factor env overrides** (`SPARROW_MODEL`, `SPARROW_ENDPOINT`, `SPARROW_DB`, `SPARROW_LOGLEVEL`, `SPARROW_VOICE`) let cron/systemd run contexts differ without editing files.
- **Validation at boot** (`Config.validate()`) catches bad weights, out-of-range values, invalid enums before any module starts; errors are categorized `ConfigError` with stable codes.

### Alternatives considered
- **YAML** — needs PyYAML (dependency); whitespace-sensitive; rejected.
- **JSON** — no comments; hostile to human editing; rejected.
- **env-only** — loses file-based versioning/diffability; rejected.

### Trade-offs
- TOML is stricter than YAML → stricter = earlier errors; accepted.
- Unknown keys raise instead of being ignored → catches typos; accepted.

### Future scalability
Sections are additive; schema versioning + migration is a v1.0 item. Hot-reload of non-memory tunables is planned but deferred (spec §6.9).

---

## 2. Logging System (`sparrow/logging_.py`)

### Why this design
- **Structured JSONL, one object per line** — machine-parseable for benchmarks, crash replay, and history (spec §6.10, §6.11).
- **Event naming `domain.verb`** (`session.start`, `module.loaded`, `brain.chat`, `memory.stored`, `benchmark.run`, `timing`) — grep-able, filterable.
- **Covers the required events**: startup/shutdown, errors (with `code`/`category`), warnings, module load/unload (`logger.module()`), tool execution (timed via `timing`), memory operations, benchmark results (`logger.benchmark()`).
- **Size-bounded rotation** (default 5 MB × 3) with **pre-write size check** so a single line can never blow the cap; thread-safe via lock.
- **Never logs raw prompts/tokens** (privacy, R12); verbose mode is opt-in.

### Alternatives considered
- Python `logging` module — no structured output, awkward JSON; rejected.
- systemd-journal — system coupling; rejected.
- OpenTelemetry — massive; rejected.

### Trade-offs
- Hand-rolled rotation (~25 lines) vs a library — simpler, testable; accepted.
- `event` is a reserved field name (collisions merge as `event.sub`); documented.

---

## 3. Benchmark Framework (`sparrow/benchmark/`)

### Why this design
- **Measures the right things** (spec §6.11): *resident RSS* from `/proc/<pid>/status` (not UI-reported memory — the LM Studio regression lesson), CPU% from `/proc/<pid>/stat` ticks, wall times from `time.monotonic()`.
- **Six suites** map to S-criteria: `startup` (S3), `idle` (S2), `latency` (S4), `modules`, `memory`, `tool`.
- **History with comparison**: every run appends to `benchmarks/results/history.jsonl` with environment metadata (python/kernel/host); `compare` diffs the latest two runs with delta%.
- **Zero dependencies**: ~30 lines of /proc parsing replaces psutil.
- Sampler runs in a daemon thread; nothing loads unless a benchmark runs (RAM discipline).

### Alternatives considered
- psutil — one small dep; deferred until /proc parsing hurts.
- hyperfine — external binary, no Python integration; rejected.

### Trade-offs
- Sampling thread adds ~0.1% CPU only while running; accepted.
- RSS is per-process; whole-system attribution is out of scope (soak harness tracks the pipeline processes).

### First measurements (2026-08-06, commit basis)
| Suite | Result |
|---|---|
| startup (import + modules) | 0.20 s, 24.5 MB RSS |
| idle (2 s) | 24.6 MB RSS, 0.0% CPU |
| modules | brain 0.82 ms, memory 1.49 ms |
| memory (200 inserts / 50 queries) | 45.3 ms / 24.0 ms |
| tool (subprocess spawn) | 7.7 ms |
| latency (3B, live Ollama) | **0.76 tok/s — FAIL vs S4 (≥3 tok/s)** |

**Latency finding (important):** 70-token response took 91.5 s with llama-server at 2.0 GB RSS while the machine had only 154 MB available and 1.7 GB swapped. The 3–6 tok/s estimate was computed for a *trimmed desktop*; running with Electron + Firefox open makes inference swap-bound. Action: document the trim requirement (close opencode-desktop/Firefox during inference), enable zram, retest. This is exactly the "measure before tuning" loop the project rules demand.

---

## 4. Module Loader (`sparrow/modules/`)

### Why this design
- **Every future module is a class** with `name`, `version`, `dependencies`, `handle`; constructed with `(config, bus, logger)` — no globals, fully injectable, fully testable.
- **Lazy loading**: `default_registry()` imports wrappers only when a loader exists; enabled ids come from config `[modules]` — an idle Sparrow imports nothing it doesn't use (RAM discipline).
- **Topological start / reverse-order stop**: dependencies load first, unload last.
- **Replaceability (S11)**: `Registry.register(id, cls)` overwrites; a vector-backed MemoryStore or llama-server Brain drops in without touching callers.
- **Wrapped components publish events** (brain `llm.*`, memory `memory.*`) so the bus stays the backbone.
- Cycle detection (`config.module_cycle`), unknown module (`module.unknown`), failed start (`module.start_failed`) are categorized errors.

### Alternatives considered
- importlib.metadata entry points — overkill for 2 modules today; the registry gives the same extension point.
- Full plugin framework (pkg_resources) — heavy, no; v2.0 can bolt on.

### Trade-offs
- Hand-rolled dependency resolution (~30 lines) vs a graph library; accepted.
- Modules that fail to start are logged and skipped (degraded mode) rather than crashing.

---

## 5. Event Bus (`sparrow/events.py`) — highest priority

### Why this design
- **The communication backbone** (Sprint 2 Task 5, spec §6.0): modules publish/subscribe; they never call each other. The canonical flow is encoded as constants: `input.received → planning.started → memory.requested → memory.retrieved → tool.requested → tool.completed → llm.started → llm.completed → response.generated → voice.output`.
- **Synchronous by default** — in-order, zero-copy payloads (by reference) keep the interactive path single-threaded and predictable.
- **Async as opt-in** — `publish_async()` lazily starts ONE daemon worker thread, only if something actually uses it; idle Sparrow has zero extra threads. Bounded queue (256) drops newest + warns rather than blocking or growing (memory safety).
- **The bus never breaks**: handler exceptions are caught, logged with `code`/`category`, and re-published as `sparrow.error` events — an observer can react (e.g., CLI logs, future safety layer refuses).
- **Thread-safe** (RLock around handler tables); unsubscribe by token; decorator form `@bus.on(...)`.

### Alternatives considered
- asyncio-based bus — event-loop ownership conflicts with blocking HTTP + SQLite; rejected.
- zmq/redis pub/sub — process/dependency; rejected (single process).
- Direct calls everywhere — simplest but couples modules (what the task forbids).

### Trade-offs
- Sync dispatch costs a dict lookup + call per handler (~µs); negligible vs 3 tok/s.
- Queue overflow drops events (documented policy) — better than unbounded growth or blocking the producer.
- Payloads by reference = zero-copy but mutable; documented convention: handlers must not mutate payloads.

---

## 6. Error Handling (`sparrow/errors.py`)

### Why this design
- **One taxonomy**: every failure carries `category` (config/storage/network/module/timeout/tool/security/internal), stable `code`, `recoverable` flag, `user_message`, and `debug` dict.
- **Graceful failures**: `SparrowError` subclasses (`ConfigError`, `StorageError`, `NetworkError`, `ModuleError`, `TimeoutError`, `ToolError`, `SecurityError`) — typed for `except`.
- **Recovery strategy is declared, not executed**: `recoverable=True` signals the module layer to retry/degrade; the CLI maps errors to one-line user messages and continues.
- **Debug info** via `as_dict()` → logged as structured JSON (no secrets).
- `wrap()` converts unknown exceptions with context preserved (`from exc`).

### Alternatives considered
- Single generic exception — loses categorization; rejected.
- Result types (Rust-style) — verbose in Python, not idiomatic; rejected.
- Sentry-style reporting — network; violates offline-first.

### Trade-offs
- Every call site must choose a category — cost upfront, paid off in log greppability.

---

## 7. Testing (`tests/`, 84 tests)

### Strategy
- **stdlib `unittest`** only (zero deps), `python -m unittest discover -s tests`.
- **Unit**: events (sync/async/errors/races), config (defaults/file/env/validation), errors, logging (format/rotation/filters), modules (order/cycles/replaceability/idempotence), benchmark (metrics/history), store, retrieval, extract.
- **Integration**: Brain against a mock HTTP server (`ThreadingHTTPServer`); module wrappers publish correct events; real SQLite on tmp dirs.
- **Hermetic**: no network, no real user data, temp dirs everywhere; the live-Ollama latency test is a benchmark, not a unit test.

### Coverage of the 7 tasks
| Task | Tests |
|---|---|
| 1 Config | `test_config.py` (15) |
| 2 Logging | `test_logging.py` (7) |
| 3 Benchmark | `test_benchmark.py` (10) |
| 4 Modules | `test_modules.py` + `test_modules_wrappers.py` (10) |
| 5 Event Bus | `test_events.py` (13) |
| 6 Errors | `test_errors.py` (7) |
| + Sprint 1 memory/brain | `test_store.py`, `test_retrieval.py`, `test_brain.py` (22) |

---

## Repository structure changes (Sprint 2)

```
sparrow/
├── __init__.py          # v0.2.0
├── __main__.py          # routes: chat | benchmark
├── cli.py               # controller: bus-driven turn loop via modules
├── config.py            # 10 sections, env overrides, validation
├── logging_.py          # JSONL, rotation, module/benchmark helpers
├── errors.py            # NEW: categorized error taxonomy
├── events.py            # NEW: Event Bus backbone (Task 5)
├── brain.py             # unchanged (BrainError now SparrowError subclass)
├── modules/             # NEW: Module, Registry, Loader + brain/memory wrappers
├── benchmark/           # NEW: metrics.py, harness.py, history.py, __main__.py
└── memory/              # unchanged
tests/                   # NEW: 10 files, 84 tests, all green
benchmarks/results/      # NEW: history.jsonl (first runs recorded)
```

---

## Remaining work (after Sprint 2)

1. **Latency fix path**: measure with trimmed desktop + zram enabled; if still <3 tok/s, thread/quantization experiments (spec Q5), 1.7B model comparison (Q1).
2. **Soak harness** (S1): 48 h RSS sampling pipeline.
3. **v0.2 agent**: Planner state machine + router, Tool Manager + registry, Safety permission engine (spec §8) — all as bus-driven modules.
4. **Personality Engine** (prompt assembly) as a module.
5. **Config schema versioning** + migration tool.

---

## Recommended Sprint 3 objectives

1. **Planner module** — router (≤400 tok) + bounded ReAct state machine (≤6 steps) driving tools via the bus (spec §8.1, §8.3).
2. **Tool Manager module** — registry + executors (calculator, file-read, memory-search, datetime, units), tool schema validation.
3. **Safety module** — deny→ask→allow permission engine, allowlists, injection guard on tool output.
4. **Personality module** — layered system-prompt assembly with profile files.
5. **Soak harness + S1/S7 first measurements** with the trimmed-desktop recipe documented.

---

## Risks identified during implementation

| Risk | Detail | Mitigation |
|---|---|---|
| R1 | **Latency target unproven**: 0.76 tok/s measured with desktop open (swap-bound) | Trim recipe + zram before trusting S4; retest per release |
| R2 | Event bus misuse (handlers mutating shared payloads) | Documented convention; payloads frozen by convention; revisit with immutability if needed |
| R3 | Async worker thread lifetime on long idle | Worker is daemon + shutdown() join; verified in tests |
| R4 | Module start failures in production | Loader degrades (logs + skips) — CLI fails fast only on missing brain/memory |
| R5 | History.jsonl growth unbounded | Tiny (≈200 B/run); add pruning at v1.0 if needed |
| R6 | Ollama cold-load latency (≈60–90 s first call) dominates TTFT | Model keep-alive policy + preload; document warm-start requirement for S4