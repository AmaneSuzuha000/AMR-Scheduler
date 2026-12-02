# EA-CPSIPP E1–E2 addendum

The four frozen topologies and three regimes yield 120 paired conditions on seeds 8101–8110. E1 ran 720 continuous episodes, E2 added 120 gate episodes, and the discrete reference ran 30 episodes. DEV used seeds 6001–6005 in 240 continuous episodes.

Pre-confirmation manifest SHA-256 `7e64a67c99b35c43fddc717935a75aa641c7d95816213d44699a4b0dec532354`. H4c implementation SHA-256 `b1e6b80e03e0fb70dcba1982f941beac6e80eb59680635c92d915fa5113ebbed`. The 8001–8010 evidence and scientific audit matched their recorded SHA-256 hashes after execution.

`H4b_FilteredExec` led PBS by 4.58 percentage points and PIBT–ADG by 2.13 points on mean continuous completion. Both passed the Holm-adjusted seed-level test. The topology-clustered interval stayed positive for PBS and crossed zero for PIBT–ADG. `H4b_FilteredExec` and `H4b_NoCone` differed by just +0.04 points pooled.

The gated cone finished between its two anchors in U3, and its small advantage over NoCone was inconclusive after Holm correction. The fresh U3 point estimate for the frozen cone versus NoCone reversed the direction observed on seeds 8001–8010. The PartialCone benefit remains unresolved across the tested regimes. Full discrete CPS-A* had the highest mean on both maps, with inconclusive exact tests at five seeds per map.

## Continuous completion on fresh seeds

| Arm | Pooled | U0 | U3 | U5 | Mean stall seconds |
|---|---:|---:|---:|---:|---:|
| `S0_Orig_SIPP` | 74.05% | 79.48% | 77.29% | 65.38% | 69.4 |
| `H4b_NoCone` | 79.06% | 84.97% | 82.45% | 69.75% | 15.8 |
| `H4b_FilteredExec` | 79.10% | 84.96% | 83.60% | 68.73% | 28.8 |
| `C1_CPSAStar_L1T1` | 44.61% | 46.12% | 45.68% | 42.03% | 1424.2 |
| `PBS_Continuous_Shield` | 74.52% | 78.97% | 76.45% | 68.15% | 90.7 |
| `PIBT_ADG_Continuous` | 76.96% | 82.42% | 80.41% | 68.05% | 9.3 |
| `H4c_GatedCone` | 79.25% | 84.91% | 83.27% | 69.58% | 24.1 |

`C1_CPSAStar_L1T1` is the frozen continuous adapter. Both new continuous comparators use the same braking-invariant swept shield as the anchors. PBS searches two local precedence orders at a detected conflict and commits the feasible SIPP pair with lowest summed remaining arrival time. PIBT–ADG recursively inherits next-waypoint priority, tries a reservation-checked side step after persistent blocking, and smooths approach speed while a predecessor occupies the waypoint. These are bounded continuous adaptations of the respective mechanisms. Their measured branch, inheritance, hold and alternate-action counts are in the summary.

## PartialCone scope

The DEV rule selected `strict`. The gate observes the binary service-active flag, recent completed dwell durations and transit blockers near the current corridor. It does not read the regime label, future dwell times or the configured service CV. The timing estimates are based on finished dwells and may underrepresent long ongoing dwells.

| DEV gate | U0 vs NoCone / FilteredExec | U3 vs NoCone / FilteredExec | U5 vs NoCone / FilteredExec | Meets DEV criterion |
|---|---:|---:|---:|---|
| `local` | +0.12 / +0.65 pp | -0.28 / +0.42 pp | -1.88 / -0.54 pp | False |
| `strict` | +0.12 / +0.65 pp | +0.12 / +0.83 pp | -1.63 / -0.29 pp | False |

Confirmed U3 recovery against both anchors **False**. All four U0/U5 point contrasts nonnegative **False**. No noninferiority margin was specified. The regime verdict applies to this observable gate and these conditions.

## Discrete reference

The graph-reproduction CPS-A* arm uses the repository’s full discrete lifelong algorithm, with a Gaussian congestion field (L=1, T=1, σ=2 on both axes), turn and congestion costs, dynamic planning priority, K=20 batch updates and bounded R=5 priority rollback. The graph reproduction runs native discrete A* and native Gaussian field evaluation with the repository’s lifelong planning and rollback loop and discrete step mutex. The two SIPP runners use the frozen discrete closure harness. The EA-CPSIPP discrete arm uses time-varying congestion-aware SIPP without physical execution density or continuous PartialCone. All arms share starts, request stream and 400-tick horizon within each map and seed. `Official_Map_B` uses 80 robots and `ScaleA_80x60` uses 400 robots.

| Map | Full discrete CPS-A* | Orig SIPP | EA-CPSIPP |
|---|---:|---:|---:|
| `Official_Map_B` | 613.00 | 568.00 | 568.00 |
| `ScaleA_80x60` | 1201.80 | 1192.40 | 1151.20 |

Numbers in this table are mean completed tasks. The summary preserves rollback counts for every full CPS-A* run.

## Paired inference

Continuous differences are in percentage points. Discrete differences are in completed tasks. The primary exact two-sided Wilcoxon uses paired seed means with average ranks for ties, dropping zero differences. Holm correction is within the four stated families. Both bootstrap columns use 10,000 paired resamples. The condition bootstrap is descriptive because seeds repeat across the fixed conditions. The topology interval uses a Student t interval on four paired topology means with df=3. With five seeds the smallest attainable exact two-sided p is 0.0625.

| Family | Conditions | Left minus right | Effect | Seed-cluster 95% CI | Condition 95% CI | Topology 95% CI | Exact p | Holm p |
|---|---|---|---:|---:|---:|---:|---:|---:|
| E1 continuous | Pooled (120) | `H4b_FilteredExec` − `S0_Orig_SIPP` | +5.04 | [+3.36, +6.61] | [+3.37, +6.72] | [+2.86, +7.23] | 0.0019531 | 0.0097656 |
| E1 continuous | Pooled (120) | `H4b_FilteredExec` − `H4b_NoCone` | +0.04 | [-0.82, +0.81] | [-1.01, +0.99] | [-0.52, +0.60] | 0.76953 | 0.76953 |
| E1 continuous | Pooled (120) | `H4b_FilteredExec` − `C1_CPSAStar_L1T1` | +34.49 | [+32.53, +36.47] | [+31.54, +37.44] | [+16.58, +52.39] | 0.0019531 | 0.0097656 |
| E1 continuous | Pooled (120) | `H4b_FilteredExec` − `PBS_Continuous_Shield` | +4.58 | [+2.94, +6.53] | [+2.95, +6.24] | [+2.34, +6.81] | 0.0019531 | 0.0097656 |
| E1 continuous | Pooled (120) | `H4b_FilteredExec` − `PIBT_ADG_Continuous` | +2.13 | [+0.94, +3.41] | [+0.84, +3.35] | [-0.66, +4.92] | 0.013672 | 0.027344 |
| E2 gate | U0_Clean (40) | `H4c_GatedCone` − `H4b_NoCone` | -0.06 | [-1.83, +1.36] | [-1.76, +1.29] | [-2.09, +1.98] | 0.75391 | 1 |
| E2 gate | U0_Clean (40) | `H4c_GatedCone` − `H4b_FilteredExec` | -0.04 | [-0.48, +0.42] | [-0.49, +0.42] | [-0.67, +0.59] | 1 | 1 |
| E2 frozen cone scope | U0_Clean (40) | `H4b_FilteredExec` − `H4b_NoCone` | -0.01 | [-1.64, +1.38] | [-1.74, +1.33] | [-2.35, +2.32] | 0.68359 | 1 |
| E2 gate | U3_ServiceCV0.8 (40) | `H4c_GatedCone` − `H4b_NoCone` | +0.82 | [+0.19, +1.53] | [-0.41, +2.07] | [+0.18, +1.46] | 0.046875 | 0.28125 |
| E2 gate | U3_ServiceCV0.8 (40) | `H4c_GatedCone` − `H4b_FilteredExec` | -0.33 | [-1.36, +0.62] | [-1.31, +0.63] | [-1.64, +0.97] | 0.66406 | 1 |
| E2 frozen cone scope | U3_ServiceCV0.8 (40) | `H4b_FilteredExec` − `H4b_NoCone` | +1.15 | [-0.08, +2.43] | [-0.51, +2.71] | [-0.70, +3.01] | 0.17969 | 0.53906 |
| E2 gate | U5_Coupled (40) | `H4c_GatedCone` − `H4b_NoCone` | -0.17 | [-1.62, +1.18] | [-1.72, +1.29] | [-3.14, +2.81] | 0.84375 | 1 |
| E2 gate | U5_Coupled (40) | `H4c_GatedCone` − `H4b_FilteredExec` | +0.85 | [-0.44, +2.49] | [-0.77, +2.89] | [-1.65, +3.35] | 0.4375 | 1 |
| E2 frozen cone scope | U5_Coupled (40) | `H4b_FilteredExec` − `H4b_NoCone` | -1.02 | [-3.08, +0.50] | [-3.18, +0.79] | [-3.22, +1.18] | 0.54688 | 1 |
| E1 discrete | Official_Map_B (5) | `Full_Discrete_CPS_AStar` − `Orig_SIPP` | +45.00 | [+44.20, +45.80] | [+44.20, +45.80] | — | 0.0625 | 0.375 |
| E1 discrete | Official_Map_B (5) | `Full_Discrete_CPS_AStar` − `EA_CPSIPP` | +45.00 | [+44.20, +45.80] | [+44.20, +45.80] | — | 0.0625 | 0.375 |
| E1 discrete | Official_Map_B (5) | `Orig_SIPP` − `EA_CPSIPP` | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | — | 1 | 1 |
| E1 discrete | ScaleA_80x60 (5) | `Full_Discrete_CPS_AStar` − `Orig_SIPP` | +9.40 | [-4.60, +21.80] | [-4.60, +21.80] | — | 0.4375 | 0.875 |
| E1 discrete | ScaleA_80x60 (5) | `Full_Discrete_CPS_AStar` − `EA_CPSIPP` | +50.60 | [+42.60, +60.80] | [+42.60, +60.80] | — | 0.0625 | 0.375 |
| E1 discrete | ScaleA_80x60 (5) | `Orig_SIPP` − `EA_CPSIPP` | +41.20 | [+34.40, +50.80] | [+34.40, +50.80] | — | 0.0625 | 0.375 |

## Replay and safety

**ZeroCol = True** across 1080 continuous episodes. An offline Python/NumPy verifier reconstructed wall, robot and intruder clearance from archived poses using the frozen footprint and the same five substep samples per sweep. It checked 4,637,895 frames including initial states. Minimum replay clearance was 0.01590 m. The JSON includes native and offline counts by episode.

**ZeroConf = True** across 30 discrete episodes. Offline replay checked map adjacency, vertex capacity and reverse edge transitions through all executed frames.

