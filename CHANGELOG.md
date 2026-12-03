# Changelog

All notable changes to the **AMR-Scheduler** platform are documented in this file.

## [1.8.0] - 2026-12-03

### Added & Verified (Decoupled L2 / L3 / L4 Research Benchmarks, Formal Conditional Proofs & Repository Hygiene)
- **Standalone Decoupled Multi-Layer Benchmark Suite (`experiments/decoupled_v6/`, `results/decoupled_v6/`)**:
  - **L3 · Time-Varying SIPP Waiting-Bridge Dominance & Continuous `PIE-D` Adapter (`l3_dominance_closure/`)**: Proved exact safe-waiting dominance under time-varying congestion costs (`3,001/3,001` adversarial checks, `0` unsafe prunes; naive earliest-arrival pruning failed `2,502/3,001` = `83.37%`, counterexample `4 -> 12`). In an independent C++17 endpoint-locking simulator (`2,160` blind runs), `NoCone - Orig = -0.073 pp` (`[-0.488, +0.391]`) while the continuous `PIE-D` adapter led (`12.00%` vs `11.45%`), exposing cross-executor sensitivity.
  - **L3–L4 · `MesoTE-Flow` Sharp Perturbation Theory & Clean-Room Baselines (`l3_l4_mesoteflow_theory/`)**: Proved frozen double-offset hard buckets are non-Lipschitz in continuous time and derived sharp step + linear-assignment perturbation + conditional tardiness bounds (`3,650/3,650` checks, empirical/bound ratio `0.128%`); shadow price correlates strongly with counterfactual queue delay (`Pearson 0.834`, `Spearman 0.861`); verified 5 exact MILP references (`0%` solver gap; `Full` gap `3.08%–108.04%`), clean-room verbatim `DAD-θ` / `Flow-Based` / `D-TPTS` / `RMCA`, and VDA 5050 v2.1.0 mapping.
  - **L4 · Standalone Heterogeneous Dispatch (`l4_hetero_dispatch/`)**: Completely decoupled transport oracle $\mathcal{T}(a,i,j,t)$ (3 swappable backends) tested across `5,520` OOD records under steady, surge, and mix-shift demand. Neural post-decision value (`NNVFA`) led mean throughput/on-time/tardiness (`+0.402` kits vs OR, CI `[0.272, 0.567]`, Holm $p=0.137$) and reached `4.25%` exact MILP hindsight gap at `N=6..10` (vs rolling exact `4.98%` and OR `5.63%`); scarcity pricing cut Heavy misallocation `-8.36 pp` (Holm $p=0.039$); Fork-Join Jensen gap measured at `29.24 s` vs `54.62 s` independent marginals; `N=300` P95 latency `63.1 / 89.1 ms`.
  - **L3 · Finite-Buffer Spillback, Equal-Budget `K=5` `RL-RH-PP` & Bounded-Starvation Liveness (`l3_traffic_liveness/`)**: Across `1,200` episodes, finite-buffer spillback created `+24.17` trips non-myopic Oracle headroom (Holm $p=0.018$) and frozen SMDP beat guarded `Myopic MaxPressure` by `+11.10` trips ($p=0.018$, unresolved vs `Spillback_OR`/`CMA-ES`); equal-budget `K=5` `RL-RH-PP` beat congestion (`+1.49`, $p=0.035$) and swap search (`+2.28`, $p=0.008$) but did not beat equal-budget random or deadline-slack priority; proved starvation admission bound $A + 18J + 17$ slots (`90/90` zero locks/violations) and quantified `N=200` liveness-vs-capacity cost (`-38.4%` throughput for `69.9% -> 53.2%` minority censoring).
  - **L2 · Occlusion-Aware Backup-CBF, Viability MPC, Hybrid BVC-ORCA & `GCBF+` Proxy (`l2_occlusion_viability/`)**: Under `0.25 s` dual latency and exact chord-error swept clearance (`1,100` episodes, `17.64 s` C++17), **`OccReach_BackupCBF_Filter`** achieved **`0/240` nominal contacts** (zero unresolved swept intervals) and **`144/150` (`96.0%`) OOD completion** (vs `ORCA` `128/150`, `+6.46 pp`, Holm $p=0.375$; `Hybrid` P95 `0.0171 ms`). Disclosed silent-dropout sensitivity (`9/10` Backup / `3/10` MPC contacts), `+30%` speed overshoot (`0` contacts), and standalone `GCBF+` proxy (`30/40` OOD contacts, reduced to `0/40` when backup-filtered at `29/150` completion).
  - **L5 · Historical `v1.2.1` Archive Verification & Cross-Fidelity ETA Counterfactual (`l5_cross_fidelity_audit/`)**: Verified `v1.2.1` `238/240` CSV integrity (`G1/Cohort-A` `54/54` shared keys, `V20.1` mixing impact `0.2857 -> 0.7714`); across `2,490` evaluated plans, `ExecutionAware_Meso_ETA` lifted tardiness Spearman $\rho$ from `-0.0251` (`FreeFlow`) / `-0.8007` (`Mean`) to `+0.9756` and reduced actual tardiness by `-146.84 s` / `-592.16 s` (all 14 contrasts Holm $p=2.55\times 10^{-11}$).
- **Repository Hygiene & Privacy Sanitization**:
  - Replaced internal advisor-memo phrasing (`railway_cluster_advisor_brief_v2.md`) with neutral public technical spec `results/rf_mars_v5/RF_MARS_PLATFORM_SPEC.md`, removed remaining hardcoded Windows local paths (`run_w5_gate.py`, `run_task4_literature_sok.py`, `STAGE1_RESEARCH_VERDICT.md`), and kept unpublished manuscript drafts and copyrighted third-party extracts strictly out of public version control.

## [1.7.1] - 2026-12-03

### Added & Refined (Public Reproducibility Entrypoints for `W2–W5` & Evidence-Precision Clarifications)
- **Public Reproducible Runners (`experiments/rf_mars_v5/`)**:
  - Published the self-contained reproduction entry scripts for **`W3`** (`w3_l4_hetero_kitting/run_w3_gate.py`), **`W4`** (`w4_l3_traffic_liveness/run_w4_gate.py` + `verify_w4.py`), and **`W5`** (`w5_l2_control_benchmark/run_w5_gate.py` + C++17 `control_kernel.cpp` / `rollout.inc`, zero prebuilt binaries) alongside `W2` (`amr_sched/rf_mars/stress_100agv.py`), documented in `experiments/rf_mars_v5/README.md`.
  - Explicitly documented that `W1` depends on a local historical M1 runner not packaged in git (its verified diagnostic report and raw-result SHA-256 remain archived in `results/rf_mars_v5/`).
- **Evidence-Precision Refinements (`results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json`, `README.md`, `README_zh.md`)**:
  - Split `W3` manifest status from a combined `"safety_and_liveness_violations": 0` into explicit `"safety_violations": 0`, `"deadlock_and_livelock_count": 0`, and `"dispatch_starvation_present": true` (aligning verbatim with the W3 report).
  - Clarified `W2` `72 wagons/day` as 100% absorption of the scheduled 72-wagon demand (not maximum capacity ceiling), with `52` simultaneous active channel occupancy peak while all `100` AGVs entered the road network.
  - Clarified `W5` `ORCA_Hetero / BVC_Hetero / CBF_QP_Formal / ShortHorizon_MPC` as repository-adapted unified heterogeneous `0.25 s` dual-latency implementations, not general upper bounds of those literature families.

## [1.7.0] - 2026-12-03

### Added & Verified (Parametric F1/F2 `RF-MARS` Benchmark & Plan v5 `W1–W5` Cross-Layer OR × Formal Control × RL Gates)
- **Parametric `RF-MARS` Benchmark Package (`amr_sched/rf_mars/`, `Tests/test_rf_mars.py`)**:
  - Promoted the parametric **F1** *Railway Freight Maintenance – Multi-Agent Robotic Scheduling* (`RF-MARS`) suite (`19/19` passing `pytest` unit tests; zero mutations to frozen `scenes/rail_freight_workshop_v1.json` [`MAP-01 v1`] or `tools/wheelset_scene/workshop_v2_layout.py` [`MAP-02 v2`]).
  - Includes `MAP01_v2` (preserving all 14 functional zones of `MAP-01 v1` with parametric corridor/bay expansion), `Workshop-A..F`, a 4-branch Fork-Join kitting DAG (`bogie`, `wheelset`, `coupler`, `brake_valve`), Heavy/Medium/Light heterogeneous capability matrix ($x_{aj} \le A_{aj}$), Tarjan SCC liveness monitoring, and exact Little's Law WIP accounting.
- **Plan v5 Five-Stage OR × Formal Control × RL Gate Evidence (`results/rf_mars_v5/`)**:
  - **W1 (`W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md`)**: Across `1,330` railway + `450` grid DEV runs (`2001–2010`, `0` collisions), traced `MesoTE-Flow`'s modest railway `+0.72 pp` gain to `70.80%` physical channel overlap between primary/alternate corridors (`38.44%` binding flips vs `1.60%` routing first-step flips) and main-corridor junction contention (`2 -> 1` capacity yields `+2.8274 pp` relative protection vs shadow-price-ablated baseline, Holm $p=0.0410$).
  - **W2 (`W2_RF_MARS_STRESS_REPORT.md`, `railway_cluster_advisor_brief_v2.md`)**: `186` zero-violation runs; at `N=100` AGVs, `MAP-01 v1` local admission deadlocked `5/5` (`0` wagons/day), whereas `MAP01_v2` (`99.7% <= 3h`, `72` wagons/day) and `Workshop-F` (`100% <= 3h`, `72` wagons/day, all 100 AGVs active) achieved `0/5` deadlocks under full reservation.
  - **W3 (`W3_L4_HETERO_KITTING_REPORT.md`)**: Across `360` unseen OOD runs (`Workshop-D/E/MAP01_v2`, `3001–3010`, `0` violations), capability scarcity pricing + kitting shadow value reduced Heavy misallocation by **`-77%`** (`9.355% -> 2.182%` Analytical OR / `2.072%` DFL) and kitting wait from `59.883 min` to `48.994 min` (OR) / **`48.120 min`** (Counterfactual DFL, Holm $p=0.023$ vs OR); `RL01` (`90.833% <= 3h`, `48.868 min`) did not outperform OR/DFL (`GO` Analytical OR; `CONDITIONAL` DFL; `NO-GO` `RL01` mainline).
  - **W4 (`W4_L3_TRAFFIC_LIVENESS_REPORT.md`)**: Across `1,779` formal runs (`980` 24h OOD + `280` DEV + `480` 3h oracle audit + `30` isolated latency + `9` 100-AGV burst, `0` violations), full `PDG_Tarjan_DeadlockGuard` beat unprotected `MaxPressure` by **`+278.06 [+274.37, +282.12]` crossings/h** (`+77.67 pp <= 3h`, `-2.60` deadlocks/run, Holm $p=0.0273$), achieving `0/10` deadlocks and `100% <= 3h` at `Workshop-F N=100` (`P95 = 0.178–0.211 ms`). Same-guard `CMA-ES` (`-0.19`), `SharedField_Supervised` (`+0.00`), and `SharedField_RL03` (`-0.26`, Holm $p=1.0$) showed no net gain (`GO` structural guard; `NO-GO` `RL03`/`CMA-ES` promotion).
  - **W5 (`W5_L2_CONTROL_BENCHMARK_REPORT.md`, `PLAN_V5_EXECUTIVE_SUMMARY.md`)**: On `MAP-02 v3` (`0.25 s` obs + actuation latency, exact chord-error swept clearance, `360` OOD runs), **`BVC_Hetero`** was the sole zero-contact controller (`0/30`, min clearance `44/60 mm`, `43/90` completed); **`ORCA_Hetero`** achieved the highest completion (`75/90`, `+57.50 pp` vs `AdaptiveTrafficShield_Ref`, Holm $p=0.0137$, `2/10` junction contacts); `ShortHorizon_MPC` dropped from `4/10` to `0/10` junction contacts when occlusion was removed; bare 1-step `CBF_QP_Formal` suffered `14/30` contacts from recursive infeasibility against non-reciprocal intruders; `CBF_Residual_RL` (`41/90`, `9/30` contacts) trailed simple deterministic `CBF_Rule` (`43/90`, `29/30` docking; `NO-GO` residual RL mainline and field deployment).
  - **Honest Fidelity Boundary**: All Plan v5 results are uncalibrated **F1/F2 parametric research models** and explicitly do NOT constitute real-factory **F3** certification.

## [1.6.1] - 2026-12-03

### Refined (Evidence-Precision Disclosures, `DAD-θ` Full-Text Audit & Cross-Disciplinary Originality Attribution)
- **Added `results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md`**:
  - Line-by-line full-text formula audit against `DAD-θ` (`10.3390/systems14050494`) formally classifying our M2 `DAD_Theta_2026` arm as a **mechanism-level partial adaptation** (`DAD-inspired deadline-slack deferral`), not a verbatim author reproduction.
  - Explicit 10-discipline lineage attribution for `MesoTE-Flow` (crediting DTA/BPR congestion pricing, `Flow-Based MAPD`/network flows, Lagrangian penalty relaxation, and conditional-gradient linearization; clarifying our two-pass damped binary matching operator is **not** vanilla Frank–Wolfe and separating proved single-epoch/single-mark properties from unproved online regret/WCET claims).
- **Precision Corrections Across `README.md`, `README_zh.md`, and `results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md`**:
  - Clarified `9,780` as total episode runs across multiple arms/ablations/budgets (not 9,780 independent benchmark instances);
  - Split `EA-CPSIPP` `E1/E2` `1,080` audited continuous runs explicitly into **`840` fresh blind (`8101–8110`) + `240` DEV (`6001–6005`)**, highlighted `H4b_NoCone`'s near-halved mean stall time (`15.8 s` vs `28.8 s`), and noted the topology-clustered CI crossing zero against `PIBT_ADG_Continuous`;
  - Clarified `3,030 / 3,030` as finite-sample adversarial numerical checks of 4 proved properties;
  - Scoped zero-violation and zero-overrun statements strictly to `MesoTE_Flow_Full` at $\ge 25\text{ ms}$ (explicitly disclosing `D_TPTS_2024`'s single protocol violation and `5 / 10 ms` pure-Python overruns);
  - Surfaced upfront that continuous K2 fell slightly short of all three pre-registered practical targets (`64.17% < 65%`, `+5.08 pp < +6 pp`, `+4.46 pp < +7.5 pp`).

## [1.6.0] - 2026-12-02

### Added & Verified (Cross-Layer L3–L4 `MesoTE-Flow` Blind Confirmation & Track A1 `EA-CPSIPP` `E1/E2` Addendum)
- **Frozen `MesoTE-Flow` Core Package (`amr_sched/mesoteflow/`, `Tests/test_mesoteflow.py`)**:
  - Promoted the exact frozen `MesoTE-Flow` core (`amr_sched/mesoteflow/core.py`, SHA-256 `c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29`) unifying $\Delta\tau=3$ dual-offset mesoscopic convex shadow pricing, $K=2$ multi-corridor flow, online calibrated ETA, additive composite switching hysteresis, adaptive VDA 5050 `Base` depth, and braking-aware route-level path hysteresis, backed by unit & invariant tests.
- **Formal Proofs & 9,780-Episode Unseen Blind Confirmation (`results/mesoteflow/`)**:
  - **Formal Proof Audit (`THEORY_PROOFS_MESOTEFLOW.md`, `p2_2_audit_result.json`)**: `3,030 / 3,030` adversarial numerical checks passed (`0` violations across Theorem 1, Theorem 2, Proposition 3, and Route-Hysteresis Corollary).
  - **M1 Unseen Blind Confirmation (`CONFIRM_MASTER_REPORT.md`, `8,640` episodes on `seeds 4001–4030`)**: Discrete 5-regime `MesoTE_Flow_Full` reaches `51.23%` on-time delivery (`0` safety violations, `0` overruns at `25 ms`, `73,028/73,028` Thm. 1 checks), beating `FlowBased_2025` (`+4.39 pp`, Holm $p=5.59\times 10^{-9}$), `D_TPTS_2024` (`+4.91 pp`), `TE_Flow_FW_v1` (`+1.47 pp`), `TPTS_2017` (`+12.92 pp`), `RMCA_2021_LNS` (`+15.00 pp`), `CC_LMAPD_RT_v1` (`+15.68 pp`), `RHCR`/`Wu'26`/`CPS-A*` (`+21.05` to `+21.92 pp`), with all 3 Drop-One causal ablations Holm-significant (`Drop_MesoShadowPrice` `+1.37 pp` $p_{\text{Holm}}=1.82\times 10^{-5}$, `-3,507` safety-gate triggers). Continuous 2D VDA-5050 K2 reaches `64.17%` (`+5.08 pp` vs `FlowBased`, `+4.46 pp` vs `D_TPTS`, `0` overlaps/overruns). Railway `workshop_v1` (`840` ep) beats `FlowBased` (`+0.72 pp`) and `D_TPTS` (`+0.59 pp`, peak `6.85 ms`).
  - **M2 External Baselines Confirmation (`M2_DAD_THETA_CONFIRM_REPORT.md`, `1,140` episodes on `4001–4030`)**: Beats `DAD_Theta_2026` (`+8.32 pp` discrete Holm $p=4.36\times 10^{-7}$, `+8.42 pp` K2 Holm $p=0.000252$) and `Anytime_PIBT_EDF` (`+19.34 pp` discrete, `+5.50 pp` K2 Holm $p=0.0277$) with `0` safety events/overruns.
  - **Honest Boundaries Disclosed (`SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md`)**: `Anytime_PIBT_EDF` achieves `0.111 ms` P95 latency and higher raw completion (`78.84%` vs `76.32%` discrete); pure-Python `MesoTE-Flow` overruns at `5 ms` (`733`) and `10 ms` (`41`); `DAD_Theta_2026` is a mechanism-spec reproduction pending full-text formula cross-audit; `R2` deferred commitment (`-0.083 pp` null) and `R4` 3-way online slotting (`-6.154 pp`) are honestly excluded.
- **Track A1 `EA-CPSIPP` `E1/E2` Fresh-Seed Addendum (`results/ea_cpsipp_closure/e1_e2_*`)**:
  - Executed `1,080` fresh continuous runs (`seeds 8101–8110`, `4,637,895` offline-replayed frames, `ZeroCol=True`, min clearance `0.01590 m`) and `30` discrete reference runs (`ZeroConf=True`), keeping frozen `8001–8010` artifacts untouched.
  - `H4b_FilteredExec` (`79.10%`) replicated `+5.04 pp` over `S0_Orig_SIPP` (Holm $p=0.0098$) and beat continuous `PBS_Continuous_Shield` (`+4.58 pp`, Holm $p=0.0098$) and `PIBT_ADG_Continuous` (`+2.13 pp`, Holm $p=0.0273$).
  - Honestly refined scope: `H4b_FilteredExec` vs `H4b_NoCone` (`79.06%`) differed by only `+0.04 pp` (Holm $p=0.770$) and `H4c_GatedCone` failed pre-registered `U3`/`U0`/`U5` criteria (confirming `PartialCone` is non-essential), while Full Discrete `CPS-A*` (`613.0 / 1201.8`) led pure synchronous discrete grids, pinning `EA-CPSIPP`'s verified advantage cleanly to continuous physical execution.

## [1.5.1] - 2026-12-02

### Fixed & Hardened (Live Web Console, Physical Ownership Guards & CI Sync)
- **Live Web Monitoring Console (`web/static/app.js`, `web/static/index.html`)**:
  - Fixed `ReferenceError: ctx is not defined` during canvas frame rendering, synchronized `LAST.summary` and `stateColor(...)` across live polling and completion callbacks, and added a working `Export CSV` control wired to `/api/runs/{id}/export` (`20/20` `Tests/test_web_console.py` and end-to-end browser verification).
- **Explicit Reservation Ownership & Recovery Guards (`amr_sched/rust_reservation.py`, `amr_sched/execution.py`, `amr_sched/checkpoint.py`, `amr_sched/native_checkpoint.py`)**:
  - Added `clone_for_recovery` on `RustReservationTable`, `ProductionPhysicalExecutionSimulator`, and `require_durable_physical_owner` for stopped-node recovery safety.
- **Packaging & CI Hygiene (`pyproject.toml`, `.github/workflows/ci.yml`, `.gitignore`)**:
  - Packaged `scenes/rail_freight_workshop_v1.json` cleanly in wheel builds, wired `crates/adaptive_traffic_core` build and unit tests into GitHub Actions CI, and aligned bilingual `README.md` / `README_zh.md` with the platform layout.

## [1.5.0] - 2026-11-28

### Added & Verified (Track A1 Frozen `EA-CPSIPP` Confirmation, `amr_sched/platform/`, and Dual `RAWSim-O` Integration)
- **Native Rust Time-Varying SIPP & Swept Physics Core (`crates/adaptive_traffic_core/`)**:
  - Added `TimeVaryingCpsSippPlanner`, `SlotCongestionField`, persistence-filtered `ExecDensityField`, wait-cost-aware Pareto label search (`exact_wait_dom=True` on static edge costs without turn penalty; bounded `pareto_labels` / `deadline_us` anytime heuristic search with no formal $\varepsilon$-suboptimality guarantee), `Physical PDG`, `PartialCone` local repair, `AdaptiveTrafficShieldProxy`, and Rust continuous world simulation (`cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml`).
- **Frozen `EA-CPSIPP` Blind Confirmation (`experiments/ea_cpsipp_closure/`, `results/ea_cpsipp_closure/`)**:
  - Executed one-shot sealed blind confirmation (`seeds 8001–8010`) across `78` discrete MAPF runs (`ZeroConf=True` on `Official_Map_B` 80×10 and `ScaleA_80x60` 400×3), `1,560` continuous physics runs forming **`120` paired experimental conditions** (`4` unseen topologies × `3` regimes × `10` seeds across `13` frozen arms, `1,560/1,560` `ZeroCol=True` under shared braking-invariant shield), and `9` sustained `N=100` (`160 s`) real-time runs (`H4b_FilteredExec = 8.26x` RT, `P50/P95/P99/Max = 4.7/6.2/7.5/8.8 ms`).
  - `H4b_FilteredExec` raised equal-weight completion over `Orig_SIPP` from `72.36%` to `77.37%` (`+5.01 pp` absolute / `+6.92%` relative, 120-condition paired CI `[3.35, 6.79] pp`; `U0: +3.94 pp`, `U3: +6.12 pp`, `U5: +4.97 pp`).
  - Documented honest scientific boundaries: `PartialCone` inverted on `U3_ServiceCV0.8` (`H4b_NoCone 82.78%` vs `H4b_FilteredExec 81.04%`, `-1.74 pp`, classified `CONDITIONAL GO`), frozen RL policies (`IDEA_A`, `IDEA_D`, `IDEA_E`) maintained `ZeroCol=True` but scored `-4.57%` to `-0.01%` relative to `best_det` (missing the `+3%` gate), and historical `U5 -0.0087 m` remains `UNREPRODUCED_IN_114_PHS_SWEEP`.
- **Platform Asset Registry (`amr_sched/platform/`)**:
  - Formalized `contracts.py` and `registry.py` registering `6` reusable verified assets spanning frozen baseline manifests, exogenous trace generators, swept braking safety shields, time-varying Rust search kernels, cross-language TCP bridges, and visualization contracts.
- **External Physical & Warehouse Backend Integration (`P0` & `P1`)**:
  - **Gazebo 11 ODE + RL + WPF 3-Way Closed Loop (`rawsimo_threeway_sync.py`)**: `15/15` zero-contact runs across 5 Gazebo scenarios; stream audit revealed frozen `IDEA_E_PPO` output `NominalGo` on `100%` of inferences and `IDEA_A_PPO` selected `ModeK1`, confirming that physical stops/detours were executed by deterministic `EA-CPSIPP` + `AdaptiveTrafficShield`; plugin twist actuation (`SetLinearVel`/`SetAngularVel`) validates obstacle/peer avoidance while bypassing tire slip and motor torque lag.
  - **Native `RAWSimO.Core` RMFS Backend (`tools/rawsimo_native_backend/`, `rawsimo_native_backend.py`)**: `42/42` zero-collision `600 s` warehouse fulfillment episodes (`16` & `28` bots × `7` methods × `3` seeds). `Rust_EA_CPSIPP` reduced failed next-waypoint reservations vs `Rust_Orig_SIPP` over the identical TCP bridge (`130.7 vs 169.7`; `568.0 vs 641.7`) and reached `112.0` picked items (`17.3x` lower planning timer than `CBS` at `28` bots), while native C# `FAR` remained faster (`0.0619 s` vs `0.9361 s` incl. JSON/TCP IPC) with lower failed reservations (`41.3 / 123.7`) under the 2-station bottleneck.
  - **Sanitized Public Release Alignment**: Synchronized cleanly atop `origin/main` (`v1.4.1 -> v1.5.0`), excluding unlicensed third-party references (`official_cpsastar_ref/`), local bibliography paths, and personal paths in `Tests/test_docstring_integrity.py` and runners.

## [1.4.1] - 2026-11-27

### Added & Verified (Track A Attribution Closure & Multi-Fidelity Foundation Audit `F0–F5`)
- **Track A `U1a`/`U1b` Factorial & Drift-Trigger Attribution (`experiments/foundation_audit/run_track_a_attribution.py`, `results/foundation_audit/track_a_attribution.md`)**:
  - **2×2 Factorial (`18` DEV eps)**: Proved `U1a_EdgeSpan_Fix`'s `+7.00%` completion gain (`5.944` vs `5.556`, WaitRatio `0.2888` vs `0.3227`) stems purely from fixing `_reserve_exact_span` at `+90` horizon (`+0.388` tasks/ep), while extending horizon to `+120` adds `+0.111` under `arr_i - 1` and prevents `1` late-horizon collision on `Occluded_Jct_6R_Compound` (`18/18` ZeroCol).
  - **`eta_drift` Threshold Calibration (`12` Clean DEV eps)**: Sweeping `th in {3, 6, 12, None}` revealed `U1b_KinoTime_CPSA` (`|dETA| = 2.69–2.89 s` vs `18.13 s`) suffered aggressive replan churn (`145` drift replans) at hardcoded `th = 3`; raising to `th = 6` restores `12/12 (100.0%)` ZeroCol, recovers `100%` `U0` completion (`5.417`), and lowers WaitRatio by `-25%` (`0.2424` vs `0.3237`).
- **Multi-Fidelity Foundation Audit (`F0–F5`) (`experiments/foundation_audit/`, `Tests/test_foundation_audit.py`, `results/foundation_audit/`)**:
  - **`F0` Reservation Semantics Audit**: Verified `0` occurrences of `arr_i - 1` edge truncation or `expand_planned_to_step_positions` inside `amr_sched/`, `crates/`, or `tools/`; reproduced the `14/15`-tick (`93.33%`) Workshop blind spot vs full `[depart, arrive)` corridor exclusion in `Simulator`, `SpaceTimeAStar`, `RustSpaceTimeAStar`, and `CVCREvaluator`.
  - **`F1–F4` Read-Only Interface & Cohort A Cross-Fidelity Replay**: Added `DiscreteBackendAdapter` vs `ContinuousBackendAdapter` (`U1a + R1_Robust`). Across `10` paired `F2` scenarios and `28` Cohort A replays (`track1_nominal 2901–2902`, `topo4 27101–27102`) of `7` frozen Track B policies (`V20_1_NAJS`, `V19_ADAPTIVE_RL`, `V18_EA_JOINT`, `rule_v10`, `IJCAI26_PGMPO`, `EJOR26_Wu_GRU_Attn`, `RAL26_DetourDelta`), continuous execution maintains `100%` ZeroCol (`38/38`), exposes dead-end bay-spur locking on non-reversing (`v >= 0`) unicycles, measures classical allocator rank inversions (`3` pairs, Makespan $\rho = 0.25$), and reports Cohort A Tardiness correlation (`track1` $\rho = 0.2965$, `topo4` $\rho = 0.2857$).
  - **`F5` Non-RL ETA Calibration Probe (`seed=6001 -> 6002`)**: Speed-scale and Ridge travel-time calibration cut held-out Makespan MAE by `-12.15%` (`60.69 -> 53.31 s`) and Leg ETA MAE by `-11.42%` (`Simulator`) / `-46.19%` (`Ridge`: `9.04 -> 4.87 s`), while demonstrating that scalar speed scaling alone does not resolve topological rank inversions (`priority+nearest`).

## [1.4.0] - 2026-11-26

### Added & Verified (RAMP Motion-Primitive Avoidance, Robust Uncertainty-Aware Capsule Safety, Counterfactual Decision Headroom & Execution-Aware STP Audit)
- **Reservation-Guided & `RAMP` Kinodynamic Motion-Primitive Suite (`experiments/res_guided_avoidance/`, `amr_sched/checkpoints/ramp/`, `results/ramp_study/`)**:
  - Added the discrete `K = 6` kinodynamic motion-primitive coordinator (`motion_primitives.py`, `ramp_ppo.py`, `gate0_execution_audit.py`, `gate1_headroom_audit.py`), resolving prior continuous `RG-PPO` locomotion stalls (`6/7` base scenarios pass; `M2_ResMargin` improves `+40.7%` completion over `M1_SpatialIntent`).
- **Uncertainty-Aware Two-Disc Capsule Shield & `2 × 2` Blind Confirmation (`collision_forensics.py`, `evidence_integrity_audit.py`, `run_robust_ramp_study.py`, `results/ramp_robust/`)**:
  - Replaced single-disc proximity approximations (`0.10–0.20 m` longitudinal underestimate) with two-disc/max-extent peer modeling and Gaussian uncertainty bounds $\epsilon(t) = 1.96\sqrt{\sigma_p^2 + (\min(t, 1.0)\,\sigma_v)^2}$ (`robust_safety=True`), eliminating all `12,247` peer-collision substep ticks (`58.3% -> 100.0%` ZeroCol across `36` observed confirmation episodes `7001–7006`, keeping blind seeds `8001–8010` untouched).
  - Demonstrated under unified `100.0%` ZeroCol that deterministic **`R1_Robust`** (`4.69` completed) outperforms both frozen (`-5.33%`) and retrained (`-8.86%`, `p_wait = 0.0100`) `RAMP-PPO`.
- **Counterfactual Decision Headroom Falsification (`freeze_manifest_and_event_audit.py`, `audit_primitive_freedom.py`, `audit_counterfactual_headroom.py`, `audit_conflict_headroom.py`, `results/decision_headroom/`)**:
  - Audited `N = 2,315` safety-filtered snapshots (showing `R5_Orig` triggered `66.0%` head-on shield overrides vs `9.5%` for `R1_Robust`), `N = 60` multi-horizon `clone_snapshot()` rollouts (`clear_15s`: `<= +0.85%` fleet / `+0.58%` ego headroom), and `N = 36` conflict-cluster exhaustive passing-order permutations (`+0.43%` over deterministic `R1_Default_Order` = `5.667` completed, `100.0%` ZeroCol).
- **Execution-Aware Spatiotemporal Upper-Planning Audit (`experiments/stp_research_reset/`, `Tests/test_stp_research_reset.py`, `results/stp_research_reset/`)**:
  - Quantified `U0` (`CPS-A*`) → `R1_Robust` structural mismatch (`dETA = -17.25 s`, `94.4%` early arrivals across `N = 252` DEV legs; `-18.33 s` / `94.9%` early under `disturb=0, intr=0`).
  - Verified **`U1a_EdgeSpan_Fix`** (fixing multi-tick `[prev_arr, arr+hold)` edge reservations) achieves **`18/18 (100.0%)` DEV ZeroCol**, **`5.889` completed (`+6.00%` over `U0`)**, `0.2814` wait, and `0.376 ms` planning time with zero learning, whereas kinodynamic ETA calibration (`U1b`, `|dETA| 15.67 s -> 2.46 s`, `MapA +36.36%` / `U2_1.0s +63.64%`) triggers `eta_drift` replan storms (`146 -> 240`) on tight choke-points (`Occluded_Jct -40%` to `-55%`) and counterfactual finite-pool upper selection (`U4`) scores `-10.53%` (`17` vs `19` tasks).

## [1.3.0] - 2026-11-26

### Added & Verified (Native Rust E2E Spatiotemporal Kernel, V20.1 Liveness & Converged Multi-AGV Coordination)
- **Native Rust End-to-End Spatiotemporal Planning Kernel (`crates/reservation_core/src/table.rs`, `crates/spacetime_planner/src/{slot_field.rs, graph.rs, astar.rs, sipp.rs, ffi.rs}`, `amr_sched/planners/rust_spacetime_astar.py`, `amr_sched/rust_reservation.py`)**:
  - Implemented native `SlotCongestionField`, `plan_cps_indexed`, lazy `RustBatchSippPlanner`, read-only `clone_fast()/restore_from()`, and zero-shadow `RustReservationTable.fast()`.
  - Fixed dwell-state first-arrival timestamp reconstruction in `crates/spacetime_planner/src/astar.rs`, achieving exact single-leg expansion parity with Python reference search (`26/26` Rust tests pass) and `11.71×–14.40×` wall-clock speedup on `80–200` AGV MovingAI `Warehouse_40x40` benchmarks.
- **`CoRe-Sched V20.1` (`PDG 2.0`), `RGRO` & `Decision-Focused Learning` (`amr_sched/cvcr/pdg_liveness.py`, `amr_sched/rl/v20_najs.py`, `experiments/{v20_audit, v20_1_closure, rgro, rgro_closure}/`)**:
  - Registered `V20_NAJS` and `V20_1_NAJS` (`24` policies total in `policy_registry.py`) with per-op `D1/D2` starvation aging, Exit-Free Tarjan Wait-For SCC deadlock detection, and commitment-compatible `PersistentEscapeMemory`, plus quarantined `DFLAdvantageEnsemble` counterfactual critics.
- **Converged Hierarchical Coordination, Overload Tuning & 2D Kinematic Safety Shield (`experiments/cps_astar_routing/`, `experiments/track_r_cpsa/`, `amr_sched/checkpoints/track_r/`, `Tests/test_cps_astar_routing.py`, `Tests/test_track_r_cpsa.py`)**:
  - Cleanroom reproduction of `CPS-A*` One-Shot/Lifelong routing (`Guo & Huang`, `pengguo-hub/CPSAStar-TRC`) integrated with execution-delay local repair (`EALR v2/v3`), overload-aware `Wu EJOR'26` dispatch & learned-DFL LPR (`118.5/120` on `W_Stress1`, `5.3%` wasted rollback on `80T × 12AGV`), and `Route B` continuous 2D unicycle PPO + recursive TTC braking shield (`0` physical collisions).

## [1.2.1] - 2026-11-24

### Added & Verified (NCSR Optimization, VAL-72 Ablations & Dual 240-Ep Holdouts)
- **In-Place `CoRe-Sched` NCSR Fixes (`v19_hetero_constructor.py`, `v12_proactive_guard.py`, `v10_selector.py`)**:
  - Eagerly pre-populated pure-NumPy actors (`_np_full_net`, `_np_staged_net`) inside `_ensure_nets()` to eliminate tick-0 cold-start spikes (`< 1e-5` parity).
  - Enabled Stage-2 Regret-2 `CausalRepairCone` (`FastJAWKittingSurrogate`) with execution-consistent commits (`enable_exec_consistent_commit=True`), valid navigation-edge filtering (`network.has_edge`), active-loading shielding (`_load_end > step`), and symmetric `p4_choke_robust` corridor-oscillation wakeup arbitration (8-tick cooldown).
  - Tightened anytime SLA caps (`17.5 / 29.0 ms` under `35 ms`), locking pooled wall-clock P99 to `18.55 ms` (Cohort A) and `22.62 ms` (Blind Cohort B).
- **Quarantined `VAL-72` Ablations & `2 × 2` Trigger × Solver Decoupling (`experiments/run_post_v120_audit_and_ablation.py`, `results/g4_val72_repair_ablation.csv`, `Tests/test_post_v120_ncsr_audit.py`)**:
  - Quantified single-factor contributions (`w/o Cone` `+14.32%` $p=4.30\times 10^{-5}$; `Legacy-Scorer` `+16.21%` $p=3.02\times 10^{-4}$; `w/o AHG-RL` `+28.60%`; `w/o ZeroChurn` `+4.60%`) and isolated trigger–solver co-adaptation (`RuleV10 + CoRe-Sched` `4,190.3` `72/72`).
- **Dual 120-Episode Holdouts & Gate G1 Re-Verification (`experiments/run_g5_pristine_blind_holdout.py`, `results/g5_pristine_blind_holdout.csv`, `fig7_dual_cohort_and_ablation.png`)**:
  - **Cohort A (`120` eps)**: `CoRe-Sched` ranks **#1 overall** (`5,177.9` Mean $J_A$, `120/120` 100%, `15.52 / 18.55 ms` P95/P99).
  - **Single-Shot Blind Cohort B (`120` untouched eps)**: **#1 Median $J_A$ (`827.5`)**, `118/120` (98.3%), `19.45 / 22.62 ms` P95/P99, `7/11` paired wins ($p \le 0.0132$), transparently reporting `topo4_37302` & `track2_3906` heavy-tail outliers (`6,631.5` Mean).
  - **Combined `240` Episodes (`2,880` runs)**: **#1 completion (`238/240 = 99.2%`)** and `p \le 0.00135` paired wins over `8 / 11` comparators, plus `0 / 270` Gate G1 static relaxation violations (`COR26-Ref` offline CP-SAT master relaxation + conflict-free path verification reference solver, `0` claimed exact optima) and **Fig. 7** (`fig1`–`fig7`).

## [1.2.0] - 2026-11-24

### Added & Verified (Three-Gate Scientific Closure)
- **CoRe-Sched In-Place Upgrades (`amr_sched/rl/v19_hetero_constructor.py`, `causal_repair_cone.py`)**:
  - `J_A`-aligned candidate scoring fixing legacy task-tardiness omission (`13.92%` DEV/VAL misselection eliminated).
  - Fleet-guarded counterfactual dual-arm probe (`|R| >= 4`) addressing `31.37%` single-arm LinUCB regret.
  - `CVCR-IR` footprint-aware anytime SLA guard enforcing strict `<= 35 ms` worst-tail real-time bounds (`32.43 ms` pooled P95, `34.91 ms` pooled P99 across 120 fresh blind episodes).
- **Gate G1 — Pure Zero-Fault Static Common-Subproblem Reference (`lbbd_cp_cor26.py`, `erdogan_ejor26.py`, `results/g1_static_reference_subproblem.csv`)**:
  - Aligned `COR26-Ref` Phase-1 CP-SAT physical relaxation master to exact `Simulator` dwell/travel physics (`0 / 270` lower-bound violations across 54 pure-static instances × 5 solvers) and downgraded post-Phase-1 nogood cuts explicitly to heuristic search diversification.
  - Added `EJOR26-Erdogan` (`erdogan_ejor26.py`, Erdogan et al., *EJOR* 2026) ILS + exact timing matheuristic verified end-to-end inside the identical `Simulator`.
- **Gate G2 — 2026 Dynamic FJSP–AGV Neural Competitors (`ma_trans_asc26.py`, `fgcs26_ren_gnn.py`, `train_2026_rl_competitors.py`)**:
  - Added architecture-faithful, domain-adapted reimplementations of `ASC26_MA_TRANS` (Shen, Zhang & Jin, *ASC* 193, 2026; `pt-npz` diff `7.63e-6`) and `FGCS26_REN_GNN` (Ren et al., *FGCS* 182, 2026; `pt-npz` diff `2.86e-6`), trained under exact quarantined 264-IL + 288-PPO parity (`22` registered policies total).
- **Gate G3 — Single-Session Fresh 120-Episode Frozen Blind Holdout (`run_g3_fresh_frozen_holdout.py`, `results/g3_fresh_blind_holdout.csv`, `Tests/test_three_gates_audit.py`)**:
  - Uncontended single-session 12-method × 120-episode (`1,440` audited runs) fresh blind evaluation reporting both **Pooled Wall-Clock P95/P99** and **Mean Episode P95**, updated `fig1`/`fig3`/`fig6`, and SHA-256 verified public CSV ledgers.

## [1.1.0] - 2026-11-24

### Added
- **Direct Production–AMR Baselines & Offline Exact Reference Solver (`amr_sched/baselines/`, `experiments/`, `Tests/`)**:
  - `IJPR25_DFJSPT_HMARL` (`dfjspt_hmarl_ijpr25.py`, `train_dfjspt_hmarl_ijpr25.py`, `ijpr25_dfjspt_hmarl.{pt,npz}`): Paper-faithful 3-level hierarchical MARL reproduction (Wang et al., *IJPR* 2025) trained under exact quarantined split and 288-episode PPO+IL parity with pure-NumPy inference (`7.63e-6` parity).
  - `COR26_LBBD_CP` (`lbbd_cp_cor26.py`, `run_lbbd_exact_reference.py`): Offline exact Logic-Based Benders Decomposition reference solver (van Os & Basten, *COR* 2026) coupling OR-Tools `CP-SAT` with Rust conflict-free spacetime verification across 54 static/known instances (`6/24` proven global optima on window bottlenecks).
  - Unified 120-episode baseline closure & pure-efficiency $H_1$ audit runner (`run_baseline_closure_suite.py`), unit test suite (`Tests/test_baseline_closure.py`), updated `fig3_main_benchmark.png`, and new `fig6_pure_h1_and_lbbd.png`.

## [1.0.0] - 2026-11-23

### Added
- **CoRe-Sched Dual-Engine Learning & Commitment-Preserving Incremental Optimization (`amr_sched/rl/`, `amr_sched/cvcr/`, `amr_sched/baselines/`)**:
  - `AHG-RL` Learning Engine: 5-entity heterogeneous graph attention encoder (`v19_hetero_graph.py`), 4-stage autoregressive semantic constructor (`v19_hetero_constructor.py`, `BC -> KL-anchored SMDP-PPO`), online `Contextual LinUCB` coupling selector, and exact (`< 1e-5`) PyTorch / pure-NumPy parity.
  - `CVCR-IR (Seq-Diff)` Incremental Optimization Engine (`evaluator.py`): Exact per-AMR effective task-sequence differencing (`seq_diff_b2=True`) restoring incremental reservation cache hits from `0.00%` to `73.68%` isolated (`86.8%–94.7%` closed-loop) at `median |ΔJ| = 0.00`, paired with $O(1)$ runtime telemetry.
  - Unified policy registry (`policy_registry.py`) registering `core_sched` / `CoRe-Sched` (`V19_ADAPTIVE_RL`), `AHG-RL` ablations, internal CVCR optimizers, and 2025–2026 literature baselines.
  - Five 300-DPI publication figures (`results/figures/fig1_core_sched_overview.png` through `fig5_dual_layer_and_scaling.png`).
- **Dual-Layer Reconciliation, 62-Node 4-Axis Scaling & 3D Warehouse Benchmark Reproduction (`experiments/`, `tools/`)**:
  - Discrete (Layer A) vs continuous physical ROS 2 / Nav2 / Gazebo (Layer B) reconciliation runner (`experiments/run_dual_layer_reconciliation.py`).
  - 62-node 4-axis scaling and real-time budget benchmark runner (`experiments/run_workshop_scaling_4axis.py`).
  - Independent reproduction of Wu et al. (*EJOR* 2026) 3D warehouse order-picking and AGV routing (`experiments/ejor26_warehouse_repro/`).
  - Full-scale 50-node metric wheelset maintenance workshop layout and ROS 2 / Nav2 closed-loop runner (`tools/wheelset_scene/workshop_v2_layout.py`, `run_wheelset_v2_full_chain.py`).

## [0.3.0] - 2026-11-20

### Added
- **Execution-Aware CVCR Scheduling Core & Literature Baselines (`amr_sched/cvcr/`, `amr_sched/baselines/`)**:
  - Causal snapshot capture (`snapshot.py`), incremental B2 reservation evaluator (`evaluator.py`), window-protected routing (`v17_window_protection.py`), frontier synthesis (`v18_frontier_synthesis.py`), chronic corridor belief & choke arbitration (`p4_belief_choke.py`), and physical ROS 2 bridge (`physical_bridge.py`).
  - Causal adapters for 2024–2026 literature baselines (`baselines_2026.py`, `spga_cor2026.py`, `top_venue_baselines.py`).
- **Native Rust Zero-Copy FFI & Batch Parallel SIPP (`crates/`)**:
  - Half-open integer interval reservation table (`crates/reservation_core`) and packed-`u64` Spacetime A* / batch parallel SIPP (`crates/spacetime_planner`).
- **ROS 2 / Nav2 / AgileX SCOUT Mini Digital Twin Bridge (`tools/live_bridge/`, `tools/ros2/`, `RAWSimO.Live/`)**:
  - Costmap corridor projector, RViz CVCR overlay, CAN 2.0B / `vcan0` bridge, and C# `.NET 6` live TCP JSONL digital twin.
