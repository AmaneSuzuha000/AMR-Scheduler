<div align="center">

# AMR-Scheduler

**面向工业人工智能、多机器人协同与智能运筹优化的多保真度科研平台**

*从生产决策、时空规划，到连续物理执行。*

[![CI](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg)](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-Native%20Core-DEA584?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![ROS 2](https://img.shields.io/badge/ROS_2-Humble-22314E?logo=ros&logoColor=white)](https://docs.ros.org/en/humble/)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

[English](README.md) · **简体中文**

[研究主线](#研究主线) · [平台架构](#平台架构) · [实验证据](#实验证据) · [快速开始](#快速开始)

</div>

---

## 项目概述

AMR-Scheduler 是面向自主移动机器人（AMR）、工业内物流与生产—运输联合优化的长期科研基础设施。平台并不绑定某一个算法，而是通过共享工业模型、时空预约内核、学习环境、执行后端和实验协议，支撑多个独立科学问题的研究。

核心目标是连接**运筹优化、机器学习与物理可执行的多机器人决策**，支持快速抽象实验与更高保真度的执行研究，同时关注安全性、系统活性、解质量、实时性及可复现性。

<p align="center">
  <img src="results/figures/animation.gif" alt="车间多机器人仿真" width="92%" />
</p>
<p align="center"><sub>现有车间仿真可视化，非真实机器人车队录像。</sub></p>

| **24+** 项注册策略 | **6** 项 `amr_sched.platform` 契约 | **Track A1 / A2 / B** 模块化栈 |
| :---: | :---: | :---: |
| 共享算法与资产注册表 | 跨研究线验证资产 | 交通规划、RL 协调与生产物流 |


## 研究主线

| | Track A1 · `EA-CPSIPP`（成果冻结确认） | Track A2 · 学习驱动物理协调 | Track B · 生产物流联合调度 |
|---|---|---|---|
| **科学问题** | 面向执行不确定性的时变拥堵安全区间搜索与持续性执行反馈 | 多瓶颈流量控制、预测势场与学习驱动的物理运动协调 | 执行承诺约束下的生产资源—多 AMR 在线联合重调度 |
| **决策层次** | L2–L3，包含 L1 执行接口 | L2–L3 交通协调与物理避障 | L4–L5 |
| **仓库已有方法** | `EA-CPSIPP`、`CPS-A*`、`SIPP`、`Physical PDG`、`PartialCone`、`R1_Robust` | SMDP 瓶颈控制、预测势场、联合 PDG 修复、安全物理 RL | `CoRe-Sched`、`CVCR-IR`、`AHG-RL`、`V19`、`V20.1 / PDG 2.0` |
| **状态** | 独立盲测已冻结（`v1.5.0`），进入论文整理阶段 | 当前科研深入重点 | 历史基线冻结保留，支持复现 |

`CoRe-Sched` 是 Track B 的冻结成果，`EA-CPSIPP` 是 Track A1 的冻结确定性成果，二者均不等同于整个平台。生产决策与物理交通之间的跨层融合仍是长期研究目标，目前各研究线维持各自的验证边界。

## 平台架构

```mermaid
flowchart TB
    subgraph L["工业决策架构"]
        direction TB
        L6["L6 · 生产计划 / MRP（扩展层）"]
        L5["L5 · 生产与资源调度"]
        L4["L4 · 在线运输任务调度"]
        L3["L3 · 时空路径规划与交通协调"]
        L2["L2 · 连续运动与物理避障"]
        L1["L1 · 感知、控制与执行接口"]
        L6 <--> L5 <--> L4 <--> L3 <--> L2 <--> L1
    end
    subgraph F["共享科研基础设施"]
        direction LR
        S["工业场景<br/>任务与资源"]
        R["Python / Rust<br/>预约与搜索"]
        M["学习实验室<br/>RL · DFL · 反事实"]
        E["评价与审计<br/>指标 · 消融 · 盲测"]
    end
    F <--> L
    L1 <--> B["离散仿真 · Rust 连续物理<br/>RAWSimO.Core · Gazebo 11 ODE · ROS 2"]
    classDef active fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e;
    classDef historical fill:#ede9fe,stroke:#6d28d9,color:#4c1d95;
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#1e293b;
    class L2,L3 active;
    class L4,L5 historical;
    class L1,L6,S,R,M,E,B neutral;
```

上图为概念架构，并非宣称所有层已整合为商业级稳定控制器。外部桥接（`RAWSimO.Core` TCP、Gazebo 11 ODE 插件与 `RAWSimO.Live` WPF）面向科研验证，尚非稳定公共 SDK。

### 共享科研能力

| 基础设施 | 当前覆盖范围 |
|---|---|
| 工业问题建模 | 车间拓扑、`RAWSimO.Core` 货到人履约（RMFS）、运输任务、生产工序、工位与班组 |
| 规划与运筹优化 | Python/Rust 时空搜索、时变 SIPP（`adaptive_traffic_core`）、拥堵引导、区间预约与增量评估 |
| 学习实验室 | 图学习、SMDP/PPO/DDQN 强化学习、上下文 Bandit、面向决策学习、反事实实验 |
| 多保真度执行 | 离散仿真、Rust 连续扫掠物理世界、原生 `RAWSimO.Core` RMFS 后端、Gazebo 11 ODE 与 ROS 2 |
| 实验证据与验证 | 独立审计、执行承诺检查、消融、盲测封存、清单与 CI |
| 可视化 | Matplotlib、轨迹回放、支持实时操控与 CSV 导出的 Web 控制台（`web/`）及 `RAWSimO.Visualization` WPF 控制台（`8770`） |

<p align="center">
  <img src="results/figures/gazebo_overview.png" alt="Gazebo 车间模型" width="48%" />
  <img src="results/figures/layout.png" alt="车间规划拓扑" width="48%" />
</p>
<p align="center"><sub>仓库现有 Gazebo 车间模型及其规划拓扑。</sub></p>

## 实验证据

以下为仓库已有代表性研究证据。各项结果对应独立实验协议，不能跨研究线直接排名。

| 研究 | 已报告结果 | 数据与报告 |
|---|---|---|
| Track B · CoRe-Sched 双盲测队列 | 238/240 局完工（99.2%）；两队列汇总 P99 分别为 18.55 / 22.62 ms | [Cohort A](results/g3_fresh_blind_holdout.csv) · [Cohort B](results/g5_pristine_blind_holdout.csv) |
| Track B · 机制归因 | 72 局消融与触发器 × 求解器对照 | [消融数据](results/g4_val72_repair_ablation.csv) |
| Track A · 鲁棒胶囊护盾 | 36/36 局已观察确认实验未检测到碰撞 | [安全报告](results/ramp_robust/robust_ramp_report.md) |
| Track A · EdgeSpan / ETA 归因 | EdgeSpan 对照中报告完单提升 7.00%；ETA 阈值校准减少无效重规划 | [归因报告](results/foundation_audit/track_a_attribution.md) |
| 跨研究线 · 多保真度审计 | 38/38 局连续端重放未检测到碰撞；揭示抽象与连续执行间的策略排序反转 | [兼容性报告](results/foundation_audit/foundation_compatibility_report.md) |
| Track A1 · `EA-CPSIPP` 配对盲测（`8001–8010`） | 120 组配对条件 × 13 臂共 1,560 局连续物理全程零检测碰撞：`H4b_FilteredExec` 等权完工率由 `Orig_SIPP` `72.36%` 升至 `77.37%`（绝对 **+5.01 pp** / 相对 **+6.92%**，CI `[3.35, 6.79] pp`）；百车 `8.26x` 实时（`P99=7.5 ms`）；78 局离散零冲突 | [科学审计](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [技术档案](results/ea_cpsipp_closure/manuscript_technical_dossier.md) |
| Track A1 · `EA-CPSIPP` `E1/E2` 补强盲测（`8101–8110`） | **840 局新种子留出盲测**（`8101–8110`，加 240 局开发集共 1,080 局审计 / 4,637,895 帧离线重放 `ZeroCol=True`）：`H4b_FilteredExec`（`79.10%`）稳健复现相对 `Orig_SIPP` **+5.04 pp**，击败连续 `PBS`（**+4.58 pp**）与 `PIBT-ADG`（**+2.13 pp**，拓扑聚类 CI 跨零）；`H4b_NoCone`（`79.06%`）将平均停滞时间近乎腰斩（`15.8 s` vs `28.8 s`）；30 局纯离散参考（`ZeroConf=True`）证实完整离散 `CPS-A*` 领先同步网格（`613.0 / 1201.8`） | [E1/E2 报告](results/ea_cpsipp_closure/e1_e2_addendum_report.md) · [汇总 JSON](results/ea_cpsipp_closure/e1_e2_summary.json) |
| Track A1 · Gazebo 11 ODE + WPF（`P0`） | 5 场景 15 局 ODE 闭环零接触（通过 `SetLinearVel`/`SetAngularVel` 刚体速度接口驱动） | [因果审计](results/ea_cpsipp_closure/gazebo_threeway_causal_audit.md) |
| Track A1 · 原生 `RAWSimO.Core` RMFS（`P1`） | 42 局 `600 s` 仓储拣选零碰撞；同桥接下 `Rust_EA_CPSIPP` 失败预约低于 `Rust_Orig_SIPP`（`568.0` vs `641.7`）且规划耗时较 `CBS` 快 `17.3 倍`，但双工作站吞吐受限下原生 C# `FAR` 耗时仍更低（`0.0619 s`） | [RMFS CSV](results/ea_cpsipp_closure/rawsimo_native_42_episodes.csv) · [审计报告](results/ea_cpsipp_closure/rawsimo_native_variant_and_timing_audit.md) |
| 跨层 L3–L4 · `MesoTE-Flow` 未见盲测（`4001–4030`） | 跨多臂/消融/预算共 **9,780 局总运行回合**（`M1` `8,640` + `M2` `1,140`；`MesoTE_Flow_Full` 在 $\ge 25\text{ ms}$ 下零违例零超时）+ 对 4 项已证性质的 **3,030/3,030** 有限样本数值核验：离散 5 工况准时率 `51.23%` 领先全部 10 个仓库适配对照（相对 `FlowBased_2025` **+4.39 pp**、`D_TPTS_2024` **+4.91 pp**、`DAD 机制适配版` **+8.32 pp**、`Anytime_PIBT_EDF` **+19.34 pp**，Holm $p \le 4.36\times 10^{-7}$）；连续 K2 `64.17%`（**+5.08 pp** vs `FlowBased`、**+8.42 pp** vs `DAD 适配版`、**+5.50 pp** vs `PIBT`，*预设实用门槛未全部达成*）；铁路 `+0.72 pp`；全部 3 项 Drop-One 消融显著 | [证据档案](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) · [定理证明](results/mesoteflow/THEORY_PROOFS_MESOTEFLOW.md) · [保真与原创性审计](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md) · [M1 报告](results/mesoteflow/CONFIRM_MASTER_REPORT.md) · [M2 报告](results/mesoteflow/M2_DAD_THETA_CONFIRM_REPORT.md) |
| 参数化 F1/F2 · `RF-MARS` 基准与 `W1–W5` 运筹×控制×RL 研究门（`v1.7.0` / `v1.7.1`） | `test_rf_mars.py` **19/19** 通过；**W1** 定位铁路 `+0.72 pp` 根因（主次路 `70.80%` 通道重合、路口 `2→1` 少损 `2.83 pp`，$p=0.041$）；**W2/W4**（`1,779` 轮零违规）证实 `PDG_Tarjan_DeadlockGuard` 提速 `+278.06 次/h`（$p=0.0273$）且百车 `0/10` 死锁（`100% ≤3 h`，全部消化设定 72 辆/日、通道并发峰值 52 台，P95 `0.18–0.21 ms`）；**W3**（`360` OOD，零碰撞/死锁/活锁，*仍存在派单饥饿*）将 Heavy 错配压降 `-77%`、配齐等待缩短 `-11.8 min`（DFL `48.12 min` 优于 OR `48.99 min`，$p=0.023$）；**W5**（`MAP-02 v3` `0.25 s` 双延迟，*统一异构模型适配版*）显示 `BVC` 唯一 `0/30` 接触、`ORCA` 完成 `75/90`（`+57.5 pp` vs Shield，$p=0.0137$）、`MPC` 去遮挡后路口 `0/10` 接触；`RL01`/`RL03`/`残差 RL` 如实裁决 `NO-GO`（*未标定 F1/F2 模型，非 F3 现场验收*） | [执行综述](results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md) · [平台规范](results/rf_mars_v5/RF_MARS_PLATFORM_SPEC.md) · [核验清单](results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json) · [公开复现入口（W2–W5）](experiments/rf_mars_v5/README.md) · [W1](results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md) · [W2](results/rf_mars_v5/W2_RF_MARS_STRESS_REPORT.md) · [W3](results/rf_mars_v5/W3_L4_HETERO_KITTING_REPORT.md) · [W4](results/rf_mars_v5/W4_L3_TRAFFIC_LIVENESS_REPORT.md) · [W5](results/rf_mars_v5/W5_L2_CONTROL_BENCHMARK_REPORT.md) |
| 解耦独立层 L2 / L3 / L4 基准与形式化证明（`v1.8.0`） | **L3 时变支配（`3,001/3,001` 核验）**与 `2,160` 轮 C++17 `PIE-D` 对照；**L3–L4 `MesoTE-Flow`** 紧阶跃/指派扰动界（`3,650/3,650`）、反事实排队 Spearman `0.861`、忠实 `DAD-θ`、5 精确 MILP 与 VDA 5050 v2.1.0 映射；**L4 独立解耦（`5,520` OOD）** `NNVFA` 精确 MILP 间隙 `4.25%`、稀缺价格降错配 `-8.36 pp`（$p=0.039$）、Fork-Join Jensen 间隙 `29.24 s`、`N=300` P95 `63–89 ms`；**L3 回溢与活性（`1,200` 轮）** SMDP 超 `MaxPressure` `+11.10` 趟（$p=0.018$）、同预算 `K=5` `RL-RH-PP`、证明饥饿上界 $A+18J+17$（`90/90` 零锁）；**L2 遮挡可行控制（`1,100` 轮）** `OccReach_BackupCBF_Filter` 实现 **`0/240` 名义接触与 `144/150`（`96.0%`）OOD 完成**（`Hybrid` P95 `0.0171 ms`，如实披露静默丢帧与 `GCBF+` 代理边界）；**L5 跨保真（`2,490` 计划）** `ExecutionAware_Meso_ETA` 将迟期秩相关从 `-0.025` 升至 `+0.976`（$p=2.55\times 10^{-11}$） | [核验清单](results/decoupled_v6/DECOUPLED_V6_SUMMARY_MANIFEST.json) · [复现入口](experiments/decoupled_v6/README.md) · [L2](results/decoupled_v6/L2_OCCLUSION_VIABILITY_REPORT.md) · [L3 支配](results/decoupled_v6/L3_DOMINANCE_AND_PIED_REPORT.md) · [L3 活性](results/decoupled_v6/L3_MULTIBOTTLENECK_LIVENESS_REPORT.md) · [L3–L4 理论](results/decoupled_v6/L3_L4_MESOTEFLOW_DEEPENING_REPORT.md) · [L4](results/decoupled_v6/L4_DECOUPLED_HETERO_DISPATCH_REPORT.md) · [L5 审计](results/decoupled_v6/L5_CROSS_FIDELITY_ETA_AUDIT_REPORT.md) |
| 30 种子确认性 L2 / L3 / L4 基准与条件证明（`v1.9.0`） | **L3 活性—容量前沿（`4,050` 轮 OOD、`134 万`次校验、`0` 锁/越界）** 证明 $W\le A+14J_z+26$ 且 **4/4** 主假设过 Holm（$p\le 1.30\times 10^{-8}$）：`LocalZone`（`+88.23` 趟，回收 `67.3%`）与 `Temporal LiveMaxFlow`（`+133.50` 趟、少数流删失 `−10.38 pp`、等待 `−36.42` 槽、P95 `0.0015 ms`；独立 5 初始化反溢流 `SMDP` 胜 `MaxPressure` `+5.37` 但负于在线 `CMA-ES` `−2.61`，$p=0.021$）；**L2 掉帧安全备份滤波（`2,450` 轮、`200/200` 代数起点零调整）** 在丢包与未标记冻结帧双面板均 **`0/30` 接触、`120/120` 完工**（旧 `v1.8` 各 `25/30` 接触；**H3 `−83.33 pp`**，$p=1.19\times 10^{-7}$；**H2 对有限模板 `05-OCCMPC` `+36.60 pp`**，$p=1.12\times 10^{-8}$；**H1** 对裸 `ORCA` 未确认 $p=0.109$；明示 `+30%` 超速与伪造时间戳证伪边界）；**L4 稀缺约束 NNVFA（`13,140` 轮 × 5 初始化）** 胜 `LVFA`（**`+0.387` 套 / `−6.64 s`**，Holm $p\le 9.4\times 10^{-4}$）并将 Heavy 错配压至 `6.52%`，但**未确认胜 `Analytical_OR`**（$p=0.105$），`2×2×2` 析因揭示结构先验 + 线性 TD（`11.84` 套）居优（`20` 精确 MILP 参考 `0%` gap）；**L3 执行器粒度诊断（`480` 轮、`0` 碰撞）** 显示粒度对 `NoCone − Orig` 主效应未证实（`+0.608 pp`，Holm $p=1$） | [清单](results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [复现脚本](experiments/confirmatory_v7/README.md) · [L3 帕累托](results/confirmatory_v7/L3_LIVENESS_CAPACITY_PARETO_REPORT.md) · [L2 掉帧安全](results/confirmatory_v7/L2_DROPOUT_SAFE_BACKUP_REPORT.md) · [L4 确认实验](results/confirmatory_v7/L4_SCARCITY_NNVFA_CONFIRMATORY_REPORT.md) · [L3 粒度诊断](results/confirmatory_v7/L3_EXECUTOR_GRANULARITY_DIAGNOSTIC_REPORT.md) |
| 双轨算法深化与 `RF-MARS` 统一三层 $2^3$ 系统传导（`v2.0.0`） | **L3 有界等待（`DETA_Exact`/`DETA_Greedy`/`LEBA`）** 联合指标胜 `GlobalDrain`、`Banker_Aging`、`RAS_ZoneBuffer`（对 `TE_FCFS` 多 `+174.9` 趟但删失高 `8.51 pp`），证明三区 $W\le A+19J_S+36$（`87,420` 次观测 0 违例）且 `Z=12,15` 贪心 P99 仅 `0.00380 ms`；**L2 分支分化 `05-OCCMPC`（`8,450` 轮/遍）** 验证场景 5 真实分化（`495/555` OOD tick），过 H1（`0/30` vs `25/30`）与 H2（`+15.11 pp`），披露 H3（`Naive_Inflated_PSF` 各 `1,620/1,620` 零违例）与证伪边界；**L4 `SG-LADP` 全新盲测（`6001..6030`，5 初始化）** **4/4 全过 Holm**：胜 `Analytical_OR` **`+0.607` 套 / `−10.62 s`**（$p\le 9.2\times 10^{-6}$）及 `ScarcityConstrained_NNVFA` **`+0.461` 套 / `−9.58 s`**（$p=2.6\times 10^{-7}$），完成原子 Drop-One 归因；**`RF-MARS` $2^3$ 端到端传导（`160` 轮 24h）** 标定 `3` 槽（`9 s`）L3–L2 交接裕度（越窗归零），高压点整车 **`68.50→96.00` 辆/日**（`≤3h` `12.3%→100%`，L3 主效应 `+27.99` 辆/日），并量化 L4 零样本、L2 固定预留与 `0.75×` 慢工位（收益衰减 `66.5%`）下的非传导边界 | [清单](results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json) · [复现脚本](experiments/dual_track_v8/README.md) · [L3 外部基线与多跳](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [L2 分支 CMPC](results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md) · [L4 `6001..6030`](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [`RF-MARS` $2^3$ 系统](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) |
| 多层系统演进：车头时距分离、L4 域内迁移、连续对接闭环与瓶颈 CAPEX 选型（`v2.1.0`） | **L3 全新 `8001..8030` 与突发裕度（`2,010` 轮/遍）** 复核 `DETA_Exact` 联合胜出 `GlobalDrain`/`Banker_Aging`/`RAS`（6 臂分表 `H=2,3` 均 0 违例 0 锁死；保留 `TE_FCFS` 权衡），揭示突发扰动下回执自适应 `DETA_AdaptiveMargin`（`12.73%` 超时）优于 `Static_0`（`22.63%`）但落后 `Static_3`（`0.00%`）；**L2 车头时距分离（`6001..6030`，`10,650` 轮/遍）** 证明精确分离带 `5.51565 < h ≤ 13.51565 s`（Theorem 2）并 **4/4 全过 Holm**：自适应 **`1,620/1,620`（0 接触）** vs 固定最坏 PSF **`0/1,620`**（受限均时 `−66.60 s`，$p=7.45\times 10^{-9}$；保留原稀疏平手与双证伪）；**L4 域内 `CA-SG-LADP`（`8101..8130`，5 初始化）** 扭转零样本负迁移（**3/4 Holm**：`100.90→106.04` 辆/日、`≤3h` `70.0%→89.1%`、总背景 `+6.42`/日；如实证伪走廊影子价叠加项 `−1.10 pp`，$p=0.162$）；**L2 七阶段连续对接闭环（`7101..7130`，`38,880` 次转运/遍）** **4/4 全过 Holm**（`AdaptiveServo_Dock` **`99.58%`** vs `59.16%`/`39.29%`、P95 `−37.20 s`、`25,664` 份回执全过 `tools/wheelset_scene/` 原校验器、`12/12` 故障全拒、0 接触，未标定 F2）；**L5 四态瓶颈预测与联合 CAPEX（`8201..8230`，`12,470` 天/遍）** 超越先知持续性（`0.317/0.325` Macro-F1，提前命中 `169/157` 次切换）与 `Static_000`（`+7.90` 辆/日、`+35.42 pp`），给出三档最优配置 `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)`（`Static_000` 全不可行），并如实报告**相对常开强静态栈与 `Reactive_Only` 无净增益**（`−0.083 pp`，$p=0.883$；相对 CAPEX 节省 `0.0`） | [清单](results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json) · [复现脚本](experiments/system_evolution_v9/README.md) · [L3 新盲测与突发](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) · [L2 时距分离与定理](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [L4 车间迁移](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) · [L2 对接闭环](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) · [L5 瓶颈与 CAPEX](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) |

<details>
<summary>展开 Track A1、MesoTE-Flow 与 Track B 诚实科研边界及代表性架构图</summary>

<p align="center">
  <img src="results/figures/fig1_core_sched_overview.png" alt="CoRe-Sched 闭环架构" width="96%" />
  <img src="results/figures/fig7_dual_cohort_and_ablation.png" alt="双盲测队列与消融结果" width="96%" />
</p>

- **Track B 说明**：两局未完工盲测算例保留在原始数据中，CoRe-Sched 并非所有成本指标均第一，文献基线采用领域适配实现。
- **Track A1 诚实科研边界**：
  - `PartialCone` 局部修复经 `840` 局新留出盲测（`8101–8110`）确认为 **`UNRESOLVED / 非核心引擎`**：`H4b_FilteredExec`（`79.10%`，平均停滞 `28.8 s`）与 `H4b_NoCone`（`79.06%`，平均停滞 `15.8 s`）池化仅差 `+0.04 pp`（Holm $p=0.770$），门控版 `H4c_GatedCone` 未通过预注册门槛；可复现的核心增益来自时变拥堵 SIPP + 滤波执行反馈（`H4b_NoCone`）。
  - 相对 `PIBT_ADG_Continuous`（`+2.13 pp`）的按拓扑聚类 95% CI 跨零（`[-0.66, +4.92] pp`），跨新拓扑泛化证据仍待补强。
  - 在纯同步离散网格参考（`8101–8105`，每图 5 种子）中，**完整离散 `CPS-A*`**（`613.0 / 1201.8`）领先离散 SIPP 与 `EA-CPSIPP`；`EA-CPSIPP` 的已证实优势域明确位于 **L2–L3 连续物理执行与不确定性环境**。
  - `exact_wait_dom=True` 支配性仅在静态边代价（`beta = 0`）成立；受限于 `pareto_labels` 与 `deadline_us`，实际求解器属 **有界标签 Anytime 启发式搜索**，**不宣称形式化 $\varepsilon$-近似上界**。
  - 冻结 RL（`IDEA_A` / `IDEA_D` / `IDEA_E`）均保持 `ZeroCol=True`，但相对最强确定性规则为 `-4.57%` 至 `-0.01%`（未达预注册 `+3%` 门槛）；Gazebo 5 场景中 `IDEA_E_PPO` 100% 输出 `NominalGo`，物理减速均由 `AdaptiveTrafficShield` 完成。
  - 历史 `U5 -0.0087 m` 仍处于 `UNREPRODUCED_IN_114_PHS_SWEEP`；`C1_CPSAStar_L1T1` 为连续扫掠护盾受限版本，不能直接等同导师原论文完整离散配置；真实 `SCOUT Mini` CAN 仅经 `vcan0`/台架测试，未进行工厂实车部署。
- **`MesoTE-Flow` 诚实科研边界**：
  - **连续 K2 预设实用目标未全部达成**：统计显著改善成立，但三项预设工程目标均略未达标（`64.17% < 65%`、相对 `FlowBased` `+5.08 pp < +6 pp`、相对 `D-TPTS` `+4.46 pp < +7.5 pp`）。
  - **零违例/零超时的严格限定范围**：仅针对 `MesoTE_Flow_Full` 在 $\ge 25\text{ ms}$ 预算下的实测记录（不等同硬实时 WCET 证明）；对照 `D_TPTS_2024` 出现 1 例协议违例（Map B 种子 `4014` K2），纯 Python `MesoTE_Flow_Full` 在 `5 ms`（`733` 次）与 `10 ms`（`41` 次）存在超时。
  - **交期准时率 vs 原始吞吐/亚毫秒延迟权衡**：`Anytime_PIBT_EDF` 延迟极低（离散 `0.111 ms` / 连续 `0.155 ms` P95）且不计交期的总完成率略高（离散 `78.84%` vs `76.32%`；K2 `84.04%` vs `77.25%`），但交期准时率大幅落后（`-19.34 pp` / `-5.50 pp`）。
  - **`DAD_Theta_2026` 原文全文审计定论**：逐公式对照 `10.3390/systems14050494` 证实其属 **机制级部分适配**（`DAD-inspired`），非原文忠实复现（[审计详情](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md)）；全部外部方法成绩均为仓库实现/适配版成绩。
  - **负面发现与铁路车间小幅收益**：延迟承诺（`R2`, `-0.083 pp` 零效应）与 `25 ms` 在线三向储位（`R4`, `-6.154 pp`）已如实排除；铁路车间 `workshop_v1` 仅 `+0.72 pp` 增益正在开展机理归因。

</details>

### 当前研究前沿

在冻结 **Track A1（`EA-CPSIPP`）** 与独立盲测确认 **L3–L4（`MesoTE-Flow`）** 核心包（`amr_sched/mesoteflow/`）的基础上，当前科研纵向聚焦 **L2–L4**，围绕互补方向纵深推进：
- **Track A2（学习驱动物理协调，L2–L3）**：多瓶颈交通流准入与批次控制（`A2-01`）、学习驱动的未来拥堵预测势场（`A2-02`）、基于物理 PDG 的联合交通恢复（`A2-03`）及面向 `MPC`/`CBF-QP` 强确定性标杆的多车交互运动协调（`A2-04`），依托 Rust 连续物理、原生 `RAWSimO.Core` 与 Gazebo 开展长时域实验。
- **跨层预算约束持续取送货（`MesoTE-Flow`，L3–L4 — `v1.6.0` 已完成独立盲测确认）**：统一中观双偏置时间分桶凸影子价格、多走廊分流与 VDA 5050 `Base`/`Horizon` 制动感知滞回（[核心实现](amr_sched/mesoteflow/) · [完整证据档案](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md)）；后续探索 `<10 ms` Rust 加速及独立 L4 智能在线组合优化。

## 快速开始

环境：Python 3.10+、Rust 工具链。ROS 2、Gazebo、.NET 6+ 用于相应的可选集成组件。

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
cargo build --release --manifest-path crates/Cargo.toml
cargo build --release --manifest-path crates/adaptive_traffic_core/Cargo.toml
python -m pip install -r requirements.txt
python -m pip install -e ".[dev,viz,web,rl]"
python -m amr_sched --tasks 50 --agvs 6 --layout workshop --planner rust_spacetime_astar
```

### 验证测试

```bash
python -m pytest -q
cargo test --manifest-path crates/Cargo.toml
cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml
dotnet test Tests/RAWSimO.Live.Tests/RAWSimO.Live.Tests.csproj -c Release
dotnet test Tests/RAWSimO.Core.Tests/RAWSimO.Core.Tests.csproj -c Release
python tools/data_manifest.py --check
```

`.NET` 测试面向 `net6.0`（Linux CI 直接运行；本地若仅安装新版 SDK 且缺少 `net6.0` 共享运行时，可通过对应宿主机宿主工具校验）。研究 Track A2 时严禁修改或调参历史已揭盲集（`8001–8010`）。

## 仓库导览

| 路径 | 内容 |
|---|---|
| [`amr_sched/`](amr_sched/) · [`amr_sched/mesoteflow/`](amr_sched/mesoteflow/) · [`amr_sched/rf_mars/`](amr_sched/rf_mars/) · [`amr_sched/platform/`](amr_sched/platform/) | Python 模型、调度器、冻结 `MesoTE-Flow` 核心、参数化 `RF-MARS` F1 基准、规划适配器与资产注册表 |
| [`crates/`](crates/) · [`crates/adaptive_traffic_core/`](crates/adaptive_traffic_core/) | Rust 原生时空预约核心、时变拥堵搜索及连续扫掠物理内核 |
| [`experiments/`](experiments/) | 各研究专项实验、训练与审计（`ea_cpsipp_closure`、`foundation_audit` 等） |
| [`results/`](results/) | 实验数据、科学审计报告、技术档案与论文图 |
| [`scenes/`](scenes/) · [`simulation/`](simulation/) | 场景及仿真资产 |
| [`tools/`](tools/) · [`tools/rawsimo_native_backend/`](tools/rawsimo_native_backend/) · [`interop/`](interop/) | 外部桥接、验证与原生 `RAWSimO.Core` TCP PathFinder 后端 |
| [`RAWSimO.Core/`](RAWSimO.Core/) · [`RAWSimO.Live/`](RAWSimO.Live/) · [`RAWSimO.Visualization/`](RAWSimO.Visualization/) | C# 原生 RMFS 核心仿真、实时通信与 WPF 可视化控制台 |
| [`web/`](web/) · [`Tests/`](Tests/) | 监控及自动化测试 |

## 发展路线

- [x] 共享工业模型与原生时空规划内核
- [x] Track B 历史盲测与机制消融
- [x] 初步双保真度兼容性审计及物理安全实验
- [x] `EA-CPSIPP` 时变搜索盲测（`8001–8010`）、`E1/E2` 补强（`8101–8110`）、Gazebo/`RAWSimO.Core` 验证与资产注册表（`Track A1` 冻结）
- [x] 跨层 L3–L4 `MesoTE-Flow` 定理数值核验（`3,030/3,030`）与未见盲测确认（`4001–4030` 共 `9,780` 局）（`v1.6.0`）
- [ ] 在长时域/多瓶颈条件下确认 RL 相对强确定性方法的独立科学价值（`Track A2`）
- [ ] 超越台架/`vcan0` 与 Gazebo 速度代理的实体机器人整车部署
- [ ] 版本化公共 SDK、实验注册与标准 Benchmark 套件

## 文档与许可证

[架构说明](docs/architecture/ARCHITECTURE.md) · [协议规范](PROTOCOLS.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [RAWSim-O 上游说明](README-RAWSimO.md)

原创代码采用 [GPL-3.0](LICENSE) 许可证。RAWSim-O 上游组件保留原许可证，详见 [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt)。CPS-A* 研究参考原始 [CPSAStar-TRC](https://github.com/pengguo-hub/CPSAStar-TRC) 工作；未授权第三方预印本参考目录不纳入公开分发。

本项目为科研软件，并非经过工业安全认证的控制系统。安全性与实时性结果均受相应实验协议限制。
