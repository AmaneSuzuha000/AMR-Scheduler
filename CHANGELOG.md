# Changelog

All notable public platform releases for **AMR-Scheduler** are documented in this file.

## [4.1.0] - 2026-12-14

### Added & Improved
- **Live Five-Layer Closed-Loop Runtime (`M2-Ext-V4`)**: Wired L1 causal bottleneck control & congestion shadow pricing, L2 parallel-bay joint scheduling & execution-constrained safe repair, L3 unified five-class fleet matching & per-class physical battery calendar charging, L4 exact Rust SIPP / bounded `LNS2-PBS` / active `WinkTPG` / Hopcroft–Karp corridor evacuation, and L5 physical safety shielding directly into the live unified runtime.
- **Rust Physical Safety Shield V2 & Native MVCC Reservations**: Upgraded `adaptive_traffic_core` with dynamic friction-circle braking (including wet/oil workshop floor $\mu = 0.15$), ZMP lateral-acceleration ceilings, fail-closed `Mutex` poison recovery latches, and checked integer MVCC reservation epochs (`RES_ERR_EPOCH_MISMATCH = -4101`) in `reservation_core`.
- **Fail-Closed Industrial Protocol Adapters**: Added read-only OPC UA safety PLC interlock adapter (`PLC_STALE_INTERLOCK` / `PLC_ESTOP_ACTIVE` / `PLC_READ_FAULT`), VDA 5050 v3.0.1 MQTT adapter (`uagv/v3/`, `retain=True` rejection, hard `actuation_enabled=False` gate), and SQLite WAL idempotent MES/WMS REST outbox.
- **Zero-Stutter 60 fps Console Rendering**: Decoupled high-frequency WebSocket canvas rendering from React shell re-renders with imperative live-frame delivery, bounded monotonic interpolation, offscreen static-layer caching, and lifecycle-safe pause/resume status synchronization.
- **Wheelset Subline Topology (`wheelset_workshop_v2`)**: Separated one-way `IN` (unload) and `OUT` (load/return) bay ports across the `123`-node / `274`-edge `MV5` wheelset workshop topology.

## [4.0.0] - 2026-12-14

### Added
- **Five-Layer Architecture Integration**: Unified L1–L5 closed-loop runtime architecture with strict-causal MES/WMS custody, corridor evacuation, and per-class docking support.
- **Wheelset Subline & Full-Line Coordination**: Expanded `wheelset_workshop_v2` flow-line topology and multi-subline (`bogie`, `wheelset`, `coupler`, `brake_valve`, `asrs_warehouse`) coordination workflows.

## [3.3.0] - 2026-12-13

### Added
- **Parallel-Bay Joint Scheduling & Counterfactual Gating**: Added online parallel-bay RCPSP evaluation with isolated counterfactual validation and strict commitment-tier protection.
- **Supply-Chain & Security Hardening**: Added CycloneDX 1.5 SBOM verification, strict benchmark asset SHA-256 manifest checks, and expanded Rust FFI panic-guard lints.

## [3.2.0] - 2026-12-12

### Added & Verified
- **Revision-Pinned HTTP Projections & Wire-Frame Budget**: Moved causal bottleneck forecasts and fleet/battery/occupancy projections to revision-pinned HTTP endpoints while preserving the live WebSocket frame budget across `railway03_slp`, `Workshop-F`, `MAP01_v2`, and `wheelset_workshop_v2` (`effective_config` returned for every run).
  - Measured 24-AGV `railway03_slp` four-job wire baseline: `720,035 B` full-frame JSON reduced to `54,752 B` (`13.15×`), with eight-job and 20-job frames at `103,904 B` and `141,739 B`.
  - Measured 100-AGV `Workshop-F` headless browser canvas paint: ~60 fps with `0.40 ms` p95 paint time.
- **Corridor Evacuation & Five-Domain HIL Recovery**: Added Hopcroft–Karp corridor evacuation and crash-safe SQLite WAL disconnect reconciliation.

## [3.1.0] - 2026-12-11

### Added
- **Three-Tier Parameter Console**: Added structured configuration tiers, `effective_config` provenance, and diagnostic scenario separation in the web console.

## [3.0.0] - 2026-12-11

### Added
- **Unified Industrial Operations Console**: Consolidated six browser workbenches (Overview, Workshop Studio, Engineering Studio, Production Scheduling, Fleet Management, Analytics & Benchmarking), guided showcase workflows, `MV0–MV6` honest map maturity certification, IE capacity bounds, and fail-closed loopback TCP HIL drills (`actuation_enabled = false`).
- **Unified Rust C-ABI Workspace**: Combined `reservation_core`, `spacetime_planner`, and `adaptive_traffic_core` under one Cargo workspace with `panic = "unwind"`, `overflow-checks = true`, and panic-guarded C-ABI bindings.
