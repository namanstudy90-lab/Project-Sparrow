# Project Sparrow — Competitive Research Brief: 9 AI Assistant Projects

**Target platform:** offline AI assistant on a 4 GB RAM laptop (CPU-only).
**Scope:** Hermes (NousResearch), OpenCode, OpenHands, AnythingLLM, OpenWebUI, Continue.dev, Jan, LM Studio, Ollama.
**Date:** 2026-08-05
**Method:** Official docs + GitHub + developer blogs + community reports. Community sources are marked `[community]`. Reddit was deliberately avoided as primary evidence (low reliability); the one community-forum source used is marked.

Reliability key: **High** = official docs/repo/vendor, **Med** = credible individual/vendor-authored guide with test methodology, **Low** = vendor-marketing or SEO content.

---

## 1. Hermes (NousResearch — Hermes models, function calling, Hermes 3 Plan, Hermes Agent)

**Problem it solves**
An open-source, "user-aligned, minimally filtered" LLM family (fine-tunes of Llama 3.1 at 8B/70B/405B) that treats *structured function calling and agentic work* as first-class training goals, plus an agent framework (Hermes Agent) that wraps any OpenAI-compatible endpoint (Hermes models by default) with persistent memory, skills, cron, and messaging gateways [S1][S2][S3].

**Architecture**
- Model weights are served by an external runtime (Ollama / vLLM / LM Studio); Hermes itself defines the *prompt contract*: tool schemas in `<tools>` XML, invocations in `<tool_call>` / `<tool_response>`, JSON mode via Pydantic schemas, and a GOAP `<scratch_pad>` reasoning template [S1][S3].
- Hermes 3 Plan (405B-class, also 70B) is a plan-then-execute template: `<RESTATEMENT>` → `<REASONING>` → `<PLAN>` → `<PYDANTIC_SCHEMAS>` → `<DIAGRAM>` — the model writes a full plan + schemas before any code [S1].
- Hermes Agent (2026) is a gateway/agent loop (ReAct: observe → reason → act) with pluggable execution backends: local, Docker, SSH, Daytona, Modal, Singularity; model calls go out over HTTP to the model server [S6, inline: CrabTalk "Hermes Agent: what Nous Research built", 2026-03-14, https://crabtalk.ai/blog/hermes-agent-survey, Med].

**Memory management**
- Hermes Agent chat-only container holds ~300–600 MB resident; adding the Chromium browser harness pushes peaks to 1.2–1.8 GB [S4-inline: OpenClaw Launch "Hermes Agent System Requirements", 2026, https://openclawlaunch.com/guides/hermes-agent-system-requirements, Med — vendor guide].
- Model-side RAM is the real cost: llama3.2:3b needs 4+ GB RAM, gemma2:9b 8+ GB, gemma4:31b 24+ GB — i.e., *tool-calling-capable models start at ~24 GB RAM* [S5].
- Hermes 3 8B at Q4_K_M: minimum 8 GB RAM / 6 GB VRAM; below 8 GB RAM "causes swap thrashing — latency spikes to 60 s+"; ~15–20 tok/s CPU-only on a modern 8-core [S4]. 8B Q4 is already too large for a 4 GB laptop.

**Tool use**
Function calling is the product: XML-schema tools, Pydantic-validated JSON mode, multi-step tool chaining (8B handles single calls well; 70B/405B do chains) [S1][S3][S2]. Hermes Agent adds built-in MCP support, skill creation/self-improvement, and FTS5 cross-session recall with LLM summarization [S5-inline: Hermes Agent docs landing, 2026, https://hermes-agent.nousresearch.com/docs, High].

**Personalization**
"Neutral alignment": guardrails live in the system prompt, not the weights — highly steerable persona, follows system instructions exactly [S1][S2]. Hermes Agent has agent-curated memory with nudges, skills that improve during use, and Honcho dialectic user modeling [S5-inline]. Context files shape every conversation [S5-inline: Hermes Agent GitHub README, nousresearch/hermes-agent, 2026, https://github.com/nousresearch/hermes-agent, High].

**Biggest strengths**
Best-in-class open-source function calling at 8B scale; steerability; the XML tool contract is runtime-agnostic (works on any llama.cpp-based server); a complete agent framework with memory/skills that runs locally.

**Biggest weaknesses**
- Hermes 3 8B Q4 needs 8 GB RAM minimum — impossible on 4 GB without heavy swapping [S4].
- Fragile stack alignment: wrong Ollama version, wrong template flag, or wrong quant *silently* kills tool output with no error [S4].
- Tool-capable models in the Hermes docs are all ≥ 24 GB RAM; the lightweight options (3b, 9b) explicitly lack tool calling [S5].
- Hermes 3 Plan (405B) is datacenter-scale; Plan at 70B still needs ~40 GB [S1][S2].
- Agent framework setup complexity (Python + model server + config) [S6-inline].

**Ideas worth borrowing for a 4 GB laptop assistant**
- Structured plan-then-execute templates (RESTATEMENT/PLAN/SCHEMAS) — cheap, deterministic scaffolding around a small model [S1].
- Tool schema as XML/JSON contract in the prompt, validated by Pydantic — no runtime dependency on the model server [S3].
- Memory providers + FTS5 (SQLite full-text) cross-session recall — SQLite FTS5 is perfect for 4 GB RAM [S5-inline].
- Guardrails in system prompt, not weights [S1].

**Ideas to avoid**
- Any 8B model at Q4 on 4 GB RAM (swap thrash, 60 s+ latencies) [S4].
- 64k context windows for agentic work — KV cache alone will blow the RAM budget [S5].
- Multi-backend execution matrix (Docker/SSH/Modal/…) — pure overhead for a single-user laptop assistant [S6-inline].

---

## 2. OpenCode (opencode.ai, anomalyco/opencode)

**Problem it solves**
An open-source AI coding agent that lives in the terminal/IDE/desktop, works with 75+ model providers (including local endpoints), and is privacy-first (no server-side storage of code or context) [S7][S8].

**Architecture**
- Strict client-server split: on launch it starts a local HTTP server (Hono, OpenAPI 3.1 + SSE); clients are the TUI (custom "OpenTUI" engine, Zig core + SolidJS, built for 60 fps streaming rendering), desktop app (Tauri), web, and IDE extension [S8].
- TypeScript/Bun runtime; per-project SQLite store (~/.local/share/opencode) for sessions; models come from 75+ providers via Models.dev or any OpenAI-compatible local endpoint (`LOCAL_ENDPOINT=http://localhost:1235/v1`, e.g. Ollama, or `local.granite-3.3-2b-instruct@q8_0`) [S7][S9].
- Agent loop: LLM call → tool execution → response recording, driven by `finish_reason`; context management with a protection window + progressive pruning + auto-compaction at 95% of context [S8].

**Memory management**
- "OpenCode itself uses minimal RAM, under 200 MB" [S9-inline: Cloudzy "OpenCode VPS" FAQ, 2026, https://mycalcu.com/opencode-vps, Low — vendor FAQ; treat as indicative, not measured]. Startup ~0.96 s vs 1.08 s for a Python agent [S10-inline: Arcana benchmark, 2026-07-26, https://arcana.otnelhq.com/docs/benchmark, Med — competitor benchmark with published methodology].
- Model memory is entirely delegated to the external server (Ollama etc.) — OpenCode itself never holds weights [S7][S9].
- First-launch SQLite migration can take 10–30 s on slow disks [S11-inline: ComputingForGeeks "OpenCode CLI Cheat Sheet", 2026-07-23, Med].

**Tool use**
Built-in bash/read/write/edit/patch/fetch/glob tools; LSP integration that auto-loads language servers and *appends diagnostics to the read tool output*; MCP client (stdio, SSE, streamable-HTTP, OAuth DCR) where MCP tools register into the same ToolRegistry as built-ins; sub-agents; plugin system with 20+ hooks [S8][S9].

**Personalization**
AGENTS.md project memory, custom instructions, per-project config, session branching (go back and retry), share links, custom commands; permission framework allow/deny/ask [S7][S8].

**Biggest strengths**
Extremely low footprint client; clean separation of concerns (UI/agent/provider/extension); unified tool registry makes MCP tools indistinguishable from built-ins; permission system; LSP diagnostics woven into file reads; SQLite per-project with no external DB server [S8].

**Biggest weaknesses**
- Coding-agent focus only — not a general assistant (no RAG, no chat memory features by default).
- Bun runtime brittleness: crashes on non-standard filesystems (NFS), Termux/PRoot, requires AVX2 CPU, occasional TUI hangs [S11-inline: GitHub issue #10860, anomalyco/opencode, 2026-01-27, High (community)].
- No bundled model runtime — needs Ollama/LM Studio/API for local use [S9].
- Agent workloads assume large context models (system prompt alone is big) [S8].

**Ideas worth borrowing**
- Client-server split with SSE so multiple UIs share one agent core [S8].
- Unified tool registry + allow/deny/ask permission model [S8].
- Auto-compact at 95% context instead of crashing [S8].
- SQLite per-project/session storage — zero-dependency, 4 GB-friendly [S8].
- LSP/type diagnostics attached to file reads — cheap accuracy win [S8].

**Ideas to avoid**
- Building a custom TUI engine for 60 fps (huge effort, not needed for a laptop assistant) [S8].
- Depending on a Bun-bundled binary on old CPUs (AVX2 requirement) [S11-inline].

---

## 3. OpenHands (All-Hands-AI/OpenHands)

**Problem it solves**
An open-source autonomous software-engineering agent platform: it edits code, runs commands, browses the web, and self-corrects inside a sandbox, driven from a web UI, CLI, headless mode, or GitHub Action [S10][S12].

**Architecture**
- Event-driven client-server: FastAPI backend + EventStream orchestrates an agent core that sends actions (bash, file edits, browser) to a **Docker sandbox runtime** (ActionExecutor inside a container with bash + Jupyter + browser); UI is a web app; models via cloud API or local LLM (LM Studio/Ollama/vLLM/SGLang) [S10][S11].
- V1 (2025–26) refactor into a modular SDK (agent, tool, workspace packages) decoupling sandboxing from the core [S13-inline: "The OpenHands Software Agent SDK", arXiv:2511.03690, 2025-11-05, High].
- One remote-runtime unit = 1 CPU + 4 GB RAM [S14-inline: runtime.all-hands.dev, 2026, High].

**Memory management**
- Official: "modern processor and a minimum of 4 GB RAM is recommended" for the app itself (model calls via API) [S12]. Community reality: 16 GB is the practical minimum and 32 GB comfortable once Docker Desktop + sandbox containers run alongside a normal workload; Docker overhead causes swapping at 4 GB [S13][S15-inline: Skywork "OpenClaw RAM Requirements" comparison, 2026, https://skywork.ai/skypage/en/openclaw-ram-requirements/2051948945431171072, Low].
- Local LLM support is explicitly limited: "highly recommended that you use GPUs"; Devstral requires 16 GB VRAM GPU or 32 GB unified-memory Mac; OpenHands recommends ≥32,768-token context for local models [S11].
- Token consumption is the hidden resource cost: long autonomous runs burn large contexts [S13].

**Tool use**
Bash, file editing, web browsing, plugins, MCP; GitHub Action + CLI + headless for automation; microagents for per-repo instructions [S10][S11][S13].

**Personalization**
Microagents (repo-level instruction files), user settings, custom sandboxes; OpenHands LM 32B open model trained for agent work [S11].

**Biggest strengths**
Best-in-class sandboxed execution (filesystem isolation, network policy); reproducibility; strong SWE-bench performance (OpenHands LM 32B v0.1: 37.1% SWE-bench Verified); event-stream design makes UI/CLI/headless trivially shareable [S10][S11].

**Biggest weaknesses**
- Heaviest stack of the nine: Docker mandatory, multi-container, no auth (single-user only, not multi-tenant) [S10][S13].
- Resource docs historically missing — users had to open issue #6230 asking for disk/RAM/CPU figures [S15-inline: OpenHands issue #6230, 2025-01-13, High (community)].
- Local-model experience officially degraded; the agent needs big contexts and reliable tool calling small models rarely provide [S11].
- Token-hungry: autonomous loops without budgets cost a fortune or grind to a halt [S13].

**Ideas worth borrowing**
- Sandboxing concept (even a light version: run tools in a restricted dir / bwrap on 4 GB, never full Docker) [S10].
- EventStream architecture — UI and CLI as interchangeable clients [S10].
- Microagents = per-project instruction files (cheap personalization) [S11].

**Ideas to avoid**
- Docker sandbox per task on a 4 GB laptop — the sandbox alone eats the RAM budget [S13][S15-inline].
- Unlimited autonomous loops without iteration/cost budgets [S13].
- Expecting agent-grade SWE results from sub-8B local models [S11].

---

## 4. AnythingLLM (Mintplex-Labs)

**Problem it solves**
"Chat with your docs": a private, all-in-one ChatGPT for individuals/teams — RAG against your own documents, built-in agents, multi-user workspaces, works with any local or cloud LLM, runs locally by default with zero setup [S16].

**Architecture**
- Monorepo: Node server + web frontend + document collector processes; desktop app (Mac/Win/Linux) or Docker deployment [S16].
- Decoupled inference: connects to 40+ LLM providers — local via Ollama/LM Studio or cloud — over API; separate embedder provider; default LanceDB vector DB (embedded, "can handle anything you can throw at it"); SQLite storage [S14][S16].
- Document pipeline: connectors for GitHub, YouTube, Confluence, web scraping, local files (PDF/DOCX/TXT/MD/CSV/XLSX/PPTX + 50 code formats) [S16-inline: MintMCP guide].

**Memory management**
- Official docs have drifted: the older table recommends **2 GB RAM / 2-core CPU / 5 GB storage** minimum [S14-inline: older mdx revision, High]; the current docs page recommends 16 GB / 8-core "for a basic AnythingLLM experience" when running local LLMs, and notes AnythingLLM itself is light enough for a Raspberry Pi when models are external [S14].
- Docker minimum: 2 GB RAM / 2 cores / 5 GB storage (external models) [S16-inline].
- Community-measured base footprint ~600 MB for server stack [S15-inline: Skywork, Low].
- Everything model-related is offloaded by design: "Host a local LLM on another machine… AnythingLLM can connect to any LLM running anywhere via API" [S14].

**Tool use**
Built-in agents, custom agent skills, MCP support, REST API with Swagger; agent flows can call connectors/tools [S16][S16-inline].

**Personalization**
Workspaces (isolated document sets + chats + settings per topic), multi-user RBAC (Admin/Manager/Default), per-workspace agents [S16-inline].

**Biggest strengths**
Zero-setup RAG (LanceDB + embedders auto-configured); hyper-configurable; truly offline/air-gapped possible (local models + LanceDB + Whisper, telemetry disabled); client is light enough for Raspberry Pi; strong connectors [S14][S16].

**Biggest weaknesses**
- Security record: CVE-2025-44822 (prompt-injection), plus 2026 reports of SSRF via agent flow API, SQL injection in SQL agent plugin, unauthenticated secrets exposure (huntr) [S16-inline: huntr/mintplex-labs listing, 2026, https://huntr.com/repos/mintplex-labs/anything-llm, Med].
- RAG quality depends heavily on embedder choice (community test: 77% citation match with ada-002 vs 30–43% with nomic-embed-text) [S16-inline].
- Docs version drift makes real requirements ambiguous [S14][S16-inline].

**Ideas worth borrowing**
- Decouple client from inference: app stays tiny, model server is pluggable — the exact pattern a 4 GB laptop needs (run app + remote/small model) [S14].
- Workspace isolation for different document sets/chat contexts [S16-inline].
- Air-gapped checklist: local models + embedded vector DB + disable telemetry [S16-inline].
- Embedded LanceDB instead of a vector-db server process [S14].

**Ideas to avoid**
- Full Docker stack on the same 4 GB machine as a local model [S14][S16-inline].
- Default embedder/collector choices on constrained RAM — watch per-process ML model loads [S16-inline].
- Treating the agent/tool surface as safe from prompt injection without sandboxing [S16-inline].

---

## 5. OpenWebUI (open-webui)

**Problem it solves**
A self-hosted, extensible, "sovereign AI" web interface for any LLM — local (Ollama) or cloud (OpenAI-compatible) — with tools, RAG, memory, multi-user, and offline capability [S17][S18].

**Architecture**
- Single Python (FastAPI/Svelte) container serving a web UI; spawns many worker processes; connects to Ollama/OpenAI-compatible endpoints over HTTP; optional bundled embedding (SentenceTransformers), Whisper STT, and LiteLLM proxy; SQLite or PostgreSQL [S17][S18].
- Multi-client: browser, PWA (offline-capable), mobile [S17].

**Memory management (most documented project of the nine)**
- Idle container: ~500 MB cold start, often >1 GB, observed >4 GB, with ~15 worker processes [S18 — community, High-reliability repo]. Official docs confirm the defaults are the problem.
- Trim recipe (official): offload embeddings/STT to Ollama or external engines → idle drops from ~750 MB to ~300 MB [S18][S19]. On a Raspberry Pi 4, idle >1 GB → ~200 MB [S19].
- Hidden OOM trap: unset `DATABASE_POOL_SIZE` falls back to a **512-connection SQLite pool**, each connection growing up to ~64 MB page cache (+256 MB mmap window) — a connection-fanning workflow OOM-kills a 1 GB container. Fix: `DATABASE_POOL_SIZE=8`, `DATABASE_SQLITE_PRAGMA_CACHE_SIZE=-2000`, `DATABASE_SQLITE_PRAGMA_MMAP_SIZE=0` [S17].
- Local Whisper ~500 MB RAM; local SentenceTransformers ~500 MB per worker [S17].
- Background task models can be tiny: official weak-hardware picks are qwen3:1b / gemma3:1b / llama3.2:3b [S17].

**Tool use**
Custom Python tools, "Functions" (pipe/filter/action), MCP servers (registered per-model), RAG with multiple embedders, code interpreter, calendar + automations [S17].

**Personalization**
Persistent user memory ("the AI remembers facts about you across conversations"), per-user history, admin-controlled model access, calendar/scheduling [S17].

**Biggest strengths**
Fully offline-capable; richest feature surface of the web UIs; model-agnostic; the official docs actually document RAM anti-patterns in detail (rare); PWA/mobile [S17].

**Biggest weaknesses**
- Default footprint is heavy: 500 MB–1 GB+ idle is the norm before tuning [S18].
- Many defaults trigger constant inference on weak machines: autocomplete on every keystroke, follow-up-question generation, title/tag generation [S17].
- `THREAD_POOL_SIZE` default (40) causes whole-app freezes under modest concurrency even when CPU/RAM look fine [S17].
- Enormous env-var surface; SQLite default config is a production OOM hazard [S17].

**Ideas worth borrowing**
- Kill-switch env vars for every background-inference feature (autocomplete off = biggest win) [S17].
- Tiny task model (1–3B) for titles/summaries/autocomplete separate from chat model [S17].
- Official "Profile: Max Privacy on Weak Hardware (<4 GB RAM)" — embeddings on CPU via SentenceTransformers, zero cloud [S17].
- Embedding/STT offload to the same Ollama instance to avoid duplicate in-process ML loads [S17][S19].

**Ideas to avoid**
- Default SQLite pool settings on 4 GB (OOM killer) [S17].
- Bundling Whisper or per-worker embedding models in-process [S17].
- Per-keystroke autocomplete with a local model [S17].

---

## 6. Continue.dev

**Problem it solves**
Open-source GitHub-Copilot-alternative: chat + autocomplete + agent mode inside VS Code/JetBrains with total model freedom, including fully local models [S20].

**Architecture**
- IDE extension (TypeScript) with a WebView GUI living inside the IDE process; **no separate server** — Continue is a client that calls model endpoints directly [S20-inline: DeepWiki "Continue system architecture", 2026-04-22, Med].
- Config is a single file: `~/.continue/config.json` (or YAML) — version-controllable, shareable; workspace-level `.continue/mcpServers/` blocks [S20].
- Local models via Ollama/LM Studio pointed at `http://localhost:11434` etc. [S20-inline: dev.to "How to Use AI Models Locally in VS Code with the Continue Plugin", 2026-01-16, Med].

**Memory management**
- Runs inside the IDE process, so RAM is counted against VS Code; community guides say 8 GB RAM min, 16 GB recommended for local models [S20-inline: dev.to, Med].
- Documented VRAM inefficiency: same qwen2.5-coder:7b model used **9.5 GB VRAM via Continue vs 6 GB via the Ollama CLI** — ~3.5 GB overhead from duplicated contexts/parallel requests (closed as a known area) [S21 — community, High-reliability repo].

**Tool use**
Full MCP client since v0.9 (stdio, SSE, streamable-HTTP; local + remote); can import Claude/Cursor/Cline MCP JSON configs directly; context providers; autocomplete + chat + agent loops [S20].

**Personalization**
Custom instructions, per-project config, config-as-code; models/tools per workspace [S20].

**Biggest strengths**
Model-agnostic (local or cloud, one config); MCP ecosystem compatibility (configs are portable); zero extra server process; JSON config is diffable/shareable [S20].

**Biggest weaknesses**
- **Acquired by Cursor (2026)** — future independence/roadmap uncertain; official site now redirects to Cursor messaging [S22].
- No bundled model runtime (needs Ollama/LM Studio) [S20].
- VRAM duplication issue vs native runtimes [S21].
- IDE-bound: useless as a standalone desktop assistant; no memory/personalization features beyond code context [S20].
- MCP config management is JSON-only, no GUI [S20-inline: WebMCPGuide, 2026-03-26, Med].

**Ideas worth borrowing**
- Config-as-file (version-controllable assistant personality/tools) [S20].
- MCP config portability (read Claude/Cursor configs directly) [S20].
- Explicit guidance to use function-calling-tuned models for tools (llama3.1:8b, mistral-nemo, qwen2.5-coder) [S20-inline: WebMCPGuide, Med].

**Ideas to avoid**
- Building the product on top of a just-acquired vendor's roadmap [S22].
- Running the same model through two contexts (client + server) — double memory [S21].
- Adding a GUI-managed-in-IDE assistant to a 4 GB machine if the IDE itself already eats RAM.

---

## 7. Jan (janhq)

**Problem it solves**
An open-source, 100%-offline ChatGPT replacement for everyday users: download a model, chat privately, no telemetry, data never leaves the device [S23][S24].

**Architecture**
- Desktop app (Electron + React; ~43k stars) wrapping the **Cortex** inference engine (cortex.cpp: llama.cpp + TensorRT-LLM + ONNX backends) [S23][S24].
- Local OpenAI-compatible API server on `localhost:1337` so any tool can use Jan as a backend [S24].
- Jan Server / Cortex container for headless/cloud-GPU deployment (server min ~16 GB RAM) [S24-inline: Clore.ai "Jan.ai Offline Assistant" guide, 2026-02-20, Med].

**Memory management**
- Vendor/community requirements: macOS 8 GB RAM minimum for 3B-parameter models, 16–32 GB for larger; Windows/Linux GPU acceleration needs CUDA/ROCm installed on demand [S24]. 7–8B models generally listed at 8 GB RAM minimum, 16 GB+ recommended [S24-inline: LocalAlternative "Best ChatGPT Alternatives" 2026-02-09, Med].
- As an Electron app, Jan carries a Chromium+Node baseline of roughly 120–500 MB before any model loads (general Electron behavior, widely reported) [S25-inline: XDA "I'm sick of every PC program turning into an Electron app", 2025-11-26, Med].
- Inference memory = model weights + context via llama.cpp; the engine auto-offloads layers to GPU when present [S24].

**Tool use**
Extensions system; OpenAI-compatible API for tools; MCP via extensions (community use cases: browser MCP, filesystem tools); agentic research in-conversation [S24-inline: OpenApps].

**Personalization**
Model switching, thread history, local chat; assistants/threads for personas; strictly local data [S23][S24].

**Biggest strengths**
Polish ("closest thing to a local ChatGPT"); one-click model downloads from an in-app hub; offline-by-default privacy; open source; multiple inference backends (incl. MLX on Apple via Cortex) [S23][S24].

**Biggest weaknesses**
- Electron base cost is heavy for 4 GB machines (hundreds of MB before inference) [S25-inline].
- Desktop-app-centric; headless/server story is newer and thinner than LM Studio's [S24-inline].
- GPU backends must be downloaded on demand (CUDA/ROCm) — first-run friction, big downloads.
- Smaller extension ecosystem than Open WebUI; RAG/history features less mature than AnythingLLM [S24-inline].

**Ideas worth borrowing**
- Local OpenAI-compatible API on a fixed port — every tool can target it [S24].
- On-demand backend installs (only pull CUDA/ROCm when needed) [S24-inline].
- One-click model hub with size/requirements shown per model [S24-inline].

**Ideas to avoid**
- An Electron shell for a 4 GB-targeted assistant (Chromium baseline alone) [S25-inline].
- Bundling multiple inference backends (llama.cpp + TensorRT-LLM + ONNX) — complexity and disk, little benefit on CPU-only hardware [S24].

---

## 8. LM Studio

**Problem it solves**
Run open-weight LLMs locally with a polished desktop GUI: model discovery/download from Hugging Face, chat, local OpenAI-compatible server, and now headless/CI/server modes [S26].

**Architecture**
- Desktop app wrapping llama.cpp (GGUF) and Apple MLX on Apple Silicon; local OpenAI-compatible API on `localhost:1234`; CLI (`lms`) and headless daemon (`llmster`, added in 0.4.x); LM Link encrypted P2P mesh to remote instances [S26][S27].
- Model lifecycle is explicit and server-grade: load/unload API, context length, GPU offload (`offload_kv_cache`), flash attention, MoE expert count, memory estimation **without loading**, JIT loading with idle TTL and auto-evict [S26][S28-inline: AnswerOverflow "LM Studio JIT + Auto-Evict Setup", 2026-03-06, Med (community)].

**Memory management**
- Official mins: macOS 8 GB (16+ recommended), Windows 16 GB min / 32 GB recommended, Linux 16 GB min / 32 GB recommended [S27]. These make LM Studio officially *not* a 4 GB-laptop product.
- RAM ≈ weights + KV cache (grows with context); VRAM rules of thumb: 4–6 GB → 3–4B models Q4; 8–12 GB → 7–14B; 16–24 GB → 13–30B [S27].
- Spill to system RAM is catastrophic: Gemma 3 27B overflowing into 6 GB RAM ran at 1.57 tok/s vs 46.45 tok/s fully in VRAM; general rule is "up to 30× slower" [S27].
- Documented regression (0.3.31): each loaded model allocates ~model-disk-size of *system* RAM regardless of GPU (still open across 2026) [S29 — community, High-reliability repo].
- MLX backend: models load ~3× faster (<10 s vs ~30 s), 26–30% faster generation, less memory on Apple Silicon [S27].

**Tool use**
MCP client since 0.3.17 (local + remote servers, `mcp.json`, per-server separate process, **per-tool approval dialogs** with edit/always-allow/deny) [S26]; function calling via API; offline RAG chat with documents [S26-inline: EveryDev "LM Studio" profile, 2026, Med].

**Personalization**
Per-model settings/prompt templates; model organization; server configuration for agent backends [S26][S27].

**Biggest strengths**
Best-in-class UX; explicit memory lifecycle controls (JIT, TTL, auto-evict, load-time memory estimation) that no other project ships [S26][S27][S28-inline]; clear quantization guidance; MCP with safety confirmations [S26].

**Biggest weaknesses**
- 16 GB min on Windows/Linux — tuned for GPU machines, not 4 GB laptops [S27].
- Closed source (freeware, not OSS) — no forking for Project Sparrow [S26-inline].
- RAM-allocation regression (issue #1198) shows memory accounting can silently go wrong [S29].
- Spill behavior makes RAM miscalculation brutal (30×) [S27].

**Ideas worth borrowing**
- JIT loading + idle-TTL + auto-evict: load the model only for inference, evict by policy — the single most transferable memory idea in this research [S26][S28-inline].
- "Estimate memory without loading" before pulling a model [S26].
- Tool-call confirmation dialog (inspect, edit args, allow-once/always) [S26].
- MoE/offload/flash-attention knobs exposed per model [S26].

**Ideas to avoid**
- Oversizing models to "fit" via spill — 30× slowdown [S27].
- Silent RAM allocation on load (regression pattern) — always verify with real RSS, not the UI [S29].

---

## 9. Ollama

**Problem it solves**
One-command local LLM serving for developers: abstracts model weights, quantization, and llama.cpp runtime behind a CLI and OpenAI-compatible REST API — the de-facto model server for everything else in this list [S30][S31].

**Architecture**
- Go server wrapping llama.cpp runners; `ollama pull/run`; REST API on `localhost:11434`; automatic GPU offload when present, CPU-only otherwise; Modelfiles for custom prompts/templates/context; model registry with quant variants [S30-inline: Skywork, Low].
- Headless by design — no UI, no personalization; that's what the companion apps provide [S30-inline].

**Memory management (most directly relevant to Project Sparrow)**
- Base server footprint ~150 MB idle with no model loaded [S30-inline: Skywork, Low].
- **mmap on by default**: model weights are memory-mapped from disk, not fully resident; `--mmap 0` forces full RAM load [S31].
- **keep_alive**: models stay loaded 5 minutes after last request by default (`OLLAMA_KEEP_ALIVE`, default `5m` in `envconfig/config.go`); `keep_alive: 0` unloads immediately; `-1` pins; `OLLAMA_MAX_LOADED_MODELS` caps resident count; `/api/ps` shows residency/expiry [S32][S33-inline: Instagit code deep-dive of ollama/ollama, 2026-02-24, Med].
- Cold-start reload from disk: 30–90 s for 7B-class models [S34-inline: fahryrozy "Open WebUI Setup & AI Memory Management", 2026-06-01, Med].
- Loaded-model RAM for qwen2.5:7b ≈ 4.7 GB; an 8 GB machine budget: OS+services ~600 MB, Ollama model 4.7 GB, WebUI ~400 MB → ~1.8 GB free; model unloaded → ~1 GB total [S34-inline].
- Context window is RAM: default 2048 tokens; OpenHands requires 32,768 (`OLLAMA_CONTEXT_LENGTH`) — bigger context = bigger KV cache [S11][S30-inline].

**Tool use**
API supports OpenAI-style tools/function calling when the model supports it (e.g., Hermes 3 via Ollama ≥0.5); older Ollama silently drops the tools field (Ollama <0.5) [S4][S33-inline]. No agents, no MCP server of its own — it is the backend.

**Personalization**
None natively; Modelfiles embed system prompts/templates per model; companions add memory [S30-inline].

**Biggest strengths**
Zero-config; tiny idle footprint; the whole ecosystem (AnythingLLM, Open WebUI, Continue, OpenCode, Hermes Agent) speaks its API; fine-grained memory lifecycle control; quantization built in [S30-inline][S31][S32].

**Biggest weaknesses**
- No UI/personalization — always needs a companion [S30-inline].
- Default 5-minute unload causes 30–90 s cold starts in chatty use [S32][S34-inline].
- `keep_alive=-1` on multiple models → load failures instead of eviction [S32-inline: Markaicode "Configure Ollama Keep-Alive", 2026-03-12, Med].
- Docs env-var names churn between releases [S32].

**Ideas worth borrowing**
- mmap weights by default (idle RAM ≈ 0 for the model) [S31].
- keep_alive with per-request override: unload the model when the assistant is idle — essential on 4 GB [S32][S34-inline].
- `/api/ps` residency introspection for a RAM-aware UI [S32].
- Modelfile = declarative system prompt + context settings [S30-inline].

**Ideas to avoid**
- `keep_alive=-1` on 4 GB (nothing else will fit) [S32-inline].
- Default 5-minute TTL for an interactive assistant — tune to session length [S32].
- 32k context on a small model without checking KV-cache cost [S11].

---

## Comparison table

| Project | Idle RAM (app only) | Model size support | Offline ability | Tool ecosystem |
|---|---|---|---|---|
| **Hermes** (model + agent) | Agent ~300–600 MB [inline openclawlaunch]; model needs 4–24+ GB RAM [S5] | 3B–8B usable ≥8 GB RAM; tool-calling needs ≥24 GB per docs [S4][S5] | Full (weights local via Ollama) [S5] | XML function calling, MCP in Agent, skills, cron [S3][S6-inline] |
| **OpenCode** | <200 MB (indicative) [inline Cloudzy] | Any (delegates to server) [S7] | Full with local endpoint [S9] | Built-in shell tools, LSP, MCP, plugins, sub-agents [S8] |
| **OpenHands** | App min 4 GB [S12]; realistic 16–32 GB w/ Docker [S13] | Cloud-first; local needs 16 GB VRAM/32 GB unified [S11] | Partial (Docker + local LLM officially "limited") [S11] | Bash/browser/file tools, MCP, microagents, GitHub Action [S10][S11] |
| **AnythingLLM** | ~600 MB server stack [inline Skywork]; min 2 GB [S14-inline] | Any, decoupled (local or remote) [S14] | Full (air-gapped recipe) [S16-inline] | Agents, skills, MCP, connectors, REST API [S16] |
| **OpenWebUI** | 500 MB–1 GB+ default; ~200–300 MB tuned [S18][S19] | Any via Ollama/OpenAI [S17] | Full (HF_HUB_OFFLINE) [S17-inline] | Python tools, Functions, MCP, RAG, automations [S17] |
| **Continue.dev** | Inside IDE process; 8 GB min advised [inline dev.to] | Any (Ollama/LM Studio/cloud) [S20] | Full via local models [S20] | MCP (portable configs), context providers, agent [S20] |
| **Jan** | Electron baseline ~120–500 MB [inline XDA]; +model | 3B on 8 GB; 7–8B on 8–16 GB [S24] | Full, offline by default [S23] | Extensions, MCP, OpenAI-compatible API [S24-inline] |
| **LM Studio** | Windows/Linux min 16 GB [S27] | 3–4B on 4–6 GB VRAM; 7–14B on 8–12 GB [S27] | Full [S26] | MCP client w/ approvals, function calling, RAG [S26] |
| **Ollama** | ~150 MB idle (model unloaded) [inline Skywork] | Everything llama.cpp supports; RAM = weights + KV [S31][S33-inline] | Full [S30-inline] | None built-in; API tools/function-calling; the backend everyone else uses [S4][S32] |

**Bottom line for 4 GB:** Only Ollama (as engine), OpenCode-style thin clients, and AnythingLLM's decoupled-client pattern fit comfortably. Everything with an Electron shell (Jan), a web UI stack (OpenWebUI default), or Docker (OpenHands) must be stripped, tuned, or avoided.

---

## Patterns

### Common strengths across projects
1. **OpenAI-compatible API is the universal glue.** Ollama, LM Studio, Jan, AnythingLLM, OpenWebUI, OpenCode, Continue, Hermes Agent all speak it — a Project Sparrow core should, too [S7][S20][S24][S26][S30-inline].
2. **Model server decoupled from UI/client.** AnythingLLM explicitly runs the app on tiny machines by pointing at a model elsewhere; OpenCode/Continue/OpenWebUI treat the model as a remote resource [S14][S7][S17]. This is the single most important architectural pattern for 4 GB.
3. **MCP became the standard tool layer** — adopted by every project above except bare Ollama; unified tool registries with permission gates are the norm [S8][S17][S20][S26][S5-inline].
4. **Quantization + memory-mapped weights are the baseline** (llama.cpp everywhere; Ollama mmap default) [S31][S4].
5. **Explicit model lifecycle control wins**: Ollama keep_alive, LM Studio JIT/TTL/auto-evict, per-request unload [S32][S26][S28-inline].
6. **Tiny task models** (1–3B) for titles/summaries/autocomplete while the chat model is bigger [S17].
7. **Local-first storage**: SQLite for sessions/history (OpenCode), FTS5 memory recall (Hermes Agent), LanceDB embedded (AnythingLLM) [S8][S5-inline][S14].
8. **Config as versioned files** (Continue config.json, OpenCode opencode.json, Modelfiles) [S20][S7][S30-inline].
9. **Permission systems for tools** (allow/deny/ask; LM Studio's per-tool confirm dialogs) [S8][S26].

### Common mistakes across projects
1. **Electron/Chromium baselines** (Jan, desktop apps generally): 100–500 MB before any model loads [inline XDA][S24].
2. **In-process ML model loads**: OpenWebUI loading embeddings/Whisper per worker (hundreds of MB each, 500 MB+ for Whisper) [S17][S18].
3. **Pathological DB defaults**: OpenWebUI's 512-connection SQLite pool × 64 MB page cache OOM-killing small containers [S17].
4. **Per-keystroke / background inference defaults** (autocomplete, follow-up generation) with no kill switches documented for weak hardware [S17].
5. **Duplicate memory across processes**: Continue's client duplicating the Ollama model's VRAM (9.5 GB vs 6 GB) [S21]; LM Studio's RAM-allocation regression (~model size) [S29].
6. **Docker as default runtime** (OpenHands): sandbox overhead + base images make 4 GB machines swap [S13][S15-inline].
7. **Silent failure modes**: Hermes tool-call templates silently breaking; Ollama <0.5 silently dropping `tools` [S4].
8. **Sizing fiction**: docs recommend 16 GB+ RAM as "minimum" (AnythingLLM current page, LM Studio Windows/Linux) or lack numbers entirely (OpenHands issue #6230) [S14][S27][S15-inline].
9. **Autonomous loops without budgets** — OpenHands/agent frameworks burn tokens and RAM unbounded [S13].
10. **VRAM→RAM spill cliffs**: LM Studio 30× slowdown when the model doesn't fit [S27].

---

## Bibliography

1. **Hermes 3 Technical Report** — Nous Research — 2024-08-14 — https://arxiv.org/abs/2408.11857 — **High** — Hermes 3 = full-parameter fine-tunes of Llama 3.1 (8B/70B/405B); function-calling standard (<tools>/<tool_call>/<tool_response>); plan-agent template (RESTATEMENT/REASONING/PLAN/PYDANTIC_SCHEMAS/DIAGRAM); <co> citation tags for RAG; neutral alignment.
2. **Hermes 3 (product page)** — Nous Research — 2025-06-13 — https://nousresearch.com/hermes3 — **High** — Long-term context retention, complex roleplay/internal monologue, enhanced agentic function calling; trained to follow system prompts adaptively.
3. **NousResearch/Hermes-Function-Calling (GitHub)** — NousResearch — 2024-02-24 — https://github.com/NousResearch/Hermes-Function-Calling — **High** — Reference repo for XML tool schemas, JSON mode with Pydantic schemas, GOAP scratch_pad template, <tool_response> loop.
4. **Run Hermes Agent Locally: Everything You Need 2026** — Mark (Markaicode, individual dev blog) — 2026-04-30 — https://markaicode.com/hermes-agent-requirements/ — **Med** — Hermes 3 8B Q4_K_M: 8 GB RAM min / 6 GB VRAM; <8 GB RAM → swap thrashing, 60 s+ latency; ~15–20 tok/s CPU-only on 8-core; Ollama <0.5 silently strips tools field; template mismatches silently break tool calls. Tested on RTX 4090 and M2 Max.
5. **Run Hermes Locally with Ollama (Hermes Agent docs)** — Nous Research — 2026 — https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup — **High** — Model RAM table: llama3.2:3b ~2 GB disk / 4+ GB RAM (no tools); gemma2:9b ~5 GB / 8+ GB (no tools); gemma4:31b ~20 GB / 24+ GB (tools); 64k context required for agentic work; Ollama default 5-min unload behavior.
6. **Memory Providers (Hermes Agent docs)** — Nous Research — 2026 — https://hermes-agent.nousresearch.com/docs/user-guide/features/memory-providers — **High** — hindsight_reflect cross-memory synthesis; automatic retention of full turns incl. tool calls; session-level document tracking.
7. **OpenCode — The open source AI coding agent** — OpenCode / anomalyco — 2026 — https://opencode.ai — **High** — 160k+ stars; TUI/desktop/IDE clients; 75+ providers via Models.dev; privacy (no server-side code storage); Zen models; LSP-enabled.
8. **Dissecting OpenCode — 10 Design Elements Every Coding Agent Developer Should Know** — shibuiwilliam (GitHub gist) — 2025 — https://gist.github.com/shibuiwilliam/1d1466b24cb5c8f0d9367f2c75c9c064 — **Med** — Client-server (Hono HTTP + SSE); OpenTUI (Zig+SolidJS, 60 fps); unified tool registry incl. MCP; SQLite per project; allow/deny/ask permissions; context compaction at 95%; 20+ plugin hooks; LSP diagnostics in read tool.
9. **OpenCode VPS (FAQ: RAM)** — Cloudzy (vendor) — 2026 — https://mycalcu.com/opencode-vps — **Low** — "OpenCode itself uses minimal RAM, under 200 MB"; 2 GB VPS comfortable; vendor FAQ, indicative only.
10. **Runtime Architecture (OpenHands docs)** — All Hands AI — 2026 — https://docs.openhands.dev/openhands/usage/architecture/runtime — **High** — Docker runtime sandbox with ActionExecutor (bash, browser, Jupyter); EventStream; backend↔container REST; sandbox rationale (security, consistency, resource control).
11. **Local LLMs (OpenHands docs)** — All Hands AI — 2026 — https://docs.all-hands.dev/usage/llms/local-llms — **High** — Local LLM = limited functionality; GPUs "highly recommended"; Devstral needs 16 GB VRAM or 32 GB unified Mac; OLLAMA_CONTEXT_LENGTH must be ≥32,768.
12. **Setup / System Requirements (OpenHands docs)** — All Hands AI — 2026 — https://docs.openhands.dev/openhands/usage/run-openhands/local-setup — **High** — "Modern processor and a minimum of 4 GB RAM is recommended"; Docker mandatory; macOS/Linux/WSL2.
13. **What is OpenHands? (Macrostack brief)** — Macrostack — 2026 — https://www.macrostack.net/tool/openhands — **Med** — Heaviest setup of compared tools; 16 GB practical minimum, 32 GB comfortable; long autonomous runs token-hungry; browser UI; MIT license.
14. **System Requirements (AnythingLLM docs)** — Mintplex Labs — 2026-06-24 — https://docs.anythingllm.com/installation-desktop/system-requirements — **High** — Current page: 16 GB RAM / 8-core recommended for desktop with local LLMs; cloud-LLM client "very lightweight," Raspberry Pi-capable; tip to host LLM on another machine; LanceDB default. (Older revision of same page: 2 GB / 2-core / 5 GB — docs have drifted.)
15. **AnythingLLM: Complete Guide** — MintMCP (vendor blog) — 2026-07-28 — https://www.mintmcp.com/blog/anythingllm — **Med** — Docker min 2 GB RAM/2-core/5 GB; CVE-2025-44822 disclosed 2025-07; embedder citation test 77% (ada-002) vs 30–43% (nomic); air-gapped deployment recipe; 40+ LLM providers; workspaces + RBAC.
16. **Optimization, Performance & RAM Usage (Open WebUI docs)** — Open WebUI — 2026 — https://docs.openwebui.com/troubleshooting/performance/ — **High** — Weak-hardware profiles; disable autocomplete (per-keystroke inference), follow-up/title/tag generation; SQLite default pool 512 connections × ~64 MB page cache + 256 MB mmap can OOM 1 GB containers (fix DATABASE_POOL_SIZE=8, CACHE_SIZE=-2000, MMAP=0); Whisper ~500 MB RAM; local task models qwen3:1b/gemma3:1b/llama3.2:3b; THREAD_POOL_SIZE starvation.
17. **Memory usage of the WebUI (Issue #2582)** — 9SMTM6, open-webui GitHub (community) — 2024-05-26 — https://github.com/open-webui/open-webui/issues/2582 — **High (community)** — Idle container 500 MB cold start, often >1 GB, >4 GB observed; ~15 worker processes; RAG_EMBEDDING_ENGINE/AUDIO_STT_ENGINE=external cuts ~750 MB → ~300 MB.
18. **Reduce RAM Usage (Open WebUI docs)** — Open WebUI — 2026 — https://openwebui-three.vercel.app/en/tutorials/tips/reduce-ram-usage — **High** — Raspberry Pi 4 (v0.3.10): idle >1 GB → ~200 MB by slimming ML dependencies/offloading engines.
19. **Ollama Memory Management: Why Models Keep Loading** — SumGuy (developer blog) — 2026-06-09 — https://sumguy.com/ollama-memory-management/ — **Med** — Default keep_alive 5 min; OLLAMA_KEEP_ALIVE values (30s/2m/-1/0); keep_alive:0 force-unload on /api/generate|chat|embed; OLLAMA_MAX_LOADED_MODELS; ollama ps.
20. **Ollama Tuning Guide — RAM Management** — jameschrisa (GitHub) — 2025-09-26 — https://github.com/jameschrisa/Ollama_Tuning_Guide/blob/main/docs/ram-management.md — **Med** — mmap enabled by default = weights memory-mapped from disk (lower RAM, slightly slower); mmap disabled = full RAM load (more RAM, faster).
21. **Continue MCP servers (docs)** — Continue.dev — 2026 — https://docs.continue.dev/customize/mcp-tools — **High** — MCP since v0.9; config in ~/.continue/config.json and .continue/mcpServers/; transports stdio/SSE/streamable-HTTP; imports Claude/Cursor/Cline configs.
22. **High VRAM usage via Continue vs Ollama CLI (Issue #6609)** — aidinmc, continuedev/continue GitHub (community) — 2025-07-14 — https://github.com/continuedev/continue/issues/6609 — **High (community)** — qwen2.5-coder:7b: ~6 GB VRAM via Ollama CLI vs ~9.5 GB via Continue extension (Ubuntu 24.04, VS Code).
23. **Continue (acquired by Cursor)** — Continue.dev — 2026 — https://www.continue.dev/ — **High** — Official site: "Continue has been acquired by Cursor"; mission statement retained; roadmap now governed by Cursor.
24. **Jan (GitHub)** — janhq — 2026 — https://github.com/janhq/jan — **High** — Open-source offline ChatGPT alternative; 100% offline; privacy-first; desktop app; model library (Llama, Gemma, …); OpenAI-compatible API; extensions.
25. **Jan — Open Apps Pro** — Open Apps Pro — 2026 — https://openapps.pro/apps/jan — **Med** — macOS 8 GB min for 3B models, 16–32 GB for larger; localhost:1337 API; Cortex (llama.cpp/TensorRT-LLM/ONNX); MCP use cases; on-demand CUDA/ROCm installs.
26. **MCP in LM Studio (v0.3.17 blog)** — LM Studio — 2025-06-25 — https://lmstudio.ai/blog/lmstudio-v0.3.17 — **High** — MCP host since 0.3.17; local+remote servers via mcp.json; separate process per server; per-tool confirmation dialogs (approve/edit/deny, always-allow); ~/.lmstudio/mcp.json.
27. **LM Studio VRAM Requirements for Local LLMs** — LocalLLM.in (developer blog) — 2025-10-04 — https://localllm.in/blog/lm-studio-vram-requirements-for-local-llms — **Med** — Official-ish mins: macOS 8 GB (16+ rec), Windows 16 GB/32 GB rec, Linux 16 GB/32 GB rec; spill to RAM up to 30× slower (Gemma 3 27B: 1.57 vs 46.45 tok/s); MLX loads 3× faster, 26–30% faster gen; VRAM tiers 4–6 GB → 3–4B, 8–12 GB → 7–14B.
28. **Excessive RAM Allocation When Loading Models (Issue #1198)** — ishakmemiguven, lmstudio-ai/lmstudio-bug-tracker GitHub (community) — 2025-11-07 — https://github.com/lmstudio-ai/lmstudio-bug-tracker/issues/1198 — **High (community)** — LM Studio 0.3.31 allocates ~model-disk-size system RAM on load regardless of GPU/runtime; persisted across 2026; not visible in Task Manager.
29. **Load a model (LM Studio REST docs)** — LM Studio — 2026 — https://lmstudio.ai/docs/developer/rest/load — **High** — Load/unload API; context_length; offload_kv_cache; flash attention; num_experts; load_time_seconds reporting; memory estimation without loading.

### Inline-cited supplementary sources (all fields)
- **Hermes Agent System Requirements** — OpenClaw Launch (vendor guide) — 2026 — https://openclawlaunch.com/guides/hermes-agent-system-requirements — **Med** — Chat-only Hermes container 300–600 MB resident; browser harness 1.2–1.8 GB peak; 2–4 GB RAM recommended.
- **AI CLI Agent Benchmark (Arcana vs OpenCode vs Hermes)** — Arcana — 2026-07-26 — https://arcana.otnelhq.com/docs/benchmark — **Med** — OpenCode startup ~0.96 s; 4 tool calls on coding task; methodology published; competitor-run.
- **OpenCode CLI Cheat Sheet** — Josphat Mutai, ComputingForGeeks — 2026-07-23 — https://computingforgeeks.com/opencode-cli-cheat-sheet — **Med** — First-launch SQLite migration 10–30 s; Bun requires AVX2 (crashes on VMs without it).
- **OpenCode Node.js runtime request (Issue #10860)** — anomalyco/opencode GitHub (community) — 2026-01-27 — https://github.com/anomalyco/opencode/issues/10860 — **High (community)** — Bun stability issues on NFS/Termux/non-POSIX; duplicates list of runtime crashes.
- **The OpenHands Software Agent SDK (arXiv)** — All Hands AI — 2025-11-05 — https://arxiv.org/html/2511.03690v1 — **High** — V0 sandbox-centric monolith vs V1 modular SDK; MCP/tool duplication problems; Temporal overkill note.
- **OpenHands Remote Runtime** — All Hands AI — 2026 — https://runtime.all-hands.dev/ — **High** — 1 RCU = 1 CPU + 4 GB RAM; $0.35/RCU-hour; sandbox/browser/file-editing capabilities.
- **Skywork: OpenClaw vs Ollama/LM Studio/Jan/AnythingLLM (RAM comparison)** — Skywork (SEO content) — 2026 — https://skywork.ai/skypage/en/openclaw-ollama-llm-setup/2051944032365391872 — **Low** — Base footprints: Ollama ~150 MB, LM Studio ~800 MB, AnythingLLM ~600 MB; Ollama = llama.cpp Go wrapper; LM Studio = native llama.cpp; OpenHands local LLM "12 GB VRAM + 64 GB RAM" claim.
- **OpenHands minimum requirements (Issue #6230)** — neubig, OpenHands GitHub (community) — 2025-01-13 — https://github.com/OpenHands/OpenHands/issues/6230 — **High (community)** — Users requested documented disk/RAM/CPU; no official numbers existed at the time; lazy-loading Chromium/Jupyter suggested.
- **Open WebUI Setup & AI Memory Management on Ubuntu Server** — fahryrozy (Medium, community) — 2026-06-01 — https://fahryrozy.medium.com/open-webui-setup-ai-memory-management-on-ubuntu-server-ceed18ac611a — **Med** — qwen2.5:7b ≈ 4.7 GB RAM loaded; keep-alive strategies (-1/10m/0); cold start 30–90 s; 8 GB machine budget: OS ~600 MB + model 4.7 GB + WebUI ~400 MB = ~1.8 GB free.
- **LM Studio JIT + Auto-Evict Setup for Single-GPU Multi-Model** — GEDD, AnswerOverflow (community forum) — 2026-03-06 — https://www.answeroverflow.com/m/1479381042946379881 — **Med (community)** — JIT loading ON lists all models; auto-evict max 1 JIT model in VRAM; idle TTL 10–30 min default, per-request ttl override; queueing behavior.
- **I'm sick of every PC program turning into an Electron app** — Adam Conway, XDA — 2025-11-26 — https://www.xda-developers.com/sick-every-pc-program-electron-app/ — **Med** — Electron apps routinely use hundreds of MB idle (Slack/Teams/Discord); Chromium-per-app baseline; native/Qt/Flutter alternatives.
- **How to Use AI Models Locally in VS Code with the Continue Plugin** — Manikandan, DEV Community — 2026-01-16 — https://dev.to/manikandan/how-to-use-ai-models-locally-in-vs-code-with-the-continue-plugin-with-multi-model-switching-3na0 — **Med** — 8 GB RAM min, 16 GB recommended for Continue + local models; Ollama integration walkthrough.
- **Jan.ai Offline Assistant (Clore.ai guide)** — Clore.ai (vendor) — 2026-02-20 — https://docs.clore.ai/guides/ai-platforms-and-agents/jan — **Med** — Jan Server min 16 GB RAM/12 GB VRAM tiers; ports 1337 (API) + 39281 (Cortex); backend switching llama.cpp ↔ TensorRT-LLM.
- **OpenHands (Lemonade Server docs)** — AMD — 2026 — https://lemonade-server.ai/docs/integrations/open-hands/ — **Med** — "Compute requirements for this application is very high"; discrete GPU ≥16 GB VRAM or Strix Halo ≥64 GB RAM recommended for local models; 32,768-token context guidance.
- **LM Studio profile** — EveryDev — 2026 — https://www.everydev.ai/tools/lm-studio — **Med** — Closed-source freeware; lms CLI; llmster headless daemon (0.4.0); LM Link mesh; SDKs; MCP client; document RAG.
- **Hermes Agent (CrabTalk survey)** — CrabTalk — 2026-03-14 — https://crabtalk.ai/blog/hermes-agent-survey — **Med** — ReAct loop; 5 memory layers; 6 execution backends; MCP built in; setup complexity (Python + model server).
- **Hermes Agent (GitHub)** — nousresearch/hermes-agent — 2026 — https://github.com/nousresearch/hermes-agent — **High** — Agent loop, skills, cron, context files, CLI; 225k stars; migratable from OpenClaw.
- **AnythingLLM (hunters listing)** — huntr — 2026 — https://huntr.com/repos/mintplex-labs/anything-llm — **Med** — CVE-2025-44822 class issues; 2026 reports: unauth /v1/system/env-dump, RCE via unsandboxed require(), SSRF via agent flow, SQL injection in SQL agent plugin.
- **Continue.dev MCP Server Setup Guide (2026)** — WebMCPGuide — 2026-03-26 — https://webmcpguide.com/articles/continue-dev-mcp-server-setup-2026 — **Med** — MCP since v0.9; config structure; tool-calling model recommendations (llama3.1:8b, mistral-nemo, qwen2.5-coder); idle MCP overhead negligible.
- **Ollama keep_alive parameter deep dive** — Instagit (auto-generated from ollama/ollama source) — 2026-02-24 — https://instagit.com/ollama/ollama/what-keep-alive-parameter-affect-model-memory-usage — **Med** — Default 5m in envconfig/config.go; expireTimer in server/sched.go; keep_alive affects both RAM and VRAM; verified against source.
- **Configure Ollama Keep-Alive** — Mark (Markaicode) — 2026-03-12 — https://markaicode.com/ollama-keep-alive-memory-management — **Med** — keep_alive=-1 + second model → load failure, not eviction; /api/ps view; docker env passing.
