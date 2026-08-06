# Dependency Analysis — Project Sparrow

**Version:** 1.0 · **Date:** 2026-08-06  
**Goal:** Every dependency listed with purpose, RAM/CPU/startup impact, license, maintenance status, and better alternatives. Sparrow stays as lightweight as possible.

---

## Guiding Principle

Every dependency is a **cost**: RAM (resident or transient), CPU (startup + steady), disk, startup latency, license risk, supply-chain risk, maintenance burden. The spec's hard budget is ~3.8 GB peak, ~1.3–1.5 GB idle. **Nothing loads unless it earns its memory** (spec §3.3).

**Current state: v0.1 has ZERO external Python dependencies. All Python = stdlib.**

---

## A. Application Dependencies (Python)

| # | Dependency | Version | Purpose | RAM | CPU | Startup | License | Maintained | Status |
|---|---|---|---|---|---|---|---|---|---|
| A1 | Python 3.12+ | 3.12.3 | Runtime | ~30–60 MB | ~0 steady | ~50 ms | PSF | ✅ Active | ✅ Required |
| A2 | sqlite3 (stdlib) | 3.45+ | Database + FTS5 | ~10–30 MB page cache | ~0 steady | ~10 ms | Public Domain | ✅ Active | ✅ Required |
| A3 | tomllib (stdlib) | 3.11+ | TOML config | ~0 | ~0 | <1 ms | PSF | ✅ Active | ✅ Required |
| A4 | urllib (stdlib) | 3.12 | OpenAI-compatible HTTP | ~0 | ~0 | <1 ms | PSF | ✅ Active | ✅ Required |
| A5 | json (stdlib) | 3.12 | Serialization | ~0 | ~0 | <1 ms | PSF | ✅ Active | ✅ Required |
| A6 | unittest (stdlib) | 3.12 | Tests | ~0 (test only) | ~0 | ~100 ms | PSF | ✅ Active | ✅ Required |

**No pip packages. Nothing to install. Zero supply-chain risk.**

---

## B. System Dependencies (Runtime Binaries)

| # | Dependency | Version | Purpose | RAM (steady) | RAM (transient) | CPU | Startup | License | Maintained | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 | Ollama (or llama-server) | 0.5+ | Model server (OpenAI-compatible HTTP) | ~150 MB | +2.3–2.6 GB (3B Q4 resident) | 1 core ~100% during inference | ~1 s (already running) | MIT | ✅ Active | ✅ v0.1 |
| B2 | SQLite (system) | 3.45+ | Database engine | — | — | ~0 | ~0 | Public Domain | ✅ Active | ✅ (stdlib binds) |
| B3 | Qwen2.5-3B-instruct GGUF Q4_K_M | 1.9 GB disk | Brain model | 0 (mmap) | ~2.0–2.3 GB | heavy during generation | ~5 s load | Apache 2.0 (Qwen) | ✅ Active | ✅ v0.1 |
| B4 | Vosk (small) | 0.3.45+ | Wake-word + short commands | ~300 MB | ~300 MB | ~0.1% idle, spikes on audio | ~0.5 s | Apache 2.0 | ✅ Active | 🔄 v0.5 |
| B5 | whisper.cpp (base) | 1.7+ | STT transcription | 0 (on-demand) | ~390 MB | heavy ~5 s for 30 words | ~1 s | MIT | ✅ Active | 🔄 v0.5 |
| B6 | Piper (medium) | 1.2+ | TTS synthesis | 0 (on-demand) | ~75 MB | light-medium | ~0.5 s | MIT | ✅ Active | 🔄 v0.5 |
| B7 | bubblewrap | 0.8+ | Sandbox for risky commands | 0 (no daemon) | ~5 MB per invocation | ~0 | ~50 ms | LGPL-2.1 | ✅ Active | 🔄 v0.2 |
| B8 | cron / systemd user timer | — | Nightly consolidation trigger | ~0 | ~0 | ~0 | ~0 | GPL | ✅ Active | 🔄 v0.5 |

**B1-B3 are the only v0.1 dependencies. B4-B8 arrive with their milestones.**

---

## C. Optional / Deferred Dependencies

| # | Dependency | Purpose | RAM Cost | Deferred Until | Why Deferred |
|---|---|---|---|---|---|
| C1 | sqlite-vec | Semantic vector tier | ~37 MB resident (int8) | v0.5 | FTS5 covers 85% of recall needs; semantic tier needs on-device verify (spec Q4) |
| C2 | int8 embedding model (e.g., bge-small int8) | Embeddings for C1 | ~23–37 MB | v0.5 | Same as C1 |
| C3 | Kokoro ONNX | Quality TTS tier | +~400 MB | v2.0 | S5 must be met + quality delta ≥ threshold (spec Q7) |
| C4 | MCP client lib | Third-party tool bridge | ~20–50 MB (Python) | v1.0 | Ecosystem standard arrives after core stable |
| C5 | Jinja2 | Prompt templating | ~1–2 MB | v0.2 | Hand-rolled f-strings sufficient for v0.1; revisit if prompt complexity grows |
| C6 | psutil | RSS sampling | ~2 MB | v0.1 optional | `/proc` parsing suffices; psutil only if maintainability wins |
| C7 | openvino runtime | Model backend | +~100 MB | research only | Unproven at 2-core Ice Lake (research §8) |

---

## D. Anti-Dependencies (Explicitly Excluded)

These were researched, costed, and **rejected** — documented so future engineers don't reintroduce them without evidence.

| # | Dependency | RAM/CPU Cost | Rejected Because | Evidence |
|---|---|---|---|---|
| D1 | AirLLM (PyTorch runtime) | 1–2 GB torch + per-token disk streaming | 0.07–2 tok/s; fatal latency; SSD wear | research-report §4 |
| D2 | Electron/Chromium UI | 120–500 MB | UI tax on a machine where RAM is the product | research-report §3.1 |
| D3 | Docker (any) | ~500 MB+ daemon + images | OpenHands' own SDK paper documents resource exhaustion | spec §6.8 |
| D4 | Chroma/Qdrant/Milvus vector DB | 300–700 MB | sqlite-vec does it in ~37 MB | spec §6.12 |
| D5 | LangGraph/LangChain | 150–600 MB baseline | State machine does it in ~30 MB | research-report §6 |
| D6 | Mem0/Letta stacks | Server + Postgres | "Adopt the design, not the stack" | spec §7.1 |
| D7 | faster-whisper (Python) | 852 MB+ | whisper.cpp does it in ~390 MB | research-report §6 |
| D8 | LM Studio | 400–600 MB idle, 16 GB min | Above budget; Electron | research-report §3.1 |
| D9 | Multi-agent frameworks (CrewAI etc.) | 2–3× token burn | Impossible RAM; token economy | research-report §6 |
| D10 | Speculative decoding | Extra RAM, no benefit | 1.48× *slower* on CPU at 4B (only CPU test) | spec §13 R10 |

---

## E. License Audit

| Dependency | License | Risk |
|---|---|---|
| Python stdlib | PSF-2.0 | ✅ Permissive |
| SQLite | Public Domain | ✅ Zero |
| Ollama | MIT | ✅ Permissive |
| llama.cpp | MIT | ✅ Permissive |
| Qwen2.5 models | Apache 2.0 (Qwen license) | ✅ Permissive, requires attribution notice |
| Vosk | Apache 2.0 | ✅ Permissive |
| whisper.cpp | MIT | ✅ Permissive |
| Piper | MIT | ✅ Permissive |
| bubblewrap | LGPL-2.1 (dynamic link) | ⚠️ Subprocess, no linking — no copyleft spread |

**All permissive. No GPL components, no copyleft in the shipped binary.**

---

## F. Supply-Chain / Maintenance Risk

| Dependency | Maintenance Health | Risk Mitigation |
|---|---|---|
| Python stdlib | ✅ Very active (PSF) | Never breaks; stdlib frozen per version |
| SQLite | ✅ Very active (SQLite consortium) | FTS5 stable for a decade |
| Ollama | ✅ Active (2024-2026) | OpenAI-compatible API = swappable to llama-server if Ollama dies |
| llama.cpp | ✅ Very active | The reference CPU runtime; community-critical |
| Vosk | ⚠️ Moderate (Alpha Cephei, smaller team) | Isolated in subprocess; PTT fallback |
| whisper.cpp | ✅ Very active (Gerganov) | Isolated in subprocess |
| Piper | ✅ Active (RHVoice successor) | Isolated in subprocess |
| bubblewrap | ✅ Active (freedesktop) | Optional; allowlist-only mode if absent |

**Isolation strategy:** every risky dependency (Vosk, whisper, Piper) runs as a subprocess. If it dies or becomes unmaintained, Sparrow continues with degraded features (text-only, PTT-only), never a crash.

---

## G. Startup Impact Analysis (S3: cold < 15 s)

| Dependency | Load Time | Notes |
|---|---|---|
| Python interpreter | ~50 ms | Negligible |
| Config load | <5 ms | tomllib |
| DB open (WAL) | ~10 ms | Single file |
| Ollama (already running) | ~1 s (if not, ~2 s daemon) | systemd service |
| Model load (3B Q4, mmap, NVMe) | ~5 s | Cold cache; ~2 s warm |
| **Total cold start** | **~6 s** | **Under 15 s target (S3) ✅** |
| **Warm relaunch** | **~2 s** | Model already cached in page cache ✅ |

---

## H. Total RAM Impact Summary

| State | RAM |
|---|---|
| Idle (model unloaded, voice off) | ~1.3–1.5 GB |
| Chat active (3B resident) | ~3.5–3.8 GB |
| Voice active (Vosk + whisper + Brain) | ~3.8–4.0 GB peak |
| **Budget ceiling** | **4.0 GB (hard)** |

---

## I. Conclusion

Sparrow's v0.1 has **zero pip dependencies** and **two runtime dependencies** (Ollama + SQLite + model file). The design isolates all heavy/risky components as subprocesses behind narrow interfaces. Every future dependency must pass this cost-benefit analysis before inclusion, and this document is the gatekeeper.