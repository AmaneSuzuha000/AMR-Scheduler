# Paper Outline A · Integrated Production and Non-Nested Heterogeneous AGV Scheduling for Railway Bogie Maintenance

- **Target Venues**: *IEEE Transactions on Automation Science and Engineering* (IEEE T-ASE), *Computers & Operations Research* (COR), or *European Journal of Operational Research* (EJOR)
- **Backing Evidence Packs**: [BOGIE_NON_NESTED_V11_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/bogie_non_nested_v11/BOGIE_NON_NESTED_V11_REPORT.md) · [DIRECTION_A_ORIGINALITY_AUDIT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/DIRECTION_A_ORIGINALITY_AUDIT.md) · [PHYSICAL_VALIDATION_SECTIONS_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/PHYSICAL_VALIDATION_SECTIONS_REPORT.md) · [verified_track_r_refs.bib](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/verified_track_r_refs.bib)
- **Fidelity Boundary**: Discrete-event + CP-SAT (`F1`) + closed-loop continuous unicycle kinematics / `AdaptiveServoDock` / native Rust `MetricShield` (`F2`). Does not claim on-site `F3` factory calibration.

---

## 1. Abstract & Research Gap

Modern railway freight bogie maintenance operates as a closed total–split–total directed acyclic graph (DAG): each arriving bogie undergoes disassembly, splits across four parallel refurbishment sublines ($\mathcal{K} = \{\text{frame}, \text{wheelset}, \text{axlebox}, \text{brake\_rigging}\}$), and rejoins at reassembly under safety-critical serial-identity custody (`FULL_SERIAL_MATCHED`) or mixed safety-critical + pooled subcomponent kitting (`HYBRID_KITTING`). Prior scheduling studies (e.g., `shi_guo_2026_bogie`, `sun_2025_wagon_overhaul`, `li_2026_cor_fjsp_agv`) assume either homogeneous AGVs or strictly **monotone nested** capability hierarchies ($\text{Heavy} \supset \text{Medium} \supset \text{Light}$), where a single class-tier rank suffices to price scarcity. When real shop-floor tooling fixtures violate nested inclusion—forming a non-chain bipartite capability graph $G_{\text{cap}}$ across five classes (`Frame_AGV`, `Wheelset_AGV`, `Universal_Heavy_AGV`, `Flex_Medium_AGV`, `Light_Flat_AGV`)—monotone class penalties cannot identify which incomparable component subset $U \subseteq \mathcal{K}$ violates Hall-like capacity demand. We contribute an exact non-nested integrated production–transport model, the **`BMF_FJ`** online bipartite matching algorithm coupling exact 15-subset Hall min-cut pricing with Fork-Join critical-path credits, a `0.00%`-gap OR-Tools CP-SAT reference formulation, 30-seed blind statistical validation, and closed-loop F2 kinematic replay.

---

## 2. Mathematical Formulation & Theoretical Proposition

1. **Production–Transport–Junction Coupling**:
   - Disassembly bays ($b \in \{0,\dots,B_{\text{dis}}-1\}$), parallel branch refurbishment bays ($b_k$ for $k \in \mathcal{K}$), and reassembly bays enforce bay no-overlap intervals `[start_s, end_s)`.
   - Shared spine junctions $\mathcal{J} = \{J_{\text{WEST}}, J_{\text{MID}}, J_{\text{EAST}}\}$ enforce exclusive temporal leases $\sum_a x_{a,r,t} \le 1$ inside both exact CP-SAT (`AddNoOverlap`) and guarded discrete-event simulation (`JunctionCalendar`), yielding bitwise identical feasibility semantics (`verify_schedule_integrity`: `0` errors across all runs).
   - Custody join gate: $S_i^{\text{asm}} \ge \max_{k \in \mathcal{K}} C_{i,k}^{\text{ret}}$ (`FULL_SERIAL_MATCHED`) or 1-to-1 permutation matching on pooled `POOLED_COMPONENTS` (`axlebox`, `brake_rigging`) with strict instance identity on `SAFETY_CRITICAL_COMPONENTS` (`frame`, `wheelset`) (`HYBRID_KITTING`).
2. **Objective**: Minimize $100 \cdot \sum_{i \in \mathcal{B}} \max(0, C_i^{\text{asm}} - d_i) + \max_{i \in \mathcal{B}} C_i^{\text{asm}}$ (`total_tardiness_s` + `makespan_s`).
3. **Proposition (Hall-Subset Bottleneck Dominance under Non-Nested Tooling)**:
   When $G_{\text{cap}} = (\mathcal{C}, \mathcal{K}, E)$ violates chain inclusion ($\exists c_1, c_2 : \Gamma(c_1) \not\subseteq \Gamma(c_2)$ and $\Gamma(c_2) \not\subseteq \Gamma(c_1)$), evaluating the congestion ratio $\sigma(U) = \hat{D}(U) / (0.5 + \hat{S}(N(U)))$ over all $2^{|\mathcal{K}|}-1 = 15$ non-empty subsets computes exact diversion opportunity cost
   $$H_{a,k}^{\text{Hall}} = \max_{U \subseteq \mathcal{K}\setminus\{k\},\; a \in N(U)} \bigl[\sigma(U \mid a \text{ diverted}) - \sigma(U)\bigr]$$
   in $O(2^{|\mathcal{K}|}|\mathcal{A}|)$ time per epoch, isolating non-nested cut bottlenecks invisible to monotone tier rankings.

---

## 3. Experimental Design & Verified Quantitative Findings (`P5` + `P6`)

1. **Study 1 · Small-Scale Exact Optimality Calibration (`seeds 9851..9870`, $B \in \{3,4,5\}$, `n=20`)**:
   - CP-SAT with exact valid redundant lower-bound cuts, aggregate bijection cuts, and heuristic warm-start certified **`20/20` `OPTIMAL`** (`max solver gap = 0.00%`, `0` integrity errors).
   - Online optimality gap vs CP-SAT Optimal (`0` integrity errors everywhere): **`BMF_FJ` `+7.62%`** (`2560.1 s` tardiness, `1744.1 s` makespan) vs `BMF_FJ_NoHall` **`+8.62%`** (`+1.00 pp` Hall ablation cost), `Nested_SG_LADP` **`+8.62%`**, `BMF_FJ_NoFJ` **`+9.56%`** (`+1.94 pp` Fork-Join ablation cost), `EDD_Dispatch` **`+13.41%`**, `Rolling_MILP` **`+22.67%`**, and offline metaheuristic `GA_Memetic` **`+2.29%`**.
2. **Study 2 · 30-Seed Pristine Blind Confirmation (`seeds 9951..9980`, `B=24`, 180 runs/method, `0` errors)**:
   - **`Nominal__FULL_SERIAL_MATCHED`**: `BMF_FJ` achieves `43,348 s` tardiness / `6,544 s` makespan, outperforming `Nested_SG_LADP` (`45,654 / 6,662`, objective diff `-230,701.3`, Holm $p=3.960\times 10^{-2}$), `EDD_Dispatch` (`47,763 / 6,954`, `-410.6 s` makespan $p=8.605\times 10^{-7}$, obj $p=9.999\times 10^{-6}$), and `Rolling_MILP` (`49,624 / 6,832`, obj $p=1.341\times 10^{-7}$).
   - **`Nominal__HYBRID_KITTING` & `Asymmetric_Surge`**: `BMF_FJ` achieves lowest online makespan (`6,567 s`, `6,515 s`, `6,562 s`) and strongly beats `EDD_Dispatch` (Holm obj $p \le 3.139\times 10^{-2}$) and `Rolling_MILP` (Holm obj $p \le 2.123\times 10^{-4}$).
   - **`Bridge_Scarce`**: `BMF_FJ` retains makespan superiority over `EDD_Dispatch` (`-129.0 s` Holm $p=4.559\times 10^{-2}$; `-146.0 s` $p=1.921\times 10^{-2}$) and objective superiority over `Rolling_MILP` (Holm $p \le 3.870\times 10^{-5}$), while single-bridge saturation leaves zero reallocation headroom vs `Nested_SG_LADP` (`p=1.000`).
3. **Study 3 · Non-Nested vs Matched Nested Ablation (`Bridge_Scarce / FULL_SERIAL_MATCHED`, `n=30`)**:
   - On `NON_NESTED` (`10` AGVs, 5 specialized classes): `BMF_FJ` `6,985.9 s` (`48,207.9 s` tardiness) vs `Nested_SG_LADP` `6,984.8 s` (`47,803.8 s`); on matched `NESTED` control: `BMF_FJ` `7,180.6 s` (`52,643.6 s`) vs `Nested_SG_LADP` `7,274.8 s` (`54,120.7 s`) and `EDD_Dispatch` `7,727.8 s` (`57,994.0 s`).
4. **Section A-Phys · Lightweight F2 Continuous-Kinematics + Rust `MetricShield` Replay (`10` seeds)**:
   - Replaying `BMF_FJ` tours in closed-loop unicycle dynamics with twin-aisle ($\pm 2.0\text{ m}$) lane separation, `AdaptiveServoDock`, and native Rust `MetricShield`: **`0` contacts / 10 runs**, **`0.235 m`** mean minimum active clearance, **`7.936%`** discrete-vs-continuous makespan drift, **`100%` (`True`)** dock convergence (`pos_err < 0.025 m`).

---

## 4. Literature Positioning & Honest Scope Boundaries

- **Full-Text Verified Separation** (SQLite `15,906`-paper audit): cleanly separated from `shi_guo_2026_bogie` (`#4894`, DFJSP homogeneous line-bound AGVs with GAT+Transformer HDRL), `sun_2025_wagon_overhaul` (`#15076`, SA station scheduling without AGV tooling graphs), `gargallo_2026_railway_mob` (`#15212`, depot stay worker qualification), `li_2026_cor_fjsp_agv` (`#183`, homogeneous FJSP-AGV), and `chen_2026_eswa_hetero_agv` (`#9331`).
- **Explicit Trade-Offs**: Offline `GA_Memetic` achieves lower tardiness across blind cells (`39,677–44,152 s`, Holm $p \le 2.123\times 10^{-4}$ in 4/6 cells) at ~`0.5–1 s` evolutionary cost vs millisecond `BMF_FJ` online decisions. Both metrics and all negative/mixed contrasts are reported in full.
