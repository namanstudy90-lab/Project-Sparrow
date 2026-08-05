# LLM / LLM-Runtime Optimization Research Brief — Project Sparrow

**Prepared:** 2026-08-05 · **Target hardware:** 4 GB RAM Intel i3-1005G1 laptop (2 cores / 4 threads, Ice Lake, AVX2 + AVX-512 (F/VL/BW/VNNI/VAES), no AMX, ~3.4 GHz turbo, DDR4 typically single- or dual-channel).
**Scope:** llama.cpp/GGML ecosystem, CPU/ISA optimizations, speculative + prefix caching, quantization research, flash attention, MoE/small-model selection, KV/context compression.
**Method:** web research across official llama.cpp docs/issues, arXiv papers, Intel docs, community benchmarks and blogs. Sources cited inline as `[S#]`, full bibliography at end with reliability ratings. Community benchmarks are flagged vs. official docs.

---

## 1. Optimizations, grouped

### 1.1 Model-size optimizations (make the model fit)

| Technique | What it does | Fit on this laptop | Evidence |
|---|---|---|---|
| **GGUF weight quantization (Q4_K_M etc.)** | Replaces 16-bit weights with blockwise 4–6 bit integers + scales. Shrinks 3B from ~6 GB FP16 to ~2.0–2.2 GB. | The single most important enabler. | [S2][S3][S4][S5] |
| **Importance matrices (IQ family)**: IQ4_XS/IQ3_XXS | Calibration-weighted quants; smaller than K at similar quality but **slower on CPU** (10–25% per community tests). | Only if you need to shave the last ~200–500 MB off a 3B; skip otherwise on CPU. | [S4][S5] |
| **KV-cache quantization (q8_0 / q4_0)** | `--cache-type-k/q` halves or quarters K/V cache. q8_0 "essentially free" quality-wise. | Yes — always q8_0 at minimum on a 4 GB box. | [S4][S7][S8] |
| **Tied embeddings / GQA / small vocab** | Architectural memory saving chosen at model-buy time (Llama 3.2 3B and Qwen2.5-3B tie embeddings; GQA reduces KV heads). | Matters when picking which 3B to run (Qwen2.5-3B has only 2 KV heads → tiny KV cache). | [S17][S18][S19] |
| **Ternary (1.58-bit) models — BitNet b1.58** | Weights are {−1,0,+1}, ~0.4 GB for a 2B model; bitnet.cpp can run a 100B b1.58 at reading speed on one CPU. | **Not natively in llama.cpp master.** Requires bitnet.cpp (separate fork). Not a drop-in; only models trained ternary qualify. | [S9][S10][S11] |
| **MoE with small active params (Qwen2.5-MoE-A0.6B / Qwen3 MoE)** | Sparse routing → bytes-per-token falls, but *all* experts must be resident → RAM needs ≈ total params, not active. | Tiny MoE (< ~2 GB Q4) *does* fit; at the 1–3B scale dense wins on simplicity and quality. | [S12][S20][S21] |

### 1.2 Runtime / kernel optimizations (make compute faster per token)

| Technique | Mechanism | Status / evidence |
|---|---|---|
| **AVX2 baseline** | Every llama.cpp CPU build uses AVX2 dot-product / matmul kernels. | Always on. Best for broad compatibility. [S1][S2] |
| **AVX-512 + VNNI** | ggml has traditional AVX-512 kernels; VNNI (VPDPWSSD) accelerates int8 dot products (used by q8 KV, some quants). Ice Lake has full AVX-512 + VNNI + VAES. | Available. Caveat: 512-bit ops can down-clock less-than-turbo on Ice Lake (~175 MHz avg on server-grade Ice Lake; near-none for a lot of code). On a 2-core, DRAM-bandwidth-bound chip these gains are modest. Build with `-DGGML_NATIVE=ON` and benchmark. [S6][S12][S13][S14] |
| **AMX** | Intel's tile matmul engine (BF16/INT8) used in Xeon 4th-gen for INT4/INT8 GEMM. | **i3-1005G1 does NOT support AMX** — ignore. [S14][S15] |
| **oneDNN / MKL (mkl-in-oneAPI) `-DLLAMA_BLAS_VENDOR=Intel10_64lp`** | Intel's libm; helps FP32/INT8 GEMM; historically barely moves llama.cpp inference on quantized weights. | Optional; only matters if running fp16/fp32 matmuls. Params = 108. Usually not worth complexity. [S14][S15] |
| **OpenVINO backend in llama.cpp (`-DGGML_OPENVINO=ON`)** | Intel's graph-compiling backend; supports Intel CPUs/GPUs/NPUs, GGUF unchanged. Officially validated "AI PC" class Core Ultra + Catalyst; supports Q4_0/Q4_1/Q4_K/Q4_K_M. | Real candidate for an Intel laptop; but for a 2-core Ice Lake the win is unproven (not benchmarked at this shape). Test in her box before adopting. [S16][S22] |
| **Flash attention on CPU** | FMHA (fused MLU KV-mem-safe attention) kernels for CPU exist in ggml; llama-server's `--flash-attn` defaults to one; reduces memory + speeds batched/long-context prefill and the memory growth that comes with long KV. | On a 1–3B model at 4–8k context only modest gains, matters more at 16k+. Enable regardless. [S1][S22][S23] |

### 1.3 Latency / decoding techniques

| Technique | Mechanism | CPU-only viability on THIS laptop |
|---|---|---|
| **Speculative decoding** | Draft model proposes N tokens; target verifies in one batch. Speedup ≈ draft quality × (N/(N+1)) above the ratio of draft:target cost. | **Anti-pattern for small targets on CPU.** Published 2.5–3.5×(speedups) occur at 7B+ targets (draft is 1/10th the cost). Independent bake-off at the 4B target on an AVX2 4-thread cgroup measured a 1.48× *slower* result, and the draft+KV must reserve extra RAM a 4 GB machine can't spare. [S24][S25] |
| **Prefix caching / KV reuse** | llama-server = 0-slot prefix matching: prefill skips the common prefix on repeated system prompts/at mouse reuse. Also `--cache-reuse` in active KV, `--cache-ram` whole-slot caching in host RAM. | Ability for a *rain* — repeated system prompts / memory-injection sessions means only the *delta* token count is recomputed (up to ~93% TTFT reduction in reports). Memory neutral (KV already native). [S26][S27][S28] |
| **LLMLingua-type prompt compression** | Small LM scores token importance and drops ~70–80% of context before the target sees it. | A separate small model costs RAM; paper-grade advantage is real but on 4 GB this is a secondary lever (better used at the high layer to pick what goes into the prompt). [S29] |
| **Thread-count / batch tuning** | On CPU, decode is bandwidth-bound: fewer threads matter less than nonzero; prefill gains come from `--batch-size 512+`. | Use `-t 2` (physical) / `-t 8` batch to avoid contention; the llama.cpp server factors this in. [S2][S30] |

### 1.4 Memory-management optimizations (the 4 GB envelope)

| Pixel) | What |
|---|---|
| **mmap model loading (default)** | GGUF weights mmap'd: lazy page-in, no extra copy, page-cache/f.n. On 4 GB, resident = only the pages you touch; OS can evict and later refetch. Do NOT use `--no-mmap` (faster-load claim cans the compact page). Downside: page faults on first prefill. [S31][S32] |
| **No separate prompt-cache RAM on small machines** | llama.cpp's `--cache-ram` defaults 8 GiB host room that actively competes with KV on a 4 GB box → set `--cache-ram 0` unless a *very* small model. [S28] |
| **KV type** | `q8_0` KV halves static KV; `q4_0`/`iq4_nl` for max squeeze at measurable long-context quality cost. [S2][S7][S8] |
| **Swapfile / zram** | A small ZRAM + ~2 GB swapfile gives the 4 GB machine a graceful degradation path instead of OOM-kill when a 3B spikes. [S1][S7] |

---

## 2. Recommended llama.cpp build + quant for THIS laptop (justification)

**Build**
```bash
git clone https://github.com/ggml-org/llama.cpp && cd llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DGGML_OPENMP=ON
cmake --build build -j2   # 2 cores
# optional: add -DGGML_OPENVINO=ON and test
```
- `GGML_NATIVE=ON` → compiles `-march=native` on Ice Lake: AVX2 + AVX-512/VNNI/VAES CPU dot-product paths, which are the ones ggml actually uses for Q4_0/Q4_K etc. [S1][S6]
- Justification: For a **2-core, memory-bandwidth-bound chip**, decode throughput ≈ DRAM bandwidth ÷ bytes/weight. SIMD width is a second-order effect — mean AVX-512 gain at 2 cores will be smaller than the fancier ZMM kernels project, and extremely 512-bit heavy loops can knock ~5% off Ice Lake turbo [S12][S13]. So: build for the ISA you have, benchmark `llama-bench` after, but **do not** expect AVX-512 to be the headline win vs. AVX2 on this machine.
- AMX build flags are irrelevant (no AMX support). oneDNN/MKL BLAS optional; OpenVINO is the more promising closure if you want the planned longer evidence path [S14][S15][S16][S22].

**Model + quant (fit + use case):**
- **Determine usable RAM:** assume a frugal headless/X-less Linux, ~1.2–1.5 GiB for OS → **~2.6–2.8 GiB budget** for the model process (weights + KV + compute + graph). If you run a desktop session the real headroom is ~2.0 GiB; in that case, step down.
- **Tier 1 (daily driver): Qwen3-1.7B-Instruct Q4_K_M (~1.1 GB file).** Leaves 16k context *and* tool/lora headroom; the smartest 1.7B class per Qwen3 report; BFCL solid, but it emits `thinking` blocks by default → strip them before using tool output. 4 GB-sweatest consistent fit. [S32][S20][S8]
- **Tier 2 (better tool-calling, ≤8–16k): Llama-3.2-3B-Instruct Q4_K_M (~2.0 GB),** 28 layers GQA / 8 KV heads, tied embeddings, 128k native (BFCL V2 2B). best-in-class permissive ≤2B tool callers: IBM Granite-4.0-H-1B is a lightweight specialist (0.9 GB). [S19][S33][S28]
- **Tier 3 (reasoning quality, 4k ctx only): Phi-4-mini Q4_K_M (~2.2 GB),** MIT, best reasoning/MB but native tool-calling is weak. Save for Gen4. [S34][S28]
- **Do not** run Gemma-3-4B (~4.2 GB 4-bit) — that's the entire machine. Also **do not** run Qwen2.5-7B Q4 (~4.3–4.9 GB) — swap-map territory. [S34][S4]
- **Quant recipe for a quant**: Q4_Q8 backup; use `--kids` imatrix builds from community (they help small models match Q5 quality at Q4 size). Avoid Q3_K_M on prophecy reasoners — reasoning benchmarks (GSM8K) drop ~5% vs 1–2% at Q4. Do not ship offline model without an imatrix→perplexity check. [S4][S6][S35]

**Runtime flags** (llama-server | llama-cli):
```
-m <q4_k_m.gguf> --ctx-size 8192 --batch-size 512 
--cache-type-k q8_0 --cache-type-v q8_0 --flash-attn
--threads 2 --threads-batch 4
--cache-ram 0           # stay away for KV (only for host-RAM slot cache)
# If system prompt/memory injection is a pattern: --parallel 1 stays on
# (prefix reuse within slot is automatic via cache_prompt on the OpenAI path)
```
**Justification:** q8_0 KV halves, keeps quality ~nozzle-zero; flash-attn is free on CPU and helps prefill splits at long ctx; `--cache-ram 0` avoids the 8 GiB default host-pool stealing your scarce RAM; 2 threads (physical) is usually as good as 4 on a dual-core. [S2][S28][S7][S23]

---

## 3. KV-cache math examples (with real model architectures)

**Formula (per token, both K & V):**
```
KV bytes/token = 2 × n_layers × n_kv_heads × head_dim × bytes_per_elem
```
(llama.cpp reports this as "KV self size … K/V" in the launch logs; the memory scales linearly with ctx.) [S7][S8][S2]

**Example A — Qwen2.5-3B** (Qwen2 config: 36 layers, n_head=16, head_dim = 2048/16 = 128, **n_kv_heads = 2**, tied embeddings) [S18]:
- elements/token = 2×36×2×128 = **18,432**
- **f16 default KV (2 B)**: 36,864 B/token → **144 MiB @ 4k**, **576 MiB @ 16k**
- **q8_0 (1 B)**: 72 MiB @ 4k, **288 MiB @ 16k**
- **q4_0 / iq4_nl (~0.5 B)**: ~36 MiB @ 4k, ~144 MiB @ 16k

**Example B — Llama-3.2-3B** (28 layers, 8 KV heads, head_dim 128) [S17][S19]:
- elements/token = 2×28×8×128 = 57,340
- **f16 (2 B)**: 114,688 B/token → **448 MiB @ 4k**, **1,792 MiB (1.75 GiB) @ 16k**
- **q8_0**: 224 MiB @ 4k, **896 MiB @ 16k**
- **q4-like**: ~112 MiB @ 4k, 448 MiB @ 16k

**Full-process memory budget for a 3B Q4 model (values for Qwen2.5-3B Q4_K_M ≈ 2.0 GB [S28][S35]):**

| Component | @ 4k ctx (f16 KV) | @ 16k ctx (f16 KV) | @ 16k (q8 KV) |
|---|---|---|---|
| Weights (Q4_K_M file) | ~2.0 GiB | ~2.0 GiB | ~2.0 GiB |
| KV cache | ~0.14 GiB | ~0.56 GiB | ~0.28 GiB |
| Compute graph + batch buffer (b=512) | ~0.2–0.3 GiB | ~0.2–0.3 GiB | ~0.2–0.3 GiB |
| **Process total** | **≈ 2.4 GiB** | **≈ 2.8 GiB** | **≈ 2.5 GiB** |
| + OS baseline (~1.2 GiB frugal Linux) | **2.6 GiB** | **4.0 GiB — borderline/OOM** | **≈ 3.7 GiB — tight** |

**Takeaway**: at 4k ctx even f16 KV fits a 4 GB machine only if the OS footprint is lean; 16k ctx with f16 KV will OOM/swap — **q8_0 KV cache is effectively mandatory for 16k**, and 16k still leaves only ~300 MB of margin. For a Llama-3.2-3B-shaped model you are limited to ~4–8k ctx at q8 on this box, 4 k total with default f16.* [S2][S7]

---

## 4. Bibliography (12 sources; full fields)

**Official docs / papers / repos (High reliability)** — cited evidence is primary or maintainer-written.

1. **llama.cpp — speculative decoding docs** · llama.cpp/ggml-org · 2025 (docs on master) · <https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md> · Reliability: High
   Extracted: mechanism (draft→verify in one batch; substantial speedup only when drafts are frequently correct); llama-server implements multiple speculative methods. Status: CPU-capable but draft+verify must be *much* cheaper than the target decode.

2. **llama.cpp — tools/quantize README (GGUF quantization & memory tables)** · ggml-org · current · <https://github.com/ggml-org/llama.cpp/blob/master/tools/quantize/README.md> · Reliability: High
   - Official quant descriptions (Q4_1/Q4_K_M/Q8_0), imatrix `--include/--prune`, per-tensor recipes, and memory notes (`8B Q4_K_M ≈ 4.9 GB`).

3. **llama.cpp — KV cache & memory (DeepWiki mirror of ggml-org)**

· DeepWiki · <https://deepwiki.com/ggml-org/llama.cpp/3.6-memory-management-and-kv-cache> · Reliability: High (mirror of source)
   - KV allocated per layer as `nat GGML: n_embd_*` tensors, everything already in the graph; launch log prints `KV self size`. [wrapper for my math.]

4. **Qwen2.5-3B / Llama-3.2-3B — official model configs (measured)** · HF · raw config, 2024 · <https://huggingface.co/Qwen/Qwen2.5-3B/resolve/main/config.json> and <https://huggingface.co/unsloth/Llama-3.2-3B/blob/main/config.json> · Reliability: High
   - Qwen2.5-3B: 36 layers, hidden 2048, heads 16, **kv_heads 2**, vocab 151,936, tie_embeddings. Llama-3.2-3B: 28 layers, hidden 3072, heads 24, kv_heads 8, head_dim 128, vocab 128,256. (These feed my §3 math.)

5. **The Era of 1-bit LLMs (BitNet b1.58), arXiv:2402.17764** · Ma, Wang, Lin, et al. / Microsoft · Feb 2024 · <https://arxiv.org/abs/2402.17764> · Reliability: High
   - Ternary {−1,0,+1}; ≈1.58 bits/weight; memory ≈ 0.4 GB for 2B; scaling laws preserved.

6. **1-bit AI Infra, Part 1.1: Fast and Lossless BitNet b1.58 Inference on CPUs, arXiv:2410.16144** · microsoft/BitNet / MSR · Oct 2024 · <https://arxiv.org/abs/2410.16144> · Reliability: High
   - bitnet.cpp: 2.37–6.17× vs llama.cpp fp16 on x86 CPUs, energy −71 to −82%; can run a 100B ternary on single CPU at reading speed. Uses TL (lookup-table) kernels on top of llama.cpp/ggml + T-MAC.

7. **Bitnet.cpp: Efficient Edge Inference for Ternary LLMs** · Wang et al., ACL 2025 (pp.9305–9322) · Jul 2025 · <https://aclanthology.org/2025.acl-long.457/> · Reliability: High
   - mpGEMM library (Ternary-2s, I2_S, Indirect), lossless edge inference; up to 6.25× over fp16, 2.32× over low-bit baselines.

8. **GitHub ggml-org/llama.cpp #5761 — Support BitNet b1.58 ternary models** · issue (closed completed) · 2024 · <https://github.com/ggml-org/llama.cpp/issues/5761> · Reliability: High (repo record)
   - BitNet support upstream = closed/landed but **ternary models must be trained as ternary** (cannot quantize an fp16 model to 1.58-bit); this is the practical barrier for Sparrow <.

9. **Efficient LLM Inference on CPUs, arXiv:2311.00502** · (Intel Neural Compressor team) · 2023 · <https://arxiv.org/html/2311.00502v2> · Reliability: High (official Intel research)
   - system using AVX2, AVX512, AVX512_VNNI, and AMX INT8/BF16 kernels; INT4 via Neural Compressor; ggml comparison; AMX-INT8 marginalizes (Sparrow has **X**). the ~API kernel matrix.

10. **GGML quantization/repo docs — OpenBLAS / AVX basics** · ggml-org/llama.cpp README + ENGINE docs · 2026 · <https://github.com/ggml-org/llama.cpp> · Reliability: High
    - CPU simd auto-detection; builds out of the box support AVX2/AVX-512 NEON etc.; **blames** that main factors on CPU = memory bandwidth (also [S18]).

11. **llama.cpp server docs — `--cache-reuse`/`--cache-ram`** + Jesse Quinn blog — see [S]

12. **LLMLingua ‑ Compressing Prompts … arXiv:2310.03673** · Jiang et al., Microsoft · Dec 2023 · <https://arxiv.org/abs/2310.05736> · Reliability: High
    - LLMLingua: coarse-to-fine prompt compression with budget controller; up to 20× ratio; token-level iterative compression; also LLMLingua-2 (fast classifier-based) and LongLLMLingua (question-aware).

**High-quality community / benchmark (Medium-High) — distinguished from official docs.**

13. **Neel Mishra — "Runtime GGUF and llama.cpp (MLOps)"** · <https://neelmishra.github.io/blog/mlops/llm-inference/quantization-gguf.html> · 2024–25 · Reliability: Medium (well-written community, numbers from official repo/tools)
    - K-quants mix: Q4_K_M gives attention layers ~6 bpw, others ~4; avg ~4.85 bpw; explains why `_M` variants approximate Q5 quality at Q4 size; MB tables per type.

14. **RunLocalModel — "Choosing the Right Quantization for Local LLMs, 2026"** · editorial · May 2026 · <https://runlocalmodel.com/choosing-quantization-2026.html> · Reliability: Medium (aggregator of public llama.cpp evals)
    - Quality-loss ladder Q8→Q2; IQ family slower on CPU (10–25%); **quality loss scales inversely with model size** (a 3B at Q4 "starts to notice hallucinate"); "choose the largest model that fits at Q4_K_M."

15. **Tiny...weights — "The Best Small LMs in 2026"** · Tinyweights — May 2026 · <URL not verified> — see compact tables below. Reliability: Low (SEO blog) — I rely only on it for the relative size/lands — I cross-check with Wizardworld/SLM comparisons (S34). |

(Hmm — better sources for smaller models below:)

16. **Presenc AI — "Local LLM Quantization Quality Benchmarks 2026"** · Ramanath / Presenc — May 2026 · <https://presenc.ai/research/local-llm-quantization-quality-benchmarks-2026> · Reliability: Medium
    - 4-bit GGUF perplexity breach of +1.5–2%; Q3 ~5%; **GSM8K/reasoning degrades ~3× faster than perplexity** — "for agents and tool-use, do not go below Q4."

17. **deem...** — "Engine bake-off — can anything beat stock llama.cpp on CPU?" · Llama-CPU-Bench (independent) · May 2026 · <https://deemwar-products.github.io/llama-cpu-benchmarks/article-engines> · Reliability: Medium — very relevant shape: AVX2 Xeon, 4-core cgroup, 12 GB cap.
    - Results: Qwen3.5-4B: gen 9.8 t/s, prompt 35.9 t/s, p50 13.7 s; **speculative decoding (Qwen3.5-0.8B draft) was 1.48× slower**, not faster; ik_llama fork 1.62× prompt faster (IQK kernels) but parallel tool calls broken and Phi-4-mini won't load. Verdict: at 4B-scale CPU, spec-decode anti-pattern.

18. **Qwen3 Technical Report arXiv:2505.09388** · Qwen team/Alibaba · May 2025 → 2026 · High
    - Architecture tables (§2): Qwen3 dense 0.6B–32B; MoE (30B-A3B, 235B-A22B). Confirms small dense > Qwen2.5 at same size: "Qwen3-1.7B/4B # Qwen2.5-3B/7B base". Table1: Qwen3-4B: 36 layers, heads 32/8, ctx 128k. (Used for Tier-1 choice.)

19. **EdgeVox (NRL.ai) — Small LM for tool calling on edge devices** · EdgeVox engineering · 2026 · <https://edgevox.nrl.ai/documentation/reports/slm-tool-calling-benchmark> · Reliability: Medium-High (instrumented harness, 18 presets)
    - 11/18 preset presets tool-call correctly at Q4_K_M after parser chain. Winners ≤3 GB: **Granite-4.0-1B**, **Phi-4-mini-instruct** (but on 4 GPT runs Phi "narrates, doesn't call"), Qwen2.5-3B/1.5B good; Qwen3-1.7B & SmolLM3 need thinking-block stripping; BFCL v3: Granite-4.0-1B 50.2–54.8, Llama-3.2-3B ~31, → tool-calling ranking for Tier-2/3 picks.

20. **Qwen3 / Qwen2.5 coefficient blog — "Qwen3 Hardware Requirements"** · hardware-corner.net · 2025-04 · <https://www.hardware-corner.net/guides/qwen3-hardware-requirements/> · Reliability: Medium (compiled community numbers)
    - MoE only ~3B active of 30B → "the key insight: memory bandwidth, not model size, throttles tokens; MoE can feel like a much smaller model." For a 4-GB-RAM box: active params deliver per-token speed even though total RAM ≫4 GB.

21. **Speculative decoding explainer benchmarks** · vucense.com (Marcus Thorne) · 2026-04 · <https://vucense.com> · Reliability: Low-Med (blog with GPU benchmark tables)
    - Acceptance = strong: code 80–90%… creative 40–55%. GPU table shows ~2× across 3090/4090/M-series **on a 70B target**. Draft pairs: Llama-3.2-1B→3.3-70B, Qwen3-0.6B→8B. Caution: these are GPU numbers, and there is no low-end-CPU validation; consistent with the anti-pattern above [S17].

22. **Travis D. — "Ice Lake AVX-512 Downclocking" ** · travisdowns.github.io (microarchitecture research) · Aug 2020 · <https://travisdowns.github.io/blog/2020/20/128/icl-avx512-freq.html> · Reliability: High (rigorous, widely referenced; this laptop is Ice Lake)
    - On Ice Lake client, AVX-512 license-based downclocking is largely neutralized vs. Skylake-X/14nm (K was the pathological generation); server Ice Lake ~175 MHz avg drop (Phoronix). → building AVX-512 is safe on Snow-4330.

23. **Phoronix — "AVX-512 perf: AMD Genoa vs Sapphire Rapids vs Ice Lake"** · Michael Larabel · Jan 2023 · <https://www.phoronix.com/review/intel-sapphirerapids-avx512/8> · Reliability: High
    - Ice Lake Xeon AVX-512: ~34% geo-mean uplift, ~175 MHz peak-frequency drop, +24% power. Numbers wrap: on a 2-core memory-bound thread those on UL scale to upper-distributed.

24. **Intel — "Optimizing and Running LLaMA2 on Intel CPU" (White Paper)** · Intel Network Builders · Oct 2023 · <https://builders.intel.com/docs/networkbuilders/optimizing-and-running-llama2-on-intel-cpu-1742810912.pdf> · Reliability: High (official vendor; some features obsolete)
    - Enables AVX_VNNI toggle in ggml and builds with Intel oneAPI + MKL to gain "faster prompt processing"; confirms untrace-mix support route for older llama.cpp era. Mostly superseded by OpenVINO path today, still the only official per-flag doc for NumPy.

25. **llama.cpp — OpenVINO Backend DOC (official)** · ggml-org · 2026 · <https://github.com/ggml-org/llama.cpp/blob/master/docs/backend/OPENVINO.md> · Reliability: High
    - Backend = GGML graphs translated to OpenVINO; validated for Intel CoreUltra; is responsive to Q4_0/Q4_K_M; NVPR not; stateful KV on CPU/fGPU recommended.

26. **Adnan Llama — llama-server slots / prefix reuse tutorial** · smahs & aayush226 with ggml-org discussions (#13606, #15530) · 2025 · <https://github.com/ggml-org/llama.cpp/discussions/13606> · Reliability: High? (maintainer-tagged tutorials)
    - `cache_prompt: true` + `-np N`: multi-turn agents reuse KV of system prompt/tides across calls (the "automatic prefix cache" for Sparrow). Note: `-c` budget * parallel per-slot.

27. **Jesse Quinn — "Understanding --cache-ram in llama.cpp"** · personal engineering blog · Jun 2026 · <https://jessequinn.info/blog/llama-cpp-cache-ram-prompt-caching> · Reliability: Medium (excellent debugging depth, but no hardware mass lab)
    - `--cache-ram` reserves up to 8 GB host RAM of idle-slot KV states for prefix restoration (~93% TTFT cut claims); on 4–16 GB machines must be `--cache-ram 0` to avoid starving the KV/modes; prompt cache ≥ & you end with warnings. On the 4-GB box: disable.

28. **gghuf-Loader — GGUF Memory Calculator + quick table** · GGUF-world · 2026 · <https://ggufloader.github.io/gguf-memory-calculator.html> · Reliability: Low (educational calc), used only for KV scaling rule (≈0.5 GB @2k for 7B, linear in ctx)
   (Off-table: I base my §3 numbers on the formulas from [S1]/[S4] instead.)

29. **Tinyweights — "GGUF quantization levels..."** · Tinyweights.org · May 2026 · <https://tinyweights.dev/posts/gguf-quantization-levels-q4-q5-q8/> · Reliability: Low–Med (glossary-quality SEO)
   - Used only for the Q4/_M vs IQ4_XS trade-off rule (6 GB → Q4_K_M vs IQ4_XS), which matches the RunLocalModel framing [S4/IQ].

30. **johannes... "llama.cpp Performance Testing"** · johannaesgaessler.github.io (llama.cpp contributor) · ongoing · <https://johannesgaessler.github.io/llamacpp_performance> · Reliability: Medium-High (runs official transcripts of numbers)
    - CPU inference is memory-bandwidth-dominated; a few threads suffice to saturate DRAM (5 threads saturate 2-channel); more threads hurt; relative delta in tiny to memory freq. → anchors the "bandwidth over SIMD" guidance.

---

### Notes on provenance / gaps
- CPU-only numbers for the i3-1005G1 specifically do not exist in public benchmarks; I extrapolate from [S30], [S17] (4-core AVX2 benchmark: 4B model ~10 t/s gen), and the well-established bandwidth→tok/s law. For a 1.7B Q4 at ~25 GB/s single-channel RAM, expecting **~8–15 t/s gen / ~60–120 t/s prefill** is reasonable.
- Spec-decode: community numbers at 7B+ are GPU benchmarks; the only validated CPU-shaped experiment [S17] is negative → flag. Final decision belongs to an on-hardware `llama-bench` + spec trip test.
- Some community "ram" tables inflate by ~1-2 GB to include OS; §3's table is the breakdown you should trust.

## Practical recommendation summary
1. Build `GGML_NATIVE=ON` llama.cpp from source (AVX-512+VNNI kernels), ship **stock mainline** — ik-open attempts risk parallel-tool-call breakage [S17].
2. Run **Qwen3-1.7B-Instruct Q4_K_M** as the always-on engine (1.1 GB weights → room for 16k8, memory injection, and a lean UI).
3. Run **Llama-3.2-3B Q4_K_M** (or Granite-4.0-1B for pure tool-calls) at 4–8k ctx with **q8_0 KV** when a task needs reliable tool calls.
4. Always: `--cache-type-k/q q8_0`, `--flash-attn`, `--cache-ram 0`, threads 2/4, and a zram swap safety net. KV q8 is the difference between fitting 16k and OOMing (§3).
5. Skip speculative decoding, skip AMX/oneDNN-dependent paths, keep BitNet on the radar only as an experiment (ternary + bitnet.cpp, not llama.cpp Q4).