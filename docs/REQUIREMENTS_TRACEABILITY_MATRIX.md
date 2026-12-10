# Requirements traceability matrix — v2.15.0

“Verified in simulation/software” refers only to the linked evidence. Physical, site, and academic milestones require separate acceptance. In particular the hardware status is `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`.

## Graduation thesis — original requirement IDs

R1–R6 reproduce the six student tasks verbatim in the original task book and its requirements record. RC1–RC6 follow the internal project research-content taxonomy. [任务书需求记录 §1–2](任务书/任务书需求记录.md) · [任务书原文](任务书/任务书原文.txt)

| ID | Original requirement | Verified in simulation/software | Physical/site/academic milestone pending |
|---|---|---|---|
| R1 | 文献调研与开题：查阅AGV调度、多车路径规划、制造物流系统等相关文献不少于15篇（含外文文献），完成开题报告；调研铁路货车检修车间的物料配送业务流程，明确配送任务类型、通道布局特征与调度需求，形成需求分析文档。 | Source transcription and requirements extraction are archived. | Signed opening report, field survey and academic acceptance. |
| R2 | 场景建模与调度方法设计：将车间物流通道与站点抽象为节点-边网络模型，定义配送任务、AGV状态等核心对象及其属性，建立以总完成时间和任务准时率为目标的调度模型；设计"任务分配-路径规划-冲突消解"的调度方法及加急任务插入的动态重调度策略，形成调度方法设计文档。 | Graph and scenario loader; guarded execution and urgent insertion. | Method document review and calibration. |
| R3 | 系统设计：完成系统总体架构设计，划分任务管理、物流网络管理、调度决策、AGV状态监控与数据存储等功能模块，明确各模块职责、数据流与接口关系，绘制系统架构图与模块设计文档。 | [Architecture overview](architecture/ARCHITECTURE.md), session interfaces. | Review and acceptance of all five module designs and interfaces. |
| R4 | 系统实现：基于Python技术栈实现系统原型，完成物流网络建模、任务录入与生成、调度决策执行、AGV状态监控、路径与时序结果输出等核心功能，实现调度过程的可视化展示。 | [Console/API](../web/server.py) and unified API tests. | Not a commissioned site system. |
| R5 | 算例应用验证：构造不同任务规模（如20/50/100项任务）、AGV数量（如2/4/6台）与通道负荷的算例，通过系统运行完成功能测试与性能验证，以配送完成时间、任务准时率、AGV利用率、冲突等待次数等指标与基准策略对比分析，讨论AGV配置数量的合理性，形成测试分析报告。 | Integrated study and commitment study; industrial sizing is workload-specific. | Site sizing and thesis test-report acceptance. |
| R6 | 论文撰写与答辩：按学校规范完成毕业论文撰写、查重与答辩，完成外文文献翻译。 | Reproducible software evidence supports writing; it does not complete this requirement. | Thesis submission, plagiarism check, defense and foreign-literature translation. |

## Internal project — research-content IDs

| ID | Official requirement | Verified in simulation/software | Physical/site/academic milestone pending |
|---|---|---|---|
| RC1 | 异构机器人自适应对接与转运 | Heterogeneous capability and receipt-bound simulated docking/transfer; TC2, TC4. | Adaptive physical docking and handoff across robot types. |
| RC2 | 全流程智能物流与物料追溯 | Four sublines, ASRS/WMS, BOM, serial kitting and custody; TC1, TC4, TC6. | Site inventory and receipt reconciliation across all transfers. |
| RC3 | 主副线协同与生产物流联合优化 | Main line / four-subline HJ-CoOpt, CRC-LNS evaluation and commitment gates; TC3, TC5. | No blanket superiority or on-site validation. |
| RC4 | 高并发异构集群时空协调 | Configured ≥100 heterogeneous AGVs tested; traveling and busy concurrency reported separately; TC2. | Site concurrency, swept clearances and physical safety. |
| RC5 | 高节拍产能与瓶颈预测干预 | Target ≥50 wagons/day; dual-clock ≤3 h and bottleneck forecasting evaluated separately; TC3, TC7. | Measured site throughput, both clocks, and effectiveness of interventions. |
| RC6 | MES/WMS 集成管控、交接与 SOP | WAL-backed order acknowledgments, inventory, and occupancy-first restart reconciliation; TC4, TC6. | Production MES/WMS integration and on-site SOP sign-off. |

## Advisor views

| View | Verified in simulation/software | Physical/site/academic milestone pending |
|---|---|---|
| 看 | Visualize map, fleet state, clocks and custody. | Calibrate site observability. |
| 动 | Exercise guarded dispatch and simulated handoff. | Safety-authorized robot actuation and contact handoff. |
| 调 | Replay urgent insertion and legal pre-departure swaps. | Site recovery after physical commitment. |
| 研 | Inspect controlled comparisons, separate from implementation gates. | Broader external replication. |

## Formal KPIs

| ID | Target | Software interpretation / acceptance boundary |
|---|---|---|
| KPI1 | Four sublines connected | Verify all four modeled branches and site handoffs independently. |
| KPI2 | 100% required cross-line AGV transfers | Audit transfer denominator and matched receipts; completed-wagon BOM is not proof of all transfers. |
| KPI3 | Single-wagon turnaround ≤3 h under dual clocks | Publish disassembly-start and exogenous-arrival cohorts separately; unfinished work does not pass either clock. |
| KPI4 | ≥100 heterogeneous AGVs with zero observed collision/deadlock | Separate configured fleet, traveling and busy concurrency. No implication that 100 move simultaneously or of physical safety. |
| KPI5 | ≥50 wagons/day | Count completed wagons within the declared shift horizon; confirm physical shift capacity separately. |

## Technical capabilities

| ID | Capability | Traces to |
|---|---|---|
| TC1 | Workshop graph and four-sublines process/transport model | R2, R3, RC2 |
| TC2 | Heterogeneous traffic, G3 clearance and guarded reservations | R2, R4, RC1, RC4 |
| TC3 | Joint release, station scheduling, fleet dispatch and sizing | R2, R5, RC3, RC5 |
| TC4 | Receipt-bound adaptive docking and serial custody | R3, R4, RC1, RC2, RC6 |
| TC5 | Urgent orders, constrained recovery and commitment protection | R2, R4, RC3 |
| TC6 | Order idempotence, inventory conservation and ASRS/WMS | R3, R4, RC2, RC6 |
| TC7 | Bottleneck diagnosis, forecasting and dual-clock accounting | R5, RC4, RC5 |
| TC8 | Live console, exports and reproducible study artifacts | R1, R3, R4, R5; supports R6 |

## Grand Plan streams

| Stream | Scope | Evidence anchor |
|---|---|---|
| A — Model and requirements | [Architecture](architecture/ARCHITECTURE.md) |
| B — Production and dispatch | Integrated study |
| C — Execution and traffic | Guarded runtime |
| D — Dynamic recovery | Commitment study |
| E — Capacity and system evaluation | Mission A traffic report |
| F — Console and physical integration | [Console](../web/server.py) and HIL contract tests |

Additional evidence: [Graph and scenario loader](../amr_sched/unified_runtime/scenario_loader.py); [Guarded runtime](../amr_sched/unified_runtime/rf_mars_engine.py); [session interfaces](../amr_sched/unified_runtime/session.py); [unified API tests](../Tests/test_unified_web_api.py); [Integrated study](../experiments/v260_integrated_prod_logistics/V260_INTEGRATED_OPTIMIZATION_REPORT.md); [commitment study](../experiments/v270_commitment_dynamic_opt/V270_COMMITMENT_DYNAMIC_OPT_REPORT.md); [Integrated study](../experiments/v260_integrated_prod_logistics/); [Commitment study](../experiments/v270_commitment_dynamic_opt/); [Mission A traffic report](../experiments/v280_high_concurrency_traffic/MISSION_A_SUMMARY.md); [HIL contract tests](../Tests/test_v270_physical_hil_contract.py).


Mission B extends RC4 and KPI4 with high-concurrency stress, RC3 and RC5 with paired natural activation and CRC-LNS scaling, and R5 with capacity resizing and dual-track confirmation. The experiment registry records P4–P7 evidence. [v2.8.0 registry](../experiments/v280_high_concurrency_traffic/track_h_registry_v280.json)

`v2.9.0` adds `T6_sgm_memir`, structural-shock-gated `T6_ClosedLoop`, certified `CRC-LNS v2.9.0` (`W ∈ {3..15}`), dual-track blind confirmation (`610/610`, `0` safety failures), and console congestion heatmaps. [v2.9.0 report](../experiments/v290_world_sota/V290_WORLD_SOTA_REPORT.md)

`v2.10.0` extends RC4, RC5, and R5 with parametric layout × traffic co-design (`L0..L3`, `300`-run fixed-G3 W1 study + `680`-run pre-registered blind confirmation on seeds `11001..11020`, `348` contrasts, `0/680` safety failures, `7,838,249` primary native planar CBF evaluations; `L3` lifting blind `R3_Cal`/`R5_Cal` arrival-based 3h compliance by `+88.16 pp`/`+86.39 pp`, 100-AGV saturated `T6` throughput from `19.53` to `155.65 jobs/h`, and pre-registered `T6-T0` layout × planner interaction by `+15.80 jobs/h`, `p_holm=0.000664`); extends RC3 with domain-benchmarked `CRC-LNS v3` (`W ∈ {3..25}`, `50/50` exploratory post-revision dev + `12/12` confirmatory zero-tuning unseen holdout dual-certified, `12W/0T/0L` vs `TS_BDY23`/`SPGA_JL26`/`CPSAT_Warm15s`/`CPSAT_Ref60s`), opt-in online rolling `CRC-LNS`, and zero-leakage selective dynamic recovery (`D1`/`D2`/`S3` blind gates `False` on `L0_frozen`, held opt-in); and extends RC1/RC6/R4 with the decoupled TCP HIL twin bridge (`4` subprocess drills recorded, `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`, `actuation_enabled=False`), onsite commissioning guide, and Co-Design Studio / HIL Web Console. [v2.10.0 report](../experiments/v2100_codesign_sota/V2100_CODESIGN_SOTA_REPORT.md) · [Onsite commissioning guide](ONSITE_ROBOT_COMMISSIONING_GUIDE.md)

`v2.11.0` establishes Brownfield fixed-layout scheduling (Track A: `A0_FIXED_STRICT` / `A1_FIXED_TRAFFIC_ORG`) as the core project & thesis mainline while preserving `v2.10.0` `A2_LAYOUT_CODESIGN` strictly isolated as Track B: extends R2, R4, R5, RC3, RC4, and RC5 with deduplicated 11-map canonical recovery + fail-honest `MV0–MV6` certification (`railway03_slp` `MV5`, `railway01` `MV3`, `railway02` `MV2`, `MAP01_v2`/`Workshop-B/E/F` `MV4`), mathematically verified four-layer capacity bounds (`U1 >= U2 >= L1 >= L2`, `0` inversions across `108` P4 probes [+ `railway02` static `MV2_NAVIGATION_DIAGNOSTIC` with `0` fabricated berths] + `894` P5 + `952` P7 runs), contractual optimal fleet sizing `N*(G, D, pi)` (`railway03_slp` R1 `N*=19` for `B0` at `95%/100%` 3h compliance and `N*=19/20` for `B3`, separately from 100-AGV stress), opt-in fixed-layout mechanisms (`B1` lock-aware dispatch & off-corridor safe-dwell, `B2` strict-`A0` directional convoy, `B4` shock recovery with active `vehicle_delay` withholding, `B5`/`A1` connectivity/U2-gated circulation loops), and two-stage checkout-invariant cryptographically sealed cross-topology blind confirmation (`p_v2110_algo_freeze.spec` `14f20be4…` sealed before authoring post-freeze `unseen_u_depot` and `unseen_comb_yard`; `p_v2110_frozen_protocol.spec` `7862e4f4…`, `952/952` blind runs across `9` topologies & `14` fresh seeds `11401..11414`, `2,519,325` native planar CBF evaluations, `0/952` safety/commitment/exclusive violations, `38/315` Global-Holm-significant contrasts including zero-shot `unseen_comb_yard` `B4` transport/wait gains [holding `L2=18.0` equal to `B0` while `-3.857` below `B3`'s `21.857`], `MAP01_v2` `A1/B0` wait reduction, and `Workshop-F` `A1` wait reductions, with `0` positive primary Holm `L2`/`within_3h_rate` wins vs strong live `T6_sgm_memir` `B0` reported honestly); and extends R4/RC1/RC6 with fail-honest 3-tier Custom Map Import (`MV2`/`MV3`/`MV5`), online `U1/U2/Q_max` calculator, interactive `T0/T3/T6` `A->B` multi-planner Web Console `v2.11.0` (`MapOnboardingPanel.tsx`), and the turnkey SCOUT Mini commissioning kit (`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`, `actuation_enabled=False`). [v2.11.0 report](../experiments/v2110_fixed_layout_cross_topo/V2110_FIXED_LAYOUT_CROSS_TOPO_REPORT.md) · [SCOUT Mini commissioning kit](../tools/scout_mini_ab_commissioning.py)

`v2.12.0` closes Plan v21 targeted scientific breakthroughs and strict-`A0` formal software acceptance for KPI1, KPI3, KPI4, KPI5, R5, and RC3–RC5 (while KPI2 full all-transfer receipt auditing remains tracked separately beyond completed-wagon BOM coverage and WMS conservation): adds certified finite-window capacity cuts (`C1–C4`, `U_tight` under scoped `U1 >= U2` and `U_tight >= L2_kit >= L2_closed`), calendar-accurate exact CP-SAT + independent `_GuardedCalendar` replayer (`16` cases, `4/4` M1 `OPTIMAL` `0.0%` gap, `3/5` M2 `OPTIMAL`, `7/7` full maps replayed with `0` errors / `0/16` scoped inversions); resolves the `B4` kitting-starvation paradox via `B4_Fair` (`S2A_B4_no_greedy_chain`, `29W/1T/0L` vs `B0` in `684` WP2 dev runs); adds demand- & choke-aware `A1_v2` (`organize_traffic_v2`) + frozen pre-deployment `select_fixed_layout_policy` + executable `adjudicate_falsification_table`; passes strict-`A0` formal software acceptance on `railway03_slp` (`290` `M2-Ext` native-CBF runs, `4,634,968` native CBF evals, `0` violations, `bounds: null` / inapplicable; 20-seed 19-AGV `R1` `50/50` wagons on `20/20` seeds, `98.30%` mean / `86.00%` min `<= 3 h` arrival compliance, `100%` completed-wagon BOM, strict conservation, plus Section-10 4-group system matrix with `0/84` Holm-significant contrasts) and native `100`-AGV 3-tier concurrency across `Workshop-F` (`cap=116`), `MAP01_v2` (`cap=130`), and `Workshop-E` (`cap=109`) (`30/30` runs Tiers 1–3 `PASS` on native Rust backend, `0/31` scoped inversions, `B4_Fair` lifting `MAP01_v2` `3.2 -> 44.8` and `Workshop-E` `1.6 -> 43.2 JPH`) plus `200`-AGV synthetic probe (`2.936 s`, `0.993 ms p50` / `2.373 ms p95`); publishes LF-pinned programmatic field-level [Railway01/02 MV5 Gap Spec](RAILWAY01_02_MV5_GAP_SPEC.md); and completes sealed two-stage cross-topology blind confirmation with verified content linkage and locally observed ordering (`algo-freeze` `67b38fe4…` pinning `309` tracked text/asset files plus `3` locally built Windows release DLLs; `blind-seal` `5de48380…`, `696` executions across `10` maps including unseen `unseen_twin_loop_depot`, `unseen_cross_junction_yard`, `unseen_asymmetric_spine`, `0` violations, `0/696` scoped inversions: `Frozen_Selector` beats `Always_B0` on `9/9` fleet-map `L2_kit` means with `8/9` primary Holm-significant, `+57.3%` on `unseen_twin_loop_depot`; `F1=SUPPORTED` [`1/1`], `F2=SUPPORTED` [`6/6`: `2` active-overlay losses on `unseen_cross_junction_yard` plus `4` no-op ties with `0` arcs disabled], `F3=REJECTED` solely by the descriptive `-3%` raw-delivery NI check with `0` negative mean kit-rate contrasts and `0` starvation-criterion failures). Hardware status remains `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` (`actuation_enabled=False`). [v2.12.0 report](../experiments/v2120_scientific_breakthroughs/V2120_SCIENTIFIC_BREAKTHROUGH_REPORT.md)

## v2.13.0 verified evidence

| IDs | Verified in simulation/software | Physical/site/academic milestone pending |
|---|---|---|
| R2, RC3, TC3, TC5 | WP1 software tests verified the opt-in transactional CoRe-Sched path (`enable_core_sched_joint=True`, strict `A0` enforced in REST API) and atomic joint proposal validation/commit/rollback in the CVCR bridge (`M4` not retained in promoted `G4`; `150 ms` proposal-acceptance deadline does not bound snapshot export wall-clock, `411.45 ms` dev max). [WP1 transaction gates](../Tests/test_v2130_wp1_core_sched_joint.py) | Site validation of guarded rescheduling and bounded snapshot export latency. |
| R5, RC3, RC5, KPI3, KPI5, TC3, TC7 | WP2 development used 147 runs and promoted `S1_M1_Governor` (`0` M4 replans across 155 blind cohorts). Local stage-ordered SHA-256 custody (no external third-party timestamping) sealed `620` `railway03_slp` `A0_FIXED_STRICT` / `M2-Ext` runs on unseen seeds `13101..13120` with zero safety violations and zero inversions against an optimistic physical ceiling that reduced to the eligible cohort cap across all `620/620` runs. Denominator is all eligible exogenous arrivals in `[0, shift_end)`. Of `42` primary Holm claims, `38` passed (`10/14` completion superiority at margin `0`, `14/14` restricted-turnaround superiority at margin `0`, `14/14` arrival-compliance noninferiority at margin `-0.015` / `-1.5 pp`) and `4` were exact `50/50` completion ceiling ties. Steady `G1_Classic`/`G4b_CoRe_Full` (`M1–M3`, M4 off) and shocks `S1–S3` are exploratory. [v2.13.0 report](../experiments/v2130_core_sched_ie/V2130_CORE_SCHED_AND_IE_REPORT.md) · [Development ablation](../experiments/v2130_core_sched_ie/wp2_dev_ablation.json) | Physical shift output and site timing measured under both KPI3 clocks. |
| R4, RC5, TC7, TC8 | WP3 verified the IE Decision Workbench (`recommendation_scope=stationary_transport_upper_bound_screening`), analysis via `/api/ie/analyze`, and report export via `/api/ie/report`. Ranked fleet configurations and `Q_max` are stationary transport upper-bound screening outputs pending timed production validation (the sealed `railway03_slp` panel evaluated `N in {19, 20, 24}` with `S1_M1_Governor` on `G2_StrongB0`). [v2.13.0 report](../experiments/v2130_core_sched_ie/V2130_CORE_SCHED_AND_IE_REPORT.md) · [Workbench gates](../Tests/test_v2130_wp3_wp4_ie_console.py) | Site surveys, timed production validation of screened fleet sizes, and calibration of sizing inputs. |
| R4, RC1, RC4, RC6, TC8 | WP4 verified six workbenches and five guided demos exposed by `/api/demos`, including the 100-AGV concurrency and HIL recovery presets. Hardware status is `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` with `actuation_enabled=False`. [Console gates](../Tests/test_v2130_wp3_wp4_ie_console.py) · [v2.13.0 report](../experiments/v2130_core_sched_ie/V2130_CORE_SCHED_AND_IE_REPORT.md) | On-site robot commissioning and safety-authorized actuation. |


## v2.14.0 verified evidence

| IDs | Verified in simulation/software | Physical/site/academic milestone pending |
|---|---|---|
| R2, RC3, KPI3, KPI5, TC3, TC7 | WP1 causal CoRe-Sched v2 and realized-recipe `ceiling_v2`; WP2-Dev promoted `G5_CoRe_v2` from 147 runs with zero safety, ceiling, and conservation failures. [Delivery report](../experiments/v2140_sota_frontier/V2140_CONVERGENCE_DELIVERY_REPORT.md) | Production shift validation against site timing and demand. |
| R5, RC3, RC5, TC3, TC7 | Sealed WP2 confirmation: 435 runs, 145 paired cohorts, zero safety violations and ceiling inversions, 16/36 primary Family A claims passing Holm. [Blind confirmation](../experiments/v2140_sota_frontier/p_v2140_blind_confirmation.json) · [Gate test](../Tests/test_v2140_wp3_wp4_and_harness.py) | Physical shift output and site measurement. |
| RC3, TC3 | CRC-LNS v4 verified 96/96 schedules; both registered holdout gates passed and 525/525 differential parity edits matched. [Holdout](../experiments/v2140_sota_frontier/p_v2140_crclns_holdout.json) | Deployment timing and validation on production shop data. |
| R4, RC5, TC7, TC8 | IE Workbench timed evidence covers N=12, 14, 19, 24; N=20 is screening only. [Delivery report](../experiments/v2140_sota_frontier/V2140_CONVERGENCE_DELIVERY_REPORT.md) · [IE gates](../Tests/test_v2130_wp3_wp4_ie_console.py) | Site survey and timed production validation of screened fleet sizes. |
| R4, RC1, RC4, RC6, TC8 | MAP02 and Railway03 TCP HIL simulator/twin passed P1-P4 with zero listed violations; static bridge compatibility passed and actuation is disabled. [Physical artifact](../experiments/v2140_sota_frontier/p_v2140_physical_closed_loop.json) | Onsite robot commissioning and safety-authorized actuation. |

## v2.15.0 verified evidence

| Requirement / Finding | Verified v2.15.0 implementation and evidence | Remaining gap |
| --- | --- | --- |
| FM-01, FM-05, FM-06, FM-09 | Live bridge `actuation_enabled=False` default, TLS/token non-loopback guards, single-client lease, Web Console Bearer RBAC/WS `1008`/CORS/SSRF/quota/sanitization/`runtime_track` `409` isolation, non-blocking bounded-queue `LiveServer`, and frozen legacy `NativeTransactionOwner`. [Wave 1 tests](../Tests/test_v2150_wave1_p0.py) · [Wave 2 tests](../Tests/test_v2150_wave2_p1.py) | Enterprise IdP/mTLS deployment integration. |
| FM-02, FM-03, FM-04, FM-11 | Unified Rust workspace (`crates/Cargo.toml`) with release `panic="unwind"` and `overflow-checks=true`, verified cross-FFI unwind probes (`-1`), `>64` obstacle planar CBF without truncation (fail-closed `>4096` / non-finite), Rust `AdaptivePlannerCtx` `Mutex`, and 8-thread Python FFI stress verification. [Rust workspace](../crates/Cargo.toml) · [Wave 1 tests](../Tests/test_v2150_wave1_p0.py) | Formal Rust Miri/ASAN fuzzing pipeline. |
| FM-07, FM-08, FM-10 | VDA 5050 v3.0.1 validation (`uagv/v3`, `instantActions`, `zoneSet`, `releaseLossBehavior`, `RETRIABLE`, `retain=True` denial, Railway03 pure adapter), five-domain `reconcile_disconnect()` blocking re-dispatch until verified, `immobilize_carrier()` physical obstruction closures + repair cone visibility + token clearance, and `CustodyStore.retire_workpiece()` + versioned checkpoints. [HIL transport](../amr_sched/unified_runtime/hil_transport.py) · [Physical bridge](../amr_sched/unified_runtime/physical_closed_loop.py) · [Custody store](../amr_sched/unified_runtime/custody.py) | Onsite VDA 5050 broker & physical robot commissioning (`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`). |
| FM-12, FM-13, FM-14 | `< 15 ms` p95 incremental `export_native_snapshot()` with exact `compute_digest()` parity, non-destructive timeout guidance retention in `OnlineCRCLNSCoordinator`, exact two-stage DETA matching (`< 200 ms` at `500 x 1,000`, zero ULP loss, anti-starvation floor), and `AdaptiveServoDock` dual-threshold hysteresis + damping. [Wave 3 tests](../Tests/test_v2150_wave3_p2.py) | Physical LiDAR closed-loop docking tuning onsite. |
| FM-15, FM-16, FM-17 | `verify_benchmark_assets.py` `--strict`/`--no-strict`, orphan rejection, and Ed25519 signature hook; `I0–I5`/`HOLD` + 21-project C# governance in `ASSET_INHERITANCE.md`; comment-stripped Rust panic-guard lint, `tomllib` manifest checks, zero tracked native binaries, hardened CI workflow, `RAWSimO.Hardware.csproj` x86 guard, GPL-3.0 Section 5(a) + third-party notices, and CycloneDX 1.5 SBOM. [Asset verifier](../tools/verify_benchmark_assets.py) · [Engineering lints](../Tests/test_repo_engineering_lints.py) · [CycloneDX SBOM](THIRD_PARTY_SBOM.cdx.json) | Optional external signing key provisioning in release pipeline. |
