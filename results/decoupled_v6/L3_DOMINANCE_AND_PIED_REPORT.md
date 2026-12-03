# P01 Package A closure report

The synchronous run completed in **8.91 s** with exit code **0**. DEV used 900 episodes. The blind panel used 2160 episodes in 270 paired conditions with 10 seed clusters. DEV selected $(\lambda_c,\lambda_e)=(6,1)$ before the blind invocation. Ring/Hub was held out of DEV. Warehouse and Cross-Corridor are unseen seeds in seen topology families.

## EA-02 · Dominance

Exact DP and both safe pruning rules agreed on **3,001** instances. The integrated rule made **297,642** prune decisions and the upper-rate rule made **331,770**. The backward optimal-suffix oracle found zero unsafe decisions for either. Naive earliest arrival disagreed on **2,502/3,001** (**83.37%**), losing 0 feasible cases. This rate describes an adversarial mixture.

| Case family | Cases | Feasible | Naive optimum mismatches | Naive unsafe decisions |
|---|---:|---:|---:|---:|
| explicit | 1 | 1 | 1 | 2 |
| worst_case | 600 | 600 | 600 | 3241 |
| decay | 1200 | 1192 | 1135 | 27996 |
| nonmonotone | 1200 | 1195 | 766 | 7411 |

## EA-03 · Continuous benchmark and PIE-D

Every arm gets the same robot-indexed FIFO releases, destinations, deadlines, dwell samples and start-delay traces per condition. Pairing is checked with trace fingerprints. Each robot receives four tasks by 120 s. Delay uses a half-normal duration scale in seconds. Service dwell jitter remains active at sigma zero. Robots follow 1 m straight roadmap edges on a continuous acceleration-limited profile. The common shield locks both endpoints until arrival. It provides a geometric separation lower bound for this roadmap and rejects moves into held endpoints. Tick stall totals include planned waiting, lack of a route, reservation holds and exogenous start holds. Completed-task flow conditions on completion. The completion and on-time denominators include all offered work.

PIE-D runs MCP, Dummy Simulation and Simulate then Replan with the shared prioritized SIPP solver and a bounded two-agent improvement. The C++ executor actually runs while an asynchronous worker plans from the dummy frontier. Benchmark windows rejoin deterministically. The reference paper uses discrete delays and larger anytime solver budgets. See the blueprint for the paper-to-code mapping and scope.

| Arm | Completion % | On-time % | Tasks/h | Stall s/robot | Zero-task episodes | Worst completion gap s | P99 batch ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Orig_SIPP | 11.53 | 4.47 | 420.9 | 81.66 | 3 | 120.00 | 0.635 |
| PlanFieldOnly | 11.32 | 4.62 | 412.8 | 81.95 | 1 | 120.00 | 0.994 |
| ExecFieldOnly | 11.59 | 4.39 | 420.6 | 81.70 | 3 | 120.00 | 1.079 |
| EA_CPSIPP_NoCone | 11.45 | 4.52 | 415.4 | 81.94 | 0 | 100.50 | 1.283 |
| EA_CPSIPP_WithCone | 11.41 | 4.53 | 413.8 | 82.03 | 0 | 100.50 | 1.313 |
| PBS_Continuous | 11.75 | 4.63 | 427.1 | 81.53 | 3 | 120.00 | 0.667 |
| PIBT_ADG | 11.59 | 4.48 | 422.9 | 81.17 | 6 | 120.00 | 0.629 |
| PIE_D_MCP | 12.00 | 5.22 | 441.4 | 82.13 | 3 | 120.00 | 1.072 |

Safety observations use the shared shield and its occupancy and stopping-distance audit. There were zero audited shield-invariant violations and the certified geometric clearance lower bound was 0.56 m. Longest completion gaps include the terminal censored interval. Episodes with no completions can coexist with positive fleet throughput.

MCP held 65,621 command attempts. The dummy forecast decoded 225,172 committed moves, of which 29,785 carried across a cut. 73,534 robot suffixes were retained and 862 local improvement trials reduced the planning objective.

## EA-04 · NoCone factorial

The main effects use equal weights over the other field level. Interaction is $(Y_{11}-Y_{10})-(Y_{01}-Y_{00})$. All four cells use the same planner budget and reservation model. The zero-field cell uses the ordinary earliest successor reduction since the objective then equals elapsed time.

| Pooled factorial contrast | Effect | Paired 95% CI | Exact p | Holm p |
|---|---:|---:|---:|---:|
| Plan main | -0.169 pp | [-0.512, +0.201] | 0.375 | 0.826172 |
| Execution main | +0.096 pp | [-0.091, +0.269] | 0.275391 | 0.826172 |
| Plan x execution | +0.067 pp | [-0.297, +0.447] | 0.941406 | 0.941406 |

## EA-05 · Blind generalization, scale and delays

Paired percentile bootstrap uses 10,000 resamples of the means within the 10 seed clusters. Exact two-sided signed-rank tests enumerate all signs with midranks and drop zeros. Holm families separate pooled, marginal and cell contrasts for each endpoint group. Topology is fixed. The CI quantifies across-seed uncertainty on these topologies. Pooled latency in the arm table is the 99th percentile across planning batches. Latency tests pair seed-level P99 values. Measurements include contention from parallel episodes. PIE-D batch time sums dummy work, future-planning work and handoff overhead.

| Pooled completion contrast | Effect | Paired 95% CI | Exact p | Holm p |
|---|---:|---:|---:|---:|
| NoCone - Orig_SIPP | -0.073 pp | [-0.488, +0.391] | 0.695312 | 1 |
| NoCone - PIE_D_MCP | -0.545 pp | [-1.179, +0.146] | 0.0839844 | 0.419922 |
| NoCone - PBS_Continuous | -0.295 pp | [-0.678, +0.127] | 0.275391 | 1 |
| NoCone - PIBT_ADG | -0.136 pp | [-0.567, +0.304] | 0.556641 | 1 |
| NoCone - EA_CPSIPP_WithCone | +0.042 pp | [-0.027, +0.125] | 0.558594 | 1 |

| Pooled P99 planning contrast | Effect | Paired 95% CI | Exact p | Holm p |
|---|---:|---:|---:|---:|
| NoCone - Orig_SIPP | +0.658 ms | [+0.624, +0.695] | 0.00195312 | 0.00976562 |
| NoCone - PIE_D_MCP | +0.208 ms | [+0.173, +0.244] | 0.00195312 | 0.00976562 |
| NoCone - PBS_Continuous | +0.636 ms | [+0.598, +0.673] | 0.00195312 | 0.00976562 |
| NoCone - PIBT_ADG | +0.647 ms | [+0.592, +0.687] | 0.00195312 | 0.00976562 |
| NoCone - EA_CPSIPP_WithCone | -0.056 ms | [-0.099, -0.020] | 0.0273438 | 0.0273438 |

| Stratum | Orig % | Plan only % | Exec only % | NoCone % | PIE-D % | NoCone P99 ms | NoCone–Orig pp [95% CI] | Holm p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Warehouse Multi-Aisle | 15.80 | 16.11 | 16.16 | 16.31 | 16.92 | 0.787 | +0.51 [+0.07, +0.98] | 1 |
| Narrow Bottleneck Cross-Corridor | 4.64 | 4.41 | 4.69 | 4.59 | 4.79 | 1.380 | -0.05 [-0.56, +0.42] | 1 |
| Unseen Ring/Hub | 14.14 | 13.46 | 13.92 | 13.46 | 14.29 | 0.854 | -0.68 [-1.50, +0.17] | 1 |
| N=20 | 25.17 | 24.71 | 25.44 | 25.11 | 25.96 | 0.403 | -0.06 [-1.17, +1.18] | 1 |
| N=50 | 7.86 | 7.78 | 7.81 | 7.78 | 8.39 | 0.924 | -0.08 [-0.55, +0.40] | 1 |
| N=100 | 1.56 | 1.49 | 1.52 | 1.48 | 1.65 | 1.380 | -0.09 [-0.19, +0.03] | 1 |
| sigma=0 | 13.23 | 13.03 | 13.71 | 13.20 | 13.06 | 1.243 | -0.03 [-0.83, +0.64] | 1 |
| sigma=1 | 11.44 | 11.73 | 11.43 | 11.69 | 12.54 | 1.252 | +0.25 [-0.36, +0.83] | 1 |
| sigma=3 | 9.91 | 9.22 | 9.63 | 9.47 | 10.40 | 1.319 | -0.43 [-0.91, +0.08] | 1 |
| Warehouse Multi-Aisle / N=20 / sigma=0 | 40.38 | 40.88 | 42.88 | 40.75 | 40.88 | 0.335 | +0.38 [-3.12, +4.00] | 1 |
| Warehouse Multi-Aisle / N=20 / sigma=1 | 34.38 | 35.62 | 35.62 | 37.25 | 38.75 | 0.241 | +2.88 [-0.25, +5.75] | 1 |
| Warehouse Multi-Aisle / N=20 / sigma=3 | 27.75 | 28.12 | 27.50 | 28.12 | 29.75 | 0.318 | +0.38 [-2.00, +2.62] | 1 |
| Warehouse Multi-Aisle / N=50 / sigma=0 | 13.60 | 13.15 | 13.35 | 13.95 | 13.10 | 0.504 | +0.35 [-1.00, +1.35] | 1 |
| Warehouse Multi-Aisle / N=50 / sigma=1 | 11.25 | 12.35 | 11.35 | 12.05 | 13.25 | 0.499 | +0.80 [-0.95, +2.45] | 1 |
| Warehouse Multi-Aisle / N=50 / sigma=3 | 9.10 | 9.20 | 9.00 | 9.05 | 10.80 | 0.540 | -0.05 [-0.85, +0.65] | 1 |
| Warehouse Multi-Aisle / N=100 / sigma=0 | 2.10 | 2.15 | 1.95 | 1.95 | 1.95 | 0.984 | -0.15 [-0.60, +0.30] | 1 |
| Warehouse Multi-Aisle / N=100 / sigma=1 | 1.80 | 1.75 | 2.02 | 1.80 | 2.12 | 0.785 | +0.00 [-0.28, +0.30] | 1 |
| Warehouse Multi-Aisle / N=100 / sigma=3 | 1.85 | 1.75 | 1.80 | 1.88 | 1.68 | 0.895 | +0.03 [-0.25, +0.38] | 1 |
| Narrow Bottleneck Cross-Corridor / N=20 / sigma=0 | 8.25 | 8.88 | 9.38 | 9.00 | 7.75 | 0.385 | +0.75 [-0.38, +2.00] | 1 |
| Narrow Bottleneck Cross-Corridor / N=20 / sigma=1 | 8.00 | 7.62 | 8.12 | 8.88 | 7.88 | 0.440 | +0.88 [-2.00, +3.88] | 1 |
| Narrow Bottleneck Cross-Corridor / N=20 / sigma=3 | 8.00 | 6.88 | 7.75 | 7.12 | 7.12 | 0.425 | -0.88 [-2.62, +0.75] | 1 |
| Narrow Bottleneck Cross-Corridor / N=50 / sigma=0 | 4.15 | 3.65 | 4.00 | 3.55 | 4.45 | 0.912 | -0.60 [-1.30, -0.15] | 1 |
| Narrow Bottleneck Cross-Corridor / N=50 / sigma=1 | 3.65 | 3.70 | 3.55 | 3.80 | 4.65 | 0.973 | +0.15 [-0.10, +0.50] | 1 |
| Narrow Bottleneck Cross-Corridor / N=50 / sigma=3 | 3.65 | 3.30 | 3.60 | 3.50 | 4.20 | 1.013 | -0.15 [-0.45, +0.10] | 1 |
| Narrow Bottleneck Cross-Corridor / N=100 / sigma=0 | 2.23 | 1.93 | 1.93 | 1.80 | 2.45 | 1.392 | -0.42 [-0.80, -0.05] | 1 |
| Narrow Bottleneck Cross-Corridor / N=100 / sigma=1 | 1.98 | 2.02 | 1.93 | 1.85 | 2.40 | 1.393 | -0.12 [-0.28, +0.03] | 1 |
| Narrow Bottleneck Cross-Corridor / N=100 / sigma=3 | 1.90 | 1.68 | 1.93 | 1.85 | 2.20 | 1.471 | -0.05 [-0.38, +0.33] | 1 |
| Unseen Ring/Hub / N=20 / sigma=0 | 38.12 | 36.75 | 40.12 | 37.50 | 37.62 | 0.263 | -0.62 [-4.50, +3.12] | 1 |
| Unseen Ring/Hub / N=20 / sigma=1 | 32.88 | 33.12 | 30.88 | 31.38 | 34.62 | 0.278 | -1.50 [-5.12, +2.00] | 1 |
| Unseen Ring/Hub / N=20 / sigma=3 | 28.75 | 24.50 | 26.75 | 26.00 | 29.25 | 0.281 | -2.75 [-5.75, +0.50] | 1 |
| Unseen Ring/Hub / N=50 / sigma=0 | 9.50 | 9.10 | 9.10 | 9.50 | 8.65 | 0.627 | +0.00 [-1.15, +1.05] | 1 |
| Unseen Ring/Hub / N=50 / sigma=1 | 8.45 | 8.65 | 8.75 | 7.50 | 8.50 | 0.651 | -0.95 [-2.80, +0.85] | 1 |
| Unseen Ring/Hub / N=50 / sigma=3 | 7.35 | 6.90 | 7.55 | 7.10 | 7.95 | 0.609 | -0.25 [-1.65, +0.85] | 1 |
| Unseen Ring/Hub / N=100 / sigma=0 | 0.75 | 0.78 | 0.72 | 0.78 | 0.68 | 1.053 | +0.03 [-0.17, +0.25] | 1 |
| Unseen Ring/Hub / N=100 / sigma=1 | 0.62 | 0.70 | 0.65 | 0.72 | 0.70 | 0.808 | +0.10 [-0.10, +0.30] | 1 |
| Unseen Ring/Hub / N=100 / sigma=3 | 0.82 | 0.65 | 0.78 | 0.65 | 0.65 | 0.759 | -0.17 [-0.35, +0.03] | 1 |

The machine-readable result includes all multiplicity families, planning latency samples, cell-level arm summaries and exact signed-rank results. The frozen protocol records DEV scores and source hashes. The historical checksum manifest covers the dossier and the original blind audit. Historical evidence consists of 1,560 original plus 720 E1 plus 120 E2 continuous blind episodes.

This roadmap model and the archived simulations describe simulation behavior. Robot and LSMART validation remain open under EA-06 through EA-08.
