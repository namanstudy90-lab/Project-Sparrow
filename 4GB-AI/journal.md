# Project: 4GB AI

## Mission

Build a private, offline AI assistant that runs on a 4GB RAM laptop and feels much smarter than its hardware suggests.

## Rules

- Benchmark everything.
- Question every limitation.
- Prefer experiments over assumptions.
- Use AI as a collaborator, not a replacement for thinking.

## Changelog

### 2026-08-06 — Sprint 1: Foundation complete

- **Repository audit** — removed empty dirs (`experiments/`, `models/`, `memory/`); standardized structure.
- **8 foundation docs created** in `docs/`:
  - `architecture-review.md` — audit + spec conformance (v0.1 ~85% complete)
  - `development-roadmap.md` — milestones v0.1→v2.0 with gates, sprints, resource estimates
  - `technology-decisions.md` — 12 decisions, each with why/alternatives/trade-offs
  - `dependency-analysis.md` — full cost table; v0.1 = zero pip deps, 2 runtime deps
  - `performance-budget.md` — RAM by state; idle 1.3–1.5 GB, chat peak 3.7–3.9 GB, voice peak 3.8–4.0 GB
  - `coding-standards.md` — folder/naming/docs/error/logging/testing/benchmark rules
  - `risk-assessment.md` — 27 risks across technical/performance/security/memory with mitigations
- **Spec deviation logged:** rule-based extraction in v0.1 instead of LLM extraction call (v0.5 async path).
- **Verdict:** ready for Sprint 2 (benchmark harness + tests + first S-criterion measurements).

### 2026-08-06 — Sprint 2: Core infrastructure complete

- **v0.2.0 code** (84 tests green):
  - `events.py` — Event Bus backbone (sync by default, lazy async worker, bounded queue, handler isolation) with canonical event constants for the full flow.
  - `errors.py` — categorized taxonomy (7 categories, stable codes, recoverable flag, user_message, debug).
  - `config.py` — extended to 10 sections (brain/memory/logging/voice/planner/safety/tools/performance/experimental/modules), env overrides, boot validation.
  - `logging_.py` — structured JSONL, pre-write rotation fix, module/benchmark helpers.
  - `modules/` — Module base + Registry (replaceable) + Loader (topological, lazy); BrainModule + MemoryModule wrappers publishing bus events.
  - `benchmark/` — /proc-based metrics, 6 suites, history.jsonl with compare.
  - `cli.py` — bus-driven turn loop; `__main__.py` routes chat | benchmark.
  - `tests/` — 10 files, 84 tests.
- **First benchmark measurements** (in `benchmarks/results/history.jsonl`):
  - startup 0.20 s / 24.5 MB · idle 24.6 MB @ 0% CPU · modules 0.8/1.5 ms · memory 45/24 ms · tool 7.7 ms
  - **latency: 0.76 tok/s — FAIL vs S4 (≥3 tok/s)**; llama-server 2.0 GB with 154 MB free, 1.7 GB swapped. 3–6 tok/s assumes trimmed desktop; with Electron+Firefox open inference is swap-bound.
- **Actions filed:** trim-desktop recipe for inference, enable zram 1.5 GB, retest latency; thread/quant experiments if still <3 tok/s.
- **Docs:** `sprint2-infrastructure.md` (design + why/alternatives/trade-offs per task).