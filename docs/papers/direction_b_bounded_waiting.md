# Paper Outline B · Bounded-Waiting Traffic Coordination for Industrial Multi-AGV Systems

- **Target Venues**: *IEEE Transactions on Automation Science and Engineering* (IEEE T-ASE), *IEEE Transactions on Intelligent Transportation Systems* (T-ITS), or *IEEE Robotics and Automation Letters* (RA-L)
- **Backing Evidence Packs**: [L3_BOUNDED_WAITING_EXTERNAL_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/dual_track_v8/L3_BOUNDED_WAITING_EXTERNAL_REPORT.md) · [THEORY_BOUNDED_WAITING_V8.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/dual_track_v8/THEORY_BOUNDED_WAITING_V8.md) · [L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/system_evolution_v9/L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md) · [DIRECTION_B_ORIGINALITY_AUDIT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/DIRECTION_B_ORIGINALITY_AUDIT.md) · [PHYSICAL_VALIDATION_SECTIONS_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/PHYSICAL_VALIDATION_SECTIONS_REPORT.md)
- **Fidelity Boundary**: Native traffic reservation kernel (`F1`), closed-loop unicycle + Rust `MetricShield` crossing replay (`F2`), and B7 industrial `FOLLOW`/`PATH_LOCK` demonstrator audit (`F2`); assumes bounded stall faults and refuge accessibility (`assumption_breaches` instrumented online).

---

## 1. Abstract & Research Gap

Classical multi-AGV zone coordination strategies guarantee either deadlock-freedom via cyclic precedence / Banker admission (`pratissoli_2023_tase`, `verma_2024_access`, `lee_lin_1995_ijpr`) or finite-release quiescent completion via Safe Havens (`hirayama_2026_haven`), while pure rolling-horizon optimizers (`li_2021_rhcr`) maximize throughput without per-request starvation bounds. Under continuing asymmetric arrivals across multi-footprint shared corridors, an un-aged majority lane can indefinitely starve minority cross-traffic—even when global livelock/deadlock checks pass. We formulate **Deadline-Escrow Temporal Admission (`DETA_Exact` / polynomial `DETA_Greedy`)** and **Local-Escalation Batch Admission (`LEBA`)**, proving explicit per-request worst-case waiting bounds $W_{\max}$, mapping the throughput–fairness Pareto frontier on `2,010+` pristine OOD runs, verifying zero-violation bursty handoff margins when coupled with L2 delays, and closing continuous unicycle safety replay.

---

## 2. Conditional Theory & Mechanism

1. **Escrow Deadline & Bounded Head-Deferral Law**:
   - Each arriving crossing request receives an immutable aged escrow deadline bounded by remaining conflict count $A$, per-stage service window $J_S$, and max head deferrals (`max_head_deferrals = 3` in runtime `DETA`).
   - Proved direct-conflict wait bounds (`THEORY_BOUNDED_WAITING_V8.md`): $W \le A + 14 J_S + 26$ slots for 2-zone routes and $W \le A + 19 J_S + 36$ slots for 3-zone routes, conditional on accessible zone refuges, bounded duration faults, and atomic zone handoffs.
2. **Polynomial Admission Operator (`DETA_Greedy`)**:
   - Matches `DETA_Exact` zero wait-bound violations while keeping P99 admission latency at **`0.00380 ms`** (`Z=12, 15`), suitable for real-time 100+ AGV control loops.

---

## 3. Verified Quantitative Findings (`v1.9` / `v2.0` / `v2.1` + `P6`)

1. **Direct-Conflict Audit Scale**:
   - **`87,420`** 3-zone waits audited with **`0` bound violations and `0` structural locks** (`1,341,590` earlier OOD admissions in `v1.9` likewise `0` violations).
2. **Pristine `8001..8030` Blind Confirmation (`2,010` episodes/pass, `L3_PRISTINE_ADAPTIVE_MARGIN_REPORT.md`)**:
   - **`DETA_Exact` vs Deadlock-Safe Baselines**: Jointly increased completed trips AND reduced minority admission censoring against `GlobalDrain_Guard` (`+133.63` trips, `−10.15 pp` censoring, Holm $p=7.45\times 10^{-9}$), `Banker_Aging_Hybrid` (`+34.87` trips, `−4.31 pp`, Holm $p=1.64\times 10^{-7}$), and `RAS_ZoneBuffer_Guard` (`+130.48` trips, `−10.60 pp`, Holm $p=7.45\times 10^{-9}$).
   - **Exposed Capacity–Fairness Trade-Off vs `TE_FCFS_Reservation`**: `DETA_Exact` achieved **`+175.78` more trips** at **`+6.68 pp`** higher minority censoring than pure age-strict FIFO, delineating the tunable throughput–fairness Pareto frontier.
3. **L3–L2 Bursty Handoff & Margin Coupling**:
   - At zero timing margin, atomic L2 dropout delays triggered `25.81%` window overruns (`RF_MARS_3LAYER_TRANSMISSION_REPORT.md`); adding **`3` slots (`9 s`)** eliminated overruns (`0/7,200`) and lifted staleness-aware throughput (`272.83 -> 382.42` trips).
   - On bursty handoff (`54` burst / `306` quiet slots), receipt-driven `DETA_AdaptiveMargin` (`290.30` trips, `12.73%` overruns) outperformed `Static_Margin_0` (`243.08`, `22.63%`) while transparently trailing always-padded `Static_Margin_3` (`408.17`, `0.00%`) during unannounced burst onsets.
4. **End-to-End `RF-MARS` System Transmission & v2.2.1 100-AGV Industrial Audit**:
   - Enabling L3 admission inside the $2^3$ 24h transport-bottleneck experiment (`160` runs, `7001..7020`, `96` wagons/day) dominated wagon throughput (**`+27.99` wagons/day**, Holm $p=1.91\times 10^{-6}$).
   - In `v2.2.1` coupled 100-AGV acceptance (`railway03_slp`, `9701..9710`), `FOLLOW` corridor headway coordination raised completed wagons from `31.20/50` (`PATH_LOCK`) to **`34.20/50`** (`0` collisions/deadlocks/headway violations).
5. **Section B-Phys · Lightweight F2 Continuous Crossing Replay (`P6`, 10 seeds)**:
   - Replaying `DETA` admission grants under closed-loop continuous motion (`MetricShield` native C/Rust active): **`0` contacts / 10 runs**, **`6.800 m`** mean minimum crossing clearance, and **`220.00 s`** mean maximum observed admission wait (explicitly logging `assumption_breaches` when synthetic arrival stress exceeds nominal $D$-bounds).

---

## 4. Literature Positioning & Scope Guardrails

- **Verified Separation**: `pratissoli_2023_tase` (`#9663`) checks acyclic precedence without wait bounds; `zhao_2021_simpat` (`#9642`) uses adjacent refuge zones without aged exit deadlines; `verma_2024_access` (`#9618`) guarantees cycle-pursuit freedom without FIFO minority censoring bounds; `hirayama_2026_haven` & `li_2021_rhcr` leave persistent minority starvation unbounded.
- **Guardrail**: Guarantees are strictly conditional on bounded fault magnitude and accessible refuges; runtime `assumption_breaches` explicitly flag out-of-envelope stress.
