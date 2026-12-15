# Stage B+ — Mathematical Closure, Compute-Budget Audit & Convergence Pruning Report

- **Status**: `STAGE_BPLUS_CLOSURE_COMPLETE` · Pilot dataset is **`EXPLORATORY_PILOT_NOT_CONFIRMATORY`** (development seeds only; zero sealed blind seeds executed).
- **Base Commit**: `c2e291b` (`origin/main`) + Stage B+ closure changeset in working tree.
- **Frozen Benchmark Assets**: `0 diff` across `scenes/benchmarks/v1/**`, `scenes/rail_freight_workshop_v1.json`, and `tools/wheelset_scene/workshop_v2_layout.py`.
- **Raw Machine Artifacts**:
  - [stage_bplus_pilot.json](stage_bplus_pilot.json) — 63-run orthogonal screening pilot (`3 strata × 3 dev seeds × 7 arms`, `window=7200 s`, `followup=18000 s`, dual compute budget).
  - [stage_bplus_mechanism_trace_R1_19_10023.json](stage_bplus_mechanism_trace_R1_19_10023.json) — 11-arm single-factor causal divergence trace on `R1_19 / seed 10023`.
  - [stage_bplus_is3ap_common.json](stage_bplus_is3ap_common.json) — 4 canonical Level-0 static IS3AP common-subproblem exact CP-SAT + supply-relaxation lower-bound + independent replay records.

---

## 1. Core Research Question & Stage B+ Verdict

AMR-Scheduler converges onto one falsifiable scientific question rather than open-ended platform expansion:

> **Under dynamic disturbances, heterogeneous heavy/light intralogistics resources, shared spatiotemporal conflicts, and irrevocable execution commitments, when and why does joint production–intralogistics optimization outperform strong sequential-decoupled baselines—and can that gain hold under strict online compute budgets and verified hard-constraint closure?**

### Executive Verdict

1. **Mathematical & experimental closure is achieved**:
   - All **54/54** fair-arm pilot runs (`B0_safety`, `B_seq_decoupled`, `A_price`, `A_joint`, `A_temporal`, `A_full`) and **10/10** fair-arm trace runs achieve `constraint_status = PASS` (`0 FAIL`, `0 UNKNOWN`) under the four-state hard-constraint contract (`PASS / FAIL / UNKNOWN / NA`), while historical `B0_frozen` / `B0_legacy` honestly reports `UNKNOWN` (battery/charging disabled) rather than fail-open `PASS`.
   - All **56/56** Stage B+ math-property, contract, IS3AP, taxonomy, wiring, and 6-workbench consistency tests pass under `python -B`, and all **27/27** Stage B+ property/contract tests pass under `python -O -B` (zero assertion-dependent invariants).
   - All **9/9** pilot pairs verify identical exogenous arrival/rework tapes (`paired_tape_equal = True`), and all **4/4** Level-0 IS3AP instances reach `OPTIMAL` with independent replay verification `ok = True`.
2. **Measured performance mandates pruning BEFORE Stage C algorithm redesign**:
   - **`A_joint` (V5 CoRe-Sched M4 double-`deepcopy` gate alone)** achieved **`0.0%` useful-replan ratio** (`0` commits across `1,200` replan triggers and `535` generated candidates in 9 runs), **`0.0 s` objective gain on every single seed**, `1.34×–1.54×` wall-clock overhead, and `m4_p99` latency up to **`4,066.2 ms`**.
   - **`A_temporal` (LNS2-PBS + WinkTPG + Corridor)** caused **`3.11×–5.90×` wall-clock blowup** (`37.00 s` on `R1_19`, `187.72 s` on `R5_Cal_20`, `254.22 s` on `S3_HeavyReworkSurge`), driven overwhelmingly by **LNS2-PBS** (`2,568–24,042` overruns above the `8 ms` wall guard per 3-seed stratum; `lns2_p99 = 28.09–38.55 ms`, vs `wink_p99 = 0.10–0.17 ms`), while **worsening** mean `R1_19` weighted tardiness (`+222.7 s`, `gain/s = -8.87`), `R5_Cal_20` exposure (`+486.9 s`, `gain/s = -3.31`), and `S3` exposure (`+135.3 s`, `gain/s = -0.64`).
   - **`A_full` (V5 + full V400 + T6)** caused **`3.91×–8.47×` wall-clock blowup** (`343.17 s` mean on `R5_Cal_20`), `m4_p99` up to **`13,146.5 ms`**, `m4_useful_replan_ratio = 0.2%–1.4%`, and **worsened `R1_19` mean weighted tardiness by `+1,198.0 s`** (`gain/s = -34.64 s/CPU-s`).
   - **`A_price` (congestion externality + `causal_deta` only)** kept `p99` below the `8 ms` guard (`ext_p99 = 3.20–7.94 ms`, `1.28×–1.84×` wall), with `152 / 64,120` (`0.24%`) tail calls exceeding `8 ms` across the 9 runs (`R1_19`: 2, max `26.35 ms`; `R5_Cal_20`: 38, max `94.22 ms`; `S3_HeavyReworkSurge`: 112, max `63.06 ms`). It improved mean `R1_19` tardiness (`-351.3 s`) and `R5_Cal_20` exposure (`-1,263.4 s`), but worsened `S3` exposure (`+1,786.5 s`) with huge cross-seed variance (`R1_19` paired SD = `4,609.5 s`, 95% CI `[-11,802.9, +11,100.2]`). It is therefore **not** a proved improvement yet—only the sole lightweight coordination signal worth redesigning and stabilizing in Stage C.
3. **Stage C Entry Verdict**: **GO for Stage C (Prune & Redesign)** under a strict default-off isolation of M4 and LNS2-PBS; **NO-GO** for claiming closed-loop superiority or starting Stage F (DRL).

---

## 2. Mathematical Closure & Independent Triage Matrix

All candidate defects from prior internal and external audits were verified against source before editing. Scope-expanding, uncalibrated subsystems (car-body welding/painting/single-car test bays, crew/crane calendars, ERP scrap/replace, 12-field vehicle bureaucracy) and speculative code bloat (unsourced component mass defaults, fragile `_v400_repair_memo` cache) were explicitly rejected or removed.

| Closure Requirement | Authoritative Implementation | Automated Verification | Status |
| --- | --- | --- | --- |
| Four-state hard-constraint evidence (`PASS / FAIL / UNKNOWN / NA`; `UNKNOWN` never auto-`PASS`; 13 required constraints) | [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_contracts.py](../../Tests/test_stage_bplus_contracts.py) | Verified (`-B` & `-O -B`) |
| Station capacity sweep-line per `(block, bay)` + coupled 19-place `WholeLine` wheelset subline audit (`cap=38` total + per-bay `place.capacity`) | [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_contracts.py](../../Tests/test_stage_bplus_contracts.py), 54/54 pilot runs `PASS` | Verified |
| Future-information noninterference (`arrival > engine.now` stripped in `_fork`; `arrival <= start_s` cohort rule) | [cvcr_bridge.py](../../amr_sched/unified_runtime/cvcr_bridge.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified (`-B` & `-O -B`) |
| 4-state inventory conservation (`warehouse + vehicle + bay + consumed = initial + replenished`) & `CustodyStore` lineage/holder audit | [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified |
| Battery SOC physical bounds & reserve threshold (`R3`) | [session.py](../../amr_sched/unified_runtime/session.py), [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified |
| Half-open clearance `[a, b)` & liveness / anti-starvation diagnostics (`max_job_wait_s`, `starvation_count`, `p_wait_exceeded`) | [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified |
| Dynamic rework information revelation (no pre-inspection leakage) | [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified |
| Cross-arm invariant residual-work estimator (`nominal_machine_path_lower_bound_v1_independent_of_controller`) + separated `order_exposure_seconds` / `shop_wip_order_seconds` / `external_backlog_order_seconds` + `offer_cutoff_rule = released_s < offer_cutoff_s` | [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py) | [test_stage_bplus_contracts.py](../../Tests/test_stage_bplus_contracts.py), [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py) | Verified |
| Orthogonal V400 configuration resolution (`requested_config`, `dependency_expanded_config`, `effective_config`, `dependencies`, `warnings`; `legacy_coupled` preserved for `M2-Ext-V4` & Stage B pilot) | [v400_config.py](../../amr_sched/unified_runtime/v400_config.py), [presets.py](../../amr_sched/unified_runtime/presets.py), [session.py](../../amr_sched/unified_runtime/session.py) | [test_stage_bplus_contracts.py](../../Tests/test_stage_bplus_contracts.py), [test_v410_unified_v400_wiring.py](../../Tests/test_v410_unified_v400_wiring.py) | Verified |
| Fair `sequential_decoupled` supply dispatch baseline | [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py), [session.py](../../amr_sched/unified_runtime/session.py) | [test_stage_bplus_is3ap_dispatch.py](../../Tests/test_stage_bplus_is3ap_dispatch.py) | Verified |
| 6-Workbench same-revision consistency across unified API endpoints (`/api/state`, `/api/fleet`, `/api/kitting`, `/api/custody`, `/api/kpi`, `/api/diagnostics`) | [session.py](../../amr_sched/unified_runtime/session.py) | [test_workbench_revision_consistency.py](../../Tests/test_workbench_revision_consistency.py) | Verified (`-B` & `-O -B`) |
| Dual compute budget $B=(B_{\text{work}}, B_{\text{wall}})$ + zero-overhead wall-latency capture + OS peak RSS (`K32GetProcessMemoryInfo` / `getrusage`, zero `tracemalloc`) | [coop_lns2_pbs.py](../../amr_sched/algorithms/coop_lns2_pbs.py), [wink_tpg.py](../../amr_sched/algorithms/wink_tpg.py), [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py), [benchmark_stage_bplus.py](../../tools/benchmark_stage_bplus.py) | [test_stage_bplus_math_properties.py](../../Tests/test_stage_bplus_math_properties.py), 63-run pilot | Verified |
| Honest payload API without unsourced component mass defaults (`check_physical_payload_fit(..., mass_kg)`) & removal of fragile `_v400_repair_memo` cache | [fleet_taxonomy.py](../../amr_sched/unified_runtime/fleet_taxonomy.py), [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py) | [test_stage_bplus_contracts.py](../../Tests/test_stage_bplus_contracts.py) | Verified |
| Documentation & domain honesty closure (research assumptions vs. onsite facts, `nested_blocks` vs `flat_4branch`, legacy intake-stage naming replaced by `入厂前检与架车分解`, `2.7 t` dynamics test envelope vs `bogie_heavy 12 t / 10 t payload` & ISO 3691-4:2023, CP-SAT bound directions, congestion externality terminology) | [README.md](../../README.md), [README_zh.md](../../README_zh.md), [MODEL_ABSTRACTION_SPEC.md](../MODEL_ABSTRACTION_SPEC.md), [RAILWAY_SMART_OVERHAUL_AGV_SOP.md](../RAILWAY_SMART_OVERHAUL_AGV_SOP.md), [ONSITE_ROBOT_COMMISSIONING_GUIDE.md](../ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | 0 encoding corruptions, 0 stale term hits, all links valid | Verified |

---

## 3. Mechanism Identification: `R1_19 / seed 10023` Causal Divergence

Using the general reusable trace harness [trace_stage_bplus.py](../../tools/trace_stage_bplus.py) (`window=1800 s`, `followup=12600 s`), 11 single-factor arms on identical exogenous tape (`exogenous_tape_sha256` matched across all 11 arms) pinpoint why Stage B's `B1` (`0.0 s` tardiness) dramatically beat `B2` (`1528.0–1568.0 s` tardiness):

| Arm | Status | Wall (s) | Peak RSS (MiB) | Comp | Tardiness (s) | Exposure (s) | M4 (C/G/R) | LNS2 calls (`>8 ms`) | Wink calls | Ext calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `B0_legacy` | `UNKNOWN` | 6.37 | 120.6 | 2 | 1570.0 | 15341.0 | 0/0/0 | 0 (0) | 0 | 0 |
| `B0_safety` | `PASS` | 7.37 | 130.4 | 2 | 1570.0 | 15341.0 | 0/0/0 | 0 (0) | 0 | 0 |
| `no_deta_T6` | `PASS` | 10.66 | 140.3 | 2 | 1570.0 | 15341.0 | 0/0/0 | 0 (0) | 0 | 0 |
| `B1_price_coupled` | `PASS` | 9.73 | 152.7 | 2 | **0.0** | **14118.0** | 0/0/0 | 0 (0) | 0 | 970 |
| `B1_price_only` | `PASS` | 8.07 | 152.7 | 2 | **0.0** | **14118.0** | 0/0/0 | 0 (0) | 0 | 970 |
| `B1_plus_LNS` | `PASS` | 11.72 | 152.7 | 2 | **0.0** | **14118.0** | 0/0/0 | 455 (80) | 0 | 881 |
| `B1_plus_Wink` | `PASS` | 9.81 | 153.8 | 2 | **0.0** | **14118.0** | 0/0/0 | 0 (0) | 970 | 970 |
| `B1_plus_LNS_Wink` | `PASS` | 11.69 | 153.8 | 2 | **0.0** | **14118.0** | 0/0/0 | 455 (87) | 881 | 881 |
| `B1_plus_V5` | `PASS` | 16.81 | 183.7 | 2 | **1568.0** | **15339.0** | 1/25/80 | 0 (0) | 0 | 1395 |
| `B2_full_coupled` | `PASS` | 18.21 | 183.7 | 2 | **1528.0** | **15319.0** | 1/22/74 | 575 (189) | 1093 | 1093 |
| `B2_no_T6` | `PASS` | 16.17 | 183.7 | 2 | **1528.0** | **15319.0** | 1/22/74 | 575 (186) | 1093 | 1093 |

### Exact Root Cause

1. **First effective decision divergence (`index = 0, t = 647.0 s`)**:
   - In `B1_price_only` / `B1_price_coupled` (`V0`, no joint controller), `joint_priorities` is empty, so `causal_deta` ranks `job = 0 (bogie, agent = 0)` ahead of `job = 1 (coupler, agent = 6)` at `t = 647.0 s`. That single ordering shift pulls Wagon 1's bogie/wheelset cycle forward and eliminates the later wheelset-return bottleneck, reducing weighted tardiness from `1,570.0 s -> 0.0 s` (`-1,223.0 s` exposure).
   - Adding `LNS2-PBS`, `WinkTPG`, or both (`B1_plus_LNS_Wink`) leaves the `0.0 s` tardiness unchanged while adding wall-clock overhead (`8.07 s -> 11.69 s`).
   - Turning on **only `V5`** (`B1_plus_V5`) populates `joint_priorities` (ranking `coupler` ahead of `bogie`, identical to `B0`) and **re-sorts dispatch requests AFTER `causal_deta`** in [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py), immediately overwriting `causal_deta`'s decision at `t = 647.0 s` and reverting tardiness from `0.0 s -> 1,568.0 s`—while more than doubling wall time (`8.07 s -> 16.81 s`) and jumping process peak RSS by **`+31.0 MiB`** (`152.7 -> 183.7 MiB`) due to repeated double-`deepcopy` M4 counterfactual forks (`1` commit out of `80` replan triggers / `25` evaluated candidates).
2. **Honest negative finding on M4 no-op precheck**: Adding a lossless exact-equality/inactivity precheck before double-`deepcopy` in [cvcr_bridge.py](../../amr_sched/unified_runtime/cvcr_bridge.py) did **not** speed up `B1_plus_V5` (`16.81 s`), because `24/25` rejected proposals mutated non-empty guidance fields yet still caused zero net executable improvement after full counterfactual rollout. The waste is structural to current M4 counterfactual gating, confirming it must be isolated rather than patched with fragile caches.

---

## 4. Extended 63-Run Orthogonal Screening Pilot (`stage_bplus_pilot.json`)

- **Protocol**: `R1_19`, `R5_Cal_20`, `S3_HeavyReworkSurge` × development seeds `[11021, 11022, 11023]` × 7 arms (`B0_frozen`, `B0_safety` reference, `B_seq_decoupled`, `A_price`, `A_joint`, `A_temporal`, `A_full`), `horizon_s = 7200`, `followup_s = 18000`, `deterministic_v400_budget = True`, `--workers 4`.
- **Integrity**: `9/9` paired tapes identical (`paired_tape_equal = True`); **54/54** fair-arm runs `PASS` (`0 FAIL`, `0 UNKNOWN`); `9/9` `B0_frozen` runs `UNKNOWN` (expected legacy baseline without R3 battery/charging). *Measurement caveat*: under `--workers 4` worker-process reuse, OS `peak_rss_mib` reflects each worker process's lifetime high-water RSS rather than isolated per-run RSS; isolated RSS jumps are separately verified in Section 3 (`120.6 -> 183.7 MiB`).

### 4.1 Per-Stratum Quality, Compute Budget & Tail Latency Summary (3-seed means; `p99` & `max_wait` are stratum maxima; counts are 3-seed totals)

| Stratum | Arm | Wall (s) | vs `B0_safety` | RSS (MiB) | Comp | Tard (s) | Exposure (s) | M4 C/G/R (Ratio) | M4 p99 (ms) | LNS2 calls (`>8 ms`) | LNS2 p99 (ms) | Wink p99 (ms) | Ext p99 (ms) | Max Wait (s) / Starv |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `R1_19` | `B0_frozen` | 10.12 | 0.85× | 127.2 | 5.0 | 5279.3 | 39193.0 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 1700.0 / 0 |
| `R1_19` | `B0_safety` | 11.89 | 1.00× | 150.1 | 5.0 | 5279.3 | 39193.0 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 1700.0 / 0 |
| `R1_19` | `B_seq_decoupled` | 11.90 | 1.00× | 161.2 | 5.0 | 5279.3 | 39193.0 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 1700.0 / 0 |
| `R1_19` | `A_price` | 15.18 | 1.28× | 167.4 | 5.0 | **4928.0** | **39016.3** | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 3.20 | 1659.0 / 0 |
| `R1_19` | `A_joint` | 18.08 | 1.52× | 222.6 | 5.0 | 5279.3 | 39193.0 | **0/97/357 (0.0%)** | 356.5 | 0 (0) | 0.00 | 0.00 | 0.00 | 1700.0 / 0 |
| `R1_19` | `A_temporal` | 37.00 | 3.11× | 222.6 | 5.0 | 5502.0 | 39210.0 | 0/0/0 (0.0%) | 0.0 | 6347 (**2568**) | 28.09 | 0.10 | 0.00 | 2593.0 / 3 |
| `R1_19` | `A_full` | 46.48 | 3.91× | 235.0 | 5.0 | **6477.3** | **39781.7** | 5/116/359 (1.4%) | 1515.4 | 5311 (**1614**) | 25.48 | 0.10 | 3.24 | 2574.0 / 1 |
| `R5_Cal_20` | `B0_frozen` | 37.20 | 0.92× | 208.4 | 6.0 | 0.0 | 54056.9 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 9921.4 / 22 |
| `R5_Cal_20` | `B0_safety` | 40.52 | 1.00× | 220.1 | 6.0 | 0.0 | 54056.9 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 9921.4 / 22 |
| `R5_Cal_20` | `B_seq_decoupled` | 40.68 | 1.00× | 221.8 | 6.0 | 0.0 | 54056.9 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 9921.4 / 22 |
| `R5_Cal_20` | `A_price` | 59.04 | 1.46× | 223.7 | 6.0 | 0.0 | **52793.5** | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 5.48 | 4225.0 / 30 |
| `R5_Cal_20` | `A_joint` | 54.32 | 1.34× | 253.9 | 6.0 | 0.0 | 54056.9 | **0/174/424 (0.0%)** | 527.4 | 0 (0) | 0.00 | 0.00 | 0.00 | 9921.4 / 22 |
| `R5_Cal_20` | `A_temporal` | 187.72 | 4.63× | 253.9 | 6.0 | 0.0 | 54543.7 | 0/0/0 (0.0%) | 0.0 | 22944 (**18285**) | 33.44 | 0.15 | 0.00 | 4573.0 / 26 |
| `R5_Cal_20` | `A_full` | 343.17 | **8.47×** | 265.9 | 6.0 | 0.0 | 53736.5 | 3/229/427 (0.7%) | **13146.5** | 27555 (**23757**) | 47.99 | 0.15 | 5.67 | 6769.6 / 35 |
| `S3_HeavyReworkSurge` | `B0_frozen` | 40.34 | 0.94× | 248.7 | 8.0 | 0.0 | 76760.1 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 5899.2 / 39 |
| `S3_HeavyReworkSurge` | `B0_safety` | 43.12 | 1.00× | 248.7 | 8.0 | 0.0 | 76760.1 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 5899.2 / 39 |
| `S3_HeavyReworkSurge` | `B_seq_decoupled` | 43.69 | 1.01× | 248.7 | 8.0 | 0.0 | 76760.1 | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 0.00 | 5899.2 / 39 |
| `S3_HeavyReworkSurge` | `A_price` | 79.28 | 1.84× | 249.2 | 8.0 | 0.0 | **78546.6** | 0/0/0 (0.0%) | 0.0 | 0 (0) | 0.00 | 0.00 | 7.94 | 5712.8 / 45 |
| `S3_HeavyReworkSurge` | `A_joint` | 66.26 | 1.54× | 274.5 | 8.0 | 0.0 | 76760.1 | **0/264/419 (0.0%)** | **4066.2** | 0 (0) | 0.00 | 0.00 | 0.00 | 5899.2 / 39 |
| `S3_HeavyReworkSurge` | `A_temporal` | 254.22 | 5.90× | 274.5 | 8.0 | 0.0 | 76895.5 | 0/0/0 (0.0%) | 0.0 | 28330 (**24042**) | 38.55 | 0.17 | 0.00 | 5899.2 / 37 |
| `S3_HeavyReworkSurge` | `A_full` | 320.36 | **7.43×** | 286.5 | 8.0 | 0.0 | 75740.3 | 1/262/423 (0.2%) | 1902.6 | 26899 (**23088**) | 44.42 | 0.18 | 7.66 | 5934.7 / 34 |

### 4.2 Paired Effect Sizes, 95% CIs, Compute Efficiency & Power Estimates (vs `B0_safety`, negative delta = improvement)

| Stratum | Arm | Differentiating Metric | Mean Δ | Paired SD | 95% CI | Cohen's $d_z$ | Mean ΔWall (s) | Gain / Extra CPU-s | Lex W/T/L | 80% Power Pairs ($\Delta=300\text{ s}$) |
| --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: |
| `R1_19` | `A_price` | `weighted_tardiness_s` | -351.3 | 4609.5 | `[-11802.9, +11100.2]` | -0.08 | +3.29 | +106.92 | 1/0/2 | 1,854 |
| `R1_19` | `A_joint` | `weighted_tardiness_s` | 0.0 | 0.0 | `[0.0, 0.0]` | 0.00 | +6.18 | 0.00 | 0/3/0 | 0 (zero effect) |
| `R1_19` | `A_temporal` | `weighted_tardiness_s` | +222.7 | 1089.1 | `[-2483.1, +2928.5]` | +0.20 | +25.11 | **-8.87** | 1/0/2 | 104 |
| `R1_19` | `A_full` | `weighted_tardiness_s` | +1198.0 | 3825.6 | `[-8306.1, +10702.1]` | +0.31 | +34.58 | **-34.64** | 1/0/2 | 1,277 |
| `R5_Cal_20` | `A_price` | `order_exposure_seconds` | -1263.4 | 2679.2 | `[-7919.5, +5392.8]` | -0.47 | +18.52 | +68.20 | 2/0/1 | 627 |
| `R5_Cal_20` | `A_joint` | `order_exposure_seconds` | 0.0 | 0.0 | `[0.0, 0.0]` | 0.00 | +13.80 | 0.00 | 0/3/0 | 0 (zero effect) |
| `R5_Cal_20` | `A_temporal` | `order_exposure_seconds` | +486.9 | 800.2 | `[-1501.2, +2475.0]` | +0.61 | +147.20 | **-3.31** | 1/0/2 | 56 |
| `R5_Cal_20` | `A_full` | `order_exposure_seconds` | -320.4 | 539.4 | `[-1660.5, +1019.7]` | -0.59 | +302.65 | +1.06 | 2/0/1 | 26 |
| `S3_HeavyReworkSurge` | `A_price` | `order_exposure_seconds` | +1786.5 | 3574.9 | `[-7094.7, +10667.7]` | +0.50 | +36.16 | **-49.41** | 2/0/1 | 1,115 |
| `S3_HeavyReworkSurge` | `A_joint` | `order_exposure_seconds` | 0.0 | 0.0 | `[0.0, 0.0]` | 0.00 | +23.14 | 0.00 | 0/3/0 | 0 (zero effect) |
| `S3_HeavyReworkSurge` | `A_temporal` | `order_exposure_seconds` | +135.3 | 234.4 | `[-447.0, +717.7]` | +0.58 | +211.10 | **-0.64** | 0/2/1 | 5 |
| `S3_HeavyReworkSurge` | `A_full` | `order_exposure_seconds` | -1019.9 | 2502.1 | `[-7236.0, +5196.3]` | -0.41 | +277.24 | +3.68 | 2/0/1 | 546 |

Per-seed `R1_19` weighted tardiness exposes the cross-seed instability masked by means:
- `seed 11021`: `B0_safety = 3258.0`, `A_price = 6488.0` (`+3230.0`), `A_joint = 3258.0`, `A_temporal = 3318.0`, `A_full = 8652.0` (`+5394.0`).
- `seed 11022`: `B0_safety = 7800.0`, `A_price = 2248.0` (`-5552.0`), `A_joint = 7800.0`, `A_temporal = 7024.0`, `A_full = 5704.0` (`-2096.0`).
- `seed 11023`: `B0_safety = 4780.0`, `A_price = 6048.0` (`+1268.0`), `A_joint = 4780.0`, `A_temporal = 6164.0`, `A_full = 5076.0` (`+296.0`).

### 4.3 Critical Experimental-Design Diagnostics for Stage C

1. **`B_seq_decoupled == B0_safety` across all 9 cases (`0.0 s` delta)**: Default opening workshop inventory in these 3 strata prevented acute ASRS replenishment contention with production AGVs. Stage C must add an explicit tight-inventory stress stratum so decoupled vs joint supply dispatch actually competes.
2. **Non-binding due dates on `R5_Cal_20` & `S3_HeavyReworkSurge`**: Both strata yielded `0.0 s` tardiness across all 7 arms at `window=7200 s` (`completed_orders = 6.0` and `8.0`, `residual_work_s = 0.0`). Differentiating signals there are `order_exposure_seconds` and `max_job_wait_s` (`4,225–9,921 s`, `22–45` starvation events above `1,800 s`).
3. **Variance dominates before redesign**: With `A_price` paired SD = `4,609.5 s` on `R1_19` (~`1,854` pairs for 80% power at `300 s`), scaling directly to thousands of confirmatory runs before redesigning/stabilizing the optimizer would waste compute rather than produce scientific proof.

---

## 5. Exact Level-0 Reference & External Literature Positioning

### 5.1 IS3AP Common Static Subproblem ([stage_bplus_is3ap_common.json](stage_bplus_is3ap_common.json))

Implemented in [is3ap_common.py](../../amr_sched/unified_runtime/is3ap_common.py) and [benchmark_is3ap_common.py](../../tools/benchmark_is3ap_common.py) to align strictly with the static deterministic fixed-permutation assembly + continuous-AMR supply core of *Integrated scheduling of manufacturing assembly, product transport, and material supply* (EJOR 2026, DOI `10.1016/j.ejor.2026.06.038`):

| Instance | Jobs × Stations | Joint Exact Optimum (s) | Supply-Relaxation Lower Bound (s) | Supply Coupling Gap (s) | Solve Wall (ms) | Independent Replay |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| `two_job_two_station` | 2 × 2 | **31** (`OPTIMAL`) | 23 (`OPTIMAL`) | 8 | 6.77 | `ok = True` (6 tasks) |
| `two_job_two_station_supply_tight` | 2 × 2 | **25** (`OPTIMAL`) | 19 (`OPTIMAL`) | 6 | 3.69 | `ok = True` (6 tasks) |
| `three_job_two_station` | 3 × 2 | **45** (`OPTIMAL`) | 34 (`OPTIMAL`) | 11 | 6.51 | `ok = True` (9 tasks) |
| `two_job_three_station` | 2 × 3 | **35** (`OPTIMAL`) | 29 (`OPTIMAL`) | 6 | 6.01 | `ok = True` (8 tasks) |

- **Strict Bound-Scope Semantics**: The joint CP-SAT optimum optimizes over the full AGV circuit & AMR delivery order space of the **Level-0 static minimization subproblem** (it is a **lower bound** on any further constraint-restricted Level-0 subproblem since adding constraints cannot lower the minimum, **not** a bound for the full dynamic heterogeneous AMR-Scheduler problem). The supply-relaxation optimum deletes AMR material-supply constraints and is therefore a valid lower bound on the **Level-0 joint optimum only**.

### 5.2 Honest Positioning vs. Recent Literature

| Reference | Core Scope | Empirical Takeaway Relevant to AMR-Scheduler | AMR-Scheduler's Genuine Differentiator |
| --- | --- | --- | --- |
| **IS3AP (EJOR 2026)** | Static offline assembly + homogeneous AGV/AMR (`MILP + LP-ILS`) | Proves production–transport–supply joint optimization is established in static offline settings | Dynamic online arrivals/rework, nested overhaul DAG, serialized kitting/custody, heterogeneous 5-class fleet, spatiotemporal conflicts & irrevocable commitments |
| **WareRover (`arXiv:2602.13999v1`, Feb 2026, preprint)** | Closed-loop e-commerce RMFS simulator (order scheduling + MAPF + continuous kinematics + safety corridors) | Table 1 demonstrates lightweight A* matches heavy CBS throughput at ~10× lower compute under faults—directly echoing our `LNS2-PBS` / `M4` compute-budget results | Railway freight-car overhaul nested sublines (`bogie -> wheelset`), heavy/light heterogeneous payload matching, strict 4-state custody/inventory & formal matched-compute `gain_per_extra_cpu_s` gating |
| **Sabuncuoglu & Kizilisik (IJPR 2003)** | Dynamic stochastic FMS reactive scheduling | Higher global rescheduling frequency exhibits diminishing or negative returns under stochasticity | Directly explains why `A_joint` (`0%` commits) and `A_full` (`+1,198 s` tardiness on `R1_19`) underperform simpler policies |

---

## 6. Converged Four-Block Research Architecture & Pruning Ledger

While software documentation may continue to describe the platform's five operational views, the **scientific core** converges into four lean blocks:

```text
1. Domain & Causal State  -->  2. Decision Core         -->  3. Execution Feasibility        -->  4. Evidence & Replay
   (Nested DAG, custody,          (Strong sequential            (Heterogeneous capability,           (4-state evaluator,
    4-state inventory,             baseline vs. bounded          Rust SIPP/reservations,              B_work/B_wall tails,
    rework revelation,             rolling-horizon joint         CVCR commitment transaction,         useful-replan ratio,
    UnifiedSession rev)            optimizer)                    independent safety shield)           deterministic replay)
```

### Evidence-Backed Keep / Isolate / Prune Ledger

| Mechanism / Module | Stage B+ Evidence | Decision | Action for Stage C |
| --- | --- | --- | --- |
| `UnifiedSession`, revision contract, `nested_blocks` + coupled `WholeLine`, strict 4-state inventory & `CustodyStore`, R3 battery/charging, `MetricShield` / `Headway-CBF`, native Rust SIPP/reservations | 54/54 `PASS`, 0 `FAIL`, 6-workbench consistency verified | **KEEP (Core)** | Immutable foundation |
| `GlobalObjectiveEvaluator` (4-state), `v400_config.py`, `is3ap_common.py`, `B0_safety` & `B_seq_decoupled` | 56/56 tests pass (`-B` & `-O -B`), exact replay verified | **KEEP (Core)** | Add tight-inventory stress stratum & real `external_cost` counter |
| `CVCR` (`cvcr_bridge.py`) | Commitment/feasibility/snapshot-version checks are sound; full double-`deepcopy` M4 rollout is not | **KEEP AS PROTOCOL (Reframe)** | Keep atomic commitment/feasibility commit gate; strip mandatory heavy double-`deepcopy` from hot loop |
| `A_price` (congestion externality + `causal_deta`) | `ext_p99 <= 7.94 ms` (`152 / 64,120` or `0.24%` `>8 ms` tail spikes, max `94.22 ms`), positive mean on `R1_19` / `R5_Cal_20`, negative on `S3`, high variance (`sd=4609.5 s`) | **KEEP OPT-IN (Redesign)** | Stabilize & mathematically ground cross-layer pricing in Stage C without `V5` priority clobbering |
| `WinkTPG` (`wink_tpg.py`) | Ultra-cheap (`p99 = 0.10–0.18 ms`, `0` overruns); bundled inside `A_temporal` so obscured by LNS2 blowup | **KEEP OPT-IN (Isolate Test)** | Benchmark standalone value after decoupling from LNS2-PBS |
| **V5 CoRe-Sched M4 counterfactual gate (`A_joint`)** | **`0.0%` commits (`0/1,200`)**, **`0.0 s` gain**, `m4_p99` up to **`4,066.2 ms`** (`13,146.5 ms` in `A_full`), **`+31.0 MiB` RSS**, clobbers `causal_deta` on `R1_19/10023` | **ISOLATE / DEFAULT-OFF (Prune Candidate)** | Keep OFF by default; replace with lightweight bounded proxy or prune from mainline |
| **LNS2-PBS continuous hot-loop repair (`A_temporal`)** | **`3.11×–5.90×` wall blowup**, **`2,568–24,042` `>8 ms` overruns**, negative `gain/s` on **all 3 strata** (`-8.87`, `-3.31`, `-0.64`) | **ISOLATE / DEFAULT-OFF (Prune Candidate)** | Keep OFF by default; permit only rare conflict-triggered bounded fallback if Stage C proves `gain/s > 0` |
| Historical `V7–V20`, `flat_4branch`, `Learned Repair Selector`, `PPO/MARL` | Out of deterministic core scope | **FREEZE / ARCHIVE** | Retain for historical reproducibility only; do not register as default; keep DRL frozen until deterministic Stage C beats baselines under matched compute |

### Mandatory Architecture Admission Gate (Effective Immediately)

No new modeling object, solver layer, or cache may enter the mainline runtime unless it passes **all five checks**:
1. Which concrete scheduling/routing decision does it change?
2. Which hard feasibility boundary does it tighten (with executable `PASS/FAIL` evidence)?
3. Which primary global objective metric changes by more than the pre-specified minimum meaningful threshold?
4. Why can existing domain objects/parameters not represent it?
5. Does it achieve positive **`gain_per_extra_cpu_s`** under matched dual compute budget $B=(B_{\text{work}}, B_{\text{wall}})$?

---

## 7. Unresolved Theoretical Issues & Exact Reproduction Commands

### Open Items Carried into Stage C

1. **Non-convex cross-layer pricing stability**: Current congestion externality pricing is a heuristic feedback signal, not yet a proved convergent Lagrangian/dual decomposition; Stage C must bound step sizes/damping and eliminate the `R1_19` seed-to-seed variance (`sd = 4,609.5 s`) and `S3` degradation (`+1,786.5 s`).
2. **Real `external_cost` accounting**: Currently reported honestly as `external_cost_status = UNKNOWN` (zero-filled placeholder excluded from optimality claims) until energy consumption, empty-travel distance, and plan-churn counters are wired directly from execution logs.
3. **Binding stress regimes**: Add a tight-inventory stratum (to separate `B_seq_decoupled` from `B0_safety`) and tighter due-date strata on `R5_Cal_20` / `S3` without modifying frozen benchmark maps.
4. **Online forward-looking candidate value**: Replace heavy double-`deepcopy` M4 rollouts with a bounded proxy evaluator aligned with `GlobalObjectiveEvaluator`.

### Reproduction Commands

```powershell
# 1. Stage B+ mathematical property, contract, IS3AP & 6-workbench consistency tests (-B and -O)
python -B -m pytest -p no:cacheprovider Tests/test_stage_bplus_math_properties.py Tests/test_workbench_revision_consistency.py Tests/test_stage_bplus_contracts.py Tests/test_stage_bplus_is3ap_dispatch.py Tests/test_stage_a_taxonomy_and_evaluator.py Tests/test_v410_unified_v400_wiring.py -q
python -O -B -m pytest -p no:cacheprovider Tests/test_stage_bplus_math_properties.py Tests/test_workbench_revision_consistency.py Tests/test_stage_bplus_contracts.py Tests/test_stage_bplus_is3ap_dispatch.py -q

# 2. Refresh Level-0 IS3AP exact/relaxation/replay reference JSON
python -B tools/benchmark_is3ap_common.py --out-json docs/research/stage_bplus_is3ap_common.json

# 3. Refresh R1_19 / seed 10023 single-factor causal trace JSON (~2 min)
python -B tools/trace_stage_bplus.py --recipe R1_19 --seed 10023 --window-s 1800 --out-json docs/research/stage_bplus_mechanism_trace_R1_19_10023.json

# 4. Refresh 63-run orthogonal diagnostic screening pilot JSON (~26 min, dev seeds only)
python -B tools/benchmark_stage_bplus.py --out-json docs/research/stage_bplus_pilot.json --horizon-s 7200 --workers 4
```
