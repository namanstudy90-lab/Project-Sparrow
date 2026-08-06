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