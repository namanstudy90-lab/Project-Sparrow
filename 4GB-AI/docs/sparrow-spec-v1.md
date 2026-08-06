# Project Sparrow — Architecture Specification v1

**Document status:** Engineering blueprint · **Author:** Lead Systems Architect (Project Sparrow) · **Date:** 2026-08-05
**Target platform:** HP 15-da3xxx, Intel Core i3-1005G1 (2C/4T, AVX2+AVX512+VNNI+VAES), 3.6 GiB RAM, NVMe system disk, Linux Mint 22.3 (X11/Cinnamon) — see `benchmarks/system_profile.md`.
**Companion documents:** `docs/research-report.md` (synthesis), `docs/*-research-brief.md` (evidence). All decisions cite these. Evidence markers: **[OFFICIAL]** = vendor/maintainer docs, **[PAPER]** = academic, **[COMMUNITY]** = community/Reddit (anecdotal, lower reliability), **[REASONING]** = engineering judgment, **[SYS]** = measured on this machine. Full source URLs and reliability ratings live in the research briefs.

**Scope rule:** this document specifies *what* Sparrow is and *how* it is built — no implementation, no code. Every module has exactly one responsibility; every module can be replaced without touching the others.

---

## 1. Mission

Sparrow exists to be **the smartest possible private, offline AI assistant that runs on a 4 GB RAM laptop** — a machine class the entire AI-assistant ecosystem currently ignores (LM Studio's Linux minimum is 16 GB **[OFFICIAL]**, OpenHands realistically needs 16–32 GB **[COMMUNITY]**).

**Why should Sparrow exist?**

- **Privacy is a product, not a feature.** Every major assistant (Copilot, ChatGPT desktop, Claude desktop) routes user data through cloud pipelines. Sparrow is air-gapped by construction — no telemetry, no servers, no data leaving the device. The AnythingLLM project documents a full air-gapped recipe; that posture is Sparrow's default, not an option **[OFFICIAL]**.
- **4 GB laptops are a huge underserved fleet** (second-hand, education, emerging markets). A capable assistant on this class is a *coverage* problem, not a toy problem.
- **The hardware is capable of more than the software admits.** The measured profile shows a CPU with full AVX-512 + VNNI + VAES (rare at this tier) and an NVMe system disk — the ingredients for ~3–6 tok/s inference and fast model loading **[SYS]**.
- **Capability on small hardware is a systems problem, proven solvable:** memory-management-only improvements moved LoCoMo accuracy 71.4→91.6 in the Mem0 work **[PAPER: Mem0 arXiv:2504.19413]**, and decay-aware memory beat raw extraction quality 34% vs 18% R@5 in an independent comparison **[COMMUNITY: YourMemory]**.

**What problem does it solve?** The central problem is *the RAM wall*: 4 GB cannot hold a resident model above ~3B Q4 plus a desktop plus a voice stack plus agent machinery. Every other project either assumes ≥8 GB (Jan, Hermes), assumes GPU spill (LM Studio), or strips the assistant down to a chat toy. Sparrow's answer: **a token-economical agent loop, a ~100 MB layered memory system, an on-demand voice stack, and a 3B-class model — engineered as one integrated system with hard RAM budgets** (see §10).

---

## 2. Vision

**Five years from now (2026→2031):**

- A user opens their 4 GB laptop (or anything with ≥4 GB) and Sparrow is there: wake it by voice or hotkey, ask anything, and it answers from *its own* memory — "you mentioned your thesis is due July 15" — with full knowledge of their files, projects, and preferences, all offline.
- The assistant **runs everything**: it plans multi-step tasks ("organize these 200 papers, extract the citations I need, draft the literature review"), executes read-only tools autonomously and mutating tools after confirmation, and refuses unsafe requests with reasons.
- **It gets smarter over time without retraining**: nightly reflection consolidates the day's conversations into durable memory; the model never changes, but *what the model sees* does. A user who corrects Sparrow once sees the correction stick.
- **Voice is first-class**: wake-word response in <1.5 s, natural interruption handling, and streaming audio — comparable in latency to a cloud assistant, verified by benchmark harnesses that run on every release.
- The system is **maintainable and replaceable**: the model, the planner, the memory store, and the voice stack are swappable interfaces. When a 2 GB-class model with better tool-calling appears (BitNet-class ternary, small MoE), it drops in via one config change. When a 1 GB-RAM mini-PC arrives, Sparrow scales down; when 16 GB machines arrive, it scales up without redesign.
- Sparrow is **a platform**: a plugin system exposes tools and skills; the OpenAI-compatible API means existing local-LLM tooling works against it.

Guiding sentence: *Sparrow should feel like a personal chief-of-staff who knows you, works offline, never forgets what you taught it, and fits in your pocket-sized computer.*

---

## 3. Design Philosophy

Every principle exists because the research identified the failure mode it prevents.

1. **Offline First.** Fully functional with no network. *Why:* the privacy value proposition (§1) and the observation that every major competitor ships cloud-adjacent defaults **[OFFICIAL: AnythingLLM air-gap docs]**. Network features must be deliberately enabled extensions, never dependencies. *Failure mode prevented:* feature-shrink the moment the user goes offline.
2. **Privacy First.** No telemetry, no analytics, no background updates that exfiltrate data; all logs local. *Why:* a personal assistant holds the most sensitive data a user has. *Failure mode prevented:* the "free but surveilled" pattern.
3. **Resource Efficiency.** Every byte of RAM and token of compute is budgeted (§10). Nothing loads unless it earns its memory. *Why:* the measured baseline shows 2.6 GB already consumed by desktop + browser before any assistant runs **[SYS]**; the hardware reality is the constraint, not an inconvenience. *Failure mode prevented:* the OpenWebUI pattern of per-worker model loads (~500 MB each) **[OFFICIAL]**.
4. **Memory before Model Size.** Sparrow's intelligence budget goes to memory and context engineering before model size. *Why:* evidence — memory-management gains exceed model-size gains at this scale (Mem0 +20 LoCoMo points with zero model change **[PAPER]**; decay-aware memory beating extraction quality **[COMMUNITY]**; memory text is small and self-consistent, so keyword search captures most recall needs **[COMMUNITY + REASONING]**). *Failure mode prevented:* the 8B-model swap-thrash trap (60 s+ latency below 8 GB RAM **[COMMUNITY: Markaicode]**).
5. **Tools before Hallucination.** When a fact can be retrieved, computed, or verified, Sparrow uses a tool rather than generating from weights. *Why:* small models hallucinate more (reasoning degrades ~3× faster than perplexity below Q4 **[COMMUNITY: Presenc]**), and tool-corrected answers are verifiable. *Failure mode prevented:* confident fabrication of file contents, times, or math.
6. **Modular Architecture.** One responsibility per module (§6); modules communicate through narrow interfaces. *Why:* the ecosystem's most maintainable projects are decoupled (OpenCode's client-server split **[OFFICIAL]**, AnythingLLM's decoupled inference **[OFFICIAL]**); the least maintainable are monoliths (OpenHands' sandbox-coupled V0→V1 refactor was forced by coupling **[PAPER: OpenHands SDK arXiv:2511.03690]**). *Failure mode prevented:* inability to swap the model server or memory store without rewriting the app.
7. **Replaceable Components.** The model, planner, memory backend, STT, TTS, and tool sandbox are interfaces, not implementations. *Why:* the field moves monthly (BitNet, small MoE, OpenVINO); locking to one runtime costs Sparrow the next two years of wins. *Failure mode prevented:* the AirLLM lesson — a runtime that cannot be swapped when the community converges elsewhere **[COMMUNITY]**.
8. **Benchmark Everything.** Every release runs the harness (§11); every optimization decision requires a measurement. *Why:* the largest documented mistakes came from unmeasured assumptions — LM Studio's silent RAM-allocation regression **[COMMUNITY: issue #1198]**, OpenHands shipping without resource docs until issue #6230 **[COMMUNITY]**, AirLLM's README promising what real hardware contradicts **[COMMUNITY]** — and "question every limitation" is in the project journal. *Failure mode prevented:* tuning by vibes on a machine where a 100 MB regression is fatal.

---

## 4. Problem Statement

| # | Problem | Evidence / context |
|---|---|---|
| P1 | **High RAM requirements everywhere** | Ecosystem minimums: LM Studio 16 GB (Linux), OpenHands 16–32 GB, Hermes tool-capable models ≥24 GB **[OFFICIAL/COMMUNITY]** |
| P2 | **Hallucination** | Small-model reasoning degrades ~3× faster than perplexity below Q4 **[COMMUNITY: Presenc]**; MetaTool: most models fail "no tool needed" detection <20% **[PAPER: MetaTool]** |
| P3 | **Poor memory** | Raw context stuffing: p95 ~17 s vs ~1.44 s with selective retrieval **[COMMUNITY: Ken Huang analysis of Mem0]** |
| P4 | **Weak personalization** | Most assistants have none offline (Ollama has zero natively **[OFFICIAL]**); Electron companions add it at prohibitive RAM cost |
| P5 | **Poor offline support** | Every strong UI (OpenWebUI, AnythingLLM desktop, Jan) carries 0.5–1 GB+ UI/RAM tax; OpenWebUI needs a multi-item env-var trim recipe for weak hardware **[OFFICIAL]** |
| P6 | **Tool integration** | Even GPT-4-class models score <15% on real-world multi-turn tool loops (WildToolBench) **[PAPER]**; small models need deterministic scaffolding |
| P7 | **Voice interaction** | Heavy stacks (faster-whisper Python, whisper small+) cost 0.8–2 GB; wake-word solutions are usually cloud |
| P8 | **Slow startup** | Ollama cold model loads: 30–90 s for 7B-class **[COMMUNITY]**; Electron UIs add seconds of their own |
| P9 | **Thermal ceiling** | Measured 67–69 °C CPU at ~15 min uptime on this chassis **[SYS]** — sustained AVX-512 load risks throttling |
| P10 | **SSD wear** | AirLLM-style per-token disk streaming is destructive ("SSD will die really fast" **[COMMUNITY]**); Sparrow must avoid pathological I/O patterns |
| P11 | **Token scarcity** | ~3–6 tok/s generation on this CPU (bandwidth-bound, 2C/4T) **[REASONING + COMMUNITY]** — any plan that wastes tokens fails |

---

## 5. Success Criteria

All measurable on the target hardware (or in the harness of §11), with the desktop in a trimmed state (heavy apps closed during inference).

| ID | Criterion | Target | How measured |
|---|---|---|---|
| S1 | Smooth on 4 GB | No OOM-kill in a 48 h mixed-usage soak; total RSS ≤ 3.8 GB at peak (voice transient ≤ 4.0 GB with zram valve) | RSS sampling of all processes every 5 s during soak |
| S2 | Idle RAM | ≤ 1.6 GB with assistant idle (model unloaded); ≤ 3.5 GB with 3B model resident | RSS of all Sparrow processes + system baseline |
| S3 | Startup | First launch → usable chat < 15 s; warm relaunch < 5 s; model load (3B Q4 from NVMe) < 5 s | Harness timestamps |
| S4 | Response latency | TTFT ≤ 2 s with cached prefix (p50); first token ≤ 4 s cold; generation ≥ 3 tok/s (3B Q4, q8 KV) | llama.cpp-style instrumentation |
| S5 | Voice latency | Wake→listening < 1.5 s; transcribe 30-word query ≤ 3 s (whisper.cpp base); TTS first audio ≤ 300 ms after text; interrupt-to-silence < 500 ms | Voice harness |
| S6 | Memory recall | R@5 ≥ 40% on a LoCoMo-style eval (self-built, 200 Q&A over 6-month synthetic history); stale-memory precision ≥ 95% after decay runs | Memory eval harness |
| S7 | Tool reliability | ≥ 80% success on the allowlisted tool set (calculator, memory search, file read, date/time, unit conversion); 100% of unsafe requests refused-or-confirmed | Tool eval harness (30 fixed tasks) |
| S8 | Response quality | ≥ 0.85 agreement with reference on a 50-question fixed eval (factual Q&A over user's own corpus); hallucination rate on a 20-item fabrication-bait set ≤ 15% | Quality harness (deterministic prompts, human-reviewed answers) |
| S9 | Memory quality | 90% of user preferences stated in conversation are reflected in the profile within 24 h (nightly job) | Extract-and-compare eval |
| S10 | SSD wear | Model-load disk reads ≤ 1 GB/day in normal use (weights mmap once, resident) | iostat / page-cache accounting |
| S11 | Upgradeability | Model swap = config change only, ≤ 15 min engineering time; verified by a swap test each release (1.7B ↔ 3B) | Release checklist |

---

## 6. Complete System Architecture

### 6.0 Topology

```
┌──────────────────────────────────────────────────────────────────┐
│                         SPARROW (one host)                       │
│                                                                  │
│  ┌──────────┐   ┌────────────┐   ┌────────────┐   ┌───────────┐ │
│  │ UI client│──▶│ Controller │──▶│   Brain    │──▶│ llama-    │ │
│  │ (TUI/    │   │ (Planner + │   │ (context + │   │ server /  │ │
│  │  notif)  │   │ state m/c) │   │  assemble) │   │ Ollama)   │ │
│  └──────────┘   └─────┬──────┘   └────────────┘   └───────────┘ │
│                ┌──────┴──────┐   ┌────────────┐   ┌───────────┐ │
│                │   Memory    │   │ Tool Mgr   │   │  Safety   │ │
│                │ (SQLite +   │   │ (registry  │   │ (perms +  │ │
│                │  profiles)  │   │ + exec)    │   │  sandbox) │ │
│                └─────────────┘   └────────────┘   └───────────┘ │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌──────────────┐  │
│  │ Personality│ │  Learning  │ │   Voice    │ │ Config / Log │  │
│  │ Engine     │ │  Engine    │ │   Engine   │ │ / Benchmark  │  │
│  └────────────┘ └────────────┘ └────────────┘ └──────────────┘  │
└──────────────────────────────────────────────────────────────────┘
All communication is a synchronous call or event; no shared mutable
state except the SQLite database (single-writer WAL).
```

**Why this shape:** the model server is a separate process (llama-server or Ollama) speaking OpenAI-compatible HTTP — the ecosystem's universal glue **[OFFICIAL: every major project]** — so the controller can be replaced or the model swapped without touching anything else. The controller is the only always-on application process; everything else is on-demand or a library call. A concurrent generation never sits in the same process as the memory extraction (RAM isolation).

### 6.1 Brain

- **Responsibility:** own the model. Manage the llama-server lifecycle (load/unload per policy), assemble and submit prompts, stream tokens, manage KV/context state, apply inference flags.
- **Inputs:** assembled prompt bundles (from Controller/Personality), lifecycle events (idle timer, session start), retrieval blocks (from Memory).
- **Outputs:** token streams (SSE), completion metadata (timings, tokens used, stop reason), model state (loaded/unloaded, RSS).
- **Dependencies:** llama-server (or Ollama) process; Configuration (model path, flags); Logging.
- **Memory usage:** the dominant consumer — 3B Q4_K_M weights ~2.0 GB + KV (q8_0: ~72 MiB @4k, ~288 MiB @16k for Qwen2.5-3B) + compute graph ~0.3 GB → **~2.3–2.6 GB** while resident **[REASONING from official configs + llama.cpp docs]**.
- **Performance considerations:** decode is DRAM-bandwidth-bound on this CPU — threads = physical cores (2), batch > threads for prefill; `--flash-attn` on; `--cache-ram 0` (the 8 GB default host pool would starve RAM); prefix caching (`cache_prompt`) for repeated system prompts + memory injection **[OFFICIAL: llama.cpp docs; COMMUNITY: Jesse Quinn cache-ram analysis]**.
- **Future improvements:** pluggable backends (OpenVINO build, bitnet.cpp for ternary models, tiny-MoE router models) behind the same interface; speculative decoding only after a positive on-hardware bake-off (current evidence says 1.48× *slower* at 4B scale on CPU **[COMMUNITY: Llama-CPU-Bench]**).

### 6.2 Planner

- **Responsibility:** decide the *shape* of the response — think-only, answer, search memory, use a tool, ask the user, or refuse (§8). Runs the plan-ahead + bounded ReAct loop (≤6 steps) as a pure state machine. Owns the step budget and context-truncation policy.
- **Inputs:** user utterance (text), retrieval results, tool results, safety verdicts.
- **Outputs:** an action plan (sequenced {action, args}), tool invocations, follow-up questions, refusals.
- **Dependencies:** Brain (plan/reason calls), Tool Manager, Memory (retrieval), Safety Layer (verdicts), Configuration (budgets).
- **Memory usage:** in-process state only — ~10–30 MB (plans are small dicts/strings; the *context* lives in the Brain's KV cache).
- **Performance considerations:** every step costs tokens at 3–6 tok/s — hard budgets: plan call ≤ 400 tokens, per-step context ≤ 1.5k tokens, ≤ 6 steps, one-shot plan-ahead with replan only on contradiction **[PAPER: ReAct; Plan-and-Solve; LLMCompiler]**.
- **Future improvements:** LLMCompiler-style parallel tool DAG once a core is free of the model (currently pointless — the model saturates both cores) **[PAPER: LLMCompiler; REASONING]**; Reflexion-style retry *only* gated by external verifiers (tests, lint) — never self-critique-only, which regresses at small scale **[PAPER: Reflexion; COMMUNITY: Growth Angel token data]**.

### 6.3 Memory

- **Responsibility:** persist, index, retrieve, and decay everything Sparrow knows: episodic log, semantic facts, procedural notes, user profile, conversation history. Single SQLite file, WAL mode (§7 full design).
- **Inputs:** write events (facts, episodes, corrections), read requests (retrieval queries with weights), consolidation triggers (nightly).
- **Outputs:** retrieval results (ranked, with importance/recency scores), profile blocks for prompt assembly, decay/prune decisions.
- **Dependencies:** Learning Engine (extraction writes), Brain (optional embedding queries), Configuration, Logging.
- **Memory usage:** ~50–100 MB total (SQLite page cache + FTS5 index + optional sqlite-vec quantized buffer ~37 MB with an int8 embedder) **[REASONING from sqlite-vec docs + benchmark]**.
- **Performance considerations:** retrieval budget ≤ 150 ms/turn (FTS5 ~68 ms at 100k rows; sqlite-vec ~4 ms quantized **[COMMUNITY: browser benchmark + Sparrow microbench]**); all writes async; never block the conversation on a write **[OFFICIAL: Mem0 v3 async pattern]**.
- **Future improvements:** semantic tier behind a flag; corpus export/import (single-file backup); optional encryption at rest.

### 6.4 Tool Manager

- **Responsibility:** own the tool registry and execution. Every capability (terminal, file read, calculator, memory search, unit conversion, date/time, web-snapshot via curl) is a registered tool with a schema; the registry is the single place tools are added, permissioned, and executed.
- **Inputs:** tool invocations (name + args from Planner), permission verdicts from Safety.
- **Outputs:** structured tool results (stdout, files, values), execution metadata (duration, exit code).
- **Dependencies:** Safety Layer (permission enforcement), Configuration (allowlists), Logging.
- **Memory usage:** ~0 steady (executors are transient subprocesses; bubblewrap wrapper ~0 — no daemon) **[COMMUNITY: PiStack sandbox comparison]**.
- **Performance considerations:** subprocess spawn is cheap on NVMe; no Docker anywhere in the path (daemon + images ≈ 500 MB+ tax **[COMMUNITY: r/docker; REASONING]**); tool descriptions kept terse (MetaTool shows description quality gates small-model tool awareness **[PAPER: MetaTool]**).
- **Future improvements:** MCP client as a bridge (the ecosystem standard **[OFFICIAL: all projects]**) so third-party tools plug in; plugin skills with versioned manifests.

### 6.5 Voice Engine

- **Responsibility:** own the entire audio path: wake word (always-on, low-power), VAD, STT, TTS, interruption, streaming. On-demand model lifecycle (load→use→unload) so voice never competes with the Brain for RAM (§9).
- **Inputs:** raw audio (mic), text to speak, stop/interrupt events.
- **Outputs:** transcribed text, audio chunks, state transitions (listening/speaking/interrupted).
- **Dependencies:** Vosk (wake + short commands), whisper.cpp (transcription), Piper (TTS); Configuration; Logging.
- **Memory usage:** steady ~150–300 MB (Vosk small resident); transient +~390 MB (whisper base) / +~75 MB (Piper medium) during active turns **[OFFICIAL: whisper.cpp README; COMMUNITY: Vosk deployment]**.
- **Performance considerations:** transcribe a 30-word query ≤ 3 s on this CPU; TTS ~10× real-time; models load from NVMe < 1 s; never run STT and generation concurrently (RAM).
- **Future improvements:** Kokoro ONNX as a quality tier (flag-gated, +~400 MB) **[COMMUNITY: HeyNEO benchmark]**; push-to-talk hotkey as a zero-RAM alternative path.

### 6.6 Personality Engine

- **Responsibility:** assemble the system prompt. Deterministic layered assembly: core persona → user profile (pinned) → active project context → retrieved memories (top 3–5) → session policy. *Content selection, never prompt rewriting* **[REASONING; MEMORY brief: Letta core-memory pattern]**.
- **Inputs:** profile block (Memory), project context (Memory), retrieval results, session state.
- **Outputs:** the final system-prompt block; token-budget accounting for it.
- **Dependencies:** Memory, Brain (prompt slot), Configuration.
- **Memory usage:** ~0 (strings in the controller).
- **Considerations:** profile stays < 600 tokens (pinnable every turn); the assembled prompt is prefix-cached so repeated structure costs ~0 TTFT on later turns **[OFFICIAL: llama.cpp prefix cache]**.
- **Future improvements:** persona plugins (styles per user/project); prompt-evolution research (§14 Q6).

### 6.7 Learning Engine

- **Responsibility:** the *write path* of intelligence: extract durable facts from conversations (ADD-only, one call per turn maximum — Mem0 v3 pattern **[OFFICIAL]**), update preferences with evidence + recency, maintain the outcome journal (corrections/ratings), and run the nightly consolidation job (extract → consolidate → decay → summarize).
- **Inputs:** conversation turns (async), corrections/ratings, nightly trigger, decay constants (Configuration).
- **Outputs:** memory write events (to Memory), profile updates, consolidation summaries.
- **Dependencies:** Brain (extraction calls — cheap, async), Memory, Configuration.
- **Memory usage:** ~0 steady; runs only during idle/nightly (may use a bigger model then — sleep-time compute **[OFFICIAL: Letta blog]**).
- **Performance considerations:** extraction must never block interaction (async queue); the nightly job is the *only* place Sparrow spends many LLM calls **[MEMORY brief]**.
- **Future improvements:** reinforce retrieval from the outcome journal; contradiction resolution with human-in-the-loop.

### 6.8 Safety Layer

- **Responsibility:** enforce the permission engine (deny → ask → allow, first-match-wins **[OFFICIAL: Claude Code docs; OpenCode docs]**), command allowlists, prompt-injection guards, and circuit breakers; execute risky commands inside bubblewrap (user-namespace, no daemon; the OpenHands Docker default is explicitly rejected).
- **Inputs:** tool invocation intent (from Planner), user approval signals.
- **Outputs:** permission verdicts (allow / ask / deny), sandboxed execution contexts, refusal reasons.
- **Dependencies:** Configuration (policy files), Tool Manager (execution), UI (approval prompts).
- **Memory usage:** ~0 (no daemon; bubblewrap per-invocation) **[COMMUNITY: sandbox comparisons]**.
- **Performance considerations:** decision is deterministic and < 10 ms (policy files, not LLM judgment); injection guard: any tool output containing tool-fabrication instructions is stripped from context.
- **Future improvements:** working-directory confinement (like Claude Code **[OFFICIAL]**); optional AppArmor profile for the controller.

### 6.9 Configuration

- **Responsibility:** own all tunables as versioned, diffable files (single `sparrow.yaml` + optional per-project overrides) with sane 4 GB defaults; validate at startup.
- **Inputs:** files, env overrides (12-factor style).
- **Outputs:** typed config objects for all modules.
- **Dependencies:** none (leaf).
- **Memory usage:** negligible.
- **Performance considerations:** schema validation at boot < 50 ms; hot-reload only non-memory tunables (budgets, thresholds); model/quant selection here is the entire "swap" story (S11).
- **Future improvements:** schema versioning + migration; per-voice profiles.

### 6.10 Logging

- **Responsibility:** structured, rotation-bounded local logs (JSONL) for debugging, the outcome journal, and benchmark capture; no network sink by default.
- **Inputs:** events from every module (with timings — raw material for Benchmarking).
- **Outputs:** log files, timing events.
- **Dependencies:** none.
- **Memory usage:** ~10–20 MB (bounded ring buffer; flush policy).
- **Performance considerations:** async writer; never log raw prompts/tokens by default (privacy; opt-in verbose mode).
- **Future improvements:** crash replay tool (reconstruct a session from logs).

### 6.11 Benchmarking

- **Responsibility:** run and store the eval suite (§11); every release must pass or file a regression.
- **Inputs:** harness scenarios, the running system, logs.
- **Outputs:** benchmark report files under `benchmarks/`, pass/fail against thresholds, regression history.
- **Dependencies:** everything (it is the auditor), Configuration.
- **Memory usage:** ~0 during normal operation; heavy when run (scheduled off-hours).
- **Performance considerations:** measure *resident* RSS (not UI estimates — the LM Studio regression showed UI-reported memory lies **[COMMUNITY: issue #1198]**).
- **Future improvements:** nightly soak CI; synthetic-user eval generation.

### 6.12 Modules considered and rejected

- **Web browser module (v1):** offline-first; a browser needs a network and adds sandbox complexity. Replaced by pre-downloaded corpora and curl-with-domain-allowlist. **[REASONING; COMMUNITY: Claude Code browser sandboxing complexity]**
- **Dedicated RAG/vector server:** Chroma/Qdrant add 300–700 MB for what sqlite-vec does in ~37 MB at Sparrow scale **[COMMUNITY: vector-DB comparisons]**.
- **Multi-agent subsystem:** 2–3× token burn with no RAM headroom **[REASONING; COMMUNITY: framework memory data]**.
- **Cloud sync/user-account backend:** violates Offline/Privacy First; defer to manual export.

---

## 7. Memory Architecture (VERY IMPORTANT)

### 7.1 Design goals

Remember users with **~100 MB** of RAM and **zero reliance on context-window growth**. The design copies three proven ideas and rejects their heavy implementations (Mem0's cloud stack, Letta's server+Postgres): *adopt the design, not the stack* **[MEMORY brief]**.

**Proven anchors:** Mem0's 3-step loop (retrieve → enrich → respond → store) with ADD-only single-call extraction **[OFFICIAL: Mem0 v3]**; Letta's three-tier hierarchy (core-in-context / archival vector / recall history) **[PAPER: MemGPT arXiv:2310.08560]**; Ebbinghaus decay + sleep-time consolidation **[COMMUNITY: YourMemory, agent-memory; OFFICIAL: Letta sleep-time blog]**.

### 7.2 The stores

| Store | Backing | Contents | Cost | Access |
|---|---|---|---|---|
| Short-term / working | KV cache in Brain | Current session window (last N turns; context cap 8k tokens inclusive of memory) | 72–288 MiB (q8) | In-memory; evicted to episodic log at session end |
| Long-term semantic | SQLite + FTS5 | durable facts ("prefers dark mode", "thesis due July 15") | ~10–100 MB for years | BM25 (primary) + optional sqlite-vec |
| Episodic | SQLite | timed events ("on Aug 3 asked about offline TTS") | small; consolidated nightly | time queries; consolidation source |
| Procedural | markdown + FTS5 | skills, runbooks, workflows; git-diffable | KBs | direct read + FTS5 |
| User profile | `memory/profiles/<user>.md` | identity, preferences, goals, constraints, style, commitments; <600 tokens | pinned every turn | always loaded (core block) |

### 7.3 Importance scoring and forgetting

```
strength = importance × e^(−λ_eff × days) × (1 + 0.2 × recall_count)
λ_eff    = λ_base × (1 − importance × 0.8)
score    = (0.5 × relevance) + (0.3 × recency) + (0.2 × importance)
```
**[COMMUNITY: agent-memory + YourMemory formulations; constants are experiment inputs (§14 Q3)]**

- **Importance** assigned at write: explicit preferences and corrections = high importance; ambient chatter = low; raised on recall (reinforcement).
- **Forgetting is a feature:** nightly job recomputes strengths; near-duplicates (≥0.85 similarity) merge; stale entries (decay threshold, 180-day max, min access count) are **archived, never deleted**. Archive-before-prune **[COMMUNITY: OpenClaw RFC #17711]**.
- **Why decay beats deletion-free storage:** time-blind vector similarity is the documented failure ("a two-month-old preference outranked something I said yesterday") **[COMMUNITY: Smara]**; the decay-aware comparison beat Mem0 on stale precedence 100% vs 0% precision **[COMMUNITY: YourMemory]**.

### 7.4 Retrieval pipeline (budget ≤ 150 ms)

1. FTS5 BM25 top-k — zero RAM, ~70 ms at 100k).
2. Optional layer, sqlite-vec (int8/binary), ~4 ms; enabled only when the embedder is resident; gated by flag.
3. Fusion: relevance + recency + importance weights; top_k ≤ 5 into the prompt.
4. **No reranker, no graph, no entity store** — each adds LLM calls or RAM the machine cannot absorb (graph path = +3 LLM calls per write **[COMMUNITY: Mem0 code analysis]**; Mem0 itself defaults rerank off **[OFFICIAL: Mem0 docs]**).

### 7.5 Write path: one call, async

- Per turn: Learning Engine runs **one** extraction LLM call (ADD-only — no update/delete, v3 pattern **[OFFICIAL: Mem0]**); hash-dedup on identical facts; write to FTS5 + episode log; async, never blocking.
- Corrections/ratings bypass extraction: a deterministic update to the profile with evidence (timestamp, turn) and recency supersedence (kept as "superseded: …", never silently deleted). A user who says "no, I actually prefer X" fixes the record without an LLM call.

### 7.6 Nightly consolidation (the sleep-time job)

1. Extract durable facts from the day's episodes.
2. Consolidate similar episodes into a summary intention ("12 evening conversations about TTS → user often asks about offline TTS").
3. Update the profile where ≥2 turns support the fact.
4. Decay pass (recompute strengths, archive stale).
5. Summarize overflow conversations into the journal.
**[OFFICIAL: Letta sleep-time compute; COMMUNITY: OpenClaw RFC #17711]**
Runs on idle; the *only* place Sparrow spends many LLM calls; may use a larger model because it is not latency-sensitive.

### 7.7 Why it fits in ~100 MB

| Component | RAM |
|---|---|
| SQLite + FTS5 page cache + WAL | ~30–60 MB |
| sqlite-vec quantized buffer @100k (optional) | ~4.8 MB |
| int8 embedding model preloaded (optional) | ~23–37 MB |
| Controller machinery | ~20 MB |
| **Total** | **~50–100 MB** |

Core reason: **the model never holds memory** — memory is *data*, not *model state*. Context growth is resisted by retrieval + compression, never by buying a wider context window (a 16k window at f16 KV costs ~576 MiB for a 3B-class model — ~5× the budget of the entire memory system **[REASONING from official configs]**).** [OFFICIAL: Project journal — "memory before model size"]

Core reason: **the model never holds memory** — memory is *data*, not *model state*. Context growth is resisted by retrieval + compression, never by buying a wider context window (a 16k window at f16 KV costs ~576 MiB for a 3B-class model — ~5× the budget of the entire memory system **[REASONING from official configs]**).

---

## 8. Planning Architecture

### 8.1 The decision pipeline

```
user turn (text/voice)
   │
   ▼
Safety pre-check ──deny──▶ refusal (with reason)        [deterministic, <10 ms]
   │ allow
   ▼
Router (Brain call #1, ≤400 tokens, thinking off)
   └─▶ path decision:
       1. DIRECT ANSWER     (no tools; personality + memory context only)
       2. THINK             (reasoning call, bounded 800 tokens)
       3. SEARCH MEMORY     (FTS5 retrieval; then re-route)
       4. TOOL              (plan: emit tool plan; execute via Tool Manager)
       5. ASK USER          (clarification, ≤2 turns before defaulting)
       6. REFUSE            (safety or scope refusal, with reason)
       7. LISTEN/IDLE       (nothing actionable → end turn cheaply)
   │
   ▼
Execute path (bounded ReAct: ≤6 steps; narrow per-step context ≤1.5k)
   ▼
Generate final response (prefix-cached system prompt)
   ▼
Learning Engine async write; Voice Engine speaks (if voice mode)
```

### 8.2 Why this pipeline

- **Routing before generation saves the most tokens**: a direct answer skips planner + tool overhead; the router is the MetaTool problem — small models will say "no tool needed" wrongly, so the router gets only two jobs: classify the path and, for tool paths, invoke the plan-ahead planner **[PAPER: MetaTool; REASONING]**.
- **Plan-ahead + bounded ReAct, not pure ReAct**: pure ReAct grows roughly quadratically in steps (full history resent each step) and is token-expensive at 3–6 tok/s **[COMMUNITY: token measurements]**; the hybrid — one-shot plan, narrow per-step context, replan only on contradiction, hard 6-step budget — has the plan token economy with ReAct's adaptivity **[PAPER: ReAct; Plan-and-Solve]**.
- **ASK USER is a first-class path** (cap 2 turns): clarifying beats guessing when a small model's inference budget is low; a wrong guess costs more tokens than a good question.
- **REFUSE is designed in**: safety verdicts are deterministic; scope refusals (unknown topics) are a valid output with a reason, never silence.
- **Step/context budgets are enforced by the state machine, not the model**: the model cannot spend what the Controller does not grant. This directly mitigates P11 (token scarcity) **[REASONING]**.

### 8.3 Budgets

| Budget | Value | Why |
|---|---|---|
| Router call | ≤ 400 tokens out | classification only |
| Think call | ≤ 800 tokens out | bounded reasoning |
| Plan call | ≤ 400 tokens out | one-shot plan ahead |
| Steps per turn | ≤ 6 | token economy **[COMMUNITY: token data]** |
| Per-step context | ≤ 1.5k tokens | narrow context beats stuffing **[REASONING]** |
| Clarification turns | ≤ 2 | then default with the best guess |
| Tool outputs | ≤ 2k tokens into context | truncation, not insertion |
| Final response | ≤ 1.2k tokens out (TTS budget separate) | read-aloud length |

---

## 9. Voice Architecture

### 9.1 Pipeline (all offline, all low-RAM)

```
mic audio ─▶ VAD (energy/Vosk) ─▶ wake word? (Vosk, always-on, ~150–300 MB)
                                     │ no → discard (idle, ~0.1% CPU)
                                     ▼ yes
                              Vosk short-command classifier (commands)
                                     │ fallback: transcribe
                                     ▼
                        whisper.cpp base (on-demand load ~390 MB,
                                          transcribe ≤3 s for 30 words)
                                     ▼
                        Controller/Planner (text turn) ─▶ Brain
                                     ▼
                        response text ─▶ Piper TTS (on-demand ~75 MB,
                                        first audio ≤300 ms via chunked synthesis)
                                     ▼
                        audio out ─▶ interruption? (VAD over TTS) → stop, return to listen
```

### 9.2 Design decisions

- **Two-stage STT** (Vosk wake/commands → whisper transcription): keeps an always-on model tiny (Vosk small ~50 MB disk / ~300 MB RAM) and spends whisper's 390 MB only when actually transcribing **[OFFICIAL: Vosk; whisper.cpp README; COMMUNITY: deployment measurements]**.
- **On-demand model lifecycle everywhere**: whisper and Piper load→use→unload; steady-state voice = Vosk only. Voice and generation never run concurrently (RAM; and the 2-core CPU cannot run both usefully) **[REASONING]**.
- **Streaming responses**: text streams from Brain; Piper synthesizes sentence-by-sentence so first audio lands before the full response exists; chunked speech is piped to the audio sink continuously **[REASONING; COMMUNITY: Piper streaming support]**.
- **Interruptions**: VAD detects speech while TTS plays → TTS halts (<500 ms to silence), mic path re-arms, the new utterance supersedes the turn; the interrupted partial response is logged to the episode log for continuity **[REASONING]**.
- **Low-RAM fallback**: push-to-talk hotkey path with zero always-on voice — Vosk unloaded; everything else identical.
- **Voice + memory**: utterances are transcribed once and enter the normal text pipeline; the Learning Engine sees them like any turn (voice is an input channel, not a subsystem) **[REASONING]**.

### 9.3 Voice memory budget (peak)

| Stage | RAM |
|---|---|
| Vosk steady | 150–300 MB |
| + whisper base (transient) | +~390 MB |
| + Piper medium (transient) | +~75 MB |
| Voice peak | ~500 MB transient, ~300 MB steady |

Sources: **[OFFICIAL: whisper.cpp README; COMMUNITY: Vosk deployment; COMMUNITY: Piper guides]**

---

## 10. Performance Budget

Hard target: smooth operation on 4 GB with the Brain resident; graceful degradation otherwise. Budget in MiB (measured baseline from `benchmarks/system_profile.md` **[SYS]**).

| Consumer | Steady (model unloaded) | Peak (model + voice) | Notes |
|---|---|---|---|
| OS + trimmed desktop (X11, Cinnamon, no browser) | ~1,000 | ~1,000 | Firefox/Electron closed during inference; current baseline is 2,600 MiB with them open **[SYS]** |
| Brain (3B Q4_K_M + KV q8 4k + compute) | 0 (unloaded) | ~2,400–2,600 | unload policy on idle (keep_alive-equivalent) |
| Memory system | ~100 | ~100 | §7.7 |
| Controller + Planner + Personality | ~40–80 | ~80 | one process |
| Tool executors | 0 | ~50 transient | subprocess only |
| Voice (Vosk steady) | ~150–300 | +~500 transient | §9.3 |
| Logging + Config | ~30 | ~30 | |
| **Total** | **~1.3–1.5 GB** | **~3.8–4.0 GB** | zram + swapfile as the valve |

**Policies that make the budget hold:**
1. Model unloads after N minutes idle (config; default 10) — S2.
2. Context never exceeds the configured cap (8k tokens default; q8 KV) — S1.
3. Voice models are on-demand only.
4. zram (1.5 GB) + 2 GB swapfile on NVMe as degradation path, not a crutch — graceful fallback, never a requirement **[REASONING; COMMUNITY: llama.cpp memory guidance]**.
5. Heavy nightly job runs when the user is away (idle detection).

---

## 11. Benchmark Plan

All metrics under `benchmarks/` (extending `system_profile.md`), run by the Benchmarking module on every release.

| Suite | Metrics | Method | Threshold (S-ref) |
|---|---|---|---|
| Soak | RAM, CPU, OOM events, temps | 48 h mixed usage, RSS sampled 5 s | S1, S9 thermal |
| Startup | cold/warm launch, model load | harness timestamps | S3 |
| Latency | TTFT cold/cached, tok/s, p50/p95 | llama-server instrumentation | S4 |
| Memory recall | R@5, stale precision, profile accuracy | 200-QA synthetic 6-month history | S6, S9 |
| Tool suite | success rate, refusal rate, latency | 30 fixed tasks + 20 unsafe prompts | S7 |
| Quality | agreement, hallucination rate | 50-question fixed eval + 20 bait items | S8 |
| Voice | wake, STT, TTS, interrupt latencies | voice harness | S5 |
| Disk | reads/day, WAL growth | iostat + SQLite stats | S10 |
| Swap test | 1.7B ↔ 3B model swap | config-only change | S11 |

Regression rule: any S-criterion below threshold blocks the release with a filed report (Benchmarking module owns the history).

---

## 12. Roadmap

### v0.1 — Skeleton (engine + chat + memory store)
- Headless CLI chat over llama-server (Qwen2.5-3B Q4_K_M, q8 KV, 8k ctx).
- SQLite FTS5 store with ADD-only async extraction (one call/turn).
- Config, logging, startup benchmarks; S2/S3/S4 targets measured for the first time.

### v0.2 — Agent (planning + tools + safety)
- Router + bounded ReAct state machine (budgets per §8.3).
- Tool registry: calculator, file read, terminal (allowlist), memory search, date/time, unit conversion.
- deny→ask→allow permission engine + bubblewrap wrapper.
- Profile files + Personality Engine assembly. S7 targets.

### v0.5 — Memory + voice (the "feels smart" release)
- Nightly consolidation job (extract→consolidate→decay→summarize).
- sqlite-vec semantic tier behind a flag.
- Vosk wake → whisper.cpp base → Piper with streaming + interruptions.
- Benchmark harnesses for memory recall and voice (S5/S6/S9 first measurements).
- Outcome journal + preference learning (recency supersedence).

### v1.0 — Complete assistant
- All S-criteria green on this machine; 48 h soak clean; documented swap test.
- Personality plugins, extended tool set (user filesystem browsing, batch jobs), MCP bridge.
- Polish: refusals with reasons, clarification loop, crash replay.

### v2.0 — The five-year vision (2031)
- Continuous learning measured over months (memory quality trending).
- Small-MoE/ternary/BitNet-class drop-in models (config swap, S11).
- Multi-device sync (opt-in, manual) with encrypted memory export.
- Richer tools: web snapshot offline corpus, document summarization, spreadsheet ops.
- Optional quality-tier voice (Kokoro), speaker awareness.

---

## 13. Risks and Mitigations

| # | Risk | Likelihood / impact | Mitigation |
|---|---|---|---|
| R1 | Memory growth (KV, leaks, page cache) | Med / High — OOM kills the whole machine | Hard context cap, q8 KV, model unload policy, soak test with RSS alarms (S1) |
| R2 | Slow retrieval (>150 ms) | Low / Med — sluggish turns | FTS5 with proper indexes, top-k caps, optional quantized vector tier; measure every release |
| R3 | Voice latency creep | Med / Med — voice feels dead | On-demand loads from NVMe (<1 s), chunked TTS, Vosk-only steady state; S5 harness |
| R4 | Context overflow / stuffing | High / High — RAM + quality collapse | 8k cap enforced by Controller; retrieval instead of stuffing; prefix caching **[REASONING; OFFICIAL: llama.cpp]** |
| R5 | SSD wear | Low / Med — hardware lifetime | mmap weights once, resident; WAL on SQLite; nightly batch I/O; no per-token streaming (AirLLM lesson **[COMMUNITY]**) |
| R6 | Tool failures (wrong args, bad exec) | Med / Med | Schema validation before exec, dry-run read-only tools first, allowlist, results truncated; S7 harness |
| R7 | Hallucination with tools present | Med / High — trust loss | Tools-before-generation, verifier gates, refusal path, hallucination eval (S8) |
| R8 | Thermal throttling under AVX-512 | Med / Med — token/s drops | Monitor coretemp; optional `performance` vs `powersave` governor test (no battery on this chassis **[SYS]**); schedule heavy jobs off-hours; log throttling events |
| R9 | Model swap breaks behavior (S11) | Low / Med | Swap test per release; config-schema validation; prompt-template checks per model |
| R10 | Spec-decode regression if adopted | Low / Med | Ban until a positive on-hardware bake-off exists **[COMMUNITY: 1.48× slower]** |
| R11 | Silent config drift | Low / Med | Single config file, schema versioning, diffable; logging of effective config at boot |
| R12 | Privacy leak via logs | Low / High | No prompt logging by default; logs local; opt-in verbose mode |

---

## 14. Open Questions

These become future research tasks (per the project journal's rule: experiments over assumptions).

1. **Qwen3-1.7B (thinking-block stripped) vs Qwen2.5-3B as daily driver** — token economy vs capability; measurable only on hardware.
2. **AVX-512 vs AVX2 kernels on this specific chip** — Ice Lake downclocking is small on client **[COMMUNITY: Travis Downs]** but unmeasured here; decides the build flags.
3. **Decay constants** (λ_base, importance weights, 0.2 reinforcement factor) — community values exist; Sparrow should fit its own from the S6 eval.
4. **FTS5-only vs +sqlite-vec** — does the ~37 MB semantic tier measurably improve recall on real usage?
5. **Thread tuning** (2 vs 4 threads; batch sizes) — measured on this bandwidth-bound CPU.
6. **Prompt evolution**: can the Personality Engine adapt the prompt skeleton over months without regressing the S8 eval?
7. **Voice quality tier**: when (if ever) is Kokoro's +400 MB worth it over Piper?— decision rule: S5 met + quality eval delta ≥ threshold.
8. **Thermal headroom**: what sustained token/s is achievable without throttling (governor tests)?
9. **zram sizing**: optimal zram + swapfile split for this machine (S1 soak data).
10. **4B-class models** (e.g., Phi-4-mini Q4 at 4k ctx): is the reasoning gain worth the RAM squeeze in the nightly job only?

---

## 15. Sources

Evidence is explicitly separated by type. Full entries (title, author, date, URL, reliability) live in the companion briefs; this section distinguishes type, not completeness.

**Official documentation / vendor sources**
- llama.cpp docs (quantization, KV cache, `--cache-ram`, flash-attn, prefix caching) — llama.cpp/ggml-org.
- whisper.cpp README (model RAM/disk tables) — Georgi Gerganov.
- Vosk documentation (model sizes, streaming) — Alpha Cephei.
- Mem0 v3 architecture + API docs (ADD-only, async writes, rerank default off) — Mem0 AI.
- Letta docs (memory blocks, sleep-time compute) — Letta Inc.
- Claude Code permissions & security docs (deny→ask→allow, working-directory boundary) — Anthropic.
- OpenCode docs (permissions, client-server) — opencode/anomalyco.
- OpenWebUI performance/RAM troubleshooting docs — Open WebUI.
- AnythingLLM system requirements + air-gap guide — Mintplex Labs.
- LM Studio REST/model docs — LM Studio.
- Ollama docs/behavior (mmap, keep_alive) — Ollama.
- AirLLM README + source (`airllm_base.py`, `utils.py`) — lyogavin/AirLLM.

**Research papers**
- MemGPT: Towards LLMs as Operating Systems — arXiv:2310.08560.
- Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory — arXiv:2504.19413.
- LoCoMo: Long-Context Memory Benchmark — arXiv:2404.07990.
- The Era of 1-bit LLMs (BitNet b1.58) — arXiv:2402.17764; 1-bit AI Infra — arXiv:2410.16144; bitnet.cpp (ACL 2025).
- The case for 4-bit precision: k-bit Inference Scaling Laws — arXiv:2212.09720 (basis of Q4 strategy).
- ReAct — arXiv:2210.03629; Reflexion — arXiv:2303.11366; Plan-and-Solve — arXiv:2305.04091; LLMCompiler — arXiv:2312.04511.
- MetaTool — arXiv:2310.03128; WildToolBench — arXiv:2604.06185.
- The OpenHands Software Agent SDK — arXiv:2511.03690.
- Qwen3 Technical Report — arXiv:2505.09388; Hermes 3 Technical Report — arXiv:2408.11857.
- Efficient LLM Inference on CPUs — arXiv:2311.00502 (Intel); LLMLingua — arXiv:2310.03673.

**Community sources (anecdotal; marked as such in briefs)**
- Llama-CPU-Bench 4B CPU bake-off (speculative decoding 1.48× slower) — deemwar-products.
- LM Studio RAM-allocation regression (issue #1198); Continue VRAM duplication (issue #6609); OpenHands resource docs (issue #6230); OpenWebUI idle RAM (issue #2582); AirLLM CPU inference (issue #210).
- llama.cpp discussions #20045 (AirLLM retrospective), #18758 (mmap vs direct I/O).
- r/LocalLLaMA AirLLM threads; r/docker container overhead.
- YourMemory (Ebbinghaus decay benchmark vs Mem0); Smara (memory decay write-up); agent-memory repo (decay + hybrid retrieval).
- OpenClaw RFC #17711 (memory consolidation hooks).
- Presenc quantization quality benchmarks; RunLocalModel quantization guide; Markaicode Hermes requirements; Jesse Quinn `--cache-ram` analysis; Travis Downs Ice Lake AVX-512 downclocking; Phoronix AVX-512 measurements; KittenML TTS benchmark; HeyNEO Kokoro benchmark; StarWhisper/OpenWhispr whisper benchmarks; vector-DB comparisons (Pathak, web3aiblog).

**Engineering reasoning (assumption, not evidence)**
- Token/s estimate ~3–6 for 3B Q4 on 2C/4T (bandwidth-bound law + extrapolation).
- Thermal sustainability and governor choice (measured 67–69 °C baseline **[SYS]**).
- "Adopt the design, not the stack" principle for memory frameworks.
- All §8.3 and §10 numbers that are not directly measured; these are the first benchmark targets, not settled facts.

**Measured on this machine [SYS]**
- `benchmarks/system_profile.md`: CPU flags (AVX-512 full set), 3.6 GiB RAM, 2.6 GiB desktop baseline, 821 MiB swap used, 67–69 °C, NVMe + HDD, no battery, zram/zswap absent.

---

## 16. Conformance Checklist

A reader validating that Sparrow implements this spec should find: 11 modules with single responsibilities and narrow interfaces (§6); a memory system that is data, not model state, under ~100 MB (§7); a router-driven planner with hard budgets (§8); a two-stage low-RAM voice pipeline (§9); a RAM budget table every release must re-measure (§10); and green S-criteria before any v1.0 tag (§5, §11). Any deviation from these must be filed in the project journal with a benchmark showing why the change wins.

