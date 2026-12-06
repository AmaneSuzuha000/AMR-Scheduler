# Integrated production and intralogistics optimization

Plan v14 · `v2.6.0` · Finalization `v260_p7_finish` · P7 artifact run `v260_p5_p7`

## P1 · Model and verification

The model represents wagon disassembly, parallel component work and cross-line moves, and final assembly after the component join. It assigns seeded LIGHT, STANDARD, and HEAVY repair cases with class-dependent work, due allowances, tardiness weights, and bogie and wheelset re-entry. The extended model explicitly schedules nested bogie teardown, core service, and reassembly with the wheelset return prerequisite. Carrier eligibility, route reservations, custody at handoffs, and BOM verification remain enforced when a scheduling policy changes. The small exact model encodes discrete machine slots, carrier sequencing with empty travel, and the same precedence structure in a reduced shop. Its independent replay verifier checks constraints and recomputes the objective. [P1–P4 implementation summary](P1_P4_SUMMARY.md)

The live experiments use the `railway03_slp` simulation. F1 covers the discrete-event production, guarded routing, and custody model. M2-Std and the extended presets also activate nominal F2 physical feedback, docking timing, and modeled execution delays. The extended presets activate the nested process. All three use strict material inventory. The P6 faults change modeled availability or demand. The safety and custody claims apply to the monitored simulation events within the observed horizons. Physical F3 validation and real deployment certification are beyond this study's scope. The exact-model bounds apply to the reduced instances. [Model abstraction](../../docs/MODEL_ABSTRACTION_SPEC.md)

## Endpoints and pairing

Tables use the precision stored in the JSON artifacts. Completion, on-time, and deadhead shares use ratios. Text identifies values derived from the stored records.

The new runtime studies use every exogenous wagon order offered by the horizon. Completion, on-time completion, and completion within three hours all divide by the offered count. If wagon \(i\) arrives at \(a_i\), completes at \(C_i\), and has due date \(d_i\), the restricted turnaround and weighted tardiness contributions are \(\min(C_i,H)-a_i\) and \(w_i\max(0,\min(C_i,H)-d_i)\). An unfinished order uses \(H\) as its truncated completion. The arrival clock includes time behind the release gate. Each row includes the count of unfinished orders already past due and a separate completed-only turnaround. The JSON cohorts allow independent recomputation by class and overall. Restricted turnaround is a horizon-specific endpoint and should be read alongside completion.

The run-level custody audit reports completed-wagon BOM coverage and the number of expected cross-line transfers still unreleased at cutoff. Positive counts can arise when their wagons are still in progress or in the release queue. The strict material audit checks per-SKU inventory balance in the active material model. Infeasibility counts include native infeasible-entry blocks and pending jobs with no compatible reachable tour. Historical P2 measurements retain their original endpoint definitions. [Runtime accounting](runtime_study.py) · [Original P2 evidence](p2_bottleneck_sweep.json)

## P2 · Full factorial, recalibration, and fleet diagnostic

The archived P2 study simulated 162 factorial cases and 45 additional regime-policy runs. The work-matched extended preset had maximum relative machine-work error `0.0`. The grid used the coupled BMF-FJ configuration.

| Preset | Grid mean completion ratio | Mean machine-work ratio |
| --- | --- | --- |
| M2-Ext | 0.42617283950617285 | 1.0825728319096537 |
| M2-Ext-Matched | 0.425679012345679 | 1.0 |
| M2-Std | 0.3814814814814815 | 1.0 |

| Original stressed regime | SPT completion ratio |
| --- | --- |
| R2 | 0.08 |
| R3 | 0.15384615384615385 |
| R4 | 0.17333333333333334 |
| R5 | 0.05555555555555556 |

Recalibration changed offered counts and soft due allowances while retaining class and rework distributions, peak wave structure, fleets, and bay constraints. R1 retained its physical and workload settings and used the recalibrated soft due allowance. [Original P2 sweep](p2_bottleneck_sweep.json)

### Recalibrated operating points

The recalibration artifact contains 125 screening runs and 25 confirmation runs. Targets apply to means across the calibration seeds. The last column counts individual seeds in the completion target band for each stressed regime.

| Regime | Offered | Fleet | Shift (h) | Due multiplier | SPT completion ratio | SPT on-time ratio | Completion in target |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | 50 | 100 | 24 | 0.91 | 1.0 | 0.248 | Nominal |
| R2_Cal | 40 | 100 | 16 | 2.2 | 0.5599999999999999 | 0.25 | 5/5 |
| R3_Cal | 38 | 40 | 16 | 2.42 | 0.4894736842105263 | 0.24736842105263157 | 4/5 |
| R4_Cal | 45 | 100 | 16 | 2.48 | 0.5288888888888889 | 0.24 | 5/5 |
| R5_Cal | 36 | 85 | 16 | 2.3 | 0.6055555555555555 | 0.25 | 4/5 |

### Fleet reversal

In the archived grid, completion fell from 40 to 70 AGVs and rebounded from 70 to 100 AGVs in 38 of 54 paired cells. The mean within-cell changes in completion ratio were `-0.03734567901234568` and `0.09061728395061729`, respectively. The targeted interventions change FOLLOW occupancy allowance, boundary-lock padding, or parking allowance with routing and reservation checks active. The table reports seed means computed from the diagnostic runs.

| Offered | AGVs | Intervention | Completion ratio | Restricted turnaround (s) | Total planned wait (s) | Deadhead ratio |
| --- | --- | --- | --- | --- | --- | --- |
| 50 | 40 | Normal | 0.9133333333333333 | 23531.96 | 2102235.6666666665 | 0.7513855094854494 |
| 50 | 40 | Higher FOLLOW occupancy | 0.9133333333333333 | 23531.96 | 2102235.6666666665 | 0.7513855094854494 |
| 50 | 40 | Zero lock padding | 0.9133333333333333 | 23531.96 | 2102235.6666666665 | 0.7513855094854494 |
| 50 | 40 | Expanded parking | 0.9266666666666666 | 23277.153333333332 | 2137832.6666666665 | 0.7522643667610956 |
| 50 | 70 | Normal | 0.7733333333333333 | 23594.02 | 3164741.6666666665 | 0.7365579591044545 |
| 50 | 70 | Higher FOLLOW occupancy | 0.7733333333333333 | 23594.02 | 3164741.6666666665 | 0.7365579591044545 |
| 50 | 70 | Zero lock padding | 0.7733333333333333 | 23594.02 | 3164741.6666666665 | 0.7365579591044545 |
| 50 | 70 | Expanded parking | 0.9066666666666667 | 20317.46 | 2797551.6666666665 | 0.728880344173072 |
| 50 | 100 | Normal | 1.0 | 16758.506666666668 | 2159969.6666666665 | 0.7040114033758712 |
| 50 | 100 | Higher FOLLOW occupancy | 1.0 | 16758.506666666668 | 2159969.6666666665 | 0.7040114033758712 |
| 50 | 100 | Zero lock padding | 1.0 | 16758.506666666668 | 2159969.6666666665 | 0.7040114033758712 |
| 50 | 100 | Expanded parking | 1.0 | 16758.506666666668 | 2159969.6666666665 | 0.7040114033758712 |
| 75 | 40 | Normal | 0.3688888888888889 | 39267.84888888889 | 3076250.0 | 0.7698785400292854 |
| 75 | 40 | Higher FOLLOW occupancy | 0.3688888888888889 | 39267.84888888889 | 3076250.0 | 0.7698785400292854 |
| 75 | 40 | Zero lock padding | 0.3688888888888889 | 39267.84888888889 | 3076250.0 | 0.7698785400292854 |
| 75 | 40 | Expanded parking | 0.4088888888888889 | 37679.94222222222 | 3086156.0 | 0.7658804168333825 |
| 75 | 70 | Normal | 0.36 | 38371.16888888889 | 5168587.0 | 0.7635209296239003 |
| 75 | 70 | Higher FOLLOW occupancy | 0.36 | 38371.16888888889 | 5168587.0 | 0.7635209296239003 |
| 75 | 70 | Zero lock padding | 0.36 | 38371.16888888889 | 5168587.0 | 0.7635209296239003 |
| 75 | 70 | Expanded parking | 0.44 | 35586.875555555554 | 5073179.0 | 0.7529174965196761 |
| 75 | 100 | Normal | 0.48 | 33770.34222222222 | 6868163.0 | 0.7416109143887217 |
| 75 | 100 | Higher FOLLOW occupancy | 0.48 | 33770.34222222222 | 6868163.0 | 0.7416109143887217 |
| 75 | 100 | Zero lock padding | 0.48 | 33770.34222222222 | 6868163.0 | 0.7416109143887217 |
| 75 | 100 | Expanded parking | 0.48 | 33770.34222222222 | 6868163.0 | 0.7416109143887217 |

The paired contrasts subtract the normal layout. A changed cell has a nonzero difference in at least one reported metric.

| Intervention | Changed cells out of 18 | Mean completion-ratio change at 50 offered and 70 AGVs |
| --- | --- | --- |
| Higher FOLLOW occupancy | 0 | 0.0 |
| Zero lock padding | 0 | 0.0 |
| Expanded parking | 12 | 0.13333333333333333 |

At 50 offered and 70 AGVs, the expanded layout increased assigned berths from 36 to 43 and reduced the 40-to-70 completion dip. At 70 AGVs, the expanded layout raised completion at both offered demand levels. The treatment changes home placement together with capacity, so their individual contributions remain unresolved. Total planned wait sums committed reservations across tours and can exceed elapsed shift time.

[Recalibration and fleet diagnostics](p2_recalibration_and_fleet_diag.json)

## P3–P4 · Exact reference and constructive baselines

CP-SAT proved optimality in 11 of 20 reduced instances. The remaining 9 had feasible incumbents and positive certified gaps. The independent verifier accepted 120 schedules with 0 verification errors and 0 negative bound gaps.

| Wagons | Instances | Optimal | Feasible with gap | CP-SAT mean objective | CP-SAT mean gap (%) |
| --- | --- | --- | --- | --- | --- |
| 3 | 5 | 5 | 0 | 928.8 | 0.0 |
| 4 | 5 | 5 | 0 | 1164.8 | 0.0 |
| 5 | 5 | 1 | 4 | 1158.6 | 4.682179647678066 |
| 6 | 5 | 0 | 5 | 1328 | 16.076172088997012 |

| Wagons | Baseline | Mean objective | Mean gap to certified bound (%) |
| --- | --- | --- | --- |
| 3 | B0_FIFO_NearestAGV | 975 | 4.858819504220026 |
| 3 | B1_EDD_UrgencyDispatch | 979.4 | 5.368432130993732 |
| 3 | B2_CR_BottleneckAware | 971.2 | 4.532221184941254 |
| 3 | B3_TwoStage_IteratedDecomp | 958.4 | 3.1719424566801124 |
| 3 | B4_Coupled_PriorityLocalSearch | 941.4 | 1.3650812045342917 |
| 4 | B0_FIFO_NearestAGV | 1261.2 | 8.276424605820699 |
| 4 | B1_EDD_UrgencyDispatch | 1232.4 | 5.957678169717798 |
| 4 | B2_CR_BottleneckAware | 1227 | 5.370458018071732 |
| 4 | B3_TwoStage_IteratedDecomp | 1244 | 6.644046096707429 |
| 4 | B4_Coupled_PriorityLocalSearch | 1197.6 | 2.7517426598464088 |
| 5 | B0_FIFO_NearestAGV | 1234.8 | 12.19556352963814 |
| 5 | B1_EDD_UrgencyDispatch | 1253.4 | 14.044454833791729 |
| 5 | B2_CR_BottleneckAware | 1217.2 | 11.078994962661895 |
| 5 | B3_TwoStage_IteratedDecomp | 1274.4 | 15.30786383179384 |
| 5 | B4_Coupled_PriorityLocalSearch | 1199.4 | 9.369559051639841 |
| 6 | B0_FIFO_NearestAGV | 1474.4 | 35.99041318884003 |
| 6 | B1_EDD_UrgencyDispatch | 1456.4 | 33.30240121810043 |
| 6 | B2_CR_BottleneckAware | 1437.2 | 32.04680298840031 |
| 6 | B3_TwoStage_IteratedDecomp | 1579.4 | 44.204556677255944 |
| 6 | B4_Coupled_PriorityLocalSearch | 1404.8 | 29.00499615252255 |

[P3–P4 exact benchmark](p3_p4_exact_benchmark.json)

## P5 · HJ-CoOpt and ablation

HJ-CoOpt scores station work and release decisions with downstream queue work, the remaining join-critical path, due-date slack, compatible carrier readiness, and recent guarded reservation wait. Adaptive admission preserves slack for re-entry by reducing new releases when nested work is outstanding. Fleet availability and transport pressure can lower the admitted WIP cap. The dispatch switch scores compatible carrier assignments and considers feasible second legs before a carrier returns to its berth. Every new leg still requires an immediate guarded reservation. Its scarcity penalty favors keeping flexible carriers available when few compatible carriers remain for another queued component.

The release ablation grants immediate admission eligibility at exogenous arrival and uses FIFO when the admission cap has room. The admission ablation uses the fixed cap with the same physical plant. The station ablation uses SPT over the same feasible operations. The dispatch ablation uses oldest-job and nearest-compatible single tours. The two joint ablations disable release plus admission and station priority plus chain dispatch. All arms share the offered orders and applicable plant parameters. The exact variant starts from B4's best schedule and explores grouped changes to tardy wagons' critical operations. Budget-matched B4 uses the same number of reconstructions and checks. [Runtime policy](../../amr_sched/algorithms/hj_coopt.py) · [Exact heuristics](joint_schedulers.py)

### P5A · Exact comparison

In the same-budget comparison (`180` warm-start + `180` additional reconstruction iterations each), `HJ_CoOpt_Exact` recorded **1 win, 14 ties, and 5 losses** against `B4_BudgetMatched` (`B4_BudgetMatched` had more outright wins under equal budget), while outperforming `B0_FIFO_NearestAGV`/`B1_EDD_UrgencyDispatch` (`16` wins, `4` ties, `0` losses) and `B2_CR_BottleneckAware`/`B3_TwoStage_IteratedDecomp` (`19` wins, `1` tie, `0` losses). Across all `20` instances, the independent verifier replayed `160` schedules with `0` violations and `0` negative certified gaps. Within the `60 s` limit per instance, CP-SAT proved optimality on `11` instances (`W=3,4` and `1/5` at `W=5`) and returned feasible incumbents with positive certified gaps on the remaining `9`; proven-optimality claims apply solely to those `11` certified cases.

| Comparator | HJ wins | Ties | HJ losses |
| --- | --- | --- | --- |
| B4_BudgetMatched | 1 | 14 | 5 |
| B0_FIFO_NearestAGV | 16 | 4 | 0 |
| B1_EDD_UrgencyDispatch | 16 | 4 | 0 |
| B2_CR_BottleneckAware | 19 | 1 | 0 |
| B3_TwoStage_IteratedDecomp | 19 | 1 | 0 |

| Wagons | Mean gap ratio to CP-SAT incumbent | Mean certified gap ratio to lower bound |
| --- | --- | --- |
| 3 | 0.013650812045342919 | 0.013650812045342919 |
| 4 | 0.02212526973571899 | 0.02212526973571899 |
| 5 | 0.03223293781511774 | 0.09153970328588432 |
| 6 | 0.05078105614061981 | 0.3435728013274034 |

The incumbent gap measures distance to a feasible reference. The bound gap measures distance to the certified lower bound, which can remain loose at the time limit. The gap means aggregate per-instance ratios.

### P5B · Runtime ablations

The study ran 250 cases on 5 paired development seeds per regime and arm. These comparisons are descriptive.

| Regime | Arm | Restricted turnaround (s) | Completion ratio | On-time ratio | Weighted tardiness (s) |
| --- | --- | --- | --- | --- | --- |
| R1 | FIFO_Nearest | 11122.94 | 1.0 | 0.28 | 8215.92 |
| R1 | SPT_Nearest | 10625.58 | 1.0 | 0.28 | 7223.64 |
| R1 | BMF_FJ_Coupled | 10029.504 | 1.0 | 0.34 | 6347.856 |
| R1 | HJ_CoOpt_Full | 8631.124 | 1.0 | 0.41600000000000004 | 3759.56 |
| R1 | Abl_NoRelease | 8631.124 | 1.0 | 0.41600000000000004 | 3759.56 |
| R1 | Abl_NoAdmission | 8631.124 | 1.0 | 0.41600000000000004 | 3759.56 |
| R1 | Abl_NoStationPrio | 8631.124 | 1.0 | 0.41600000000000004 | 3759.56 |
| R1 | Abl_NoChainDispatch | 11809.892 | 0.992 | 0.236 | 9473.752 |
| R1 | Abl_NoReleaseAdmission | 8631.124 | 1.0 | 0.41600000000000004 | 3759.56 |
| R1 | Abl_NoStationDispatch | 11809.892 | 0.992 | 0.236 | 9473.752 |
| R2_Cal | FIFO_Nearest | 24678.87 | 0.52 | 0.22 | 16578.67 |
| R2_Cal | SPT_Nearest | 24327.66 | 0.465 | 0.225 | 16215.19 |
| R2_Cal | BMF_FJ_Coupled | 20465.55 | 0.665 | 0.31 | 8716.36 |
| R2_Cal | HJ_CoOpt_Full | 19953.01 | 0.715 | 0.3 | 7563.4 |
| R2_Cal | Abl_NoRelease | 19971.22 | 0.725 | 0.3 | 7598.43 |
| R2_Cal | Abl_NoAdmission | 20605.895 | 0.72 | 0.295 | 8866.67 |
| R2_Cal | Abl_NoStationPrio | 20049.805 | 0.72 | 0.295 | 7699.57 |
| R2_Cal | Abl_NoChainDispatch | 20589.9 | 0.7 | 0.27 | 8693.59 |
| R2_Cal | Abl_NoReleaseAdmission | 20588.095 | 0.715 | 0.295 | 8831.07 |
| R2_Cal | Abl_NoStationDispatch | 20636.02 | 0.7 | 0.275 | 8810.49 |
| R3_Cal | FIFO_Nearest | 25818.315789473683 | 0.5894736842105264 | 0.18421052631578946 | 16156.905263157896 |
| R3_Cal | SPT_Nearest | 25300.647368421054 | 0.5631578947368421 | 0.2157894736842105 | 15289.621052631579 |
| R3_Cal | BMF_FJ_Coupled | 22309.08947368421 | 0.46842105263157896 | 0.33157894736842103 | 11435.22105263158 |
| R3_Cal | HJ_CoOpt_Full | 15167.052631578948 | 0.8473684210526315 | 0.6736842105263158 | 782.1052631578947 |
| R3_Cal | Abl_NoRelease | 15098.231578947369 | 0.8473684210526315 | 0.6894736842105263 | 677.4736842105264 |
| R3_Cal | Abl_NoAdmission | 20526.81052631579 | 0.6421052631578947 | 0.29473684210526313 | 7601.0526315789475 |
| R3_Cal | Abl_NoStationPrio | 15167.052631578948 | 0.8473684210526315 | 0.6736842105263158 | 782.1052631578947 |
| R3_Cal | Abl_NoChainDispatch | 15963.594736842106 | 0.8 | 0.6157894736842106 | 1321.1894736842105 |
| R3_Cal | Abl_NoReleaseAdmission | 20500.27894736842 | 0.6631578947368422 | 0.29473684210526313 | 7547.989473684211 |
| R3_Cal | Abl_NoStationDispatch | 15963.594736842106 | 0.8 | 0.6157894736842106 | 1321.1894736842105 |
| R4_Cal | FIFO_Nearest | 24940.27817777778 | 0.4533333333333333 | 0.2533333333333333 | 14074.665288888888 |
| R4_Cal | SPT_Nearest | 25051.97657777778 | 0.5066666666666666 | 0.24 | 14780.11311111111 |
| R4_Cal | BMF_FJ_Coupled | 25785.614222222222 | 0.4933333333333333 | 0.19555555555555557 | 14768.459733333333 |
| R4_Cal | HJ_CoOpt_Full | 20706.2672 | 0.7111111111111111 | 0.43555555555555553 | 3739.6458222222223 |
| R4_Cal | Abl_NoRelease | 20722.8472 | 0.7155555555555556 | 0.42666666666666664 | 3686.427466666667 |
| R4_Cal | Abl_NoAdmission | 23065.40471111111 | 0.6622222222222223 | 0.28444444444444444 | 6873.3788 |
| R4_Cal | Abl_NoStationPrio | 20706.2672 | 0.7111111111111111 | 0.43555555555555553 | 3740.1446666666666 |
| R4_Cal | Abl_NoChainDispatch | 21166.804266666666 | 0.6888888888888889 | 0.4177777777777778 | 4346.3061777777775 |
| R4_Cal | Abl_NoReleaseAdmission | 23117.656577777776 | 0.6577777777777778 | 0.27555555555555555 | 6774.918755555555 |
| R4_Cal | Abl_NoStationDispatch | 21166.804266666666 | 0.6888888888888889 | 0.4177777777777778 | 4346.3061777777775 |
| R5_Cal | FIFO_Nearest | 23720.369795193168 | 0.5888888888888889 | 0.2722222222222222 | 13382.306382368917 |
| R5_Cal | SPT_Nearest | 23560.64790434352 | 0.6055555555555555 | 0.25555555555555554 | 12987.433400065218 |
| R5_Cal | BMF_FJ_Coupled | 22181.19004236376 | 0.6833333333333333 | 0.21666666666666667 | 9912.679367995946 |
| R5_Cal | HJ_CoOpt_Full | 19040.3657063447 | 0.8 | 0.35555555555555557 | 4299.3980937071055 |
| R5_Cal | Abl_NoRelease | 19138.180062805088 | 0.7888888888888889 | 0.36666666666666664 | 4407.564342352323 |
| R5_Cal | Abl_NoAdmission | 21016.858408104563 | 0.7277777777777777 | 0.2611111111111111 | 8187.173602043807 |
| R5_Cal | Abl_NoStationPrio | 19040.3657063447 | 0.8 | 0.35555555555555557 | 4299.3980937071055 |
| R5_Cal | Abl_NoChainDispatch | 20526.338847476633 | 0.7333333333333333 | 0.25555555555555554 | 6373.7302574626765 |
| R5_Cal | Abl_NoReleaseAdmission | 20989.096729081288 | 0.7166666666666667 | 0.2611111111111111 | 8123.545442745435 |
| R5_Cal | Abl_NoStationDispatch | 20526.338847476633 | 0.7333333333333333 | 0.25555555555555554 | 6373.7302574626765 |

The interaction is full plus joint-off minus the sum of the two single-off means on the same seeds.

| Regime | Joint ablation | Restricted turnaround (s) | Completion ratio | On-time ratio | Weighted tardiness (s) |
| --- | --- | --- | --- | --- | --- |
| R1 | Abl_NoReleaseAdmission | 0.0 | 0.0 | 0.0 | 0.0 |
| R1 | Abl_NoStationDispatch | 0.0 | 0.0 | -3.3306690738754695e-17 | -5.456968210637569e-13 |
| R2_Cal | Abl_NoReleaseAdmission | -36.009999999999856 | -0.015000000000000013 | 0.0 | -70.63000000000048 |
| R2_Cal | Abl_NoStationDispatch | -50.67499999999927 | -0.005000000000000071 | 0.009999999999999998 | -19.270000000000074 |
| R3_Cal | Abl_NoReleaseAdmission | 42.28947368421213 | 0.021052631578947344 | -0.01578947368421052 | 51.56842105263149 |
| R3_Cal | Abl_NoStationDispatch | -3.637978807091713e-13 | -2.2204460492503132e-17 | -2.2204460492503132e-17 | 0.0 |
| R4_Cal | Abl_NoReleaseAdmission | 35.6718666666653 | -0.008888888888888924 | -5.551115123125783e-18 | -45.241688888888895 |
| R4_Cal | Abl_NoStationDispatch | 1.4551915228366853e-12 | -2.2204460492503132e-17 | 1.1102230246251566e-17 | -0.49884444444460313 |
| R5_Cal | Abl_NoReleaseAdmission | -125.57603548366242 | 2.2204460492503132e-17 | -0.011111111111111127 | -171.79440794358817 |
| R5_Cal | Abl_NoStationDispatch | 7.275957614183426e-13 | -4.4408920985006264e-17 | 1.1102230246251566e-17 | -3.637978807091713e-13 |

| Regime | Comparator or ablation subtracted from full | Restricted turnaround (s) | Completion ratio | On-time ratio | Weighted tardiness (s) |
| --- | --- | --- | --- | --- | --- |
| R1 | BMF_FJ_Coupled | -1398.3800000000006 | 0.0 | 0.07599999999999998 | -2588.296 |
| R1 | Abl_NoChainDispatch | -3178.7680000000005 | 0.008000000000000007 | 0.18000000000000002 | -5714.192 |
| R1 | Abl_NoAdmission | 0.0 | 0.0 | 0.0 | 0.0 |
| R2_Cal | BMF_FJ_Coupled | -512.5400000000002 | 0.049999999999999954 | -0.009999999999999998 | -1152.9599999999998 |
| R2_Cal | Abl_NoChainDispatch | -636.8900000000009 | 0.015000000000000013 | 0.029999999999999992 | -1130.19 |
| R2_Cal | Abl_NoAdmission | -652.8849999999999 | -0.0050000000000000044 | 0.0050000000000000044 | -1303.27 |
| R3_Cal | BMF_FJ_Coupled | -7142.036842105263 | 0.37894736842105264 | 0.34210526315789475 | -10653.115789473684 |
| R3_Cal | Abl_NoChainDispatch | -796.5421052631576 | 0.047368421052631574 | 0.05789473684210529 | -539.0842105263158 |
| R3_Cal | Abl_NoAdmission | -5359.757894736842 | 0.20526315789473681 | 0.37894736842105264 | -6818.9473684210525 |
| R4_Cal | BMF_FJ_Coupled | -5079.347022222221 | 0.2177777777777778 | 0.24 | -11028.81391111111 |
| R4_Cal | Abl_NoChainDispatch | -460.53706666666693 | 0.02222222222222221 | 0.01777777777777777 | -606.6603555555556 |
| R4_Cal | Abl_NoAdmission | -2359.137511111112 | 0.04888888888888887 | 0.1511111111111111 | -3133.732977777778 |
| R5_Cal | BMF_FJ_Coupled | -3140.824336019058 | 0.11666666666666672 | 0.1388888888888889 | -5613.281274288841 |
| R5_Cal | Abl_NoChainDispatch | -1485.9731411319306 | 0.0666666666666667 | 0.09999999999999999 | -2074.332163755571 |
| R5_Cal | Abl_NoAdmission | -1976.4927017598632 | 0.07222222222222226 | 0.09444444444444443 | -3887.775508336701 |

Disabling chain dispatch increased mean restricted turnaround across all regimes. Adaptive admission had its greatest turnaround effect in fleet-constrained R3_Cal. The separate pacing-delay rule never fired under the full policy in P5B. The release-arm comparison reflects selection and its interaction with admission. The few queued station choices in several regimes limited the observable effect of the priority switch. In R2_Cal the full policy's on-time ratio was lower than BMF-FJ's, alongside higher completion, shorter restricted turnaround, and lower weighted tardiness.

[P5 exact and ablation evidence](p5_hj_coopt_and_ablation.json)

## P6 · Dynamic shocks and recovery

The bogie-core outage uses R4_Cal because its nested core capacity is explicit and constrained. The outage stops new core service while committed service can finish. Fleet attrition in R3_Cal temporarily withholds new assignments and chain extensions for selected carriers after they finish their committed tours. The R4_Cal surge adds seeded heavy work and forces wheelset rework for a seeded subset. The R5_Cal rush inserts wagons at the shock time with short due allowances. Each seed and shock has a recorded trace digest shared across the four policies. The capacity outages ran from simulation time `21600` s to `28800` s. The attrition trace withdrew 8 of 40 carriers. The heavy surge added 8 wagons and the rush added 4 with due allowances of `6000` s.

Recovery uses the total offered backlog, including work waiting for admission. It begins at the first of three consecutive five-minute observations after the shock that fall inside the minimum-to-maximum backlog band from the preceding hour. Runs with no observed return by the horizon are right-censored. Recovery means use cases with observed recovery, with censoring counts reported alongside them. Worst-class on-time and turnaround can identify different repair classes. [Shock runner](run_p6_dynamic_shocks.py)

All 80 runs (20 matched shock-seed blocks across 4 policies) passed the guarded safety and custody checks. The cohort endpoints include the inserted orders for the demand shocks. Recovery is reported separately from throughput/service endpoints; a `0 s` observed recovery (as in `S2_FleetAttrition20pct` for `HJ_CoOpt_Full`) means offered backlog already remained within the pre-shock band across the first three consecutive 5-minute windows immediately after the shock ended.

| Shock | Policy | Restricted turnaround (s) | Completion ratio | On-time ratio | Weighted tardiness (s) | Mean observed recovery (s) | Censored out of 5 | Mean worst-class on-time ratio | Mean worst-class turnaround (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1_BogieBayOutage | FIFO_Nearest | 23403.4104 | 0.5333333333333333 | 0.29333333333333333 | 10143.149377777778 | 23700 | 3 | 0.09952380952380953 | 24881.325081411676 |
| S1_BogieBayOutage | SPT_Nearest | 23983.417866666667 | 0.4711111111111111 | 0.28444444444444444 | 12431.039999999999 | — | 5 | 0.12174603174603174 | 25582.893162924032 |
| S1_BogieBayOutage | BMF_FJ_Coupled | 25574.21382222222 | 0.5022222222222222 | 0.20444444444444446 | 14712.157333333333 | — | 5 | 0.09619047619047619 | 27366.115690048748 |
| S1_BogieBayOutage | HJ_CoOpt_Full | 20594.206133333333 | 0.7288888888888889 | 0.40444444444444444 | 4197.4184000000005 | 22920 | 0 | 0.16936507936507936 | 22102.38936231884 |
| S2_FleetAttrition20pct | FIFO_Nearest | 23531.389473684212 | 0.531578947368421 | 0.2894736842105263 | 12383.715789473685 | 4125 | 1 | 0.2894736842105263 | 23531.389473684212 |
| S2_FleetAttrition20pct | SPT_Nearest | 23838.184210526317 | 0.5368421052631579 | 0.2789473684210526 | 12955.084210526316 | 4350 | 1 | 0.2789473684210526 | 23838.184210526317 |
| S2_FleetAttrition20pct | BMF_FJ_Coupled | 22739.947368421053 | 0.4631578947368421 | 0.2894736842105263 | 12193.463157894737 | — | 5 | 0.2894736842105263 | 22739.947368421053 |
| S2_FleetAttrition20pct | HJ_CoOpt_Full | 14750.536842105263 | 0.8210526315789474 | 0.7263157894736842 | 645.0 | 0 | 0 | 0.7263157894736842 | 14750.536842105263 |
| S3_HeavyReworkSurge | FIFO_Nearest | 26448.285396226416 | 0.3320754716981132 | 0.24528301886792453 | 18017.540188679246 | — | 5 | 0.09952380952380953 | 27619.667768585834 |
| S3_HeavyReworkSurge | SPT_Nearest | 25586.006943396227 | 0.36226415094339626 | 0.24528301886792453 | 15325.80275471698 | — | 5 | 0.09952380952380953 | 26880.45306362071 |
| S3_HeavyReworkSurge | BMF_FJ_Coupled | 27270.707735849057 | 0.39245283018867927 | 0.1660377358490566 | 18673.89633962264 | — | 5 | 0.07665024630541872 | 29043.14897014029 |
| S3_HeavyReworkSurge | HJ_CoOpt_Full | 22424.932226415094 | 0.5962264150943396 | 0.33584905660377357 | 8018.342150943396 | — | 5 | 0.16936507936507936 | 24385.82459836844 |
| S4_UrgentRushInsertion | FIFO_Nearest | 26163.848481057972 | 0.4 | 0.20500000000000002 | 19311.349387197828 | 600 | 4 | 0.07929292929292929 | 28216.77051770511 |
| S4_UrgentRushInsertion | SPT_Nearest | 26795.81913047881 | 0.41500000000000004 | 0.20500000000000002 | 20591.082127324345 | 600 | 4 | 0.07929292929292929 | 28831.027782711713 |
| S4_UrgentRushInsertion | BMF_FJ_Coupled | 24663.551539409644 | 0.535 | 0.2 | 16610.37327502164 | — | 5 | 0.11942110177404294 | 26319.871764674353 |
| S4_UrgentRushInsertion | HJ_CoOpt_Full | 20822.117281780873 | 0.715 | 0.295 | 9603.59740590234 | 33600 | 0 | 0.12341991341991342 | 22653.769300090775 |

On paired seed means across the 20 matched shock-seed blocks, HJ-CoOpt led `completion_ratio`, `on_time_ratio`, `restricted_turnaround_s`, and `weighted_tardiness_s` in each shock, and had zero right-censored recovery runs in `S1_BogieBayOutage`, `S2_FleetAttrition20pct`, and `S4_UrgentRushInsertion`. Recovery after `S3_HeavyReworkSurge` was right-censored in all 5/5 runs for every policy and therefore remains unresolved over the observed horizon.

[P6 paired shock evidence](p6_dynamic_shocks.json)

## P7 · Blind confirmation

P7 covered seeds `10101` through `10120`, with 20 paired observations per comparison and 400 runs in total. Each regime contributed 80 runs across the full policy and three comparators. The protocol SHA-256 is `fc2b5bd2796bb9e5888d57b668a6abb528db348097a1dbbb258b03b430e744f8`. [P7 blind evidence](p7_blind_confirmation.json) · [Sealed protocol](p7_frozen_protocol.spec)

The preregistered deltas subtract the comparator from HJ-CoOpt. Lower turnaround and weighted tardiness and higher completion and on-time are favorable. The pointwise intervals use a paired Student t interval and a percentile bootstrap with 10000 paired resamples. The exact two-sided Wilcoxon signed-rank difference tests use sign permutations, midranks for ties, and zero removal. The one-sided signed-rank non-inferiority test uses the favorable direction and the prespecified margin. The JSON includes raw p-values and difference-only Holm-adjusted p-values. Decisions use Holm–Bonferroni across the 120 difference and non-inferiority tests at familywise alpha `0.05`. Superiority and inferiority also require both intervals to clear zero in the corresponding direction. Non-inferiority requires the adverse bound from each interval to clear the margin.

| Endpoint | Non-inferiority margin |
| --- | --- |
| Restricted turnaround (s) | 900.0 |
| Completion ratio | 0.05 |
| On-time ratio | 0.05 |
| Weighted tardiness (s) | 1800.0 |

Of the 60 comparisons, 50 met superiority, **zero showed Holm-significant adverse differences** (`0/60` inferiority), and 58 met non-inferiority. The remaining 10 difference comparisons were inconclusive under the prespecified rule. In R1, HJ-CoOpt met non-inferiority alone on completion and on-time against FIFO and SPT, and on completion and weighted tardiness against BMF-FJ. Restricted turnaround and on-time against BMF-FJ in R1 were inconclusive for both superiority and non-inferiority. Against BMF-FJ in R2_Cal, restricted turnaround and on-time met non-inferiority alone (`on_time_ratio` estimate `-0.0175` / `-1.75 pp`, with pointwise intervals favoring BMF-FJ, joint Holm difference test inconclusive at `p=0.4565`, and non-inferiority met at `p=0.0023`). R3_Cal, R4_Cal, and R5_Cal met superiority on every endpoint against every comparator.

| Regime | Comparator | Superior | Inferior | Non-inferior |
| --- | --- | --- | --- | --- |
| R1 | FIFO_Nearest | 2 | 0 | 4 |
| R1 | SPT_Nearest | 2 | 0 | 4 |
| R1 | BMF_FJ_Coupled | 0 | 0 | 2 |
| R2_Cal | FIFO_Nearest | 4 | 0 | 4 |
| R2_Cal | SPT_Nearest | 4 | 0 | 4 |
| R2_Cal | BMF_FJ_Coupled | 2 | 0 | 4 |
| R3_Cal | FIFO_Nearest | 4 | 0 | 4 |
| R3_Cal | SPT_Nearest | 4 | 0 | 4 |
| R3_Cal | BMF_FJ_Coupled | 4 | 0 | 4 |
| R4_Cal | FIFO_Nearest | 4 | 0 | 4 |
| R4_Cal | SPT_Nearest | 4 | 0 | 4 |
| R4_Cal | BMF_FJ_Coupled | 4 | 0 | 4 |
| R5_Cal | FIFO_Nearest | 4 | 0 | 4 |
| R5_Cal | SPT_Nearest | 4 | 0 | 4 |
| R5_Cal | BMF_FJ_Coupled | 4 | 0 | 4 |

### Exact paired results

The tables reproduce the stored means, intervals, and p-values used in the global decision rule. The JSON also contains the individual seed differences.

#### R1

| Comparator | Endpoint | HJ mean | Comparator mean | Paired mean delta | Paired t 95% CI | Paired bootstrap 95% CI | Joint Holm difference p | Joint Holm non-inferiority p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIFO_Nearest | Restricted turnaround (s) | 9193.652 | 11703.262 | -2509.61 | [-3092.334345262604, -1926.8856547373962] | [-3028.8896499999996, -1960.5426] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Completion ratio | 1.0 | 1.0 | 0.0 | [0.0, 0.0] | [0.0, 0.0] | 1.0 | 0.00011444091796875 | Non-inferior |
| FIFO_Nearest | On-time ratio | 0.34500000000000003 | 0.277 | 0.068 | [-0.002662100069026549, 0.13866210006902657] | [0.004000000000000006, 0.13400000000000004] | 0.45654296875 | 0.0180511474609375 | Non-inferior |
| FIFO_Nearest | Weighted tardiness (s) | 4607.782 | 9361.894 | -4754.112 | [-5750.6390339448935, -3757.5849660551066] | [-5631.46545, -3803.4241999999995] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Restricted turnaround (s) | 9193.652 | 11926.381 | -2732.729 | [-3405.530822548857, -2059.9271774511426] | [-3349.4425499999998, -2117.754325] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Completion ratio | 1.0 | 1.0 | 0.0 | [0.0, 0.0] | [0.0, 0.0] | 1.0 | 0.00011444091796875 | Non-inferior |
| SPT_Nearest | On-time ratio | 0.34500000000000003 | 0.276 | 0.069 | [-0.001470959910386413, 0.13947095991038644] | [0.006000000000000002, 0.135] | 0.42775726318359375 | 0.016675949096679688 | Non-inferior |
| SPT_Nearest | Weighted tardiness (s) | 4607.782 | 9807.274 | -5199.492 | [-6337.019473386082, -4061.9645266139187] | [-6231.46795, -4143.58775] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Restricted turnaround (s) | 9193.652 | 9521.097 | -327.445 | [-1218.4057265293222, 563.5157265293221] | [-1133.6674, 495.35560000000004] | 1.0 | 0.10308837890625 | Inconclusive |
| BMF_FJ_Coupled | Completion ratio | 1.0 | 1.0 | 0.0 | [0.0, 0.0] | [0.0, 0.0] | 1.0 | 0.00011444091796875 | Non-inferior |
| BMF_FJ_Coupled | On-time ratio | 0.34500000000000003 | 0.34600000000000003 | -0.0010000000000000007 | [-0.08987605316856047, 0.08787605316856047] | [-0.083, 0.07902499999999965] | 1.0 | 0.9336318969726562 | Inconclusive |
| BMF_FJ_Coupled | Weighted tardiness (s) | 4607.782 | 5331.1 | -723.318 | [-2228.026513725554, 781.3905137255542] | [-2088.7349499999996, 670.7439499999997] | 1.0 | 0.014891624450683594 | Non-inferior |

#### R2_Cal

| Comparator | Endpoint | HJ mean | Comparator mean | Paired mean delta | Paired t 95% CI | Paired bootstrap 95% CI | Joint Holm difference p | Joint Holm non-inferiority p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIFO_Nearest | Restricted turnaround (s) | 20078.34125 | 24538.9725 | -4460.63125 | [-5388.821777838717, -3532.4407221612832] | [-5339.234875, -3674.1342500000005] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Completion ratio | 0.71375 | 0.48125 | 0.2325 | [0.17186928956590647, 0.29313071043409356] | [0.17750000000000005, 0.28874999999999995] | 0.0001316070556640625 | 0.0001316070556640625 | Superior, Non-inferior |
| FIFO_Nearest | On-time ratio | 0.29375 | 0.2325 | 0.06125 | [0.04064064810661447, 0.08185935189338553] | [0.04375, 0.08124999999999999] | 0.000240325927734375 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Weighted tardiness (s) | 7771.55 | 16317.575 | -8546.025 | [-10319.820913910002, -6772.2290860899975] | [-10240.78775, -7040.308562500001] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Restricted turnaround (s) | 20078.34125 | 25010.35625 | -4932.015 | [-6291.460151351788, -3572.5698486482124] | [-6384.35321875, -3873.6076562500007] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Completion ratio | 0.71375 | 0.455 | 0.25875 | [0.18404543193048178, 0.3334545680695182] | [0.195, 0.3325] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | On-time ratio | 0.29375 | 0.21 | 0.08375 | [0.05331603965385473, 0.11418396034614528] | [0.05621875000000002, 0.1125] | 0.001678466796875 | 0.0001316070556640625 | Superior, Non-inferior |
| SPT_Nearest | Weighted tardiness (s) | 7771.55 | 17312.357500000002 | -9540.8075 | [-12051.11352083948, -7030.501479160521] | [-12214.459187499999, -7601.0276875] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Restricted turnaround (s) | 20078.34125 | 20298.06625 | -219.725 | [-578.0078358782696, 138.55783587826963] | [-547.14059375, 105.07412499999967] | 1.0 | 0.0001316070556640625 | Non-inferior |
| BMF_FJ_Coupled | Completion ratio | 0.71375 | 0.66625 | 0.0475 | [0.03386571766804353, 0.061134282331956474] | [0.03500000000000001, 0.06000000000000001] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | On-time ratio | 0.29375 | 0.31125 | -0.0175 | [-0.03409029511050786, -0.0009097048894921404] | [-0.0325, -0.0024999999999999996] | 0.45654296875 | 0.0023193359375 | Non-inferior |
| BMF_FJ_Coupled | Weighted tardiness (s) | 7771.55 | 8698.245 | -926.695 | [-1423.7080229285277, -429.6819770714724] | [-1389.1983125000002, -483.8024375000001] | 0.01361083984375 | 0.00011444091796875 | Superior, Non-inferior |

#### R3_Cal

| Comparator | Endpoint | HJ mean | Comparator mean | Paired mean delta | Paired t 95% CI | Paired bootstrap 95% CI | Joint Holm difference p | Joint Holm non-inferiority p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIFO_Nearest | Restricted turnaround (s) | 15077.693421052632 | 24682.71052631579 | -9605.01710526316 | [-10714.100241478649, -8495.93396904767] | [-10641.404375000015, -8598.102401315793] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Completion ratio | 0.8421052631578947 | 0.5473684210526316 | 0.29473684211 | [0.25587177779857717, 0.33360190642142284] | [0.2592105263250001, 0.328947368435] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | On-time ratio | 0.6921052631578948 | 0.25263157894736843 | 0.43947368421 | [0.3973553824414712, 0.48159198597852876] | [0.401315789475, 0.47763157894499997] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Weighted tardiness (s) | 678.5815789473684 | 14682.873684210526 | -14004.292105263155 | [-15995.49476796514, -12013.089442561171] | [-15866.617236842094, -12202.29618421053] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Restricted turnaround (s) | 15077.693421052632 | 23832.12894736842 | -8754.435526315785 | [-10093.866237107779, -7415.004815523791] | [-10025.35095394737, -7599.996151315791] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Completion ratio | 0.8421052631578947 | 0.5618421052631579 | 0.28026315789 | [0.2355386028813513, 0.3249877128986487] | [0.23947368420500004, 0.31973684211000003] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | On-time ratio | 0.6921052631578948 | 0.28157894736842104 | 0.410526315785 | [0.36797427930118065, 0.4530783522688193] | [0.37368421051999995, 0.44999999999] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Weighted tardiness (s) | 678.5815789473684 | 13174.27894736842 | -12495.69736842105 | [-14892.156568179058, -10099.238168663042] | [-14802.90453947368, -10459.20401315789] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Restricted turnaround (s) | 15077.693421052632 | 22285.494736842105 | -7207.801315789485 | [-7584.949330367927, -6830.653301211042] | [-7550.883486842113, -6871.747993421061] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Completion ratio | 0.8421052631578947 | 0.47105263157894733 | 0.371052631565 | [0.3561548630212733, 0.3859504001087267] | [0.35657894735499995, 0.38289473683499997] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | On-time ratio | 0.6921052631578948 | 0.3092105263157895 | 0.38289473685 | [0.3657193690491254, 0.40007010465087456] | [0.36578947370000003, 0.3986842105250001] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Weighted tardiness (s) | 678.5815789473684 | 11504.015789473684 | -10825.434210526315 | [-11368.660675967341, -10282.207745085288] | [-11329.360065789477, -10341.149802631573] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |

#### R4_Cal

| Comparator | Endpoint | HJ mean | Comparator mean | Paired mean delta | Paired t 95% CI | Paired bootstrap 95% CI | Joint Holm difference p | Joint Holm non-inferiority p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIFO_Nearest | Restricted turnaround (s) | 20272.989388888887 | 24579.84352222222 | -4306.854133333345 | [-5090.253016198395, -3523.455250468295] | [-5062.193354444452, -3625.3095800000087] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Completion ratio | 0.7233333333333333 | 0.48666666666666664 | 0.23666666667 | [0.18647275061290675, 0.28686058272709325] | [0.19333333334, 0.28333333333500005] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | On-time ratio | 0.4211111111111111 | 0.26222222222222225 | 0.158888888895 | [0.12903530718649325, 0.18874247060350674] | [0.13333333334, 0.18666666667499998] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Weighted tardiness (s) | 3390.1561555555554 | 14214.774988888888 | -10824.61883333333 | [-12940.790951109184, -8708.446715557477] | [-12930.04010972222, -9031.481807222228] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Restricted turnaround (s) | 20272.989388888887 | 24376.5953 | -4103.60591111112 | [-4828.690884955549, -3378.5209372666905] | [-4783.836236666681, -3471.4038252777755] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Completion ratio | 0.7233333333333333 | 0.5211111111111111 | 0.202222222225 | [0.1476146769513455, 0.2568297674986545] | [0.15333333333000002, 0.251111111125] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | On-time ratio | 0.4211111111111111 | 0.2644444444444444 | 0.156666666675 | [0.1308636774838864, 0.18246965586611363] | [0.13333333334500003, 0.17999999999500002] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Weighted tardiness (s) | 3390.1561555555554 | 13557.667055555556 | -10167.510900000005 | [-12219.96437171055, -8115.0574282894595] | [-12113.539906666683, -8382.720031944447] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Restricted turnaround (s) | 20272.989388888887 | 25009.346155555555 | -4736.356766666655 | [-5079.11756353155, -4393.59596980176] | [-5059.317768888882, -4445.560926944437] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Completion ratio | 0.7233333333333333 | 0.5233333333333333 | 0.19999999999 | [0.1815181461042504, 0.21848185387574962] | [0.18222222222, 0.21555555554000003] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | On-time ratio | 0.4211111111111111 | 0.22555555555555556 | 0.195555555555 | [0.1725211046660539, 0.21859000644394613] | [0.174444444445, 0.21666666667000004] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Weighted tardiness (s) | 3390.1561555555554 | 13241.9684 | -9851.812244444445 | [-10633.058081440333, -9070.566407448558] | [-10589.177196666657, -9179.218686666663] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |

#### R5_Cal

| Comparator | Endpoint | HJ mean | Comparator mean | Paired mean delta | Paired t 95% CI | Paired bootstrap 95% CI | Joint Holm difference p | Joint Holm non-inferiority p | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIFO_Nearest | Restricted turnaround (s) | 19253.244467856504 | 22989.140560081334 | -3735.89609222482 | [-4402.48799052616, -3069.304193923481] | [-4366.17100109842, -3140.858583631632] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Completion ratio | 0.7888888888888889 | 0.6222222222222222 | 0.166666666685 | [0.11969826723707566, 0.21363506613292432] | [0.12361111113999997, 0.20972222223012502] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | On-time ratio | 0.32916666666666666 | 0.2388888888888889 | 0.09027777778 | [0.04897801027643041, 0.13157754528356957] | [0.05277777778, 0.12916666666999999] | 0.003631591796875 | 0.00011444091796875 | Superior, Non-inferior |
| FIFO_Nearest | Weighted tardiness (s) | 4616.436314653514 | 11967.477587684016 | -7351.0412730305 | [-8844.183452715055, -5857.8990933459445] | [-8777.380714004496, -6068.9816109327885] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Restricted turnaround (s) | 19253.244467856504 | 23184.535949701698 | -3931.291481845195 | [-4661.8784440779555, -3200.7045196124345] | [-4680.682939685785, -3339.950704208558] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Completion ratio | 0.7888888888888889 | 0.6097222222222222 | 0.17916666668 | [0.13061972425820184, 0.22771360910179816] | [0.136111111125, 0.2236458333567495] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | On-time ratio | 0.32916666666666666 | 0.24861111111111112 | 0.080555555555 | [0.041463230596393646, 0.11964788051360636] | [0.045833333335000004, 0.118055555555] | 0.003021240234375 | 0.00011444091796875 | Superior, Non-inferior |
| SPT_Nearest | Weighted tardiness (s) | 4616.436314653514 | 12162.533814741308 | -7546.09750008779 | [-9172.599318554156, -5919.595681621424] | [-9271.39374076627, -6297.947918360142] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Restricted turnaround (s) | 19253.244467856504 | 21991.34344712894 | -2738.098979272425 | [-3112.580928187008, -2363.617030357842] | [-3069.974828723048, -2385.211494640346] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Completion ratio | 0.7888888888888889 | 0.6916666666666667 | 0.09722222222 | [0.07354939136165217, 0.12089505307834783] | [0.07638888888999999, 0.11944444443000002] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | On-time ratio | 0.32916666666666666 | 0.2388888888888889 | 0.09027777779 | [0.06501443160862888, 0.11554112397137112] | [0.06666666668000001, 0.112500000015] | 0.0001678466796875 | 0.00011444091796875 | Superior, Non-inferior |
| BMF_FJ_Coupled | Weighted tardiness (s) | 4616.436314653514 | 9678.207895104164 | -5061.771580450645 | [-5705.258392527806, -4418.284768373484] | [-5640.640100832763, -4453.447458825919] | 0.0001316070556640625 | 0.00011444091796875 | Superior, Non-inferior |

### Safety and material accounting

All 400 P7 runs satisfied each safety invariant. BOM coverage was evaluated on completed wagons, with a non-vacuous completed cohort in every run. These checks cover the observed F1/F2 simulation and its modeled custody events.

| Safety field | Observed |
| --- | --- |
| max_collisions | 0 |
| max_deadlocks | 0 |
| max_infeasible | 0 |
| strict_conservation_all_ok | true |
| min_completed_wagon_bom_coverage | 1.0 |

## Reproduction and integrity

Run the Python modules under `experiments.v260_integrated_prod_logistics` from the project root. `run_p2_recal_and_diag`, `run_p5_hj_coopt`, and `run_p6_dynamic_shocks` reproduce their stage artifacts. `run_p7_blind_confirmation --freeze-only` seals the protocol. Running `run_p7_blind_confirmation` resumes from validated per-regime checkpoints when present. The sealed protocol stores the seed list, complete regime and policy specifications, analysis settings, and SHA-256 hashes of the runtime and input files. The protocol seal hashes the inner specification encoded as canonical UTF-8 JSON with sorted keys and compact separators. The manifest hashes the exact bytes of the six result files.

The final manifest verified all six JSON digests. The combined Plan v14, v2.5.1 P0, Plan v13, and Plan v12 pytest gates passed. The finalized P7 artifact and protocol seal were verified before removal of the temporary per-regime checkpoints.

[SHA-256 manifest](manifest.sha256)
