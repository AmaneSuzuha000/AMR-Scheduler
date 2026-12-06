<div align="center">

# AMR-Scheduler

**A multi-fidelity research & engineering platform for high-takt industrial intralogistics, heterogeneous multi-robot coordination, and intelligent operations.**

*From workshop production takt and fleet scheduling to bounded-waiting traffic coordination, continuous safety filtering, and autonomous docking.*

[![CI](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg)](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml)
[![Release](https://img.shields.io/badge/Release-v2.5.0-0ea5e9)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-Native%20Core-DEA584?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![ROS 2](https://img.shields.io/badge/ROS_2-Humble-22314E?logo=ros&logoColor=white)](https://docs.ros.org/en/humble/)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

**English** · [简体中文](README_zh.md)

[Research architecture](#research-tracks) · [Platform](#platform-architecture) · [Evidence](#research-evidence) · [Quick start](#quick-start) · [Roadmap](#development-roadmap)

</div>

---

## Overview

AMR-Scheduler is a multi-fidelity research and systems infrastructure for autonomous mobile robots (AMRs), industrial intralogistics, and production–transport co-optimization. Rather than binding a simulator to a single algorithm, it connects **operations research, structured learning, bounded-waiting traffic coordination, and continuous physical execution** across a shared layered architecture.

Its flagship application domain is **high-takt, plan-driven railway freight wagon maintenance intralogistics** — represented by both the parametric four-component `RF-MARS` workshop benchmark (bogie, wheelset, coupler, and brake valve lines) and the video-referenced `MAP-02 v2` wheelset line execution stack (`tools/wheelset_scene/`). All studies explicitly separate simulation-based F1/F2 verification from real-factory F3 calibration and hardware deployment, documenting negative findings, boundary regimes, and formal falsifiers alongside positive results.

<p align="center">
  <img src="results/figures/animation.gif" alt="Workshop multi-robot simulation" width="92%" />
</p>
<p align="center"><sub>Existing workshop simulation visualization; not a recording of a physical robot fleet.</sub></p>

| **`v2.5.0` · Model Canonicalization, Multi-Day Joint Closure & Causal WMS** | **Multi-Fidelity Execution Backends** | **Reproducible 193-Run & 7-Day Steady-State Verification** |
| :---: | :---: | :---: |
| [Grand Plan](docs/GRAND_PLAN.md) · [Abstraction Spec](docs/MODEL_ABSTRACTION_SPEC.md) · `M2-Std` (`flat_4branch`, `strict_causal` WMS + ASRS AGV, `nested_blocks` `M2-Ext`, L6 `order_release.py` + `CONWIP`) & SOP | Python · Native Rust · C++17 · `RAWSimO.Core` · Gazebo 11 · ROS 2 | `193` 100-AGV F1/F2 runs (`paced_window_1x`: `50.00/50` & **`100.0% <=3h`**; `72h/168h_uniform_1x` steady state `50.00–50.11/day`, `100.0% <=3h`, `0` col/dl) |

## Research tracks

The repository organizes work across four active decision layers plus two frozen foundational tracks:

| Layer / Track | Core problem & methods | Latest verified milestone | Evidence entry |
|---|---|---|---|
| **L4 · Production & Heterogeneous Fleet Dispatch** | Scarcity-aware, structure-guided linear ADP (`SG-LADP` / `CA-SG-LADP`) with Fork-Join kitting marginals, plus frozen historical `Track B` (`CoRe-Sched`) | **`v2.0.0–v2.1.0`**: `4/4` Holm on `6001..6030` (`+0.607` kits vs OR); in-domain workshop transfer (`8101..8130`) lifts `<=3 h` compliance `+19.04 pp` (`70.01% -> 89.05%`) | [v2.0 L4](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [v2.1 L4](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) |
| **L3 · Bounded-Waiting Traffic Coordination** | Deadline-escrow temporal admission (`DETA_Exact`, `DETA_Greedy`, `LEBA`) proving conditional multi-zone wait bounds ($W \le A + 14 J_S + 26$ / $A + 19 J_S + 36$) without deadlocks | **`v2.0.0–v2.1.0`**: Joint superiority vs `GlobalDrain`, `Banker_Aging`, `RAS` across `8001..8030` (`0` wait-bound violations, `0` locks, `Z=12,15` P99 `0.00380 ms`); bursty handoff margin audit | [v2.0 L3](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [v2.1 L3](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) |
| **L2 · Motion Safety Filtering & Autonomous Docking** | Staleness-aware backup CBF safety filtering with exact headway separation (`5.51565 < h <= 13.51565 s`), plus 7-stage continuous-physics docking with `tools/wheelset_scene/` receiving contracts | **`v2.1.0`**: Adaptive filtering `1,620/1,620` (`0` contacts) vs fixed PSF `0/1,620` (`4/4` Holm); `AdaptiveServo_Dock` `99.58%` verified completion (`25,664` receipts audited, `12/12` faults rejected, `0` contacts) | [v2.1 Headway](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [v2.1 Docking](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) |
| **L5 & Whole-Line Execution (`RF-MARS` + `MAP-02 v2`)** | $2^3$ three-layer transmission, online 4-regime bottleneck prediction & joint fleet/bay CAPEX sizing, plus video-referenced `258×72 m` `MAP-02 v2` 18-stage measured-observation wheelset runtime | **`v2.0.0–v2.1.0`**: `000 -> 111` lifts high-load output `68.50 -> 96.00` wagons/day; optimal CAPEX configs `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)`; `WholeLineRuntime` + ROS 2/Gazebo `whole_line_process.py` in repo | [v2.0 System](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) · [v2.1 L5](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) · [Wheelset Runtime](tools/wheelset_scene/whole_line_runtime.py) |
| **Frozen Foundational Tracks (`Track A1` & `MesoTE-Flow`)** | Time-varying congestion-aware SIPP with execution feedback (`EA-CPSIPP`, `v1.5.0`) and cross-layer L3–L4 mesoscopic shadow-price flow (`MesoTE-Flow`, `v1.6.0`) | **Frozen**: `EA-CPSIPP` `2,400` blind continuous runs (`+5.01/+5.04 pp` vs `Orig_SIPP`, `ZeroCol=True`); `MesoTE-Flow` `9,780` episodes (`4001–4030`) + `3,030/3,030` theorem checks | [EA-CPSIPP](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [MesoTE-Flow](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) |

Each track retains its own explicit experimental protocol and validity envelope. `MAP-02 v2` (`tools/wheelset_scene/workshop_v2_layout.py`) is a **video-referenced layout and parametric handoff model** (not on-site factory metrology), and uncalibrated F1/F2 simulation findings do not substitute for F3 on-site factory certification or real-chassis deployment.

## Platform architecture

```mermaid
flowchart TB
    subgraph L["Industrial decision & execution stack"]
        direction TB
        L6["L6 · Production takt / MES-WMS interface (extension)"]
        L5["L5 · Bottleneck analysis, fleet/bay CAPEX sizing & system audit"]
        L4["L4 · Heterogeneous task dispatch & rolling-horizon scheduling (SG-LADP / CA-SG-LADP)"]
        L3["L3 · Bounded-waiting spatiotemporal traffic coordination (DETA / LEBA / EA-CPSIPP)"]
        L2["L2 · Continuous safety filtering & 7-stage autonomous docking (Headway CBF / Servo)"]
        L1["L1 · Whole-line process runtime, ROS 2 / Gazebo bridges & vcan0 / chassis interfaces"]
        L6 <--> L5 <--> L4 <--> L3 <--> L2 <--> L1
    end
    subgraph F["Shared research & verification foundation"]
        direction LR
        S["Industrial models<br/>RF-MARS 4-line · MAP-02 v2<br/>RAWSimO RMFS"]
        R["Native kernels<br/>Rust SIPP/A* · C++17<br/>HiGHS MILP"]
        M["Learning & OR lab<br/>ADP · SMDP · DFL<br/>Counterfactuals"]
        E["Audit & reproducibility<br/>Blind splits · Holm tests<br/>SHA-256 manifests"]
    end
    F <--> L
    L1 <--> B["Discrete simulator · Rust/C++17 continuous world<br/>WholeLineRuntime (18-stage) · RAWSimO.Core · Gazebo 11 · ROS 2"]
    classDef active fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e;
    classDef bridge fill:#dcfce7,stroke:#15803d,color:#14532d;
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#1e293b;
    class L2,L3,L4,L5 active;
    class L1 bridge;
    class L6,S,R,M,E,B neutral;
```

The diagram is a conceptual system architecture rather than a claim of a certified single-binary industrial controller. External bridges (`RAWSimO.Core` TCP, Gazebo 11 ODE plugin, ROS 2 `whole_line_process.py`, and `RAWSimO.Live` WPF) serve research verification and engineering prototyping.

### Shared capabilities

| Infrastructure | Current scope (`v2.1.0`) |
|---|---|
| Industrial modelling | Parametric 4-component `RF-MARS` freight-wagon maintenance benchmark (`amr_sched/rf_mars/`), video-referenced `258×72 m` `MAP-02 v2` 18-stage wheelset line (`tools/wheelset_scene/`), and `RAWSimO.Core` RMFS |
| Planning & optimization | Native Rust/Python/C++17 space–time search, `DETA`/`LEBA` bounded-waiting admission, `MesoTE-Flow` shadow pricing, `SG-LADP`/`CA-SG-LADP`, exact HiGHS MILP references, and joint fleet/bay CAPEX sizing |
| Continuous safety & docking | Staleness-aware backup CBF safety filtering with headway separation analysis, 7-stage continuous docking servo coupled to `localized_dock_valid` / `DockedBinObserver` receiving contracts, and swept collision auditing |
| Multi-fidelity execution | Discrete simulator, Rust & C++17 continuous swept kinematic worlds, measured-observation 18-stage `WholeLineRuntime`, native `RAWSimO.Core` TCP backend, Gazebo 11 ODE, and ROS 2 Humble |
| Evidence & verification | Pre-registered unseen blind splits (`4001–8230`), Holm–Bonferroni testing, double-run deterministic SHA-256 verification, `.gitattributes` LF pinning, manifests (`tools/data_manifest.py`), and CI |
| Visualization & monitoring | Publication SVG/PNG pipelines, HTML trajectory replay, live Web monitoring console with CSV export (`web/`), and `RAWSimO.Visualization` WPF (`8770`) |

<p align="center">
  <img src="results/figures/gazebo_overview.png" alt="Gazebo workshop model" width="48%" />
  <img src="results/figures/layout.png" alt="Workshop topology" width="48%" />
</p>
<p align="center"><sub>Existing Gazebo workshop model and its planning topology.</sub></p>

## Research evidence

All benchmarks below are reproducible from the public repository. Each row belongs to its own pre-registered protocol; metrics are not directly comparable across distinct tracks.

### Multi-layer `RF-MARS` & standalone layer evolution (`v1.7.0 – v2.1.0`)

| Release / Study | Reported result | Evidence |
|---|---|---|
| **`v2.5.0`** · Model Canonicalization (`M2-Lite/Std/Ext`), Multi-Day Joint Closure & Causal Ablation (`experiments/v250_joint_closure/`) | **`193` 100-AGV F1/F2 runs (`seeds 9751..9760`, G4 durations preserved)**: `paced_window_1x` achieves **`50.00/50` & `100.0% <=3h`** (`5574.9 s` vs `batch_5x_dense` `34.8%`, `p_holm=0.037109`); `72h_uniform_1x` (`Day 2+` **`50.00/day`**, `100.0% <=3h`, `wip_drift=-0.134/day`) & `168h_uniform_1x` (`50.11/day`, `wip_drift=-0.017/day`) prove zero steady-state backlog; `S3_LowStock` causal ASRS replenishment (`2.00` holds/rep, `p_holm=0.037109`); `183/183` strict WMS `conservation_ok=True`; **`0` collisions/deadlocks/infeasible blocks**; [`GRAND_PLAN.md`](docs/GRAND_PLAN.md) & [`MODEL_ABSTRACTION_SPEC.md`](docs/MODEL_ABSTRACTION_SPEC.md) | [v2.5.0 Report](experiments/v250_joint_closure/V250_JOINT_CLOSURE_REPORT.md) · [Results JSON](experiments/v250_joint_closure/v250_closure_results.json) · [Abstraction Spec](docs/MODEL_ABSTRACTION_SPEC.md) · [Grand Plan](docs/GRAND_PLAN.md) |
| **`v2.4.0`** · Plan v12 Joint Acceptance & Engineering Closure (`experiments/v240_joint_acceptance/`) | **`150` 100-AGV F1/F2 runs (`seeds 9751..9760`, `50/50` released)**: `wp=7200 s` `V3_Full_v240` completes **`50.00/50`** (`p_holm=0.015625` vs `V0` `21.70`, `27.4% <=3h`); `wp=8640 s` **`48.10/50`** (`100% <=3h` of completed); `0` collisions/deadlocks; `HYBRID_KITTING` 4-subline tracking, 22-SKU `MES/WMS` & formal SOP (`docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md`) | [v2.4.0 Report](experiments/v240_joint_acceptance/V240_JOINT_ACCEPTANCE_REPORT.md) · [SOP](docs/RAILWAY_SMART_OVERHAUL_AGV_SOP.md) |
| **`v2.3.0`** · Non-Nested Bogie Overhaul (`BMF_FJ`), Full-Text Originality Audits & Continuous Validation (`bogie_non_nested_v11`, `track_r_paper_audit_v11`) | **Direction A (`seeds 9851..9870`, $B\in\{3,4,5\}$; `9951..9980`, $B=24$, `0` errors)** certifies **`20/20` CP-SAT `OPTIMAL`** (`0.00%` gap): **`BMF_FJ`** achieves **`+7.62%`** small exact gap (improving on `BMF_FJ_NoHall` `+8.62%`, `Nested_SG_LADP` `+8.62%`, `BMF_FJ_NoFJ` `+9.56%`, `EDD_Dispatch` `+13.41%`, `Rolling_MILP` `+22.67%`; offline `GA_Memetic` `+2.29%`) and leads online makespan & objective in `Nominal` (`6,544/6,567 s`, Holm obj $p \le 3.96\times 10^{-2}$ vs `Nested`/`EDD`/`Rolling`) and `Asymmetric_Surge` (`6,515/6,562 s`), while honestly disclosing `Bridge_Scarce` saturation & offline `GA_Memetic` tardiness wins (`39.7–44.2k s`). **Full-Text Audits & F2 Continuous Replay** separate Directions A/B/C across `15,906` local SQLite papers + OA anchors and confirm **`0` contacts** across Dir A (`0.235 m` min clear, `7.936%` drift, `100%` dock conv) & Dir B (`6.800 m` min clear, `220 s` max wait) with submission outlines in `docs/papers/` | [P5 Report](results/bogie_non_nested_v11/BOGIE_NON_NESTED_V11_REPORT.md) · [Physical Replay](results/track_r_paper_audit_v11/PHYSICAL_VALIDATION_SECTIONS_REPORT.md) · [Dir A Audit](results/track_r_paper_audit_v11/DIRECTION_A_ORIGINALITY_AUDIT.md) · [Paper A](docs/papers/direction_a_bogie_non_nested.md) · [Paper B](docs/papers/direction_b_bounded_waiting.md) · [Paper C](docs/papers/direction_c_safety_filtering.md) |
| **`v2.1.0`** · Multi-Layer System Evolution (`system_evolution_v9`) | **L3 Pristine `8001..8030` & Bursty Margin (`2,010` runs/pass)** confirms `DETA_Exact` joint superiority vs `GlobalDrain`/`Banker_Aging`/`RAS` (`0` violations across per-arm `H=2,3` tables; `TE_FCFS` trade-off preserved) and shows receipt-driven `DETA_AdaptiveMargin` (`12.73%` overruns) improves on `Static_0` (`22.63%`) but trails `Static_3` (`0.00%`) under unannounced bursts; **L2 Headway Separation (`6001..6030`, `10,650` runs/pass)** proves exact band `5.51565 < h <= 13.51565 s` (Thm. 2) and clears **4/4 Holm** with adaptive **`1,620/1,620` (`0` contacts)** vs fixed PSF **`0/1,620`** (`−66.60 s` restricted mean, $p=7.45\times 10^{-9}$; sparse tie & 2 falsifiers retained); **L4 In-Domain `CA-SG-LADP` (`8101..8130`, 5 fits)** reverses zero-shot negative transfer (**3/4 Holm**: `100.90->106.04` wagons/day, `70.0%->89.1% <=3h`, `+6.42/day` background buffer; `MesoShadowPrice` synergy null `−1.10 pp`, $p=0.162$); **L2 7-Stage Docking Loop (`7101..7130`, `38,880` transfers/pass)** clears **4/4 Holm** (`AdaptiveServo_Dock` **`99.58%`** vs `59.16%`/`39.29%`, `−37.20 s` P95, `25,664` accepted receipts verified by original `tools/wheelset_scene/` validators, `12/12` faults rejected, `0` contacts, uncalibrated F2); **L5 Bottleneck Prediction & CAPEX (`8201..8230`, `12,470` days/pass)** beats oracle persistence (`0.317/0.325` Macro-F1, `169/157` anticipated onsets) and `Static_000` (`+7.90` wagons/day, `+35.42 pp`), gives optimal sizing `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)` (`Static_000` infeasible), and honestly reports **no gain over always-on static stacks or `Reactive_Only`** (`−0.083 pp`, $p=0.883$; relative CAPEX saving `0.0`) | [Manifest](results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json) · [Runners](experiments/system_evolution_v9/README.md) · [L3](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) · [L2 Headway](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [L4 Transfer](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) · [L2 Docking](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) · [L5 CAPEX](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) |
| **`v2.0.0`** · Dual-Track Algorithmic Deepening & Unified `RF-MARS` $2^3$ System (`dual_track_v8`) | **L3 Bounded Waiting (`DETA_Exact`/`DETA_Greedy`/`LEBA`)** clears joint criterion vs `GlobalDrain`, `Banker_Aging`, `RAS_ZoneBuffer` (`+174.9` trips vs `TE_FCFS` at `+8.51 pp` censoring), proves 3-zone $W\le A+19J_S+36$ (`87,420` waits `0` violations) & `Z=12,15` greedy P99 `0.00380 ms`; **L2 Branch-Diverging `05-OCCMPC` (`8,450` runs/pass)** verifies Scene-5 divergence (`495/555` OOD ticks), passes H1 (`0/30` vs `25/30`) & H2 (`+15.11 pp` vs `BranchOpt`), discloses H3 (`Naive_Inflated_PSF` parity `1,620/1,620`) & falsifiers; **L4 `SG-LADP` Pristine Blind (`6001..6030`, 5 DEV fits)** clears **4/4 Holm**: **`+0.607` kits / `−10.62 s`** vs `Analytical_OR` ($p\le 9.2\times 10^{-6}$) & **`+0.461` kits / `−9.58 s`** vs `ScarcityConstrained_NNVFA` ($p=2.6\times 10^{-7}$), atomic drop-one attribution; **Unified `RF-MARS` $2^3$ Transmission (`160` 24h runs)** calibrates `3`-slot (`9 s`) L3–L2 handoff margin (`0/7,200` overruns), lifts stressed output **`68.50->96.00` wagons/day** (`12.3%->100% <=3h`, L3 main effect `+27.99/day`), & quantifies non-transmission under zero-shot L4, padded L2, and `0.75×` bay bottlenecks (`−66.5%` attenuation) | [Manifest](results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json) · [Runners](experiments/dual_track_v8/README.md) · [L3](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [L2](results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md) · [L4](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [`RF-MARS` $2^3$](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) |
| **`v1.9.0`** · Confirmatory 30-Seed L2 / L3 / L4 Benchmarks & Conditional Proofs (`confirmatory_v7`) | **L3 Liveness–Capacity (`4,050` OOD, `1.34M` checks, `0` locks/violations)** proves $W\le A+14J_z+26$ & clears **4/4** Holm ($p\le 1.30\times 10^{-8}$): `LocalZone` (`+88.23` trips, `67.3%` recovery) & `Temporal LiveMaxFlow` (`+133.50` trips, `−10.38 pp` censoring, `−36.42` slots wait, `0.0015 ms` P95; separate 5-init spillback `SMDP` beats `MaxPressure` `+5.37` but loses to online `CMA-ES` `−2.61`, $p=0.021$); **L2 Dropout-Safe Backup CBF (`2,450` runs, `200/200` algebraic starts)** achieves **`0/30` contacts & `120/120` tasks** under packet-loss & stale-frame dropout (vs `v1.8` `25/30` contacts; **H3 `−83.33 pp`**, $p=1.19\times 10^{-7}$; **H2 `+36.60 pp`** vs finite-template `05-OCCMPC`, $p=1.12\times 10^{-8}$; **H1** vs bare `ORCA` inconclusive $p=0.109$); **L4 Scarcity NNVFA (`13,140` runs × 5 fits)** beats `LVFA` (**`+0.387` kits / `−6.64 s`**, Holm $p\le 9.4\times 10^{-4}$) & cuts Heavy contention to `6.52%`, but is **inconclusive vs `Analytical_OR`** ($p=0.105$), with `2×2×2` attribution showing structural priors + linear TD (`11.84` kits) drive gains (`20` exact MILPs `0%` ref gap); **L3 Executor Diagnostic (`480` runs, `0` contacts)** finds granularity effect on `NoCone − Orig` unestablished (`+0.608 pp`, Holm $p=1$) | [Manifest](results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Runners](experiments/confirmatory_v7/README.md) · [L3](results/confirmatory_v7/L3_LIVENESS_CAPACITY_PARETO_REPORT.md) · [L2](results/confirmatory_v7/L2_DROPOUT_SAFE_BACKUP_REPORT.md) · [L4](results/confirmatory_v7/L4_SCARCITY_NNVFA_CONFIRMATORY_REPORT.md) · [Exec Diag](results/confirmatory_v7/L3_EXECUTOR_GRANULARITY_DIAGNOSTIC_REPORT.md) |
| **`v1.8.0`** · Decoupled L2 / L3 / L4 Standalone Benchmarks & Proofs (`decoupled_v6`) | **L3 Dominance (`3,001/3,001` checks)** + `2,160` C++17 `PIE-D` blind runs; **L3–L4 `MesoTE-Flow`** sharp step/assignment bounds (`3,650/3,650`), counterfactual Spearman `0.861`, verbatim `DAD-θ`, 5 exact MILPs & VDA 5050 v2.1.0; **L4 Decoupled (`5,520` OOD)** `NNVFA` `4.25%` MILP gap, scarcity `-8.36 pp` ($p=0.039$), Fork-Join Jensen gap `29.24 s`, `N=300` P95 `63–89 ms`; **L3 Spillback & Liveness (`1,200` runs)** SMDP `+11.10` trips vs `MaxPressure` ($p=0.018$), equal-budget `K=5` `RL-RH-PP`, proved starvation bound $A+18J+17$ (`90/90` zero locks); **L2 Occlusion-Viability (`1,100` runs)** `OccReach_BackupCBF_Filter` **`0/240` nominal contacts & `144/150` (`96.0%`) OOD completion** (`Hybrid` P95 `0.0171 ms`); **L5 Cross-Fidelity (`2,490` plans)** `ExecutionAware_Meso_ETA` restores tardiness Spearman $\rho$ `-0.025 -> +0.976` ($p=2.55\times 10^{-11}$) | [Manifest](results/decoupled_v6/DECOUPLED_V6_SUMMARY_MANIFEST.json) · [Runners](experiments/decoupled_v6/README.md) · [L2](results/decoupled_v6/L2_OCCLUSION_VIABILITY_REPORT.md) · [L3 Dom](results/decoupled_v6/L3_DOMINANCE_AND_PIED_REPORT.md) · [L3 Live](results/decoupled_v6/L3_MULTIBOTTLENECK_LIVENESS_REPORT.md) · [L3–L4](results/decoupled_v6/L3_L4_MESOTEFLOW_DEEPENING_REPORT.md) · [L4](results/decoupled_v6/L4_DECOUPLED_HETERO_DISPATCH_REPORT.md) · [L5](results/decoupled_v6/L5_CROSS_FIDELITY_ETA_AUDIT_REPORT.md) |
| **`v1.7.0 / v1.7.1`** · Parametric F1/F2 `RF-MARS` & `W1–W5` OR×Control×RL Gates (`rf_mars_v5`) | `19/19` `test_rf_mars.py` pass; **W1** diagnoses railway `+0.72 pp` (`70.80%` corridor overlap, junction `2->1` `+2.83 pp`, $p=0.041$); **W2/W4** (`1,779` runs, `0` violations) show `PDG_Tarjan_DeadlockGuard` `+278.06` crossings/h ($p=0.0273$) & `100`-AGV `0/10` deadlocks (`100% <= 3h`, `72/72` scheduled wagons absorbed, `52` active channel peak, `P95=0.18–0.21 ms`); **W3** (`360` OOD, `0` collisions/deadlocks/livelocks, *non-zero dispatch starvation*) cuts Heavy misallocation `-77%` & kitting wait `-11.8 min` (DFL `48.12 min` vs OR `48.99 min`, $p=0.023$); **W5** (`MAP-02 v3`, `0.25 s` dual latency) shows `BVC` `0/30` contacts, `ORCA` `75/90` (`+57.5 pp` vs Shield, $p=0.0137$), `MPC` `0/10` unoccluded contacts; `RL01`/`RL03`/`Residual RL` honestly ruled `NO-GO` (*uncalibrated F1/F2 models, not F3*) | [Summary](results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md) · [Spec](results/rf_mars_v5/RF_MARS_PLATFORM_SPEC.md) · [Manifest](results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json) · [Runners](experiments/rf_mars_v5/README.md) · [W1](results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md) · [W2](results/rf_mars_v5/W2_RF_MARS_STRESS_REPORT.md) · [W3](results/rf_mars_v5/W3_L4_HETERO_KITTING_REPORT.md) · [W4](results/rf_mars_v5/W4_L3_TRAFFIC_LIVENESS_REPORT.md) · [W5](results/rf_mars_v5/W5_L2_CONTROL_BENCHMARK_REPORT.md) |

### Foundational & historical frozen tracks (`v1.5.0 – v1.6.0` & Track B)

| Study | Reported result | Evidence |
|---|---|---|
| Cross-Layer L3–L4 · `MesoTE-Flow` blind confirm (`4001–4030`, `v1.6.0`) | **9,780 total episode runs** (`M1` `8,640` + `M2` `1,140`; `MesoTE_Flow_Full` `0` violations / `0` overruns at $\ge 25\text{ ms}$) + **3,030/3,030** finite-sample numerical checks of 4 proved properties: Discrete `51.23%` OT beats all 10 repo-adapted comparators (**+4.39 pp** vs `FlowBased_2025`, **+4.91 pp** vs `D_TPTS_2024`, **+8.32 pp** vs `DAD-inspired`, **+19.34 pp** vs `Anytime_PIBT_EDF`, Holm $p \le 4.36\times 10^{-7}$); Continuous K2 `64.17%` (*practical targets not fully met*); Railway `+0.72 pp` | [Dossier](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) · [Proofs](results/mesoteflow/THEORY_PROOFS_MESOTEFLOW.md) · [Fidelity/Originality](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md) · [M1](results/mesoteflow/CONFIRM_MASTER_REPORT.md) · [M2](results/mesoteflow/M2_DAD_THETA_CONFIRM_REPORT.md) |
| Track A1 · `EA-CPSIPP` paired blind (`8001–8010`) & `E1/E2` addendum (`8101–8110`, `v1.5.0`) | **1,560** paired blind runs (`ZeroCol=True`): `H4b_FilteredExec` reaches `77.37%` vs `Orig_SIPP` `72.36%` (**+5.01 pp**, CI `[3.35, 6.79] pp`; `8.26x` RT at `N=100`, `P99=7.5 ms`). **840 fresh blind** runs (`8101–8110`, `4,637,895` offline frames, `ZeroCol=True`) replicate **+5.04 pp** vs `Orig_SIPP`, beat `PBS_Continuous_Shield` (**+4.58 pp**) & `PIBT_ADG_Continuous` (**+2.13 pp**, topology CI crosses zero); `H4b_NoCone` (`79.06%`) nearly halves stall time (`15.8 s` vs `28.8 s`); discrete `CPS-A*` leads pure synchronous grids (`613.0 / 1201.8`) | [Scientific audit](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [Technical dossier](results/ea_cpsipp_closure/manuscript_technical_dossier.md) · [E1/E2 report](results/ea_cpsipp_closure/e1_e2_addendum_report.md) · [Summary JSON](results/ea_cpsipp_closure/e1_e2_summary.json) |
| Track A1 · Gazebo 11 ODE (`P0`) & Native `RAWSimO.Core` RMFS (`P1`) | `15/15` zero-contact Gazebo ODE runs across 5 scenes via direct body-twist actuation (`SetLinearVel`/`SetAngularVel`); `42/42` zero-collision 600s `RAWSimO.Core` RMFS episodes (`Rust_EA_CPSIPP` `568.0` vs `Rust_Orig_SIPP` `641.7` failed reservations, `17.3x` lower planning timer than `CBS`, native `FAR` faster at `0.0619 s`) | [Gazebo audit](results/ea_cpsipp_closure/gazebo_threeway_causal_audit.md) · [RMFS CSV](results/ea_cpsipp_closure/rawsimo_native_42_episodes.csv) · [RMFS audit](results/ea_cpsipp_closure/rawsimo_native_variant_and_timing_audit.md) |
| Track B (`CoRe-Sched`) & Foundation Audits | Dual holdout `238/240` completed (`99.2%`, pooled P99 `18.55 / 22.62 ms`), `72`-episode ablations, `36/36` zero-collision robust shield runs, EdgeSpan `+7.00%` attribution, and `38/38` multi-fidelity compatibility audit | [Cohort A](results/g3_fresh_blind_holdout.csv) · [Cohort B](results/g5_pristine_blind_holdout.csv) · [Ablations](results/g4_val72_repair_ablation.csv) · [Safety](results/ramp_robust/robust_ramp_report.md) · [Attribution](results/foundation_audit/track_a_attribution.md) · [Compatibility](results/foundation_audit/foundation_compatibility_report.md) |

<details>
<summary>Scientific boundaries, honest negative findings, and historical figures</summary>

<p align="center">
  <img src="results/figures/fig1_core_sched_overview.png" alt="CoRe-Sched closed-loop architecture" width="96%" />
  <img src="results/figures/fig7_dual_cohort_and_ablation.png" alt="Dual holdout and ablation results" width="96%" />
</p>

- **`v1.7.0–v2.1.0` (`RF-MARS` & Layered Stack) boundaries**:
  - **L3 bursty handoff margin (`v2.1.0`)**: Receipt-driven `DETA_AdaptiveMargin` (`12.73%` overruns) improves over `Static_Margin_0` (`22.63%`) but trails `Static_Margin_3` (`0.00%`) because post-handoff receipts only update subsequent grants while an unannounced burst can overrun the first exposed committed booking; `DETA_Exact` vs `TE_FCFS_Reservation` preserves a genuine capacity–fairness trade-off (`+175.78` trips at `+6.68 pp` minority censoring).
  - **L2 headway separation & docking (`v2.1.0`)**: The adaptive-vs-fixed PSF advantage (`1,620/1,620` vs `0/1,620`) holds inside the proved recurring-headway band `5.51565 < h <= 13.51565 s`; sparse single-intruder panels remain tied (`1,770/1,770`), and `+30%` intruder overspeed / forged-timestamp replay falsifiers break reach containment. The 7-stage docking loop (`99.58%`) is an uncalibrated single-bay F2 continuous simulation rather than Gazebo ODE or F3 physical chassis validation.
  - **L4 transfer & shadow-price null (`v2.0.0–v2.1.0`)**: Zero-shot uncalibrated L4 weights produced mild negative transfer (`−0.64` wagons/day) in `v2.0.0`; in-domain `CA-SG-LADP` reversed this (`+19.04 pp <=3 h`), but adding `MesoShadowPrice` yielded a null effect (`−1.10 pp`, Holm $p=0.162$) and Heavy-only background moves dropped `−3.99/day` as Heavy capacity prioritized wagon kitting.
  - **L5 dynamic switching null (`v2.1.0`)**: Online bottleneck switching (`P07-BAPC`) beats `Static_000` (`+35.42 pp`) and anticipates persistent regime onsets above persistence, but **does not outperform always-on strong static stacks** (`−1.958 pp` vs `Static_L3_Only`) or shared-lever `Reactive_Only` (`−0.083 pp`, $p=0.883$), yielding `0.0` relative CAPEX savings over strong static configurations under the tested demand model.
  - **F1/F2 vs F3 scope**: `MAP-02 v2` (`258×72 m`) is a video-referenced layout with parametric capacity/timing assumptions; urgent-order rates, processing variance, and equipment fault profiles are simulation modeling assumptions until calibrated on-site, and physical `SCOUT Mini` CAN integration remains bench/`vcan0` only.
- **Track A1 (`EA-CPSIPP`), `MesoTE-Flow` & Track B boundaries**:
  - `PartialCone` local repair remains **`UNRESOLVED / NON-ESSENTIAL`** (`79.10%` vs `H4b_NoCone` `79.06%`, Holm $p=0.770$); topology-clustered CI vs `PIBT_ADG_Continuous` crosses zero (`[-0.66, +4.92] pp`); pure discrete synchronous grids favor full discrete `CPS-A*`; frozen RL policies (`IDEA_A/D/E`) missed the `+3%` deterministic gate; solver dominance (`exact_wait_dom=True`) applies strictly to static edge costs (`beta = 0`).
  - `MesoTE-Flow` continuous K2 missed its three pre-registered practical targets (`64.17% < 65%`, `+5.08 < +6 pp`, `+4.46 < +7.5 pp`); zero violations/overruns apply strictly to `MesoTE_Flow_Full` at $\ge 25\text{ ms}$; `DAD_Theta_2026` in `v1.6.0` was audited as a mechanism-level adaptation (clean-room verbatim `DAD-θ` added in `v1.8.0`); the modest `workshop_v1` railway gain (`+0.72 pp`) was diagnosed in `v1.7.0 W1` (`70.80%` corridor overlap).
  - Track B's two incomplete holdout episodes remain in raw data; literature baselines use domain-adapted implementations.

</details>

### Active research & engineering frontier

Building on the verified **`v2.1.0`** layered stack and existing **`MAP-02 v2`** wheelset assets (`tools/wheelset_scene/`), ongoing work focuses on three concrete integration gaps:

- **High-Takt, Plan-Driven Intralogistics Unification**: Framing railway freight maintenance intralogistics as *planning + rolling-horizon optimization + commitment-preserving reactive recovery* under strong production takt, finite buffers, and shared resource competition—rather than purely random open-world fulfillment—and unifying the existing 18-stage measured-observation `WholeLineRuntime` (`tools/wheelset_scene/whole_line_runtime.py`) with `RF-MARS` layered scheduling, single-clock L3–L2 multi-bay handoff, and out-of-sample per-stage bay/fleet capacity optimization.
- **Interactive Dual-Mode System & Monitoring Console**: Evolving the local Web console (`web/`) toward a unified interactive scheduling, replay, and bottleneck-monitoring workspace with transparent data-source separation (`Simulation` vs `Offline Replay` vs deferred `Physical F3`).
- **Staged Physical Hardware Readiness (`F3`)**: Keeping real `SCOUT Mini` CAN/ROS 2 chassis testing and on-site railway workshop parameter calibration strictly staged as the final hardware acceptance phase (`F3`), decoupled from simulation claims.

## Quick start

Requirements: Python 3.10+ and a Rust toolchain (plus MinGW/GCC C++17 for standalone C++17 benchmark runners). ROS 2 Humble, Gazebo 11, and .NET 6+ are optional for their respective bridges.

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
cargo build --release --manifest-path crates/Cargo.toml
cargo build --release --manifest-path crates/adaptive_traffic_core/Cargo.toml
python -m pip install -r requirements.txt
python -m pip install -e ".[dev,viz,web,rl]"
python -m amr_sched --tasks 50 --agvs 6 --layout workshop --planner rust_spacetime_astar
```

### Verification & reproducing `v2.1.0`

```bash
# Core test suite (includes RF-MARS, MesoTE-Flow, Wheelset whole-line & Web console tests)
python -m pytest -q
python -m pytest -q Tests/test_rf_mars.py Tests/test_mesoteflow.py Tests/test_wheelset_whole_line.py Tests/test_web_console.py

# Native Rust kernels & repository data manifest
cargo test --manifest-path crates/Cargo.toml
cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml
python tools/data_manifest.py --check

# Optional .NET RAWSimO tests (net6.0; run on Linux CI or compatible local runtime)
dotnet test Tests/RAWSimO.Live.Tests/RAWSimO.Live.Tests.csproj -c Release
dotnet test Tests/RAWSimO.Core.Tests/RAWSimO.Core.Tests.csproj -c Release
```

- **Reproducing `v2.1.0` benchmarks**: Follow [experiments/system_evolution_v9/README.md](experiments/system_evolution_v9/README.md) (all 5 stages support synchronous double-run SHA-256 verification). Earlier suites live under [`experiments/dual_track_v8/`](experiments/dual_track_v8/README.md), [`experiments/confirmatory_v7/`](experiments/confirmatory_v7/README.md), [`experiments/decoupled_v6/`](experiments/decoupled_v6/README.md), and [`experiments/rf_mars_v5/`](experiments/rf_mars_v5/README.md).
- **Web monitoring console**: See [web/README.md](web/README.md) to launch the local live/replay dashboard.
- **Blind-split hygiene**: Frozen confirmation splits (`4001–4030`, `5001–5030`, `6001–6030`, `7001–7130`, `8001–8230`) must remain untouched during algorithm tuning.

## Repository map

| Path | Purpose |
|---|---|
| [`amr_sched/`](amr_sched/) · [`amr_sched/rf_mars/`](amr_sched/rf_mars/) · [`amr_sched/unified_runtime/`](amr_sched/unified_runtime/) · [`amr_sched/algorithms/`](amr_sched/algorithms/) · [`amr_sched/mesoteflow/`](amr_sched/mesoteflow/) · [`amr_sched/platform/`](amr_sched/platform/) | Python models, schedulers, unified RF-MARS & WholeLine session runtime, L2–L5 algorithm adapters & CAPEX sizing, frozen `MesoTE-Flow` core, planners, learning & asset registry |
| [`tools/wheelset_scene/`](tools/wheelset_scene/) | Video-referenced `258×72 m` `MAP-02 v2` wheelset line layout (`workshop_v2_layout.py`), 18-stage measured-observation `WholeLineRuntime`, ROS 2/Gazebo `whole_line_process.py`, docking & receiving validators |
| [`crates/`](crates/) · [`crates/adaptive_traffic_core/`](crates/adaptive_traffic_core/) | Native Rust interval reservation core, Spacetime A*/SIPP & time-varying congestion / continuous physics kernel |
| [`experiments/`](experiments/) | Self-contained benchmark suites (`system_evolution_v9`, `dual_track_v8`, `confirmatory_v7`, `decoupled_v6`, `rf_mars_v5`, `ea_cpsipp_closure`, etc.) |
| [`results/`](results/) | Experimental CSV/JSON ledgers, SHA-256 manifests, technical reports & publication figures |
| [`scenes/`](scenes/) · [`simulation/`](simulation/) | Workshop scenario definitions and Gazebo simulation assets |
| [`tools/`](tools/) · [`tools/rawsimo_native_backend/`](tools/rawsimo_native_backend/) · [`interop/`](interop/) | Bridges, verification utilities (`data_manifest.py`), and `RAWSimO.Core` TCP PathFinder backend |
| [`RAWSimO.Core/`](RAWSimO.Core/) · [`RAWSimO.Live/`](RAWSimO.Live/) · [`RAWSimO.Visualization/`](RAWSimO.Visualization/) | C# RMFS core simulator, live TCP transport, and WPF visualization console |
| [`web/`](web/) · [`Tests/`](Tests/) | Unified FastAPI/WS backend (`web/server.py`), React + TypeScript + Vite + Tailwind light engineering console (`web/frontend/` → `web/static/`), and Python / C# test suites |

## Development roadmap

- [x] Shared industrial models and native Rust spatiotemporal planning kernels
- [x] Track B historical holdouts (`CoRe-Sched`), mechanism ablations & dual-fidelity compatibility audit
- [x] Time-varying `EA-CPSIPP` blind evaluation (`8001–8110`), Gazebo 11 ODE & `RAWSimO.Core` validation (`v1.5.0`, frozen)
- [x] Cross-layer L3–L4 `MesoTE-Flow` theorem verification (`3,030/3,030`) & blind confirmation (`9,780` runs on `4001–4030`) (`v1.6.0`)
- [x] Parametric 4-line `RF-MARS` F1/F2 benchmark & `W1–W5` OR×Control×RL decision gates (`v1.7.0 / v1.7.1`)
- [x] Decoupled L2 / L3 / L4 standalone benchmarks, formal proofs (`v1.8.0`) & 30-seed confirmatory studies (`v1.9.0`)
- [x] `DETA`/`LEBA` bounded-waiting proofs (`87,420` waits), `SG-LADP` blind confirmation (`6001..6030`) & unified `RF-MARS` $2^3$ transmission (`v2.0.0`)
- [x] `DETA` pristine confirmation (`8001..8030`), L2 headway separation theorem & 7-stage docking loop (`99.58%`), in-domain `CA-SG-LADP` transfer (`+19.04 pp`), and L5 bottleneck/CAPEX sizing (`v2.1.0`)
- [x] Unify video-referenced `MAP-02 v2` wheelset execution (`WholeLineRuntime`) with 4-line `RF-MARS` orchestration, serial/pool custody & 7-stage receipt chain, guarded 1–200 AGV fleet, L2–L5 algorithm registry (with honest native-probe vs `python_fallback` provenance), and read-only CAPEX comparison (`v2.2.0`)
- [x] Upgrade Light-Mode React 19 + TypeScript + Vite + Tailwind bilingual (`中 / EN`) monitoring & replay console (`web/frontend/` → `web/static/`) with explicit `SIMULATION_LIVE` / `OFFLINE_REPLAY` / `PHYSICAL_F3_DEFERRED` data-source separation (`v2.2.0`)
- [x] Verify Credibility Gates `G0–G5`: strict B7 formal assets (`verify_benchmark_assets.py --strict`), `G1–G6` clearance & `FOLLOW`/`PATH_LOCK` validation (`six_graph_validator.py`), honest L2–L5 `equivalence_tier` / calibrated `CA-SG-LADP` weights & aging `DETA`, coupled `WS-W{w}` causal custody closure, fault injection & SHA-256 audit bundles, and 10-seed 100-AGV `railway03_slp` joint acceptance (`v2.2.1`)
- [ ] Physical `SCOUT Mini` CAN/ROS 2 chassis deployment and on-site railway workshop parameter calibration (`F3`)

## Documentation & license

[Architecture](docs/architecture/ARCHITECTURE.md) · [Protocols](PROTOCOLS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [RAWSim-O upstream notes](README-RAWSimO.md)

Original code is licensed under [GPL-3.0](LICENSE). Upstream RAWSim-O components retain their original licenses; see [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt). CPS-A* research follows the original [CPSAStar-TRC](https://github.com/pengguo-hub/CPSAStar-TRC) work; external unlicensed manuscript artifacts remain excluded from distribution.

This is research software, not a certified industrial safety controller. Reported safety, latency, and capacity results are conditional on their experimental protocols.
