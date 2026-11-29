# EPFL SensorScope Grand-St-Bernard benchmark

The eight held-out days (2007-09-29 through 2007-10-06) produced **9,216 run rows** across all 8 policies, 6 scenarios and 24 hardware traces, with 192 runs per scenario and policy. Independent packet accounting found **0 budget violations** across 8,064 capped replays and 290,304 five-minute windows.

## Held-out performance

| Policy | Single recall | Cohort recall | Drift + event recall | Corrupt-ref recall | Clean first-latch risk | Common-ramp event recall | Mean TX / session |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 37.50% | 24.31% | 20.83% | 29.69% | 8.78% | 47.47% | 417.0 |
| Passive-Witness | 30.21% | 22.92% | 16.15% | 26.30% | 6.09% | 49.95% | 417.0 |
| Whittle-AoI | 22.92% | 14.93% | 15.62% | 21.61% | 6.54% | 48.67% | 431.0 |
| Correlated-AoI | 22.92% | 16.32% | 18.75% | 22.92% | 6.64% | 48.26% | 431.0 |
| Spatial-Kalman-Active | 67.19% | 57.99% | 52.08% | 56.25% | 70.42% | 34.71% | 430.9 |
| Dynamic-PCA | 48.44% | 47.92% | 38.02% | 50.52% | 79.48% | 38.41% | 417.0 |
| Adaptive-Conformal-AgeBlind | 78.12% | 68.75% | 58.85% | 76.82% | 51.48% | 34.66% | 417.0 |
| Oracle-Dense-Ref | 95.83% | 98.61% | 95.83% | 97.92% | 22.50% | 94.79% | 0.0 |

Fault recall counts detections within 15 minutes of materiality onset. Clean first-latch risk is the share of healthy station-sessions with any false latch. The dense reference receives the causal raw stream losslessly and sends no radio packets. Its result is indexed under all four traces per day and seed.

## Chronological protocol and coverage

The archive splitter staged only 2007-09-26, 2007-09-27, 2007-09-28. A fresh calibration process opened the prefix extract, static map and hardware traces. It froze the station roster, thresholds, gains and baseline models before the held-out loader ran. Replay and threshold and gain calibration used 09:00–12:00 archive time, with 60 minutes of warm-up and 120 minutes of scoring. The offsets and baseline models used the full three prefix days for the corresponding roster. Coordinates are integer `(X, Y)` centimeters. Finite ambient temperatures from −40 to 60 °C were valid.

### Prefix-only commissioning screen

Across the three 09:00–12:00 prefix sessions, a station needed at least 30 valid readings, a median within 5,000 m°C of the pooled network median (-1920 m°C), and zero readings more than 10,000 m°C from its own median. The screen retained **20 of 23 stations** and excluded **6, 18, 19** before fitting.

| Station | Valid readings | Median (m°C) | Distance from network (m°C) | Readings > 10,000 m°C from own median | Commissioned |
| --- | --- | --- | --- | --- | --- |
| 2 | 270 | -1500.0 | 420.0 | 0 | Yes |
| 3 | 270 | -2890.0 | 970.0 | 0 | Yes |
| 4 | 270 | -2870.0 | 950.0 | 0 | Yes |
| 5 | 270 | -1880.0 | 40.0 | 0 | Yes |
| 6 | 269 | -1640 | 280.0 | 18 | No |
| 7 | 271 | -2320 | 400.0 | 0 | Yes |
| 8 | 270 | -1620.0 | 300.0 | 0 | Yes |
| 9 | 270 | -1240.0 | 680.0 | 0 | Yes |
| 10 | 270 | -2565.0 | 645.0 | 0 | Yes |
| 11 | 53 | -2440 | 520.0 | 0 | Yes |
| 12 | 270 | -2335.0 | 415.0 | 0 | Yes |
| 13 | 270 | -2195.0 | 275.0 | 0 | Yes |
| 14 | 270 | -2535.0 | 615.0 | 0 | Yes |
| 15 | 271 | -100 | 1820.0 | 0 | Yes |
| 17 | 270 | -1760.0 | 160.0 | 0 | Yes |
| 18 | 270 | -1000.0 | 920.0 | 1 | No |
| 19 | 238 | -24160.0 | 22240.0 | 58 | No |
| 20 | 270 | -1020.0 | 900.0 | 0 | Yes |
| 25 | 270 | -2435.0 | 515.0 | 0 | Yes |
| 28 | 272 | -1835.0 | 85.0 | 0 | Yes |
| 29 | 270 | -1580.0 | 340.0 | 0 | Yes |
| 31 | 270 | -2150.0 | 230.0 | 0 | Yes |
| 32 | 270 | -2460.0 | 540.0 | 0 | Yes |

### Held-out coverage of commissioned stations

| Held-out date | Stations with session data | Valid session readings |
| --- | --- | --- |
| 2007-09-29 | 19 | 1704 |
| 2007-09-30 | 19 | 1707 |
| 2007-10-01 | 19 | 1710 |
| 2007-10-02 | 19 | 1634 |
| 2007-10-03 | 20 | 1684 |
| 2007-10-04 | 20 | 1796 |
| 2007-10-05 | 20 | 1800 |
| 2007-10-06 | 19 | 1674 |

Each cohort is its center plus its two nearest map neighbors. The shared baseline's native six-meter center rule yielded 0 centers. The alpine rule uses 17 centers for which all three stations supplied at least 63 readings in each prefix session. The shared injector supplies drift timing, shape, polarity and the environmental ramp. Replay retains missing held-out targets in the denominator. The table counts unique day × seed targets with a raw sample between onset and deadline.

| Scenario | Day × seed blocks | Fault targets | Targets with a timely raw sample |
| --- | --- | --- | --- |
| single_drift | 48 | 48 | 46 |
| cohort_multi_drift | 48 | 144 | 142 |
| drift_plus_event | 48 | 48 | 46 |
| corrupted_ref_stress | 48 | 96 | 94 |

## Prefix qualification gate

### Unscreened diagnostic

The pooled qualification check on all 23 stations included the three hardware-defective stations identified by the screen. Gain status is **diagnostic**. The prefix supplied `n=9860`, `k1=1435`, `k2=1070`, `u1=1436/9861` and `u2=357/3287`. The exact normalized Ville LHS is `646239361/646250496` against the bound `1` (`646239361/9861` against `65536` in Q16). The tier gains are `(16384, 106389, 438256)` in Q16. One strong bet yields `18256` and two yield `140338` before clamping, against alarm capital `1572864`. The funded two-hit check failed.

### Commissioned thresholds and gains

The materiality-bounded threshold fit used shadow rings on four witness acquisition arms at the medium cap, with two null scenarios and the four empirical seed-31 traces. The fit froze temporal bins before collecting final local residuals. The live null pass used neutral Q16 gains of 0.5 at every tier.

| Bin | Residuals | q97.5 (m°C) | q99 (m°C) | Weak (m°C) | Strong (m°C) |
| --- | --- | --- | --- | --- | --- |
| temp_le15 | 6591 | 2147 | 2837 | 2100 | 2600 |
| temp_15_30 | 8930 | 2403 | 2718 | 2150 | 2650 |
| temp_gt30 | 1824 | 2393 | 2933 | 2350 | 2933 |
| loc_warmup | 8755 | 2474 | 2945 | 2200 | 2750 |
| loc_pair | 919 | 1708 | 2077 | 2150 | 2650 |

Gain status is **diagnostic**. The prefix supplied `n=9635`, `k1=721`, `k2=342`, `u1=361/4818` and `u2=343/9636`. The exact normalized Ville LHS is `39468419/39469056` against the bound `1` (`157873676/2409` against `65536` in Q16). The tier gains are `(16384, 191313, 1203907)` in Q16. One strong bet yields `50150` and two yield `971414` before clamping, against alarm capital `1572864`. The funded two-hit check failed. Held-out replay used this frozen diagnostic calibration. The gate uses pooled empirical prefix tails and `H=M=24`.

## Rosters and outside-footprint fallback

The 20 commissioned stations have the following SEP-7 sizes (20 stations with 3 peers). Every NEAR-9 roster has nine peers. When fewer than three usable SEP peers are available, the shared decoder searches the accepted gateway cache outside the target and its four nearest roster peers. This fallback adds zero radio bytes. The panel counters below record automatic use during held-out scoring. Dense counts include the four trace indexes per seed, as in the runs CSV.

| Station | SEP-7 size | NEAR-9 size | SEP-7 station IDs |
| --- | --- | --- | --- |
| 2 | 3 | 9 | 3, 11, 32 |
| 3 | 3 | 9 | 2, 11, 32 |
| 4 | 3 | 9 | 3, 11, 32 |
| 5 | 3 | 9 | 9, 15, 32 |
| 7 | 3 | 9 | 15, 9, 32 |
| 8 | 3 | 9 | 20, 11, 32 |
| 9 | 3 | 9 | 5, 15, 32 |
| 10 | 3 | 9 | 13, 15, 32 |
| 11 | 3 | 9 | 13, 15, 32 |
| 12 | 3 | 9 | 14, 9, 32 |
| 13 | 3 | 9 | 10, 8, 32 |
| 14 | 3 | 9 | 20, 11, 32 |
| 15 | 3 | 9 | 7, 9, 32 |
| 17 | 3 | 9 | 9, 15, 32 |
| 20 | 3 | 9 | 14, 9, 32 |
| 25 | 3 | 9 | 31, 4, 11 |
| 28 | 3 | 9 | 29, 4, 11 |
| 29 | 3 | 9 | 28, 4, 11 |
| 31 | 3 | 9 | 25, 4, 11 |
| 32 | 3 | 9 | 25, 4, 11 |

| Policy | Witness samples | Strict panel | Outside panel | Outside share |
| --- | --- | --- | --- | --- |
| Witness-Sched | 123,870 | 22,307 | 101,221 | 81.72% |
| Passive-Witness | 134,130 | 28,132 | 105,956 | 79.00% |
| Whittle-AoI | 124,109 | 24,988 | 98,703 | 79.53% |
| Correlated-AoI | 124,123 | 24,518 | 99,070 | 79.82% |
| Oracle-Dense-Ref | 1,306,368 | 464,152 | 811,148 | 62.09% |

## Radio audit and paired inference

Each budgeted policy received 12 TX, 216 bytes and 365.4 ms of AUX airtime per five-minute window (0.60 TX per station). Frame types, timestamps and wire sizes were used to recompute charges independently for every window. The observed maxima were 12 TX, 216 bytes and 365.4 ms.

The tables contain 174 Witness-Sched minus equal-cap baseline contrasts. Each of the 48 day × seed blocks averages four trace-regime differences. Bootstrap intervals use 5,000 resamples of those blocks, with a second interval over eight mean day clusters. The two-sided exact sign-flip tests use the same blocks and days. Holm adjustments are applied across all reported contrasts separately for each test. Paired latency differences are rounded to the nearest 100 ms before aggregation. [Paired effects CSV](sensorscope_paired_effects.csv)

<details>

<summary>Clean background paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | false_fault_rate | 0.00577257 (proportion) | [0.00299479, 0.00881076] | 1298618333/8796093022208 | 0.0103345 | [0.0015625, 0.0105035] | 3/64 | 1 |
| Passive-Witness | unresolved_rate | 0.0208984 (proportion) | [0.0173828, 0.0243929] | 15/70368744177664 | 2.64322e-11 | [0.0152121, 0.0265842] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.0268229 (proportion) | [0.0166667, 0.0375] | 5556897/1099511627776 | 0.000444749 | [0.0117188, 0.0447917] | 1/64 | 1 |
| Whittle-AoI | false_fault_rate | 0.00533854 (proportion) | [0.00208333, 0.00837674] | 6654066315/4398046511104 | 0.0907776 | [0.00110406, 0.00980903] | 13/128 | 1 |
| Whittle-AoI | unresolved_rate | -0.0198351 (proportion) | [-0.0376519, -0.00425239] | 1815083966213/70368744177664 | 1 | [-0.0657986, 0.0125027] | 67/128 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.0223958 (proportion) | [0.0114583, 0.0325521] | 146899791/2199023255552 | 0.00501017 | [0.0111979, 0.0351562] | 1/64 | 1 |
| Correlated-AoI | false_fault_rate | 0.00514323 (proportion) | [0.00190972, 0.00852865] | 62825303145/17592186044416 | 0.189274 | [0.000390625, 0.00974392] | 3/32 | 1 |
| Correlated-AoI | unresolved_rate | -0.0209201 (proportion) | [-0.0392388, -0.00358073] | 452888109691/17592186044416 | 1 | [-0.0692757, 0.0134549] | 65/128 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0213542 (proportion) | [0.0106771, 0.0320313] | 4491881285/17592186044416 | 0.0173627 | [0.00728516, 0.0354167] | 1/16 | 1 |
| Spatial-Kalman-Active | false_fault_rate | -0.215582 (proportion) | [-0.230969, -0.199847] | 1/140737488355328 | 1.23634e-12 | [-0.252801, -0.176671] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.018099 (proportion) | [-0.00366753, 0.0383464] | 14456441714705/140737488355328 | 1 | [-0.0370459, 0.0603082] | 71/128 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.616406 (proportion) | [-0.659896, -0.567969] | 1/140737488355328 | 1.23634e-12 | [-0.709121, -0.494518] | 1/128 | 1 |
| Dynamic-PCA | false_fault_rate | -0.245378 (proportion) | [-0.261024, -0.228404] | 1/140737488355328 | 1.23634e-12 | [-0.282165, -0.201714] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.0552083 (proportion) | [0.0474392, 0.0627615] | 1/140737488355328 | 1.23634e-12 | [0.0383225, 0.0725054] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.707031 (proportion) | [-0.738281, -0.675] | 1/140737488355328 | 1.23634e-12 | [-0.780742, -0.627344] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | false_fault_rate | -0.0856988 (proportion) | [-0.095465, -0.0762147] | 1/140737488355328 | 1.23634e-12 | [-0.109571, -0.0637147] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.0557943 (proportion) | [0.0482205, 0.0631299] | 1/140737488355328 | 1.23634e-12 | [0.0393441, 0.0728543] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.427083 (proportion) | [-0.473177, -0.38099] | 1/140737488355328 | 1.23634e-12 | [-0.526823, -0.314583] | 1/128 | 1 |

</details>

<details>

<summary>Single drift paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | timely_fault_recall | 0.0729167 (proportion) | [-0.00520833, 0.151042] | 1650643/16777216 | 1 | [-0.0208333, 0.177083] | 35/128 | 1 |
| Passive-Witness | unresolved_fault_rate | -0.09375 (proportion) | [-0.171875, -0.0207031] | 261917/8388608 | 1 | [-0.203125, -0.00520833] | 1/8 | 1 |
| Passive-Witness | unresolved_rate | 0.0225911 (proportion) | [0.0189019, 0.0265191] | 1/35184372088832 | 3.58114e-12 | [0.0168403, 0.0285156] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.0233004 (proportion) | [0.0126096, 0.0353618] | 91045481/2199023255552 | 0.00318801 | [0.00657895, 0.0402961] | 3/64 | 1 |
| Passive-Witness | deadline_censored_latency_min | -0.799913 (min) | [-1.48524, -0.153646] | 12398049/536870912 | 0.94682 | [-1.7392, 0.0513889] | 11/64 | 1 |
| Whittle-AoI | timely_fault_recall | 0.145833 (proportion) | [0.0677083, 0.223958] | 4711/4194304 | 0.070761 | [0.0885417, 0.203125] | 1/128 | 1 |
| Whittle-AoI | unresolved_fault_rate | -0.135417 (proportion) | [-0.213542, -0.0572917] | 72755/33554432 | 0.121423 | [-0.197917, -0.078125] | 1/128 | 1 |
| Whittle-AoI | unresolved_rate | -0.0144748 (proportion) | [-0.0324007, 0.00160645] | 3690416963325/35184372088832 | 1 | [-0.0597873, 0.0180561] | 91/128 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.0161732 (proportion) | [0.0035636, 0.0285088] | 4723628661/274877906944 | 0.790485 | [-0.00137061, 0.0323465] | 9/64 | 1 |
| Whittle-AoI | deadline_censored_latency_min | -1.28559 (min) | [-2.03168, -0.572027] | 3087357/2147483648 | 0.0876974 | [-2.16406, -0.472222] | 1/64 | 1 |
| Correlated-AoI | timely_fault_recall | 0.145833 (proportion) | [0.0625, 0.229167] | 983/524288 | 0.110041 | [0.0572917, 0.239583] | 1/32 | 1 |
| Correlated-AoI | unresolved_fault_rate | -0.135417 (proportion) | [-0.21875, -0.0520833] | 20797/4194304 | 0.257836 | [-0.239583, -0.0416667] | 1/16 | 1 |
| Correlated-AoI | unresolved_rate | -0.0157769 (proportion) | [-0.0337055, 0.000847982] | 3184069868715/35184372088832 | 1 | [-0.062545, 0.0191216] | 83/128 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0233004 (proportion) | [0.0104167, 0.0375548] | 4637514027/4398046511104 | 0.0674847 | [0.00273438, 0.0441338] | 9/128 | 1 |
| Correlated-AoI | deadline_censored_latency_min | -1.30512 (min) | [-2.1311, -0.487348] | 849135/268435456 | 0.170817 | [-2.39019, -0.225694] | 3/32 | 1 |
| Spatial-Kalman-Active | timely_fault_recall | -0.296875 (proportion) | [-0.416667, -0.171875] | 1861797/34359738368 | 0.00411809 | [-0.432292, -0.177083] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_fault_rate | 0.354167 (proportion) | [0.244792, 0.46875] | 8283/34359738368 | 2.38656e-05 | [0.21875, 0.505208] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.025803 (proportion) | [0.00401476, 0.0455078] | 2895702892505/140737488355328 | 0.864159 | [-0.0291249, 0.0679281] | 3/8 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.61568 (proportion) | [-0.658991, -0.566612] | 1/140737488355328 | 1.23634e-12 | [-0.703954, -0.495607] | 1/128 | 1 |
| Spatial-Kalman-Active | deadline_censored_latency_min | 3.65668 (min) | [2.24563, 4.98708] | 84584443/8796093022208 | 0.000836604 | [2.51215, 4.83507] | 1/128 | 1 |
| Dynamic-PCA | timely_fault_recall | -0.109375 (proportion) | [-0.25, 0.0416667] | 1463790817/8589934592 | 1 | [-0.28125, 0.0574219] | 39/128 | 1 |
| Dynamic-PCA | unresolved_fault_rate | 0.375 (proportion) | [0.265625, 0.479167] | 371/17179869184 | 2.31067e-06 | [0.260417, 0.5] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.0599175 (proportion) | [0.0524306, 0.0677311] | 1/140737488355328 | 1.23634e-12 | [0.0429688, 0.0767377] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.712445 (proportion) | [-0.742325, -0.681469] | 1/140737488355328 | 1.23634e-12 | [-0.779064, -0.64364] | 1/128 | 1 |
| Dynamic-PCA | deadline_censored_latency_min | 1.40365 (min) | [-0.18406, 2.98396] | 51530121791/549755813888 | 1 | [0.143641, 2.5596] | 11/128 | 1 |
| Adaptive-Conformal-AgeBlind | timely_fault_recall | -0.40625 (proportion) | [-0.510417, -0.302083] | 267/34359738368 | 8.39238e-07 | [-0.515625, -0.302083] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_fault_rate | 0.375 (proportion) | [0.265625, 0.479167] | 371/17179869184 | 2.31067e-06 | [0.260417, 0.5] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.0605469 (proportion) | [0.0529074, 0.0683181] | 1/140737488355328 | 1.23634e-12 | [0.0436198, 0.0775391] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.435581 (proportion) | [-0.480263, -0.391447] | 1/140737488355328 | 1.23634e-12 | [-0.535088, -0.323732] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | deadline_censored_latency_min | 4.78863 (min) | [3.64236, 5.88978] | 3603/2199023255552 | 1.81868e-07 | [4.3246, 5.26606] | 1/128 | 1 |

</details>

<details>

<summary>Cohort drift paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | timely_fault_recall | 0.0138889 (proportion) | [-0.0277778, 0.0538194] | 39315415197/68719476736 | 1 | [-0.03125, 0.0555556] | 39/64 | 1 |
| Passive-Witness | unresolved_fault_rate | 0.00520833 (proportion) | [-0.0399306, 0.0503472] | 30308750007/34359738368 | 1 | [-0.0416667, 0.0538194] | 115/128 | 1 |
| Passive-Witness | unresolved_rate | 0.0271701 (proportion) | [0.0234809, 0.0309684] | 1/70368744177664 | 1.87583e-12 | [0.0225043, 0.0317714] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.0306373 (proportion) | [0.0193015, 0.0425858] | 5076637/2199023255552 | 0.000214699 | [0.013174, 0.0536152] | 1/64 | 1 |
| Passive-Witness | deadline_censored_latency_min | -0.204141 (min) | [-0.507069, 0.0912578] | 51111672961/274877906944 | 1 | [-0.519425, 0.12039] | 33/128 | 1 |
| Whittle-AoI | timely_fault_recall | 0.09375 (proportion) | [0.0538194, 0.137153] | 18674421/274877906944 | 0.00502735 | [0.046875, 0.151042] | 1/128 | 1 |
| Whittle-AoI | unresolved_fault_rate | -0.0434028 (proportion) | [-0.0868056, -2.81893e-19] | 1127651309/17179869184 | 1 | [-0.0920139, 0.00173611] | 11/64 | 1 |
| Whittle-AoI | unresolved_rate | -0.00729167 (proportion) | [-0.022678, 0.0065332] | 24799219974579/70368744177664 | 1 | [-0.0465761, 0.022092] | 53/64 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.020527 (proportion) | [0.00919118, 0.0318627] | 2215179/2147483648 | 0.067049 | [0.00765931, 0.0404412] | 1/64 | 1 |
| Whittle-AoI | deadline_censored_latency_min | -0.638759 (min) | [-0.974578, -0.318838] | 4263195627/17592186044416 | 0.0167211 | [-0.961456, -0.402656] | 1/128 | 1 |
| Correlated-AoI | timely_fault_recall | 0.0798611 (proportion) | [0.0329861, 0.125] | 4101405047/2199023255552 | 0.110041 | [0.0347222, 0.137153] | 1/128 | 1 |
| Correlated-AoI | unresolved_fault_rate | -0.0381944 (proportion) | [-0.0833333, 0.00520833] | 4068140095/34359738368 | 1 | [-0.0902778, 4.34028e-05] | 7/32 | 1 |
| Correlated-AoI | unresolved_rate | -0.00850694 (proportion) | [-0.0248703, 0.00594672] | 20993006696041/70368744177664 | 1 | [-0.04898, 0.0222456] | 27/32 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0208333 (proportion) | [0.00949755, 0.0330882] | 20722009/17179869184 | 0.0747831 | [0.00765931, 0.0422794] | 1/128 | 1 |
| Correlated-AoI | deadline_censored_latency_min | -0.512882 (min) | [-0.847669, -0.156648] | 242219878067/35184372088832 | 0.351099 | [-0.811903, -0.246528] | 1/64 | 1 |
| Spatial-Kalman-Active | timely_fault_recall | -0.336806 (proportion) | [-0.409722, -0.267361] | 1731/17592186044416 | 1.12171e-08 | [-0.381944, -0.293403] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_fault_rate | 0.463542 (proportion) | [0.413194, 0.513889] | 1/140737488355328 | 1.23634e-12 | [0.411458, 0.519097] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.0442708 (proportion) | [0.0254557, 0.0610683] | 1382845357/35184372088832 | 0.00306562 | [-0.00289008, 0.0818848] | 7/64 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.614583 (proportion) | [-0.654412, -0.57261] | 1/140737488355328 | 1.23634e-12 | [-0.698223, -0.509475] | 1/128 | 1 |
| Spatial-Kalman-Active | deadline_censored_latency_min | 3.91075 (min) | [3.21735, 4.60533] | 133/70368744177664 | 2.21135e-10 | [3.57771, 4.20882] | 1/128 | 1 |
| Dynamic-PCA | timely_fault_recall | -0.236111 (proportion) | [-0.315972, -0.15625] | 1708255/2199023255552 | 7.37983e-05 | [-0.315972, -0.161458] | 1/128 | 1 |
| Dynamic-PCA | unresolved_fault_rate | 0.467014 (proportion) | [0.421875, 0.513889] | 1/140737488355328 | 1.23634e-12 | [0.430556, 0.505208] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.072895 (proportion) | [0.0657335, 0.0802734] | 1/140737488355328 | 1.23634e-12 | [0.0573134, 0.0882633] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.707721 (proportion) | [-0.741728, -0.674326] | 1/140737488355328 | 1.23634e-12 | [-0.780637, -0.633578] | 1/128 | 1 |
| Dynamic-PCA | deadline_censored_latency_min | 2.8027 (min) | [2.05639, 3.54299] | 370111/140737488355328 | 2.89278e-07 | [2.16003, 3.4837] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | timely_fault_recall | -0.444444 (proportion) | [-0.506944, -0.380208] | 1/70368744177664 | 1.87583e-12 | [-0.494792, -0.397569] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_fault_rate | 0.473958 (proportion) | [0.428819, 0.520833] | 1/140737488355328 | 1.23634e-12 | [0.4375, 0.510417] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.073763 (proportion) | [0.0665359, 0.0808377] | 1/140737488355328 | 1.23634e-12 | [0.0588102, 0.0886502] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.441176 (proportion) | [-0.485302, -0.394914] | 1/140737488355328 | 1.23634e-12 | [-0.53462, -0.33701] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | deadline_censored_latency_min | 5.14994 (min) | [4.48632, 5.79698] | 1/70368744177664 | 1.87583e-12 | [4.61078, 5.80898] | 1/128 | 1 |

</details>

<details>

<summary>Common ramp paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | physical_event_recall | -0.0247396 (proportion) | [-0.0367188, -0.0127604] | 4801293/34359738368 | 0.00992126 | [-0.0359375, -0.0145833] | 1/128 | 1 |
| Passive-Witness | event_false_fault_rate | 0.0184896 (proportion) | [0.0104167, 0.0270833] | 2502193/137438953472 | 0.00149288 | [0.0119792, 0.0270833] | 1/128 | 1 |
| Passive-Witness | unresolved_rate | 0.0296441 (proportion) | [0.0253472, 0.0342665] | 1/70368744177664 | 1.87583e-12 | [0.0233507, 0.035612] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.0356771 (proportion) | [0.0213477, 0.0502604] | 253750291/17592186044416 | 0.00120302 | [0.0182292, 0.0580729] | 1/128 | 1 |
| Whittle-AoI | physical_event_recall | -0.0119792 (proportion) | [-0.0278646, 0.0046875] | 23367514101/137438953472 | 1 | [-0.0390625, 0.0229167] | 65/128 | 1 |
| Whittle-AoI | event_false_fault_rate | 0.0216146 (proportion) | [0.0125, 0.03125] | 28679/1073741824 | 0.00213675 | [0.0119792, 0.0328125] | 1/128 | 1 |
| Whittle-AoI | unresolved_rate | 0.00670573 (proportion) | [-0.00397135, 0.0162326] | 7527565288637/35184372088832 | 1 | [-0.0157335, 0.0270199] | 79/128 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.0450521 (proportion) | [0.0294271, 0.0611979] | 17257311/17592186044416 | 9.22107e-05 | [0.0276042, 0.0619792] | 1/64 | 1 |
| Correlated-AoI | physical_event_recall | -0.0078125 (proportion) | [-0.0255208, 0.0114648] | 981545487291/2199023255552 | 1 | [-0.0307292, 0.0244857] | 83/128 | 1 |
| Correlated-AoI | event_false_fault_rate | 0.0190104 (proportion) | [0.00989583, 0.0276042] | 8797869/68719476736 | 0.00921786 | [0.0101563, 0.0289062] | 1/64 | 1 |
| Correlated-AoI | unresolved_rate | 0.00288628 (proportion) | [-0.00800781, 0.0133247] | 21395359021065/35184372088832 | 1 | [-0.0230908, 0.0246099] | 107/128 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0388021 (proportion) | [0.0252604, 0.0528646] | 44501409/17592186044416 | 0.000232724 | [0.0195312, 0.0575586] | 1/64 | 1 |
| Spatial-Kalman-Active | physical_event_recall | 0.127604 (proportion) | [0.0992188, 0.153125] | 81479/140737488355328 | 6.54206e-08 | [0.0695247, 0.172917] | 1/64 | 1 |
| Spatial-Kalman-Active | event_false_fault_rate | -0.548438 (proportion) | [-0.575521, -0.522396] | 1/140737488355328 | 1.23634e-12 | [-0.603906, -0.489837] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.0701823 (proportion) | [0.0557503, 0.08405] | 8477/140737488355328 | 6.92676e-09 | [0.0371745, 0.100828] | 1/64 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.727083 (proportion) | [-0.752865, -0.699993] | 1/140737488355328 | 1.23634e-12 | [-0.782813, -0.673698] | 1/128 | 1 |
| Dynamic-PCA | physical_event_recall | 0.090625 (proportion) | [0.0591146, 0.123177] | 15967211/4398046511104 | 0.000326747 | [0.020306, 0.157812] | 5/128 | 1 |
| Dynamic-PCA | event_false_fault_rate | -0.532292 (proportion) | [-0.559635, -0.504427] | 1/140737488355328 | 1.23634e-12 | [-0.584896, -0.48151] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.0872613 (proportion) | [0.0777127, 0.097028] | 1/140737488355328 | 1.23634e-12 | [0.0645383, 0.108138] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.723177 (proportion) | [-0.752083, -0.6914] | 1/140737488355328 | 1.23634e-12 | [-0.785677, -0.65] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | physical_event_recall | 0.128125 (proportion) | [0.106771, 0.14974] | 37/70368744177664 | 6.41478e-11 | [0.0901042, 0.164844] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | event_false_fault_rate | -0.309375 (proportion) | [-0.332031, -0.286719] | 1/140737488355328 | 1.23634e-12 | [-0.355469, -0.264583] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.087934 (proportion) | [0.0777762, 0.0975043] | 1/140737488355328 | 1.23634e-12 | [0.0652995, 0.109593] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.535417 (proportion) | [-0.569271, -0.500521] | 1/140737488355328 | 1.23634e-12 | [-0.602344, -0.450254] | 1/128 | 1 |

</details>

<details>

<summary>Drift + event paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | timely_fault_recall | 0.046875 (proportion) | [-0.00520833, 0.104167] | 283/2048 | 1 | [-0.015625, 0.109375] | 9/32 | 1 |
| Passive-Witness | physical_event_recall | -0.0325521 (proportion) | [-0.0429688, -0.0223958] | 788185/4398046511104 | 1.79213e-05 | [-0.0453125, -0.0197917] | 1/128 | 1 |
| Passive-Witness | event_false_fault_rate | 0.0186404 (proportion) | [0.0109649, 0.026864] | 236325/8589934592 | 0.00217344 | [0.0109649, 0.0265968] | 1/128 | 1 |
| Passive-Witness | unresolved_fault_rate | -0.0520833 (proportion) | [-0.114583, 0.0104167] | 599/4096 | 1 | [-0.119792, 0.0260417] | 5/16 | 1 |
| Passive-Witness | unresolved_rate | 0.0328342 (proportion) | [0.0282335, 0.0375222] | 1/35184372088832 | 3.58114e-12 | [0.0264106, 0.0382813] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.0435855 (proportion) | [0.026864, 0.0614035] | 3836583/1099511627776 | 0.000317531 | [0.0219298, 0.0663377] | 1/128 | 1 |
| Passive-Witness | deadline_censored_latency_min | -0.504774 (min) | [-0.929264, -0.112402] | 5071/262144 | 0.842889 | [-0.911469, -0.10459] | 5/64 | 1 |
| Whittle-AoI | timely_fault_recall | 0.0520833 (proportion) | [-0.0104167, 0.114583] | 161/1024 | 1 | [-0.0104167, 0.104167] | 1/4 | 1 |
| Whittle-AoI | physical_event_recall | -0.0221354 (proportion) | [-0.039069, -0.00468099] | 337006053415/17592186044416 | 0.842889 | [-0.0445312, 0.00755859] | 23/128 | 1 |
| Whittle-AoI | event_false_fault_rate | 0.0169956 (proportion) | [0.00822368, 0.0263158] | 2257177/4294967296 | 0.0352112 | [0.00712719, 0.0276864] | 1/64 | 1 |
| Whittle-AoI | unresolved_fault_rate | -0.0260417 (proportion) | [-0.0886719, 0.0364583] | 8815/16384 | 1 | [-0.0885417, 0.03125] | 9/16 | 1 |
| Whittle-AoI | unresolved_rate | 0.0131727 (proportion) | [0.00290744, 0.0230263] | 1868189242153/140737488355328 | 0.637166 | [-0.00963542, 0.0323134] | 35/128 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.0498904 (proportion) | [0.0350877, 0.0652412] | 85151/549755813888 | 1.56438e-05 | [0.0326206, 0.0666118] | 1/128 | 1 |
| Whittle-AoI | deadline_censored_latency_min | -0.457465 (min) | [-0.955295, 0.00874566] | 38925/524288 | 1 | [-0.946181, 0.0225694] | 21/128 | 1 |
| Correlated-AoI | timely_fault_recall | 0.0208333 (proportion) | [-0.046875, 0.0833333] | 10399/16384 | 1 | [-0.046875, 0.0885417] | 87/128 | 1 |
| Correlated-AoI | physical_event_recall | -0.0226562 (proportion) | [-0.0390625, -0.00598958] | 97016730303/8796093022208 | 0.551476 | [-0.0460938, 0.00547526] | 19/128 | 1 |
| Correlated-AoI | event_false_fault_rate | 0.0158991 (proportion) | [0.00794956, 0.0241228] | 152359571/274877906944 | 0.0365825 | [0.00520833, 0.0260417] | 7/128 | 1 |
| Correlated-AoI | unresolved_fault_rate | -0.0208333 (proportion) | [-0.0885417, 0.0520833] | 21983/32768 | 1 | [-0.09375, 0.046875] | 89/128 | 1 |
| Correlated-AoI | unresolved_rate | 0.00885417 (proportion) | [-0.0024094, 0.0188808] | 16777389610349/140737488355328 | 1 | [-0.0162983, 0.0302561] | 1/2 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0422149 (proportion) | [0.0279605, 0.0561952] | 1694197/4398046511104 | 3.73659e-05 | [0.0276796, 0.0553728] | 1/128 | 1 |
| Correlated-AoI | deadline_censored_latency_min | -0.0881076 (min) | [-0.641949, 0.491786] | 403005/524288 | 1 | [-0.759581, 0.559527] | 13/16 | 1 |
| Spatial-Kalman-Active | timely_fault_recall | -0.3125 (proportion) | [-0.432292, -0.197917] | 2697/268435456 | 0.000854004 | [-0.385417, -0.223958] | 1/128 | 1 |
| Spatial-Kalman-Active | physical_event_recall | 0.113542 (proportion) | [0.0882812, 0.136979] | 75057/70368744177664 | 1.19462e-07 | [0.0528646, 0.158861] | 1/64 | 1 |
| Spatial-Kalman-Active | event_false_fault_rate | -0.54989 (proportion) | [-0.57511, -0.523849] | 1/140737488355328 | 1.23634e-12 | [-0.602803, -0.492873] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_fault_rate | 0.390625 (proportion) | [0.28125, 0.5] | 65/2147483648 | 3.17814e-06 | [0.333333, 0.442708] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.0786892 (proportion) | [0.0654297, 0.0922971] | 53/140737488355328 | 4.63203e-11 | [0.0463542, 0.108053] | 1/128 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.727522 (proportion) | [-0.753564, -0.701754] | 1/140737488355328 | 1.23634e-12 | [-0.779886, -0.677351] | 1/128 | 1 |
| Spatial-Kalman-Active | deadline_censored_latency_min | 3.38715 (min) | [2.05816, 4.69492] | 337947/34359738368 | 0.000845857 | [2.36024, 4.37815] | 1/128 | 1 |
| Dynamic-PCA | timely_fault_recall | -0.171875 (proportion) | [-0.307292, -0.0416667] | 18191/1048576 | 0.790485 | [-0.255208, -0.0729167] | 1/32 | 1 |
| Dynamic-PCA | physical_event_recall | 0.0778646 (proportion) | [0.0458333, 0.107292] | 348177433/17592186044416 | 0.00160312 | [0.00755208, 0.144792] | 5/64 | 1 |
| Dynamic-PCA | event_false_fault_rate | -0.534265 (proportion) | [-0.560307, -0.50795] | 1/140737488355328 | 1.23634e-12 | [-0.580044, -0.489035] | 1/128 | 1 |
| Dynamic-PCA | unresolved_fault_rate | 0.380208 (proportion) | [0.265625, 0.489583] | 53/536870912 | 1.01682e-05 | [0.322917, 0.4375] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.093533 (proportion) | [0.0838965, 0.103147] | 1/140737488355328 | 1.23634e-12 | [0.0702007, 0.11365] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.72807 (proportion) | [-0.75795, -0.694627] | 1/140737488355328 | 1.23634e-12 | [-0.78591, -0.652954] | 1/128 | 1 |
| Dynamic-PCA | deadline_censored_latency_min | 1.85634 (min) | [0.483941, 3.25484] | 27911139/2147483648 | 0.63686 | [0.574653, 2.92346] | 1/32 | 1 |
| Adaptive-Conformal-AgeBlind | timely_fault_recall | -0.380208 (proportion) | [-0.494792, -0.260417] | 1393/4294967296 | 3.17846e-05 | [-0.442708, -0.317708] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | physical_event_recall | 0.113802 (proportion) | [0.0932292, 0.134121] | 49/35184372088832 | 1.64334e-10 | [0.0781185, 0.144792] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | event_false_fault_rate | -0.326206 (proportion) | [-0.347588, -0.303728] | 1/140737488355328 | 1.23634e-12 | [-0.36239, -0.29057] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_fault_rate | 0.380208 (proportion) | [0.270833, 0.494792] | 53/536870912 | 1.01682e-05 | [0.322917, 0.4375] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.0942057 (proportion) | [0.0843528, 0.104058] | 1/140737488355328 | 1.23634e-12 | [0.0713287, 0.11402] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.547697 (proportion) | [-0.579502, -0.514254] | 1/140737488355328 | 1.23634e-12 | [-0.601432, -0.472039] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | deadline_censored_latency_min | 4.32205 (min) | [3.00161, 5.66451] | 1181/17179869184 | 7.1493e-06 | [3.38931, 5.29178] | 1/128 | 1 |

</details>

<details>

<summary>Corrupt reference paired contrasts</summary>

| Baseline | Metric | Paired difference (unit) | Block bootstrap 95% CI | Exact block p | Block Holm p | Day bootstrap 95% CI | Exact day p | Day Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Passive-Witness | timely_fault_recall | 0.0338542 (proportion) | [-0.015625, 0.0807292] | 27633823/134217728 | 1 | [-0.0234375, 0.0911458] | 11/32 | 1 |
| Passive-Witness | unresolved_fault_rate | -0.0364583 (proportion) | [-0.0859375, 0.015625] | 1726225793/8589934592 | 1 | [-0.104167, 0.0286458] | 3/8 | 1 |
| Passive-Witness | unresolved_rate | 0.0228082 (proportion) | [0.0198134, 0.0258686] | 3/140737488355328 | 2.70717e-12 | [0.0186632, 0.0259549] | 1/128 | 1 |
| Passive-Witness | first_latch_session_risk | 0.021412 (proportion) | [0.0133102, 0.0298032] | 7873419/549755813888 | 0.00120302 | [0.00665509, 0.037623] | 1/32 | 1 |
| Passive-Witness | deadline_censored_latency_min | -0.361545 (min) | [-0.800146, 0.0833876] | 1033514265/8589934592 | 1 | [-0.887804, 0.153526] | 29/128 | 1 |
| Whittle-AoI | timely_fault_recall | 0.0807292 (proportion) | [0.0130208, 0.148438] | 514210067/17179869184 | 1 | [0.00520833, 0.164062] | 3/32 | 1 |
| Whittle-AoI | unresolved_fault_rate | -0.0598958 (proportion) | [-0.117188, -0.00520833] | 219102189/4294967296 | 1 | [-0.0989583, -0.0260417] | 1/64 | 1 |
| Whittle-AoI | unresolved_rate | -0.0126302 (proportion) | [-0.0282769, 0.00125977] | 15318495912273/140737488355328 | 1 | [-0.0533637, 0.0172526] | 43/64 | 1 |
| Whittle-AoI | first_latch_session_risk | 0.0190972 (proportion) | [0.00752315, 0.0309606] | 191124277/68719476736 | 0.152967 | [-0.000289352, 0.0408058] | 17/128 | 1 |
| Whittle-AoI | deadline_censored_latency_min | -0.729384 (min) | [-1.39372, -0.0817817] | 4620240105/137438953472 | 1 | [-1.63793, 0.187939] | 13/64 | 1 |
| Correlated-AoI | timely_fault_recall | 0.0677083 (proportion) | [0.00520833, 0.127604] | 182650225/4294967296 | 1 | [-1.73472e-18, 0.132812] | 7/64 | 1 |
| Correlated-AoI | unresolved_fault_rate | -0.0390625 (proportion) | [-0.0963542, 0.015625] | 7444862501/34359738368 | 1 | [-0.104167, 0.0234375] | 21/64 | 1 |
| Correlated-AoI | unresolved_rate | -0.0137153 (proportion) | [-0.0297743, 0.000390625] | 12542953938883/140737488355328 | 1 | [-0.0541455, 0.0166477] | 81/128 | 1 |
| Correlated-AoI | first_latch_session_risk | 0.0150463 (proportion) | [0.00347222, 0.0266276] | 36588047881/2199023255552 | 0.782001 | [0, 0.0318287] | 9/64 | 1 |
| Correlated-AoI | deadline_censored_latency_min | -0.613281 (min) | [-1.2136, -0.0316623] | 27376043405/549755813888 | 1 | [-1.28689, 0.0427572] | 19/128 | 1 |
| Spatial-Kalman-Active | timely_fault_recall | -0.265625 (proportion) | [-0.348958, -0.179688] | 511439/1099511627776 | 4.46545e-05 | [-0.325521, -0.205729] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_fault_rate | 0.403646 (proportion) | [0.333333, 0.479167] | 21/8796093022208 | 2.76941e-10 | [0.341146, 0.466146] | 1/128 | 1 |
| Spatial-Kalman-Active | unresolved_rate | 0.0326172 (proportion) | [0.0128673, 0.0501959] | 267658475949/140737488355328 | 0.110041 | [-0.0183377, 0.0722439] | 7/32 | 1 |
| Spatial-Kalman-Active | first_latch_session_risk | -0.626157 (proportion) | [-0.66841, -0.581019] | 1/140737488355328 | 1.23634e-12 | [-0.708912, -0.512731] | 1/128 | 1 |
| Spatial-Kalman-Active | deadline_censored_latency_min | 3.25846 (min) | [2.36042, 4.17947] | 91629/17592186044416 | 5.67727e-07 | [2.6208, 3.81511] | 1/128 | 1 |
| Dynamic-PCA | timely_fault_recall | -0.208333 (proportion) | [-0.299479, -0.114518] | 30348713/274877906944 | 0.00805978 | [-0.273438, -0.143229] | 1/128 | 1 |
| Dynamic-PCA | unresolved_fault_rate | 0.414062 (proportion) | [0.341146, 0.486979] | 1/1099511627776 | 1.09139e-10 | [0.367188, 0.458333] | 1/128 | 1 |
| Dynamic-PCA | unresolved_rate | 0.0634766 (proportion) | [0.0567703, 0.0700304] | 1/140737488355328 | 1.23634e-12 | [0.0487625, 0.0777778] | 1/128 | 1 |
| Dynamic-PCA | first_latch_session_risk | -0.719039 (proportion) | [-0.748264, -0.687789] | 1/140737488355328 | 1.23634e-12 | [-0.787905, -0.650456] | 1/128 | 1 |
| Dynamic-PCA | deadline_censored_latency_min | 2.44401 (min) | [1.5611, 3.35961] | 80157191/17592186044416 | 0.00040552 | [1.94528, 2.94533] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | timely_fault_recall | -0.471354 (proportion) | [-0.546875, -0.390625] | 3/4398046511104 | 8.25366e-11 | [-0.533854, -0.414062] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_fault_rate | 0.416667 (proportion) | [0.346354, 0.486979] | 1/1099511627776 | 1.09139e-10 | [0.369792, 0.460938] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | unresolved_rate | 0.0641927 (proportion) | [0.0578342, 0.0707248] | 1/140737488355328 | 1.23634e-12 | [0.0497173, 0.0776042] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | first_latch_session_risk | -0.449942 (proportion) | [-0.493063, -0.406829] | 1/140737488355328 | 1.23634e-12 | [-0.546882, -0.341146] | 1/128 | 1 |
| Adaptive-Conformal-AgeBlind | deadline_censored_latency_min | 5.66536 (min) | [4.7921, 6.53801] | 1/70368744177664 | 1.87583e-12 | [4.8572, 6.57231] | 1/128 | 1 |

</details>

## Held-out results by scenario

[Policy and scenario summary CSV](sensorscope_summary.csv) · [All replay rows CSV](sensorscope_runs.csv) · [Calibration and benchmark JSON](sensorscope_calibration.json)

### Clean background

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | — | — | 2.50% | 68.08% | — | — | 8.78% | — | 416.6 |
| Passive-Witness | 192 | — | — | 1.92% | 65.99% | — | — | 6.09% | — | 417.0 |
| Whittle-AoI | 192 | — | — | 1.96% | 70.06% | — | — | 6.54% | — | 431.0 |
| Correlated-AoI | 192 | — | — | 1.98% | 70.17% | — | — | 6.64% | — | 431.0 |
| Spatial-Kalman-Active | 192 | — | — | 24.06% | 66.27% | — | — | 70.42% | — | 430.9 |
| Dynamic-PCA | 192 | — | — | 27.04% | 62.55% | — | — | 79.48% | — | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | — | — | 11.07% | 62.50% | — | — | 51.48% | — | 417.0 |
| Oracle-Dense-Ref | 192 | — | — | 16.51% | 4.64% | — | — | 22.50% | — | 0.0 |

### Single drift

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | 37.50% | 58.33% | 3.07% | 68.78% | — | — | 8.36% | 11.56 | 416.6 |
| Passive-Witness | 192 | 30.21% | 67.71% | 2.41% | 66.52% | — | — | 6.03% | 12.36 | 417.0 |
| Whittle-AoI | 192 | 22.92% | 71.88% | 2.50% | 70.23% | — | — | 6.74% | 12.85 | 431.0 |
| Correlated-AoI | 192 | 22.92% | 71.88% | 2.36% | 70.36% | — | — | 6.03% | 12.87 | 431.0 |
| Spatial-Kalman-Active | 192 | 67.19% | 22.92% | 23.94% | 66.20% | — | — | 69.93% | 7.91 | 431.0 |
| Dynamic-PCA | 192 | 48.44% | 20.83% | 26.77% | 62.79% | — | — | 79.61% | 10.16 | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | 78.12% | 20.83% | 11.12% | 62.72% | — | — | 51.92% | 6.78 | 417.0 |
| Oracle-Dense-Ref | 192 | 95.83% | 4.17% | 18.18% | 4.44% | — | — | 22.26% | 3.85 | 0.0 |

### Cohort drift

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | 24.31% | 70.14% | 4.30% | 70.19% | — | — | 8.76% | 13.28 | 417.0 |
| Passive-Witness | 192 | 22.92% | 69.62% | 3.72% | 67.47% | — | — | 5.70% | 13.48 | 417.0 |
| Whittle-AoI | 192 | 14.93% | 74.48% | 3.37% | 70.92% | — | — | 6.71% | 13.92 | 431.0 |
| Correlated-AoI | 192 | 16.32% | 73.96% | 3.44% | 71.04% | — | — | 6.68% | 13.79 | 431.0 |
| Spatial-Kalman-Active | 192 | 57.99% | 23.78% | 23.37% | 65.76% | — | — | 70.22% | 9.37 | 430.9 |
| Dynamic-PCA | 192 | 47.92% | 23.44% | 26.22% | 62.90% | — | — | 79.53% | 10.48 | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | 68.75% | 22.74% | 11.69% | 62.81% | — | — | 52.88% | 8.13 | 417.0 |
| Oracle-Dense-Ref | 192 | 98.61% | 1.39% | 21.74% | 4.29% | — | — | 21.81% | 3.53 | 0.0 |

### Common ramp

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | — | — | 3.39% | 68.74% | 47.47% | 5.52% | 15.00% | — | 417.3 |
| Passive-Witness | 192 | — | — | 2.72% | 65.77% | 49.95% | 3.67% | 11.43% | — | 417.0 |
| Whittle-AoI | 192 | — | — | 2.55% | 68.07% | 48.67% | 3.36% | 10.49% | — | 430.9 |
| Correlated-AoI | 192 | — | — | 2.62% | 68.45% | 48.26% | 3.62% | 11.12% | — | 430.9 |
| Spatial-Kalman-Active | 192 | — | — | 30.06% | 61.72% | 34.71% | 60.36% | 87.71% | — | 430.9 |
| Dynamic-PCA | 192 | — | — | 30.07% | 60.01% | 38.41% | 58.75% | 87.32% | — | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | — | — | 15.31% | 59.95% | 34.66% | 36.46% | 68.54% | — | 417.0 |
| Oracle-Dense-Ref | 192 | — | — | 14.84% | 3.66% | 94.79% | 20.00% | 20.42% | — | 0.0 |

### Drift + event

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | 20.83% | 75.52% | 3.86% | 69.57% | 46.22% | 5.02% | 14.86% | 13.25 | 417.4 |
| Passive-Witness | 192 | 16.15% | 80.73% | 3.13% | 66.28% | 49.48% | 3.15% | 10.50% | 13.76 | 417.0 |
| Whittle-AoI | 192 | 15.62% | 78.12% | 2.99% | 68.25% | 48.44% | 3.32% | 9.87% | 13.71 | 430.9 |
| Correlated-AoI | 192 | 18.75% | 77.60% | 3.15% | 68.68% | 48.49% | 3.43% | 10.64% | 13.34 | 430.9 |
| Spatial-Kalman-Active | 192 | 52.08% | 36.46% | 29.87% | 61.70% | 34.87% | 60.01% | 87.61% | 9.86 | 430.9 |
| Dynamic-PCA | 192 | 38.02% | 37.50% | 29.89% | 60.21% | 38.44% | 58.44% | 87.66% | 11.39 | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | 58.85% | 37.50% | 15.48% | 60.15% | 34.84% | 37.64% | 69.63% | 8.93 | 417.0 |
| Oracle-Dense-Ref | 192 | 95.83% | 4.17% | 17.05% | 3.75% | 94.79% | 20.50% | 21.49% | 3.68 | 0.0 |

### Corrupt reference

| Policy | Runs | Timely fault recall | Unresolved faults | False fault windows | Unresolved windows | Event recall | Event false fault | First-latch risk | Deadline-censored latency (min) | Mean TX |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Witness-Sched | 192 | 29.69% | 64.06% | 3.62% | 69.23% | — | — | 7.84% | 12.42 | 417.1 |
| Passive-Witness | 192 | 26.30% | 67.71% | 3.05% | 66.94% | — | — | 5.70% | 12.78 | 417.0 |
| Whittle-AoI | 192 | 21.61% | 70.05% | 2.83% | 70.49% | — | — | 5.93% | 13.15 | 430.9 |
| Correlated-AoI | 192 | 22.92% | 67.97% | 2.89% | 70.60% | — | — | 6.34% | 13.03 | 431.0 |
| Spatial-Kalman-Active | 192 | 56.25% | 23.70% | 23.73% | 65.96% | — | — | 70.46% | 9.16 | 430.9 |
| Dynamic-PCA | 192 | 50.52% | 22.66% | 26.53% | 62.88% | — | — | 79.75% | 9.98 | 417.0 |
| Adaptive-Conformal-AgeBlind | 192 | 76.82% | 22.40% | 11.59% | 62.81% | — | — | 52.84% | 6.76 | 417.0 |
| Oracle-Dense-Ref | 192 | 97.92% | 2.08% | 20.01% | 4.33% | — | — | 22.11% | 3.34 | 0.0 |
