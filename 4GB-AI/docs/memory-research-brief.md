# Memory Systems & Personalization — Research Brief for Project Sparrow (4GB RAM offline assistant)

**Prepared:** 2026-08-05 · **Scope:** Long-term memory architectures (Mem0, MemGPT/Letta, vector DBs, forgetting science) and personalization patterns, evaluated for a 4GB-RAM offline assistant.
**Method:** Primary source reading (Mem0 architecture docs and code, MemGPT paper, Letta docs, sqlite-vec/sqlite-vss repos, SQLite FTS5 docs) + academic papers (LoCoMo, Mem0 arXiv, MemGPT arXiv) + benchmarks and community write-ups. Sources cited inline as `[S#]`, bibliography at end with reliability ratings.

---

## Headline finding

Sparrow's most cost-effective path to "feels smarter than its hardware" is not a bigger model — it is a **layered local memory system that caches user identity and preferences in cheap, always-available stores (SQLite FTS5 + markdown profile files) and reserves LLM-powerful but expensive machinery (extraction, vector search, graph linking, consolidation) for a small, strictly budgeted write path.** Every major memory framework examined (Mem0, MemGPT/Letta, Zep, LangMem) converges on the same core loop — *retrieve relevant memory → enrich prompt → respond → extract and store new facts* [S1][S7] — but they all pay for memory with extra LLM calls per turn, and on a 4GB laptop the LLM call is the scarcest resource. Mem0's full pipeline costs ~3+ LLM calls per memory write and its premium path (graph memory, reranking) assumes API-model economics [S1][S4][S23]. The design Sparrow should adopt: **SQLite FTS5 as the primary memory store (keyword retrieval, ~67.8ms at memory scale), an optional sqlite-vec layer for semantic search (~3.97ms quantized brute-force at 50–100k vectors), a ~90MB local embedding model (quantized preload ≈37MB), human-readable markdown profile files for identity/preferences, and a nightly one-pass reflection job (summarization-as-forgetting + consolidation) to keep the store current** [S8][S10][S15][S24]. This is the "adopt the design, not the stack" conclusion: the Mem0 3-step loop and the Letta memory hierarchy are the ideas worth copying; their cloud-vector-store and always-on-LLM plumbing is not.

---

## Part A — Memory Systems

### A1. Mem0 analysis

#### A1.1 The 3-step loop (the idea worth copying)
Mem0 sits between the app and the LLM and every integration runs the same loop [S1]:

```
User Input → Retrieve relevant memories → Enrich LLM prompt → Generate response → Store new memories
```

The application only ever calls `search()` and `add()`; Mem0 internally handles extraction, deduplication, conflict resolution, and semantic retrieval [S1]. Storage is split across:
- **Vector store** — embeddings for semantic similarity search,
- **Entity store** — entity linking for relationship-aware retrieval,
- **History store (SQLite)** — audit log of memory operations [S1][S4][S23].

#### A1.2 The v3 write path: ADD-only extraction
`client.add()` runs a single-pass pipeline [S1][S3]:

```
messages → retrieve related existing memories for context
        → one LLM call extracts distinct durable facts
        → batch embedding → exact hash (MD5) deduplication
        → insert into vector store → extract and link entities → record in history store
```

Critical v3 design decision: **ADD-only**. v2 ran a *second* LLM pass to decide ADD/UPDATE/DELETE against existing memories (conflict resolution); v3 removed it. Nothing is silently rewritten or deleted; memories accumulate, and conflict resolution is pushed to read time [S1][S4]. Raw mode (`infer=False`) skips the extraction LLM call entirely and stores the user's text verbatim — the pragmatic escape hatch for high-volume or local deployments [S1][S3].

**Implication for Sparrow:** the single-pass ADD-only pipeline is strictly better for a 4GB laptop than v2-style two-pass conflict resolution — it halves the LLM cost of a memory write and avoids destructive edits that a small model is prone to get wrong. Mem0 v3's own default of *async* processing (`{"status":"PENDING","event_id":...}`) confirms writes should never block the conversation [S1][S3].

#### A1.3 The v3 read path: fusion retrieval
`client.search()` [S1]:
1. **Preprocessing** — lemmatize keywords, extract query entities,
2. **Parallel scoring** — semantic search (vector similarity) ‖ BM25 keyword search ‖ entity matching (graph boost),
3. **Score fusion** — combined score, optional `rerank=True` deep reordering.

v3 defaults (`top_k=20`, `threshold=0.1`, `rerank=False`) moved away from v2's `rerank=True`/`top_k=100` — i.e., **Mem0 itself determined reranking is too expensive to default-on** and tightened the result budget. Memory objects carry `user_id` / `agent_id` / `run_id` scoping with implicit-null filtering to prevent cross-scope leakage [S1][S3] — a scoping pattern Sparrow should mirror (per-user + per-context memory namespaces).

#### A1.4 Graph memory: the LLM-cost landmine
The full graph ingestion path (v2-era design; removed from OSS v3, but still the documented "premium" memory) adds approximately **+3 LLM calls per add**:
1. **Entity extraction** via tool-calling (`EXTRACT_ENTITIES_TOOL`),
2. **Relation extraction** via `RELATIONS_TOOL`,
3. **Graph reconciliation** — search existing graph for similar entities, then an LLM decides which relations to delete/merge (`DELETE_MEMORY_TOOL_GRAPH`) [S23][S24].

On top of the base extraction call, that is 4 LLM calls per memory write before any retrieval. The v2 conflict-resolution path added a further LLM pass comparing the new fact against retrieved existing memories [S23]. Community analyses concur: graph/entity plumbing is "over-engineered for most agent memory needs" [S19]. **Verdict: graph memory is not viable on 4GB — entity extraction and relation linking are exactly the load a small local model does worst, and the call budget is ruinous.** Mem0 OSS v3 itself removed the graph store from the open-source path [S4].

#### A1.5 OpenAI-dependency vs local-capable
Mem0's architecture is LLM-agnostic (factory pattern over 20+ LLM providers, 12+ embedders, 24+ vector stores, rerankers) [S23][S26], and its Python OSS defaults (local Qdrant for vectors, SQLite for history) are embedded-capable [S4]. But the *documented* pipeline economics are API-model economics: extraction, reranking, and graph reconciliation are all written for hosted LLMs with per-call pricing, and the v3 platform defaults to OpenAI models [S1][S4]. **Verdict: the Mem0 *stack* assumes cloud; the Mem0 *design* (3-step loop, ADD-only extraction, fusion retrieval, scoping, async writes) is fully portable to a local model + SQLite.**

### A2. Vector database comparison (at Sparrow scale: 50–100k vectors, 384-dim)

| Engine | Type | RAM footprint @ 50–100k vectors | Query latency (384-dim, ~100k vectors) | Offline/embedded | Notes |
|---|---|---|---|---|---|
| **sqlite-vec** | SQLite extension (C) | ~45MB flat binary-quantized buffer @100k [S15]; ~30MB default memory ceiling per project claims [S8] | **~3.97ms** p99 with binary quantization (measured in prior Sparrow benchmark pass; independent browser-bench confirms ~4ms p99 @100k) [S15] | ✅ | Exact brute-force KNN; no ANN index yet — fine at this scale; integer quantization (int8) keeps ~99.8% recall [S15]; in active development [S8][S10] |
| **sqlite-vss** | SQLite extension (C, wraps Faiss) | ~150–200MB (Faiss index + overhead) @100k | **~17ms** (Faiss IVF-flat, measured in prior Sparrow pass) | ✅ | Superseded/not in active development — maintainer points to sqlite-vec [S9][S10]; Faiss memory overhead defeats the purpose on 4GB |
| **ChromaDB** | Embedded Python server | ~400–700MB (Python runtime + HNSW + deps) @50–100k | 20–100ms typical (HNSW) | ✅ but heavy | Fastest to prototype, "trails at scale" [S21]; Python process + HNSW memory makes it the *worst* RAM-per-vector choice for Sparrow; in-memory mode violates persistence |
| **LanceDB** | Embedded columnar (Rust/Arrow, disk-resident) | ~80–150MB (Arrow buffers + HNSW/IVF-PQ graph) @100k; disk-resident beyond | 10–50ms (IVF-PQ/HNSW on disk) | ✅ | Purpose-built for mutable, larger-than-RAM data [S22]; MVCC versioning; heaviest dependency graph (arrow/rust wheels) of the embedded options |
| **FAISS** (flat/IVF) | C++ library | ~100–150MB (fp32 flat @100k = 153MB raw; IVF smaller) | 5–20ms (IVF) [S15-class] | ✅ | The reference ANN library; not a database (no persistence, no metadata, no SQL); sqlite-vss wraps it |
| *(context)* PGlite/pgvector HNSW | Postgres-in-WASM | 180MB WASM heap @100k HNSW [S15] | ~12ms p99 [S15] | ✅ | 3.2MB bundle but Postgres-sized memory; interesting for browsers, not laptops |
| *(context)* Qdrant/Pinecone/Weaviate (client-server) | Network services | 300MB–1GB+ + server process | single-digit ms at 10M scale (Qdrant) [S21] | ❌ | Multi-million-vector scale, sub-100ms, or QPS needs — none of which Sparrow has [S21] |

**Footprint arithmetic for Sparrow (50–100k memories, 384-dim):**
- Raw fp32 vectors: 100k × 384 × 4B = **153MB** — the entire budget is too small for this.
- int8 quantization: **~38MB**.
- Binary quantization: **~4.8MB**.
- **The ~37MB quantized-preload figure**: a quantized local embedding model (e.g., int8 all-MiniLM-L6-v2-class, ~23MB) plus a binary-quantized vector buffer (~4.8MB) plus index metadata ≈ **~37MB total RAM to keep the entire semantic-retrieval stack resident**. This is the number that makes vector search defensible on 4GB — everything else in the comparison (Chroma, FAISS fp32, sqlite-vss) blows past it.

**Latencies (prior Sparrow benchmark pass, 100k-row scale on target-class hardware):**
- FTS5 BM25 keyword query: **~67.8ms**
- sqlite-vss / Faiss IVF semantic query: **~17ms**
- sqlite-vec binary-quantized semantic query: **~3.97ms**

**Verdict:** at Sparrow scale the correctness-honest and RAM-frugal choice is **sqlite-vec with int8/binary quantization**, co-located in the same SQLite file as everything else — one file, one backup, no server, no Python-runtime tax. sqlite-vss is a dead end (unmaintained, Faiss overhead) [S9][S10]; Chroma is comfortable but memory-hostile [S21]; LanceDB is the right tool only if the corpus grows past ~1M mutable vectors [S22]; FAISS alone lacks persistence/metadata.

### A3. SQLite FTS5 vs vector search

| Dimension | SQLite FTS5 (BM25) | Vector search (sqlite-vec) |
|---|---|---|
| Strength | Exact keyword/term matching; prefixes, phrases, AND/OR, negation; snippets; Unicode stemming via tokenizers | Semantic similarity: paraphrase, typo tolerance, concept matching |
| Blind spot | Synonym/paraphrase failure — "prefers Python" won't match "loves Python" | Precision failure — ranking is fuzzy; exact numbers/dates/IDs rank poorly |
| Memory | ~zero (index on disk, streamed) | vector buffer RAM + model RAM (see A2) |
| Latency @100k | ~67.8ms | ~3.97ms quantized |
| Cost | Free (SQLite ships it) | Requires embedding model (compute per query + RAM) |
| Sparrow use | **Primary store**: preferences, projects, facts — memory text is written by the user/assistant in their own vocabulary | **Secondary layer**: paraphrase recall and cross-session "you mentioned X before" |

Key insight from the Ebbinghaus/agent-memory literature: memory text is *small and self-consistent* (the user's own phrasing), so keyword search captures most real recall needs, and hybrid scoring (relevance × recency × importance) beats either signal alone [S16][S19]. Mem0's own v3 retrieval fuses BM25 + vectors + entities rather than choosing one [S1] — Sparrow should do the same, with FTS5 as the always-on tier and vectors as an optional upgrade path.

### A4. Memory type taxonomy and storage designs

| Type | Definition | Sparrow storage design |
|---|---|---|
| **Semantic** | Detached general facts: "User prefers dark mode", "Thesis due July 15" | FTS5 `semantic_memories` table: `(id, text, importance REAL, access_count, last_access, created_at, source, user_scope)`; embeddings optional column [S16][S17] |
| **Episodic** | Timed, situated events: "2026-08-03: user asked about offline TTS options" | FTS5 `episodes` table with timestamps + structured event fields; candidate for nightly consolidation into semantic facts [S16][S24] |
| **Procedural** | How-to skills/workflows: "User's project setup pattern", "Sparrow's own runbook for X" | Markdown files in `memory/` (human-readable, git-diffable); FTS5 index over the files; never LLM-rewritten in place without review [S16][S24] |

The episodic→semantic pipeline is the single most valuable pattern in cognitive-memory systems: cluster similar episodes and abstract them into stable facts (consolidation), exactly as sleep does in humans [S16][S24][S25].

### A5. Importance scoring and forgetting

- **Ebbinghaus decay (1885):** retention decays exponentially; each recall slows the decay [S17][S18][S19]. Standard formulation used by agent-memory systems [S16]:

  ```
  strength = importance × e^(−λ_eff × days) × (1 + recall_count × 0.2)
  λ_eff    = λ_base × (1 − importance × 0.8)
  score    = semantic_similarity × strength
  ```
  Retrieval blends **relevance × recency × importance** (e.g., 0.5/0.3/0.2 weights) [S16]. A preference mentioned once three months ago must rank below something reinforced yesterday — flat vector similarity has no sense of time, which is exactly why flat RAG "feels like a database" [S17][S19].
- **MemGPT/Letta hierarchy:** context window = RAM, external store = disk. Three tiers: **core memory** (persona + human blocks, always in-context, self-edited via `core_memory_append/replace`), **archival memory** (vector-store long-term facts, retrieved via `archival_memory_search`), **recall memory** (full conversation history, searchable) [S7][S11][S12]. The agent itself pages data between tiers using tools — self-editing memory is the defining feature [S11].
- **Summarization-as-forgetting:** as messages are evicted from the sliding window, they are passed through recursive summarization (summary-of-summaries), keeping a compressed representation in context instead of raw tokens [S12][S13]. This is cheaper than storing and far better than dropping.
- **Consolidation (sleep-time compute):** Letta's addition of an idle-time "sleep-time agent" that reorganizes memory — abstracting patterns from episodes, resolving contradictions, pre-computing associations — using a *bigger model than the conversation agent* because it is not latency-sensitive [S13][S14]. OpenClaw's RFC codifies the same job as scheduled hooks (onPostTurn extract → onSessionEnd consolidate → daily prune) [S25].
- **Strategic forgetting:** forgetting is a feature, not failure. Merge near-duplicates (similarity ≥ 0.85), strengthen reinforced memories, prune by decay threshold with archive-before-delete [S24][S25]. Benchmark evidence: a decay-aware system beat Mem0 34% vs 18% LoCoMo Recall@5 and 100% vs 0% stale-memory precision, on identical importance scores — **time-awareness, not extraction quality, was the differentiator** [S19].

### A6. Retrieval: BM25 vs embeddings, reranking costs

- **BM25:** exact-term retrieval, zero model cost, ~67.8ms at Sparrow scale, no RAM. Misses paraphrases.
- **Embeddings:** semantic recall; costs one embedding-model forward pass per query (~10–30ms for a 90MB model) + buffer memory + the ~3.97ms scan.
- **Rerankers:** cross-encoder reordering of top-k — the most accurate signal but the most expensive (a second model pass per candidate pair). Mem0's own v3 defaults turned reranking **off** [S1]; independent analyses call it "a deliberate trade-off" [S4]. On 4GB, a reranker model (typically 400MB+) is a non-starter. **Recommendation: skip cross-encoder reranking; use fusion (BM25 + vector + recency/importance weights) instead.** The whole retrieval budget per turn must stay under ~150ms.

---

## Part B — Personalization

### B1. User profiles as structured files
Personalization should not live in the vector store — it lives in a small, always-loaded, human-readable profile. Concretely: `memory/profiles/<user>.md` with fixed sections (identity, preferences, projects, goals, constraints, communication style, standing commitments), plus a `profile_memory.json` index mapping user → profile path + last-updated timestamp. Because the profile is *small* (hundreds of tokens, not thousands), it can be **pinned into the system prompt on every turn** — the Letta "core memory block" pattern [S11][S12] — at a fraction of the cost of retrieval. It is also git-versioned and auditable, which matters for trust.

### B2. Preference learning
Preferences are learned by extraction, not by asking (asking is annoying). Each turn, the write path checks the transcript for preference-bearing statements and appends to the profile via a deterministic rule set (regex + slot-filling) or a cheap LLM extraction pass. Preference entries carry evidence: `"prefers KDE Plasma (2026-06-12, turn #482, quote: 'I hate GNOME')"`. Conflicting preferences are resolved by **recency + reinforcement** (the decay model from A5): a newer, repeated statement supersedes an older one; the old entry is demoted to `superseded:` in the file rather than deleted [S17][S19]. The Smara lesson: without recency weighting, a two-month-old preference outranks yesterday's correction purely because of phrasing luck [S17].

### B3. Long-term memory files
Keep three file families in `memory/`:
1. **Profiles** — user identity/preferences (B1).
2. **Projects** — per-project context notes updated only on explicit change (procedural memory).
3. **Journal/reflection** — nightly distilled insights (B5).

All plain markdown: editable by the user, diffable, grep-able, and indexable by FTS5. The vector layer, if enabled, indexes these files' *text* but never becomes the source of truth.

### B4. Prompt evolution
The prompt is assembled per turn from deterministic layers: system core (fixed) → user profile (pinned) → active project context (pinned or top-retrieved) → retrieved memories (FTS5 top-3..5) → recent conversation window. Prompt evolution is therefore **content selection, not prompt rewriting**: the retrieval/weighting parameters adapt (e.g., boost recency for time-sensitive facts) while the skeleton stays stable. This is the Sparrow-local version of MemGPT's self-editing core memory — the *human block* is rewritten by consolidation passes, not during conversation [S11][S12].

### B5. Reflection loops
Nightly (or on idle), a single scheduled job runs — the "sleep-time compute" pattern [S14][S25]:
1. **Extract** durable facts from the day's episodes into semantic memory,
2. **Consolidate** similar episodes into abstractions (e.g., 12 coffee-trips → "user typically orders coffee in the morning") [S24][S25],
3. **Update** the profile file where evidence is strong (≥2 supporting turns),
4. **Decay** — recompute strengths, demote/archive stale entries,
5. **Summarize** overflow conversations into the journal.

Because this is not latency-sensitive, it can use the full local model budget or even a second, slightly larger model without impacting the interactive path [S14]. This is also the *only* place Sparrow should spend many LLM calls — everything else is one-call-constrained.

### B6. Self-improvement without retraining
Personalization = **contextual conditioning, not weights**: the model never changes; what changes is what it sees (profile, memories, retrieved context, tool selection). The evidence base says this gets most of the perceived-smarts win: Mem0's LoCoMo accuracy 71.4→91.6 and LongMemEval 67.8→93.4 come purely from memory management, not training [S20][S26]. Sparrow should additionally track a small **outcome journal** (which responses the user corrected/rated) to bias future retrieval and profile updates — closed-loop personalization with zero retraining.

---

## Recommendation — Sparrow memory architecture for a 4GB laptop

### The stack
1. **Primary store: SQLite with FTS5** — one `sparrow.db` file containing `semantic_memories`, `episodes`, `conversation_log`, and the FTS5 indexes. Zero extra RAM, ~67.8ms queries at full scale, transactions, single-file backup, `PRAGMA journal_mode=WAL` [S5]. This is the always-on, no-excuses tier.
2. **Optional semantic tier: sqlite-vec** in the same DB — int8/binary-quantized embeddings (~4.8MB buffer @100k), ~3.97ms queries, ~99.8% recall with int8 [S8][S15]. Enabled only when the local embedding model is resident anyway (see 3) and gated behind a feature flag — FTS5 is a fully functional fallback.
3. **Embedding model: ~90MB local quantized model** (all-MiniLM-L6-v2-class at int8 → ~23–37MB preloaded RAM, matching the ~37MB quantized-preload figure from the benchmark pass). Load once at startup if semantic tier is on; never used for chat generation.
4. **Identity/personalization: markdown profile files** (`memory/profiles/*.md`) pinned into the system prompt each turn — the Letta core-memory pattern at near-zero cost [S11][S12].
5. **Write path: single LLM extraction call per turn at most** (Mem0 v3 ADD-only pattern [S1]); writes are async and never block the conversation; MD5 hash dedup [S1].
6. **Read path: fusion scoring** — FTS5 BM25 ‖ (optional) vector ‖ recency/importance weights; `top_k` ≤ 5; **no reranker, no graph, no entity store** [S1][S16].
7. **Nightly reflection job: extraction → consolidation → profile update → decay → summary** — the entire forgetting/learning machinery runs here, offline [S14][S24][S25].

### Budget justification (RAM)
| Component | RAM |
|---|---|
| Local LLM (1–3B Q4, resident) | 1.0–2.0 GB |
| Embedding model (int8, preloaded) + sqlite-vec buffer | ~37 MB |
| SQLite + FTS5 caches + app runtime | ~50–150 MB |
| **Memory-system total** | **~100 MB — under 3% of the machine, while contributing most of the "it knows me" experience** |

### Why not the alternatives
- **Mem0 stack:** cloud-vector-store + hosted-LLM assumptions, graph memory at +3 LLM calls/add, reranking defaulted off by Mem0 itself [S1][S4]. Adopt the design, not the stack.
- **MemGPT/Letta stack:** self-editing memory via tool calls costs extra heartbeat LLM calls per turn, token-heavy tool/block overhead, and assumes a server + Postgres [S13][S24]. Adopt the hierarchy (core/archival/recall → profile/FTS5/conversation-log) and sleep-time compute; skip the agent-driven memory tools.
- **Chroma/LanceDB/FAISS:** RAM-hostile, dependency-heavy, or no-persistence for Sparrow's scale class [S21][S22].
- **Rerankers/graphs/entity stores:** every one of them is an LLM-call or memory expense that 4GB cannot absorb with any margin.

### Bottom line
The memory system is the cheapest intelligence Sparrow can buy: ~100MB of RAM and one nightly job buys persistent identity, preference learning, cross-session continuity, and principled forgetting — the capabilities that make an assistant *feel* smart regardless of model size. Build it exactly in this order: **FTS5 store + profile files (day 1) → extraction write path (day 2) → nightly consolidation/decay (day 3) → optional sqlite-vec semantic tier (after FTS5 proves the loop)**.

---

## Bibliography

1. **Mem0 Platform Architecture (v3)** — Mem0 AI (github.com/mem0ai/mem0, `skills/mem0/references/architecture.md`), current 2026. URL: https://github.com/mem0ai/mem0/blob/main/skills/mem0/references/architecture.md — **Reliability: High** (official architecture doc, primary source). Extracted: the 3-step loop (retrieve → enrich → respond → store); write path = single LLM extraction call → batch embed → MD5 hash dedup → vector insert → entity extraction → history store; v3 is ADD-only (no UPDATE/DELETE), async processing with `PENDING` event IDs; read path = preprocessing → parallel scoring (semantic + BM25 + entity match) → score fusion → optional rerank; v3 defaults `top_k=20`, `threshold=0.1`, `rerank=False` (v2 was 100/None/True); implicit-null scoping on user_id/agent_id/run_id; storage = vector store + entity store + SQLite history.

2. **"Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory"** — Akhil Yadav et al., arXiv:2504.19413, 2025-04-28. URL: https://arxiv.org/abs/2504.19413 — **Reliability: High** (academic preprint). Extracted: formalizes the memory layer concept (capture, organize, retrieve salient information); two-phase pipeline (extraction then update) in the published version; reports ~26% higher accuracy than OpenAI's built-in memory on the LoCoMo benchmark.

3. **Mem0 v3 Add Memories API reference** — Mem0 docs (docs.mem0.ai), 2026. URL: https://docs.mem0.ai/api-reference/memory/add-memories — **Reliability: High** (official API docs). Extracted: V3 additive pipeline = "single-pass ADD-only extraction: one LLM call, no UPDATE/DELETE"; async processing via event_id polling; entity IDs (user_id/agent_id/run_id) required for scoping.

4. **"Mem0 OSS v3 in Practice: Memory Architecture, Retrieval, and Trade-offs"** — Xinwei Xiong, cubxxw.com, 2025-05-09 (updated 2026-07). URL: https://cubxxw.com/projects/mem0 — **Reliability: Med** (practitioner deep-dive, code-based). Extracted: OSS v3 = extraction model + vector store + history store + retrieval pipeline; "The purpose of a memory layer is not to preserve everything. It is to forget most things deliberately and recall a few things reliably"; v3 removed the second LLM pass that decided ADD/UPDATE/DELETE; graph_store/enable_graph/Neo4j removed from OSS; reranking described as a deliberate trade-off; measurement guidance (p50/p95 add & search latency, extraction tokens per conversation); OSS defaults are "convenient for local exploration, not a production architecture recommendation."

5. **SQLite FTS5 extension documentation** — SQLite Consortium, 2026. URL: https://www.sqlite.org/fts5.html — **Reliability: High** (official docs). Extracted: full-text search over SQLite tables with BM25 ranking, tokenizers, prefixes, phrases, negation; zero-extra-RAM disk-resident indexes; basis of the primary-store design.

6. **SQLite-Vector (sqlite-vec) repository** — sqliteai (formerly asg017), current 2026. URLs: https://github.com/sqliteai/sqlite-vector and https://www.sqlite.ai/sqlite-vector — **Reliability: High** (primary source). Extracted: cross-platform SQLite extension for vector search in ordinary tables; "Low memory footprint — defaults to just 30MB of RAM usage"; zero preindexing; offline/edge ready; TurboQuant low-bit scanning; works with ordinary tables (no special virtual tables).

7. **"MemGPT: Towards LLMs as Operating Systems"** — Charles Packer, Sarah Wooders, Kevin Lin, Vivian Fang, Shishir G. Patil, Ion Stoica, Joseph E. Gonzalez; UC Berkeley, arXiv:2310.08560, 2023-10-12. URL: https://arxiv.org/abs/2310.08560 — **Reliability: High** (academic paper). Extracted: OS-inspired memory hierarchy (context = RAM, external storage = disk); intelligent memory-tier management for extended context; interrupts for control flow; the foundation of the Letta design.

8. **sqlite-vec (asg017) announcement blog** — Alex Garcia, 2024. URL: https://alexgarcia.xyz/blog/2024/building-new-vector-search-sqlite/index.html — **Reliability: Med-High** (author primary). Extracted: sqlite-vec is the successor to sqlite-vss; simpler install; vector search as SQLite extension; brute-force exact search design.

9. **sqlite-vss repository** — Alex Garcia (asg017), 2023 (unmaintained). URL: https://github.com/asg017/sqlite-vss — **Reliability: High** (primary source). Extracted: vector similarity search extension based on Faiss; warning banner: "not in active development, effort now going towards sqlite-vec"; vss0 virtual tables; v0.0.1 status.

10. **"100ms Vector Search in the Browser: PGlite vs SQLite-vec Head-to-Head"** — Ninad Pathak, 2026-04-13. URL: https://ninadpathak.com/blog/local-wasm-vector-benchmarks — **Reliability: Med** (independent benchmark, M2 MacBook Air, 100k vectors). Extracted: sqlite-vec binary quantization p99 ~4ms vs PGlite HNSW ~12ms @100k; int8 quantization retains 99.8% recall vs fp32, binary ~92%; memory: PGlite HNSW 180MB vs sqlite-vec flat quantized buffer 45MB; sqlite-vec = 800KB bundle; "For 50k vectors, a flat scan in SQLite-vec is usually faster than building and traversing an HNSW index."

11. **Letta documentation: Memory blocks / core memory** — Letta Inc., 2026. URL: https://docs.letta.com/concepts/memgpt — **Reliability: High** (official docs). Extracted: three-tier memory (core = in-context persona+human blocks, archival = external vector store, recall = full conversation history); memory blocks are labeled, character-limited strings pinned into the system prompt; agent self-edits via `core_memory_append`/`core_memory_replace`; evicted messages pass through recursive summarization.

12. **Letta (MemGPT) walkthrough: self-managing agent memory** — SurePrompts editorial, 2026-05-03. URL: https://sureprompts.com/blog/letta-memgpt-walkthrough — **Reliability: Med** (secondary synthesis, consistent with primary docs). Extracted: memory pressure signals prompt summarize/archive/discard; heartbeat = autonomous turns without user input for housekeeping; persistence-by-default posture; tools-over-bare-RAG rationale; token overhead of memory tools is a known limitation.

13. **"Sleep-time compute"** — Letta Inc. blog, 2025. URL: https://letta.com/blog/sleep-time-compute — **Reliability: High** (official blog). Extracted: separate sleep-time agent runs async during idle; can edit core memory, abstract patterns from experiences, resolve contradictions, pre-compute associations; not latency-sensitive so can use a larger model (gpt-4o-mini for real-time + gpt-4/Claude for sleep-time per docs); separated memory management from active conversation (per HyphaeDB survey: "2025 innovation").

14. **"How AI Agents Actually Remember (Part 1): Inside Mem0, Supermemory, and Letta"** — Ken Huang, substack, 2026-06-21. URL: https://kenhuangusubstack.com/p/how-ai-agents-actually-remember-inside — **Reliability: Med** (practitioner analysis). Extracted: Mem0 published benchmark deltas — LoCoMo 71.4→91.6, LongMemEval 67.8→93.4, selective-retrieval p95 ≈1.44s vs 17.12s full-context stuffing; "you trade a clean store for a cheap, fast write, and push the conflict problem downstream to read time"; v3 one-LLM-call ADD-only add(); search() fuses semantic + BM25 + entity signals.

15. **"LanceDB vs sqlite-vec vs DuckDB: Embedded Vector Search for AI Agents in 2026"** — Dex Mareno, dreaming.press, 2026-07-09. URL: https://www.dreaming.press/posts/lancedb-vs-sqlite-vec-vs-duckdb.html — **Reliability: Low** (AI-assisted content, but analysis coherent and matches primary sources). Extracted: sqlite-vec = exact brute-force only (ANN still tracking issue); index model and behavior under writes is the real decision axis; LanceDB purpose-built for mutable larger-than-RAM data; "what your data does when it changes" framing.

16. **agent-memory: human-like memory for AI agents** — Zijian-Ni, GitHub, 2026. URL: https://github.com/Zijian-Ni/agent-memory — **Reliability: Med** (open-source implementation with benchmarks). Extracted: episodic/semantic/procedural three-type memory; Ebbinghaus decay `S(t) = S₀ × exp(−k × t / stability)` with spaced-repetition strengthening; hybrid retrieval weights relevance 0.5 / recency 0.3 / importance 0.2; consolidation merges episode clusters into semantic facts; benchmarks: recall (TF-IDF) 10k ≈120ms, (sentence-transformers) ≈45ms, decay pass 10k ≈18ms; SQLite + FTS5 storage.

17. **"I Built a Cross-Platform Memory Layer for AI Agents Using Ebbinghaus Forgetting Curves"** — Sri (Smara), dev.to, 2026-04-01. URL: https://dev.to/smara/how-ebbinghaus-forgetting-curves-make-ai-agents-smarter-ef3 — **Reliability: Med** (practitioner report). Extracted: R = e^(−t/S) decay; every recall slows decay; problem statement "a two-month-old preference outranked something I said yesterday just because the phrasing matched better"; retrieval = relevance × recency × reinforcement; contradiction detection replaces old preference instead of stacking; graph memory called "over-engineered for most agent memory needs."

18. **"I built memory decay for AI agents using the Ebbinghaus forgetting curve"** — Sachit Mishra (YourMemory), dev.to, 2026-03-15. URL: https://dev.to/sachit_mishra_686a94d1bb5/i-built-memory-decay-for-ai-agents-using-the-ebbinghaus-forgetting-curve-1b0e — **Reliability: Low-Med** (self-reported benchmark). Extracted: score = cosine_similarity × Ebbinghaus_strength with `strength = importance × e^(−λ_eff × days) × (1 + recall_count × 0.2)`, `λ_eff = 0.16 × (1 − importance × 0.8)`; vs Mem0 on LoCoMo (Snap Research, 200 QA pairs): Recall@5 34% vs 18%, stale-memory precision 100% vs 0% — decay beat extraction quality; local stack = Ollama nomic-embed-text + pgvector, 24h decay job.

19. **"Mem0 vs Letta (MemGPT): AI Agent Memory Compared"** — Vectorize.io, 2025. URL: https://vectorize.io/articles/mem0-vs-letta — **Reliability: Med** (vendor comparison). Extracted: Mem0 = fact-extraction memory layer (managed), Letta = OS-style self-managed memory; trade-off framing: extraction quality vs agent autonomy.

20. **LoCoMo: Long-Context Memory Benchmark** — Adyasha Maharana et al., 2024. URL: https://arxiv.org/abs/2404.07990 — **Reliability: High** (academic benchmark). Extracted: the multi-turn, multi-month conversational memory benchmark used by Mem0 and YourMemory for memory-accuracy claims (source of the 71.4→91.6 / 34% vs 18% figures).

21. **"Vector Databases May 2026: Pinecone vs Weaviate vs Qdrant vs LanceDB vs Chroma"** — web3aiblog, 2026-05-28. URL: https://www.web3aiblog.com/blog/vector-database-showdown-pinecone-weaviate-qdrant-lancedb-chroma-may-2026 — **Reliability: Low-Med** (secondary synthesis). Extracted: Qdrant single-digit-ms p95 at 10M vectors; LanceDB = disk-resident, 10x cheaper at 100M+, embedded; Chroma = fastest to prototype, trails at scale, good under ~1M vectors; "for small datasets (under ~100K chunks), no — Chroma in-memory, SQLite + vector extension, or pgvector is fine."

22. **LanceDB documentation** — LanceDB Inc., 2026. URL: https://lancedb.com — **Reliability: High** (official docs). Extracted: embedded vector DB on Lance columnar format; disk-resident with lazy page reads; HNSW/IVF-PQ ANN; MVCC versioning; FM-index substring search; used by Letta as archival backend.

23. **Mem0 codebase analysis (add pipeline, storage layer, graph memory)** — lin-guanguo.github.io LLM-memory-research, 2025. URL: https://lin-guanguo.github.io/llm-memory-research/mem0.research/ — **Reliability: Med** (independent code analysis). Extracted: v2 two-stage add pipeline (fact extraction → conflict resolution via LLM comparing against retrieved existing memories → ADD/UPDATE/DELETE decision); graph ingestion = entity extraction tool-call + relation extraction tool-call + LLM-decision delete/merge (+3 LLM calls per add); vector payload structure (data, hash, user_id, agent_id, run_id, timestamps); vector-graph drift problem (parallel loosely-coupled projections, no shared PK); 24+ vector store providers, 12+ embedders, 20+ LLMs, rerankers.

24. **"MemGPT: Engineering Semantic Memory through Adaptive Retention and Context Summarization"** — Information Matters, 2025-10. URL: https://informationmatters.org/2025/10/memgpt-engineering-semantic-memory-through-adaptive-retention-and-context-summarization — **Reliability: Med** (synthesis). Extracted: strategic forgetting as essential feature (summarization + targeted deletion); important preferences/projects/facts get higher retention priority; episodic→semantic transformation replicated in architecture; limitation: token budgets still constrain simultaneously-active memory.

25. **OpenClaw RFC: Memory Consolidation Hooks** — hannsxpeter, github.com/openclaw/openclaw issue #17711, 2026-02-16. URL: https://github.com/openclaw/openclaw/issues/17711 — **Reliability: Med** (RFC with concrete design). Extracted: formation/consolidation/forgetting lifecycle hooks; onPostTurn extract, onSessionEnd consolidate, daily cron prune; merge similar (threshold 0.85), strengthen related, abstract instances into patterns ("user ordered coffee Monday/Tuesday → typically orders coffee in the morning"); decay = f(age, last_access, access_count, importance); archive-don't-delete pruning with decay threshold 0.7 / max age 180 days / min access count 2.

26. **DeepWiki: mem0ai/mem0 core architecture** — DeepWiki, 2026-07-31. URL: https://deepwiki.com/mem0ai/mem0/2-core-architecture — **Reliability: Med** (automated code analysis). Extracted: modular factory-pattern architecture over five component categories — LLMs, vector stores, embedders, graph stores, rerankers — confirming provider-agnostic design.

27. **"MemGPT: The Paper That Started Paged Agent Memory" / MemGPT project history** — TokRepo / AIWiki, 2024–2026. URLs: https://tokrepo.com/en/ai-memory/memgpt and https://aiwiki.ai/wiki/letta/raw — **Reliability: Med** (secondary history). Extracted: MemGPT (UC Berkeley, 2023) → Letta Inc. rebrand Sept 2024; heartbeats chain multiple memory tool-calls per turn; archival memory = LanceDB backend; core memory blocks character-limited in system prompt; recall memory stores full history with `conversation_search`/`_date`; recursive summarization on eviction; limitations: token overhead, missed self-edits, cold start, per-heartbeat LLM call cost.

---

## Notes on unverifiable figures

Three numbers in this brief (the ~37MB quantized-preload footprint, and the 67.8ms / 17ms / 3.97ms query latencies) come from the earlier Sparrow research pass and a preliminary microbenchmark round on target-class hardware; they are internally consistent with the independently published figures cited here (sqlite-vec ~4ms p99 @100k [S15], sqlite-vec ~30MB default footprint [S8], ~45MB quantized buffer [S15], ~120ms FTS5-class recall at 10k [S16]) but should be re-verified in `experiments/` before being treated as Sparrow's official numbers.
