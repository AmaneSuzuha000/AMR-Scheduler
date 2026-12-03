# L4 Confirmatory Study | Scarcity-constrained post-decision neural dispatch

**2 of 4 primary contrasts met the superiority criterion.** Heavy contention changed by -8.03 pp versus Unconstrained_NNVFA and -2.71 pp versus Analytical_OR. The OR contrast met the exploratory closure criterion. All 20 base small instances were certified under both deterministic and nonanticipative two-stage models.

The balanced confirmatory mixture gives equal weight to Surge and Mix Shift. Each of 30 seeds supplies one paired cluster with three compatibility–backend cells in each regime. All five fits enter each learned cell mean. Congestion and Mix Shift were held out from fitting. The previously evaluated 3001–3010 seeds were excluded. [Frozen protocol](../../experiments/confirmatory_v7/l4_scarcity_nnvfa/protocol.md)

## Confirmatory primary family

Differences are ScarcityConstrained_NNVFA minus comparator. Positive kits and negative tardiness favor the constrained model. Intervals are paired 10,000-resample percentile seed-cluster intervals. Exact two-sided signed-rank p-values use the sign distribution conditional on the nonzero doubled ranks, including averaged ties. Holm controls the four-test family at .05. The first cutoff is .0125 and the attainable minimum with 30 nonzero differences is 1.862645149×10⁻⁹. Signed-rank inference assumes sign exchangeability under the null.

| Endpoint | Comparator | Δ mean | Paired 95% CI | n / nonzero | Exact p | Holm p | Superiority |
| --- | --- | --- | --- | --- | --- | --- | --- |
| kits | Analytical_OR | +0.152 | [+0.012, +0.296] | 30 / 28 | 0.0524854511 | 0.1049709022 | Inconclusive |
| kits | LVFA | +0.387 | [+0.244, +0.547] | 30 / 28 | 3.762543201e-06 | 1.505017281e-05 | Yes |
| tardiness_s | Analytical_OR | -1.763 | [-4.751, +1.403] | 30 / 30 | 0.2988441475 | 0.2988441475 | Inconclusive |
| tardiness_s | LVFA | -6.637 | [-9.766, -3.594] | 30 / 30 | 0.0003127548844 | 0.0009382646531 | Yes |

The mean-difference CIs are pointwise and are not inversions of the signed-rank tests. Use Holm p-values for confirmatory decisions.

Each episode counts kits assembled by 720 s. Tardiness averages all matured kits after capping their assembly time at 720 s, so it is a lower bound on uncensored lateness. Inference is conditional on the five frozen fits. The DEV fits are repeated training runs on shared data. Primary non-rejections leave the corresponding superiority claims unresolved.

## Exploratory outcomes

Heavy contention uses the legacy busy-tick denominator. The training event counts starts on non-Heavy jobs by Heavy robots while released Heavy work or an announced mandatory Heavy branch remains unfinished, with all Heavy starts as denominator. Kitting wait uses assembly starters by cutoff. The timing column averages each episode’s P95 decision time across the panel.

### Surge and Mix Shift pooled

| Method | Kits | Tard s | On time % | Wait s | Wait cohort | Heavy % | Scarcity starts % | Background done | Unfinished | Idle H ticks | P95 ms¹ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 11.35 | 38.99 | 68.72 | 70.02 | 11.47 | 6.52 | 18.39 | 20.60 | 1.35 | 10.29 | 0.499 |
| Analytical_OR | 11.20 | 40.75 | 67.79 | 73.72 | 11.38 | 9.23 | 27.70 | 20.77 | 1.50 | 7.04 | 0.213 |
| LVFA | 10.97 | 45.63 | 70.45 | 75.86 | 11.03 | 14.07 | 36.77 | 20.98 | 1.73 | 12.17 | 0.331 |
| Unconstrained_NNVFA | 10.94 | 49.15 | 65.99 | 83.51 | 11.09 | 14.55 | 37.24 | 21.77 | 1.76 | 6.05 | 0.341 |
| DFL | 9.95 | 61.42 | 61.59 | 79.76 | 10.09 | 11.76 | 36.00 | 21.99 | 2.75 | 0.81 | 0.331 |
| Rollout | 10.34 | 56.10 | 61.09 | 86.69 | 10.46 | 16.64 | 35.47 | 21.63 | 2.36 | 1.93 | 3.435 |
| NNPFA | 10.64 | 53.43 | 66.02 | 77.35 | 10.80 | 15.65 | 34.39 | 21.18 | 2.06 | 6.46 | 0.349 |
| LPFA | 10.57 | 53.70 | 65.60 | 77.70 | 10.74 | 14.73 | 35.64 | 21.03 | 2.13 | 5.42 | 0.333 |


### Surge

| Method | Kits | Tard s | On time % | Wait s | Wait cohort | Heavy % | Scarcity starts % | Background done | Unfinished | Idle H ticks | P95 ms¹ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 13.01 | 51.50 | 63.53 | 75.97 | 13.20 | 8.44 | 21.63 | 21.52 | 2.15 | 9.17 | 0.510 |
| Analytical_OR | 12.89 | 51.89 | 62.75 | 80.01 | 13.14 | 12.40 | 32.12 | 21.91 | 2.28 | 6.80 | 0.220 |
| LVFA | 12.38 | 64.42 | 63.40 | 85.87 | 12.48 | 17.82 | 39.86 | 22.18 | 2.79 | 12.47 | 0.336 |
| Unconstrained_NNVFA | 12.37 | 66.16 | 59.50 | 93.55 | 12.59 | 19.15 | 40.98 | 23.36 | 2.80 | 5.86 | 0.349 |
| DFL | 11.18 | 76.10 | 55.74 | 79.84 | 11.36 | 16.30 | 39.90 | 23.80 | 3.98 | 0.95 | 0.337 |
| Rollout | 11.98 | 65.38 | 56.75 | 90.58 | 12.13 | 23.34 | 40.42 | 23.37 | 3.19 | 2.33 | 3.684 |
| NNPFA | 12.09 | 66.56 | 60.95 | 82.51 | 12.31 | 20.83 | 38.60 | 22.59 | 3.08 | 6.52 | 0.357 |
| LPFA | 12.06 | 66.02 | 61.01 | 82.21 | 12.28 | 19.23 | 39.43 | 22.38 | 3.10 | 5.28 | 0.336 |


### Mix Shift

| Method | Kits | Tard s | On time % | Wait s | Wait cohort | Heavy % | Scarcity starts % | Background done | Unfinished | Idle H ticks | P95 ms¹ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 9.69 | 26.48 | 73.91 | 64.07 | 9.74 | 4.61 | 15.15 | 19.69 | 0.54 | 11.41 | 0.488 |
| Analytical_OR | 9.51 | 29.62 | 72.82 | 67.42 | 9.62 | 6.06 | 23.28 | 19.63 | 0.72 | 7.29 | 0.206 |
| LVFA | 9.55 | 26.84 | 77.49 | 65.84 | 9.58 | 10.32 | 33.68 | 19.78 | 0.68 | 11.88 | 0.326 |
| Unconstrained_NNVFA | 9.52 | 32.14 | 72.48 | 73.48 | 9.60 | 9.95 | 33.50 | 20.18 | 0.71 | 6.24 | 0.333 |
| DFL | 8.72 | 46.74 | 67.44 | 79.68 | 8.83 | 7.23 | 32.09 | 20.19 | 1.52 | 0.68 | 0.325 |
| Rollout | 8.71 | 46.82 | 65.43 | 82.80 | 8.78 | 9.94 | 30.52 | 19.90 | 1.52 | 1.53 | 3.185 |
| NNPFA | 9.18 | 40.31 | 71.10 | 72.19 | 9.30 | 10.47 | 30.17 | 19.77 | 1.05 | 6.40 | 0.342 |
| LPFA | 9.07 | 41.38 | 70.19 | 73.19 | 9.20 | 10.22 | 31.84 | 19.69 | 1.16 | 5.55 | 0.330 |


### Steady

| Method | Kits | Tard s | On time % | Wait s | Wait cohort | Heavy % | Scarcity starts % | Background done | Unfinished | Idle H ticks | P95 ms¹ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 6.77 | 7.55 | 89.02 | 49.02 | 6.78 | 2.17 | 16.03 | 13.54 | 0.07 | 3.01 | 0.488 |
| Analytical_OR | 6.78 | 6.82 | 89.13 | 52.65 | 6.79 | 2.29 | 25.85 | 13.62 | 0.06 | 2.48 | 0.216 |
| LVFA | 6.76 | 6.85 | 90.95 | 51.06 | 6.78 | 7.04 | 42.51 | 13.60 | 0.07 | 1.92 | 0.319 |
| Unconstrained_NNVFA | 6.73 | 8.76 | 89.10 | 54.51 | 6.75 | 7.45 | 43.22 | 13.67 | 0.10 | 1.89 | 0.329 |
| DFL | 6.56 | 13.84 | 83.74 | 60.29 | 6.61 | 5.62 | 42.90 | 13.70 | 0.28 | 0.65 | 0.328 |
| Rollout | 6.34 | 20.36 | 81.01 | 62.38 | 6.37 | 8.38 | 40.09 | 13.60 | 0.49 | 0.86 | 2.420 |
| NNPFA | 6.65 | 12.65 | 86.32 | 53.99 | 6.69 | 7.45 | 39.40 | 13.60 | 0.18 | 2.35 | 0.342 |
| LPFA | 6.64 | 12.83 | 86.31 | 55.03 | 6.68 | 7.49 | 42.22 | 13.57 | 0.19 | 2.14 | 0.330 |

¹ Episode quote, score and solve timings measured with parallel workers. The large-fleet measurements below use a single process.

### Heavy opportunity cost and service tradeoffs

| Comparator | Endpoint | Δ mean | Paired 95% CI | Pairs |
| --- | --- | --- | --- | --- |
| Analytical_OR | kitting_wait_s | -3.697 | [-5.987, -1.387] | 30 |
| Analytical_OR | heavy_misallocation_pp | -2.708 | [-3.513, -1.942] | 30 |
| Analytical_OR | penalized_heavy_starts_pp | -9.313 | [-10.286, -8.313] | 30 |
| Analytical_OR | background_completed | -0.170 | [-0.373, +0.028] | 30 |
| Analytical_OR | unfinished_kits | -0.152 | [-0.296, -0.012] | 30 |
| Analytical_OR | idle_heavy_during_backlog_ticks | +3.243 | [+2.296, +4.224] | 30 |
| Unconstrained_NNVFA | kitting_wait_s | -13.492 | [-15.622, -11.302] | 30 |
| Unconstrained_NNVFA | heavy_misallocation_pp | -8.029 | [-8.938, -7.131] | 30 |
| Unconstrained_NNVFA | penalized_heavy_starts_pp | -18.851 | [-20.112, -17.613] | 30 |
| Unconstrained_NNVFA | background_completed | -1.170 | [-1.456, -0.906] | 30 |
| Unconstrained_NNVFA | unfinished_kits | -0.408 | [-0.543, -0.278] | 30 |
| Unconstrained_NNVFA | idle_heavy_during_backlog_ticks | +4.236 | [+3.317, +5.237] | 30 |

### Five-initialization variability

Each fitted endpoint mean uses the same 30 paired OOD clusters. The range and sample SD describe variation across the five fit-level means. Individual fit estimates and cluster CIs for every metric and regime are in the JSON.

| Method | Endpoint | Five-fit mean | Cluster 95% CI | Fit 0 | Fit 1 | Fit 2 | Fit 3 | Fit 4 | Fit min–max | Fit SD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | kits | 11.352 | [+10.536, +12.176] | 11.333 | 11.356 | 11.411 | 11.383 | 11.278 | 11.278 to 11.411 | 0.051 |
| ScarcityConstrained_NNVFA | tardiness_s | 38.992 | [+32.772, +45.318] | 39.438 | 38.572 | 36.723 | 38.383 | 41.843 | 36.723 to 41.843 | 1.872 |
| ScarcityConstrained_NNVFA | heavy_misallocation_pp | 6.523 | [+5.185, +7.924] | 6.880 | 6.678 | 4.693 | 8.506 | 5.860 | 4.693 to 8.506 | 1.403 |
| Unconstrained_NNVFA | kits | 10.944 | [+10.214, +11.673] | 10.778 | 11.167 | 10.917 | 11.017 | 10.844 | 10.778 to 11.167 | 0.153 |
| Unconstrained_NNVFA | tardiness_s | 49.151 | [+41.787, +56.357] | 53.090 | 42.110 | 50.532 | 47.738 | 52.286 | 42.110 to 53.090 | 4.439 |
| Unconstrained_NNVFA | heavy_misallocation_pp | 14.553 | [+12.932, +16.169] | 15.799 | 19.322 | 12.055 | 11.384 | 14.204 | 11.384 to 19.322 | 3.190 |
| LVFA | kits | 10.966 | [+10.194, +11.720] | 10.939 | 11.239 | 10.939 | 11.139 | 10.572 | 10.572 to 11.239 | 0.255 |
| LVFA | tardiness_s | 45.629 | [+38.587, +52.815] | 47.708 | 39.945 | 46.595 | 43.006 | 50.890 | 39.945 to 50.890 | 4.246 |
| LVFA | heavy_misallocation_pp | 14.070 | [+12.464, +15.642] | 13.692 | 14.219 | 13.554 | 13.786 | 15.100 | 13.554 to 15.100 | 0.627 |
| DFL | kits | 9.950 | [+9.211, +10.696] | 9.867 | 9.928 | 9.994 | 10.022 | 9.939 | 9.867 to 10.022 | 0.061 |
| DFL | tardiness_s | 61.420 | [+55.006, +67.711] | 62.789 | 61.677 | 60.304 | 60.037 | 62.294 | 60.037 to 62.789 | 1.211 |
| DFL | heavy_misallocation_pp | 11.763 | [+10.013, +13.536] | 11.698 | 11.920 | 11.734 | 12.047 | 11.415 | 11.415 to 12.047 | 0.241 |
| LPFA | kits | 10.568 | [+9.832, +11.307] | 10.628 | 10.561 | 10.600 | 10.506 | 10.544 | 10.506 to 10.628 | 0.048 |
| LPFA | tardiness_s | 53.697 | [+47.514, +59.921] | 53.192 | 54.067 | 52.757 | 55.041 | 53.429 | 52.757 to 55.041 | 0.888 |
| LPFA | heavy_misallocation_pp | 14.729 | [+13.020, +16.421] | 14.602 | 13.729 | 15.184 | 14.927 | 15.203 | 13.729 to 15.203 | 0.610 |
| NNPFA | kits | 10.637 | [+9.899, +11.364] | 10.411 | 10.800 | 10.544 | 10.678 | 10.750 | 10.411 to 10.800 | 0.159 |
| NNPFA | tardiness_s | 53.434 | [+47.113, +59.752] | 57.319 | 50.765 | 54.771 | 52.979 | 51.336 | 50.765 to 57.319 | 2.674 |
| NNPFA | heavy_misallocation_pp | 15.653 | [+13.691, +17.577] | 16.946 | 15.692 | 15.219 | 14.263 | 16.145 | 14.263 to 16.946 | 1.004 |

## Exploratory 2×2×2 mechanism attribution

A toggles 16-hidden-unit tanh MLP versus linear value, B toggles forward-view fitted TD(λ) versus next-tick reward, and C toggles the combined analytical scarcity and fork–join prior. All eight cells share one DEV behavior log, reward, candidate mask and Hungarian solver, with five independent fits per cell. A post-decision edge feature vector describes the local state if dispatched, and the score subtracts its estimated reward advantage over remaining idle. C also adds the analytical opportunity cost and the frozen dual penalty directly to the matching score.

| ABC | Cell | kits | tardiness_s | heavy_misallocation_pp | penalized_heavy_starts_pp |
| --- | --- | --- | --- | --- | --- |
| 010 | LVFA | 10.966 | 45.629 | 14.070 | 36.772 |
| 110 | Unconstrained_NNVFA | 10.944 | 49.151 | 14.553 | 37.240 |
| 111 | ScarcityConstrained_NNVFA | 11.352 | 38.992 | 6.523 | 18.388 |
| 000 | Factorial_000 | 10.797 | 47.429 | 16.954 | 38.496 |
| 001 | Factorial_001 | 11.299 | 37.742 | 2.023 | 8.448 |
| 011 | Factorial_011 | 11.840 | 28.030 | 7.812 | 18.418 |
| 100 | Factorial_100 | 10.981 | 46.415 | 16.611 | 37.661 |
| 101 | Factorial_101 | 11.303 | 38.242 | 1.875 | 8.360 |


| Effect | kits Δ [95% CI] | tardiness_s Δ [95% CI] | heavy_misallocation_pp Δ [95% CI] | penalized_heavy_starts_pp Δ [95% CI] |
| --- | --- | --- | --- | --- |
| A | -0.080 [-0.158, -0.002] | +3.492 [+1.808, +5.308] | -0.324 [-0.616, -0.018] | -0.121 [-0.457, +0.224] |
| B | +0.181 [+0.118, +0.248] | -2.007 [-3.460, -0.627] | +1.374 [+0.710, +2.068] | +4.463 [+3.691, +5.279] |
| C | +0.527 [+0.403, +0.654] | -11.404 [-14.048, -9.048] | -10.989 [-11.961, -9.982] | -24.139 [-25.335, -23.027] |
| AB | -0.174 [-0.245, -0.111] | +3.750 [+2.367, +5.241] | -0.079 [-0.400, +0.248] | +0.340 [+0.087, +0.613] |
| AC | -0.162 [-0.199, -0.126] | +2.238 [+1.452, +2.982] | -0.394 [-0.723, -0.081] | +0.063 [-0.204, +0.326] |
| BC | +0.114 [+0.042, +0.194] | -2.475 [-3.902, -1.034] | +3.845 [+3.124, +4.556] | +5.536 [+4.904, +6.184] |
| ABC | -0.072 [-0.120, -0.024] | +1.482 [+0.658, +2.337] | -0.492 [-0.768, -0.208] | -0.311 [-0.539, -0.083] |

Effects use the orthogonal signed contrast divided by four within each seed. Interactions are half the corresponding two-factor difference-in-differences averaged over the third factor, or one quarter of the three-factor difference-in-differences. The intervals are pointwise. The prior-on treatment bundles the dual penalty, analytical opportunity cost, fork–join marginals, and learned variance and imbalance features. The estimates identify the bundle and its interactions on this workload.

The DEV dual froze at **6.2797** after projecting four reference-policy updates toward the 8% DEV start-event target. Reference rates were 14.79%, 12.85%, 7.49%, 8.26%. The event price is a soft constraint. The deployment policy can still make penalized starts. The learned value is a sum of local approximations. The fork–join proxy uses the maximum forecast branch mean plus 1.645 branch SD, and model inputs use only observed releases and announced kits.

DFL learned a slate softmax regret objective on the DEV release suffix. LPFA and NNPFA are direct likelihood-weighted policy scorers trained on logged exploratory returns. These three references deploy their learned scores through full Hungarian matching. The reference rollout uses bounded candidate and arrival sets. Its runtime and outcomes reflect that restriction.

## Certified small-instance MILP gaps

Twenty independent base instances contain one kit and N robots and jobs, with four instances per size from 6 through 10. Each deterministic solve and two-stage extensive form attained solver status 0 with `mip_rel_gap=0`. Independent path replay matched the certified dual bound on the integer or half-integer cost grid; unrounded solver gaps and dual bounds are in the JSON. A direct service-arc solve hit its time limit during the first execution. The completed runner uses an equivalent route-column projection with one selected route per robot and scenario. Earliest-start labels preserve each tick-0 start or deferral, and a later, more expensive label with an equal or later kit return can be discarded for the same visited set, end location and first-stage action. The two-stage solve knows the release stream and both travel scenarios, uses the same service starts at tick 0 in both scenarios and receives the scenario at tick 1. The clairvoyant wait-and-see lower bound separately optimizes both scenarios with the regime revealed at tick 0. When the two independent optima agree on tick-0 actions, they certify a joint optimum and HiGHS independently solves and replays the witness-restricted joint MILP; otherwise it solves the full route-column model with per-scenario lower bounds.

| Policy | Deterministic mean / max % | Two-stage mean / max % | Wait-and-see mean / max % |
| --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 13.19 / 25.81 | 13.44 / 27.35 | 13.44 / 27.35 |
| Unconstrained_NNVFA | 5.64 / 16.13 | 6.45 / 14.65 | 6.45 / 14.65 |
| Analytical_OR | 7.88 / 22.58 | 7.85 / 16.22 | 7.85 / 16.22 |
| RollingExact | 4.20 / 15.38 | 3.57 / 8.33 | 3.57 / 8.33 |
| LVFA | 7.66 / 18.24 | 7.52 / 16.90 | 7.52 / 16.90 |


| Policy | Fit means, deterministic % | Fit means, two-stage % |
| --- | --- | --- |
| ScarcityConstrained_NNVFA | 14.15 / 14.00 / 13.57 / 13.35 / 10.89 | 14.26 / 15.16 / 13.27 / 12.97 / 11.53 |
| Unconstrained_NNVFA | 5.87 / 5.94 / 5.37 / 5.33 / 5.70 | 6.46 / 6.66 / 5.98 / 6.63 / 6.55 |
| LVFA | 7.41 / 8.03 / 8.44 / 6.60 / 7.82 | 7.49 / 7.97 / 7.04 / 7.28 / 7.81 |


| Seed | N | Deterministic primal / dual | Two-stage primal / dual | Clairvoyant expected bound | Common service variables |
| --- | --- | --- | --- | --- | --- |
| 5021 | 6 | 37.0 / 37.0 | 41.0 / 41.0 | 41.0 | 0 |
| 5022 | 7 | 31.0 / 31.0 | 34.5 / 34.5 | 34.5 | 0 |
| 5023 | 8 | 31.0 / 31.0 | 35.5 / 35.5 | 35.5 | 0 |
| 5024 | 9 | 39.0 / 39.0 | 42.0 / 42.0 | 42.0 | 9 |
| 5025 | 10 | 35.0 / 35.0 | 38.5 / 38.5 | 38.5 | 0 |
| 5026 | 6 | 26.0 / 26.0 | 28.0 / 28.0 | 28.0 | 1 |
| 5027 | 7 | 30.0 / 30.0 | 33.0 / 33.0 | 33.0 | 1 |
| 5028 | 8 | 38.0 / 38.0 | 41.0 / 41.0 | 41.0 | 1 |
| 5029 | 9 | 32.0 / 32.0 | 34.5 / 34.5 | 34.5 | 1 |
| 5030 | 10 | 41.0 / 41.0 | 47.5 / 47.5 | 47.5 | 0 |
| 5031 | 6 | 32.0 / 32.0 | 35.5 / 35.5 | 35.5 | 0 |
| 5032 | 7 | 31.0 / 31.0 | 34.0 / 34.0 | 34.0 | 0 |
| 5033 | 8 | 34.0 / 34.0 | 36.0 / 36.0 | 36.0 | 5 |
| 5034 | 9 | 40.0 / 40.0 | 43.5 / 43.5 | 43.5 | 0 |
| 5035 | 10 | 34.0 / 34.0 | 36.0 / 36.0 | 36.0 | 0 |
| 5036 | 6 | 30.0 / 30.0 | 34.0 / 34.0 | 34.0 | 1 |
| 5037 | 7 | 31.0 / 31.0 | 34.0 / 34.0 | 34.0 | 0 |
| 5038 | 8 | 31.0 / 31.0 | 37.0 / 37.0 | 37.0 | 0 |
| 5039 | 9 | 36.0 / 36.0 | 40.0 / 40.0 | 40.0 | 0 |
| 5040 | 10 | 35.0 / 35.0 | 38.5 / 38.5 | 38.5 | 1 |

Cost sums job and kit flow time plus twice lateness in ticks. The stochastic gap compares expected policy cost to the extensive-form expected optimum. The learned policies and OR use class-dedicated matching from tick 8 onward as the pre-registered complete-recourse rule. RollingExact optimizes known releases at each decision and uses the two-point law before revelation. Differences from the bounds combine online release uncertainty with policy choice. These certificates cover the exact small discretized problems with unlimited assembly.

## Large-fleet latency

Each timing cell has 30 calls across ten paired congestion snapshots and three timed decision calls after one warmup per snapshot. All robots start idle and up to 1.5N released jobs enter the solver. Values are median / P95 in ms and include the transport quote, feature computation and matching. Rollout includes its scenario forecast and candidate evaluation.

| Method | N=10 | N=50 | N=100 | N=300 |
| --- | --- | --- | --- | --- |
| ScarcityConstrained_NNVFA | 0.482 / 0.505 | 1.743 / 1.909 | 7.161 / 7.671 | 94.952 / 98.355 |
| Analytical_OR | 0.212 / 0.258 | 0.795 / 0.903 | 2.982 / 3.206 | 54.831 / 58.531 |
| LVFA | 0.297 / 0.326 | 0.937 / 0.978 | 3.605 / 3.836 | 55.877 / 60.181 |
| Unconstrained_NNVFA | 0.326 / 0.350 | 1.375 / 1.772 | 6.073 / 6.844 | 79.649 / 84.928 |
| DFL | 0.311 / 0.335 | 0.990 / 1.184 | 3.869 / 4.434 | 60.475 / 66.434 |
| Rollout | 4.935 / 5.336 | 10.149 / 10.766 | 18.810 / 20.076 | 166.071 / 179.136 |
| NNPFA | 0.336 / 0.357 | 1.442 / 1.840 | 6.481 / 6.757 | 83.977 / 91.349 |
| LPFA | 0.308 / 0.332 | 1.018 / 1.161 | 3.932 / 4.507 | 62.159 / 69.490 |

## What this resolves

- **Service:** The constrained neural arm beat the prior-off LVFA on both registered endpoints. Neither comparison with Analytical_OR cleared Holm. LVFA still had the higher pooled on-time rate.
- **Heavy contention:** The constrained model reversed the regression versus OR on the busy-tick proxy, but idle Heavy ticks during revealed backlog rose by 3.24 per episode versus OR. The OOD assignment event rate was 18.39%, above the DEV dual target of 8%. The two outcomes have different denominators; the lower contention ratio does not show that the target was enforced or that Heavy use improved in every sense.
- **Mechanism:** The structural bundle accounts for the largest favorable contrast. TD improved kits and censored tardiness on average, while raising Heavy contention. The MLP factor averaged fewer kits and greater tardiness, and linear TD with the same priors was the strongest throughput and tardiness cell in the factorial. These results do not support attributing the primary wins to neural nonlinearity. The comparison is specific to the trained architectures and budgets.
- **Optimization gap:** The constrained model had the largest average gap of the five tested policies in both small-instance panels. Capacity reservation under scarcity and minimizing full-information job-plus-kit cost in these small cases are different objectives. The nonanticipativity premium was zero in all 20 sampled cases; the separate exhaustive fixture checks that the stochastic formulation can detect a positive premium (29.0 vs 28.5 ticks).

## Safety, liveness and efficiency

- **Safety.** 0 illegal dispatches and 0 join precedence violations across 13,140 episodes. Transport reachability is a graph-level audit. Physical collision avoidance and factory certification require separate evidence.
- **Liveness.** All 270 OOD cases, 20 small base cases and 40 DEV trace cases passed the initial construction audit with zero cases adjusted. The feasibility proof covers legal matching, deferral and the specified small recourse rule. Main-panel unfinished counts and idle Heavy ticks qualify the finite-window service results. Queue stability and starvation freedom remain open.
- **Efficiency.** Read conditional wait alongside the assembly-start cohort, completed kits and censored tardiness. The large-fleet test measures dispatch compute time at fixed snapshots. The simulation supports a controlled synthetic F1/F2 workload comparison. External operational deployment claims about real service need independent calibration, broader workload sources and measured robot execution.

## Reproduction

`python -B experiments/confirmatory_v7/l4_scarcity_nnvfa/run_v7_p03.py`

Windows Python 3.14.2, NumPy 2.4.5, SciPy 1.17.1, 16 worker processes on 32 logical CPUs. Elapsed through analysis 56.44 s. Untimed outcome SHA-256 `dd6696c08f6a5a0addfde6b97ee26a9fc8b1fd3769bd78172a48c4c35015338d`.

Frozen DEV checkpoint `543c341424e7134f79d24d05d6872c584776974c140e5e3d280e17d64474652c`. Protocol `ccc4b627f4e55ca4be6a899e47f4d267917070cfa781c9f2e1d46d2d3e6fd32a`. The JSON stores signed-rank counts, paired raw metrics, frozen weights, objective replays and all timing samples. [Summary manifest](CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Runner](../../experiments/confirmatory_v7/l4_scarcity_nnvfa/run_v7_p03.py)
