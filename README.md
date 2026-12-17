<p align="center">
  <img src="docs/assets/hero_banner.png" alt="AMR-Scheduler — Research-Oriented Reference Digital Twin for Railway Freight-Car Overhaul Intralogistics" width="740"/>
</p>

<h1 align="center">AMR-Scheduler</h1>

<p align="center">
  <em>Research-Oriented Reference Digital Twin for Railway Freight-Car Overhaul Intralogistics</em>
</p>

<p align="center">
  <a href="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml"><img src="https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <img src="https://img.shields.io/badge/release-v4.1.0-2563eb" alt="Release v4.1.0"/>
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

**AMR-Scheduler** is an open-source, research-oriented reference digital twin for railway freight-car overhaul intralogistics. It integrates production scheduling, material availability, shared-aisle spatiotemporal traffic, industrial engineering capacity analysis, and execution safety boundaries for heterogeneous AMR fleets.

- **Unified Digital Twin Console**: Six browser workbenches and five guided showcase workflows provide 60 fps fleet visualization, live corridor congestion heatmaps, MES/WMS work orders, serialized component custody, and synchronized production/AGV timelines on one committed clock.
- **Whole-Workshop & Subline Topologies**: Ships four layouts certified at the project's internal `MV5` map-maturity level (`railway03_slp`, `Workshop-F`, `MAP01_v2`, and the wheelset subline `wheelset_workshop_v2` with separated one-way `IN` / `OUT` station ports) alongside tiered custom JSON map onboarding. `MV5` is an internal map-maturity certification, not factory site acceptance.
- **Five-Layer Closed-Loop Runtime & Rust Native Core**: Couples causal bottleneck control, parallel-bay joint scheduling, five-class heterogeneous fleet & physical battery calendar management, panic-guarded Rust C-ABI spatiotemporal planning, and dynamic oil-floor/ZMP motion safety shielding.
- **Fail-Closed Industrial Interfaces**: Includes loopback TCP HIL, ROS 2, VDA 5050 v3.0.1, read-only OPC UA, and crash-safe SQLite WAL MES/WMS adapters with `actuation_enabled = false` enforced by default.

The `180 m × 110 m` workshop, `50 wagons/day`, `10,800 s` turnaround, and 18-stage wheelset flow are reference research scenario parameters, not measured quotas of a specific plant.

<p align="center">
  <img src="docs/assets/console_hero.png" alt="Unified Industrial Operations Console running the wheelset_workshop_v2 digital twin" width="760"/>
</p>

<p align="center"><sub>Live Unified Industrial Operations Console (v4.1.0): <code>wheelset_workshop_v2</code> topology, real-time fleet traffic and congestion heatmap, Shift &amp; Takt KPIs, and synchronized production/AGV Gantt timelines.</sub></p>

## 02. Capabilities

| Capability | What the platform provides | Where it runs |
| --- | --- | --- |
| **Production & logistics scheduling** | Work-order release, nested process precedence, parallel station service, and kitting synchronization | Unified runtime |
| **Heterogeneous fleet & traffic** | Five-class capability matching, per-class battery calendar charging, spatiotemporal reservations, and congestion heatmaps | Unified runtime & Rust C-ABI |
| **IE decision & capacity analysis** | Certified analytical capacity bounds, 5-axis bottleneck diagnostics, fleet sizing, and report export | Engineering Studio |
| **Custom map onboarding** | Three-tier JSON map registration (`MV0–MV6` honest maturity certification) and `A→B` multi-planner comparison | Workshop Studio |
| **MES/WMS & component custody** | Strict causal inventory accounting, ASRS replenishment, BOM enforcement, and serialized handoff receipts | Unified runtime |
| **Motion safety & autonomous docking** | Friction-circle & ZMP physical safety shielding, dual-threshold hysteresis alignment (`12 mm / 18 mm`), and stopped-pose handoff | Rust kernel & physical simulation |
| **Execution & security hardening** | Fail-closed actuation default (`actuation_enabled = false`), Rust FFI panic/poison guards, Bearer RBAC, OPC UA, and VDA 5050 v3.0.1 | Gazebo, RAWSim-O, ROS 2 & HIL |

## 03. Industrial Applications

### Railway overhaul zoning, wheelset subline & shared-aisle traffic

A main freight-car overhaul line exchanges heavy assemblies with bogie, wheelset, coupler, and brake-valve sublines along a shared AGV circulation spine backed by an automated storage and retrieval system (ASRS). On the wheelset subline (`wheelset_workshop_v2`), separated one-way `IN` (unload) and `OUT` (load/return) bay ports eliminate bidirectional docking contention across cross-line transfers, empty-fixture returns, and replenishment.

| 3D Functional Zoning & Material Flow | Live Shared-Aisle Fleet Traffic & Heatmap |
| :---: | :---: |
| ![3D functional zoning and material flow of the simulated railway overhaul workshop](docs/assets/workshop_macro_zoning.png) | ![Live simulated fleet traffic and congestion heatmap on the workshop circulation spine](docs/assets/fleet_coordination_demo.gif) |
| *Top-down 3D zoning for a reference research scenario using the `180 m × 110 m` (88-node) whole-workshop topology.* | *Full-canvas live discrete simulation capture showing heterogeneous vehicles and dynamic corridor wait heatmaps.* |

### Industrial engineering & custom facility workflows

| IE Decision Workbench (`Engineering Studio`) | Custom Map Onboarding & `A→B` Comparison (`Workshop Studio`) |
| :---: | :---: |
| ![IE Decision Workbench showing MV5 maturity, capacity bounds, bottlenecks, and fleet sizing](docs/assets/console_ie_workbench.png) | ![Workshop Studio showing tiered custom map registration, capacity calculation, and A to B multi-planner routing](docs/assets/console_map_ab.png) |
| *Live capture: certified map maturity, analytical upper bounds, 5-axis diagnostic bottlenecks, and ranked fleet configurations.* | *Live capture: tiered JSON map import, fixed-layout `U1/U2` capacity bounds, and side-by-side multi-planner `A→B` routing.* |

### 3D physical simulation, autonomous docking & HIL protocol verification

Separate Gazebo (1:25 scale) and RAWSim-O environments support 3D geometry, robotic handling, and fulfillment studies. Kinematic docking and loopback TCP HIL drills perform **simulation and protocol verification only (distinct from on-site depot commissioning)**, enforcing fail-closed `actuation_enabled = false` by default.

| Modeled 3D Workshop Cells (ROS 2 / Gazebo 1:25) | Four-Stage Autonomous Docking & Handoff |
| :---: | :---: |
| ![3D visualization of the four railway overhaul cells modeled in ROS 2 and Gazebo](docs/assets/gazebo_twin_gallery.png) | ![Four-stage autonomous station docking and custody handoff visualization](docs/assets/docking_simulation.png) |
| *3D concept visualization of the four modeled overhaul cells (raw Gazebo captures are preserved in [`results/figures/`](results/figures/)).* | *Top-down visualization of safety-guarded approach, `12 mm / 18 mm` hysteresis alignment, verified handoff, and departure.* |

*Loopback TCP HIL verification (`actuation_enabled = false`): see [live HIL twin capture](docs/assets/console_hil_twin.png) and the [Onsite Commissioning Guide](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md).*

## 04. System Architecture

<p align="center">
  <img src="docs/assets/system_architecture_3d.png" alt="Five-layer 3D architecture stack of AMR-Scheduler" width="740"/>
</p>

1. **Industrial Operations** exposes six browser workbenches, guided showcase workflows, MES/WMS ledgers, IE diagnostics, and RBAC-protected REST/WebSocket APIs.
2. **Decision & Optimization** pairs causal bottleneck forecasting, traffic-externality shadow pricing, and CONWIP release control with parallel-bay joint scheduling and execution-constrained safe repair.
3. **Multi-Robot Coordination** executes five-class capability matching, per-class battery calendar charging, strict MES/WMS custody, and panic-guarded Rust C-ABI spatiotemporal planning, bounded repair, and acyclic execution graphs.
4. **Motion & Execution** enforces dynamic friction-circle/ZMP physical safety shielding, five-class EKF hysteresis docking, crash-safe SQLite WAL journaling, and serialized custody receipts.
5. **Simulation & Interfaces** isolates three distinct execution surfaces with explicit runtime isolation and actuation safety boundaries.

| Execution surface | Responsibility & boundary |
| --- | --- |
| **Discrete runtime** | Single-writer `UnifiedSession` clock owning committed production, fleet, battery, inventory, custody, and replay state. |
| **Physical simulation** | Decoupled Gazebo (1:25) and RAWSim-O (C#) environments for 3D geometry, kinematics, and fulfillment studies. |
| **Robot & HIL interfaces** | Loopback TCP HIL, ROS 2, OPC UA, and VDA 5050 v3.0.1 adapters with fail-closed `actuation_enabled = false` by default. VDA 5050 is a fleet-to-AGV communication interface, not functional safety certification. ROS 2 DDS Security and OPC UA require site-specific certificate, enclave, and ACL hardening, plus commissioned PLC safety interlocks before onsite deployment ([Security Policy](SECURITY.md)). |

For the full layer-by-layer specification and workshop operating procedures, see [Architecture Overview](docs/architecture/ARCHITECTURE.md) and the [Railway Overhaul Operating Guide](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md).

## 05. Research Areas

| Domain | Focus |
| --- | --- |
| **Integrated Scheduling** | Joint scheduling of production operations, kitting joins, and intralogistics transport. |
| **Multi-Robot Coordination** | Heterogeneous fleet dispatch, battery calendar management, shared-resource locking, and deadlock-free coordination. |
| **Spatiotemporal Planning** | Conflict-free interval reservations, bounded multi-agent repair, and congestion-aware shared-aisle traffic control. |
| **Dynamic Optimization** | Commitment-aware rescheduling, disruption recovery, and execution feedback integration. |
| **Learning-Augmented OR** | Combining execution-constrained learned guidance with exact mathematical bounds and combinatorial search. |
| **Industrial Digital Twins** | Multi-fidelity simulation, honest map certification, IE capacity bounds, and virtual-to-physical protocol verification. |

## 06. Quick Start

Start the **Unified Industrial Operations Console** with Python 3.10 or later:

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser:

1. Select `wheelset_workshop_v2` or `railway03_slp` (or click any preset in the **Guided Showcase** bar) and click **Start**.
2. Toggle **Congestion Heatmap** on the live map and inspect the synchronized Gantt timeline and MES/WMS custody records.
3. Optional native acceleration: build the unified Rust workspace (`cargo build --release --manifest-path crates/Cargo.toml`) to enable panic-guarded C-ABI kernels automatically.

| Entry point | How to open it |
| --- | --- |
| Python CLI | `python -m amr_sched --help` |
| Web Console & API Guide | [Six workbenches, demos, API, and RBAC](web/README.md) |
| Architecture Specification | [Runtime layers, Rust FFI, and boundaries](docs/architecture/ARCHITECTURE.md) |
| Security & Physical Boundary | [Fail-closed actuation, FFI safety, and SBOM](SECURITY.md) |
| Physical Simulation & ROS 2 | [Platform guides and reference](docs/INDEX.md#public-platform-guides--reference) |

### Stage H serialized physical runtime

Stage H provides an opt-in serialized nine-part lifecycle on the RF-MARS execution engine. This tiny fixture runs the default `off` path and the opt-in H7 path without writing artifacts.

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

- **Policies and defaults** `strong_decoupled`, `h7_m0_bnb`, and `uok_rh` are opt-in transport policies requiring `batching_contract="single_part"` with `process_topology_mode="nested_blocks"`. `Physical9PartConfig` defaults to `physical_policy="off"`, and the H4 Pareto benchmark retains that default.
- **H7 and queue boundaries** H7 scores its stage-collapsed `WagonResidualDag` surrogate built from serial-joined physical critical paths. Surrogate sequencing optimality is not physical joint optimality. Production queues remain fixed FIFO, and solver bay guidance is not executed.
- **KPI semantics** `delivery_kpis` uses the release cohort `[start_s, end_s)` with cutoff-inclusive observed deliveries. `makespan_seconds` is observation-start to last delivery only when the released transport scope is closed, and it does not establish full production closure. `on_time_rate` is null for missing or right-censored due-bearing outcomes. Its H4 deadline is the wagon-release plus `10,800 s` proxy rather than an independent task SLA. `agv_utilization` is the clipped union of committed assignment time over registered fleet time, not moving time. Conflict waits merge overlapping or touching positive-duration episodes per vehicle. Missing telemetry remains null rather than zero.
- **Raw energy audit** Raw pre-clamp energy auditing is separately opt-in through `R3Config(h4_energy_audit=True)` with `enable_r3_charging=True`. `battery_acceptance` fails closed for a disabled or incomplete trace and for raw reserve breaches. Recharging does not erase a breach.
- **Execution check** Run `python -B tools/check_stage_h4_policy_execution.py --summary` to compare three policies on one simulated wagon. Check `execution_identification` for differences in committed actions and `intended_mechanism` for evidence of a trade-off between short trips and downstream starvation. Exit code 0 includes inconclusive cases. This check provides no policy ranking, field validation or safety certification.

## 07. Documentation

| Guide | Scope |
| --- | --- |
| [Web Console Guide](web/README.md) | Six workbenches, guided demos, REST/WS endpoints, and security controls. |
| [Architecture Overview](docs/architecture/ARCHITECTURE.md) | Runtime ownership, Rust C-ABI workspace, presets, and protocol boundaries. |
| [Changelog](CHANGELOG.md) | Public release history and notable platform changes. |
| [Railway Overhaul Operating Guide](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes, four sublines, `wheelset_workshop_v2`, and material-flow procedures. |
| [Model Abstraction Specification](docs/MODEL_ABSTRACTION_SPEC.md) | Process topology, fleet capability semantics, and strict inventory rules. |
| [Security & Safety Policy](SECURITY.md) | Physical actuation boundary, Rust FFI memory safety, RBAC, and vulnerability reporting. |
| [Onsite Robot Commissioning Guide](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | Pre-commissioning checklist, SE(2) calibration, and hardware acceptance gates. |
| [Documentation Index](docs/INDEX.md#public-platform-guides--reference) | Complete navigation across public platform guides and protocol references. |

## 08. License & Acknowledgements

AMR-Scheduler is released under the [GNU General Public License v3.0](LICENSE). Third-party notices and a machine-verified CycloneDX 1.5 SBOM are provided in [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt) and [THIRD_PARTY_SBOM.cdx.json](docs/THIRD_PARTY_SBOM.cdx.json).

The project acknowledges RAWSim-O, OR-Tools, Rust, ROS 2, Gazebo, FastAPI, React, and Vite. Their respective licenses apply to third-party components.

All interfaces keep `actuation_enabled = false` by default. VDA 5050 v3.0.1 is a fleet-to-AGV communication interface, not functional safety certification. ROS 2 DDS Security and OPC UA require site-specific certificate, enclave, and ACL hardening, plus commissioned PLC safety interlocks before onsite deployment.
