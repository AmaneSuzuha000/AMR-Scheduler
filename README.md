<p align="center">
  <img src="docs/assets/hero_banner.png" alt="AMR-Scheduler — Industrial Intralogistics &amp; Multi-Robot Coordination Digital Twin" width="740"/>
</p>

<h1 align="center">AMR-Scheduler</h1>

<p align="center">
  <em>Industrial Intralogistics & Multi-Robot Coordination Digital Twin Platform</em>
</p>

<p align="center">
  <a href="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml"><img src="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <img src="https://img.shields.io/badge/release-v3.0.0-2563eb" alt="Release v3.0.0"/>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776ab" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/rust-C--ABI%20kernel-0f172a" alt="Rust Kernel"/>
  <img src="https://img.shields.io/badge/ROS%202-VDA%205050%20v3.0.1-0ea5e9" alt="ROS 2 &amp; VDA 5050"/>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-059669" alt="GPL-3.0"/></a>
</p>

<p align="center">
  <strong>English</strong> · <a href="README_zh.md">简体中文</a>
  &nbsp;&nbsp;|&nbsp;&nbsp;
  <a href="#01-overview">Overview</a> ·
  <a href="#03-industrial-applications">Showcase</a> ·
  <a href="#04-system-architecture">Architecture</a> ·
  <a href="#06-quick-start">Quick Start</a> ·
  <a href="SECURITY.md">Security</a>
</p>

## 01. Overview

The v3.0.0 product checkout ships the runtime, console, verification tools, and distilled SHA-256-pinned evidence. The historical research code and full experiment packages are available in the [sealed research archive](https://github.com/AmaneSuzuha000/AMR-Scheduler/tree/archive/v2.15.0-research-sealed).

The primary catalog includes four MV5 maps (`railway03_slp`, `Workshop-F`, `MAP01_v2`, and `wheelset_workshop_v2`) and user imports. The three-tier console returns `effective_config` for each run. Diagnostic maps are available in the IE and map workbenches.

In the 24-AGV Railway03 simulation with M2-Ext and T6 at 9,000 s, the four-job WebSocket frame fell from 716,969 B of full-frame JSON to 54,683 B (13.11×). The same fixture with eight and 20 jobs produced 103,904 B and 141,739 B frames. A local headless browser run on Workshop-F with 100 AGVs measured about 60 fps and 0.40 ms p95 canvas paint time. Start, pause, resume, step, reset, and fault injection are available in live operations.

**AMR-Scheduler** is an open-source research and engineering platform for integrated production logistics and heterogeneous autonomous mobile robot (AMR) fleets. It unifies production scheduling, material availability, shared-aisle spatiotemporal traffic, industrial engineering (IE) capacity analysis, and execution feedback inside one industrial digital twin.

The **Unified Industrial Operations Console** is the primary entry point. Across six integrated workbenches and five guided showcase workflows, users can run a railway freight overhaul scenario, inspect live corridor congestion heatmaps, verify custom facility maps, size fleets against analytical capacity bounds, and audit MES/WMS work orders, stock ledgers, and serialized component custody on one shared timeline.

<p align="center">
  <img src="docs/assets/console_hero.png" alt="Unified Industrial Operations Console during a live railway overhaul simulation" width="760"/>
</p>

<p align="center"><sub>Live console capture from the discrete railway freight overhaul simulation: six workbenches, corridor congestion heatmap, Shift &amp; Takt KPIs, MES/WMS ledgers, and synchronized production/AGV timelines on one committed revision.</sub></p>

## 02. Capabilities

| Capability | What the platform provides | Where it runs |
| --- | --- | --- |
| **Production & logistics scheduling** | Work-order release, nested process precedence, parallel station service, and kitting synchronization | Unified runtime |
| **Heterogeneous fleet & traffic** | Five-class capability matching, task chaining, spatiotemporal reservations, and live congestion heatmaps | Unified runtime & Rust C-ABI |
| **IE decision & capacity analysis** | Certified analytical capacity bounds, 5-axis bottleneck diagnostics, fleet sizing, and report export | Engineering Studio |
| **Custom map onboarding** | Three-tier JSON map registration (`MV0–MV6` honest maturity certification) and `A→B` multi-planner comparison | Workshop Studio |
| **MES/WMS & component custody** | Strict inventory accounting, ASRS replenishment, BOM enforcement, and serialized handoff receipts | Unified runtime |
| **Motion safety & docking studies** | Planar headway safety filtering, dual-threshold hysteresis alignment (`12 mm / 18 mm`), and stopped-pose handoff | Kinematic & physical simulation |
| **Execution & security hardening** | Fail-closed actuation default (`actuation_enabled=false`), Rust FFI panic guards, Bearer RBAC, and VDA 5050 v3.0.1 | Gazebo, RAWSim-O, ROS 2 & HIL |

## 03. Industrial Applications

### Railway overhaul zoning & live shared-aisle fleet traffic

A main overhaul line exchanges heavy assemblies with wheelset, bogie, coupler, and brake-valve sublines along a shared AGV circulation spine backed by an automated storage and retrieval system (ASRS).

| 3D Functional Zoning & Material Flow | Live Shared-Aisle Fleet Traffic & Heatmap |
| :---: | :---: |
| ![3D functional zoning and material flow of the simulated railway overhaul workshop](docs/assets/workshop_macro_zoning.png) | ![Live simulated fleet traffic and congestion heatmap on the workshop circulation spine](docs/assets/fleet_coordination_demo.gif) |
| *Top-down 3D architectural layout aligned to the simulated `180 m × 110 m` (88-node) workshop topology.* | *Full-canvas live discrete simulation capture showing heterogeneous vehicles and dynamic corridor wait heatmaps.* |

### Industrial engineering & custom facility workflows

| IE Decision Workbench (`Engineering Studio`) | Custom Map Onboarding & `A→B` Comparison (`Workshop Studio`) |
| :---: | :---: |
| ![IE Decision Workbench showing MV5 maturity, capacity bounds, bottlenecks, and fleet sizing](docs/assets/console_ie_workbench.png) | ![Workshop Studio showing tiered custom map registration, capacity calculation, and A to B multi-planner routing](docs/assets/console_map_ab.png) |
| *Live capture: certified map maturity, analytical upper bounds, 5-axis diagnostic bottlenecks, and ranked fleet configurations.* | *Live capture: tiered JSON map import, fixed-layout `U1/U2` capacity calculation, and side-by-side multi-planner `A→B` routing.* |

### 3D physical simulation, autonomous docking & HIL protocol verification

Separate Gazebo (1:25 scale) and RAWSim-O environments support 3D geometry, robotic handling, and fulfillment studies. Kinematic docking and loopback TCP HIL drills perform **simulation and loopback protocol verification only (no on-site robot validation)**, enforcing fail-closed `actuation_enabled = false` by default (software protocol controls do not replace hardware safety interlocks).

| Modeled 3D Workshop Cells (ROS 2 / Gazebo 1:25) | Four-Stage Autonomous Docking & Handoff |
| :---: | :---: |
| ![3D visualization of the four railway overhaul cells modeled in ROS 2 and Gazebo](docs/assets/gazebo_twin_gallery.png) | ![Four-stage autonomous station docking and custody handoff visualization](docs/assets/docking_simulation.png) |
| *3D concept visualization of the four modeled overhaul cells (raw Gazebo simulator captures are preserved in [`results/figures/`](results/figures/)).* | *3D top-down visualization of headway-guarded approach, `12 mm / 18 mm` hysteresis alignment, verified handoff, and departure.* |

*Loopback HIL protocol verification (`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` · `actuation_enabled = false`): see [live TCP HIL twin capture](docs/assets/console_hil_twin.png).*

## 04. System Architecture

<p align="center">
  <img src="docs/assets/system_architecture_3d.png" alt="Five-layer 3D architecture stack of AMR-Scheduler" width="740"/>
</p>

1. **Industrial Operations** exposes six browser workbenches, guided demos, MES/WMS ledgers, IE analysis, and RBAC-protected REST/WebSocket APIs.
2. **Decision & Optimization** manages order release, BOM precedence, certified capacity bounds, dynamic recovery, and learning-augmented search.
3. **Multi-Robot Coordination** dispatches heterogeneous fleets and executes panic-guarded, thread-safe Rust C-ABI reservation and spatiotemporal planning kernels.
4. **Motion & Execution** enforces planar headway safety filtering, hysteresis docking, crash-safe SQLite WAL journaling, and custody receipts.
5. **Simulation & Interfaces** isolates three distinct execution surfaces with explicit runtime-track isolation and safety boundaries.

| Execution surface | Responsibility & boundary |
| --- | --- |
| **Discrete runtime** | Single-writer `UnifiedSession` clock owning committed production, fleet, inventory, custody, and replay state. |
| **Physical simulation** | Decoupled Gazebo (1:25) and RAWSim-O (C#) environments for 3D geometry, kinematics, and fulfillment studies. |
| **Robot & HIL interfaces** | Loopback TCP HIL, ROS 2, and VDA 5050 v3.0.1 adapters with fail-closed `actuation_enabled = false` by default ([Security Policy](SECURITY.md)). |

## 05. Research Areas

| Domain | Focus |
| --- | --- |
| **Integrated Scheduling** | Joint scheduling of production operations, kitting joins, and intralogistics transport. |
| **Multi-Robot Coordination** | Heterogeneous fleet dispatch, shared-resource locking, and deadlock-free coordination. |
| **Spatiotemporal Planning** | Conflict-free routing, interval reservations, and congestion-aware shared-aisle traffic control. |
| **Dynamic Optimization** | Commitment-aware rescheduling, disruption recovery, and execution feedback integration. |
| **Learning-Augmented OR** | Combining learned guidance with exact mathematical bounds and combinatorial search. |
| **Industrial Digital Twins** | Multi-fidelity simulation, IE capacity analysis, and virtual-to-physical protocol verification. |

For complete source mappings and internal archival references, see [Research Portfolio](RESEARCH_PORTFOLIO.md) and the [Documentation Index](docs/INDEX.md).

## 06. Quick Start

Start the **Unified Industrial Operations Console** with Python 3.10 or later:

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser:

1. Click any preset in the **Guided Showcase** bar (Custom Map & `A→B`, IE Fleet Sizing, Full-Shift Overhaul, 100-AGV Concurrency, or Shock Recovery & HIL), or select `railway03_slp` with `M2-Std` / `M2-Ext` and click **Start**.
2. Toggle **Congestion Heatmap** on the live map and inspect the synchronized Gantt timeline and MES/WMS records.
3. Optional native acceleration: build the unified Rust workspace (`cargo build --release --manifest-path crates/Cargo.toml`) to enable panic-guarded C-ABI kernels automatically.

| Entry point | How to open it |
| --- | --- |
| Python CLI | `python -m amr_sched --help` |
| Web Console & API Guide | [Six workbenches, demos, API, and RBAC](web/README.md) |
| Architecture Specification | [Runtime layers, Rust FFI, and boundaries](docs/architecture/ARCHITECTURE.md) |
| Security & Physical Boundary | [Fail-closed actuation, FFI safety, and SBOM](SECURITY.md) |
| Physical Simulation & ROS 2 | [Platform guides and reference](docs/INDEX.md#part-a-public-platform-guides--reference) |

## 07. Documentation

| Guide | Scope |
| --- | --- |
| [Web Console Guide](web/README.md) | Six workbenches, guided demos, REST/WS endpoints, and security controls. |
| [Architecture Overview](docs/architecture/ARCHITECTURE.md) | Runtime ownership, Rust C-ABI workspace, operational presets, and interfaces. |
| [Security & Safety Policy](SECURITY.md) | Physical actuation boundary, Rust FFI memory safety, RBAC, and vulnerability reporting. |
| [Railway Overhaul Operating Guide](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes, sublines, and material-flow procedures. |
| [Model Abstraction Specification](docs/MODEL_ABSTRACTION_SPEC.md) | Process topology, fleet capability semantics, and strict inventory rules. |
| [Onsite Robot Commissioning Guide](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | Pre-commissioning checklist, SE(2) calibration, and hardware acceptance gates. |
| [Documentation Index](docs/INDEX.md#part-a-public-platform-guides--reference) | Complete navigation across public guides and archival packages. |

## 08. License & Acknowledgements

AMR-Scheduler is released under the [GNU General Public License v3.0](LICENSE). Third-party notices and a machine-verified CycloneDX 1.5 SBOM are provided in [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt) and [THIRD_PARTY_SBOM.cdx.json](docs/THIRD_PARTY_SBOM.cdx.json).

The project acknowledges RAWSim-O, OR-Tools, Rust, ROS 2, Gazebo, FastAPI, React, and Vite. Their respective licenses apply to third-party components.

All visual demonstrations on this page document discrete, kinematic, and physical simulation, 3D architectural concept visualizations of modeled cells, or loopback HIL protocol verification (`actuation_enabled = false`). Physical hardware deployment and commissioning require independent safety interlocks and site-specific validation.
