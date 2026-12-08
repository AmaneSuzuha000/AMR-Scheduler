# Plan v21 scientific breakthrough report

`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. `actuation_enabled=False`.

- Algorithm freeze SHA-256 `67b38fe4c7b4f5c9c91120692a1961993317cfc7807d33130e170884b35376dd`.
- Frozen protocol SHA-256 `5de48380e073ef5a05c2bfc9bf529c20cd0e01c5c9c67bc5b7f860b5785dd1d8`.
- Blind evidence SHA-256 `c0c3bb0c4727076abb5c48f125932ed227f6b57ab4be2c5baca108bc85b5d58f`.
- Acceptance seeds `12101..12120` and `12201..12205`. Cross-topology steady seeds `12401..12414` and secondary shock seeds `12401..12402`.
- Execution counts. WP1 16 cases. WP2 684 development runs. WP3 180 runs. WP4-A 290 runs. WP4-B 30 native runs plus one synthetic probe. WP4-D 696 executions, 948 paired arm assignments.
- Native planar CBF. WP4-A 290 runs and 4634968 evaluations. WP4-B 0 evaluations. WP4-D 78 runs and 220160 evaluations.
- Holm at α = 0.05. Global 125/304. Primary 8/9.

## Strict-A0 formal acceptance matrix

Production verdict **PASS**. Native concurrency verdict **PASS**. The matrix uses the registered strict-A0 evidence gates.

| Scope | Evidence gate | Outcome |
| --- | --- | --- |
| 19 AGVs, R1 | 50 completed at the 24 h cut on all 20 seeds | PASS |
| 19 AGVs, R1 | Mean 3 h arrival compliance ≥95% | PASS |
| Production system | Full completed-wagon BOM coverage | PASS |
| Production system | WMS and event-time conservation | PASS |
| Production system | Native planar CBF evaluated on every run | PASS |
| 100 AGVs, Tier 1 | Heterogeneous five-class fleet reached the cut | PASS |
| 100 AGVs, Tier 2 | Authored cap ≥100 and zero overflow | PASS |
| 100 AGVs, Tier 3 | Native guarded delivery through 3,600 s | PASS |
| 200 AGVs, synthetic | Heterogeneous fleet and legal guarded delivery through 1,800 s | PASS |
| Production | 0 safety violations and 0 bound inversions | PASS |
| Concurrency | 0 safety violations and 0 bound inversions | PASS |
| railway01 | Surveyed bundle projected as `MV3` with resident cap 2 | SITE ASSETS PENDING |
| railway02 | Surveyed bundle projected as `MV2` with resident cap 0 | SITE ASSETS PENDING |
| railway03_slp | Surveyed bundle projected as `MV5` with resident cap 24 | MV5 |

## WP1 capacity certificate and headroom decomposition

| Scope | Scenario | Fleet | Horizon s | Certificate | Solver scope | U2 v2.11 | U tight | U best | Solver UB | L online B0 | L replay | L ref | Headroom | Unresolved gap | UB tightening | Replay verified |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| m1 | motif_follow_convoy | 3 | 88 | OPTIMAL | restricted_problem_ub | 830.77 | 818.18 | 327.27 | 327.27 | 245.45 | 327.27 | 327.27 | 81.82 | 0.00 | 503.50 | True |
| m1 | motif_exclusive_reversal | 3 | 102 | OPTIMAL | restricted_problem_ub | 720.00 | 564.71 | 282.35 | 282.35 | 141.18 | 282.35 | 282.35 | 141.18 | 0.00 | 437.65 | True |
| m1 | motif_continuous_chaining | 3 | 48 | OPTIMAL | restricted_problem_ub | 1542.86 | 1350.00 | 675.00 | 675.00 | 0.00 | 675.00 | 675.00 | 675.00 | 0.00 | 867.86 | True |
| m1 | motif_buffer_blocking | 4 | 125 | OPTIMAL | restricted_problem_ub | 1200.00 | 864.00 | 230.40 | 230.40 | 172.80 | 230.40 | 230.40 | 57.60 | 0.00 | 969.60 | True |
| m2 | railway03_slp_core | 4 | 480 | OPTIMAL | restricted_problem_ub | 138.46 | 135.00 | 135.00 | 15.00 | 0.00 | 15.00 | 15.00 | 15.00 | 120.00 | 3.46 | True |
| m2 | Workshop-B_core | 4 | 480 | FEASIBLE | restricted_problem_ub | 171.43 | 150.00 | 150.00 | 90.00 | 30.00 | 30.00 | 30.00 | 0.00 | 120.00 | 21.43 | True |
| m2 | Workshop-E_core | 4 | 480 | FEASIBLE | restricted_problem_ub | 171.43 | 165.00 | 165.00 | 90.00 | 30.00 | 45.00 | 45.00 | 15.00 | 120.00 | 6.43 | True |
| m2 | unseen_comb_yard_core | 4 | 480 | OPTIMAL | restricted_problem_ub | 83.31 | 75.00 | 75.00 | 30.00 | 15.00 | 30.00 | 30.00 | 15.00 | 45.00 | 8.31 | True |
| m2 | unseen_u_depot_core | 4 | 480 | OPTIMAL | restricted_problem_ub | 120.00 | 120.00 | 120.00 | 15.00 | 0.00 | 15.00 | 15.00 | 15.00 | 105.00 | 0.00 | True |
| full_maps | Workshop-B | 20 | 1200 | FEASIBLE | restricted_problem_ub | 171.43 | 162.00 | 162.00 | 120.00 | 48.00 | 42.00 | 48.00 | 0.00 | 114.00 | 9.43 | True |
| full_maps | Workshop-E | 20 | 1200 | FEASIBLE | restricted_problem_ub | 291.43 | 288.00 | 288.00 | 120.00 | 24.00 | 36.00 | 36.00 | 12.00 | 252.00 | 3.43 | True |
| full_maps | unseen_comb_yard | 20 | 1200 | FEASIBLE | restricted_problem_ub | 83.31 | 78.00 | 78.00 | 72.00 | 12.00 | 18.00 | 18.00 | 6.00 | 60.00 | 5.31 | True |
| full_maps | unseen_u_depot | 20 | 1200 | FEASIBLE | restricted_problem_ub | 120.00 | 120.00 | 120.00 | 114.00 | 0.00 | 24.00 | 24.00 | 24.00 | 96.00 | 0.00 | True |
| full_maps | railway03_slp | 20 | 1200 | FEASIBLE | restricted_problem_ub | 138.46 | 138.00 | 138.00 | 120.00 | 0.00 | 12.00 | 12.00 | 12.00 | 126.00 | 0.46 | True |
| full_maps | MAP01_v2 | 20 | 1200 | FEASIBLE | restricted_problem_ub | 276.92 | 276.00 | 276.00 | 120.00 | 0.00 | 36.00 | 36.00 | 36.00 | 240.00 | 0.92 | True |
| full_maps | Workshop-F | 20 | 1200 | FEASIBLE | restricted_problem_ub | 450.00 | 450.00 | 360.00 | 120.00 | 54.00 | 42.00 | 54.00 | 0.00 | 306.00 | 90.00 | True |

## WP2 kitting-balance ablation

| Stage | Attribution | Observed development evidence |
| --- | --- | --- |
| 2A | `S2A_B4_no_greedy_chain` disables HJ greedy chain matching within B4 | Workshop-E 4 h steady kit change +14.00 JPH and raw delivery change -4.04%. Paired production outcomes identical `True`. |
| 2B | Balanced additive scoring | Primary kit gain `True`. Raw-delivery NI `False`. Arrival NI `False`. |
| 2C | Mix-guarded chaining plus balanced scoring | Promoted `False`. Overall staged candidate `B0`. |
| WP4 | `B4_Fair` attribution | Stage 2A single-switch candidate with smart chaining, convoy, traffic feedback and DynamicRecovery. |

## WP4-A independent 19-AGV R1 confirmation

G2 completed 50.00 wagons on average, minimum 50, with 50/50 on 20/20 seeds. Arrival compliance was 98.30% on average and 86.00% at minimum, with 95% CI 96.50%–100.00%. The ≥95% and 100% seed counts were 17 and 15. Disassembly compliance averaged 98.30%. Restricted mean turnaround was 144.43 min. Minimum completed-wagon BOM coverage was 100.00%. Strict conservation `True`. Native CBF evaluations 322052.

### Section 10 unified system comparison

| Regime | AGVs | Group | Completed | Arrival ≤3 h | Disassembly ≤3 h | Restricted turnaround min | Reservation wait share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | 19 | G1_Classic | 39.00 | 21.8% | 21.8% | 174.1 | 67.2% |
| R1 | 19 | G2_StrongB0 | 50.00 | 98.4% | 98.4% | 143.3 | 23.1% |
| R1 | 19 | G3_FullHJ_SGM | 45.90 | 22.2% | 87.6% | 173.8 | 32.2% |
| R1 | 19 | G3b_B4_Fair | 50.00 | 99.6% | 99.6% | 144.9 | 23.3% |
| R1 | 20 | G1_Classic | 40.50 | 23.8% | 23.8% | 173.8 | 65.0% |
| R1 | 20 | G2_StrongB0 | 50.00 | 99.6% | 99.6% | 144.5 | 22.9% |
| R1 | 20 | G3_FullHJ_SGM | 46.10 | 22.0% | 83.6% | 173.6 | 31.4% |
| R1 | 20 | G3b_B4_Fair | 50.00 | 97.0% | 97.0% | 147.3 | 24.4% |
| R1 | 24 | G1_Classic | 26.50 | 5.6% | 5.6% | 178.2 | 83.8% |
| R1 | 24 | G2_StrongB0 | 34.60 | 14.6% | 14.6% | 175.6 | 78.3% |
| R1 | 24 | G3_FullHJ_SGM | 36.20 | 7.4% | 35.6% | 178.0 | 44.0% |
| R1 | 24 | G3b_B4_Fair | 36.10 | 13.2% | 13.2% | 176.1 | 74.8% |
| R1_Mix | 19 | G1_Classic | 37.10 | 15.6% | 15.6% | 175.8 | 71.2% |
| R1_Mix | 19 | G2_StrongB0 | 50.00 | 72.0% | 72.0% | 157.1 | 26.9% |
| R1_Mix | 19 | G3_FullHJ_SGM | 43.30 | 16.0% | 66.1% | 175.2 | 32.4% |
| R1_Mix | 19 | G3b_B4_Fair | 50.00 | 70.0% | 70.0% | 157.6 | 27.3% |
| R1_Mix | 20 | G1_Classic | 39.00 | 16.4% | 16.4% | 175.3 | 68.4% |
| R1_Mix | 20 | G2_StrongB0 | 50.00 | 74.6% | 74.6% | 156.1 | 25.6% |
| R1_Mix | 20 | G3_FullHJ_SGM | 45.00 | 16.6% | 67.6% | 174.7 | 31.2% |
| R1_Mix | 20 | G3b_B4_Fair | 50.00 | 75.4% | 75.4% | 156.6 | 25.9% |
| R3_Cal | 20 | G1_Classic | 19.20 | 10.3% | 10.3% | 178.2 | 81.5% |
| R3_Cal | 20 | G2_StrongB0 | 23.70 | 16.6% | 16.6% | 176.2 | 76.6% |
| R3_Cal | 20 | G3_FullHJ_SGM | 28.90 | 13.7% | 68.3% | 176.7 | 33.2% |
| R3_Cal | 20 | G3b_B4_Fair | 24.00 | 16.3% | 16.3% | 176.3 | 76.7% |
| R5_Cal | 20 | G1_Classic | 20.50 | 5.8% | 7.2% | 178.2 | 79.6% |
| R5_Cal | 20 | G2_StrongB0 | 26.10 | 10.0% | 10.6% | 177.4 | 75.6% |
| R5_Cal | 20 | G3_FullHJ_SGM | 29.30 | 13.3% | 62.8% | 176.2 | 32.0% |
| R5_Cal | 20 | G3b_B4_Fair | 25.20 | 10.0% | 10.8% | 177.3 | 72.9% |

Exact paired Wilcoxon with Holm found 0 significant endpoints across 84 contrasts.

The R1 fleet intervention changes vehicle composition and berth occupancy together. Reservation-wait share measures congestion along that intervention. Individual effects of class mix and berth placement would require separate controlled interventions.

| Group | AGVs from 19 | Changed classes | Occupied berth Δ | Reservation wait share Δ | Arrival compliance Δ |
| --- | --- | --- | --- | --- | --- |
| G1_Classic | 20 | Flex_Medium_AGV +1 | 1.00 | -2.24% | +2.00% |
| G1_Classic | 24 | Flex_Medium_AGV +1, Frame_AGV +1, Light_Flat_AGV +1, Universal_Heavy_AGV +1, Wheelset_AGV +1 | 5.00 | +16.52% | -16.20% |
| G2_StrongB0 | 20 | Flex_Medium_AGV +1 | 1.00 | -0.18% | +1.20% |
| G2_StrongB0 | 24 | Flex_Medium_AGV +1, Frame_AGV +1, Light_Flat_AGV +1, Universal_Heavy_AGV +1, Wheelset_AGV +1 | 5.00 | +55.22% | -83.80% |
| G3_FullHJ_SGM | 20 | Flex_Medium_AGV +1 | 1.00 | -0.84% | -0.20% |
| G3_FullHJ_SGM | 24 | Flex_Medium_AGV +1, Frame_AGV +1, Light_Flat_AGV +1, Universal_Heavy_AGV +1, Wheelset_AGV +1 | 5.00 | +11.78% | -14.80% |
| G3b_B4_Fair | 20 | Flex_Medium_AGV +1 | 1.00 | +1.01% | -2.60% |
| G3b_B4_Fair | 24 | Flex_Medium_AGV +1, Frame_AGV +1, Light_Flat_AGV +1, Universal_Heavy_AGV +1, Wheelset_AGV +1 | 5.00 | +51.43% | -86.40% |

## WP4-B native 100-AGV concurrency

| Map | Arm | Nmax | Tier 1 / 2 / 3 passed | Deliveries mean | Traveling peak / mean | Busy peak | Kit JPH | Starvation ratio |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Workshop-F | B0 | 116 | 5/5 / 5/5 / 5/5 | 169.80 | 27 / 15.72 | 100 | 88.00 | 2.67 |
| Workshop-F | B4_Fair | 116 | 5/5 / 5/5 / 5/5 | 177.80 | 25 / 16.67 | 100 | 108.80 | 2.07 |
| MAP01_v2 | B0 | 130 | 5/5 / 5/5 / 5/5 | 84.60 | 14 / 8.00 | 100 | 3.20 | 12600000008.60 |
| MAP01_v2 | B4_Fair | 130 | 5/5 / 5/5 / 5/5 | 84.80 | 13 / 7.86 | 100 | 44.80 | 2.75 |
| Workshop-E | B0 | 109 | 5/5 / 5/5 / 5/5 | 75.20 | 12 / 6.66 | 100 | 1.60 | 15600000003.80 |
| Workshop-E | B4_Fair | 109 | 5/5 / 5/5 / 5/5 | 77.20 | 11 / 6.36 | 100 | 43.20 | 2.51 |

### 200-AGV synthetic software scale probe

`SOFTWARE_SCALE_PROBE_SYNTHETIC_HIGH_CAP` used 200 AGVs and authored capacity 220 for 1800 simulated seconds. It delivered 62 jobs in 2.936 wall seconds (21.11 deliveries per wall second). Guarded assignment planning latency was 0.993 ms p50 and 2.373 ms p95 over 259 samples.

## WP4-D cross-topology post-freeze blind results

| Map | Custody | Horizon s | Condition | Arm | Seeds | Kit JPH | Deliveries | Starvation ratio | Guarded nav steps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAP01_v2 | built-in | 14400 | steady | A0_B4_Fair | 14 | 51.71 | 276.93 | 1.64 | — |
| MAP01_v2 | built-in | 14400 | steady | Always_B0 | 14 | 47.43 | 274.79 | 1.81 | — |
| MAP01_v2 | built-in | 14400 | steady | B4_v211 | 14 | 40.00 | 286.00 | 2.35 | — |
| MAP01_v2 | built-in | 14400 | steady | Frozen_Selector | 14 | 51.71 | 276.93 | 1.64 | — |
| MAP01_v2 | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 54.00 | 285.79 | 1.60 | — |
| MAP01_v2 | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 51.71 | 276.93 | 1.64 | — |
| MAP01_v2 | built-in | 14400 | steady | matched_authority_B0 | 14 | 47.43 | 274.79 | 1.81 | — |
| Workshop-B | built-in | 14400 | steady | A0_B4_Fair | 14 | 29.71 | 164.71 | 1.65 | — |
| Workshop-B | built-in | 14400 | steady | Always_B0 | 14 | 26.14 | 157.86 | 1.86 | — |
| Workshop-B | built-in | 14400 | steady | B4_v211 | 14 | 24.29 | 210.86 | 3.42 | — |
| Workshop-B | built-in | 14400 | steady | Frozen_Selector | 14 | 29.71 | 164.71 | 1.65 | — |
| Workshop-B | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 29.71 | 164.71 | 1.65 | — |
| Workshop-B | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 29.71 | 164.71 | 1.65 | — |
| Workshop-B | built-in | 14400 | steady | matched_authority_B0 | 14 | 26.14 | 157.86 | 1.86 | — |
| Workshop-E | built-in | 3600 | corridor_blockage_vehicle_delay | Always_B0 | 2 | 40.00 | 64.50 | 2.20 | — |
| Workshop-E | built-in | 3600 | corridor_blockage_vehicle_delay | Frozen_Selector | 2 | 44.00 | 65.50 | 2.02 | — |
| Workshop-E | built-in | 3600 | rush_order_insertion | Always_B0 | 2 | 40.00 | 68.50 | 2.30 | — |
| Workshop-E | built-in | 3600 | rush_order_insertion | Frozen_Selector | 2 | 44.00 | 66.00 | 1.93 | — |
| Workshop-E | built-in | 14400 | steady | A0_B4_Fair | 14 | 48.43 | 248.43 | 1.49 | — |
| Workshop-E | built-in | 14400 | steady | Always_B0 | 14 | 45.14 | 245.86 | 1.63 | — |
| Workshop-E | built-in | 14400 | steady | B4_v211 | 14 | 36.14 | 266.00 | 2.41 | — |
| Workshop-E | built-in | 14400 | steady | Frozen_Selector | 14 | 48.43 | 248.43 | 1.49 | — |
| Workshop-E | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 48.43 | 248.43 | 1.49 | — |
| Workshop-E | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 48.43 | 248.43 | 1.49 | — |
| Workshop-E | built-in | 14400 | steady | matched_authority_B0 | 14 | 45.14 | 245.86 | 1.63 | — |
| Workshop-F | built-in | 14400 | steady | A0_B4_Fair | 14 | 95.43 | 505.21 | 1.48 | — |
| Workshop-F | built-in | 14400 | steady | Always_B0 | 14 | 84.86 | 475.79 | 1.65 | — |
| Workshop-F | built-in | 14400 | steady | B4_v211 | 14 | 80.86 | 603.14 | 2.63 | — |
| Workshop-F | built-in | 14400 | steady | Frozen_Selector | 14 | 95.43 | 505.21 | 1.48 | — |
| Workshop-F | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 98.14 | 508.00 | 1.50 | — |
| Workshop-F | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 95.43 | 505.21 | 1.48 | — |
| Workshop-F | built-in | 14400 | steady | matched_authority_B0 | 14 | 84.86 | 475.79 | 1.65 | — |
| railway01 | built-in | 14400 | steady | A0_B4_Fair | 14 | 12.36 | 70.86 | 1.87 | — |
| railway01 | built-in | 14400 | steady | Always_B0 | 14 | 0.00 | 97.00 | 49000000000.00 | — |
| railway01 | built-in | 14400 | steady | B4_v211 | 14 | 12.00 | 72.00 | 2.00 | — |
| railway01 | built-in | 14400 | steady | Frozen_Selector | 14 | 12.36 | 70.86 | 1.87 | — |
| railway01 | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 12.36 | 70.86 | 1.87 | — |
| railway01 | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 12.36 | 70.86 | 1.87 | — |
| railway01 | built-in | 14400 | steady | matched_authority_B0 | 14 | 0.00 | 97.00 | 49000000000.00 | — |
| railway02 | built-in | 14400 | steady | Always_B0 | 14 | — | — | — | 791.00 |
| railway02 | built-in | 14400 | steady | Frozen_Selector | 14 | — | — | — | 791.00 |
| railway03_slp | built-in | 3600 | corridor_blockage_vehicle_delay | Always_B0 | 2 | 0.00 | 18.00 | 5000000000.00 | — |
| railway03_slp | built-in | 3600 | corridor_blockage_vehicle_delay | Frozen_Selector | 2 | 8.00 | 16.50 | 3.00 | — |
| railway03_slp | built-in | 3600 | rush_order_insertion | Always_B0 | 2 | 0.00 | 18.00 | 5000000000.00 | — |
| railway03_slp | built-in | 3600 | rush_order_insertion | Frozen_Selector | 2 | 8.00 | 17.00 | 3.00 | — |
| railway03_slp | built-in | 14400 | steady | A0_B4_Fair | 14 | 9.57 | 67.57 | 2.41 | — |
| railway03_slp | built-in | 14400 | steady | Always_B0 | 14 | 8.43 | 70.43 | 3.30 | — |
| railway03_slp | built-in | 14400 | steady | B4_v211 | 14 | 6.00 | 70.07 | 3.79 | — |
| railway03_slp | built-in | 14400 | steady | Frozen_Selector | 14 | 9.57 | 67.57 | 2.41 | — |
| railway03_slp | built-in | 14400 | steady | Ungated_A1_v1 | 14 | 9.57 | 67.57 | 2.41 | — |
| railway03_slp | built-in | 14400 | steady | Ungated_A1_v2 | 14 | 9.57 | 67.57 | 2.41 | — |
| railway03_slp | built-in | 14400 | steady | matched_authority_B0 | 14 | 8.43 | 70.43 | 3.30 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 3600 | corridor_blockage_vehicle_delay | Always_B0 | 2 | 16.00 | 25.00 | 2.00 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 3600 | corridor_blockage_vehicle_delay | Frozen_Selector | 2 | 20.00 | 24.00 | 1.67 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 3600 | rush_order_insertion | Always_B0 | 2 | 16.00 | 25.00 | 2.00 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 3600 | rush_order_insertion | Frozen_Selector | 2 | 20.00 | 24.00 | 1.67 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | A0_B4_Fair | 14 | 22.86 | 98.71 | 1.20 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | Always_B0 | 14 | 20.00 | 99.00 | 1.50 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | B4_v211 | 14 | 20.00 | 102.29 | 1.71 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | Frozen_Selector | 14 | 22.86 | 98.71 | 1.20 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | Ungated_A1_v1 | 14 | 22.86 | 98.71 | 1.20 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | Ungated_A1_v2 | 14 | 22.86 | 98.71 | 1.20 | — |
| unseen_asymmetric_spine | post-freeze MV3 | 14400 | steady | matched_authority_B0 | 14 | 20.00 | 99.00 | 1.50 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | A0_B4_Fair | 14 | 40.79 | 164.86 | 1.02 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | Always_B0 | 14 | 40.07 | 164.21 | 1.05 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | B4_v211 | 14 | 39.43 | 161.93 | 1.05 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | Frozen_Selector | 14 | 40.79 | 164.86 | 1.02 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | Ungated_A1_v1 | 14 | 32.71 | 131.93 | 1.02 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | Ungated_A1_v2 | 14 | 28.86 | 117.43 | 1.03 | — |
| unseen_cross_junction_yard | post-freeze MV3 | 14400 | steady | matched_authority_B0 | 14 | 40.07 | 164.21 | 1.05 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | A0_B4_Fair | 14 | 72.21 | 294.86 | 1.05 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | Always_B0 | 14 | 71.25 | 302.21 | 1.13 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | B4_v211 | 14 | 93.75 | 469.00 | 1.58 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | Frozen_Selector | 14 | 112.07 | 457.36 | 1.04 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | Ungated_A1_v1 | 14 | 80.89 | 332.86 | 1.08 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | Ungated_A1_v2 | 14 | 112.18 | 456.36 | 1.04 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | matched_authority_B0 | 14 | 110.04 | 466.07 | 1.10 | — |
| unseen_twin_loop_depot | post-freeze MV3 | 14400 | steady | matched_dispatch_A0 | 14 | 72.21 | 294.86 | 1.05 | — |

### Executable falsification verdicts

| Rule | Verdict | Eligible maps | Comparison outcomes |
| --- | --- | --- | --- |
| F1_MULTI_LOOP_OPPOSING | SUPPORTED | 1 | SUPPORTED 1 |
| F2_JUNCTION_OR_TREE_NO_A1 | SUPPORTED | 3 | SUPPORTED 6 |
| F3_MULTI_OD_FAIR_DISPATCH | REJECTED | 9 | REJECTED 8, SUPPORTED 10 |

| Rule | Map | Arm | Reference | Pairs | Verdict | Rejection or missing evidence |
| --- | --- | --- | --- | --- | --- | --- |
| F1_MULTI_LOOP_OPPOSING | unseen_twin_loop_depot | Frozen_Selector | matched_dispatch_A0 | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | railway03_slp | Ungated_A1_v1 | Frozen_Selector | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | railway03_slp | Ungated_A1_v2 | Frozen_Selector | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | unseen_asymmetric_spine | Ungated_A1_v1 | Frozen_Selector | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | unseen_asymmetric_spine | Ungated_A1_v2 | Frozen_Selector | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | unseen_cross_junction_yard | Ungated_A1_v1 | Frozen_Selector | 14 | SUPPORTED | — |
| F2_JUNCTION_OR_TREE_NO_A1 | unseen_cross_junction_yard | Ungated_A1_v2 | Frozen_Selector | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | MAP01_v2 | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | MAP01_v2 | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-B | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-B | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-E | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-E | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-F | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | Workshop-F | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | railway01 | B4_Fair | B0 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | railway01 | B4_Fair | B4_v211 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | railway03_slp | B4_Fair | B0 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | railway03_slp | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_asymmetric_spine | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_asymmetric_spine | B4_Fair | B4_v211 | 14 | REJECTED | raw_delivery_noninferiority_failure |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_cross_junction_yard | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_cross_junction_yard | B4_Fair | B4_v211 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_twin_loop_depot | B4_Fair | B0 | 14 | SUPPORTED | — |
| F3_MULTI_OD_FAIR_DISPATCH | unseen_twin_loop_depot | B4_Fair | B4_v211 | 14 | SUPPORTED | — |
