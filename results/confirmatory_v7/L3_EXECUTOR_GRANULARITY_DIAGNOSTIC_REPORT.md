# L3 Executor Granularity Diagnostic | Does a finer executor restore the NoCone advantage?

**Not established.** Swept-window reservations enabled concurrent motion on adjacent corridor edges and improved lower-load completion for all three tested arms. NoCone’s *advantage over Orig SIPP* increased by only **+0.608 pp** when averaged over the factorial; paired 95% CI **[−0.538, +1.875]**, exact two-sided Wilcoxon **p=.4693946838**, **Holm p=1**. None of the four pre-registered granularity contrasts passed. At high load, NoCone and Orig completed exactly the same number of tasks on every seed, under both shields and both jitter levels. The lower-load manipulation check did not pass as a panel. These results do not identify why the historical simulators differed.

[Protocol frozen before workload generation](../../experiments/confirmatory_v7/l3_executor_diagnostic/protocol.md) · [Native kernel](../../experiments/confirmatory_v7/l3_executor_diagnostic/executor_kernel.cpp) · [Runner](../../experiments/confirmatory_v7/l3_executor_diagnostic/run_p01_executor_diagnostic.py) · [Paired seed results](CONFIRMATORY_V7_SUMMARY_MANIFEST.json)

## Historical scope and controlled intervention

The motivating historical summary is approximately **+5 pp** in the v1.6.0 Rust continuous swept-shield world (fresh E1/E2 cohort: **+5.04 pp** for filtered execution vs Orig SIPP, and **79.06% vs 74.05%** = +5.01 pp for NoCone vs Orig SIPP from the displayed means in the [E1/E2 addendum report](../ea_cpsipp_closure/e1_e2_addendum_report.md), distinct from the sealed v1.5.0 blind archive in the [scientific evidence audit](../ea_cpsipp_closure/scientific_evidence_audit.md)). In the v1.8.0 C++ endpoint-lock study, the pooled NoCone−Orig result was **−0.073 pp** [−0.488, +0.391], exact p=.695312, Holm p=1. At **N=100**, Orig completed **1.56%**, NoCone **1.48%**, and PIE-D MCP **1.65%**. The [v1.8 report](../decoupled_v6/L3_DOMINANCE_AND_PIED_REPORT.md) and [closure kernel](../../experiments/decoupled_v6/l3_dominance_closure/closure_kernel.cpp) were read only; no archived episodes were rerun.

F4 crosses two granularities, fleet/workload (18 vs 144 vehicles), and start-hold jitter (half-normal **scale**, 0.2 vs 2.5 s, not the SD of the realized delay mixture). All 24 outcomes per seed share one nested workload construction; jobs, dwell and the underlying jitter draws are common. All jobs cross a directed two-lane cut. Geometry, acceleration, replanning horizon, execution cadence, search cap and terminal holds are shared. Granularity changes both reservation search and physical admission; it is not a path-fixed executor-only effect. The NoCone adapter bundles congestion pricing and time-dependent successor enumeration. `PIE_D_MCP` is a local mechanism adaptation (nominal dummy replay, dependency holds, commit carryover, reusable suffixes and bounded pair repair), not an external authors’ code reproduction. Map, motion model, policies and offered workloads differ from the historical studies.

## Pre-registered primary family: granularity effects on NoCone minus Orig

Let \(D(g,l,j)=\text{NoCone}-\text{Orig}\), and \(A(l,j)=D(\text{swept},l,j)-D(\text{coarse},l,j)\). Effects are equally weighted across averaged cells; interactions are full differences of differences, not half-effects. Each row uses one contrast per seed, `5001..5020`. CIs are **paired seed-cluster 95% percentile bootstrap intervals (10,000 resamples)**, not exact-coverage intervals or signed-rank test inversions. P-values are exact conditional two-sided signed-rank probabilities (midranks, zeros dropped, inclusive tails, sign symmetry under the null). Holm adjusts the four primary tests only.

| Effect | Definition | Mean pp [95% CI] | Exact p (tail / assignments) | Holm p |
|---|---|---:|---:|---:|
| G | Average over load and jitter | +0.608 [−0.538, +1.875] | .4693946838 (492196 / 1048576) | 1 |
| G×L | High load minus lower load | −1.215 [−3.750, +1.076] | .4693946838 (492196 / 1048576) | 1 |
| G×J | High jitter minus low jitter | +0.104 [−1.979, +2.049] | .7908325195 (103656 / 131072) | 1 |
| G×L×J | Jitter interaction at high minus lower load | −0.208 [−4.097, +3.958] | .7908325195 (103656 / 131072) | 1 |

## Completion by arm and diagnostic contrasts (exploratory)

Completion denominator includes **all 72 or 576 offered tasks**; service counts only after dwell by 120 s. `E`=endpoint lock, `S`=swept; `M`=design-labeled moderate (lower load), `X`=saturated; `lo`=0.2 s, `hi`=2.5 s. Pairwise columns are mean pp [paired 95% CI]; exact p. These 24 comparisons are descriptive/exploratory and not Holm-adjusted. Full precision and integer contrasts are in [JSON](CONFIRMATORY_V7_SUMMARY_MANIFEST.json).

| Cell | Orig % | NoCone % | PIE % | NoCone − Orig | PIE − Orig | NoCone − PIE |
|---|---:|---:|---:|---|---|---|
| E M lo | 38.9583 | 40.3472 | 36.3194 | +1.389 [−0.417,+3.333]; .24487305 | −2.639 [−6.111,+0.486]; .32708740 | +4.028 [+1.111,+7.153]; .01211548 |
| E M hi | 28.4722 | 29.3750 | 29.3056 | +0.903 [−0.625,+2.500]; .31892395 | +0.833 [−0.764,+2.361]; .31265259 | +0.069 [−1.528,+1.806]; .99822998 |
| E X lo | 0.00868 | 0.00868 | 0 | 0 [0,0]; 1 | −0.009 [−0.026,0]; 1 | +0.009 [0,+0.026]; 1 |
| E X hi | 0 | 0 | 0 | 0 [0,0]; 1 | 0 [0,0]; 1 | 0 [0,0]; 1 |
| S M lo | 43.8889 | 46.3889 | 44.9306 | +2.500 [−0.208,+6.528]; .14907837 | +1.042 [−1.875,+5.417]; .59307861 | +1.458 [−0.417,+3.333]; .16864777 |
| S M hi | 33.6806 | 35.9028 | 35.9722 | +2.222 [+0.694,+3.819]; .01477051 | +2.292 [+0.972,+3.819]; .00323486 | −0.069 [−1.042,+0.903]; .92492676 |
| S X lo | 0.00868 | 0.00868 | 0 | 0 [0,0]; 1 | −0.009 [−0.026,0]; 1 | +0.009 [0,+0.026]; 1 |
| S X hi | 0 | 0 | 0 | 0 [0,0]; 1 | 0 [0,0]; 1 | 0 [0,0]; 1 |

Across the lower-load jitter levels, the exploratory NoCone−Orig contrast is **+2.361 pp [0.521, 4.757], exact p=.02004242** with swept windows versus **+1.146 pp [−0.035, 2.396], p=.18155670** with endpoint locks. A difference in significance is not a significant difference: the primary granularity effect is unresolved. The swept/high-jitter cell has a positive unadjusted NoCone−Orig result, but it was **below** the required reference completion band, and PIE also improved vs Orig there. In the only lower-load cell where Orig met the band, swept/low jitter, the NoCone–Orig CI includes zero. At saturation `[0,0]` is a degenerate sample bootstrap at the floor (zero nonzero seed pairs), not a population equivalence interval.

## Manipulation, safety, and liveness checks

- **Lower load:** no zero-completion episodes across the three arms, but the pre-fixed 40–80% mean-completion criterion for Orig was met in **1/4** cells only (swept/low). The other Orig means were 38.96%, 28.47% and 33.68%; NoCone met the band in two cells, PIE in one. The design-labeled moderate level is therefore best described as *lower-load, non-gridlocked*, not a calibrated 40–80% regime across jitter and granularity. No workloads, thresholds or treatments were changed.
- **High load:** 288 tasks require a crossing per direction; even the optimistic half-edge bound of 120 crossings/direction cannot serve this demand by 120 s. The implemented single-incoming claim per destination further caps each directed cut edge at **60** crossings even under swept windows; finer locks permit pipelining on **adjacent** edges, not simultaneous use of one edge. Actual mean total crossings at high load were only **2.40–2.65/episode** across arms/cells, far below either ceiling. This supports a severe realized progress bottleneck, not the claim that cut transport was running at its capacity. At low jitter, only one seed per Orig/NoCone cell completed one task (19/20 no completions); PIE completed none. At high jitter, all 60 episodes per granularity had no completed task. Mean longest high-load completion gap (including the terminal censored period) was **119.2–120 s**. Lower-load cells had mean gaps **22.11–31.00 s** and **27.65–41.40** cut crossings across arms. No theorem of eventual fleet progress follows.
- **Shield and safety:** starts sampled without replacement, at rest, with algebraic initial surface clearance ≥0.56 m. **80** seed/load/jitter input worlds, **480** episode starts, **0** adjustments. The swept shield permits exclusive source/destination half-edge windows under rest-to-rest 2 s motion. Independent integer trajectory boxes over every 0.25 s interval checked incident-support pairs; disjoint lattice supports are ≥1 m apart. Across **480 episodes** there were **0 contacts and 0 unresolved swept pair intervals**, with a minimum certified box surface clearance **0.13367 m** for swept windows (coarse ≥0.56 m). **217,917** adjacent-edge coflow pair-intervals in swept versus **0** in coarse verify the treatment was exercised; these are pair-interval counts, not independent samples or trips. PIE exercised **44,722** dependency holds, **78,919** dummy-decoded moves, **11,186** carried moves, **20,597** reused suffixes and **1,084** accepted local improvements. The safety result is for model disks, grid supports, and start-only jitter; it is not a continuous-world equivalence test or factory safety case.

**Boundary:** NoCone shows a small positive exploratory signal on this lower-load swept roadmap, not a confirmed planner-by-executor benefit and not an advantage over PIE-D MCP. Both shield modes fail to restore completion under the high-load configuration. The floor prevents separation of planner effects there; high fleet density, load, simple prioritized search, terminal holds and hard commit cuts remain competing explanations. A follow-up should freeze a map/arrival regime using **DEV only**, calibrate the moderate-band check before fresh seeds, vary density separately from offered arrival intensity, and test identical enumeration and external continuous baselines under matched disturbance tapes. The historical performance claim stays on hold.

## Reproduce

```cmd
python -B experiments/confirmatory_v7/l3_executor_diagnostic/run_p01_executor_diagnostic.py
python -B experiments/confirmatory_v7/l3_executor_diagnostic/run_p01_executor_diagnostic.py --check-previous
```

Before any workload draw the native hand-built fixture passed the parked-node, coarse vs swept follower, reverse-edge and delayed-MCP tests. The two clean Windows C++17 `-O3` builds/runs used 16 worker threads and exited **0** in **2.263 s** and **2.286 s** (runner clock, including build and JSON export). Both produced deterministic scientific SHA-256 **`521c24ba75b070b1dd244889fa322a721168367f7287dd53eec8b3012dd6bc15`**. Temporary build directories are removed on exit.
