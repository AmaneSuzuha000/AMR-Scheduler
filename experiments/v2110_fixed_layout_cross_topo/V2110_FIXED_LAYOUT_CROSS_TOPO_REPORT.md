# v2.11.0 fixed-layout cross-topology study

The blind panel contains 952 runs. The frozen platform was `win32/AMD64`. P4 and P5 provide diagnostic and development evidence. P7 provides the paired confirmation.

## Evidence checklist

| Item | Status | Evidence |
| --- | --- | --- |
| 1. Frozen protocol and source custody | Verified | Canonical protocol SHA-256 `7862e4f4f4365e4a98b2d7b1a14b0311fea253e4e51d0098cb2214b04c5ab8d5` |
| 2. Paired blind coverage | Verified | 952 validated runs and 14 seeds |
| 3. Post-freeze unseen maps | Present | unseen_comb_yard, unseen_u_depot |
| 4. Authored railway maturity | Verified | MV5 physical runtime, MV3 fleet traffic, MV2 navigation with parking gap |
| 5. Native planar CBF | Verified | 2519325 native evaluations |
| 6. Safety and commitment | Verified | collisions = 0, deadlocks = 0, cbf_violations = 0, commitment_violations = 0, capability_violations = 0, exclusive_violations = 0 |
| 7. A1 restrictions and phases | Measured | 3 oriented maps and 7 phase-overlay maps |
| 8. Capacity envelope | Verified | Every applicable complete-batch observation satisfies U1 ≥ U2 ≥ L2 |
| 9. Contractual fleet sizing | Dev evidence | R1 uses 50 wagons and the 95% and 100% 3-hour thresholds |
| 10. Observed disturbance recovery | Measured | 252 disturbed runs with zero recorded violations |
| 11. Confirmatory improvement | Unconfirmed | 0 positive Holm-significant registered throughput contrasts |

## P4 capacity diagnostic

| Map | Maturity | Fleet | Planner | Seed | U1 jobs/h | U2 jobs/h | L1 jobs/h | L2 jobs/h | Gap g | Unreachable ODs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| railway01 | MV3 | 2 | T0_contiguous | 10021 | 423.529 | 43.2432 | 4 | 4 | 0.9075 | 0 |
| railway03_slp | MV5 | 20 | T3_ea_cpsipp | 10023 | 137.143 | 137.143 | 16 | 16 | 0.883333 | 0 |
| MAP01_v2 | MV4 | 20 | T3_ea_cpsipp | 10021 | 266.667 | 266.667 | 56 | 56 | 0.79 | 0 |
| MAP01_v2 | MV4 | 100 | T3_ea_cpsipp | 10022 | 266.667 | 266.667 | 48 | 48 | 0.82 | 0 |
| Workshop-B | MV4 | 20 | T3_ea_cpsipp | 10022 | 274.286 | 274.286 | 32 | 32 | 0.883333 | 0 |
| Workshop-E | MV4 | 20 | T3_ea_cpsipp | 10022 | 405.634 | 370.815 | 56 | 56 | 0.848981 | 0 |
| Workshop-E | MV4 | 100 | T3_ea_cpsipp | 10022 | 405.634 | 370.815 | 48 | 48 | 0.870556 | 0 |
| Workshop-F | MV4 | 20 | T3_ea_cpsipp | 10021 | 12643.9 | 476.427 | 104 | 104 | 0.781708 | 0 |
| Workshop-F | MV4 | 100 | T3_ea_cpsipp | 10022 | 12643.9 | 1097.14 | 120 | 120 | 0.890625 | 0 |
| ring | MV2 | 4 | T0_contiguous | 10021 | 900 | 213.861 | 24 | 24 | 0.887778 | 0 |
| grid | MV2 | 4 | T0_contiguous | 10021 | 900 | 514.286 | 52 | 52 | 0.898889 | 0 |
| hub | MV2 | 4 | T0_contiguous | 10021 | 327.273 | 240 | 24 | 24 | 0.9 | 0 |

railway02 uses `MV2_NAVIGATION_DIAGNOSTIC` with one navigating vehicle and zero resident berths. No authored resident fleet parking. Static U1 and U2 are 259.46 and 16.24 jobs/h, respectively.

## P5 development ablation

| Map | Maturity | Workload | Disturbance | Authority | Arm | Fleet | Runs | Deliveries or wagons | U1 jobs/h | U2 jobs/h | L1 jobs/h | L2 jobs/h | Gap g | Unreachable ODs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAP01_v2 | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 3 | 71 | 266.667 | 266.667 | 26.6667 | 26.6667 | 0.9 | 0 |
| MAP01_v2 | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 3 | 69 | 266.667 | 266.667 | 29.3333 | 29.3333 | 0.89 | 0 |
| MAP01_v2 | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 3 | 75.3333 | 266.667 | 266.667 | 24 | 24 | 0.91 | 0 |
| MAP01_v2 | MV4 | saturated | rush_order_insertion | A0 | B0 | 20 | 3 | 70.6667 | 266.667 | 266.667 | 32 | 26.6667 | 0.9 | 0 |
| MAP01_v2 | MV4 | saturated | rush_order_insertion | A0 | B3 | 20 | 3 | 70 | 266.667 | 266.667 | 32 | 29.3333 | 0.89 | 0 |
| MAP01_v2 | MV4 | saturated | rush_order_insertion | A0 | B4 | 20 | 3 | 77 | 266.667 | 266.667 | 32 | 16 | 0.94 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B0 | 20 | 3 | 71 | 266.667 | 266.667 | 32 | 32 | 0.88 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B1 | 20 | 3 | 68.6667 | 266.667 | 266.667 | 32 | 29.3333 | 0.89 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B2 | 20 | 3 | 71 | 266.667 | 266.667 | 32 | 32 | 0.88 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B3 | 20 | 3 | 68.6667 | 266.667 | 266.667 | 32 | 29.3333 | 0.89 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B4 | 20 | 3 | 74 | 266.667 | 266.667 | 32 | 8 | 0.97 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A1 | B0 | 20 | 3 | 66 | 266.667 | 266.667 | 29.3333 | 24 | 0.91 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A1 | B3 | 20 | 3 | 65.6667 | 266.667 | 266.667 | 29.3333 | 29.3333 | 0.89 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B0 | 20 | 3 | 47.3333 | 274.286 | 274.286 | 13.3333 | 10.6667 | 0.961111 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B1 | 20 | 3 | 47.6667 | 274.286 | 274.286 | 13.3333 | 13.3333 | 0.951389 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B2 | 20 | 3 | 47.3333 | 274.286 | 274.286 | 13.3333 | 13.3333 | 0.951389 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B3 | 20 | 3 | 47.6667 | 274.286 | 274.286 | 13.3333 | 13.3333 | 0.951389 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B4 | 20 | 3 | 64.3333 | 274.286 | 274.286 | 13.3333 | 0 | 1 | 0 |
| Workshop-B | MV4 | saturated | steady | A1 | B0 | 20 | 3 | 47.3333 | 274.286 | 274.286 | 13.3333 | 10.6667 | 0.961111 | 0 |
| Workshop-B | MV4 | saturated | steady | A1 | B3 | 20 | 3 | 47.6667 | 274.286 | 274.286 | 13.3333 | 13.3333 | 0.951389 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 3 | 64.3333 | 405.634 | 370.815 | 34.6667 | 34.6667 | 0.906512 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 3 | 64.3333 | 405.634 | 370.815 | 37.3333 | 37.3333 | 0.899321 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 3 | 77.3333 | 405.634 | 370.815 | 8 | 8 | 0.978426 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B0 | 20 | 3 | 63 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B3 | 20 | 3 | 63.6667 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B4 | 20 | 3 | 79 | 405.634 | 370.815 | 32 | 8 | 0.978426 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B0 | 20 | 3 | 63.3333 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B1 | 20 | 3 | 63.6667 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B2 | 20 | 3 | 63.3333 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B3 | 20 | 3 | 63.6667 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B4 | 20 | 3 | 75 | 405.634 | 370.815 | 32 | 8 | 0.978426 | 0 |
| Workshop-E | MV4 | saturated | steady | A1 | B0 | 20 | 3 | 63.3333 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A1 | B3 | 20 | 3 | 63.6667 | 405.634 | 370.815 | 32 | 32 | 0.913704 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B0 | 20 | 3 | 124.333 | 12643.9 | 476.427 | 69.3333 | 69.3333 | 0.854472 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B1 | 20 | 3 | 127.333 | 12643.9 | 476.427 | 69.3333 | 64 | 0.865667 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B2 | 20 | 3 | 121.667 | 12643.9 | 476.427 | 69.3333 | 61.3333 | 0.871264 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B3 | 20 | 3 | 127.333 | 12643.9 | 476.427 | 69.3333 | 64 | 0.865667 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B4 | 20 | 3 | 161 | 12643.9 | 476.427 | 69.3333 | 53.3333 | 0.888056 | 0 |
| Workshop-F | MV4 | saturated | steady | A1 | B0 | 20 | 3 | 117 | 12643.9 | 476.427 | 88 | 72 | 0.848875 | 0 |
| Workshop-F | MV4 | saturated | steady | A1 | B3 | 20 | 3 | 129.667 | 12643.9 | 476.427 | 88 | 88 | 0.815292 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B0 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B1 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B2 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B3 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B4 | 2 | 3 | 19 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A1 | B0 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A1 | B3 | 2 | 3 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway02 | MV2 | navigation | steady | A0 | B0 | 0 | 3 | 8.66667 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A0 | B0 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A0 | B1 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A0 | B2 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A0 | B3 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A0 | B4 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A1 | B0 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | R1 | steady | A1 | B3 | 20 | 3 | 50 | — | — | — | — | — | — |
| railway03_slp | MV5 | saturated | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 3 | 17.3333 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | rush_order_insertion | A0 | B0 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | rush_order_insertion | A0 | B3 | 20 | 3 | 17.3333 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | rush_order_insertion | A0 | B4 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B0 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B1 | 20 | 3 | 17 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B2 | 20 | 3 | 17 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B3 | 20 | 3 | 17.3333 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B4 | 20 | 3 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A1 | B0 | 20 | 3 | 16 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A1 | B3 | 20 | 3 | 17.3333 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |

## P5 fleet sizing

R1 requires all 50 offered wagons to finish during the shift and the stated arrival-to-completion compliance in every development seed. Saturated peaks maximize complete-batch L2 over the measured grid and adjacent refinement with total deliveries as the first tie-break.

| Map | Nmax | Arm | N* at 0.95 | N* at 1.00 | Observed Npeak | L2 at 20 | L2 at 100 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| railway03_slp | 24 | B0 | 19 | 19 | — | — | — |
| railway03_slp | 24 | B3 | 19 | 20 | — | — | — |
| MAP01_v2 | 130 | B0 | — | — | 22 | 32 | 5.33333 |
| MAP01_v2 | 130 | B3 | — | — | 18 | 29.3333 | 2.66667 |
| Workshop-B | 43 | B0 | — | — | 12 | 10.6667 | — |
| Workshop-B | 43 | B3 | — | — | 12 | 13.3333 | — |
| Workshop-E | 109 | B0 | — | — | 15 | 32 | 0 |
| Workshop-E | 109 | B3 | — | — | 15 | 32 | 2.66667 |
| Workshop-F | 116 | B0 | — | — | 51 | 69.3333 | 80 |
| Workshop-F | 116 | B3 | — | — | 73 | 64 | 74.6667 |

## P7 cell results

Capacity applies to complete OD batches closed within the saturated observation window. Production columns report completed wagons. MV2 columns report completed guarded navigation requests. Gap g is (U2 − L2) / U2.

| Map | Maturity | Workload | Disturbance | Authority | Arm | Fleet | Runs | Deliveries or wagons | U1 jobs/h | U2 jobs/h | L1 jobs/h | L2 jobs/h | Gap g | Unreachable ODs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAP01_v2 | MV4 | saturated | steady | A0 | B0 | 20 | 14 | 69.2857 | 266.667 | 266.667 | 30.2857 | 29.7143 | 0.888571 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A0 | B3 | 20 | 14 | 70.2857 | 266.667 | 266.667 | 30.2857 | 28.5714 | 0.892857 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A1 | B0 | 20 | 14 | 69.5 | 266.667 | 266.667 | 29.7143 | 29.1429 | 0.890714 | 0 |
| MAP01_v2 | MV4 | saturated | steady | A1 | B3 | 20 | 14 | 66.5714 | 266.667 | 266.667 | 29.7143 | 26.2857 | 0.901429 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B0 | 20 | 14 | 47.5 | 274.286 | 274.286 | 11.4286 | 11.4286 | 0.958333 | 0 |
| Workshop-B | MV4 | saturated | steady | A0 | B3 | 20 | 14 | 47.7143 | 274.286 | 274.286 | 11.4286 | 10.8571 | 0.960417 | 0 |
| Workshop-B | MV4 | saturated | steady | A1 | B0 | 20 | 14 | 47.5 | 274.286 | 274.286 | 11.4286 | 11.4286 | 0.958333 | 0 |
| Workshop-B | MV4 | saturated | steady | A1 | B3 | 20 | 14 | 47.7143 | 274.286 | 274.286 | 11.4286 | 10.8571 | 0.960417 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 14 | 64.3571 | 405.634 | 370.815 | 31.4286 | 30.8571 | 0.916786 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 14 | 64.2143 | 405.634 | 370.815 | 32 | 31.4286 | 0.915245 | 0 |
| Workshop-E | MV4 | saturated | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 14 | 76.9286 | 405.634 | 370.815 | 10.8571 | 10.8571 | 0.970721 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B0 | 20 | 14 | 64.3571 | 405.634 | 370.815 | 33.1429 | 32.5714 | 0.912163 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B3 | 20 | 14 | 65 | 405.634 | 370.815 | 33.1429 | 31.4286 | 0.915245 | 0 |
| Workshop-E | MV4 | saturated | rush_order_insertion | A0 | B4 | 20 | 14 | 77.3571 | 405.634 | 370.815 | 33.1429 | 8 | 0.978426 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B0 | 20 | 14 | 64.3571 | 405.634 | 370.815 | 33.1429 | 32.5714 | 0.912163 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B1 | 20 | 14 | 65.0714 | 405.634 | 370.815 | 33.1429 | 31.4286 | 0.915245 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B2 | 20 | 14 | 64.3571 | 405.634 | 370.815 | 33.1429 | 32 | 0.913704 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B3 | 20 | 14 | 65.0714 | 405.634 | 370.815 | 33.1429 | 31.4286 | 0.915245 | 0 |
| Workshop-E | MV4 | saturated | steady | A0 | B4 | 20 | 14 | 76.7857 | 405.634 | 370.815 | 33.1429 | 9.14286 | 0.975344 | 0 |
| Workshop-E | MV4 | saturated | steady | A1 | B0 | 20 | 14 | 64.3571 | 405.634 | 370.815 | 33.1429 | 32.5714 | 0.912163 | 0 |
| Workshop-E | MV4 | saturated | steady | A1 | B3 | 20 | 14 | 65.0714 | 405.634 | 370.815 | 33.1429 | 31.4286 | 0.915245 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B0 | 20 | 14 | 122.429 | 12643.9 | 476.427 | 70.2857 | 65.1429 | 0.863268 | 0 |
| Workshop-F | MV4 | saturated | steady | A0 | B3 | 20 | 14 | 127.5 | 12643.9 | 476.427 | 70.2857 | 66.2857 | 0.860869 | 0 |
| Workshop-F | MV4 | saturated | steady | A1 | B0 | 20 | 14 | 121.429 | 12643.9 | 476.427 | 75.4286 | 72.5714 | 0.847676 | 0 |
| Workshop-F | MV4 | saturated | steady | A1 | B3 | 20 | 14 | 124.857 | 12643.9 | 476.427 | 75.4286 | 72.5714 | 0.847676 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B0 | 2 | 14 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B2 | 2 | 14 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A0 | B3 | 2 | 14 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway01 | MV3 | saturated | steady | A1 | B3 | 2 | 14 | 23 | 423.529 | 43.2432 | 0 | 0 | 1 | 0 |
| railway02 | MV2 | navigation | steady | A0 | B0 | 0 | 14 | 8.21429 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 14 | 24 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 14 | 23.9286 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 14 | 24.0714 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | rush_order_insertion | A0 | B0 | 20 | 14 | 24.0714 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | rush_order_insertion | A0 | B3 | 20 | 14 | 23.2143 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | rush_order_insertion | A0 | B4 | 20 | 14 | 23.5 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | steady | A0 | B0 | 20 | 14 | 24.7857 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | steady | A0 | B3 | 20 | 14 | 24.5 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | steady | A1 | B0 | 20 | 14 | 23.6429 | — | — | — | — | — | — |
| railway03_slp | MV5 | R3_Cal | steady | A1 | B3 | 20 | 14 | 24.5 | — | — | — | — | — | — |
| railway03_slp | MV5 | R5_Cal | steady | A0 | B0 | 20 | 14 | 26.2857 | — | — | — | — | — | — |
| railway03_slp | MV5 | R5_Cal | steady | A0 | B3 | 20 | 14 | 26.8571 | — | — | — | — | — | — |
| railway03_slp | MV5 | R5_Cal | steady | A1 | B0 | 20 | 14 | 28.5 | — | — | — | — | — | — |
| railway03_slp | MV5 | R5_Cal | steady | A1 | B3 | 20 | 14 | 26.8571 | — | — | — | — | — | — |
| railway03_slp | MV5 | saturated | steady | A0 | B0 | 20 | 14 | 17.5 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B1 | 20 | 14 | 16.7857 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B2 | 20 | 14 | 17.1429 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B3 | 20 | 14 | 17.5 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A0 | B4 | 20 | 14 | 18 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A1 | B0 | 20 | 14 | 16 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| railway03_slp | MV5 | saturated | steady | A1 | B3 | 20 | 14 | 17.5 | 137.143 | 137.143 | 0 | 0 | 1 | 0 |
| unseen_comb_yard | MV3 | saturated | corridor_blockage_vehicle_delay | A0 | B0 | 20 | 14 | 26.3571 | 245.455 | 154.286 | 18 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | corridor_blockage_vehicle_delay | A0 | B3 | 20 | 14 | 26.7143 | 245.455 | 154.286 | 21.8571 | 21.8571 | 0.858333 | 0 |
| unseen_comb_yard | MV3 | saturated | corridor_blockage_vehicle_delay | A0 | B4 | 20 | 14 | 31 | 245.455 | 154.286 | 18 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | rush_order_insertion | A0 | B0 | 20 | 14 | 26.3571 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | rush_order_insertion | A0 | B3 | 20 | 14 | 26.7857 | 245.455 | 154.286 | 21.8571 | 21.8571 | 0.858333 | 0 |
| unseen_comb_yard | MV3 | saturated | rush_order_insertion | A0 | B4 | 20 | 14 | 31 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A0 | B0 | 20 | 14 | 26.3571 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A0 | B1 | 20 | 14 | 26.7857 | 245.455 | 154.286 | 21.8571 | 21.8571 | 0.858333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A0 | B2 | 20 | 14 | 26.3571 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A0 | B3 | 20 | 14 | 26.7857 | 245.455 | 154.286 | 21.8571 | 21.8571 | 0.858333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A0 | B4 | 20 | 14 | 30 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A1 | B0 | 20 | 14 | 26.3571 | 245.455 | 154.286 | 21.8571 | 18 | 0.883333 | 0 |
| unseen_comb_yard | MV3 | saturated | steady | A1 | B3 | 20 | 14 | 26.7857 | 245.455 | 154.286 | 21.8571 | 21.8571 | 0.858333 | 0 |
| unseen_u_depot | MV3 | saturated | steady | A0 | B0 | 20 | 14 | 49 | 216 | 216 | 24 | 24 | 0.888889 | 0 |
| unseen_u_depot | MV3 | saturated | steady | A0 | B3 | 20 | 14 | 49 | 216 | 216 | 24 | 24 | 0.888889 | 0 |
| unseen_u_depot | MV3 | saturated | steady | A1 | B0 | 20 | 14 | 38 | 216 | 216 | 24 | 24 | 0.888889 | 0 |
| unseen_u_depot | MV3 | saturated | steady | A1 | B3 | 20 | 14 | 38 | 216 | 216 | 24 | 24 | 0.888889 | 0 |

## P7 per-map exact paired tests

Tests use two-sided exact signed ranks on the paired seeds. Holm adjustment covers all registered endpoints and contrasts, including the authority-by-algorithm interaction. An undefined cohort contributes no pair.

| Map | Workload | Disturbance | Contrast | Endpoint | Pairs | Mean delta | Exact p | Global Holm p | Primary Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| MAP01_v2 | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | 1 |
| MAP01_v2 | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 1 | 0.206055 | 1 | — |
| MAP01_v2 | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | -72.4286 | 0.625732 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | -0.571429 | 1 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | 0.214286 | 0.810547 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | -1575.71 | 0.00012207 | 0.0384521 | — |
| MAP01_v2 | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | -3.42857 | 0.0703125 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | -2.71429 | 0.00683594 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | -508.429 | 0.216309 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | -2.85714 | 0.1875 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | -2.92857 | 0.0195312 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | 1067.29 | 0.0784912 | 1 | — |
| MAP01_v2 | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | -2.28571 | 0.21875 | 1 | 1 |
| MAP01_v2 | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | -3.71429 | 0.000854492 | 0.233276 | — |
| MAP01_v2 | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | -436 | 0.118896 | 1 | — |
| MAP01_v2 | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | -1.71429 | 0.53125 | 1 | — |
| MAP01_v2 | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | -3.92857 | 0.00439453 | 1 | — |
| MAP01_v2 | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | 1139.71 | 0.00317383 | 0.844238 | — |
| Workshop-B | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | -0.571429 | 1 | 1 | 1 |
| Workshop-B | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0.214286 | 0.671875 | 1 | — |
| Workshop-B | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | -22.2143 | 0.719727 | 1 | — |
| Workshop-B | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | -0.571429 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 0.214286 | 0.671875 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | -22.2143 | 0.719727 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | -0.571429 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 0.214286 | 0.671875 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | -22.2143 | 0.719727 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| Workshop-B | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-B | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | bounds.l2 | 14 | 0.571429 | 1 | 1 | 1 |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | completed_transports | 14 | -0.142857 | 0.946777 | 1 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | reservation_wait_s | 14 | 110.714 | 0.6698 | 1 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | bounds.l2 | 14 | -20 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | completed_transports | 14 | 12.5714 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | reservation_wait_s | 14 | -679.071 | 0.0134277 | 1 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | bounds.l2 | 14 | -20.5714 | 0.00012207 | 0.0384521 | 0.00415039 |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | completed_transports | 14 | 12.7143 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | reservation_wait_s | 14 | -789.786 | 0.0012207 | 0.330811 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B3-A0_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | 1 |
| Workshop-E | saturated | rush_order_insertion | A0_B3-A0_B0 | completed_transports | 14 | 0.642857 | 0.335938 | 1 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B3-A0_B0 | reservation_wait_s | 14 | 176.857 | 0.273438 | 1 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B0 | bounds.l2 | 14 | -24.5714 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B0 | completed_transports | 14 | 13 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B0 | reservation_wait_s | 14 | -330.857 | 0.0784912 | 1 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B3 | bounds.l2 | 14 | -23.4286 | 0.00012207 | 0.0384521 | 0.00415039 |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B3 | completed_transports | 14 | 12.3571 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | rush_order_insertion | A0_B4-A0_B3 | reservation_wait_s | 14 | -507.714 | 0.067627 | 1 | — |
| Workshop-E | saturated | steady | A0_B1-A0_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | — |
| Workshop-E | saturated | steady | A0_B1-A0_B0 | completed_transports | 14 | 0.714286 | 0.291504 | 1 | — |
| Workshop-E | saturated | steady | A0_B1-A0_B0 | reservation_wait_s | 14 | 143.214 | 0.375732 | 1 | — |
| Workshop-E | saturated | steady | A0_B2-A0_B0 | bounds.l2 | 14 | -0.571429 | 1 | 1 | — |
| Workshop-E | saturated | steady | A0_B2-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A0_B2-A0_B0 | reservation_wait_s | 14 | -12.7857 | 1 | 1 | — |
| Workshop-E | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | 1 |
| Workshop-E | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0.714286 | 0.291504 | 1 | — |
| Workshop-E | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | 143.214 | 0.375732 | 1 | — |
| Workshop-E | saturated | steady | A0_B4-A0_B0 | bounds.l2 | 14 | -23.4286 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | steady | A0_B4-A0_B0 | completed_transports | 14 | 12.4286 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | steady | A0_B4-A0_B0 | reservation_wait_s | 14 | 3.85714 | 0.951538 | 1 | — |
| Workshop-E | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 0.714286 | 0.291504 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | 143.214 | 0.375732 | 1 | — |
| Workshop-E | saturated | steady | A0_B4-A0_B3 | bounds.l2 | 14 | -22.2857 | 0.00012207 | 0.0384521 | 0.00415039 |
| Workshop-E | saturated | steady | A0_B4-A0_B3 | completed_transports | 14 | 11.7143 | 0.00012207 | 0.0384521 | — |
| Workshop-E | saturated | steady | A0_B4-A0_B3 | reservation_wait_s | 14 | -139.357 | 0.714844 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | -1.14286 | 0.625 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 0.714286 | 0.291504 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | 143.214 | 0.375732 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| Workshop-E | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| Workshop-E | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| Workshop-F | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | 1.14286 | 0.849609 | 1 | 1 |
| Workshop-F | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 5.07143 | 0.00952148 | 1 | — |
| Workshop-F | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | 668.286 | 0.118896 | 1 | — |
| Workshop-F | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 7.42857 | 0.0195312 | 1 | — |
| Workshop-F | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | -1 | 0.545898 | 1 | — |
| Workshop-F | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | -5829.57 | 0.00012207 | 0.0384521 | — |
| Workshop-F | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | 7.42857 | 0.00195312 | 0.525391 | — |
| Workshop-F | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 2.42857 | 0.0532227 | 1 | — |
| Workshop-F | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | -5705.79 | 0.00012207 | 0.0384521 | — |
| Workshop-F | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | 0 | 0.84375 | 1 | — |
| Workshop-F | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 3.42857 | 0.00195312 | 0.525391 | — |
| Workshop-F | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | 123.786 | 0.625732 | 1 | — |
| Workshop-F | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 6.28571 | 0.0666504 | 1 | 1 |
| Workshop-F | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | -2.64286 | 0.0566406 | 1 | — |
| Workshop-F | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | -6374.07 | 0.00012207 | 0.0384521 | — |
| Workshop-F | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | -1.14286 | 0.970703 | 1 | — |
| Workshop-F | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | -1.64286 | 0.412109 | 1 | — |
| Workshop-F | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | -544.5 | 0.193726 | 1 | — |
| railway01 | saturated | steady | A0_B2-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A0_B2-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A0_B2-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| railway01 | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway01 | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.completed | 14 | -0.0714286 | 0.909424 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.within_3h_rate | 14 | -0.0037594 | 0.798828 | 1 | 1 |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.rework.completion_rate | 14 | -0.0456401 | 0.591797 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.non_rework.completion_rate | 14 | 0.00551498 | 0.671631 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.completed | 14 | 0.0714286 | 0.887695 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.within_3h_rate | 14 | 0.0093985 | 0.550781 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.rework.completion_rate | 14 | -0.0940785 | 0.142578 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.non_rework.completion_rate | 14 | 0.0179894 | 0.651367 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.completed | 14 | 0.142857 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.within_3h_rate | 14 | 0.0131579 | 0.4375 | 1 | 1 |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.rework.completion_rate | 14 | -0.0484385 | 0.3125 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.non_rework.completion_rate | 14 | 0.0124744 | 0.4375 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.completed | 14 | -0.857143 | 0.256348 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.within_3h_rate | 14 | -0.0300752 | 0.015625 | 1 | 0.390625 |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.rework.completion_rate | 14 | 0.0399351 | 0.570312 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.non_rework.completion_rate | 14 | -0.0315337 | 0.180908 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.completed | 14 | -0.571429 | 0.355469 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.within_3h_rate | 14 | -0.0244361 | 0.0273438 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.rework.completion_rate | 14 | 0.0154453 | 0.882812 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.non_rework.completion_rate | 14 | -0.0190047 | 0.370605 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.completed | 14 | 0.285714 | 0.75 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.within_3h_rate | 14 | 0.0056391 | 1 | 1 | 1 |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.rework.completion_rate | 14 | -0.0244898 | 0.5 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.non_rework.completion_rate | 14 | 0.0125291 | 0.5 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | rush_order_insertion | A0_B4-A0_B3 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.completed | 14 | -0.285714 | 0.525635 | 1 | — |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.within_3h_rate | 14 | -0.0056391 | 0.632812 | 1 | 1 |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.rework.completion_rate | 14 | 0.0948361 | 0.182617 | 1 | — |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.non_rework.completion_rate | 14 | -0.021273 | 0.330078 | 1 | — |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A0_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.completed | 14 | -1.14286 | 0.174316 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.within_3h_rate | 14 | 0.0131579 | 0.50293 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.rework.completion_rate | 14 | 0.0978973 | 0.209961 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.non_rework.completion_rate | 14 | -0.0498248 | 0.151611 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B0-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.completed | 14 | -0.285714 | 0.525635 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.within_3h_rate | 14 | -0.0056391 | 0.632812 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.rework.completion_rate | 14 | 0.0948361 | 0.182617 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.non_rework.completion_rate | 14 | -0.021273 | 0.330078 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.completed | 14 | 0.857143 | 0.396729 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.within_3h_rate | 14 | -0.018797 | 0.433105 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.rework.completion_rate | 14 | -0.00306122 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.non_rework.completion_rate | 14 | 0.0285518 | 0.257812 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A1_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.completed | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.within_3h_rate | 14 | 0 | 1 | 1 | 1 |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.rework.completion_rate | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.non_rework.completion_rate | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1_B3-A0_B3 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.completed | 14 | 1.14286 | 0.174316 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.within_3h_rate | 14 | -0.0131579 | 0.50293 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.rework.completion_rate | 14 | -0.0978973 | 0.209961 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.non_rework.completion_rate | 14 | 0.0498248 | 0.151611 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R3_Cal | steady | A1-A0_x_B3-B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.completed | 14 | 0.571429 | 0.304688 | 1 | — |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.within_3h_rate | 14 | 0.00198413 | 0.914062 | 1 | 1 |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.rework.completion_rate | 14 | -0.0296856 | 0.84375 | 1 | — |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.non_rework.completion_rate | 14 | 0.0282861 | 0.30957 | 1 | — |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A0_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.completed | 14 | 2.21429 | 0.0808105 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.within_3h_rate | 14 | 0.0119048 | 0.362305 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.rework.completion_rate | 14 | 0.0818432 | 0.0839844 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.non_rework.completion_rate | 14 | 0.0548709 | 0.122803 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B0-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.completed | 14 | 0.571429 | 0.304688 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.within_3h_rate | 14 | 0.00198413 | 0.914062 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.rework.completion_rate | 14 | -0.0296856 | 0.84375 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.non_rework.completion_rate | 14 | 0.0282861 | 0.30957 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.completed | 14 | -1.64286 | 0.213379 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.within_3h_rate | 14 | -0.00992063 | 0.456055 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.rework.completion_rate | 14 | -0.111529 | 0.0351562 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.non_rework.completion_rate | 14 | -0.0265848 | 0.53418 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A1_B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.completed | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.within_3h_rate | 14 | 0 | 1 | 1 | 1 |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.rework.completion_rate | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.non_rework.completion_rate | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1_B3-A0_B3 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.completed | 14 | -2.21429 | 0.0808105 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.within_3h_rate | 14 | -0.0119048 | 0.362305 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.rework.completion_rate | 14 | -0.0818432 | 0.0839844 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.non_rework.completion_rate | 14 | -0.0548709 | 0.122803 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | R5_Cal | steady | A1-A0_x_B3-B0 | production.non_rework.admission_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A0_B1-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A0_B1-A0_B0 | completed_transports | 14 | -0.714286 | 0.00195312 | 0.525391 | — |
| railway03_slp | saturated | steady | A0_B1-A0_B0 | reservation_wait_s | 14 | 28.8571 | 0.306641 | 1 | — |
| railway03_slp | saturated | steady | A0_B2-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A0_B2-A0_B0 | completed_transports | 14 | -0.357143 | 0.411743 | 1 | — |
| railway03_slp | saturated | steady | A0_B2-A0_B0 | reservation_wait_s | 14 | 620.071 | 0.0012207 | 0.330811 | — |
| railway03_slp | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| railway03_slp | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | 296 | 0.145752 | 1 | — |
| railway03_slp | saturated | steady | A0_B4-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A0_B4-A0_B0 | completed_transports | 14 | 0.5 | 0.125 | 1 | — |
| railway03_slp | saturated | steady | A0_B4-A0_B0 | reservation_wait_s | 14 | 758.214 | 0.00012207 | 0.0384521 | — |
| railway03_slp | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | -1.5 | 0.000488281 | 0.135254 | — |
| railway03_slp | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | 648.071 | 0.000610352 | 0.167847 | — |
| railway03_slp | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | 296 | 0.145752 | 1 | — |
| railway03_slp | saturated | steady | A0_B4-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| railway03_slp | saturated | steady | A0_B4-A0_B3 | completed_transports | 14 | 0.5 | 0.03125 | 1 | — |
| railway03_slp | saturated | steady | A0_B4-A0_B3 | reservation_wait_s | 14 | 462.214 | 0.00842285 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 1.5 | 0.000854492 | 0.233276 | — |
| railway03_slp | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | -352.071 | 0.00415039 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| railway03_slp | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| railway03_slp | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | 1.5 | 0.000488281 | 0.135254 | — |
| railway03_slp | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | -648.071 | 0.000610352 | 0.167847 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | completed_transports | 14 | 0.357143 | 0.307129 | 1 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B3-A0_B0 | reservation_wait_s | 14 | -232.5 | 0.0155029 | 1 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | completed_transports | 14 | 4.64286 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B0 | reservation_wait_s | 14 | -1133.5 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | bounds.l2 | 14 | -3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | completed_transports | 14 | 4.28571 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | corridor_blockage_vehicle_delay | A0_B4-A0_B3 | reservation_wait_s | 14 | -901 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B3-A0_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B3-A0_B0 | completed_transports | 14 | 0.428571 | 0.243164 | 1 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B3-A0_B0 | reservation_wait_s | 14 | -225.571 | 0.0148926 | 1 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B0 | completed_transports | 14 | 4.64286 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B0 | reservation_wait_s | 14 | -1056.07 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B3 | bounds.l2 | 14 | -3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B3 | completed_transports | 14 | 4.21429 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | rush_order_insertion | A0_B4-A0_B3 | reservation_wait_s | 14 | -830.5 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | steady | A0_B1-A0_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B1-A0_B0 | completed_transports | 14 | 0.428571 | 0.243164 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B1-A0_B0 | reservation_wait_s | 14 | -225.571 | 0.0148926 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B2-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B2-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B2-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0.428571 | 0.243164 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | -225.571 | 0.0148926 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B0 | completed_transports | 14 | 3.64286 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B0 | reservation_wait_s | 14 | -785.071 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | 0.428571 | 0.243164 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | -225.571 | 0.0148926 | 1 | — |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B3 | bounds.l2 | 14 | -3.85714 | 0.00390625 | 1 | 0.121094 |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B3 | completed_transports | 14 | 3.21429 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | steady | A0_B4-A0_B3 | reservation_wait_s | 14 | -559.5 | 0.00012207 | 0.0384521 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | 3.85714 | 0.00390625 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 0.428571 | 0.243164 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | -225.571 | 0.0148926 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_comb_yard | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A0_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| unseen_u_depot | saturated | steady | A0_B3-A0_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A0_B3-A0_B0 | reservation_wait_s | 14 | -33 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B0-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1_B0-A0_B0 | completed_transports | 14 | -11 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B0-A0_B0 | reservation_wait_s | 14 | 600 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B3-A0_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1_B3-A0_B0 | completed_transports | 14 | -11 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B3-A0_B0 | reservation_wait_s | 14 | 498 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B3-A1_B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1_B3-A1_B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1_B3-A1_B0 | reservation_wait_s | 14 | -102 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B3-A0_B3 | bounds.l2 | 14 | 0 | 1 | 1 | 1 |
| unseen_u_depot | saturated | steady | A1_B3-A0_B3 | completed_transports | 14 | -11 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1_B3-A0_B3 | reservation_wait_s | 14 | 531 | 0.00012207 | 0.0384521 | — |
| unseen_u_depot | saturated | steady | A1-A0_x_B3-B0 | bounds.l2 | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1-A0_x_B3-B0 | completed_transports | 14 | 0 | 1 | 1 | — |
| unseen_u_depot | saturated | steady | A1-A0_x_B3-B0 | reservation_wait_s | 14 | -69 | 0.00012207 | 0.0384521 | — |

## P7 cross-topology estimates

Each map contributes one mean for each contrast and endpoint. Map counts vary with registered coverage and cohort applicability.

| Contrast | Endpoint | Disturbance | Maps | Mean | Min | Max | Map wins |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0_B1-A0_B0 | bounds.l2 | steady | 3 | 0.904762 | -1.14286 | 3.85714 | 1 |
| A0_B1-A0_B0 | completed_transports | steady | 3 | 0.142857 | -0.714286 | 0.714286 | 2 |
| A0_B1-A0_B0 | reservation_wait_s | steady | 3 | -17.8333 | -225.571 | 143.214 | 1 |
| A0_B2-A0_B0 | bounds.l2 | steady | 4 | -0.142857 | -0.571429 | 0 | 0 |
| A0_B2-A0_B0 | completed_transports | steady | 4 | -0.0892857 | -0.357143 | 0 | 0 |
| A0_B2-A0_B0 | reservation_wait_s | steady | 4 | 151.821 | -12.7857 | 620.071 | 1 |
| A0_B3-A0_B0 | bounds.l2 | corridor_blockage_vehicle_delay | 2 | 2.21429 | 0.571429 | 3.85714 | 2 |
| A0_B3-A0_B0 | bounds.l2 | rush_order_insertion | 2 | 1.35714 | -1.14286 | 3.85714 | 1 |
| A0_B3-A0_B0 | bounds.l2 | steady | 8 | 0.267857 | -1.14286 | 3.85714 | 2 |
| A0_B3-A0_B0 | completed_transports | corridor_blockage_vehicle_delay | 2 | 0.107143 | -0.142857 | 0.357143 | 1 |
| A0_B3-A0_B0 | completed_transports | rush_order_insertion | 2 | 0.535714 | 0.428571 | 0.642857 | 2 |
| A0_B3-A0_B0 | completed_transports | steady | 8 | 0.928571 | 0 | 5.07143 | 5 |
| A0_B3-A0_B0 | production.completed | corridor_blockage_vehicle_delay | 1 | -0.0714286 | -0.0714286 | -0.0714286 | 0 |
| A0_B3-A0_B0 | production.completed | rush_order_insertion | 1 | -0.857143 | -0.857143 | -0.857143 | 0 |
| A0_B3-A0_B0 | production.completed | steady | 1 | 0.142857 | 0.142857 | 0.142857 | 1 |
| A0_B3-A0_B0 | production.non_rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.non_rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.non_rework.completion_rate | corridor_blockage_vehicle_delay | 1 | 0.00551498 | 0.00551498 | 0.00551498 | 1 |
| A0_B3-A0_B0 | production.non_rework.completion_rate | rush_order_insertion | 1 | -0.0315337 | -0.0315337 | -0.0315337 | 0 |
| A0_B3-A0_B0 | production.non_rework.completion_rate | steady | 1 | 0.00350655 | 0.00350655 | 0.00350655 | 1 |
| A0_B3-A0_B0 | production.rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A0_B3-A0_B0 | production.rework.completion_rate | corridor_blockage_vehicle_delay | 1 | -0.0456401 | -0.0456401 | -0.0456401 | 0 |
| A0_B3-A0_B0 | production.rework.completion_rate | rush_order_insertion | 1 | 0.0399351 | 0.0399351 | 0.0399351 | 1 |
| A0_B3-A0_B0 | production.rework.completion_rate | steady | 1 | 0.0325753 | 0.0325753 | 0.0325753 | 1 |
| A0_B3-A0_B0 | production.within_3h_rate | corridor_blockage_vehicle_delay | 1 | -0.0037594 | -0.0037594 | -0.0037594 | 0 |
| A0_B3-A0_B0 | production.within_3h_rate | rush_order_insertion | 1 | -0.0300752 | -0.0300752 | -0.0300752 | 0 |
| A0_B3-A0_B0 | production.within_3h_rate | steady | 1 | -0.00182749 | -0.00182749 | -0.00182749 | 0 |
| A0_B3-A0_B0 | reservation_wait_s | corridor_blockage_vehicle_delay | 2 | -60.8929 | -232.5 | 110.714 | 1 |
| A0_B3-A0_B0 | reservation_wait_s | rush_order_insertion | 2 | -24.3571 | -225.571 | 176.857 | 1 |
| A0_B3-A0_B0 | reservation_wait_s | steady | 8 | 94.2857 | -225.571 | 668.286 | 4 |
| A0_B4-A0_B0 | bounds.l2 | corridor_blockage_vehicle_delay | 2 | -10 | -20 | 0 | 0 |
| A0_B4-A0_B0 | bounds.l2 | rush_order_insertion | 2 | -12.2857 | -24.5714 | 0 | 0 |
| A0_B4-A0_B0 | bounds.l2 | steady | 3 | -7.80952 | -23.4286 | 0 | 0 |
| A0_B4-A0_B0 | completed_transports | corridor_blockage_vehicle_delay | 2 | 8.60714 | 4.64286 | 12.5714 | 2 |
| A0_B4-A0_B0 | completed_transports | rush_order_insertion | 2 | 8.82143 | 4.64286 | 13 | 2 |
| A0_B4-A0_B0 | completed_transports | steady | 3 | 5.52381 | 0.5 | 12.4286 | 3 |
| A0_B4-A0_B0 | production.completed | corridor_blockage_vehicle_delay | 1 | 0.0714286 | 0.0714286 | 0.0714286 | 1 |
| A0_B4-A0_B0 | production.completed | rush_order_insertion | 1 | -0.571429 | -0.571429 | -0.571429 | 0 |
| A0_B4-A0_B0 | production.non_rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B0 | production.non_rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B0 | production.non_rework.completion_rate | corridor_blockage_vehicle_delay | 1 | 0.0179894 | 0.0179894 | 0.0179894 | 1 |
| A0_B4-A0_B0 | production.non_rework.completion_rate | rush_order_insertion | 1 | -0.0190047 | -0.0190047 | -0.0190047 | 0 |
| A0_B4-A0_B0 | production.rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B0 | production.rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B0 | production.rework.completion_rate | corridor_blockage_vehicle_delay | 1 | -0.0940785 | -0.0940785 | -0.0940785 | 0 |
| A0_B4-A0_B0 | production.rework.completion_rate | rush_order_insertion | 1 | 0.0154453 | 0.0154453 | 0.0154453 | 1 |
| A0_B4-A0_B0 | production.within_3h_rate | corridor_blockage_vehicle_delay | 1 | 0.0093985 | 0.0093985 | 0.0093985 | 1 |
| A0_B4-A0_B0 | production.within_3h_rate | rush_order_insertion | 1 | -0.0244361 | -0.0244361 | -0.0244361 | 0 |
| A0_B4-A0_B0 | reservation_wait_s | corridor_blockage_vehicle_delay | 2 | -906.286 | -1133.5 | -679.071 | 2 |
| A0_B4-A0_B0 | reservation_wait_s | rush_order_insertion | 2 | -693.464 | -1056.07 | -330.857 | 2 |
| A0_B4-A0_B0 | reservation_wait_s | steady | 3 | -7.66667 | -785.071 | 758.214 | 1 |
| A0_B4-A0_B3 | bounds.l2 | corridor_blockage_vehicle_delay | 2 | -12.2143 | -20.5714 | -3.85714 | 0 |
| A0_B4-A0_B3 | bounds.l2 | rush_order_insertion | 2 | -13.6429 | -23.4286 | -3.85714 | 0 |
| A0_B4-A0_B3 | bounds.l2 | steady | 3 | -8.71429 | -22.2857 | 0 | 0 |
| A0_B4-A0_B3 | completed_transports | corridor_blockage_vehicle_delay | 2 | 8.5 | 4.28571 | 12.7143 | 2 |
| A0_B4-A0_B3 | completed_transports | rush_order_insertion | 2 | 8.28571 | 4.21429 | 12.3571 | 2 |
| A0_B4-A0_B3 | completed_transports | steady | 3 | 5.14286 | 0.5 | 11.7143 | 3 |
| A0_B4-A0_B3 | production.completed | corridor_blockage_vehicle_delay | 1 | 0.142857 | 0.142857 | 0.142857 | 1 |
| A0_B4-A0_B3 | production.completed | rush_order_insertion | 1 | 0.285714 | 0.285714 | 0.285714 | 1 |
| A0_B4-A0_B3 | production.non_rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B3 | production.non_rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B3 | production.non_rework.completion_rate | corridor_blockage_vehicle_delay | 1 | 0.0124744 | 0.0124744 | 0.0124744 | 1 |
| A0_B4-A0_B3 | production.non_rework.completion_rate | rush_order_insertion | 1 | 0.0125291 | 0.0125291 | 0.0125291 | 1 |
| A0_B4-A0_B3 | production.rework.admission_wait_s | corridor_blockage_vehicle_delay | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B3 | production.rework.admission_wait_s | rush_order_insertion | 1 | 0 | 0 | 0 | 0 |
| A0_B4-A0_B3 | production.rework.completion_rate | corridor_blockage_vehicle_delay | 1 | -0.0484385 | -0.0484385 | -0.0484385 | 0 |
| A0_B4-A0_B3 | production.rework.completion_rate | rush_order_insertion | 1 | -0.0244898 | -0.0244898 | -0.0244898 | 0 |
| A0_B4-A0_B3 | production.within_3h_rate | corridor_blockage_vehicle_delay | 1 | 0.0131579 | 0.0131579 | 0.0131579 | 1 |
| A0_B4-A0_B3 | production.within_3h_rate | rush_order_insertion | 1 | 0.0056391 | 0.0056391 | 0.0056391 | 1 |
| A0_B4-A0_B3 | reservation_wait_s | corridor_blockage_vehicle_delay | 2 | -845.393 | -901 | -789.786 | 2 |
| A0_B4-A0_B3 | reservation_wait_s | rush_order_insertion | 2 | -669.107 | -830.5 | -507.714 | 2 |
| A0_B4-A0_B3 | reservation_wait_s | steady | 3 | -78.881 | -559.5 | 462.214 | 2 |
| A1-A0_x_B3-B0 | bounds.l2 | steady | 7 | -0.408163 | -1.71429 | 0 | 0 |
| A1-A0_x_B3-B0 | completed_transports | steady | 7 | -0.581633 | -3.92857 | 1.5 | 1 |
| A1-A0_x_B3-B0 | production.completed | steady | 1 | -0.535714 | -0.535714 | -0.535714 | 0 |
| A1-A0_x_B3-B0 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1-A0_x_B3-B0 | production.non_rework.completion_rate | steady | 1 | -0.00252307 | -0.00252307 | -0.00252307 | 0 |
| A1-A0_x_B3-B0 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1-A0_x_B3-B0 | production.rework.completion_rate | steady | 1 | -0.0898702 | -0.0898702 | -0.0898702 | 0 |
| A1-A0_x_B3-B0 | production.within_3h_rate | steady | 1 | -0.0125313 | -0.0125313 | -0.0125313 | 0 |
| A1-A0_x_B3-B0 | reservation_wait_s | steady | 7 | -17.4082 | -648.071 | 1139.71 | 3 |
| A1_B0-A0_B0 | bounds.l2 | steady | 7 | 0.979592 | -0.571429 | 7.42857 | 1 |
| A1_B0-A0_B0 | completed_transports | steady | 7 | -1.89796 | -11 | 0.214286 | 1 |
| A1_B0-A0_B0 | production.completed | steady | 1 | 0.535714 | 0.535714 | 0.535714 | 1 |
| A1_B0-A0_B0 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B0-A0_B0 | production.non_rework.completion_rate | steady | 1 | 0.00252307 | 0.00252307 | 0.00252307 | 1 |
| A1_B0-A0_B0 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B0-A0_B0 | production.rework.completion_rate | steady | 1 | 0.0898702 | 0.0898702 | 0.0898702 | 1 |
| A1_B0-A0_B0 | production.within_3h_rate | steady | 1 | 0.0125313 | 0.0125313 | 0.0125313 | 1 |
| A1_B0-A0_B0 | reservation_wait_s | steady | 7 | -879.602 | -5829.57 | 648.071 | 2 |
| A1_B3-A0_B0 | bounds.l2 | steady | 8 | 0.767857 | -3.42857 | 7.42857 | 2 |
| A1_B3-A0_B0 | completed_transports | steady | 8 | -1.24107 | -11 | 2.42857 | 4 |
| A1_B3-A0_B0 | production.completed | steady | 1 | 0.142857 | 0.142857 | 0.142857 | 1 |
| A1_B3-A0_B0 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B0 | production.non_rework.completion_rate | steady | 1 | 0.00350655 | 0.00350655 | 0.00350655 | 1 |
| A1_B3-A0_B0 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B0 | production.rework.completion_rate | steady | 1 | 0.0325753 | 0.0325753 | 0.0325753 | 1 |
| A1_B3-A0_B0 | production.within_3h_rate | steady | 1 | -0.00182749 | -0.00182749 | -0.00182749 | 0 |
| A1_B3-A0_B0 | reservation_wait_s | steady | 8 | -690.598 | -5705.79 | 498 | 4 |
| A1_B3-A0_B3 | bounds.l2 | steady | 7 | 0.571429 | -2.28571 | 6.28571 | 1 |
| A1_B3-A0_B3 | completed_transports | steady | 7 | -2.47959 | -11 | 0 | 0 |
| A1_B3-A0_B3 | production.completed | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | production.non_rework.completion_rate | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | production.rework.completion_rate | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | production.within_3h_rate | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A0_B3 | reservation_wait_s | steady | 7 | -897.01 | -6374.07 | 531 | 2 |
| A1_B3-A1_B0 | bounds.l2 | steady | 7 | -0.102041 | -2.85714 | 3.85714 | 1 |
| A1_B3-A1_B0 | completed_transports | steady | 7 | 0.479592 | -2.92857 | 3.42857 | 5 |
| A1_B3-A1_B0 | production.completed | steady | 1 | -0.392857 | -0.392857 | -0.392857 | 0 |
| A1_B3-A1_B0 | production.non_rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A1_B0 | production.non_rework.completion_rate | steady | 1 | 0.000983479 | 0.000983479 | 0.000983479 | 1 |
| A1_B3-A1_B0 | production.rework.admission_wait_s | steady | 1 | 0 | 0 | 0 | 0 |
| A1_B3-A1_B0 | production.rework.completion_rate | steady | 1 | -0.057295 | -0.057295 | -0.057295 | 0 |
| A1_B3-A1_B0 | production.within_3h_rate | steady | 1 | -0.0143588 | -0.0143588 | -0.0143588 | 0 |
| A1_B3-A1_B0 | reservation_wait_s | steady | 7 | 90.3469 | -352.071 | 1067.29 | 4 |
