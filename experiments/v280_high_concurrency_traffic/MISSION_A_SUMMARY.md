# v2.8.0 Mission A-Fix

The requested regression suite reported **151 passed, 1 warning in 73.48s (0:01:13)**. The independent verifier checks FOLLOW slots and footprint, reversal and FIFO tails, corridor closures, explicit waits and approved service duration. Return berth and wait attribution follow the installed assignment through preemption, chaining and rollback. The serial probe publishes one verified mismatch and restores the session on failure.

Default T0 preserves the historical conservative FIFO start choice with the corrected G3 checks. Across 25 matched production cases, all 15 recorded deterministic fields matched the previous Mission A run exactly. The frozen v2.6.0 comparison matched wagon and ordinary tour counts with a maximum restricted-turnaround difference of 3.64e-12 s. [Registry](track_h_registry_v280.json)

P1 and every ladder arm use earliest-legal FIFO starts. Against the frozen v2.6.0 evidence, this changed T0 wagon counts in 4 of 25 production cases and restricted turnaround in 5 cases. The maximum turnaround change was 1458.710526316 s.

## P1 — Binding reservations

21,020,410.0430 s primary scheduled wait. The realized population reconciled 20,308,335.0000 s of attributed departure wait and 46.6981 s without a conflict to 20,308,381.6981 s total, with a 2.91e-10 s residual.

| Resource family | First blocker s | Incremental shift s |
| --- | --- | --- |
| arterial_intersection | 3889962.0000 | 2451309 |
| bay_spur | 1353237 | 3002156 |
| follow_gate | 642112 | 18155 |
| node | 198852 | 21337 |
| opposing_corridor | 201695.0000 | 8223776 |
| other_lane | 5706796.0000 | 2020736 |
| parking_access | 8315681 | 4570866 |

| Binding leg | First blocker s | Incremental shift s |
| --- | --- | --- |
| leg1_deadhead_to_pickup | 16780564.0000 | 8544599 |
| leg2_loaded_pickup_to_dropoff | 2458067.0000 | 5149211 |
| leg3_return_to_home | 1069704 | 6614525 |

The travel-only run is a no-wait diagnostic with matched nominal inputs. Actual station starts, dynamic admissions and coupled WholeLine timing remain endogenous.

| Regime | Peak traveling | Mean traveling | Jobs/h | Wagons | ≤3h start | ≤3h arrival |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | 4.8000 → 8.0000 | 1.7251 → 1.6935 | 17.5417 → 17.5417 | 50.0000 → 50.0000 | 0.7720 → 1.0000 | 0.7720 → 1.0000 |
| R2_Cal | 5.0000 → 8.8000 | 1.9729 → 2.0224 | 17.8625 → 21.0000 | 28.6000 → 40.0000 | 0.1550 → 1.0000 | 0.1150 → 1.0000 |
| R3_Cal | 5.0000 → 11.0000 | 2.3361 → 2.5246 | 18.1375 → 20.0000 | 31.6000 → 38.0000 | 0.5526 → 1.0000 | 0.2368 → 1.0000 |
| R4_Cal | 5.0000 → 9.6000 | 2.0420 → 2.1890 | 20.6000 → 22.5875 | 32.0000 → 36.0000 | 0.0138 → 0.1467 | 0.0133 → 0.1289 |
| R5_Cal | 5.0000 → 10.0000 | 1.9885 → 2.0036 | 18.1750 → 19.0000 | 28.8000 → 36.0000 | 0.0556 → 0.9889 | 0.0556 → 0.9833 |

Each lock deletion was queried on the same pre-commit snapshot. Joint and individual fractions are nonadditive. The opposing-corridor probe retains same-lane exclusion.

| Panel | Deletion | Signed gain s | Share of scheduled wait |
| --- | --- | --- | --- |
| R2_Cal | parking_charging_access_2 | 765064 | 0.0818 |
| R2_Cal | bay_spur_group | 0 | 0.0000 |
| R2_Cal | bay_spur_conflicts | 0 | 0.0000 |
| R2_Cal | opposing_corridor | 640806 | 0.0685 |
| R2_Cal | parking_access_2 + opposing_corridor | 1793834 | 0.1918 |
| R2_Cal | parking_access_2 + opposing_corridor + bay_spur_group + bay_spur_conflicts | 1793834 | 0.1918 |
| N=100 | parking_charging_access_2 | 1303351 | 0.1530 |
| N=100 | bay_spur_group | 0 | 0.0000 |
| N=100 | bay_spur_conflicts | 0 | 0.0000 |
| N=100 | opposing_corridor | 933564 | 0.1096 |
| N=100 | parking_access_2 + opposing_corridor | 2679964 | 0.3147 |
| N=100 | parking_access_2 + opposing_corridor + bay_spur_group + bay_spur_conflicts | 2679964 | 0.3147 |

## P2/P3 — Fixed-G3 traffic ladder

**150 tree saturated, 50 cyclic saturated, 250 production** runs. **450/450** passed conservation and event-time balance, with maximum residual 6.52e-09 AGV-s. Runtime counters were `collisions=0`, `deadlocks=0`, `headway_violations=0`, `infeasible_blocks=0`, `g3_verifier_rejections=0`, `stale_epoch_rejections=0`.

The native and Python oracle runs matched 18/18 exact arrivals and feasibility results. The ladder logged 51,262 per-tour search records, including 50,926 eligible tours, 168,214 native misses, 26,859 native rejections, 58,739 Python expansion cuts, and 7,930 committed substitutions. [Ladder data](p2_p3_traffic_ladder.json)

Spatial reroutes compare the lane sequence by leg. When a berth changes, the altered return leg contributes to berth changes. Retiming changes compare departure times and reserved holds. Routing flips compare priced and unpriced rankings of the same verified candidates. Dispatch flips count committed pairs absent from the unpriced match at the same state.

### Tree-topology rail shop — railway03_slp

The graph has 130 bridges and 0 cycles. Direction batching groups fresh jobs by their dominant loaded FOLLOW direction within the four positions allowed by DETA’s deferral bound. Aged jobs retain their order.

The arrows compare the previous Mission A evidence with the rerun. Each cell averages five matched seeds over a two-hour saturated run. The opposing-corridor column counts seconds attributed during departure shifts and depends on the order of constraint checks.

| Fleet | Arm | Jobs/h | Mean traveling | P95 latency s | Reservation wait share | Opposing shift s | Batch reorder positions | Eligibility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 40 | T0 | 18.3000 → 18.3000 | 2.5574 → 2.5574 | 6966.8000 → 6966.8000 | 0.9267 → 0.9267 | 106379.8000 | 0 | eligible |
| 40 | T1a | 18.3000 → 18.3000 | 2.5574 → 2.5574 | 6966.8000 → 6966.8000 | 0.9267 → 0.9267 | 106379.8000 | 0 | graph_ineligible_tree |
| 40 | T1b | 18.7000 → 18.7000 | 2.4232 → 2.4232 | 6848.0000 → 6848.0000 | 0.9305 → 0.9305 | 105839.8000 | 0 | eligible |
| 40 | T1 | 18.7000 → 18.7000 | 2.4232 → 2.4232 | 6848.0000 → 6848.0000 | 0.9305 → 0.9305 | 105839.8000 | 0 | eligible |
| 40 | T2 | 18.7000 → 18.7000 | 2.4232 → 2.4232 | 6848.0000 → 6848.0000 | 0.9305 → 0.9305 | 105856.8000 | 0 | eligible |
| 40 | T3 | 18.7000 → 18.9000 | 2.4232 → 2.4511 | 6848.0000 → 6848.0000 | 0.9305 → 0.9297 | 105815.8000 | 0 | eligible |
| 40 | T4a | 18.7000 → 18.9000 | 2.4232 → 2.4511 | 6848.0000 → 6848.0000 | 0.9305 → 0.9297 | 105863.8000 | 0 | eligible |
| 40 | T4b | 18.7000 → 18.9000 | 2.4246 → 2.4511 | 6844.6000 → 6848.0000 | 0.9304 → 0.9297 | 105815.8000 | 0 | eligible |
| 40 | T4 | 18.7000 → 18.9000 | 2.4246 → 2.4511 | 6844.6000 → 6848.0000 | 0.9304 → 0.9297 | 105863.8000 | 0 | eligible |
| 40 | T4_batched | — → 19.1000 | — → 2.4726 | — → 7000.6000 | — → 0.9290 | 104542.8000 | 14.8000 | eligible |
| 70 | T0 | 18.8000 → 18.8000 | 2.3763 → 2.3763 | 6912.8000 → 6912.8000 | 0.9610 → 0.9610 | 172375.2000 | 0 | eligible |
| 70 | T1a | 18.8000 → 18.8000 | 2.3763 → 2.3763 | 6912.8000 → 6912.8000 | 0.9610 → 0.9610 | 172375.2000 | 0 | graph_ineligible_tree |
| 70 | T1b | 19.5000 → 19.5000 | 2.4358 → 2.4358 | 6956.6000 → 6956.6000 | 0.9601 → 0.9601 | 173554.2000 | 0 | eligible |
| 70 | T1 | 19.5000 → 19.5000 | 2.4358 → 2.4358 | 6956.6000 → 6956.6000 | 0.9601 → 0.9601 | 173554.2000 | 0 | eligible |
| 70 | T2 | 19.5000 → 19.6000 | 2.4358 → 2.4556 | 6956.6000 → 6904.8000 | 0.9601 → 0.9597 | 173114 | 0 | eligible |
| 70 | T3 | 19.5000 → 19.7000 | 2.4358 → 2.4728 | 6956.6000 → 6880.0000 | 0.9601 → 0.9595 | 173241.6000 | 0 | eligible |
| 70 | T4a | 19.5000 → 19.7000 | 2.4358 → 2.4728 | 6956.6000 → 6880.0000 | 0.9601 → 0.9595 | 173106 | 0 | eligible |
| 70 | T4b | 19.5000 → 19.7000 | 2.4369 → 2.4709 | 6870.4000 → 6880.0000 | 0.9600 → 0.9595 | 173347 | 0 | eligible |
| 70 | T4 | 19.5000 → 19.7000 | 2.4369 → 2.4709 | 6870.4000 → 6880.0000 | 0.9600 → 0.9595 | 173206.2000 | 0 | eligible |
| 70 | T4_batched | — → 19.6000 | — → 2.4554 | — → 6957.8000 | — → 0.9597 | 174723 | 26.4000 | eligible |
| 100 | T0 | 19.4000 → 19.4000 | 2.3499 → 2.3499 | 6830.6000 → 6830.6000 | 0.9730 → 0.9730 | 245394 | 0 | eligible |
| 100 | T1a | 19.4000 → 19.4000 | 2.3499 → 2.3499 | 6830.6000 → 6830.6000 | 0.9730 → 0.9730 | 245394 | 0 | graph_ineligible_tree |
| 100 | T1b | 19.4000 → 19.4000 | 2.3499 → 2.3499 | 6830.6000 → 6830.6000 | 0.9730 → 0.9730 | 245394 | 0 | berth_saturated_100_of_100 |
| 100 | T1 | 19.4000 → 19.4000 | 2.3499 → 2.3499 | 6830.6000 → 6830.6000 | 0.9730 → 0.9730 | 245394 | 0 | eligible |
| 100 | T2 | 19.4000 → 19.4000 | 2.3499 → 2.3499 | 6830.6000 → 6830.6000 | 0.9730 → 0.9730 | 245227.2000 | 0 | eligible |
| 100 | T3 | 19.4000 → 19.3000 | 2.3499 → 2.3489 | 6830.6000 → 6837.4000 | 0.9730 → 0.9730 | 244574.2000 | 0 | eligible |
| 100 | T4a | 19.4000 → 19.3000 | 2.3499 → 2.3489 | 6830.6000 → 6837.4000 | 0.9730 → 0.9731 | 244988 | 0 | eligible |
| 100 | T4b | 19.5000 → 19.3000 | 2.3730 → 2.3489 | 6774.8000 → 6837.4000 | 0.9728 → 0.9730 | 244574.2000 | 0 | eligible |
| 100 | T4 | 19.5000 → 19.3000 | 2.3730 → 2.3489 | 6774.8000 → 6837.4000 | 0.9728 → 0.9731 | 244988 | 0 | eligible |
| 100 | T4_batched | — → 19.3000 | — → 2.3301 | — → 6927.0000 | — → 0.9732 | 242818 | 36.8000 | eligible |

### Cyclic multi-corridor shop — railway01

The registered G3 pack has 17 independent cycles, 18 FOLLOW groups, 50 exclusive groups and 102 runtime berth slots. At 100 carriers, the topology adapter uses 25 overflow berth nodes. Traffic and churn columns are five-seed means. The final five decision columns are totals.

| Arm | Jobs/h | Mean traveling | P95 latency s | Reservation wait share | Spatial reroutes | Retiming changes | Berth changes | Routing flips | Dispatch pair flips | Positive tour tolls | Positive first-step tolls | Batch reorder positions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T0 | 31.2000 | 4.0234 | 6851.2000 | 0.7630 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| T1a | 35.3000 | 4.8234 | 6800.4000 | 0.7168 | 51 | 51 | 0 | 0 | 0 | 0 | 0 | 0 |
| T1b | 31.9000 | 4.0919 | 6784.6000 | 0.7592 | 0 | 0.4000 | 7 | 0 | 0 | 0 | 0 | 0 |
| T1 | 35.8000 | 4.8822 | 6824 | 0.7135 | 51.6000 | 52 | 6.6000 | 0 | 0 | 0 | 0 | 0 |
| T2 | 36.3000 | 4.9195 | 6842.4000 | 0.7113 | 51.2000 | 52 | 6.6000 | 0 | 0 | 0 | 0 | 0 |
| T3 | 36.8000 | 4.9802 | 6885.6000 | 0.7077 | 52.2000 | 54.2000 | 6.6000 | 0 | 0 | 0 | 0 | 0 |
| T4a | 36.8000 | 4.9743 | 6885.6000 | 0.7080 | 51.8000 | 53.4000 | 6.6000 | 16 | 0 | 60 | 1 | 0 |
| T4b | 36.8000 | 4.9802 | 6885.6000 | 0.7077 | 52.2000 | 54.2000 | 6.6000 | 0 | 0 | 62 | 2 | 0 |
| T4 | 36.8000 | 4.9743 | 6885.6000 | 0.7080 | 51.8000 | 53.4000 | 6.6000 | 16 | 0 | 60 | 1 | 0 |
| T4_batched | 36.5000 | 4.9508 | 6860.2000 | 0.7094 | 51.2000 | 52.4000 | 6.8000 | 15 | 0 | 62 | 3 | 100 |

### Calibrated production under HJ-CoOpt v2.6.0

| Regime | Arm | Jobs/h | Wagons | ≤3h start | ≤3h arrival | Restricted arrival s | Reservation wait s | Spatial reroutes | Retiming changes | Berth changes | Routing flips | Dispatch pair flips | Positive tour tolls |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | T0 | 17.5417 | 50 | 0.7720 | 0.7720 | 8631.1240 | 707552.2000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R1 | T1a | 17.5417 | 50 | 0.7720 | 0.7720 | 8631.1240 | 707552.2000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R1 | T1b | 17.5417 | 50 | 0.7720 | 0.7720 | 8631.1240 | 707552.2000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R1 | T1 | 17.5417 | 50 | 0.7720 | 0.7720 | 8631.1240 | 707552.2000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R1 | T2 | 17.5417 | 50 | 0.8760 | 0.8760 | 7533.6480 | 506725.0000 | 0 | 27.2000 | 0 | 0 | 0 | 0 |
| R1 | T3 | 17.5417 | 50 | 0.8280 | 0.8280 | 7774.9360 | 531182.4000 | 0 | 72.2000 | 0 | 0 | 0 | 0 |
| R1 | T4a | 17.5417 | 50 | 0.8400 | 0.8400 | 7778.0880 | 534372.2000 | 0 | 52.4000 | 0 | 16.4000 | 0 | 170.2000 |
| R1 | T4b | 17.5417 | 50 | 0.8280 | 0.8280 | 7774.9360 | 531182.4000 | 0 | 72.2000 | 0 | 0 | 0 | 179.8000 |
| R1 | T4 | 17.5417 | 50 | 0.7560 | 0.7560 | 8480.4960 | 666300.6000 | 0 | 49.4000 | 0 | 15.2000 | 0 | 146.4000 |
| R1 | T4_batched | 17.5417 | 50 | 0.8200 | 0.8200 | 8143.4360 | 603138.2000 | 0 | 54.2000 | 0 | 15.2000 | 0 | 154.8000 |
| R2_Cal | T0 | 17.8625 | 28.6000 | 0.1550 | 0.1150 | 19953.0100 | 1748386.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R2_Cal | T1a | 17.8625 | 28.6000 | 0.1550 | 0.1150 | 19953.0100 | 1748386.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R2_Cal | T1b | 17.8625 | 28.6000 | 0.1550 | 0.1150 | 19953.0100 | 1748386.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R2_Cal | T1 | 17.8625 | 28.6000 | 0.1550 | 0.1150 | 19953.0100 | 1748386.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R2_Cal | T2 | 17.7125 | 28.8000 | 0.1350 | 0.1050 | 20189.6950 | 1767889.2000 | 0 | 4.6000 | 0 | 0 | 0 | 0 |
| R2_Cal | T3 | 18.1500 | 29 | 0.1550 | 0.1200 | 19774.9400 | 1703485.0000 | 0 | 17 | 0 | 0 | 0 | 0 |
| R2_Cal | T4a | 18.1500 | 29 | 0.1550 | 0.1200 | 19774.9400 | 1703482.6000 | 0 | 15.4000 | 0 | 1.6000 | 0 | 26.2000 |
| R2_Cal | T4b | 18.2500 | 29.2000 | 0.1650 | 0.1300 | 19595.2400 | 1690790.4000 | 0 | 15.6000 | 0 | 0 | 0 | 25.8000 |
| R2_Cal | T4 | 18.2500 | 29.2000 | 0.1650 | 0.1300 | 19595.3850 | 1690803.2000 | 0 | 15 | 0 | 1.4000 | 0 | 25.8000 |
| R2_Cal | T4_batched | 18.2500 | 29.2000 | 0.1650 | 0.1300 | 19595.3850 | 1690803.2000 | 0 | 15 | 0 | 1.4000 | 0 | 25.8000 |
| R3_Cal | T0 | 18.1375 | 31.6000 | 0.5526 | 0.2368 | 15413.3000 | 597007.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R3_Cal | T1a | 18.1375 | 31.6000 | 0.5526 | 0.2368 | 15413.3000 | 597007.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R3_Cal | T1b | 18.1375 | 31.6000 | 0.5526 | 0.2368 | 15413.3000 | 597007.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R3_Cal | T1 | 18.1375 | 31.6000 | 0.5526 | 0.2368 | 15413.3000 | 597007.4000 | 0 | 0 | 0 | 0 | 0 | 0 |
| R3_Cal | T2 | 18.6125 | 32 | 0.6144 | 0.2526 | 14804.4474 | 582222.2000 | 0 | 6.4000 | 0 | 0 | 0 | 0 |
| R3_Cal | T3 | 18.7000 | 32.2000 | 0.6158 | 0.2632 | 14743.7579 | 582848.2000 | 0 | 23.4000 | 0 | 0 | 0 | 0 |
| R3_Cal | T4a | 18.8000 | 32.4000 | 0.6316 | 0.2737 | 14501.6105 | 575449.6000 | 0 | 20.8000 | 0 | 4.6000 | 0 | 41.6000 |
| R3_Cal | T4b | 18.7000 | 32.2000 | 0.6211 | 0.2632 | 14752.2053 | 581928.6000 | 0 | 23.4000 | 0 | 0 | 0 | 42.2000 |
| R3_Cal | T4 | 18.8000 | 32.4000 | 0.6316 | 0.2737 | 14501.6105 | 575450.2000 | 0 | 20.6000 | 0 | 5 | 0 | 41.8000 |
| R3_Cal | T4_batched | 18.8000 | 32.4000 | 0.6316 | 0.2737 | 14501.6105 | 575450.2000 | 0 | 20.6000 | 0 | 5 | 0 | 41.8000 |
| R4_Cal | T0 | 20.6000 | 32 | 0.0138 | 0.0133 | 20706.2672 | 386248.0992 | 0 | 0 | 0 | 0 | 0 | 0 |
| R4_Cal | T1a | 20.6000 | 32 | 0.0138 | 0.0133 | 20706.2672 | 386248.0992 | 0 | 0 | 0 | 0 | 0 | 0 |
| R4_Cal | T1b | 20.6000 | 32 | 0.0138 | 0.0133 | 20706.2672 | 386248.0992 | 0 | 0 | 0 | 0 | 0 | 0 |
| R4_Cal | T1 | 20.6000 | 32 | 0.0138 | 0.0133 | 20706.2672 | 386248.0992 | 0 | 0 | 0 | 0 | 0 | 0 |
| R4_Cal | T2 | 20.4625 | 32.2000 | 0.0143 | 0.0089 | 20584.0056 | 377443.3480 | 0 | 20.8000 | 0 | 0 | 0 | 0 |
| R4_Cal | T3 | 20.9375 | 32 | 0.0140 | 0.0133 | 20344.6278 | 358173.8264 | 0 | 55 | 0 | 0 | 0 | 0 |
| R4_Cal | T4a | 20.9875 | 33.2000 | 0.0134 | 0.0133 | 20236.3946 | 358909.0118 | 0 | 42.2000 | 0 | 17.6000 | 0 | 111.8000 |
| R4_Cal | T4b | 21.0500 | 32.4000 | 0.0183 | 0.0133 | 20293.2316 | 351892.1700 | 0 | 56.2000 | 0 | 0 | 0 | 105.6000 |
| R4_Cal | T4 | 20.8000 | 33.2000 | 0.0134 | 0.0133 | 20286.7541 | 367106.5614 | 0 | 43 | 0 | 16.6000 | 0 | 104.8000 |
| R4_Cal | T4_batched | 20.7125 | 33.2000 | 0.0134 | 0.0133 | 20411.9277 | 375565.3200 | 0 | 45 | 0 | 15.4000 | 0 | 105.4000 |
| R5_Cal | T0 | 18.1750 | 28.8000 | 0.0556 | 0.0556 | 19040.3657 | 622482.2404 | 0 | 0 | 0 | 0 | 0 | 0 |
| R5_Cal | T1a | 18.1750 | 28.8000 | 0.0556 | 0.0556 | 19040.3657 | 622482.2404 | 0 | 0 | 0 | 0 | 0 | 0 |
| R5_Cal | T1b | 17.9625 | 28.6000 | 0.0556 | 0.0556 | 19160.0170 | 633220.6777 | 0 | 1.6000 | 6.4000 | 0 | 0 | 0 |
| R5_Cal | T1 | 17.9625 | 28.6000 | 0.0556 | 0.0556 | 19160.0170 | 633220.6777 | 0 | 1.6000 | 6.4000 | 0 | 0 | 0 |
| R5_Cal | T2 | 17.9375 | 28.2000 | 0.0611 | 0.0611 | 19153.2291 | 621973.4807 | 0 | 9.6000 | 5 | 0 | 0 | 0 |
| R5_Cal | T3 | 18.3000 | 30.2000 | 0.0611 | 0.0611 | 18735.2050 | 599765.4586 | 0 | 28.6000 | 4.8000 | 0 | 0 | 0 |
| R5_Cal | T4a | 18.4500 | 30.8000 | 0.0611 | 0.0611 | 18531.3769 | 592670.2292 | 0 | 26.2000 | 5.2000 | 8 | 0 | 45.6000 |
| R5_Cal | T4b | 18.3000 | 30.2000 | 0.0667 | 0.0611 | 18720.2955 | 596273.8823 | 0 | 29.4000 | 4.8000 | 0 | 0 | 44.2000 |
| R5_Cal | T4 | 18.5625 | 31.4000 | 0.0667 | 0.0611 | 18249.7335 | 572171.7277 | 0 | 28 | 4.2000 | 9 | 0 | 49.8000 |
| R5_Cal | T4_batched | 18.4000 | 30.6000 | 0.0889 | 0.0778 | 18301.6307 | 589072.7315 | 0 | 28.2000 | 4.4000 | 8.6000 | 0 | 47 |

## Status

EA-CPSIPP **I4** · MesoTE-Flow **I4** · `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. [Registry](track_h_registry_v280.json)

SHA-256 verification matched all 92 frozen files, including 72 non-cache assets. [Frozen assets](frozen_assets.sha256) · [JSON manifest](manifest.sha256)

Requirements use the original task-book and internal RC numbering. [Traceability matrix](../../docs/REQUIREMENTS_TRACEABILITY_MATRIX.md)
