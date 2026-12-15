# Stage C + D + E — Unified Production–Intralogistics Optimization, Fast CVCR Commitment Governance & 720-Run Sealed Holdout Confirmatory Report

- **Status**: `STAGE_CDE_CONFIRMATORY_COMPLETE` · Primary evaluation dataset is **`CONFIRMATORY_SEALED_HOLDOUT`** (`100` independent paired scenarios across `5` strata × `20` distinct unseen holdout seeds per stratum = `720` runs; zero seed reuse across strata; zero hyperparameter tuning on holdout seeds).
- **Frozen Benchmark Assets**: `0 diff` across `scenes/benchmarks/v1/**`, `scenes/rail_freight_workshop_v1.json`, and `tools/wheelset_scene/workshop_v2_layout.py`.
- **Sealed Raw Machine Artifact**:
  - [stage_e_holdout_confirmatory.json](stage_e_holdout_confirmatory.json) — 720-run sealed holdout confirmatory JSON (`720/720 PASS`, `720/720 OBSERVED external_cost`, `100/100 paired_tape_equal=True`, `9/9 source_sha256` verified, total wall `1,695.57 s` on 6 workers).
- **Authoritative Implementation & Tests**:
  - Core algorithm & Stage D transaction gate: [unified_dual_coord.py](../../amr_sched/algorithms/unified_dual_coord.py)
  - Runtime integration & operational cost closure: [rf_mars_engine.py](../../amr_sched/unified_runtime/rf_mars_engine.py), [session.py](../../amr_sched/unified_runtime/session.py), [objective_contract.py](../../amr_sched/unified_runtime/objective_contract.py), [battery_charging.py](../../amr_sched/unified_runtime/battery_charging.py), [cvcr_bridge.py](../../amr_sched/unified_runtime/cvcr_bridge.py), [integrated_model.py](../../amr_sched/unified_runtime/integrated_model.py)
  - Automated property, exact-integer SSP, adversarial tx & noninterference tests: [test_stage_cd_unified_coord.py](../../Tests/test_stage_cd_unified_coord.py)
  - Confirmatory harness: [benchmark_stage_e_confirmatory.py](../../tools/benchmark_stage_e_confirmatory.py)

---

## 1. Executive Scientific Verdict

Following Stage B+ mathematical closure and pruning diagnostics ([stage_bplus_closure_and_pruning_audit.md](stage_bplus_closure_and_pruning_audit.md)), Stage C+D redesigned cross-layer coordination from first principles—eliminating the three mathematical defects uncovered in legacy `A_price` (FIFO override of DETA slack, frozen `selected_jobs` canceling out job-only bottleneck relief, and un-damped price drift with $O(VE)$ Bellman-Ford tail spikes) and replacing heavy double-`deepcopy` M4 counterfactual gating (`m4_p99` up to `13,146.5 ms`) and hot-loop `LNS2-PBS` (`77.9%` `>8 ms` overruns) with a **sub-millisecond exact-integer lexicographic joint coordinator + fast CVCR commitment-aware transaction gate**.

### Headline Confirmatory Findings (720 Sealed Holdout Runs, Pre-Registered Protocol)

1. **Primary Pre-Registered Estimand (`C_unified` vs. `B_seq_strong`) — Statistically Confirmed on ALL 5 Strata**:
   - Across **100 independent unseen paired scenarios**, `C_unified` wins **90 / 0 / 10 (90.0%)** against the strong decoupled baseline `B_seq_strong` (which shares the **identical** unpriced critical-path bay sequencer), clearing **Holm-Bonferroni multiplicity correction at `p < 0.01` on every single stratum** under both the exact two-sided binomial sign test (`holm_sign_p = 0.0002–0.0026`) and the Wilcoxon signed-rank test (`holm_wilcoxon_p = 0.0010–0.0092`).
   - Quantitative production gains:
     - `R1_19`: weighted tardiness **`-3,625.8 s` (`-36.5%`, 95% CI `[-5,242.5, -2,009.1]`, $d_z = -1.05$)**, exposure `-2,026.6 s`, `external_cost` `-1,340.7`, wall **`1.18×`** (`gain/s = +2,061.4 s/CPU-s`).
     - `R5_Cal_20`: order exposure **`-4,260.7 s` (`-7.1%`, 95% CI `[-5,484.3, -3,037.2]`, $d_z = -1.63$)**, wall **`1.57×`** (`gain/s = +651.3 s/CPU-s`).
     - `R5_Cal_20_Tight`: completions `+0.05` (`5.95 -> 6.00`), weighted tardiness **`-937.8 s` (`-42.8%`, 95% CI `[-1,625.1, -250.6]`, $d_z = -0.64$)**, exposure `-3,252.0 s`, wall **`1.41×`** (`gain/s = +188.5 s/CPU-s`).
     - `S3_HeavyReworkSurge_Tight`: **completed wagons `+0.50` (`6.15 -> 6.65`, +8.1% throughput)**, weighted tardiness **`-1,592.3 s` (`-48.1%`, 95% CI `[-2,244.8, -939.8]`, $d_z = -1.14$)**, exposure **`-6,348.5 s` ($d_z = -1.97$)**, residual work `-1,952.6 s`, wall **`1.51×`** (`gain/s = +296.3 s/CPU-s`).
     - `S4_TightStock_Supply` (`80` physical ASRS replenishments per arm): weighted tardiness **`-2,843.1 s` (`-62.9%`, 95% CI `[-3,996.2, -1,690.0]`, $d_z = -1.15$)**, exposure `-2,410.4 s`, `external_cost` `-1,036.1`, wall **`1.16×`** (`gain/s = +1,680.2 s/CPU-s`).
2. **Hard Safety, Operational Cost & Real-Time Compute Closure**:
   - **720 / 720 runs** achieve `constraint_status = PASS` (`0 FAIL`, `0 UNKNOWN`) under the four-state evaluator contract.
   - **720 / 720 runs** achieve `external_cost_status = OBSERVED` (measuring deadhead seconds, exact R3 battery `consumed_kwh`, and committed plan churn).
   - Across all 100 `C_unified` holdout runs, **solver overruns above the `8 ms` guard are empirically `0`**: `dual_price` `0 / 56,019` (`max = 4.87 ms`), `unified_match` `0 / 6,222` (`max = 3.78 ms`), `unified_tx` `0 / 6,222` (`max = 0.17 ms`). Peak OS RSS is `174.1 MiB` (matching `B_seq_strong`'s `174.0 MiB` — zero memory bloat vs. Stage B+'s `286.5 MiB` M4 overhead).
3. **Honest Secondary Ablation & Final Pruning Conclusions (Zero Hype)**:
   - **Production-value intralogistics matching & reservation ordering (`C_joint_no_price`) is the minimal Pareto-sufficient driver**: it independently achieves **`90 / 0 / 10`** wins vs. `B_seq_strong` at even lower compute (`1.08×–1.52×` wall; `R1_19` tardiness `-3,994.3 s`, `gain/s = +4,399.6`; `S4` tardiness `-3,025.3 s`, `gain/s = +3,569.6`).
   - **L2 bay sequencing alone (`B_seq_strong` vs. `B_seq_decoupled`) is neutral (`0/20/0` on 4 strata, `1/18/1` on `R5_Cal_20`)**, ruling out the confounder that Stage C merely beat SPT at station bays.
   - **Damped L4 dual congestion pricing (`C_unified` vs. `C_joint_no_price`) has small, regime-dependent, statistically non-significant incremental impact** (all 5 CIs cross zero; mildly helpful under heavy congestion on `S3` `-61.3 s` / `R5_Cal_20` `-202.1 s`, slightly noisy on `R1_19` `+368.5 s` / `R5_Cal_20_Tight` `+182.3 s` / `S4` `+182.2 s`). It should be retained strictly as an opt-in congestion-regime extension rather than claimed as universally superior to `C_joint_no_price`.
   - **Stage D Fast CVCR Transaction Gate (`C_unified` vs. `C_unified_no_tx`)** provides formally tested commitment, snapshot, feasibility, and local surrogate-descent governance at `<= 0.17 ms` (`5.0%–10.3%` genuine executable commit rate, `0.96×–1.05×` wall), with regime-dependent objective deltas (improved `R1_19` `-418.9 s`, `R5_Cal_20` `-282.8 s` `wilc_p = 0.0469`, `S3` `-60.1 s`; slightly worse on `R5_Cal_20_Tight` `+238.6 s` and `S4` `+60.4 s`).
   - **Standalone `WinkTPG` (`C_unified_plus_wink` vs. `C_unified`) is empirically redundant (`0 / 100 / 0` exact ties across all 100 holdout scenarios)** while adding `+8%–10%` wall time and doubling `dispatch_e2e >8 ms` overruns (`694 -> 1,416` across 346,006 epochs). It joins `V5` M4 and `LNS2-PBS` in **default-off isolation**.
   - **Joint supply on `S4_TightStock_Supply` (`C_joint_no_price` vs. `C_joint_no_price_seq_supply`)** is directionally positive (`3/16/1`, `-79.7 s` tardiness, `bg_asrs_deferred` cut `7,485 -> 5,333`, `gain/s = +314.0`) but not individually significant at `n = 20` (`95% CI [-214.8, +55.4]`, `wilc_p = 0.50`).

---

## 2. Stage C + D Mathematical Formulation & Guarantees

Implemented cleanly in [unified_dual_coord.py](../../amr_sched/algorithms/unified_dual_coord.py) (~390 lines, stdlib-only):

1. **Damped Projected Dual Congestion Pricing with Causal Excess Demand**:
   For each active shared lane/conflict resource $r$ and absolute 30 s time bin $k \in [t, t + 1800\text{ s})$:
   $$q_{r,k} = \frac{\sum_{i \in Q_{r,k}} \tau_{i, r, k}}{30}, \qquad s_{r,k} = [u_{r,k} - 0.70]_+ + 0.70\,\frac{q_{r,k}}{1 + q_{r,k}}, \qquad \lambda'_{r,k} = \Pi_{[0, 2.0]}\!\left(0.85\,\lambda_{r,k} + 0.25\,s_{r,k}\right)$$
   where $u_{r,k} \in [0, 1]$ is committed reservation utilization and $Q_{r,k}$ counts each waiting/unreserved pending job (`age >= 30 s`) once in its earliest eligible bin. Stationary price spans `0.00` ($u \le 0.70, q=0$) through `0.50` ($u=1, q=0$) toward `1.667` under severe excess demand, and decays exponentially when congestion clears. Exact traversal overlap seconds per bin are billed (`traversal_congestion_toll`) and capped at $E_{\max} = 0.25\,D_{50} = 45.0\text{ s}$.
2. **Strictly Causal Marginal Production-Value Index $\rho_j(t) \in [0, R_{\max}]$ ($R_{\max} = 0.50\,D_{50} = 90.0\text{ s}$)**:
   Combines normalized tardiness weight & smooth slack urgency $\sigma(-\text{slack}/1800)$, nested critical-chain / final kitting-closure indicators, upstream bay-queue pressure, and downstream idle-bottleneck starvation relief, with deduplicated per-`(sku, subline)` deficit urgency for `asrs_replenish` jobs. Zero future-arrival or pre-inspection rework information is accessed (verified by noninterference test in [test_stage_cd_unified_coord.py](../../Tests/test_stage_cd_unified_coord.py)).
3. **5-Level Structurally Exact Lexicographic Matcher + Anti-Deadhead Displacement Guard**:
   Enforces structurally: (1) max cardinality $K$, (2) max aged jobs (`age >= 420 s`), (3) oldest aged jobs first via maximal matchable subset $A^*$, (4) exact minimum uniform-shifted joint cost $c_{a,j}^{\text{self}} + \text{toll}_{a,j} - \rho_j$ solved by **Successive Shortest Path (Dijkstra + Johnson potentials) over exact arbitrary-precision integer micro-seconds (`1e-6 s` scale)**—mathematically guaranteeing exact non-negative reduced costs and eliminating floating-point potential-cancellation infinite loops—and (5) deterministic tie-breaking. An explicit displacement guard rejects joint matching $M$ in favor of reference $M_0$ whenever empty travel exceeds $D(M_0) + D_{50}$ or $\max_i d_i(M_0) + 0.5\,D_{50}$.
4. **Stage D Fast CVCR Commitment-Aware Transaction Gate (`validate_and_commit_fast_tx`)**:
   Evaluates a **non-degenerate, position-dependent common-cohort surrogate** $F_t(P)$ incorporating shared corridor/bay serialization delays, weighted tardiness, smooth slack erosion, and (when priced) congestion tolls. Truthfully guarantees five local properties (without overclaiming global realized monotonicity across changing snapshots):
   - **Commitment invariance** (`TIER_EXECUTING_HARD` / `TIER_IRREVOCABLE` untouched),
   - **Snapshot consistency** (`snapshot_epoch`, `snapshot_tick`, `execution_frontier_digest` revalidated atomically),
   - **Feasibility preservation** (unique, idle, payload-admissible pairs),
   - **Local strict surrogate descent** ($F_t(P') - F_t(P) < -\epsilon$ with `P' != P`),
   - **Linear `O(|P|)` gate complexity** (`<= 0.17 ms` max across 6,222 holdout calls, zero `deepcopy`, rollback-safe on reject).
5. **Real Observed Operational Cost (`objective_contract.py` + `battery_charging.py`)**:
   Marks `external_cost_status = 'OBSERVED'` **only** when all three components are measured (`deadhead_s`, exact R3 `energy_kwh`, `plan_churn` with frozen weights `1.0 / 50.0 / 10.0`), retaining `UNKNOWN` whenever R3 battery telemetry is absent.

---

## 3. Sealed 720-Run Holdout Confirmatory Results ([stage_e_holdout_confirmatory.json](stage_e_holdout_confirmatory.json))

- **Environment**: `Windows-11-10.0.26100-SP0`, Python `3.14.2`, AMD64 (`workers = 6`), `horizon_s = 7200`, `followup_s = 18000`, `total_wall_s = 1,695.57 s`.
- **Distinct Unseen Holdout Seed Blocks**: `R1_19: 21101..21120`, `R5_Cal_20: 21201..21220`, `R5_Cal_20_Tight: 21301..21320`, `S3_HeavyReworkSurge_Tight: 21401..21420`, `S4_TightStock_Supply: 21501..21520`.
- **Integrity**: `720/720 PASS`, `720/720 OBSERVED external_cost`, `100/100 paired_tape_equal = True`, `9/9 source_sha256` verified (`0` mismatches).

### 3.1 Pre-Registered Primary Estimand: `C_unified` vs. `B_seq_strong` (`n = 20` paired holdout seeds per stratum)

| Stratum | Primary Endpoint | Lex W/T/L | Sign $p$ | **Holm Sign $p$** | Wilcoxon $p$ | **Holm Wilc $p$** | Mean $\Delta$ (95% CI) | Cohen's $d_z$ | $\Delta$Exp (s) | $\Delta$Comp | $\Delta$Ext | Wall Ratio | Gain / Extra CPU-s |
| --- | --- | :---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `R1_19` | `weighted_tardiness_s` | **18 / 0 / 2** | 0.000402 | **0.001608** | 0.000635 | **0.002196** | **-3,625.8** `[-5242.5, -2009.1]` | -1.05 | -2,026.6 | +0.00 | -1,340.7 | 1.18× | **+2,061.4** |
| `R5_Cal_20` | `order_exposure_seconds` | **18 / 0 / 2** | 0.000402 | **0.001608** | 0.000204 | **0.001020** | **-4,260.7** `[-5484.3, -3037.2]` | -1.63 | -4,260.7 | +0.00 | -71.7 | 1.57× | **+651.3** |
| `R5_Cal_20_Tight` | `weighted_tardiness_s` | **17 / 0 / 3** | 0.002577 | **0.002577** | 0.009225 | **0.009225** | **-937.8** `[-1625.1, -250.6]` | -0.64 | -3,252.0 | +0.05 | +81.5 | 1.41× | **+188.5** |
| `S3_HeavyReworkSurge_Tight` | `weighted_tardiness_s` | **19 / 0 / 1** | 0.000040 | **0.000200** | 0.000549 | **0.002196** | **-1,592.3** `[-2244.8, -939.8]` | -1.14 | -6,348.5 | **+0.50** | -470.3 | 1.51× | **+296.3** |
| `S4_TightStock_Supply` | `weighted_tardiness_s` | **18 / 0 / 2** | 0.000402 | **0.001608** | 0.000554 | **0.002196** | **-2,843.1** `[-3996.2, -1690.0]` | -1.15 | -2,410.4 | +0.00 | -1,036.1 | 1.16× | **+1,680.2** |

### 3.2 Per-Stratum Arm Means, Tail Latencies & Coordination Diagnostics (`n = 20` means; `p99` & `max_wait` are stratum maxima; `tx` & `e2e >8 ms` are 20-seed totals)

| Stratum | Arm | Wall (s) | vs `B_seq_strong` | Comp | Tard (s) | Exposure (s) | Res (s) | Ext Cost | `dp / m / tx / w` max p99 (ms) | `e2e` p99 (ms) (`>8 ms`) | `tx` Comm/Att (%) | Max Wait (s) / Starv |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| `R1_19` | `B0_safety` | 10.49 | 1.01× | 5.00 | 9942.2 | 41707.2 | 0.0 | 29134.2 | `0.00 / 0.00 / 0.00 / 0.00` | 4.79 (36) | `0/0 (0.0%)` | 3351.0 / 26 |
| `R1_19` | `B_seq_strong` | 10.42 | 1.00× | 5.00 | 9942.2 | 41707.2 | 0.0 | 29134.2 | `0.00 / 0.00 / 0.00 / 0.00` | 4.64 (40) | `0/0 (0.0%)` | 3351.0 / 26 |
| `R1_19` | `C_joint_no_price` | 11.33 | 1.09× | 5.00 | **5947.9** | **39434.0** | 0.0 | 27808.1 | `0.00 / 23.92 / 0.14 / 0.00` | 4.38 (63) | `73/1261 (5.8%)` | 2887.6 / 8 |
| `R1_19` | `C_unified_no_tx` | 11.98 | 1.15× | 5.00 | 6735.3 | 39892.4 | 0.0 | 27753.6 | `3.12 / 1.83 / 0.00 / 0.00` | 5.42 (80) | `0/0 (0.0%)` | 2637.0 / 6 |
| `R1_19` | `C_unified` | 12.18 | 1.17× | 5.00 | 6316.4 | 39680.6 | 0.0 | 27793.6 | `3.21 / 1.18 / 0.15 / 0.00` | 5.25 (84) | `81/1256 (6.5%)` | 2637.0 / 6 |
| `R1_19` | `C_unified_plus_wink` | 13.38 | 1.28× | 5.00 | 6316.4 | 39680.6 | 0.0 | 27793.6 | `3.33 / 0.74 / 0.14 / 0.14` | 7.14 (162) | `81/1256 (6.5%)` | 2637.0 / 6 |
| `R5_Cal_20` | `B0_safety` | 11.52 | 0.99× | 6.00 | 0.0 | 60112.9 | 0.0 | 30425.8 | `0.00 / 0.00 / 0.00 / 0.00` | 4.72 (41) | `0/0 (0.0%)` | 4025.6 / 47 |
| `R5_Cal_20` | `B_seq_strong` | 11.60 | 1.00× | 6.00 | 0.0 | 60111.2 | 0.0 | 30428.7 | `0.00 / 0.00 / 0.00 / 0.00` | 4.86 (42) | `0/0 (0.0%)` | 3985.6 / 46 |
| `R5_Cal_20` | `C_joint_no_price` | 17.57 | 1.51× | 6.00 | 0.0 | 56052.6 | 0.0 | 30556.1 | `0.00 / 0.51 / 0.14 / 0.00` | 4.22 (143) | `63/1239 (5.1%)` | 3939.2 / 65 |
| `R5_Cal_20` | `C_unified_no_tx` | 18.28 | 1.58× | 6.00 | 0.0 | 56133.2 | 0.0 | 30418.4 | `3.20 / 18.86 / 0.00 / 0.00` | 5.33 (167) | `0/0 (0.0%)` | 3687.8 / 73 |
| `R5_Cal_20` | `C_unified` | 18.14 | 1.56× | 6.00 | 0.0 | **55850.4** | 0.0 | 30357.0 | `3.10 / 3.78 / 0.15 / 0.00` | 4.98 (182) | `100/1222 (8.2%)` | 3687.8 / 59 |
| `R5_Cal_20` | `C_unified_plus_wink` | 19.61 | 1.69× | 6.00 | 0.0 | 55850.4 | 0.0 | 30357.0 | `3.05 / 1.22 / 0.15 / 0.10` | 7.65 (363) | `100/1222 (8.2%)` | 3687.8 / 59 |
| `R5_Cal_20_Tight` | `B0_safety` | 12.33 | 1.01× | 5.95 | 2192.1 | 58552.6 | 43.0 | 30940.7 | `0.00 / 0.00 / 0.00 / 0.00` | 4.65 (38) | `0/0 (0.0%)` | 3842.0 / 69 |
| `R5_Cal_20_Tight` | `B_seq_strong` | 12.22 | 1.00× | 5.95 | 2192.1 | 58552.6 | 43.0 | 30940.7 | `0.00 / 0.00 / 0.00 / 0.00` | 4.76 (32) | `0/0 (0.0%)` | 3842.0 / 69 |
| `R5_Cal_20_Tight` | `C_joint_no_price` | 16.79 | 1.37× | 6.00 | 1071.9 | **55123.7** | 0.0 | 31042.5 | `0.00 / 1.85 / 0.15 / 0.00` | 4.25 (116) | `109/1253 (8.7%)` | 4106.0 / 57 |
| `R5_Cal_20_Tight` | `C_unified_no_tx` | 18.06 | 1.48× | 6.00 | **1015.6** | 55318.3 | 0.0 | 30993.8 | `3.13 / 1.12 / 0.00 / 0.00` | 5.09 (177) | `0/0 (0.0%)` | 4384.0 / 57 |
| `R5_Cal_20_Tight` | `C_unified` | 17.20 | 1.41× | 6.00 | 1254.2 | 55300.7 | 0.0 | 31022.1 | `3.14 / 2.21 / 0.14 / 0.00` | 4.89 (156) | `128/1242 (10.3%)` | 4106.0 / 50 |
| `R5_Cal_20_Tight` | `C_unified_plus_wink` | 18.86 | 1.54× | 6.00 | 1254.2 | 55300.7 | 0.0 | 31022.1 | `3.24 / 0.57 / 0.15 / 0.09` | 7.91 (351) | `128/1242 (10.3%)` | 4106.0 / 50 |
| `S3_HeavyReworkSurge_Tight` | `B0_safety` | 10.70 | 1.00× | 6.15 | 3307.6 | 89122.6 | 4875.3 | 29168.9 | `0.00 / 0.00 / 0.00 / 0.00` | 5.14 (36) | `0/0 (0.0%)` | 3744.5 / 86 |
| `S3_HeavyReworkSurge_Tight` | `B_seq_strong` | 10.72 | 1.00× | 6.15 | 3307.6 | 89122.6 | 4875.3 | 29168.9 | `0.00 / 0.00 / 0.00 / 0.00` | 5.29 (39) | `0/0 (0.0%)` | 3744.5 / 86 |
| `S3_HeavyReworkSurge_Tight` | `C_joint_no_price` | 14.46 | 1.35× | 6.65 | 1776.6 | 83026.0 | **2639.3** | 28610.7 | `0.00 / 17.06 / 0.15 / 0.00` | 4.60 (128) | `97/1194 (8.1%)` | 3605.6 / 52 |
| `S3_HeavyReworkSurge_Tight` | `C_unified_no_tx` | 15.72 | 1.47× | 6.65 | 1775.4 | 83177.6 | 2986.1 | 28642.4 | `3.56 / 13.00 / 0.00 / 0.00` | 5.39 (178) | `0/0 (0.0%)` | 3479.8 / 59 |
| `S3_HeavyReworkSurge_Tight` | `C_unified` | 16.09 | 1.50× | **6.65** | **1715.2** | **82774.1** | 2922.7 | 28698.6 | `3.82 / 0.63 / 0.17 / 0.00` | 5.25 (170) | `120/1164 (10.3%)` | 3605.6 / 64 |
| `S3_HeavyReworkSurge_Tight` | `C_unified_plus_wink` | 17.48 | 1.63× | 6.65 | 1715.2 | 82774.1 | 2922.7 | 28698.6 | `3.71 / 14.94 / 0.16 / 0.11` | 7.98 (324) | `120/1164 (10.3%)` | 3605.6 / 64 |
| `S4_TightStock_Supply` | `B0_safety` | 11.07 | 0.92× | 5.00 | 4460.4 | 42880.6 | 0.0 | 30293.0 | `0.00 / 0.00 / 0.00 / 0.00` | 4.55 (38) | `0/0 (0.0%)` | 3636.0 / 35 |
| `S4_TightStock_Supply` | `B_seq_decoupled` | 12.07 | 1.00× | 5.00 | 4520.0 | 42949.3 | 0.0 | 30284.0 | `0.00 / 0.00 / 0.00 / 0.00` | 4.56 (48) | `0/0 (0.0%)` | 3533.6 / 43 |
| `S4_TightStock_Supply` | `B_seq_strong` | 12.07 | 1.00× | 5.00 | 4520.0 | 42949.3 | 0.0 | 30284.0 | `0.00 / 0.00 / 0.00 / 0.00` | 4.80 (41) | `0/0 (0.0%)` | 3533.6 / 43 |
| `S4_TightStock_Supply` | `C_joint_no_price_seq_supply` | 12.66 | 1.05× | 5.00 | 1574.4 | 40464.2 | 0.0 | 29208.6 | `0.00 / 2.34 / 0.14 / 0.00` | 4.95 (63) | `67/1267 (5.3%)` | 2176.0 / 6 |
| `S4_TightStock_Supply` | `C_joint_no_price` | 12.92 | 1.07× | 5.00 | **1494.7** | **40456.1** | 0.0 | 29118.9 | `0.00 / 17.08 / 0.14 / 0.00` | 4.24 (64) | `67/1334 (5.0%)` | 2444.4 / 10 |
| `S4_TightStock_Supply` | `C_unified_no_tx` | 13.14 | 1.09× | 5.00 | 1616.5 | 40552.9 | 0.0 | 28973.6 | `3.40 / 4.60 / 0.00 / 0.00` | 5.28 (85) | `0/0 (0.0%)` | 2753.0 / 9 |
| `S4_TightStock_Supply` | `C_unified` | 13.76 | 1.14× | 5.00 | 1676.9 | 40538.9 | 0.0 | 29247.8 | `3.51 / 0.94 / 0.13 / 0.00` | 5.67 (102) | `76/1338 (5.7%)` | 2802.0 / 8 |
| `S4_TightStock_Supply` | `C_unified_plus_wink` | 14.96 | 1.24× | 5.00 | 1676.9 | 40538.9 | 0.0 | 29247.8 | `3.34 / 0.74 / 0.15 / 0.13` | 7.42 (216) | `76/1338 (5.7%)` | 2802.0 / 8 |

*Note*: `B_seq_decoupled` matched `B0_safety` on Strata 1–4 (`asrs = 0`) and diverged on `S4_TightStock_Supply` (`80` physical `asrs_replenish` jobs across 20 seeds; `bg_asrs_deferred_count` rose from `19,198` in `B0_safety` to `36,368` in `B_seq_decoupled`, vs. `5,333` in `C_joint_no_price` and `4,983` in `C_unified`). Across all 100 holdout runs, OS-scheduler jitter caused `3 / 6,281` (`0.05%`) `unified_match` spikes `>8 ms` in `C_joint_no_price` (`max = 23.92 ms`), `2 / 6,212` (`0.03%`) in `C_unified_no_tx`, and **`0 / 6,222`** (`max = 3.78 ms`) in `C_unified`.

### 3.3 Secondary Single-Factor Ablation Decomposition (Honest Null & Mixed Results Preserved)

| Contrast (What It Isolates) | `R1_19` | `R5_Cal_20` | `R5_Cal_20_Tight` | `S3_HeavyRework_Tight` | `S4_TightStock_Supply` | Scientific Interpretation |
| --- | --- | --- | --- | --- | --- | --- |
| `C_joint_no_price` vs `B_seq_strong` *(Production-value matching + ordering)* | `17/0/3`, `-3994.3 s` (`p=0.0011`, `1.10×`) | `19/0/1`, `-4058.6 s` (`p=0.0001`, `1.52×`) | `17/0/3`, `-1120.2 s` (`p=0.0009`, `1.38×`) | `19/0/1`, `-1531.0 s` (`p=0.0005`, `1.35×`) | `18/0/2`, `-3025.3 s` (`p=0.0006`, `1.08×`) | **Primary Pareto-minimal driver** (`90/0/10` total, highest `gain/s` up to `+4,399.6 s/CPU-s`) |
| `B_seq_strong` vs `B_seq_decoupled` *(L2 bay alignment alone)* | `0/20/0`, `0.0 s` | `1/18/1`, `-1.7 s` (`p=1.0`) | `0/20/0`, `0.0 s` | `0/20/0`, `0.0 s` | `0/20/0`, `0.0 s` | Rules out L2-only confounder; bottleneck is spatiotemporal intralogistics coordination |
| `C_unified` vs `C_joint_no_price` *(Pure L4 damped dual pricing)* | `6/7/7`, `+368.5 s` (`p=0.49`) | `8/4/8`, `-202.1 s` (`p=0.64`) | `4/4/12`, `+182.3 s` (`p=0.08`) | `11/4/5`, `-61.3 s` (`p=0.31`) | `6/7/7`, `+182.2 s` (`p=0.82`) | **Statistically neutral overall** (all 5 CIs cross zero; mild congestion upside on `S3`/`R5`, mild noise elsewhere) |
| `C_unified` vs `C_unified_no_tx` *(Pure Stage D fast CVCR tx gate)* | `5/0/15`, `-418.9 s` (`p=0.46`) | `7/1/12`, `-282.8 s` (`p=0.047`) | `4/0/16`, `+238.6 s` (`p=0.063`) | `10/0/10`, `-60.1 s` (`p=0.43`) | `5/1/14`, `+60.4 s` (`p=1.00`) | Provides verified `<=0.17 ms` commitment governance (`5.0%–10.3%` commits); lex losses on ties come from `+10` churn weight in `external_cost` |
| `C_unified_plus_wink` vs `C_unified` *(Pure standalone `WinkTPG`)* | `0/20/0`, `0.0 s` (`1.10×`) | `0/20/0`, `0.0 s` (`1.08×`) | `0/20/0`, `0.0 s` (`1.10×`) | `0/20/0`, `0.0 s` (`1.09×`) | `0/20/0`, `0.0 s` (`1.09×`) | **Definitive zero-benefit prune** (`0/100/0` ties, `+9%` wall, `2×` `e2e` overruns) |
| `C_joint_no_price` vs `C_joint_no_price_seq_supply` *(Pure joint supply under Stage C)* | — | — | — | — | `3/16/1`, `-79.7 s` (`p=0.50`, `gain/s=+314`) | Directionally positive (`bg_asrs_deferred` `-28.7%`), not individually significant at `n=20` |

---

## 4. Final Converged Research Architecture & Production Pruning Verdict

The entire Stage A → Stage B+ → Stage C+D+E investigation converges AMR-Scheduler onto a **lean, verified, compute-bounded four-block research core**:

1. **Recommended Minimal Pareto-Sufficient Default (`C_joint_no_price`)**:
   - Aligned causal L2 bay scoring (`dual_critical_path`, unpriced) + causal marginal production-value index $\rho_j(t)$ + exact arbitrary-precision integer SSP lexicographic matching + anti-deadhead displacement guard + Stage D fast CVCR commitment transaction gate + joint ASRS replenishment dispatch.
   - Delivers **90 / 100 holdout wins**, `-40.2%` to `-66.9%` tardiness reduction across the four tardiness-binding strata (`-40.2%` on `R1_19`, `-51.1%` on `R5_Cal_20_Tight`, `-46.3%` on `S3_HeavyReworkSurge_Tight`, `-66.9%` on `S4_TightStock_Supply`), `+8.1%` heavy-rework throughput (`6.15 -> 6.65`), `720/720 PASS`, `OBSERVED external_cost`, and `1.08×–1.52×` compute overhead (`174.0 MiB` peak RSS).
2. **Optional Congestion-Regime Extension (`C_unified`)**:
   - Adds damped projected dual congestion pricing (`dual_priced`, `0 / 56,019` `>8 ms` overruns). Retains `90 / 100` holdout wins against `B_seq_strong` (all 5 strata Holm-significant at `p < 0.01`), with slight empirical benefit under heavy congestion (`S3`, `R5_Cal_20`) but no universal gain over `C_joint_no_price`.
3. **Empirically Pruned / Isolated (Default-Off Legacy Archive)**:
   - **`V5` CoRe-Sched M4 double-`deepcopy` counterfactual gate**: `0/1,200` commits in `A_joint`, `m4_p99` up to `13.1 s`, `+31 MiB` RSS.
   - **`LNS2-PBS` continuous hot-loop repair**: `77.9%` `>8 ms` overruns, `3.11×–5.90×` wall blowup, negative `gain/s` on all strata.
   - **Standalone `WinkTPG`**: `0 / 100 / 0` exact ties across all 100 sealed holdout scenarios while adding `+8%–10%` wall time and doubling `dispatch_e2e` overruns.
   - **DRL / Stage F (`PPO/MARL`, `Learned Repair Selector`)**: remains frozen until any learning module can beat the converged deterministic `C_joint_no_price` / `C_unified` core under matched compute.

---

## 5. Exact Reproduction Commands

```powershell
# 1. Strict frozen benchmark asset gate (9/9 PASS)
python -B tools/verify_benchmark_assets.py --strict

# 2. Stage C+D mathematical, exact-integer SSP, adversarial tx & noninterference tests (-B and -O)
python -B -m pytest -p no:cacheprovider Tests/test_stage_cd_unified_coord.py -q
python -O -B -m pytest -p no:cacheprovider Tests/test_stage_cd_unified_coord.py -q

# 3. Reproduce the full 720-run sealed holdout confirmatory benchmark (~28 min on 6 workers)
python -B tools/benchmark_stage_e_confirmatory.py --split holdout --seeds-per-stratum 20 --horizon-s 7200 --workers 6 --out-json docs/research/stage_e_holdout_confirmatory.json
```
