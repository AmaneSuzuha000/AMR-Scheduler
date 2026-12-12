<p align="center">
  <img src="docs/assets/hero_banner.png" alt="AMR-Scheduler — 工业生产物流优化与异构机器人集群协同数字孪生平台" width="740"/>
</p>

<h1 align="center">AMR-Scheduler</h1>

<p align="center">
  <em>工业生产物流优化与异构机器人集群协同数字孪生平台</em>
</p>

<p align="center">
  <a href="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml"><img src="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <img src="https://img.shields.io/badge/release-v3.0.0-2563eb" alt="Release v3.0.0"/>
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

v3.0.0 产品仓库保留运行时、控制台、验证工具与 SHA-256 固定的提炼证据。历史研究代码和完整实验包可在[封存研究归档](https://github.com/AmaneSuzuha000/AMR-Scheduler/tree/archive/v2.15.0-research-sealed)查阅。

主目录提供四张 MV5 地图（`railway03_slp`、`Workshop-F`、`MAP01_v2` 和 `wheelset_workshop_v2`）与用户导入入口。三层参数控制台为每次运行返回 `effective_config`，诊断地图可在工业工程与地图工作台中选择。

在 24 台 AGV 的 Railway03 仿真中，M2-Ext 与 T6 配置运行至 9,000 秒时，四作业 WebSocket 帧从全量 JSON 的 716,969 B 降至 54,683 B，缩小 13.11 倍。同配置的八作业和二十作业帧分别为 103,904 B 和 141,739 B。Workshop-F 的 100 台 AGV 本机无头浏览器测试约为 60 fps，画布绘制 p95 为 0.40 ms。实时操作提供启动、暂停、恢复、步进、重置与故障注入。

**AMR-Scheduler** 是面向生产物流与异构自主移动机器人（AMR）集群的开源研究与工程平台。平台将生产计划、物料可用性、共享通道时空交通、工业工程（IE）产能诊断与执行反馈统一纳入同一个工业数字孪生运行时。

**统一工业运行控制台**是平台的主入口。借助六大集成工作台与五个一键向导演示流程，用户可运行铁路货车检修场景、叠加实时通道拥堵热力图、验证自定义车间地图、结合解析容量上界完成车队定容，并在同一时间轴上同步审计 MES/WMS 工单、库存台账与序列化部件保管记录。

<p align="center">
  <img src="docs/assets/console_hero.png" alt="铁路货车检修仿真运行中的统一工业控制台" width="760"/>
</p>

<p align="center"><sub>铁路货车检修离散仿真控制台实况截图：六工作台导航、通道拥堵热力图、班次节拍 KPI、MES/WMS 台账与生产/AGV 甘特图对应同一个已提交状态版本。</sub></p>

## 02. 核心能力

| 能力 | 平台功能 | 运行环境 |
| --- | --- | --- |
| **生产与物流联合调度** | 工单投放、嵌套工序约束、平行工位作业与齐套同步 | 统一运行时 |
| **异构车队与时空交通** | 五类车辆能力匹配、任务衔接、时空预约与实时拥堵热力图 | 统一运行时与 Rust C-ABI |
| **IE 决策与容量分析** | 认证解析容量上界、5 维瓶颈诊断、车队配置排序与报告导出 | 工业工程工作台 |
| **自定义地图导入验证** | 三级 JSON 地图导入（`MV0–MV6` 诚实成熟度认证）与 `A→B` 多规划器对比 | 车间工作台 |
| **MES/WMS 与部件追溯** | 严格库存核算、ASRS 自动补货、BOM 齐套门禁与序列化交接回执 | 统一运行时 |
| **运动安全与自主对接** | 平面车头时距安全过滤、双阈值滞回对准（`12 mm / 18 mm`）与静止姿态交接 | 运动学与物理仿真 |
| **执行接口与全栈安全** | 失效安全默认（`actuation_enabled=false`）、Rust FFI 恐慌隔离、Bearer RBAC 与 VDA 5050 v3.0.1 | Gazebo、RAWSim-O、ROS 2 与 HIL |

## 03. 工业应用场景

### 铁路检修功能分区与共享通道实时车流

检修主线与轮对、转向架、车钩和制动阀四条部件支线沿共享 AGV 通行主干道高频交互，并由自动化立体仓库（ASRS）在严格库存约束下完成物料补货。

| 3D 功能分区与物料流 | 共享通道实时车流与拥堵热力图 |
| :---: | :---: |
| ![铁路货车检修仿真车间 3D 功能分区与物料流](docs/assets/workshop_macro_zoning.png) | ![车间共享通道上的仿真车队实时交通与拥堵热力图](docs/assets/fleet_coordination_demo.gif) |
| *严格对应 `180 m × 110 m`（88 节点）仿真车间拓扑的俯视 3D 功能分区图。* | *纯净全画布实时离散仿真实录：异构车队共享通行与动态走廊拥堵热力图。* |

### 工业工程决策与自定义车间工作流

| 工业工程决策工作台（`Engineering Studio`） | 自定义地图导入与 `A→B` 路径对比（`Workshop Studio`） |
| :---: | :---: |
| ![工业工程决策工作台：展示 MV5 成熟度、容量上界、5 维瓶颈诊断与车队配置排序](docs/assets/console_ie_workbench.png) | ![车间工作台：展示三级自定义地图导入、容量边界计算与 A 到 B 多规划器路径对比](docs/assets/console_map_ab.png) |
| *控制台实拍：地图成熟度认证、解析容量上界、5 维瓶颈诊断与车队配置排序。* | *控制台实拍：三级 JSON 地图导入、既定布局 `U1/U2` 测算与 `A→B` 多规划器对比。* |

### 三维物理仿真、自主对接与 HIL 协议验证

独立的 Gazebo（1:25 比例）与 RAWSim-O 环境支持三维几何、机械臂搬运与仓储履约研究；运动学对接仿真与本地回环 TCP HIL 演练仅用于**仿真与回环协议验证（不含现场实车验收）**，默认强制 `actuation_enabled = false`（软件协议控制不能替代硬件安全联锁）。

| 3D 建模检修单元可视化（ROS 2 / Gazebo 1:25） | 四阶段自主进站对接与保管交接 |
| :---: | :---: |
| ![ROS 2 / Gazebo 建模的四大铁路货车检修单元 3D 可视化](docs/assets/gazebo_twin_gallery.png) | ![四阶段自主进站对接与保管交接 3D 俯视示意图](docs/assets/docking_simulation.png) |
| *对应仓库 1:25 物理仿真建模四大工位的 3D 概念可视化（原始 Gazebo 实拍留存于 [`results/figures/`](results/figures/)）。* | *3D 俯视示意：车头时距引导进站、`12 mm / 18 mm` 滞回对准、静止交接回执与离站释放。* |

*本地回环 TCP HIL 协议演练验证（`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` · `actuation_enabled = false`）：查看[实时 HIL 孪生演练实拍](docs/assets/console_hil_twin.png)。*

## 04. 系统架构

<p align="center">
  <img src="docs/assets/system_architecture_3d.png" alt="AMR-Scheduler 五层 3D 系统架构" width="740"/>
</p>

1. **工业运行层**提供六大浏览器工作台、向导演示、MES/WMS 台账、IE 容量诊断与 RBAC 加固的 REST/WebSocket 接口。
2. **决策与优化层**管理工单投放、BOM 工序约束、认证容量上界、动态恢复与学习增强搜索。
3. **多机器人协同层**负责异构车队派工，并通过恐慌隔离、线程安全的 Rust C-ABI 内核加速时空预约与路径规划。
4. **运动与执行层**实施平面车头时距安全过滤、滞回自主对接、崩溃安全 SQLite WAL 日志与部件交接回执。
5. **仿真与接口层**隔离三大执行面，确保运行时轨道隔离与物理致动边界清晰可控。

| 执行环境或接口 | 职责与安全边界 |
| --- | --- |
| **离散仿真运行时** | 单写者 `UnifiedSession` 时钟，统一管理生产、车队、库存、保管台账与离线回放状态。 |
| **物理仿真** | 独立的 Gazebo（1:25）与 RAWSim-O（C#）环境，用于三维几何、运动学与仓储履约研究。 |
| **机器人与 HIL 接口** | 本地回环 TCP HIL、ROS 2 与 VDA 5050 v3.0.1 适配器，默认强制 `actuation_enabled = false`（详见[安全策略](SECURITY.md)）。 |

## 05. 研究领域

| 领域 | 研究重点 |
| --- | --- |
| **联合调度** | 生产工序、齐套汇合与厂内物流运输的协同调度。 |
| **多机器人协同** | 异构车队派工、共享资源锁定与无死锁集群协同。 |
| **时空规划** | 无冲突时空路径规划、区间预约与拥堵感知通道交通控制。 |
| **动态优化** | 承诺感知动态重调度、扰动恢复与执行反馈闭环集成。 |
| **学习增强运筹优化** | 将学习引导信息与精确数学上界、组合搜索方法相结合。 |
| **工业数字孪生** | 多保真度仿真、工业工程容量分析与虚实协议验证。 |

完整的科研方向源码映射与历史归档请参阅[科研组合目录](RESEARCH_PORTFOLIO.md)与[文档索引](docs/INDEX.md)。

## 06. 快速开始

使用 Python 3.10 或更高版本启动**统一工业运行控制台**：

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

在浏览器中打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)（右上角支持中英文即时切换）：

1. 直接点击顶部 **向导演示（Guided Showcase）** 任意预设（自定义地图与 `A→B`、IE 车队定容、全班次检修、百车并发或冲击恢复与 HIL），或选择 `railway03_slp` 与 `M2-Std` / `M2-Ext` 点击**启动**。
2. 在实时地图工具栏开启**拥堵热力图**，同步联动查看生产/AGV 甘特图与 MES/WMS 库存记录。
3. 可选原生加速：编译统一 Rust 工作区（`cargo build --release --manifest-path crates/Cargo.toml`），运行时将自动挂载恐慌隔离的 C-ABI 原生内核。

| 入口 | 打开方式 |
| --- | --- |
| Python 命令行 | `python -m amr_sched --help` |
| 控制台与 API 指南 | [六大工作台、向导演示、API 与 RBAC 安全](web/README.md) |
| 架构设计规范 | [分层职责、Rust FFI 与运行边界](docs/architecture/ARCHITECTURE.md) |
| 安全与物理边界 | [失效安全默认、FFI 内存安全与 SBOM](SECURITY.md) |
| 物理仿真与 ROS 2 | [平台指南与参考资料](docs/INDEX.md#part-a-public-platform-guides--reference) |

## 07. 文档导航

| 指南 | 内容 |
| --- | --- |
| [控制台使用指南](web/README.md) | 六大工作台、向导演示、REST/WS 接口与安全控制。 |
| [架构概览](docs/architecture/ARCHITECTURE.md) | 运行时状态所有权、Rust C-ABI 工作区、预设与接口边界。 |
| [安全与物理边界策略](SECURITY.md) | 物理致动安全边界、Rust FFI 内存安全、RBAC 与漏洞报告。 |
| [铁路检修运行指南](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | 车间工序、四支线协同与物料流转规程。 |
| [模型抽象规范](docs/MODEL_ABSTRACTION_SPEC.md) | 工序拓扑、异构车队能力语义与严格库存规则。 |
| [现场机器人调试指南](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | 上线前核查清单、SE(2) 标定与实车验收门禁。 |
| [文档索引](docs/INDEX.md#part-a-public-platform-guides--reference) | 平台公开指南与科研归档完整导航。 |

## 08. 许可证与致谢

AMR-Scheduler 采用 [GNU 通用公共许可证第 3 版（GPL-3.0）](LICENSE)。第三方声明与机器可验证的 CycloneDX 1.5 软件物料清单详见 [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt) 与 [THIRD_PARTY_SBOM.cdx.json](docs/THIRD_PARTY_SBOM.cdx.json)。

感谢 RAWSim-O、OR-Tools、Rust、ROS 2、Gazebo、FastAPI、React 与 Vite 等开源项目。第三方组件各自适用其对应许可条款。

本页所展示的内容涵盖离散与运动学仿真、建模工位 3D 概念可视化以及本地回环 HIL 协议验证（默认 `actuation_enabled = false`）。任何实体机器人现场部署与验收均须经过独立的安全联锁与现场验证。
