# MesoTE-Flow Scientific Evidence Dossier & Honest Boundaries (`v1.6.1`)

This dossier summarizes the frozen implementation, formal theoretical verification, cross-disciplinary originality audit, and **9,780 total episode runs** across unseen blind seeds (`seeds 4001–4030`; spanning multiple comparator arms, ablations, and budget suites, not 9,780 independent benchmark instances) for **MesoTE-Flow** (Cross-Layer Deadline-Budgeted Lifelong MAPD, spanning L3–L4 with VDA 5050 `Base`/`Horizon` braking-aware execution interfaces).

## 1. Frozen Provenance & Verification Artifacts

| Artifact | Purpose | Digest / Verification |
|---|---|---|
| [`amr_sched/mesoteflow/core.py`](../../amr_sched/mesoteflow/core.py) | Exact frozen MesoTE-Flow dispatch, shadow-pricing, and VDA 5050 route-hysteresis core | SHA-256 `c83df44d487bb1d74f5ddcf5c1b58e5e641721c3e33a2e1ec55e6d799dad5d29` |
| [`THEORY_PROOFS_MESOTEFLOW.md`](THEORY_PROOFS_MESOTEFLOW.md) · [`p2_2_audit_result.json`](p2_2_audit_result.json) | Formal proofs of 4 mathematical properties (Theorem 1, Theorem 2, Proposition 3, Route-Hysteresis Corollary) + finite-sample adversarial numerical checks | **3,030 / 3,030** finite-sample numerical checks passed, **0 unexpected violations** |
| [`DAD_THETA_AND_ORIGINALITY_AUDIT.md`](DAD_THETA_AND_ORIGINALITY_AUDIT.md) | Full-text formula audit of `DAD-θ` (`10.3390/systems14050494`) vs. M2 `DAD_Theta_2026` + 10-discipline anti-renaming originality audit | `DAD_Theta_2026` confirmed as `mechanism-level partial adaptation`; classical OR/DTA/FW lineages credited |
| [`CONFIRM_MASTER_REPORT.md`](CONFIRM_MASTER_REPORT.md) · [`confirm_master_summary.json`](confirm_master_summary.json) | **M1** blind confirmation across Discrete 5-Regime (`5,850` runs), Continuous 2D VDA-5050 (`1,200` runs), Railway `workshop_v1` (`840` runs), and Multi-Budget (`750` runs) | **8,640** total episode runs (`seeds 4001–4030`), lock `9de6f9f1…689` |
| [`M2_DAD_THETA_CONFIRM_REPORT.md`](M2_DAD_THETA_CONFIRM_REPORT.md) · [`m2_summary.json`](m2_summary.json) | **M2** paired blind confirmation against `DAD_Theta_2026` (*DAD-inspired mechanism-level adaptation*) and `Anytime_PIBT_EDF` on identical `4001–4030` workloads | **1,140** total episode runs (`450` discrete + `120` continuous per arm), **0** safety events / `25 ms` overruns |
| [`MESOTEFLOW_FROZEN_SHA256.json`](MESOTEFLOW_FROZEN_SHA256.json) · [`CONFIRM_LOCK_SHA256.json`](CONFIRM_LOCK_SHA256.json) · [`M2_BASELINES_FROZEN_SHA256.json`](M2_BASELINES_FROZEN_SHA256.json) | Pre-confirmation freeze & protocol manifests | Verified before blind execution |

## 2. Primary Blind Confirmation Summary (`seeds 4001–4030`)

All hypothesis tests use exact two-sided Wilcoxon signed-rank tests on paired seed-cluster means with Holm–Bonferroni family-wise error control and 10,000-resample seed-cluster percentile 95% confidence intervals.

### 2.1 Discrete 5-Regime Suite (`450` episodes/arm, `30` blind seeds × `3` maps × `5` regimes, `25 ms` budget)

- **`MesoTE_Flow_Full`**: **`51.23%`** on-time delivery (`76.32%` completion, `10.706` tardiness, `0` safety violations, `0` overruns, `10.76 ms` P95, `23.84 ms` max, `73,028/73,028` Thm. 1 checks, `450/450` Thm. 2 episodes).
- **Beats all 10 external comparators on on-time delivery** (all Holm $p \le 4.36\times 10^{-7}$):
  - vs `FlowBased_2025` (`46.83%`): **`+4.39 pp`** (`[+3.91, +4.88]`), `-0.614` tardiness, `-45.0/seed` fallbacks, `-336.1/seed` voluntary breaks;
  - vs `D_TPTS_2024` (`46.32%`): **`+4.91 pp`** (`[+4.27, +5.55]`), `-0.937` tardiness;
  - vs `DAD_Theta_2026` (`42.91%`): **`+8.32 pp`** (`[+7.83, +8.82]`);
  - vs `TPTS_2017` (`38.31%`): **`+12.92 pp`**; vs `RMCA_2021_LNS` (`36.23%`): **`+15.00 pp`**; vs `CC_LMAPD_RT_v1` (`35.54%`): **`+15.68 pp`**;
  - vs `Anytime_PIBT_EDF` (`31.88%`): **`+19.34 pp`** (`[+18.74, +19.97]`);
  - vs `rhcr_w12_h4` (`30.18%`), `wu26_priority_cpsa` (`29.46%`), `cpsa_fast_lifelong` (`29.31%`): **`+21.05` to `+21.92 pp`**.
- **All 3 Drop-One causal ablations are Holm-significant**:
  - `Drop_CalibETA`: **`+2.57 pp`** OT ($p_{\text{Holm}}=1.12\times 10^{-8}$);
  - `Drop_MesoShadowPrice`: **`+1.37 pp`** OT ($p_{\text{Holm}}=1.82\times 10^{-5}$), `-0.448` tardiness ($2.59\times 10^{-6}$), `-35.2/seed` fallbacks ($8.94\times 10^{-7}$), `-116.9/seed` safety-gate triggers (`-3,507` total, $3.35\times 10^{-8}$);
  - `Drop_Hysteresis`: **`-1,154.2/seed`** voluntary breaks (`-34,625` total, $p_{\text{Holm}}=1.86\times 10^{-9}$), `-0.176` tardiness ($p_{\text{Holm}}=0.034$).

### 2.2 Continuous 2D Kinematics + VDA 5050 Suite (`120` episodes/arm, `20` blind seeds, `25 ms` budget)

- **K2 (`240 s`, `3.0×` nominal kinematic deadline)**: `MesoTE_Flow_Full` reaches **`64.17%`** OT (`0` overlaps, `0` overruns, `0` commitment violations, `33,050/33,050` Thm. 1 checks, `120/120` Thm. 2 episodes), beating:
  - `FlowBased_2025` (`59.08%`): **`+5.08 pp`** (Holm $p=0.00057$, `-4.73 s` tardiness, `-6,560` VDA cancels);
  - `D_TPTS_2024` (`59.71%`, `1` protocol violation on Map B seed `4014`): **`+4.46 pp`** (Holm $p=0.00061$, `-5,739` cancels);
  - `TE_Flow_FW_v1` (`60.25%`): **`+3.92 pp`** (Holm $p=0.00061$, `-4,090` cancels);
  - `DAD_Theta_2026` (`55.75%`): **`+8.42 pp`** (Holm $p=0.000252$);
  - `Anytime_PIBT_EDF` (`58.67%`): **`+5.50 pp`** (Holm $p=0.0277$);
  - `CC_LMAPD_RT_v1` (`58.50%`): **`+5.67 pp`**; `cpsa_fast_lifelong` (`56.75%`): **`+7.42 pp`**.
- **Continuous ablations**: `Drop_AdaptiveBase` cuts `-2,940` VDA cancels ($p_{\text{Holm}}=2.67\times 10^{-5}$); `Drop_CompositeHyst` cuts `-230.1/seed` moving breaks ($3.81\times 10^{-6}$); `Drop_KinematicETA` boosts K1 completion `+4.29 pp` ($1.91\times 10^{-5}$).

### 2.3 Railway Workshop `workshop_v1` (`840` episodes) & Multi-Budget (`750` episodes)

- **Railway `workshop_v1`**: `MesoTE_Flow_Full` beats both `FlowBased_2025` (`+0.72 pp`, Holm $p=0.0376$) and `D_TPTS_2024` (`+0.59 pp`, Holm $p=0.0376$) with `0` safety violations and `6.85 ms` peak latency.
- **Multi-Budget (`5 / 10 / 25 / 100 / 500 ms`)**: Beats all 4 comparators at `25 / 100 / 500 ms` (`+4.92` to `+5.17 pp`, `0` overruns).

## 3. Honest Scientific Boundaries & Negative Discoveries

To keep all claims strictly falsifiable and transparent, the following limitations are explicitly recorded alongside the positive results:

1. **Continuous K2 Pre-Registered Practical Thresholds NOT Fully Met**: Although `MesoTE_Flow_Full` achieved statistically significant K2 gains over all comparators, **all three pre-registered engineering thresholds in `CONFIRM_MASTER_REPORT.md` fell slightly short**: absolute K2 OT **`64.17%` (< `65.0%`)**, margin over `FlowBased_2025` **`+5.08 pp` (< `+6.0 pp`)**, and margin over `D_TPTS_2024` **`+4.46 pp` (< `+7.5 pp`)**. Verdict: **statistical improvement confirmed; pre-registered practical targets not fully met**.
2. **Exact Scoping of Zero-Violation & Zero-Overrun Claims**: Zero safety/protocol violations and zero compute overruns apply specifically to **`MesoTE_Flow_Full` at budgets $\ge 25\text{ ms}$** (and are measured observations, not a platform-independent hard RTOS WCET proof). Across the full suite, comparator `D_TPTS_2024` logged **1 protocol violation** (Map B, seed `4014`, K2), and pure-Python `MesoTE_Flow_Full` logged **`733` overruns at `5 ms`** (`-41.08 pp` OT) and **`41` overruns at `10 ms`** (`-6.17 pp` OT).
3. **Deadline vs. Raw Throughput & Sub-Millisecond Latency Trade-Off (`Anytime_PIBT_EDF`)**: `Anytime_PIBT_EDF` runs in **`0.111 ms` P95** discrete / **`0.155 ms` P95** continuous (~`100×` faster than pure-Python `MesoTE_Flow_Full`) and completes more total tasks regardless of deadline (`78.84%` vs `76.32%` discrete, Holm $p=1.18\times 10^{-6}$; `84.04%` vs `77.25%` K2), while trailing sharply on deadline adherence (`-19.34 pp` discrete / `-5.50 pp` K2).
4. **Modest Gain on Railway Workshop (`workshop_v1`: `+0.72 pp`)**: Gain on the railway maintenance topology (`+0.72 pp` vs `FlowBased_2025`) is substantially smaller than on general multi-corridor grids (`+4.39 / +5.08 pp`), motivating dedicated root-cause diagnosis of alternate-corridor sparsity, fleet density, and bay capacity saturation.
5. **`DAD_Theta_2026` Full-Text Audit Verdict (`DAD_THETA_AND_ORIGINALITY_AUDIT.md`)**: Direct line-by-line audit against `10.3390/systems14050494` confirmed our M2 `DAD_Theta_2026` arm is a **mechanism-level partial adaptation** (using completion-ETA slack and pooled matching rather than token-turn reverse-time dummy-path normalized Eq. 9), **not** a faithful verbatim reproduction.
6. **Excluded Mechanism Boundaries (Development-Set Negative Findings)**:
   - **Deferred Commitment (`R2`, `1,650` DEV runs)**: Produced a clean mechanistic null (`-0.083 pp`, $p=0.844$) because downstream re-matching overwrote `209/486` local handoffs; excluded from the frozen core.
   - **Online 3-Way Joint Storage Slotting (`R4`, `600` DEV runs)**: Expanding the `25 ms` online dispatch loop to joint `(agent, task, slot)` decisions degraded on-time delivery by **`-6.154 pp`** (Holm $p=0.0234$) due to compute truncation (`1,027` aborts) and longer loaded carry distances; excluded from the online `25 ms` loop.
7. **Cross-Disciplinary Lineage & Non-Claimed Properties**: Mesoscopic shadow pricing builds mathematically on convex network congestion potentials, dynamic network flows, Lagrangian penalty relaxation, and conditional-gradient linearization (explicitly **not** vanilla Frank–Wolfe convergence and **not** exact dual capacity multipliers; online competitive ratio, non-stationary regret, and universal multi-mark jitter improvement remain unproved — see [`DAD_THETA_AND_ORIGINALITY_AUDIT.md`](DAD_THETA_AND_ORIGINALITY_AUDIT.md)).
