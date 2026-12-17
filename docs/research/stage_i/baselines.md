# Stage I baseline and reuse register (I0)

## Scope and decision

This is a source-audited reuse map for the detached `ff7f459` baseline, not a new benchmark report. It imports **code and protocols only** from Stages A–H: earlier rankings, objective values, certifications, and holdout conclusions are not carried forward. “Physical” below means closed-loop simulation with executed transport receipts, never hardware actuation. No algorithm in this register grants production or onsite-actuation permission.

**D0 is not ready to run.** The current tree has reusable historical and H4 drivers, but no D0 grid runner, no D0 two-policy manifest, no seed-generated H4 exogenous workload, and no defined low/medium/high traffic treatment. The required task/fleet/traffic/policy/seed design must be frozen before execution.

### Navigation

- [Reuse map](#reuse-map-stages-ah)
- [Algorithm and control index](#algorithm-and-control-index)
- [Paper-derived adapters and search gates](#paper-derived-adapters-and-search-gates)
- [Trace, latency, and audit contracts](#trace-latency-and-audit-contracts)
- [D0 reuse assessment and required fixes](#d0-reuse-assessment-and-required-fixes)
- [Planned literature register](#planned-literature-register)
- [Next-batch interfaces](#next-batch-interfaces)

## Reuse map: Stages A–H

| Prior work | Reuse without importing its results | Current source of truth |
|---|---|---|
| A | Five-layer ownership, capability/capacity boundaries, side-effect-free global evaluation, and explicit `PASS`/`FAIL`/`UNKNOWN` evidence. | [Stage A map](../stage_a_algorithm_baseline_freeze.md); [`layer_taxonomy.py`](../../../amr_sched/unified_runtime/layer_taxonomy.py), [`objective_contract.py`](../../../amr_sched/unified_runtime/objective_contract.py) |
| B / B+ | Strong-decoupled control, immutable CVCR observations, reservation-exact counterfactuals, bounded CRC-LNS, and matched exogenous tapes. | [Stage B protocol](../stage_b_unified_formulation_and_pilot.md); [`cvcr_bridge.py`](../../../amr_sched/unified_runtime/cvcr_bridge.py), [`online_crc_lns.py`](../../../amr_sched/algorithms/online_crc_lns.py), [`benchmark_stage_bplus.py`](../../../tools/benchmark_stage_bplus.py) |
| C–F | DETA dispatch, congestion/L1 and V4 controls, commitment and safety shields, incremental evaluation, and historical mechanism ownership. These remain separate factors, not hidden D0 policy differences. | [G0 inheritance matrix](../stage_g_historical_mechanism_matrix.md); [`deta.py`](../../../amr_sched/algorithms/deta.py), [`incremental_shop_eval.py`](../../../amr_sched/algorithms/incremental_shop_eval.py), [`v400_control.py`](../../../amr_sched/algorithms/v400_control.py) |
| G0–G2 | M0-BnB/ILS-RH repair, Hall and UOK ablations, equal-domain ALNS/CP-SAT, exact preset composition, and common objective semantics. | [`rolling_exact_repair.py`](../../../amr_sched/algorithms/rolling_exact_repair.py), [`unified_opt_kernel.py`](../../../amr_sched/algorithms/unified_opt_kernel.py), [`presets.py`](../../../amr_sched/unified_runtime/presets.py); [G2 protocol map](../stage_g2_final_convergence_and_acceptance_report.md) |
| H0–H1 | Calendar ceilings, delayed-plan ownership, projection-consistent UOK-RH, CRN/validation ablations, and paired development/holdout interfaces. | [`benchmark_stage_h1h2_dynamic_ttq.py`](../../../tools/benchmark_stage_h1h2_dynamic_ttq.py), [`uok_rh.py`](../../../amr_sched/algorithms/uok_rh.py) |
| H2 | He/Ren equal-domain genetic adapters and the independent Berndt fixed-path EXEC-ADG track. | [`external_jmulti_baselines.py`](../../../amr_sched/algorithms/external_jmulti_baselines.py), [`berndt2024_rhc_sadg.py`](../../../amr_sched/algorithms/berndt2024_rhc_sadg.py) |
| H3 | Hundred-agent simulation, deterministic background-work injection, committed-occupancy integration, and active-charging stress. | [`benchmark_stage_h3_100agv_concurrency.py`](../../../tools/benchmark_stage_h3_100agv_concurrency.py), [`compute_production_ceiling_v2`](../../../amr_sched/unified_runtime/production_ceiling.py) |
| H4 | Serialized nine-part execution, common physical dispatch frontier, receipt/KPI joins, raw-energy audit, Pareto driver, and C2 mechanism-separation audit. | [`physical_9part_runtime.py`](../../../amr_sched/unified_runtime/physical_9part_runtime.py), [`physical_policy.py`](../../../amr_sched/unified_runtime/physical_policy.py), [`benchmark_stage_h4_9part_pareto.py`](../../../tools/benchmark_stage_h4_9part_pareto.py), [`check_stage_h4_policy_execution.py`](../../../tools/check_stage_h4_policy_execution.py) |

## Algorithm and control index

Eligibility is **proposed and conditional**, not a claim that a matched experiment has occurred. “Aggregate” means the J-MULTI/`UnifiedShopModel` decision domain; “H4” means the transport-only C1 bridge into the serialized physical simulator.

| Baseline/control | Effective options and exact implementation | Model/action limits | Proposed matched eligibility |
|---|---|---|---|
| **BMF-FJ** | [`BMFFJDispatcher.score_dispatch`](../../../amr_sched/algorithms/bmf_fj.py); enabled by `M2-Ext` and `M2-Ext-Unified`. H4 `strong_decoupled` uses it as `route_scorer` while retaining `DETA`. | BMF edge scores, five non-nested vehicle classes, capability/travel/Hall/fork-join terms. It is not a bay sequencer, global scheduler, route planner, or proof of Hall ablation. | Aggregate sequential reference; H4 transport reference through `physical_policy="strong_decoupled"`. |
| **Strong decoupled (`B_seq_strong`)** | H1/H2: `M2-Ext`, `station_priority_mode="dual_critical_path"`, `supply_dispatch_mode="sequential_decoupled"`, `unified_coord_mode="off"`, CVCR joint search and online M4 disabled. H4: `physical_policy="strong_decoupled"`, engine coordination `off`. | Aggregate station sequencing precedes transport selection. H4 fixes production FIFO and disables bay guidance; only transport is compared. It is distinct from the historical `physical_policy="off"` path. | Eligible as the sequential arm after identical snapshot/frontier, fleet, route, calendar, and workload hashes. |
| **H7 M0-BnB** | `M2-Ext-Unified`: `unified_coord_mode="m0_bnb"`, `supply_dispatch_mode="joint"`, `enable_fast_cvcr_tx=True`, dual critical path, native conflict locks, PDG/recovery and causal rework. Core: [`run_m0_bnb_repair`](../../../amr_sched/algorithms/rolling_exact_repair.py). H4: `physical_policy="h7_m0_bnb"`. | Local M0/EDD incumbent, displacement guard, critical-mandatory search, carrier moves, and admissible-LB sequencing. Optimality is limited to the declared local surrogate and budget, not physical joint optimality. | Aggregate and H4 joint reference; requires budget/evaluation and common-frontier audit. |
| **ILS-RH** | `unified_coord_mode="ils_rh"` with joint supply and fast CVCR; [`run_ils_rh_competitor`](../../../amr_sched/algorithms/rolling_exact_repair.py). | Bounded aging/swap/insertion neighborhoods on the same DAG/evaluator; `EvalBudget` counts objective and lower-bound calls. No independent physical execution authority. | Aggregate H7 comparator; no existing H4 policy binding, so not yet H4-eligible. |
| **Hall ablations** | Stage-G `uok_phys` / `uok_hall`; H1 `uok_rh`, `uok_rh_no_hall`, `uok_rh_no_crn`, and `uok_rh_no_val`. Hall source: [`compute_temporal_hall_opportunity_cost`](../../../amr_sched/algorithms/uok_rh.py). | These change price, scenario sharing, or validation—not merely a scalar reported after search. H4 UOK-RH enables Hall price but still disables bay guidance. | Aggregate factorial ablations; H4 only through the existing UOK-RH binding and with transport-only interpretation. |
| **CVCR / fast CVCR-TX** | [`UnifiedCVCREvaluator`](../../../amr_sched/unified_runtime/cvcr_bridge.py); `enable_joint_cvcr_search=True`, `enable_online_m4=True`, `enable_fast_cvcr_tx=True`. | Immutable observations, isolated counterfactuals, commitment filtering, and reservation-exact transaction validation. It is infrastructure, not a stand-alone objective winner. | Reuse in every arm that declares it; freeze across sequential/joint comparisons unless it is the treatment. |
| **Online CRC-LNS** | [`OnlineCRCLNSConfig`](../../../amr_sched/algorithms/online_crc_lns.py): bounded ruin/repair, commitment rejection, cooperative wall budget, and retained guidance on timeout. It is not active in `M2-Ext-Unified`. | Mutable critical-path priorities over an incremental shop instance; not equivalent to CVCR or H7. | Historical/optional aggregate comparator only after explicit wiring and budget matching. |
| **UOK and UOK-RH** | Equal-domain [`solve_uok`](../../../amr_sched/algorithms/unified_opt_kernel.py); projection-consistent [`solve_uok_rh`](../../../amr_sched/algorithms/uok_rh.py). Modes include `uok_phys`, `uok_hall`, `uok_transport`, `uok_joint`, `uok_cone`, and `uok_rh`. H4 uses `physical_policy="uok_rh"`. | UOK-RH searches projection-consistent prefix actions from an exact traced H7 warm start; entity-keyed CRN and an LCB gate guard acceptance. A validation advantage is not global optimality. H4 retains fixed FIFO and no bay guidance. | Aggregate ablation or H4 joint candidate. D0 must audit evaluations beyond the shared H7 warm start and gate rejects/fallbacks. |
| **Multistep ALNS** | `unified_coord_mode="multistep_alns"`; [`solve_multistep_alns`](../../../amr_sched/algorithms/unified_opt_kernel.py), with three destroy and two repair operators on the same `UnifiedShopModel`. | Seeded roulette, bounded bay/transport neighborhoods, advisory wall/evaluation budget. No H4 binding and no physical-receipt optimality claim. | Aggregate equal-domain competitor after real-search and budget checks. |
| **CP-SAT oracles** | Aggregate `unified_coord_mode="multistep_cpsat"` uses [`solve_multistep_cpsat`](../../../amr_sched/algorithms/unified_opt_kernel.py), with deterministic-time or wall-time modes and independent evaluation of decoded decisions. The separate [`exact_fixed_layout_cpsat.py`](../../../amr_sched/unified_runtime/exact_fixed_layout_cpsat.py) solves integer-clock guarded A0 calendars and replays raw trajectories. | Multistep CP-SAT is a finite-horizon encoding of the restricted shop model; missing OR-Tools or no solution falls back to the incumbent. Fixed-layout CP-SAT is limited to its explicit paths, slot grammar, one-second clock, and authority scope. `OPTIMAL` never escapes the encoded model/status. | Restricted-domain comparators/oracles only; never mix objectives or certificates with H4, EXEC-ADG, or each other. |
| **Historical delivery path** | `Physical9PartConfig.physical_policy="off"`; ordinary `RFMarsEngine` DETA/rolling dispatch without C1 unified coordination. | Real simulated transport, but no enforced C1 common policy frontier or H7/UOK trace. `off` must not be relabeled `strong_decoupled`. | Compatibility reference only unless D0 explicitly asks a historical-on/off question. |
| **L1/L3/V4 and production controls** | [`V400Flags`](../../../amr_sched/algorithms/v400_control.py), [`ResolvedV400Config`](../../../amr_sched/unified_runtime/v400_config.py), and the five-domain adapters listed in G0. Defaults and eligibility guards remain authoritative. | Congestion prices, CONWIP, charging, service, inventory, and process timing can change both exogenous exposure and decisions. | Freeze and record for D0; do not silently enable as part of a “joint” policy. |

**Production permission:** selecting `M2-Ext-Unified`, any `uok_*` mode, or an H4 policy is a simulation configuration choice. It does not bypass scenario guards, timing calibration, safety review, field evidence, or the default `physical_policy="off"`, and it never authorizes physical actuation.

## Paper-derived adapters and search gates

| Adapter | Actual reusable implementation and domain | Smoke gate versus real-search requirement |
|---|---|---|
| **He et al., DOI `10.20965/jaciii.2022.p0974`** | [`solve_he2022_ma`](../../../amr_sched/algorithms/external_jmulti_baselines.py): tri-string memetic operators decoded to `DecisionVector` and scored by `UnifiedShopModel`; explicit population, crossover/mutation, deterministic evaluation budget, and anytime trace. | Existing tests check binding, legality, repeatability, and search behavior. A real D0/aggregate arm must additionally log actual evaluations/improvements, population and budget, exceptions, and non-warm-start search on every scale; a tiny passing fixture is not a matched performance result. This is not the paper simulator. |
| **Ren et al., DOI `10.1080/00207543.2021.1968526`** | [`solve_ren2022_gpso`](../../../amr_sched/algorithms/external_jmulti_baselines.py): priority/resource particles, seed/Pareto-based initial resources, velocity/position updates, and the same unified decoder/evaluator. | Same real-search gate as He; report particle iterations and accepted moves rather than treating invocation or `FEASIBLE` as evidence of improvement. This is paper-derived, not an independent reproduction. |
| **Berndt et al., fixed path, DOI `10.1109/TRO.2023.3344051`** | [`berndt2024_rhc_sadg.py`](../../../amr_sched/algorithms/berndt2024_rhc_sadg.py): MAPF compilation to node-occupancy SADG, SHC/RHC switching, finite-horizon extraction, HiGHS/CP-SAT selection, and [`simulate_adg_execution`](../../../amr_sched/algorithms/berndt2024_rhc_sadg.py). | Existing two-robot and delayed-execution tests exercise real MILP calls, but D0 eligibility needs non-smoke scales/seeds, explicit backend status, solve counts, time limits, switching/horizon outcomes, and delay-tape hashes. This track optimizes switching for supplied fixed paths; it does not generate H4 routes or share J-MULTI objectives. |

The H1/H2 runner correctly keeps `jmulti` and `exec_adg` objectives, pairing, rankings, and Holm families separate. Preserve that boundary. He/Ren are candidates for aggregate comparisons only unless a new, separately reviewed physical action bridge is implemented.

## Trace, latency, and audit contracts

### Aggregate and historical interfaces

- Build matched inputs with [`materialize_tape`](../../../tools/benchmark_stage_e_confirmatory.py), retain scenario/asset digests, and evaluate with [`GlobalObjectiveEvaluator`](../../../amr_sched/unified_runtime/objective_contract.py). Local surrogate costs remain diagnostics.
- [`RunConfig`](../../../amr_sched/rf_mars/simulator.py) supplies `fleet_size`, `horizon_s`, `seed`, and `record_trace`; [`RFMarsEngine`](../../../amr_sched/unified_runtime/rf_mars_engine.py) exposes event/occupancy records and unified/UOK telemetry. An empty telemetry table is unavailable evidence, not a zero.
- H1/H2 [`decision_latency_mode`](../../../tools/benchmark_stage_h1h2_dynamic_ttq.py) supports `zero`, `fixed_s`, and `measured_wall` on the aggregate track. Delayed plans have revision-guarded stale/no-op/horizon-censor outcomes. Exact-repair solve latency and end-to-end decision-span latency are different fields; neither is a hard real-time guarantee.

### H4 physical and common-frontier interfaces

- [`Physical9PartConfig`](../../../amr_sched/unified_runtime/physical_9part_runtime.py) supports `off`, `strong_decoupled`, `h7_m0_bnb`, and `uok_rh`. C1 currently requires `single_part` plus `nested_blocks`; H4 enables strict WMS and R3 charging explicitly.
- [`PhysicalPolicyBridge`](../../../amr_sched/unified_runtime/physical_policy.py) records the common C0 projection, actual dispatch frontier, BMF score inputs, proposed/committed/failed/unattempted pairs, H7 repair, UOK acceptance, and physical receipts. It rejects invented non-frontier pairs. The [`common-frontier tests`](../../../Tests/test_stage_h4_common_frontier.py) are the executable contract.
- [`Physical9PartReport`](../../../amr_sched/unified_runtime/physical_9part_runtime.py) joins expected, released, AGV-verified, WMS/genealogy, and completed scopes. [`delivery_kpis.py`](../../../amr_sched/unified_runtime/delivery_kpis.py) separates release-cohort visibility, pending outcomes, and closed-scope makespan; unfinished work must not be scored as complete.
- [`R3Runtime`](../../../amr_sched/unified_runtime/r3_runtime.py) with `h4_energy_audit=True` records raw pre-clamp minima. Charging or SoC clamping cannot erase a reserve breach. H3 uses committed half-open occupancy intervals, not sampled activity.
- C2’s default full output is the raw decision/receipt audit; `--summary` intentionally omits those traces. C2 is one fixed transport-identifiability case, not a policy ranking. Its three arms use zero simulated latency; H7/UOK use deterministic evaluation budgets, and UOK’s configured wall budget is inactive.

### Aggregate is not physical

`UnifiedShopModel` evaluates projected bay queues, carrier sequences, joins, inventory, and corridor resources. H4 executes serialized nine-part operations through RF-MARS and validates actual pickup/delivery receipts. H3 adds high-concurrency transport and charging stress. EXEC-ADG executes supplied fixed paths with exogenous delay multipliers. These domains may share code patterns, but not objective values, feasibility certificates, optimality claims, seed families, or rankings.

## D0 reuse assessment and required fixes

### What can be reused

1. **Execution:** `run_9part_physical_simulation`, its scenario loader, strict WMS, raw-energy audit, and delivery KPIs; C1 if the chosen two policies are among its three coordinated bindings.
2. **Paired infrastructure:** H1/H2 tape/digest, common evaluator, paired-seed accounting, source hashes, failure-retaining ledger, and latency instrumentation as patterns—not old outputs or seed plans.
3. **Traffic stress:** H3’s deterministic `BackgroundMove` injection and occupancy observer as implementation patterns. H3’s stress switch is not a low/medium/high factorial definition.
4. **Search evidence:** H7/UOK evaluation and gate telemetry, He/Ren anytime traces, Berndt solve traces, and CP-SAT status/fallback fields.
5. **Assets:** only the verified frozen scenario bundles, loaded read-only. D0 must not edit benchmark assets or use H4 analytical ceilings as physical acceptance.

### Blocking fixes before the requested grid

For **20/50/100 tasks × 2/4/6 AGVs × low/medium/high traffic × two policies × ten paired seeds**, freeze all of the following:

1. **Define “task.”** H4 workload is wagon-based with nine-part BOM and multiple transport legs; H3 workload is also wagon-based, while EXEC-ADG scales fixed-path agents. Specify whether D0 tasks mean wagons, process jobs, or transport legs and provide a deterministic generator for each scale. Do not silently equate these units.
2. **Make seeds exogenous.** H4 `_physical_workload` fixes release generation independently of `Physical9PartConfig.seed`; the driver supplies an empty engine workload and owns fixed process durations/background moves. The config seed can still affect dispatch tie-breaking and UOK search. Therefore the declared H4 seeds are not ten exogenous workload replicates. Generate releases, process outcomes, delays/rework where applicable, and background traffic from a D0-owned local seed stream; hash the complete tape and reuse it verbatim across both policies.
3. **Define traffic levels.** Specify background task counts/rates, OD pairs, release times, durations, and any closure/delay distributions for low/medium/high. Keep `traffic_planner_mode`, native conflict mode, and route alternatives fixed across arms; those are controls, not traffic severity.
4. **Name the two policies.** For strongest sequential versus joint, select eligible implementations using a separate frozen development gate; do not infer “strongest” from earlier reports. If the research question instead uses historical delivery, declare `off` explicitly and do not call it strong-decoupled. Keep all non-treatment flags, fleet mix, bays, calendars, charger/WMS settings, and budgets identical.
5. **Prove scale feasibility and censoring rules.** Freeze a capability-feasible fleet mix for 2/4/6 AGVs, parking/berth assumptions, horizon/warm-up, release cohort, follow-up, and unfinished-work accounting. Infeasible or open runs remain explicit outcomes; never drop them or compare only completed subsets.
6. **Require real search.** Reject unavailable backends, warm-start-only arms, silent incumbent fallback, empty search where decisions are eligible, non-finite traces, and incomplete receipts. Record evaluations, stop/gate reasons, action changes, solver status, wall time, and injected latency separately.
7. **Pre-register evidence and analysis.** Use new development seed IDs, a canonical config/asset/source manifest, ten paired tapes per cell, failure retention, raw energy and occupancy audits, and one declared primary endpoint. Treat each `(scale, fleet, traffic, seed)` pair as the pairing unit; do not claim independent confirmation by pooling repeated IDs across scales. Keep holdout assets/seeds and physical actuation out of scope.

The H4 full driver’s fixed 20/40/60/100-fleet Pareto design and three declared config seeds are therefore **not** a D0 substitute. C2’s fixed single-wagon case is a mechanism audit, not the requested grid. No D0 experiment should start until items 1–7 have executable guards.

### Current smoke configurations inspected

These are interface limits, not imported or new performance claims:

- **C2:** fixed single-wagon, four-agent/five-job constrained frontier; `strong_decoupled`, `h7_m0_bnb`, and `uok_rh`; zero simulated latency. H7 uses deterministic `max_evals=256`, `max_seq_k=8`; UOK consumes that solve and additionally uses deterministic `max_evals=256`, four search/four validation scenarios, validation gating, Hall pricing, and no bay guidance. Its 100 ms wall setting is inactive.
- **H3 `--smoke`:** 100 agents; H3-A compares H7 and strong-decoupled on one seed with a shortened steady-state window; H3-B and H3-C are separate strong-decoupled background/charging stress cases. It is not a two-policy comparison in every regime.
- **H4 `--smoke`:** one H7 case and one historical-`off` case on fixed nine-part workloads, with analytical resource bounds and raw receipt/energy checks. Its smoke/full workload seed is independent of the run-config seed as described above.

## Planned literature register

The following are **registration entries only**. No implementation, smoke result, performance claim, or paper-specific mechanism beyond the supplied identifier is asserted. Source review must precede adapter design.

| Future entry | DOI | Planned status and required comparison boundary |
|---|---|---|
| Li — SPGA | `10.1016/j.cor.2026.107524` | Planned adapter; verify chromosome/action semantics, constraints, budgets, and whether it belongs to aggregate, H4, or a separate track. |
| Lu | `10.1016/j.cie.2025.111361` | Planned only; method name and operators remain unregistered until the paper is reviewed. |
| Chen | `10.1016/j.swevo.2024.101658` | Planned only; no mechanism or performance inference from venue or metadata. |
| Zhou | `10.1016/j.engappai.2026.114381` | Planned only; requires source-derived action and feasibility contracts before coding. |
| Strongest sequential vs strongest joint | Selection not yet made | Planned matched comparison after common-domain, real-search, budget, latency, and raw-audit gates. “Strongest” must be selected under a frozen development rule, never retroactively from a holdout or prior-stage claim. |

## Next-batch interfaces

- Inspect/execute C2: `python -B tools/check_stage_h4_policy_execution.py --summary`; use no `--summary` only when full raw traces are required.
- H3 smoke: `python -B tools/benchmark_stage_h3_100agv_concurrency.py --smoke --workers 1 --out-json <external-temp>/h3.json`.
- H4 smoke: `python -B tools/benchmark_stage_h4_9part_pareto.py --smoke --workers 1 --out-json <external-temp>/h4.json`.
- Aggregate/fixed-path smoke: `python -B tools/benchmark_stage_h1h2_dynamic_ttq.py --suite all --smoke --workers 1 --out-json <external-temp>/h1h2.json`.
- Asset gate: `python -B tools/verify_benchmark_assets.py --strict`.
- Relevant executable contracts: [`H1/H2 smoke`](../../../Tests/test_stage_h1h2_benchmark_smoke.py), [`external adapters`](../../../Tests/test_stage_h2_external_jmulti_baselines.py), [`Berndt`](../../../Tests/test_stage_h2_berndt2024_rhc_sadg.py), [`H3`](../../../Tests/test_stage_h3_100agv_concurrency.py), [`H4 policy`](../../../Tests/test_stage_h4_policy.py), [`H4 execution/C2`](../../../Tests/test_stage_h4_policy_execution.py), [`delivery KPIs`](../../../Tests/test_stage_h_delivery_kpis.py), and [`five-domain restart`](../../../Tests/test_phase2_w1_security_hil.py).

Run Python tests in both normal and `-O` modes with `-B -m pytest -q -p no:cacheprovider --capture=sys --tb=short`. Keep output in a `TemporaryDirectory` outside the checkout. There is intentionally no D0 command until the blocking protocol and implementation guards above are delivered.
