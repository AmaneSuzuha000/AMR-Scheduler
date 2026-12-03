# P04 v8 — Bounded admission waiting, external baselines and scaling

The strongest conclusion is the conditional direct-conflict wait bound, not universal policy dominance. The joint two-endpoint criterion was met against **Global, Aged Banker, RAS**, not against **TE-FCFS**. Banker without aging completed **495.56** trips vs **401.70** for DETA Exact, with **51.74%** vs **29.28%** realized minority censoring. Banker-only has no admission bound.

[Frozen protocol](../../experiments/dual_track_v8/l3_bounded_waiting/protocol.md) · [Proofs](THEORY_BOUNDED_WAITING_V8.md) · [Result and per-seed rows](DUAL_TRACK_V8_SUMMARY_MANIFEST.json)

## Panel 1 — Main paired OOD study

N=200, A=12 when applicable, H=2. Average Z=3,6,9 within each seed. DETA Exact minus comparator; censor changes are percentage points. Intervals are paired 95% cluster-bootstrap marginal intervals. Maximum of the two exact signed-rank p-values enters Holm (m=4). Joint support requires both predicted signs.

| Comparator | Trips Δ [95% CI] | p trips | Minority censor Δ [95% CI] | p censor | Joint p | Holm p | Decision |
|---|---:|---:|---:|---:|---:|---:|---|
| `GlobalDrain_Guard` | +130.00 [125.56, 134.78] | 1.8626e-09 | -9.40 [-11.22, -7.40] | 4.6566e-08 | 4.6566e-08 | 9.3132e-08 | Joint support |
| `TE_FCFS_Reservation` | +174.90 [169.79, 179.83] | 1.8626e-09 | +8.51 [6.68, 10.30] | 1.8626e-09 | 1.8626e-09 | 7.4506e-09 | Wrong sign(s) |
| `Banker_Aging_Hybrid` | +35.01 [30.32, 39.87] | 1.8626e-09 | -4.18 [-5.69, -2.73] | 9.2201e-06 | 9.2201e-06 | 9.2201e-06 | Joint support |
| `RAS_ZoneBuffer_Guard` | +130.32 [126.76, 133.93] | 1.8626e-09 | -11.50 [-13.17, -9.86] | 1.8626e-09 | 1.8626e-09 | 7.4506e-09 | Joint support |

Two-sided tests with the preregistered sign gate; wrong signs or unresolved comparisons are not wins or equivalence. Censoring uses realized releases, which change when a closed-loop controller serves faster. The initial cohort is the matched denominator diagnostic; maximum wait incorporates censored lower bounds, not eventual waits. Release-to-exit averages condition on completion and cannot substitute for follow-up.

| Arm | Trips | Minority trips | Starts | Releases | Minority releases | Minority censor % | Initial cohort % | Obs. max minority wait | Mean release → exit (completed) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Escrow_Unbounded` | 403.94 | 90.99 | 412.48 | 588.09 | 141.02 | 36.78 | 15.95 | 277.80 | 90.12 |
| `GlobalDrain_Guard` | 271.70 | 67.38 | 277.26 | 459.66 | 109.77 | 38.68 | 10.02 | 298.57 | 119.10 |
| `Banker_SafeState_Only` | 495.56 | 77.92 | 508.14 | 674.84 | 161.27 | 51.74 | 34.72 | 330.08 | 73.28 |
| `LEBA` | 359.98 | 90.06 | 367.18 | 545.59 | 129.74 | 30.90 | 3.71 | 276.30 | 101.33 |
| `DETA_Exact` | 401.70 | 99.49 | 409.26 | 585.63 | 139.96 | 29.28 | 2.29 | 265.02 | 95.03 |
| `DETA_Greedy` | 400.88 | 100.42 | 408.70 | 584.61 | 139.84 | 28.59 | 1.95 | 265.51 | 95.29 |
| `TE_FCFS_Reservation` | 226.80 | 78.50 | 231.96 | 417.63 | 100.03 | 20.77 | 3.37 | 264.42 | 116.28 |
| `Banker_Aging_Hybrid` | 366.69 | 88.84 | 374.00 | 553.54 | 132.30 | 33.46 | 4.92 | 284.40 | 96.74 |
| `RAS_ZoneBuffer_Guard` | 271.38 | 66.33 | 277.38 | 460.19 | 110.00 | 40.78 | 14.57 | 304.54 | 114.22 |

**Descriptive Pareto fronts** (not hypothesis tests):
- 3: `Banker_SafeState_Only`, `DETA_Exact`, `DETA_Greedy`, `TE_FCFS_Reservation`
- 6: `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Greedy`, `TE_FCFS_Reservation`
- 9: `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Exact`, `DETA_Greedy`, `TE_FCFS_Reservation`
- pooled: `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Exact`, `DETA_Greedy`, `TE_FCFS_Reservation`

**Mechanisms.** Global freezes: 273.08 slots per episode. Exact: 48.07 early target grants and 92.28 compatible starts touching blocked target support per episode. TE books 12.87 slots ahead on average, with 5,763 nontrivial transfer gates across the main panel. RAS: 37,184 ordinary entry attempts rejected by its reserve and 342 transfers into protected capacity. These are not isolated causal contributions.

| Banker/RAS arm | Oracle calls | Budget exhaustions | Global freeze ticks | Masked head-slots | Reserve units idle (zone-slots) |
|---|---:|---:|---:|---:|---:|
| `Banker_SafeState_Only` | 100,781 | 9,797 | 0 | 0 | 0 |
| `Banker_Aging_Hybrid` | 80,327 | 9,182 | 0 | 136,332 | 0 |
| `RAS_ZoneBuffer_Guard` | 59,003 | 6,323 | 0 | 155,014 | 387,465 |

## Panel 2 — Scaling

0 exact cap hits in the scaling panel. No observed cap would establish polynomial complexity; the uncapped search has exponential worst-case node bound. The largest large-Z greedy P99 over both passes was 0.00380 ms. Max latency is a sample statistic, not a real-time guarantee. Same-state gap is measured on Exact states under the common certificate. The paired closed-loop gap allows a different sign.

| Z | Exact trips | Greedy trips | Exact − greedy [95% CI] | Nodes | Cap hits | Certified greedy-suboptimal slots | Certified grant gap | Capped grant gap |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 246.00 | 245.17 | +0.83 [-1.27, 3.10] | 24,137 | 0 | 76 | 76 | 0 |
| 6 | 404.50 | 405.63 | -1.13 [-4.30, 1.83] | 54,373 | 0 | 54 | 49 | 0 |
| 9 | 554.60 | 551.83 | +2.77 [-0.70, 6.10] | 91,830 | 0 | 93 | 90 | 0 |
| 12 | 667.57 | 669.17 | -1.60 [-6.00, 2.70] | 128,261 | 0 | 70 | 69 | 0 |
| 15 | 796.67 | 792.63 | +4.03 [-1.90, 10.50] | 169,132 | 0 | 86 | 84 | 0 |

**Isolated pass 1, wall 4.651 s with build and audit.** Each latency row is in ms with 10,800 decisions.

| Z | Arm | P50 | P95 | P99 | Max |
|---:|---|---:|---:|---:|---:|
| 3 | Exact | 0.00080 | 0.00110 | 0.00120 | 0.03660 |
| 3 | Greedy | 0.00070 | 0.00100 | 0.00110 | 0.02180 |
| 6 | Exact | 0.00130 | 0.00180 | 0.00210 | 0.03480 |
| 6 | Greedy | 0.00130 | 0.00170 | 0.00200 | 0.02140 |
| 9 | Exact | 0.00160 | 0.00240 | 0.00280 | 0.04380 |
| 9 | Greedy | 0.00160 | 0.00230 | 0.00270 | 0.02020 |
| 12 | Exact | 0.00190 | 0.00280 | 0.00340 | 0.03710 |
| 12 | Greedy | 0.00190 | 0.00280 | 0.00330 | 0.04150 |
| 15 | Exact | 0.00230 | 0.00340 | 0.00410 | 0.03520 |
| 15 | Greedy | 0.00220 | 0.00320 | 0.00380 | 0.00870 |

**Isolated pass 2, wall 4.630 s with build and audit.** Each latency row is in ms with 10,800 decisions.

| Z | Arm | P50 | P95 | P99 | Max |
|---:|---|---:|---:|---:|---:|
| 3 | Exact | 0.00080 | 0.00110 | 0.00120 | 0.02250 |
| 3 | Greedy | 0.00070 | 0.00100 | 0.00110 | 0.04360 |
| 6 | Exact | 0.00130 | 0.00180 | 0.00210 | 0.00850 |
| 6 | Greedy | 0.00130 | 0.00170 | 0.00200 | 0.02350 |
| 9 | Exact | 0.00160 | 0.00230 | 0.00280 | 0.03420 |
| 9 | Greedy | 0.00160 | 0.00230 | 0.00280 | 0.03130 |
| 12 | Exact | 0.00190 | 0.00270 | 0.00330 | 0.02160 |
| 12 | Greedy | 0.00190 | 0.00280 | 0.00320 | 0.01850 |
| 15 | Exact | 0.00220 | 0.00320 | 0.00380 | 0.01810 |
| 15 | Greedy | 0.00220 | 0.00320 | 0.00380 | 0.00820 |

## Panel 3 — H=3 audit at Z=9

**0 structural-lock ticks, 0 violations, 0 missing continuations.** 87,420 full admission wait checks, including 32,138 still queued at horizon. Minimum bounded slack: 6 slots. Every arm is continued without new releases to drain. No-age arms are not bound-checked. Aged Banker and RAS use the conservative global-rank bound; DETA and LEBA use the generalized direct rank.

| Arm | Trips | Full bound checks | Violations | Structural locks incl. drain | Min slack |
|---|---:|---:|---:|---:|---:|
| `Escrow_Unbounded` | 323.00 | 0 | — | 0 | — |
| `GlobalDrain_Guard` | 222.10 | 12,386 | 0 | 0 | 7 |
| `Banker_SafeState_Only` | 438.73 | 0 | — | 0 | — |
| `LEBA` | 280.47 | 14,068 | 0 | 0 | 9 |
| `DETA_Exact` | 334.30 | 15,613 | 0 | 0 | 6 |
| `DETA_Greedy` | 332.47 | 15,547 | 0 | 0 | 6 |
| `TE_FCFS_Reservation` | 203.00 | 0 | — | 0 | — |
| `Banker_Aging_Hybrid` | 364.67 | 16,503 | 0 | 0 | 5405 |
| `RAS_ZoneBuffer_Guard` | 253.90 | 13,303 | 0 | 0 | 5402 |

## Provenance and nulls

Across 1,200 unique episodes: 1,200 constructive starts, no adjustments, 482,749 bound checks, 0 lock ticks, 0 violations, 0 missing continuations. The native cases include independent exact-batch enumeration, a greedy opportunity gap, and a rotation missed by serial elimination. Timings exclude audit, device I/O and motion. Seeds reuse the v7 IDs; this is not an independent replication.

The separate v1.9 spillback study is carried forward, not rerun. SMDP minus comparator (trips):
- G1_smdp_vs_myopic_maxpressure_trips: +5.37, 95% CI [3.70, 6.98], Holm p=9.6895e-06, **supported**.
- G2_smdp_vs_spillback_or_trips: -0.96, 95% CI [-2.45, 0.57], Holm p=0.21104, **inconclusive**.
- G3_smdp_vs_online_cmaes_trips: -2.61, 95% CI [-4.39, -0.76], Holm p=0.02086, **opposite_to_superiority**.

In particular SMDP < CMA-ES on trips; the OR result is inconclusive, not equivalence. This is not a claim about general RL or MAPF performance. F1/F2 only, not F3 factory certification.

Reproduce: `python -B experiments/dual_track_v8/l3_bounded_waiting/run_p04_v8.py`. Both untimed outputs matched bit-exactly: `5f09ea6df0430b73923a0db1d7308288f9ad2094539b26dad44f341e9e61b8c9`. Total wall 9.30 s. All summary statistics and deterministic hashes are archived in `DUAL_TRACK_V8_SUMMARY_MANIFEST.json`.
