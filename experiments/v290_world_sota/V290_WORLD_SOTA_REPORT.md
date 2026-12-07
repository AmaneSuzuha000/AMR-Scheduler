# v2.9.0 World-SOTA Convergence Report (Plan v18)

## 1. Custody & Governance

- **Runtime Defaults & HIL Status**: Live defaults remain `traffic_planner_mode='T0_contiguous'` and `enable_traffic_production_feedback=False`; hardware status remains `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`.
- **Frozen Protocol SHA-256**: `21a440c8b56ec0eabc1f8810fba8e1ce12f772b4570ebf37bf1ff8d33d43e5ed`
- **Case Plan SHA-256**: `d19b1e710064c8b559d309bbbe32067d40a6d88eff94c74b93c3d58f9bb4538f`
- Blind confirmation used `10901..10920` (20 unseen seeds, 610 total runs, 0 safety failures).
- Panel coverage recorded `panel_complete=True`, 0 missing cases, and 0 duplicate cases.
- 490/490 Suite A production runs passed all safety, G3, conservation, BOM, and physical CBF shield gates (0 unapplied CBF interventions). 120/120 Suite B saturated-traffic runs passed all applicable traffic, G3, and conservation invariants (`bom_gate_applicable=False`, `physical_shield_evaluated=False`).
- Exact joint shop scaling covered 40 instances across `W in [3, 4, 5, 6, 8, 10, 12, 15]` (15s single-thread search vs 60s CP-SAT reference, 0 verifier violations, 0 negative bound gaps).

## 2. Dual-Track Pre-Registered Blind Confirmation Scorecards

### 2.1 Combined Conjunctive Dual-Track Promotion (`I5`)

| Arm | Mapped Traffic Mode | Suite A (`R1..R5_Cal`) | Suite B Harms (Tree + Cyclic) | Suite B Cyclic Superiority | Combined Dual-Track Decision |
| --- | --- | --- | --- | --- | --- |
| `T3_EACPSIPP` | `T3_ea_cpsipp` | **I5_ELIGIBLE** | railway01/deadhead_per_completed_transport_s | jobs_per_hour, reservation_wait_share, mean_traveling | **HOLD / INCONCLUSIVE** |
| `T6_ClosedLoop` | `T6_sgm_memir` | **I5_ELIGIBLE** | None (0) | reservation_wait_share, mean_traveling | **I5_ELIGIBLE** |
| `T6_SGM_MEMIR` | `T6_sgm_memir` | **I5_ELIGIBLE** | None (0) | reservation_wait_share, mean_traveling | **I5_ELIGIBLE** |

### 2.2 Suite A Railway Production Scorecard (`R1..R5_Cal`, 20 Blind Seeds)

| Arm | Decision | Safety | Completion NI Regimes | Adjusted Harms (Major) | Adjusted Superiority |
| --- | --- | --- | --- | --- | --- |
| `T3_EACPSIPP` | **I5_ELIGIBLE** | `True` | 5/5 | None (0) | R2_Cal/restricted_turnaround_from_arrival_s, R4_Cal/restricted_turnaround_from_arrival_s |
| `T6_ClosedLoop` | **I5_ELIGIBLE** | `True` | 5/5 | None (0) | R2_Cal/restricted_turnaround_from_arrival_s, R4_Cal/restricted_turnaround_from_arrival_s |
| `T6_SGM_MEMIR` | **I5_ELIGIBLE** | `True` | 5/5 | None (0) | R2_Cal/restricted_turnaround_from_arrival_s, R4_Cal/restricted_turnaround_from_arrival_s |

### 2.3 Suite B Saturated High-Concurrency Traffic (`railway03_slp` Tree & `railway01` Cyclic, 100 AGVs, 7200s, 20 Blind Seeds)

| Topology | Arm | Jobs/h | Deadhead/Transport (s) | Wait Share | Mean Traveling | p50 Latency (ms) | Holm Superiority vs T0 | Holm Harms vs T0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `railway03_slp` | `T0_contiguous` | 18.65 | 317.22 | 0.9741 | 2.260 | 30.2 | Baseline | Baseline |
| `railway03_slp` | `T3_ea_cpsipp` | 19.00 | 317.83 | 0.9735 | 2.305 | 76.6 | None | None (0) |
| `railway03_slp` | `T6_sgm_memir` | 19.00 | 317.83 | 0.9735 | 2.305 | 65.3 | None | None (0) |
| `railway01` | `T0_contiguous` | 31.18 | 291.02 | 0.7635 | 4.016 | 9.1 | Baseline | Baseline |
| `railway01` | `T3_ea_cpsipp` | 36.73 | 310.87 | 0.7083 | 4.971 | 140.2 | jobs_per_hour, reservation_wait_share, mean_traveling | deadhead_per_completed_transport_s |
| `railway01` | `T6_sgm_memir` | 32.05 | 294.47 | 0.7521 | 4.215 | 74.9 | reservation_wait_share, mean_traveling | None (0) |

#### Cyclic `railway01` Direct Paired Comparison: `T6_sgm_memir` vs `T3_ea_cpsipp`

- `jobs_per_hour` mean delta `-4.675` (`T6=32.050` vs `T3=36.725`), Holm `p=0.0007515`, 95% t-CI `[-5.186, -4.164]`.
- `T6_sgm_memir` reduced mean deadhead inflation above `T0_contiguous` by 82.6% versus `T3_ea_cpsipp` (-16.40 s/transport, Holm `p=0.000751495361328125`, 95% t-CI `[-17.624, -15.168]`).
- `reservation_wait_share` mean delta `+0.044` (`T6=0.752` vs `T3=0.708`), Holm `p=0.0007515`, 95% t-CI `[+0.040, +0.048]`.
- `mean_traveling` mean delta `-0.756` (`T6=4.215` vs `T3=4.971`), Holm `p=0.0007515`, 95% t-CI `[-0.820, -0.692]`.
- `peak_traveling` mean delta `-0.600` (`T6=7.350` vs `T3=7.950`), Holm `p=0.6427`, 95% t-CI `[-0.880, -0.320]`.
- `eligible_job_max_wait_s` mean delta `+0.000` (`T6=7200.000` vs `T3=7200.000`), Holm `p=1`, 95% t-CI `[+0.000, +0.000]`.

### 2.4 Suite A Descriptive Natural-Activation Exposure (`D1` & `D2`, 5 Blind Seeds)

| Cell | Arm | CVCR Evals | CVCR Accepted | PDG Detected | PDG Escapes | Preventive Defers |
| --- | --- | --- | --- | --- | --- | --- |
| `D1_BurstyRushCongestion` | `HJ_CoOpt_v260` | 0 | 0 | 0 | 0 | 0 |
| `D1_BurstyRushCongestion` | `T6_ClosedLoop` | 22 | 13 | 0 | 0 | 0 |
| `D1_BurstyRushCongestion` | `T6_SGM_MEMIR` | 0 | 0 | 0 | 0 | 0 |
| `D2_StockoutCorridorDegradation` | `HJ_CoOpt_v260` | 0 | 0 | 6 | 0 | 0 |
| `D2_StockoutCorridorDegradation` | `T6_ClosedLoop` | 0 | 0 | 6 | 5 | 24 |
| `D2_StockoutCorridorDegradation` | `T6_SGM_MEMIR` | 0 | 0 | 8 | 0 | 0 |

## 3. W2 Exact-Certified `CRC-LNS v2.9.0` Scaling (`W in {3..15}`, 40 Instances)

- **Overall Wins/Ties/Losses (`v2.9.0 15s` vs `v2.8.0 15s`)**: `31/9/0`
- **Overall Wins/Ties/Losses (`v2.9.0 15s` vs `CP-SAT 60s`)**: `20/17/3`
- **Large-Scale (`W=8..15`) Mean Objective Delta**: `-1581.2` vs `v2.8.0`, `-2265.1` vs `CP-SAT 60s`
- **Exact Lower-Bound Soundness**: `optimal_instances=12`, `all_ti_lp_le_exact_opt=True`, `negative_bound_gaps=0`
- **Matched-Trace Incremental Parity**: `9600` moves, `0` mismatches, `2.385x` mean / `2.346x` setup-inclusive / `1.974x` p99 speedup

- **TI-LP Only** averages the Sousa-Wolsey time-indexed LP bound at each width. **Composite LB v2.9.0** averages `max(v2.8.0 cuts, Sousa-Wolsey TI-LP) + c * deadhead_lower_bound`. `deadhead_lower_bound` uses per-task minimum transitions with a fleet-size correction.

| W | n | LB v2.8.0 | TI-LP Only | Composite LB v2.9.0 | LB Gain | Ref 60s | CRC-LNS v2.8.0 (15s) | CRC-LNS v2.9.0 (15s) | Delta (v290-v280) | Certified Gap v2.9.0 | Bay/AGV Swaps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `3` | 5 | 889.6 | 876.4 | **898.6** | +1.0% | 928.8 | 928.8 | **928.8** | +0.0 | 0.0% | 0/1 |
| `4` | 5 | 1108.8 | 1082.6 | **1120.8** | +1.1% | 1164.8 | 1165.0 | **1164.8** | -0.2 | 0.0% | 0/0 |
| `5` | 5 | 1064.0 | 1012.8 | **1079.0** | +1.4% | 1158.6 | 1171.8 | **1158.6** | -13.2 | 0.7% | 0/2 |
| `6` | 5 | 1176.0 | 1119.6 | **1201.2** | +2.1% | 1328.4 | 1438.4 | **1334.4** | -104.0 | 1.2% | 0/0 |
| `8` | 5 | 1288.0 | 1572.2 | **1655.8** | +28.6% | 2759.8 | 2417.8 | **1930.2** | -487.6 | 14.8% | 1/1 |
| `10` | 5 | 1548.8 | 2212.6 | **2284.6** | +47.5% | 4318.2 | 3670.6 | **2756.6** | -914.0 | 18.1% | 0/0 |
| `12` | 5 | 1867.2 | 3577.4 | **3657.0** | +95.9% | 7134.6 | 6492.0 | **4474.0** | -2018.0 | 21.1% | 4/1 |
| `15` | 5 | 2284.8 | 6305.4 | **6370.4** | +178.8% | 11883.4 | 10779.8 | **7874.8** | -2905.0 | 20.5% | 1/0 |
