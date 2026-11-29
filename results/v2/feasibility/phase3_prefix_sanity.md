# Phase 3 prefix sanity · Monday 2004-03-01

All 24 hardware profiles across six scenarios. Dense replay executes once per injection seed and is repeated for its four matched regimes in the summary. Fault misses receive 15 minutes of latency. Session risk counts the first fault call per fully healthy mote-session.

## Tight

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean false fault | Clean unresolved | Ramp false fault | Ramp event recall | Censored latency (min) | Clean session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 54.17% | 32.00% | 41.67% | 56.25% | 1.04% | 85.99% | 1.93% | 23.77% | 11.46 | 6.02% |
| Passive-Witness | 41.67% | 12.00% | 4.17% | 18.75% | 0.65% | 84.86% | 1.00% | 24.46% | 13.83 | 4.40% |
| Whittle-AoI | 33.33% | 14.00% | 0.00% | 27.08% | 0.52% | 87.11% | 1.00% | 24.92% | 13.56 | 3.40% |
| Correlated-AoI | 20.83% | 20.00% | 8.33% | 22.92% | 0.76% | 88.43% | 1.39% | 24.85% | 13.61 | 4.78% |
| Innovation-Trigger | 29.17% | 13.00% | 33.33% | 12.50% | 0.62% | 84.47% | 1.62% | 23.92% | 13.77 | 3.32% |
| Spatial-Kalman-Active | 95.83% | 63.00% | 41.67% | 89.58% | 8.42% | 84.82% | 27.24% | 19.68% | 8.02 | 52.39% |
| Dynamic-PCA | 50.00% | 36.00% | 33.33% | 56.25% | 3.09% | 83.12% | 21.14% | 17.44% | 10.61 | 26.16% |
| Adaptive-Conformal-AgeBlind | 50.00% | 32.00% | 29.17% | 64.58% | 1.77% | 83.15% | 12.96% | 18.29% | 10.72 | 13.50% |
| TAIS-v1-JALC+KNN | 0.00% | 0.00% | 0.00% | 0.00% | 0.00% | 82.79% | 0.08% | 6.87% | 15.00 | 0.00% |
| Oracle-Dense-Ref | 100.00% | 100.00% | 100.00% | 100.00% | 13.43% | 4.17% | 14.81% | 96.30% | 2.23 | 14.81% |

## Medium

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean false fault | Clean unresolved | Ramp false fault | Ramp event recall | Censored latency (min) | Clean session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 75.00% | 55.00% | 66.67% | 85.42% | 1.62% | 68.85% | 2.55% | 47.61% | 8.81 | 6.56% |
| Passive-Witness | 62.50% | 44.00% | 25.00% | 52.08% | 0.98% | 67.80% | 2.01% | 47.38% | 10.74 | 4.55% |
| Whittle-AoI | 58.33% | 41.00% | 25.00% | 50.00% | 0.67% | 72.89% | 1.47% | 47.92% | 11.05 | 3.86% |
| Correlated-AoI | 54.17% | 42.00% | 33.33% | 45.83% | 0.68% | 75.73% | 1.31% | 47.99% | 10.96 | 4.63% |
| Innovation-Trigger | 45.83% | 34.00% | 37.50% | 37.50% | 1.48% | 67.79% | 2.93% | 48.53% | 11.46 | 6.17% |
| Spatial-Kalman-Active | 100.00% | 66.00% | 70.83% | 95.83% | 16.29% | 72.18% | 40.74% | 28.70% | 6.72 | 59.65% |
| Dynamic-PCA | 16.67% | 31.00% | 20.83% | 45.83% | 2.30% | 66.40% | 13.19% | 27.39% | 11.62 | 16.67% |
| Adaptive-Conformal-AgeBlind | 50.00% | 41.00% | 66.67% | 68.75% | 1.23% | 66.40% | 11.42% | 28.63% | 9.25 | 9.88% |
| TAIS-v1-JALC+KNN | 12.50% | 2.00% | 4.17% | 6.25% | 0.05% | 66.45% | 0.54% | 15.74% | 14.70 | 0.62% |
| Oracle-Dense-Ref | 100.00% | 100.00% | 100.00% | 100.00% | 13.43% | 4.17% | 14.81% | 96.30% | 2.23 | 14.81% |

## Generous

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean false fault | Clean unresolved | Ramp false fault | Ramp event recall | Censored latency (min) | Clean session risk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 70.83% | 69.00% | 66.67% | 81.25% | 3.54% | 43.73% | 4.71% | 83.33% | 6.88 | 8.10% |
| Passive-Witness | 66.67% | 61.00% | 66.67% | 77.08% | 2.54% | 42.85% | 3.24% | 83.87% | 7.70 | 6.56% |
| Whittle-AoI | 54.17% | 56.00% | 66.67% | 62.50% | 1.27% | 54.00% | 1.77% | 84.57% | 8.86 | 4.09% |
| Correlated-AoI | 66.67% | 55.00% | 66.67% | 56.25% | 0.90% | 63.78% | 1.70% | 83.56% | 8.75 | 5.02% |
| Innovation-Trigger | 54.17% | 57.00% | 54.17% | 70.83% | 2.82% | 40.09% | 3.55% | 90.43% | 8.74 | 7.25% |
| Spatial-Kalman-Active | 95.83% | 67.00% | 95.83% | 100.00% | 31.58% | 54.89% | 55.71% | 34.26% | 4.96 | 63.97% |
| Dynamic-PCA | 16.67% | 33.00% | 16.67% | 58.33% | 1.00% | 41.49% | 3.01% | 24.85% | 10.74 | 6.87% |
| Adaptive-Conformal-AgeBlind | 50.00% | 35.00% | 54.17% | 72.92% | 1.39% | 41.49% | 5.79% | 47.76% | 9.05 | 11.57% |
| TAIS-v1-JALC+KNN | 29.17% | 6.00% | 12.50% | 35.42% | 0.35% | 43.25% | 1.93% | 29.01% | 14.01 | 4.09% |
| Oracle-Dense-Ref | 100.00% | 100.00% | 100.00% | 100.00% | 13.43% | 4.17% | 14.81% | 96.30% | 2.23 | 14.81% |

## Tight witness coverage across the three-day prefix

Clean and injected-ramp reports after warmup, with all four calibration regimes. Slope quorum requires two eligible samples from each of at least three peers. Local-only reports use three or more eligible single-sample peers and zero slope.

| Date | Policy | Strict SEP-7 | Outside footprint | Local only | Post-warmup reports | Slope quorum | Any evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2004-02-28 | Witness-Sched | 662 | 240 | 0 | 902 | 100.00% | 100.00% |
| 2004-02-28 | Passive-Witness | 708 | 222 | 0 | 930 | 100.00% | 100.00% |
| 2004-02-28 | Whittle-AoI | 514 | 333 | 0 | 847 | 100.00% | 100.00% |
| 2004-02-28 | Correlated-AoI | 461 | 387 | 0 | 848 | 100.00% | 100.00% |
| 2004-02-28 | Innovation-Trigger | 345 | 589 | 0 | 934 | 100.00% | 100.00% |
| 2004-02-29 | Witness-Sched | 520 | 376 | 0 | 896 | 100.00% | 100.00% |
| 2004-02-29 | Passive-Witness | 548 | 362 | 0 | 910 | 100.00% | 100.00% |
| 2004-02-29 | Whittle-AoI | 366 | 416 | 0 | 782 | 100.00% | 100.00% |
| 2004-02-29 | Correlated-AoI | 249 | 539 | 0 | 788 | 100.00% | 100.00% |
| 2004-02-29 | Innovation-Trigger | 572 | 346 | 0 | 918 | 100.00% | 100.00% |
| 2004-03-01 | Witness-Sched | 363 | 505 | 0 | 868 | 100.00% | 100.00% |
| 2004-03-01 | Passive-Witness | 402 | 504 | 0 | 906 | 100.00% | 100.00% |
| 2004-03-01 | Whittle-AoI | 317 | 533 | 0 | 850 | 100.00% | 100.00% |
| 2004-03-01 | Correlated-AoI | 266 | 587 | 0 | 853 | 100.00% | 100.00% |
| 2004-03-01 | Innovation-Trigger | 566 | 344 | 0 | 910 | 100.00% | 100.00% |

## Clean physical excursion flags

| Budget | Policy | Flags | Post-warmup reports | Rate |
| --- | --- | --- | --- | --- |
| dense | Oracle-Dense-Ref | 13128 | 183648 | 7.15% |
| tight | Witness-Sched | 885 | 2642 | 33.50% |
| tight | Passive-Witness | 842 | 2773 | 30.36% |
| tight | Whittle-AoI | 859 | 2497 | 34.40% |
| tight | Correlated-AoI | 973 | 2515 | 38.69% |
| tight | Innovation-Trigger | 474 | 2799 | 16.93% |
| medium | Witness-Sched | 1289 | 5560 | 23.18% |
| medium | Passive-Witness | 1284 | 5722 | 22.44% |
| medium | Whittle-AoI | 1268 | 4798 | 26.43% |
| medium | Correlated-AoI | 1345 | 4855 | 27.70% |
| medium | Innovation-Trigger | 788 | 5734 | 13.74% |
| generous | Witness-Sched | 1762 | 11369 | 15.50% |
| generous | Passive-Witness | 1726 | 11541 | 14.96% |
| generous | Whittle-AoI | 1175 | 8319 | 14.12% |
| generous | Correlated-AoI | 1690 | 8619 | 19.61% |
| generous | Innovation-Trigger | 1202 | 11547 | 10.41% |

Monday dense clean fully healthy mote-sessions with a first fault call 192/1296.
