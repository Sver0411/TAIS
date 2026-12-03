# TAIS v2 — Witness-Sched

**English** | [简体中文](README.zh-CN.md)

[![Branch](https://img.shields.io/badge/branch-dev%2Ftais--v2-006d77?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![Paper](https://img.shields.io/badge/IEEE%20TMC-12--Page%20Manuscript%20(PDF)-1b365d?style=flat-square)](papers/tais-closed-loop-v2/manuscript.pdf)
[![C11 Kernel](https://img.shields.io/badge/ESP32--S3%20C11-350%20B%2Fmote%20%C2%B7%200%20Heap-0e7490?style=flat-square)](src/tais/witness/c11/)
[![Audit](https://img.shields.io/badge/Audited%20Replays-72%2C192%20Runs%20%C2%B7%200%20Violations-2a9d8f?style=flat-square)](results/v2/benchmark/manifest.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**TAIS v2 (`Witness-Sched`) catches drifting or faulty IoT sensors even when nodes report asynchronously over tight, lossy radio caps — fitting in `350 B/mote` fixed-point C11 on ESP32-S3 and audited across 72,192 real-world replays.**

> **Branch note:** This branch (`dev/tais-v2`) hosts **TAIS v2 (`Witness-Sched`)**, targeting *IEEE Transactions on Mobile Computing*. The earlier single-node baseline (`TAIS v1`) stays archived on [`main`](https://github.com/Sver0411/TAIS/tree/main).

[How It Works](#how-it-works) · [Results](#results) · [Quick Start](#quick-start) · [Manuscript PDF](papers/tais-closed-loop-v2/manuscript.pdf)

---

## Why This Matters

In real wireless sensor deployments (indoor buildings or mountain weather networks), strict radio duty cycles make fault detection surprisingly hard:

- **Nodes rarely report at the same time.** Multi-minute gaps between neighbor updates blind synchronous detectors (`TAIS v1` drops to `2.1%` recall under real radio caps).
- **Real environments aren't textbook Gaussian.** HVAC cycles and alpine weather swings trigger massive false-alarm storms in Kalman filters (`64%–70%` clean risk), while tightening a Kalman threshold destroys recall (`32%`).
- **Ordinary freshness schedulers waste almost every poll.** Spending radio grants just to keep healthy sensors fresh leaves suspect sensors unverified (`99%+` of grants wasted on healthy nodes).

---

## How It Works

`Witness-Sched` solves all three in pure fixed-point integer arithmetic (no floating point needed on MCUs, all parameters frozen on a 3-day prefix):

- **Time-shifted neighbor comparison (`SEP-7` + zero-byte fallback):** Estimates the room-wide or valley-wide temperature slope from separated peer groups so older neighbor readings can be brought forward cleanly across multi-minute gaps.
- **Local microclimate anchoring + domino peeling (`NEAR-9`):** Cancels static vent/sunlight offsets per node and peels away already-suspect neighbors so a cluster of faulty motes cannot poison each other's reference.
- **Two-hit anytime-valid confirmation:** Uses an exact integer supermartingale (`Ville` bound) requiring a second confirmation hit — automatically draining isolated transient spikes instead of latching false faults.
- **Surgical 6-byte confirmation polls:** Under the *exact same* 5-minute radio TX and airtime budget as every baseline, converts suspect alerts into targeted single-mote polls — resolving **65–79%** of suspects per returned grant.

![Closed-loop Dual-Scale Age-Transported E-Witnessing architecture](results/v2/figures/fig0_architecture.png)

---

## Results

Audited across **72,192 hardware-coupled replays** on two independent real-world datasets (**MIT Intel Berkeley 54-mote indoor office** + **EPFL SensorScope 20-station 2,400 m alpine valley**) over **24 empirical ESP32-S3/E220 LoRa loss logs** (**0** budget violations across `35.9M` frames):

| Evaluation | `Witness-Sched` (Ours) | Strongest / Key Comparison |
|---|---|---|
| **Active confirmation vs. passive decoder** *(24 TX / 5 min)* | **85.9%** Single · **67.5%** Cohort · **70.3%** Pooled | **+22.4 pp** Single & **+18.2 pp** Pooled over identical `Passive-Witness` at **0 extra bytes** |
| **Grant utility & abrupt step bias (`±3.5 °C`)** | **65–79%** suspects resolved/grant · **67.2%** step recall | **~100×** higher grant utility than `Whittle-AoI` (`0–1%`) · **6.1×** higher step recall than Passive |
| **Transient spike immunity (`±5.0 °C`)** | **38.5%** false latches | **2.6× fewer** spike false latches than `Kalman` (`100%`), `ACI` (`99.5%`), and `Dyn-PCA` (`97.4%`) |
| **Recall–risk wall vs. Huber Adaptive Kalman** | **72.6%** recall @ **12.4%** risk | **+40.4 pp** higher recall at matched risk (`Adaptive-Kalman-Robust`: `32.2%` @ `12.1%` risk) |
| **Outdoor Alpine WSN (EPFL SensorScope)** | **49.5%** Single · **45.8%** Corrupt @ **8.4%** risk *(Alpine-δ)* | **6.2–9.5× lower** clean risk than `ACI` (`51.5%`), `Kalman` (`70.4%`), and `PCA` (`79.5%`) |
| **ESP32-S3 Xtensa C11 kernel** | **350 B/mote** RAM · **8.3 KB** flash · **0 B** heap | **0.305 µs/call** (ARM64) · **59,732** bit-exact Python↔C11 checks (`UBSan` clean) |

![Equal-cap budget frontier across Tight, Medium, and Generous budgets](results/v2/figures/fig1_budget_frontier.png)

![Multi-fault step bias, spike immunity, Huber-Kalman wall, and EPFL SensorScope alpine generalization](results/v2/figures/fig5_extensions_and_alpine.png)

Full tables, component ablations, formal theorem gates (`T1–T2`, `P1–P2`), and silent stuck-at fault boundaries are detailed in [papers/tais-closed-loop-v2/manuscript.pdf](papers/tais-closed-loop-v2/manuscript.pdf).

---

## Quick Start

Requires **Python 3.11+** and a **C11 compiler** (`clang` or `gcc`):

```sh
git clone -b dev/tais-v2 https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

# 1. Run all 57 unit, C11 UBSan parity, and theorem/property gate tests
PYTHONPATH=src:scripts python -m pytest tests/test_witness_core.py tests/test_witness_benchmark.py -q

# 2. Verify all SHA-256 manifests and regenerate paper tables
python scripts/build_v2_paper_tables.py
```

| Path | Contents |
|---|---|
| `src/tais/witness/` | Reference Q16 dual-scale engine (`core.py`), equal-cap E220 replay (`replay.py`), baselines, and zero-allocation ESP32-S3 C11 core (`c11/witness.{h,c}`) |
| `scripts/run_v2_*.py` | Main 40,320-run Intel Berkeley benchmark, 20,352-run multi-fault/ablation extensions, and 11,520-run EPFL SensorScope alpine benchmarks |
| `papers/tais-closed-loop-v2/` | Camera-ready 12-page IEEE TMC LaTeX source & [manuscript.pdf](papers/tais-closed-loop-v2/manuscript.pdf) |
| `results/v2/` | Audited CSVs, SHA-256 manifests, theorem gates, and figures |

---

## License & Research Stack

Released under the [MIT License](LICENSE) (MIT CSAIL Intel Berkeley and EPFL SensorScope datasets follow their original terms).

Part of a 4-layer AIoT & CPS research stack: **L1** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** **TAIS (v2)** · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
