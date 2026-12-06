# AMR-Scheduler System Architecture & Design Specification

## 1. System overview

The Unified Industrial Operations Console connects the railway overhaul model, fleet, and MES/WMS projections through `amr_sched.unified_runtime`. `UnifiedSession` owns the authoritative state for each unified run. The legacy Python simulator, native reservation and planning libraries, physical simulators, and robot adapters remain separate execution components.

![Five-layer architecture of AMR-Scheduler](../assets/system_architecture.svg)

| Layer | Responsibility | Main implementation |
| --- | --- | --- |
| Industrial Operations | Display and operate a session through the map, timelines, work orders, and inventory | [Web console](../../web/README.md) and [MES/WMS store](../../amr_sched/unified_runtime/mes_wms_adapter.py) |
| Decision & Optimization | Model release, process precedence, dispatch, and execution feedback. Research solvers can share the underlying problem abstractions. | [Integrated model](../../amr_sched/unified_runtime/integrated_model.py) and [order release](../../amr_sched/unified_runtime/order_release.py) |
| Multi-Robot Coordination | Match transports to capable vehicles, plan routes, and manage reservations and admission | [Fleet engine](../../amr_sched/unified_runtime/rf_mars_engine.py), [planners](../../amr_sched/planners/), and [reservation core](../../crates/reservation_core/) |
| Motion & Execution | Apply headway checks, confirm docking evidence, and model component transfer | [Headway safety](../../amr_sched/algorithms/headway_cbf.py), [docking controller](../../amr_sched/algorithms/adaptive_servo_dock.py), and [whole-line adapter](../../amr_sched/unified_runtime/whole_line_adapter.py) |
| Simulation & Interfaces | Execute the discrete model or exchange data with external execution systems | [Session](../../amr_sched/unified_runtime/session.py), [live bridge](../../tools/live_bridge/), [RAWSim-O](../../RAWSimO.Core/), and [ROS 2 packages](../../tools/ros2/) |

## 2. Unified runtime and state ownership

`UnifiedSession` serializes writes and owns a monotonic simulation clock, the input event queue, the production and fleet engines, and the custody and inventory stores for its run. Each committed `FrameEnvelope` carries a frame sequence, state revision, source provenance, and input freshness. Map, Gantt, MES/WMS, and custody views are projections of committed state. The [Web API](../../web/server.py) publishes those revisions over REST and WebSocket; the browser renders the projections and submits commands.

In live mode, the runtime advances the discrete clock, processes due events and commands, and publishes the resulting state. Pause holds the committed frontier. Continue requests can include the expected revision. A session checkpoint captures the clock, queues, and model state for restoration by the same session owner. Offline replay consumes stored frames. External observation mode tracks input freshness and marks physical actuation as deferred. See the [session](../../amr_sched/unified_runtime/session.py) and [clock](../../amr_sched/unified_runtime/clock.py).

The legacy `Simulator` continues to own task, pose, and reservation state for legacy runs. Its commitment transaction owner validates snapshot consistency, tick order, in-transit constraints, and route feasibility before applying a candidate. A separate auditor checks recorded trajectories and time ordering. [Simulator](../../amr_sched/simulation.py) · [Transaction owner](../../amr_sched/cvcr/transaction.py) · [Auditor](../../amr_sched/cvcr/auditor.py)

## 3. MES/WMS, BOM, and custody

- **MES/WMS stores.** Work orders track production progress. Warehouse transactions update stock balances. Strict inventory consumes stock when a request can be fulfilled and records a causal hold and replenishment request when stock is insufficient. With ASRS dispatch enabled, live simulated transport receipts drive replenishment and applicable fixture returns. [MES/WMS store](../../amr_sched/unified_runtime/mes_wms_adapter.py) · [Session event processing](../../amr_sched/unified_runtime/session.py)
- **Bills of materials and assignment.** Component requirements and kitting rules govern what can rejoin the main line. Serial-matched requirements bind a component to the assigned wagon. Interchangeable requirements can accept an eligible unit under the configured kitting mode. [Subline tracker](../../amr_sched/unified_runtime/subline_tracker.py) · [Model abstraction specification](../MODEL_ABSTRACTION_SPEC.md)
- **Custody and execution evidence.** The custody ledger tracks assigned and observed serials and their handoffs. Receipt stages record dispatch and receiving evidence. Simulation can generate device observations and apply the same receiving-side evidence checks used by the runtime boundary. [Custody ledger](../../amr_sched/unified_runtime/custody.py) · [Whole-line adapter](../../amr_sched/unified_runtime/whole_line_adapter.py)

## 4. Operational presets

| Preset | Process topology | Inventory and material movement |
| --- | --- | --- |
| `M2-Lite` | Flat four-branch production | Legacy accounting with ASRS vehicle dispatch disabled |
| `M2-Std` | Flat four-branch production | Strict causal inventory with simulated ASRS vehicle dispatch |
| `M2-Ext` | Nested bogie and wheelset process | Strict causal inventory with simulated ASRS vehicle dispatch |

The presets share the five-class fleet model, parallel-bay timing, hybrid kitting, and gated admission defaults. Here, ASRS vehicle dispatch describes movement inside the discrete simulation. [Preset definitions](../../amr_sched/unified_runtime/presets.py) · [Model abstraction specification](../MODEL_ABSTRACTION_SPEC.md)

## 5. Operational data and failure boundaries

The Python layer owns scheduling policy and the runtime's state transitions. Native planners return candidate routes against reservation state. The runtime owns admission and the decision to apply a candidate. Resource checks at the motion boundary and receiving-side evidence checks at the handoff boundary are applied after planning. External backend telemetry is an observation input with identity and freshness. [Fleet engine](../../amr_sched/unified_runtime/rf_mars_engine.py) · [Session data model](../../amr_sched/unified_runtime/models.py)

Legacy commitment repair retains the transaction-and-audit design. A rejected candidate leaves the committed route and reservations in force. Native handles cross the Python boundary through a C ABI, and the binding layer owns their lifetime. [Native ABI record](decisions/001_cdylib_ctypes_architecture.md) · [Transaction and audit record](decisions/002_transaction_auditor_data_flow.md)

## 6. Cross-language interoperability and execution boundaries

| Interface | Integration |
| --- | --- |
| Python ↔ Rust | C ABI bindings for [reservation tables](../../crates/reservation_core/), [spatiotemporal planning](../../crates/spacetime_planner/), and [adaptive traffic kernels](../../crates/adaptive_traffic_core/) |
| Python ↔ C++ | Optional motion and docking kernels exposed through C ABI providers. The runtime records provider provenance and can use Python implementations. [Provider registry](../../amr_sched/unified_runtime/algorithm_registry.py) |
| Python ↔ C# | TCP JSON Lines live-twin stream and a separate native RAWSim-O backend for robotic mobile fulfillment. [Protocols](../../PROTOCOLS.md) · [Backend](../../tools/rawsimo_native_backend/) |
| ROS 2 / Gazebo | ROS 2 packages and bridges for simulated observations, motion control, and external execution studies. [Gazebo integration](../../tools/ros2/amr_gazebo_guard/) · [Docking servo](../../tools/ros2/wheelset_axis_servo/) |
| ROS 2 / VDA 5050 | Scenario navigation graph and adapters at the external execution boundary. [Navigation graph](../../scenes/benchmarks/v1/railway03/ros2_vda5050_nav_graph.json) · [Live bridge](../../tools/live_bridge/) |

The discrete runtime evaluates scheduling and material flow. Gazebo and RAWSim-O provide separate simulation environments for motion and fulfillment studies. External observations can update the console through its observation interfaces. Physical actuation is disabled in unified session frames. Any hardware commissioning requires independent execution authorization, watchdog and interlock verification, and site-specific acceptance.

[Research portfolio](../../RESEARCH_PORTFOLIO.md) · [Asset inheritance record](../ASSET_INHERITANCE.md)
