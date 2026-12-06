<div align="center">

# AMR-Scheduler

**面向高节拍工业内物流、异构多机器人协同与智能运筹优化的多保真度科研与工程平台**

*从车间生产节拍与集群调度，到有界等待交通协调、连续安全滤波与自主对接转运。*

[![CI](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg)](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/Release-v2.5.1-0ea5e9)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-Native%20Core-DEA584?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![ROS 2](https://img.shields.io/badge/ROS_2-Humble-22314E?logo=ros&logoColor=white)](https://docs.ros.org/en/humble/)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

[English](README.md) · **简体中文**

[研究体系](#研究体系) · [平台架构](#平台架构) · [实验证据](#实验证据) · [快速开始](#快速开始) · [发展路线](#发展路线)

</div>

---

## 项目概述

AMR-Scheduler 是面向自主移动机器人（AMR）、工业内物流与生产—运输协同优化的多保真度科研与系统基础设施。平台不绑定单一算法，而是在统一的分层架构下连接**运筹优化、结构化学习、有界等待交通协调与连续物理执行**。

其核心应用场景为**高节拍、计划驱动的铁路货车检修车间内物流**，当前同时包含参数化四部件检修车间基准 **`RF-MARS`**（转向架、轮轴、钩缓、制动阀四条独立副线与主线协同）以及基于视频重建的 **`MAP-02 v2` 轮轴线执行栈**（[`tools/wheelset_scene/`](tools/wheelset_scene/)）。所有实验均严格区分仿真级 F1/F2 验证与现场级 F3 标定/实车部署，并在正面结果之外如实披露阴性结论、失效边界与证伪算例。

<p align="center">
  <img src="results/figures/animation.gif" alt="车间多机器人仿真" width="92%" />
</p>
<p align="center"><sub>现有车间仿真可视化，非真实机器人车队录像。</sub></p>

| **`v2.5.0` · 模型规范化、多日联合达标闭环与因果 WMS** | **多保真度执行后端** | **193 组联合验收与 7 日稳态零积压验证** |
| :---: | :---: | :---: |
| [总体演进规划](docs/GRAND_PLAN.md) · [模型抽象规范](docs/MODEL_ABSTRACTION_SPEC.md) · `M2-Std`（`flat_4branch`、严格守恒 WMS + ASRS 物理派车、`M2-Ext` `nested_blocks`、L6 释放/CONWIP）与作业 SOP | Python · 原生 Rust · C++17 · `RAWSimO.Core` · Gazebo 11 · ROS 2 | `193` 次百车 F1/F2 仿真（`paced_window_1x` 单日 **`50.00/50` 且 `100.0% <=3h`**；`72h/168h_uniform_1x` 稳态 `50.00–50.11/日` 且 `100.0% <=3h`，`0` 冲突死锁） |

## 研究体系

仓库当前围绕四个活跃决策层次与两条冻结基础研究线展开：

| 层次 / 研究线 | 核心科学问题与仓库方法 | 最新已验证里程碑 | 证据入口 |
|---|---|---|---|
| **L4 · 生产物流与异构集群派单** | 稀缺感知的结构引导线性近似动态规划（`SG-LADP` / `CA-SG-LADP`）与 Fork-Join 齐套边际近似，以及冻结历史基线 `Track B`（`CoRe-Sched`） | **`v2.0.0–v2.1.0`**：`6001..6030` 盲测 **4/4** 过 Holm（胜 OR `+0.607` 套）；车间域内迁移（`8101..8130`）将整车 `≤3 h` 达标率提升 `+19.04 pp`（`70.01% → 89.05%`） | [v2.0 L4](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [v2.1 L4](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) |
| **L3 · 有界等待时空交通协调** | 截止期托管时空准入（`DETA_Exact`、`DETA_Greedy`、`LEBA`），在无死锁前提下给出条件多区等待上界（$W \le A + 14 J_S + 26$ / $A + 19 J_S + 36$） | **`v2.0.0–v2.1.0`**：全新种子 `8001..8030` 联合优于 `GlobalDrain`/`Banker_Aging`/`RAS`（0 违例、0 锁死，`Z=12,15` P99 `0.00380 ms`）；完成突发交接裕度审计 | [v2.0 L3](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [v2.1 L3](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) |
| **L2 · 连续安全滤波与自主对接** | 过时感知备份 CBF 安全滤波及精确车头时距分离带（`5.51565 < h ≤ 13.51565 s`），以及耦合 `tools/wheelset_scene/` 原始接收校验器的七阶段连续对接闭环 | **`v2.1.0`**：自适应滤波 `1,620/1,620`（0 接触）vs 固定最坏 PSF `0/1,620`（4/4 Holm）；`AdaptiveServo_Dock` 校验完工率 `99.58%`（`25,664` 份回执全过、`12/12` 故障全拒、0 接触） | [v2.1 时距分离](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [v2.1 对接闭环](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) |
| **L5 与整线执行（`RF-MARS` + `MAP-02 v2`）** | 三层 $2^3$ 端到端传导、在线四态瓶颈预测与车队/工位联合 CAPEX 选型，以及视频参考版 `258×72 m` `MAP-02 v2` 18 工序实测驱动轮轴执行机 | **`v2.0.0–v2.1.0`**：`000 → 111` 高压点整车 `68.50 → 96.00` 辆/日；三档最优配置 `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)`；仓库已内建 `WholeLineRuntime` 与 ROS 2/Gazebo `whole_line_process.py` | [v2.0 系统](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) · [v2.1 L5](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) · [轮轴执行机](tools/wheelset_scene/whole_line_runtime.py) |
| **冻结基础研究线（`Track A1` 与 `MesoTE-Flow`）** | 时变拥堵安全区间规划与执行反馈（`EA-CPSIPP`，`v1.5.0`）及跨层 L3–L4 中观影子价格流协调（`MesoTE-Flow`，`v1.6.0`） | **已冻结**：`EA-CPSIPP` `2,400` 局连续盲测（`+5.01/+5.04 pp` vs `Orig_SIPP`，零检测碰撞）；`MesoTE-Flow` `9,780` 局（`4001–4030`）+ `3,030/3,030` 定理数值核验 | [EA-CPSIPP](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [MesoTE-Flow](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) |

各研究线维持独立的实验协议与有效域边界。[`tools/wheelset_scene/workshop_v2_layout.py`](tools/wheelset_scene/workshop_v2_layout.py) 中的 `MAP-02 v2` 属于**依据参考视频重建的布局与参数化交接模型**（非现场实测尺寸），且未标定的 F1/F2 仿真结论不等同于 F3 现场工艺标定或实体车队验收。

## 平台架构

```mermaid
flowchart TB
    subgraph L["工业决策与整线执行架构"]
        direction TB
        L6["L6 · 生产节拍 / MES-WMS 对接接口（扩展层）"]
        L5["L5 · 瓶颈诊断、车队/工位 CAPEX 选型与系统审计"]
        L4["L4 · 异构任务派单与滚动时域调度（SG-LADP / CA-SG-LADP）"]
        L3["L3 · 有界等待时空交通协调（DETA / LEBA / EA-CPSIPP）"]
        L2["L2 · 连续安全滤波与七阶段自主对接（Headway CBF / Servo）"]
        L1["L1 · 整线工序执行机、ROS 2 / Gazebo 桥接与 vcan0 / 底盘接口"]
        L6 <--> L5 <--> L4 <--> L3 <--> L2 <--> L1
    end
    subgraph F["共享科研与可复现基础设施"]
        direction LR
        S["工业场景建模<br/>RF-MARS 四线 · MAP-02 v2<br/>RAWSimO RMFS"]
        R["高性能求解核<br/>Rust SIPP/A* · C++17<br/>HiGHS MILP"]
        M["学习与运筹实验<br/>ADP · SMDP · DFL<br/>反事实归因"]
        E["证据与审计<br/>盲测封存 · Holm 检验<br/>SHA-256 清单"]
    end
    F <--> L
    L1 <--> B["离散仿真 · Rust/C++17 连续物理<br/>WholeLineRuntime（18 工序）· RAWSimO.Core · Gazebo 11 · ROS 2"]
    classDef active fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e;
    classDef bridge fill:#dcfce7,stroke:#15803d,color:#14532d;
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#1e293b;
    class L2,L3,L4,L5 active;
    class L1 bridge;
    class L6,S,R,M,E,B neutral;
```

上图为概念系统架构，并非宣称全部层次已封装为通过安全认证的单一商业控制器。外部桥接（`RAWSimO.Core` TCP、Gazebo 11 ODE 插件、ROS 2 `whole_line_process.py` 与 `RAWSimO.Live` WPF）面向科研验证与工程原型集成。

### 共享科研与工程能力

| 基础设施 | 当前覆盖范围（`v2.1.0`） |
|---|---|
| 工业问题建模 | 参数化四部件 `RF-MARS` 铁路货车检修基准（`amr_sched/rf_mars/`）、视频参考版 `258×72 m` `MAP-02 v2` 18 工序轮轴线（`tools/wheelset_scene/`）与 `RAWSimO.Core` RMFS |
| 规划与运筹优化 | 原生 Rust / Python / C++17 时空搜索、`DETA`/`LEBA` 有界等待准入、`MesoTE-Flow` 影子价格、`SG-LADP`/`CA-SG-LADP`、精确 HiGHS MILP 参考与车队/工位联合 CAPEX 选型 |
| 连续安全与对接 | 过时感知备份 CBF 安全滤波及车头时距分离分析、耦合 `localized_dock_valid` / `DockedBinObserver` 接收契约的七阶段连续对接伺服与连续扫掠碰撞审计 |
| 多保真度执行 | 离散仿真、Rust 与 C++17 连续扫掠物理世界、实测驱动 18 工序 `WholeLineRuntime`、原生 `RAWSimO.Core` TCP 后端、Gazebo 11 ODE 与 ROS 2 Humble |
| 实验证据与复现 | 预注册留出盲测集（`4001–8230`）、Holm–Bonferroni 多重校正、双遍位级 SHA-256 复现校验、`.gitattributes` LF 锁定、清单核验（`tools/data_manifest.py`）与 CI |
| 可视化与监控 | 论文级 SVG/PNG 绘图管线、HTML 轨迹回放、支持实时操控与 CSV 导出的本地 Web 监控台（`web/`）及 `RAWSimO.Visualization` WPF（`8770`） |

<p align="center">
  <img src="results/figures/gazebo_overview.png" alt="Gazebo 车间模型" width="48%" />
  <img src="results/figures/layout.png" alt="车间规划拓扑" width="48%" />
</p>
<p align="center"><sub>仓库现有 Gazebo 车间模型及其规划拓扑。</sub></p>

## 实验证据

以下成果均可在公开仓库中复现。每条证据归属于各自预注册实验协议，不同研究线之间不可直接横向排名。

### 多层 `RF-MARS` 与独立层系统演进（`v1.7.0 – v2.1.0`）

| 版本 / 研究 | 已报告结果 | 数据与报告 |
|---|---|---|
| **`v2.5.0`** · 模型规范化（`M2-Lite/Std/Ext`）、多日联合达标闭环与因果消融（`experiments/v250_joint_closure/`） | **`193` 次百车 F1/F2 仿真（`9751..9760`，严格不改 G4 工时）**：`paced_window_1x` 实现单日 **`50.00/50` 且 `100.0% <=3h`**（均值 `5574.9 s`，胜 `batch_5x_dense` `34.8%`，`p_holm=0.037109`）；`72h_uniform_1x`（`Day 2+` 稳态 **`50.00/日`**、`100.0% <=3h`、`wip_drift=-0.134/日`）与 `168h_uniform_1x`（`50.11/日`、`wip_drift=-0.017/日`）证实长期无积压；`S3_LowStock` 触发因果缺料阻塞与 ASRS 补库（`2.00` 次、`p_holm=0.037109`）；183/183 严格 WMS `conservation_ok=True`；全局 **`0` 冲突/死锁/不可行阻塞**；沉淀 [`GRAND_PLAN.md`](docs/GRAND_PLAN.md) 与 [`MODEL_ABSTRACTION_SPEC.md`](docs/MODEL_ABSTRACTION_SPEC.md) | [v2.5.0 报告](experiments/v250_joint_closure/V250_JOINT_CLOSURE_REPORT.md) · [原始结果 JSON](experiments/v250_joint_closure/v250_closure_results.json) · [模型抽象规范](docs/MODEL_ABSTRACTION_SPEC.md) · [总体演进规划](docs/GRAND_PLAN.md) |
| **`v2.4.0`** · Plan v12 联合验收与工程规程归档（`experiments/v240_joint_acceptance/`） | **`150` 次百车 F1/F2 仿真（`9751..9760`，强制释放 `50/50`）**：`wp=7200 s` 完工 **`50.00/50`**（胜 `V0` `21.70`，`p_holm=0.015625`，`≤3h` `27.4%`）；`wp=8640 s` 完工 **`48.10/50`**（完工内 `100% ≤3h`）；全程零冲突零死锁；落地四副线 `HYBRID_KITTING`、22 SKU `MES/WMS` 与正式 SOP（`docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md`） | [v2.4.0 报告](experiments/v240_joint_acceptance/V240_JOINT_ACCEPTANCE_REPORT.md) · [作业规程 SOP](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) |
| **`v2.3.0`** · 非嵌套转向架协同调度（`BMF_FJ`）、全文原创性审计与连续物理复现（`bogie_non_nested_v11`, `track_r_paper_audit_v11`） | **方向 A（小规模 `9851..9870`, $B\in\{3,4,5\}$；盲测 `9951..9980`, $B=24$，全程 `0` 违例）**：OR-Tools CP-SAT 完成 **`20/20` `OPTIMAL`**（最大 gap `0.00%`）；**`BMF_FJ`** 小规模均值 gap **`+7.62%`**（优于 `BMF_FJ_NoHall` `+8.62%`、`Nested_SG_LADP` `+8.62%`、`BMF_FJ_NoFJ` `+9.56%`、`EDD_Dispatch` `+13.41%`、`Rolling_MILP` `+22.67%`；离线元启发式 `GA_Memetic` `+2.29%`）；大规模盲测在 `Nominal`（`6,544/6,567 s`，Holm 目标 $p \le 3.96\times 10^{-2}$）与 `Asymmetric_Surge`（`6,515/6,562 s`）保持最低在线完工时间与显著目标优势，同时如实披露 `Bridge_Scarce` 单桥饱和及离线 `GA_Memetic` 在迟期上的优势（`39.7–44.2k s`）。**全文查重边界与 F2 连续物理复现**：基于 `15,906` 篇本地文献正文锚点完成 A/B/C 三方向原创性隔离，并实测方向 A（`0` 碰撞、`0.235 m` 最小净距、`7.936%` 连续漂移、`100%` 对接收敛）与方向 B（`0` 碰撞、`6.800 m` 最小净距、`220 s` 最大等待）连续回放，沉淀 3 份可投稿论文大纲于 `docs/papers/` | [P5 主报告](results/bogie_non_nested_v11/BOGIE_NON_NESTED_V11_REPORT.md) · [物理复现](results/track_r_paper_audit_v11/PHYSICAL_VALIDATION_SECTIONS_REPORT.md) · [A 查重边界](results/track_r_paper_audit_v11/DIRECTION_A_ORIGINALITY_AUDIT.md) · [论文 A](docs/papers/direction_a_bogie_non_nested.md) · [论文 B](docs/papers/direction_b_bounded_waiting.md) · [论文 C](docs/papers/direction_c_safety_filtering.md) |
| **`v2.1.0`** · 多层系统演进：车头时距分离、L4 域内迁移、连续对接闭环与瓶颈 CAPEX 选型（`system_evolution_v9`） | **L3 全新 `8001..8030` 与突发裕度（`2,010` 轮/遍）** 复核 `DETA_Exact` 联合胜出 `GlobalDrain`/`Banker_Aging`/`RAS`（6 臂分表 `H=2,3` 均 0 违例 0 锁死；保留 `TE_FCFS` 权衡），揭示突发扰动下回执自适应 `DETA_AdaptiveMargin`（`12.73%` 超时）优于 `Static_0`（`22.63%`）但落后 `Static_3`（`0.00%`）；**L2 车头时距分离（`6001..6030`，`10,650` 轮/遍）** 证明精确分离带 `5.51565 < h ≤ 13.51565 s`（Theorem 2）并 **4/4 全过 Holm**：自适应 **`1,620/1,620`（0 接触）** vs 固定最坏 PSF **`0/1,620`**（受限均时 `−66.60 s`，$p=7.45\times 10^{-9}$；保留原稀疏平手与双证伪）；**L4 域内 `CA-SG-LADP`（`8101..8130`，5 初始化）** 扭转零样本负迁移（**3/4 Holm**：`100.90→106.04` 辆/日、`≤3h` `70.0%→89.1%`、总背景 `+6.42`/日；如实证伪走廊影子价叠加项 `−1.10 pp`，$p=0.162$）；**L2 七阶段连续对接闭环（`7101..7130`，`38,880` 次转运/遍）** **4/4 全过 Holm**（`AdaptiveServo_Dock` **`99.58%`** vs `59.16%`/`39.29%`、P95 `−37.20 s`、`25,664` 份回执全过 `tools/wheelset_scene/` 原校验器、`12/12` 故障全拒、0 接触，未标定 F2）；**L5 四态瓶颈预测与联合 CAPEX（`8201..8230`，`12,470` 天/遍）** 超越先知持续性（`0.317/0.325` Macro-F1，提前命中 `169/157` 次切换）与 `Static_000`（`+7.90` 辆/日、`+35.42 pp`），给出三档最优配置 `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)`（`Static_000` 全不可行），并如实报告**相对常开强静态栈与 `Reactive_Only` 无净增益**（`−0.083 pp`，$p=0.883$；相对 CAPEX 节省 `0.0`） | [清单](results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json) · [复现脚本](experiments/system_evolution_v9/README.md) · [L3](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) · [L2 时距](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [L4 迁移](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) · [L2 对接](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) · [L5 CAPEX](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) |
| **`v2.0.0`** · 双轨算法深化与 `RF-MARS` 统一三层 $2^3$ 系统传导（`dual_track_v8`） | **L3 有界等待（`DETA_Exact`/`DETA_Greedy`/`LEBA`）** 联合指标胜 `GlobalDrain`、`Banker_Aging`、`RAS_ZoneBuffer`（对 `TE_FCFS` 多 `+174.9` 趟但删失高 `8.51 pp`），证明三区 $W\le A+19J_S+36$（`87,420` 次观测 0 违例）且 `Z=12,15` 贪心 P99 仅 `0.00380 ms`；**L2 分支分化 `05-OCCMPC`（`8,450` 轮/遍）** 验证场景 5 真实分化（`495/555` OOD tick），过 H1（`0/30` vs `25/30`）与 H2（`+15.11 pp`），披露 H3（`Naive_Inflated_PSF` 各 `1,620/1,620` 零违例）与证伪边界；**L4 `SG-LADP` 全新盲测（`6001..6030`，5 初始化）** **4/4 全过 Holm**：胜 `Analytical_OR` **`+0.607` 套 / `−10.62 s`**（$p\le 9.2\times 10^{-6}$）及 `ScarcityConstrained_NNVFA` **`+0.461` 套 / `−9.58 s`**（$p=2.6\times 10^{-7}$），完成原子 Drop-One 归因；**`RF-MARS` $2^3$ 端到端传导（`160` 轮 24h）** 标定 `3` 槽（`9 s`）L3–L2 交接裕度（越窗归零），高压点整车 **`68.50→96.00` 辆/日**（`≤3h` `12.3%→100%`，L3 主效应 `+27.99` 辆/日），并量化 L4 零样本、L2 固定预留与 `0.75×` 慢工位（收益衰减 `66.5%`）下的非传导边界 | [清单](results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json) · [复现脚本](experiments/dual_track_v8/README.md) · [L3](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [L2](results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md) · [L4](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [`RF-MARS` $2^3$](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) |
| **`v1.9.0`** · 30 种子确认性 L2 / L3 / L4 基准与条件证明（`confirmatory_v7`） | **L3 活性—容量前沿（`4,050` 轮 OOD、`134 万`次校验、`0` 锁/越界）** 证明 $W\le A+14J_z+26$ 且 **4/4** 主假设过 Holm（$p\le 1.30\times 10^{-8}$）：`LocalZone`（`+88.23` 趟，回收 `67.3%`）与 `Temporal LiveMaxFlow`（`+133.50` 趟、少数流删失 `−10.38 pp`、等待 `−36.42` 槽、P95 `0.0015 ms`；独立 5 初始化反溢流 `SMDP` 胜 `MaxPressure` `+5.37` 但负于在线 `CMA-ES` `−2.61`，$p=0.021$）；**L2 掉帧安全备份滤波（`2,450` 轮、`200/200` 代数起点零调整）** 在丢包与未标记冻结帧双面板均 **`0/30` 接触、`120/120` 完工**（旧 `v1.8` 各 `25/30` 接触；**H3 `−83.33 pp`**，$p=1.19\times 10^{-7}$；**H2 `+36.60 pp`**，$p=1.12\times 10^{-8}$；**H1** 对裸 `ORCA` 未确认 $p=0.109$）；**L4 稀缺约束 NNVFA（`13,140` 轮 × 5 初始化）** 胜 `LVFA`（**`+0.387` 套 / `−6.64 s`**，Holm $p\le 9.4\times 10^{-4}$）并将 Heavy 错配压至 `6.52%`，但**未确认胜 `Analytical_OR`**（$p=0.105$），`2×2×2` 析因揭示结构先验 + 线性 TD（`11.84` 套）居优（`20` 精确 MILP `0%` gap）；**L3 执行器粒度诊断（`480` 轮、`0` 碰撞）** 粒度主效应未证实（`+0.608 pp`，Holm $p=1$） | [清单](results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [复现脚本](experiments/confirmatory_v7/README.md) · [L3](results/confirmatory_v7/L3_LIVENESS_CAPACITY_PARETO_REPORT.md) · [L2](results/confirmatory_v7/L2_DROPOUT_SAFE_BACKUP_REPORT.md) · [L4](results/confirmatory_v7/L4_SCARCITY_NNVFA_CONFIRMATORY_REPORT.md) · [粒度诊断](results/confirmatory_v7/L3_EXECUTOR_GRANULARITY_DIAGNOSTIC_REPORT.md) |
| **`v1.8.0`** · 解耦独立层 L2 / L3 / L4 基准与形式化证明（`decoupled_v6`） | **L3 时变支配（`3,001/3,001` 核验）**与 `2,160` 轮 C++17 `PIE-D` 对照；**L3–L4 `MesoTE-Flow`** 紧阶跃/指派扰动界（`3,650/3,650`）、反事实排队 Spearman `0.861`、忠实 `DAD-θ`、5 精确 MILP 与 VDA 5050 v2.1.0；**L4 独立解耦（`5,520` OOD）** `NNVFA` `4.25%` MILP gap、稀缺价格降错配 `-8.36 pp`（$p=0.039$）、Fork-Join Jensen 间隙 `29.24 s`、`N=300` P95 `63–89 ms`；**L3 回溢与活性（`1,200` 轮）** SMDP 超 `MaxPressure` `+11.10` 趟（$p=0.018$）、同预算 `K=5` `RL-RH-PP`、证明饥饿上界 $A+18J+17$（`90/90` 零锁）；**L2 遮挡可行控制（`1,100` 轮）** `OccReach_BackupCBF_Filter` **`0/240` 名义接触与 `144/150`（`96.0%`）OOD 完成**（`Hybrid` P95 `0.0171 ms`）；**L5 跨保真（`2,490` 计划）** `ExecutionAware_Meso_ETA` 将迟期秩相关从 `-0.025` 升至 `+0.976`（$p=2.55\times 10^{-11}$） | [清单](results/decoupled_v6/DECOUPLED_V6_SUMMARY_MANIFEST.json) · [复现脚本](experiments/decoupled_v6/README.md) · [L2](results/decoupled_v6/L2_OCCLUSION_VIABILITY_REPORT.md) · [L3 支配](results/decoupled_v6/L3_DOMINANCE_AND_PIED_REPORT.md) · [L3 活性](results/decoupled_v6/L3_MULTIBOTTLENECK_LIVENESS_REPORT.md) · [L3–L4](results/decoupled_v6/L3_L4_MESOTEFLOW_DEEPENING_REPORT.md) · [L4](results/decoupled_v6/L4_DECOUPLED_HETERO_DISPATCH_REPORT.md) · [L5](results/decoupled_v6/L5_CROSS_FIDELITY_ETA_AUDIT_REPORT.md) |
| **`v1.7.0 / v1.7.1`** · 参数化 F1/F2 `RF-MARS` 与 `W1–W5` 运筹×控制×RL 研究门（`rf_mars_v5`） | `test_rf_mars.py` **19/19** 通过；**W1** 定位铁路 `+0.72 pp` 根因（主次路 `70.80%` 通道重合、路口 `2→1` `+2.83 pp`，$p=0.041$）；**W2/W4**（`1,779` 轮零违规）证实 `PDG_Tarjan_DeadlockGuard` `+278.06` 次/h（$p=0.0273$）且百车 `0/10` 死锁（`100% ≤3 h`，全部消化设定 72 辆/日、通道并发峰值 52 台，P95 `0.18–0.21 ms`）；**W3**（`360` OOD，零碰撞/死锁/活锁，*存在派单饥饿*）将 Heavy 错配压降 `-77%`、配齐等待缩短 `-11.8 min`（DFL `48.12 min` vs OR `48.99 min`，$p=0.023$）；**W5**（`MAP-02 v3` `0.25 s` 双延迟）显示 `BVC` `0/30` 接触、`ORCA` `75/90`（`+57.5 pp` vs Shield，$p=0.0137$）、`MPC` 去遮挡 `0/10` 接触；`RL01`/`RL03`/`残差 RL` 如实裁决 `NO-GO`（*未标定 F1/F2 模型，非 F3 现场验收*） | [执行综述](results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md) · [平台规范](results/rf_mars_v5/RF_MARS_PLATFORM_SPEC.md) · [清单](results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json) · [复现脚本](experiments/rf_mars_v5/README.md) · [W1](results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md) · [W2](results/rf_mars_v5/W2_RF_MARS_STRESS_REPORT.md) · [W3](results/rf_mars_v5/W3_L4_HETERO_KITTING_REPORT.md) · [W4](results/rf_mars_v5/W4_L3_TRAFFIC_LIVENESS_REPORT.md) · [W5](results/rf_mars_v5/W5_L2_CONTROL_BENCHMARK_REPORT.md) |

### 冻结基础与历史研究线（`v1.5.0 – v1.6.0` 与 Track B）

| 研究 | 已报告结果 | 数据与报告 |
|---|---|---|
| 跨层 L3–L4 · `MesoTE-Flow` 未见盲测（`4001–4030`，`v1.6.0`） | 共 **9,780 局总运行回合**（`M1` `8,640` + `M2` `1,140`；`MesoTE_Flow_Full` 在 $\ge 25\text{ ms}$ 下零违例零超时）+ 对 4 项已证性质的 **3,030/3,030** 有限样本核验：离散准时率 `51.23%` 领先全部 10 个仓库适配对照（**+4.39 pp** vs `FlowBased_2025`、**+4.91 pp** vs `D_TPTS_2024`、**+8.32 pp** vs `DAD 适配版`、**+19.34 pp** vs `Anytime_PIBT_EDF`，Holm $p \le 4.36\times 10^{-7}$）；连续 K2 `64.17%`（*预设实用门槛未全部达成*）；铁路 `+0.72 pp` | [证据档案](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) · [定理证明](results/mesoteflow/THEORY_PROOFS_MESOTEFLOW.md) · [保真与原创性审计](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md) · [M1](results/mesoteflow/CONFIRM_MASTER_REPORT.md) · [M2](results/mesoteflow/M2_DAD_THETA_CONFIRM_REPORT.md) |
| Track A1 · `EA-CPSIPP` 配对盲测（`8001–8010`）与 `E1/E2` 补强（`8101–8110`，`v1.5.0`） | **1,560** 局连续物理盲测全程零检测碰撞：`H4b_FilteredExec` 由 `Orig_SIPP` `72.36%` 升至 `77.37%`（**+5.01 pp**，CI `[3.35, 6.79] pp`；百车 `8.26x` 实时，`P99=7.5 ms`）；**840 局新种子盲测**（`8101–8110`，`4,637,895` 帧离线重放 `ZeroCol=True`）稳健复现 **+5.04 pp** vs `Orig_SIPP`，击败连续 `PBS`（**+4.58 pp**）与 `PIBT-ADG`（**+2.13 pp**，拓扑聚类 CI 跨零）；`H4b_NoCone`（`79.06%`）将平均停滞时间近乎腰斩（`15.8 s` vs `28.8 s`）；纯离散网格由完整离散 `CPS-A*` 领先（`613.0 / 1201.8`） | [科学审计](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [技术档案](results/ea_cpsipp_closure/manuscript_technical_dossier.md) · [E1/E2 报告](results/ea_cpsipp_closure/e1_e2_addendum_report.md) · [汇总 JSON](results/ea_cpsipp_closure/e1_e2_summary.json) |
| Track A1 · Gazebo 11 ODE（`P0`）与原生 `RAWSimO.Core` RMFS（`P1`） | 5 场景 `15/15` 局 Gazebo ODE 闭环零接触（`SetLinearVel`/`SetAngularVel` 刚体速度驱动）；`42/42` 局 600s `RAWSimO.Core` RMFS 零碰撞（`Rust_EA_CPSIPP` 失败预约 `568.0` vs `Rust_Orig_SIPP` `641.7`，规划耗时较 `CBS` 快 `17.3 倍`，原生 `FAR` 为 `0.0619 s`） | [Gazebo 审计](results/ea_cpsipp_closure/gazebo_threeway_causal_audit.md) · [RMFS CSV](results/ea_cpsipp_closure/rawsimo_native_42_episodes.csv) · [RMFS 审计](results/ea_cpsipp_closure/rawsimo_native_variant_and_timing_audit.md) |
| Track B（`CoRe-Sched`）与基础兼容性审计 | 双盲测队列 `238/240` 完工（`99.2%`，P99 `18.55 / 22.62 ms`）、72 局消融、`36/36` 鲁棒胶囊护盾零碰撞、EdgeSpan `+7.00%` 归因与 `38/38` 多保真度审计 | [Cohort A](results/g3_fresh_blind_holdout.csv) · [Cohort B](results/g5_pristine_blind_holdout.csv) · [消融](results/g4_val72_repair_ablation.csv) · [安全](results/ramp_robust/robust_ramp_report.md) · [归因](results/foundation_audit/track_a_attribution.md) · [兼容性](results/foundation_audit/foundation_compatibility_report.md) |

<details>
<summary>展开各版本诚实科研边界、阴性发现与历史代表图</summary>

<p align="center">
  <img src="results/figures/fig1_core_sched_overview.png" alt="CoRe-Sched 闭环架构" width="96%" />
  <img src="results/figures/fig7_dual_cohort_and_ablation.png" alt="双盲测队列与消融结果" width="96%" />
</p>

- **`v1.7.0–v2.1.0`（`RF-MARS` 与分层研究栈）诚实边界**：
  - **L3 突发交接裕度（`v2.1.0`）**：回执自适应 `DETA_AdaptiveMargin`（`12.73%` 超时）虽优于 `Static_Margin_0`（`22.63%`），但落后于 `Static_Margin_3`（`0.00%`），原因在于事后回执只能修正后续授权，而突发扰动会直接穿透首个已承诺窗口；`DETA_Exact` 对 `TE_FCFS_Reservation` 仍保留真实的吞吐—公平权衡（`+175.78` 趟伴随 `+6.68 pp` 少数流删失）。
  - **L2 车头时距分离与对接闭环（`v2.1.0`）**：自适应滤波相对固定最坏 PSF 的压倒性优势（`1,620/1,620` vs `0/1,620`）成立条件为精确证明的循环车头时距带 `5.51565 < h ≤ 13.51565 s`；稀疏单干扰面板仍保持平手（`1,770/1,770`），且 `+30%` 超速与伪造时间戳重放会打破可达集包络。七阶段对接闭环（`99.58%`）属未标定单工位 F2 连续仿真，尚非 Gazebo ODE 或 F3 实车认证。
  - **L4 域内迁移与影子价格阴性结果（`v2.0.0–v2.1.0`）**：`v2.0.0` 中零样本未标定 L4 权重出现轻微负迁移（`−0.64` 辆/日）；`v2.1.0` 域内重训 `CA-SG-LADP` 已将其扭转为 `+19.04 pp`（`≤3 h`），但叠加 `MesoShadowPrice` 未带来额外增益（`−1.10 pp`，Holm $p=0.162$），且重车向整车齐套倾斜导致 Heavy 背景任务下降 `−3.99`/日。
  - **L5 动态切换阴性发现（`v2.1.0`）**：在线瓶颈切换（`P07-BAPC`）虽显著优于 `Static_000`（`+35.42 pp`）且预测表现超过先知持续性，但**并未超越常开强静态栈**（相对 `Static_L3_Only` `−1.958 pp`）或同执行杠杆 `Reactive_Only`（`−0.083 pp`，$p=0.883$），在已测需求模型下相对常开强静态配置的 CAPEX 节省为 `0.0`。
  - **F1/F2 与 F3 边界**：`MAP-02 v2`（`258×72 m`）属视频参考布局与参数化假设；急单比例、工序耗时波动与设备故障率在完成现场调研标定前均属仿真建模假设；实体 `SCOUT Mini` CAN 通信目前仅经 `vcan0`/台架测试。
- **Track A1（`EA-CPSIPP`）、`MesoTE-Flow` 与 Track B 诚实边界**：
  - `PartialCone` 局部修复经 `840` 局新盲测确认为 **`UNRESOLVED / 非核心引擎`**（`79.10%` vs `H4b_NoCone` `79.06%`，Holm $p=0.770$）；相对 `PIBT_ADG_Continuous` 的拓扑聚类 CI 跨零（`[-0.66, +4.92] pp`）；纯离散同步网格仍由完整离散 `CPS-A*` 领先；冻结 RL（`IDEA_A/D/E`）未达 `+3%` 确定性门槛；`exact_wait_dom=True` 严格限于静态边代价（`beta = 0`）。
  - `MesoTE-Flow` 连续 K2 未全部达成预设实用目标（`64.17% < 65%`、`+5.08 < +6 pp`、`+4.46 < +7.5 pp`）；零违例/零超时严格限定于 `MesoTE_Flow_Full` 在 $\ge 25\text{ ms}$ 预算下；`v1.6.0` 中 `DAD_Theta_2026` 属机制级适配（完整忠实版 `DAD-θ` 已在 `v1.8.0` 补齐）；`workshop_v1` `+0.72 pp` 小幅收益已在 `v1.7.0 W1` 归因为 `70.80%` 通道重合。
  - Track B 两局未完工盲测算例保留在原始数据中；外部文献基线均为领域适配实现。

</details>

### 当前研究与工程演进方向

在已验证的 **`v2.1.0`** 分层算法栈与仓库既有 **`MAP-02 v2`** 轮轴线工程资产（[`tools/wheelset_scene/`](tools/wheelset_scene/)）基础上，后续重点围绕三项核心融合工作推进：

- **高节拍、计划驱动的机器人集群内物流统一建模**：将铁路货车检修物流系统重新锚定为**计划预排 + 滚动时域优化（RHO）+ 保承诺局部修复**，聚焦有限缓存、共享工位竞争与设备—AGV 节拍协同，并将现有 18 工序实测驱动的 `WholeLineRuntime`（[`tools/wheelset_scene/whole_line_runtime.py`](tools/wheelset_scene/whole_line_runtime.py)）与 `RF-MARS` 分层调度、单时钟 L3–L2 多工位交接闭环及样本外分工序工位/车队容量配置深度融合。
- **双模式交互式监控与回放平台**：在现有本地 Web 控制台（[`web/`](web/)）基础上升级统一的调度演练、轨迹回放与瓶颈监测工作台，清晰隔离数据源状态（实时仿真 / 离线回放 / 延期实车 F3）。
- **分阶段实体硬件接入准备（`F3`）**：将实体 `SCOUT Mini` CAN/ROS 2 联调与铁路检修车间现场参数标定明确安排为最终硬件验证阶段（`F3`），与仿真算法验证严格分层。

## 快速开始

环境要求：Python 3.10+、Rust 工具链（运行独立 C++17 基准需 MinGW/GCC C++17）。ROS 2 Humble、Gazebo 11 与 .NET 6+ 用于相应可选桥接组件。

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
cargo build --release --manifest-path crates/Cargo.toml
cargo build --release --manifest-path crates/adaptive_traffic_core/Cargo.toml
python -m pip install -r requirements.txt
python -m pip install -e ".[dev,viz,web,rl]"
python -m amr_sched --tasks 50 --agvs 6 --layout workshop --planner rust_spacetime_astar
```

### 验证测试与 `v2.1.0` 复现

```bash
# 核心测试套件（含 RF-MARS、MesoTE-Flow、轮轴整线执行与 Web 控制台测试）
python -m pytest -q
python -m pytest -q Tests/test_rf_mars.py Tests/test_mesoteflow.py Tests/test_wheelset_whole_line.py Tests/test_web_console.py

# 原生 Rust 内核与数据清单校验
cargo test --manifest-path crates/Cargo.toml
cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml
python tools/data_manifest.py --check

# 可选 .NET RAWSimO 测试（面向 net6.0，Linux CI 或兼容宿主机运行时执行）
dotnet test Tests/RAWSimO.Live.Tests/RAWSimO.Live.Tests.csproj -c Release
dotnet test Tests/RAWSimO.Core.Tests/RAWSimO.Core.Tests.csproj -c Release
```

- **复现 `v2.1.0` 基准实验**：参阅 [experiments/system_evolution_v9/README.md](experiments/system_evolution_v9/README.md)（全部 5 个阶段支持同步双遍 SHA-256 复现校验）。历史版本基准位于 [`experiments/dual_track_v8/`](experiments/dual_track_v8/README.md)、[`experiments/confirmatory_v7/`](experiments/confirmatory_v7/README.md)、[`experiments/decoupled_v6/`](experiments/decoupled_v6/README.md) 与 [`experiments/rf_mars_v5/`](experiments/rf_mars_v5/README.md)。
- **启动本地 Web 监控台**：参阅 [web/README.md](web/README.md)。
- **盲测集纪律**：算法开发与调参严禁触碰历史已封存确认盲测集（`4001–4030`、`5001–5030`、`6001–6030`、`7001–7130`、`8001–8230`）。

## 仓库导览

| 路径 | 内容 |
|---|---|
| [`amr_sched/`](amr_sched/) · [`amr_sched/rf_mars/`](amr_sched/rf_mars/) · [`amr_sched/unified_runtime/`](amr_sched/unified_runtime/) · [`amr_sched/algorithms/`](amr_sched/algorithms/) · [`amr_sched/mesoteflow/`](amr_sched/mesoteflow/) · [`amr_sched/platform/`](amr_sched/platform/) | Python 模型、调度器、统一 `RF-MARS` 与 `WholeLine` 运行时、L2–L5 算法适配器与 CAPEX 分析、冻结 `MesoTE-Flow` 核心、规划适配器与资产注册表 |
| [`tools/wheelset_scene/`](tools/wheelset_scene/) | 视频参考版 `258×72 m` `MAP-02 v2` 轮轴线布局（`workshop_v2_layout.py`）、18 工序实测驱动 `WholeLineRuntime`、ROS 2/Gazebo `whole_line_process.py` 与对接/接收校验器 |
| [`crates/`](crates/) · [`crates/adaptive_traffic_core/`](crates/adaptive_traffic_core/) | Rust 原生时空预约核心、时变拥堵搜索及连续扫掠物理内核 |
| [`experiments/`](experiments/) | 独立可复现基准套件（`system_evolution_v9`、`dual_track_v8`、`confirmatory_v7`、`decoupled_v6`、`rf_mars_v5`、`ea_cpsipp_closure` 等） |
| [`results/`](results/) | 实验 CSV/JSON 账本、SHA-256 清单、专项审计报告与论文图 |
| [`scenes/`](scenes/) · [`simulation/`](simulation/) | 车间场景定义及 Gazebo 仿真资产 |
| [`tools/`](tools/) · [`tools/rawsimo_native_backend/`](tools/rawsimo_native_backend/) · [`interop/`](interop/) | 外部桥接、清单校验（`data_manifest.py`）与原生 `RAWSimO.Core` TCP PathFinder 后端 |
| [`RAWSimO.Core/`](RAWSimO.Core/) · [`RAWSimO.Live/`](RAWSimO.Live/) · [`RAWSimO.Visualization/`](RAWSimO.Visualization/) | C# 原生 RMFS 核心仿真、实时通信与 WPF 可视化控制台 |
| [`web/`](web/) · [`Tests/`](Tests/) | 统一 FastAPI/WS 后端（`web/server.py`）、React + TypeScript + Vite + Tailwind 浅色工程监控台（`web/frontend/` → `web/static/`）与 Python / C# 自动化测试套件 |

## 发展路线

- [x] 共享工业模型与原生 Rust 时空规划内核
- [x] Track B 历史盲测（`CoRe-Sched`）、机制消融与双保真度兼容性审计
- [x] `EA-CPSIPP` 时变搜索盲测（`8001–8110`）、Gazebo 11 ODE 与 `RAWSimO.Core` 验证（`v1.5.0`，已冻结）
- [x] 跨层 L3–L4 `MesoTE-Flow` 定理数值核验（`3,030/3,030`）与未见盲测确认（`4001–4030` 共 `9,780` 局）（`v1.6.0`）
- [x] 参数化四线 `RF-MARS` F1/F2 基准与 `W1–W5` 运筹×控制×RL 研究门（`v1.7.0 / v1.7.1`）
- [x] 解耦独立层 L2 / L3 / L4 基准、形式化证明（`v1.8.0`）与 30 种子确认实验（`v1.9.0`）
- [x] `DETA`/`LEBA` 有界等待证明（`87,420` 次审计）、`SG-LADP` 全新盲测（`6001..6030`）与 `RF-MARS` $2^3$ 三层传导（`v2.0.0`）
- [x] `DETA` 全新盲测确认（`8001..8030`）、L2 车头时距分离定理与七阶段对接闭环（`99.58%`）、L4 域内 `CA-SG-LADP` 迁移（`+19.04 pp`）及 L5 瓶颈预测与联合 CAPEX 选型（`v2.1.0`）
- [x] 深度融合视频参考版 `MAP-02 v2` 轮轴整线执行机（`WholeLineRuntime`）与 `RF-MARS` 四线调度、序列号/互换池齐套托管及七阶段收货回执链、受护 1–200 车队、L2–L5 算法注册表（诚实披露原生探测与 `python_fallback` provenance）及只读 CAPEX 对比（`v2.2.0`）
- [x] 升级浅色工程风 React 19 + TypeScript + Vite + Tailwind 中英双语监控与回放工作台（`web/frontend/` → `web/static/`），显式隔离数据源状态（`SIMULATION_LIVE` / `OFFLINE_REPLAY` / `PHYSICAL_F3_DEFERRED`）（`v2.2.0`）
- [x] 完成 `v2.2.1` 全链路可信度门控 `G0–G5`：严格 B7 正式资产晋升（`verify_benchmark_assets.py --strict`）、`G1–G6` 净空与双向 `FOLLOW`/`PATH_LOCK` 校核（`six_graph_validator.py`）、诚实算法等价分级与标定权重接入、`WS-W{w}` 端到端物料因果闭环、在线故障注入与 SHA-256 审计包导出，及 10 种子百车 `railway03_slp` 联合验收（`v2.2.1`）
- [ ] 推进实体 `SCOUT Mini` CAN/ROS 2 整车部署与铁路检修车间现场参数标定（`F3`）

## 文档与许可证

[架构说明](docs/architecture/ARCHITECTURE.md) · [协议规范](PROTOCOLS.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [RAWSim-O 上游说明](README-RAWSimO.md)

原创代码采用 [GPL-3.0](LICENSE) 许可证。RAWSim-O 上游组件保留原许可证，详见 [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt)。CPS-A* 研究参考原始 [CPSAStar-TRC](https://github.com/pengguo-hub/CPSAStar-TRC) 工作；未授权第三方预印本参考目录不纳入公开分发。

本项目为科研软件，并非经过工业安全认证的控制系统。所有安全性、实时性与产能结果均受对应实验协议约束。
