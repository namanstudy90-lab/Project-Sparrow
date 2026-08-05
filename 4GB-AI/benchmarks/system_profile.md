# System Profile — Project Sparrow

**Generated:** 2026-08-05 · **Host:** Pikoo · **Method:** read-only inspection, no changes made

---

## 1. Operating System

| Attribute | Value |
|---|---|
| Distribution | Linux Mint 22.3 (Zena) |
| Base | Ubuntu 24.04 (noble) |
| Desktop Environment | Cinnamon (X11) |
| Display Server | X11 (`XDG_SESSION_TYPE=x11`) |
| Kernel | 6.17.0-35-generic (Ubuntu SMP, PREEMPT_DYNAMIC) |
| Architecture | x86_64 |

## 2. CPU

| Attribute | Value |
|---|---|
| Model | Intel Core i3-1005G1 |
| Microarchitecture | Ice Lake-U (10th gen), Comet/Ice Lake client |
| Vendor | GenuineIntel |
| Cores / Threads | 2 cores / 4 threads |
| Base frequency | 1.20 GHz |
| Max (turbo) frequency | 3.40 GHz |
| Cache | L1d 96 KiB, L1i 64 KiB, L2 1 MiB, L3 4 MiB |
| Current governor | `powersave` (all cores; HWP enabled) |
| Observed frequency during load | 3.0 – 3.4 GHz (boost active) |
| Virtualization | VT-x present |

**CPU flags relevant to AI (all present):**

| Feature | Status |
|---|---|
| AVX | ✅ |
| AVX2 | ✅ |
| AVX512 | ✅ (F, DQ, CD, BW, VL, IFMA, VBMI, VBMI2, VNNI, BITALG, VPOPCNTDQ) |
| F16C | ✅ |
| FMA | ✅ |
| AES-NI | ✅ |
| SHA-NI / VAES / VPCLMULQDQ | ✅ |

> Note: Ice Lake runs 512-bit FP at reduced frequency. With only 4 threads, AVX512 may still beat AVX2 for small batches, but **AVX2/AVX512-VNNI should be benchmarked head-to-head**.

## 3. Memory

| Metric | Value |
|---|---|
| Total RAM | 3.6 GiB (3,787,016 kB) |
| Used | 2.6 GiB (at profiling time, 15 min after boot) |
| Free | 481 MiB |
| Available | 1.1 GiB |
| Buffers | 27 MiB |
| Cached | 1.33 GiB |
| Shared | 526 MiB (incl. 224 MiB ShmemHugePages) |
| Swap total | 3.8 GiB (sda7 partition) |
| Swap used | 821 MiB |
| ZRAM | None present |
| Zswap | Disabled (`/sys/module/zswap/parameters/enabled = N`) |
| Swappiness | 60 |
| vfs_cache_pressure | 100 |
| Memory pressure (`/proc/pressure/memory`) | some avg300=0.14, full avg300=0.12 — low |

**System load at baseline:** 2.32 (1 min) / 1.14 (5 min) / 0.89 (15 min) — elevated by active desktop apps.

## 4. Storage

| Device | Type | Capacity | FS / Role |
|---|---|---|---|
| nvme0n1 — **Secureye SSD** | NVMe SSD (system) | 238.5 GB | ext4 on `/` (234G, 62G used, 160G free, 28%) |
| nvme0n1p1 | NVMe | 476 MB | vfat `/boot/efi` |
| sda — TOSHIBA MQ04ABF100 | HDD (5400 rpm) | 931.5 GB | Data: ntfs ×2 (637.8G + 194.4G), vfat ×2, ext4 sda6 (93.3G), swap sda7 (3.8G) |

- I/O scheduler: `mq-deadline` on both disks (NVMe: `[none] mq-deadline`).
- Root filesystem: ext4. HDD mounts carry Windows data — not part of the AI workload.

## 5. GPU

| Attribute | Value |
|---|---|
| Model | Intel Iris Plus Graphics G1 (Ice Lake GT1, device 0x8a56) |
| Type | Integrated, unified memory (shares system RAM) |
| Driver | Mesa 25.2.8 (`iris`), no discrete GPU, no NVIDIA/AMD modules |
| VRAM | None dedicated — 3,698 MB visible shared memory |
| OpenGL | 4.6 core / GLES 3.2 (accelerated: yes) |
| Vulkan | 1.3.275 — ICD present (`intel_icd.json`) |

## 6. System Services & Top Processes

**Top memory consumers (RSS):**

| Process | RSS |
|---|---|
| firefox (all processes, ~7 total) | ~1.3 GB combined |
| opencode-aidesktop (Electron, 3 procs) | ~1.0 GB combined |
| node — hermes/openclaw gateway (port 18789) | 323 MB |
| cinnamon | 149 MB |

**Top CPU consumers:** opencode-aidesktop zygote 26%, firefox content procs ~11% each, node gateway 4.2%, cinnamon 5%.

**Running services:** lightdm, cinnamon session, ollama (36.7 MB), thermald, power-profiles-daemon, cups + cups-browsed, bluetooth, ModemManager, avahi-daemon, accounts-daemon, colord, fwupd, kerneloops, irqbalance, touchegg, upower, udisks2, switcheroo-control, wpa_supplicant, NetworkManager, rsyslog, cron, etc.

## 7. Hardware

| Attribute | Value |
|---|---|
| Laptop model | HP Laptop 15-da3xxx (board 86C1) |
| BIOS/UEFI | Insyde F.48 (2026-04-26) |
| Battery | **No battery detected** — only mains power (`ACAD`, online=1). Health N/A |
| CPU temperature | x86_pkg_temp **67–69 °C** (during profiling), acpitz 27 °C |
| Fan | No RPM readable via hwmon (`hp_wmi` platform profile present) |

## 8. AI-Relevant Assessment

CPU supports **AVX2 + full AVX512 (incl. VNNI), FMA, F16C, AES, SHA-NI, VAES** — this enables the fastest llama.cpp/GGML kernels (avx512/vnni builds). Ollama is already installed with `qwen2.5:3b-instruct` (1.9 GB).

**Realistic GGUF model estimates (at current ~1.1 GiB available):**

| Model class | Est. RAM (Q4_K_M) | Verdict |
|---|---|---|
| 0.5–1B (e.g. Qwen2.5-1.5B, Gemma-2-2B) | 1.0–1.6 GB | ✅ Comfortable |
| 3B (e.g. Qwen2.5-3B) | ~2.0–2.3 GB | ✅ Fits with ~1.5 GB free after closing Electron apps |
| 4B (e.g. Qwen3-4B, Llama-3.2-3B) | ~2.6–3.0 GB | ⚠️ Borderline — requires near-empty desktop |
| 7–8B (e.g. Llama-3.1-8B, Qwen-7B) | ~4.4–4.9 GB | ❌ Not practical — exceeds RAM, forces swap/offload |

## 9. Benchmark Baseline

| Metric | Value |
|---|---|
| Idle RAM usage (15 min after boot, desktop loaded) | 2.6 GiB used / 1.1 GiB available |
| Idle CPU usage | ~65% measured (inflated by profiler + active Electron/Firefox; background idles lower) |
| System load | 2.32 / 1.14 / 0.89 |
| Disk usage | 28% (62 GB of 234 GB on root) |
| Temperatures | CPU 67–69 °C, chassis 27 °C |
| Memory pressure | Low (some avg300=0.14) |

## 10. Final Analysis

### Biggest hardware bottlenecks
1. **RAM — 4 GB total, ~1.1 GB free in normal use.** The single hard ceiling for model size; anything above a 3B Q4 must evict the desktop.
2. **2 cores / 4 threads** — prompt processing is parallel-heavy; generation (single-stream decode) will be fine, prefill will crawl.
3. **iGPU shares RAM** — GPU offload is pointless; everything runs on CPU.
4. **CPU thermals** — 67–69 °C at 15 min uptime suggests the cooling solution runs hot; sustained AVX512 load may throttle.

### Biggest software bottlenecks
1. **Desktop footprint:** Firefox + opencode-desktop (Electron) + node gateway ≈ 2.6 GB RSS — eats 72% of RAM before any model loads.
2. **Swappiness 60** — the kernel swaps eagerly; SwapCached (166 MB) shows churn.
3. **No zram/zswap** — compression could buy back 300–600 MB effectively for free.
4. **Unnecessary always-on services** — cups-browsed, ModemManager, avahi, bluetooth, touchegg idle-cost RAM (modest but nonzero).
5. Ollama is installed but untuned (default keep-alive, no max-loaded-models limits).

### Strengths
- **AVX512 + VNNI + VAES on CPU** — rare for this class; the fastest GGML kernels are available.
- **System on NVMe SSD** — fast model loading, mmap-friendly.
- **Vulkan 1.3 + OpenGL 4.6** — full modern driver stack.
- Modern kernel (6.17), clean Linux Mint install, 160 GB free disk.

### Weaknesses
- 4 GB RAM (non-upgradeable path uncertain), 2-core CPU, no battery, hot thermals, 1 TB secondary is a slow 5400 rpm HDD.

### Estimated maximum practical model size
**~2.0–2.5 GB quantized weights (≈3B Q4_K_M / 3B Q8_0)** comfortably; **~3 GB (4B Q4_K_M)** with a stripped-down desktop session. 7B+ is out of reach for interactive speed.

### Recommended first optimizations (not applied)
1. Close/suspend Electron-heavy apps (opencode-desktop, extra Firefox windows) before inference — frees 1.5–2 GB.
2. Lower `vm.swappiness` to ~10 and raise `vfs_cache_pressure` slightly.
3. Enable **zram** (e.g. 1.5 GB) or zswap for compressible swap gains.
4. Disable cups-browsed, ModemManager, avahi, bluetooth at boot if unused.
5. Build/switch llama.cpp or Ollama to an **AVX512-VNNI-enabled build**; benchmark vs AVX2 (Ice Lake downclocking may favor AVX2).
6. Pin one model per session (`OLLAMA_MAX_LOADED_MODELS=1`), prefetch weights right after boot so page cache is warm.

### Anything unusual or noteworthy
- **AVX512 on a 4 GB i3 laptop** is a genuine quirk — most machines in this class lack it.
- **No battery** — the machine is effectively a desktop plugged into mains; power-saving governor is moot, `performance` governor may be worth testing.
- `Committed_AS` (9.7 GB) far exceeds CommitLimit (5.8 GB) — the kernel is overcommitting aggressively; OOM risk exists under model load.
- 526 MB of shared memory (ShmemHugePages 224 MB) suggests Chrome/Electron/Firefox are using THP-backed shared regions.
- Boot is already **15 min old with 821 MB swapped** — evidence the default config thrashes under 4 GB.
