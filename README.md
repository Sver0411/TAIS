# TAIS v2 — Dual-Scale Age-Transported E-Witnessing (`Witness-Sched`)

**English** | [简体中文](README.zh-CN.md)

[![Branch](https://img.shields.io/badge/branch-dev%2Ftais--v2-006d77?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![Paper](https://img.shields.io/badge/IEEE%20TMC-12--Page%20Manuscript%20(PDF)-1b365d?style=flat-square)](papers/tais-closed-loop-v2/manuscript.pdf)
[![C11 Kernel](https://img.shields.io/badge/ESP32--S3%20C11-350%20B%2Fmote%20%C2%B7%200%20Heap-0e7490?style=flat-square)](src/tais/witness/c11/)
[![Audit](https://img.shields.io/badge/Audited%20Replays-72%2C192%20Runs%20%C2%B7%200%20Violations-2a9d8f?style=flat-square)](results/v2/benchmark/manifest.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-slate?style=flat-square)](LICENSE)

**Byzantine-resilient sequential fault isolation and goal-oriented confirmation scheduling under lossy IoT radio budgets — verified in a 350 B/mote zero-allocation ESP32-S3 C11 kernel.**

> **Branch note:** This branch (`dev/tais-v2`) hosts **TAIS v2 (`Witness-Sched`)**, targeting *IEEE Transactions on Mobile Computing*. The earlier single-node link-control baseline (`TAIS v1 / JALC+KNN`) remains archived untouched on [`main`](https://github.com/Sver0411/TAIS/tree/main).

[Headline Numbers](#headline-results-at-a-glance) · [Architecture](#system-architecture) · [Main Benchmark](#1-main-held-out-benchmark-mit-intel-berkeley-54-motes) · [Multi-Fault & Adaptive Kalman](#2-multi-fault-taxonomy-spike-immunity--adaptive-kalman-wall) · [Outdoor Alpine WSN](#3-second-independent-dataset-epfl-sensorscope-alpine-wsn) · [Formal Gates & ESP32-S3 C11](#4-formal-guarantees--esp32-s3-c11-kernel) · [Quick Start](#quick-start--reproducibility) · [Manuscript PDF](papers/tais-closed-loop-v2/manuscript.pdf)

---

## Headline Results at a Glance

Across **72,192 audited hardware-coupled replays** spanning two independent real-world WSN datasets (**MIT Intel Berkeley 54-mote indoor office** + **EPFL SensorScope Grand-St-Bernard 2,400 m alpine valley**) and **24 empirical ESP32-S3/E220 Sub-GHz LoRa loss traces** (**35,882,084** main frames independently ledger-audited with **0 equal-cap violations**):

| Dimension | `Witness-Sched` (Ours) | Best / Key Comparator | Advantage |
| :--- | :---: | :---: | :--- |
| **Active confirmation vs. identical passive decoder** *(Medium, 24 TX / 5 min)* | **85.94%** Single · **67.46%** Cohort · **70.28%** Pooled | `Passive-Witness`: 63.54% · 49.34% · 52.10% | **+22.40 pp** Single (`p=0.0030`) · **+18.23 pp** Cohort (`p=1.95e-8`) · **+18.18 pp** Pooled at **0 extra bytes** |
| **Grant efficiency** *(suspects resolved per returned grant)* | **65–79%** *(36.8–43.1% per sent grant)* | `Whittle-AoI` / `Correlated-AoI`: **0–1%** | **~100×** higher diagnostic grant utility; sends **4–9× fewer** grants |
| **Abrupt step bias ($\pm 3.5^\circ$C)** *(timely 15-min recall)* | **67.19%** *(7.46 min delay)* | `Passive-Witness`: 10.94% · `Whittle-AoI`: 6.25% | **6.1×** higher than Passive · **10.8×** higher than Whittle-AoI |
| **Transient $\pm 5.0^\circ$C spike immunity** *(false latches ↓)* | **38.54%** | `Kalman`: 100% · `ACI`: 99.48% · `Dyn-PCA`: 97.40% | **2.6× fewer** spike false latches (confirmation polls drain glitch capital) |
| **Recall–risk wall vs. Huber-gated Adaptive Kalman** *(5-scen. Medium)* | **72.60%** recall @ **12.39%** risk | `Adaptive-Kalman-Robust`: **32.21%** @ 12.11% risk | **+40.39 pp** recall at matched risk (`Spatial-Kalman`: 64.35% risk, **5.2× worse**) |
| **Generous budget & Outage stress** *(48 TX / 5 min; Mar. 10–11)* | **95.87%** recall in **3.81 min** · **96%** of dense ceiling | `Oracle-Dense-Ref` (uncapped lossless): 100% | Approaches the uncapped lossless oracle under lossy shared caps |
| **Outdoor Alpine WSN** *(EPFL SensorScope, 20 stations, 12 TX / 5 min)* | **49.48%** Single · **45.83%** Corrupt @ **8.36%** risk *(Alpine-$\delta$)* | `ACI`: 51.48% · `Kalman`: 70.42% · `PCA`: 79.48% risk | **6.2–9.5× lower** clean risk; zero-byte fallback covers **81.72%** of reports |
| **Embedded ESP32-S3 C11 Kernel** *(Xtensa LX7 GCC 14.2)* | **350 B/mote** state · **8,264 B `.text`** · **0 heap** | **59,732** bit-exact Python↔C11 checks (UBSan clean) | **0.305 µs/call** (ARM64) · **1,328 B** static stack (`1,239` Xtensa insns) |

---

## System Architecture

![Closed-loop Dual-Scale Age-Transported E-Witnessing architecture](results/v2/figures/fig0_architecture.png)

Why do classical detectors break under real WSN radio caps? Because **multi-minute asynchronous lags** blind synchronous spatial filters (`TAIS-v1-JALC+KNN` collapses to `2.08%`), **real HVAC/alpine non-stationarity** floods Gaussian filters with false alarms (`Spatial-Kalman-Active` hits `64.35%` indoor / `70.42%` alpine risk), **3–5 mote cohorts** poison age-blind local methods (`ACI` / `Dynamic-PCA`), and **freshness-only AoI schedulers** waste `99%+` of grants refreshing healthy motes.

`Witness-Sched` solves all four jointly in pure fixed-point Q16 integer arithmetic ($Q_{16} = 65{,}536$), with every parameter frozen strictly on an air-gapped 3-day prefix:

1. **Macro Footprint-Disjoint Slope Transport (`SEP-7` + Zero-Byte Outside-Footprint Fallback):** Estimates common-mode physical slopes from pairwise-footprint-disjoint peers (`Theorem 1`) to transport asynchronous peer readings across multi-minute lags, automatically falling back at zero extra bytes to an 11-mote outside-footprint sparse majority panel under tight duty cycles (`99.22%` coverage vs. `28.11%` without fallback) or sparse 2.2 km alpine valleys (`81.72%` coverage).
2. **Local Warmup-Anchored Microclimate Panel (`NEAR-9` + Domino Peeling):** Cancels localized HVAC vents and facade gradients via session warmup-anchored differencing (preventing the `+48%` false-fault surge of static offsets) while peeling latched/tier-2 suspect neighbors so corrupted references cannot poison local medians.
3. **Exact Q16 Anytime-Valid Funded E-Detector:** Fuses dual-scale evidence tiers into an integer supermartingale satisfying Ville's inequality in exact rational arithmetic (`Theorem 2`, $H = M = 24$, $4.17\%$ stationary bound) with deterministic two-hit confirmation that rejects isolated glitches.
4. **Goal-Oriented Q16 Confirmation Scheduler:** Converts unresolved tier-1/tier-2 suspect states into surgical 6-byte single-mote confirmation grants within the **exact same 5-minute TX, byte, and AUX airtime caps** enforced on every baseline, resolving **65–79%** of active suspects per returned grant.

---

## 1. Main Held-Out Benchmark (MIT Intel Berkeley, 54 Motes)

Evaluated across **40,320 main replays** (`Mar. 2–9` unseen held-out days + `Mar. 10–11` outage stress; 6 scenarios × 10 policies × 3 equal-cap tiers + uncapped `Oracle-Dense-Ref` × 24 empirical E220 hardware loss logs; **0 budget violations across 35,882,084 frames**):

![Per-scenario held-out Medium comparison across all 10 policies](results/v2/figures/fig2_scenario_comparison.png)

| Policy *(Medium cap: 24 TX / 432 B / 730.8 ms per 5 min)* | Single ↑ | Cohort ↑ | Mixed ↑ | Corrupt ↑ | Clean FF ↓ | Ramp FF ↓ | Clean Risk ↓ | Pooled ↑ | Delay (min) ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Witness-Sched` (Ours)** | **85.94%** | **67.46%** | **54.17%** | **76.04%** | **3.64%** | **8.57%** | **12.39%** | **70.28%** | **7.95** |
| `Passive-Witness` *(identical decoder, no polling)* | 63.54% | 49.34% | 35.94% | 59.90% | 2.82% | 6.57% | 9.77% | 52.10% | 9.83 |
| `Whittle-AoI` *(freshness scheduling)* | 57.81% | 48.28% | 38.54% | 58.33% | 2.09% | 5.39% | 8.35% | 50.79% | 9.95 |
| `Correlated-AoI` *(correlated AoI scheduling)* | 67.19% | 51.19% | 40.10% | 59.11% | 2.14% | 6.23% | 8.38% | 53.81% | 9.57 |
| `Innovation-Trigger` | 59.90% | 48.15% | 38.54% | 56.25% | 2.26% | 5.44% | 9.02% | 50.46% | 10.31 |
| `Spatial-Kalman-Active` | 63.02% | 65.74% | 51.56% | 72.14% | 20.37% | 39.64% | 64.35% | 65.16% | 8.13 |
| `Dynamic-PCA` | 51.04% | 28.97% | 41.15% | 47.92% | 4.49% | 16.21% | 20.75% | 38.06% | 11.27 |
| `Adaptive-Conformal-AgeBlind` | 64.06% | 41.27% | 55.21% | 68.23% | 4.50% | 11.96% | 22.76% | 52.69% | 9.55 |
| `TAIS-v1-JALC+KNN` *(prior synchronous baseline)* | 2.08% | 3.04% | 4.17% | 3.12% | 0.36% | 1.32% | 1.15% | 3.08% | 14.70 |
| *`Oracle-Dense-Ref` (uncapped lossless ceiling)* | *100.00%* | *100.00%* | *100.00%* | *100.00%* | *9.48%* | *10.78%* | *10.88%* | *100.00%* | *1.37* |

### Equal-Cap Budget Frontier & Grant Efficiency

![Equal-cap budget frontier across Tight, Medium, and Generous budgets](results/v2/figures/fig1_budget_frontier.png)

![Confirmation grant efficiency and cohort latency at held-out Medium budget](results/v2/figures/fig3_witness_sharing_and_latency.png)

- **Across every budget tier** (`Tight 12 TX`, `Medium 24 TX`, `Generous 48 TX`), `Witness-Sched` dominates the recall–risk frontier: lifting pooled recall by **+13.19 pp** (Tight), **+18.18 pp** (Medium), and **+6.56 pp** (Generous, reaching **95.87% recall in 3.81 min** vs. 5.93 min Passive).
- **Under real network outage stress (`Mar. 10–11`)**: achieves **88.54%** single-drift recall (**96%** of the uncapped dense ceiling `92.71%`).

---

## 2. Multi-Fault Taxonomy, Spike Immunity & Adaptive Kalman Wall

Across **20,352 additional audited extension replays** (`0` budget violations), `Witness-Sched` proves that its advantage is not specific to ramp drifts or weak baselines:

![Multi-fault step bias & spike immunity, Huber-gated Adaptive Kalman wall, and EPFL SensorScope outdoor alpine generalization](results/v2/figures/fig5_extensions_and_alpine.png)

- **Abrupt Step Bias ($\pm 3.5^\circ$C):** **67.19%** timely 15-min recall (`7.46 min` delay) — **6.1×** higher than `Passive-Witness` (`10.94%`) and **10.8×** higher than `Whittle-AoI` (`6.25%`), while beating `Kalman` (`53.12%`), `ACI` (`51.56%`), and `PCA` (`36.98%`).
- **Transient $\pm 5.0^\circ$C Spike Immunity:** Across three isolated single-sample glitches spaced 20 min apart, `Kalman` (`100.00%`), `ACI` (`99.48%`), and `Dyn-PCA` (`97.40%`) falsely latch nearly every spiked healthy mote; `Witness-Sched` cuts false latches by **2.6×** down to **38.54%** because its confirmation poll fetches a healthy reading 48 s after each spike and drains glitch capital ($g_0 = 0.25$).
- **Adaptive Huber-Gated Kalman Check (`2.5σ` Huber gate + `0.98/10-min` forgetting + prefix threshold):** Successfully matches `Witness-Sched`'s clean risk (`12.11%` vs. `12.39%`), **but collapses to `32.21%` pooled recall vs. `72.60%` (`-40.39 pp`)** — confirming a fundamental linear-Gaussian recall–risk wall under real HVAC non-stationarity.
- **Component Ablations (`Table III` in paper):**
  - Removing **Warmup Anchoring (`NEAR-9`)** inflates clean false faults by **+48%** (`3.64% → 5.40%`) and clean risk by **+49%** (`12.39% → 18.51%`).
  - Removing **Outside-Footprint Fallback** collapses Tight-budget slope coverage by **−71.12 pp** (`99.22% → 28.11%`).
  - Removing **Domino Peeling** drops Corrupt-reference recall by **−3.38 pp** (`76.04% → 72.66%`), Single by **−2.61 pp**, and worsens clean risk to `13.16%`.
  - Removing **Tier-2 Preemption** drops Single by **−6.77 pp** and Mixed by **−9.90 pp** (`+1.06 min` latency).

---

## 3. Second Independent Dataset: EPFL SensorScope Alpine WSN

Zero-shot transfer + prefix-calibrated alpine materiality tested on the public **EPFL SensorScope Grand-St-Bernard** outdoor alpine deployment (2,280–2,466 m elevation, 2.2 km elongated two-cluster valley, 186 m altitude spread; automatic prefix-only commissioning on `Sep. 26–28, 2007` excludes 3 hardware-broken stations `#6/#18/#19`, evaluating the 20 healthy stations unseen across `Sep. 29–Oct. 6, 2007`; **9,216 zero-shot + 2,304 Alpine-$\delta$ runs, 12 TX / 5 min, 0 violations**):

| Alpine SensorScope Policy *(20 stations, 12 TX / 5 min)* | Single ↑ | Cohort ↑ | Mixed ↑ | Corrupt ↑ | Clean FF ↓ | Ramp FF ↓ | Ramp E ↑ | Clean Risk ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Witness-Sched (Alpine-δ)`** *(prefix $\delta{=}3.5^\circ$C, qualified 2-hit)* | **49.48%** | **38.02%** | **35.94%** | **45.83%** | **2.70%** | **6.30%** | **48.46%** | **8.36%** |
| `Passive-Witness (Alpine-δ)` *(prefix $\delta{=}3.5^\circ$C, no polling)* | 39.06% | 37.67% | 23.96% | 40.36% | 2.09% | 4.71% | 49.74% | 6.90% |
| **`Witness-Sched (Indoor-δ)`** *(zero-shot $\delta{=}2.5^\circ$C, self-flagged 3-hit)* | **37.50%** | **24.31%** | **20.83%** | **29.69%** | **2.50%** | **5.52%** | **47.47%** | **8.78%** |
| `Adaptive-Conformal-AgeBlind` | 78.12% | 68.75% | 58.85% | 76.82% | 11.07% | 36.46% | 34.66% | **51.48%** |
| `Spatial-Kalman-Active` | 67.19% | 57.99% | 52.08% | 56.25% | 24.06% | 60.36% | 34.71% | **70.42%** |
| `Dynamic-PCA` | 48.44% | 47.92% | 38.02% | 50.52% | 27.04% | 58.75% | 38.41% | **79.48%** |
| *`Oracle-Dense-Ref` (uncapped lossless)* | *95.83%* | *98.61%* | *95.83%* | *97.92%* | *16.51%* | *20.00%* | *94.79%* | *22.50%* |

- **Self-protective safety under domain shift:** Under untouched indoor $2.5^\circ$C bounds, the Ville qualification gate automatically shifts to 3-hit diagnostic gains, holding clean risk at **8.78%** while `ACI`/`Kalman`/`PCA` collapse into **51–79%** false-alarm storms.
- **Prefix-calibrated `Alpine-δ` ($\delta{=}3.5^\circ$C, zero held-out data):** Immediately qualifies exact 2-hit Ville gains ($u_2 = 1.96\%$, $g_2 = 2{,}129{,}335$), boosting recall by **+11.98 to +16.15 pp** across every fault scenario while **further lowering clean risk to `8.36%`** (`6.2–9.5×` below ACI/Kalman/PCA) and beating `Passive-Witness (Alpine-δ)` by **+10.42 pp Single / +11.98 pp Mixed / +5.47 pp Corrupt-ref**.

---

## 4. Formal Guarantees & ESP32-S3 C11 Kernel

![Verification audit across Theorem Gates T1–T2, Property Gates P1–P2, and pure C11 embedded kernel resources](results/v2/figures/fig4_theorem_gates.png)

| Gate / Embedded Resource | Measured / Verified Value | Artifact |
| :--- | :--- | :--- |
| **Theorem 1 (Gate T1)** — Byzantine footprint separation & odd-median containment | **8,368** checks · **PASS** | [gate_t1.csv](results/v2/gates/gate_t1.csv) |
| **Theorem 2 (Gate T2)** — Exact rational Q16 Ville bound ($H{=}M{=}24$, $4.17\%$) & 2-hit latch | **14,503** checks · **PASS** | [gate_t2.csv](results/v2/gates/gate_t2.csv) |
| **Property 1 (Gate P1)** — Strict causal non-anticipation & equal-cap ledger invariance | **53,014** checks (`972` fixture windows, `0` violations) · **PASS** | [gate_t3.csv](results/v2/gates/gate_t3.csv) |
| **Property 2 (Gate P2)** — Pure `-std=c11 -Werror` + UBSan bit-exact Python↔C11 parity | **59,732** checks (`27,518` decoder transitions) · **PASS** | [gate_t4.csv](results/v2/gates/gate_t4.csv) |
| **Persistent RAM per mote** *(32-bit Xtensa LX7 & 64-bit ARM64)* | **350 B/mote** (`208 B` sender + `108 B` gateway + `34 B` roster) + `52 B` shared | [witness.h](src/tais/witness/c11/witness.h) |
| **ESP32-S3 Xtensa LX7 Flash & Stack** *(`xtensa-esp32s3-elf-gcc 14.2.0 -O2`)* | **8,264 B `.text`** (`8,560 B` total, `.data=.bss=0 B`), **1,328 B** stack (`1,239` insns) | [esp32s3_profile.json](results/v2/extensions/esp32s3_profile.json) |
| **Heap allocation & ARM64 runtime** | **0** named heap allocator symbols · **0.305 µs/call** (`p99 = 2.00 µs`) | [witness.c](src/tais/witness/c11/witness.c) |

---

## Quick Start & Reproducibility

Requires **Python 3.11+** and a C11 compiler (`clang` or `gcc`; optional `xtensa-esp32s3-elf-gcc` for ESP32-S3 cross-compilation and `tectonic` for LaTeX PDF builds).

### 1. Run all 57 unit, C11 parity, and theorem/property gate tests

```sh
git clone -b dev/tais-v2 https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

PYTHONPATH=src:scripts python -m pytest tests/test_witness_core.py tests/test_witness_benchmark.py -q
# Expected: 57 passed
```

### 2. Verify all SHA-256 manifests and regenerate paper tables & PDF

```sh
python scripts/build_v2_paper_tables.py
# Verifies all benchmark, extension, SensorScope, and Alpine-delta SHA-256 digests
# and regenerates papers/tais-closed-loop-v2/generated_metrics.tex

cd papers/tais-closed-loop-v2 && tectonic -X compile manuscript.tex
```

### 3. Re-run full benchmarks (optional, multi-core)

```sh
# Main Intel Berkeley 40,320-run benchmark + gates + figures
PYTHONPATH=src:scripts python scripts/run_v2_benchmark.py --workers 8

# Extensions: ablations, multi-fault, Huber-Kalman check, bet-spacing, ESP32-S3 profile (20,352 runs)
PYTHONPATH=src:scripts python scripts/run_v2_extensions.py --workers 8

# Second dataset: EPFL SensorScope zero-shot (9,216 runs) + Alpine-delta (2,304 runs)
PYTHONPATH=src:scripts python scripts/run_v2_sensorscope.py --workers 8
PYTHONPATH=src:scripts python scripts/run_v2_sensorscope_alpine_delta.py --workers 8
```

---

## Repository Structure (`dev/tais-v2`)

```text
TAIS/
├── src/tais/witness/
│   ├── core.py                      # Reference integer Q16 dual-scale e-witnessing engine
│   ├── replay.py                    # Causal equal-cap half-duplex E220 trace replay & ledger auditor
│   ├── baselines.py                 # All comparator policies (AoI, Kalman, Huber-Kalman, ACI, Dynamic-PCA)
│   └── c11/{witness.h,witness.c}    # Zero-allocation pure C11 embedded kernel (ESP32-S3 verified)
├── scripts/
│   ├── run_v2_benchmark.py          # Main 40,320-run Intel Berkeley benchmark + T1–T2 / P1–P2 gates
│   ├── run_v2_extensions.py         # 20,352-run ablations, multi-fault, Adaptive Kalman, bet-spacing, ESP32-S3
│   ├── run_v2_sensorscope.py        # 9,216-run EPFL SensorScope zero-shot outdoor alpine benchmark
│   ├── run_v2_sensorscope_alpine_delta.py  # 2,304-run prefix-calibrated Alpine-delta (3.5°C) benchmark
│   └── build_v2_paper_tables.py     # SHA-256 verified LaTeX macro & table generator
├── results/v2/                      # Audited CSVs, SHA-256 manifests, theorem gates, and vector figures
├── papers/tais-closed-loop-v2/      # Camera-ready 12-page IEEE TMC LaTeX source & compiled manuscript.pdf
└── tests/                           # 57 unit, C11 UBSan parity, causality, and manifest verification tests
```

## Honest Scope & Boundaries

- **Stationary bound vs. empirical non-stationarity:** Theorem 2 guarantees $\le 4.17\%$ first-latch risk under conditionally stationary null tails; real indoor HVAC transients produce `9.77%` passive risk (`10.88%` dense oracle) and `12.39%` active risk (`+2.62 pp` marginal cost for `+18.18 pp` recall).
- **Silent stuck-at faults:** A frozen sensor with $\Delta y = 0$ never trips a node-local change uplink within 15 min (`0.00%` timely recall across all six policies; `27.60%` full-session detection for `Witness-Sched`) and should be paired with a lightweight gateway silence watchdog.
- **Hardware validation:** Kernel memory, stack, static instruction counts, and E220 loss traces are measured on real ESP32-S3/E220 toolchains and hardware logs; live multi-node over-the-air wall-clock duty cycling is direct future work.

## License

Released under the [MIT License](LICENSE). Third-party public datasets follow their respective MIT CSAIL Intel Berkeley and EPFL SensorScope terms.
