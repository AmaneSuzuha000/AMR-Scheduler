# Stage G0/G1 Process-Timing & Component-Multiplicity Credibility Audit

> **Base Commit**: `50aed28` (`M2-Ext`, `nested_blocks`, `railway03_slp` live trace audit)
> **Purpose**: Establish strict scientific honesty around process durations, per-wagon component multiplicity, turnaround definitions, and the three-tier timing benchmark contract (`T0 Historical` / `T1 Industry-Informed` / `T2 Site-Calibrated`).

---

## 1. Live Runtime Trace Audit (`railway03_slp`, `M2-Ext`, `causal_rework=False`, `Wagon 0`)

Direct execution of `UnifiedSession.from_preset(..., preset='M2-Ext-Unified', causal_rework=False)` confirmed the exact runtime effective durations and job multiplicity:

| Stage / Branch | Runtime Source in `50aed28` | Observed `Wagon 0` Duration | Frozen G4 Bundle Value (`railway03`) | Audit Finding |
| --- | --- | ---: | ---: | --- |
| `disassembly` | `kitting_dag.py` triangular `(420, 540, 720)` s | `609 s` (`10.15 min`) | `900 s` (`15 min`) | **Divergence confirmed**: runtime uses `kitting_dag.py`, not G4 JSON |
| `coupler` | `kitting_dag.py` triangular `(800, 1050, 1450)` s | `1,054 s` (`17.57 min`) | `1,020 s` (`17 min`) | Parametrized research assumption |
| `brake_valve` | `kitting_dag.py` triangular `(500, 750, 1050)` s | `839 s` (`13.98 min`) | `600 s` (`10 min`) | **P0 Calibration Risk**: 120-type air brake valve assembly alone ~`40 min` (+ test bench) in public Lanzhou West depot reports |
| `wheelset` (18 serial stages) | `session.py:_wheelset_device_work()` splitting G4 blocks + `15 s` defaults + `10 s` transfers | `2,295 s` pure work (`38.25 min`); `2,485 s` (`41.42 min`) total subline occupancy | `2,250 s` (`37.5 min`) pure blocks | Parametrized model (not site time-study); public Sujiatun depot digital line reports ~`100 min` end-to-end flow (including transfers/queues) |
| `bogie` (nested outer envelope) | `bogie_disassemble (30%) + max(bogie_core 30%, wheelset) + bogie_reassemble (40%)` + `360 s` nested overhead | `4,777 s` (`79.62 min`) total elapsed | `12 + 10 + 14 = 36 min` pure blocks | Includes waiting for nested `wheelset` return |
| `assembly` | `kitting_dag.py` triangular `(540, 720, 960)` s | `799 s` (`13.32 min`) | `1,080 s` (`18 min`) | **Divergence confirmed**: runtime uses `kitting_dag.py` |
| **Total Single-Wagon Flow** | Uncontested, zero rework | **`7,160 s` (`119.3 min`)** | — | Model-conditional (`T0`) only |

---

## 2. Component Multiplicity Audit (`Wagon 0` Transport & Subline Jobs)

Direct trace of `eng.jobs` for `Wagon 0` confirms **`8` wagon-level aggregated transport legs** per wagon:
- `1× bogie outbound` + `1× bogie return` (`2` legs)
- `1× wheelset nested_outbound` + `1× wheelset nested_return` (`2` legs; single `WS-W{wid}` workpiece token through `WholeLineAdapter`)
- `1× coupler outbound` + `1× coupler return` (`2` legs)
- `1× brake_valve outbound` + `1× brake_valve return` (`2` legs)

**Confirmed Modeling Boundary**:
- A physical 4-axle railway freight car carries `2` bogies, `4` wheelsets, `2` coupler/draft-gear sets, and `1` main brake valve.
- In `T0 (Historical)`, each wagon's component branch is modeled as a **car-set aggregate** (`1` logical transfer & `1` bay occupancy per branch).
- Therefore, under `50 wagons/day`, real physical unit demand when `100%` of units enter sublines (`p_k = 1.0`) is `100` bogies, `200` wheelsets, `100` couplers, and `50` brake valves. By the dedicated-stage necessary capacity formula:
  $$m_k \ge \left\lceil \frac{50 \cdot q_k \cdot p_k \cdot \mathbb{E}[t_k]}{60 \cdot H \cdot \eta_k} \right\rceil$$
  for wheelsets (`q_k = 4`, `p_k = 1.0`, `E[t_k] = 37.5 min`, `H = 16 h`, `eta_k = 0.85`), aggregate equipment load is `125.0 machine-hours/day` (`>= 10` aggregate station-equivalents across dedicated stages, or `4.80 min/wheelset` takt).
- **Stage G Rule**: Never present `T0` car-set throughput or the `77–99 min` `compute_production_ceiling` bound as an empirically site-calibrated real-depot physical lower bound! Label all `T0` bounds strictly as **model-conditional lower bounds under frozen `T0` car-set parameters**, and add a **`T1: Industry-Informed` sensitivity tier** (elevated `brake_valve` `40–55 min`, wheelset `60–90 min`, and stress-tested transport/bay demand multipliers) without mutating frozen `T0` assets.

---

## 3. Three-Tier Timing Contract & Three-Metric Turnaround Reporting

| Tier | Name | Definition & Purpose |
| --- | --- | --- |
| **`T0`** | **Historical Frozen** | Existing `kitting_dag.py` + `M2-Ext` + frozen `scenes/benchmarks/v1/**` (`0 diff`) — ensures 100% continuity & reproducibility across Stage A–G |
| **`T1`** | **Industry-Informed Sensitivity** | Opt-in workload/duration profile incorporating public depot evidence (`brake_valve` `40–55 min` full overhaul+test, heavier `wheelset` flow `60–90 min`, tighter bay/fleet stress) to verify Stage G unified algorithm robustness beyond `T0` |
| **`T2`** | **Site-Calibrated (Future Field Deployment)** | Reserved for actual depot MES logs, equipment cycle records, and car-model BOMs (explicitly marked *not yet acquired* in this repository) |

**Mandatory Three-Definition Turnaround Reporting** (reported side-by-side in all Stage G experiments):
1. **Formal Overhaul Cycle**: `assembly_completed_s - disassembly_start_s` (formal depot shop-floor definition).
2. **System Flow Time**: `assembly_completed_s - exogenous_arrival_s` (strict anti-gaming metric; prevents release throttling from inflating 3h compliance).
3. **External Queue Wait**: `disassembly_start_s - exogenous_arrival_s`.
