# P04 v9 — Pristine confirmation and adaptive handoff margin

Seeds 8001–8030 are disjoint from DEV 2001–2020 and v7/v8 5001–5030. N=200, A=12 for age-triggered arms, and exposure [0,360). The three topologies Z=3,6,9 receive equal within-seed weight. [Frozen protocol](../../experiments/system_evolution_v9/l3_pristine_adaptive/protocol.md) · [SHA-256 lock](../../experiments/system_evolution_v9/l3_pristine_adaptive/protocol.sha256) · [Runner](../../experiments/system_evolution_v9/l3_pristine_adaptive/run_p04_v9.py)

## Pristine paired confirmation

Each contrast is DETA Exact minus comparator. Censoring differences use percentage points. Brackets give marginal 95% paired seed-cluster percentile intervals from 10,000 resamples. The maximum of the two exact two-sided signed-rank p-values enters the four-test Holm family. Joint support requires Holm rejection and favorable paired mean signs.

| Comparator | Trips Δ [95% CI] | Trips p | Minority censor Δ [95% CI] | Censor p | Joint p | Holm p | Decision |
|---|---:|---:|---:|---:|---:|---:|---|
| `GlobalDrain_Guard` | +133.63 [+128.64, +138.71] | 1.86265e-09 | -10.15 [-11.69, -8.62] | 1.86265e-09 | 1.86265e-09 | 7.45058e-09 | Joint support |
| `Banker_Aging_Hybrid` | +34.87 [+28.77, +41.61] | 1.86265e-09 | -4.31 [-5.48, -3.12] | 1.63913e-07 | 1.63913e-07 | 1.63913e-07 | Joint support |
| `RAS_ZoneBuffer_Guard` | +130.48 [+126.36, +134.61] | 1.86265e-09 | -10.60 [-11.81, -9.43] | 1.86265e-09 | 1.86265e-09 | 7.45058e-09 | Joint support |
| `TE_FCFS_Reservation` | +175.78 [+170.50, +181.14] | 1.86265e-09 | +6.68 [+5.28, +8.07] | 1.86265e-08 | 1.86265e-08 | 3.72529e-08 | Sign gate failed |

Against TE-FCFS, DETA Exact completed more trips while TE-FCFS had lower realized minority censoring. Its adjusted p-value quantifies evidence of endpoint differences, and the sign gate gives a trade-off.

The censor denominator is the realized minority release cohort. Policies change future release opportunities through their completion times. The initial-cohort column uses the matched first releases. Observed maximum waits include censored lower bounds. Release-to-exit means condition on completion.

| Arm | Trips | Minority trips | Starts | Releases | Minority releases | Censor % | Initial censor % | Max minority wait | Mean release to exit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Escrow_Unbounded` | 407.07 | 89.41 | 415.40 | 591.67 | 141.91 | 38.75 | 20.58 | 279.18 | 89.29 |
| `GlobalDrain_Guard` | 269.20 | 66.64 | 274.74 | 457.87 | 109.99 | 39.42 | 11.26 | 299.94 | 119.79 |
| `Banker_SafeState_Only` | 492.04 | 79.43 | 505.31 | 671.34 | 160.07 | 52.07 | 40.04 | 329.42 | 74.56 |
| `LEBA` | 362.39 | 91.22 | 370.06 | 548.38 | 132.07 | 31.78 | 3.94 | 274.19 | 101.91 |
| `DETA_Exact` | 402.83 | 101.28 | 410.34 | 586.41 | 141.11 | 29.27 | 2.96 | 265.83 | 95.37 |
| `DETA_Greedy` | 401.89 | 100.72 | 409.69 | 585.63 | 140.98 | 29.10 | 2.54 | 265.24 | 96.03 |
| `TE_FCFS_Reservation` | 227.06 | 76.67 | 233.01 | 418.33 | 100.53 | 22.59 | 4.27 | 271.97 | 117.10 |
| `Banker_Aging_Hybrid` | 367.97 | 90.00 | 375.69 | 554.39 | 133.44 | 33.58 | 5.87 | 284.16 | 97.77 |
| `RAS_ZoneBuffer_Guard` | 272.36 | 68.30 | 278.32 | 461.30 | 111.06 | 39.87 | 14.87 | 305.03 | 113.46 |

Episodes without a realized minority release across all primary arms: 0.

Descriptive Pareto frontiers by topology (more trips and less censoring).

- **3** · `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Exact`, `DETA_Greedy`, `TE_FCFS_Reservation`
- **6** · `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Greedy`, `TE_FCFS_Reservation`
- **9** · `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Exact`, `TE_FCFS_Reservation`
- **pooled** · `Escrow_Unbounded`, `Banker_SafeState_Only`, `DETA_Exact`, `DETA_Greedy`, `TE_FCFS_Reservation`

## Full wait-bound and physical audits

Each arm has 90 episodes per route length. Follow-up counts requests pending at slot 360 that were later granted. Structural-lock counts include exposure and follow-up. The direct reference is `A + 14J_S + 26` for H=2 and `A + 19J_S + 36` for H=3. It is the applicable bound for DETA Exact, DETA Greedy and LEBA. GlobalDrain uses `A + D(J_global + 1)`. Aged Banker and RAS use `A + (D + 9HN + 1)(J_global + 1)`. Slack equals bound minus observed wait in slots.

### `DETA_Exact`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 52,777 | 15,846 | 2 | 0 | 2 | 0 | 0 | 0 |
| 3 | 38,067 | 16,454 | 11 | 0 | 11 | 0 | 0 | 0 |

### `DETA_Greedy`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 52,707 | 15,835 | 2 | 0 | 2 | 0 | 0 | 0 |
| 3 | 38,057 | 16,460 | 11 | 0 | 11 | 0 | 0 | 0 |

### `LEBA`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 49,354 | 16,049 | 4 | 0 | 4 | 0 | 0 | 0 |
| 3 | 34,942 | 16,639 | 16 | 0 | 16 | 0 | 0 | 0 |

### `GlobalDrain_Guard`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 41,208 | 16,481 | 4 | 0 | -18 | 3 | 0 | 0 |
| 3 | 31,548 | 16,955 | 2 | 0 | -5 | 1 | 0 | 0 |

### `Banker_Aging_Hybrid`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 49,895 | 16,083 | 3,605 | 0 | -21 | 1 | 0 | 0 |
| 3 | 39,223 | 16,418 | 5,403 | 0 | 9 | 0 | 0 | 0 |

### `RAS_ZoneBuffer_Guard`

| H | Full waits | Followed past exposure | Applicable slack min | Applicable violations | Direct slack min | Direct violations | Structural-lock ticks | Missing continuations |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 41,517 | 16,468 | 3,605 | 0 | -27 | 5 | 0 | 0 |
| 3 | 33,009 | 16,724 | 5,395 | 0 | 6 | 0 | 0 | 0 |

### Physical audits of no-age controls

| Arm | H | Structural-lock ticks | Missing continuations |
|---|---:|---:|---:|
| `Escrow_Unbounded` | 2 | 0 | 0 |
| `Banker_SafeState_Only` | 2 | 0 | 0 |
| `TE_FCFS_Reservation` | 2 | 0 | 0 |
| `Escrow_Unbounded` | 3 | 0 | 0 |
| `Banker_SafeState_Only` | 3 | 0 | 0 |
| `TE_FCFS_Reservation` | 3 | 0 | 0 |

Observed drain-oracle budget exhaustions in the pristine and scaling exposures total 69,943.

## Bursty L2 handoff stress

Each 360-slot episode contains 54 burst slots and 306 quiet slots in a matched calendar. The injected handoff delay is 1–3 slots. The overrun denominator comprises handoffs first intrinsically ready within exposure and followed through transfer. Hold and overrun receipts can occur on the same handoff. A hold can increase future padding before a booking overruns. Existing bookings keep their committed padding. Without enough advance slack or a predictive trigger, an unannounced burst can overrun its first exposed booking. Three-slot padding covers the injected delay under immediate eligible transfers. The physical interlock protects admissible movements and drain paths during recovery, which can miss protected deadlines and invalidate the assumptions of the nominal wait theorem. The burst comparisons are descriptive.

| Arm | Trips mean | Handoffs | Burst-affected | Clear | Hold | Overrun | Overrun % | Mean padding |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static_Margin_0` | 243.08 | 22,195 | 4,770 | 16,986 | 2,429 | 5,022 | 22.63 | 0.00 |
| `Static_Margin_3` | 408.17 | 37,008 | 5,465 | 31,543 | 5,465 | 0 | 0.00 | 3.00 |
| `DETA_AdaptiveMargin` | 290.30 | 26,433 | 5,048 | 21,230 | 3,773 | 3,365 | 12.73 | 1.43 |

Recovery, appointments, and wait audits include exposure and follow-up.

| Arm | Full waits | Nominal slack min | Nominal violations | Structural-lock ticks | Missing continuations | Recovery ticks | Move vetoes | Start vetoes | Missed deadlines |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static_Margin_0` | 39,112 | -70 | 127 | 0 | 0 | 19,824 | 1 | 0 | 2,789 |
| `Static_Margin_3` | 53,252 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `DETA_AdaptiveMargin` | 43,118 | -45 | 58 | 0 | 0 | 13,313 | 4 | 0 | 1,877 |

Overrun rates include recovery-delayed transfers, including handoffs first ready in quiet slots. An exposure cohort is followed through transfer, even if the scheduled crossing extends beyond slot 360.

| Z | Arm | Trips mean | Overruns / handoffs | Overrun % | Nominal violations | Structural-lock ticks |
|---:|---|---:|---:|---:|---:|---:|
| 3 | `Static_Margin_0` | 194.37 | 1,191 / 5,892 | 20.21 | 1 | 0 |
| 3 | `Static_Margin_3` | 244.13 | 0 / 7,390 | 0.00 | 0 | 0 |
| 3 | `DETA_AdaptiveMargin` | 209.47 | 653 / 6,342 | 10.30 | 1 | 0 |
| 6 | `Static_Margin_0` | 238.50 | 1,824 / 7,269 | 25.09 | 31 | 0 |
| 6 | `Static_Margin_3` | 413.43 | 0 / 12,499 | 0.00 | 0 | 0 |
| 6 | `DETA_AdaptiveMargin` | 298.30 | 1,204 / 9,054 | 13.30 | 23 | 0 |
| 9 | `Static_Margin_0` | 296.37 | 2,007 / 9,034 | 22.22 | 95 | 0 |
| 9 | `Static_Margin_3` | 566.93 | 0 / 17,119 | 0.00 | 0 | 0 |
| 9 | `DETA_AdaptiveMargin` | 363.13 | 1,508 / 11,037 | 13.66 | 34 | 0 |

## Same-state selection and scaling

| Z | Exact trips | Greedy trips | Exact − Greedy [95% CI] | Nodes | Caps | Certified suboptimal slots | Certified grant gap |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 241.83 | 240.17 | +1.67 [-0.60, +4.00] | 23,264 | 0 | 71 | 71 |
| 6 | 408.20 | 408.20 | +0.00 [-2.47, +2.53] | 53,850 | 0 | 69 | 68 |
| 9 | 558.47 | 557.30 | +1.17 [-2.00, +4.23] | 90,988 | 0 | 77 | 73 |
| 12 | 677.70 | 676.57 | +1.13 [-3.10, +5.30] | 129,137 | 0 | 81 | 76 |
| 15 | 776.57 | 770.53 | +6.03 [+2.37, +9.67] | 166,347 | 0 | 84 | 81 |

Isolated admission timings in ms. Each row uses 10,800 decisions per pass. Maxima describe the sampled host runs.

| Z | Arm | P50 pass 1 / 2 | P95 pass 1 / 2 | P99 pass 1 / 2 | Max pass 1 / 2 |
|---:|---|---:|---:|---:|---:|
| 3 | `DETA_Exact` | 0.00080 / 0.00080 | 0.00110 / 0.00110 | 0.00120 / 0.00120 | 0.01110 / 0.00580 |
| 3 | `DETA_Greedy` | 0.00070 / 0.00070 | 0.00100 / 0.00100 | 0.00120 / 0.00110 | 0.00580 / 0.00460 |
| 6 | `DETA_Exact` | 0.00130 / 0.00130 | 0.00180 / 0.00180 | 0.00210 / 0.00210 | 0.00730 / 0.00670 |
| 6 | `DETA_Greedy` | 0.00120 / 0.00120 | 0.00170 / 0.00170 | 0.00200 / 0.00200 | 0.01140 / 0.00730 |
| 9 | `DETA_Exact` | 0.00160 / 0.00160 | 0.00230 / 0.00230 | 0.00270 / 0.00270 | 0.00740 / 0.02230 |
| 9 | `DETA_Greedy` | 0.00160 / 0.00160 | 0.00230 / 0.00230 | 0.00270 / 0.00270 | 0.01770 / 0.05160 |
| 12 | `DETA_Exact` | 0.00190 / 0.00190 | 0.00280 / 0.00270 | 0.00330 / 0.00330 | 0.04460 / 0.02970 |
| 12 | `DETA_Greedy` | 0.00190 / 0.00190 | 0.00280 / 0.00280 | 0.00330 / 0.00320 | 0.02220 / 0.02520 |
| 15 | `DETA_Exact` | 0.00210 / 0.00210 | 0.00310 / 0.00310 | 0.00370 / 0.00370 | 0.00820 / 0.00910 |
| 15 | `DETA_Greedy` | 0.00210 / 0.00210 | 0.00320 / 0.00320 | 0.00370 / 0.00380 | 0.00680 / 0.00760 |

Largest Greedy P99 at Z=12,15 across both passes is 0.00380 ms. The uncapped Exact selector has an exponential worst case.

## Reproducibility

Each clean pass ran 2,010 episodes and 248 native checks. Both passes matched bit-exactly. Combined runner wall time was 11.17 s. Untimed canonical SHA-256 `41396ed4eaaa085f4ddb979c024ce1c03c240f11856a456fceb72b4468b49ca4`.

Reproduce with `python -B experiments/system_evolution_v9/l3_pristine_adaptive/run_p04_v9.py`. The evidence is F1/F2 discrete theory and simulation under the stated clearance, refuge and interlock model.
