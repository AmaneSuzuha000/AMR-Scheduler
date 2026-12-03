# P03 · SG-LADP pristine blind confirmation

**CONFIRMED (4/4 primary hypotheses supported on pristine seeds `6001..6030`).** 4/4 preregistered contrasts met superiority. The decision requires both OR contrasts to clear Holm in the favorable direction and both fit-variance limits to pass. SG-LADP’s five-init SD was **0.085 kits** (limit 0.20) and **1.177 s** (limit 3.0).

**Separate small-instance result: no MILP gap reduction.** The SG-LADP gap was larger on average than the paired neural gap in both models; both intervals span zero. On the main panel, the kit gains also came with fewer background jobs completed.

The confirmatory unit is a paired seed, not an episode or a fit. Each of seeds `6001..6030` contributes six cells: three compatibility matrices in Surge and three in Mix Shift. Fits are averaged within each cell. Steady is a monitoring panel. Every kit assembly ending by 720 s counts; tardiness includes unfinished kits at the cutoff. DEV fitting and dual calibration used `2001..2020` only; the frozen policy never learns on evaluation.

## Preregistered hypotheses

All effects are SG-LADP minus comparator. Positive kits and negative tardiness favor SG-LADP. The exact two-sided signed-rank test drops zero seed differences and conditions on the observed doubled midranks; Holm covers all four tests. The intervals are unadjusted 95% percentile CIs for the mean effect from 10,000 paired seed-cluster resamples.

| Hypothesis | Comparator | Endpoint | Effect [95% CI] | Nonzero seeds | Exact p | Holm p | Superiority |
|---|---|---|---:|---:|---:|---:|---|
| H1 | Analytical_OR | Completed kits | +0.607 [+0.407, +0.810] | 28/30 | 3.941e-06 | 7.883e-06 | Yes |
| H2 | Analytical_OR | Censored tardiness (s) | -10.624 [-15.430, -5.690] | 30/30 | 9.22e-06 | 9.22e-06 | Yes |
| H3 | ScarcityConstrained_NNVFA | Completed kits | +0.461 [+0.351, +0.577] | 30/30 | 6.519e-08 | 2.608e-07 | Yes |
| H4 | ScarcityConstrained_NNVFA | Censored tardiness (s) | -9.579 [-12.313, -7.159] | 30/30 | 8.009e-08 | 2.608e-07 | Yes |

## Service outcomes by regime

Cells show **completed kits / censored tardiness (s)**. Release counts are shared within paired cells. The pooled panel contains only Surge + Mix Shift; no Steady observations enter the tests. `RollingExact_OR` solves a known-job window exactly for a weighted job completion objective with frozen durations. `Rollout` uses the inherited causal scenario lookahead. Neither is the offline MILP.

| Policy | Surge + Mix Shift | Surge | Mix Shift | Steady | Unfinished kits (pooled) | Background jobs done (pooled) | Assembly-start cohort (pooled) |
|---|---:|---:|---:|---:|---:|---:|---:|
| SG_LADP_Full | 12.173 / 33.28 | 13.813 / 45.22 | 10.533 / 21.34 | 7.362 / 5.53 | 1.043 | 18.214 | 12.274 |
| Analytical_OR | 11.567 / 43.91 | 12.878 / 58.13 | 10.256 / 29.68 | 7.300 / 6.86 | 1.650 | 20.783 | 11.744 |
| ScarcityConstrained_NNVFA | 11.712 / 42.86 | 13.096 / 58.67 | 10.329 / 27.06 | 7.331 / 6.26 | 1.504 | 20.499 | 11.872 |
| LVFA | 11.223 / 50.73 | 12.287 / 72.15 | 10.160 / 29.32 | 7.338 / 6.54 | 1.993 | 21.079 | 11.283 |
| RollingExact_OR | 10.783 / 54.68 | 12.200 / 65.97 | 9.367 / 43.39 | 7.033 / 16.58 | 2.433 | 21.083 | 10.917 |
| Rollout | 10.722 / 56.73 | 12.222 / 67.61 | 9.222 / 45.86 | 6.900 / 17.25 | 2.494 | 21.844 | 10.811 |

The full policy’s five mixture means were 12.283, 12.206, 12.150, 12.178, 12.050 kits and 32.63, 31.52, 34.17, 33.92, 34.17 s, in fit-seed order. Absolute fit SD measures stability, not performance.

## Exploratory atomic drop-one analysis

Each learned drop was refitted on the same logged DEV behavior with the indicated stage cost and feature channel removed. The TD drop keeps the three structural stage terms and has five identical checkpoints with zero continuation. Full-minus-drop effects are conditional on the remaining components. Correlated input proxies can survive a drop; the table does not identify additive causal contributions.

Each cell shows **effect [95% paired cluster CI]; across-fit SD; sample variance**. For Heavy misallocation the denominator is all Heavy busy robot-ticks. The numerator counts non-Heavy service under revealed unstarted Heavy backlog after dispatch. Exposed Heavy starts instead use a pre-dispatch event that includes released in-flight Heavy work and announced mandatory branches. Increases in idle Heavy time can signal deliberate reservation or inefficient waiting; they are not alone a gain.

| Drop | Completed kits | Censored tardiness (s) | Heavy misallocation (pp) | Idle Heavy robot-ticks | Exposed Heavy starts (pp) |
|---|---:|---:|---:|---:|---:|
| Drop_ScarcityDual | +0.016 [-0.059, +0.090]; 0.096; 0.009188 | +0.279 [-1.456, +2.097]; 1.735; 3.011 | -6.158 [-7.108, -5.241]; 1.271; 1.615 | -0.412 [-1.937, +1.046]; 0.684; 0.4682 | -13.321 [-14.268, -12.372]; 1.364; 1.86 |
| Drop_HeavyOppCost | +0.161 [+0.046, +0.272]; 0.061; 0.003781 | -2.065 [-4.716, +1.042]; 1.532; 2.348 | -0.994 [-1.711, -0.258]; 0.546; 0.2976 | +0.704 [-0.256, +1.679]; 0.791; 0.6255 | -0.154 [-0.858, +0.516]; 0.721; 0.5204 |
| Drop_ForkJoinMarginals | +0.889 [+0.713, +1.073]; 0.174; 0.03011 | -17.322 [-20.132, -14.591]; 2.606; 6.789 | +4.109 [+3.015, +5.256]; 0.987; 0.9741 | +5.277 [+3.204, +7.408]; 1.128; 1.273 | +0.418 [-0.585, +1.520]; 0.727; 0.529 |
| Drop_LinearTD | +0.684 [+0.468, +0.917]; 0.085; 0.007228 | -13.385 [-17.407, -9.374]; 1.177; 1.386 | +7.157 [+5.788, +8.562]; 1.246; 1.553 | +9.948 [+8.059, +11.791]; 1.371; 1.88 | +10.756 [+9.316, +12.253]; 1.563; 2.442 |

Arm levels (**mean / fit sample variance**) on the same mixture; all five arm and paired-drop fit means and effective counts are in `result.json`.

| Policy | Completed kits | Censored tardiness (s) | Heavy misallocation (pp) | Idle Heavy robot-ticks | Exposed Heavy starts (pp) |
|---|---:|---:|---:|---:|---:|
| SG_LADP_Full | 12.173 / 0.007228 | 33.284 / 1.386 | 8.635 / 1.553 | 16.659 / 1.88 | 18.082 / 2.442 |
| Drop_ScarcityDual | 12.158 / 0.01556 | 33.005 / 4.533 | 14.793 / 0.2525 | 17.071 / 0.699 | 31.403 / 0.07011 |
| Drop_HeavyOppCost | 12.012 / 0.003015 | 35.349 / 2.472 | 9.629 / 0.9457 | 15.954 / 3.084 | 18.236 / 2.26 |
| Drop_ForkJoinMarginals | 11.284 / 0.05332 | 50.606 / 8.618 | 4.526 / 0.6591 | 11.382 / 1.776 | 17.665 / 3.42 |
| Drop_LinearTD | 11.489 / 0 | 46.669 / 0 | 1.478 / 0 | 6.711 / 0 | 7.326 / 0 |

The fork–join and TD drops show the largest service losses, with more Heavy misallocation in the full arm than in either drop. Removing the scarcity dual raises both Heavy contention measures without a clear kits or tardiness effect. The Heavy opportunity cost is associated with higher kits and lower Heavy misallocation, but its tardiness interval spans zero. The full arm also completes fewer background jobs than either primary comparator.

The matched-cohort diagnostic compares the full arm and the fork–join drop only on kits that start assembly under both policies within the same seed, cell and fit. Jensen gap = average branch maximum minus maximum average branch time; FIFO queue wait = assembly start minus gate-opening time. Neither is the censored tardiness endpoint.

| Matched-cohort metric | Full (s) | Drop (s) | Full minus drop [95% CI] | Paired kit observations | Seed × cell × fit cohorts |
|---|---:|---:|---:|---:|---:|
| Jensen max gap | 12.267 | 15.305 | -3.037 [-3.871, -2.198] | 10037 | 900 |
| FIFO assembly wait | 6.524 | 6.812 | -0.288 [-0.860, +0.280] | 10037 | 900 |

## Exact small-instance gaps

**20/20 deterministic and 20/20 two-stage base instances have certified 0% solver gap**; all 20 slow clairvoyant references also attain 0%. Seed labels `6101..6120` use independent workload keys. Both stochastic branches share tick-zero starts. The 1.30 travel regime is revealed at tick 1 and applies only to trips starting at or after that tick. Objectives include task and completed-kit flow and twice positive tardiness. The small panel uses unlimited assembly and the registered class-dedicated complete recourse from tick 8 for nonrolling policies. A gap measures distance to a future-release-aware optimizer rather than regret against another online policy. The base-instance nonanticipativity premium was positive on 1/20 cases (maximum 0.5 objective units). In the exhaustive independent fixture, the stochastic optimum was 29.0 vs. wait-and-see 28.5.

| Policy | Deterministic mean / max gap (%) | Two-stage mean / max gap (%) |
|---|---:|---:|
| SG_LADP_Full | 13.85 / 35.33 | 13.88 / 32.24 |
| ScarcityConstrained_NNVFA | 13.63 / 26.47 | 12.42 / 22.93 |
| Analytical_OR | 9.49 / 28.57 | 8.97 / 20.00 |
| RollingExact | 4.16 / 15.15 | 5.53 / 14.93 |
| LVFA | 5.68 / 18.42 | 8.51 / 23.81 |

Max is the maximum instance-level fit-mean gap, not a worst-fit gap.

| Model | SG-LADP minus neural gap (pp) [paired 95% CI] | Historical neural mean (%) | SG-LADP minus historical mean (pp; unpaired) |
|---|---:|---:|---:|
| Deterministic | +0.224 [-2.437, +3.197] | 13.19 | +0.66 |
| Nonanticipative two-stage | +1.455 [-1.016, +3.914] | 13.44 | +0.44 |

**No MILP gap reduction was demonstrated.** SG-LADP’s point gaps are larger than the neural comparator’s in both paired models, and both paired intervals include zero. They also exceed the historical 13.19% and 13.44% means. Those historical means are from different instances; the paired same-instance comparison is the relevant check. The service-endpoint success does not carry over to this small-instance objective. These comparisons are outside Holm.

## Single-process dispatch latency

Median / P95 milliseconds, pooling both synchronous passes (60 measured calls per method and size). Each pass used ten independently seeded, all-idle congestion snapshots per size, one warmup and three measured decisions per method per snapshot. Timing includes quotes, feature/forecast construction and optimization. These are snapshot measurements, not deployment deadlines.

| Policy | N=10 | N=50 | N=100 | N=300 |
|---|---:|---:|---:|---:|
| SG_LADP_Full | 0.461 / 0.487 | 1.385 / 1.681 | 5.291 / 5.676 | 80.743 / 88.782 |
| Analytical_OR | 0.221 / 0.244 | 0.831 / 0.903 | 3.024 / 3.507 | 52.969 / 60.438 |
| ScarcityConstrained_NNVFA | 0.492 / 0.520 | 1.804 / 2.035 | 7.348 / 7.746 | 96.183 / 104.098 |
| LVFA | 0.317 / 0.343 | 0.950 / 1.017 | 3.582 / 3.896 | 56.341 / 62.873 |
| RollingExact_OR | 0.433 / 0.462 | 1.165 / 1.245 | 3.543 / 3.981 | 53.521 / 61.781 |
| Rollout | 5.175 / 5.690 | 10.176 / 10.763 | 19.030 / 20.255 | 163.038 / 187.438 |

## What exact matching guarantees

SG-LADP assigns score `b + H - K + lambda_s e - 7 beta·(f_edge - f_idle)` to a compatible edge. Here `b` is the base cost, `H` the Heavy opportunity cost, `K` the critical-path credit and `e` the scarcity event. The linear critic coefficients `beta` are fixed at fit time. Within a tick, the analytical terms and each edge-minus-idle feature vector are fixed before matching. With additive score, the contribution from the all-idle baseline is constant. Appending zero-cost dummy columns represents every feasible assignment (including all idle), with capacity one per real job. Minimizing the resulting rectangular assignment therefore attains the exact minimum of the declared surrogate. It does not solve a nonadditive joint fork–join objective: the exhaustive co-critical-siblings fixture has zero summed single-edge improvement and a three-tick joint max improvement. Likewise, the calibrated scarcity dual prices an event; it is not a service constraint on every episode. The final frozen DEV multiplier is `6.279717242055`.

The bounded rolling reference is exact for its declared window because, with durations kept fixed, moving an ordered route to its earliest feasible starts weakly improves every completion cost. Per-robot route enumeration obtains the cheapest route for each subset. A subset partition DP considers each disjoint assignment exactly once up to equal-cost ties. The accounting still uses the actual travel realization and FIFO join server, not the proxy objective.

## Reproduction, correction and integration handoff

Two synchronous passes completed in **88.51 s** total. Per pass: 270 blind cells, 7,740 executed blind episodes (8,460 records including identical TD-drop replicas), 1,020 small online replays and 960 latency decisions audited. There were **zero illegal dispatches and zero join-precedence violations**. Untimed outcome bytes matched exactly.

The initial execution stopped on a HiGHS timeout before producing or inspecting blind statistics. The exact solver correction was separately hashed. It used exhaustive shared-root decomposition on 4/20 two-stage base instances; no sampled case, model, policy or test changed. The original protocol, registration, checkpoint and failed solver implementation are retained. See [registration.json](../../experiments/dual_track_v8/l4_structure_adp/registration.json) and [DUAL_TRACK_V8_SUMMARY_MANIFEST.json](DUAL_TRACK_V8_SUMMARY_MANIFEST.json) for provenance and hashes.

For S4, import `FrozenSGLADP` from `run_p03_v8.py` and call `FrozenSGLADP(fit_seed=0).act(context, backend_code)`. Use a v1.8 context with v7 `Dispatch.event()` capability; pass 0/1/2 for deterministic/stochastic/congestion. The return array aligns with free robot rows and contains pending-task column indices or −1. The loader checks the exact registered DEV checkpoint hash. Fit 0 was selected by fixed index before evaluation, not by performance. Checkpoint SHA-256: `28de74cc41da05b42639ff9e9439932ed88f0eeeeca9fea8f0f1f4420a6ce259`.

**Scope:** Synthetic F1/F2 evidence under the declared generator, graph quote oracle and assembly model. The zero logical violations and measured latencies are not evidence of physical collision avoidance, shop throughput guarantees or F3 factory certification.
