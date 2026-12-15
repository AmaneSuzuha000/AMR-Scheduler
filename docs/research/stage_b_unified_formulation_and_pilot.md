# Stage B：统一数学问题、公共评价器契约与最小可证伪 Pilot

本文件把 Stage A 的清单收敛成一个可执行的统一数学规格：**统一问题定义、硬约束、字典序全局目标与评价边界；保留异构求解器**。随后给出已经落地并运行的最小配对 pilot（`R1_19`，3 个开发种子）。该 pilot 是探索性的方差/可行性 smoke test，**不是确认性结论，也不构成排行榜 claim**。

---

## 1. 统一问题定义（Production–Logistics Joint Scheduling under Commitments）

### 1.1 集合、评价边界与状态快照

- 订单/工件集合 `O`；每个订单 `o` 有外生到达 `r_o`、交期 `d_o`、权重 `w_o`、工艺路线（多工序先序）、物料 BOM 与返修分支；
- 评价窗口：**投单截止** `T_offer` 与 **评价终界** `H`，满足 `0 ≤ T_offer ≤ H`；`O_offer = {o : r_o < T_offer}`（按外生释放的定义，避免不同引擎/口径混淆已投放与仍在外部队列的订单）；
- 固定 revision 状态快照 `S^R = (R, t, 队列, 工位占用, 车辆能力/位置/电量, 时空预约, 库存/在途成套物料, 不可撤销承诺, 在制订单)`, `t ≥ H`；任何求解器不得用未来信息改写已提交历史；
- 决策候选 `π` 可包含：订单投放/准入、工位与优先级/排序、AGV/AMR 任务分配与顺序、时空路径与预约、修复 patch、充电策略、物理执行门控。不同层求解器只产生**候选**，统一由公共评价器打分，不使用局部目标直接宣布全局胜负。

### 1.2 硬约束（Hard feasibility，违反即被支配，不允许大惩罚项软化）

1. **运动/物理安全**：冲突占用、headway 违约、专用资源/独占走廊违约、MetricShield/CBF 安全失败、对接 stale/越限等全部为 0；
2. **能力矩阵**：五类车辆的 `permits(component, payload)` 能力约束（不允许不相容分配）；
3. **工序先序与物料齐套**：每道装配工序必须在其全部前序工序、对应成套/物料/工具到达之后进行；严格因果 WMS 库存不得为负；补货按策略（类似 EJOR 的 periodic/continuous、停车位/库存上限）满足；
4. **空间容量与拉动约束**：工位/bay 容量、可选 pull/no-buffer 场景下下游释放前不得发运；停车位/scart spot 容量不被超过；
5. **预约与承诺**：时空预约互斥/Half-open 边界；不可撤销与执行中（picked/executing/delivered/irrevocable）任务、已执行 prefix、已提交 operation 不得被回滚或抢占；
6. **资源与日历**：车队/bay 容量、班次日历、电池硬 reserve（充电可延迟但不能跌破硬 reserve）、模型/权重版本与 SHA 校验；
7. **快照版本**：`expected_revision` 不匹配的候选或评价必须拒绝（`StaleSnapshotError` / CAS 版本检查）。

### 1.3 字典序全局目标

对可行候选 `π` 定义（严格按顺序比较，数值越小/完工越多越优）：

1. `F1(π) = # { o ∈ O_offer : c_o(π) ≤ H }`（**最大化完工订单数**）；
2. `F2(π) = Σ_{o∈O_offer} w_o · max(0, c_o^H(π) - d_o)`（**最小化加权延期**，其中若未在 `H` 前完工则 `c_o^H = H`，按 horizon 截尾）；
3. `F3(π) = Σ_{o∈O_offer} max(0, min(H, c_o(π)) - r_o)`（**最小化 WIP 订单秒**，未完工订单也计入到 `H` 的暴露积分）；
4. `F4(π) = Σ_{o 未在 H 前完工} residual_work_o(π)`（**最小化剩余工作**；当前适配器在存在 joint controller 时使用其 optimistic remaining critical-path lower bound，否则使用 nominal machine-work 诊断量）；
5. `F5(π)`（**最小化外部成本/能耗/空驶等**；当前引擎适配器暂填 0，契约预留）。

同时报告诊断量：`makespan_s`（≤H 完工订单的最大完成时刻）、`mean_turnaround_s`、各硬约束分类计数、offered/completed/unfinished ID、快照 revision 与证据来源。**不得用硬约束违反换目标值**。

> 与 EJOR 2026 的关系：EJOR 的 IS3AP 目标是最小化 makespan（`C_max`），用周期性/连续补料与拉动约束建模耦合；本统一规格把它扩展为在线动态、异构五类车队、电池/安全/承诺约束下的字典序目标，并保留 makespan 作为诊断。EJOR 的 sequential AGV→AMR 对照实验（论文 6.4 节）也说明后续应新增“顺序解耦”基线以检验联合净收益。

---

## 2. 公共评价器契约（已实现）

模块：[objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py)

### 2.1 数据结构

- `OrderObservation(order_id, released_s, due_s, completed_s|None, tardiness_weight, residual_work_s)`：单个订单的不可变观测；
- `ObjectiveSnapshot(state_revision, sim_time_s, evaluation_horizon_s, orders, offer_cutoff_s|None, safety_violations, precedence_violations, commitment_violations, capability_violations, inventory_violations, external_cost, source)`：版本钉死、只读、已验证有限性/范围/唯一 ID；
- `FeasibilityReport`：分类硬约束计数 + `feasible` 属性；
- `ObjectiveVector(completed_orders, weighted_tardiness_s, wip_order_seconds, residual_work_s, external_cost)`：`rank_key` 为 `(-completed_orders, tardiness, wip, residual, cost)`；
- `EvaluationResult`：可行性、目标向量、诊断、`better_than()`（先可行性，再字典序）；
- `StaleSnapshotError`：revision 不匹配时抛出。

### 2.2 接口与语义

```python
snapshot = GlobalObjectiveEvaluator.capture_session(
    session, horizon_s=H, offer_cutoff_s=T_offer)
result = GlobalObjectiveEvaluator.evaluate(
    snapshot, expected_revision=session.latest_frame.state_revision)
```

- **纯函数、无副作用**：`evaluate` 不推进时钟/预约/引擎，不改变 `latest_frame`；集成测试对 frame 前后 JSON、`engine.now`、`calendar.epoch` 做相等断言；
- **截尾口径**：`O_offer` 以 `released_s < offer_cutoff_s` 定义；`completed` 以 `completed_s ≤ H` 定义；未完工订单的 tardiness/WIP 在 `H` 截尾，residual work 计入；
- **版本拒绝**：传入 `expected_revision` 与快照 revision 不等时抛 `StaleSnapshotError`；
- **引擎适配器**：`capture_engine` 只读访问 `RFMarsEngine` 的 wagon/exogenous arrival/due/precedence/conflict/headway/exclusive/capability/commitment audit 等字段；`inventory_violations` 和 `external_cost` 当前适配器暂置 0（契约支持外部填充，论文/实验报告中必须注明该限制，不能视为“已证明库存零违约”）；
- 词汇与规范层级见 [layer_taxonomy.py](../../amr_sched/unified_runtime/layer_taxonomy.py)。

### 2.3 求解器角色矩阵（不合并求解器、不让 DRL 接管安全链）

| 层 | 求解器/机制（保留异构） | 向统一评价器提交什么 |
| --- | --- | --- |
| L1 | 因果瓶颈预测、CONWIP、shadow price、CAPEX 只读分析 | 投放/价格/准入候选与外生成本权重 |
| L2 | CoRe-Sched、M4/RCPSP 增量评价、Online CRC-LNS、安全修复选择 | 工位/队列/工单准入候选计划与承诺约束 |
| L3 | DETA、BMF-FJ、HJ-CoOpt、电池日历、外部性匹配 | 派单/匹配/充电候选及其能力/电量可行性 |
| L4 | Rust SIPP、CA-SG-LADP/SG-LADP/Plan_RHO、LNS2-PBS、WinkTPG、走廊疏散 | 时空轨迹/预约/顺序 patch 与冲突-free 校验 |
| L5 | Headway-CBF、MetricShield、AdaptiveServo_Dock、物理执行门禁 | 安全过滤后的可执行命令或安全拒绝 |
| 可选 | Learned Repair Selector（离线 ridge、证明/哈希、可回退） | 仅在安全与承诺过滤后的候选排序，不替代全局评价器 |

---

## 3. 最小可证伪实验设计（B0/B1/B2）

### 3.1 假设与证伪条件

- **H1（主假设）**：在完全相同的外生事件带、相同运行时基础设施与相同评价窗口下，完整联合闭环 **B2** 在 `GlobalObjectiveEvaluator` 的字典序目标上稳定优于强解耦基线 **B0**，且所有硬约束计数为 0；
- **H1b（递进）**：跨层成本协调 **B1**（L1/L3 价格/CONWIP/DETA/充电延迟）应至少不劣于 B0，并作为 B2 的中间消融；
- **证伪条件**：B2 出现任一硬约束违约；B2 字典序未优于 B0；收益仅体现在外部成本而损害完工数/延期/WIP；或配对差异在预注册样本量下不显著/方向不稳定。

### 3.2 三个 arm 的实际配置

| Arm | 配置 | 说明 |
| --- | --- | --- |
| **B0_decoupled** | `M2-Ext` + V0 core config（`enable_joint_cvcr_search=False, enable_online_m4=False`），`enable_v400=False` | 强解耦基线：保留基本运行时/安全/能力/承诺与 BMF-FJ 默认 rolling policy，但无 V400 跨层价格与 L4 修复 |
| **B1_cost_coordination** | B0 core config + `V400Flags(shadow_prices, causal_conwip, causal_deta, causal_charge_deferral=True)` | 跨层成本协调；**注意**：当前 `UnifiedSession` 只要任意 V400 flag 为真就自动启用 T6、走廊疏散、core_sched joint 等，故 B1 并非只差四个 flag 的纯消融（Stage A 已记录） |
| **B2_full_closed_loop** | `M2-Ext` + V5 core config（joint CVCR + online M4 RCPSP + independent DETA + binding queue + counterfactual gate）+ `V400Flags.full_closed_loop()` | 完整联合闭环；`learned_repair_selector` 保持默认关闭（非默认安全链） |

### 3.3 Pilot 协议与结果（已执行）

**协议**：配方 `R1_19`（`count=50, fleet=19, hours=24, span=20h, wave=1, mix='standard', due=.91`），开发种子 `10021,10022,10023`；`window=1800s`，评价终界 `H=window+10800=12600s`，`offer_cutoff_s=1800`；三个 arm 使用同一 `exogenous_tape_sha256` 配对运行；共 3×3=9 次仿真。原始结果（含 source SHA、配置、每 seed 结果）：[stage_b_pilot_R1_19_1800.json](stage_b_pilot_R1_19_1800.json)。

**复现命令**：

```bash
PYTHONDONTWRITEBYTECODE=1 python -B tools/benchmark_stage_b_pilot.py \
  --strata R1_19 --seeds 10021,10022,10023 --horizon-s 1800 --workers 3 \
  --out-json out/stage_b_pilot_R1_19_1800.json
```

**逐次结果**（安全检查与可行性统计：全部 9 次 `safety/conflicts/headway/exclusive/capability=0`，`total_violations=0`；每次 `offered_orders=2`、`completed_orders=2`）：

| Seed | Arm | weighted tardiness (s) | WIP order-s | makespan (s) | wall_clock (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| 10021 | B0 | 0 | 14148 | 8526 | 5.39 |
| 10021 | B1 | 74 | 14353 | 8874 | 11.76 |
| 10021 | B2 | 0 | 14013 | 8412 | 14.65 |
| 10022 | B0 | 192 | 14796 | 8908 | 6.13 |
| 10022 | B1 | 78 | 14781 | 8848 | 14.99 |
| 10022 | B2 | 192 | 14796 | 8908 | 24.63 |
| 10023 | B0 | 1570 | 15341 | 9620 | 6.38 |
| 10023 | B1 | 0 | 14118 | 8523 | 9.72 |
| 10023 | B2 | 1568 | 15339 | 9619 | 24.72 |

**均值 / 样本标准差（n=3）与配对差值**：

| 指标 | B0 mean±sd | B1 mean±sd | B2 mean±sd | B1−B0 mean (sd) | B2−B0 mean (sd) |
| --- | ---: | ---: | ---: | ---: | ---: |
| completed_orders | 2.0±0.0 | 2.0±0.0 | 2.0±0.0 | 0.0 (0.0) | 0.0 (0.0) |
| weighted_tardiness_s | 587.3±856.4 | 50.7±43.9 | 586.7±855.3 | −536.7 (899.8) | −0.7 (1.2) |
| wip_order_seconds | 14761.7±597.2 | 14417.3±336.1 | 14716.0±666.6 | −344.3 (768.9) | −45.7 (77.4) |
| residual_work_s | 0±0 | 0±0 | 0±0 | 0 | 0 |
| lexicographic wins vs B0 | — | 2/3（1 loss） | 2/3（1 tie） | — | — |

**解读（必须同时看限制）**：
- 3 个 arm 全部通过硬约束可行性门禁；但 `R1_19` 在 `window=1800` 只包含 2 个 offered 订单且全部在 `H` 前完成，`residual_work=0`、`completed_orders` 饱和，指标的区分力被地板/天花板效应限制；
- B1 在加权延期和 WIP 均值上看起来更好（2/3 seed 获胜），但方差与种子间差异极大（tardiness 配对差 sd ≈ 900s），不能宣称统计显著；
- B2 在此小样本下与 B0 差异很小（tardiness −0.7s，WIP −45.7s，2/3 胜/1 平），但 wall-clock 约为 B0 的 2.3–4×，说明必须明确计算预算/实时预算口径；
- 另外 `external_cost=0`、`inventory_violations` 适配器暂置 0，以及 B1 的 V400 强制耦合均使结论只能定性为“pipeline 已验证、规模不足”。

### 3.4 方差、功效与下一步（按报告要求，不直接上 8000 次全因子）

- 用 pilot 的配对差方差做粗略功效估算（双侧 α=0.05、80% 功效，配对 t 近似 `n ≈ (z_{0.975}+z_{0.8})² σ_d² / δ² ≈ 7.85 σ_d²/δ²`）：
  - 若 tardiness 配对差 sd≈900s：检测 δ=300s 需约 **71** 对 seed，δ=500s 需约 **26** 对；
  - 若 WIP 配对差 sd≈769s：检测 δ=300s 需约 **52** 对；
  - 当前 3 对仅用于方差初估与流程验证，远不足以得出确认性结论。
- **后续最小必要改进（先小步再扩样）**：
  1. 增加 `offer_cutoff/window` 至包含足够订单且保留未完工样本的长度（沿 `R1_19`、`R5_Cal_20`、`S3_HeavyReworkSurge` 分层），同时记录 intermediate snapshots（避免 residual/WIP 只看终态饱和）；
  2. 新增 **sequential-decoupled** 基线（先固定生产/AGV 计划，再单独排 AMR/供料；直接对应 EJOR 6.4 节），以及拆分 V400 强制耦合的显式配置矩阵；
  3. 固定每个 arm 的决策预算/仿真预算（或同时报告预算匹配与时间权衡），根据 pilot 方差选择种子数，达到预注册功效后才扩大地图/车队/扰动维度；
  4. 把 `external_cost` 与 `inventory_violations` 接入真实引擎/会话计数器（当前契约已预留字段）。

---

## 4. 已落地的验证与文件

- 新 taxonomy：`amr_sched/unified_runtime/layer_taxonomy.py`，并在 `algorithm_registry.py` 的 `describe()` 增加 `canonical_layer` / `canonical_layer_name`（保留旧槽位字段，不破坏 API）；
- 新评价器：`amr_sched/unified_runtime/objective_contract.py`；
- 新门禁测试：`Tests/test_stage_a_taxonomy_and_evaluator.py`（11 passed，覆盖 taxonomy 映射、字典序/截尾/版本拒绝/无副作用/异常校验）；
- 新 pilot 工具：`tools/benchmark_stage_b_pilot.py`；
- 原始结果：`docs/research/stage_b_pilot_R1_19_1800.json`。
