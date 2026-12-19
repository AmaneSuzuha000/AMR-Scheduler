# Stage J+ 契约总览（Wave 1）

本文档汇总 Stage J+ Wave 1 已落地并受测试约束的统一目标、三时钟、决策边界、历史资产隔离与实验审计契约。所有 Stage J+ 能力均保持 **opt-in / 默认关闭**，不改变 `b3fd2ae` 既有生产主链、默认 `Physical9PartConfig` 构造签名、既有 `Physical9PartReport.to_dict()` 字段集合或冻结基准资产。

---

## 1. 三套评价体系永久分账

| 账本 | 适用范围 | 核心指标 / 排序 | 禁止事项 |
|---|---|---|---|
| **Legacy `net_obj`** | 历史 G3/G5/G4/G2 封存数据复算与 Legacy 通道复现 | `net_obj`（G3/G5/G4）、`weighted_tardiness_s`（G2）、`churn_cost = 15 * churn` | 不得跨环境拼接排名；不得线性换算为 V1/V2 |
| **V1 `ObjectiveVector`** | `amr_sched/unified_runtime/objective_contract.py` 既有契约 | `(-completed_orders, T_w, E, W_res, C_ext)`；13 类 `REQUIRED_CONSTRAINTS` 四态 | 保留原语义不变；`UNKNOWN` 不得伪作 `PASS` |
| **V2 Business Evaluation** | `ObjectiveVectorV2` / `evaluate_objective_v2` / `compare_objectives_v2` | `(-N_A, -N_3, -N_F, T_w, E, W_res, C_ext)`（无 5s 容差，逐层原始词典序） | 不得与 V1/Legacy 混排；缺入库或外部成本不得伪造完整 rank |

---

## 2. V2 三时钟、固定分母与闭合窗口

实现模块：`amr_sched/stage_j/clocks.py`（`OrderClockInput`, `ClockWindow`, `compute_order_clocks`, `summarize_order_clocks`, `compute_closure_end_s`）。

- 外生订单集合 $I$ 在决策前固定；默认 $H = 86400\text{ s}$、$L = 10800\text{ s}$。
- 四类时钟（未发生事件保持 `None`，禁止用 horizon 截断伪造时长）：
  - 工艺周期 $P_i = C_i^{\text{ass}} - S_i^{\text{dis}}$
  - 到厂服务周期 $S_i = C_i^{\text{ass}} - A_i$（完整事件满足 $S_i = W_i + P_i$）
  - 闭环入库周期 $F_i = C_i^{\text{put}} - A_i$
  - 入厂等待 $W_i = S_i^{\text{dis}} - A_i$
- 计数与双分母率（边界含等号，空分母返回 `None`）：
  - $N_A = \sum_{i \in I} \mathbf{1}[C_i^{\text{ass}} \le H]$
  - $N_3 = \sum_{i \in I} \mathbf{1}[C_i^{\text{ass}} \le H \land P_i \le L]$（官方逐车工艺 3h）
  - $N_S = \sum_{i \in I} \mathbf{1}[C_i^{\text{ass}} \le H \land S_i \le L]$（服务时钟 3h，独立报告，不进入 V2 rank）
  - $N_F = \sum_{i \in I} \mathbf{1}[C_i^{\text{put}} \le H]$（`putaway_observed=False` 时强制为 `None`）
  - 同时报告固定分母率（除以 $|I|$）与已组装条件率（除以 $N_A$）。
- 证据观察窗口：
  - `legacy_observed_end_s` 保持既有 `Physical9PartReport.observed_end_s` 语义不变。
  - `closure_end_s`：空集合返回 `0.0`；全队列完成组装与有效入库时返回 $\min(H, \max(0, \max_i \max(C_i^{\text{ass}}, C_i^{\text{put}})))$（覆盖末次入库，如 `82777 -> 83084`）；任一未闭合或未观测入库则返回 $H$。
  - 闭合并发统计从 `engine.occupancy_trace` / `engine.jobs` / `engine.tour_returns` 未裁剪原始源在 $[0, \text{closure\_end\_s})$ 重算，禁止直接复用被旧窗口裁剪的并发结果。

---

## 3. V2 独立三状态维度与失败关闭

实现模块：`amr_sched/unified_runtime/objective_contract.py`。

- `constraint_status`：`PASS | FAIL | UNKNOWN | NA`（13 类 `REQUIRED_CONSTRAINTS`）。
- `evaluation_scope`：`FULL | SCOPED_DIAGNOSTIC`。
- `rank_status`：`AVAILABLE | UNAVAILABLE`。
- 关键失败关闭规则：
  - 任一 `FAIL`、必需约束 `UNKNOWN/NA`、或无依据 `NA` → 禁止正式接受，`rank_status = UNAVAILABLE`。
  - `--r3-mode off` → `battery_reserve`、`charging_capacity`、`external_cost_status` 均为 `UNKNOWN`，`evaluation_scope = SCOPED_DIAGNOSTIC`，完整七维 `rank_key = None`。
  - `putaway_observed = False` → `N_F = None`，完整七维与六维诊断 rank 均不可用。
  - Stage I physical driver 未启用连续 MetricShield 时，`physical_safety_shield` 保持 `UNKNOWN`（由离散 guarded calendar/tour 保障 `motion_safety=PASS`），因此当前物理驱动结果不会越权宣称完整工业可行性或完整 V2 排名。
  - `compare_objectives_v2` 要求同订单集合、同固定分母、同窗口、同粒度、同作用域、同约束签名与同成本状态；否则返回 `INCOMPARABLE`。

---

## 4. 局部 Scorer 语义登记与双层边界

实现模块：`amr_sched/stage_j/term_registry.py`（`TermSpec`, `TERM_REGISTRY`, `validate_term_registry`, `audit_duplicate_accounting`）、`amr_sched/algorithms/uok_rh.py`（`export_uok_provenance`, `SERVICE_CLOCK_NOTE`）。

- 登记 UOK-RH 全部 8 个局部项：`tardiness`、`integrated`、`e_3h`、`pre_tard`、`join_residual`、`corridor_delay`、`self_cost`、`hall_opp_cost`。
- 全部局部项均标记 `eligible_for_global_accounting=False`，仅用于候选搜索与诊断，禁止重复计入全局 V2 目标。
- `n_3h` / `e_3h` 明确标注为 **SERVICE 时钟**（`exogenous_release_s + turnaround_limit_s`），不是官方 `disassembly_start -> assembly_completed` 工艺 3h KPI。
- `hall_opp_cost` 明确标注为 `UNCALIBRATED_HEURISTIC_PROXY_NOT_A_SHADOW_PRICE`，未经标定前不得宣称影子价格。

---

## 5. 统一决策边界与默认关闭 Trace Hook

实现模块：`amr_sched/stage_j/decision_contract.py`、`amr_sched/unified_runtime/rf_mars_engine.py`（`capture_decision_trace`）。

- 唯一决策协议：`DecisionPolicy`（`observe` / `propose` / `feedback`；`SchedulingPolicy` 为兼容别名）。
- 不可变边界对象：`DecisionContext`、`DecisionBudget`、`DecisionProposal`、`DecisionTrace`、`DecisionOutcome`（容器脱离并只读包装，阻止 solver 写 live engine）。
- 三段边界：`validate_proposal` → `assess_proposal`（同预算、同版本、完整 prospective V2 比较，缺真实 rollout 或 `UNKNOWN` 返回 `UNEVALUABLE`）→ `commit_proposal`（重检 revision 与约束，拒绝过期与重复提交）。
- 归因分离：`selected`、`winner`、`committed`、`realized`、`fallback` 严格分离；当前 `RFMarsEngine` trace 仅在 `capture_decision_trace(sink)` 启用时通过模块级 `ContextVar` 产出记录，默认 `None` 时不给 engine 增加实例属性、不改变 checkpoint/RNG/动作；未绑定真实执行回执前 `realized` 始终保持 `None`。
- Wave 1 **不替换**生产 UOK 默认接受器；`_h7_m0_bnb_incumbent` 已通过状态、缓存、RNG 与下一次 dispatch 的隔离审计。

---

## 6. 历史学习资产双通道与无 Worktree 保管

实现模块：`tools/stage_j/inventory_git_assets.py`、`tools/stage_j/export_git_assets.py`、`tools/stage_j/recompute_legacy_results.py`、`amr_sched/stage_j/legacy_adapter.py`。

- 资产清单：`docs/research/stage_j/asset_manifest.json`（只读 Git 对象绑定 `f1fc1660` vs `b3fd2ae`，共 63 项 regular blob，含 SHA-256、blob OID、大小、LFS 拒绝校验）。
- 仓库隔离：历史源码与 `.npz`/`.pt` 权重不进入当前源码树，仅通过 `export_git_assets.py` 导出到显式仓库外 `--out-dir`；严禁创建 `git worktree`。
- 进程隔离：`LegacyAdapter` 默认返回 `UNAVAILABLE`；仅在显式外部资产根、已校验 manifest、独立 Python 子进程（`-I -B`）与严格 JSON 协议齐全时运行，不修改主进程 `sys.path`/`sys.modules`，不导入 `torch` 或反序列化 `.pt`。
- 历史结果复算：G3（1,440 行）、G5（1,440 行，G3+G5 合计 2,880 行）、G4（576 行）、G2（450 条）独立复算均保留原始分母与失败局，不跨通道混排。

---

## 7. 实验运行与口径审计入口

- 运行器：`python -B -m tools.stage_j.run_stage_j --suite smoke|replay|factors --policies strong h7 uok_rh --timing-profile T1_industry_timing|F1_default --out-dir <EXTERNAL_DIR> [--full] [--r3-mode off|on] [--latency-mode zero|measured] [--dry-run]`
  - `factors` 自动展开 R3 (`off`/`on`) × latency (`zero`/`measured` → `measured_wall`) 4 格，并拒绝冲突单格参数。
  - 显式拒绝 `T2`（当前无 T2 标定资产）；`F1_default` 仅作敏感性分析。
  - 所有输出强制校验位于仓库外（含 symlink/junction 检查），产出 `stage-j.case.v1` 与 `stage-j.index.v1`。
- 审计器：`python -B -m tools.stage_j.audit_objective_alignment --input <CASE_OR_DIR> --out-dir <EXTERNAL_DIR> [--strict] [--compare <SECOND_CASE>]`
  - 独立重算三时钟、双分母、closure 窗口、V1/V2 约束映射、term 计费与 trace 归因，产出 `stage-j.alignment.v1`。
  - 局部/全局排名一致性仅在同状态、同信息、同预算、同候选集且完整 prospective 评价下计算，否则输出 `NOT_IDENTIFIABLE`。
  - `--strict` 将未预期合同/证据缺口 `WARNING` 升级为 `ERROR`，而声明的作用域限制（如 no-r3 与 Stage I physical driver 无连续 MetricShield）保持 `WARNING` 且不冒充 `PASS`。

---

## 8. 安全与研究主线命名约定

- 所有路径默认保持 `actuation_enabled = False`、`field_acceptance = False`。
- 文档与实验区分 **T1–T4 研究主线**与代码能源模块 `R3Runtime`（代码 `R3` 仅指电池/充电约束，不与历史恢复分级混名）。
