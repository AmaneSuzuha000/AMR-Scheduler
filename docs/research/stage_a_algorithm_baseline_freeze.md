# Stage A：v4.1.0 / `4251877` 算法基线与五层语义冻结审计

**审计基线**：`main` / `feature` 当前共同基线 `4251877`（v4.1.0 发布后 CI 7/7 通过的提交）。本阶段只做只读审计与两类**加法式**基础设施：① 在 `layer_taxonomy.py` / `algorithm_registry.py` 中显式区分“旧解析槽位”与“规范五层”；② 新增只读公共评价器 `objective_contract.py` 及门禁测试。**未修改任何现有求解器的决策行为、默认开关、冷冻场景或安全边界。**

---

## 1. 规范五层 Taxonomy（论文/实验唯一口径）

唯一来源：`amr_sched/unified_runtime/layer_taxonomy.py` 的 `V4_LAYER_TAXONOMY`。

| 层级 | 标识 | 决策职责 | 对应组成 |
| --- | --- | --- | --- |
| **L1** | `production_decision_control` 工业生产决策与瓶颈控制 | 订单/投放决策、瓶颈预测、拥堵影子价格、容量/投资分析 | 因果瓶颈预测、CONWIP 投放、shadow price、Bottleneck-CAPEX（只读规划） |
| **L2** | `production_logistics_joint_optimization` 生产物流联合优化 | 工位队列/准入节奏、并行工位联合排程、执行承诺约束安全修复 | CoRe-Sched、M4 反事实门控、Online CRC-LNS、Incremental Shop Eval、Fixed-Layout Dispatch、Learned Repair Selector、Fixed-Layout CP-SAT（限制问题 oracle） |
| **L3** | `heterogeneous_fleet_resource_management` 异构车队资源管理 | 五类能力矩阵匹配、派单老化/延迟界、电池与充电日历、跨层外部性匹配 | DETA、BMF-FJ、HJ-CoOpt、V400 externality/DETA/charge flags |
| **L4** | `multi_vehicle_spatiotemporal_coordination` 多车时空协同 | 时空路径/预约、优先级协调、LNS2-PBS 修复、WinkTPG 执行顺序、走廊疏散 | Rust SIPP、CA-SG-LADP/SG-LADP/Plan_RHO、LNS2-PBS、WinkTPG、corridor evacuation |
| **L5** | `physical_execution_safety` 物理执行安全 | 连续/离散前向安全过滤、对接伺服闭环、物理执行门禁 | Headway-CBF、Native MetricShield、AdaptiveServo_Dock |

> **重要约定**：`algorithm_registry.ProviderSpec.layer` 仍保留为**旧解析槽位**（`L2`, `L2.docking`, `L3`, `L4`, `L5`）以兼容既有 API、控制台选择键和 checkpoint；论文、实验表格和诊断输出统一使用新增的 `canonical_layer` / `canonical_layer_name`。不要把旧槽位值当作规范层级引用。

### 1.1 Provider 的旧槽位 → 规范层级映射

`default_algorithm_registry().describe()` 现在同时返回 `layer`（旧槽位）与 `canonical_layer`（规范五层）。

| Provider | 版本 | 旧解析槽位 | **规范层级** | 等价级别 / 定理范围说明 |
| --- | --- | --- | --- | --- |
| Headway-CBF | `python-temporal-v1` | `L2` | **L5** | `FAITHFUL_ADAPTED_POLICY`；离散图运行时加 Rust `atc_shield_filter` 走廊检查；CBF 连续时间定理仅限平面动力学 |
| Headway-CBF（MetricShield） | `adaptive-traffic-c-abi-v1` | `L2` | **L5** | `NATIVE_RESEARCH_KERNEL`；直接 Rust C-ABI 原生核 |
| AdaptiveServo_Dock | `python-measured-v1` | `L2` | **L5** | `FAITHFUL_ADAPTED_POLICY`；闭环运动学伺服，F3 扰动仍需物理验证 |
| DETA | `python-aging-v1` | `L3` | **L3** | `FAITHFUL_ADAPTED_POLICY`；ring delay bound 仅在单环容量条件下成立 |
| CA-SG-LADP | `python-cvcr-rho-v1` | `L4` | **L4** | `FAITHFUL_ADAPTED_POLICY`；21 特征权重来自 MAP-01 DEV 集，跨拓扑迁移需实证 |
| SG-LADP | `python-cvcr-rho-v1` | `L4` | **L4** | 无 meso 拥堵收费的消融基线 |
| Plan_RHO | `python-cvcr-rho-v1` | `L4` | **L4** | 有限 300s 前瞻基线，非全局最优 |
| BMF-FJ | `python-non-nested-v1` | `L4` | **L3** | 枚举全部 15 个分支子集 Hall 价格；fork-join credit 使用估计回程 |
| Bottleneck-CAPEX | `python-analytical-v1` | `L5` | **L1** | `theorem_applicable=True`：仅对固定 revision 的观测载荷/车队容量做确定性分析界；只读、不在 live 控制环中执行 |
| 默认 `_DEFAULTS` 顺序 | — | `(L2, L2.docking, L3, L4, L5)` 槽位 | 对应规范 `(L5, L5, L3, L4, L1)` | `UnifiedSession` 前四个 provider 进入运行时；第五个 CAPEX 不进入 live 决策环 |

### 1.2 V400 flags → 规范层级映射（`V4_FEATURE_LAYERS`）

| Flag | 默认 | 规范层级 | 主要作用 |
| --- | --- | --- | --- |
| `shadow_prices` | `False`（`full_closed_loop()` 为 True） | L1 | 30s bin 的对偶式拥堵影子价格更新（`update_shadow_prices`） |
| `causal_conwip` | `False`（full 为 True） | L1 | 按饱和 bay 的 CONWIP 准入限流 |
| `causal_deta` | `False`（full 为 True） | L3 | 外部性约束匹配与 DETA aging floor（依赖 `shadow_prices`） |
| `causal_charge_deferral` | `False`（full 为 True） | L3 | 饱和走廊下的可延迟充电控制（保留硬 reserve） |
| `coop_lns2_pbs` | `False`（full 为 True） | L4 | 有界 LNS2-PBS 批量派单顺序修复 |
| `active_wink_tpg` | `False`（full 为 True） | L4 | WinkTPG 执行依赖传播与可切换边反转 |
| `corridor_evacuation` | `False`（full 为 True） | L4 | 走廊疏散开关（当前 `UnifiedSession` 在启用 V400 时亦会自动打开走廊疏散） |
| `learned_repair_selector` | `False`（full 默认仍 False，可选 `include_learned_selector=True`） | L2（可选辅助） | 离线封存线性模型的修复候选排序，不进入默认安全链 |

> **发现（需在论文与实验配置中明示）**：`UnifiedSession` 只要启用了任意 V400 flag（`flags.any_enabled`），就会自动设置 `enable_core_sched_joint=True`、默认 M4 配置、`T6_sgm_memir`、`enable_corridor_evacuation=True`、`enable_r3_runtime=True`、`physical_feedback=True`。因此在当前会话接线中，`causal_conwip` 等单一 flag 的消融并非“只开这一项”；Stage B 的 B1/B2 对照必须记录该强制耦合。

---

## 2. 算法/控制器清单与调用关系

### 2.1 `amr_sched/algorithms/` 与精确 oracle

（“默认”指 `M2-Ext` / `M2-Std` 预设或引擎/会话默认；`optional` 表示需显式开关或选择。）

| 模块 / 入口 | 默认 / 开关 | 规范层 | 输入快照 | 输出决策 | 局部目标 / 代价 | 硬约束 / 安全边界 | 主要调用点与测试 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `v400_control.py`：`V400Flags`, `update_prices`, `update_shadow_prices`, `adjusted_cost`, `conwip_admit`, `constrained_externality_match` | 所有 flags 默认 False；`V400Flags.full_closed_loop(include_learned_selector=False)` | L1（含 L3 辅助） | 不可变预约 `CalendarSnapshot`、`Forecast(asof, saturation_900/1800)`、`ControlState`、`DispatchEdge` | 影子价格、CONWIP 放行、充电延迟判定、外部性匹配代价/匹配 | `self_cost + [0,60] externality - [0,30] relief`；`update_shadow_prices`: `old + α(ratio-1)` 上限 8；`update_prices` 为启发式平滑；**非已证明收敛的拉格朗日分解** | forecast 时效/有限性校验；价格非负且上限；外部性/减免截断；`causal_deta` 需 `shadow_prices`；匹配保持最大基数与 aging tier；SOC 硬 reserve | `rf_mars_engine.py`：`_v400_control_tick`、CONWIP 准入、`_v400_externality_requests`、`_v400_metrics`；`session.py`；测试 `test_v400_frontiers12_control_coop.py`, `test_v410_unified_v400_wiring.py`；工具 `benchmark_v400_sota_suite.py`, `verify_v410_wheelset_v2_flagship.py` |
| `bottleneck_capex.py`：`compare`, `compare_with_layout` | 注册为第 5 个默认 provider，但 **live 会话不调用**；只读投影 | L1 | 固定 frame 的 stations/fleet_work/working_s/fleet_window_s | `estimate_available`, bottleneck, bays, bay/fleet 增容容量与成本对比 | 在观测 workload 下最大化等效 wagon 容量/CAPEX 比较；不参与在线目标 | 假设参数有限非负、`0 < saturated_at <= 1`；样本不足返回 unavailable | `algorithm_registry.py`（describe）、`projections.py`（`sizing_for_recorded_provider`）；**无直接专门测试**（审计缺口） |
| `deta.py`：`DETA` | L3 默认 dispatch provider；旧 `planner='deta'` 别名兼容 | L3 | jobs、carriers、整数代价矩阵、blocked/background/material held、deferrals | `RouteRequest` 元组（job→carrier） | 最大基数匹配 + aging 优先/有界延迟；匹配代价最小化（整数矩阵） | 每车每任务至多一次；blocked/资格能力；head deferral ≤ 3；escrow 老化窗；D-bound 仅单环严格条件 | `rf_mars_engine.py` `_dispatch_policy`、`_propose_dispatch`、`_v400_externality_requests`；测试 `test_unified_algorithms.py`, `test_v410_unified_v400_wiring.py`, `test_feedback_ingress.py` 等；工具 `benchmark_r2_m4_paired.py`, `benchmark_v400_sota_suite.py` |
| `bmf_fj.py`：`BMFFJDispatcher` | **M2 三个预设均选择 `L4: BMF-FJ` 作为 rolling policy（默认开启）**；单独 `registry` 默认仍是 CA-SG-LADP | L3 | 五类车队 `fleet`、可用 carrier free_s、delivery_times、projected_legs、job_context、sibling branch 状态 | 每 (agent,job) 派单分数；`propose` 选认证 tour（冻结任务返回 primary） | 15 个分支子集 Hall 价格 + fork-join credit + due/slack/age/urgency 的线性代价 | 能力矩阵非嵌套验证；task 已冻结于 commitment 时不可改；只接受合法已认证 tour | `rf_mars_engine.py`：`score_dispatch` / `propose`、`_planning_classes`；测试 `test_v240_plan12_gates.py`, `test_v410_fleet_battery_calendar.py` |
| `ca_sg_ladp.py`：`RollingHorizon`（`CA-SG-LADP`, `SG-LADP`, `Plan_RHO`） | 注册表默认 `CA-SG-LADP`；M2 预设用 BMF-FJ 覆盖；可显式选择 | L4 | `TourProposal`/candidate steps、depart_s、conflict/claims；fleet、delivery_times、bookings、job_context | 选定 tour 或派单分数（三种 policy） | CA-SG-LADP：21 特征线性 critic + corridor load + meso toll；SG-LADP：无 meso 收费；Plan_RHO：300s 窗 ETA + 预测重叠 | 已冻结 task 直接返回 primary；CA 权重文件存在时校验 SHA-256（否则 `RUNTIME_PROXY` 降级）；有限前瞻无全局最优声明 | `rf_mars_engine.py` `_rolling_policy.propose/score_dispatch/audit_summary`；`algorithm_registry.py`；测试 `test_unified_algorithms.py`, `test_v221_credibility_gates.py`, `test_v240_plan12_gates.py`, `test_v280_p0_gates.py` |
| `core_sched_joint.py`：`CoReSchedJointConfig`, `CoReSchedJointController` | `enable_core_sched_joint` 默认 False；`M2-Ext-V4` 与 V400 会话自动打开；`benchmark_r2_m4_paired` 全部变体共用 base 打开 | L2 | engine 队列/工位占用/分支状态、shift calendar、capacity/workload、commitment tier | 联合建议 `UnifiedJointProposal`：paused carriers、station sequence、carrier priority、release order、preferred stations；admission pacing | M4/RCPSP 增量评价（makespan/tardiness/deadhead 等加权目标见 `incremental_shop_eval`）；controller 内部保持 multiple heuristics/blueprints | 需 `A0_FIXED_STRICT` 权限；commitment guard 硬层不得抢占；预算 120ms counterfactual / 150ms config；冻结任务/预空承诺校验；CVCR 提交失败回滚 | `rf_mars_engine.py`：`_core_sched_joint` 在 admission、station priority、dispatch matching、replan、M4 审计中的调用；`session.py`；测试 `test_phase2_w3_m4_blueprint1.py`, `test_r2_incremental_m4_and_rework.py`, `test_v410_unified_v400_wiring.py` 等；工具 `benchmark_r2_m4_paired.py`, `benchmark_r2_bottleneck_shadow.py`, `benchmark_v400_sota_suite.py` |
| `online_crc_lns.py`：`OnlineCRCLNSCoordinator` | `enable_online_crc_lns` 默认 False；显式开启或由 benchmark/实验配置打开 | L2 | `RollingItem`/`StationChoice`、slack、live ETA、队列、bay occupancy | `wagon_priority_boost`, `transport_urgency_bonus`, `preferred_station_map`, station order | 目标估计由内部 incremental shop 评价（makespan/tardiness 等）；搜索受预算限制 | 预算 150ms、max_iters 32、max_items 24（配置校验 ≤32）、锁定 ingress/active prefix；过期搜索丢弃 guidance | `rf_mars_engine.py`：`_online_crc_lns` review/replan、queue priority、preferred station、transport urgency；`core_sched_joint.py`/`hj_coopt.py`；测试 `test_phase2_w3_m4_blueprint1.py`, `test_r2_incremental_m4_and_rework.py`, `test_unified_console_ui.py`, `test_v2150_wave3_p2.py` |
| `incremental_shop_eval.py`：`IncrementalShopEvaluator` | 辅助评价器（由 Online CRC-LNS 使用） | L2 | `ShopInstance`（operations、predecessors、units、release/due、deadhead）、queues/arcs、changed slots | `ShopTrial(makespan, tardiness, deadhead)` 及局部重算 | 加权目标 `weights=(1.0, 3.0, 0.1)`（makespan/tardiness/deadhead） | 工序先序 DAG、unit 占用/独占、release/due 有效性；确定性 dirty-subgraph 重放 | `online_crc_lns.py`；测试 `test_phase2_w3_m4_blueprint1.py`, `test_r2_incremental_m4_and_rework.py` |
| `fixed_layout_dispatch.py`：`FixedLayoutDispatch` | `enable_smart_chaining` 默认 False（固定布局链式派单可选） | L2（L2/L3 边界：链式匹配/驻留） | binding locks、empty_leg、dwell state、队列任务 | 链式 dispatch 选择、binding/dwell 状态、audit | 节省 home 往返 (`saves_home_roundtrip`) + chain score + dispatch penalty | binding lock 冲突禁止、eligible dwell/eviction 边界 | `rf_mars_engine.py` `_smart_dispatch`；`dynamic_recovery.py`；**无直接专门测试**（审计缺口；由引擎集成测试间接覆盖） |
| `learned_repair_selector.py`：`LearnedRepairSelector`, `SafeRepair`, `fit`, `select` | `learned_repair_selector` 默认 False；`full_closed_loop` 默认不包含，需显式 `include_learned_selector=True` 或外部 promote | L2（可选辅助） | 8 维基线/候选代价（makespan, sum_T, sum_W, deadhead, peak_util, reservation_count, max_T, blocked_vehicle_seconds）、snapshot/proof hash、离线 RolloutPair 数据集 | 候选修复 key；离线 ridge 权重与 SHA-256 模型 | v1 相对改善 8 维；v2 27 维二次特征；pairwise ridge 拟合标准化目标差 | 最多 32 候选；snapshot_hash 匹配；proof hash 验证；模型 SHA/verify 失败回退 greedy；确定性 tie-break；不可绕过安全/承诺 | `v400_control.py`（导入/enum）、`rf_mars_engine.py` `_v400_order_dispatch`、`configure_v400_learned_selector`；测试 `test_v400_frontiers34_rl_dock_ebc.py`, `test_v410_stats_selector_and_w7.py`, `test_v410_unified_v400_wiring.py`；工具 `benchmark_v400_sota_suite.py --learned-gates` |
| `coop_lns2_pbs.py`：`RepairConfig`, `repair`, `apply_plan_patch_cas` | `coop_lns2_pbs` 默认 False（V400 full 为 True） | L4 | `FleetSnapshot`：延迟 agent、blocker 邻域、轨迹/`ResourceLease`、冻结/已执行 prefix/不可撤销租约、ready/due/protected/latest arrival | `PlanPatch`：新轨迹、shadow reservations、priority DAG、objective、distances/delays、search_nodes | 字典序 `(max delay, sum delay, sum route distance)`；只接受严格优于 incumbent 且通过独立验证的 patch | 冲突自由半开独占区间；冻结/前缀/不可撤销租约保持；受保护 agent 不得增加 delay；latest_arrival；最多 8 agents / 64 nodes / 8ms budget；CAS version 检查与失败回滚 | `rf_mars_engine.py` `_v400_repair_dispatch`；`v400_control.py` 使用其 `ResourceLease`；测试 `test_v400_frontiers12_control_coop.py`, `test_v410_console_perf_and_v400_api.py`, `test_v410_unified_v400_wiring.py` |
| `wink_tpg.py`：`WinkTPG`, `coordinate` | `active_wink_tpg` 默认 False（V400 full 为 True）；`WinkTPG` 基础对象也被 R3 runtime 使用 | L4 | TPG tasks/edges（enabled/switchable）；`ExecutionSnapshot` events/edges/propagated times/reversed history/validator | 拓扑顺序；`ExecutionPatch`（边集合、传播时间、holds、repair_requested） | 传播全部物理依赖时间；对可逆 switchable 边，若预测总时间减少 `>=2s` 且 validator 接受则反转 | 必须保持 DAG 拓扑序；不反转 issued/entered/clearance_acknowledged 事件；`actual_s` 单调且不可早于 required；8ms deadline；无 validator 不执行反转；3 次 stop/10s 触发 repair | `rf_mars_engine.py` `_v400_order_dispatch`；`r3_runtime.py`；测试 `test_r3_wink_tpg.py`, `test_v400_frontiers12_control_coop.py`, `test_v410_unified_v400_wiring.py` |
| `headway_cbf.py`：`HeadwayCBF`, `MetricShield`, `HeavyDynamicsConfig` | 默认 L2 槽位 provider（规范 L5）；`MetricShield` 原生可用时启用 | L5 | `ResourceState`（occupant/headway/direction/active directions/last_entry）；可选 planar state（pose/velocity/command/obstacles） | `HeadwayDecision(allowed, filtered_v/omega, intervened, infeasible, clearance)` | 维持时空 headway/安全间距；planar 时由 CBF/MetricShield 过滤速度与角速度 | 追踪方向与 follow gate；headway 保留/安全停止；planar bounds/障碍安全包络/摩擦圆/ZMP V2；原生不可用或异常时降级/零输出 fail-closed 语义由调用方处理 | `rf_mars_engine.py` `_headway`、`whole_line_adapter.py`、`hil_transport.py`、`cvcr_bridge.py`；测试 `test_unified_algorithms.py`, `test_v2150_wave1_p0.py`, `test_v221_credibility_gates.py`, `test_v250_plan13_gates.py`, `test_v410_rust_shield_v2_mvcc.py` |
| `adaptive_servo_dock.py`：`AdaptiveServoDock` | 默认 L2.docking provider（规范 L5）；`DockConfig.servo_dock_v2_enabled` 默认 False | L5 | `DockObservation`(pose, twist, dt, fresh)、target pose、`DockConfig` | `DockDecision(status, velocity, omega, errors/measured)` | 最小化位姿/速度/航向误差并收敛到容差 | 观测 stale 立即 stale_stop；位置/速度/角速度/yaw 容差；fine-align hysteresis；输入有限性与限幅；设备 F3 未验证前不改硬件边界 | `rf_mars_engine.py` `_dock_policy`/`physical_feedback`、`whole_line_adapter.py`、`hil_transport.py`；测试 `test_unified_algorithms.py`, `test_v2150_wave3_p2.py`, `test_v221_credibility_gates.py`, `test_v400_frontiers34_rl_dock_ebc.py` |
| `hj_coopt.py`：`HJCoOpt`, `HJCoOptConfig` | `hj_coopt` 参数默认 None（无）；显式传入时在 `session` 中替换 L3/L4 providers 并增加 `HJ_CoOpt` provenance | L3（原 session provenance 亦为 L3） | engine 状态、cars/jobs、capacities/corridors、WIP/queue | dispatch costs、admission/ release pacing、station priority、traffic feedback、corridor delay、corridor evac 开关 | 受保护滚动时域生产-运输协同目标（外部性/流量/队列/释放节奏） | 静态/最小 WIP、commitment tiers、能力、`enable_corridor_evacuation` 等配置校验；固定布局权限边界 | `rf_mars_engine.py`、`session.py`；测试 `test_unified_web_api.py`（集成） |
| `exact_fixed_layout_cpsat.py`：`ExactFixedLayoutProblem`, `solve_exact_fixed_layout`, `replay_and_verify_schedule` | 仅作为限制问题精确 oracle/测试使用；**不是默认运行时算法** | L2（跨 L4 路径/时间槽约束） | `ExactFixedLayoutProblem`：fixed layout spec、车队、horizon、OD demands、`k_paths=1`、`all_simple_paths=False`、`A0_FIXED_STRICT`、route bundle 语法 | `ExactFixedLayoutResult`：trajectories、replay、`solver_ub`、`solver_bound_scope='restricted_problem_ub'`、gap、wall time | `multiplier * batches + sum(deliveries_by_od)`（先最大化批次数，再最大化唯一配送数） | 路径集合/时间槽/执行 bundle 语法显式受限；offer ceiling 可独立证明当所有 offer 都服务时的有限上界；**不能当作无限制动态联合问题全局界** | 仅测试 `test_phase2_w3_m4_blueprint1.py`；无 live runtime 调用 |

### 2.2 运行时中的相邻协调/事务组件（边界核对）

| 组件 | 规范层 | 角色与现状 | 备注 |
| --- | --- | --- | --- |
| `bottleneck_predictor.py` | L1 | 预测 900s/1800s station risk；供 `v400_control.update_shadow_prices` 与 `core_sched_joint` proactive governor 使用 | 预测不是控制器；可作为统一评价器的诊断输出 |
| `cvcr_bridge.py` | L2/L4 事务骨架 | `UnifiedJointProposal`、`JointCommitReceipt`、fork/replay、`UnifiedCVCREvaluator` | 已是“快照版本校验—候选隔离评估—版本化提交”原型，但尚未成为全部求解器统一事务层 |
| `corridor_evacuation.py` | L4 | Hopcroft–Karp 走廊疏散；`enable_corridor_evacuation` | V400 session 自动开启，属于强制耦合 |
| `dynamic_recovery.py` | L2/L4 恢复 | 选择性动态恢复控制器；`enable_dynamic_recovery` 默认 False | `benchmark_r2` 作为基础配置打开 |
| `pdg_bridge.py` | L2 | 优先级依赖图/活性辅助；`enable_pdg_liveness` 默认 False | 与 WinkTPG 不同，负责高层协作 |
| `battery_charging.py` / R3 runtime | L3 | 五类车队电池日历充电与可选延迟回调 | `causal_charge_deferral`/R3 可选路径 |
| `spatiotemporal_planner.py` / Rust SIPP | L4 | 时空 A* / SIPP 与原生预约日历 | 引擎 `traffic_planner_mode=T0/T6` 路由后端；受 `RustReservationTable` MVCC epoch 保护 |

---

## 3. 目标函数异质性核对（论文统一评价的动因）

| 模块 | 当前局部目标 | 是否与全局字典序目标一致 |
| --- | --- | --- |
| `core_sched_joint` / `online_crc_lns` / `incremental_shop_eval` | 加权 makespan/tardiness/deadhead（增量 DAG 重算） | 仅作为候选排序；未包含全闭环 WIP/承诺/物料影响 |
| `coop_lns2_pbs` | `(max delay, sum delay, sum route distance)` 字典序，严格改进 | 只评价局部 8 车邻域，非全局 |
| `exact_fixed_layout_cpsat` | `multiplier * batches + unique deliveries`，受限路径/语法 | 是限制问题 oracle；不能作为动态联合问题全局界 |
| `learned_repair_selector` | 8 维归一化候选代价特征的离线 pairwise 逻辑 | 依赖候选特征与训练分布，不能替代全局评价 |
| `v400_control` | `self_cost + bounded externality - relief`；影子价格启发式/对偶式更新 | 无收敛性证明；截断会破坏线性对偶解释 |
| `ca_sg_ladp` | 21 特征线性 critic + meso 拥堵收费；Plan_RHO 300s 窗 | 有界/CVCR 代理目标，不是全局问题 |
| `bmf_fj` | Hall 价格 + fork-join credit + 派单线性代价 | L3 局部匹配代理，未联合 L1/L2/L4 |
| `bottleneck_capex` | 稳态容量/CAPEX 比较 | 只读分析，不参与在线决策 |
| `deta` / 匹配 | 最大基数 + 延迟/老化/代价 | L3 匹配目标，不含工位排程与时空冲突 |

**结论**：Stage B 必须用公共 `GlobalObjectiveEvaluator` 输出“硬约束可行 → 完工数（最大）→ 加权延期（最小）→ WIP 订单秒（最小）→ 剩余工作（最小）→ 外部成本（最小）”的字典序结果；任何求解器的局部目标只作为其候选成本/诊断。

---

## 4. 调用关系与配置发现（摘要）

1. **Preset → provider**：`M2-Lite/M2-Std/M2-Ext` 均覆盖 `algorithm_selections={'L4':'BMF-FJ'}`；因此 M2 实验的默认 rolling policy 是 BMF-FJ，而非注册表默认 CA-SG-LADP。`Headway-CBF`、`AdaptiveServo_Dock`、`DETA`、`CAPEX` 仍按默认槽位解析，CAPEX 不进入 live 引擎。
2. **V400 接线**：任意 V400 flag 自动带来 `CoReSchedJointController`、M4 默认配置（若未显式传 `core_sched_config`）、`T6_sgm_memir`、走廊疏散、R3 runtime、physical feedback；因此“单 flag 消融”需要显式传入自定义 `core_sched_config`，并记录实际 effective config。
3. **可选学习/精确组件**：`learned_repair_selector` 仍是可选开关；`exact_fixed_layout_cpsat` 无运行时调用；`online_crc_lns`/`dynamic_recovery`/`pdg` 默认关闭。
4. **安全边界**：`actuation_enabled=False` 默认未被任何新代码改变；所有紧急/离线恢复/失败路径保持既有 fail-closed 语义。

---

## 5. 测试覆盖与审计缺口

**已覆盖**：`v400_control`/coop/WinkTPG/Learned selector/DETA/Headway/AdaptiveServo/BMF-FJ/CA-SG-LADP/Core schedule/CPSAT/Online CRC-LNS 均有对应测试文件（见上表与 `Tests/`）；新增 `Tests/test_stage_a_taxonomy_and_evaluator.py` 门禁规范层级映射与评估器契约。

**缺口（不掩盖）**：
- `bottleneck_capex` 无直接单测（仅投影/集成间接覆盖或未覆盖）；
- `fixed_layout_dispatch` 无直接单测；
- 各模块缺少统一的“单次调用耗时”基准；现有证据是预算 gate（LNS2 8ms、WinkTPG 8ms、M4 120/150ms、控制台渲染性能）与 benchmark wall-clock，不是模块级微基准；
- `UnifiedSession` V400 自动耦合导致的消融混杂尚未用独立配置矩阵拆开；
- `exact_fixed_layout_cpsat` 只在单一测试中使用，不能外推为完整动态问题的全局界。
- 在 Stage B pilot 工具核对中发现既有 `tools/benchmark_r2_m4_paired.py` 在 V5 变体报告写出时因 `joint_audit` 含 `frozenset` 而 JSON 序列化失败；本阶段一并补充 `_json_default` 修复，使既有配对工具可复现 V5 结果（不改变任何仿真/算法行为）。

---

## 6. 本阶段交付物

- 规范 taxonomy 单一来源：[layer_taxonomy.py](../../amr_sched/unified_runtime/layer_taxonomy.py)
- 注册器兼容扩展（新增 `canonical_layer`/`canonical_layer_name`，旧字段保留）：[algorithm_registry.py](../../amr_sched/unified_runtime/algorithm_registry.py)
- 只读公共评价器：[objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py)
- 门禁测试：[test_stage_a_taxonomy_and_evaluator.py](../../Tests/test_stage_a_taxonomy_and_evaluator.py)
- 统一数学形式化与首个 pilot 协议/结果：[stage_b_unified_formulation_and_pilot.md](stage_b_unified_formulation_and_pilot.md)
- 论文吸收备忘：[ejor_2026_06_038_absorption.md](ejor_2026_06_038_absorption.md)
