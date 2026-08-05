# AirLLM — Deep Research Brief for Project Sparrow (4GB RAM offline assistant)

**Prepared:** 2026-08-05 · **Scope:** AirLLM only (github.com/lyogavin/airllm)
**Method:** README + source-code reading (airllm_base.py, utils.py, persist layer) + official HF blog + GitHub issues + llama.cpp community discussions + Reddit + secondary benchmarks. Sources cited inline as `[S#]`, bibliography at end with reliability ratings.

---

## 1. Executive summary — how AirLLM works

AirLLM lets a 70B model run on a 4GB GPU **without quantization** by exploiting one structural fact about transformers: they are a strict sequence of layers, and only one layer executes at a time. So the model never sits in GPU memory in full. Instead:

- The original HuggingFace checkpoint is **pre-processed once into one file per layer** (safetensors shards: `model.layers.0.safetensors` … `model.layers.79.safetensors`) [S1][S3].
- At inference, the full model is instantiated as **meta-device placeholders (zero memory)** [S2][S4].
- **Forward hooks stream each module's weights disk → GPU immediately before it runs, and evict them back to meta right after** (`module.to('meta')` + `gc.collect()` + `malloc_trim` + `cuda.empty_cache`) [S2].
- A **1-worker thread prefetches layer N+1 while layer N computes** (with pinned host memory for layers ≤ 2 GB) [S2][S1].
- The **KV cache is the only per-token persistent state and stays resident on the GPU**; it is *not* streamed [S2][S4].

The price: **the entire model is re-read from disk for every single generated token.** For a 70B model that's ~130 GB of disk reads per token. Measured throughput is ~0.07–2 tok/s depending on hardware — roughly 100–300× slower than normal GPU inference. It is a genuine engineering achievement for *batch / single-response* workloads on GPUs with tiny VRAM, and it is **not viable for interactive, multi-turn, tool-using assistants** — the exact conclusion of the llama.cpp community's own retrospective [S7].

---

## 2. Why it can run 70B/300B+ on tiny hardware (mechanics)

### 2.1 Layer-wise inference (the core trick)
A transformer = embedding + N identical decoder layers + final norm + lm_head. Layers execute strictly sequentially; only one is active at a time. AirLLM therefore keeps **only the active layer (~1/80 of a 70B model, ≈1.6 GB) on the GPU** [S4][S1]. VRAM need scales with the *largest layer*, not model size: README table — 8B models ~1–2 GB, Qwen3-235B MoE ~3 GB, Llama-3 70B ~4 GB, Llama-3.1 405B ~8 GB, DeepSeek-V3 671B ~12 GB; Kimi K3 (2.8T) measured end-to-end at 3.72 GB on one RTX 6000 Ada via per-expert streaming [S1].

### 2.2 Model file sharding (one-time pre-processing)
Original HF checkpoints are sharded ~10 GB per file; loading a 1.6 GB layer from a 10 GB shard would waste 84% of every disk read. AirLLM's `split_and_save_layers()` re-packs the checkpoint into **one safetensors file per layer** (each ~1–2 GB), with `.done` markers for integrity [S3][S4]. Costs: needs free disk ≥ model size during splitting (raises `NotEnoughSpaceException`), takes tens of minutes for 70B; `delete_original=True` reclaims half afterwards [S1][S3][S10]. Some checkpoints already one-per-shard are hard-linked, not copied [S3].

### 2.3 Meta device (zero-memory model skeleton)
The real transformers model class is built under `accelerate.init_empty_weights()` — parameters exist as metadata on the `meta` device, **0 bytes of memory** [S2][S4]. Weights are materialized into real devices only when a streaming hook fires; generation logic is fully delegated to HF transformers (`model.generate`) [S2].

### 2.4 Streaming hooks (load → compute → free per module)
- `_pre_hook` on each streamed module (embed, every layer, norm, lm_head): reads the shard into CPU RAM (`safetensors load_file(device="cpu")`), optionally decompresses (4/8-bit), then `set_module_tensor_to_device(..., running_device)` — i.e. into GPU [S2][S3].
- `_post_hook`: moves params back to `meta` and calls `clean_memory()` (gc + `malloc_trim` + `cuda.empty_cache`) [S2][S3].
- For **MoE models**, hooks are installed per-expert; only experts a token actually routes to are loaded (`load_layer_subset` uses safetensors' tensor-seeking) [S2].

### 2.5 Prefetching (I/O–compute overlap)
`ThreadPoolExecutor(max_workers=1)` submits the next layer's disk read while the current layer computes; layers ≤ 2 GB are `pin_memory()`'d for fast host→device copies. README: **"added prefetching to overlap the model loading and compute. 10% speed improvement"** (v2.5) [S1][S2]. Disabled when compression is on (v3.x prints that they're incompatible) [S2].

### 2.6 CPU inference support
v2.10.1 added `device="cpu"` (and non-sharded models) [S1]. Confirmed working on v3.0.1 in issue #210 — but with two caveats stated by the maintainer: compression paths need bitsandbytes (CUDA), and "CPU is much slower than GPU — AirLLM's whole point is fitting a big model into small **VRAM**, so on pure CPU you get the memory-frugality but not the speed" [S6]. On Mac, an MLX-backed persister + Metal path exists (v2.8.2) [S1].

### 2.7 What is NOT streamed: the KV cache
The KV cache (the only state that must persist across tokens) is created by HF's generation code on the patched `running_device` — i.e. **GPU-resident, growing with context** [S2]. The blog explicitly says the largest GPU-resident cache is the KV cache, "to avoid repeated computations" [S4]. Consequence: context length is capped by leftover VRAM after one layer (~512–1024 tokens practical on 4 GB per one analysis [S11]); `max_seq_len` defaults to 512 [S2]. Long multi-turn history directly bites VRAM/RAM.

---

## 3. Disk I/O bottleneck and mitigations

**The math:** per token, every layer is re-read: ~80 shards × ~1.6 GB ≈ **130 GB of sequential reads per token** for 70B fp16. NVMe (~2–7 GB/s) [S10] puts a floor of ~20–60 s *of pure I/O* per token even before compute and PCIe transfer; SATA SSDs are 3–5× worse; HDDs drop below 0.1 tok/s [S9][S10].

**Mitigations, in effect:**
1. **Layer-sharded files** — read only the needed ~1.6 GB instead of 10 GB shards (described in the blog as the biggest single I/O win) [S4][S3].
2. **Prefetching** — overlaps next-layer read with current-layer compute; ~10% end-to-end [S1][S2].
3. **Pinned host memory** — faster device copies for layers ≤ 2 GB [S2].
4. **Block-wise weight-only quantization** (4/8-bit, bitsandbytes, at split time; decompressed on load): shrinks shards 4×/2×; README claims **up to 3× inference speed-up, "almost ignorable accuracy loss"** [S1][S3]. Rationale: since the bottleneck is disk loading, only weights need compressing (activations stay full precision) — this is the Dettmers k-bit line of work [S16].
5. **OS page cache**: repeated runs benefit since shards may linger in RAM (also why "system RAM as cache" advice circulates: 64 GB+ RAM can absorb whole models and eliminate disk I/O) [S9].

**Unmitigated:** the PCIe/CPU-RAM hop (~400 MB per layer crossing the bus per forward pass per one analysis [S11]), `load_file`'s full-shard read into RAM (not a lazy mmap at inference time; the blog's "memory mapping" claim refers to safetensors' storage-layout alignment) [S3][S4], and the fact that I/O is multiplied by *every token* of *every* sequence (no caching of weights between tokens — AirLLM intentionally keeps the GPU free of layers because that's the point).

---

## 4. AirLLM vs llama.cpp vs Ollama

### 4.1 Architecture
| | **AirLLM** | **llama.cpp** | **Ollama** |
|---|---|---|---|
| Approach | Layer-by-layer disk streaming (per token) | GGUF mmap + resident weights | llama.cpp backend + model registry/serving |
| Where weights live | Disk; one layer on GPU at a time | mmap'd file; OS pages weights into RAM on first access, then resident | Same as llama.cpp |
| Reads from disk | **Whole model re-read every token** | Once (load); per-page faults afterwards, mostly cached [S8][S17] | Once |
| Precision | FP16 native, optional 4/8-bit weight-only | Q2–Q8 quantized GGUF | Quantized GGUF |
| CPU inference | Yes, but slow [S6] | First-class, SIMD-optimized [S20] | Yes (via llama.cpp) |
| Extras | prefetch, pin_memory, per-expert MoE streaming | KV-cache quantization, speculative decoding (MTP mainline 2026), batching, `-ngl` GPU offload [S18] | REST API, model manager, OpenAI-compatible server [S18] |
| Serving/API | No HTTP server (blocks adoption) [S7] | llama-server [S18] | Built-in [S18] |

**Key mechanical difference:** llama.cpp `mmap`s the GGUF file and lets the OS page weights into RAM **once**; during generation the weights are resident and only cache/activations move. AirLLM tears through disk **per token** — every token is a fresh full-model pass [S7][S8][S17].

### 4.2 Measured throughput (community/secondary, not official)
| Setup | AirLLM | llama.cpp / Ollama |
|---|---|---|
| 70B, RTX 4090-class | ~0.7 tok/s best case [S9] | 8–15 tok/s (70B Q4, RTX 4090) [S9] |
| 70B, 4 GB GPU | 10–20 s/token [S13]; 0.5–2 tok/s typical [S10] | n/a (won't fit, needs ~32–40 GB Q4) [S9] |
| 70B, M2 MacBook | 50 tokens in 12 min (~0.07 tok/s) [S9] | — |
| 70B, batch of 50 prompts | ~5.3 s/token [S9] | — |
| 8B, RTX 4090 | (untested path) | ~62–65 tok/s Q4_K_M; Ollama ≈ −5–15% vs raw llama.cpp [S18] |
| A100 70B in-memory baseline | — | 10–20 tok/s [S10] |

Community ranges: 5 s/token (batched) to 100+ s/token worst case; some report 1 token/min [S15]. A 500-token reply = 5–10 minutes [S10].

---

## 5. Interactive-assistant verdict: **NOT practical** — key insight confirmed

The critical insight holds up under all evidence: **generation decodes one token at a time, but AirLLM re-streams *all* layers from disk for *every* token.** Time-per-token ≈ (model_size / disk_bandwidth) + overhead. For a 70B model that is seconds per token, i.e. 10–60× below the ~20 tok/s minimum for usable chat [S19].

- Interactive chat needs ≥20 tok/s; below 20 "feels broken" [S19]. AirLLM delivers 0.07–2 tok/s [S9][S10][S13].
- **Multi-turn:** each assistant reply re-reads the model fully; with history, KV cache (GPU-resident) grows and squeezes the layer budget — practical contexts of ~512–1024 tokens on 4 GB VRAM [S11][S2]. Every user turn after the first also re-tokenizes and re-reads everything.
- **Tool use / planning:** an agent turn = many generation calls (reason → tool → observe → reason). Each call is a multi-minute disk-thrash; a single tool-use loop becomes 30+ minutes per step. Explicitly unsuitable [S7][S10][S9].
- The author's own guidance: low-end GPUs are "not very suitable for interactive scenarios like chatbots… better fit was offline work such as RAG and PDF analysis" [S4 via S20].
- llama.cpp maintainers' retrospective on AirLLM: even with prefetch, "you end up waiting substantially for the next layer to be read from disk… swapping out layer by layer is way slower than CPU inferencing or mixed GPU/CPU inferencing" [S7].
- Reddit sentiment: "loads the model layer by layer which makes it incredibly slow", "not good for chatbot use cases but good for offline processing that can be run asynchronously", and SSD-wear concern: "SSD will die really fast" [S13].

**Verdict:** batch / one-shot ChatGPT-style single responses (or overnight RAG/analysis jobs) only. Excluded for an interactive Sparrow assistant.

---

## 6. Real-world numbers summary (with reliability caveats)

- **No official tok/s benchmark in the README** — only VRAM claims (70B→4 GB, 405B→8 GB, 671B→~12 GB, Kimi K3→3.72 GB measured end-to-end), prefetch +10%, compression ≤3× [S1].
- Most-cited real-world: ~0.5–2 tok/s (70B, NVMe + modest GPU) [S10]; 0.7 tok/s best case [S9]; 10–20 s/token [S13]; 0.07 tok/s MacBook [S9]; <0.1 tok/s HDD [S10].
- Startup/latency: first run = download + layer decomposition (10–60 min, 150 GB+ peak disk for 70B) [S9][S10]; subsequent loads are fast (shards already on disk), but every generation is still per-token disk-bound.
- RAM: host RAM is used as staging/swap for shards + decompression; guides recommend 32–64 GB [S9]. On 4 GB RAM total, even one 1.6 GB shard + Python + torch leaves almost nothing for cache/KV — CPU mode on such a laptop is marginal at best.
- Caution: several tutorial sites (BrightCoding: "4.3 tok/s on RTX 3050"; tldevtech: "0.5–1 tok/s 70B") are AI-generated/aggregated with inconsistent numbers — treat as Low reliability [S15, S21 class].

---

## 7. Advantages & limitations vs llama.cpp/Ollama

**AirLLM advantages**
1. Runs full-precision 70B–2.8T models on tiny VRAM — nothing else does this without quantization [S1][S9].
2. Weight-only quantization means near-full accuracy vs activation quantized schemes [S1][S16].
3. Trivial HF-compatible API; broad model support via AutoModel [S1].
4. Ideas (per-expert MoE streaming, shard-by-layer, prefetch) are portable and interesting for constrained serving research [S2][S7].

**AirLLM limitations**
1. 10–100× slower generation; seconds–minutes per token [S9][S10][S13].
2. Massive disk usage (2× model size during split; ~130 GB for 70B) and disk wear [S3][S9][S13].
3. No KV-cache optimization, no batching engine, no speculative decoding, no HTTP/OpenAI server [S7][S10].
4. Python/HF-stack overhead; bitsandbytes needed for compression (CUDA-only) [S2][S6].
5. Dense long-context is essentially unsupported in practice (KV cache resident on GPU, max_seq_len default 512) [S2][S11].
6. Maintainer activity sparse since ~2024; community cites "development ground to a halt" [S7][S13].

**llama.cpp/Ollama advantages** — weights resident after load, 10–100× the tok/s at same cost class, CPU-first, quantized KV cache, speculative decoding, real serving APIs, actively maintained [S7][S8][S17][S18].

---

## 8. Adopt / Don't-adopt recommendations for the 4GB-laptop Sparrow assistant

### Don't adopt
1. **Layer-by-layer disk streaming for interactive generation** — per-token full-model re-read is fatal for conversational latency; on 4 GB RAM the shard staging itself is cramped. (If you ever want offline batch runs of huge models, AirLLM is a legit option — but that's a different product than Sparrow.)
2. **PyTorch/HF-transformers runtime on 4 GB RAM** — torch + CUDA/CPU context + Python overhead alone consume 1–2 GB; llama.cpp's C++ engine is the right runtime class for this hardware.
3. **Full-precision dogma** — AirLLM's "no quantization" is a marketing virtue that costs 100× speed; Sparrow should embrace GGUF quantization from the start.
4. **Per-token re-reading as a design** — never structure inference so weights cross storage boundaries per token.

### Adopt (ideas that generalize)
1. **Weight-only block-wise quantization** (Dettmers k-bit [S16]; AirLLM's variant: quantize weights, keep activations fp, ≤1% accuracy loss, ~4× size cut): exactly the trade-off a 4 GB laptop needs. It's the same insight GGUF Q4_K_M ships.
2. **KV-cache discipline** — AirLLM demonstrates that KV cache is the dominant *persistent* per-token memory. For Sparrow: keep context short (≤4K), quantize KV cache (Q8/Q4), or use hybrid-attention models with small KV footprint. This is also the llama.cpp path (`--cache-type-k/q`) [S17].
3. **Activation checkpointing / memory paging mindset** — AirLLM's "keep only what's executing, free everything else, mmap-friendly formats" philosophy is right for fine-tuning or long-context processing under RAM pressure (llama.cpp: KV offload to CPU RAM, mmap, `--cpu-moe` expert offload) [S2][S17].
4. **I/O–compute overlap (prefetch)** — general systems win: e.g. preload the next model/embedding into RAM while the current one runs; mmap GGUF so the OS handles residency.
5. **Per-expert MoE streaming** — *architecture-level* lesson: small-active-parameter MoE models (e.g. 3B-A1B class) are the sweet spot for 4 GB laptops; run them via llama.cpp so weights stay resident.
6. **Format alignment** — safetensors-style aligned, seekable storage; single-file GGUF with mmap is the production version of the same idea [S3][S17].
7. **Model/layer-size budgeting** — the "VRAM = largest layer, not total model" reframe is useful for sizing: for Sparrow it becomes "RAM = whole model (resident) + KV cache + activations ≤ 4 GB", i.e. ~1–3B params at Q4 is the ceiling.

---

## 9. Bibliography

1. **AirLLM GitHub README** — Gavin Li (lyogavin) / AirLLM project. Updated 2026-07 (v3.0 FP8/Kimi K3 updates). URL: https://github.com/lyogavin/airllm — **Reliability: High** (official docs). Extracted: layer-streaming design; VRAM table (8B→1–2 GB … 671B→~12 GB; Kimi K3 2.8T→3.72 GB); prefetch +10% (v2.5); compression ≤3× speedup, "almost ignorable accuracy loss"; CPU inference (v2.10.1); model support list; disk-space warnings; citation entry "AirLLM: scaling large language models on low-end commodity computers".

2. **AirLLM source: `airllm_base.py`** — AirLLM project. URL: https://github.com/lyogavin/airllm/blob/main/air_llm/airllm/airllm_base.py — **Reliability: High** (primary source). Extracted: meta-device init via `init_empty_weights`; forward pre/post hooks streaming weights disk→GPU→meta per module; `ThreadPoolExecutor(1)` prefetch with pinned memory (≤2 GB layers); per-expert MoE hooks; KV cache left to HF generation on running device; `max_seq_len` default 512; prefetch disabled under compression; device patch reports cuda for cache placement.

3. **AirLLM source: `utils.py` + `persist/safetensor_model_persister.py`** — AirLLM project. URLs: https://github.com/lyogavin/airllm/blob/main/air_llm/airllm/utils.py and https://github.com/lyogavin/airllm/blob/main/air_llm/airllm/persist/safetensor_model_persister.py — **Reliability: High** (primary source). Extracted: `split_and_save_layers` one-time per-layer sharding with `.done` markers and `NotEnoughSpaceException`; `load_file(device="cpu")` full-shard reads; 4/8-bit bitsandbytes block-wise compression at split time + decompress-on-load; `clean_memory()` = gc + `malloc_trim` + `cuda.empty_cache`; hard-link passthrough for already-sharded checkpoints.

4. **"Unbelievable! Run 70B LLM Inference on a Single 4GB GPU with This NEW Technique"** — Gavin Li, Hugging Face blog (Community Article), 2023-11-30. URL: https://huggingface.co/blog/lyogavin/airllm — **Reliability: High** (author-written technical explainer). Extracted: layer-wise inference principle (1/80 of model per layer ≈1.6 GB); KV cache as the largest GPU-resident cache; why 10 GB shards waste I/O; safetensors format/mmap alignment claim; meta device (accelerate); O(logn)-style attention memory note; training cannot reuse the trick (gradients need forward activations; gradient/activation checkpointing as the analogous technique).

5. **airllm PyPI package page (v3.1.0)** — Gavin Li; latest release 2026-07-29. URL: https://pypi.org/project/airllm/ — **Reliability: High** (official distribution metadata). Extracted: version history (2.10.1 CPU inference, 2.11.0 Qwen2.5, v3.0 FP8 + DeepSeek-V3/Qwen3-235B, Kimi K3 support 2026-07); ~28.6k stars, 96 open issues.

6. **GitHub issue #210: "How to use CPU inference?"** — tanbw (reporter), lyogavin (maintainer label), Hotragn (comment), created 2025-01-25, updated 2026-07-24. URL: https://github.com/lyogavin/airllm/issues/210 — **Reliability: Med** (community + maintainer on official repo). Extracted: `device="cpu"` works on v3.0.1; compression is bitsandbytes/CUDA-only; maintainer statement that CPU gives memory-frugality "but not the speed"; pre-3.0 BetterTransformer error class.

7. **llama.cpp discussion #20045: "Revisiting AirLLM and now RabbitLLM functionality…"** — Sophist-UK (plus astroanax), ggml-org/llama.cpp, 2026-03-02. URL: https://github.com/ggml-org/llama.cpp/discussions/20045 — **Reliability: Med-High** (informed community on the mainline engine repo). Extracted: conclusion that layer-by-layer swapping "is way slower than CPU inferencing or mixed GPU/CPU inferencing"; prefetch still leaves you "waiting substantially"; AirLLM "development ground to a halt"; no OpenAI/Anthropic HTTP server hindered adoption; hybrid ideas (keep most layers resident, swap only some) as the promising follow-up — the same conclusion Sparrow should reach.

8. **llama.cpp discussion #18758: "Mmap faster than direct I/O for MoE models"** — qdacsvx et al., 2026-01-11. URL: https://github.com/ggml-org/llama.cpp/discussions/18758 — **Reliability: Med** (community measurements). Extracted: mmap + OS page cache keeps weights resident across runs (loads in seconds); O_DIRECT bypasses cache and is slower on repeat runs; 16KiB page faults + kernel readahead can't express expert-layout locality; slice reads beat fault-streaming +13–14%.

9. **"AirLLM Tested: Run a 70B LLM on a 4GB GPU — Does It Work?"** — Nerd Level Tech, 2026-04-05. URL: https://nerdleveltech.com/airllm-run-70b-llm-single-4gb-gpu — **Reliability: Med** (secondary blog, footnoted sources; consistent with primary). Extracted: measured 0.7 tok/s best case (NVMe+GPU), ~0.07 tok/s (M2 MacBook, 50 tokens/12 min), ~1 token/min (Colab T4 7B), ~5.3 s/token (batch 50 prompts, 70B); NVMe 3–5× SATA; llama.cpp 70B Q4 RTX 4090 = 8–15 tok/s (10–20× faster); interactive threshold 20+ tok/s; disk needs 150 GB+ peak.

10. **"Running 70B LLMs on a 4GB GPU: How AirLLM Trades Speed for Accessibility"** — Rob Ragan, Starlog, 2026-05-08. URL: https://starlog.is/articles/llm-engineering/lyogavin-airllm — **Reliability: Med** (repository-analysis article, numbers consistent). Extracted: 0.5–2 tok/s typical; 500-token reply = 5–10 min; <0.1 tok/s on HDD; NVMe 2–7 GB/s rationale; no batching/speculative decoding/KV optimization; decomposition 30–60 min for 70B; 150 GB+ peak disk.

11. **"AirLLM: 70B Parameter Inference on 4GB GPUs via Layer-Wise Offloading"** — AISignal, 2026-04-12. URL: https://www.aisignal.dev/analysis/lyogavin-airllm — **Reliability: Med-Low** (secondary analysis; some numbers uncorroborated). Extracted: ~400 MB/layer PCIe transfer claim; PCIe bandwidth as the effective bottleneck; KV-cache practical limit ~512–1024 tokens on 4 GB; INT4 70B ≈ 2–5 tokens/min (RTX 3060 12GB, PCIe 4.0); its llama.cpp 70B "10-20 tokens/min" row appears erroneous — treat with caution.

12. **"I Ran a 70B Language Model on My 4GB GPU, and It Actually Worked"** — Muhammad Hassan Ali, Towards AI (Medium), 2026-02-20. URL: https://pub.towardsai.net/i-ran-a-70b-language-model-on-my-4gb-gpu-and-it-actually-worked-here-is-what-i-found-795185975f3b — **Reliability: Low-Med** (first-person, member-gated, no raw numbers). Extracted: 140 GB VRAM requirement for full-precision 70B; AirLLM ran it on 4 GB; tone is promotional; no timings published.

13. **Reddit r/LocalLLaMA: "405B LLaMa on 8GB VRAM — AirLLM"** — uchiha_indra, c. 2024. URL: https://www.reddit.com/r/LocalLLaMA/comments/1foyv5x/405b_llama_on_8gb_vram_airllm/ — **Reliability: Low** (community anecdote; thread summaries). Extracted: "~10-20 seconds per token on AirLLM 70b running on 4GB vram"; "loads the model layer by layer which makes it incredibly slow"; "Not good for chatbot use cases but good for offline processing"; "SSD will die really fast"; "crappy bugged spaghetti code" install reports; "the project is not actively maintained".

14. **Reddit r/LocalLLaMA: "Layer-by-layer inferencing via AirLLM and what else?"** — c. 2024. URL: https://www.reddit.com/r/LocalLLaMA/comments/1c4sr34/layerbylayer_inferencing_via_airllm_and_what_else/ — **Reliability: Low** (community anecdote). Extracted: "very slow (100s per token)… almost fast enough if I run my Y/N queries overnight" — an excellent real-world statement of AirLLM's actual use case.

15. **"AirLLM Claims You Can Run a 70B Model on 4GB of VRAM. Here's What They're Not Telling You."** — Sumit Pandey, Towards Deep Learning (Medium), 2026-03-02. URL: https://www.towardsdeeplearning.com/airllm-claims-you-can-run-a-70b-model-on-4gb-of-vram-heres-what-they-re-not-telling-you-c4ca099dd75a — **Reliability: Low-Med** (critical review, aggregated community reports). Extracted: community speed range 5 s/token (batched) to 100+ s/token worst case; some users at 1 token/min; critique of the "70B on 4GB" headline framing.

16. **"The case for 4-bit precision: k-bit Inference Scaling Laws"** — Tim Dettmers, Ruslan Svirschevski, Vage Egiazarian, Denis Kuznedelev, Elias Frantar, Saleh Ashkboos, Alexander Borzunov, Torsten Hoefler, Dan Alistarh; arXiv:2212.09720, 2022 (updated 2023). URL: https://arxiv.org/abs/2212.09720 — **Reliability: High** (peer-reviewed/arxiv academic). Extracted: 4-bit is near-optimal for weight-only quantization (~±0.8% zero-shot accuracy vs FP16 across 35k+ experiments); the research AirLLM's block-wise compression cites for its accuracy claim.

17. **"GGUF Format: A Complete Guide to Local LLM Inference"** — DataCamp, 2026-06-17. URL: https://www.datacamp.com/tutorial/gguf-format-a-complete-guide — **Reliability: Med** (tutorial). Extracted: GGUF single-file + mmap semantics — OS maps file into virtual memory, pages weights in as needed, "does not eliminate the memory requirements"; used by llama.cpp, Ollama, LM Studio; Q4_K_M as default balance point.

18. **"llama.cpp vs Ollama vs vLLM: One User vs Many"** — InsiderLLM, 2026-02-03. URL: https://insiderllm.com/guides/llamacpp-vs-ollama-vs-vllm/ — **Reliability: Med** (benchmark compilation). Extracted: 8B Q4_K_M on RTX 4090: llama.cpp ~65 tok/s, Ollama ~62 tok/s (~5–15% wrapper overhead); Ollama tracks llama.cpp features on a lag; llama-swap for hot-swapping; quantization format, not runtime, dominates the gap.

19. **"How Many Tokens Per Second Is 'Good' for Local LLMs?"** — Peter Song, ML Journey, 2026-02-07. URL: https://mljourney.com/how-many-tokens-per-second-is-good-for-local-llms/ — **Reliability: Med** (synthesis). Extracted: interactive thresholds — <10 tok/s frustrating, 10–20 sluggish, 20 tok/s minimum for interactive, 40+ comfortable; TTFT matters as much as throughput; 200-token replies at 5/10/20/40/80 tok/s take 53/27/13/7/3 s.

20. **"What Is AirLLM? 7 Critical Facts…"** — Progressive Robot, 2026-04-14. URL: https://www.progressiverobot.com/2026/04/14/what-is-airllm — **Reliability: Low-Med** (secondary). Extracted: cites author's own HF write-up: T4 test stayed <4 GB GPU memory but "quite slow… not very suitable for interactive scenarios like chatbots", better fit "offline work such as RAG and PDF analysis"; first run disk-intensive; `MetadataIncompleteBuffer` FAQ error tied to disk exhaustion.

21. **DeepWiki: lyogavin/airllm** — DeepWiki, 2026-06-30. URL: https://deepwiki.com/lyogavin/airllm — **Reliability: Med** (automated code analysis). Extracted: confirms framework purpose (inference memory optimization for 70B+ on ≥4 GB VRAM, no quantization/distillation/pruning); architectural overview consistent with source reading.

22. **"What is AirLLM?"** — TL Dev Tech (aggregator). URL: https://www.tldevtech.com/topic/airllm — **Reliability: Low** (aggregated, partly inaccurate — e.g. "CPU RAM requirement… 70B needs ~140 GB system RAM" is wrong for the disk-streaming design). Used only as corroboration of the 0.5–1 tok/s (70B) ballpark; treat numbers skeptically.

---

## 10. Bottom line for Sparrow

AirLLM's *problem statement* is exactly Sparrow's (frontier-class capability on commodity hardware), but its *solution* (per-token disk streaming) is the wrong trade for an interactive assistant. Adopt its optimization *principles* — weight-only quantization, KV-cache economy, activation/state checkpointing, mmap-based loading, I/O–compute overlap, small-active-parameter MoE selection — and run them inside a llama.cpp/Ollama-style resident-weights engine, which is what the community converged on after AirLLM's own experience [S7].
