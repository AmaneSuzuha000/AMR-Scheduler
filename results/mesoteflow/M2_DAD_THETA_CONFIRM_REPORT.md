# M2 external baseline confirmation

M2 freeze SHA-256 `dc1036b4d1b79933f5c67c6eb168527be2994edc06d9059d9109e4a1130dbe27`. M1 archive lock `9de6f9f1ffde4ddf55f2a0a24e176afe3802445a1c979b42caccdd0f61570689`.

Two new arms each ran 450 discrete and 120 continuous episodes. Every pairing matched map, seed, regime, budget, and input fingerprint. SHA-256 hashes identify the original M1 shards and individual archived JSONL lines.

DAD uses the requested mechanism as its specification. A publication or reference implementation was unavailable in the workspace, so publication-level reproduction remains unverified. Slack is time to deadline minus estimated completion duration. Urgent tasks receive a feasible matching first. Loose tasks can bind to a nearby idle robot, with other loose tasks deferred. Predicted-late tasks receive best-effort assignment after feasible work. At most two pre-pickup handoffs or paired swaps can occur per epoch. DAD retains the M1 shared feasibility router and the physical custody and docking locks.

Anytime PIBT uses EDF assignment and a one-step priority inheritance and backtracking search rooted at loaded-first and then earliest-deadline priority. The all-wait assignment is the fallback under the bounded search limit. The discrete gate applies stalls and authoritative closures. The continuous implementation feeds one-step Horizon proposals to the unchanged VDA Base admission and physical shield, which can delay followers in a locally feasible inheritance chain.

## DEV calibration

The selection used seeds 2001–2010. All six DAD configurations ran 150 discrete and 30 continuous K2 episodes each. One fixed PIBT configuration ran the same DEV cells. The initial DEV sweep is archived under `dev_initial`. The final sweep repeated the DEV cells after adding discrete task timestamps to the audit output and fixing the analysis entry point. The initial sweep recorded DAD overruns for theta 56 and a continuous PIBT P95 of 1.1557 ms. Wall-clock contention can change timing and cause wall-clock cutoffs to change decisions.

Minimize safety violations, prefer zero overruns, maximize equally weighted discrete and K2 on-time rates, maximize equally weighted completion rates, minimize overrun count, then smaller theta and swap gain.

| Arm | Theta | Swap gain | Discrete on time | K2 on time | Safety violations | Overruns |
|---|---:|---:|---:|---:|---:|---:|
| DAD_Theta_2026 | 12 | 2 | 42.05% | 24.92% | 0 | 0 |
| DAD_Theta_2026 | 12 | 5 | 41.45% | 25.25% | 0 | 0 |
| DAD_Theta_2026 | 32 | 2 | 42.25% | 44.17% | 0 | 0 |
| DAD_Theta_2026 | 32 | 5 | 41.57% | 44.92% | 0 | 0 |
| DAD_Theta_2026 | 56 | 2 | 42.25% | 54.83% | 0 | 0 |
| DAD_Theta_2026 | 56 | 5 | 41.57% | 56.58% | 0 | 0 |
| Anytime_PIBT_EDF | 0 | 0 | 30.65% | 56.25% | 0 | 0 |

Selected DAD theta **56** and swap gain **5** in workload time units.

## Confirmation outcomes and timing

The selected DAD threshold produced zero loose-task deferrals in discrete confirmation. In continuous confirmation it recorded 19,283 task-epoch deferrals. The swap mechanism ran in both workloads.

Discrete scores use the 100-tick horizon. K1 task scores use the 100-second snapshot and K2 scores use 240 seconds. Timing and safety cover the full trace in both K1 and K2. P95 is the pooled empirical decision quantile using the M1 order-statistic rule. The peak is the maximum of all raw decision samples. The shared overrun threshold is 25 ms.

| Suite | Scope | Arm | Episodes | On time | Completed | Mean tardiness | Decisions | P95 ms | Peak ms | Overruns | Safety events |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| discrete | pooled | MesoTE_Flow_Full | 450 | 51.23% | 76.32% | 10.706 | 45,000 | 10.7566 | 23.8441 | 0 | 0 |
| discrete | pooled | cpsa_fast_lifelong | 450 | 29.31% | 72.13% | 12.661 | 45,000 | 0.7266 | 5.8372 | 0 | 0 |
| discrete | pooled | rhcr_w12_h4 | 450 | 30.18% | 73.54% | 11.951 | 45,000 | 1.0009 | 7.4688 | 0 | 0 |
| discrete | pooled | wu26_priority_cpsa | 450 | 29.46% | 72.23% | 12.622 | 45,000 | 0.7289 | 6.8705 | 0 | 0 |
| discrete | pooled | TPTS_2017 | 450 | 38.31% | 76.29% | 10.729 | 45,000 | 2.3264 | 5.9378 | 0 | 0 |
| discrete | pooled | CC_LMAPD_RT_v1 | 450 | 35.54% | 75.72% | 10.919 | 45,000 | 2.5469 | 5.7788 | 0 | 0 |
| discrete | pooled | RMCA_2021_LNS | 450 | 36.23% | 76.01% | 10.696 | 45,000 | 3.4310 | 10.6617 | 0 | 0 |
| discrete | pooled | FlowBased_2025 | 450 | 46.83% | 76.17% | 11.320 | 45,000 | 2.8305 | 10.5853 | 0 | 0 |
| discrete | pooled | D_TPTS_2024 | 450 | 46.32% | 75.42% | 11.643 | 45,000 | 2.8887 | 11.1133 | 0 | 0 |
| discrete | pooled | DAD_Theta_2026 | 450 | 42.91% | 75.26% | 11.304 | 45,000 | 1.4520 | 4.4330 | 0 | 0 |
| discrete | pooled | Anytime_PIBT_EDF | 450 | 31.88% | 78.84% | 11.108 | 45,000 | 0.1111 | 0.7613 | 0 | 0 |
| discrete | nominal | MesoTE_Flow_Full | 90 | 67.14% | 80.81% | 6.946 | 9,000 | 7.6096 | 16.0969 | 0 | 0 |
| discrete | nominal | DAD_Theta_2026 | 90 | 61.31% | 80.78% | 6.782 | 9,000 | 1.0844 | 2.8429 | 0 | 0 |
| discrete | nominal | Anytime_PIBT_EDF | 90 | 49.14% | 88.86% | 6.480 | 9,000 | 0.0943 | 0.2933 | 0 | 0 |
| discrete | perturbed | MesoTE_Flow_Full | 90 | 53.11% | 78.08% | 9.612 | 9,000 | 10.8502 | 23.8441 | 0 | 0 |
| discrete | perturbed | DAD_Theta_2026 | 90 | 45.03% | 78.47% | 10.048 | 9,000 | 1.4346 | 4.4330 | 0 | 0 |
| discrete | perturbed | Anytime_PIBT_EDF | 90 | 32.53% | 82.53% | 9.873 | 9,000 | 0.1192 | 0.5143 | 0 | 0 |
| discrete | service_jitter | MesoTE_Flow_Full | 90 | 49.89% | 75.64% | 10.119 | 9,000 | 11.3902 | 23.8332 | 0 | 0 |
| discrete | service_jitter | DAD_Theta_2026 | 90 | 41.97% | 73.28% | 10.786 | 9,000 | 1.2908 | 4.0316 | 0 | 0 |
| discrete | service_jitter | Anytime_PIBT_EDF | 90 | 31.14% | 76.75% | 10.134 | 9,000 | 0.1252 | 0.7613 | 0 | 0 |
| discrete | comm_delay_2 | MesoTE_Flow_Full | 90 | 53.00% | 78.06% | 10.379 | 9,000 | 11.5747 | 23.6416 | 0 | 0 |
| discrete | comm_delay_2 | DAD_Theta_2026 | 90 | 43.06% | 77.56% | 10.693 | 9,000 | 1.5573 | 4.4216 | 0 | 0 |
| discrete | comm_delay_2 | Anytime_PIBT_EDF | 90 | 32.42% | 83.03% | 10.089 | 9,000 | 0.1141 | 0.4978 | 0 | 0 |
| discrete | hetero_speed | MesoTE_Flow_Full | 90 | 33.00% | 69.00% | 16.475 | 9,000 | 11.5648 | 23.1892 | 0 | 0 |
| discrete | hetero_speed | DAD_Theta_2026 | 90 | 23.17% | 66.22% | 18.213 | 9,000 | 1.6323 | 4.3608 | 0 | 0 |
| discrete | hetero_speed | Anytime_PIBT_EDF | 90 | 14.19% | 63.03% | 18.964 | 9,000 | 0.1111 | 0.5489 | 0 | 0 |
| continuous | pooled | MesoTE_Flow_Full | 120 | 33.04% | 61.35% | 27.005 | 28,800 | 9.1654 | 19.6644 | 0 | 0 |
| continuous | pooled | cpsa_fast_lifelong | 120 | 29.08% | 55.38% | 29.728 | 28,800 | 15.4008 | 17.8773 | 0 | 0 |
| continuous | pooled | CC_LMAPD_RT_v1 | 120 | 30.00% | 57.02% | 28.727 | 28,800 | 2.7958 | 9.0035 | 0 | 0 |
| continuous | pooled | FlowBased_2025 | 120 | 30.42% | 55.19% | 31.085 | 28,800 | 2.8385 | 6.5515 | 0 | 0 |
| continuous | pooled | D_TPTS_2024 | 120 | 30.79% | 53.62% | 31.251 | 28,800 | 2.8563 | 6.7050 | 0 | 1 |
| continuous | pooled | DAD_Theta_2026 | 120 | 28.62% | 56.85% | 30.219 | 28,800 | 2.9057 | 9.8914 | 0 | 0 |
| continuous | pooled | Anytime_PIBT_EDF | 120 | 29.98% | 61.62% | 26.228 | 28,800 | 0.1551 | 1.3126 | 0 | 0 |
| continuous | K1 | MesoTE_Flow_Full | 60 | 1.92% | 45.46% | 28.148 | 14,400 | 8.9514 | 19.6124 | 0 | 0 |
| continuous | K1 | cpsa_fast_lifelong | 60 | 1.42% | 38.00% | 30.303 | 14,400 | 15.4072 | 17.8773 | 0 | 0 |
| continuous | K1 | CC_LMAPD_RT_v1 | 60 | 1.50% | 38.92% | 29.977 | 14,400 | 2.8090 | 9.0035 | 0 | 0 |
| continuous | K1 | FlowBased_2025 | 60 | 1.75% | 36.04% | 31.580 | 14,400 | 2.8045 | 6.5515 | 0 | 0 |
| continuous | K1 | D_TPTS_2024 | 60 | 1.88% | 33.38% | 32.364 | 14,400 | 2.8209 | 6.7050 | 0 | 0 |
| continuous | K1 | DAD_Theta_2026 | 60 | 1.50% | 41.29% | 29.317 | 14,400 | 2.9549 | 8.4191 | 0 | 0 |
| continuous | K1 | Anytime_PIBT_EDF | 60 | 1.29% | 39.21% | 29.922 | 14,400 | 0.1526 | 1.3126 | 0 | 0 |
| continuous | K2 | MesoTE_Flow_Full | 60 | 64.17% | 77.25% | 25.862 | 14,400 | 9.3816 | 19.6644 | 0 | 0 |
| continuous | K2 | cpsa_fast_lifelong | 60 | 56.75% | 72.75% | 29.152 | 14,400 | 15.3939 | 16.6981 | 0 | 0 |
| continuous | K2 | CC_LMAPD_RT_v1 | 60 | 58.50% | 75.12% | 27.476 | 14,400 | 2.7858 | 4.0490 | 0 | 0 |
| continuous | K2 | FlowBased_2025 | 60 | 59.08% | 74.33% | 30.591 | 14,400 | 2.9020 | 5.7134 | 0 | 0 |
| continuous | K2 | D_TPTS_2024 | 60 | 59.71% | 73.88% | 30.138 | 14,400 | 2.8975 | 6.5588 | 0 | 1 |
| continuous | K2 | DAD_Theta_2026 | 60 | 55.75% | 72.42% | 31.121 | 14,400 | 2.8501 | 9.8914 | 0 | 0 |
| continuous | K2 | Anytime_PIBT_EDF | 60 | 58.67% | 84.04% | 22.533 | 14,400 | 0.1591 | 1.1162 | 0 | 0 |

## Audit findings

Both new arms recorded zero collisions, physical overlaps, custody violations, and 25 ms overruns across 147,600 decisions. PIBT recorded 4 continuous decisions at or above 1 ms. The pooled discrete and continuous P95 values both met the 1 ms target.

The post-run verifier correction checks the logged planner closure sets with the two-tick observation delay and validates the executed positions against the current authoritative closure sets. The JSON outputs record the verifier source hash.

Discrete replay checks vertex and edge conflicts, adjacency, reconstructed closures, motion clocks, and stall execution. Continuous replay checks the swept-segment lower bound on inter-robot distance, centerline geometry, and the released VDA Base versus crossing ledger. New arms also have a replayable custody ledger. Archived rows carry the original simulator custody counters, and their task custody cannot be reconstructed independently from their saved traces. Continuous positions alone cannot recover every acceleration event, so the simulator kinematic counters are retained separately.

| Suite | Case (map, seed, regime, arm, budget) | Failure counts |
|---|---|---|
| continuous | B, 4014, K2, D_TPTS_2024, 25 | {'protocol_violations': 1} |

## Paired tests

The main Holm family includes all 234 available Full-versus-baseline tests across suites, scopes, and the three outcome metrics. A second Holm family covers 108 new-arm comparisons with FlowBased and D-TPTS. Reported CIs are pointwise percentile intervals from 10,000 resampled seed clusters. Tests use exact two-sided signed ranks with zeros dropped and tied midranks. Differences are treatment minus comparator with on-time and completion in percentage points.

The matrix has ten external baselines for discrete and six with saved continuous rows. The unavailable continuous arms are `rhcr_w12_h4`, `wu26_priority_cpsa`, `TPTS_2017`, `RMCA_2021_LNS`. The continuous pooled estimand gives equal weight to K1 and K2 and combines different scoring horizons.

| Suite | Scope | Metric | Treatment | Comparator | Difference | 95% CI | Exact p | Holm p | Result |
|---|---|---|---|---|---:|---|---:|---:|---|
| discrete | pooled | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +21.9222 | [+21.1944, +22.6444] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +21.0500 | [+20.3833, +21.6889] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +21.7722 | [+21.0556, +22.5000] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +12.9222 | [+12.3500, +13.4722] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +15.6833 | [+15.0667, +16.2944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +15.0000 | [+14.3389, +15.6556] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +4.3944 | [+3.9111, +4.8833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +4.9056 | [+4.2722, +5.5500] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +8.3222 | [+7.8332, +8.8167] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +19.3444 | [+18.7389, +19.9667] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +4.1889 | [+3.8833, +4.4944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +2.7778 | [+2.3167, +3.3000] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +4.0833 | [+3.6611, +4.5000] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | TPTS_2017 | +0.0278 | [-0.4612, +0.5667] | 0.682712 | 1 | inconclusive |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +0.6000 | [+0.0667, +1.1389] | 0.0368139 | 1 | inconclusive |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +0.3111 | [-0.1278, +0.7833] | 0.314896 | 1 | inconclusive |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +0.1500 | [-0.3778, +0.7722] | 0.929303 | 1 | inconclusive |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +0.9000 | [+0.4388, +1.3889] | 0.00157561 | 0.111868 | inconclusive |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +1.0556 | [+0.6056, +1.5222] | 9.95193e-05 | 0.00945433 | favorable |
| discrete | pooled | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -2.5222 | [-3.0667, -1.9944] | 7.45058e-09 | 1.17719e-06 | adverse |
| discrete | pooled | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -1.9543 | [-2.1072, -1.8033] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -1.2445 | [-1.4514, -1.0525] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -1.9156 | [-2.0693, -1.7651] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | TPTS_2017 | -0.0231 | [-0.2189, +0.1579] | 0.772669 | 1 | inconclusive |
| discrete | pooled | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -0.2133 | [-0.4230, -0.0128] | 0.0832006 | 1 | inconclusive |
| discrete | pooled | tard | MesoTE_Flow_Full | RMCA_2021_LNS | +0.0099 | [-0.1937, +0.1866] | 0.407348 | 1 | inconclusive |
| discrete | pooled | tard | MesoTE_Flow_Full | FlowBased_2025 | -0.6138 | [-0.8460, -0.4263] | 9.31323e-09 | 1.44355e-06 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | D_TPTS_2024 | -0.9373 | [-1.1091, -0.7782] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | DAD_Theta_2026 | -0.5983 | [-0.7947, -0.4126] | 2.55182e-07 | 3.64911e-05 | favorable |
| discrete | pooled | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | -0.4019 | [-0.5499, -0.2417] | 6.35274e-05 | 0.00623131 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +22.3889 | [+20.5000, +24.3333] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +20.0278 | [+18.1667, +21.9722] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +21.9444 | [+20.0278, +23.9167] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +11.6944 | [+9.8889, +13.5278] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +12.5556 | [+10.5556, +14.6389] | 3.72529e-09 | 6.03497e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +12.5833 | [+10.7222, +14.5000] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +1.5556 | [+0.0833, +3.1389] | 0.120561 | 1 | inconclusive |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +2.3333 | [+0.8882, +3.8611] | 0.00856926 | 0.548433 | inconclusive |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +5.8333 | [+4.1111, +7.5556] | 9.31323e-07 | 0.00012666 | favorable |
| discrete | nominal | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +18.0000 | [+15.7500, +20.3056] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +1.4444 | [+0.8611, +2.0556] | 6.56843e-05 | 0.00633813 | favorable |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +1.1389 | [+0.6667, +1.6389] | 0.000106335 | 0.00999546 | favorable |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +1.3333 | [+0.8056, +1.8611] | 6.05881e-05 | 0.00605881 | favorable |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | TPTS_2017 | -0.7778 | [-1.2500, -0.3056] | 0.00403821 | 0.274599 | inconclusive |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -1.0278 | [-1.7500, -0.2778] | 0.0165581 | 0.960369 | inconclusive |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | -0.6389 | [-1.1389, -0.1111] | 0.0137749 | 0.812717 | inconclusive |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | -1.4722 | [-2.0278, -0.9444] | 2.57492e-05 | 0.00270367 | adverse |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | -1.0000 | [-1.6111, -0.4167] | 0.00390935 | 0.269745 | inconclusive |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +0.0278 | [-0.4722, +0.5556] | 0.923416 | 1 | inconclusive |
| discrete | nominal | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -8.0556 | [-9.2500, -6.8611] | 1.86265e-09 | 4.35859e-07 | adverse |
| discrete | nominal | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -1.1522 | [-1.3675, -0.9500] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -0.2622 | [-0.4881, -0.0531] | 0.0379062 | 1 | inconclusive |
| discrete | nominal | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -1.0553 | [-1.2386, -0.8789] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | nominal | tard | MesoTE_Flow_Full | TPTS_2017 | +0.6192 | [+0.4375, +0.7975] | 1.65403e-06 | 0.000219986 | adverse |
| discrete | nominal | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +0.6422 | [+0.3467, +0.8983] | 1.39661e-05 | 0.00153627 | adverse |
| discrete | nominal | tard | MesoTE_Flow_Full | RMCA_2021_LNS | +0.6117 | [+0.3983, +0.8247] | 1.18464e-05 | 0.0013268 | adverse |
| discrete | nominal | tard | MesoTE_Flow_Full | FlowBased_2025 | +0.0775 | [-0.1211, +0.2725] | 0.251258 | 1 | inconclusive |
| discrete | nominal | tard | MesoTE_Flow_Full | D_TPTS_2024 | -0.0942 | [-0.2703, +0.0864] | 0.351812 | 1 | inconclusive |
| discrete | nominal | tard | MesoTE_Flow_Full | DAD_Theta_2026 | +0.1639 | [+0.0111, +0.3111] | 0.0244182 | 1 | inconclusive |
| discrete | nominal | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | +0.4656 | [+0.1230, +0.7928] | 0.0126848 | 0.773771 | inconclusive |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +23.1389 | [+21.3889, +24.8333] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +22.6944 | [+21.0556, +24.2778] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +23.0556 | [+21.4167, +24.6944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +14.7500 | [+13.4444, +16.0556] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +16.6389 | [+15.1111, +18.1118] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +15.8056 | [+14.4444, +17.0833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +5.1389 | [+3.9722, +6.4167] | 7.45058e-09 | 1.17719e-06 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +6.1111 | [+4.5556, +7.5285] | 4.54485e-07 | 6.3628e-05 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +8.0833 | [+6.7222, +9.4722] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +20.5833 | [+18.9722, +22.2222] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +3.0556 | [+2.3889, +3.7222] | 2.6077e-08 | 3.88548e-06 | favorable |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +1.5000 | [+0.7500, +2.3056] | 0.000724658 | 0.0569572 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +2.4167 | [+1.6944, +3.1389] | 1.19209e-06 | 0.00015974 | favorable |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | TPTS_2017 | -0.8611 | [-1.5556, -0.1389] | 0.0260968 | 1 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -0.2222 | [-1.2500, +0.8889] | 0.475805 | 1 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | -0.9444 | [-1.6111, -0.2771] | 0.017414 | 0.992597 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | -0.3889 | [-1.2778, +0.6111] | 0.164653 | 1 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +0.1667 | [-0.7778, +1.1944] | 0.885366 | 1 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | -0.3889 | [-0.9167, +0.0833] | 0.189539 | 1 | inconclusive |
| discrete | perturbed | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -4.4444 | [-5.4167, -3.5278] | 1.86265e-09 | 4.35859e-07 | adverse |
| discrete | perturbed | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -2.1222 | [-2.4378, -1.8164] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -1.5006 | [-1.8464, -1.1917] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | perturbed | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -1.9578 | [-2.2703, -1.6491] | 3.72529e-09 | 6.03497e-07 | favorable |
| discrete | perturbed | tard | MesoTE_Flow_Full | TPTS_2017 | -0.1211 | [-0.5045, +0.2247] | 0.971708 | 1 | inconclusive |
| discrete | perturbed | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -0.4389 | [-0.9422, -0.0375] | 0.070694 | 1 | inconclusive |
| discrete | perturbed | tard | MesoTE_Flow_Full | RMCA_2021_LNS | -0.0778 | [-0.3497, +0.1725] | 0.666461 | 1 | inconclusive |
| discrete | perturbed | tard | MesoTE_Flow_Full | FlowBased_2025 | -0.7328 | [-1.1064, -0.4039] | 3.99314e-05 | 0.004073 | favorable |
| discrete | perturbed | tard | MesoTE_Flow_Full | D_TPTS_2024 | -1.0614 | [-1.3639, -0.7589] | 4.71249e-07 | 6.55036e-05 | favorable |
| discrete | perturbed | tard | MesoTE_Flow_Full | DAD_Theta_2026 | -0.4367 | [-0.7992, -0.0911] | 0.0199475 | 1 | inconclusive |
| discrete | perturbed | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | -0.2617 | [-0.5339, +0.0156] | 0.0992869 | 1 | inconclusive |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +21.0556 | [+19.9722, +22.1389] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +20.9167 | [+19.8056, +22.0278] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +20.9722 | [+19.8889, +22.1111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +11.3056 | [+10.3333, +12.3056] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +16.2500 | [+15.0000, +17.5278] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +15.5000 | [+14.2222, +16.8333] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +4.6111 | [+3.3889, +5.8056] | 3.241e-07 | 4.56981e-05 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +4.6944 | [+3.4444, +5.9167] | 4.97326e-07 | 6.8631e-05 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +7.9167 | [+6.7778, +9.0562] | 3.72529e-09 | 6.03497e-07 | favorable |
| discrete | service_jitter | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +18.7500 | [+17.4444, +20.0833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +4.8333 | [+3.7500, +6.0556] | 7.45058e-09 | 1.17719e-06 | favorable |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +3.8056 | [+2.7222, +4.9722] | 2.38419e-07 | 3.43323e-05 | favorable |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +4.9167 | [+3.8333, +6.0278] | 1.11759e-08 | 1.72108e-06 | favorable |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | TPTS_2017 | +0.9444 | [-0.6944, +2.7507] | 0.614623 | 1 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +1.5278 | [+0.4167, +2.8056] | 0.0245384 | 1 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +1.1111 | [+0.1667, +2.1111] | 0.0638487 | 1 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +0.7222 | [-0.3056, +1.7500] | 0.189562 | 1 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +1.7778 | [+0.7500, +2.8611] | 0.00372243 | 0.26057 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +2.3611 | [+1.1111, +3.7500] | 0.000639617 | 0.051809 | inconclusive |
| discrete | service_jitter | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -1.1111 | [-2.0000, -0.2500] | 0.0295918 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -1.5844 | [-1.9233, -1.2847] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -1.2219 | [-1.6331, -0.8594] | 3.1665e-08 | 4.68642e-06 | favorable |
| discrete | service_jitter | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -1.6172 | [-1.9617, -1.3089] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | service_jitter | tard | MesoTE_Flow_Full | TPTS_2017 | -0.1022 | [-0.6000, +0.3622] | 0.666474 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -0.0681 | [-0.4306, +0.2708] | 0.780437 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | RMCA_2021_LNS | +0.2072 | [-0.1958, +0.5945] | 0.268738 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | FlowBased_2025 | -0.3439 | [-0.7336, +0.0217] | 0.100397 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | D_TPTS_2024 | -0.5314 | [-0.9422, -0.1639] | 0.0196608 | 1 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | DAD_Theta_2026 | -0.6664 | [-1.0953, -0.2716] | 0.00410519 | 0.275048 | inconclusive |
| discrete | service_jitter | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | -0.0147 | [-0.2786, +0.2414] | 0.868899 | 1 | inconclusive |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +24.0278 | [+22.3611, +25.6111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +22.8889 | [+21.0556, +24.6667] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +24.0278 | [+22.3889, +25.5833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +14.7500 | [+13.1944, +16.2778] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +17.5833 | [+16.0556, +19.0833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +15.9722 | [+14.2778, +17.6667] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +5.1389 | [+3.6111, +6.6944] | 5.51343e-07 | 7.5534e-05 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +4.5556 | [+3.1111, +6.0278] | 2.83122e-06 | 0.000342578 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +9.9444 | [+8.5556, +11.3056] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +20.5833 | [+18.7500, +22.4444] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +2.8611 | [+2.0556, +3.6667] | 1.1269e-06 | 0.000152132 | favorable |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +1.7500 | [+1.0278, +2.4722] | 0.000114322 | 0.0105176 | favorable |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +3.0000 | [+2.2222, +3.7778] | 1.19209e-07 | 1.72853e-05 | favorable |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | TPTS_2017 | -1.1111 | [-1.9167, -0.3333] | 0.0102489 | 0.645679 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +0.5556 | [-0.3889, +1.4722] | 0.277978 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | -0.7778 | [-1.6111, +0.0833] | 0.0512434 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | -0.2778 | [-1.4167, +1.0000] | 0.298548 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +0.0278 | [-1.0278, +1.0556] | 0.934653 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +0.5000 | [-0.5000, +1.5556] | 0.526232 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -4.9722 | [-5.8333, -4.0833] | 3.72529e-09 | 6.03497e-07 | adverse |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -1.5042 | [-1.8800, -1.1311] | 1.86265e-08 | 2.83122e-06 | favorable |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -0.8058 | [-1.1392, -0.4644] | 0.000133671 | 0.0120304 | favorable |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -1.5608 | [-1.9181, -1.1975] | 1.86265e-08 | 2.83122e-06 | favorable |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | TPTS_2017 | +0.5606 | [+0.2794, +0.8339] | 0.000951774 | 0.0723349 | inconclusive |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -0.1675 | [-0.6031, +0.2056] | 0.734182 | 1 | inconclusive |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | RMCA_2021_LNS | +0.3264 | [-0.0533, +0.6878] | 0.0205412 | 1 | inconclusive |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | FlowBased_2025 | -0.7258 | [-1.1898, -0.3122] | 0.00143164 | 0.10451 | inconclusive |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | D_TPTS_2024 | -0.9814 | [-1.2675, -0.7114] | 3.53903e-08 | 5.20237e-06 | favorable |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | DAD_Theta_2026 | -0.3144 | [-0.7497, +0.0739] | 0.341325 | 1 | inconclusive |
| discrete | comm_delay_2 | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | +0.2897 | [-0.0295, +0.5994] | 0.0758371 | 1 | inconclusive |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +19.0000 | [+17.6111, +20.3333] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +18.7222 | [+17.3056, +20.1111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +18.8611 | [+17.4722, +20.1944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | TPTS_2017 | +12.1111 | [+10.7500, +13.4722] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +15.3889 | [+14.0000, +16.7222] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +15.1389 | [+13.6111, +16.6111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +5.5278 | [+4.2778, +6.8056] | 1.49012e-08 | 2.27988e-06 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +6.8333 | [+5.5833, +8.1111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +9.8333 | [+8.6389, +11.0000] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +18.8056 | [+17.4444, +20.1944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +8.7500 | [+7.8889, +9.6111] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | rhcr_w12_h4 | +5.6944 | [+4.8056, +6.5833] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | wu26_priority_cpsa | +8.7500 | [+7.8611, +9.6944] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | TPTS_2017 | +1.9444 | [+0.8056, +3.2778] | 0.00147299 | 0.106056 | inconclusive |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +2.1667 | [+1.3333, +3.0000] | 1.93343e-05 | 0.00204943 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | RMCA_2021_LNS | +2.8056 | [+1.6389, +4.0278] | 6.53416e-05 | 0.00633813 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +2.1667 | [+1.2500, +3.0556] | 0.000122145 | 0.0111152 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +3.5278 | [+2.6111, +4.4167] | 8.56817e-08 | 1.25095e-05 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +2.7778 | [+1.7778, +3.7778] | 1.10865e-05 | 0.00125277 | favorable |
| discrete | hetero_speed | comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +5.9722 | [+4.7500, +7.1389] | 1.86265e-08 | 2.83122e-06 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | cpsa_fast_lifelong | -3.4086 | [-3.8239, -2.9981] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | rhcr_w12_h4 | -2.4319 | [-2.7678, -2.0739] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | wu26_priority_cpsa | -3.3869 | [-3.7956, -2.9769] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | TPTS_2017 | -1.0719 | [-1.5447, -0.6544] | 9.54047e-06 | 0.00109673 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -1.0344 | [-1.4081, -0.6580] | 1.39661e-05 | 0.00153627 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | RMCA_2021_LNS | -1.0178 | [-1.4475, -0.6197] | 3.54424e-05 | 0.00368601 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | FlowBased_2025 | -1.3442 | [-1.7308, -0.9619] | 3.14787e-07 | 4.46998e-05 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | D_TPTS_2024 | -2.0183 | [-2.3856, -1.6714] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | DAD_Theta_2026 | -1.7378 | [-2.0167, -1.4542] | 1.86265e-09 | 4.35859e-07 | favorable |
| discrete | hetero_speed | tard | MesoTE_Flow_Full | Anytime_PIBT_EDF | -2.4883 | [-2.8414, -2.1392] | 1.86265e-09 | 4.35859e-07 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +3.9583 | [+2.9583, +4.9375] | 5.72205e-06 | 0.000675201 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +3.0417 | [+2.1250, +3.9167] | 1.71661e-05 | 0.00185394 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +2.6250 | [+1.7292, +3.5000] | 5.34058e-05 | 0.00539398 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +2.2500 | [+1.2917, +3.2292] | 0.000511169 | 0.0419159 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +4.4167 | [+3.5417, +5.2917] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | pooled | cont_ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +3.0625 | [+1.8542, +4.2917] | 0.000221252 | 0.0194702 | favorable |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +5.9792 | [+4.6458, +7.3958] | 3.8147e-06 | 0.000457764 | favorable |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +4.3333 | [+2.3542, +6.1458] | 0.000720978 | 0.0569572 | inconclusive |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +6.1667 | [+4.5417, +7.8333] | 3.8147e-06 | 0.000457764 | favorable |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +7.7292 | [+6.3750, +9.0839] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +4.5000 | [+2.4370, +6.4792] | 0.000366211 | 0.0307617 | favorable |
| continuous | pooled | cont_comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -0.2708 | [-1.9792, +1.4792] | 0.741547 | 1 | inconclusive |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | cpsa_fast_lifelong | -2.7230 | [-3.8678, -1.5824] | 0.000322342 | 0.0277214 | favorable |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -1.7220 | [-3.0555, -0.2713] | 0.0239506 | 1 | inconclusive |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | FlowBased_2025 | -4.0804 | [-5.2273, -2.9119] | 9.53674e-06 | 0.00109673 | favorable |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | D_TPTS_2024 | -4.2462 | [-5.4015, -3.0598] | 1.90735e-05 | 0.00204086 | favorable |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | DAD_Theta_2026 | -3.2144 | [-4.7110, -1.6975] | 0.000482559 | 0.0400524 | favorable |
| continuous | pooled | cont_tard_s | MesoTE_Flow_Full | Anytime_PIBT_EDF | +0.7770 | [-0.7800, +2.2893] | 0.277355 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +0.5000 | [+0.0417, +0.9583] | 0.0625 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +0.4167 | [-0.0010, +0.8750] | 0.0844116 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +0.1667 | [-0.2500, +0.5833] | 0.562927 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +0.0417 | [-0.3750, +0.5000] | 0.95517 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +0.4167 | [-0.0417, +0.8750] | 0.0690918 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +0.6250 | [+0.2083, +1.0417] | 0.0119629 | 0.741699 | inconclusive |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +7.4583 | [+5.8750, +9.0000] | 5.72205e-06 | 0.000675201 | favorable |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +6.5417 | [+5.1250, +7.9167] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +9.4167 | [+7.7917, +10.9594] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +12.0833 | [+10.4583, +13.5833] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +4.1667 | [+2.5833, +5.7083] | 0.000110626 | 0.0102882 | favorable |
| continuous | K1 | cont_comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +6.2500 | [+5.4583, +7.0417] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | cpsa_fast_lifelong | -2.1558 | [-2.6924, -1.5578] | 1.33514e-05 | 0.00148201 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -1.8296 | [-2.2248, -1.4245] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | FlowBased_2025 | -3.4320 | [-3.8752, -2.9513] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | D_TPTS_2024 | -4.2166 | [-4.7403, -3.7031] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | DAD_Theta_2026 | -1.1697 | [-1.5839, -0.7598] | 6.29425e-05 | 0.00623131 | favorable |
| continuous | K1 | cont_tard_s | MesoTE_Flow_Full | Anytime_PIBT_EDF | -1.7748 | [-2.1979, -1.3572] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +7.4167 | [+5.5000, +9.2500] | 7.62939e-06 | 0.00088501 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +5.6667 | [+3.7500, +7.5833] | 3.8147e-05 | 0.00392914 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | FlowBased_2025 | +5.0833 | [+3.1250, +7.0000] | 0.000190735 | 0.0169754 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | D_TPTS_2024 | +4.4583 | [+2.5000, +6.4594] | 0.000333786 | 0.0283718 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +8.4167 | [+6.8333, +10.0417] | 1.90735e-06 | 0.00025177 | favorable |
| continuous | K2 | cont_ot_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | +5.5000 | [+3.1250, +7.9167] | 0.000318527 | 0.0277119 | favorable |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | cpsa_fast_lifelong | +4.5000 | [+2.3750, +6.5833] | 0.000762939 | 0.0587463 | inconclusive |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | +2.1250 | [-1.2500, +5.1667] | 0.129597 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | FlowBased_2025 | +2.9167 | [+0.1667, +5.7917] | 0.0274811 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | D_TPTS_2024 | +3.3750 | [+0.7500, +5.8750] | 0.0228806 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | DAD_Theta_2026 | +4.8333 | [+1.3750, +8.2500] | 0.0130997 | 0.78598 | inconclusive |
| continuous | K2 | cont_comp_pct | MesoTE_Flow_Full | Anytime_PIBT_EDF | -6.7917 | [-10.0417, -3.4583] | 0.000705719 | 0.0564575 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | cpsa_fast_lifelong | -3.2901 | [-5.3822, -1.1837] | 0.00830841 | 0.540047 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | CC_LMAPD_RT_v1 | -1.6145 | [-4.2126, +1.2583] | 0.123093 | 1 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | FlowBased_2025 | -4.7287 | [-6.9961, -2.4538] | 0.00101662 | 0.0762463 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | D_TPTS_2024 | -4.2758 | [-6.6362, -1.9005] | 0.00422096 | 0.278584 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | DAD_Theta_2026 | -5.2592 | [-8.1316, -2.3788] | 0.00120926 | 0.0894852 | inconclusive |
| continuous | K2 | cont_tard_s | MesoTE_Flow_Full | Anytime_PIBT_EDF | +3.3289 | [+0.2984, +6.3772] | 0.0758514 | 1 | inconclusive |
| discrete | pooled | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -3.9278 | [-4.4835, -3.3889] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | pooled | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -3.4167 | [-4.1000, -2.7388] | 7.45058e-09 | 6.70552e-07 | adverse |
| discrete | pooled | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -14.9500 | [-15.7168, -14.2444] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | pooled | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -14.4389 | [-15.3222, -13.6056] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | pooled | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -0.9056 | [-1.4333, -0.3167] | 0.00199735 | 0.0978702 | inconclusive |
| discrete | pooled | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | -0.1556 | [-0.5444, +0.2222] | 0.459189 | 1 | inconclusive |
| discrete | pooled | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +2.6722 | [+2.0500, +3.3278] | 3.72529e-09 | 3.50177e-07 | favorable |
| discrete | pooled | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +3.4222 | [+2.9056, +3.9611] | 1.86265e-09 | 2.01166e-07 | favorable |
| discrete | pooled | tard | DAD_Theta_2026 | FlowBased_2025 | -0.0156 | [-0.2796, +0.2291] | 0.871208 | 1 | inconclusive |
| discrete | pooled | tard | DAD_Theta_2026 | D_TPTS_2024 | -0.3391 | [-0.5218, -0.1640] | 0.000449566 | 0.0242766 | favorable |
| discrete | pooled | tard | Anytime_PIBT_EDF | FlowBased_2025 | -0.2119 | [-0.4786, +0.0249] | 0.370741 | 1 | inconclusive |
| discrete | pooled | tard | Anytime_PIBT_EDF | D_TPTS_2024 | -0.5354 | [-0.7350, -0.3326] | 3.01227e-05 | 0.00195798 | favorable |
| discrete | nominal | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -4.2778 | [-5.6944, -2.8889] | 3.40864e-06 | 0.000272691 | adverse |
| discrete | nominal | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -3.5000 | [-5.2222, -1.8611] | 0.000440273 | 0.024215 | adverse |
| discrete | nominal | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -16.4444 | [-18.4444, -14.5278] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | nominal | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -15.6667 | [-18.0556, -13.3611] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | nominal | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -1.5000 | [-2.1389, -0.8611] | 0.000209391 | 0.0123541 | adverse |
| discrete | nominal | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | -1.0278 | [-1.5833, -0.4722] | 0.000243247 | 0.0136218 | adverse |
| discrete | nominal | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +6.5833 | [+5.3889, +7.7500] | 3.72529e-09 | 3.50177e-07 | favorable |
| discrete | nominal | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +7.0556 | [+5.9167, +8.1667] | 3.72529e-09 | 3.50177e-07 | favorable |
| discrete | nominal | tard | DAD_Theta_2026 | FlowBased_2025 | -0.0864 | [-0.2942, +0.1197] | 0.424915 | 1 | inconclusive |
| discrete | nominal | tard | DAD_Theta_2026 | D_TPTS_2024 | -0.2581 | [-0.4345, -0.0875] | 0.0165091 | 0.610836 | inconclusive |
| discrete | nominal | tard | Anytime_PIBT_EDF | FlowBased_2025 | -0.3881 | [-0.7311, -0.0339] | 0.0599382 | 1 | inconclusive |
| discrete | nominal | tard | Anytime_PIBT_EDF | D_TPTS_2024 | -0.5597 | [-0.8786, -0.2192] | 0.00271963 | 0.123535 | inconclusive |
| discrete | perturbed | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -2.9444 | [-4.6111, -1.3889] | 0.0021109 | 0.101323 | inconclusive |
| discrete | perturbed | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -1.9722 | [-3.5833, -0.3889] | 0.0329053 | 1 | inconclusive |
| discrete | perturbed | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -15.4444 | [-17.1389, -13.8056] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | perturbed | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -14.4722 | [-16.3056, -12.6389] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | perturbed | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -0.0000 | [-0.8889, +1.0000] | 0.679917 | 1 | inconclusive |
| discrete | perturbed | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | +0.5556 | [-0.2778, +1.4722] | 0.363385 | 1 | inconclusive |
| discrete | perturbed | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +4.0556 | [+3.0000, +5.1667] | 2.98023e-08 | 2.5928e-06 | favorable |
| discrete | perturbed | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +4.6111 | [+3.4722, +5.8889] | 1.86265e-08 | 1.63913e-06 | favorable |
| discrete | perturbed | tard | DAD_Theta_2026 | FlowBased_2025 | -0.2961 | [-0.7150, +0.1439] | 0.0929516 | 1 | inconclusive |
| discrete | perturbed | tard | DAD_Theta_2026 | D_TPTS_2024 | -0.6247 | [-1.0431, -0.2055] | 0.00547547 | 0.22997 | inconclusive |
| discrete | perturbed | tard | Anytime_PIBT_EDF | FlowBased_2025 | -0.4711 | [-0.8842, -0.0861] | 0.0399496 | 1 | inconclusive |
| discrete | perturbed | tard | Anytime_PIBT_EDF | D_TPTS_2024 | -0.7997 | [-1.2189, -0.4075] | 0.000651432 | 0.0345259 | favorable |
| discrete | service_jitter | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -3.3056 | [-4.5000, -2.1667] | 1.81049e-06 | 0.00014846 | adverse |
| discrete | service_jitter | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -3.2222 | [-4.4444, -2.0278] | 1.25766e-05 | 0.000905514 | adverse |
| discrete | service_jitter | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -14.1389 | [-15.7222, -12.5556] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | service_jitter | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -14.0556 | [-15.6389, -12.5278] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | service_jitter | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -1.6389 | [-2.8333, -0.5556] | 0.00910684 | 0.34606 | inconclusive |
| discrete | service_jitter | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | -0.5833 | [-1.7778, +0.5833] | 0.508149 | 1 | inconclusive |
| discrete | service_jitter | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +1.8333 | [+0.8333, +2.8611] | 0.00178309 | 0.0909375 | inconclusive |
| discrete | service_jitter | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +2.8889 | [+1.9167, +3.8611] | 4.23193e-06 | 0.000325572 | favorable |
| discrete | service_jitter | tard | DAD_Theta_2026 | FlowBased_2025 | +0.3225 | [-0.0661, +0.7336] | 0.262073 | 1 | inconclusive |
| discrete | service_jitter | tard | DAD_Theta_2026 | D_TPTS_2024 | +0.1350 | [-0.2925, +0.5786] | 0.899205 | 1 | inconclusive |
| discrete | service_jitter | tard | Anytime_PIBT_EDF | FlowBased_2025 | -0.3292 | [-0.6867, -0.0039] | 0.172201 | 1 | inconclusive |
| discrete | service_jitter | tard | Anytime_PIBT_EDF | D_TPTS_2024 | -0.5167 | [-0.8925, -0.1761] | 0.00610361 | 0.250248 | inconclusive |
| discrete | comm_delay_2 | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -4.8056 | [-6.4444, -3.2500] | 4.2282e-06 | 0.000325572 | adverse |
| discrete | comm_delay_2 | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -5.3889 | [-6.9722, -3.9167] | 4.09782e-08 | 3.52412e-06 | adverse |
| discrete | comm_delay_2 | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -15.4444 | [-17.0556, -13.9167] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | comm_delay_2 | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -16.0278 | [-18.0556, -14.1667] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | comm_delay_2 | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -0.7778 | [-2.0833, +0.5556] | 0.1157 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | -0.4722 | [-1.5556, +0.5000] | 0.628982 | 1 | inconclusive |
| discrete | comm_delay_2 | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +4.6944 | [+3.7222, +5.7778] | 3.72529e-09 | 3.50177e-07 | favorable |
| discrete | comm_delay_2 | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +5.0000 | [+4.0000, +5.9722] | 1.49012e-08 | 1.3262e-06 | favorable |
| discrete | comm_delay_2 | tard | DAD_Theta_2026 | FlowBased_2025 | -0.4114 | [-0.9728, +0.1550] | 0.0723796 | 1 | inconclusive |
| discrete | comm_delay_2 | tard | DAD_Theta_2026 | D_TPTS_2024 | -0.6669 | [-1.1100, -0.1594] | 0.000781832 | 0.0406553 | favorable |
| discrete | comm_delay_2 | tard | Anytime_PIBT_EDF | FlowBased_2025 | -1.0156 | [-1.4369, -0.6253] | 1.82446e-05 | 0.00127712 | favorable |
| discrete | comm_delay_2 | tard | Anytime_PIBT_EDF | D_TPTS_2024 | -1.2711 | [-1.6561, -0.9030] | 1.41934e-06 | 0.000117805 | favorable |
| discrete | hetero_speed | ot_pct | DAD_Theta_2026 | FlowBased_2025 | -4.3056 | [-5.5556, -3.0000] | 1.19209e-06 | 0.000100136 | adverse |
| discrete | hetero_speed | ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -3.0000 | [-4.1389, -1.8333] | 3.8445e-05 | 0.00242203 | adverse |
| discrete | hetero_speed | ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -13.2778 | [-14.3333, -12.2222] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | hetero_speed | ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -11.9722 | [-13.1111, -10.8611] | 1.86265e-09 | 2.01166e-07 | adverse |
| discrete | hetero_speed | comp_pct | DAD_Theta_2026 | FlowBased_2025 | -0.6111 | [-1.5833, +0.3056] | 0.207137 | 1 | inconclusive |
| discrete | hetero_speed | comp_pct | DAD_Theta_2026 | D_TPTS_2024 | +0.7500 | [-0.5556, +2.0000] | 0.221202 | 1 | inconclusive |
| discrete | hetero_speed | comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | -3.8056 | [-4.8611, -2.7778] | 1.30385e-07 | 1.10827e-05 | adverse |
| discrete | hetero_speed | comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -2.4444 | [-3.4722, -1.3611] | 0.000230581 | 0.0131431 | adverse |
| discrete | hetero_speed | tard | DAD_Theta_2026 | FlowBased_2025 | +0.3936 | [-0.0278, +0.8200] | 0.0950368 | 1 | inconclusive |
| discrete | hetero_speed | tard | DAD_Theta_2026 | D_TPTS_2024 | -0.2806 | [-0.7039, +0.1389] | 0.218682 | 1 | inconclusive |
| discrete | hetero_speed | tard | Anytime_PIBT_EDF | FlowBased_2025 | +1.1442 | [+0.7200, +1.5647] | 1.88239e-05 | 0.00129885 | adverse |
| discrete | hetero_speed | tard | Anytime_PIBT_EDF | D_TPTS_2024 | +0.4700 | [+0.0706, +0.8553] | 0.0254444 | 0.915999 | inconclusive |
| continuous | pooled | cont_ot_pct | DAD_Theta_2026 | FlowBased_2025 | -1.7917 | [-2.8125, -0.7500] | 0.00717926 | 0.279991 | inconclusive |
| continuous | pooled | cont_ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -2.1667 | [-3.2708, -0.9375] | 0.00488091 | 0.211823 | inconclusive |
| continuous | pooled | cont_ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -0.4375 | [-1.7500, +0.8542] | 0.587738 | 1 | inconclusive |
| continuous | pooled | cont_ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -0.8125 | [-2.1875, +0.5208] | 0.310173 | 1 | inconclusive |
| continuous | pooled | cont_comp_pct | DAD_Theta_2026 | FlowBased_2025 | +1.6667 | [-0.5208, +3.7500] | 0.115227 | 1 | inconclusive |
| continuous | pooled | cont_comp_pct | DAD_Theta_2026 | D_TPTS_2024 | +3.2292 | [+1.5000, +5.0208] | 0.00226784 | 0.106588 | inconclusive |
| continuous | pooled | cont_comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +6.4375 | [+4.2500, +8.6458] | 3.05176e-05 | 0.00195798 | favorable |
| continuous | pooled | cont_comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +8.0000 | [+5.9375, +10.0630] | 3.8147e-06 | 0.000301361 | favorable |
| continuous | pooled | cont_tard_s | DAD_Theta_2026 | FlowBased_2025 | -0.8659 | [-2.3083, +0.6304] | 0.132727 | 1 | inconclusive |
| continuous | pooled | cont_tard_s | DAD_Theta_2026 | D_TPTS_2024 | -1.0318 | [-2.1947, +0.1098] | 0.142906 | 1 | inconclusive |
| continuous | pooled | cont_tard_s | Anytime_PIBT_EDF | FlowBased_2025 | -4.8574 | [-6.4759, -3.2475] | 1.90735e-05 | 0.00129885 | favorable |
| continuous | pooled | cont_tard_s | Anytime_PIBT_EDF | D_TPTS_2024 | -5.0233 | [-6.4428, -3.5056] | 9.53674e-06 | 0.000696182 | favorable |
| continuous | K1 | cont_ot_pct | DAD_Theta_2026 | FlowBased_2025 | -0.2500 | [-0.6667, +0.1250] | 0.182129 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -0.3750 | [-0.8333, +0.0833] | 0.155762 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -0.4583 | [-0.8750, -0.0417] | 0.0797119 | 1 | inconclusive |
| continuous | K1 | cont_ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -0.5833 | [-0.8750, -0.2917] | 0.00268555 | 0.123535 | inconclusive |
| continuous | K1 | cont_comp_pct | DAD_Theta_2026 | FlowBased_2025 | +5.2500 | [+3.7083, +6.7083] | 1.71661e-05 | 0.0012188 | favorable |
| continuous | K1 | cont_comp_pct | DAD_Theta_2026 | D_TPTS_2024 | +7.9167 | [+5.9990, +9.9583] | 5.72205e-06 | 0.000429153 | favorable |
| continuous | K1 | cont_comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +3.1667 | [+1.5000, +4.7500] | 0.00180244 | 0.0909375 | inconclusive |
| continuous | K1 | cont_comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +5.8333 | [+4.0833, +7.5417] | 2.09808e-05 | 0.00140572 | favorable |
| continuous | K1 | cont_tard_s | DAD_Theta_2026 | FlowBased_2025 | -2.2624 | [-2.7667, -1.7425] | 1.90735e-06 | 0.000154495 | favorable |
| continuous | K1 | cont_tard_s | DAD_Theta_2026 | D_TPTS_2024 | -3.0470 | [-3.7036, -2.3968] | 3.8147e-06 | 0.000301361 | favorable |
| continuous | K1 | cont_tard_s | Anytime_PIBT_EDF | FlowBased_2025 | -1.6572 | [-2.2246, -1.0478] | 0.000167847 | 0.0100708 | favorable |
| continuous | K1 | cont_tard_s | Anytime_PIBT_EDF | D_TPTS_2024 | -2.4418 | [-3.1261, -1.7794] | 5.72205e-06 | 0.000429153 | favorable |
| continuous | K2 | cont_ot_pct | DAD_Theta_2026 | FlowBased_2025 | -3.3333 | [-5.2917, -1.3333] | 0.00481415 | 0.211823 | inconclusive |
| continuous | K2 | cont_ot_pct | DAD_Theta_2026 | D_TPTS_2024 | -3.9583 | [-6.0833, -1.5417] | 0.00699806 | 0.279922 | inconclusive |
| continuous | K2 | cont_ot_pct | Anytime_PIBT_EDF | FlowBased_2025 | -0.4167 | [-3.0833, +2.1250] | 0.774784 | 1 | inconclusive |
| continuous | K2 | cont_ot_pct | Anytime_PIBT_EDF | D_TPTS_2024 | -1.0417 | [-3.7917, +1.6250] | 0.586205 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | DAD_Theta_2026 | FlowBased_2025 | -1.9167 | [-5.4167, +1.3750] | 0.435707 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | DAD_Theta_2026 | D_TPTS_2024 | -1.4583 | [-4.1250, +1.1667] | 0.374306 | 1 | inconclusive |
| continuous | K2 | cont_comp_pct | Anytime_PIBT_EDF | FlowBased_2025 | +9.7083 | [+6.2906, +13.3750] | 4.19617e-05 | 0.00260162 | favorable |
| continuous | K2 | cont_comp_pct | Anytime_PIBT_EDF | D_TPTS_2024 | +10.1667 | [+6.6250, +13.5833] | 7.05719e-05 | 0.00430489 | favorable |
| continuous | K2 | cont_tard_s | DAD_Theta_2026 | FlowBased_2025 | +0.5305 | [-2.1006, +3.2527] | 0.869488 | 1 | inconclusive |
| continuous | K2 | cont_tard_s | DAD_Theta_2026 | D_TPTS_2024 | +0.9834 | [-1.2416, +3.2135] | 0.34881 | 1 | inconclusive |
| continuous | K2 | cont_tard_s | Anytime_PIBT_EDF | FlowBased_2025 | -8.0576 | [-11.0741, -5.0958] | 2.67029e-05 | 0.00176239 | favorable |
| continuous | K2 | cont_tard_s | Anytime_PIBT_EDF | D_TPTS_2024 | -7.6048 | [-10.2955, -4.7010] | 0.000209808 | 0.0123541 | favorable |

## Reproduction

From this directory on Windows, use `python -B run_m2.py dev`, `python -B run_m2.py freeze`, `python -B run_m2.py confirm`, then `python -B replay_m2.py`. For the saved confirmation files, `python -B replay_m2.py` alone rebuilds the outputs.
