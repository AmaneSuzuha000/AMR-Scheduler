# P03 | Scarcity-aware and learning-augmented online dispatch with four-branch kitting

Windows runner: 5,520 OOD episode records (5,400 main + 120 ablation), 10 full-information MILPs, 400 scaling rows. Elapsed through analysis: **64.47 s**. Python 3.14.2, NumPy 2.4.5, SciPy 1.17.1; 8 workers / 32 logical CPUs. DEV checkpoint `10b539fc0af8e1c325c286a67da6170288b495101e0ce7861784a206a19000e5`. See [the originality addendum](DECOUPLED_V6_SUMMARY_MANIFEST.json).

Untimed outcome SHA-256: `3d3ef9bf07879e6894b93a2aedd6f20c658bbcc593395b5d60ec903236757aa0`. Matched a second independent execution with the same code hashes.

## Result in one table

**Best observed mean among online methods**, not a significance claim. Higher throughput and on-time rate are better; the other three columns are minimized. Metrics can favor different policies.

| Regime | Kit throughput | On time | Censored tardiness | Kitting wait | Heavy misallocation |
|---|---|---|---|---|---|
| Steady | OR/LVFA/NNVFA | NNVFA | NNVFA | NNVFA | OR |
| Surge | NNVFA | NNVFA | NNVFA | OR | OR |
| Mix Shift | NNVFA | NNVFA | NNVFA | NNVFA | OR |

### Pooled marginal means

| Policy | Kits | On time % | Tardiness s | Kitting wait s | Heavy % | Unfinished kits | Background moved | Idle H·ticks when H queued |
|---|---|---|---|---|---|---|---|---|
| Nearest | 8.50 | 70.35 | 42.31 | 77.99 | 16.52 | 1.84 | 19.37 | 0.00 |
| EDF | 8.62 | 70.28 | 40.81 | 75.07 | 14.65 | 1.72 | 19.46 | 0.00 |
| OR | 9.48 | 79.35 | 24.80 | 65.18 | 6.69 | 0.85 | 19.33 | 4.07 |
| DFL | 8.81 | 75.95 | 34.82 | 70.20 | 15.92 | 1.52 | 20.32 | 0.86 |
| LVFA | 9.68 | 79.86 | 22.13 | 67.24 | 12.85 | 0.66 | 20.02 | 4.14 |
| NNVFA | 9.88 | 81.79 | 16.73 | 64.03 | 9.80 | 0.45 | 19.87 | 5.51 |
| LPFA | 8.00 | 72.56 | 49.17 | 67.36 | 23.65 | 2.33 | 19.41 | 9.73 |
| NNPFA | 8.62 | 74.28 | 41.77 | 69.28 | 18.40 | 1.71 | 20.43 | 8.54 |
| Rollout | 8.82 | 73.89 | 35.02 | 71.97 | 14.26 | 1.51 | 19.91 | 1.38 |
| Hindsight | 8.83 | 74.71 | 33.92 | 70.71 | 13.10 | 1.51 | 19.87 | 1.43 |

### Steady marginal means

| Policy | Kits | On time % | Tardiness s | Kitting wait s | Heavy % | Unfinished kits | Background moved | Idle H·ticks when H queued |
|---|---|---|---|---|---|---|---|---|
| Nearest | 5.84 | 82.04 | 16.71 | 63.21 | 7.81 | 0.36 | 12.63 | 0.00 |
| EDF | 5.78 | 82.53 | 16.13 | 61.36 | 7.49 | 0.42 | 12.65 | 0.00 |
| OR | 6.20 | 93.98 | 3.37 | 51.66 | 1.89 | 0.00 | 12.78 | 1.49 |
| DFL | 6.14 | 93.94 | 4.66 | 54.04 | 9.23 | 0.06 | 12.80 | 0.82 |
| LVFA | 6.20 | 95.41 | 2.37 | 50.62 | 7.16 | 0.00 | 12.78 | 1.01 |
| NNVFA | 6.20 | 95.70 | 1.95 | 49.62 | 4.13 | 0.00 | 12.76 | 1.09 |
| LPFA | 6.14 | 94.55 | 5.32 | 52.69 | 8.10 | 0.06 | 12.78 | 1.51 |
| NNPFA | 6.07 | 92.95 | 8.60 | 53.87 | 8.18 | 0.13 | 12.78 | 1.87 |
| Rollout | 5.96 | 87.64 | 11.16 | 57.82 | 7.64 | 0.24 | 12.70 | 0.79 |
| Hindsight | 5.94 | 88.99 | 9.96 | 56.01 | 6.40 | 0.26 | 12.73 | 0.53 |

### Surge marginal means

| Policy | Kits | On time % | Tardiness s | Kitting wait s | Heavy % | Unfinished kits | Background moved | Idle H·ticks when H queued |
|---|---|---|---|---|---|---|---|---|
| Nearest | 10.90 | 56.98 | 67.14 | 94.24 | 27.90 | 3.30 | 26.29 | 0.00 |
| EDF | 11.16 | 56.91 | 64.16 | 87.35 | 26.85 | 3.04 | 26.27 | 0.00 |
| OR | 12.08 | 65.90 | 49.88 | 77.46 | 13.16 | 2.12 | 25.69 | 5.04 |
| DFL | 10.87 | 57.38 | 67.58 | 83.39 | 24.95 | 3.33 | 28.04 | 0.63 |
| LVFA | 12.50 | 62.22 | 47.62 | 85.29 | 22.17 | 1.70 | 27.32 | 5.34 |
| NNVFA | 13.01 | 67.30 | 34.13 | 77.68 | 18.36 | 1.19 | 27.06 | 8.36 |
| LPFA | 9.08 | 50.25 | 96.04 | 81.17 | 40.73 | 5.12 | 26.24 | 15.86 |
| NNPFA | 10.41 | 54.86 | 79.35 | 84.27 | 32.47 | 3.79 | 28.37 | 14.41 |
| Rollout | 11.52 | 60.22 | 56.17 | 84.49 | 25.39 | 2.68 | 27.28 | 2.18 |
| Hindsight | 11.45 | 60.69 | 56.22 | 84.28 | 24.16 | 2.75 | 27.09 | 1.86 |

### Mix Shift marginal means

| Policy | Kits | On time % | Tardiness s | Kitting wait s | Heavy % | Unfinished kits | Background moved | Idle H·ticks when H queued |
|---|---|---|---|---|---|---|---|---|
| Nearest | 8.74 | 72.04 | 43.07 | 76.52 | 13.86 | 1.86 | 19.19 | 0.00 |
| EDF | 8.91 | 71.39 | 42.14 | 76.48 | 9.60 | 1.69 | 19.46 | 0.00 |
| OR | 10.16 | 78.16 | 21.14 | 66.41 | 5.03 | 0.44 | 19.52 | 5.69 |
| DFL | 9.43 | 76.53 | 32.22 | 73.16 | 13.60 | 1.17 | 20.13 | 1.12 |
| LVFA | 10.33 | 81.96 | 16.40 | 65.81 | 9.24 | 0.27 | 19.95 | 6.07 |
| NNVFA | 10.44 | 82.36 | 14.11 | 64.78 | 6.92 | 0.16 | 19.80 | 7.09 |
| LPFA | 8.79 | 72.90 | 46.13 | 68.22 | 22.11 | 1.81 | 19.21 | 11.82 |
| NNPFA | 9.38 | 75.03 | 37.36 | 69.69 | 14.55 | 1.22 | 20.12 | 9.33 |
| Rollout | 9.00 | 73.83 | 37.72 | 73.61 | 9.75 | 1.60 | 19.77 | 1.18 |
| Hindsight | 9.09 | 74.44 | 35.59 | 71.83 | 8.76 | 1.51 | 19.78 | 1.91 |

## Is scarcity actually binding?

Below, the spread is the max minus min across the nine online policy means in a regime. A nonzero spread refutes complete KPI saturation but does not establish statistical separation or distinguish every pair. The zero-spread count is computed over the 18 factorial cells per regime. Heavy contention is undefined for the homogeneous control.

| Regime | Metric | Mean spread | All-online ties / applicable cells |
|---|---|---|---|
| Steady | throughput | 0.417 | 11/18 |
| Steady | on_time_pp | 13.664 | 10/18 |
| Steady | tardiness_s | 14.761 | 10/18 |
| Steady | kitting_wait_s | 13.595 | 0/18 |
| Steady | heavy_misallocation_pp | 7.334 | 0/9 |
| Surge | throughput | 3.928 | 0/18 |
| Surge | on_time_pp | 17.055 | 0/18 |
| Surge | tardiness_s | 61.911 | 0/18 |
| Surge | kitting_wait_s | 16.780 | 0/18 |
| Surge | heavy_misallocation_pp | 27.571 | 0/9 |
| Mix Shift | throughput | 1.700 | 4/18 |
| Mix Shift | on_time_pp | 10.973 | 0/18 |
| Mix Shift | tardiness_s | 32.018 | 0/18 |
| Mix Shift | kitting_wait_s | 11.735 | 0/18 |
| Mix Shift | heavy_misallocation_pp | 17.081 | 0/9 |

## Paired inference and ablations

Primary family: eight contrasts against EDF and six against OR across five KPIs. Regime contrasts are a separately corrected exploratory family. Mechanism comparisons are a separate exploratory family (heterogeneous / nested / stochastic, all regimes). Pair rows by seed; average common applicable cells within each seed before inference. Bootstrap 10,000 paired seed-cluster resamples; intervals are unadjusted percentile intervals. Exact signed-rank uses average ties and exhaustively flips nonzero paired ranks; tests use Holm–Bonferroni. If either method has no observed waiting cohort in a cell, that paired cell is omitted for waiting only. Algorithmic winners are not used to select tests. Full seed-differences and tests are in `result.json`.
- **primary**: 0 / 70 Holm rejections. With ten seeds the smallest possible two-sided exact p is 0.001953; first Holm threshold is 0.000714.
- **regime_exploratory**: 0 / 210 Holm rejections. With ten seeds the smallest possible two-sided exact p is 0.001953; first Holm threshold is 0.000238.
- **ablation_exploratory**: 1 / 20 Holm rejections. With ten seeds the smallest possible two-sided exact p is 0.001953; first Holm threshold is 0.002500.

Non-rejection with ten seed clusters is not evidence of equivalence. A method can rank first on wait by finishing fewer challenging kits; compare its throughput, the wait cohort size and the right-censored tardiness before interpreting the rank.

### Pooled contrasts against analytical OR

| Scope | Policy − reference | Metric | Δ mean | paired 95% CI | n | Exact p | Holm p |
|---|---|---|---|---|---|---|---|
| Pooled | DFL − OR | throughput | -0.669 | [-0.861, -0.485] | 10 | 0.0020 | 0.1367 |
| Pooled | DFL − OR | on_time_pp | -3.397 | [-4.863, -1.981] | 10 | 0.0039 | 0.1602 |
| Pooled | DFL − OR | tardiness_s | 10.022 | [6.820, 13.525] | 10 | 0.0020 | 0.1367 |
| Pooled | DFL − OR | kitting_wait_s | 5.021 | [2.099, 9.206] | 10 | 0.0039 | 0.1602 |
| Pooled | DFL − OR | heavy_misallocation_pp | 9.231 | [7.862, 10.891] | 10 | 0.0020 | 0.1367 |
| Pooled | LVFA − OR | throughput | 0.194 | [0.094, 0.322] | 10 | 0.0078 | 0.2500 |
| Pooled | LVFA − OR | on_time_pp | 0.515 | [-0.620, 1.794] | 10 | 0.6250 | 1.0000 |
| Pooled | LVFA − OR | tardiness_s | -2.666 | [-4.476, -0.532] | 10 | 0.0488 | 0.9766 |
| Pooled | LVFA − OR | kitting_wait_s | 2.062 | [-0.163, 4.257] | 10 | 0.1602 | 1.0000 |
| Pooled | LVFA − OR | heavy_misallocation_pp | 6.161 | [4.960, 7.418] | 10 | 0.0020 | 0.1367 |
| Pooled | NNVFA − OR | throughput | 0.402 | [0.272, 0.567] | 10 | 0.0020 | 0.1367 |
| Pooled | NNVFA − OR | on_time_pp | 2.441 | [1.278, 3.609] | 10 | 0.0098 | 0.3027 |
| Pooled | NNVFA − OR | tardiness_s | -8.064 | [-10.253, -5.579] | 10 | 0.0039 | 0.1602 |
| Pooled | NNVFA − OR | kitting_wait_s | -1.148 | [-3.387, 1.328] | 10 | 0.3223 | 1.0000 |
| Pooled | NNVFA − OR | heavy_misallocation_pp | 3.108 | [2.198, 3.990] | 10 | 0.0020 | 0.1367 |
| Pooled | LPFA − OR | throughput | -1.480 | [-2.193, -0.906] | 10 | 0.0020 | 0.1367 |
| Pooled | LPFA − OR | on_time_pp | -6.783 | [-9.184, -4.374] | 10 | 0.0020 | 0.1367 |
| Pooled | LPFA − OR | tardiness_s | 24.370 | [15.800, 33.932] | 10 | 0.0020 | 0.1367 |
| Pooled | LPFA − OR | kitting_wait_s | 2.183 | [-1.126, 5.689] | 10 | 0.1934 | 1.0000 |
| Pooled | LPFA − OR | heavy_misallocation_pp | 16.953 | [13.873, 19.848] | 10 | 0.0020 | 0.1367 |
| Pooled | NNPFA − OR | throughput | -0.861 | [-1.172, -0.591] | 10 | 0.0020 | 0.1367 |
| Pooled | NNPFA − OR | on_time_pp | -5.067 | [-7.380, -2.662] | 10 | 0.0098 | 0.3027 |
| Pooled | NNPFA − OR | tardiness_s | 16.970 | [11.321, 23.232] | 10 | 0.0020 | 0.1367 |
| Pooled | NNPFA − OR | kitting_wait_s | 4.099 | [1.582, 6.792] | 10 | 0.0137 | 0.3828 |
| Pooled | NNPFA − OR | heavy_misallocation_pp | 11.706 | [9.790, 13.720] | 10 | 0.0020 | 0.1367 |
| Pooled | Rollout − OR | throughput | -0.657 | [-0.844, -0.474] | 10 | 0.0020 | 0.1367 |
| Pooled | Rollout − OR | on_time_pp | -5.453 | [-6.796, -3.966] | 10 | 0.0020 | 0.1367 |
| Pooled | Rollout − OR | tardiness_s | 10.218 | [6.557, 14.010] | 10 | 0.0039 | 0.1602 |
| Pooled | Rollout − OR | kitting_wait_s | 6.797 | [2.596, 10.984] | 10 | 0.0273 | 0.6836 |
| Pooled | Rollout − OR | heavy_misallocation_pp | 7.568 | [5.789, 9.361] | 10 | 0.0020 | 0.1367 |

### Mechanism contrasts (full minus ablated)

| Scope | Policy − reference | Metric | Δ mean | paired 95% CI | n | Exact p | Holm p |
|---|---|---|---|---|---|---|---|
| Nested, hetero, stochastic | OR − No scarcity | throughput | 0.000 | [0.000, 0.000] | 10 | 1.0000 | 1.0000 |
| Nested, hetero, stochastic | OR − No scarcity | on_time_pp | 1.078 | [-1.436, 2.909] | 10 | 0.2656 | 1.0000 |
| Nested, hetero, stochastic | OR − No scarcity | tardiness_s | 0.870 | [-0.000, 2.010] | 10 | 0.1230 | 1.0000 |
| Nested, hetero, stochastic | OR − No scarcity | kitting_wait_s | -0.009 | [-2.017, 1.865] | 10 | 0.8457 | 1.0000 |
| Nested, hetero, stochastic | OR − No scarcity | heavy_misallocation_pp | -8.361 | [-10.545, -6.151] | 10 | 0.0020 | 0.0391 |
| Nested, hetero, stochastic | OR − No join value | throughput | 0.167 | [0.000, 0.367] | 10 | 0.2500 | 1.0000 |
| Nested, hetero, stochastic | OR − No join value | on_time_pp | 4.597 | [1.968, 7.150] | 10 | 0.0273 | 0.4648 |
| Nested, hetero, stochastic | OR − No join value | tardiness_s | -5.503 | [-8.428, -2.675] | 10 | 0.0117 | 0.2109 |
| Nested, hetero, stochastic | OR − No join value | kitting_wait_s | -8.901 | [-11.907, -5.729] | 10 | 0.0039 | 0.0742 |
| Nested, hetero, stochastic | OR − No join value | heavy_misallocation_pp | 0.558 | [-0.571, 1.760] | 10 | 0.6250 | 1.0000 |
| Nested, hetero, stochastic | Rollout − Fixed weight | throughput | 0.000 | [0.000, 0.000] | 10 | 1.0000 | 1.0000 |
| Nested, hetero, stochastic | Rollout − Fixed weight | on_time_pp | 0.260 | [-1.848, 2.746] | 10 | 1.0000 | 1.0000 |
| Nested, hetero, stochastic | Rollout − Fixed weight | tardiness_s | -0.176 | [-0.997, 0.678] | 10 | 0.6250 | 1.0000 |
| Nested, hetero, stochastic | Rollout − Fixed weight | kitting_wait_s | 0.067 | [-1.761, 1.850] | 10 | 0.8457 | 1.0000 |
| Nested, hetero, stochastic | Rollout − Fixed weight | heavy_misallocation_pp | 0.050 | [-0.913, 1.255] | 10 | 0.8203 | 1.0000 |
| Nested, hetero, stochastic | Rollout − No future | throughput | 0.000 | [0.000, 0.000] | 10 | 1.0000 | 1.0000 |
| Nested, hetero, stochastic | Rollout − No future | on_time_pp | 1.321 | [-1.753, 4.469] | 10 | 0.5469 | 1.0000 |
| Nested, hetero, stochastic | Rollout − No future | tardiness_s | -0.364 | [-1.429, 0.732] | 10 | 0.7344 | 1.0000 |
| Nested, hetero, stochastic | Rollout − No future | kitting_wait_s | -0.304 | [-2.346, 1.779] | 10 | 0.9219 | 1.0000 |
| Nested, hetero, stochastic | Rollout − No future | heavy_misallocation_pp | -1.997 | [-4.956, 0.636] | 10 | 0.2324 | 1.0000 |

### What failed, and where

- **DFL:** DEV surrogate regret fell, yet pooled OOD it completed 8.81 kits against OR’s 9.48, with 75.95% versus 79.35% on time. It moved 20.32 background jobs versus 19.33. The objective and slate-to-Hungarian deployment shift are plausible explanations for the service mix, not isolated causal results.
- **Value methods:** NNVFA − OR throughput was 0.402 kits (unadjusted paired 95% CI [0.272, 0.567]), and tardiness changed by -8.06 s. The tradeoff was Heavy contention: 6.69% for OR, 9.80% for NNVFA and 12.85% for LVFA. Neither value arm wins all metrics.
- **Policy methods:** Surge LPFA and NNPFA left 5.12 and 3.79 kits unfinished, versus 2.12 for OR. Their Heavy contention was 40.73% and 32.47%, versus 13.16% for OR. They also accumulated more Heavy robot-idle ticks with Heavy jobs in the queue. The learned scoring/hold balance did not translate into service gains under this surge.
- **Lookahead:** Rollout completed 8.82 kits pooled and the realized-release lookahead completed 8.83, against OR’s 9.48. True release information did not turn the restricted slate and approximate rollout into a reliable performance bound. Turning off forecasts or confidence adaptation produced no Holm-resolved effect in their tested slice. Forecast quality alone therefore should not be blamed for the full shortfall.
- **Scarcity/joins:** In the nested stochastic slice, keeping the scarcity term reduced Heavy contention by 8.36 percentage points (Holm p=0.0391), without a resolved throughput or deadline gain. The fork–join edge-local marginal can be inaccurate when several siblings dispatch together; the join-term ablation did not clear Holm correction.

## Factor robustness and descriptive winners

All 54 cells contain all ten seeds and all ten main arms. In the homogeneous control all robots have identical speed and capabilities; its three matrix labels are duplicate controls by construction. This gives equal total weight to the two fleet settings and avoids pretending the three matrix labels are different in the homogeneous fleet. Heavy metrics use the heterogeneous cells only. Compare sample means; 54-cell ranks carry no significance claim.

| Regime | Fleet | Compatibility | Transport | Throughput | On time | Tardiness | Wait | Heavy |
|---|---|---|---|---|---|---|---|---|
| Steady | Homogeneous | Strict Nested | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Strict Nested | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Strict Nested | Congestion | OR/DFL/LVFA/NNVFA | NNVFA | NNVFA | NNVFA | — |
| Steady | Homogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Partial Overlap | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Partial Overlap | Congestion | OR/DFL/LVFA/NNVFA | NNVFA | NNVFA | NNVFA | — |
| Steady | Homogeneous | Asymmetric Specialized | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Asymmetric Specialized | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | — |
| Steady | Homogeneous | Asymmetric Specialized | Congestion | OR/DFL/LVFA/NNVFA | NNVFA | NNVFA | NNVFA | — |
| Steady | Heterogeneous | Strict Nested | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | DFL | OR |
| Steady | Heterogeneous | Strict Nested | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | OR | OR |
| Steady | Heterogeneous | Strict Nested | Congestion | OR/LVFA/NNVFA | NNVFA | LVFA | LVFA | OR |
| Steady | Heterogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | LVFA | Nearest/EDF/LVFA/NNVFA/LPFA/NNPFA |
| Steady | Heterogeneous | Partial Overlap | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/NNVFA/LPFA/Rollout | Nearest/EDF/OR/DFL/NNVFA/LPFA/Rollout | EDF | OR |
| Steady | Heterogeneous | Partial Overlap | Congestion | OR/LVFA/NNVFA | LVFA | LVFA | LVFA | OR |
| Steady | Heterogeneous | Asymmetric Specialized | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | Rollout | OR |
| Steady | Heterogeneous | Asymmetric Specialized | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/Rollout | EDF/OR/DFL/LVFA/NNVFA/Rollout | EDF/OR/DFL/LVFA/NNVFA/Rollout | OR | OR |
| Steady | Heterogeneous | Asymmetric Specialized | Congestion | OR/LVFA/NNVFA/LPFA | NNVFA | LVFA | NNVFA | OR |
| Surge | Homogeneous | Strict Nested | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | EDF | OR | Rollout | — |
| Surge | Homogeneous | Strict Nested | Stochastic | Rollout | OR | OR | EDF | — |
| Surge | Homogeneous | Strict Nested | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Surge | Homogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | EDF | OR | Rollout | — |
| Surge | Homogeneous | Partial Overlap | Stochastic | Rollout | OR | OR | EDF | — |
| Surge | Homogeneous | Partial Overlap | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Surge | Homogeneous | Asymmetric Specialized | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | EDF | OR | Rollout | — |
| Surge | Homogeneous | Asymmetric Specialized | Stochastic | Rollout | OR | OR | EDF | — |
| Surge | Homogeneous | Asymmetric Specialized | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Surge | Heterogeneous | Strict Nested | Deterministic | EDF/OR/LVFA/NNVFA/Rollout | Rollout | Rollout | Rollout | OR |
| Surge | Heterogeneous | Strict Nested | Stochastic | EDF | OR | OR | OR | OR |
| Surge | Heterogeneous | Strict Nested | Congestion | NNVFA | NNVFA | NNVFA | LPFA | OR |
| Surge | Heterogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | Rollout | Rollout | EDF | LVFA |
| Surge | Heterogeneous | Partial Overlap | Stochastic | EDF | OR | OR | Rollout | NNVFA |
| Surge | Heterogeneous | Partial Overlap | Congestion | NNVFA | NNVFA | NNVFA | LPFA | DFL |
| Surge | Heterogeneous | Asymmetric Specialized | Deterministic | EDF/OR/DFL/NNVFA/Rollout | NNVFA | Rollout | Rollout | OR |
| Surge | Heterogeneous | Asymmetric Specialized | Stochastic | Rollout | OR | OR | Rollout | OR |
| Surge | Heterogeneous | Asymmetric Specialized | Congestion | NNVFA | NNVFA | NNVFA | LPFA | OR |
| Mix Shift | Homogeneous | Strict Nested | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | EDF/DFL | EDF/DFL | EDF | — |
| Mix Shift | Homogeneous | Strict Nested | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | OR | Rollout | Rollout | — |
| Mix Shift | Homogeneous | Strict Nested | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Mix Shift | Homogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | EDF/DFL | EDF/DFL | EDF | — |
| Mix Shift | Homogeneous | Partial Overlap | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | OR | Rollout | Rollout | — |
| Mix Shift | Homogeneous | Partial Overlap | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Mix Shift | Homogeneous | Asymmetric Specialized | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | EDF/DFL | EDF/DFL | EDF | — |
| Mix Shift | Homogeneous | Asymmetric Specialized | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | OR | Rollout | Rollout | — |
| Mix Shift | Homogeneous | Asymmetric Specialized | Congestion | NNVFA | NNVFA | NNVFA | LPFA | — |
| Mix Shift | Heterogeneous | Strict Nested | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/NNPFA/Rollout | LVFA | LVFA | DFL | OR |
| Mix Shift | Heterogeneous | Strict Nested | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | NNVFA | NNVFA | OR | OR |
| Mix Shift | Heterogeneous | Strict Nested | Congestion | NNVFA | NNVFA | NNVFA | LPFA | OR |
| Mix Shift | Heterogeneous | Partial Overlap | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/LPFA/NNPFA/Rollout | EDF | EDF | EDF | NNVFA |
| Mix Shift | Heterogeneous | Partial Overlap | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | OR | OR | Rollout | NNVFA |
| Mix Shift | Heterogeneous | Partial Overlap | Congestion | LVFA | LVFA | LVFA | LVFA | LVFA |
| Mix Shift | Heterogeneous | Asymmetric Specialized | Deterministic | Nearest/EDF/OR/DFL/LVFA/NNVFA/NNPFA/Rollout | LVFA | DFL | EDF | OR |
| Mix Shift | Heterogeneous | Asymmetric Specialized | Stochastic | Nearest/EDF/OR/DFL/LVFA/NNVFA/Rollout | LVFA | OR | Rollout | OR |
| Mix Shift | Heterogeneous | Asymmetric Specialized | Congestion | NNVFA | NNVFA | NNVFA | LPFA | OR |

## Fork–join queue and Jensen gap

Let Tᵢₖ be return time relative to kit i release. Let Jᵢ = maxₖ Tᵢₖ and Sᵢ be its assembly start. The join occupies no assembler before Jᵢ. FIFO allocates the first free assembler, breaking simultaneous joins by kit ID; service is 20 s. The observed wait identity is `S − min(T) = [max(T) − min(T)] + [S − max(T)]`, i.e. sibling synchronization plus assembly queueing. Over identical finite cohorts, `E[J] = max(E[Tₖ]) + Jensen gap`. The mean-only sibling spread is `max(E[Tₖ]) − min(E[Tₖ])`; synchronization additionally includes the upper and lower extremum gaps. These are arithmetic identities, not real-factory predictions.

The marginal-only reconstructions hold each observed branch histogram fixed. Independently permuting kit labels (24 replicates) removes pairing in expectation; sorting all four branches together gives comonotone coupling. Because `P(max T ≤ x)=P(all Tₖ≤x)≤minₖ Fₖ(x)`, the comonotone maximum is stochastically smallest for fixed finite marginals; it also minimizes the observed range in expectation because it maximizes the minimum. The equal-means sensitivity translates each branch to the largest mean while preserving centered observations: this is distinct from changing variance or correlation. None of these is a causal intervention on queues or a rerun of the dispatch policy. Branch mix, common shocks, and queueing jointly affect observed correlation.

Table shows analytical OR by regime and transport (heterogeneous nested control). Pooled per-episode Jensen mean and conditional moments are not a global Jensen gap. Branch covariance/correlation matrices, individual variances, paired/unpaired diagnostics, and episode cohort sizes are saved for every arm.

| Regime | Transport | Cohort n | E max s | max E s | Jensen s | Mean ρ | Independent gap s | Comonotone gap s | Equal means gap s | Sync s | Assembly queue s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Steady | Deterministic | 6.20 | 75.33 | 68.63 | 6.70 | -0.09 | 5.98 | 1.71 | 14.60 | 40.32 | 1.49 |
| Steady | Stochastic | 6.20 | 86.11 | 78.37 | 7.75 | -0.08 | 7.41 | 2.01 | 16.47 | 43.35 | 1.60 |
| Steady | Congestion | 6.20 | 127.12 | 112.03 | 15.09 | 0.15 | 19.11 | 4.34 | 30.59 | 70.88 | 1.74 |
| Surge | Deterministic | 14.20 | 92.84 | 86.35 | 6.50 | 0.24 | 11.02 | 0.73 | 17.70 | 45.58 | 4.51 |
| Surge | Stochastic | 13.80 | 116.18 | 105.32 | 10.86 | 0.35 | 19.40 | 2.37 | 23.53 | 54.83 | 3.31 |
| Surge | Congestion | 7.50 | 212.78 | 183.54 | 29.24 | 0.50 | 54.62 | 11.97 | 55.39 | 122.40 | 1.38 |
| Mix Shift | Deterministic | 10.60 | 88.71 | 78.50 | 10.21 | 0.35 | 15.30 | 2.25 | 18.13 | 43.73 | 2.32 |
| Mix Shift | Stochastic | 10.60 | 110.29 | 95.68 | 14.61 | 0.34 | 23.18 | 3.43 | 24.15 | 54.74 | 2.22 |
| Mix Shift | Congestion | 9.10 | 194.81 | 159.83 | 34.97 | 0.37 | 55.85 | 9.96 | 52.64 | 108.34 | 3.34 |


| Regime | Transport | Branch variances (s²) | Mean-only spread s | Lower gap s | Independent sync s | Comonotone sync s | Half-dispersion gap s |
|---|---|---|---|---|---|---|---|
| Steady | Deterministic | 142, 166, 216, 171 | 29.90 | 3.72 | 38.91 | 32.24 | 1.79 |
| Steady | Stochastic | 196, 274, 252, 265 | 29.78 | 5.82 | 42.37 | 32.24 | 1.83 |
| Steady | Congestion | 1109, 1246, 1157, 788 | 42.85 | 12.94 | 77.27 | 50.74 | 4.41 |
| Surge | Deterministic | 231, 554, 769, 430 | 32.43 | 6.66 | 52.59 | 34.71 | 1.39 |
| Surge | Stochastic | 452, 1246, 1234, 881 | 33.40 | 10.57 | 69.12 | 38.75 | 2.55 |
| Surge | Congestion | 3471, 8071, 6673, 4087 | 71.50 | 21.66 | 164.50 | 90.43 | 8.31 |
| Mix Shift | Deterministic | 512, 503, 357, 704 | 25.93 | 7.59 | 51.58 | 30.07 | 3.07 |
| Mix Shift | Stochastic | 1208, 794, 611, 1471 | 29.31 | 10.82 | 66.92 | 35.10 | 5.03 |
| Mix Shift | Congestion | 6405, 4082, 4469, 5065 | 47.86 | 25.51 | 141.84 | 64.95 | 13.07 |

In the congested nested surge cell, synchronization averaged **122.40 s** and assembly queueing **1.38 s**. The observed Jensen gap was **29.24 s**, versus **54.62 s** under independent pairing and **8.31 s** after halving each branch’s centered deviations (quartering variances while keeping means and correlations fixed). This separates a dependence diagnostic from a dispersion diagnostic on the same selected cohort. It does not identify causal mediation or extrapolate to the unobserved returns of unfinished kits.

## Certified small-instance gap

The small reference uses 6–10 robots **and** 6–10 dynamically released jobs, including one kit, under deterministic travel and unlimited assembly. Every policy finishes all jobs in this panel. An independent two-robot, five-job exhaustive enumeration agrees with the MILP fixture. A time-expanded path network has a node per reachable robot/tick/location; charged binary service arcs perform a compatible pickup and delivery, and waiting/termination arcs carry residual flow. One unit of flow originates per robot and each job is covered once. Positive durations and flow conservation prevent overlapping services. Each kit end is constrained above every branch return plus assembly time. The minimized objective is the sum over jobs and kits of `completion − release + 2 max(0, completion − due)` in tick units. HiGHS (SciPy MILP) status, relative gap, dual bound, and evaluated path replay are saved. The rolling reference reoptimizes only then-known pending jobs and their revealed/committed kit siblings, executes starts at the current tick, and is re-solved after new information; it is not the optimal stochastic online policy. The hindsight rollout is not the MILP and may lose to online arms.

Gap % is `100 × (policy cost / certified full-information cost − 1)`. This is exact for this discretization and instance class, not full-information optimality for congestion, stochastic travel, larger arrivals, or single-server assembly.

| Policy | Mean gap % | Maximum gap % |
|---|---|---|
| Rolling_Exact_Known | 4.98 | 15.62 |
| Nearest | 8.38 | 21.43 |
| EDF | 7.00 | 23.68 |
| OR | 5.63 | 15.79 |
| DFL | 13.90 | 47.37 |
| LVFA | 5.17 | 15.79 |
| NNVFA | 4.25 | 15.79 |
| LPFA | 6.81 | 21.05 |
| NNPFA | 6.01 | 15.79 |
| Rollout | 5.06 | 15.79 |
| Hindsight | 3.65 | 10.53 |


| Robots = jobs | Seed | Exact objective | Exact dual | Rolling gap % | Rolling exact solves |
|---|---|---|---|---|---|
| 6 | 3001 | 26.00 | 26.00 | 7.69 | 4 |
| 6 | 3002 | 31.00 | 31.00 | 0.00 | 5 |
| 7 | 3001 | 27.00 | 27.00 | 7.41 | 5 |
| 7 | 3002 | 30.00 | 30.00 | 3.33 | 4 |
| 8 | 3001 | 30.00 | 30.00 | 3.33 | 4 |
| 8 | 3002 | 32.00 | 32.00 | 15.62 | 5 |
| 9 | 3001 | 32.00 | 32.00 | 0.00 | 4 |
| 9 | 3002 | 39.00 | 39.00 | 0.00 | 5 |
| 10 | 3001 | 38.00 | 38.00 | 5.26 | 6 |
| 10 | 3002 | 42.00 | 42.00 | 7.14 | 7 |

## Scaling: standalone latency stress snapshots

Eight-robot OOD episodes are the outcome benchmark. Scaling is a separate single-process latency microbenchmark, not an operating guarantee or a full episode at 300 robots. At n=10/50/100/300, all robots are idle at a fixed surge snapshot with up to 1.5n pending tasks and congestion enabled. Ten paired seeds, randomized method order, one warmup and three timed solves per seed. P95 across the 30 calls includes transport quoting, information updates, matching, and lookahead where applicable. It excludes simulator execution. Rollouts cap the known tail at 14 jobs and forecast at 14 (hindsight: 16), so fixed lookahead does not scale with the full future workload.

| Policy | 10 | 50 | 100 | 300 |
|---|---|---|---|---|
| Nearest | 0.246 | 0.801 | 2.714 | 43.549 |
| EDF | 0.255 | 0.945 | 3.630 | 62.161 |
| OR | 0.236 | 0.911 | 3.547 | 62.996 |
| DFL | 0.336 | 1.013 | 3.967 | 61.775 |
| LVFA | 0.376 | 1.063 | 3.769 | 65.845 |
| NNVFA | 0.416 | 1.503 | 6.338 | 89.181 |
| LPFA | 0.329 | 0.992 | 3.799 | 58.832 |
| NNPFA | 0.362 | 1.485 | 6.730 | 82.551 |
| Rollout | 5.428 | 10.725 | 20.331 | 186.114 |
| Hindsight | 2.822 | 5.244 | 13.408 | 172.150 |

## Model, policies and training contract

- **Standalone boundary.** The only required backend method is `T(agent, origin, dest, t) → (eta_s, cost, feasible)` for a one-leg query at departure in seconds. The conformance suite checks scalar-only substitution end-to-end. Batch quotes and optional execution/state hooks are backend-owned; L4 does not inspect paths or corridors. The deterministic backend requires only a weighted directed graph. The stochastic backend adds mean-preserving lognormal noise to transit plus a separate positive dwell draw; shocks are keyed to task and leg across policies, with a common kit component. The congestion backend uses per-corridor instantaneous committed load, periodic pressure and quadratic delay/toll on fixed shortest paths. It is a mesoscopic abstraction, not a route reservation or collision model. Each match quotes deadheading and loaded legs; transport execution blocks the robot until dropoff.
- **Workload.** Tick = 10 s, 720 s scoring horizon, 530 s nominal arrival window and the same absolute cutoff across policies. Kits form at outside release; four separately dispatched return-ready jobs represent completed upstream processes, with branch-specific lags and additional process delays in Mix Shift. The underlying staging/production line is abstracted, not simulated. Arrival intensities are per-tick Poisson, with more kits and background under the pulse t=16–39. Mix Shift changes H/M/L proportions from `(0.62,0.23,0.15)` to `(0.08,0.18,0.74)` at t=29 in the pulse; the other background mix is `(0.16,0.29,0.55)`. At n=8, H/M/L fleet counts are 2/3/3. Synthetic deadline and stress scales are not calibrated. The steady condition has stationary arrivals before the stop, not statistical stationarity of the finite queue.
- **Common matching.** Every online policy and bounded hindsight use rectangular Hungarian matching with the same compatibility and reachability mask, idle columns, pending jobs and dispatch clock. Nearest ranks on deadhead with an age tie-break; EDF uses due slack plus dispatch duration/age. All actuate only released jobs. Only the exact small reference uses a different solver. The hindsight rollout reads only a capped fragment of the future release list; it does not reveal stochastic travel realizations.
- **Analytical OR.** Adds a finite difference of the convex sum of squared normalized capability shortages, approximating one edge’s use of future valuable compatible capacity. It penalizes using a robot on a lower-class job when it can serve fewer-substitute higher-class demand. It subtracts an estimate of the change in the maximum completion forecast if this branch is deferred by 30 s, amplified when siblings are complete or the deadline is near. The finite difference is exact for the surrogate potential perturbation, not an exact dual price for this matching or a guarantee for joint decisions. The ablations remove only one term at a time.
- **Counterfactual DFL.** On DEV OR states, hold the revealed state fixed, vary the joint matching, then resolve through the same deterministic forecast model with the recorded six-tick DEV release suffix. Each outcome is scored by task and kit completion cost. Fit a linear matching scorer by minimizing slate softmax expected decision regret (DAL-style finite candidate surrogate, not SPO+ and not regression on raw travel cost). At evaluation the edge scores are minimized by Hungarian assignment over all feasible pairs; this change from the training slate is an approximation.
- **LVFA and NNVFA.** Exploratory simulated interaction produces discounted Monte Carlo continuation targets after each decision. Fit linear or 16-unit tanh postdecision value functions, with row-local features, shared return and additive assignment gains relative to idle. This is a separable approximation, not an exact fleet-level Bellman representation. Rollout tail reward charges backlog, expired work and incomplete joins; it is not the MILP objective. Inference uses the frozen value plus immediate base costs.
- **LPFA and NNPFA.** Directly learn linear or 16-unit tanh action scores from sampled slate policies with likelihood-ratio policy gradients, repeated clipped-ratio updates and a time-bin reward baseline; no value critic is fitted. Evaluation translates the frozen edge logits into Hungarian scores with the same base cost. The training slate constraint, fixed basis, score clipping, single learning seed and frozen evaluation can all cause extrapolation failures.
- **Model-based rollout.** Generate three marked scenarios (Heavy surge, Light surge, process delay) from an independent keyed sampler. Rank up to five distinct feasible heuristic matchings plus wait using a six-tick arrivals horizon and append/resolve with approximate available times, locations and completion times. Include active-kit finish loss and a bounded known backlog tail penalty. Discount only hypothetical request costs via closed-window nominal count overprediction; unresolved transport load and assembly are approximated. The delay scenario shifts releases and inflates hypothetical durations. Hindsight swaps in realized future-release rows, not future service draws. Neither arm reassigns committed started work, and neither reproduces the source hospital stack.
- **Split.** DFL and all four RL models trained only on DEV 2001–2010, with no fit or model selection on OOD. DEV excludes the congestion backend and Mix Shift; its load levels, matrices and fleet types are varied. Parameter arrays are made read-only and the checkpoint is written before creating OOD instances. No sealed seed sets are used.
- **Metrics.** Throughput is count of kits assembled by cutoff. On-time rate and cutoff-censored tardiness use all matured kits (here all arrivals); an unfinished kit contributes `max(0,cutoff−due)` as a lower bound. Wait is first return to assembly start among starters by cutoff, with its cohort count. Heavy misallocation is H-robot busy ticks spent on M/L while at least one revealed H job remains pending, divided by total H busy ticks. This is a contention proxy, not proof the individual assignment was avoidable; H backlog, idleness during backlog, and background completions are saved. It is intentionally undefined for homogeneous fleets.

### Training diagnostics (in-sample, not policy-effectiveness tests)
- DFL: 235 states, 774 candidate matchings; soft expected regret 0.7361 → 0.4687. This is not validation loss.
- LVFA: 1587 decision transitions; exploratory dense mean reward in first/last train rounds -0.7507 / -0.8978. Train rounds are different workloads, so the two means are not a learning-curve estimate.
- NNVFA: 1558 decision transitions; exploratory dense mean reward in first/last train rounds -0.7311 / -0.8794. Train rounds are different workloads, so the two means are not a learning-curve estimate.
- LPFA: 1607 decision transitions; exploratory dense mean reward in first/last train rounds -0.6965 / -0.8946. Train rounds are different workloads, so the two means are not a learning-curve estimate.
- NNPFA: 1636 decision transitions; exploratory dense mean reward in first/last train rounds -0.7243 / -0.9209. Train rounds are different workloads, so the two means are not a learning-curve estimate.

## Failure modes, scope and submission decision

- **Safety:** 0 logical assignment violations in the OOD records, and asserted all-four precedence for assembly. No physical safety model. Transport `feasible` means reachable by the oracle at query time, not collision-free movement.
- **Liveness:** finite windows expose unfinished jobs and undesirable queue delay. They do not prove queue stability, starvation freedom or eventual service in a persistent overload. Idle-during-backlog and unfinished counts qualify low Heavy contention and low conditional wait.
- **Efficiency:** examine the on-time, censored tardiness, workload, wait-cohort and latency columns jointly. Mean-only efficiencies can reverse under stress, shifted mix or different backends. Do not credit small gap averages to a large stochastic fleet.
- **Originality:** sampled adaptive rollout and scarcity-aware kitting overlap with checked prior work. Decoupled joint matching with a join-queue comparison and controlled OOD stress is a distinct benchmark design against the audited source, not proof of a new general method.
- **Theoretical depth:** max/mean and FIFO decompositions, conditional coupling diagnostics, and certified small deterministic optima are useful but do not provide new stability bounds, a joint scarcity optimality theorem, or online competitive guarantees.
- **Empirical effectiveness:** this is a synthetic F1 comparison. Seeds cluster correlated cells; one fit per learned arm and a single process/release generator limit inference. No F3 hospital/factory claim.

Reproduce from the workspace with `python -B experiments\decoupled_v6\l4_hetero_dispatch\run_p03_l4_study.py`. The script has no external workspace imports or online requirements. `result.json` contains all raw episode metrics, tables, fit diagnostics, exact solver certificates and paired statistics.
