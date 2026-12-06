# 铁路货车智慧检修自主搬运机器人（AGV）集群自动化转运标准作业流程（SOP）

> **适用基准场景**：`railway03_slp`（`G1–G6` 完整数字孪生参考工厂，`160 m × 100 m`，`504` 路网节点）及兼容 `B7` 正式资产包  
> **系统版本**：`AMR-Scheduler v2.5.0`（Plan v13 模型规范化默认 `M2-Std` + 跨日稳态联合成熟度闭环 + `RF-MARS` + `WholeLine` 18 阶段 + 严格因果 `MES/WMS`）  
> **适用范围与边界说明**：本文件用于指导铁路货车"极速修"模式（单车全流程目标 `≤ 3 小时 / 10,800 s`）及高通量日产（`≥ 50 辆/日`）工况下的集群仿真推演（F1 规则基线与 F2 可观测高保真物理反馈推演）；实车物理执行接口（`PHYSICAL_F3_DEFERRED`）处于硬件接管保护门控状态，现场实车联调须遵循第 7 章现场安全闭环规程，严禁将 F1/F2 仿真指标直接等同于未实车标定的 F3 硬件运行表现。

---

## 1. 车间功能分区与交通拓扑规范（G1–G3）

### 1.1 六大核心作业区与停泊缓冲区
系统覆盖拆解主线、四大部件独立检修副线、组装主线与自动化立体仓库（`ASRS`）：
1. **拆解工位主线（`disassembly`）**：接收待修货车，完成整车解体并将车体滞留于主线节拍缓冲；拆下四大关键部件及待检托盘。
2. **四大部件独立检修副线（100% 跨线 AGV 转送）**：
   - `bogie`（转向架检修副线）：独立转向架分解、构架检测/修理与复装（含 `bogie_1` / `bogie_2` 多工位并行，`g4_parallel_bays` 模式下 3 并行工位）。
   - `wheelset`（轮轴/轮对检修副线）：衔接 `WholeLine` 18 阶段精修节拍，涵盖开箱识别、探伤准备（`prepare_ndt`）、磁粉/超声探伤（`ndt`）、车削镟修（`profile_lathe`）、擦脂（`wipe_grease`）、轴承压装（`bearing_press`）与完工下线（`finish`）。
   - `coupler`（钩缓装置检修副线）：车钩缓冲器成组拆检、冲击座与从板整修及性能校验。
   - `brake_valve`（制动阀检修副线）：120 型控制阀等制动阀件微控试验台清洗、检修与气密试验。
3. **自动化立体库与辅料中心（`asrs_warehouse`）**：管理 `G5` 资产清单共 `22` 类物料 SKU，承担消耗件配送（`bearing`、`seal`、`brake_shoe`、`consumable_pallet`）、空载工装回流及完工重箱/成品入库（`PUTAWAY`）。
4. **回送组装主线（`assembly`）**：执行四路部件齐套汇合（`KITTING_PREDECESSORS` 四路 Join），完成复装出车与完工入账。
5. **停车充电区与暂存缓冲区（`parking_charging` / `staging_buffers`）**：支持 `100+` 台异构 AGV 分行泊位与充电驻留。

### 1.2 交通管制与分区进路解锁机制
- **主干道同向跟驰走廊（`corridor_main_arterial`）**：启用 `traffic_mode="FOLLOW"` 与 `Headway-CBF` 最小车头时距门控（`headway_s ≥ 3.0 s`）及连续安全盾（`MetricShield`，启用 `physical_feedback=True` 时前瞻周期 `15 × 0.14 s = 2.1 s`，硬安全裕度 `0.52 m`，严禁出现 `native_infeasible_blocks`）。
- **边界冲突锁裁剪（`conflict_lock_mode="boundary"`）**：对跨区路口与支线喉口实施边界交集锁定，释放非交叠弧段；对超过 6 条物理路径的停车充电/暂存大区（`parking_charging_access_lock`、`staging_buffers_access_lock`）执行"区到行"走廊分解（`corridor_{row_prefix}`），在零冲突（`conflicting_occupancy = 0`）与零内部死锁（`unresolved_internal_deadlocks = 0`）前提下消除全区串行阻塞。
- **跨类别净空校验**：所有路线下发前必须通过 `G1–G6` 六图静态审计与净空约束校核（`max_vehicle_units` 与单/双向通道裕度匹配）。

---

## 2. 异构 AGV 车队配置与非嵌套工装绑定规范（`non_nested_5class` / L4 `BMF-FJ`）

### 2.1 五类非嵌套异构车型与能力矩阵
集群调度遵循非嵌套异构分工架构（`amr_sched/algorithms/bmf_fj.py`，`NON_NESTED_CLASSES`），总规模支持 `≥ 100` 台并发运行：

| 车型代号 | 额定载重与尺度特征 | 允许承运任务类别（`components`） | 典型工装托架 |
| :--- | :--- | :--- | :--- |
| `BOGIE_HEAVY` | 重载大廓形（转向架专用） | `bogie`、`brake_valve` | `bogie_cradle` / `brake_valve_tray` |
| `WHEELSET_SADDLE` | 专用轮对 V 型鞍座 | `wheelset`、`bogie`（轻载辅转） | `wheelset_saddle` |
| `COUPLER_CRADLE` | 双联钩缓吊篮车 | `coupler`、`wheelset` | `coupler_dual_cradle` |
| `VALVE_PALLET` | 精密托盘搬运车 | `brake_valve`、`coupler` | `brake_valve_tray` / `valve_pallet` |
| `ASRS_UTILITY` | 仓储窄巷道/多能辅助车 | `coupler`、`brake_valve` + ASRS 消耗件/空工装回流 | `consumable_pallet` 等 |

### 2.2 分派与重调度原则（L3 `DETA` + L4 `BMF-FJ`）
1. **带托管队列的多阶段准入控制（`admission_control_mode="escrow_gated"`）**：拥堵窗口内新释放任务进入托管缓冲队列；老化等待超时（`≥ 120 s`）由 `DETA` 触发 `aged_promotions` 与 `escrow_grants`（单车队头推迟次数受理论界 `≤ 3` 约束），既防止空车无效空跑或长期占锁，又避免个体任务饥饿。
2. **Hall 稀缺子集与 Fork-Join 关键路径优先（L4 `BMF-FJ`）**：派车时优先识别 `15` 个非嵌套稀缺能力子集的最大拥堵比（$\max \sigma_S$），并将跨支线残余松弛（`branch_slack`）与同站首尾衔接任务纳入协同评分。
3. **就地链式连续派工（`dispatch_chaining=True`）**：AGV 完成当前部件卸载交付后，若目标工位或邻近副线存在匹配且立即可行（`depart == now`）的待转运任务，在原子级释放尾部返程预订（`calendar.release_tail`）失败可回滚的前提下直接原地接单执行，减少停车区折返空驶。

---

## 3. 全流程标准作业程序（拆解 → 跨线转运 → 独立检修 → 组装 → ASRS 入库）

### 3.1 主线拆解启动（`S0 → S1`）
1. `MES` 下发工单（`WO-{wagon_id:04d}`），核对车辆台账与齐套策略（`SERIAL_MATCHED` / `HYBRID_KITTING` / `INTERCHANGEABLE_POOL`）。
2. 主线拆解工位完成整车拆解后，系统同步：
   - 触发四大部件去程转运需求（`outbound`: `bogie`, `wheelset`, `coupler`, `brake_valve`）；
   - 向 `WMS` 发起 `ASRS` 消耗件出库（`PICK`: `bearing`, `seal`, `brake_shoe`, `consumable_pallet`），由 `ASRS_UTILITY` 配送至转向架与轮轴副线备料口；
   - 在交接账本中注册四路工装件 `BG-W{id}`、`WS-W{id}`、`CP-W{id}`、`BV-W{id}` 并签发阶段 1 凭证（`TaskRelease`）。

### 3.2 跨线双向转运与七阶段交接凭证链（S4 电子交接闭环）
1. **100% AGV 转运强制约束**：主副线与立体库间所有转运必须由受控 AGV 执行，人工跨线转运率必须严格保持 `0`（`cross_line_agv_ratio = 1.0`）。
2. **七阶段不可篡改交接凭证（`ContractStage`）**：每次去程与返程均完整落账以下 7 步：
   `TaskRelease` → `RouteRequest` → `Claim` → `MotionGrant` → `MotionReceipt`（AGV 提货绑定载具 ID）→ `RouteReceipt` → `DeliveryReceipt`（目标副线/组装工位验签入位）。
3. **序列号与混合齐套校验（`KittingMode`）**：
   - **全序列号严格匹配（`SERIAL_MATCHED`）**：四大关键部件（转向架、轮对、钩缓、制动阀）全部绑定原始序列号 `SN-W{id}-*` 返车回装。追溯链完整但受单件返修与成对等待影响，周期最长。
   - **混合分级齐套（`HYBRID_KITTING`，推荐作业模式）**：安全核心大件（`bogie` 转向架、`wheelset` 轮对）强制保留原车序列号一对一溯源；标准化可互换件（`coupler` 钩缓、`brake_valve` 制动阀及 ASRS 消耗件）从认证备件池动态调用合格成品替换（`pool_substitution`），兼具关键部件可追溯性与整车节拍韧性。
   - **全互换池（`INTERCHANGEABLE_POOL`）**：全四类部件均允许同族合格认证件替换装配，适用于大批量标准化集中统修应急调峰。

### 3.3 四条副线独立检修与空工装回流
1. **去程卸载**：部件送达各副线入口对接台（`AdaptiveServoDock` 伺服微调对位）后转入 `G4` 工序执行（支持并行工位 `g4_parallel_bays`）。
2. **轮轴 18 阶段耦合联动**：`wheelset` 去程送达后通过 `WholeLine` 上料接口完成 `infeed → identify → open → ndt → lathe → grease → bearing → finish → unload` 全流程状态确认后回吐至主系统。
3. **空工装托架自动回流**：各副线卸载完毕后，系统自动触发对应空工装（`bogie_cradle`、`wheelset_saddle`、`coupler_dual_cradle`、`brake_valve_tray`）返库任务并在 `WMS` 登记 `EMPTY_FIXTURE_RETURN`。

### 3.4 总装齐套汇合与完工入库（`S4 → ASRS PUTAWAY`）
1. 四路部件返程 `return` 全部送达 `assembly` 主线且通过 `CustodyStore` 序列号/家族校验后，触发 `assembly` 并行总装。
2. 总装完成后，系统更新 `MES` 工单状态为 `completed`，记录单车全流程历时（`completed_s - release_s`）并触发成品/完工状态 `PUTAWAY` 入库登记。

---

## 4. "极速修"节拍（≤3h）与日均 50 辆高通量控制规范

1. **双节拍与多日稳态控制准则**：
   - **窗内均匀放行（`paced_window_1x` / `edd_spt_sequence`）**：单日 50 辆在 `86,400 s` 班尾留出收尾裕度，用于在单一 24h 窗口内同时兑现日产 50 辆与单车 `≤ 3h`。
   - **连续均匀节拍（`uniform_1x`，每 `1,728 s` 释放 1 辆）与 CONWIP 控在制（`conwip_gated`）**：在跨日稳态（`72h / 168h`，剔除 Day 1 空系统冷启动后）维持稳态日均产出 `50` 辆/日、未删失稳态队列 `≤ 3h` 高达标率及有界 WIP；集中波次释放（`batch_5x` / `batch_10x`）可通过 `conwip_gated`（`wip_cap=6`）削峰限流。
   - **严格因果 WMS 与 5 车批次工业料箱巡游（`wms_inventory_mode="strict_causal"` + `asrs_physical_dispatch=True`）**：消耗件与托盘采用物理库存门控（缺料时冻结对应副线并触发 `asrs_replenish` 物理补库到达后解冻）；日常托盘辅料采用 5 车批次牛奶巡游并由 `Flex_Medium_AGV` + `Light_Flat_AGV` 共同承运，防止立体库喉口拥堵，并严格审计 100% 物料守恒（`conservation_ok = True`）。
2. **动态加急调度响应**：发现某辆车关键路径余量 `minimum_slack < 0` 或 `MES` 人工加急（`POST /api/mes/workorders` 设置 `expedite=true`）时，系统自动压缩对应在途搬运任务 `due_s` 期限并在 `DETA / BMF-FJ` 队列中予以抢占提权。

---

## 5. 异常处理、返工门控与原子回滚 SOP

| 异常场景 | 触发检测来源 | 标准处置流程 | 状态与约束红线 |
| :--- | :--- | :--- | :--- |
| **轮对探伤可修性返工** | `wheelset` `ndt` 工位触发 `NDT_FAIL_REPAIRABLE_AND_BELOW_CAP` | 退回 `prepare_ndt` 重新清擦复检并登记 `rework_events`；若超限则报废隔离并从备品池补配（池模式）。 | **单件同一周期返工严格上限 `max_visits ≤ 1`**，禁止死循环返工。 |
| **序列号错装/混装拦截** | `CustodyStore` 核验观测 `serial_no != expected_serial` 或 `/api/fault (wrong_serial)` | 立即拒绝签收（抛出/记录 `REJECTED_SERIAL`），触发系统告警 `FAULT_WRONG_SERIAL_REJECTED`，车辆与载体保持锁定等待复核。 | 错装率拦截 100%，未验签前禁止变更 `current_holder`。 |
| **巷道临时封闭（`lane_closure`）** | 外部障碍或 `/api/fault (lane_closure)` | 在目标弧段当前占领排空后生效关闭日历；`CA-SG-LADP` / `BMF-FJ` 触发局部重规划绕行（`route_alternatives`）。 | 不得抢占破坏已签发的在途时空租约（`calendar.bookings`）。 |
| **检修工位停机（`bay_outage`）** | 设备故障或 `/api/fault (bay_outage)` | 标记 `(stage, bay)` 为不可用，后续到达车辆由多工位池或重排日历分流至可用同组工位，直至 `bay_restored`。 | 并行副线降级运行并触发瓶颈预测告警。 |
| **交接时延与状态发布异常** | 步进异常或单写者校验失败 | `UnifiedSession.step_to()` 执行 `checkpoint()` / `restore()` 事务回滚，恢复引擎、时序日历、四副线追踪与 MES/WMS 账本至上一已提交版本号（`state_revision`）。 | 严禁对外发布半成品帧或跨修订号脏读。 |

---

## 6. MES / WMS 深度融合数字管控平台操作规程

管控平台严格保持高可读性浅色工业 SCADA 界面，所有操作通过 `UnifiedSession` 单写者接口序列化落盘并可一键导出带 `bundle_sha256` 数字指纹的审计包（`GET /api/runs/{run_id}/audit_bundle`）：

1. **MES 工单创建与加急（`/api/mes/workorders`）**：
   - 操作员可通过平台 `MES/WMS` 面板或 `POST /api/mes/workorders` 新增工单或勾选 `expedite=true` 对指定货车/工位任务加急；
   - `GET /api/mes/workorders` 实时回显全部车号、齐套策略（`SERIAL_MATCHED` / `HYBRID_KITTING` / `INTERCHANGEABLE_POOL`）、子线状态与优先级。
2. **WMS 库存监控与补库过账（`/api/wms/inventory` & `/api/wms/transactions`）**：
   - `GET /api/wms/inventory` 持续监测 22 类 `G5` 物料在 `ASRS` 的结存量（消耗件、空托架、修毕成品等）；
   - `GET /api/wms/transactions` 按序展示不可抵赖的 `PICK`、`CONSUME`、`EMPTY_FIXTURE_RETURN`、`PUTAWAY`、`REPLENISH` 流水；
   - 当消耗件低于安全库存警戒线时，保管员可执行 `POST /api/wms/transactions`（`tx_type="REPLENISH"`）补库或人工调拨校验，若超额出库将被系统严格拦截（`400 Insufficient stock`）。
3. **审计存证与复盘对比**：
   - 任何仿真运行结束后可通过 `/api/runs/{run_id}/audit_bundle` 下载完整 JSON 审计包，包内涵盖 `scenario_provenance`（含六图审计）、`traffic_audit`、`kpis`、`coupled_lineage`、`subline_kitting`、`mes_wms` 与防篡改 `bundle_sha256`。

---

## 7. 仿真推演（F1/F2）与实车部署（F3）切换安全边界

1. **默认门控**：软件控制台在 `SIMULATION_LIVE` 与 `OFFLINE_REPLAY` 模式下 `actuation_enabled` 恒为 `False`，用于调度策略验证与瓶颈分析；切换至 `PHYSICAL_F3_DEFERRED` 时系统自动关闭仿真推进并仅接受经时间新鲜度校验（`freshness_s`）的外部传感器/桥接遥测流。
2. **现场投运前置检查**：实车介入前必须确认地面二维码/反光柱与 `G1–G6` 标定坐标系误差在 `AdaptiveServoDock` 收敛半径内、急停安全回路与底层 `MetricShield` 硬件看门狗直连生效，并通过单车空载低速试跑、多车路口会车校验后方可切换至生产模式。
