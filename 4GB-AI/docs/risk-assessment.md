# Risk Assessment — Project Sparrow

**Version:** 1.0 · **Date:** 2026-08-06  
**Basis:** `docs/sparrow-spec-v1.md` §13 (12 spec risks), `docs/research-report.md`, `benchmarks/system_profile.md`  
**Rating scale:** Likelihood (L/M/H) × Impact (L/M/H)

---

## 1. Technical Risks

| # | Risk | L | I | Description | Mitigation | Owner |
|---|---|---|---|---|---|---|
| T1 | FTS5 index divergence from memory table | M | M | Triggers keep index in sync; a bug in schema migration could desync | Trigger-based sync (done); add integrity check every benchmark run | Memory |
| T2 | urllib HTTP insufficient for streaming/Big responses | L | M | v0.1 uses non-streaming; streaming path uses naive SSE parsing | Streaming parser unit-tested with mock server; fallback non-streaming | Brain |
| T3 | TOML config drift / invalid values silently accepted | M | M | Typed dataclasses + `validate()` catch most; unknown keys silently ignored | `validate()` checks weights sum, ranges; add config dump at boot (spec §6.9) | Config |
| T4 | Subprocess management (voice/binaries) fragile | M | M | Crash in whisper/vosk/piper could orphan processes | Subprocess wrapper: timeout, kill-if-alive, exit-code logging; PTT fallback | Voice v0.5 |
| T5 | Database corruption from sudden power loss | L | M | WAL + synchronous=NORMAL protects most; power loss mid-WAL is handled by SQLite recovery | WAL mode; nightly `PRAGMA integrity_check` in benchmark suite | Memory |
| T6 | Extraction rules (v0.1) miss/duplicate facts | M | L | Rule-based extractor is regex-limited; false facts pollute memory | Hash-dedup; importance weighting; v0.5 LLM extraction replaces | Learning |
| T7 | Model-server version drift breaks OpenAI-compatible API | L | M | Ollama is evolving; llama-server swap must be drop-in | Brain uses only documented endpoints; swap test (S11) each release | Brain |

---

## 2. Performance Risks

| # | Risk | L | Impact | Description | Mitigation | Owner |
|---|---|---|---|---|---|---|
| P1 | Memory growth (leaks, KV, page cache) | M | H | OOM-kill takes down the desktop | Hard context cap (8k), q8 KV, model unload policy (10 min), soak with RSS alarms (S1) | All |
| P2 | Retrieval latency > 150 ms | L | M | Sluggish turns | FTS5 indexes; top-k/candidate-k caps; measure every release; optional sqlite-vec tier | Memory |
| P3 | Token generation too slow (< 3 tok/s) | M | H | Unusable assistant | Model choice (Qwen2.5-3B/1.7B) benchmarked at v0.1; AVX2/AVX512 build experiment (Q2); thread tuning (Q5) | Benchmark |
| P4 | Thermal throttling under sustained load | M | M | tok/s degrades mid-session | coretemp monitoring; governor test perf vs powersave; off-hours heavy jobs; log throttle events | Benchmark |
| P5 | VRAM/unified-memory sharing by iGPU steals RAM | M | M | Kernel reserves ~512 MB for iGPU by default (shared) | Check `i915.preliminary_hw_support` flags at v1.0; measure actual reserved amounts | System |
| P6 | zram/zswap absent eats 300–600 MB potential | H | L | Compressible memory inefficiency | Enable zram (1.5 GB) during v0.1 soak benchmark; measure delta | System |
| P7 | Python GIL blocking async writes | L | L | Memory writes serialize with HTTP call | Writes are fast (sub-ms); thread pool only if measured slow | Memory |

---

## 3. Security Risks

| # | Risk | L | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| S1 | Prompt injection via tool output / retrieved memory | M | H | Crafted content steers the model | • Injection guard: tool outputs scanned; instruction-like text stripped (spec §6.8) • Permission engine defaults deny | Safety (v0.2) |
| S2 | Shell injection via tool args | M | H | Subprocess with user-controlled args | Use `subprocess` with **lists** (never shell strings); schema-validate args; allowlist | Safety (v0.2) |
| S3 | Unauthorized file reads (path traversal) | M | M | Tools can read any file if args unvalidated | Path allowlist + normalization; deny by default | Safety (v0.2) |
| S4 | Model exfiltration — not applicable (offline) | — | — | No network by default | Offline-first enforced in binary (no outgoing HTTP) — see T0 | All |
| S5 | Log files contain sensitive user content (privacy) | M | M | Logs are local, but contain conversation turns by necessity | Never log raw prompts/tokens; log only metadata + timings; opt-in verbose (spec §6.10) | Logging |
| S6 | SQLite data at rest (unencrypted) | M | M | Anyone with disk access reads memory | v1.0: optional encryption at rest (spec §6.3); document threat model now | v1.0 |
| S7 | Pairing/agent auth — single-user local only | L | L | No multi-user concept in v0.1–v1.0 | Document; grant via OS permissions only | — |

---

## 4. Memory Risks

| # | Risk | L | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| M1 | Chat peak exceeds 3.8 GB measured | M | H | Swap thrash / OOM | Model swap to 1.7B; q8 KV; context 4k; measure every release (budget §5) | Benchmark |
| M2 | Voice + Brain concurrent load spikes | M | M | Voice transient + resident model > 4 GB | Serialize (spec §9.2): voice unloads before generation; watchdog on transient | Voice |
| M3 | Model resident longer than budget (keep_alive misconfig) | M | M | Idle RAM balloons to 3.5+ GB | Observer: `keep_alive` config, idle timeout watchdog | Brain |
| M4 | SQLite WAL growth unbounded | L | L | `.db-wal` file grows under heavy writes | Periodic `PRAGMA wal_checkpoint(TRUNCATE)` in nightly job | Memory |
| M5 | Page cache pressure from mmap'd weights | L | M | Other processes thrash | Ollama/llama.cpp mmap keeps weights out of cache (page-cached); verify with iostat (S10) | System |

---

## 5. Spec-Risk Cross-Reference (spec §13)

| Spec Risk | This Doc | Status |
|---|---|---|
| R1 memory growth | P1 | ✅ Covered |
| R2 slow retrieval | P2 | ✅ Covered |
| R3 voice latency | (v0.5, see roadmap) | ✅ Covered by S5 harness plan |
| R4 context overflow | P1 | ✅ Covered |
| R5 SSD wear | M5 | ✅ Covered |
| R6 tool failures | S2 / roadmap v0.2 | ✅ Covered |
| R7 hallucination | — | ✅ S8 eval (v1.0), tools-before-generation (v0.2) |
| R8 thermal | P4 | ✅ Covered |
| R9 model swap behavior | T0 | ✅ Covered |
| R10 spec-decode | — | ✅ Explicitly rejected (documented, D10) |
| R11 config drift | T3 | ✅ Covered |
| R12 privacy | S5 | ✅ Covered |

---

## 6. Risk Register Summary

| Category | Count | Top 3 (by L×impact) |
|---|---|---|
| Technical | 8 | T1 (index sync), T0 (model compat), T6+ (injection) |
| Performance | 7 | P1 (OOM), P3 (slow generation), P4 (thermal) |
| Security | 7 | S1 (injection), S2 (shell injection), S4 (data-at-rest) |
| Memory | 5 | M1 (peak), M2 (concurrency), M3 (keep_alive) |
| **Total** | **27** | **P1, P3, S1/S2** = highest risk items |

---

## 7. Top Risk Deep-Dives

### Risk P1: OOM-kill (L:M × Impact:H)
The single most destructive failure — kills the desktop, loses unsaved work.

**Mitigation layers:**
1. `memory` budget table enforced at design (100 MB cap) — done (v0.1)
2. Context cap 8k enforced by Controller (spec §8.3) — planned
3. Model unload policy: keep_alive 10 min + graceful degradation to 1.7B — planned
4. RSS alarm in soak harness (throws if > 3.8 GB) — planned (v0.1 harness)
5. Verification gate: `soak.py` green before release

**Fallback:** If it still OOMs, zram is the pressure valve (compression buys 300–600 MB).

---

## 8. Assumptions Log

If unclear, we document the assumption rather than guess (per sprint prompt).

| # | Assumption | Stated In |
|---|---|---|
| A1 | Desktop baseline ~1.0 GB when browser/Electron closed | system_profile (§summary) |
| A2 | Ollama remains the v0.1 runtime; llama-server swap is a config change | spec §6.1 |
| A3 | Quantized KV (q8_0) keeps context ≤ 8k within RAM budget | spec §6.1, Q4 |
| A4 | FTS5 BM25 handles translation-level keyword queries acceptably | spec §7.4 |
| A5 | The iGPU shared-memory reservation is typical (~512 MB — 1 GB) | system_profile |
| A6 | Voice stack subprocesses are isolated; a failure degrades only voice | spec §9.2 |

---

## 9. Review Cadence

| When | What |
|---|---|
| Every release | Re-run risk register; update L/I from measured data |
| Every benchmark run | Check P1-P4 against thresholds; file regressions |
| v0.1 → v0.2 gate | Full security risk review (first tools: new attack surface) |
| v0.2 → v0.5 gate | Voice/audio security review (mic access) |
| v1.0 | External review if possible (second engineer or self-review script) |

---

## 10. Sign-off

This register is owned by the Lead Systems Architect and reviewed at every milestone gate. New risks are added as implementation reveals them — the register is a living document, not a static list.