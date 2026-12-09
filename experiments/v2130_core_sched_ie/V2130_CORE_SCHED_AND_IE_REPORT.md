# v2.13.0 CoRe-Sched and IE Decision Report

**HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT** · `actuation_enabled=false`

Panel `BLIND` · `railway03_slp` · `A0_FIXED_STRICT` · `M2-Ext`

- Algorithm SHA-256 `76c2b72d836a1ad9a84c1fbefe061984f7feee722fbf256667233c0c6843d622`
- Preregistered protocol SHA-256 `4fe049dc248e44cbac2a02b70a145eb0bf383e01072d50dc29ee1d40db56bdd5`
- Development evidence SHA-256 `2bcd0c2ef98dcdecc4b4c7fa7ee4d7edc83853faba741388001aff324d8e7fda`
- Confirmation SHA-256 `8efaa7937c6f79264eb0ff2e1879d82bf3cfd66cc09a1aab333a61b4a0bf62bb`

Provenance is local, stage-ordered SHA-256 content custody. The protocol uses no external third-party timestamping authority.

## Development ablation

Promoted variant `S1_M1_Governor`. The ablation contains 147 runs and 7 strata. M4 retained `false`.

M4 uses a 150 ms cooperative proposal-acceptance deadline. Snapshot export can run past that deadline. The development ablation recorded up to 411.45 ms of elapsed replan time including snapshot export.

## Sealed confirmation

Completed 620 assignments in 155 paired cohorts. 38 of 42 preregistered claims passed Holm correction.

- `completion_superiority` (margin=0) · 10 of 14 passed
- `turnaround_superiority` (margin=0) · 14 of 14 passed
- `arrival_compliance_noninferiority` (margin=-0.015, -1.5 pp) · 14 of 14 passed

The arrival-compliance denominator is all eligible exogenous arrivals in `[0, shift_end)`. The `G1_Classic` and `G4b_CoRe_Full` contrasts and shocks S1–S3 are exploratory. `G4b_CoRe_Full` runs `S3_M1_M2_M3_Kitting` (M1–M3 with M4 disabled).

Promoted `G4_CoRe_Joint` recorded 0 M4 replans through shift end. WP2 measures `S1_M1_Governor` layered on `G2_StrongB0`. WP1 transactional software tests verify joint proposal validation and atomic commit.

Physical ceiling inversions 0. The optimistic completion bound (`max_completed_wagons_ub`) equaled `eligible_wagons` in 620/620 runs. The optimistic 3 h arrival bound (`max_within_3h_from_arrival_ub`) equaled `eligible_wagons` in 620/620 runs. Both bounds reduced to the cohort cap in 620/620 runs.

- capability violations 0
- cbf violations 0
- collisions 0
- commitment violations 0
- deadlocks 0
- exclusive violations 0

| Panel | Arm | Runs | Mean completions | Mean within 3h | Mean restricted turnaround (min) |
|---|---|---:|---:|---:|---:|
| steady | G1_Classic | 70 | 32.3429 | 15.0884% | 175.5913 |
| steady | G2_StrongB0 | 140 | 40.6071 | 55.5779% | 161.2667 |
| steady | G3_FullHJ_SGM | 140 | 39.3214 | 16.9421% | 175.1850 |
| steady | G4_CoRe_Joint | 140 | 46.2857 | 87.6049% | 146.9338 |
| steady | G4b_CoRe_Full | 70 | 46.2857 | 84.5379% | 147.5333 |
| S1_BogieBayOutage | G2_StrongB0 | 5 | 24.8000 | 15.2632% | 176.4632 |
| S1_BogieBayOutage | G3_FullHJ_SGM | 5 | 29.6000 | 15.2632% | 176.0034 |
| S1_BogieBayOutage | G4_CoRe_Joint | 5 | 38.0000 | 71.0526% | 163.9748 |
| S1_BogieBayOutage | G4b_CoRe_Full | 5 | 38.0000 | 61.0526% | 165.8106 |
| S2_FleetAttrition20pct | G2_StrongB0 | 5 | 25.8000 | 15.2632% | 176.4632 |
| S2_FleetAttrition20pct | G3_FullHJ_SGM | 5 | 29.2000 | 15.2632% | 176.0034 |
| S2_FleetAttrition20pct | G4_CoRe_Joint | 5 | 38.0000 | 74.7368% | 163.0729 |
| S2_FleetAttrition20pct | G4b_CoRe_Full | 5 | 38.0000 | 67.8947% | 164.6651 |
| S3_HeavyReworkSurge | G2_StrongB0 | 5 | 20.4000 | 12.6087% | 177.0783 |
| S3_HeavyReworkSurge | G3_FullHJ_SGM | 5 | 28.0000 | 12.6087% | 176.6985 |
| S3_HeavyReworkSurge | G4_CoRe_Joint | 5 | 38.2000 | 32.6087% | 170.7283 |
| S3_HeavyReworkSurge | G4b_CoRe_Full | 5 | 39.4000 | 35.2174% | 170.3000 |

### Per-stratum outcomes and physical ceilings

| Panel | Regime / N | Arm | Runs | Mean completions | Completion UB | Mean within 3h | Ceiling 3h UB | Mean turnaround (min) | Mean wait share |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| steady | R1 / 19 | G1_Classic | 10 | 38.9000 | 50.0000 | 21.6000% | 100.0000% | 173.5664 | 68.1213% |
| steady | R1 / 19 | G2_StrongB0 | 20 | 50.0000 | 50.0000 | 97.1000% | 100.0000% | 146.3336 | 23.4786% |
| steady | R1 / 19 | G3_FullHJ_SGM | 20 | 44.8000 | 50.0000 | 21.6000% | 100.0000% | 173.9193 | 32.8938% |
| steady | R1 / 19 | G4_CoRe_Joint | 20 | 50.0000 | 50.0000 | 100.0000% | 100.0000% | 137.0223 | 15.0786% |
| steady | R1 / 19 | G4b_CoRe_Full | 10 | 50.0000 | 50.0000 | 100.0000% | 100.0000% | 136.3575 | 14.8903% |
| steady | R1 / 20 | G1_Classic | 10 | 40.8000 | 50.0000 | 24.8000% | 100.0000% | 173.1322 | 65.1505% |
| steady | R1 / 20 | G2_StrongB0 | 20 | 50.0000 | 50.0000 | 98.6000% | 100.0000% | 145.0669 | 23.3503% |
| steady | R1 / 20 | G3_FullHJ_SGM | 20 | 46.8500 | 50.0000 | 24.7000% | 100.0000% | 173.4926 | 31.4825% |
| steady | R1 / 20 | G4_CoRe_Joint | 20 | 50.0000 | 50.0000 | 100.0000% | 100.0000% | 136.6546 | 15.0397% |
| steady | R1 / 20 | G4b_CoRe_Full | 10 | 50.0000 | 50.0000 | 99.8000% | 100.0000% | 136.1995 | 14.9703% |
| steady | R1 / 24 | G1_Classic | 10 | 27.3000 | 50.0000 | 5.6000% | 100.0000% | 178.1969 | 83.2381% |
| steady | R1 / 24 | G2_StrongB0 | 20 | 33.8000 | 50.0000 | 12.4000% | 100.0000% | 176.0440 | 78.7854% |
| steady | R1 / 24 | G3_FullHJ_SGM | 20 | 36.3500 | 50.0000 | 7.9000% | 100.0000% | 177.9813 | 43.1408% |
| steady | R1 / 24 | G4_CoRe_Joint | 20 | 50.0000 | 50.0000 | 99.6000% | 100.0000% | 139.7130 | 14.6447% |
| steady | R1 / 24 | G4b_CoRe_Full | 10 | 50.0000 | 50.0000 | 99.0000% | 100.0000% | 139.2923 | 14.4876% |
| steady | R1_Mix / 19 | G1_Classic | 10 | 38.2000 | 50.0000 | 18.2000% | 100.0000% | 174.1049 | 69.1712% |
| steady | R1_Mix / 19 | G2_StrongB0 | 20 | 50.0000 | 50.0000 | 75.4000% | 100.0000% | 155.2445 | 26.4651% |
| steady | R1_Mix / 19 | G3_FullHJ_SGM | 20 | 44.2000 | 50.0000 | 18.0000% | 100.0000% | 174.2410 | 32.2206% |
| steady | R1_Mix / 19 | G4_CoRe_Joint | 20 | 50.0000 | 50.0000 | 88.5000% | 100.0000% | 144.3117 | 15.0862% |
| steady | R1_Mix / 19 | G4b_CoRe_Full | 10 | 50.0000 | 50.0000 | 86.8000% | 100.0000% | 145.9646 | 15.0781% |
| steady | R1_Mix / 20 | G1_Classic | 10 | 41.7000 | 50.0000 | 19.6000% | 100.0000% | 174.0325 | 61.9616% |
| steady | R1_Mix / 20 | G2_StrongB0 | 20 | 50.0000 | 50.0000 | 79.5000% | 100.0000% | 152.5057 | 25.3655% |
| steady | R1_Mix / 20 | G3_FullHJ_SGM | 20 | 44.7000 | 50.0000 | 18.2000% | 100.0000% | 173.8592 | 31.5318% |
| steady | R1_Mix / 20 | G4_CoRe_Joint | 20 | 50.0000 | 50.0000 | 88.0000% | 100.0000% | 144.7297 | 15.1260% |
| steady | R1_Mix / 20 | G4b_CoRe_Full | 10 | 50.0000 | 50.0000 | 85.8000% | 100.0000% | 146.3291 | 15.1146% |
| steady | R3_Cal / 20 | G1_Classic | 10 | 18.9000 | 38.0000 | 10.2632% | 100.0000% | 177.9769 | 80.5945% |
| steady | R3_Cal / 20 | G2_StrongB0 | 20 | 25.0000 | 38.0000 | 16.1842% | 100.0000% | 176.6696 | 76.1031% |
| steady | R3_Cal / 20 | G3_FullHJ_SGM | 20 | 29.5500 | 38.0000 | 15.0000% | 100.0000% | 176.5420 | 32.9463% |
| steady | R3_Cal / 20 | G4_CoRe_Joint | 20 | 38.0000 | 38.0000 | 81.5789% | 100.0000% | 162.1822 | 15.7661% |
| steady | R3_Cal / 20 | G4b_CoRe_Full | 10 | 38.0000 | 38.0000 | 68.4211% | 100.0000% | 164.3450 | 15.8043% |
| steady | R5_Cal / 20 | G1_Classic | 10 | 20.6000 | 36.0000 | 5.5556% | 100.0000% | 178.1291 | 80.0306% |
| steady | R5_Cal / 20 | G2_StrongB0 | 20 | 25.4500 | 36.0000 | 9.8611% | 100.0000% | 177.0024 | 72.8348% |
| steady | R5_Cal / 20 | G3_FullHJ_SGM | 20 | 28.8000 | 36.0000 | 13.1944% | 100.0000% | 176.2597 | 32.6849% |
| steady | R5_Cal / 20 | G4_CoRe_Joint | 20 | 36.0000 | 36.0000 | 55.5556% | 100.0000% | 163.9230 | 15.7365% |
| steady | R5_Cal / 20 | G4b_CoRe_Full | 10 | 36.0000 | 36.0000 | 51.9444% | 100.0000% | 164.2450 | 15.5983% |
| S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | 5 | 24.8000 | 38.0000 | 15.2632% | 100.0000% | 176.4632 | 76.2635% |
| S1_BogieBayOutage | R3_Cal / 20 | G3_FullHJ_SGM | 5 | 29.6000 | 38.0000 | 15.2632% | 100.0000% | 176.0034 | 33.4242% |
| S1_BogieBayOutage | R3_Cal / 20 | G4_CoRe_Joint | 5 | 38.0000 | 38.0000 | 71.0526% | 100.0000% | 163.9748 | 15.7965% |
| S1_BogieBayOutage | R3_Cal / 20 | G4b_CoRe_Full | 5 | 38.0000 | 38.0000 | 61.0526% | 100.0000% | 165.8106 | 15.9734% |
| S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | 5 | 25.8000 | 38.0000 | 15.2632% | 100.0000% | 176.4632 | 77.4810% |
| S2_FleetAttrition20pct | R3_Cal / 20 | G3_FullHJ_SGM | 5 | 29.2000 | 38.0000 | 15.2632% | 100.0000% | 176.0034 | 33.4139% |
| S2_FleetAttrition20pct | R3_Cal / 20 | G4_CoRe_Joint | 5 | 38.0000 | 38.0000 | 74.7368% | 100.0000% | 163.0729 | 15.9463% |
| S2_FleetAttrition20pct | R3_Cal / 20 | G4b_CoRe_Full | 5 | 38.0000 | 38.0000 | 67.8947% | 100.0000% | 164.6651 | 15.9974% |
| S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | 5 | 20.4000 | 46.0000 | 12.6087% | 100.0000% | 177.0783 | 79.9282% |
| S3_HeavyReworkSurge | R3_Cal / 20 | G3_FullHJ_SGM | 5 | 28.0000 | 46.0000 | 12.6087% | 100.0000% | 176.6985 | 32.6342% |
| S3_HeavyReworkSurge | R3_Cal / 20 | G4_CoRe_Joint | 5 | 38.2000 | 46.0000 | 32.6087% | 100.0000% | 170.7283 | 16.3294% |
| S3_HeavyReworkSurge | R3_Cal / 20 | G4b_CoRe_Full | 5 | 39.4000 | 46.0000 | 35.2174% | 100.0000% | 170.3000 | 16.4778% |

### Paired claims and sensitivity

| Panel | Regime / N | Reference | Endpoint | Margin | Mean delta | Pairs | Margin W/L/T | Raw W/L/T | Sign p | Holm p | Wilcoxon p | Wilcoxon Holm p | Outcome |
|---|---|---|---|---:|---:|---:|---|---|---:|---:|---:|---:|---|
| steady | R1 / 19 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 0 / 0 / 20 | 0 / 0 / 20 | 1 | 1 | 1 | 1 | inconclusive |
| steady | R1 / 19 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.029 | 20 | 20 / 0 / 0 | 8 / 0 / 12 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 19 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -558.676 | 20 | 19 / 1 / 0 | 19 / 1 / 0 | 2.0027161e-05 | 0.00012016296 | 9.5367432e-06 | 8.0108643e-05 | passed |
| steady | R1 / 19 | G3_FullHJ_SGM | completed_wagons | 0 | 5.2 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 19 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.784 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 19 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -2213.82 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 19 | G1_Classic | completed_wagons | 0 | 11.1 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 19 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.784 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 19 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -2196.06 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 19 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R1 / 19 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0 | 10 | 10 / 0 / 0 | 0 / 0 / 10 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 19 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | 36.468 | 10 | 3 / 6 / 1 | 3 / 6 / 1 | 0.91015625 | — | 0.359375 | — | exploratory |
| steady | R1 / 20 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 0 / 0 / 20 | 0 / 0 / 20 | 1 | 1 | 1 | 1 | inconclusive |
| steady | R1 / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.014 | 20 | 20 / 0 / 0 | 6 / 0 / 14 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -504.743 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 3.15 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.753 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -2210.28 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 20 | G1_Classic | completed_wagons | 0 | 9.2 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 20 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.752 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 20 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -2209.39 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R1 / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.002 | 10 | 10 / 0 / 0 | 1 / 0 / 9 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | 6.564 | 10 | 6 / 2 / 2 | 6 / 2 / 2 | 0.14453125 | — | 0.640625 | — | exploratory |
| steady | R1 / 24 | G2_StrongB0 | completed_wagons | 0 | 16.2 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.872 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -2179.86 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G3_FullHJ_SGM | completed_wagons | 0 | 13.65 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.917 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -2296.09 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1 / 24 | G1_Classic | completed_wagons | 0 | 22.7 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 24 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.938 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 24 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -2278.62 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1 / 24 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R1 / 24 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.004 | 10 | 9 / 1 / 0 | 2 / 1 / 7 | 0.010742188 | — | 0.00390625 | — | exploratory |
| steady | R1 / 24 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | 55.66 | 10 | 2 / 5 / 3 | 2 / 5 / 3 | 0.9375 | — | 0.296875 | — | exploratory |
| steady | R1_Mix / 19 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 0 / 0 / 20 | 0 / 0 / 20 | 1 | 1 | 1 | 1 | inconclusive |
| steady | R1_Mix / 19 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.131 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 19 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -655.972 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 19 | G3_FullHJ_SGM | completed_wagons | 0 | 5.8 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 19 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.705 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 19 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -1795.76 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 19 | G1_Classic | completed_wagons | 0 | 11.8 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1_Mix / 19 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.698 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1_Mix / 19 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -1710.9 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1_Mix / 19 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R1_Mix / 19 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.012 | 10 | 8 / 2 / 0 | 5 / 2 / 3 | 0.0546875 | — | 0.041015625 | — | exploratory |
| steady | R1_Mix / 19 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -22.4753 | 10 | 6 / 3 / 1 | 6 / 3 / 1 | 0.25390625 | — | 0.65234375 | — | exploratory |
| steady | R1_Mix / 20 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 0 / 0 / 20 | 0 / 0 / 20 | 1 | 1 | 1 | 1 | inconclusive |
| steady | R1_Mix / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.085 | 20 | 18 / 2 / 0 | 17 / 2 / 1 | 0.00020122528 | 0.0010061264 | 4.5776367e-05 | 0.00022888184 | passed |
| steady | R1_Mix / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -466.563 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 5.3 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.698 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -1747.77 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R1_Mix / 20 | G1_Classic | completed_wagons | 0 | 8.3 | 10 | 9 / 0 / 1 | 9 / 0 / 1 | 0.001953125 | — | 0.00390625 | — | exploratory |
| steady | R1_Mix / 20 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.676 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1_Mix / 20 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -1665.6 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R1_Mix / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R1_Mix / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.014 | 10 | 9 / 1 / 0 | 6 / 1 / 3 | 0.010742188 | — | 0.041015625 | — | exploratory |
| steady | R1_Mix / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -3.39256 | 10 | 4 / 3 / 3 | 4 / 3 / 3 | 0.5 | — | 0.9375 | — | exploratory |
| steady | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 13 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.653947 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -869.249 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 8.45 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.665789 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -861.589 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R3_Cal / 20 | G1_Classic | completed_wagons | 0 | 19.1 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R3_Cal / 20 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.705263 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R3_Cal / 20 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -959.382 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R3_Cal / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R3_Cal / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.123684 | 10 | 8 / 2 / 0 | 8 / 2 / 0 | 0.0546875 | — | 0.044921875 | — | exploratory |
| steady | R3_Cal / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -141.463 | 10 | 8 / 2 / 0 | 8 / 2 / 0 | 0.0546875 | — | 0.064453125 | — | exploratory |
| steady | R5_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 10.55 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.456944 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -784.765 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 7.2 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.423611 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -740.204 | 20 | 20 / 0 / 0 | 20 / 0 / 0 | 9.5367432e-07 | 4.0054321e-05 | 1.9073486e-06 | 8.0108643e-05 | passed |
| steady | R5_Cal / 20 | G1_Classic | completed_wagons | 0 | 15.4 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R5_Cal / 20 | G1_Classic | within_3h_from_arrival_rate | -0.015 | 0.488889 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R5_Cal / 20 | G1_Classic | restricted_turnaround_from_arrival_s | 0 | -868.263 | 10 | 10 / 0 / 0 | 10 / 0 / 0 | 0.0009765625 | — | 0.001953125 | — | exploratory |
| steady | R5_Cal / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 10 | 0 / 0 / 10 | 0 / 0 / 10 | 1 | — | 1 | — | exploratory |
| steady | R5_Cal / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.025 | 10 | 7 / 3 / 0 | 7 / 3 / 0 | 0.171875 | — | 0.23242188 | — | exploratory |
| steady | R5_Cal / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -35.2137 | 10 | 6 / 4 / 0 | 6 / 4 / 0 | 0.37695312 | — | 0.4921875 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 13.2 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.557895 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -749.3 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 8.4 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.557895 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -721.716 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 5 | 0 / 0 / 5 | 0 / 0 / 5 | 1 | — | 1 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.1 | 5 | 3 / 2 / 0 | 3 / 2 / 0 | 0.5 | — | 0.3125 | — | exploratory |
| S1_BogieBayOutage | R3_Cal / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -110.147 | 5 | 3 / 2 / 0 | 3 / 2 / 0 | 0.5 | — | 0.3125 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 12.2 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.594737 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -803.416 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 8.8 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.594737 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -775.832 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G4b_CoRe_Full | completed_wagons | 0 | 0 | 5 | 0 / 0 / 5 | 0 / 0 / 5 | 1 | — | 1 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | 0.0684211 | 5 | 4 / 1 / 0 | 4 / 1 / 0 | 0.1875 | — | 0.3125 | — | exploratory |
| S2_FleetAttrition20pct | R3_Cal / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | -95.5316 | 5 | 3 / 2 / 0 | 3 / 2 / 0 | 0.5 | — | 0.3125 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 17.8 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.2 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -381 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G3_FullHJ_SGM | completed_wagons | 0 | 10.2 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G3_FullHJ_SGM | within_3h_from_arrival_rate | -0.015 | 0.2 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G3_FullHJ_SGM | restricted_turnaround_from_arrival_s | 0 | -358.213 | 5 | 5 / 0 / 0 | 5 / 0 / 0 | 0.03125 | — | 0.0625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G4b_CoRe_Full | completed_wagons | 0 | -1.2 | 5 | 1 / 3 / 1 | 1 / 3 / 1 | 0.9375 | — | 0.375 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G4b_CoRe_Full | within_3h_from_arrival_rate | -0.015 | -0.026087 | 5 | 1 / 4 / 0 | 1 / 4 / 0 | 0.96875 | — | 0.5625 | — | exploratory |
| S3_HeavyReworkSurge | R3_Cal / 20 | G4b_CoRe_Full | restricted_turnaround_from_arrival_s | 0 | 25.6957 | 5 | 2 / 3 / 0 | 2 / 3 / 0 | 0.8125 | — | 0.3125 | — | exploratory |

## IE Decision Workbench

The listed `Q_max` bounds and ranked configurations are stationary transport upper-bound screening outputs pending timed production validation. The table shows the first-ranked candidate for each map with a feasible configuration.

Ranked fleet sizes are screening candidates ordered using stationary authored-transport upper bounds (U1/U2/U_tight/Q_max), with fleet size and oversaturation informing the order for candidates whose bound meets the target. Validate candidates in timed production simulation. The sealed v2.13.0 railway03_slp panel covered N in {19, 20, 24} with S1_M1_Governor layered on G2_StrongB0. N=12 and B4_Fair + CoRe-Sched remain outside that panel’s validation scope.

| Map | Maturity | Stock of authored berths | A0 fleet cap | Candidate fleet | Candidate Q_max per shift | Primary diagnostic | Report SHA-256 |
|---|---|---:|---:|---:|---:|---|---|
| railway03_slp | MV5 | 24 | 24 | 12 | 96 | trunk_lock_choke | `0ff3fa36480e84f7c50caffcb084ea641b7d4fb38ad257f86947d6cb981fed1f` |
| railway02 | MV2 | 0 | 0 | — | — | station_capacity | `c4c85570279a7f57376df1ac7a4d439dcc988c7ff7b2451d42a73dede9360a39` |
| Workshop-F | MV4 | 128 | 116 | 60 | 3608 | trunk_lock_choke | `9282adbd8337754da40219533a20c76a6554edd2339a6b1a992981308aa006bb` |
