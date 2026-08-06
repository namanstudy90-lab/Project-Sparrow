# Coding Standards — Project Sparrow

**Version:** 1.0 · **Date:** 2026-08-06  
**Scope:** All code, tests, docs, and benchmarks in `4GB-AI/`

---

## 1. Folder Conventions

```
4GB-AI/
├── benchmarks/          # Measured results + harness scripts
│   ├── system_profile.md
│   └── results/         # Every run output (Markdown, timestamped)
├── docs/                # All documentation (spec, decisions, standards)
├── memory/              # RUNTIME DATA (gitignored): profiles/, *.db, exports
├── sparrow/             # Python package
│   ├── memory/          # Memory subsystem (subpackage)
│   ├── planner/         # (v0.2) state machine, router
│   ├── tools/           # (v0.2) registry, executors
│   ├── safety/          # (v0.2) permissions, sandbox
│   ├── voice/           # (v0.5) stt, tts, wake
│   └── learning/        # (v0.5) consolidation
├── tests/               # Unit tests mirroring sparrow/ structure
└── journal.md           # Project rules
```

**Rules:**
- Code lives under `sparrow/`; docs under `docs/`; measurements under `benchmarks/`.
- Runtime data (DB, profiles, logs) lives under `memory/` and is **gitignored**.
- Each module is a package (directory with `__init__.py`), even if small — it will grow.

---

## 2. Naming Conventions

| Item | Convention | Example |
|---|---|---|
| Modules | snake_case | `retrieval.py` |
| Classes | PascalCase | `MemoryStore` |
| Functions/methods | snake_case | `decay_strength` |
| Constants | UPPER_SNAKE | `SCHEMA`, `DEFAULT_PERSONA` |
| Private helpers | `_leading_underscore` | `_fts_query` |
| Type annotations | `from __future__ import annotations` + full annotations | `def f(x: int) -> str` |
| Dataclasses | PascalCase, module-level | `MemoryHit` |
| Config fields | snake_case, matching TOML keys | `candidate_k` |
| Env vars | `SPARROW_` prefix | `SPARROW_MODEL` |
| Tests | `test_<module>.py` | `test_store.py` |

**Naming rule:** a module name is the thing it does; if you can't name it in 2 words, split it.

---

## 3. Documentation Rules

**Every file** (module, doc, benchmark, config) gets:
- Docstring: purpose, one responsibility (spec §6), key inputs/outputs.
- Header comment for docs: **Version · Date · Status**.
- Evidence markers in docs: `[OFFICIAL]`, `[PAPER]`, `[COMMUNITY]`, `[REASONING]`, `[SYS]` (spec header).
- Changelog entries in `journal.md` for every behavioral change.

**What to document:**
- Public API (class/functions) — docstrings describe behavior, not implementation.
- Config tunables — in `sparrow.toml` comments + `config.py` dataclass defaults.
- Deviations from spec — **mandatory** in journal + this doc's appendix.
- Benchmarks — input, method, output file, environment (date, CPU, RAM state).

**What NOT to document:**
- Internal helper mechanics (in code comments — avoid noise).
- Personal preferences.

---

## 4. Error Handling

**Principle:** never crash the user's conversation; degrade gracefully with a log.

| Rule | Example |
|---|---|
| Validate inputs at boundaries (CLI, HTTP, DB) | `Config.validate()` at boot |
| Wrap external calls (network, subprocess) in try/except with typed errors | `BrainError`, `StoreError` |
| Log `event` + structured fields on every error | `logger.error("brain.error", error=str(e))` |
| User-facing errors: one line, actionable | `error: model server not reachable` |
| Never swallow errors silently | If caught, log first |
| Never let a memory write block the conversation | writes are async (spec §7.5) |
| Recoverable vs fatal: only config corruption is fatal at boot | — |

**Error taxonomy (v0.1):**
- `BrainError` — model server unreachable / malformed response / stream failure
- `ValueError` — config validation (from `Config.validate()`)
- `FileNotFoundError` — explicit config path missing (from `Config.load()`)
- SQLite errors — wrap in `MemoryError`-style typed exceptions if propagated (v0.2)

---

## 5. Logging

**Use the `SparrowLogger` only** (`sparrow/logging_.py`), never `print` or raw `logging` for system events.

| Rule | Example |
|---|---|
| Structured JSONL: `event` field first, then fields | `logger.info("session.start", session_id=...)` |
| Log events, not text | `logger.timing("brain.chat", seconds, model=...)` |
| **Never log raw prompts/tokens** (privacy, R12) | Verbose mode is opt-in only |
| Timings on every operation that matters | `logger.timing("cli.turn", elapsed)` |
| Rotation is automatic (default 5 MB × 3) | — |
| Log level from config | `INFO` default; `DEBUG` for verbose |

**Event naming convention:** `domain.verb` — `session.start`, `cli.turn`, `brain.chat`, `memory.retrieve`.

---

## 6. Testing Strategy

**Framework:** stdlib `unittest`. Run: `python -m unittest discover -s tests`.

| Layer | What | Where |
|---|---|---|
| Unit | Pure logic (decay math, fusion, extract, config validate) | `tests/test_retrieval.py` etc. |
| Unit | Store CRUD (real SQLite, tmp dir) | `tests/test_store.py` |
| Integration | Brain client against a **mock** server (stdlib `unittest.mock` or `http.server`) | `tests/test_brain.py` |
| Integration | CLI one-shot against live Ollama (skipped if unreachable) | `tests/test_cli.py` |
| E2E | Full chat turn (optional, gated) | `tests/test_e2e.py` |

**Rules:**
- Tests use temp dirs for DB/logs — never touch real user data.
- Each test is hermetic; no shared state between tests.
- Mock the model server; never require Ollama for the default suite.
- Benchmarks are NOT tests — they measure; tests verify.
- Coverage target: ≥ 80% on `sparrow/` pure-logic modules.

---

## 7. Benchmark Strategy

**Tool:** `sparrow/benchmark.py` (stdlib) + scripts in `benchmarks/`.

| Rule | Example |
|---|---|
| Measure **resident RSS**, not UI-reported memory | `/proc/<pid>/status` VmRSS |
| Always record environment: date, kernel, RAM state, governor, temps | Header block in output |
| Output Markdown to `benchmarks/results/<name>-<date>.md` | `latency-2026-08-07.md` |
| Compare against the **previous run**, not just thresholds | Diff section |
| Every optimization claim cites a benchmark file | — |
| Thresholds from spec §5 (S-criteria); regressions block release | — |

**Canonical suites (spec §11):** soak, startup, latency, memory-recall, tool, quality, voice, disk, swap.

---

## 8. Git Workflow

| Rule | Value |
|---|---|
| Branch | `master` (solo project) |
| Commit granularity | One logical unit per commit |
| Commit messages | Imperative, concise: "add fusion retrieval" |
| Never commit secrets | `.env`, tokens, keys |
| Gitignore | `memory/` runtime data, `__pycache__/`, `*.pyc`, `.benchmarks/` tmp |
| Tag releases | `v0.1.0`, `v0.2.0`, ... |
| Docs changes | Commit with the code they describe |

---

## 9. Performance Discipline (spec §3.3)

| Rule | Why |
|---|---|
| No `import` of a module you don't use at that moment | Python imports = startup RAM |
| No eager loading of optional components (voice, vector) | Lazy/on-demand per spec |
| No global mutable state | Traceability |
| Prefer tuple/dataclass over dict for hot paths | RAM + clarity |
| No unbounded caches | Bounded ring buffers only |
| SQLite: WAL + prepared statements; one writer | Spec §6.0 |
| No `os.system`/shell strings — use `subprocess` with lists | Injection safety |
| Every algorithm with a loop over user data has a comment with its cost | Retrieval ≤ 150 ms |

---

## 10. Code Review Checklist (for self-review before commit)

- [ ] Module has one responsibility (spec §6)
- [ ] Public API documented in docstrings
- [ ] Type annotations on all public signatures
- [ ] No `print()` for events — use `SparrowLogger`
- [ ] No raw prompt/token logging
- [ ] External calls wrapped in typed errors
- [ ] Tests added/updated; suite green
- [ ] If behavior changed: journal entry + (if relevant) benchmark file
- [ ] No new dependencies without updating `docs/dependency-analysis.md`
- [ ] Git: no secrets, no runtime data, clear message

---

## 11. Appendix: Spec Deviations (live log)

| Date | Deviation | Reason | Evidence |
|---|---|---|---|
| 2026-08-06 | Rule-based extraction in v0.1 instead of LLM extraction call | LLM call per turn doubles latency on 2-core; rule-based covers v0.1 scope | `extract.py`, spec §7.5 deferred to v0.5 |

(Every deviation added here with a benchmark or measurement showing why the change wins — per spec §16.)