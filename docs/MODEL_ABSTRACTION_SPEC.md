# Model Canonicalization & Abstraction Specification

> **Purpose**: Define a **Minimum Sufficient Model** for integrated industrial production logistics and multi-AGV scheduling grounded in standard operations research literature and railway freight overhaul workflows—specifying which industrial constraints are explicitly modeled, which are parameterized or aggregated, and which are excluded.

---

## 1. Modeling Foundations & Literature Alignment

| Reference | Problem Domain | Explicitly Modeled Entities | Deliberately Aggregated / Excluded | Platform Modeling Implications |
| :--- | :--- | :--- | :--- | :--- |
| **EJOR 2024** (Berterottière et al., `10.1016/j.ejor.2023.07.036`) §3.1–3.2 | FJSP + finite transport resources | Production operations, precedence, alternative machines, **explicit transport operations**, finite AGVs, **empty repositioning** | Uniform travel speed, internal machine setup motion | Transport is never a fixed constant delay; **ASRS consumable replenishment and empty-fixture returns generate physical transport jobs consuming fleet and corridor capacity**. |
| **IEEE RA-L 2021** (Chen et al., `10.1109/LRA.2021.3074883`) §3 | Heterogeneous capacity-constrained MAPD | Release times, origin-destination pairs, payload classes, conflict-free routing delay, empty/loaded/docking cost | Constant speed planning; low-level motor dynamics decoupled into motion control | Establishes the upper-layer dispatch cost structure $c_{aj}=T_{\text{empty}}+T_{\text{loaded}}+T_{\text{dock}}+T_{\text{traffic}}$ while keeping low-level servo control decoupled. |
| **AAAI 2021** (Li et al., RHCR) | Lifelong large-fleet MAPF | Finite rolling-horizon corridor conflicts, continuous task arrival stream, collision-free switching | No global long-horizon optimality guarantee; no multi-level assembly BOM | Supports standalone high-concurrency traffic scalability testing isolated from shop-floor assembly rules. |
| **Logistics Research 2018** (Merschformann et al., RAWSim-O) §2.1, §3.1 | Modular warehouse robot discrete simulation | Decoupled order allocation, task generation, storage, dispatch, and path planning modules | Optional idealized energy or simplified actuation | Validates modular `UnifiedRuntime` architecture, pluggable algorithm registries, and explicit fidelity tiers. |
| **CJME 2025** (`10.1186/s10033-025-01281-z`) §3.2 | Three-stage assembly FJSP + AGV | Machining–transport–assembly structure with **hard kitting synchronization before final assembly** | Homogeneous AGVs, constant velocity, simplified docking | Models explicit kitting joins, nested bogie–wheelset subline coupling, and stockout gating. |
| **Public Process References** (`CN1939785A`, `CN111340440A`) | Railway freight wagon & component overhaul workflows | Main-line disassembly/reassembly paired with independent bogie, wheelset, coupler, and brake-valve sublines, NDT re-inspection, and serialized traceability | Site-specific fixtures and manual bay ergonomics | Provides an open domain reference for workshop topology and process precedence under explicit scenario assumptions. |

---

## 2. Core Mathematical Objects & Scheduling-Relevant Operation Blocks

### 2.1 Nine Core Modeling Objects

1. **`Job` (Wagon Work Order)**: `wagon_id`, `release_s`, maintenance profile, estimated critical-path processing time, and `scenario_due_offset_s = 10,800 s` as a reference research assumption. Plant due dates follow $D_j = R_j + \mathrm{SLA}(\text{vehicle\_type}, \text{repair\_level}, \text{condition}, \text{shift})$.
2. **`Component / BOM` (Workpiece & Identity)**: `bogie`, `wheelset`, `coupler`, `brake_valve`, and consumables carrying either `expected_serial` (serial-matched) or interchangeable pool eligibility.
3. **`DAG + Conditional` (Process Precedence & Branching)**: Disassembly, parallel overhaul branches, nested sublines, four-way kitting join at final assembly, bounded NDT rework (`max_visits <= 1`), and wrong-serial rejection.
4. **`Resource` (Production Bays)**: Serial/parallel bay slot capacity `cap`, shift calendar availability, and fault/outage intervals (`bay_outage`).
5. **`Pickup & Delivery` (Physical Transport Demand)**: Independent transport demand registration (cross-line outbound, cross-line return, ASRS consumable replenishment, empty-fixture return) closed by verified `CustodyStore` `DELIVERY_RECEIPT` records.
6. **`Agent` (Heterogeneous AGV)**: Five-class capability matrix (`NON_NESTED_CLASSES`), loaded/empty spatiotemporal reservations, charging/parking berths, and chained dispatch.
7. **`Graph` (Workshop Road Network)**: Corridor following resources, boundary conflict locks, zone-to-aisle decomposition, and temporary lane closures (`lane_closure`).
8. **`Inventory` (Warehouse & Line-Side Stock)**: `strict_causal` non-negative conservation ledger, safety-stock thresholds, `STOCKOUT_HOLD` gating, and automatic `REPLENISH -> ASRS AGV` dispatch.
9. **`Event` (Execution Feedback & Disturbances)**: Station start/finish timestamps, dock handoff evidence, kinematic speed/delay perturbations, and atomic checkpoint/rollback recovery.

### 2.2 Scheduling-Relevant Operation Blocks Across the Four Sublines

Guiding rule: **Adjacent physical steps without intervening bay release, cross-line AGV transfer, or conditional branching are aggregated into one operation block; any boundary affecting station contention, kitting joins, or AGV dispatch is modeled explicitly.**

| Subline | Modeling Strategy | Operation Blocks |
| :--- | :--- | :--- |
| **`bogie`** | 3 blocks under `nested_blocks`; single block under `flat_4branch` | `bogie_disassemble` (triggers wheelset outbound) → `bogie_core_service` (gated by strict `brake_shoe` stock, parallel with wheelset overhaul) → `bogie_reassemble` (joins returning wheelset) |
| **`wheelset`** | Reuses 18-stage `WholeLine` kernel under `realistic_g4` | `identify_open` → `prepare_ndt` ↔ `ndt` (rework ≤ 1) → parallel `lathe_a/b` pool → `wipe_grease` → `bearing_press` (consumable-gated) → `finish` |
| **`coupler`** | Shared station + parallel slots + pool substitution | `to_coupler` AGV → `coupler_overhaul` (independent start/end queue contention) → `to_mainline` AGV |
| **`brake_valve`** | Test-bench capacity + pool substitution / rework | `to_valve` AGV → `valve_overhaul` (independent start/end bench contention) → `to_mainline` AGV |

**Scenario parameters**: `50 wagons/day`, the `180 m × 110 m` workshop footprint, and the 18-stage wheelset flow are reference research assumptions, not universal freight-car regulations or plant quotas.

**Topology hierarchy**: `nested_blocks` (`M2-Ext`) captures industrial nesting in which wheelset overhaul branches from bogie disassembly and rejoins at bogie reassembly. `flat_4branch` (`M2-Std` / `M2-Lite`) is a simplified research abstraction for algorithm comparison.

---

## 3. Core Runtime Semantics

1. **Independent Transport Coverage Accounting**: `SublineTracker` tracks required transports as an independent denominator and verified `DELIVERY_RECEIPT` handoffs as the numerator (`cross_line_coverage_ratio`, `completed_wagon_coverage_ratio`), returning `None` when zero transports are required rather than a vacuous `1.0`.
2. **Strict Causal Inventory**: `wms_inventory_mode='strict_causal'` combined with `asrs_physical_dispatch=True` enforces non-negative material conservation, halts starved bays on `STOCKOUT_HOLD`, and dispatches physical ASRS replenishment vehicles before resuming work.
3. **Full-Horizon Processing & Shift Timing**: `realistic_g4` preserves full-length subline processing intervals coupled with upstream order-release control (`order_release.py`) for 24 h and multi-day steady-state operation.
4. **Execution-Feedback Coupling**: Kinematic docking (`AdaptiveServoDock`) and motion safety guards (`MetricShield`) reflect real alignment geometry and disturbances rather than constant-delay placeholders.

---

## 4. Operational Model Presets

| Preset | Configuration | Intended Use |
| :--- | :--- | :--- |
| **`M2-Lite`** | `flat_4branch` + `legacy_accounting` + `asrs_physical_dispatch=False` | Lightweight functional testing and legacy compatibility |
| **`M2-Std`** | `flat_4branch` + `realistic_g4` + `strict_causal` + `asrs_physical_dispatch=True` | Standard full-workshop simulation with strict inventory and ASRS dispatch |
| **`M2-Ext`** | `nested_blocks` (3-stage bogie + nested wheelset join) + `realistic_g4` + `strict_causal` + `asrs_physical_dispatch=True` | High-fidelity nested process and subline coupling simulation |
| **`M2-Ext-V4`** | `M2-Ext` + live five-layer closed-loop control (`enable_v400=True`) | Full closed-loop bottleneck control, parallel-bay scheduling, per-class battery calendar, and native Rust spatiotemporal coordination |

## 5. Model Scope Boundary

| Explicitly modeled | Deliberately excluded / out of scope |
| :--- | :--- |
| Freight-car component intralogistics; nested bogie/wheelset and coupler/brake-valve sublines; kitting joins; ASRS replenishment; heterogeneous five-class fleet; spatiotemporal reservations; kinematic safety shield | Car-body structural welding, painting, and marking; crew HR and shift rostering; overhead-crane rigging; single-car pneumatic brake testing; ERP scrap and procurement; onsite PLC / ISO 3691-4 site commissioning |

`brake_valve` represents transport to and from a valve bench. It does not model all external brake rigging.

## 6. Mathematical Bound & Price Semantics Note

Restricted-path CP-SAT exact models provide an upper bound for minimization. For maximization, they provide a feasible lower bound or restricted-domain `solver_ub`. Neither is a global lower bound for the unrestricted dynamic problem. Only a true constraint relaxation yields a lower bound for minimization.

V400 `shadow_prices` are congestion externality prices (heuristic resource scarcity scores) updated by dual-inspired heuristics. They are not proven convergent Lagrangian multipliers for the discrete, non-convex rolling problem.

## 7. Feature Admission Principle

Any proposed modeling addition should clearly answer: (1) which scheduling decision changes, (2) which feasibility constraint or resource contention tightens, (3) which operational metric responds, and (4) why existing objects cannot capture it. Details with no decision impact remain parameterized or excluded.
