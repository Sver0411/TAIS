# TAIS — Trust-Aware Importance Scheduler

**English** | [简体中文](README.zh-CN.md)

[![Paper PDF](https://img.shields.io/badge/Paper-IEEE%20Manuscript%20(PDF)-b31b1b?style=flat-square)](papers/tais-closed-loop/manuscript.pdf)
[![TAIS v2 Branch](https://img.shields.io/badge/TAIS%20v2-dev%2Ftais--v2%20(IEEE%20TMC)-0e7490?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![ESP32-S3 C11](https://img.shields.io/badge/ESP32--S3%20C11-3.25%20KB%20RAM%20%C2%B7%200%20B%20Heap-16a34a?style=flat-square)](#results)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**TAIS adapts how often low-power IoT nodes sample and transmit while catching drifting or faulty sensors in real time — running in `3.25 KB` RAM on ESP32-S3 and validated on 24 real LoRa traces and the 54-mote Intel Berkeley deployment.**

> **Looking for TAIS v2 (`Witness-Sched`)?** Our follow-up Byzantine-resilient multi-mote confirmation scheduler (targeting *IEEE TMC*, 72,192 audited replays across Intel Berkeley & EPFL alpine WSNs) lives on branch [`dev/tais-v2`](https://github.com/Sver0411/TAIS/tree/dev/tais-v2).

[How It Works](#how-it-works) · [Results](#results) · [Quick Start](#quick-start) · [Paper PDF](papers/tais-closed-loop/manuscript.pdf)

---

## Why This Matters

When a field sensor reading suddenly jumps, an edge node has to decide on the spot: **is this a real environmental event, a faulty/drifting sensor, or normal noise?** Ordinary IoT nodes fail in three ways:

- **Fixed-rate polling wastes battery and airtime** when nothing is happening, yet still misses brief bursts under heavy packet loss.
- **Faulty sensors fool simple change detectors.** A stuck, spiky, or slowly drifting sensor triggers nonstop false alarms unless health checking runs in the loop.
- **Single-node detectors cannot tell slow drift apart from real room-wide changes** without checking nearby peers.

---

## How It Works

TAIS connects four strictly causal building blocks in a single lightweight loop (with a zero-allocation C11 core for ESP32-S3):

- **Sensor health gating (`SensorTrust` C11):** Flags stuck, out-of-range, spiky, missing, or drifting readings before they trigger alarms.
- **Change-aware adaptive sampling (`AdaptiveSense` + `TAIS-JALC`):** Switches smoothly across a compact 5-state machine (`QUIET_ECO`, `PROBE`, `TRACK`, `SAFE_FALLBACK`, `DIAG_VERIFY`) — sampling slowly in quiet periods, speeding up when real changes start, and reserving freshness heartbeats under wireless loss.
- **Spatial neighbor disambiguation (`SpatialKNN`):** Compares each mote against its 4 nearest physical neighbors so single-sensor drift is separated from genuine shared environmental changes.
- **Compact binary wire codec (`Binary v1`):** Sends only informative changes and health transitions instead of raw streams.

![TAIS Graphical Abstract](papers/tais-closed-loop/graphical_abstract.png)

---

## Results

| Evaluation | TAIS (`JALC-Full` / `SpatialKNN`) | Comparison & Impact |
|---|---|---|
| **Lossy & bursty wireless links (30% / GE)** | Receiver F1 **+10.6 to +11.6 pp** · P95 AoI flat at **42–51 s** | Open-loop baselines drift to **140–190 s** AoI |
| **24 real ESP32-S3 + E220 LoRa traces** | F1 **+7.7 to +9.5 pp** · P95 AoI **46.4 s** (vs. **225.9 s**) | Uses **less physical RF airtime** than fixed 20 s polling (`41.6 s` vs. `43.8 s`) |
| **54-mote Intel Berkeley × E220 loss** | Cuts real wall-clock P95 AoI by **-912 s** (`2,225 s → 1,313 s`) | Lifts event recall by **+15.6 pp** (`79.4%` vs. `63.8%`) |
| **Spatial drift separation (54 motes)** | Cuts drift false alarms by **-75.0%** (`1.58 → 0.40/run`) | Identifies **88.3%** of drifts while preserving **85.8%** common-event recall (**+45.4 pp** vs. equal-cost `NullSpatial`) |
| **Zero-allocation ESP32-S3 C11 core** | **3.25 KB** combined RAM (`1,072 B` controller) · **7.6 KB** flash · **0 B** heap | **1.44 µs/step** host latency · **27/27** bit-exact Python↔C11 trajectory parity |

![Detection F1, P95 AoI, and physical E220 RF airtime across 24 real ESP32-S3 + E220 LoRa logs](results/phase5_hw_trace/fig05_e220_hardware_trace_validation.png)

![Spatial k-NN drift identification and false-alarm suppression on the 54-mote Intel Berkeley dataset](results/phase6_intel_berkeley/figures/fig02_spatial_identifiability_drift_vs_events.png)

Full boundary studies (including ultra-short $\le 10\text{ s}$ pulses, 600 s slow ramps, and single-node slow local events) and module ablations are archived in [papers/tais-closed-loop/manuscript.pdf](papers/tais-closed-loop/manuscript.pdf) and [docs/README.md](docs/README.md).

---

## Quick Start

Requires **Python 3.10+** and a **C11 compiler** (`clang` or `gcc`):

```sh
git clone --recurse-submodules https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

# 1. Run core unit tests & bit-exact Python↔C11 parity tests
python -m pytest tests/test_core_stream.py tests/test_wire_codec.py tests/test_closed_loop.py tests/test_closed_loop_c11_parity.py -q

# 2. Run the local end-to-end demonstration
python examples/tais-core/run.py --scenario missing_cross_long --seed 20 --pace 0 --ui quiet --verify --out results/scratch/quickstart-01
python examples/tais-core/view_run.py results/scratch/quickstart-01 --tail 12
```

| Path | Contents |
|---|---|
| `src/tais/closed_loop/` | `TAIS-JALC` closed-loop scheduler and zero-allocation ESP32-S3 C11 implementation (`c11/tais_jalc.c`) |
| `src/tais/real_data/` | Causal spatial $k$-NN drift disambiguation and MIT Intel Berkeley 54-mote loader |
| `papers/tais-closed-loop/` | Complete IEEEtran manuscript ([manuscript.pdf](papers/tais-closed-loop/manuscript.pdf)) and figures |
| `examples/`, `scripts/`, `docs/` | Local CLI demo, E220/Intel Berkeley benchmark runners, and technical reports |

---

## License & Research Stack

Released under the [MIT License](LICENSE) (pinned upstream modules remain in [vendor/](vendor) with notices in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

Part of a 4-layer AIoT & CPS research stack: **L1** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** **TAIS** · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
