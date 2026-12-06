# AMR-Scheduler

*Industrial Intralogistics & Multi-Robot Coordination*

Python · Rust · C++ · ROS 2 · GPL-3.0

**English** · [简体中文](README_zh.md)

## 01. Overview

AMR-Scheduler is an open-source research platform for production logistics and heterogeneous robot
fleets.
It brings production schedules, material availability, fleet movements, and execution feedback
into a shared industrial digital twin.

The Unified Industrial Operations Console is the main entry point.
It lets users run a railway overhaul scenario and follow how work orders, station service,
component transfers, and inventory change over the same simulated timeline.

Production planning defines which work can proceed. The fleet and warehouses determine when the
required components arrive. A shared model makes that dependency visible across the schedule,
workshop map, and inventory records.

![Unified Industrial Operations Console during a live railway overhaul simulation](docs/assets/console_hero.png)

*Live console capture from the discrete railway overhaul simulation. The map, production and AGV timeline, and MES/WMS records show the same paused run.*

## 02. Capabilities

| Capability | What the platform provides | Where it runs |
| --- | --- | --- |
| Production and logistics scheduling | Work-order release, process precedence, station service, and component moves | Unified runtime |
| Heterogeneous fleet dispatch | Vehicle capability matching, pickup and delivery, and task chaining | Unified runtime |
| Shared-aisle traffic | Route planning, reservations, and controlled entry to shared space | Unified runtime |
| MES/WMS and traceability | Inventory, replenishment, bills of materials, and serialized component custody | Unified runtime |
| Motion and docking studies | Motion control, safety filtering, and simulated alignment and handoff | Kinematic and physical simulation |
| Execution interfaces | External simulator and robot-system integration paths | Gazebo, RAWSim-O, ROS 2, and VDA 5050 interfaces |

## 03. Industrial Applications

### Railway freight overhaul

A main overhaul line exchanges components with bogie, wheelset, coupler, and brake-valve sublines.
The digital twin connects disassembly and assembly work to shared transport aisles and warehouse
replenishment.

The schematic places the automated warehouse and component sublines along the shared circulation
spine. The overhaul line sits opposite the sublines, with staging and vehicle parking alongside
it.

![Functional zoning of the simulated railway workshop](docs/assets/workshop_macro_zoning.png)

*Functional zoning schematic derived from the railway workshop simulation map.*

### Automated warehousing and fleet traffic

The automated storage and retrieval system (ASRS) supports material replenishment.
In inventory-constrained runs, warehouse stock and transport availability affect when work can proceed.
Loaded and empty vehicles share the same circulation network.

![Live simulated fleet traffic on the workshop circulation spine](docs/assets/fleet_coordination_demo.gif)

*Loop rendered from a live discrete simulation. Loaded and empty vehicles move through shared aisles, cross junctions, and serve stations.*

### Physical simulation and docking

The physical simulation environment supports studies of workshop geometry, vehicle motion, and handling.
Kinematic docking runs expose the approach, final alignment, and station handoff at a finer time scale.

![Gazebo model of the railway overhaul workshop](results/figures/gazebo_overview.png)

*Gazebo physical simulation environment for the railway overhaul workshop.*

![Simulated approach, alignment, handoff, and departure](docs/assets/docking_simulation.png)

*Kinematic docking simulation showing a controller-driven approach and alignment, a simulated station handoff, and departure.*

## 04. System Architecture

![Five-layer architecture of AMR-Scheduler](docs/assets/system_architecture.svg)

1. **Industrial Operations** joins production planning, MES/WMS, and the digital twin console.
2. **Decision & Optimization** manages release and scheduling decisions and supports learning-augmented search.
3. **Multi-Robot Coordination** assigns transport work and manages paths and shared traffic over time.
4. **Motion & Execution** covers motion control, safety filtering, and docking.
5. **Simulation & Interfaces** connects three execution surfaces with distinct responsibilities.

| Execution surface | Responsibility |
| --- | --- |
| Discrete runtime | Advances the simulation clock and owns session state, production events, inventory, and transport. |
| Physical simulation | Provides separate Gazebo and RAWSim-O environments for execution studies. |
| Robot interfaces | Provide ROS 2 and VDA 5050 integration paths for observations and execution messages. |

## 05. Research Areas

| Domain | Focus |
| --- | --- |
| **Integrated Scheduling** | Joint scheduling of production, process operations, and logistics. |
| **Multi-Robot Coordination** | Coordination of heterogeneous resources and robot fleets. |
| **Spatiotemporal Planning** | Routing and traffic management across shared space and time. |
| **Dynamic Optimization** | Rescheduling with feedback from execution. |
| **Learning-Augmented OR** | Combining learned information with operations research methods. |
| **Industrial Digital Twins** | Industrial simulation, system optimization, and virtual-to-physical integration. |

## 06. Quick Start

Start the **Unified Industrial Operations Console** with Python 3.10 or later.

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).
Select a railway overhaul scenario and the `M2-Std` or `M2-Ext` operational preset, then select
**Start**.

1. Use the live map to follow vehicles and station activity.
2. Use the Gantt view to relate production operations to transport work.
3. Check MES/WMS for work orders, stock, and replenishment. Pause the run to inspect one revision across the views.

| Entry point | How to open it |
| --- | --- |
| Python CLI | `python -m amr_sched --help` |
| Web Console Guide | [Console setup, controls, and API](web/README.md) |
| Architecture Overview | [Runtime and system boundaries](docs/architecture/ARCHITECTURE.md) |
| Physical Simulation / ROS 2 Interfaces | [Platform guides and reference](docs/INDEX.md#part-a-public-platform-guides--reference) |

To compare scenarios, keep the fleet size and workload fixed and change one operating assumption
at a time. Use the model specification to see how the chosen preset affects topology and inventory
behavior.

## 07. Documentation

| Guide | Scope |
| --- | --- |
| [Web Console Guide](web/README.md) | Start and control a session, use the live views, and access the API. |
| [Architecture Overview](docs/architecture/ARCHITECTURE.md) | Runtime state, operational presets, and execution boundaries. |
| [Railway Overhaul Operating Guide](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes and material-flow procedures. |
| [Model Abstraction Specification](docs/MODEL_ABSTRACTION_SPEC.md) | Process topology, resource semantics, and inventory assumptions. |
| [Documentation Index](docs/INDEX.md#part-a-public-platform-guides--reference) | Public platform guides and reference. |

## 08. License & Acknowledgements

AMR-Scheduler is released under the [GNU General Public License v3.0](LICENSE).

The project acknowledges RAWSim-O, OR-Tools, ROS 2, Gazebo, FastAPI, and React.
Their respective terms apply to third-party components.

The demonstrations on this page document discrete, kinematic, and physical simulation.
Robot interfaces provide integration paths.
Hardware commissioning and acceptance require separate site-specific validation.
