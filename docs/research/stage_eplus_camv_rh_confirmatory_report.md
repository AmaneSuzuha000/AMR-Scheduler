# Stage E+ Confirmatory Closure, External Literature Competitors, Exact Oracle Gap & CAMV-RH Report

**Status**: `STAGE_EPLUS_CLOSURE_AND_CAMV_EVALUATION_COMPLETE`  
**Scope**: Simulated railway freight-car overhaul intralogistics reference benchmark (`railway03_slp`, `M2-Ext`, `non_nested_5class`, `strict_causal` WMS, `native` reservations, `physical_feedback=True`, `causal_rework=True`, `actuation_enabled=False`).  
**Primary Raw Datasets**:
- 800-run Fresh Sealed Holdout (`holdout_eplus`, untouched seeds `31101..31520`): [`stage_eplus_camv_holdout_confirmatory.json`](stage_eplus_camv_holdout_confirmatory.json) + pre-run frozen manifest [`stage_eplus_camv_holdout_confirmatory.manifest.json`](stage_eplus_camv_holdout_confirmatory.manifest.json)
- 12-instance Single-Epoch Exact CP-SAT Global Oracle Gap Benchmark (`12/12 OPTIMAL` certified): [`stage_eplus_exact_oracle_gap.json`](stage_eplus_exact_oracle_gap.json)

---

## 1. Executive Summary & Stop-Complicating Promotion Verdict

This stage resolves all five Stage E+ audit items (P0-1 through P1-5), introduces two genuine rolling-horizon external literature-class competitors (`B_ils_rh` adapted from EJOR 2026 IS3AP LP-ILS and `B_cpsat_rh` exact CP-SAT disjunctive sequencer), establishes a 12-instance `OPTIMAL`-certified Exact Offline CP-SAT Oracle Gap benchmark, and evaluates the proposed next-generation **CAMV-RH** (Causal Action-Marginal-Value Rolling Horizon) algorithm on a **brand-new 800-run sealed holdout** (`5 strata × 20 unseen seeds × 8 arms`, zero overlap with `11xxx` or `21xxx` seeds).

| Dimension | Verified Result | Audit Status |
| --- | --- | --- |
| Certified Hard-Constraint Feasibility | **800 / 800 `PASS`** (`0 FAIL`, `0 UNKNOWN`) | Closed |
| Honest `external_cost` Accounting | **800 / 800 `OBSERVED`** (`plan_churn` wired to v2 `execution_changed`) | Closed |
| Exogenous Paired Tape Integrity | **100 / 100 `paired_tape_equal=True`** | Closed |
| `S3` Active-Window Heavy-Rework Shock | **20 / 20 `shock_active_verified=True`** (`160/160` shock wagons offered inside `[3600, 5400) s`, `121–131` admitted, `80–98` actively reworked per arm) | Closed (P0-1) |
| v2 Execution-Tracked CVCR Lifecycle | **100% request denominator conservation** (`assignment_attempted == assignment_committed + assignment_failed_after_validation`, `0` post-validation `_assign` failures across all 800 runs; failure path unit-tested) | Closed (P0-2) |
| Mechanism Decomposition (`C_order_only` vs `C_match_only` vs `C_joint_no_price`) | **`C_joint_no_price == C_order_only` (`0W/100T/0L`, `+0.0` exact tie across all 100 scenarios)**; `C_match_only` alone achieves **93W/0T/7L** vs `B_seq_strong` | Closed (P1-3) |
| Pre-Registered Primary Endpoints & Manifest | Explicit `primary_endpoint_by_stratum` + pre-run manifest written prior to worker launch + 10-test Holm-Bonferroni family | Closed (P1-4) |
| Research-Recommended Preset Alignment | `M2-Ext-Unified` added to `_PRESET_VARIANTS` (legacy `PRESET_ORDER` and `M2-*` defaults untouched); `M2-Ext-CAMV` **withheld** per Stop-Complicating Gate | Closed (P1-5) |
| Single-Epoch Exact Offline CP-SAT Oracle Gap (`12/12 OPTIMAL`) | **`CAMV_RH`: `3.216%` mean gap (`0.000%`, `4/4` exact optima on kitting complementarity, `1.279 ms` median)** vs `B_ils_rh` (`6.377%`), `C_joint_no_price` (`11.312%`), `B_cpsat_rh_5ms` (`52.608%`), `EDD_ref` (`60.009%`) | Verified |
| Full Dynamic 800-Run Holdout — Stage E Replication (`C_joint_no_price` vs `B_seq_strong`) | **88W / 0T / 12L** (**5/5 strata Holm-significant**: `holm_sign_p <= 0.0180`, `holm_wilcoxon_p <= 0.0038`) | Replicated |
| Full Dynamic 800-Run Holdout — `CAMV_RH` Promotion Gate (`CAMV_RH` vs `C_joint_no_price`) | **57W / 0T / 43L** (lower mean tardiness in all 4 tardy strata, `0.96×–1.05×` wall, `exact_repair` `p99 <= 1.80 ms`, `0` budget exhaustions, **NOT Holm-significant**: `holm_sign_p = 1.0`, `holm_wilcoxon_p = 1.0`) | **HOLD Promotion** |
| Peak OS Working Set (Zero `tracemalloc`) | **229.17 MiB** max across all 800 runs (`total_wall_s = 1819.55 s` on 6 workers) | Verified |

> **Stop-Complicating Promotion Verdict**: Under our pre-registered promotion gate, **`CAMV_RH` is NOT promoted** to a default preset (`M2-Ext-CAMV` is withheld). **`M2-Ext-Unified`** (`C_joint_no_price`) remains the minimal sufficient recommended preset (with `C_match_only` and `B_ils_rh` documented as the strongest dynamic operating points), while `CAMV_RH` remains cleanly available as an opt-in mode (`unified_coord_mode='camv_rh'`) whose proven strength is single-epoch coupled kitting/action-differential optimization (`3.216%` exact oracle gap, `4/4` exact kitting optima) and active heavy-rework surge (`S3` lowest mean tardiness `3,278.3 s` among all 8 arms).

---

## 2. Stage E+ P0/P1 Audit Closures

1. **P0-1 (`S3` Active-Window Heavy-Rework Shock)**: `materialize_tape()` in [`tools/benchmark_stage_e_confirmatory.py`](../../tools/benchmark_stage_e_confirmatory.py) now anchors the 8 injected `HEAVY` shock wagons strictly inside `[0.50 * window_s, 0.75 * window_s)` (`[3600, 5400) s` for `window_s = 7200 s`) and asserts `len(unique_shock_ids) == 8` and `shock_wagons_offered == 8` on every `S3` run. Across all 20 fresh `S3` holdout seeds (`160` expected shock wagons per arm), all `160/160` entered the evaluated cohort (`121–131` admitted, `15–19` completed within followup, `80–98` actively triggered revealed rework).
2. **P0-2 (Execution-Tracked CVCR Gate Semantics)**: [`amr_sched/algorithms/unified_dual_coord.py`](../../amr_sched/algorithms/unified_dual_coord.py) and [`amr_sched/unified_runtime/rf_mars_engine.py`](../../amr_sched/unified_runtime/rf_mars_engine.py) separate pre-execution validation (`proposal_validated`) from post-`_assign()` verified state mutation (`assign_res is not False and job.id not in self.pending`), emitting v2 batch counters (`batch_attempted`, `batch_fully_committed`, `batch_partial_commit`, `batch_zero_committed`, `execution_changed`, `execution_changed_by_failure`) and request counters (`assignment_attempted == assignment_committed + assignment_failed_after_validation`, plus `assignment_unattempted`). [`amr_sched/unified_runtime/objective_contract.py`](../../amr_sched/unified_runtime/objective_contract.py) wires `plan_churn` to actual `execution_changed`.
3. **P1-3 (Mechanism Decomposition)**: Added `C_order_only` (`M_0` self-cost matching + `-rho_j` reservation ordering) and `C_match_only` (joint `rho_j` matching + default `due_s` reservation ordering), all sharing consistent `enable_fast_cvcr_tx=True` and `supply_dispatch_mode='joint'`.
4. **P1-4 (Pre-Registered Endpoints & Pre-Run Manifest)**: Removed post-hoc `any_tard` endpoint switching; `primary_endpoint` is frozen per stratum in `STRATA_SPECS` (`order_exposure_seconds` for `R5_Cal_20`; `weighted_tardiness_s` for the four tardiness-binding strata). A pre-run manifest recording git HEAD, dirty status, 12 `source_sha256` digests, seed blocks, primary endpoints, and the 10-test Holm family is written before worker execution starts.
5. **P1-5 (Research Preset Alignment)**: Added `M2-Ext-Unified` to `_PRESET_VARIANTS` in [`amr_sched/unified_runtime/presets.py`](../../amr_sched/unified_runtime/presets.py) and updated `UnifiedSession.from_preset()` in [`amr_sched/unified_runtime/session.py`](../../amr_sched/unified_runtime/session.py) to honor preset-specified `unified_coord_mode` / `enable_fast_cvcr_tx` when not explicitly overridden, preserving 100% backward compatibility for `M2-Std`, `M2-Ext`, `M2-Lite`, and `M2-Ext-V4`.

---

## 3. Algorithmic Formulations: `CAMV-RH` & External Literature Competitors

### 3.1 Causal Action-Marginal Value & Frozen-Universe DAG Objective ([`action_marginal_value.py`](../../amr_sched/algorithms/action_marginal_value.py))
- **Exact Residual DAG Recursion** (`evaluate_wagon_dag_completion`): Counts each residual operation exactly once without double-counting (`nested_blocks`: `bogie_disassemble -> max(bogie_core, wheelset) -> bogie_reassemble`, then `max(bogie, coupler, brake_valve) -> assembly`; `flat_4branch`: `max(4 branches) -> assembly`), using strictly causal revealed rework and physical route durations (`empty_s + loaded_s + 2 * dock_s`).
- **Non-Negative Disjoint Action-Marginal Saving** (`compute_action_marginal_saving`): Computes disjoint tardiness increment $D = \min(\delta_C, \max(0, \hat{C}_{\text{slow}} - d_o) - \max(0, \hat{C}_{a,j} - d_o))$ and pre-tardy slack saving $E = \delta_C - D$ relative to each job's slowest admissible carrier, subtracted from matching cost ($c_{a,j}^{\text{self}} - \rho_j - \Delta V^{\text{save}}_{a,j}$) so it breaks fixed-job-set carrier symmetry without ever penalizing critical jobs into being dropped under selection competition.
- **Frozen-Universe Route-Interval Batch Objective** (`evaluate_dag_batch_objective`): Evaluates every candidate over a decision-epoch frozen universe $U_t$ with frozen reference urgencies $u_o$ and merged route-relative resource occupancy intervals $[e_{jk}, l_{jk})$, injected identically into `CAMV_action`, `CAMV_RH`, `B_ils_rh`, `B_cpsat_rh`, and the execution-tracked CVCR gate.

### 3.2 Bounded Local Repair & External Competitors ([`rolling_exact_repair.py`](../../amr_sched/algorithms/rolling_exact_repair.py))
- **`CAMV_RH` (`run_camv_bounded_repair`)**: Event-triggered ($\chi_t = 1$ on kitting competition, resource-interval overlap, or tight-slack batches) non-additive kitting/unselected 1-swaps + carrier 2-swaps + deterministic admissible-lower-bound Branch-and-Bound sequencer (`max_seq_k = 8`, `max_nodes = 512`), reporting exact `optimality_proven`, `nodes_expanded`, `budget_exhausted`, and `incumbent_gap`.
- **`B_ils_rh` (`run_ils_rh_competitor`)**: External literature-adapted Rolling-Horizon Iterated Local Search (inspired by EJOR 2026 IS3AP LP-ILS / dynamic memetic local search), starting from pure self-cost `M_0` + EDD and exploring pairwise swap, relocate, carrier 2-swap, unselected 1-swap, and deterministic kick perturbations under a matched `max_evals = 256` budget over the exact same `F_dag` objective and feasibility guard.
- **`B_cpsat_rh` (`run_cpsat_rh_competitor`)**: External exact-solver Rolling-Horizon CP-SAT disjunctive shared-resource (`AddNoOverlap`) + nested/flat DAG (`AddMaxEquality`) sequencer starting from `M_0` + EDD under a strict `time_limit_s = 0.005` (5 ms) single-thread budget (`num_search_workers=1`, `random_seed=0`).

---

## 4. Exact Offline CP-SAT Global Oracle Gap Benchmark (12 Instances, 12/12 `OPTIMAL`)

Command: `python -B tools/benchmark_exact_oracle_gap.py --out-json docs/research/stage_eplus_exact_oracle_gap.json`  
Scope: Single-epoch exact joint selection, carrier assignment, disjunctive shared-resource sequencing, and nested/flat wagon DAG completion (`12/12 OPTIMAL`, `12/12` independently verified against `evaluate_dag_batch_objective`). This bound applies strictly to the single-epoch joint batch domain, not to the multi-hour dynamic online problem with unknown future arrivals.

| Algorithm | Overall Mean Gap % | Overall Max Gap % | Median Solve (ms) | Exact Hits (`<= 0.5`) | `action_speed_diff` Mean Gap % | `kitting_complementarity` Mean Gap % | `corridor_contention` Mean Gap % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `EDD_ref` | 60.009% | 155.641% | 0.141 | 0/12 | 18.188% | 99.999% | 61.838% |
| `B_cpsat_rh_5ms` | 52.608% | 154.955% | 4.508 | 1/12 | 8.662% | 90.124% | 59.040% |
| `C_joint_no_price` | 11.312% | 32.258% | 0.211 | 0/12 | 11.635% | 15.665% | 6.638% |
| `B_ils_rh` | 6.377% | 28.908% | 3.933 | 5/12 | **2.126%** | 12.774% | **4.230%** |
| **`CAMV_RH`** | **3.216%** | **10.687%** | **1.279** | **5/12** | 4.288% | **0.000% (4/4)** | 5.359% |

**Finding**: On single-epoch coupled instances with known active pools, `CAMV_RH` achieves a **`3.216%` mean optimality gap** (`< 5%`), cuts `C_joint_no_price`'s gap by **3.5×** (`11.312% -> 3.216%`), halves `B_ils_rh`'s gap (`6.377% -> 3.216%`) at **3.1× lower median latency** (`1.279 ms` vs `3.933 ms`), and solves **4/4** nested `kitting_complementarity` instances to **`0.000%` exact global optimality**.

---

## 5. Fresh 800-Run Sealed Holdout Results (`holdout_eplus`, Seeds `31101..31520`)

Command: `python -B tools/benchmark_stage_e_confirmatory.py --split holdout_eplus --seeds-per-stratum 20 --horizon-s 7200 --followup-extra-s 10800 --workers 6 --out-json docs/research/stage_eplus_camv_holdout_confirmatory.json`

### 5.1 Pre-Registered 10-Test Primary Contrast Family (Holm-Bonferroni Adjusted)

| Stratum × Contrast | Primary Endpoint | Lex W/T/L | Sign `p` (Holm) | Mean Delta (`95% CI`) | Cohen's `dz` | Wilcoxon `p` (Holm) | Wall Ratio |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `R1_19`: `C_joint_no_price` vs `B_seq_strong` | `weighted_tardiness_s` | **18 / 0 / 2** | 0.0004 (**0.0040**) | **-5,644.8 s** `[-7,832.8, -3,456.8]` | -1.21 | 0.0004 (**0.0038**) | 1.13× |
| `R5_Cal_20`: `C_joint_no_price` vs `B_seq_strong` | `order_exposure_seconds` | **18 / 0 / 2** | 0.0004 (**0.0040**) | **-4,120.7 s** `[-5,478.0, -2,763.3]` | -1.42 | 0.0002 (**0.0024**) | 1.45× |
| `R5_Cal_20_Tight`: `C_joint_no_price` vs `B_seq_strong` | `weighted_tardiness_s` | **17 / 0 / 3** | 0.0026 (**0.0180**) | **-1,857.2 s** `[-2,708.5, -1,005.9]` | -1.02 | 0.0006 (**0.0038**) | 1.39× |
| `S3_HeavyReworkSurge_Tight`: `C_joint_no_price` vs `B_seq_strong` | `weighted_tardiness_s` | **18 / 0 / 2** | 0.0004 (**0.0040**) | **-541.7 s** `[-886.9, -196.5]` | -0.73 | 0.0005 (**0.0038**) | 1.26× |
| `S4_TightStock_Supply`: `C_joint_no_price` vs `B_seq_strong` | `weighted_tardiness_s` | **17 / 0 / 3** | 0.0026 (**0.0180**) | **-3,763.9 s** `[-5,311.1, -2,216.7]` | -1.14 | 0.0004 (**0.0038**) | 1.10× |
| `R1_19`: `CAMV_RH` vs `C_joint_no_price` | `weighted_tardiness_s` | 10 / 0 / 10 | 1.0000 (1.0000) | -232.2 s `[-1,982.5, +1,518.1]` | -0.06 | 0.8083 (1.0000) | 0.97× |
| `R5_Cal_20`: `CAMV_RH` vs `C_joint_no_price` | `order_exposure_seconds` | 11 / 0 / 9 | 0.8238 (1.0000) | +1.5 s `[-1,265.7, +1,268.8]` | +0.00 | 0.9851 (1.0000) | 1.05× |
| `R5_Cal_20_Tight`: `CAMV_RH` vs `C_joint_no_price` | `weighted_tardiness_s` | 11 / 0 / 9 | 0.8238 (1.0000) | -180.3 s `[-624.5, +263.9]` | -0.19 | 0.4859 (1.0000) | 1.01× |
| `S3_HeavyReworkSurge_Tight`: `CAMV_RH` vs `C_joint_no_price` | `weighted_tardiness_s` | 13 / 0 / 7 | 0.2632 (1.0000) | -191.9 s `[-549.7, +165.9]` | -0.25 | 0.2402 (1.0000) | 0.96× |
| `S4_TightStock_Supply`: `CAMV_RH` vs `C_joint_no_price` | `weighted_tardiness_s` | 12 / 0 / 8 | 0.5034 (1.0000) | -553.3 s `[-1,465.5, +358.9]` | -0.28 | 0.3048 (1.0000) | 0.98× |

- **Aggregate `C_joint_no_price` vs `B_seq_strong`**: **88W / 0T / 12L** (5/5 strata Holm-significant; confirms Stage E even with all 160 `S3` shock wagons active in `[3600, 5400) s`).
- **Aggregate `CAMV_RH` vs `C_joint_no_price`**: **57W / 0T / 43L** (favorable point estimates in all 4 tardy strata and `0.96×–1.05×` wall-clock, but fails Holm significance — **promotion held honestly**).

### 5.2 Per-Stratum Primary Endpoint Means Across All 8 Arms

| Arm | `R1_19` Tard (s) | `R5_Cal_20` Exp (s) | `R5_Cal_20_Tight` Tard (s) | `S3_ActiveShock` Tard (s) | `S4_TightStock` Tard (s) | vs `B_seq_strong` (100 runs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `B_seq_strong` | 11,455.2 | 60,061.8 | 3,031.0 | 4,011.9 | 5,214.6 | — |
| `C_order_only` | 5,810.4 | 55,941.2 | 1,173.8 | 3,470.2 | 1,450.7 | 88W / 0T / 12L |
| `C_match_only` | 6,259.9 | **55,202.2** | 973.8 | 3,417.5 | 774.6 | 93W / 0T / 7L |
| `C_joint_no_price` | 5,810.4 | 55,941.2 | 1,173.8 | 3,470.2 | 1,450.7 | 88W / 0T / 12L |
| **`B_ils_rh`** | 5,127.9 | 55,602.1 | 987.8 | 3,328.3 | 806.7 | **96W / 0T / 4L** |
| **`B_cpsat_rh`** | **5,036.2** | 55,581.6 | 1,129.8 | 3,328.2 | **741.5** | 95W / 0T / 5L |
| `CAMV_action` | 6,475.6 | 55,233.8 | **899.3** | 3,386.7 | 846.9 | — |
| `CAMV_RH` | 5,578.2 | 55,942.7 | 993.5 | **3,278.3** | 897.4 | 93W / 0T / 7L |

### 5.3 Mechanism Decomposition, External Competitor Comparison & Compute/Latency Audit

| Arm | `tx` Validated / Committed / Changed | Requests Committed / Attempted (`Failed`) | Repair Triggered / Improved / Proven (`Exhausted`) | Max `p99` (`tx` / `repair` / `e2e`) ms | Total `>8ms` Overruns (`repair` / `e2e`) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `B_seq_strong` | 0 / 0 / 0 | 0 / 0 (`0`) | 0 / 0 / 0 (`0`) | 0.00 / 0.00 / 5.62 | 0 / 182 |
| `C_order_only` | 378 / 378 / 378 | 1,040 / 1,040 (`0`) | 0 / 0 / 0 (`0`) | 0.16 / 0.00 / 4.49 | 0 / 504 |
| `C_match_only` | 0 / 0 / 0 | 0 / 0 (`0`) | 0 / 0 / 0 (`0`) | 0.06 / 0.00 / 4.64 | 0 / 471 |
| `C_joint_no_price` | 378 / 378 / 378 | 1,040 / 1,040 (`0`) | 0 / 0 / 0 (`0`) | 0.16 / 0.00 / 4.41 | 0 / 482 |
| `B_ils_rh` | 541 / 541 / 541 | 1,394 / 1,394 (`0`) | 1,373 / 545 / 0 (`0`) | 0.16 / 5.49 / 5.38 | 0 / 684 |
| `B_cpsat_rh` | 500 / 500 / 500 | 1,293 / 1,293 (`0`) | 1,356 / 504 / 1,278 (`78`) | 0.23 / **217.69** / 6.02 | **63** / **1,549** |
| `CAMV_action` | 112 / 112 / 112 | 243 / 243 (`0`) | 0 / 0 / 0 (`0`) | 0.24 / 0.00 / 5.21 | 0 / 619 |
| `CAMV_RH` | 592 / 592 / 592 | 1,483 / 1,483 (`0`) | 1,389 / 721 / 1,222 (`0`) | 0.21 / **1.80** / 5.29 | **0** / 688 |

**Key Scientific Takeaways**:
1. **Exact Attribution of Stage E Gains**: `C_joint_no_price` and `C_order_only` produced **100/100 exact ties (`+0.0`)** across all 5 strata, confirming empirically that job-only $\rho_j$ canceled out in bipartite matching. Even more revealing, **`C_match_only`** (joint production-supply dispatch + exact integer SSP min-self-cost matching + EDD reservation order) achieved **93W/0T/7L** over `B_seq_strong` and beat `C_joint_no_price` **63W/0T/37L** (`-rho_j` ordering helped on congested `R1_19` `12W/8L`, `-449.5 s`, but slightly hurt on `S4` and `R5`).
2. **External Literature Competitors Are Genuinely Strong**: `B_ils_rh` (**96W/0T/4L** vs `B_seq_strong`, `57W/0T/43L` vs `C_joint_no_price`, `32W/45T/23L` vs `CAMV_RH`, `0` repair guard overruns, `p99 <= 5.49 ms`) and `B_cpsat_rh` (**95W/0T/5L** vs `B_seq_strong`, `59W/0T/41L` vs `C_joint_no_price`, `53W/8T/39L` vs `CAMV_RH`) demonstrate that starting from minimum-self-cost `M_0` + EDD and optimizing our frozen-universe `F_dag` sequencing yields the strongest dynamic online performance — while `B_cpsat_rh` incurs severe tail spikes (`max p99 = 217.69 ms`, `63` repair overruns, `1,549` e2e overruns, `78` budget exhaustions).
3. **Why `CAMV_RH` Shines on Exact Single-Epoch Oracles (`3.216%` gap) but Plateaus in Multi-Hour Dynamic Rollouts**: In single-epoch coupled pools, `action_saving_s` + kitting-closure swaps directly eliminate `8.1` percentage points of optimality gap vs `C_joint_no_price` (`11.312% -> 3.216%`). In multi-hour dynamic rollouts with sparse selection competition (`< 1%`) and unknown future arrivals, altering `1.6%–5.2%` of carrier assignments via `action_saving_s` slightly increases deadhead exposure on `R1_19` / `R5_Cal_20` relative to `M_0`-anchored `B_ils_rh`, while achieving the **lowest mean tardiness of all 8 arms under active heavy-rework shocks (`S3`: `3,278.3 s`)** with **`1.80 ms` max repair p99 and `0` budget exhaustions across `1,389` triggered epochs (`1,222` proven exact)**.

---

## 6. Reproducibility & Verification Commands

```bash
# 1. Stage E+ & CAMV-RH counterexamples, v2 CVCR lifecycle, S3 shock & noninterference (-B and -O -B)
python -B -m pytest -q Tests/test_stage_eplus_camv_rh.py Tests/test_stage_cd_unified_coord.py
python -O -B -m pytest -q Tests/test_stage_eplus_camv_rh.py Tests/test_stage_cd_unified_coord.py

# 2. 12-instance Single-Epoch Exact CP-SAT Global Oracle Gap Benchmark
python -B tools/benchmark_exact_oracle_gap.py --out-json docs/research/stage_eplus_exact_oracle_gap.json

# 3. 800-run Fresh Sealed Holdout Confirmatory Benchmark (untouched seeds 31101..31520)
python -B tools/benchmark_stage_e_confirmatory.py --split holdout_eplus --seeds-per-stratum 20 --horizon-s 7200 --followup-extra-s 10800 --workers 6 --out-json docs/research/stage_eplus_camv_holdout_confirmatory.json
```
