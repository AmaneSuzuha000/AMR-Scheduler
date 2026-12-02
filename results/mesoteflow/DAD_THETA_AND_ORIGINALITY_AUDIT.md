# `DAD-θ` Full-Text Fidelity Audit & `MesoTE-Flow` Cross-Disciplinary Originality Disclosure (`v1.6.1`)

This audit record resolves two open scientific integrity questions documented in `v1.6.0`: (1) line-by-line fidelity of our M2 `DAD_Theta_2026` arm against the published `DAD-θ` paper full text, and (2) cross-disciplinary attribution of `MesoTE-Flow` against Operations Research, Traffic Engineering, and MAPD lineages.

## 1. Line-by-Line Full-Text Audit: `DAD-θ` (DOI `10.3390/systems14050494`) vs. M2 Implementation

### 1.1 Verdict
Our M2 `DAD_Theta_2026` arm is a **mechanism-level partial adaptation** (`DAD-inspired deadline-slack deferral with bounded pre-pickup reassignment, adapted to the M1 custody-constrained router`), **not** a faithful publication-level reproduction of `DAD-θ`.

### 1.2 Exact Structural Differences Audited Against Original Full Text

| Dimension | Published `DAD-θ` (`10.3390/systems14050494`) | M2 `DAD_Theta_2026` Adaptation | Audit Judgment |
|---|---|---|---|
| **Problem & architecture** | Token-based online MAPD-D (`TP`/`D-TP`/`TPTS`/`D-TPTS` family) with homogeneous discrete endpoints | Pooled epoch matching over discrete + continuous VDA 5050 workloads with M1 shared feasibility router and physical docking/custody locks | Partial adaptation (broader physical contract) |
| **Slack / scoring formula** | Reverse-time dummy path length $\ell_j \Rightarrow d_j^p = d_j - \ell_j$; normalized score $\hat{s}_{i,j}(t) = \alpha (d_j^p - t)/\Delta_d + (1-\alpha) h(\text{loc}_i, u_j)/\bar{h}$ (Eq. 9) | Completion-ETA slack $\text{due}_j - t - \text{ETA}_{i,j}$; $\theta$ used as urgent/soft category threshold (`0 <= best_slack <= θ`) | Concrete formula divergence |
| **Deferral gate & safety override** | Binary `commit/defer` gate on best baseline score $s_i^*(t) \le \theta$; safety override disables deferral whenever any assignable task has $d_j^p - t \le 0$ without rewriting candidate selection | Groups tasks into urgent/soft/late buckets with soft pickup filter and tardiness penalty | Partial mechanism adaptation |
| **Pre-pickup swap / switch** | Unmodified `TPTS`/`D-TPTS` token handoff and within-agent switch (`d_new^p < d_cur^p` and `h_new < h_cur`) | Bounded `max_swaps=2` pairwise handoffs over en-route tasks per epoch | Broader matching permissions; not token recursion |
| **Low-level planner** | Token path reservations + space-time A\* / TP fallback | M1 shared feasibility router + continuous one-step braking-shielded execution | Adapted low-level layer |

**Required labeling rule**: In all repository documentation and manuscripts, M2 results for `DAD_Theta_2026` must be cited as **`DAD-inspired mechanism-level adaptation`**, never as a verbatim author-faithful reproduction, unless a dedicated token-level Eq. (8)/(9) paired four-arm re-check is executed.

---

## 2. Cross-Disciplinary Originality & Lineage Audit of `MesoTE-Flow`

To avoid cross-field renaming claims, `MesoTE-Flow`'s components are explicitly positioned against classical lineages:

| Component | Classical Lineage (Credited, Not Newly Invented) | Defensible Incremental Scope of `MesoTE-Flow` |
|---|---|---|
| Quadratic occupancy potential $G(z)=\frac{1}{2}\sum_r \beta_r z_r^2$ & gradient $\lambda_r=\beta_r z_r$ | Dynamic Traffic Assignment / Wardrop–Beckmann congestion pricing (e.g., BPR edge costs, `TrafficFlow` AAAI 2024) | Discretized **dual-offset mesoscopic time-bucketed occupancy features** ($\Delta\tau=3$) fed into finite binary MAPD matching; **not** Wardrop equilibrium and **not** exact dual multipliers of raw link capacity constraints |
| Multi-corridor assignment over shared map resources | Network flow & `Flow-Based MAPD` (`10.65109/mqik8423`), `RMCA` (RA-L 2021), `TPTS`/`D-TPTS` | Couples online calibrated execution/ACK stretch + mesoscopic occupancy tolls inside a 25 ms bounded matching epoch |
| Composite switching penalty $K(X)$ (progress + braking + ACK) | Lagrangian / penalty relaxation of assignment continuity (`Fisher 1981`) | Penalized incumbent continuity enforcing braking-aware VDA 5050 `Base`/`Horizon` task and route hysteresis; **not** exact strong-duality Lagrangian optimization |
| Two-pass damped candidate search (`damping = 0.5`) | Conditional gradient / Frank–Wolfe linearization | **Not vanilla Frank–Wolfe** (operates on a finite binary matching domain with discrete accept-if-improve); proves discrete charged-objective descent rather than continuous FW convergence |

### 2.1 Proved vs. Unproved Theoretical Scope
- **Proved (and verified over 3,030 finite-sample adversarial numerical checks)**: finite binary matching domain feasibility, repaired incumbent zero-charge baseline, one-epoch charged-objective descent $F(X_{\text{acc}})+K(X_{\text{acc}})\le F(\bar{X})$, cumulative switching/braking bound over accepted epochs, and single-mark 1-step jitter gradient ratio $\le 1/\sqrt{2}$ (explicitly noting coherent multi-mark and $|d|=2$ counterexamples).
- **Explicitly NOT proved**: clairvoyant-oracle online competitive ratio, non-stationary arrival regret bound, global dynamic-flow/Wardrop optimality, platform-independent hard RTOS WCET, or universal jitter reduction under correlated multi-agent shifts.
