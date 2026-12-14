# AMR-Scheduler System Architecture & Design Specification

## 1. System overview

The Unified Industrial Operations Console connects the railway overhaul production model, heterogeneous fleet, IE decision analysis, and MES/WMS projections through `amr_sched.unified_runtime`. `UnifiedSession` owns the authoritative state for each unified run. The legacy Python simulator, unified Rust native workspace, physical simulators, and robot adapters remain decoupled execution components with explicit runtime-track and safety boundaries.

![Five-layer architecture of AMR-Scheduler](../assets/system_architecture.svg)

| Layer | Responsibility | Main implementation |
| --- | --- | --- |
| Industrial Operations | Operate six workbenches (map, congestion heatmap, timelines, work orders, custody, IE sizing, custom maps, and HIL drills) with RBAC and audit export | [Web console](../../web/README.md), [IE workbench](../../amr_sched/unified_runtime/ie_workbench.py), [map registry](../../amr_sched/unified_runtime/custom_map_registry.py), and [MES/WMS store](../../amr_sched/unified_runtime/mes_wms_adapter.py) |
| Decision & Optimization | Model order release, process precedence, capacity upper bounds (`U1/U2/U_tight/Q_max`), dynamic recovery, and learning-augmented search | [Integrated model](../../amr_sched/unified_runtime/integrated_model.py), [capacity bounds](../../amr_sched/unified_runtime/fixed_layout_capacity.py), and [order release](../../amr_sched/unified_runtime/order_release.py) |
| Multi-Robot Coordination | Match transports to capable vehicles, regulate shared corridor admission, plan spatiotemporal routes, and accelerate reservation queries via Rust C-ABI | [Fleet engine](../../amr_sched/unified_runtime/rf_mars_engine.py), [planners](../../amr_sched/planners/), and [unified Rust workspace](../../crates/Cargo.toml) |
| Motion & Execution | Apply continuous headway safety filtering, dual-threshold hysteresis docking, crash-safe SQLite WAL journaling, and component handoff evidence | [Headway safety](../../amr_sched/algorithms/headway_cbf.py), [docking controller](../../amr_sched/algorithms/adaptive_servo_dock.py), [durable journal](../../amr_sched/unified_runtime/durable_journal.py), and [whole-line adapter](../../amr_sched/unified_runtime/whole_line_adapter.py) |
| Simulation & Interfaces | Execute the discrete runtime, 3D physical simulators, or loopback TCP HIL / ROS 2 / VDA 5050 v3.0.1 adapters | [Session](../../amr_sched/unified_runtime/session.py), [HIL transport](../../amr_sched/unified_runtime/hil_transport.py), [live bridge](../../tools/live_bridge/), and [ROS 2 packages](../../tools/ros2/) |

## 2. Unified runtime and state ownership

`UnifiedSession` serializes writes and owns a monotonic simulation clock, the input event queue, the production and fleet engines, and the custody and inventory stores for its run. Each committed `FrameEnvelope` carries a frame sequence, state revision, source provenance, corridor wait heatmap telemetry, and input freshness. Map, Gantt, MES/WMS, IE, and custody views are projections of committed state. The [Web API](../../web/server.py) publishes those revisions over REST and WebSocket with explicit `runtime_track` (`unified` vs. `legacy`) isolation (`409 Conflict` on cross-track mutation); the browser renders projections and submits commands.

In live mode, the runtime advances the discrete clock, processes due events and commands, and publishes the resulting state. Pause holds the committed frontier. Continue requests can include the expected revision. Session checkpoints and crash-safe SQLite WAL logs preserve state across boundary restarts. Offline replay consumes stored frames while preserving planner provenance and traffic counters. External observation mode tracks input freshness and keeps physical actuation disabled by default. See [session](../../amr_sched/unified_runtime/session.py), [clock](../../amr_sched/unified_runtime/clock.py), and [durable journal](../../amr_sched/unified_runtime/durable_journal.py).

The legacy `Simulator` remains available under explicit `legacy` runtime-track isolation for backward compatibility. Its archived transaction owner (`LEGACY_ARCHIVE_FROZEN = True`) rejects unified runtime objects with `TypeError`. [Simulator](../../amr_sched/simulation.py) · [Transaction owner](../../amr_sched/cvcr/transaction.py) · [Auditor](../../amr_sched/cvcr/auditor.py)

## 3. MES/WMS, BOM, custody, and map maturity

- **MES/WMS stores.** Work orders track production progress and warehouse transactions update stock balances. Strict inventory consumes stock when a request can be fulfilled and records a causal hold and replenishment request when stock is insufficient. With ASRS dispatch enabled, live simulated transport receipts drive replenishment and applicable fixture returns. [MES/WMS store](../../amr_sched/unified_runtime/mes_wms_adapter.py) · [Session event processing](../../amr_sched/unified_runtime/session.py)
- **Bills of materials and assignment.** Component requirements and kitting rules govern what can rejoin the main line. Serial-matched requirements bind a component to the assigned wagon; interchangeable requirements accept an eligible unit under the configured kitting mode. [Subline tracker](../../amr_sched/unified_runtime/subline_tracker.py) · [Model abstraction specification](../MODEL_ABSTRACTION_SPEC.md)
- **Custody and lifecycle hygiene.** The custody ledger tracks assigned and observed serials, receipt stages, monotonic restore versions, bounded history, and workpiece retirement (`retire_workpiece()`) so unitless holders never deadlock. [Custody ledger](../../amr_sched/unified_runtime/custody.py) · [Whole-line adapter](../../amr_sched/unified_runtime/whole_line_adapter.py)
- **Honest map maturity (`MV0–MV6`).** Canonical and user-uploaded JSON maps are certified without fabricating missing parking berths, loop connectivity, or vehicle permissions. Fixed-layout authority (`A0_FIXED_STRICT`) enforces authored parking limits and exclusive locks end-to-end. [Map maturity](../../amr_sched/unified_runtime/map_maturity.py) · [Authority](../../amr_sched/unified_runtime/authority.py)

## 4. Operational presets

| Preset | Process topology | Inventory and material movement |
| --- | --- | --- |
| `M2-Lite` | Flat four-branch production | Legacy accounting with ASRS vehicle dispatch disabled |
| `M2-Std` | Flat four-branch production | Strict causal inventory with simulated ASRS vehicle dispatch |
| `M2-Ext` | Nested bogie and wheelset process | Strict causal inventory with simulated ASRS vehicle dispatch |
| `M2-Ext-V4` *(opt-in variant)* | Nested bogie and wheelset process + live five-layer `V400Flags.full_closed_loop()` (`enable_v400=True`) | Strict causal inventory, ASRS dispatch, L1 shadow prices/CONWIP, L2 M4/shadow selector, L3 externality matching, L4 bounded `LNS2-PBS` + `WinkTPG`, and optional W2 per-class battery calendar charging |

The presets share the five-class fleet model, parallel-bay timing, hybrid kitting, and gated admission defaults. Here, ASRS vehicle dispatch describes movement inside the discrete simulation. [Preset definitions](../../amr_sched/unified_runtime/presets.py) · [Model abstraction specification](../MODEL_ABSTRACTION_SPEC.md)

## 5. Security, memory safety, and failure boundaries

- **Rust C-ABI memory and concurrency safety:** Root [crates/Cargo.toml](../../crates/Cargo.toml) unifies `reservation_core`, `spacetime_planner`, and `adaptive_traffic_core` with release `panic = "unwind"` and `overflow-checks = true`. Every `pub extern "C" fn` entry point is panic-guarded (`ffi_guard!` / `catch_unwind`), bounds/finite validated, paired with matching destructors, and protected across threads by Rust `Mutex` and Python `RLock`. `v4.1.0` adds fail-closed `Mutex<Option<State>>` poison latches with explicit `atc_ctx_is_poisoned()` / `atc_ctx_recover_reset()` recovery, native checked MVCC reservation epochs (`RES_ERR_EPOCH_MISMATCH = -4101`), and `phys_shield` V2 (`CHeavyDynamicsParamsV2`) enforcing friction-circle braking (including wet/oil floor $\mu = 0.15$), ZMP lateral-acceleration limits, and dynamic moving-obstacle quadratic safety envelopes. Planar safety shielding uses a stack fast path up to 64 obstacles, dynamic `Vec` up to 4,096, and fails closed above 4,096 or on non-finite inputs. [Native ABI record](decisions/001_cdylib_ctypes_architecture.md) · [Engineering lints](../../Tests/test_repo_engineering_lints.py)
- **Control-plane, console rendering, and transport hardening:** The Web API defaults to loopback (`127.0.0.1`), enforcing Bearer operator/viewer RBAC, WebSocket `1008` authentication, explicit CORS allowlists (wildcard rejected), rate limiting, bounded session quotas, loopback SSRF checks on `/api/live/attach`, sanitized errors, and a `< 55,000 B` WebSocket wire budget (serving `GET /api/runs/{run_id}/v400` and R3 projections via revision-pinned HTTP). `v4.1.0` decouples the React shell from the 60 fps canvas loop via an imperative `onLiveFrame` channel, bounded monotonic interpolation, and offscreen static-layer caching to eliminate frame stutter and ghosting, while running legacy simulation stepping off the ASGI event loop. Fleet TCP streaming uses bounded per-client send queues (`Queue(maxsize=32)`) and dedicated writer threads. [Security policy](../../SECURITY.md)
- **Commitment and stranded-vehicle recovery:** Irrevocable execution tiers prevent illegal preemption of picked/executing moves, while stranded-carrier immobilization (`immobilize_carrier()`) blocks affected corridors, rolls back pre-departure peers, and requires constant-time authenticated clearance. [Commitment guard](../../amr_sched/unified_runtime/commitment_guard.py) · [Transaction and audit record](decisions/002_transaction_auditor_data_flow.md)

## 6. Cross-language interoperability and execution boundaries

| Interface | Integration |
| --- | --- |
| Python ↔ Rust | Panic-guarded, thread-safe C-ABI bindings for [reservation tables](../../crates/reservation_core/), [spatiotemporal planning](../../crates/spacetime_planner/), and [adaptive traffic / planar CBF kernels](../../crates/adaptive_traffic_core/) |
| Python ↔ C++ | Optional motion and docking kernels exposed through C-ABI providers with explicit provenance and Python fallback. [Provider registry](../../amr_sched/unified_runtime/algorithm_registry.py) |
| Python ↔ C# | Non-blocking TCP JSON Lines live-twin stream and a separate RAWSim-O integration interface for robotic mobile fulfillment. [Protocols](../../PROTOCOLS.md) · [Live integration](../../interop/LIVE.md) |
| ROS 2 / Gazebo | ROS 2 packages and fail-closed bridges (`actuation_enabled=False`) for 1:25 workshop simulation, motion control, and external execution studies. [Gazebo integration](../../tools/ros2/amr_gazebo_guard/) · [Docking servo](../../tools/ros2/wheelset_axis_servo/) |
| ROS 2 / VDA 5050 | VDA 5050 `v2.0`–`v3.0.1` (`uagv/v2`, `uagv/v3`, `instantActions`, `zoneSet`, `retain=True` denial, `actuation_enabled=False` hard gate) and five-domain disconnect reconciliation (`reconcile_disconnect()`). [HIL transport](../../amr_sched/unified_runtime/hil_transport.py) · [VDA 5050 MQTT adapter](../../amr_sched/integration/vda5050_mqtt_adapter.py) · [Physical closed loop](../../amr_sched/unified_runtime/physical_closed_loop.py) |
| Industrial PLC / MES-WMS | Fail-closed read-only OPC UA safety PLC adapter (`PLC_STALE_INTERLOCK` / `PLC_ESTOP_ACTIVE` / `PLC_READ_FAULT`) and SQLite WAL idempotent MES/WMS REST outbox (loopback-default). [OPC UA adapter](../../amr_sched/integration/opcua_adapter.py) · [MES/WMS outbox](../../amr_sched/integration/mes_wms_rest_outbox.py) |

The discrete runtime evaluates scheduling and material flow. Gazebo and RAWSim-O provide separate simulation environments for motion and fulfillment studies. Hardware status remains `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` with `actuation_enabled = False` across every control boundary; on-site commissioning requires independent safety interlocks and site-specific validation. [Commissioning guide](../ONSITE_ROBOT_COMMISSIONING_GUIDE.md)

[Documentation index](../INDEX.md) · [SBOM](../THIRD_PARTY_SBOM.cdx.json)
