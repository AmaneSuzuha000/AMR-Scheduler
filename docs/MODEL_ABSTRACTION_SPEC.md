# Plan v13 Model Canonicalization & Abstraction Audit Specification (`P0`)

> **制定目的**：落实“**最小充分模型（Minimum Sufficient Model）**”原则，以代表性顶刊文献正文问题定义与公开铁路检修工艺为依据，明确哪些工业约束必须显式建模、哪些可参数化/聚合、哪些明确排除，完成 `v2.4.0` 到 `v2.5.0` 的语义差分与模型三级固化。

---

## 1. `P0.1` 代表性文献建模要素与假设审计

| 文献 / 资料 | 问题域 | 显式建模的关键对象 | 主动简化或排除的因素 | 对本项目 `v2.5.0` 的直接建模约束 |
| :--- | :--- | :--- | :--- | :--- |
| **EJOR 2024** (Berterottière et al., `10.1016/j.ejor.2023.07.036`) §3.1–3.2 | FJSP + 有限运输资源 | 生产工序、Precedence、可选机器、**独立运输工序**、有限 AGV、**空载移动** | 同一车速（不区分空/满载速度）、不建设备准备与机内运动 | 运输不是固定延时；**ASRS 耗材配送与空工装回流必须生成占用有限 AGV 运力与路网的真实任务**，不能仅在回调中记库存流水 |
| **IEEE RA-L 2021** (Chen et al., `10.1109/LRA.2021.3074883`) §3 | 异构容量约束 MAPD 联合优化 | 释放时间、起终点、载重约束、无冲突路径延迟、空/满/停靠总代价 | 恒定速度规划，执行层面动力学与传感器滤波下移至控制器 | 确立上层代价结构 $c_{aj}=T_{\text{empty}}+T_{\text{loaded}}+T_{\text{dock}}+T_{\text{traffic}}$；上层派车不耦合底层电机与控制周期 |
| **AAAI 2021** (Li et al., RHCR) | 仓储终身千车 MAPF | 有限滚动视窗地图冲突、持续到达任务流、无碰撞切换 | 无完整未来最优性保证；不含复杂装配 BOM 与工业连续动力学 | 保留 `500–1000` 台规模验证，但**必须隔离在 L3 独立交通基准中**，不强行绑定全套铁路检修与物理动力学 |
| **Logistics Research 2018** (Merschformann et al., RAWSim-O) §2.1, §3.1 | 模块化仓储机器人离散仿真 | 解耦的订单分配/任务生成/库位/派车/路径规划模块；可假设电池无限以隔离研究变量 | 可关闭能耗、简化实体执行并用小型扫地机原型验证闭环链路 | 验证 `UnifiedRuntime` 与可替换算法注册表路线正确；强化模块解耦与可配置保真档位 |
| **CJME 2025** (`10.1186/s10033-025-01281-z`) §3.2 | 三阶段带装配 FJSP + AGV | 加工—运输—装配三阶段结构；**全部齐套部件抵达后方可总装**的硬约束 | 同构 AGV、恒定速度、忽略路径冲突与停靠耗时 | **齐套依赖与多层工艺耦合**是核心科学问题；需在保留 `BMF-FJ` 的基础上强化 `bogie-wheelset` 嵌套 Join 与物料齐套阻断 |
| **专利资料** `CN1939785A` & `CN111340440A` | 铁路货车与配件检修工艺参考 | 车体与转向架/钩缓/制动阀拆解、摇枕侧架轮轴独立检探、复探、追溯号、故障与 MES 回装对应 | 属公开特定工艺参考，非单一现场强制标准 | 为自主参考建模提供合法工业依据，需声明场景级假设边界并做参数敏感性 |
| **导师 2026 转向架联合调度论文** (*Eng. Opt.*, 2026-08) | 高速列车转向架混合流水线联合调度 | 当前仓库与索引暂未收录正文全文 | — | **占位说明**：待正文入库后补充具体约束与对比协议，本文档不对未读章节做推断 |

---

## 2. `P0.2` 九类核心数学对象与“调度相关工序块”定义

### 2.1 九类最小充分对象

1. **`Job`（货车订单）**：`wagon_id`、`release_s`、修程与预计关键路径工时、`due_s = release_s + 10,800 s`。
2. **`Component / BOM`（工件与数量身份）**：`bogie` / `wheelset` / `coupler` / `brake_valve` 及消耗件；携带序列号 `expected_serial` 或合格备件池属性。
3. **`DAG + Conditional`（工艺依赖与分支）**：拆解、并行分支、嵌套支线、总装四路 Join、NDT 返工上限（`max_visits <= 1`）与错装拦截。
4. **`Resource`（生产工位）**：并/串行槽位容量 `cap`、工位可用日历与中断状态 `bay_outage`。
5. **`Pickup & Delivery`（物理运输需求）**：独立需求分母注册（跨线去程、跨线回程、ASRS 消耗件/补货、空工装回流），闭环凭证以 `CustodyStore` `DELIVERY_RECEIPT` 验签为准。
6. **`Agent`（异构 AGV）**：五类非嵌套能力矩阵（`NON_NESTED_CLASSES`）、空/满驶时空占用、充电/停车泊位与动态接力链式派工。
7. **`Graph`（物流路网）**：走廊跟驰资源、边界冲突锁与区到行走廊分解、通道临封 `lane_closure`。
8. **`Inventory`（仓储与线边库存）**：`strict_causal` 非负守恒余额、安全库存阈值、缺料触发 `STOCKOUT_HOLD` 与自动 `REPLENISH -> ASRS AGV` 联动。
9. **`Event`（执行反馈与扰动）**：工位启停时间戳、到站交接、`F2` 执行速度/时延扰动与断点事务回滚。

### 2.2 四条副线的“调度相关工序块（Scheduling-Relevant Operation Blocks）”

遵循准则：**“只要中间没有工位资源释放、跨线 AGV 搬运或工艺条件分支决策，相邻物理步骤即可聚合为单一工序块；反之凡影响工位竞争、齐套 Join 或 AGV 搬运者必须独立建模。”**

| 副线 | 建模策略 | 调度相关工序块清单 |
| :--- | :--- | :--- |
| **`bogie`（转向架）** | `nested_blocks` 拆为 3 块，`flat_4branch` 保持单块向后兼容 | `bogie_disassemble`（触发轮轴外送） → `bogie_core_service`（受 `brake_shoe` 严格库存门控，与轮轴检修并行） → `bogie_reassemble`（与轮轴返程汇合 Join） |
| **`wheelset`（轮轴）** | 复用 `WholeLine` 18 工序作为 `realistic_g4` 物理执行内核 | `identify_open` → `prepare_ndt` ↔ `ndt`(返工≤1) → `lathe_a/b` 并行池 → `wipe_grease` → `bearing_press`(耗材门控) → `finish` |
| **`coupler`（钩缓）** | 共享工位 + 并行槽位 + 池替换 | `to_coupler` AGV → `coupler_overhaul`（独立起止时间戳与工位队列竞争） → `to_mainline` AGV |
| **`brake_valve`（制动阀）** | 试验台容量 + 池替换/返修 | `to_valve` AGV → `valve_overhaul`（独立起止时间戳与台位队列竞争） → `to_mainline` AGV |

---

## 3. `P0.3` 从 `v2.4.0` 到 `v2.5.0` 既有代码语义差分审计

1. **`SublineTracker` 口径失真**：`v2.4.0` 中 `manual = 0` 且分母为自我上报计数，无运输时亦返回 `1.0`；`session.py` 仅在 `transport_picked` 计数。`v2.5.0` 保持旧字段兼容，同时以独立需求登记为分母、`DELIVERY_RECEIPT` 验签为分子计算 `cross_line_coverage_ratio` 与 `completed_wagon_coverage_ratio`。
2. **`MesWmsStore` 虚扣缺因果**：`v2.4.0` 内部调用 `strict=False` 使 `before - min(qty, before)` 静默出现 `0 -> 0` 出库，不阻塞生产亦不派 `ASRS` AGV。`v2.5.0` 推出 `wms_inventory_mode='strict_causal'` 与 `asrs_physical_dispatch=True`。
3. **24h 节拍与工时模式口径**：`v2.4.0` Study A 使用默认 `fast` 轮轴步长且仅用 5 辆/批，未能同条件联合达标；`v2.5.0` **全部主验收强制使用 `realistic_g4`（绝不缩短 `G4` 工时）**，通过 `order_release.py` 上游释放策略与 `72h/7d` 多日稳态验证联合达成 `≥50 辆/日 + ≤3h`。
4. **Study C L4 与 F2 空转**：`RollingHorizon` 缺少 `score_dispatch(...)` 导致 `Plan_RHO == CA-SG-LADP`；`AdaptiveServoDock` 下界被 `dock_s` 常数钳死，且缺少 `F2` 执行扰动轮廓导致 `Physical_OFF == ON`。`v2.5.0` 对两处均做无造假因果修复并补全右删失统计口径。

---

## 4. `P0.4–P0.5` 三档模型复杂度配置与要素准入准则

| 模型档位 | 核心开关组合 | 适用场景 |
| :--- | :--- | :--- |
| **`M2-Lite`** | `flat_4branch` + `legacy_accounting` + `asrs_physical_dispatch=False` | 历史回归对比与轻量算法消融基线 |
| **`M2-Std`（正式项目默认验收档）** | `flat_4branch`（含全副线真实起止区间） + `realistic_g4` + `strict_causal` + `asrs_physical_dispatch=True` + 独立需求覆盖率 | **Plan v13 正式项目联合可行性主验收、多日稳态与 L4/L3/L2 公平消融** |
| **`M2-Ext`** | `nested_blocks`（转向架 3 工序 + 轮轴嵌套往返 Join） + `realistic_g4` + `strict_causal` + `asrs_physical_dispatch=True` | `P0.6` 保真度敏感性对照实验，检验简化是否改变可行性/瓶颈/排序 |

**要素准入四问审查规则**：任何后续阶段拟新增建模细节，必须先明确回答：① 改变了何种调度决策？② 新增或收紧了何种可行域约束或资源竞争？③ 影响了何种系统指标或算法排序？④ 为何现有 9 类对象无法表达？若无法同时回答前三条，原则上参数化、聚合或排除，**绝不进入核心优化/仿真模型**。
