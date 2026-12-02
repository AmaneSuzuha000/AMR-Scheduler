# MesoTE-Flow fresh confirmation

The confirmation lock SHA-256 is `9de6f9f1ffde4ddf55f2a0a24e176afe3802445a1c979b42caccdd0f61570689`.
The core SHA-256 is `c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29`.

The verifier matched every planned episode to its seed, arm, workload and budget. Archived prior episode records were checked for overlap with the reserved seed set.

K1 scores use the 100-second snapshot. Safety and timing gates cover the full 240-second trace for K1 and K2. The archived initial lock applies to the discrete shards executed before the K1 scoring correction. The revised lock was recorded before any fresh continuous episode.

The discrete CPSA and Wu arms use their C1-A dispatch and replanning triggers with the common speed-aware router. RHCR uses the common router with four-tick replanning. The railway method uses the frozen dispatch on a unit-tick expanded graph. The railway execution gate enforces all channel closures and capacities. The MesoTE-Flow assignment forecast blocks closed entries represented by intermediate states. Closures of one-tick edges are enforced by railway routing and execution.

Theorem 1 counts cover completed, audited pricing passes. The verifier checks stored violation counts, pass coverage and Theorem 2 episode inequalities. The frozen core exposes those summaries and the P2_2 audit covers numerical proof fixtures.

| Campaign | Episodes | Seeds |
|---|---:|---:|
| discrete | 5,850 | 30 |
| continuous | 1,200 | 20 |
| workshop_v1 | 840 | 20 |
| multi_budget | 750 | 15 |

## Safety, timing and theorem checks

| Campaign | Budget (ms) | Arm | Decisions | Safety violations | Overruns | Peak (ms) | Thm. 1 passed / checks | Thm. 2 episodes |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| discrete | 25 | cpsa_fast_lifelong | 45,000 | 0 | 0 | 5.837 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | rhcr_w12_h4 | 45,000 | 0 | 0 | 7.469 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | wu26_priority_cpsa | 45,000 | 0 | 0 | 6.870 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | TPTS_2017 | 45,000 | 0 | 0 | 5.938 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | CC_LMAPD_RT_v1 | 45,000 | 0 | 0 | 5.779 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | RMCA_2021_LNS | 45,000 | 0 | 0 | 10.662 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | FlowBased_2025 | 45,000 | 0 | 0 | 10.585 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | D_TPTS_2024 | 45,000 | 0 | 0 | 11.113 | 0 / 0 | 0 (0 violations) |
| discrete | 25 | TE_Flow_FW_v1 | 45,000 | 0 | 0 | 15.673 | 71,586 / 71,586 | 450 (0 violations) |
| discrete | 25 | MesoTE_Flow_Full | 45,000 | 0 | 0 | 23.844 | 73,028 / 73,028 | 450 (0 violations) |
| discrete | 25 | Drop_CalibETA | 45,000 | 0 | 0 | 23.490 | 72,340 / 72,340 | 450 (0 violations) |
| discrete | 25 | Drop_MesoShadowPrice | 45,000 | 0 | 0 | 22.473 | 0 / 0 | 450 (0 violations) |
| discrete | 25 | Drop_Hysteresis | 45,000 | 0 | 0 | 23.903 | 72,232 / 72,232 | 450 (0 violations) |
| continuous | 25 | cpsa_fast_lifelong | 28,800 | 0 | 0 | 17.877 | 0 / 0 | 0 (0 violations) |
| continuous | 25 | CC_LMAPD_RT_v1 | 28,800 | 0 | 0 | 9.004 | 0 / 0 | 0 (0 violations) |
| continuous | 25 | FlowBased_2025 | 28,800 | 0 | 0 | 6.551 | 0 / 0 | 0 (0 violations) |
| continuous | 25 | D_TPTS_2024 | 28,800 | 1 | 0 | 6.705 | 0 / 0 | 0 (0 violations) |
| continuous | 25 | TE_Flow_FW_v1 | 28,800 | 0 | 0 | 11.573 | 32,942 / 32,942 | 120 (0 violations) |
| continuous | 25 | MesoTE_Flow_Full | 28,800 | 0 | 0 | 19.664 | 33,050 / 33,050 | 120 (0 violations) |
| continuous | 25 | Drop_MesoShadowPrice | 28,800 | 0 | 0 | 18.571 | 0 / 0 | 120 (0 violations) |
| continuous | 25 | Drop_AdaptiveBase | 28,800 | 0 | 0 | 19.300 | 32,024 / 32,024 | 120 (0 violations) |
| continuous | 25 | Drop_CompositeHyst | 28,800 | 0 | 0 | 19.913 | 33,066 / 33,066 | 120 (0 violations) |
| continuous | 25 | Drop_KinematicETA | 28,800 | 0 | 0 | 19.767 | 33,058 / 33,058 | 120 (0 violations) |
| workshop_v1 | 25 | nearest_cpsa | 33,885 | 0 | 0 | 1.794 | 0 / 0 | 0 (0 violations) |
| workshop_v1 | 25 | CC_LMAPD_RT_v1 | 33,787 | 0 | 0 | 1.219 | 0 / 0 | 0 (0 violations) |
| workshop_v1 | 25 | RMCA_2021_LNS | 33,900 | 0 | 0 | 2.019 | 0 / 0 | 0 (0 violations) |
| workshop_v1 | 25 | D_TPTS_2024 | 33,403 | 0 | 0 | 1.516 | 0 / 0 | 0 (0 violations) |
| workshop_v1 | 25 | FlowBased_2025 | 33,326 | 0 | 0 | 1.362 | 0 / 0 | 0 (0 violations) |
| workshop_v1 | 25 | MesoTE_Flow_Full | 33,979 | 0 | 0 | 6.846 | 25,182 / 25,182 | 140 (0 violations) |
| multi_budget | 5 | CC_LMAPD_RT_v1 | 3,000 | 0 | 11 | 5.486 | 0 / 0 | 0 (0 violations) |
| multi_budget | 10 | CC_LMAPD_RT_v1 | 3,000 | 0 | 0 | 6.030 | 0 / 0 | 0 (0 violations) |
| multi_budget | 25 | CC_LMAPD_RT_v1 | 3,000 | 0 | 0 | 5.862 | 0 / 0 | 0 (0 violations) |
| multi_budget | 100 | CC_LMAPD_RT_v1 | 3,000 | 0 | 0 | 5.821 | 0 / 0 | 0 (0 violations) |
| multi_budget | 500 | CC_LMAPD_RT_v1 | 3,000 | 0 | 0 | 5.974 | 0 / 0 | 0 (0 violations) |
| multi_budget | 5 | RMCA_2021_LNS | 3,000 | 0 | 37 | 7.036 | 0 / 0 | 0 (0 violations) |
| multi_budget | 10 | RMCA_2021_LNS | 3,000 | 0 | 0 | 7.587 | 0 / 0 | 0 (0 violations) |
| multi_budget | 25 | RMCA_2021_LNS | 3,000 | 0 | 0 | 9.365 | 0 / 0 | 0 (0 violations) |
| multi_budget | 100 | RMCA_2021_LNS | 3,000 | 0 | 0 | 65.700 | 0 / 0 | 0 (0 violations) |
| multi_budget | 500 | RMCA_2021_LNS | 3,000 | 0 | 0 | 83.040 | 0 / 0 | 0 (0 violations) |
| multi_budget | 5 | D_TPTS_2024 | 3,000 | 0 | 19 | 6.633 | 0 / 0 | 0 (0 violations) |
| multi_budget | 10 | D_TPTS_2024 | 3,000 | 0 | 0 | 8.630 | 0 / 0 | 0 (0 violations) |
| multi_budget | 25 | D_TPTS_2024 | 3,000 | 0 | 0 | 14.605 | 0 / 0 | 0 (0 violations) |
| multi_budget | 100 | D_TPTS_2024 | 3,000 | 0 | 0 | 8.822 | 0 / 0 | 0 (0 violations) |
| multi_budget | 500 | D_TPTS_2024 | 3,000 | 0 | 0 | 9.803 | 0 / 0 | 0 (0 violations) |
| multi_budget | 5 | FlowBased_2025 | 3,000 | 0 | 63 | 7.704 | 0 / 0 | 0 (0 violations) |
| multi_budget | 10 | FlowBased_2025 | 3,000 | 0 | 0 | 8.605 | 0 / 0 | 0 (0 violations) |
| multi_budget | 25 | FlowBased_2025 | 3,000 | 0 | 0 | 8.855 | 0 / 0 | 0 (0 violations) |
| multi_budget | 100 | FlowBased_2025 | 3,000 | 0 | 0 | 8.938 | 0 / 0 | 0 (0 violations) |
| multi_budget | 500 | FlowBased_2025 | 3,000 | 0 | 0 | 8.958 | 0 / 0 | 0 (0 violations) |
| multi_budget | 5 | MesoTE_Flow_Full | 3,000 | 0 | 733 | 17.990 | 2,182 / 2,182 | 30 (0 violations) |
| multi_budget | 10 | MesoTE_Flow_Full | 3,000 | 0 | 41 | 10.955 | 3,776 / 3,776 | 30 (0 violations) |
| multi_budget | 25 | MesoTE_Flow_Full | 3,000 | 0 | 0 | 22.270 | 4,596 / 4,596 | 30 (0 violations) |
| multi_budget | 100 | MesoTE_Flow_Full | 3,000 | 0 | 0 | 24.070 | 4,584 / 4,584 | 30 (0 violations) |
| multi_budget | 500 | MesoTE_Flow_Full | 3,000 | 0 | 0 | 24.836 | 4,584 / 4,584 | 30 (0 violations) |

## K2 practical targets

| Metric | Estimate | Target | Met |
|---|---:|---:|---|
| k2_absolute_ot_pct | 64.167 | 65.000 | No |
| k2_ot_pp_vs_flowbased | 5.083 | 6.000 | No |
| k2_ot_pp_vs_dtpts | 4.458 | 7.500 | No |

## Multi-budget anytime results

Each arm has its own wall-clock run at each budget. The table gives the minimum Full-minus-comparator on-time effect across all four controls.

| Budget (ms) | Smallest on-time effect (pp) | All four favorable after Holm | Full overruns |
|---:|---:|---|---:|
| 5 | -41.083 | No | 733 |
| 10 | -6.167 | No | 41 |
| 25 | +5.167 | Yes | 0 |
| 100 | +5.000 | Yes | 0 |
| 500 | +4.917 | Yes | 0 |

## Registered hypothesis tests

Effects are Full minus comparator. Intervals are pointwise 95% percentile intervals from 10,000 paired seed-cluster resamples. The two-sided Wilcoxon distribution is exact with midranks and zero differences dropped. Holm correction applies within each registered family. Event differences are counts per seed within the stated scope. Timing reflects shared-machine wall-clock execution with eight episode workers.

### A1_discrete_baseline_on_time (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | ot_pct | FlowBased_2025 | +4.3944 | [+3.9111, +4.8833] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | ot_pct | D_TPTS_2024 | +4.9056 | [+4.2722, +5.5500] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | ot_pct | TE_Flow_FW_v1 | +1.4667 | [+0.8278, +2.1556] | 5.68125e-05 | 5.68125e-05 | favorable |

### A2_discrete_mechanisms (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | ot_pct | Drop_CalibETA | +2.5667 | [+2.0722, +3.0778] | 5.58794e-09 | 1.11759e-08 | favorable |
| pooled | ot_pct | Drop_MesoShadowPrice | +1.3667 | [+0.8556, +1.8667] | 1.8172e-05 | 1.8172e-05 | favorable |

### A3_discrete_progress_hysteresis (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | voluntary_breaks | Drop_Hysteresis | -1154.1667 | [-1193.9675, -1116.0000] | 1.86265e-09 | 1.86265e-09 | favorable |

### B1_kinematically_feasible_on_time (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | cont_ot_pct | FlowBased_2025 | +5.0833 | [+3.1250, +7.0000] | 0.000190735 | 0.000572205 | favorable |
| K2 | cont_ot_pct | D_TPTS_2024 | +4.4583 | [+2.5000, +6.4594] | 0.000333786 | 0.000610352 | favorable |
| K2 | cont_ot_pct | TE_Flow_FW_v1 | +3.9167 | [+2.2500, +5.5833] | 0.000305176 | 0.000610352 | favorable |

### B2_kinematics_and_release_mechanisms (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | vda_order_cancels | Drop_AdaptiveBase | -147.0000 | [-192.9512, -100.0000] | 2.67029e-05 | 2.67029e-05 | favorable |

### B3_kinematic_eta_under_stress (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K1 | cont_comp_pct | Drop_KinematicETA | +4.2917 | [+2.8333, +5.7500] | 1.90735e-05 | 1.90735e-05 | favorable |

### C1_workshop_on_time (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| all_shifts | ot_pct | FlowBased_2025 | +0.7200 | [+0.2024, +1.1970] | 0.0187836 | 0.0375671 | favorable |
| all_shifts | ot_pct | D_TPTS_2024 | +0.5865 | [+0.1179, +1.0499] | 0.0301781 | 0.0375671 | favorable |

### C2_budget_on_time (primary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| all_budgets_equal_weight | ot_pct | FlowBased_2025 | -6.4333 | [-7.6333, -5.2667] | 6.10352e-05 | 0.00012207 | adverse |
| all_budgets_equal_weight | ot_pct | D_TPTS_2024 | -5.4667 | [-7.1000, -4.0333] | 6.10352e-05 | 0.00012207 | adverse |

### A4_discrete_operational_endpoints (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | comp_pct | FlowBased_2025 | +0.1500 | [-0.3778, +0.7722] | 0.929303 | 0.929303 | inconclusive |
| pooled | comp_pct | D_TPTS_2024 | +0.9000 | [+0.4387, +1.3889] | 0.00157561 | 0.00472683 | favorable |
| pooled | comp_pct | TE_Flow_FW_v1 | +0.1000 | [-0.3944, +0.7000] | 0.403257 | 0.806515 | inconclusive |
| pooled | tard | FlowBased_2025 | -0.6138 | [-0.8460, -0.4263] | 9.31323e-09 | 6.51926e-08 | favorable |
| pooled | tard | D_TPTS_2024 | -0.9373 | [-1.1091, -0.7782] | 1.86265e-09 | 2.79397e-08 | favorable |
| pooled | tard | TE_Flow_FW_v1 | -0.3805 | [-0.6590, -0.1668] | 8.85651e-05 | 0.00035426 | favorable |
| pooled | planner_conflicts | FlowBased_2025 | -45.0000 | [-67.2000, -29.4333] | 1.49012e-08 | 8.9407e-08 | favorable |
| pooled | planner_conflicts | D_TPTS_2024 | -29.8333 | [-42.7667, -19.0667] | 3.72529e-09 | 3.72529e-08 | favorable |
| pooled | planner_conflicts | TE_Flow_FW_v1 | -35.9333 | [-59.8008, -18.4333] | 1.41561e-07 | 7.07805e-07 | favorable |
| pooled | sg_total | FlowBased_2025 | -99.2000 | [-134.7000, -72.4992] | 1.86265e-09 | 2.79397e-08 | favorable |
| pooled | sg_total | D_TPTS_2024 | -74.2000 | [-93.9008, -55.7992] | 3.72529e-09 | 3.72529e-08 | favorable |
| pooled | sg_total | TE_Flow_FW_v1 | -87.7667 | [-119.3333, -62.2658] | 3.72529e-09 | 3.72529e-08 | favorable |
| pooled | p95_ms | FlowBased_2025 | +6.7954 | [+6.6021, +6.9923] | 1.86265e-09 | 2.79397e-08 | adverse |
| pooled | p95_ms | D_TPTS_2024 | +6.7888 | [+6.5916, +6.9908] | 1.86265e-09 | 2.79397e-08 | adverse |
| pooled | p95_ms | TE_Flow_FW_v1 | +4.1237 | [+3.9202, +4.3266] | 1.86265e-09 | 2.79397e-08 | adverse |

### A5_discrete_external_and_remaining_ablations (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | ot_pct | cpsa_fast_lifelong | +21.9222 | [+21.1944, +22.6444] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | rhcr_w12_h4 | +21.0500 | [+20.3833, +21.6889] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | wu26_priority_cpsa | +21.7722 | [+21.0556, +22.5000] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | TPTS_2017 | +12.9222 | [+12.3500, +13.4722] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | CC_LMAPD_RT_v1 | +15.6833 | [+15.0667, +16.2944] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | RMCA_2021_LNS | +15.0000 | [+14.3389, +15.6556] | 1.86265e-09 | 1.30385e-08 | favorable |
| pooled | ot_pct | Drop_Hysteresis | -0.4389 | [-1.0111, +0.1722] | 0.105526 | 0.105526 | inconclusive |

### A6_discrete_binding_changes (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | reassignments | FlowBased_2025 | -340.8000 | [-359.8000, -319.6992] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | reassignments | D_TPTS_2024 | -388.2000 | [-407.2675, -368.7000] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | reassignments | TE_Flow_FW_v1 | +12.9667 | [+1.5667, +24.9000] | 0.0502579 | 0.0502579 | inconclusive |

### A7_discrete_voluntary_breaks (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | voluntary_breaks | FlowBased_2025 | -336.1000 | [-354.2333, -316.3000] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | voluntary_breaks | D_TPTS_2024 | -380.8333 | [-399.6333, -362.1000] | 1.86265e-09 | 5.58794e-09 | favorable |
| pooled | voluntary_breaks | TE_Flow_FW_v1 | +7.2000 | [-3.0667, +17.9008] | 0.25125 | 0.25125 | inconclusive |

### A8_discrete_ablation_operational_endpoints (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| pooled | tard | Drop_CalibETA | +0.0271 | [-0.0906, +0.1424] | 0.436928 | 1 | inconclusive |
| pooled | tard | Drop_MesoShadowPrice | -0.4484 | [-0.6101, -0.3065] | 3.70666e-07 | 2.59466e-06 | favorable |
| pooled | tard | Drop_Hysteresis | -0.1759 | [-0.2955, -0.0625] | 0.00567221 | 0.0340332 | favorable |
| pooled | planner_conflicts | Drop_CalibETA | +0.3667 | [-4.2667, +4.8008] | 0.794077 | 1 | inconclusive |
| pooled | planner_conflicts | Drop_MesoShadowPrice | -35.2333 | [-51.0667, -22.5658] | 1.11759e-07 | 8.9407e-07 | favorable |
| pooled | planner_conflicts | Drop_Hysteresis | -2.5000 | [-7.1667, +2.1000] | 0.246396 | 1 | inconclusive |
| pooled | sg_total | Drop_CalibETA | -1.7333 | [-13.6000, +9.8342] | 0.971711 | 1 | inconclusive |
| pooled | sg_total | Drop_MesoShadowPrice | -116.9000 | [-137.5008, -98.2000] | 3.72529e-09 | 3.35276e-08 | favorable |
| pooled | sg_total | Drop_Hysteresis | +6.5000 | [-3.8667, +17.6000] | 0.240324 | 1 | inconclusive |

### B4_k2_external_and_drop_on_time (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | cont_ot_pct | cpsa_fast_lifelong | +7.4167 | [+5.5000, +9.2500] | 7.62939e-06 | 4.57764e-05 | favorable |
| K2 | cont_ot_pct | CC_LMAPD_RT_v1 | +5.6667 | [+3.7500, +7.5833] | 3.8147e-05 | 0.000190735 | favorable |
| K2 | cont_ot_pct | Drop_MesoShadowPrice | +2.0833 | [+0.0417, +4.0417] | 0.0643272 | 0.254303 | inconclusive |
| K2 | cont_ot_pct | Drop_AdaptiveBase | +0.6250 | [-1.2500, +2.5000] | 0.550882 | 0.550882 | inconclusive |
| K2 | cont_ot_pct | Drop_CompositeHyst | +1.7500 | [-0.2500, +3.8750] | 0.193863 | 0.387726 | inconclusive |
| K2 | cont_ot_pct | Drop_KinematicETA | +1.7083 | [+0.1250, +3.2917] | 0.0635757 | 0.254303 | inconclusive |

### B5_k2_baseline_cancels (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | vda_order_cancels | FlowBased_2025 | -328.0000 | [-385.6500, -267.0000] | 3.8147e-06 | 1.14441e-05 | favorable |
| K2 | vda_order_cancels | D_TPTS_2024 | -286.9500 | [-337.2513, -229.5500] | 3.8147e-06 | 1.14441e-05 | favorable |
| K2 | vda_order_cancels | TE_Flow_FW_v1 | -204.5000 | [-242.4000, -161.6975] | 5.72205e-06 | 1.14441e-05 | favorable |

### B6_k2_moving_binding_churn (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | moving_voluntary_breaks | Drop_CompositeHyst | -230.0500 | [-251.2012, -208.6500] | 1.90735e-06 | 3.8147e-06 | favorable |
| K2 | voluntary_breaks | Drop_CompositeHyst | -538.7000 | [-585.4513, -490.3488] | 1.90735e-06 | 3.8147e-06 | favorable |

### B7_k2_operation (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | cont_comp_pct | FlowBased_2025 | +2.9167 | [+0.1667, +5.7917] | 0.0274811 | 0.219849 | inconclusive |
| K2 | cont_comp_pct | D_TPTS_2024 | +3.3750 | [+0.7500, +5.8750] | 0.0228806 | 0.205925 | inconclusive |
| K2 | cont_comp_pct | TE_Flow_FW_v1 | +1.8333 | [-1.1250, +4.7917] | 0.160416 | 0.668106 | inconclusive |
| K2 | cont_tard_s | FlowBased_2025 | -4.7287 | [-6.9961, -2.4538] | 0.00101662 | 0.0121994 | favorable |
| K2 | cont_tard_s | D_TPTS_2024 | -4.2758 | [-6.6362, -1.9005] | 0.00422096 | 0.0464306 | favorable |
| K2 | cont_tard_s | TE_Flow_FW_v1 | -1.9970 | [-4.5816, +0.7104] | 0.142906 | 0.668106 | inconclusive |
| K2 | kinematic_brake_events | FlowBased_2025 | -18.5000 | [-34.7000, -2.2500] | 0.0647125 | 0.410851 | inconclusive |
| K2 | kinematic_brake_events | D_TPTS_2024 | -5.4500 | [-26.8000, +19.2000] | 0.176552 | 0.668106 | inconclusive |
| K2 | kinematic_brake_events | TE_Flow_FW_v1 | -16.2000 | [-35.7500, +2.8000] | 0.0586929 | 0.410851 | inconclusive |
| K2 | min_swept_clearance_m | FlowBased_2025 | +0.0575 | [+0.0191, +0.1038] | 0.0109997 | 0.109997 | inconclusive |
| K2 | min_swept_clearance_m | D_TPTS_2024 | +0.0312 | [-0.0156, +0.0812] | 0.252228 | 0.668106 | inconclusive |
| K2 | min_swept_clearance_m | TE_Flow_FW_v1 | +0.0399 | [+0.0082, +0.0758] | 0.133621 | 0.668106 | inconclusive |
| K2 | positive_accel_work_j_kg | FlowBased_2025 | +41.8619 | [+23.3253, +61.3026] | 0.000322342 | 0.00451279 | adverse |
| K2 | positive_accel_work_j_kg | D_TPTS_2024 | +44.5818 | [+30.6153, +58.3254] | 4.76837e-05 | 0.000715256 | adverse |
| K2 | positive_accel_work_j_kg | TE_Flow_FW_v1 | +31.2908 | [+13.3317, +48.4576] | 0.000850677 | 0.0110588 | adverse |
| K2 | p95_ms | FlowBased_2025 | +6.7340 | [+6.3332, +7.1413] | 1.90735e-06 | 4.00543e-05 | adverse |
| K2 | p95_ms | D_TPTS_2024 | +6.7585 | [+6.3972, +7.1131] | 1.90735e-06 | 4.00543e-05 | adverse |
| K2 | p95_ms | TE_Flow_FW_v1 | +5.1046 | [+4.6927, +5.5046] | 1.90735e-06 | 4.00543e-05 | adverse |
| K2 | decision_max_ms | FlowBased_2025 | +12.8501 | [+12.3041, +13.3838] | 1.90735e-06 | 4.00543e-05 | adverse |
| K2 | decision_max_ms | D_TPTS_2024 | +12.8236 | [+12.3656, +13.2652] | 1.90735e-06 | 4.00543e-05 | adverse |
| K2 | decision_max_ms | TE_Flow_FW_v1 | +9.8836 | [+9.3021, +10.4254] | 1.90735e-06 | 4.00543e-05 | adverse |

### B8_k1_baseline_and_drop_outcomes (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K1 | cont_ot_pct | cpsa_fast_lifelong | +0.5000 | [+0.0417, +0.9583] | 0.0625 | 0.6875 | inconclusive |
| K1 | cont_ot_pct | CC_LMAPD_RT_v1 | +0.4167 | [-0.0010, +0.8750] | 0.0844116 | 0.844116 | inconclusive |
| K1 | cont_ot_pct | FlowBased_2025 | +0.1667 | [-0.2500, +0.5833] | 0.562927 | 1 | inconclusive |
| K1 | cont_ot_pct | D_TPTS_2024 | +0.0417 | [-0.3750, +0.5000] | 0.95517 | 1 | inconclusive |
| K1 | cont_ot_pct | TE_Flow_FW_v1 | +0.4167 | [-0.0833, +0.9167] | 0.161896 | 1 | inconclusive |
| K1 | cont_ot_pct | Drop_MesoShadowPrice | -0.0833 | [-0.4167, +0.2500] | 0.806641 | 1 | inconclusive |
| K1 | cont_ot_pct | Drop_AdaptiveBase | -0.2917 | [-0.7917, +0.2083] | 0.360779 | 1 | inconclusive |
| K1 | cont_ot_pct | Drop_CompositeHyst | -0.0000 | [-0.3750, +0.3750] | 1 | 1 | inconclusive |
| K1 | cont_ot_pct | Drop_KinematicETA | +0.3750 | [-0.1250, +0.8750] | 0.186523 | 1 | inconclusive |
| K1 | vda_order_cancels | cpsa_fast_lifelong | -14.4500 | [-31.9000, +3.7500] | 0.132727 | 1 | inconclusive |
| K1 | vda_order_cancels | CC_LMAPD_RT_v1 | -115.8000 | [-131.8000, -99.5000] | 1.90735e-06 | 3.43323e-05 | favorable |
| K1 | vda_order_cancels | FlowBased_2025 | -270.9000 | [-291.8013, -250.1988] | 1.90735e-06 | 3.43323e-05 | favorable |
| K1 | vda_order_cancels | D_TPTS_2024 | -304.3500 | [-321.4513, -288.6000] | 1.90735e-06 | 3.43323e-05 | favorable |
| K1 | vda_order_cancels | TE_Flow_FW_v1 | -148.3500 | [-161.2500, -134.1988] | 1.90735e-06 | 3.43323e-05 | favorable |
| K1 | vda_order_cancels | Drop_MesoShadowPrice | +10.0500 | [-4.0012, +23.1512] | 0.153498 | 1 | inconclusive |
| K1 | vda_order_cancels | Drop_AdaptiveBase | -44.3500 | [-59.9513, -29.0000] | 3.43323e-05 | 0.000411987 | favorable |
| K1 | vda_order_cancels | Drop_CompositeHyst | -200.4000 | [-221.7512, -180.0000] | 1.90735e-06 | 3.43323e-05 | favorable |
| K1 | vda_order_cancels | Drop_KinematicETA | -33.6000 | [-47.1500, -22.0000] | 1.90735e-06 | 3.43323e-05 | favorable |

### B9_k2_kinetic_ablation_costs (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| K2 | vda_order_cancels | Drop_MesoShadowPrice | +26.8500 | [-23.9000, +78.7500] | 0.383226 | 0.383226 | inconclusive |
| K2 | vda_order_cancels | Drop_CompositeHyst | -460.6000 | [-504.4000, -418.2000] | 1.90735e-06 | 1.14441e-05 | favorable |
| K2 | vda_order_cancels | Drop_KinematicETA | +26.6500 | [-10.0512, +62.8000] | 0.173819 | 0.347637 | inconclusive |
| K2 | positive_accel_work_j_kg | Drop_MesoShadowPrice | +28.0572 | [+7.0547, +48.6583] | 0.00638962 | 0.0255585 | adverse |
| K2 | positive_accel_work_j_kg | Drop_CompositeHyst | +19.4580 | [+7.8808, +30.6694] | 0.00315285 | 0.0157642 | adverse |
| K2 | positive_accel_work_j_kg | Drop_KinematicETA | -9.1275 | [-18.1312, -0.1201] | 0.105398 | 0.316195 | inconclusive |

### C3_workshop_external_on_time (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| all_shifts | ot_pct | nearest_cpsa | +10.7262 | [+9.7568, +11.6675] | 1.90735e-06 | 5.72205e-06 | favorable |
| all_shifts | ot_pct | CC_LMAPD_RT_v1 | +10.5519 | [+9.5782, +11.4983] | 1.90735e-06 | 5.72205e-06 | favorable |
| all_shifts | ot_pct | RMCA_2021_LNS | +10.3450 | [+9.4458, +11.2364] | 1.90735e-06 | 5.72205e-06 | favorable |

### C4_workshop_operations (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| all_shifts | comp_pct | FlowBased_2025 | -0.8472 | [-1.6239, -0.0638] | 0.0484409 | 0.242205 | inconclusive |
| all_shifts | comp_pct | D_TPTS_2024 | +0.9700 | [+0.0762, +1.8544] | 0.0623322 | 0.249329 | inconclusive |
| all_shifts | tard | FlowBased_2025 | +1.1535 | [+0.5928, +1.7144] | 0.00143242 | 0.0114594 | adverse |
| all_shifts | tard | D_TPTS_2024 | +0.1770 | [-0.4132, +0.7889] | 0.784126 | 1 | inconclusive |
| all_shifts | planner_conflicts | FlowBased_2025 | +0.1500 | [-0.4500, +0.8500] | 0.84375 | 1 | inconclusive |
| all_shifts | planner_conflicts | D_TPTS_2024 | +0.2500 | [-0.1000, +0.6500] | 0.375 | 1 | inconclusive |
| all_shifts | sg_total | FlowBased_2025 | -3.5500 | [-5.6500, -1.4500] | 0.00623322 | 0.0436325 | favorable |
| all_shifts | sg_total | D_TPTS_2024 | -2.5000 | [-4.2500, -0.7000] | 0.0155487 | 0.0932922 | inconclusive |
| all_shifts | p95_ms | FlowBased_2025 | +1.2895 | [+1.2162, +1.3591] | 1.90735e-06 | 1.90735e-05 | adverse |
| all_shifts | p95_ms | D_TPTS_2024 | +1.3110 | [+1.2380, +1.3809] | 1.90735e-06 | 1.90735e-05 | adverse |

### C5_budget_specific_anytime (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| 5_ms | ot_pct | CC_LMAPD_RT_v1 | -29.5833 | [-33.0000, -26.5833] | 6.10352e-05 | 0.0012207 | adverse |
| 5_ms | ot_pct | RMCA_2021_LNS | -27.5833 | [-30.8333, -24.6667] | 6.10352e-05 | 0.0012207 | adverse |
| 5_ms | ot_pct | D_TPTS_2024 | -40.9167 | [-43.3333, -38.5000] | 6.10352e-05 | 0.0012207 | adverse |
| 5_ms | ot_pct | FlowBased_2025 | -41.0833 | [-44.0833, -37.8333] | 6.10352e-05 | 0.0012207 | adverse |
| 10_ms | ot_pct | CC_LMAPD_RT_v1 | +6.4167 | [+4.2500, +8.8333] | 0.00012207 | 0.0012207 | favorable |
| 10_ms | ot_pct | RMCA_2021_LNS | +6.0833 | [+3.4167, +8.6667] | 0.00219727 | 0.00439453 | favorable |
| 10_ms | ot_pct | D_TPTS_2024 | -5.0000 | [-7.6667, -2.1667] | 0.0065918 | 0.0065918 | adverse |
| 10_ms | ot_pct | FlowBased_2025 | -6.1667 | [-8.6667, -3.6667] | 0.000549316 | 0.00164795 | adverse |
| 25_ms | ot_pct | CC_LMAPD_RT_v1 | +17.7500 | [+15.5000, +20.0833] | 6.10352e-05 | 0.0012207 | favorable |
| 25_ms | ot_pct | RMCA_2021_LNS | +15.7500 | [+13.6667, +17.8333] | 6.10352e-05 | 0.0012207 | favorable |
| 25_ms | ot_pct | D_TPTS_2024 | +6.3333 | [+4.5000, +7.8333] | 0.000244141 | 0.00146484 | favorable |
| 25_ms | ot_pct | FlowBased_2025 | +5.1667 | [+3.8333, +6.4167] | 0.00012207 | 0.0012207 | favorable |
| 100_ms | ot_pct | CC_LMAPD_RT_v1 | +17.5833 | [+15.2500, +20.0000] | 6.10352e-05 | 0.0012207 | favorable |
| 100_ms | ot_pct | RMCA_2021_LNS | +16.2500 | [+13.5813, +19.1667] | 6.10352e-05 | 0.0012207 | favorable |
| 100_ms | ot_pct | D_TPTS_2024 | +6.1667 | [+4.3333, +7.7500] | 0.000244141 | 0.00146484 | favorable |
| 100_ms | ot_pct | FlowBased_2025 | +5.0000 | [+3.6667, +6.2500] | 0.00012207 | 0.0012207 | favorable |
| 500_ms | ot_pct | CC_LMAPD_RT_v1 | +17.5000 | [+15.2500, +19.9167] | 6.10352e-05 | 0.0012207 | favorable |
| 500_ms | ot_pct | RMCA_2021_LNS | +16.1667 | [+13.4167, +19.0833] | 6.10352e-05 | 0.0012207 | favorable |
| 500_ms | ot_pct | D_TPTS_2024 | +6.0833 | [+4.3333, +7.5833] | 0.000244141 | 0.00146484 | favorable |
| 500_ms | ot_pct | FlowBased_2025 | +4.9167 | [+3.5833, +6.1667] | 0.00012207 | 0.0012207 | favorable |

### A9_discrete_regime_specific_on_time (secondary)

| Scope | Endpoint | Comparator | Effect | 95% CI | Exact p | Holm p | Finding |
|---|---|---|---:|---:|---:|---:|---|
| nominal | ot_pct | FlowBased_2025 | +1.5556 | [+0.0833, +3.1389] | 0.120561 | 0.361682 | inconclusive |
| nominal | ot_pct | D_TPTS_2024 | +2.3333 | [+0.8882, +3.8611] | 0.00856926 | 0.0428463 | favorable |
| nominal | ot_pct | TE_Flow_FW_v1 | -0.1944 | [-1.5556, +1.2229] | 0.61215 | 1 | inconclusive |
| perturbed | ot_pct | FlowBased_2025 | +5.1389 | [+3.9722, +6.4167] | 7.45058e-09 | 1.04308e-07 | favorable |
| perturbed | ot_pct | D_TPTS_2024 | +6.1111 | [+4.5556, +7.5285] | 4.54485e-07 | 4.99934e-06 | favorable |
| perturbed | ot_pct | TE_Flow_FW_v1 | +2.5000 | [+1.0278, +3.8611] | 0.00138423 | 0.00830537 | favorable |
| service_jitter | ot_pct | FlowBased_2025 | +4.6111 | [+3.3889, +5.8056] | 3.241e-07 | 3.8892e-06 | favorable |
| service_jitter | ot_pct | D_TPTS_2024 | +4.6944 | [+3.4444, +5.9167] | 4.97326e-07 | 4.99934e-06 | favorable |
| service_jitter | ot_pct | TE_Flow_FW_v1 | -0.2778 | [-1.4722, +0.9722] | 0.546009 | 1 | inconclusive |
| comm_delay_2 | ot_pct | FlowBased_2025 | +5.1389 | [+3.6111, +6.6944] | 5.51343e-07 | 4.99934e-06 | favorable |
| comm_delay_2 | ot_pct | D_TPTS_2024 | +4.5556 | [+3.1111, +6.0278] | 2.83122e-06 | 2.26498e-05 | favorable |
| comm_delay_2 | ot_pct | TE_Flow_FW_v1 | +1.8056 | [+0.5000, +3.1389] | 0.0156844 | 0.0627375 | inconclusive |
| hetero_speed | ot_pct | FlowBased_2025 | +5.5278 | [+4.2778, +6.8056] | 1.49012e-08 | 1.93715e-07 | favorable |
| hetero_speed | ot_pct | D_TPTS_2024 | +6.8333 | [+5.5833, +8.1111] | 1.86265e-09 | 2.79397e-08 | favorable |
| hetero_speed | ot_pct | TE_Flow_FW_v1 | +3.5000 | [+2.2222, +4.8056] | 8.35955e-06 | 5.85169e-05 | favorable |

## Descriptive outcomes

Each row pools episodes within its scope. Event counts are totals and latency peaks are maxima.

### discrete

#### pooled

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 29.306 | 72.128 | 12.661 | 1,483.000 | 12,793.000 | 17,609.000 | 0.000 | 0.684 | 1.542 | 5.837 | 0.000 |
| rhcr_w12_h4 | 30.178 | 73.539 | 11.951 | 1,443.000 | 12,173.000 | 17,744.000 | 0.000 | 0.959 | 1.668 | 7.469 | 0.000 |
| wu26_priority_cpsa | 29.456 | 72.233 | 12.622 | 1,657.000 | 12,885.000 | 17,579.000 | 0.000 | 0.681 | 1.531 | 6.870 | 0.000 |
| TPTS_2017 | 38.306 | 76.289 | 10.729 | 2,041.000 | 13,772.000 | 22,240.000 | 3,645.000 | 2.085 | 3.001 | 5.938 | 0.000 |
| CC_LMAPD_RT_v1 | 35.544 | 75.717 | 10.919 | 1,616.000 | 13,090.000 | 27,764.000 | 9,400.000 | 2.190 | 3.035 | 5.779 | 0.000 |
| RMCA_2021_LNS | 36.228 | 76.006 | 10.696 | 1,395.000 | 12,652.000 | 29,605.000 | 11,032.000 | 3.171 | 4.336 | 10.662 | 0.000 |
| FlowBased_2025 | 46.833 | 76.167 | 11.320 | 2,060.000 | 13,675.000 | 42,609.000 | 24,054.000 | 2.733 | 4.299 | 10.585 | 0.000 |
| D_TPTS_2024 | 46.322 | 75.417 | 11.643 | 1,605.000 | 12,925.000 | 44,031.000 | 25,396.000 | 2.740 | 4.348 | 11.113 | 0.000 |
| TE_Flow_FW_v1 | 49.761 | 76.217 | 11.087 | 1,788.000 | 13,332.000 | 31,996.000 | 13,755.000 | 5.405 | 7.364 | 15.673 | 0.000 |
| MesoTE_Flow_Full | 51.228 | 76.317 | 10.706 | 710.000 | 10,699.000 | 32,385.000 | 13,971.000 | 9.528 | 11.956 | 23.844 | 0.000 |
| Drop_CalibETA | 48.661 | 76.467 | 10.679 | 699.000 | 10,751.000 | 32,758.000 | 14,393.000 | 9.776 | 12.425 | 23.490 | 0.000 |
| Drop_MesoShadowPrice | 49.861 | 75.861 | 11.155 | 1,767.000 | 14,206.000 | 31,140.000 | 12,901.000 | 6.863 | 8.994 | 22.473 | 0.000 |
| Drop_Hysteresis | 51.667 | 76.417 | 10.882 | 785.000 | 10,504.000 | 68,586.000 | 48,596.000 | 9.757 | 12.415 | 23.903 | 0.000 |

#### nominal

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 44.750 | 79.361 | 8.098 | 222.000 | 2,781.000 | 3,600.000 | 0.000 | 0.503 | 0.817 | 5.572 | 0.000 |
| rhcr_w12_h4 | 47.111 | 79.667 | 7.208 | 358.000 | 3,146.000 | 3,600.000 | 0.000 | 0.710 | 1.099 | 7.469 | 0.000 |
| wu26_priority_cpsa | 45.194 | 79.472 | 8.001 | 231.000 | 2,815.000 | 3,600.000 | 0.000 | 0.512 | 0.804 | 5.656 | 0.000 |
| TPTS_2017 | 55.444 | 81.583 | 6.327 | 284.000 | 3,362.000 | 4,524.000 | 709.000 | 1.685 | 2.294 | 5.725 | 0.000 |
| CC_LMAPD_RT_v1 | 54.583 | 81.833 | 6.304 | 279.000 | 3,245.000 | 5,263.000 | 1,491.000 | 1.727 | 2.251 | 5.670 | 0.000 |
| RMCA_2021_LNS | 54.556 | 81.444 | 6.334 | 292.000 | 3,191.000 | 5,841.000 | 2,026.000 | 2.354 | 2.890 | 6.413 | 0.000 |
| FlowBased_2025 | 65.583 | 82.278 | 6.868 | 209.000 | 3,221.000 | 7,834.000 | 4,006.000 | 1.846 | 2.314 | 5.959 | 0.000 |
| D_TPTS_2024 | 64.806 | 81.806 | 7.040 | 254.000 | 3,174.000 | 7,994.000 | 4,136.000 | 1.882 | 2.331 | 6.066 | 0.000 |
| TE_Flow_FW_v1 | 67.333 | 80.444 | 6.939 | 250.000 | 3,491.000 | 6,084.000 | 2,386.000 | 4.056 | 4.700 | 7.101 | 0.000 |
| MesoTE_Flow_Full | 67.139 | 80.806 | 6.946 | 140.000 | 3,056.000 | 6,208.000 | 2,485.000 | 6.667 | 8.109 | 16.097 | 0.000 |
| Drop_CalibETA | 65.361 | 80.722 | 6.822 | 138.000 | 3,022.000 | 6,294.000 | 2,577.000 | 6.360 | 7.734 | 15.357 | 0.000 |
| Drop_MesoShadowPrice | 65.889 | 80.944 | 7.070 | 264.000 | 3,418.000 | 6,052.000 | 2,347.000 | 4.104 | 5.028 | 12.051 | 0.000 |
| Drop_Hysteresis | 67.861 | 80.972 | 7.091 | 103.000 | 2,983.000 | 10,841.000 | 6,917.000 | 6.636 | 7.984 | 15.213 | 0.000 |

#### perturbed

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 29.972 | 75.028 | 11.734 | 257.000 | 2,708.000 | 3,579.000 | 0.000 | 0.719 | 1.747 | 5.460 | 0.000 |
| rhcr_w12_h4 | 30.417 | 76.583 | 11.112 | 197.000 | 2,466.000 | 3,591.000 | 0.000 | 1.058 | 1.908 | 5.578 | 0.000 |
| wu26_priority_cpsa | 30.056 | 75.667 | 11.569 | 240.000 | 2,714.000 | 3,583.000 | 0.000 | 0.727 | 1.756 | 5.410 | 0.000 |
| TPTS_2017 | 38.361 | 78.944 | 9.733 | 274.000 | 2,759.000 | 4,383.000 | 647.000 | 2.253 | 3.212 | 5.643 | 0.000 |
| CC_LMAPD_RT_v1 | 36.472 | 78.306 | 10.051 | 340.000 | 2,745.000 | 5,376.000 | 1,688.000 | 2.364 | 3.157 | 5.398 | 0.000 |
| RMCA_2021_LNS | 37.306 | 79.028 | 9.689 | 204.000 | 2,677.000 | 5,697.000 | 1,951.000 | 3.379 | 4.678 | 10.662 | 0.000 |
| FlowBased_2025 | 47.972 | 78.472 | 10.344 | 337.000 | 2,945.000 | 7,936.000 | 4,228.000 | 2.890 | 4.675 | 9.133 | 0.000 |
| D_TPTS_2024 | 47.000 | 77.917 | 10.673 | 313.000 | 2,857.000 | 8,442.000 | 4,706.000 | 2.924 | 4.685 | 9.419 | 0.000 |
| TE_Flow_FW_v1 | 50.611 | 77.556 | 10.340 | 456.000 | 2,954.000 | 6,174.000 | 2,535.000 | 5.675 | 7.750 | 13.193 | 0.000 |
| MesoTE_Flow_Full | 53.111 | 78.083 | 9.612 | 91.000 | 2,201.000 | 6,179.000 | 2,508.000 | 9.806 | 12.318 | 23.844 | 0.000 |
| Drop_CalibETA | 50.361 | 78.611 | 9.749 | 97.000 | 2,203.000 | 6,327.000 | 2,661.000 | 9.657 | 12.514 | 23.012 | 0.000 |
| Drop_MesoShadowPrice | 50.833 | 77.556 | 10.292 | 408.000 | 3,125.000 | 6,029.000 | 2,382.000 | 7.001 | 9.437 | 21.059 | 0.000 |
| Drop_Hysteresis | 54.167 | 78.722 | 9.675 | 125.000 | 2,199.000 | 12,985.000 | 9,140.000 | 9.679 | 12.674 | 23.903 | 0.000 |

#### service_jitter

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 28.833 | 70.806 | 11.704 | 245.000 | 2,911.000 | 3,527.000 | 0.000 | 0.766 | 1.774 | 5.759 | 0.000 |
| rhcr_w12_h4 | 28.972 | 71.833 | 11.341 | 410.000 | 2,770.000 | 3,544.000 | 0.000 | 0.975 | 1.777 | 5.691 | 0.000 |
| wu26_priority_cpsa | 28.917 | 70.722 | 11.736 | 254.000 | 2,848.000 | 3,513.000 | 0.000 | 0.738 | 1.722 | 5.613 | 0.000 |
| TPTS_2017 | 38.583 | 74.694 | 10.221 | 627.000 | 3,240.000 | 4,125.000 | 502.000 | 2.064 | 3.147 | 5.938 | 0.000 |
| CC_LMAPD_RT_v1 | 33.639 | 74.111 | 10.187 | 362.000 | 2,978.000 | 5,285.000 | 1,653.000 | 2.289 | 3.213 | 5.648 | 0.000 |
| RMCA_2021_LNS | 34.389 | 74.528 | 9.912 | 276.000 | 2,818.000 | 5,446.000 | 1,790.000 | 3.300 | 4.584 | 8.249 | 0.000 |
| FlowBased_2025 | 45.278 | 74.917 | 10.463 | 419.000 | 2,965.000 | 7,560.000 | 3,915.000 | 2.864 | 4.620 | 8.822 | 0.000 |
| D_TPTS_2024 | 45.194 | 73.861 | 10.651 | 437.000 | 2,940.000 | 7,248.000 | 3,619.000 | 2.780 | 4.668 | 9.482 | 0.000 |
| TE_Flow_FW_v1 | 50.167 | 75.556 | 10.404 | 428.000 | 2,831.000 | 5,990.000 | 2,362.000 | 5.506 | 7.715 | 14.571 | 0.000 |
| MesoTE_Flow_Full | 49.889 | 75.639 | 10.119 | 127.000 | 2,246.000 | 5,973.000 | 2,331.000 | 10.427 | 13.406 | 23.833 | 0.000 |
| Drop_CalibETA | 45.472 | 75.667 | 9.994 | 156.000 | 2,353.000 | 5,780.000 | 2,163.000 | 10.858 | 13.795 | 23.244 | 0.000 |
| Drop_MesoShadowPrice | 49.139 | 74.667 | 10.683 | 430.000 | 3,213.000 | 5,874.000 | 2,262.000 | 7.511 | 9.744 | 22.114 | 0.000 |
| Drop_Hysteresis | 50.083 | 75.722 | 10.220 | 132.000 | 2,205.000 | 11,738.000 | 7,804.000 | 10.788 | 13.768 | 23.426 | 0.000 |

#### comm_delay_2

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 28.972 | 75.194 | 11.883 | 234.000 | 2,665.000 | 3,577.000 | 0.000 | 0.791 | 1.668 | 5.837 | 0.000 |
| rhcr_w12_h4 | 30.111 | 76.306 | 11.185 | 226.000 | 2,531.000 | 3,597.000 | 0.000 | 1.056 | 1.771 | 5.568 | 0.000 |
| wu26_priority_cpsa | 28.972 | 75.056 | 11.940 | 290.000 | 2,756.000 | 3,567.000 | 0.000 | 0.793 | 1.665 | 6.870 | 0.000 |
| TPTS_2017 | 38.250 | 79.167 | 9.818 | 223.000 | 2,737.000 | 5,267.000 | 1,359.000 | 2.235 | 2.975 | 5.416 | 0.000 |
| CC_LMAPD_RT_v1 | 35.417 | 77.500 | 10.546 | 288.000 | 2,805.000 | 6,659.000 | 2,895.000 | 2.348 | 3.132 | 5.579 | 0.000 |
| RMCA_2021_LNS | 37.028 | 78.833 | 10.053 | 232.000 | 2,650.000 | 7,269.000 | 3,422.000 | 3.459 | 4.668 | 7.808 | 0.000 |
| FlowBased_2025 | 47.861 | 78.333 | 11.105 | 292.000 | 2,837.000 | 10,805.000 | 6,939.000 | 3.061 | 4.709 | 8.749 | 0.000 |
| D_TPTS_2024 | 48.444 | 78.028 | 11.360 | 182.000 | 2,589.000 | 11,532.000 | 7,622.000 | 3.123 | 4.784 | 9.442 | 0.000 |
| TE_Flow_FW_v1 | 51.194 | 78.944 | 10.594 | 233.000 | 2,585.000 | 7,630.000 | 3,890.000 | 5.973 | 8.209 | 12.915 | 0.000 |
| MesoTE_Flow_Full | 53.000 | 78.056 | 10.379 | 115.000 | 2,111.000 | 7,896.000 | 4,120.000 | 10.543 | 13.190 | 23.642 | 0.000 |
| Drop_CalibETA | 50.750 | 78.528 | 10.346 | 87.000 | 2,046.000 | 7,981.000 | 4,211.000 | 11.247 | 14.371 | 23.490 | 0.000 |
| Drop_MesoShadowPrice | 51.083 | 77.750 | 10.864 | 256.000 | 2,896.000 | 7,395.000 | 3,687.000 | 8.316 | 11.047 | 22.473 | 0.000 |
| Drop_Hysteresis | 52.139 | 77.750 | 10.871 | 112.000 | 1,995.000 | 18,928.000 | 14,522.000 | 10.794 | 13.819 | 23.271 | 0.000 |

#### hetero_speed

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 14.000 | 60.250 | 19.884 | 525.000 | 1,728.000 | 3,326.000 | 0.000 | 0.641 | 1.704 | 5.709 | 0.000 |
| rhcr_w12_h4 | 14.278 | 63.306 | 18.907 | 252.000 | 1,260.000 | 3,412.000 | 0.000 | 0.996 | 1.787 | 5.502 | 0.000 |
| wu26_priority_cpsa | 14.139 | 60.250 | 19.862 | 642.000 | 1,752.000 | 3,316.000 | 0.000 | 0.636 | 1.706 | 6.020 | 0.000 |
| TPTS_2017 | 20.889 | 67.056 | 17.547 | 633.000 | 1,674.000 | 3,941.000 | 428.000 | 2.187 | 3.376 | 5.569 | 0.000 |
| CC_LMAPD_RT_v1 | 17.611 | 66.833 | 17.510 | 347.000 | 1,317.000 | 5,181.000 | 1,673.000 | 2.223 | 3.424 | 5.779 | 0.000 |
| RMCA_2021_LNS | 17.861 | 66.194 | 17.493 | 391.000 | 1,316.000 | 5,352.000 | 1,843.000 | 3.364 | 4.861 | 8.985 | 0.000 |
| FlowBased_2025 | 27.472 | 66.833 | 17.819 | 803.000 | 1,707.000 | 8,474.000 | 4,966.000 | 3.004 | 5.178 | 10.585 | 0.000 |
| D_TPTS_2024 | 26.167 | 65.472 | 18.494 | 419.000 | 1,365.000 | 8,815.000 | 5,313.000 | 2.990 | 5.269 | 11.113 | 0.000 |
| TE_Flow_FW_v1 | 29.500 | 68.583 | 17.156 | 421.000 | 1,471.000 | 6,118.000 | 2,582.000 | 5.814 | 8.445 | 15.673 | 0.000 |
| MesoTE_Flow_Full | 33.000 | 69.000 | 16.475 | 237.000 | 1,085.000 | 6,129.000 | 2,527.000 | 10.199 | 12.759 | 23.189 | 0.000 |
| Drop_CalibETA | 31.361 | 68.806 | 16.485 | 221.000 | 1,127.000 | 6,376.000 | 2,781.000 | 10.756 | 13.709 | 22.511 | 0.000 |
| Drop_MesoShadowPrice | 32.361 | 68.389 | 16.863 | 409.000 | 1,554.000 | 5,790.000 | 2,223.000 | 7.386 | 9.715 | 21.532 | 0.000 |
| Drop_Hysteresis | 34.083 | 68.917 | 16.553 | 313.000 | 1,122.000 | 14,094.000 | 10,213.000 | 10.889 | 13.831 | 23.838 | 0.000 |

### continuous

#### K1

| Arm | cont_ot_pct | cont_comp_pct | cont_tard_s | vda_order_cancels | kinematic_brake_events | min_swept_clearance_m | positive_accel_work_j_kg | p95_ms | p99_ms | decision_max_ms | overruns | route_fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 1.417 | 38.000 | 30.303 | 4,256.000 | 159.000 | 0.100 | 283.947 | 2.359 | 3.340 | 15.299 | 0.000 | 25.000 |
| CC_LMAPD_RT_v1 | 1.500 | 38.917 | 29.977 | 6,283.000 | 456.000 | 0.100 | 260.427 | 1.750 | 2.331 | 9.004 | 0.000 | 0.000 |
| FlowBased_2025 | 1.750 | 36.042 | 31.580 | 9,385.000 | 513.000 | 0.100 | 255.432 | 1.783 | 3.496 | 6.551 | 0.000 | 0.000 |
| D_TPTS_2024 | 1.875 | 33.375 | 32.364 | 10,054.000 | 303.000 | 0.100 | 254.076 | 1.790 | 3.531 | 6.705 | 0.000 | 0.000 |
| TE_Flow_FW_v1 | 1.500 | 40.792 | 30.104 | 6,934.000 | 683.000 | 0.100 | 261.987 | 4.380 | 5.940 | 11.573 | 0.000 | 0.000 |
| MesoTE_Flow_Full | 1.917 | 45.458 | 28.148 | 3,967.000 | 90.000 | 0.100 | 268.420 | 10.300 | 12.388 | 19.612 | 0.000 | 134.000 |
| Drop_MesoShadowPrice | 2.000 | 44.292 | 28.479 | 3,766.000 | 252.000 | 0.100 | 263.478 | 7.361 | 10.379 | 18.571 | 0.000 | 50.000 |
| Drop_AdaptiveBase | 2.208 | 46.167 | 27.286 | 4,854.000 | 339.000 | 0.100 | 268.661 | 9.439 | 12.047 | 18.077 | 0.000 | 66.000 |
| Drop_CompositeHyst | 1.917 | 42.208 | 28.979 | 7,975.000 | 167.000 | 0.100 | 252.356 | 9.888 | 12.443 | 19.765 | 0.000 | 82.000 |
| Drop_KinematicETA | 1.542 | 41.167 | 29.667 | 4,639.000 | 338.000 | 0.100 | 267.034 | 12.227 | 14.664 | 19.767 | 0.000 | 232.000 |

#### K2

| Arm | cont_ot_pct | cont_comp_pct | cont_tard_s | vda_order_cancels | kinematic_brake_events | min_swept_clearance_m | positive_accel_work_j_kg | p95_ms | p99_ms | decision_max_ms | overruns | route_fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpsa_fast_lifelong | 56.750 | 72.750 | 29.152 | 9,964.000 | 348.000 | 0.100 | 530.304 | 11.536 | 12.848 | 16.698 | 0.000 | 3,797.000 |
| CC_LMAPD_RT_v1 | 58.500 | 75.125 | 27.476 | 14,896.000 | 528.000 | 0.100 | 496.164 | 2.173 | 2.433 | 4.049 | 0.000 | 0.000 |
| FlowBased_2025 | 59.083 | 74.333 | 30.591 | 15,834.000 | 969.000 | 0.100 | 481.402 | 2.169 | 2.492 | 5.713 | 0.000 | 0.000 |
| D_TPTS_2024 | 59.708 | 73.875 | 30.138 | 15,013.000 | 708.000 | 0.100 | 478.682 | 2.145 | 2.479 | 6.559 | 0.000 | 0.000 |
| TE_Flow_FW_v1 | 60.250 | 75.417 | 27.859 | 13,364.000 | 923.000 | 0.100 | 491.974 | 3.799 | 4.467 | 10.391 | 0.000 | 0.000 |
| MesoTE_Flow_Full | 64.167 | 77.250 | 25.862 | 9,274.000 | 599.000 | 0.100 | 523.264 | 8.903 | 11.800 | 19.664 | 0.000 | 144.000 |
| Drop_MesoShadowPrice | 62.083 | 74.625 | 28.030 | 8,737.000 | 364.000 | 0.100 | 495.207 | 5.478 | 8.433 | 18.463 | 0.000 | 44.000 |
| Drop_AdaptiveBase | 63.542 | 74.500 | 27.378 | 12,214.000 | 724.000 | 0.100 | 500.011 | 8.809 | 11.576 | 19.300 | 0.000 | 126.000 |
| Drop_CompositeHyst | 62.417 | 77.083 | 27.516 | 18,486.000 | 473.000 | 0.100 | 503.806 | 8.939 | 11.665 | 19.913 | 0.000 | 126.000 |
| Drop_KinematicETA | 62.458 | 78.750 | 24.620 | 8,741.000 | 396.000 | 0.100 | 532.392 | 8.957 | 12.093 | 19.532 | 0.000 | 128.000 |

### workshop_v1

#### all_shifts

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 36.429 | 58.561 | 46.844 | 18.000 | 136.000 | 2,304.000 | 0.000 | 0.473 | 0.571 | 1.794 | 0.000 |
| CC_LMAPD_RT_v1 | 36.603 | 59.317 | 45.032 | 17.000 | 124.000 | 2,718.000 | 326.000 | 0.417 | 0.515 | 1.219 | 0.000 |
| RMCA_2021_LNS | 36.810 | 59.029 | 45.079 | 10.000 | 121.000 | 2,740.000 | 356.000 | 0.770 | 0.915 | 2.019 | 0.000 |
| D_TPTS_2024 | 46.568 | 61.466 | 42.471 | 19.000 | 124.000 | 2,720.000 | 270.000 | 0.432 | 0.562 | 1.516 | 0.000 |
| FlowBased_2025 | 46.435 | 63.283 | 41.494 | 21.000 | 145.000 | 2,963.000 | 448.000 | 0.454 | 0.586 | 1.362 | 0.000 |
| MesoTE_Flow_Full | 47.155 | 62.436 | 42.648 | 24.000 | 74.000 | 2,552.000 | 164.000 | 1.743 | 2.483 | 6.846 | 0.000 |

#### balanced

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 100.000 | 100.000 | 0.000 | 0.000 | 38.000 | 840.000 | 0.000 | 0.596 | 0.754 | 1.666 | 0.000 |
| CC_LMAPD_RT_v1 | 99.896 | 99.896 | 0.076 | 0.000 | 26.000 | 985.000 | 73.000 | 0.513 | 0.664 | 1.219 | 0.000 |
| RMCA_2021_LNS | 99.757 | 99.757 | 0.158 | 2.000 | 29.000 | 987.000 | 74.000 | 0.760 | 0.936 | 2.019 | 0.000 |
| D_TPTS_2024 | 99.757 | 99.757 | 0.158 | 2.000 | 29.000 | 988.000 | 74.000 | 0.508 | 0.666 | 1.342 | 0.000 |
| FlowBased_2025 | 99.861 | 99.861 | 0.082 | 2.000 | 25.000 | 1,035.000 | 99.000 | 0.544 | 0.713 | 1.362 | 0.000 |
| MesoTE_Flow_Full | 99.792 | 99.896 | 0.073 | 1.000 | 33.000 | 949.000 | 55.000 | 1.198 | 1.635 | 3.554 | 0.000 |

#### stressed

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 11.000 | 41.986 | 65.581 | 18.000 | 98.000 | 1,464.000 | 0.000 | 0.424 | 0.498 | 1.794 | 0.000 |
| CC_LMAPD_RT_v1 | 11.286 | 43.086 | 63.015 | 17.000 | 98.000 | 1,733.000 | 253.000 | 0.379 | 0.456 | 1.210 | 0.000 |
| RMCA_2021_LNS | 11.631 | 42.738 | 63.047 | 8.000 | 92.000 | 1,753.000 | 282.000 | 0.774 | 0.906 | 1.890 | 0.000 |
| D_TPTS_2024 | 25.293 | 46.150 | 59.396 | 17.000 | 95.000 | 1,732.000 | 196.000 | 0.402 | 0.520 | 1.516 | 0.000 |
| FlowBased_2025 | 25.064 | 48.652 | 58.059 | 19.000 | 120.000 | 1,928.000 | 349.000 | 0.417 | 0.536 | 1.315 | 0.000 |
| MesoTE_Flow_Full | 26.100 | 47.452 | 59.678 | 23.000 | 41.000 | 1,603.000 | 109.000 | 1.961 | 2.823 | 6.846 | 0.000 |

#### balanced_6r_18t

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 100.000 | 100.000 | 0.000 | 0.000 | 10.000 | 360.000 | 0.000 | 0.590 | 0.745 | 0.980 | 0.000 |
| CC_LMAPD_RT_v1 | 100.000 | 100.000 | 0.000 | 0.000 | 6.000 | 433.000 | 37.000 | 0.505 | 0.650 | 0.951 | 0.000 |
| RMCA_2021_LNS | 99.722 | 99.722 | 0.164 | 2.000 | 9.000 | 435.000 | 38.000 | 0.769 | 0.943 | 2.019 | 0.000 |
| D_TPTS_2024 | 99.722 | 99.722 | 0.164 | 2.000 | 9.000 | 436.000 | 38.000 | 0.495 | 0.640 | 1.125 | 0.000 |
| FlowBased_2025 | 99.722 | 99.722 | 0.164 | 2.000 | 7.000 | 447.000 | 45.000 | 0.523 | 0.679 | 1.171 | 0.000 |
| MesoTE_Flow_Full | 100.000 | 100.000 | 0.000 | 1.000 | 14.000 | 407.000 | 24.000 | 1.210 | 1.662 | 3.355 | 0.000 |

#### balanced_8r_24t

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 100.000 | 100.000 | 0.000 | 0.000 | 28.000 | 480.000 | 0.000 | 0.602 | 0.764 | 1.666 | 0.000 |
| CC_LMAPD_RT_v1 | 99.792 | 99.792 | 0.152 | 0.000 | 20.000 | 552.000 | 36.000 | 0.520 | 0.678 | 1.219 | 0.000 |
| RMCA_2021_LNS | 99.792 | 99.792 | 0.152 | 0.000 | 20.000 | 552.000 | 36.000 | 0.751 | 0.928 | 2.017 | 0.000 |
| D_TPTS_2024 | 99.792 | 99.792 | 0.152 | 0.000 | 20.000 | 552.000 | 36.000 | 0.521 | 0.692 | 1.342 | 0.000 |
| FlowBased_2025 | 100.000 | 100.000 | 0.000 | 0.000 | 18.000 | 588.000 | 54.000 | 0.565 | 0.746 | 1.362 | 0.000 |
| MesoTE_Flow_Full | 99.583 | 99.792 | 0.146 | 0.000 | 19.000 | 542.000 | 31.000 | 1.186 | 1.608 | 3.554 | 0.000 |

#### c1b_2r_20t_normal

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 8.250 | 28.250 | 49.267 | 0.000 | 2.000 | 153.000 | 0.000 | 0.347 | 0.395 | 0.727 | 0.000 |
| CC_LMAPD_RT_v1 | 8.250 | 28.500 | 49.097 | 0.000 | 2.000 | 164.000 | 10.000 | 0.321 | 0.367 | 0.742 | 0.000 |
| RMCA_2021_LNS | 8.500 | 28.000 | 49.303 | 0.000 | 2.000 | 161.000 | 9.000 | 0.664 | 0.774 | 1.183 | 0.000 |
| D_TPTS_2024 | 25.750 | 31.250 | 48.807 | 0.000 | 2.000 | 185.000 | 20.000 | 0.339 | 0.413 | 1.001 | 0.000 |
| FlowBased_2025 | 25.000 | 35.000 | 48.068 | 0.000 | 1.000 | 206.000 | 26.000 | 0.348 | 0.447 | 1.009 | 0.000 |
| MesoTE_Flow_Full | 26.750 | 37.750 | 47.032 | 2.000 | 3.000 | 200.000 | 9.000 | 1.611 | 2.247 | 4.633 | 0.000 |

#### c1b_2r_20t_saturation

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 8.250 | 29.500 | 66.170 | 0.000 | 1.000 | 158.000 | 0.000 | 0.339 | 0.381 | 0.575 | 0.000 |
| CC_LMAPD_RT_v1 | 8.250 | 29.500 | 66.088 | 0.000 | 1.000 | 165.000 | 7.000 | 0.322 | 0.369 | 0.595 | 0.000 |
| RMCA_2021_LNS | 8.500 | 29.500 | 66.025 | 0.000 | 2.000 | 166.000 | 8.000 | 0.693 | 0.798 | 1.294 | 0.000 |
| D_TPTS_2024 | 19.000 | 34.500 | 64.472 | 0.000 | 4.000 | 201.000 | 23.000 | 0.337 | 0.421 | 1.005 | 0.000 |
| FlowBased_2025 | 19.500 | 37.250 | 63.220 | 0.000 | 2.000 | 213.000 | 24.000 | 0.343 | 0.418 | 0.984 | 0.000 |
| MesoTE_Flow_Full | 19.250 | 38.750 | 62.095 | 0.000 | 0.000 | 202.000 | 7.000 | 2.176 | 3.027 | 6.846 | 0.000 |

#### c1b_2r_20t_block

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 8.250 | 28.250 | 49.310 | 7.000 | 2.000 | 153.000 | 0.000 | 0.346 | 0.411 | 1.794 | 0.000 |
| CC_LMAPD_RT_v1 | 8.250 | 28.250 | 49.175 | 7.000 | 2.000 | 162.000 | 9.000 | 0.324 | 0.374 | 0.630 | 0.000 |
| RMCA_2021_LNS | 8.750 | 28.250 | 49.123 | 7.000 | 2.000 | 162.000 | 9.000 | 0.676 | 0.784 | 1.137 | 0.000 |
| D_TPTS_2024 | 25.250 | 31.250 | 48.972 | 13.000 | 3.000 | 184.000 | 19.000 | 0.340 | 0.481 | 1.117 | 0.000 |
| FlowBased_2025 | 24.250 | 35.000 | 48.282 | 9.000 | 3.000 | 205.000 | 25.000 | 0.353 | 0.465 | 1.026 | 0.000 |
| MesoTE_Flow_Full | 26.250 | 38.250 | 47.042 | 18.000 | 2.000 | 202.000 | 8.000 | 1.909 | 2.894 | 5.338 | 0.000 |

#### c1b_2r_20t_delay_urgent

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 5.250 | 30.000 | 71.360 | 0.000 | 1.000 | 160.000 | 0.000 | 0.342 | 0.386 | 0.559 | 0.000 |
| CC_LMAPD_RT_v1 | 5.250 | 30.250 | 71.248 | 0.000 | 1.000 | 167.000 | 6.000 | 0.321 | 0.374 | 0.717 | 0.000 |
| RMCA_2021_LNS | 5.500 | 29.250 | 70.888 | 0.000 | 2.000 | 169.000 | 12.000 | 0.689 | 0.812 | 1.602 | 0.000 |
| D_TPTS_2024 | 15.750 | 33.750 | 69.207 | 0.000 | 6.000 | 200.000 | 25.000 | 0.331 | 0.422 | 0.965 | 0.000 |
| FlowBased_2025 | 15.500 | 36.250 | 67.862 | 0.000 | 4.000 | 212.000 | 27.000 | 0.338 | 0.441 | 1.011 | 0.000 |
| MesoTE_Flow_Full | 15.750 | 37.750 | 67.507 | 1.000 | 3.000 | 208.000 | 17.000 | 1.888 | 2.749 | 4.900 | 0.000 |

#### peak_6r_42t

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| nearest_cpsa | 25.000 | 93.929 | 91.799 | 11.000 | 92.000 | 840.000 | 0.000 | 0.748 | 0.917 | 1.464 | 0.000 |
| CC_LMAPD_RT_v1 | 26.429 | 98.929 | 79.465 | 10.000 | 92.000 | 1,075.000 | 221.000 | 0.604 | 0.795 | 1.210 | 0.000 |
| RMCA_2021_LNS | 26.905 | 98.690 | 79.900 | 1.000 | 84.000 | 1,095.000 | 244.000 | 1.147 | 1.364 | 1.890 | 0.000 |
| D_TPTS_2024 | 40.714 | 100.000 | 65.520 | 4.000 | 80.000 | 962.000 | 109.000 | 0.661 | 0.865 | 1.516 | 0.000 |
| FlowBased_2025 | 41.071 | 99.762 | 62.864 | 10.000 | 110.000 | 1,092.000 | 247.000 | 0.706 | 0.908 | 1.315 | 0.000 |
| MesoTE_Flow_Full | 42.500 | 84.762 | 74.712 | 2.000 | 33.000 | 791.000 | 68.000 | 2.221 | 3.196 | 6.092 | 0.000 |

### multi_budget

#### all_budgets_equal_weight

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.483 | 6.566 | 335.000 | 3,803.000 | 8,608.000 | 2,433.000 | 2.997 | 4.074 | 6.030 | 11.000 |
| RMCA_2021_LNS | 46.767 | 83.000 | 6.422 | 833.000 | 3,351.000 | 8,998.000 | 2,751.000 | 15.692 | 18.925 | 83.040 | 37.000 |
| D_TPTS_2024 | 57.567 | 82.383 | 7.479 | 815.000 | 3,561.000 | 11,896.000 | 5,672.000 | 3.676 | 5.563 | 14.605 | 19.000 |
| FlowBased_2025 | 58.533 | 83.033 | 7.294 | 1,012.000 | 3,603.000 | 11,018.000 | 4,822.000 | 3.602 | 5.874 | 8.958 | 63.000 |
| MesoTE_Flow_Full | 52.100 | 78.167 | 9.967 | 17,094.000 | 3,037.000 | 9,016.000 | 2,963.000 | 9.835 | 11.848 | 24.836 | 774.000 |

#### 5_ms

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.417 | 6.555 | 215.000 | 739.000 | 1,688.000 | 457.000 | 2.997 | 3.779 | 5.486 | 11.000 |
| RMCA_2021_LNS | 44.167 | 82.750 | 6.719 | 813.000 | 698.000 | 1,799.000 | 559.000 | 3.681 | 5.015 | 7.036 | 37.000 |
| D_TPTS_2024 | 57.500 | 82.667 | 7.376 | 731.000 | 658.000 | 2,368.000 | 1,133.000 | 3.661 | 4.282 | 6.633 | 19.000 |
| FlowBased_2025 | 57.667 | 82.833 | 7.325 | 992.000 | 719.000 | 2,222.000 | 982.000 | 3.523 | 5.396 | 7.704 | 63.000 |
| MesoTE_Flow_Full | 16.583 | 64.667 | 20.659 | 14,556.000 | 418.000 | 1,539.000 | 385.000 | 6.359 | 7.328 | 17.990 | 733.000 |

#### 10_ms

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.500 | 6.568 | 30.000 | 766.000 | 1,730.000 | 494.000 | 2.957 | 4.109 | 6.030 | 0.000 |
| RMCA_2021_LNS | 46.500 | 83.167 | 6.418 | 6.000 | 643.000 | 1,791.000 | 542.000 | 3.805 | 5.489 | 7.587 | 0.000 |
| D_TPTS_2024 | 57.583 | 82.500 | 7.477 | 21.000 | 719.000 | 2,376.000 | 1,128.000 | 3.726 | 6.021 | 8.630 | 0.000 |
| FlowBased_2025 | 58.750 | 83.083 | 7.286 | 5.000 | 721.000 | 2,199.000 | 960.000 | 3.637 | 6.085 | 8.605 | 0.000 |
| MesoTE_Flow_Full | 52.583 | 80.500 | 8.335 | 2,535.000 | 667.000 | 1,736.000 | 519.000 | 9.252 | 9.783 | 10.955 | 41.000 |

#### 25_ms

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.500 | 6.568 | 30.000 | 766.000 | 1,730.000 | 494.000 | 2.976 | 3.982 | 5.862 | 0.000 |
| RMCA_2021_LNS | 48.167 | 83.583 | 6.311 | 6.000 | 664.000 | 1,806.000 | 546.000 | 4.335 | 6.007 | 9.365 | 0.000 |
| D_TPTS_2024 | 57.583 | 82.250 | 7.514 | 21.000 | 728.000 | 2,384.000 | 1,137.000 | 3.767 | 5.873 | 14.605 | 0.000 |
| FlowBased_2025 | 58.750 | 83.083 | 7.286 | 5.000 | 721.000 | 2,199.000 | 960.000 | 3.609 | 6.219 | 8.855 | 0.000 |
| MesoTE_Flow_Full | 63.917 | 81.917 | 6.949 | 1.000 | 646.000 | 1,912.000 | 684.000 | 12.703 | 15.984 | 22.270 | 0.000 |

#### 100_ms

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.500 | 6.568 | 30.000 | 766.000 | 1,730.000 | 494.000 | 2.914 | 3.986 | 5.821 | 0.000 |
| RMCA_2021_LNS | 47.500 | 82.750 | 6.332 | 4.000 | 673.000 | 1,801.000 | 552.000 | 33.574 | 38.958 | 65.700 | 0.000 |
| D_TPTS_2024 | 57.583 | 82.250 | 7.514 | 21.000 | 728.000 | 2,384.000 | 1,137.000 | 3.495 | 5.494 | 8.822 | 0.000 |
| FlowBased_2025 | 58.750 | 83.083 | 7.286 | 5.000 | 721.000 | 2,199.000 | 960.000 | 3.675 | 5.784 | 8.938 | 0.000 |
| MesoTE_Flow_Full | 63.750 | 81.833 | 6.952 | 1.000 | 653.000 | 1,913.000 | 686.000 | 11.226 | 13.996 | 24.070 | 0.000 |

#### 500_ms

| Arm | ot_pct | comp_pct | tard | planner_conflicts | sg_total | reassignments | voluntary_breaks | p95_ms | p99_ms | decision_max_ms | overruns |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CC_LMAPD_RT_v1 | 46.167 | 82.500 | 6.568 | 30.000 | 766.000 | 1,730.000 | 494.000 | 3.141 | 4.515 | 5.974 | 0.000 |
| RMCA_2021_LNS | 47.500 | 82.750 | 6.332 | 4.000 | 673.000 | 1,801.000 | 552.000 | 33.065 | 39.156 | 83.040 | 0.000 |
| D_TPTS_2024 | 57.583 | 82.250 | 7.514 | 21.000 | 728.000 | 2,384.000 | 1,137.000 | 3.731 | 6.145 | 9.803 | 0.000 |
| FlowBased_2025 | 58.750 | 83.083 | 7.286 | 5.000 | 721.000 | 2,199.000 | 960.000 | 3.565 | 5.885 | 8.958 | 0.000 |
| MesoTE_Flow_Full | 63.667 | 81.917 | 6.940 | 1.000 | 653.000 | 1,916.000 | 689.000 | 9.633 | 12.149 | 24.836 | 0.000 |
