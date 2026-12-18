# Documentation Index

## Public Platform Guides & Reference

| Guide | Scope |
| --- | --- |
| [English portal](../README.md) · [简体中文门户](../README_zh.md) | Platform overview, industrial applications, architecture, and quick start |
| [Unified Industrial Operations Console](../web/README.md) | Six workbenches, five guided demos, REST/WS API, and control-plane security |
| [System architecture](architecture/ARCHITECTURE.md) | Five-layer architecture, unified Rust workspace, operational presets, and boundaries |
| [Security & safety policy](../SECURITY.md) | Fail-closed actuation default, Rust FFI memory safety, RBAC, and vulnerability reporting |
| [Railway overhaul operating guide](RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes, sublines, and material-flow operating procedures |
| [Railway freight overhaul automated material transfer workflow](面向铁路货车智慧检修的物料自动化转运作业技术流程.md) | Stage I nine-part BOM, physical ASRS/putaway closure, dual clocks, bottleneck prediction, and joint repair workflow |
| [Model abstraction specification](MODEL_ABSTRACTION_SPEC.md) | Process topologies, fleet capabilities, and strict inventory semantics |
| [Onsite robot commissioning guide](ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | Pre-commissioning checklist, SE(2) calibration, and hardware acceptance boundary |
| [Gazebo integration](../tools/ros2/amr_gazebo_guard/README.md) · [ROS 2 docking servo](../tools/ros2/wheelset_axis_servo/README.md) | Physical 1:25 workshop simulation and ROS 2 execution packages |
| [RAWSim-O live integration](../interop/LIVE.md) · [Protocol reference](../PROTOCOLS.md) | External simulator bridges and live JSON Lines / VDA 5050 interfaces |
| [Changelog](../CHANGELOG.md) | Public release history and notable platform changes |
| [Contributing](../CONTRIBUTING.md) · [Third-party SBOM (CycloneDX 1.5)](THIRD_PARTY_SBOM.cdx.json) | Verification commands, CI engineering gates, and software bill of materials |

## Research Notes & Baseline Audits

| Document | Scope |
| --- | --- |
| [EJOR 2026 integrated scheduling paper absorption](research/ejor_2026_06_038_absorption.md) | Reading notes for DOI `10.1016/j.ejor.2026.06.038`, IS3AP model/matheuristic/experiments, and implications for AMR-Scheduler |
| [Stage A algorithm baseline freeze](research/stage_a_algorithm_baseline_freeze.md) | Canonical v4.1 five-layer taxonomy, provider/flag mapping, algorithm inventory, objectives, call sites, and test gaps at `4251877` |
| [Stage B unified formulation and evaluator pilot](research/stage_b_unified_formulation_and_pilot.md) | Unified math specification, canonical lexicographic evaluator contract, B0/B1/B2 pilot protocol and exploratory results |
| [Stage B pilot raw results](research/stage_b_pilot_R1_19_1800.json) | Paired 3-seed development pilot JSON with source hashes and per-run objective records |
| [Stage B+ mathematical closure, compute-budget & pruning audit](research/stage_bplus_closure_and_pruning_audit.md) | Four-state constraint closure, `R1_19/10023` causal root cause, 63-run orthogonal screening pilot, IS3AP/WareRover positioning, and Keep/Isolate/Prune ledger |
| [Stage B+ 63-run orthogonal pilot raw JSON](research/stage_bplus_pilot.json) | Paired 3-stratum × 3-dev-seed × 7-arm orthogonal pilot with dual compute budget, tail latencies, useful-replan ratios, and 54/54 fair-arm `PASS` |
| [Stage B+ R1_19/10023 causal trace JSON](research/stage_bplus_mechanism_trace_R1_19_10023.json) | 11-arm single-factor ablation and first-divergence trace proving `V5` priority overwrite of `causal_deta` |
| [Stage B+ IS3AP Level-0 exact reference JSON](research/stage_bplus_is3ap_common.json) | 4 canonical static IS3AP subproblem exact CP-SAT optima, supply-relaxation lower bounds, and independent replay records |
| [Stage C+D+E unified optimization & 720-run holdout confirmatory report](research/stage_cde_unified_optimization_and_confirmatory_report.md) | Redesigned exact-integer lexicographic joint coordinator, damped dual pricing, fast CVCR commitment gate, 720-run sealed holdout statistics (`90/100` wins, 5/5 Holm `p<0.01`), and final pruning verdict |
| [Stage E 720-run sealed holdout confirmatory JSON](research/stage_e_holdout_confirmatory.json) | Pre-registered 5-stratum × 20-unseen-seed × 7–8-arm confirmatory dataset (`720/720 PASS`, `720/720 OBSERVED external_cost`, `9/9 source_sha256` verified) |
| [Stage E+ closure, external competitors, exact oracle gap & CAMV-RH report](research/stage_eplus_camv_rh_confirmatory_report.md) | P0/P1 audit closures (`S3` active shock, v2 execution-tracked CVCR, mechanism attribution, pre-registered endpoints, `M2-Ext-Unified`), 12-instance `12/12 OPTIMAL` exact oracle gap (`CAMV_RH` `3.216%`), 800-run fresh holdout (`800/800 PASS`), and honest Stop-Complicating promotion verdict |
| [Stage E+ 800-run fresh sealed holdout JSON](research/stage_eplus_camv_holdout_confirmatory.json) · [Pre-run manifest](research/stage_eplus_camv_holdout_confirmatory.manifest.json) | Fresh untouched seed blocks `31101..31520` (`5 strata × 20 seeds × 8 arms`, including `C_order_only`, `C_match_only`, `B_ils_rh`, `B_cpsat_rh`, `CAMV_action`, `CAMV_RH`) |
| [Stage E+ 12-instance exact CP-SAT oracle gap JSON](research/stage_eplus_exact_oracle_gap.json) | Certified `12/12 OPTIMAL` single-epoch joint selection, carrier assignment, kitting, and corridor-sequencing oracle gaps (`EDD_ref`, `C_joint_no_price`, `B_ils_rh`, `B_cpsat_rh_5ms`, `CAMV_RH`) |
| [Stage F (Commit 1) causality, matched-budget, surrogate alignment & live oracle report](research/stage_f_mechanism_alignment_and_live_oracle_report.md) | P0 CI causality fix (`core_sched_joint`/`online_crc_lns` deterministic budgets), P1 pre-charged `EvalBudget` + 120-run matched-budget dev sweep, P2 72-intervention A/A-verified counterfactual surrogate alignment, P3/P4 `46/46 OPTIMAL` live-extracted exact oracle, and source-verified unification findings |
| [Stage F P1 120-run matched-budget dev JSON](research/stage_f_dev_matched_budget_256.json) · [Manifest](research/stage_f_dev_matched_budget_256.manifest.json) | Dev calibration sweep (`eval_budget=256`, `M0_BnB`, `M0_BnB_swap`, `B_ils_rh`, `CAMV_RH`, `B_cpsat_rh`, `120/120 PASS`) |
| [Stage F P2 72-intervention surrogate alignment JSON](research/stage_f_surrogate_alignment.json) | Full-tape A/A-verified counterfactual replay measuring `F_dag` alignment (`selection_swap` `100%` sign agreement vs `accepted_improving` `tau_b=-0.3164`) |
| [Stage F P3/P4 46-snapshot live exact oracle JSON](research/stage_f_live_exact_oracle.json) · [Snapshots](research/stage_f_live_exact_oracle.snapshots.json) | Unmodified live snapshots (`22` nominal + `24` constrained fleet, `46/46 = 100% OPTIMAL`, `kitting_pair_present` regime split, budget sweep `{64,128,256,512}`) |
| [Stage G0 historical mechanism audit & production ceilings](research/stage_g_historical_mechanism_matrix.md) | 18 historical/current algorithms mapped to 4-level traceability and verified `compute_production_ceiling` bounds for `Workshop-F`, `railway03_slp`, and `wheelset_workshop_v2` |
| [Stage G0 process-timing credibility audit (`T0/T1/T2`)](research/stage_g_process_timing_credibility_audit.md) | Live `Wagon 0` trace, `kitting_dag.py` vs G4 JSON audit, and Three-Tier Timing Benchmark Contract (`T0` frozen, `T1` industry sensitivity, `T2` site-calibrated placeholder) |
| [Stage G1 unified multi-step kernel, TTQ oracle & ablation report](research/stage_g1_unified_kernel_and_ttq_report.md) | `O(V_d + E_d + d log n)` incremental evaluator, shared `UnifiedShopModel`, `UOK` TTQ dominance (`0.0031%` at `500 ms`, `0.0000%` at `5 s`), 150-run ablation, `T1` sensitivity, single-flight latency FSM, and honest rolling-horizon overfitting diagnosis |
| [Stage G1 raw JSON datasets](research/stage_g1d_ttq_oracle.json) · [Ablation](research/stage_g1d_ablation_h0_h3.json) · [Latency](research/stage_g1d_decision_latency.json) · [T1](research/stage_g1d_t1_timing_sensitivity.json) · [G1b Alignment](research/stage_g1b_multistep_alignment.json) | Complete machine-readable Stage G1 experimental records (`12`-snapshot TTQ, `150`-run ablation, `32`-run latency sweep, `42`-run `T1` sensitivity, `72`-intervention alignment) |
| [Stage G2 final convergence & engineering acceptance report](research/stage_g2_final_convergence_and_acceptance_report.md) | Frozen `M2-Ext-Unified` (`H7_m0_bnb`) 450-run sealed holdout confirmation (`70W/5L`, `-61.9%` tardiness, `5/5` Holm-significant, `0.31 ms` p99), `E0..E6` flagship 100-AGV steady-state (`54–75` wagons/day, `<=3 h`, `100%` AGV transfer, `0` collisions/deadlocks up to `200` AGVs), and `T0/T1` cross-layout generalization |
| [Stage G2 sealed holdout JSON](research/stage_g2_holdout_confirmatory.json) · [Manifest](research/stage_g2_holdout_confirmatory.manifest.json) · [Engineering acceptance JSON](research/stage_g2_engineering_acceptance.json) | Pre-registered clean-HEAD (`236d98d`) 450-run sealed holdout (`450/450 PASS`) and 29-case `E0..E6` acceptance dataset (`29/29` operational safety `PASS`, `8/8` `full13 PASS` on authored-berth maps) |
