# Task 2: EA-CPSIPP Manuscript Technical Dossier (`10`-Section Archive)

## 1. Problem Formulation
Consider a lifelong multi-robot warehouse graph $G = (V, E)$ lifted into a 2D continuous workspace $\mathcal{W} \subset \mathbb{R}^2$ occupied by static racks/walls $\mathcal{O}_{\text{wall}}$ and dynamic exogenous agents/intruders. Robots $r \in \mathcal{R}$ serve online pickup–dropoff transport tasks under unicycle kinematics $(\dot x, \dot y, \dot\theta) = (v\cos\theta, v\sin\theta, \omega)$, bounded accelerations $(a_v, a_\omega)$, and body footprint $\mathcal{B}(r)$. A planning episode minimizes cumulative travel time and spatiotemporal congestion exposure while maintaining zero body-to-obstacle/peer swept collisions over $M_{\text{sub}} = 5$ kinematic integration sub-steps per control tick.

## 2. Execution Uncertainty Model (`U0`, `U3`, `U5`)
Following exogenous decoupling (`DeterministicExogenousTraceAsset`), disturbances are pre-sampled purely from `(scenario, uncertainty_regime, seed, robot/task index)` with `PYTHONHASHSEED`-invariant CRC32 seeding:
- `U0_Clean`: nominal velocity, deterministic station service duration, zero telemetry lag.
- `U3_ServiceCV0.8`: heavy-tailed workstation service time variability ($\text{CV} = 0.8$), inducing staggered release waves at chokepoints.
- `U5_Coupled`: heterogeneous robot speeds coupled with sensing observation delay ($0.8\,\text{s}$), command actuation delay ($0.4\,\text{s}$), service variance ($\text{CV}=0.6$), and exogenous slowdowns.

## 3. Reservation-Driven Time-Varying Congestion
Classical CPS-A* smooths spatial-temporal pressure via a 3D tensor over sub-steps, whereas our `SlotCongestionField` coarse-buckets reservations by `slot_delta` ticks over $L \in \{0,1\}$-hop spatial neighborhood and $T \in \{0,1\}$-slot temporal horizon with an O(1) epoch-cached flat buffer (`slot_phi_cached`). For edge $e=(u,v)$ departed at $t_d$ and arrived at $t_a$, we evaluate the cumulative time-varying integral:
$$J(e, t_d, t_a) = c_{\text{motion}}(e) + \lambda_{\text{cps}} \int_{t_d}^{t_a} \phi_{\text{slot}}(e, t)\,dt + \lambda_{\text{exec}} \int_{t_d}^{t_a} \phi_{\text{exec}}(e, t)\,dt$$
rather than evaluating a frozen congestion snapshot at $t = t_{\text{plan}}$.

## 4. Wait-Cost-Aware Pareto Safe Interval Search & Mathematical Boundaries
- **State & Dominance**: Each search node spans `(vertex v, safe_interval id, predecessor edge pred)` with arrival timestamp $t$ and accumulated scalar cost $g$. Under `exact_wait_dom=True` on a static edge graph, label $(t_a, g_a)$ dominates $(t_b, g_b)$ on identical `(v, safe_interval)` iff $t_a \le t_b$ and $g_a + W(v, t_a \to t_b) \le g_b + 10^{-9}$, because holding from $t_a$ to $t_b$ inside the contiguous safe interval stays conflict-free and reaches every suffix extension at no higher cost when transition cost depends solely on `(u,v,dep_t)`.
- **Strict Mathematical Boundaries (No Unproved Guarantees)**:
  1. When configuration-dependent turn penalties $(\beta > 0)$ depend on predecessor orientation, arrival cost becomes path-dependent unless predecessor heading is part of the Pareto state key.
  2. Pruning each `(v, safe_interval)` list to `pareto_labels <= K` (`K=3` in `H3`/`H4b`), sampling event-driven departures (`multi_dep_k <= 4`), and cutting search at microsecond wall budget (`deadline_us`) render the production solver a **bounded-label anytime heuristic search**; **no formal $\varepsilon$-suboptimality bound, global optimality, or completeness guarantee is claimed**.

## 5. Persistence-Filtered Execution Feedback (`H4b`)
Under `U5_Coupled` telemetry delay ($0.8\,\text{s}$), raw velocity throttling (`v < 0.20`) double-counts legitimate intersection yields and injects lingering false hazards (`H4_EA_CPSIPP_Full` `80.11%` in `U3`). `H4b_FilteredExec` updates `ExecDensityField` solely from **(a)** active loaded/empty stalls persisting $\ge 1.5\,\text{s}$ outside workstation service and **(b)** observed exogenous intruders, decaying at `0.78` per planning epoch (`81.04%` in `U3`, `+0.93 pp` over raw `H4`).

## 6. Physical Dependency Graph (PDG) & Conditional `PartialCone`
Physical PDG constructs directed runtime wait-for dependencies `(blocker -> blocked, node)` over delayed continuous robots and repairs affected sub-fleets via `PartialCone` scopes. **Critical Empirical Condition**: While helpful under coupled cascades (`U5`), in blind `U3_ServiceCV0.8` `H4b_NoCone` achieved `82.78%` vs `H4b_FilteredExec` `81.04%` (**`-1.74 pp`**). Hence `Physical PDG + PartialCone` is documented honestly as a **conditional** repair layer (`CONDITIONAL GO`), not unconditionally superior to clean time-varying search.

## 7. Complexity & Anytime Computational Budget
Coalescing colinear/open intervals reduces search expansions by **~20x–35x** vs sub-step A* (`128–176` vs `3,868–4,448` expansions/call in continuous blind tests). With `SearchScratch` arena reuse and epoch-cached `slot_phi`, `N=100` sustained 160 s continuous fleet execution achieves `8.26x` real-time (`P50=4.7 ms`, `P95=6.2 ms`, `P99=7.5 ms`, `Max=8.8 ms`, `PeakRSS=254.7 MB`).

## 8. Safety & Execution Architecture
All 13 arms (deterministic and RL) share the hardened `AdaptiveTrafficShieldProxy` (`RustWorldBridge`), enforcing two-disc / capsule spatial clearance and delay-compensated braking invariance (`-0.0525 m -> +0.15341 m` on the adversarial delayed-corner fixture). Shared shield protection explains `ZeroCol=True` uniformly across planners and is NOT attributed solely to `EA-CPSIPP` planning.

## 9. Final Blind Evaluation (`seeds 8001–8010`, Unsealed Once)
- **Discrete MAPF (`78` runs)**: `ZeroConf = True` across `Official_Map_B` (`80` AGVs) and `ScaleA_Warehouse_80x60` (`400` AGVs).
- **Continuous Physics (`1,560` runs across `120` paired conditions × `13` arms)**:
  - `H4b_FilteredExec` vs `Orig_SIPP` equal-weight regime mean: **`72.36% -> 77.37%` (`+5.01 pp` / `+6.92%` rel, CI `[3.35, 6.79] pp`)**, ZeroCol `1,560/1,560`.
  - No single deterministic variant wins all 3 regimes (`U0: H4 83.62%`, `U3: H4b_NoCone 82.78%`, `U5: Det_Adaptive 69.25%`).
  - Pre-registered RL `3%` gate: all RL policies achieved `ZeroCol = True` but missed `+3%` (`-4.57%` to `-0.01%` relative vs `best_det`).

## 10. External Simulation (Gazebo 11 ODE & `RAWSimO.Core`), Literature Positioning & Limitations
- **Verified Nearest-Neighbor Bibliography**:
- **[8721]** (2022, *IEEE Robotics and Automation Letters*, DOI `10.1109/lra.2022.3187265`): *Prioritized Safe Interval Path Planning for Multi-Agent Pathfinding With Continuous Time on 2D Roadmaps* [`oa_pdf`]
- **[9209]** (2024, *International Joint Conference on Artificial Intelligence*, DOI `10.24963/ijcai.2024/754`): *Zeta*-SIPP: Improved Time-Optimal Any-Angle Safe-Interval Path Planning* [`oa_pdf`]
- **[8338]** (2024, *Proceedings of the International Conference on Automated Planning and Scheduling*, DOI `10.1609/icaps.v34i1.31519`): *Robust Multi-Agent Pathfinding with Continuous Time* [`oa_pdf`]
- **[9141]** (2021, *arXiv (Cornell University)*, DOI `10.48550/arxiv.2108.00745`): *Multi-objective Conflict-based Search Using Safe-interval Path Planning* [`oa_pdf`]
- **[14713]** (2026, *arXiv*, DOI `10.1609/socs.v19i1.43072`): *Precomputing Multi-Agent Path Replanning Using Temporal Flexibility* [`oa_pdf`]
- **[8984]** (2026, *Proceedings - IEEE International Conference on Robotics and Automation/Proceedings*, DOI `10.1109/icra57385.2026.11695725`): *Should I Replan? Learning to Spot the Right Time in Robust MAPF Execution* [`oa_pdf`]
- **[8990]** (2026, *Proceedings of the International Conference on Automated Planning and Scheduling*, DOI `10.1609/icaps.v36i1.42860`): *Analyzing Planner Design Trade-Offs for MAPF Under ADG-Based Realistic Execution* [`oa_pdf`]
- **[8992]** (2026, *IEEE Robotics and Automation Letters*, DOI `10.1109/lra.2026.3688062`): *Advancing MAPF Toward the Real World: A Scalable Multi-Agent Realistic Testbed (SMART)* [`oa_pdf`]
- **[9114]** (2026, *arXiv (Cornell University)*, DOI `10.48550/arxiv.2602.15721`): *Lifelong Scalable Multi-Agent Realistic Testbed and A Comprehensive Study on Design Choices in Lifelong AGV Fleet Management Systems* [`oa_pdf`]
- **[8744]** (2026, *arXiv (Cornell University)*, DOI `10.48550/arxiv.2605.20929`): *STEAM: A Training-Free Congestion-Aware Enhancement Framework for Decentralized Multi-Agent Path Finding* [`oa_pdf`]
- **[8763]** (2026, *IEEE International Conference on Emerging Technologies and Factory Automation (ETFA)*, DOI `10.1109/etfa68377.2026.11725143`): *Hierarchical Decentralized Multi-Agent Path Finding with Congestion-Aware Cost Heuristics* [`paywalled_needs_institution`]
- **[8472]** (2026, *Lecture notes in computer science*, DOI `10.1007/978-981-92-3381-6_20`): *Congestion-Aware Evidence-Driven Multi-agent Path Finding* [`institutional_pdf`]
- **[4963]** (2017, *Multilingual Matters (Channel View Publications)*, DOI `10.48550/arxiv.1710.04726`): *RAWSim-O: A Simulation Framework for Robotic Mobile Fulfillment Systems* [`oa_pdf`]
- **Differentiation**: Unlike discrete-time STEAM (`[8744]`) or single-shot/road-map SIPP (`[8721]`, `[9209]`), `EA-CPSIPP` pairs **time-varying cumulative congestion integration** with **persistence-filtered execution density** across both our native swept kernel and two external simulators: (i) **Gazebo 11 ODE (`15/15`, `0/0/0` contacts)** via direct velocity actuation (`SetLinearVel`/`SetAngularVel`, bypassing low-level wheel slip/torque), and (ii) **native `RAWSimO.Core` RMFS (`42/42`, `0` collisions)** where `Rust_EA_CPSIPP` matches `CBS`/`WHCAv` item output (`111–112` items) at `17.3x` faster planning CPU than `CBS` (`0.94 s vs 16.20 s`), while natively fast `FAR` (`0.0619 s`) remains lower in planning latency and failed reservations (`123.7` vs `568.0` at 28 bots) because `RAWSimO.Core` station pick speed saturates around `112` items/600s and cross-process TCP serialization adds IPC overhead.
