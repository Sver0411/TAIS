# TAIS v2 extensions

March 2–9, 2004 × 24 frozen E220 traces yielded 192 runs per scenario and arm. The packet ledger was independently reconstructed for all 20,352 unique held-out replays and 24 prefix replays. Budget violations totaled 0.

Every field matched in 4,416 frozen control runs and 23 frozen summary rows.

## Ablations

| Medium variant | Pooled recall | Clean false-fault windows | Clean session risk | Slope coverage |
| --- | ---: | ---: | ---: | ---: |
| Full (Witness-Sched) | 70.28% | 3.64% | 12.39% | 100.00% |
| w/o Outside-Footprint Fallback | 68.57% | 3.57% | 12.09% | 85.41% |
| w/o Domino Peeling | 68.83% | 3.73% | 13.16% | 100.00% |
| w/o Warmup Anchoring | 71.78% | 5.40% | 18.51% | 99.98% |
| w/o Tier-2 Preemption | 67.26% | 3.23% | 11.56% | 100.00% |
| w/o Active Confirmation | 52.10% | 2.82% | 9.77% | 100.00% |

At Tight, enabling the outside-footprint fallback changed pooled recall from 33.66% to 37.27% (+3.61 pp) and slope coverage from 28.11% to 99.22% (+71.12 pp). The fallback uses previously received samples and adds zero bytes to each frame.

## Fault taxonomy

| Medium policy | Step ±3.5°C | Stuck at ramp | Drift ±2.5°C | Drift ±3.0°C | Spike target FAULT sessions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Witness-Sched | 67.19% | 0.00% | 29.69% | 57.81% | 38.54% |
| Passive-Witness | 10.94% | 0.00% | 19.27% | 39.58% | 60.42% |
| Whittle-AoI | 6.25% | 0.00% | 11.98% | 27.60% | 80.21% |
| Spatial-Kalman-Active | 53.12% | 0.00% | 31.25% | 51.04% | 100.00% |
| Adaptive-Conformal-AgeBlind | 51.56% | 0.00% | 17.19% | 47.40% | 99.48% |
| Dynamic-PCA | 36.98% | 0.00% | 8.85% | 30.73% | 97.40% |

The 2.0°C drift is below the frozen 2.5°C materiality threshold. Witness-Sched issued a target FAULT in 46.35% of those sessions. The stuck-at ramp used a 2.6–3.0°C traveling excursion and a 2.2°C sample-level crossing. Every stuck run had a material onset and a full 15-minute follow-up. The target-selection rule substituted 6 of 48 date/seed placements for stuck-at and 18 of 48 for spikes.

Witness-Sched latched the healthy spike target in 38.54% of runs. It received 482 of 576 injected samples across 190 runs, with 49 first latches on a received spike sample. Across all healthy motes the spike arm had 4,572 false-fault windows of 124,416 (3.67%).

All six policies had zero timely stuck-at detections. Witness-Sched received a post-onset target sample within the deadline in 1 of 192 runs.

## Post-hoc bet spacing

| Bet spacing | Pooled single/cohort recall | Clean false-fault windows | Clean session risk | Grants sent |
| ---: | ---: | ---: | ---: | ---: |
| 45 s | 71.20% | 3.64% | 12.39% | 15,590 |
| 90 s | 71.10% | 3.53% | 12.37% | 15,645 |
| 120 s | 67.83% | 3.46% | 12.22% | 15,618 |
| 180 s | 67.19% | 3.29% | 11.86% | 15,699 |

## Adaptive robust Kalman

The robust arm used a 2.5σ Huber limit, a 0.98 covariance forgetting factor per 10 minutes, and a standardized posterior-bias threshold of 7.6503 from 4,754 prefix scores.

| Medium policy | Pooled recall | Clean false-fault windows | Ramp false-fault sessions | Clean session risk |
| --- | ---: | ---: | ---: | ---: |
| Witness-Sched | 72.60% | 3.64% | 8.57% | 12.39% |
| Spatial-Kalman-Active | 67.19% | 20.37% | 39.64% | 64.35% |
| Adaptive-Kalman-Robust | 32.21% | 3.86% | 10.25% | 12.11% |

## ESP32-S3 and ARM64 profile

Xtensa GCC 14.2.0 emitted 8,264 bytes of .text, 0 bytes of .data, and 0 bytes of .bss, with 0 heap symbols. ew_evaluate compiled to 1239 static instructions. The reported stack frames are 1,328 bytes for ew_evaluate and 192 bytes for ew_panel.

ARM64 host timing over 27,518 parity-verified calls measured 0.305 µs/call and 2.000 µs p99. The observed timing increment was 1,000 ns. The measurement includes timer overhead and varies with host load.
