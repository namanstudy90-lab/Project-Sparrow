# Project Sparrow — Research Report: Building the Best Possible Offline AI Assistant on 4 GB RAM

**Date:** 2026-08-05 · **Target hardware (measured):** HP 15-da3xxx, Intel Core i3-1005G1 (2C/4T, Ice Lake, AVX2+AVX512+VNNI+VAES, 3.4 GHz turbo), 3.6 GiB RAM, NVMe system disk — see `benchmarks/system_profile.md`.

**Method:** Five parallel research passes were executed and each produced a fully-sourced brief (saved in `docs/`): `assistants-research-brief.md` (9 projects), `memory-research-brief.md`, `llm-optimization-research-brief.md`, `voice-tools-planning-brief.md`, and `airllm-research-brief.md` (mandatory deep-dive, source-code verified). This report synthesizes those briefs, cross-compares them, challenges assumptions, and states evidence and confidence for every major recommendation. Every claim carries a source; the master bibliography (Section 12) and per-brief bibliographies provide URLs and reliability ratings. Community/Reddit material is marked as such and treated as anecdote, not proof.

---

## 1. Executive Summary

**Sparrow's single most important finding: capability on 4 GB comes from system design, not model size.** Every research thread converges on the same conclusion — the memory layer is the cheapest intelligence available. Mem0 raised LoCoMo accuracy from 71.4 → 91.6 and LongMemEval from 67.8 → 93.4 purely through memory management, with no model change [M1][M14]. A decay-aware memory system beat Mem0's extraction quality by 34% vs 18% Recall@5 on LoCoMo [M18]. Meanwhile, the entire assistant ecosystem confirms that a model server (Ollama/llama.cpp) decoupled from a thin client is the only architecture that fits 4 GB, and that Electron shells, Docker sandboxes, and in-process ML loads are the classic mistakes [A14][A17][A30].

**The stack that wins on this laptop:**
- **Engine:** llama.cpp built with `GGML_NATIVE=ON` (AVX-512 + VNNI kernels) — weights resident via mmap, not streamed [L1][L6].
- **Model:** Qwen2.5-3B / Qwen3-1.7B at **Q4_K_M** (~2.0 GB / ~1.1 GB) with **q8_0 KV cache**; context 4–8k. Larger is not available: 8B Q4 (~4.9 GB) exceeds the machine [L4][L28][A4].
- **Memory:** SQLite **FTS5** as the always-on store (~68 ms queries at full scale, zero RAM) + optional sqlite-vec semantic tier (~4 ms quantized, ~37 MB total resident) + markdown profile files pinned in the system prompt + one nightly consolidation job (Ebbinghaus decay, summarization-as-forgetting). Total memory-system cost: **~100 MB** [M5][M8][M16][M24].
- **Voice:** Vosk wake-word (~300 MB) → whisper.cpp `base` on demand (~388 MB, load→unload) → Piper TTS (~75 MB). Peak ~500 MB, all offline [V1][V7][V11].
- **Agents:** single-agent, plan-ahead + bounded ReAct (≤6 steps) in a **plain state machine** — LangGraph's 150–600 MB baseline buys nothing here [V13][V27].
- **Safety:** Claude Code/OpenCode-style deny→ask→allow permission engine with command allowlists; bubblewrap only for truly risky tasks; **no Docker** [V14][V15][V16][V17].

**The AirLLM lesson (mandatory research, full analysis in §4):** AirLLM's per-token layer streaming runs 70B models on 4 GB GPUs at 0.07–2 tok/s — 10–100× below interactive thresholds, 100+ s per token in the worst cases [A1][A9][A13]. For an interactive assistant it is categorically the wrong trade. But its *principles* — weight-only quantization, KV-cache discipline, I/O-compute overlap, small-active-param MoE — are exactly Sparrow's and are all available inside llama.cpp with resident weights [A1][A2][A16].

**Expected performance on this laptop:** ~3–6 tok/s generation with a 3B Q4 (DRAM-bandwidth-bound 2-core CPU) [V4·V30]; voice pipeline adds ~2–4 s per utterance [V16]. The experience "feels smart" through memory, personalization, and tool discipline — not through a bigger model.

---

## 2. Best ideas overall (across all research)

1. **Decouple the model server from the client** — the single most transferable pattern. AnythingLLM runs its app on Raspberry Pi by pointing at a model elsewhere; OpenCode/Continue/OpenWebUI treat the model as a remote resource over OpenAI-compatible HTTP [A7][A14][A17][A20]. Sparrow: thin client + `llama-server` on localhost.
2. **Resident weights via mmap** — Ollama/llama.cpp mmap GGUF files so idle RAM for the model ≈ 0 and reloads are fast; never re-read the model per token (the AirLLM anti-pattern) [A30][L31][A1].
3. **Explicit model-lifecycle control** — Ollama `keep_alive`/`OLLAMA_MAX_LOADED_MODELS`, LM Studio JIT/TTL/auto-evict: load model only for inference, evict by policy. The most transferable memory idea in the assistant research [A32][A26][A28-inline].
4. **Memory as a layered system, not a vector database** — Letta's core/archival/recall hierarchy maps to profile/FTS5/conversation-log; Mem0's ADD-only single-call write path; fusion retrieval (BM25 + vectors + recency/importance); nightly consolidation (sleep-time compute) [M1][M11][M13][M25].
5. **Tiny task models** — OpenWebUI's official weak-hardware picks (qwen3:1b, gemma3:1b, llama3.2:3b) for titles/summaries while the chat model is bigger [A17]. Sparrow should use 1–3B for everything.
6. **Tool permission engines** — deny→ask→allow with command allowlists (Claude Code, OpenCode, LM Studio per-tool confirm dialogs) instead of full sandboxing on RAM-starved machines [V14][V15][V16].
7. **Quantization + KV-cache discipline** — Q4_K_M weights + q8_0 KV + short context is the difference between fitting and OOMing on 4 GB [L7][L8][L28].
8. **Context engineering over context stuffing** — prefix caching (`cache_prompt`), compact 95%-threshold auto-compaction (OpenCode), and plan-then-execute templates (Hermes 3) all reduce tokens — the real scarce resource on CPU [A1][A8][L26].
9. **Weight-only quantization theory** — Dettmers k-bit: 4-bit weight-only is within ±0.8% of FP16 across 35k+ experiments — the scientific basis for the entire Q4 strategy [A16].
10. **Offline realism** — a browser tool, cloud RAG, and multi-agent orchestration are all out of scope for v1; pre-downloaded corpora and deterministic local tools instead [V12].

---

## 3. Common mistakes across projects

1. **Electron/Chromium baselines** — Jan (~120–500 MB before any model), LM Studio (400–600 MB idle, 16 GB minimum officially): hundreds of MB of UI tax on a machine where RAM is the product [A25-inline][A27][A23].
2. **In-process ML loads** — OpenWebUI loads embeddings/Whisper per worker (≈500 MB each) unless offloaded [A17][A18].
3. **Pathological database defaults** — OpenWebUI's default 512-connection SQLite pool × ~64 MB page cache OOM-kills small containers; fix is `DATABASE_POOL_SIZE=8` [A17].
4. **Background inference by default** — per-keystroke autocomplete, follow-up/title generation with no kill switch [A17].
5. **Duplicate memory across processes** — Continue's client duplicated the model's VRAM (9.5 GB vs 6 GB for the same model via Ollama CLI) [A21]; LM Studio's silent ~model-size RAM allocation regression [A29].
6. **Docker as default runtime** — OpenHands: sandbox overhead + images make 4 GB machines swap (16–32 GB realistic minimum) [A13][A15-inline].
7. **Silent failure modes** — Hermes tool-template mismatches silently break tool calls; Ollama <0.5 silently drops the `tools` field [A4].
8. **Sizing fiction** — docs recommend 16 GB+ RAM as "minimum" (AnythingLLM current page, LM Studio) or omit numbers entirely (OpenHands issue #6230) [A14][A27][A15-inline].
9. **Autonomous loops without budgets** — unbounded ReAct/agent loops burn tokens and RAM; OpenHands' own SDK paper documents resource exhaustion [A13][V13].
10. **VRAM→RAM spill cliffs** — LM Studio's Gemma 3 27B spill: 1.57 vs 46.45 tok/s (30×) [A27].
11. **Overweighting graph memory** — Mem0's graph path adds +3 LLM calls per memory write; the OSS v3 removed it. Community calls it "over-engineered for most agent memory needs" [M23][M17].
12. **GPU-centric architecture assumptions** — AirLLM's per-token disk streaming and LM Studio's GPU tiers simply don't translate to CPU-only 4 GB [A1][A27].

---

## 4. AirLLM — Mandatory Deep Dive

### 4.1 How it works (source-code verified)

AirLLM runs 70B+ models on 4 GB GPUs *without quantization* by exploiting the sequential structure of transformers [A1]:

1. **One-time sharding** (`split_and_save_layers` in `utils.py`): the HF checkpoint is re-packed into one safetensors file per decoder layer (~1–2 GB each) with integrity markers; needs ~2× model size free disk during split [A3].
2. **Meta-device skeleton** (`airllm_base.py`): the full model is instantiated under `accelerate.init_empty_weights()` — metadata only, 0 bytes of memory [A2].
3. **Streaming forward hooks**: `_pre_hook` loads each module's weights disk→CPU→GPU immediately before its forward pass; `_post_hook` moves them back to meta and calls `clean_memory()` (gc + `malloc_trim` + `cuda.empty_cache`) [A2][A3].
4. **Prefetching**: a `ThreadPoolExecutor(max_workers=1)` thread reads layer N+1 while layer N computes, with pinned host memory for layers ≤2 GB ("+10% speed" per README v2.5) [A1][A2].
5. **KV cache stays resident**: the only per-token state kept on-device — context is therefore capped by leftover VRAM (practical ~512–1024 tokens on 4 GB) and `max_seq_len` defaults to 512 [A2][A11].
6. **CPU inference exists** (v2.10.1+) but the maintainer states CPU gets "memory-frugality but not the speed" [A6].
7. **MoE per-expert streaming**: only experts a token routes to are loaded [A2].

### 4.2 The fatal math for interactive use

Generation decodes **one token at a time, and AirLLM re-reads the entire model from disk for every token** (~80 shards × ~1.6 GB ≈ **130 GB of disk I/O per token** for 70B fp16) [A1][A9]. Consequences, all evidenced:

| Reality | Data | Source |
|---|---|---|
| Throughput on 4 GB VRAM | 0.5–2 tok/s typical; 10–20 s/token; worst reports ~1 token/min | [A10][A13][A14][A15] |
| M2 MacBook (70B) | 50 tokens in 12 min ≈ 0.07 tok/s | [A9] |
| llama.cpp 70B Q4 on RTX 4090 (resident) | 8–15 tok/s — 10–20× faster | [A9] |
| HDD-backed | <0.1 tok/s | [A10] |
| Interactive threshold | ≥20 tok/s; <10 "frustrating" | [A19] |
| Multi-turn/tool loops | KV growth squeezes layer budget; each agent step is a multi-minute disk thrash | [A11][A7][A10] |

llama.cpp maintainers' own retrospective: layer-by-layer swapping "is way slower than CPU inferencing or mixed GPU/CPU inferencing" [A7]. Reddit users (low reliability, community): "loads the model layer by layer which makes it incredibly slow", "not good for chatbot use cases but good for offline processing", "SSD will die really fast" [A13]. The author himself: low-end GPUs are "not very suitable for interactive scenarios like chatbots… better fit was offline work such as RAG and PDF analysis" [A20].

**Verdict: AirLLM is for batch/offline single-response workloads on tiny GPUs. It is NOT viable as the engine of an interactive assistant, and on 4 GB *system* RAM (not VRAM) even its staging model is marginal** — guides recommend 32–64 GB host RAM [A9][A10].

### 4.3 AirLLM vs llama.cpp vs Ollama

| Dimension | AirLLM | llama.cpp | Ollama |
|---|---|---|---|
| Weight residency | Disk; one layer resident at a time | mmap'd; resident after first touch | same as llama.cpp |
| Disk reads | Whole model per token | Once at load | Once at load |
| CPU-first | No (secondary) | Yes, SIMD-native | Yes (via llama.cpp) |
| Precision | FP16 native; optional 4/8-bit weight-only | Q2–Q8 GGUF | Quantized GGUF |
| Serving API | None (blocked adoption) | llama-server (OpenAI-compatible) | Built-in REST |
| KV optimization | None | Quantized KV, speculative decoding, prefix caching | Tracks llama.cpp with lag |
| Maintenance | "Development ground to a halt" (2024+) | Active | Active |
| Tok/s at same cost class | 0.07–2 (70B) | 10–100× more (weights resident) | ≈ llama.cpp −5–15% |

Sources: [A1][A7][A8][A17][A18].

### 4.4 What to adopt from AirLLM — and what to reject

**Adopt (principles that generalize):**
1. **Weight-only block-wise quantization** (Dettmers k-bit [A16]) — the same insight GGUF Q4_K_M ships; ≤~1% accuracy loss at ~4× size cut. This is Sparrow's core model strategy.
2. **KV-cache economy** — AirLLM proves KV cache is the dominant persistent per-token state; Sparrow must keep context ≤4–8k and quantize KV (q8_0) [A2][L7].
3. **Activation/state checkpointing mindset + mmap-friendly formats** — keep only what's executing, free the rest; single-file GGUF with mmap is the production version of AirLLM's sharding [A3][L31].
4. **I/O–compute overlap** — preload the next model/embedding while the current one runs; prefetch layers of big files.
5. **Small-active-parameter MoE selection** — per-expert streaming proves the router idea; run 1–3B dense or tiny-MoE models via llama.cpp so weights stay resident [A2].
6. **Budget reframe** — AirLLM's "VRAM = largest layer, not total model" maps to Sparrow's "RAM = whole model + KV + compute ≤ 4 GB" → ~1–3B at Q4 is the ceiling [A1][L4].

**Reject:**
1. **Per-token layer streaming for interactive generation** — fatal latency; the single worst idea for a chat assistant [A7][A9][A13].
2. **PyTorch/HF-transformers runtime on 4 GB** — torch+Python overhead alone eats 1–2 GB; C++ llama.cpp is the right runtime class [A2][A6].
3. **Full-precision dogma** — "no quantization" costs 100× speed; Sparrow embraces quantization from day one [A1][A16].
4. **Disk wear pattern** — per-token whole-model reads would destroy the NVMe and produce seconds-per-token even on a fast SSD [A13][A10].

**Benchmark caveat:** the README publishes no tok/s — only VRAM claims; all speed numbers come from secondary blogs/Reddit (flagged Low/Med). Several tutorial sites are AI-generated with inconsistent figures (marked Low) [A1][A15][A21][A22].

---

## 5. Recommended Architecture for Sparrow

```
┌───────────────────────────────────────────────────────────────┐
│ Thin client (TUI or lightweight native UI; NO Electron)        │
│ ─────────────────────────────────────────────────────────────  │
│ State machine: LISTEN → TRANSCRIBE → PLAN → ACT → SPEAK → LOOP │
│ - Single agent, plan-ahead + bounded ReAct (≤6 steps)          │
│ - deny→ask→allow permission engine + command allowlists        │
│ - bubblewrap only for risky commands (no Docker)               │
│ - OpenAI-compatible API to the engine (universal glue)         │
├───────────────────────────────────────────────────────────────┤
│ Memory layer (≈100 MB):                                        │
│  sparrow.db: SQLite FTS5 (primary) + sqlite-vec (optional)     │
│  profiles/*.md pinned in system prompt (Letta core-memory)     │
│  nightly job: extract → consolidate → decay → summarize        │
├───────────────────────────────────────────────────────────────┤
│ Inference: llama.cpp llama-server (or Ollama)                  │
│  Qwen2.5-3B Q4_K_M (~2.0 GB) or Qwen3-1.7B Q4_K_M (~1.1 GB)    │
│  ctx 4096–8192, KV q8_0, flash-attn, cache_prompt, threads 2/4 │
├───────────────────────────────────────────────────────────────┤
│ Voice: Vosk wake (~300 MB, always-on) → whisper.cpp base       │
│        (~388 MB, on demand) → Piper TTS (~75 MB, on demand)    │
│        4 GB budget: OS ~1.0–1.2 + model ~2.4–2.8 + voice peak  │
│        ~0.5 + memory ~0.1 → zram/swapfile as safety valve      │
└───────────────────────────────────────────────────────────────┘
```

Design decisions and their evidence:

| Decision | Rationale | Evidence |
|---|---|---|
| llama.cpp/Ollama engine, not AirLLM | Resident weights; 10–100× faster; CPU-first | §4.3 [A7][A9] |
| Qwen2.5-3B or Qwen3-1.7B at Q4_K_M | Fits 4 GB with OS+memory+KV; tool-calling verified at Q4 in edge-device harness | [L19][L18][L4] |
| q8_0 KV + ≤8k context | f16 KV at 16k = 576 MiB–1.75 GiB; q8 halves it; OOM otherwise | [L7][L8][L28] |
| SQLite FTS5 primary memory | Zero RAM, ~68 ms @100k, BM25 beats pure vectors for self-consistent memory text | [M5][M16][M19] |
| sqlite-vec optional tier | ~4 ms quantized, ~37 MB resident; 99.8% recall at int8 | [M8][M15] |
| Markdown profiles in system prompt | Letta core-memory pattern; hundreds of tokens, pinned per turn | [M11][M12] |
| Nightly consolidation + Ebbinghaus decay | Sleep-time compute; decay-aware beats extraction quality (34% vs 18% LoCoMo R@5) | [M13][M18][M24] |
| Vosk+whisper.cpp+Piper | Lowest-RAM voice pipeline (~500 MB peak) | [V1][V7][V11] |
| State machine, not LangGraph | LangGraph baseline 150–600 MB + 50–200 MB/exec; <5% latency value not needed | [V27][V26] |
| No multi-agent | 2–3× token burn; multiple resident models impossible | [V27] |
| deny→ask→allow + bubblewrap | Sandboxes cost RAM you can't spare; confirmations cost seconds you can | [V14][V15][V16][V17] |

---

## 6. Lightweight alternatives (for every subsystem)

| Subsystem | Heavier option (rejected) | Lightweight option (adopted) | Why |
|---|---|---|---|
| Runtime | AirLLM (disk streaming), LM Studio (16 GB min) | llama.cpp server / Ollama | RAM + speed [A1][A27] |
| UI | Electron (Jan, LM Studio) | TUI / terminal / minimal native | 100–500 MB saved [A25-inline] |
| Vector DB | Chroma (400–700 MB), FAISS fp32 (153 MB) | sqlite-vec int8/binary (~37 MB) | RAM per vector [M21][M15] |
| Memory framework | Mem0 stack, Letta (server+Postgres) | FTS5 + profiles + nightly job | LLM calls per write [M1][M24] |
| Rerankers/graphs | Cross-encoder, entity graphs | BM25+vector+recency fusion | Mem0 v3 defaults rerank off [M1][M23] |
| Sandbox | Docker (OpenHands) | bubblewrap + allowlists | ~500 MB+ vs ~0 [A13][V17] |
| STT | faster-whisper (Python), whisper small+ | whisper.cpp base | 388 MB vs 852+ MB; no Python [V1][V2] |
| TTS | Kokoro ONNX (~400 MB + onnxruntime) | Piper (~75 MB) | 4.4 vs lower MOS tradeoff; RAM wins [V9][V10] |
| Agent framework | LangGraph/LangChain, CrewAI multi-agent | Hand-rolled state machine | 150–600 MB baseline [V27] |
| Model | 7–8B Q4 (~4.9 GB), Gemma-3-4B (~4.2 GB) | 1.7–3B Q4 (1.1–2.0 GB) | 4 GB ceiling [A4][L34] |
| Planning | ToT (5–100× tokens), Reflexion (3–5×) | Plan-ahead + bounded ReAct | Token economy at 3–6 t/s [V22][V23][V26] |

---

## 7. Recommended next steps

1. **Build the engine** (experiment 1): compile llama.cpp `GGML_NATIVE=ON`; `llama-bench` the AVX2 vs AVX512 paths and 3B Q4 vs 1.7B Q4; verify the ~3–6 tok/s estimate (§4.2 of voice brief). Record in `benchmarks/`.
2. **Stand up the memory loop** (experiment 2, day-1 value): SQLite FTS5 store + profile files + ADD-only extraction write path. This is 90% of the "feels smart" win [M1][M14].
3. **Measure the real envelope**: profile idle RAM of the chosen client+server+model combo against the system_profile baseline (currently 2.6 GB used with Firefox+Electron open — close them during inference; swap already at 821 MB [SYS1]).
4. **KV-cache math verification**: q8_0 KV at 4k/8k/16k on the actual hardware (theoretical: 288 MiB @16k for Qwen2.5-3B [L28]).
5. **Voice pipeline**: Vosk wake + whisper.cpp base + Piper end-to-end; measure added latency and peak RAM.
6. **Tool-safety baseline**: implement deny→ask→allow + allowlists; add bubblewrap wrapper for risky commands.
7. **Nightly consolidation job**: extract → consolidate → decay → summarize (per OpenClaw RFC hooks) [M25].
8. **BitNet experiment (low priority)**: try bitnet.cpp ternary 2B for a RAM-stretch case — only as a side experiment [L9][L10].
9. **OpenVINO test (optional)**: `-DGGML_OPENVINO=ON` build vs stock on this exact chip — unproven at 2-core Ice Lake scale, benchmark before adopting [L25].

---

## 8. Ideas requiring experimentation

- **AVX512 vs AVX2 on this specific chip** — Ice Lake downclocking is small on client but unmeasured here; the answer decides the build [L12][L22].
- **Qwen3-1.7B (thinking-block stripping) vs Qwen2.5-3B (no thinking)** as the daily driver — token economy vs capability [L18][L19].
- **Speculative decoding negative result** — the only CPU-shaped bake-off found a 1.48× *slower* result at 4B scale; Sparrow should re-test once, then drop it [L17].
- **sqlite-vec quantized tier vs FTS5-only** — is the ~37 MB semantic tier worth it when FTS5 already covers self-consistent memory text? [M8][M15]
- **zram vs no zram** — current system has neither; swap churn already observed (821 MB used, swappiness 60) [SYS1].
- **OpenVINO backend** — official validation targets Core Ultra-class; 2-core Ice Lake unproven [L25].
- **Kokoro vs Piper** — only if voice quality becomes a product requirement [V10][V9].
- **Granite-4.0-1B as pure tool-caller** (0.9 GB, BFCL 50.2–54.8) vs Llama-3.2-3B for tool tasks [L19].
- **Thread-count tuning** — 2 vs 4 threads on this dual-core (bandwidth-bound decode) [V30].

---

## 9. Research gaps

1. **No public CPU-only benchmarks exist for the i3-1005G1 specifically**; all tok/s figures are extrapolated from bandwidth laws and nearby chips (flagged throughout) [L30][V30].
2. **AirLLM has no official tok/s figures** — only VRAM claims; speed numbers are secondary/community [A1][A15].
3. **BitNet in production for CPU-only assistants** is underdocumented beyond the papers; llama.cpp master lacks native ternary support (separate bitnet.cpp) [L8][L9].
4. **Memory-decay evidence is thin but consistent**: the decisive LoCoMo comparison is one self-reported benchmark [M18]; Ebbinghaus-derived constants are implementation-specific [M16][M17].
5. **Voice wake-word accuracy on this hardware** is unmeasured; Vosk small WER is only ~18% [V7][V8].
6. **OpenVINO on 2-core Ice Lake** — no evidence found either way [L25].
7. **Speculative decoding on CPU with tiny targets** has almost no published measurements (one negative) [L17][L21].
8. **Prompt-injection defense for local tool use** is treated operationally (allowlists) with no local benchmarks [V14][V20].

---

## 10. Open questions

1. Does an interactive assistant on 4 GB do better with a 1.7B model + long context + heavy memory, or a 3B model + 4k context? (Token economy vs raw capability.)
2. Is the 67–69 °C idle CPU temperature a cooling fault or normal for this HP chassis? (From `system_profile.md` — affects sustained inference.)
3. Should Sparrow target X11/Cinnamon desktop coexistence, or a headless session for inference bursts?
4. Is there value in a tiny MoE (Qwen2.5-MoE-A0.6B-class, ~0.7–1 GB Q4) versus dense 3B for the always-on tier? [L12]
5. When (if ever) does the machine become swap-resident for a 4B model — and is the 0.3–1 tok/s regime ever acceptable for night-batch jobs?
6. How much of the OpenCode/Claude Code coding-agent loop can transfer to a general assistant without LSP and IDE context? [A8]

---

## 11. Performance data table (from the briefs)

| Project | Idle RAM (app) | Model RAM | Startup | Offline | Source |
|---|---|---|---|---|---|
| Ollama | ~150 MB | 3B Q4 ≈ 2.4–3 GB | ~1 s load (NVMe) | ✅ | [A30-inline][V29] |
| llama.cpp server | ~0 (native) | same as Ollama | <3 s load | ✅ | [V29][V28] |
| LM Studio | 400–600 MB | same + UI | Electron | ✅ | [A27][V28] |
| Jan | 120–500 MB (Electron) | 3B needs 8 GB min per docs | — | ✅ | [A25-inline][A24] |
| AnythingLLM | ~512 MB (Node) | decoupled | — | ✅ (air-gapped) | [A14][V31] |
| OpenWebUI | 500 MB–1 GB+; ~300 MB tuned | decoupled | container-heavy | ✅ | [A17][A18][V32] |
| OpenHands | 4 GB min; 16–32 GB realistic | needs GPU/local=limited | Docker mandatory | ⚠️ | [A12][A13] |
| OpenCode | <200 MB (indicative) | decoupled | ~1 s | ✅ | [A9-inline][A10-inline] |
| Hermes Agent | 300–600 MB chat-only | 3B ≥4 GB RAM, tool-call ≥24 GB per docs | Python+server | ✅ | [A4-inline][A5] |
| AirLLM | — | 70B on 4 GB VRAM @ 0.07–2 t/s | 10–60 min first split | ✅ (batch) | [A1][A9] |

**This laptop's tokens/sec (est.):** 3B Q4 ≈ 3–6 t/s generation, ~60–120 t/s prefill (bandwidth-bound 2C/4T) [V30][L30]. Reference points: 4C/8T i3-14100 runs 8B Q4 at ~7.1 t/s [V4·V30]; 8-core CPUs ~15–20 t/s on 3B [A4].

---

## 12. Sources and Evidence

### 12.1 How evidence was handled

- **Every major conclusion cites sources with reliability ratings (High/Med/Low)** in the five briefs (`docs/*-research-brief.md`), which remain the primary evidence artifacts. This report consolidates them.
- **Community/Reddit evidence is marked** and used only as directional corroboration (e.g., AirLLM's real-world speed range), never as proof.
- **Where sources disagree** (e.g., AirLLM marketing vs community benchmarks; AnythingLLM 2 GB vs 16 GB docs): both views are presented; the weight of independent/measured evidence decided the conclusion — AirLLM is non-interactive (README admits CPU slowness + community timings converge on 0.07–2 t/s; llama.cpp maintainers concur) [A1][A6][A7][A9][A13]; AnythingLLM's 16 GB figure is for bundled local LLMs, and its decoupled-client pattern is the light one [A14].

### 12.2 Master bibliography (consolidated; full annotated versions in each brief)

**AirLLM [A1–A22]** — 22 entries. Key: AirLLM README (High), airllm_base.py source (High), utils.py/persister (High), HF blog by author (High), PyPI (High), k-bit paper arXiv:2212.09720 (High), issue #210 CPU inference (Med), llama.cpp discussions #20045 & #18758 (Med-High), Nerd Level Tech bench (Med), Starlog (Med), AISignal (Med-Low), Towards AI (Low-Med), Reddit r/LocalLLaMA ×2 (Low), Towards Deep Learning (Low-Med), DataCamp GGUF guide (Med), InsiderLLM llama.cpp vs Ollama (Med), ML Journey tok/s thresholds (Med), Progressive Robot (Low-Med), DeepWiki (Med), TL Dev Tech (Low). — Full: `docs/airllm-research-brief.md`.

**Assistants [A-9project]** — 29 + 18 inline = 47 entries. Key: Hermes 3 tech report arXiv:2408.11857 (High), Hermes-Function-Calling repo (High), Hermes Agent docs (High), OpenCode site+gist (High/Med), OpenHands runtime/docs (High), OpenHands SDK arXiv:2511.03690 (High), AnythingLLM system requirements (High; drift noted), OpenWebUI performance docs (High), OpenWebUI issue #2582 (High-community), Continue docs + issue #6609 (High), Jan repo (High), LM Studio v0.3.17 blog (High), LM Studio REST docs (High), LM Studio issue #1198 (High-community), Ollama mmap/keep_alive guides (Med-High). — Full: `docs/assistants-research-brief.md`.

**Memory [M1–M27]** — 27 entries. Key: Mem0 v3 architecture doc (High), Mem0 arXiv:2504.19413 (High), Mem0 add-memories API (High), SQLite FTS5 docs (High), sqlite-vec repo (High), MemGPT arXiv:2310.08560 (High), Letta memory blocks docs (High), Letta sleep-time compute blog (High), sqlite-vss repo (High), LanceDB docs (High), LoCoMo arXiv:2404.07990 (High), OpenClaw RFC #17711 (Med), YourMemory decay benchmark (Low-Med), Smara Ebbinghaus (Med), agent-memory repo (Med), DeepWiki mem0 (Med). — Full: `docs/memory-research-brief.md`.

**LLM optimization [L1–L30]** — ~30 entries. Key: llama.cpp speculative docs (High), quantize README (High), Qwen2.5-3B & Llama-3.2-3B configs (High), BitNet arXiv:2402.17764 (High), 1-bit infra arXiv:2410.16144 (High), bitnet.cpp ACL 2025 (High), llama.cpp issue #5761 BitNet (High), Intel CPU inference arXiv:2311.00502 (High), LLMLingua arXiv:2310.03673 (High), Qwen3 arXiv:2505.09388 (High), EdgeVox tool-calling harness (Med-High), Llama-CPU-Bench bake-off (Med), Travis Downs Ice Lake AVX512 (High), Phoronix AVX512 (High), Intel LLaMA2 whitepaper (High), OpenVINO backend doc (High), llama-server prefix-cache discussions (High), cache-ram analysis (Med), Presenc quant quality (Med). — Full: `docs/llm-optimization-research-brief.md`.

**Voice/tools/planning [V1–V32]** — 32 entries. Key: whisper.cpp README (High), faster-whisper README (High), Vosk site (High), Piper guides (Med), KittenML TTS speed issue (Med), HeyNEO Kokoro bench (Med-High), OpenHands Docker docs + SDK (High), Claude Code permissions/security docs (High), OpenCode permissions docs + issue #11831 (High), PiStack sandboxing comparison (Med), Firejail analysis (Med), Reddit r/docker (Low), MetaTool arXiv:2310.03128 (High), WildToolBench arXiv:2604.06185 (High), ReAct arXiv:2210.03629 (High), Reflexion arXiv:2303.11366 (High), Plan-and-Solve arXiv:2305.04091 (High), LLMCompiler arXiv:2312.04511 (High), AgentMarketCap framework comparison (Med), Ollama vs LM Studio RAM (Med), Ollama tuning guide (High), bandwidth notes (Med-High). — Full: `docs/voice-tools-planning-brief.md`.

**System profile (this machine)** — [SYS1] `benchmarks/system_profile.md`: Linux Mint 22.3, i3-1005G1 with full AVX512/VNNI, 3.6 GiB RAM (2.6 GiB used by desktop at baseline, 821 MB swap used), NVMe system disk, 67–69 °C CPU, no battery.

### 12.3 Source counts

| Category | Count |
|---|---|
| **Total cited entries across the 5 briefs** | **158** (22 + 27 + 47 + 30 + 32) |
| Unique after cross-brief dedup (estimate) | ~130 |
| Official sources (vendor docs/repos/READMEs, High) | ~50 |
| Research papers (arXiv/ACL, High) | 18 |
| Community sources (issues marked community, Reddit, dev.to, forums, vendor Low/Med) | ~30 |
| Medium reliability (practitioner/benchmark blogs) | ~60 |

(The briefs carry per-entry reliability ratings; High-community entries in GitHub issues are counted as community with High informational reliability.)

### 12.4 Confidence scores for major recommendations

| # | Recommendation | Confidence | Basis |
|---|---|---|---|
| 1 | llama.cpp-class resident-weights engine (not AirLLM) | **95%** | Maintainer + community convergence [A7]; measured 10–100× gap [A9] |
| 2 | Model ceiling 1–3B at Q4_K_M on this hardware | **90%** | Memory math §3 brief + fitting evidence [L4][L28][A4] |
| 3 | q8_0 KV cache, ctx ≤8k | **90%** | Deterministic KV math (f16@16k = 576 MiB–1.75 GiB) [L28] |
| 4 | Qwen2.5-3B / Qwen3-1.7B as daily drivers | **80%** | Tool-call harness at Q4; thinking-token caveat [L18][L19] |
| 5 | Skip speculative decoding on this hardware | **85%** | Only CPU-shaped test was 1.48× slower; extra RAM [L17] |
| 6 | SQLite FTS5 as primary memory store | **85%** | Zero RAM, ~68 ms, BM25 fitness for self-consistent text [M5][M16] |
| 7 | sqlite-vec semantic tier (optional, ~37 MB) | **75%** | Benchmarks at 100k scale; needs on-device verify [M8][M15] |
| 8 | Ebbinghaus decay + nightly consolidation | **75%** | One strong self-reported benchmark; consistent theory [M18][M13][M25] |
| 9 | Markdown profiles pinned in system prompt | **90%** | Letta core-memory pattern; trivial cost [M11][M12] |
| 10 | Vosk + whisper.cpp base + Piper voice stack | **80%** | Lowest-RAM combo; WER/speed figures from official+community [V1][V7][V11] |
| 11 | deny→ask→allow + allowlists; bubblewrap, no Docker | **85%** | Multi-project convergence; RAM math [V14][V15][V16][V17] |
| 12 | Single-agent state machine, no LangGraph | **85%** | Framework RAM measurements; <5% latency value [V27][V26] |
| 13 | No multi-agent on 4 GB | **90%** | 2–3× token burn; framework memory data [V27] |
| 14 | Thin client + OpenAI-compatible local API | **90%** | Universal ecosystem pattern [A7][A14][A17][A20] |
| 15 | Avoid Electron UI | **85%** | 120–500 MB UI tax vs RAM budget [A25-inline][A27] |
| 16 | zram/swap safety net | **80%** | Observed 821 MB swap usage at baseline [SYS1]; graceful degradation [L7] |
| 17 | AVX512-native build (GGML_NATIVE=ON) | **75%** | Client Ice Lake downclocking minimal [L22]; unbenchmarked on 2-core [L30] |
| 18 | OpenVINO backend | **50%** | Unproven at this shape; official targets newer silicon [L25] |
| 19 | BitNet/ternary as production path | **40%** (experiment only) | Papers strong, runtime support immature (separate fork) [L8][L9][L10] |

### 12.5 Remaining unanswered questions

See Section 10 (six open questions). The highest-priority empirical unknowns: (a) actual tok/s on this exact CPU, (b) whether the semantic vector tier earns its ~37 MB vs FTS5-only, (c) AVX512 vs AVX2 on-chip, (d) the thermal ceiling during sustained generation (67–69 °C at idle-adjacent baseline).

---

## 13. Bottom Line

Sparrow's mission — "an assistant that feels much smarter than its hardware" — is achievable, but not by running bigger models or smarter runtimes in isolation. It comes from: **(1)** the right engine discipline (llama.cpp, Q4_K_M, q8_0 KV, 3B ceiling, no streaming, no speculative decoding), **(2)** a ~100 MB layered memory system that delivers most of the "it knows me" experience (FTS5 + profiles + nightly consolidation), **(3)** a token-economical agent loop in a state machine with a strict permission model, and **(4)** the lightest possible voice path. AirLLM's lesson is accepted: **streaming large models through a small machine is a batch-workload trick, not an interactive-assistant architecture — but its optimization principles (weight-only quantization, KV economy, I/O-compute overlap) are Sparrow's foundation.**
