# P02 Package B · benchmark results

Runner wall time: **26.30 s** (includes all computation; excludes final writes).

## ME-01 · paired out-of-distribution panel

Labels ending in `Verbatim` identify the intended algorithm, not author-code or publication-stack parity. See [audit and interpretation](VDA5050_AND_PROTOCOL_MAPPING.md).

DEV selected raw α = **0.25**, normalized α = **0.5**, θ = **1.05**. MesoTE coefficients frozen.

| Arm | On time (%) | Jobs/min | Censored mean tardiness (s) | Mean ms | Mean within-episode P99 ms | Unfinished | Batch vetoes |
|---|---:|---:|---:|---:|---:|---:|---:|
| MesoTE_Flow_Full | 54.92 | 15.152 | 18.043 | 4.434 | 38.663 | 47 | 0 |
| FlowBased_Verbatim | 21.58 | 5.708 | 42.663 | 0.150 | 0.318 | 764 | 0 |
| D_TPTS_Verbatim | 39.67 | 15.537 | 11.381 | 0.677 | 4.000 | 18 | 0 |
| DAD_Theta_Verbatim | 40.58 | 15.536 | 11.408 | 0.682 | 3.910 | 18 | 0 |
| RMCA_Verbatim | 47.75 | 15.759 | 9.460 | 1.862 | 31.945 | 1 | 0 |
| DTPTS_Normalized_Open | 40.25 | 15.536 | 11.271 | 0.678 | 3.999 | 18 | 0 |
| Drop_MesoShadowPrice | 54.75 | 14.955 | 18.432 | 3.123 | 29.798 | 62 | 0 |

**Inference.** Full minus comparator, pooled: on-time rate in percentage points. CIs are paired percentile seed-cluster CIs, not simultaneous. Holm covers all 72 primary-panel tests including strata and timing; `result.json` has every test.

| Comparator | Δ pp | 95% CI | Exact p | Holm p |
|---|---:|---|---:|---:|
| FlowBased_Verbatim | +33.333 | [+30.167, +36.583] | 0.00195 | 0.14062 |
| D_TPTS_Verbatim | +15.250 | [+11.500, +19.000] | 0.00195 | 0.14062 |
| DAD_Theta_Verbatim | +14.333 | [+10.833, +18.167] | 0.00195 | 0.14062 |
| RMCA_Verbatim | +7.167 | [+4.167, +10.000] | 0.00586 | 0.14062 |
| DTPTS_Normalized_Open | +14.667 | [+10.917, +18.500] | 0.00195 | 0.14062 |
| Drop_MesoShadowPrice | +0.167 | [-1.667, +1.750] | 0.76562 | 1.00000 |

Isolating the normalized DAD gate against the same open allocator: Δ on-time +0.333 pp [-0.583, +1.167] (Holm p=1.00000); Δ censored tardiness +0.137 s [-0.063, +0.362] (Holm p=0.62500). Holm correction across four gate-effect tests.

Full's pooled on-time point estimate is **higher** than Flow's; 0 of 72 tests survive Holm. No positive claim follows from an interval spanning zero or from only a point estimate. Safety: 0 executed batch conflicts under the shared admission rule. Liveness: unfinished counts and terminal no-progress counts are not deadlock proofs. Efficiency: unfinished jobs count as non-on-time; censored tardiness is a lower bound when work remains.

## ME-02 · controlled timing-representation ablation

| σ (s) | Double tard. | Single tard. | Fine tard. | Gaussian tard. |
|---:|---:|---:|---:|---:|
| 0 | 0.136 | 0.183 | 0.116 | 0.084 |
| 2 | 0.088 | 0.136 | 0.098 | 0.064 |
| 5 | 0.064 | 0.111 | 0.039 | 0.064 |
| 10 | 0.091 | 0.097 | 0.042 | 0.079 |

0 of 24 ME-02 tests survive Holm. The independent queue ablation isolates the temporal price representation; it is not a replacement-core experiment.

## ME-03 · continuous FIFO intervention

Across **420** paired insertion/removal interventions: Pearson **0.834** [0.812, 0.869]; Spearman **0.861** [0.830, 0.892]; slope **0.586** [0.539, 0.630] s/price unit. Intercept -0.074 s; RMSE 0.917 s. Zero-price positive-delay cases: 9. This tests calibration, not a uniform residual certificate.

## ME-04 · exact finite-library route gap and separate Theorem 1 experiment

| N | M | Optimum | Full gap % | Flow-wave gap % | RMCA-wave gap % | Thm 1 β ratio | Thm 1 ℓ2 ratio |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 8 | 114 | 6.14 | 28.95 | 56.14 | 0.0000 | 0.0000 |
| 5 | 10 | 61 | 26.23 | 52.46 | 77.05 | 0.0000 | 0.0000 |
| 6 | 12 | 65 | 3.08 | 260.00 | 207.69 | 0.0000 | 0.0000 |
| 7 | 14 | 86 | 40.70 | 84.88 | 100.00 | 0.0000 | 0.0000 |
| 8 | 16 | 112 | 108.04 | 267.86 | 298.21 | 0.0000 | 0.0000 |

HiGHS status 0 and zero reported MIP gap required for every MILP. Full gaps are conditional on fixing its choices and retiming launches. The MILP objective and the frozen Theorem 1 surrogate are different. Flow/RMCA wave scores are restricted projections, not end-to-end author baselines. Theorem 1 Pass-1 ratios on the coupon domains are all 0 (within numerical tolerance); an engineered two-option witness attains 0.999 of the β-weighted bound.

## ME-05 · finite observed Pareto set

`MesoTE_Flow_Full`, `FlowBased_Verbatim`, `D_TPTS_Verbatim`, `DAD_Theta_Verbatim`, `RMCA_Verbatim`, `DTPTS_Normalized_Open`, `Drop_MesoShadowPrice`. The table above gives all four objectives. Dominance is point-estimate only and latency is host-dependent.

## End-to-end property checks

**3650 cases; zero bound violations.** Ratios are error/bound (positive denominators only).

| Bound | Total | Zero denominator | Mean ratio | P95 | Max |
|---|---:|---:|---:|---:|---:|
| hard_occupancy_l1 | 3600 | 1219 | 0.96896 | 1.00000 | 1.00000 |
| hard_price_infty | 3600 | 1219 | 0.86180 | 1.00000 | 1.00000 |
| soft_occupancy_l1 | 3600 | 600 | 0.82302 | 1.00000 | 1.00000 |
| soft_price_infty | 3600 | 600 | 0.84033 | 1.00000 | 1.00000 |
| ceil_two_offset_crossings | 3600 | 600 | 0.78900 | 1.00000 | 1.00000 |
| ceil_hard_price_infty_epsilon_only | 3600 | 600 | 0.66595 | 1.00000 | 1.00000 |
| assignment_exact_oscillation | 3600 | 1370 | 0.13955 | 0.53619 | 0.99305 |
| assignment_price_only | 3600 | 1213 | 0.06519 | 0.31600 | 0.42637 |
| finite_batch_queue_wait | 3600 | 0 | 0.15799 | 0.55875 | 0.98647 |
| actual_delivery_with_observed_price | 3600 | 0 | 0.00128 | 0.00789 | 0.13758 |
| actual_delivery_end_to_end_epsilon_only | 3600 | 0 | 0.00128 | 0.00789 | 0.13758 |
| sharp_assignment_and_calibrated_delivery | 50 | 0 | 0.96138 | 0.99999 | 1.00000 |

## ME-07 · prior W1 only

W1 was not rerun. The historical M1 Full−Flow on-time advantage was **+4.3944 pp** (grid), **+5.0833 pp** (K2), and **+0.7200 pp** (seven railway shifts). W1 DEV railway Full−Flow was **−0.2364 pp [−0.9031, +0.4728]**, exact p=0.580078125; Full−Drop **−0.2347 pp [−0.6463, +0.1803]**. Main-junction capacity 2→1 increased Full−Drop by **+2.8274 pp [+1.0863, +4.7024]**, exact p=0.013671875, Holm p=0.041015625. Bypass and service-position relief effects were **−0.5952 pp [−2.1432, +0.9821]** and **+0.2381 pp [−1.7411, +2.4256]**. [W1 report, line 3](../../experiments/decoupled_v6/l3_l4_mesoteflow_theory/run_p02_deepening.py).

## ME-08 · VDA 5050 v2.1.0

See the [normative mapping table](VDA5050_AND_PROTOCOL_MAPPING.md). No protocol or hardware certification.

## Submission decision

