# Phase 3 dual-scale E-Witness benchmark tables

The replay covers 54 mapped motes and one gateway. Each session used raw observations from 09:00–12:00 archive time, including a 60-minute warm-up. Dates and this clock interval were fixed before any held-out evaluation. Each held-out scenario has 192 day × trace runs and each confirmatory scenario has 48. The 24 traces span six hardware seeds and four loss regimes.

Fault and physical-event recall use a 15-minute deadline and include missed or unresolved episodes. Clean false fault is the fraction of healthy mote × 10-minute windows containing a fault decision. The unperturbed archive carries no independent healthy/fault labels, so clean-background scoring uses the injection truth. Ramp false fault is the fraction of healthy injected-event episodes with at least one fault decision during the active event. Unresolved windows have no decisive healthy or fault call, including missing data and outside-model-only outcomes. Hit latency is measured from the material fault onset. Deadline-censored latency charges misses 15.0 min. First-latch session risk counts the first fault call in each fully healthy mote-session. Headline rates pool episode counts. Paired effects give each matched seed pair equal weight, including when cohort sizes vary. Denominators and raw counts are in the CSVs.

## Main scenario table · held-out, medium

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean false fault | Clean unresolved | Ramp false fault | Ramp event recall | Censored latency (min) | Clean session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 85.94% | 67.46% | 54.17% | 76.04% | 3.64% | 70.60% | 8.57% | 35.17% | 7.95 | 12.39% |
| Passive-Witness | 63.54% | 49.34% | 35.94% | 59.90% | 2.82% | 69.38% | 6.57% | 37.09% | 9.83 | 9.77% |
| Whittle-AoI | 57.81% | 48.28% | 38.54% | 58.33% | 2.09% | 74.06% | 5.43% | 36.47% | 9.84 | 8.35% |
| Correlated-AoI | 67.19% | 51.19% | 40.10% | 59.11% | 2.07% | 76.81% | 6.15% | 36.57% | 9.61 | 8.32% |
| Innovation-Trigger | 59.90% | 48.15% | 38.54% | 56.25% | 2.32% | 68.01% | 5.36% | 37.78% | 10.41 | 7.24% |
| Spatial-Kalman-Active | 63.02% | 65.74% | 51.56% | 72.14% | 20.37% | 72.10% | 39.64% | 35.67% | 7.85 | 64.35% |
| Dynamic-PCA | 51.04% | 28.97% | 41.15% | 47.92% | 4.46% | 67.21% | 16.16% | 32.78% | 10.89 | 20.75% |
| Adaptive-Conformal-AgeBlind | 64.06% | 41.27% | 55.21% | 68.23% | 4.46% | 67.22% | 12.03% | 34.40% | 9.21 | 22.76% |
| TAIS-v1-JALC+KNN | 2.08% | 3.04% | 4.17% | 3.12% | 0.37% | 66.33% | 1.31% | 13.43% | 14.91 | 3.48% |
| Oracle-Dense-Ref | 100.00% | 100.00% | 100.00% | 100.00% | 9.47% | 8.16% | 10.80% | 74.81% | 1.42 | 10.88% |

Witness-Sched reached 85.94% single-drift recall. The paired difference against Passive-Witness was +22.40 percentage points with a 95% CI of [+13.54, +31.25] and Holm p = 0.00301. Cohort recall was 67.46% for Witness-Sched, 49.34% for Passive-Witness, and 65.74% for Spatial-Kalman-Active.

Clean false-fault windows accounted for 3.64% for Witness-Sched and 20.37% for Spatial-Kalman-Active. Witness-Sched left 70.60% of clean windows unresolved and recalled 73.96% of primary drift targets with a corrupt reference. Cohort confirmation grants produced 1,736 decisive responses to active suspects.

The uncapped dense reference's held-out clean false-fault rate was 9.47%, leaving 8.16% of clean windows unresolved. Witness-Sched recalled 70.28% of held-out fault episodes pooled across scenarios, compared with 52.10% for Passive-Witness under the identical shared decoder.

Witness-Sched sent 3,317 clean-background grants at medium budget and resolved 0.37 active suspects per sent poll, including link losses. The scheduler dispatches only targeted single-mote confirmation grants; a returned reading can leave a suspect unresolved. In the corrupt-reference scenario, 76.04% of individual injected fault episodes were detected within deadline. The within-phase paired contrasts isolate scheduling effects across policies sharing the same decoder.

### Scenario detail

| Scenario | Policy | Fault recall | Hit latency (min) | Censored latency (min) | First-latch session risk | False fault windows | Unresolved windows | Event recall | Event false fault |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Clean background | Oracle-Dense-Ref | — | — | — | 10.88% | 9.47% | 8.16% | — | — |
| Clean background | Witness-Sched | — | — | — | 12.39% | 3.64% | 70.60% | — | — |
| Clean background | Passive-Witness | — | — | — | 9.77% | 2.82% | 69.38% | — | — |
| Clean background | Whittle-AoI | — | — | — | 8.35% | 2.09% | 74.06% | — | — |
| Clean background | Correlated-AoI | — | — | — | 8.32% | 2.07% | 76.81% | — | — |
| Clean background | Innovation-Trigger | — | — | — | 7.24% | 2.32% | 68.01% | — | — |
| Clean background | Spatial-Kalman-Active | — | — | — | 64.35% | 20.37% | 72.10% | — | — |
| Clean background | Dynamic-PCA | — | — | — | 20.75% | 4.46% | 67.21% | — | — |
| Clean background | Adaptive-Conformal-AgeBlind | — | — | — | 22.76% | 4.46% | 67.22% | — | — |
| Clean background | TAIS-v1-JALC+KNN | — | — | — | 3.48% | 0.37% | 66.33% | — | — |
| Single drift | Oracle-Dense-Ref | 100.00% | 1.74 | 1.74 | 10.85% | 10.16% | 8.17% | — | — |
| Single drift | Witness-Sched | 85.94% | 4.77 | 6.21 | 12.51% | 3.96% | 71.00% | — | — |
| Single drift | Passive-Witness | 63.54% | 4.95 | 8.62 | 9.52% | 3.08% | 69.75% | — | — |
| Single drift | Whittle-AoI | 57.81% | 4.48 | 8.92 | 8.27% | 2.30% | 74.13% | — | — |
| Single drift | Correlated-AoI | 67.19% | 4.86 | 8.19 | 8.07% | 2.27% | 76.72% | — | — |
| Single drift | Innovation-Trigger | 59.90% | 5.63 | 9.39 | 7.08% | 2.59% | 68.34% | — | — |
| Single drift | Spatial-Kalman-Active | 63.02% | 3.80 | 7.94 | 64.12% | 20.00% | 72.24% | — | — |
| Single drift | Dynamic-PCA | 51.04% | 3.73 | 9.25 | 20.89% | 4.51% | 67.51% | — | — |
| Single drift | Adaptive-Conformal-AgeBlind | 64.06% | 3.76 | 7.80 | 22.65% | 4.43% | 67.52% | — | — |
| Single drift | TAIS-v1-JALC+KNN | 2.08% | 13.50 | 14.97 | 3.71% | 0.41% | 66.46% | — | — |
| Cohort drift | Oracle-Dense-Ref | 100.00% | 1.28 | 1.28 | 10.90% | 12.34% | 8.16% | — | — |
| Cohort drift | Witness-Sched | 67.46% | 5.22 | 8.40 | 12.68% | 4.71% | 72.31% | — | — |
| Cohort drift | Passive-Witness | 49.34% | 5.20 | 10.17 | 9.55% | 3.90% | 70.79% | — | — |
| Cohort drift | Whittle-AoI | 48.28% | 4.97 | 10.16 | 8.32% | 2.94% | 74.84% | — | — |
| Cohort drift | Correlated-AoI | 51.19% | 5.07 | 9.92 | 8.08% | 2.87% | 77.08% | — | — |
| Cohort drift | Innovation-Trigger | 48.15% | 6.02 | 10.68 | 6.87% | 3.40% | 69.36% | — | — |
| Cohort drift | Spatial-Kalman-Active | 65.74% | 3.96 | 7.74 | 63.69% | 19.14% | 72.66% | — | — |
| Cohort drift | Dynamic-PCA | 28.97% | 4.10 | 11.84 | 22.09% | 4.67% | 68.32% | — | — |
| Cohort drift | Adaptive-Conformal-AgeBlind | 41.27% | 4.05 | 10.48 | 24.65% | 4.55% | 68.33% | — | — |
| Cohort drift | TAIS-v1-JALC+KNN | 3.04% | 11.75 | 14.90 | 4.04% | 0.50% | 66.50% | — | — |
| Common ramp | Oracle-Dense-Ref | — | — | — | 10.80% | 9.41% | 8.24% | 74.81% | 10.80% |
| Common ramp | Witness-Sched | — | — | — | 20.10% | 4.85% | 71.39% | 35.17% | 8.57% |
| Common ramp | Passive-Witness | — | — | — | 13.01% | 3.41% | 69.69% | 37.09% | 6.57% |
| Common ramp | Whittle-AoI | — | — | — | 13.45% | 3.16% | 71.83% | 36.47% | 5.43% |
| Common ramp | Correlated-AoI | — | — | — | 14.54% | 3.40% | 73.54% | 36.57% | 6.15% |
| Common ramp | Innovation-Trigger | — | — | — | 8.74% | 2.70% | 68.14% | 37.78% | 5.36% |
| Common ramp | Spatial-Kalman-Active | — | — | — | 73.48% | 21.87% | 67.99% | 35.67% | 39.64% |
| Common ramp | Dynamic-PCA | — | — | — | 28.77% | 6.24% | 65.89% | 32.78% | 16.16% |
| Common ramp | Adaptive-Conformal-AgeBlind | — | — | — | 31.99% | 5.59% | 65.91% | 34.40% | 12.03% |
| Common ramp | TAIS-v1-JALC+KNN | — | — | — | 3.14% | 0.31% | 66.33% | 13.43% | 1.31% |
| Drift + event | Oracle-Dense-Ref | 100.00% | 1.64 | 1.64 | 10.81% | 10.13% | 8.26% | 74.15% | 10.81% |
| Drift + event | Witness-Sched | 54.17% | 5.82 | 10.03 | 20.38% | 5.09% | 71.74% | 35.12% | 8.03% |
| Drift + event | Passive-Witness | 35.94% | 5.63 | 11.63 | 13.29% | 3.71% | 70.03% | 36.69% | 6.34% |
| Drift + event | Whittle-AoI | 38.54% | 5.72 | 11.42 | 13.91% | 3.42% | 72.09% | 36.20% | 5.21% |
| Drift + event | Correlated-AoI | 40.10% | 5.82 | 11.32 | 14.81% | 3.68% | 73.53% | 36.76% | 6.24% |
| Drift + event | Innovation-Trigger | 38.54% | 6.74 | 11.81 | 8.99% | 3.07% | 68.43% | 37.95% | 5.53% |
| Drift + event | Spatial-Kalman-Active | 51.56% | 5.50 | 10.10 | 72.83% | 21.63% | 67.98% | 35.73% | 39.21% |
| Drift + event | Dynamic-PCA | 41.15% | 6.06 | 11.32 | 29.07% | 6.23% | 66.11% | 32.67% | 16.10% |
| Drift + event | Adaptive-Conformal-AgeBlind | 55.21% | 5.34 | 9.67 | 31.89% | 5.63% | 66.12% | 34.42% | 11.89% |
| Drift + event | TAIS-v1-JALC+KNN | 4.17% | 12.50 | 14.90 | 3.64% | 0.38% | 66.36% | 13.36% | 1.50% |
| Corrupt reference | Oracle-Dense-Ref | 100.00% | 1.41 | 1.41 | 10.90% | 10.92% | 8.19% | — | — |
| Corrupt reference | Witness-Sched | 76.04% | 4.36 | 6.91 | 12.45% | 4.20% | 71.50% | — | — |
| Corrupt reference | Passive-Witness | 59.90% | 4.78 | 8.88 | 9.63% | 3.36% | 70.14% | — | — |
| Corrupt reference | Whittle-AoI | 58.33% | 4.54 | 8.90 | 8.43% | 2.53% | 74.46% | — | — |
| Corrupt reference | Correlated-AoI | 59.11% | 4.61 | 8.86 | 7.93% | 2.39% | 76.88% | — | — |
| Corrupt reference | Innovation-Trigger | 56.25% | 5.57 | 9.69 | 7.08% | 2.88% | 68.74% | — | — |
| Corrupt reference | Spatial-Kalman-Active | 72.14% | 3.73 | 6.87 | 64.48% | 19.75% | 72.38% | — | — |
| Corrupt reference | Dynamic-PCA | 47.92% | 3.74 | 9.60 | 21.24% | 4.61% | 67.84% | — | — |
| Corrupt reference | Adaptive-Conformal-AgeBlind | 68.23% | 3.52 | 7.17 | 22.96% | 4.50% | 67.85% | — | — |
| Corrupt reference | TAIS-v1-JALC+KNN | 3.12% | 11.83 | 14.90 | 3.68% | 0.43% | 66.48% | — | — |

## Equal-budget frontier · held-out

Radio charges are mean totals per three-hour session. Each five-minute window has the stated frame, byte, and AUX caps. The dense oracle has unbounded archive access.

| Budget | Policy | Cap TX / B / ms | Actual TX | Actual bytes | Actual AUX (s) | Fault recall | Clean false fault | Unresolved | Event recall | Censored latency (min) | First-latch session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dense | Oracle-Dense-Ref | — | 0.0 | 0 | 0.00 | 100.00% | 9.47% | 8.20% | 74.48% | 1.42 | 10.86% |
| tight | Witness-Sched | 12 / 216 / 365.4 | 416.7 | 6,932 | 12.69 | 37.27% | 1.74% | 88.09% | 16.80% | 11.41 | 10.17% |
| tight | Passive-Witness | 12 / 216 / 365.4 | 416.7 | 6,906 | 12.69 | 23.82% | 1.14% | 87.05% | 18.64% | 12.69 | 6.24% |
| tight | Whittle-AoI | 12 / 216 / 365.4 | 430.8 | 7,174 | 13.12 | 21.72% | 0.98% | 88.93% | 18.33% | 12.83 | 6.27% |
| tight | Correlated-AoI | 12 / 216 / 365.4 | 430.7 | 7,185 | 13.12 | 21.39% | 1.02% | 89.26% | 18.88% | 12.92 | 5.99% |
| tight | Innovation-Trigger | 12 / 216 / 365.4 | 416.7 | 6,906 | 12.69 | 19.69% | 0.91% | 85.03% | 19.02% | 13.41 | 3.88% |
| tight | Spatial-Kalman-Active | 12 / 216 / 365.4 | 430.7 | 7,178 | 13.11 | 47.83% | 10.50% | 84.18% | 21.44% | 9.98 | 56.49% |
| tight | Dynamic-PCA | 12 / 216 / 365.4 | 416.7 | 6,906 | 12.69 | 28.28% | 4.37% | 82.97% | 18.68% | 12.02 | 30.06% |
| tight | Adaptive-Conformal-AgeBlind | 12 / 216 / 365.4 | 416.7 | 6,906 | 12.69 | 39.17% | 3.35% | 83.03% | 20.55% | 10.88 | 25.67% |
| tight | TAIS-v1-JALC+KNN | 12 / 216 / 365.4 | 416.7 | 6,906 | 12.69 | 0.00% | 0.01% | 82.69% | 5.50% | 15.00 | 0.13% |
| medium | Witness-Sched | 24 / 432 / 730.8 | 847.5 | 14,099 | 25.81 | 70.28% | 3.64% | 71.42% | 35.14% | 7.95 | 15.12% |
| medium | Passive-Witness | 24 / 432 / 730.8 | 849.0 | 14,072 | 25.85 | 52.10% | 2.82% | 69.96% | 36.89% | 9.83 | 10.81% |
| medium | Whittle-AoI | 24 / 432 / 730.8 | 863.4 | 14,532 | 26.29 | 50.79% | 2.09% | 73.57% | 36.33% | 9.84 | 10.15% |
| medium | Correlated-AoI | 24 / 432 / 730.8 | 863.0 | 14,572 | 26.28 | 53.81% | 2.07% | 75.76% | 36.67% | 9.61 | 10.33% |
| medium | Innovation-Trigger | 24 / 432 / 730.8 | 849.0 | 14,072 | 25.85 | 50.46% | 2.32% | 68.50% | 37.87% | 10.41 | 7.68% |
| medium | Spatial-Kalman-Active | 24 / 432 / 730.8 | 863.4 | 14,547 | 26.29 | 65.22% | 20.37% | 70.89% | 35.70% | 7.85 | 67.21% |
| medium | Dynamic-PCA | 24 / 432 / 730.8 | 849.0 | 14,072 | 25.85 | 38.06% | 4.46% | 67.15% | 32.73% | 10.89 | 23.83% |
| medium | Adaptive-Conformal-AgeBlind | 24 / 432 / 730.8 | 849.0 | 14,072 | 25.85 | 52.69% | 4.46% | 67.16% | 34.41% | 9.21 | 26.18% |
| medium | TAIS-v1-JALC+KNN | 24 / 432 / 730.8 | 849.0 | 14,072 | 25.85 | 3.08% | 0.37% | 66.41% | 13.39% | 14.91 | 3.61% |
| generous | Witness-Sched | 48 / 864 / 1461.6 | 1,710.1 | 28,403 | 52.07 | 95.87% | 5.51% | 45.26% | 56.91% | 3.81 | 12.77% |
| generous | Passive-Witness | 48 / 864 / 1461.6 | 1,710.8 | 28,358 | 52.09 | 89.24% | 4.51% | 44.16% | 57.61% | 5.27 | 10.44% |
| generous | Whittle-AoI | 48 / 864 / 1461.6 | 1,726.9 | 29,528 | 52.58 | 80.25% | 3.48% | 52.86% | 57.02% | 6.18 | 9.71% |
| generous | Correlated-AoI | 48 / 864 / 1461.6 | 1,726.4 | 29,621 | 52.57 | 77.10% | 3.21% | 61.74% | 56.70% | 6.54 | 10.38% |
| generous | Innovation-Trigger | 48 / 864 / 1461.6 | 1,710.8 | 28,358 | 52.09 | 88.58% | 4.48% | 39.72% | 61.41% | 5.82 | 9.51% |
| generous | Spatial-Kalman-Active | 48 / 864 / 1461.6 | 1,726.7 | 29,561 | 52.58 | 78.61% | 36.23% | 52.13% | 48.69% | 5.33 | 71.47% |
| generous | Dynamic-PCA | 48 / 864 / 1461.6 | 1,710.8 | 28,358 | 52.09 | 48.29% | 4.90% | 42.15% | 47.64% | 9.21 | 17.95% |
| generous | Adaptive-Conformal-AgeBlind | 48 / 864 / 1461.6 | 1,710.8 | 28,358 | 52.09 | 56.63% | 6.38% | 42.15% | 53.06% | 8.04 | 24.51% |
| generous | TAIS-v1-JALC+KNN | 48 / 864 / 1461.6 | 1,710.8 | 28,358 | 52.09 | 8.86% | 1.08% | 42.55% | 21.23% | 14.56 | 9.03% |

## Paired statistical contrasts · held-out, medium

Effects are Witness-Sched minus the indicated baseline in percentage points for rates and in minutes for censored latency. Matched run latency differences are rounded to 0.1 seconds before pairing. Run and summary latencies retain millisecond precision. The paired unit is a day × hardware seed within each scenario and budget, averaging the four matched regimes for that pair. There are 48 held-out pairs and 12 confirmatory pairs. Each contrast uses 5,000 paired bootstrap draws. Exact two-sided sign-permutation tests include ties. Holm correction is applied across all scenario × budget × endpoint × baseline tests within a split. The CSV also reports day-cluster CIs and exact day-cluster tests.

| Scenario and endpoint | Baseline | Difference | Bootstrap 95% CI | Cohen d_z | Exact p | Holm p |
| --- | --- | --- | --- | --- | --- | --- |
| Clean background · false fault rate | Passive-Witness | +0.82 pp | [+0.59 pp, +1.06 pp] | 0.99 | 2.33e-10 | 9.97e-08 |
| Clean background · first latch session risk | Passive-Witness | +2.62 pp | [+1.93 pp, +3.32 pp] | 1.06 | 1.75e-10 | 7.51e-08 |
| Clean background · false fault rate | Whittle-AoI | +1.55 pp | [+1.17 pp, +1.95 pp] | 1.13 | 2.91e-10 | 1.22e-07 |
| Clean background · first latch session risk | Whittle-AoI | +4.04 pp | [+3.10 pp, +5.04 pp] | 1.16 | 1.6e-10 | 6.92e-08 |
| Clean background · false fault rate | Correlated-AoI | +1.57 pp | [+1.13 pp, +2.00 pp] | 1.00 | 1.01e-08 | 3.58e-06 |
| Clean background · first latch session risk | Correlated-AoI | +4.07 pp | [+2.90 pp, +5.21 pp] | 0.97 | 6.59e-08 | 2.18e-05 |
| Clean background · false fault rate | Innovation-Trigger | +1.31 pp | [+0.98 pp, +1.65 pp] | 1.11 | 7.28e-11 | 3.25e-08 |
| Clean background · first latch session risk | Innovation-Trigger | +5.15 pp | [+3.92 pp, +6.42 pp] | 1.14 | 4.37e-11 | 1.99e-08 |
| Clean background · false fault rate | Spatial-Kalman-Active | -16.73 pp | [-17.62 pp, -15.79 pp] | -5.13 | 7.11e-15 | 4.95e-12 |
| Clean background · first latch session risk | Spatial-Kalman-Active | -51.96 pp | [-53.87 pp, -50.03 pp] | -7.49 | 7.11e-15 | 4.95e-12 |
| Clean background · false fault rate | Dynamic-PCA | -0.82 pp | [-1.55 pp, -0.05 pp] | -0.31 | 0.0361 | 1 |
| Clean background · first latch session risk | Dynamic-PCA | -8.35 pp | [-10.01 pp, -6.61 pp] | -1.39 | 1.66e-10 | 7.14e-08 |
| Clean background · false fault rate | Adaptive-Conformal-AgeBlind | -0.82 pp | [-1.55 pp, -0.07 pp] | -0.31 | 0.036 | 1 |
| Clean background · first latch session risk | Adaptive-Conformal-AgeBlind | -10.37 pp | [-11.73 pp, -8.96 pp] | -2.12 | 7.11e-15 | 4.95e-12 |
| Clean background · false fault rate | TAIS-v1-JALC+KNN | +3.27 pp | [+2.46 pp, +4.11 pp] | 1.11 | 2.84e-10 | 1.2e-07 |
| Clean background · first latch session risk | TAIS-v1-JALC+KNN | +8.91 pp | [+6.68 pp, +11.10 pp] | 1.13 | 1.83e-09 | 7.09e-07 |
| Single drift · timely fault recall | Passive-Witness | +22.40 pp | [+13.54 pp, +31.25 pp] | 0.72 | 1.18e-05 | 0.00301 |
| Single drift · first latch session risk | Passive-Witness | +2.99 pp | [+2.21 pp, +3.79 pp] | 1.07 | 5.82e-11 | 2.64e-08 |
| Single drift · deadline censored latency min | Passive-Witness | -2.40 min | [-3.33 min, -1.43 min] | -0.71 | 1.01e-05 | 0.00261 |
| Single drift · timely fault recall | Whittle-AoI | +28.12 pp | [+18.23 pp, +37.50 pp] | 0.83 | 5.55e-07 | 0.000172 |
| Single drift · first latch session risk | Whittle-AoI | +4.24 pp | [+3.24 pp, +5.25 pp] | 1.19 | 8.73e-11 | 3.87e-08 |
| Single drift · deadline censored latency min | Whittle-AoI | -2.71 min | [-3.71 min, -1.74 min] | -0.77 | 1.11e-06 | 0.000331 |
| Single drift · timely fault recall | Correlated-AoI | +18.75 pp | [+9.38 pp, +28.65 pp] | 0.54 | 0.00064 | 0.104 |
| Single drift · first latch session risk | Correlated-AoI | +4.44 pp | [+3.25 pp, +5.61 pp] | 1.06 | 8.68e-09 | 3.13e-06 |
| Single drift · deadline censored latency min | Correlated-AoI | -1.98 min | [-3.03 min, -0.98 min] | -0.53 | 0.000495 | 0.0836 |
| Single drift · timely fault recall | Innovation-Trigger | +26.04 pp | [+15.62 pp, +36.46 pp] | 0.70 | 2.18e-05 | 0.00525 |
| Single drift · first latch session risk | Innovation-Trigger | +5.43 pp | [+4.07 pp, +6.86 pp] | 1.10 | 1.46e-10 | 6.3e-08 |
| Single drift · deadline censored latency min | Innovation-Trigger | -3.18 min | [-4.31 min, -2.09 min] | -0.80 | 6.15e-07 | 0.00019 |
| Single drift · timely fault recall | Spatial-Kalman-Active | +22.92 pp | [+11.46 pp, +34.90 pp] | 0.54 | 0.000626 | 0.103 |
| Single drift · first latch session risk | Spatial-Kalman-Active | -51.61 pp | [-53.60 pp, -49.71 pp] | -7.52 | 7.11e-15 | 4.95e-12 |
| Single drift · deadline censored latency min | Spatial-Kalman-Active | -1.73 min | [-3.01 min, -0.43 min] | -0.38 | 0.0126 | 1 |
| Single drift · timely fault recall | Dynamic-PCA | +34.90 pp | [+21.35 pp, +48.44 pp] | 0.74 | 9.67e-06 | 0.00253 |
| Single drift · first latch session risk | Dynamic-PCA | -8.38 pp | [-10.02 pp, -6.68 pp] | -1.40 | 1.21e-10 | 5.28e-08 |
| Single drift · deadline censored latency min | Dynamic-PCA | -3.03 min | [-4.55 min, -1.59 min] | -0.56 | 0.000331 | 0.0589 |
| Single drift · timely fault recall | Adaptive-Conformal-AgeBlind | +21.88 pp | [+7.81 pp, +35.94 pp] | 0.43 | 0.0059 | 0.714 |
| Single drift · first latch session risk | Adaptive-Conformal-AgeBlind | -10.14 pp | [-11.67 pp, -8.58 pp] | -1.82 | 2.27e-13 | 1.18e-10 |
| Single drift · deadline censored latency min | Adaptive-Conformal-AgeBlind | -1.59 min | [-3.21 min, -0.04 min] | -0.29 | 0.0534 | 1 |
| Single drift · timely fault recall | TAIS-v1-JALC+KNN | +83.85 pp | [+76.56 pp, +90.62 pp] | 3.29 | 1.42e-14 | 8.03e-12 |
| Single drift · first latch session risk | TAIS-v1-JALC+KNN | +8.80 pp | [+6.48 pp, +11.08 pp] | 1.08 | 5.13e-09 | 1.92e-06 |
| Single drift · deadline censored latency min | TAIS-v1-JALC+KNN | -8.76 min | [-9.70 min, -7.77 min] | -2.54 | 7.11e-15 | 4.95e-12 |
| Cohort drift · timely fault recall | Passive-Witness | +18.23 pp | [+14.05 pp, +22.67 pp] | 1.17 | 4.27e-11 | 1.95e-08 |
| Cohort drift · first latch session risk | Passive-Witness | +3.13 pp | [+2.40 pp, +3.87 pp] | 1.19 | 9.09e-12 | 4.37e-09 |
| Cohort drift · deadline censored latency min | Passive-Witness | -1.79 min | [-2.19 min, -1.38 min] | -1.23 | 7.52e-11 | 3.35e-08 |
| Cohort drift · timely fault recall | Whittle-AoI | +19.67 pp | [+14.82 pp, +24.51 pp] | 1.11 | 9.5e-10 | 3.81e-07 |
| Cohort drift · first latch session risk | Whittle-AoI | +4.35 pp | [+3.35 pp, +5.40 pp] | 1.19 | 1.82e-12 | 9.08e-10 |
| Cohort drift · deadline censored latency min | Whittle-AoI | -1.83 min | [-2.35 min, -1.31 min] | -0.97 | 6.87e-08 | 2.27e-05 |
| Cohort drift · timely fault recall | Correlated-AoI | +16.65 pp | [+12.33 pp, +20.78 pp] | 1.13 | 1.31e-09 | 5.18e-07 |
| Cohort drift · first latch session risk | Correlated-AoI | +4.59 pp | [+3.41 pp, +5.77 pp] | 1.10 | 1.9e-09 | 7.3e-07 |
| Cohort drift · deadline censored latency min | Correlated-AoI | -1.58 min | [-2.03 min, -1.10 min] | -0.95 | 1.28e-07 | 4.14e-05 |
| Cohort drift · timely fault recall | Innovation-Trigger | +19.46 pp | [+13.67 pp, +25.17 pp] | 0.95 | 2.11e-08 | 7.29e-06 |
| Cohort drift · first latch session risk | Innovation-Trigger | +5.81 pp | [+4.33 pp, +7.28 pp] | 1.10 | 4.23e-10 | 1.75e-07 |
| Cohort drift · deadline censored latency min | Innovation-Trigger | -2.32 min | [-2.90 min, -1.74 min] | -1.10 | 9.72e-10 | 3.88e-07 |
| Cohort drift · timely fault recall | Spatial-Kalman-Active | +3.47 pp | [-2.28 pp, +9.14 pp] | 0.17 | 0.244 | 1 |
| Cohort drift · first latch session risk | Spatial-Kalman-Active | -51.00 pp | [-53.09 pp, -48.92 pp] | -6.91 | 7.11e-15 | 4.95e-12 |
| Cohort drift · deadline censored latency min | Spatial-Kalman-Active | +0.43 min | [-0.25 min, +1.08 min] | 0.18 | 0.219 | 1 |
| Cohort drift · timely fault recall | Dynamic-PCA | +40.37 pp | [+30.68 pp, +50.21 pp] | 1.15 | 1.14e-09 | 4.52e-07 |
| Cohort drift · first latch session risk | Dynamic-PCA | -9.41 pp | [-11.04 pp, -7.68 pp] | -1.56 | 1.82e-11 | 8.51e-09 |
| Cohort drift · deadline censored latency min | Dynamic-PCA | -3.67 min | [-4.82 min, -2.47 min] | -0.89 | 4.02e-07 | 0.000126 |
| Cohort drift · timely fault recall | Adaptive-Conformal-AgeBlind | +27.25 pp | [+19.11 pp, +35.39 pp] | 0.93 | 1.02e-07 | 3.32e-05 |
| Cohort drift · first latch session risk | Adaptive-Conformal-AgeBlind | -11.97 pp | [-13.52 pp, -10.35 pp] | -2.10 | 2.13e-14 | 1.18e-11 |
| Cohort drift · deadline censored latency min | Adaptive-Conformal-AgeBlind | -2.19 min | [-3.08 min, -1.33 min] | -0.70 | 1.38e-05 | 0.00345 |
| Cohort drift · timely fault recall | TAIS-v1-JALC+KNN | +66.01 pp | [+60.36 pp, +71.62 pp] | 3.20 | 7.11e-15 | 4.95e-12 |
| Cohort drift · first latch session risk | TAIS-v1-JALC+KNN | +8.64 pp | [+6.25 pp, +10.88 pp] | 1.02 | 2e-08 | 6.93e-06 |
| Cohort drift · deadline censored latency min | TAIS-v1-JALC+KNN | -6.68 min | [-7.37 min, -6.01 min] | -2.86 | 7.11e-15 | 4.95e-12 |
| Common ramp · physical event recall | Passive-Witness | -1.93 pp | [-2.88 pp, -1.02 pp] | -0.59 | 0.000134 | 0.0274 |
| Common ramp · event false fault rate | Passive-Witness | +2.01 pp | [+1.18 pp, +2.87 pp] | 0.68 | 8.32e-06 | 0.00223 |
| Common ramp · first latch session risk | Passive-Witness | +7.09 pp | [+5.86 pp, +8.41 pp] | 1.57 | 1.42e-14 | 8.03e-12 |
| Common ramp · physical event recall | Whittle-AoI | -1.30 pp | [-2.60 pp, -0.00 pp] | -0.28 | 0.0574 | 1 |
| Common ramp · event false fault rate | Whittle-AoI | +3.14 pp | [+2.20 pp, +4.14 pp] | 0.90 | 5.59e-09 | 2.07e-06 |
| Common ramp · first latch session risk | Whittle-AoI | +6.66 pp | [+5.30 pp, +8.06 pp] | 1.33 | 1.71e-13 | 8.88e-11 |
| Common ramp · physical event recall | Correlated-AoI | -1.41 pp | [-2.95 pp, -0.02 pp] | -0.27 | 0.0691 | 1 |
| Common ramp · event false fault rate | Correlated-AoI | +2.42 pp | [+1.49 pp, +3.43 pp] | 0.68 | 1.31e-05 | 0.00329 |
| Common ramp · first latch session risk | Correlated-AoI | +5.57 pp | [+4.25 pp, +6.98 pp] | 1.15 | 2.67e-11 | 1.24e-08 |
| Common ramp · physical event recall | Innovation-Trigger | -2.61 pp | [-4.46 pp, -0.69 pp] | -0.39 | 0.00995 | 1 |
| Common ramp · event false fault rate | Innovation-Trigger | +3.21 pp | [+1.96 pp, +4.54 pp] | 0.70 | 2.35e-06 | 0.000669 |
| Common ramp · first latch session risk | Innovation-Trigger | +11.36 pp | [+8.97 pp, +13.92 pp] | 1.28 | 6.39e-14 | 3.4e-11 |
| Common ramp · physical event recall | Spatial-Kalman-Active | -0.50 pp | [-4.49 pp, +3.18 pp] | -0.04 | 0.803 | 1 |
| Common ramp · event false fault rate | Spatial-Kalman-Active | -31.07 pp | [-34.10 pp, -27.85 pp] | -2.76 | 7.11e-15 | 4.95e-12 |
| Common ramp · first latch session risk | Spatial-Kalman-Active | -53.38 pp | [-54.98 pp, -51.76 pp] | -9.47 | 7.11e-15 | 4.95e-12 |
| Common ramp · physical event recall | Dynamic-PCA | +2.38 pp | [-1.79 pp, +6.27 pp] | 0.17 | 0.259 | 1 |
| Common ramp · event false fault rate | Dynamic-PCA | -7.58 pp | [-10.20 pp, -4.82 pp] | -0.82 | 2.09e-06 | 0.000598 |
| Common ramp · first latch session risk | Dynamic-PCA | -8.67 pp | [-10.88 pp, -6.50 pp] | -1.07 | 1.22e-09 | 4.82e-07 |
| Common ramp · physical event recall | Adaptive-Conformal-AgeBlind | +0.76 pp | [-3.14 pp, +4.54 pp] | 0.05 | 0.71 | 1 |
| Common ramp · event false fault rate | Adaptive-Conformal-AgeBlind | -3.45 pp | [-6.31 pp, -0.57 pp] | -0.33 | 0.0262 | 1 |
| Common ramp · first latch session risk | Adaptive-Conformal-AgeBlind | -11.89 pp | [-14.19 pp, -9.73 pp] | -1.49 | 1.14e-13 | 5.99e-11 |
| Common ramp · physical event recall | TAIS-v1-JALC+KNN | +21.74 pp | [+18.87 pp, +24.41 pp] | 2.18 | 2.84e-14 | 1.55e-11 |
| Common ramp · event false fault rate | TAIS-v1-JALC+KNN | +7.26 pp | [+5.26 pp, +9.32 pp] | 1.01 | 7.95e-09 | 2.89e-06 |
| Common ramp · first latch session risk | TAIS-v1-JALC+KNN | +16.96 pp | [+14.16 pp, +19.85 pp] | 1.68 | 7.11e-15 | 4.95e-12 |
| Drift + event · timely fault recall | Passive-Witness | +18.23 pp | [+9.38 pp, +27.60 pp] | 0.58 | 0.000222 | 0.0424 |
| Drift + event · physical event recall | Passive-Witness | -1.57 pp | [-2.64 pp, -0.42 pp] | -0.39 | 0.00929 | 1 |
| Drift + event · event false fault rate | Passive-Witness | +1.69 pp | [+1.03 pp, +2.40 pp] | 0.68 | 4.05e-06 | 0.00112 |
| Drift + event · first latch session risk | Passive-Witness | +7.10 pp | [+5.85 pp, +8.60 pp] | 1.50 | 7.11e-15 | 4.95e-12 |
| Drift + event · deadline censored latency min | Passive-Witness | -1.61 min | [-2.44 min, -0.81 min] | -0.55 | 0.000271 | 0.0501 |
| Drift + event · timely fault recall | Whittle-AoI | +15.62 pp | [+6.77 pp, +25.00 pp] | 0.48 | 0.00192 | 0.27 |
| Drift + event · physical event recall | Whittle-AoI | -1.08 pp | [-2.47 pp, +0.25 pp] | -0.22 | 0.133 | 1 |
| Drift + event · event false fault rate | Whittle-AoI | +2.82 pp | [+1.91 pp, +3.81 pp] | 0.83 | 5.06e-08 | 1.7e-05 |
| Drift + event · first latch session risk | Whittle-AoI | +6.48 pp | [+5.10 pp, +8.01 pp] | 1.23 | 8.24e-13 | 4.19e-10 |
| Drift + event · deadline censored latency min | Whittle-AoI | -1.40 min | [-2.24 min, -0.59 min] | -0.48 | 0.00156 | 0.224 |
| Drift + event · timely fault recall | Correlated-AoI | +14.06 pp | [+5.21 pp, +23.96 pp] | 0.43 | 0.00594 | 0.714 |
| Drift + event · physical event recall | Correlated-AoI | -1.64 pp | [-3.31 pp, -0.08 pp] | -0.29 | 0.0545 | 1 |
| Drift + event · event false fault rate | Correlated-AoI | +1.79 pp | [+0.88 pp, +2.81 pp] | 0.51 | 0.000894 | 0.14 |
| Drift + event · first latch session risk | Correlated-AoI | +5.57 pp | [+4.10 pp, +7.25 pp] | 0.97 | 9.56e-11 | 4.22e-08 |
| Drift + event · deadline censored latency min | Correlated-AoI | -1.29 min | [-2.21 min, -0.39 min] | -0.39 | 0.00846 | 0.964 |
| Drift + event · timely fault recall | Innovation-Trigger | +15.62 pp | [+2.60 pp, +29.17 pp] | 0.33 | 0.033 | 1 |
| Drift + event · physical event recall | Innovation-Trigger | -2.84 pp | [-4.79 pp, -0.96 pp] | -0.41 | 0.00615 | 0.726 |
| Drift + event · event false fault rate | Innovation-Trigger | +2.50 pp | [+1.11 pp, +3.85 pp] | 0.50 | 0.00105 | 0.161 |
| Drift + event · first latch session risk | Innovation-Trigger | +11.39 pp | [+8.97 pp, +13.95 pp] | 1.26 | 2.26e-12 | 1.12e-09 |
| Drift + event · deadline censored latency min | Innovation-Trigger | -1.79 min | [-3.13 min, -0.51 min] | -0.38 | 0.0122 | 1 |
| Drift + event · timely fault recall | Spatial-Kalman-Active | +2.60 pp | [-10.42 pp, +15.62 pp] | 0.06 | 0.759 | 1 |
| Drift + event · physical event recall | Spatial-Kalman-Active | -0.62 pp | [-4.28 pp, +2.83 pp] | -0.05 | 0.745 | 1 |
| Drift + event · event false fault rate | Spatial-Kalman-Active | -31.18 pp | [-34.12 pp, -28.05 pp] | -2.82 | 7.11e-15 | 4.95e-12 |
| Drift + event · first latch session risk | Spatial-Kalman-Active | -52.45 pp | [-54.06 pp, -50.79 pp] | -8.73 | 7.11e-15 | 4.95e-12 |
| Drift + event · deadline censored latency min | Spatial-Kalman-Active | -0.08 min | [-1.41 min, +1.29 min] | -0.02 | 0.914 | 1 |
| Drift + event · timely fault recall | Dynamic-PCA | +13.02 pp | [-0.52 pp, +26.04 pp] | 0.27 | 0.0822 | 1 |
| Drift + event · physical event recall | Dynamic-PCA | +2.45 pp | [-1.47 pp, +6.25 pp] | 0.17 | 0.232 | 1 |
| Drift + event · event false fault rate | Dynamic-PCA | -8.07 pp | [-10.42 pp, -5.60 pp] | -0.92 | 3.73e-07 | 0.000118 |
| Drift + event · first latch session risk | Dynamic-PCA | -8.69 pp | [-11.00 pp, -6.35 pp] | -1.03 | 1.1e-08 | 3.91e-06 |
| Drift + event · deadline censored latency min | Dynamic-PCA | -1.30 min | [-2.59 min, -0.01 min] | -0.28 | 0.0546 | 1 |
| Drift + event · timely fault recall | Adaptive-Conformal-AgeBlind | -1.04 pp | [-13.54 pp, +11.46 pp] | -0.02 | 0.936 | 1 |
| Drift + event · physical event recall | Adaptive-Conformal-AgeBlind | +0.69 pp | [-3.39 pp, +4.37 pp] | 0.05 | 0.73 | 1 |
| Drift + event · event false fault rate | Adaptive-Conformal-AgeBlind | -3.86 pp | [-6.57 pp, -0.98 pp] | -0.38 | 0.0114 | 1 |
| Drift + event · first latch session risk | Adaptive-Conformal-AgeBlind | -11.51 pp | [-14.07 pp, -8.99 pp] | -1.30 | 6.12e-12 | 2.99e-09 |
| Drift + event · deadline censored latency min | Adaptive-Conformal-AgeBlind | +0.36 min | [-0.98 min, +1.65 min] | 0.08 | 0.603 | 1 |
| Drift + event · timely fault recall | TAIS-v1-JALC+KNN | +50.00 pp | [+38.54 pp, +61.46 pp] | 1.21 | 6.55e-10 | 2.68e-07 |
| Drift + event · physical event recall | TAIS-v1-JALC+KNN | +21.76 pp | [+18.98 pp, +24.42 pp] | 2.19 | 1.42e-14 | 8.03e-12 |
| Drift + event · event false fault rate | TAIS-v1-JALC+KNN | +6.53 pp | [+4.57 pp, +8.51 pp] | 0.92 | 6.45e-08 | 2.14e-05 |
| Drift + event · first latch session risk | TAIS-v1-JALC+KNN | +16.75 pp | [+13.95 pp, +19.58 pp] | 1.67 | 7.11e-15 | 4.95e-12 |
| Drift + event · deadline censored latency min | TAIS-v1-JALC+KNN | -4.87 min | [-6.15 min, -3.62 min] | -1.09 | 3.35e-10 | 1.4e-07 |
| Corrupt reference · timely fault recall | Passive-Witness | +16.15 pp | [+9.89 pp, +22.40 pp] | 0.72 | 1e-05 | 0.0026 |
| Corrupt reference · first latch session risk | Passive-Witness | +2.82 pp | [+2.09 pp, +3.63 pp] | 1.04 | 8.73e-11 | 3.87e-08 |
| Corrupt reference · deadline censored latency min | Passive-Witness | -1.97 min | [-2.58 min, -1.32 min] | -0.87 | 3.21e-07 | 0.000102 |
| Corrupt reference · timely fault recall | Whittle-AoI | +17.71 pp | [+11.72 pp, +23.70 pp] | 0.83 | 1.83e-06 | 0.000532 |
| Corrupt reference · first latch session risk | Whittle-AoI | +4.02 pp | [+3.04 pp, +5.02 pp] | 1.16 | 1.46e-11 | 6.91e-09 |
| Corrupt reference · deadline censored latency min | Whittle-AoI | -1.99 min | [-2.69 min, -1.32 min] | -0.82 | 1.27e-06 | 0.000375 |
| Corrupt reference · timely fault recall | Correlated-AoI | +16.93 pp | [+11.20 pp, +22.92 pp] | 0.82 | 2.01e-06 | 0.000578 |
| Corrupt reference · first latch session risk | Correlated-AoI | +4.52 pp | [+3.35 pp, +5.70 pp] | 1.05 | 4.48e-09 | 1.69e-06 |
| Corrupt reference · deadline censored latency min | Correlated-AoI | -1.95 min | [-2.67 min, -1.20 min] | -0.73 | 8.67e-06 | 0.00232 |
| Corrupt reference · timely fault recall | Innovation-Trigger | +19.79 pp | [+11.98 pp, +27.86 pp] | 0.68 | 1.93e-05 | 0.0047 |
| Corrupt reference · first latch session risk | Innovation-Trigger | +5.37 pp | [+3.98 pp, +6.79 pp] | 1.08 | 3.2e-10 | 1.34e-07 |
| Corrupt reference · deadline censored latency min | Innovation-Trigger | -2.78 min | [-3.62 min, -2.00 min] | -0.97 | 5.57e-09 | 2.07e-06 |
| Corrupt reference · timely fault recall | Spatial-Kalman-Active | +3.91 pp | [-3.91 pp, +11.98 pp] | 0.14 | 0.383 | 1 |
| Corrupt reference · first latch session risk | Spatial-Kalman-Active | -52.03 pp | [-54.01 pp, -50.19 pp] | -7.39 | 7.11e-15 | 4.95e-12 |
| Corrupt reference · deadline censored latency min | Spatial-Kalman-Active | +0.04 min | [-0.91 min, +0.94 min] | 0.01 | 0.938 | 1 |
| Corrupt reference · timely fault recall | Dynamic-PCA | +28.12 pp | [+16.93 pp, +39.84 pp] | 0.68 | 2.84e-05 | 0.00668 |
| Corrupt reference · first latch session risk | Dynamic-PCA | -8.79 pp | [-10.34 pp, -7.17 pp] | -1.55 | 1.18e-11 | 5.63e-09 |
| Corrupt reference · deadline censored latency min | Dynamic-PCA | -2.69 min | [-4.07 min, -1.29 min] | -0.54 | 0.000523 | 0.0872 |
| Corrupt reference · timely fault recall | Adaptive-Conformal-AgeBlind | +7.81 pp | [-2.08 pp, +18.49 pp] | 0.21 | 0.159 | 1 |
| Corrupt reference · first latch session risk | Adaptive-Conformal-AgeBlind | -10.51 pp | [-12.11 pp, -8.82 pp] | -1.80 | 1.85e-13 | 9.61e-11 |
| Corrupt reference · deadline censored latency min | Adaptive-Conformal-AgeBlind | -0.26 min | [-1.48 min, +0.98 min] | -0.06 | 0.688 | 1 |
| Corrupt reference · timely fault recall | TAIS-v1-JALC+KNN | +72.92 pp | [+66.15 pp, +78.91 pp] | 3.26 | 7.11e-15 | 4.95e-12 |
| Corrupt reference · first latch session risk | TAIS-v1-JALC+KNN | +8.77 pp | [+6.47 pp, +11.04 pp] | 1.08 | 6.32e-09 | 2.33e-06 |
| Corrupt reference · deadline censored latency min | TAIS-v1-JALC+KNN | -7.99 min | [-8.78 min, -7.17 min] | -2.78 | 7.11e-15 | 4.95e-12 |

## Outage stress split · March 10–11, medium

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean false fault | Clean unresolved | Ramp false fault | Ramp event recall | Censored latency (min) | Clean session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 47.92% | 34.66% | 16.67% | 34.38% | 2.09% | 86.11% | 6.29% | 19.06% | 11.43 | 7.72% |
| Passive-Witness | 39.58% | 24.43% | 10.42% | 26.04% | 1.26% | 85.04% | 3.05% | 19.60% | 12.37 | 5.63% |
| Whittle-AoI | 20.83% | 12.50% | 12.50% | 16.67% | 0.83% | 89.65% | 6.33% | 21.37% | 13.40 | 4.13% |
| Correlated-AoI | 16.67% | 19.89% | 8.33% | 16.67% | 1.64% | 94.80% | 7.64% | 22.11% | 13.05 | 5.25% |
| Innovation-Trigger | 27.08% | 23.86% | 16.67% | 18.75% | 0.64% | 84.52% | 1.12% | 20.56% | 12.57 | 2.43% |
| Spatial-Kalman-Active | 39.58% | 42.61% | 16.67% | 43.75% | 9.59% | 87.71% | 21.18% | 19.25% | 10.59 | 28.43% |
| Dynamic-PCA | 0.00% | 13.64% | 2.08% | 21.88% | 2.65% | 83.60% | 9.30% | 17.63% | 13.54 | 11.11% |
| Adaptive-Conformal-AgeBlind | 10.42% | 12.50% | 4.17% | 30.21% | 3.59% | 83.67% | 9.41% | 16.63% | 13.15 | 17.52% |
| TAIS-v1-JALC+KNN | 0.00% | 0.57% | 0.00% | 2.08% | 0.01% | 83.75% | 0.04% | 5.90% | 14.98 | 0.15% |
| Oracle-Dense-Ref | 50.00% | 52.27% | 50.00% | 50.00% | 2.01% | 56.40% | 2.62% | 44.44% | 7.85 | 2.78% |

March 10–11 were excluded from Phase 3 calibration and prefix checks (March 10 has 456 warm-up observations and zero scoring-period observations, so March 11 supplies all scored episodes). Because these dates were previously inspected in earlier benchmark phases, treat this block as an out-of-calibration outage stress split rather than a freshly blinded test. Day-cluster exact tests on this block have a minimum possible two-sided p-value of 0.5 (1.0 when only one day is scored).

| Confirmatory date | Raw observations | Observed motes |
| --- | --- | --- |
| 2004-03-10 | 456 | 49 |
| 2004-03-11 | 8,437 | 49 |

## Active confirmation grant efficiency · held-out, medium

A Witness-Sched response can clear its own suspect or confirm a latch. Failed grants count in the sent-poll denominator. All delivered responses count in the returned-poll denominator.

| Scenario | Policy | Sent polls | Returned polls | Targets resolved | Multi-target polls | Targets per sent poll | Targets per returned poll | Hit latency (min) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Clean background | Witness-Sched | 3,317 | 1,867 | 1,220 | 0 | 0.37 | 0.65 | — |
| Clean background | Passive-Witness | 0 | 0 | 0 | 0 | — | — | — |
| Clean background | Whittle-AoI | 31,308 | 13,793 | 0 | 0 | 0.00 | 0.00 | — |
| Clean background | Correlated-AoI | 28,541 | 15,352 | 89 | 0 | 0.00 | 0.01 | — |
| Single drift | Witness-Sched | 3,507 | 1,938 | 1,308 | 0 | 0.37 | 0.67 | 4.77 |
| Single drift | Passive-Witness | 0 | 0 | 0 | 0 | — | — | 4.95 |
| Single drift | Whittle-AoI | 30,628 | 13,425 | 0 | 0 | 0.00 | 0.00 | 4.48 |
| Single drift | Correlated-AoI | 27,671 | 14,898 | 96 | 0 | 0.00 | 0.01 | 4.86 |
| Cohort drift | Witness-Sched | 4,248 | 2,352 | 1,736 | 0 | 0.41 | 0.74 | 5.22 |
| Cohort drift | Passive-Witness | 0 | 0 | 0 | 0 | — | — | 5.20 |
| Cohort drift | Whittle-AoI | 28,951 | 12,799 | 0 | 0 | 0.00 | 0.00 | 4.97 |
| Cohort drift | Correlated-AoI | 26,297 | 14,231 | 91 | 0 | 0.00 | 0.01 | 5.07 |
| Common ramp | Witness-Sched | 4,518 | 2,529 | 1,933 | 0 | 0.43 | 0.76 | — |
| Common ramp | Passive-Witness | 0 | 0 | 0 | 0 | — | — | — |
| Common ramp | Whittle-AoI | 19,432 | 8,371 | 0 | 0 | 0.00 | 0.00 | — |
| Common ramp | Correlated-AoI | 17,635 | 9,468 | 74 | 0 | 0.00 | 0.01 | — |
| Drift + event | Witness-Sched | 4,829 | 2,652 | 2,082 | 0 | 0.43 | 0.79 | 5.82 |
| Drift + event | Passive-Witness | 0 | 0 | 0 | 0 | — | — | 5.63 |
| Drift + event | Whittle-AoI | 18,799 | 8,093 | 0 | 0 | 0.00 | 0.00 | 5.72 |
| Drift + event | Correlated-AoI | 17,128 | 9,173 | 67 | 0 | 0.00 | 0.01 | 5.82 |
| Corrupt reference | Witness-Sched | 3,764 | 2,077 | 1,459 | 0 | 0.39 | 0.70 | 4.36 |
| Corrupt reference | Passive-Witness | 0 | 0 | 0 | 0 | — | — | 4.78 |
| Corrupt reference | Whittle-AoI | 29,863 | 13,050 | 0 | 0 | 0.00 | 0.00 | 4.54 |
| Corrupt reference | Correlated-AoI | 26,872 | 14,510 | 99 | 0 | 0.00 | 0.01 | 4.61 |

## C11 resources and T1–T4 gates

| Gate | Result | Checks | Scope |
| --- | --- | --- | --- |
| T1 | PASS | 8,368 | Strict SEP footprints, median rank and integer threshold boundaries |
| T2 | PASS | 14,503 | Exact rational gain bound and capital, funding and latch invariants |
| T3 | PASS | 53,014 | Causal replay, truth isolation and independent packet ledger |
| T4 | PASS | 59,732 | 350 B/mote including the 208 B sender, 0 heap symbols, 59,732 bit-exact rows under UBSan |

Independent packet-ledger recomputation passed in all 38,880 budgeted runs. The full matrix contains 40,320 run rows. Phase 3 calibrates integer commissioning offsets, dual-scale rosters, materiality-bounded thresholds (2,500 mC margin), and Q16 e-gains exclusively on the February 28–March 1 prefix.

### Scope of the guarantees

A strict SEP roster contributes at most one vote per five-mote fault footprint. The odd median stays within any interval that contains a strict majority of its votes.

The 1/24 (4.17%) per-mote-session first-latch risk bound (H = M = 24) requires conditional null tier tails at each eligible bet to be bounded by the frozen prefix tail parameters. Because real diurnal/HVAC shift violates strict conditional stationarity, empirical held-out clean session risk (12.39% for Witness-Sched vs 22.76% for ACI and 64.35% for Spatial-Kalman-Active at medium budget) is reported alongside the conditional Ville theorem.

The dense oracle feeds lossless raw observations through the same truth-blind decoder used by Witness-Sched, Passive-Witness, Whittle-AoI, Correlated-AoI, and Innovation-Trigger. Witness-Sched grants up to three confirmation attempts per tier-2 episode and one at tier 1. The active AoI adaptations use grant attempts to rotate refresh service during outages. Spatial-Kalman-Active inflates observation noise for delayed packets. Dynamic-PCA scores observed current and lagged coordinates. V1 uses the original temperature-channel policy with causal same-slot caches and a ten-minute hold. ACI adapts from delivered residuals and uses an age-blind spatial median.

The physical perturbation is a 2.15–2.50 °C ramp with a 0–7 minute position-dependent delay and a 43–50 mC/min slope. Combined drift and event episodes overlap in time. The observed HVAC background can exceed the empirical envelope. The corrupt-reference case injects same-direction drift into the target and its closest peer.

Method sources include [Tripathi and Modiano’s unreliable-link Whittle index](https://www.mit.edu/~modiano/papers/CV_C_231.pdf), [correlated AoI max-weight](https://arxiv.org/abs/2208.01738), [Han et al.’s stochastic scheduling](https://arxiv.org/abs/1402.0599), [Ku et al.’s dynamic PCA](https://www.sciencedirect.com/science/article/pii/0169743995000763), and [Gibbs and Candès’s adaptive conformal inference](https://arxiv.org/abs/2106.00170).
