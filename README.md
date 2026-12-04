<div align="center">

# AMR-Scheduler

**A multi-fidelity research platform for Industrial AI, multi-robot coordination and intelligent operations.**

*From production decisions to spatiotemporal planning and physical execution.*

[![CI](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml/badge.svg)](https://github.com/AmaneSuzuha000/AMR-Scheduler/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Rust](https://img.shields.io/badge/Rust-Native%20Core-DEA584?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![ROS 2](https://img.shields.io/badge/ROS_2-Humble-22314E?logo=ros&logoColor=white)](https://docs.ros.org/en/humble/)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue)](LICENSE)

**English** · [简体中文](README_zh.md)

[Research tracks](#research-tracks) · [Platform](#platform-architecture) · [Evidence](#research-evidence) · [Quick start](#quick-start)

</div>

---

## Overview

AMR-Scheduler is a long-term research infrastructure for autonomous mobile robots (AMRs), industrial intralogistics and production–transport optimization. Rather than binding a simulator to a single algorithm, it supports distinct scientific questions through shared industrial models, spatiotemporal reservation kernels, learning environments, execution backends and evaluation protocols.

Its research objective is to connect **operations research, machine learning and physically executable multi-robot decisions**. The platform supports both fast abstract experiments and higher-fidelity execution studies, with explicit attention to safety, liveness, solution quality, latency and reproducibility.

<p align="center">
  <img src="results/figures/animation.gif" alt="Workshop multi-robot simulation" width="92%" />
</p>
<p align="center"><sub>Existing workshop simulation visualization; not a recording of a physical robot fleet.</sub></p>

| **24+** registered policies | **6** `amr_sched.platform` contracts | **Track A1 / A2 / B** modular stacks |
| :---: | :---: | :---: |
| Shared algorithm & platform registry | Cross-track verification assets | Traffic, RL coordination & production logistics |


## Research tracks

| | Track A1 — `EA-CPSIPP` (Frozen Confirmation) | Track A2 — Learning-Driven Physical Coordination | Track B — Production & Transport Scheduling |
|---|---|---|---|
| **Research question** | Time-varying congestion-aware safe interval planning & execution feedback under uncertainty | Sequential traffic regulation, predictive fields & learning-based physical coordination | Commitment-preserving online joint rescheduling of production resources and mobile robots |
| **Decision layers** | L2–L3, with L1 execution interfaces | L2–L3 traffic & motion coordination | L4–L5 |
| **Repository methods** | `EA-CPSIPP`, `CPS-A*`, `SIPP`, `Physical PDG`, `PartialCone`, `R1_Robust` | SMDP bottleneck regulation, predictive congestion fields, joint PDG recovery, safe physical RL | `CoRe-Sched`, `CVCR-IR`, `AHG-RL`, `V19`, `V20.1 / PDG 2.0` |
| **Status** | Blind evaluation frozen (`v1.5.0`); manuscript stage | Active scientific discovery | Historical benchmark stack frozen for reproducibility |

`CoRe-Sched` is a frozen research outcome of Track B, and `EA-CPSIPP` is a frozen deterministic confirmation baseline in Track A1; neither is a synonym for the entire platform. Cross-layer production–traffic feedback remains a longer-term direction while tracks retain separate validated boundaries.

## Platform architecture

```mermaid
flowchart TB
    subgraph L["Industrial decision stack"]
        direction TB
        L6["L6 · Production planning / MRP (extension)"]
        L5["L5 · Production & resource scheduling"]
        L4["L4 · Online transport task scheduling"]
        L3["L3 · Spatiotemporal traffic coordination"]
        L2["L2 · Continuous motion & collision avoidance"]
        L1["L1 · Sensing, control & execution interfaces"]
        L6 <--> L5 <--> L4 <--> L3 <--> L2 <--> L1
    end
    subgraph F["Shared research foundation"]
        direction LR
        S["Industrial scenarios<br/>Tasks & resources"]
        R["Python / Rust<br/>Reservation & search"]
        M["Learning laboratory<br/>RL · DFL · counterfactuals"]
        E["Evaluation & audit<br/>Metrics · ablations · holdouts"]
    end
    F <--> L
    L1 <--> B["Discrete simulator · Rust continuous world<br/>RAWSimO.Core · Gazebo 11 ODE · ROS 2"]
    classDef active fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e;
    classDef historical fill:#ede9fe,stroke:#6d28d9,color:#4c1d95;
    classDef neutral fill:#f1f5f9,stroke:#64748b,color:#1e293b;
    class L2,L3 active;
    class L4,L5 historical;
    class L1,L6,S,R,M,E,B neutral;
```

The diagram is a conceptual architecture, not a claim that every layer is integrated into a single certified controller. External bridges (`RAWSimO.Core` TCP, Gazebo 11 ODE plugin, and `RAWSimO.Live` WPF) are research execution backends rather than a stable public commercial SDK.

### Shared research capabilities

| Infrastructure | Current scope |
|---|---|
| Industrial modelling | Workshop topology, RMFS fulfillment (`RAWSimO.Core`), transport tasks, production operations, bays, crews and kitting |
| Planning & optimization | Python/Rust space–time search, time-varying SIPP (`adaptive_traffic_core`), congestion fields, interval reservations and incremental evaluation |
| Learning laboratory | Graph learning, SMDP/PPO/DDQN reinforcement learning, contextual bandits, decision-focused learning and counterfactual experiments |
| Multi-fidelity execution | Discrete simulation, Rust swept continuous kinematic world, native `RAWSimO.Core` RMFS backend, Gazebo 11 ODE and ROS 2 components |
| Evidence & verification | Independent auditing, commitment checks, ablations, held-out confirmation, manifests and CI |
| Visualization | Matplotlib figures, trajectory replay, live Web monitoring console with CSV export (`web/`), and `RAWSimO.Visualization` WPF console (`8770`) |

<p align="center">
  <img src="results/figures/gazebo_overview.png" alt="Gazebo workshop model" width="48%" />
  <img src="results/figures/layout.png" alt="Workshop topology" width="48%" />
</p>
<p align="center"><sub>Existing Gazebo workshop model and its planning topology.</sub></p>

## Research evidence

Selected results documented in the public repository. Each result belongs to its own protocol; they are not directly comparable across tracks.

| Study | Reported result | Evidence |
|---|---|---|
| Track B · CoRe-Sched dual holdout | 238/240 completed episodes (99.2%); pooled P99 18.55 / 22.62 ms across two cohorts | [Cohort A](results/g3_fresh_blind_holdout.csv) · [Cohort B](results/g5_pristine_blind_holdout.csv) |
| Track B · Mechanism attribution | 72-episode ablations and trigger × solver comparison | [Ablation data](results/g4_val72_repair_ablation.csv) |
| Track A · Robust capsule shield | 36/36 observed confirmation episodes without detected collisions | [Safety report](results/ramp_robust/robust_ramp_report.md) |
| Track A · EdgeSpan / ETA attribution | +7.00% completed tasks in the reported EdgeSpan attribution test; threshold calibration reduces unnecessary replanning | [Attribution](results/foundation_audit/track_a_attribution.md) |
| Cross-track · Multi-fidelity audit | 38/38 continuous replays without detected collisions; policy rank inversions reveal abstraction limits | [Compatibility report](results/foundation_audit/foundation_compatibility_report.md) |
| Track A1 · `EA-CPSIPP` paired blind (`8001–8010`) | 1,560 continuous runs across 120 paired conditions (`ZeroCol=True`): `H4b_FilteredExec` reaches `77.37%` vs `Orig_SIPP` `72.36%` (**+5.01 pp** / **+6.92% rel**, CI `[3.35, 6.79] pp`); `8.26x` RT at `N=100` (`P99=7.5 ms`); `78` discrete `ZeroConf=True` | [Scientific audit](results/ea_cpsipp_closure/scientific_evidence_audit.md) · [Technical dossier](results/ea_cpsipp_closure/manuscript_technical_dossier.md) |
| Track A1 · `EA-CPSIPP` `E1/E2` addendum (`8101–8110`) | **840 fresh blind** continuous runs (`8101–8110`, `+ 240` DEV = `1,080` audited runs / `4,637,895` offline frames, `ZeroCol=True`): `H4b_FilteredExec` (`79.10%`) replicates **+5.04 pp** vs `Orig_SIPP`, beats `PBS_Continuous_Shield` (**+4.58 pp**) & `PIBT_ADG_Continuous` (**+2.13 pp**, topology CI crosses zero); `H4b_NoCone` (`79.06%`) nearly halves stall time (`15.8 s` vs `28.8 s`); `30` discrete runs (`ZeroConf=True`) confirm Full Discrete `CPS-A*` leads pure synchronous grids (`613.0 / 1201.8`) | [E1/E2 report](results/ea_cpsipp_closure/e1_e2_addendum_report.md) · [Summary JSON](results/ea_cpsipp_closure/e1_e2_summary.json) |
| Track A1 · Gazebo 11 ODE + WPF (`P0`) | 15/15 zero-contact runs across 5 scenes via direct body-twist actuation (`SetLinearVel`/`SetAngularVel`) | [Causal audit](results/ea_cpsipp_closure/gazebo_threeway_causal_audit.md) |
| Track A1 · Native `RAWSimO.Core` RMFS (`P1`) | 42/42 zero-collision 600s fulfillment episodes; `Rust_EA_CPSIPP` beats `Rust_Orig_SIPP` on failed reservations over TCP bridge (`568.0` vs `641.7`) at `17.3x` lower planning timer than `CBS`, while native `FAR` stays faster (`0.0619 s`) under 2-station saturation | [RMFS CSV](results/ea_cpsipp_closure/rawsimo_native_42_episodes.csv) · [Audit](results/ea_cpsipp_closure/rawsimo_native_variant_and_timing_audit.md) |
| Cross-Layer L3–L4 · `MesoTE-Flow` blind confirm (`4001–4030`) | **9,780 total episode runs** across arms/ablations/budgets (`M1` `8,640` + `M2` `1,140`; `MesoTE_Flow_Full` `0` violations / `0` overruns at $\ge 25\text{ ms}$) + **3,030/3,030** finite-sample numerical checks of 4 proved properties: Discrete `51.23%` OT beats all 10 repo-adapted comparators (**+4.39 pp** vs `FlowBased_2025`, **+4.91 pp** vs `D_TPTS_2024`, **+8.32 pp** vs `DAD-inspired`, **+19.34 pp** vs `Anytime_PIBT_EDF`, Holm $p \le 4.36\times 10^{-7}$); Continuous K2 `64.17%` (**+5.08 pp** vs `FlowBased`, **+8.42 pp** vs `DAD-inspired`, **+5.50 pp** vs `PIBT`, *practical targets not fully met*); Railway `+0.72 pp`; all 3 Drop-One ablations Holm-significant | [Dossier](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md) · [Proofs](results/mesoteflow/THEORY_PROOFS_MESOTEFLOW.md) · [Fidelity/Originality](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md) · [M1](results/mesoteflow/CONFIRM_MASTER_REPORT.md) · [M2](results/mesoteflow/M2_DAD_THETA_CONFIRM_REPORT.md) |
| Parametric F1/F2 · `RF-MARS` & `W1–W5` OR×Control×RL Gates (`v1.7.0` / `v1.7.1`) | `19/19` `test_rf_mars.py` pass; **W1** diagnoses railway `+0.72 pp` (`70.80%` corridor overlap, junction `2->1` `+2.83 pp`, $p=0.041$); **W2/W4** (`1,779` runs, `0` violations) prove `PDG_Tarjan_DeadlockGuard` achieves `+278.06` crossings/h ($p=0.0273$) & `100`-AGV `0/10` deadlocks (`100% <= 3h`, `72/72` scheduled wagons absorbed, `52` active channel peak, `P95=0.18–0.21 ms`); **W3** (`360` OOD, `0` collisions/deadlocks/livelocks, *non-zero dispatch starvation*) cuts Heavy misallocation `-77%` & kitting wait `-11.8 min` (DFL `48.12 min` beats OR `48.99 min`, $p=0.023$); **W5** (`MAP-02 v3`, `0.25 s` dual latency, *unified-model adaptations*) shows `BVC` `0/30` contacts, `ORCA` `75/90` (`+57.5 pp` vs Shield, $p=0.0137$), `MPC` `0/10` unoccluded contacts; `RL01`/`RL03`/`Residual RL` honestly ruled `NO-GO` (*uncalibrated F1/F2 models, not F3*) | [Executive Summary](results/rf_mars_v5/PLAN_V5_EXECUTIVE_SUMMARY.md) · [Platform Spec](results/rf_mars_v5/RF_MARS_PLATFORM_SPEC.md) · [Manifest](results/rf_mars_v5/RF_MARS_V5_SUMMARY_MANIFEST.json) · [Runners (`W2–W5`)](experiments/rf_mars_v5/README.md) · [W1](results/rf_mars_v5/W1_WORKSHOP_V1_DIAGNOSTIC_REPORT.md) · [W2](results/rf_mars_v5/W2_RF_MARS_STRESS_REPORT.md) · [W3](results/rf_mars_v5/W3_L4_HETERO_KITTING_REPORT.md) · [W4](results/rf_mars_v5/W4_L3_TRAFFIC_LIVENESS_REPORT.md) · [W5](results/rf_mars_v5/W5_L2_CONTROL_BENCHMARK_REPORT.md) |
| Decoupled L2 / L3 / L4 Standalone Benchmarks & Proofs (`v1.8.0`) | **L3 Dominance (`3,001/3,001` checks)** + `2,160` C++17 `PIE-D` blind runs; **L3–L4 `MesoTE-Flow`** sharp step/assignment bounds (`3,650/3,650`), counterfactual Spearman `0.861`, verbatim `DAD-θ`, 5 exact MILPs & VDA 5050 v2.1.0; **L4 Decoupled (`5,520` OOD)** `NNVFA` `4.25%` MILP gap, scarcity `-8.36 pp` ($p=0.039$), Fork-Join Jensen gap `29.24 s`, `N=300` P95 `63–89 ms`; **L3 Spillback & Liveness (`1,200` runs)** SMDP `+11.10` trips vs `MaxPressure` ($p=0.018$), equal-budget `K=5` `RL-RH-PP`, proved starvation bound $A+18J+17$ (`90/90` zero locks); **L2 Occlusion-Viability (`1,100` runs)** `OccReach_BackupCBF_Filter` **`0/240` nominal contacts & `144/150` (`96.0%`) OOD completion** (`Hybrid` P95 `0.0171 ms`, silent-dropout & `GCBF+` proxy limits disclosed); **L5 Cross-Fidelity (`2,490` plans)** `ExecutionAware_Meso_ETA` restores tardiness Spearman $\rho$ `-0.025 -> +0.976` ($p=2.55\times 10^{-11}$) | [Manifest](results/decoupled_v6/DECOUPLED_V6_SUMMARY_MANIFEST.json) · [Runners](experiments/decoupled_v6/README.md) · [L2](results/decoupled_v6/L2_OCCLUSION_VIABILITY_REPORT.md) · [L3 Dominance](results/decoupled_v6/L3_DOMINANCE_AND_PIED_REPORT.md) · [L3 Liveness](results/decoupled_v6/L3_MULTIBOTTLENECK_LIVENESS_REPORT.md) · [L3–L4 Theory](results/decoupled_v6/L3_L4_MESOTEFLOW_DEEPENING_REPORT.md) · [L4](results/decoupled_v6/L4_DECOUPLED_HETERO_DISPATCH_REPORT.md) · [L5 Audit](results/decoupled_v6/L5_CROSS_FIDELITY_ETA_AUDIT_REPORT.md) |
| Confirmatory 30-Seed L2 / L3 / L4 Benchmarks & Conditional Proofs (`v1.9.0`) | **L3 Liveness–Capacity (`4,050` OOD, `1.34M` checks, `0` locks/violations)** proves $W\le A+14J_z+26$ & clears **4/4** Holm ($p\le 1.30\times 10^{-8}$): `LocalZone` (`+88.23` trips, `67.3%` recovery) & `Temporal LiveMaxFlow` (`+133.50` trips, `−10.38 pp` censoring, `−36.42` slots wait, `0.0015 ms` P95; separate 5-init spillback `SMDP` beats `MaxPressure` `+5.37` but loses to online `CMA-ES` `−2.61`, $p=0.021$); **L2 Dropout-Safe Backup CBF (`2,450` runs, `200/200` algebraic starts)** achieves **`0/30` contacts & `120/120` tasks** under packet-loss & stale-frame dropout (vs `v1.8` `25/30` contacts; **H3 `−83.33 pp`**, $p=1.19\times 10^{-7}$; **H2 `+36.60 pp`** vs finite-template `05-OCCMPC`, $p=1.12\times 10^{-8}$; **H1** vs bare `ORCA` inconclusive $p=0.109$; `+30%` overspeed & forged-timestamp falsifiers disclosed); **L4 Scarcity NNVFA (`13,140` runs × 5 fits)** beats `LVFA` (**`+0.387` kits / `−6.64 s`**, Holm $p\le 9.4\times 10^{-4}$) & cuts Heavy contention to `6.52%`, but is **inconclusive vs `Analytical_OR`** ($p=0.105$), with `2×2×2` attribution showing structural priors + linear TD (`11.84` kits) drive gains (`20` exact MILPs `0%` ref gap); **L3 Executor Diagnostic (`480` runs, `0` contacts)** finds granularity effect on `NoCone − Orig` unestablished (`+0.608 pp`, Holm $p=1$) | [Manifest](results/confirmatory_v7/CONFIRMATORY_V7_SUMMARY_MANIFEST.json) · [Runners](experiments/confirmatory_v7/README.md) · [L3 Pareto](results/confirmatory_v7/L3_LIVENESS_CAPACITY_PARETO_REPORT.md) · [L2 Dropout-Safe](results/confirmatory_v7/L2_DROPOUT_SAFE_BACKUP_REPORT.md) · [L4 Confirmatory](results/confirmatory_v7/L4_SCARCITY_NNVFA_CONFIRMATORY_REPORT.md) · [L3 Executor Diag](results/confirmatory_v7/L3_EXECUTOR_GRANULARITY_DIAGNOSTIC_REPORT.md) |
| Dual-Track Algorithmic Deepening & Unified `RF-MARS` $2^3$ System Study (`v2.0.0`) | **L3 Bounded Waiting (`DETA_Exact`/`DETA_Greedy`/`LEBA`)** clears joint criterion vs `GlobalDrain`, `Banker_Aging`, `RAS_ZoneBuffer` (`+174.9` trips vs `TE_FCFS` at `+8.51 pp` censoring), proves 3-zone $W\le A+19J_S+36$ (`87,420` waits `0` violations) & `Z=12,15` greedy P99 `0.00380 ms`; **L2 Branch-Diverging `05-OCCMPC` (`8,450` runs/pass)** verifies Scene-5 divergence (`495/555` OOD ticks), passes H1 (`0/30` vs `25/30`) & H2 (`+15.11 pp` vs `BranchOpt`), discloses H3 (`Naive_Inflated_PSF` parity `1,620/1,620`) & falsifiers; **L4 `SG-LADP` Pristine Blind (`6001..6030`, 5 DEV fits)** clears **4/4 Holm**: **`+0.607` kits / `−10.62 s`** vs `Analytical_OR` ($p\le 9.2\times 10^{-6}$) & **`+0.461` kits / `−9.58 s`** vs `ScarcityConstrained_NNVFA` ($p=2.6\times 10^{-7}$), atomic drop-one attribution; **Unified `RF-MARS` $2^3$ Transmission (`160` 24h runs)** calibrates `3`-slot (`9 s`) L3–L2 handoff margin (`0/7,200` overruns), lifts stressed output **`68.50->96.00` wagons/day** (`12.3%->100% <=3h`, L3 main effect `+27.99/day`), & quantifies non-transmission under zero-shot L4, padded L2, and `0.75×` bay bottlenecks (`−66.5%` attenuation) | [Manifest](results/dual_track_v8/DUAL_TRACK_V8_SUMMARY_MANIFEST.json) · [Runners](experiments/dual_track_v8/README.md) · [L3 External/Multi-Hop](results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [L2 Branch CMPC](results/dual_track_v8/L2_BRANCH_CMPC_DROPOUT_REPORT.md) · [L4 `6001..6030`](results/dual_track_v8/L4_STRUCTURE_GUIDED_LADP_REPORT.md) · [`RF-MARS` $2^3$ System](results/dual_track_v8/RF_MARS_3LAYER_TRANSMISSION_REPORT.md) |
| Multi-Layer System Evolution: Headway Separation, In-Domain L4 Transfer, Docking Loop & Bottleneck Sizing (`v2.1.0`) | **L3 Pristine `8001..8030` & Bursty Margin (`2,010` runs/pass)** confirms `DETA_Exact` joint superiority vs `GlobalDrain`/`Banker_Aging`/`RAS` (`0` bound violations across per-arm `H=2,3` tables; `TE_FCFS` trade-off preserved) and shows receipt-driven `DETA_AdaptiveMargin` (`12.73%` overruns) improves on `Static_0` (`22.63%`) but trails `Static_3` (`0.00%`) under unannounced bursts; **L2 Headway Separation (`6001..6030`, `10,650` runs/pass)** proves exact band `5.51565 < h <= 13.51565 s` (Thm. 2) and clears **4/4 Holm** with adaptive **`1,620/1,620` (`0` contacts)** vs fixed PSF **`0/1,620`** (`−66.60 s` restricted mean, $p=7.45\times 10^{-9}$; sparse tie & 2 falsifiers retained); **L4 In-Domain `CA-SG-LADP` (`8101..8130`, 5 fits)** reverses zero-shot negative transfer (**3/4 Holm**: `100.90->106.04` wagons/day, `70.0%->89.1% <=3h`, `+6.42/day` background buffer; `MesoShadowPrice` synergy null `−1.10 pp`, $p=0.162$); **L2 7-Stage Docking Loop (`7101..7130`, `38,880` transfers/pass)** clears **4/4 Holm** (`AdaptiveServo_Dock` **`99.58%`** vs `59.16%`/`39.29%`, `−37.20 s` P95, `25,664` accepted receipts verified by original `tools/wheelset_scene/` validators, `12/12` faults rejected, `0` contacts, uncalibrated F2); **L5 Bottleneck Prediction & CAPEX (`8201..8230`, `12,470` days/pass)** beats oracle persistence (`0.317/0.325` Macro-F1, `169/157` anticipated onsets) and `Static_000` (`+7.90` wagons/day, `+35.42 pp`), gives optimal sizing `(5,6,2,1)`/`(6,7,3,2)`/`(7,7,3,2)` (`Static_000` infeasible), and honestly reports **no gain over always-on static stacks or `Reactive_Only`** (`−0.083 pp`, $p=0.883$; relative CAPEX saving `0.0`) | [Manifest](results/system_evolution_v9/SYSTEM_EVOLUTION_V9_SUMMARY_MANIFEST.json) · [Runners](experiments/system_evolution_v9/README.md) · [L3 Pristine/Burst](results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) · [L2 Headway/Thm. 2](results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [L4 Transfer](results/system_evolution_v9/L4_CONGESTION_TRANSFER_REPORT.md) · [L2 Docking Loop](results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) · [L5 Bottleneck/CAPEX](results/system_evolution_v9/RF_MARS_BOTTLENECK_SYSTEM_REPORT.md) |

<details>
<summary>Track A1, MesoTE-Flow & Track B disclosures, empirical boundaries, and figures</summary>

<p align="center">
  <img src="results/figures/fig1_core_sched_overview.png" alt="CoRe-Sched closed-loop architecture" width="96%" />
  <img src="results/figures/fig7_dual_cohort_and_ablation.png" alt="Dual holdout and ablation results" width="96%" />
</p>

- **Track B disclaimers**: The two incomplete holdout episodes remain in the raw data. CoRe-Sched is not first on every cost metric; literature baselines use domain-adapted implementations.
- **Track A1 scientific boundaries**:
  - `PartialCone` local repair remains **`UNRESOLVED / NON-ESSENTIAL`**: across `840` fresh blind runs (`8101–8110`), `H4b_FilteredExec` (`79.10%`, `28.8 s` mean stall) vs `H4b_NoCone` (`79.06%`, `15.8 s` mean stall) differed by only `+0.04 pp` (Holm $p=0.770$), and gated `H4c_GatedCone` missed pre-registered `U3`/`U0`/`U5` criteria; the reproducible core gain comes from time-varying congestion SIPP + filtered execution feedback (`H4b_NoCone`).
  - Against `PIBT_ADG_Continuous` (`+2.13 pp`), the topology-clustered 95% CI crosses zero (`[-0.66, +4.92] pp`), so cross-topology generalization remains open.
  - On pure synchronous discrete grids (`8101–8105`, 5 seeds/map), **Full Discrete `CPS-A*`** (`613.0 / 1201.8` tasks) outperforms discrete `Orig_SIPP` and `EA-CPSIPP`; `EA-CPSIPP`'s verified advantage domain is specifically **continuous physical execution under uncertainty and braking shields**.
  - Under `exact_wait_dom=True`, dominance applies strictly to static edge costs (`beta = 0`); bounded `pareto_labels` and `deadline_us` make the solver an **anytime bounded-label heuristic search** with **no formal $\varepsilon$-suboptimality bound**.
  - Frozen RL policies (`IDEA_A`, `IDEA_D`, `IDEA_E`) kept `ZeroCol=True` across all blind episodes, but scored `-4.57%` to `-0.01%` relative vs the strongest deterministic rule (missing the pre-registered `+3%` gate); in the 5 Gazebo scenes, `IDEA_E_PPO` selected `NominalGo` on `100%` of inferences, so physical braking came from `AdaptiveTrafficShield`.
  - Historical single-episode `U5 -0.0087 m` remains `UNREPRODUCED_IN_114_PHS_SWEEP`; continuous `C1_CPSAStar_L1T1` represents our swept-shield config, not the original paper's full discrete setup; real `SCOUT Mini` CAN bus remains bench/`vcan0` only (no factory deployment).
- **`MesoTE-Flow` scientific boundaries**:
  - **Pre-registered K2 practical targets NOT fully met**: Statistical improvement is confirmed, but K2 fell slightly below all three pre-registered practical targets (`64.17% < 65%`, `+5.08 pp < +6 pp` vs `FlowBased_2025`, `+4.46 pp < +7.5 pp` vs `D_TPTS_2024`).
  - **Scoped safety & latency envelope**: Zero violations and zero overruns apply strictly to `MesoTE_Flow_Full` at $\ge 25\text{ ms}$ (measured observations, not a hard RTOS WCET proof); `D_TPTS_2024` recorded `1` protocol violation (Map B seed `4014` K2), and pure-Python `MesoTE_Flow_Full` overran at `5 ms` (`733` overruns) and `10 ms` (`41` overruns).
  - **Deadline vs. raw-throughput / latency Pareto**: `Anytime_PIBT_EDF` runs in `0.111 ms` P95 discrete / `0.155 ms` P95 continuous and completes more raw tasks regardless of deadline (`78.84%` vs `76.32%` discrete; `84.04%` vs `77.25%` K2), while trailing sharply on on-time delivery (`-19.34 pp` / `-5.50 pp`).
  - **`DAD_Theta_2026` full-text audit**: Verified against `10.3390/systems14050494` as a **mechanism-level partial adaptation** (`DAD-inspired deadline-slack deferral`), not a verbatim author reproduction ([audit](results/mesoteflow/DAD_THETA_AND_ORIGINALITY_AUDIT.md)); all comparator scores reflect repository implementations/adaptations, not direct author-code numbers.
  - **Excluded development-set mechanisms & modest railway gain**: Deferred commitment (`R2`, `-0.083 pp` null) and 3-way online slotting (`R4`, `-6.154 pp`) are excluded; `workshop_v1` railway gain (`+0.72 pp`) remains modest and under mechanistic investigation.

</details>

### Active research frontier

Building atop the frozen **Track A1 (`EA-CPSIPP`)** and confirmed **L3–L4 (`MesoTE-Flow`)** baselines (`amr_sched/mesoteflow/`), active research focuses vertically on **L2–L4** across complementary fronts:
- **Track A2 (Learning-Driven Physical Coordination, L2–L3)**: multi-bottleneck traffic regulation (`A2-01`), predictive congestion fields (`A2-02`), joint PDG dependency recovery (`A2-03`), and formal `MPC`/`CBF-QP`-anchored interactive motion coordination (`A2-04`) across the Rust continuous world, `RAWSimO.Core`, and Gazebo ODE.
- **Cross-Layer Deadline-Budgeted Lifelong MAPD (`MesoTE-Flow`, L3–L4 — Blind Confirmed in `v1.6.0`)**: mesoscopic dual-offset time-bucketed convex shadow pricing, multi-corridor flow, and VDA 5050 `Base`/`Horizon` braking-aware hysteresis ([core package](amr_sched/mesoteflow/), [evidence dossier](results/mesoteflow/SCIENTIFIC_EVIDENCE_AND_BOUNDARIES.md)); future work targets sub-10 ms Rust acceleration and standalone L4 online combinatorial optimization.

## Quick start

Requirements: Python 3.10+ and a Rust toolchain. ROS 2, Gazebo and .NET 6+ are optional for their respective integration components.

```bash
git clone https://github.com/AmaneSuzuha000/AMR-Scheduler.git
cd AMR-Scheduler
cargo build --release --manifest-path crates/Cargo.toml
cargo build --release --manifest-path crates/adaptive_traffic_core/Cargo.toml
python -m pip install -r requirements.txt
python -m pip install -e ".[dev,viz,web,rl]"
python -m amr_sched --tasks 50 --agvs 6 --layout workshop --planner rust_spacetime_astar
```

### Verification

```bash
python -m pytest -q
cargo test --manifest-path crates/Cargo.toml
cargo test --manifest-path crates/adaptive_traffic_core/Cargo.toml
dotnet test Tests/RAWSimO.Live.Tests/RAWSimO.Live.Tests.csproj -c Release
dotnet test Tests/RAWSimO.Core.Tests/RAWSimO.Core.Tests.csproj -c Release
python tools/data_manifest.py --check
```

The `.NET` tests target `net6.0` (run on Linux CI; on newer local Windows SDKs without a `net6.0` shared runtime, inspect via compatible host tooling). Frozen blind splits (`8001–8010`) must remain untouched when changing or developing Track A2 algorithms.

## Repository map

| Path | Purpose |
|---|---|
| [`amr_sched/`](amr_sched/) · [`amr_sched/mesoteflow/`](amr_sched/mesoteflow/) · [`amr_sched/rf_mars/`](amr_sched/rf_mars/) · [`amr_sched/platform/`](amr_sched/platform/) | Python models, schedulers, frozen `MesoTE-Flow` core, parametric `RF-MARS` F1 benchmark, planning adapters, learning & asset registry |
| [`crates/`](crates/) · [`crates/adaptive_traffic_core/`](crates/adaptive_traffic_core/) | Native Rust interval core, Spacetime A*/SIPP & time-varying congestion/continuous physics kernel |
| [`experiments/`](experiments/) | Research runners (`ea_cpsipp_closure`, `foundation_audit`, `track_a2`, etc.), training and audits |
| [`results/`](results/) | Experimental CSV ledgers, scientific audits, dossiers and publication figures |
| [`scenes/`](scenes/) · [`simulation/`](simulation/) | Scenario and Gazebo / workshop simulation assets |
| [`tools/`](tools/) · [`tools/rawsimo_native_backend/`](tools/rawsimo_native_backend/) · [`interop/`](interop/) | Bridges, verification utilities and `RAWSimO.Core` TCP PathFinder backend |
| [`RAWSimO.Core/`](RAWSimO.Core/) · [`RAWSimO.Live/`](RAWSimO.Live/) · [`RAWSimO.Visualization/`](RAWSimO.Visualization/) | C# RMFS core simulator, live TCP transport and WPF visualization console |
| [`web/`](web/) · [`Tests/`](Tests/) | Monitoring dashboard and Python / C# automated test suites |

## Development roadmap

- [x] Shared industrial models and native spatiotemporal planning kernels
- [x] Track B historical holdouts and mechanism ablations
- [x] Initial dual-fidelity compatibility audit and physical safety experiments
- [x] Time-varying `EA-CPSIPP` blind evaluation (`8001–8010`), `E1/E2` addendum (`8101–8110`), `RAWSimO.Core` / Gazebo validation & `amr_sched.platform` registry (`Track A1` frozen)
- [x] Cross-layer L3–L4 `MesoTE-Flow` formal theorem audit (`3,030/3,030`) & unseen blind confirmation (`9,780` episodes on `4001–4030`) (`v1.6.0`)
- [ ] Learning-driven multi-bottleneck traffic coordination proving verified gains over strong deterministic baselines (`Track A2`)
- [ ] Real-robot CAN/chassis hardware integration beyond bench/`vcan0` and Gazebo velocity proxies
- [ ] Versioned public research SDK, experiment registry and benchmark packages

## Documentation & license

[Architecture](docs/architecture/ARCHITECTURE.md) · [Protocols](PROTOCOLS.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [RAWSim-O upstream notes](README-RAWSimO.md)

Original code is licensed under [GPL-3.0](LICENSE). Upstream RAWSim-O components retain their original licenses; see [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt). CPS-A* research follows the original [CPSAStar-TRC](https://github.com/pengguo-hub/CPSAStar-TRC) work; external unlicensed manuscript artifacts remain excluded from distribution.

This is research software, not a certified industrial safety controller. Reported safety and latency results are conditional on their experimental protocols.
