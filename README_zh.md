<p align="center">
  <img src="docs/assets/hero_banner.png" alt="AMR-Scheduler — 面向铁路货车检修内物流的研究型参考数字孪生平台" width="740"/>
</p>

<h1 align="center">AMR-Scheduler</h1>

<p align="center">
  <em>面向铁路货车检修内物流的研究型参考数字孪生平台</em>
</p>

<p align="center">
  <a href="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml"><img src="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <img src="https://img.shields.io/badge/release-v4.1.0-2563eb" alt="Release v4.1.0"/>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/rust-C--ABI%20kernel-0f172a" alt="Rust 内核"/>
  <img src="https://img.shields.io/badge/ROS%202-VDA%205050%20v3.0.1-0ea5e9" alt="ROS 2 与 VDA 5050"/>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-059669" alt="GPL-3.0"/></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#01-项目概览">项目概览</a> ·
  <a href="#03-工业应用场景">实景展示</a> ·
  <a href="#04-系统架构">系统架构</a> ·
  <a href="#06-快速开始">快速开始</a> ·
  <a href="SECURITY.md">安全策略</a>
</p>

## 01. 项目概览

**AMR-Scheduler** 是面向铁路货车检修内物流的研究型参考数字孪生平台，面向异构自主移动机器人（AMR）车队，集成生产计划、物料齐套、共享通道时空交通、工业工程（IE）产能分析与执行安全边界。

- **统一工业数字孪生控制台**：内置六大浏览器工作台与五个一键向导演示流程，提供 60 fps 流畅画布渲染、实时通道拥堵热力图、MES/WMS 工单台账、序列化部件保管追溯与同步生产/AGV 甘特图。
- **全车间与检修副线场景**：主目录提供四张通过项目内部 `MV5` 地图成熟度认证的地图（`railway03_slp`、`Workshop-F`、`MAP01_v2`，以及按工位拆分单向 `IN` / `OUT` 端口的轮对副线 `wheelset_workshop_v2`），并支持自定义 JSON 地图三级导入认证。`MV5` 是项目内部地图成熟度认证，不代表工厂现场验收。
- **五层闭环运行时与 Rust 原生内核**：融合因果瓶颈预测、并行工位联合调度、五类异构车队与物理充放电日历预约、恐慌隔离的 Rust C-ABI 时空规划内核，以及油污地面摩擦圆与 ZMP 物理安全护盾。
- **失效安全工业接口边界**：提供本地回环 TCP HIL、ROS 2、VDA 5050 v3.0.1、只读 OPC UA 与崩溃安全 SQLite WAL MES/WMS 适配器，默认强制 `actuation_enabled = false`。

`180 m × 110 m` 车间、`50` 辆/日、`10,800 s` 周转时间及 18 阶段轮对流程均为研究参考场景参数，不是特定工厂的实测指标。

<p align="center">
  <img src="docs/assets/console_hero.png" alt="运行 wheelset_workshop_v2 数字孪生场景的统一工业运行控制台" width="760"/>
</p>

<p align="center"><sub>统一工业运行控制台实况截图（v4.1.0）：<code>wheelset_workshop_v2</code> 场景拓扑、实时异构车流与拥堵热力图、班次节拍 KPI 及同步生产/AGV 甘特图。</sub></p>

## 02. 核心能力

| 能力 | 平台功能 | 运行环境 |
| --- | --- | --- |
| **生产与物流联合调度** | 工单投放、嵌套工序约束、平行工位作业与齐套同步 | 统一运行时 |
| **异构车队与时空交通** | 五类车辆能力匹配、按车型物理充放电日历、时空预约与实时拥堵热力图 | 统一运行时与 Rust C-ABI |
| **IE 决策与容量分析** | 认证解析容量上界、5 维瓶颈诊断、车队定容排序与报告导出 | 工业工程工作台 |
| **自定义地图导入验证** | 三级 JSON 地图导入（`MV0–MV6` 诚实成熟度认证）与 `A→B` 多规划器对比 | 车间工作台 |
| **MES/WMS 与部件追溯** | 严格因果库存核算、ASRS 自动补货、BOM 齐套门禁与序列化交接回执 | 统一运行时 |
| **运动安全与自主对接** | 摩擦圆与 ZMP 物理安全护盾、双阈值滞回对准（`12 mm / 18 mm`）与静止姿态交接 | Rust 内核与物理仿真 |
| **执行接口与全栈安全** | 失效安全默认（`actuation_enabled = false`）、Rust FFI 恐慌/毒锁隔离、Bearer RBAC、OPC UA 与 VDA 5050 v3.0.1 | Gazebo、RAWSim-O、ROS 2 与 HIL |

## 03. 工业应用场景

### 铁路检修功能分区、轮对副线与共享通道车流

货车检修主线与转向架、轮对、车钩、制动阀四条独立检修副线沿共享 AGV 通行主干道高频协同，并由自动化立体仓库（ASRS）在严格库存约束下完成物料补货。在轮对检修副线（`wheelset_workshop_v2`）中，工位级单向 `IN`（卸货入位）与 `OUT`（装货回流）双口分离设计消除了跨线转运、空工装回流与补货在双向对接面上的死锁争用。

| 3D 功能分区与物料流 | 共享通道实时车流与拥堵热力图 |
| :---: | :---: |
| ![铁路货车检修仿真车间 3D 功能分区与物料流](docs/assets/workshop_macro_zoning.png) | ![车间共享通道上的仿真车队实时交通与拥堵热力图](docs/assets/fleet_coordination_demo.gif) |
| *研究参考场景 `180 m × 110 m`（88 节点）全车间仿真拓扑对应的俯视 3D 功能分区图。* | *纯净全画布实时离散仿真实录：异构车队共享通行与动态走廊拥堵热力图。* |

### 工业工程决策与自定义车间工作流

| 工业工程决策工作台（`Engineering Studio`） | 自定义地图导入与 `A→B` 路径对比（`Workshop Studio`） |
| :---: | :---: |
| ![工业工程决策工作台：展示 MV5 成熟度、容量上界、5 维瓶颈诊断与车队配置排序](docs/assets/console_ie_workbench.png) | ![车间工作台：展示三级自定义地图导入、容量边界计算与 A 到 B 多规划器路径对比](docs/assets/console_map_ab.png) |
| *控制台实拍：地图成熟度认证、解析容量上界、5 维瓶颈诊断与车队配置排序。* | *控制台实拍：三级 JSON 地图导入、既定布局 `U1/U2` 测算与 `A→B` 多规划器对比。* |

### 三维物理仿真、自主对接与 HIL 协议验证

独立的 Gazebo（1:25 比例）与 RAWSim-O 环境支持三维几何、机械臂搬运与仓储履约研究；运动学对接仿真与本地回环 TCP HIL 演练仅用于**仿真与协议验证（与铁路检修现场实车验收严格区分）**，默认强制 `actuation_enabled = false`。

| 3D 建模检修单元可视化（ROS 2 / Gazebo 1:25） | 四阶段自主进站对接与保管交接 |
| :---: | :---: |
| ![ROS 2 / Gazebo 建模的四大铁路货车检修单元 3D 可视化](docs/assets/gazebo_twin_gallery.png) | ![四阶段自主进站对接与保管交接 3D 俯视示意图](docs/assets/docking_simulation.png) |
| *对应仓库 1:25 物理仿真建模四大工位的 3D 概念可视化（原始 Gazebo 实拍留存于 [`results/figures/`](results/figures/)）。* | *俯视示意：安全包络进站、`12 mm / 18 mm` 滞回对准、静止交接回执与离站释放。* |

*本地回环 TCP HIL 协议验证（`actuation_enabled = false`）：查看[实时 HIL 孪生演练实拍](docs/assets/console_hil_twin.png)与[现场机器人调试指南](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md)。*

## 04. 系统架构

<p align="center">
  <img src="docs/assets/system_architecture_3d.png" alt="AMR-Scheduler 五层 3D 系统架构" width="740"/>
</p>

1. **工业运行层**提供六大浏览器工作台、向导演示、MES/WMS 台账、IE 容量诊断与 RBAC 加固的 REST/WebSocket 接口。
2. **决策与优化层**结合因果瓶颈预测、交通外部性影子价格、CONWIP 控在制、并行工位联合调度与执行约束安全修复机制。
3. **多机器人协同层**负责五类异构车队派工、物理充放电日历预约、严格 MES/WMS 保管，并通过恐慌隔离的 Rust C-ABI 内核加速时空规划、有界多机修复与无环执行图协调。
4. **运动与执行层**实施摩擦圆与 ZMP 物理安全护盾、五类 EKF 滞回自主对接、崩溃安全 SQLite WAL 日志与序列化交接回执。
5. **仿真与接口层**隔离三大执行面，确保运行时轨道隔离与物理致动安全边界清晰可控。

| 执行环境或接口 | 职责与安全边界 |
| --- | --- |
| **离散仿真运行时** | 单写者 `UnifiedSession` 时钟，统一管理生产、车队、电量、库存、保管台账与离线回放状态。 |
| **物理仿真** | 独立的 Gazebo（1:25）与 RAWSim-O（C#）环境，用于三维几何、运动学与仓储履约研究。 |
| **机器人与 HIL 接口** | 本地回环 TCP HIL、ROS 2、OPC UA 与 VDA 5050 v3.0.1 适配器默认强制 `actuation_enabled = false`。VDA 5050 是车队与 AGV 间的通信接口，不是功能安全认证。现场部署前，ROS 2 DDS Security 与 OPC UA 须完成现场专属证书、enclave 与 ACL 加固，并完成 PLC 安全联锁调试签核（详见[安全策略](SECURITY.md)）。 |

各层详细设计与全车间作业规程请参阅[架构概览](docs/architecture/ARCHITECTURE.md)与[铁路检修运行指南](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md)。

## 05. 研究领域

| 领域 | 研究重点 |
| --- | --- |
| **联合调度** | 生产工序、齐套汇合与厂内物流运输的协同调度。 |
| **多机器人协同** | 异构车队派工、充放电日历协同、共享资源锁定与无死锁集群控制。 |
| **时空规划** | 无冲突区间预约、有界多机冲突修复与拥堵感知共享通道交通控制。 |
| **动态优化** | 承诺感知动态重调度、扰动恢复与执行反馈闭环集成。 |
| **学习增强运筹优化** | 将执行约束学习引导与精确数学上界、组合搜索方法相结合。 |
| **工业数字孪生** | 多保真度仿真、诚实地图成熟度认证、工业工程容量界与虚实协议验证。 |

## 06. 快速开始

使用 Python 3.10 或更高版本启动**统一工业运行控制台**：

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

在浏览器中打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)（右上角支持中英文即时切换）：

1. 选择 `wheelset_workshop_v2` 或 `railway03_slp`（或直接点击顶部**向导演示**任意预设）并点击**启动**。
2. 在实时地图工具栏开启**拥堵热力图**，同步查看生产/AGV 甘特图与 MES/WMS 保管记录。
3. 可选原生加速：编译统一 Rust 工作区（`cargo build --release --manifest-path crates/Cargo.toml`），运行时将自动挂载恐慌隔离的 C-ABI 原生内核。

| 入口 | 打开方式 |
| --- | --- |
| Python 命令行 | `python -m amr_sched --help` |
| 控制台与 API 指南 | [六大工作台、向导演示、API 与 RBAC 安全](web/README.md) |
| 架构设计规范 | [分层职责、Rust FFI 与运行边界](docs/architecture/ARCHITECTURE.md) |
| 安全与物理边界 | [失效安全默认、FFI 内存安全与 SBOM](SECURITY.md) |
| 物理仿真与 ROS 2 | [平台指南与参考资料](docs/INDEX.md#public-platform-guides--reference) |

### Stage H 序列化物理运行时

Stage H 在 RF-MARS 执行引擎上提供可选的九部件序列化生命周期。以下示例分别运行默认策略和 H7，只在终端输出回执核验结果。

```python
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    run_9part_physical_simulation,
)

workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
for policy in ("off", "h7_m0_bnb"):
    report = run_9part_physical_simulation(
        "Workshop-F-100v2",
        workload,
        Physical9PartConfig(
            batching_contract="single_part",
            process_topology_mode="nested_blocks",
            timing_profile="F1_default",
            physical_policy=policy,
            fleet_size=4,
            horizon_s=15_000,
        ),
    )
    print(policy, report.physical_receipts["valid"])
```

- **策略与默认值** `strong_decoupled`、`h7_m0_bnb` 与 `uok_rh` 是可选运输策略，要求 `batching_contract="single_part"` 与 `process_topology_mode="nested_blocks"`。`Physical9PartConfig` 默认使用 `physical_policy="off"`，H4 Pareto 基准沿用此默认值。
- **H7 与队列边界** H7 使用由序列化物理关键路径连接而成的阶段折叠 `WagonResidualDag` 代理模型进行评分。代理排序最优性不等于物理联合最优性。生产队列保持固定 FIFO，求解器工位指导不会执行。
- **KPI 口径** `delivery_kpis` 使用 `[start_s, end_s)` 释放批次，截止时刻的已观察交付计入统计。仅已释放运输范围闭合时，`makespan_seconds` 才表示观察起点至末次交付的时长，不代表全生产闭合。到期任务结果缺失或右删失时，`on_time_rate` 为 null。H4 到期口径是货车释放时刻加 `10,800 s` 的代理期限，不是独立任务 SLA。`agv_utilization` 是已承诺指派时间的裁剪并集与注册车队时间之比，不是行驶时间占比。冲突等待按车辆合并重叠或相接的正时长区间。缺失遥测保持 null，不会记为零。
- **原始能耗审计** 原始限幅前能耗审计需通过 `R3Config(h4_energy_audit=True)` 与 `enable_r3_charging=True` 显式启用。轨迹未启用、不完整或存在原始储备越限时，`battery_acceptance` 不会通过。充电不会清除越限记录。
- **执行检查** 运行 `python -B tools/check_stage_h4_policy_execution.py --summary`，在同一辆模拟货车上核对三种策略。`execution_identification` 标明实际派车动作是否有差异，`intended_mechanism` 标明能否将差异归因于短途优先与下游缺件之间的取舍。退出码 0 包括证据不足的情况。该检查不用于策略排名、现场验收或安全认证。

## 07. 文档导航

| 指南 | 内容 |
| --- | --- |
| [控制台使用指南](web/README.md) | 六大工作台、向导演示、REST/WS 接口与安全控制。 |
| [架构概览](docs/architecture/ARCHITECTURE.md) | 运行时状态所有权、Rust C-ABI 工作区、预设与协议边界。 |
| [更新日志](CHANGELOG.md) | 公开版本发布历史与平台功能演进记录。 |
| [铁路检修运行指南](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | 全车间工序、四支线协同、`wheelset_workshop_v2` 与物料流转规程。 |
| [模型抽象规范](docs/MODEL_ABSTRACTION_SPEC.md) | 工序拓扑、异构车队能力语义与严格库存规则。 |
| [安全与物理边界策略](SECURITY.md) | 物理致动安全边界、Rust FFI 内存安全、RBAC 与漏洞报告。 |
| [现场机器人调试指南](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | 上线前核查清单、SE(2) 标定与实车验收门禁。 |
| [文档索引](docs/INDEX.md#public-platform-guides--reference) | 平台公开指南与协议参考完整导航。 |

## 08. 许可证与致谢

AMR-Scheduler 采用 [GNU 通用公共许可证第 3 版（GPL-3.0）](LICENSE)。第三方声明与机器可验证的 CycloneDX 1.5 软件物料清单详见 [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt) 与 [THIRD_PARTY_SBOM.cdx.json](docs/THIRD_PARTY_SBOM.cdx.json)。

感谢 RAWSim-O、OR-Tools、Rust、ROS 2、Gazebo、FastAPI、React 与 Vite 等开源项目。第三方组件各自适用其对应许可条款。

所有接口默认保持 `actuation_enabled = false`。VDA 5050 v3.0.1 是车队与 AGV 之间的通信接口，不是功能安全认证。现场部署前，ROS 2 DDS Security 与 OPC UA 均须完成现场专属的证书、enclave 与 ACL 加固，并完成 PLC 安全联锁调试签核。
