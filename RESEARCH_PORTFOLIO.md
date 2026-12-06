# Research Portfolio

Internal engineering and research reference. Use the [asset inheritance matrix](docs/ASSET_INHERITANCE.md) for the reuse scope and limitations of individual methods. Release and acceptance evidence is indexed in the [experimental archives](docs/INDEX.md#part-b-internal-research--experimental-archives).

**Runtime-integrated** means the unified runtime can call the implementation. **Adapted** means a runtime provider inherits a method under a narrower or different contract. **Independent research** means an experiment or solver runs through its own harness. **Historical archive** means the artifacts preserve earlier results, negative findings, or retired configurations.

## 1. Production–Logistics Joint Scheduling

- **CoRe-Sched and CVCR-IR** established commitment-aware joint construction and candidate evaluation in the earlier research simulator. The transaction owner and evaluator support iteration under legal execution commitments. **Independent research and historical evidence.** [Production model](amr_sched/cvcr/production.py) · [Evaluator](amr_sched/cvcr/evaluator.py) · [Historical RL attribution audit](results/cpsa_physical_adaptation/historical_rl_attribution_audit.md)
- **HJ-CoOpt** adds optional release pacing, adaptive admission, station priorities, and chained dispatch to the unified engine. An independent CP-SAT model provides small-instance reference evidence alongside workshop runs. **Runtime-integrated, optional.** [Co-optimizer](amr_sched/algorithms/hj_coopt.py) · [Exact reference](experiments/v260_integrated_prod_logistics/exact_joint_cpsat.py) · [Integrated optimization report](experiments/v260_integrated_prod_logistics/V260_INTEGRATED_OPTIMIZATION_REPORT.md)
- **BMF-FJ** studies non-nested parallel service with eligibility and fidelity constraints. The runtime inherits a compact station policy from the broader exact and heuristic comparison suite. **Adapted.** [Runtime policy](amr_sched/algorithms/bmf_fj.py) · [Benchmark scheduler](experiments/bogie_non_nested_v11/schedulers.py) · [Non-nested bogie report](results/bogie_non_nested_v11/BOGIE_NON_NESTED_V11_REPORT.md)

## 2. Learning-Augmented Combinatorial Optimization

- **AHG-RL, V19, and V20.1** trace a progression from heterogeneous graph construction and learning-guided selection to bounded search over coupled neighborhoods and follow-up liveness audits. **Independent research and historical evidence.** [Graph encoder](amr_sched/rl/v19_hetero_graph.py) · [V19 constructor](amr_sched/rl/v19_hetero_constructor.py) · [V20 search](amr_sched/rl/v20_najs.py) · [Follow-up audit harness](experiments/v20_1_closure/) · [Historical learning audit](results/cpsa_physical_adaptation/historical_rl_attribution_audit.md)
- **SG-LADP and CA-SG-LADP** move from structure-guided rolling-horizon decisions to a congestion-aware policy. The unified provider uses a lightweight adaptation for its traffic and station contexts. **Independent research and adapted runtime provider.** [SG-LADP harness](experiments/dual_track_v8/l4_structure_adp/run_p03_v8.py) · [CA-SG-LADP kernel](experiments/system_evolution_v9/l4_congestion_transfer/workshop_ca_ladp.cpp) · [Runtime provider](amr_sched/algorithms/ca_sg_ladp.py) · [Structure-guided report](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [Congestion transfer report](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md)

## 3. Dynamic Commitment & Recovery

- **CVCR-IR and L-RHO** separate irrevocable commitments from legal repairs and study rolling keep/release and reassignment choices with causal inputs. **Independent research and historical evidence.** [Commitment rules](amr_sched/cvcr/commitment.py) · [Transaction owner](amr_sched/cvcr/transaction.py) · [L-RHO policy](amr_sched/cvcr/lrho.py) · [Historical RL attribution audit](results/cpsa_physical_adaptation/historical_rl_attribution_audit.md) · [Decision headroom report](results/decision_headroom/decision_headroom_report.md)
- **PDG 2.0** monitors blocked progress and studies recovery in specific wait-dependency structures. **Independent research and historical evidence.** [Monitor](experiments/v20_1_closure/pdg2_monitor.py) · [Escape rules](experiments/v20_1_closure/pdg2_escape.py) · [Structural dependency audit](experiments/v20_1_closure/exp1_structural_pdg_scc.py)

## 4. Heterogeneous Fleet Dispatch

- **RF-MARS** provides the workshop, capability, and transport model inherited by the unified fleet engine. Serialized custody and kitting are exposed through the session. **Runtime-integrated with historical standalone evidence.** [Workshop model](amr_sched/rf_mars/) · [Unified fleet engine](amr_sched/unified_runtime/rf_mars_engine.py) · [Heterogeneous kitting report](results/rf_mars_v5/W3_L4_HETERO_KITTING_REPORT.md) · [Joint acceptance](experiments/v240_joint_acceptance/V240_JOINT_ACCEPTANCE_REPORT.md)

## 5. Spatiotemporal Path Planning

- **EA-CPSIPP** studies congestion-aware safe-interval planning and compares execution in discrete and separate simulator harnesses. **Independent research with reusable native primitives.** [Adaptive traffic kernel](crates/adaptive_traffic_core/) · [SIPP adapter](amr_sched/planners/rust_sipp_planner.py) · [Evidence audit](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [Gazebo causal audit](results/ea_cpsipp_closure/gazebo_threeway_causal_audit.md)

## 6. Traffic Admission & Bounded Waiting

- **MesoTE-Flow and DETA** study different parts of the shared-road problem. MesoTE-Flow tests mesoscopic admission independently. DETA supplies aging and request-priority decisions inside the unified executor. **Independent research and runtime-integrated policy, respectively.** [MesoTE-Flow](amr_sched/mesoteflow/core.py) · [DETA](amr_sched/algorithms/deta.py) · [MesoTE-Flow scientific boundaries](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) · [Bounded-waiting report](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [Joint closure](experiments/v250_joint_closure/V250_JOINT_CLOSURE_REPORT.md)

## 7. Safety Control

- **Headway-CBF** provides a runtime headway gate with a contract-specific separation argument. **OCCMPC** studies occlusion and tracker dropout in independent control experiments. **RAMP** studies reservation-conditioned learned motion primitives in controlled simulations. **Runtime-integrated, independent research, and independent research respectively.** [Headway provider](amr_sched/algorithms/headway_cbf.py) · [OCCMPC-related control kernel](experiments/dual_track_v8/l2_dropout_filtering/control_kernel_v8.cpp) · [RAMP study](experiments/res_guided_avoidance/run_ramp_study.py) · [Headway report](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [Dropout report](results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md) · [Historical RL attribution](results/cpsa_physical_adaptation/historical_rl_attribution_audit.md)

## 8. Autonomous Docking

- **AdaptiveServo-Dock** links stopped-pose evidence to simulated handoff. Independent control studies exercise alignment, receiving-side checks, and recovery, while the runtime integrates a measured-evidence provider. **Runtime-integrated with independent control evidence.** [Docking provider](amr_sched/algorithms/adaptive_servo_dock.py) · [Docking study](experiments/system_evolution_v9/l2_autonomous_docking/) · [Docking report](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md)

## 9. Industrial System Design & CAPEX

- **CAPEX and RF-MARS** connect observed station and fleet load to bottleneck diagnosis and resource sizing. The console exposes an advisory capacity analysis over committed state. Historical experiments cover bottleneck classification and investment alternatives. **Adapted runtime analysis and independent design studies.** [Capacity analysis](amr_sched/algorithms/bottleneck_capex.py) · [System study](experiments/system_evolution_v9/l5_bottleneck_system/) · [Bottleneck system report](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) · [Integrated resource study](experiments/v260_integrated_prod_logistics/V260_INTEGRATED_OPTIMIZATION_REPORT.md)
