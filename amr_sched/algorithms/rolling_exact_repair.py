"""Deterministic local-horizon exact/bounded repair and external literature competitors.

All optimizers share the exact same frozen decision universe ``universe_jobs``,
causal ``wagon_dags``, route-relative ``pair_intervals``, admissibility, frozen
reference displacement guard, ``evaluate_dag_batch_objective``, and unified
pre-charged ``EvalBudget`` accounting (objective + lower-bound evaluations):

1. ``run_m0_bnb_repair`` (M0_BnB / M0_BnB_swap): starts from frozen ``M_0`` + EDD
   (zero ``action_saving_s`` distortion) and runs admissible-LB B&B sequencing
   (plus optional conditional kitting swaps in ``M0_BnB_swap``).
2. ``run_camv_bounded_repair`` (CAMV-RH): event-triggered kitting/unselected swaps +
   carrier 2-swaps + admissible-LB B&B sequencer under unified ``EvalBudget``.
3. ``run_ils_rh_competitor`` (B_ils_rh): rolling-horizon Iterated Local Search adapted
   from EJOR 2026 IS3AP LP-ILS / dynamic memetic local search under unified ``EvalBudget``.
4. ``run_cpsat_rh_competitor`` (B_cpsat_rh): rolling-horizon exact CP-SAT disjunctive
   shared-resource sequencer supporting both wall-clock and deterministic-time budgets.
"""
from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from time import perf_counter_ns
from typing import Any, Mapping, Sequence

from .action_marginal_value import (
    ActionMarginalConfig,
    WagonResidualDag,
    evaluate_dag_batch_objective,
    evaluate_wagon_dag_completion,
)

Pair = tuple[int, int]


@dataclass
class EvalBudget:
    """Unified pre-charged evaluation budget shared across all search/swap/LB stages."""

    max_evals: int = 256
    n_objective: int = 0
    n_lower_bound: int = 0
    n_nodes: int = 0
    n_swap_attempts: int = 0
    exhausted: bool = False

    @property
    def used(self) -> int:
        return self.n_objective + self.n_lower_bound

    def reserve_objective(self) -> bool:
        if self.used >= self.max_evals:
            self.exhausted = True
            return False
        self.n_objective += 1
        return True

    def reserve_lower_bound(self) -> bool:
        if self.used >= self.max_evals:
            self.exhausted = True
            return False
        self.n_lower_bound += 1
        return True


@dataclass(frozen=True)
class RepairOutcome:
    pairs: tuple[Pair, ...]
    triggered: bool
    improved: bool
    optimality_proven: bool
    nodes_expanded: int
    budget_exhausted: bool
    incumbent_gap: float
    f_before: float
    f_after: float
    solve_ms: float
    kitting_swaps: int = 0
    carrier_swaps: int = 0
    solver_name: str = 'camv_rh'
    sequencing_optimality_proven: bool = False
    joint_optimality_proven: bool = False
    n_objective: int = 0
    n_lower_bound: int = 0
    n_swap_attempts: int = 0
    evals_used: int = 0
    eval_budget: int = 0


def should_trigger_repair(
    pairs: Sequence[Pair],
    *,
    universe_jobs: Sequence[int],
    job_meta: Mapping[int, Mapping[str, Any]],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    selection_competition: bool,
    slack_threshold_s: float = 900.0,
) -> tuple[bool, str]:
    """Event trigger chi_t in {0, 1} activating local repair only on coupled batches."""
    if selection_competition:
        counts: dict[Any, int] = {}
        for jid in universe_jobs:
            wid = job_meta[jid].get('wagon_id')
            if wid is not None:
                counts[wid] = counts.get(wid, 0) + 1
        if any(count >= 2 for count in counts.values()):
            return True, 'kitting_competition'
    if len(pairs) >= 2:
        resources: set[str] = set()
        for pair in pairs:
            current = {key for key, _, _ in pair_intervals.get(pair, ())}
            if resources & current:
                return True, 'resource_contention'
            resources.update(current)
        if any(float(job_meta[jid].get('slack_s', float('inf'))) < slack_threshold_s for _, jid in pairs):
            return True, 'tight_slack_batch'
    return False, 'none'


def _empty_travel(edges: Mapping[Pair, Any], pair: Pair) -> float:
    edge = edges[pair]
    if isinstance(edge, Mapping):
        return float(edge.get('empty_travel_s', 0.0))
    return float(getattr(edge, 'empty_travel_s', 0.0))


def _edge_dict(edges: Mapping[Pair, Any] | Sequence[Any]) -> dict[Pair, Any]:
    if isinstance(edges, Mapping):
        return dict(edges)
    return {(int(e.agent_id), int(e.job_id)): e for e in edges}


def _make_feasibility_checker(
    incumbent: tuple[Pair, ...],
    reference: tuple[Pair, ...],
    edge_map: Mapping[Pair, Any],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    disp_total_s: float,
    disp_trip_s: float,
):
    target_k = len(incumbent)
    d0 = sum(_empty_travel(edge_map, pair) for pair in reference if pair in edge_map)
    min_empty: dict[int, float] = {}
    for (_, jid), edge in edge_map.items():
        val = float(edge.get('empty_travel_s', 0.0)) if isinstance(edge, Mapping) else float(getattr(edge, 'empty_travel_s', 0.0))
        prev = min_empty.get(jid)
        if prev is None or val < prev:
            min_empty[jid] = val
    ref_empty_by_job = {jid: _empty_travel(edge_map, pair) for pair in reference if pair in edge_map for _, jid in (pair,)}
    for jid in universe_jobs:
        min_empty.setdefault(jid, float('inf'))

    def is_feasible(candidate: Sequence[Pair]) -> bool:
        if len(candidate) != target_k:
            return False
        agents: set[int] = set()
        jobs: set[int] = set()
        total_empty = 0.0
        for pair in candidate:
            if pair not in edge_map:
                return False
            aid, jid = pair
            if aid in agents or jid in jobs:
                return False
            agents.add(aid)
            jobs.add(jid)
            emp = _empty_travel(edge_map, pair)
            trip_base = max(min_empty.get(jid, float('inf')), ref_empty_by_job.get(jid, 0.0))
            if emp > trip_base + disp_trip_s + 1e-9:
                return False
            total_empty += emp
        if not mandatory_jobs.issubset(jobs):
            return False
        return total_empty <= d0 + disp_total_s + 1e-9

    return is_feasible


def _optimistic_lower_bound(
    prefix_pairs: Sequence[Pair],
    prefix_ready: Mapping[str, float],
    prefix_deliveries: Mapping[int, float],
    prefix_reg_cost: float,
    remaining_pairs: Sequence[Pair],
    fixed_tail_pairs: Sequence[Pair],
    *,
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    now_s: float,
    eff_defer: float,
    cfg: ActionMarginalConfig,
) -> float:
    """Mathematically admissible lower bound relaxing mutual contention among ``remaining_pairs``."""
    job_delivery = dict(prefix_deliveries)
    reg_cost = prefix_reg_cost
    selected = {jid for _, jid in prefix_pairs}

    for pair in remaining_pairs:
        _, jid = pair
        intervals = pair_intervals.get(pair, ())
        delay = 0.0
        for key, enter, _ in intervals:
            d = prefix_ready.get(key, now_s) - now_s - enter
            if d > delay:
                delay = d
        sc = float(self_costs[pair])
        job_delivery[jid] = now_s + delay + sc
        reg_cost += cfg.delay_weight * delay + cfg.self_cost_weight * sc
        selected.add(jid)

    for pair in fixed_tail_pairs:
        _, jid = pair
        intervals = pair_intervals.get(pair, ())
        delay = 0.0
        for key, enter, _ in intervals:
            d = prefix_ready.get(key, now_s) - now_s - enter
            if d > delay:
                delay = d
        sc = float(self_costs[pair])
        job_delivery[jid] = now_s + delay + sc
        reg_cost += cfg.delay_weight * delay + cfg.self_cost_weight * sc
        selected.add(jid)

    for jid in universe_jobs:
        if jid not in selected:
            job_delivery[jid] = now_s + eff_defer + float(job_meta[jid].get('min_self_cost_s', 0.0))
            reg_cost += cfg.delay_weight * eff_defer

    deliveries: dict[int, dict[str, float]] = {}
    for jid in universe_jobs:
        meta = job_meta[jid]
        if meta.get('kind') == 'asrs_replenish' or meta.get('is_asrs_replenish', False):
            continue
        wid = int(meta['wagon_id'])
        stage = str(meta['stage_key'])
        target = deliveries.setdefault(wid, {})
        val = job_delivery[jid]
        if val > target.get(stage, float('-inf')):
            target[stage] = val

    total = 0.0
    for wid in sorted(wagon_dags):
        dag = wagon_dags[wid]
        completion = evaluate_wagon_dag_completion(dag, deliveries.get(wid, {}), now_s)
        weight = max(1.0, float(dag.tardiness_weight))
        tard = max(0.0, completion - dag.due_s)
        pre_tard = max(0.0, min(completion, dag.due_s) - now_s)
        total += weight * tard + cfg.dag_slack_weight * weight * dag.ref_urgency * pre_tard

    for jid in universe_jobs:
        meta = job_meta[jid]
        if meta.get('kind') == 'asrs_replenish' or meta.get('is_asrs_replenish', False):
            total += (
                cfg.beta_asrs
                * max(1.0, float(meta.get('weight', 1.0)))
                * float(meta.get('held_urgency', 0.0))
                * max(0.0, job_delivery[jid] - now_s)
            )
    return total + reg_cost


def _advance_prefix(
    prefix_ready: Mapping[str, float],
    pair: Pair,
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    now_s: float,
    cfg: ActionMarginalConfig,
) -> tuple[dict[str, float], float, float]:
    intervals = pair_intervals.get(pair, ())
    delay = 0.0
    for key, enter, _ in intervals:
        d = prefix_ready.get(key, now_s) - now_s - enter
        if d > delay:
            delay = d
    next_ready = dict(prefix_ready)
    for key, _, leave in intervals:
        end = now_s + delay + leave
        if end > next_ready.get(key, now_s):
            next_ready[key] = end
    sc = float(self_costs[pair])
    return next_ready, now_s + delay + sc, cfg.delay_weight * delay + cfg.self_cost_weight * sc


def _bnb_sequence_tier(
    fixed_before: tuple[Pair, ...],
    tier_items: tuple[Pair, ...],
    fixed_after: tuple[Pair, ...],
    *,
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    now_s: float,
    eff_defer: float,
    cfg: ActionMarginalConfig,
    budget: EvalBudget,
    incumbent_order: tuple[Pair, ...],
    incumbent_f: float,
) -> tuple[tuple[Pair, ...], float, bool, float]:
    """Best-first admissible-LB Branch-and-Bound over permutations of ``tier_items`` under ``budget``."""
    m = len(tier_items)
    if m <= 1:
        return incumbent_order, incumbent_f, True, 0.0

    base_ready: dict[str, float] = {}
    base_deliv: dict[int, float] = {}
    base_reg = 0.0
    for pair in fixed_before:
        base_ready, tau, reg = _advance_prefix(base_ready, pair, self_costs, pair_intervals, now_s, cfg)
        base_deliv[pair[1]] = tau
        base_reg += reg

    best_tier = incumbent_order
    best_f = incumbent_f
    tie_counter = 0

    if not budget.reserve_lower_bound():
        return best_tier, best_f, False, 0.0
    root_lb = _optimistic_lower_bound(
        fixed_before, base_ready, base_deliv, base_reg, tier_items, fixed_after,
        job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
        pair_intervals=pair_intervals, universe_jobs=universe_jobs,
        now_s=now_s, eff_defer=eff_defer, cfg=cfg,
    )
    if root_lb >= best_f - 1e-9:
        budget.n_nodes += 1
        return best_tier, best_f, True, 0.0

    heap: list[tuple[float, int, int, tuple[int, ...], dict[str, float], dict[int, float], float]] = [
        (root_lb, 0, 0, (), base_ready, base_deliv, base_reg)
    ]

    while heap:
        lb, _, _, chosen_idx, r_map, d_map, reg_c = heappop(heap)
        if lb >= best_f - 1e-9:
            heap.clear()
            break
        if budget.exhausted or budget.used >= budget.max_evals:
            budget.exhausted = True
            heappush(heap, (lb, -len(chosen_idx), tie_counter, chosen_idx, r_map, d_map, reg_c))
            break
        budget.n_nodes += 1
        used = set(chosen_idx)
        depth = len(chosen_idx)
        if depth == m:
            if not budget.reserve_objective():
                heappush(heap, (lb, -depth, tie_counter, chosen_idx, r_map, d_map, reg_c))
                break
            tier_seq = tuple(tier_items[i] for i in chosen_idx)
            full_seq = fixed_before + tier_seq + fixed_after
            val = evaluate_dag_batch_objective(
                full_seq, job_meta=job_meta, wagon_dags=wagon_dags,
                self_costs=self_costs, pair_intervals=pair_intervals,
                universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
            )
            if val < best_f - 1e-9:
                best_f = val
                best_tier = tier_seq
            continue

        aborted = False
        for i in range(m):
            if i in used:
                continue
            pair = tier_items[i]
            next_ready, tau, reg_step = _advance_prefix(r_map, pair, self_costs, pair_intervals, now_s, cfg)
            next_deliv = dict(d_map)
            next_deliv[pair[1]] = tau
            next_reg = reg_c + reg_step
            next_chosen = chosen_idx + (i,)
            if len(next_chosen) == m:
                if not budget.reserve_objective():
                    aborted = True
                    break
                tier_seq = tuple(tier_items[k] for k in next_chosen)
                full_seq = fixed_before + tier_seq + fixed_after
                val = evaluate_dag_batch_objective(
                    full_seq, job_meta=job_meta, wagon_dags=wagon_dags,
                    self_costs=self_costs, pair_intervals=pair_intervals,
                    universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
                )
                if val < best_f - 1e-9:
                    best_f = val
                    best_tier = tier_seq
                continue
            if not budget.reserve_lower_bound():
                aborted = True
                break
            rem = tuple(tier_items[k] for k in range(m) if k not in used and k != i)
            prefix_all = fixed_before + tuple(tier_items[k] for k in next_chosen)
            child_lb = _optimistic_lower_bound(
                prefix_all, next_ready, next_deliv, next_reg, rem, fixed_after,
                job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
                pair_intervals=pair_intervals, universe_jobs=universe_jobs,
                now_s=now_s, eff_defer=eff_defer, cfg=cfg,
            )
            if child_lb < best_f - 1e-9:
                tie_counter += 1
                heappush(heap, (child_lb, -len(next_chosen), tie_counter, next_chosen, next_ready, next_deliv, next_reg))
        if aborted:
            # Push the uncompleted parent back with its valid admissible LB so gap stays conservative!
            heappush(heap, (lb, -depth, tie_counter, chosen_idx, r_map, d_map, reg_c))
            break

    if budget.exhausted and heap:
        best_open_lb = heap[0][0]
        return best_tier, best_f, False, max(0.0, best_f - best_open_lb)
    if budget.exhausted:
        return best_tier, best_f, False, 0.0
    return best_tier, best_f, True, 0.0


def _try_selection_swaps(
    best: tuple[Pair, ...],
    best_f: float,
    *,
    edge_map: Mapping[Pair, Any],
    is_feasible,
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    now_s: float,
    eff_defer: float,
    cfg: ActionMarginalConfig,
    budget: EvalBudget,
    kitting_only: bool = False,
) -> tuple[tuple[Pair, ...], float, int]:
    """Bounded pre-charged 1-swaps replacing non-mandatory selected jobs with unselected jobs."""
    swaps = 0
    wagons: dict[int, list[int]] = {}
    for jid in universe_jobs:
        wid = job_meta[jid].get('wagon_id')
        if wid is not None:
            wagons.setdefault(int(wid), []).append(jid)
    kitting_jobs = {jid for jids in wagons.values() if len(jids) >= 2 for jid in jids}
    candidate_pool = sorted(kitting_jobs) if kitting_only else [
        *sorted(kitting_jobs),
        *[j for j in universe_jobs if j not in kitting_jobs],
    ]
    if not candidate_pool:
        return best, best_f, 0

    all_agents = sorted({a for a, _ in edge_map})
    improved_round = True
    while improved_round and not budget.exhausted:
        improved_round = False
        selected_jobs = {j for _, j in best}
        used_agents = {a for a, _ in best}
        free_agents = [a for a in all_agents if a not in used_agents]
        best_cand = None
        best_cand_f = best_f
        for new_jid in candidate_pool:
            if new_jid in selected_jobs or budget.exhausted:
                continue
            new_wid = job_meta[new_jid].get('wagon_id')
            for idx, (old_aid, old_jid) in enumerate(best):
                if old_jid in mandatory_jobs or budget.exhausted:
                    continue
                if kitting_only and job_meta[old_jid].get('wagon_id') == new_wid:
                    continue
                for aid in (old_aid, *free_agents):
                    if (aid, new_jid) not in edge_map:
                        continue
                    cand = list(best)
                    cand[idx] = (aid, new_jid)
                    cand_t = tuple(cand)
                    if not is_feasible(cand_t):
                        continue
                    budget.n_swap_attempts += 1
                    if not budget.reserve_objective():
                        break
                    val = evaluate_dag_batch_objective(
                        cand_t, job_meta=job_meta, wagon_dags=wagon_dags,
                        self_costs=self_costs, pair_intervals=pair_intervals,
                        universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
                    )
                    if val < best_cand_f - 1e-9:
                        best_cand_f = val
                        best_cand = cand_t
        if best_cand is not None:
            best = best_cand
            best_f = best_cand_f
            swaps += 1
            improved_round = True
    return best, best_f, swaps


def _try_carrier_2swaps(
    best: tuple[Pair, ...],
    best_f: float,
    *,
    edge_map: Mapping[Pair, Any],
    is_feasible,
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    now_s: float,
    eff_defer: float,
    cfg: ActionMarginalConfig,
    budget: EvalBudget,
) -> tuple[tuple[Pair, ...], float, int]:
    """1-pass pre-charged improving carrier 2-swaps preserving job order & feasibility."""
    swaps = 0
    n = len(best)
    for i in range(n):
        if budget.exhausted:
            break
        for j in range(i + 1, n):
            if budget.exhausted:
                break
            ai, ji = best[i]
            aj, jj = best[j]
            if (aj, ji) not in edge_map or (ai, jj) not in edge_map:
                continue
            cand = list(best)
            cand[i] = (aj, ji)
            cand[j] = (ai, jj)
            cand_t = tuple(cand)
            if not is_feasible(cand_t):
                continue
            budget.n_swap_attempts += 1
            if not budget.reserve_objective():
                break
            val = evaluate_dag_batch_objective(
                cand_t, job_meta=job_meta, wagon_dags=wagon_dags,
                self_costs=self_costs, pair_intervals=pair_intervals,
                universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
            )
            if val < best_f - 1e-9:
                best = cand_t
                best_f = val
                swaps += 1
    return best, best_f, swaps


def run_m0_bnb_repair(
    reference_pairs: Sequence[Pair],
    edges: Mapping[Pair, Any] | Sequence[Any],
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    now_s: float,
    *,
    allow_kitting_swaps: bool = False,
    disp_total_s: float = 180.0,
    disp_trip_s: float = 90.0,
    max_seq_k: int = 8,
    max_evals: int = 256,
    defer_s: float | None = None,
    cfg: ActionMarginalConfig = ActionMarginalConfig(),
    selection_competition: bool = False,
    force_trigger: bool = False,
) -> RepairOutcome:
    """M0-anchored admissible-LB B&B repair (M0_BnB sequencing-only or M0_BnB_swap with kitting swaps)."""
    started_ns = perf_counter_ns()
    solver_name = 'm0_bnb_swap' if allow_kitting_swaps else 'm0_bnb'
    start_seq = tuple(reference_pairs)
    edge_map = _edge_dict(edges)
    eff_defer = cfg.defer_penalty_s if defer_s is None else float(defer_s)
    budget = EvalBudget(max_evals=max(0, int(max_evals)))

    triggered, _ = should_trigger_repair(
        start_seq, universe_jobs=universe_jobs, job_meta=job_meta,
        pair_intervals=pair_intervals, selection_competition=selection_competition,
    )
    if force_trigger:
        triggered = True
    if not triggered or not start_seq:
        return RepairOutcome(
            pairs=start_seq, triggered=triggered, improved=False,
            optimality_proven=False, nodes_expanded=0, budget_exhausted=False,
            incumbent_gap=0.0, f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6,
            solver_name=solver_name, sequencing_optimality_proven=False,
            joint_optimality_proven=False, eval_budget=budget.max_evals,
        )

    if not budget.reserve_objective():
        return RepairOutcome(
            pairs=start_seq, triggered=True, improved=False,
            optimality_proven=False, nodes_expanded=0, budget_exhausted=True,
            incumbent_gap=0.0, f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6,
            solver_name=solver_name, sequencing_optimality_proven=False,
            joint_optimality_proven=False, eval_budget=budget.max_evals,
        )

    f_before = evaluate_dag_batch_objective(
        start_seq, job_meta=job_meta, wagon_dags=wagon_dags,
        self_costs=self_costs, pair_intervals=pair_intervals,
        universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
    )
    best = start_seq
    best_f = f_before
    kitting_swaps = 0

    if allow_kitting_swaps and selection_competition and not budget.exhausted:
        is_feasible = _make_feasibility_checker(
            start_seq, start_seq, edge_map, universe_jobs, mandatory_jobs, disp_total_s, disp_trip_s,
        )
        best, best_f, kitting_swaps = _try_selection_swaps(
            best, best_f, edge_map=edge_map, is_feasible=is_feasible,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            mandatory_jobs=mandatory_jobs, now_s=now_s, eff_defer=eff_defer,
            cfg=cfg, budget=budget, kitting_only=False,
        )

    head, tail = best[:max_seq_k], best[max_seq_k:]
    seq_proven = len(best) <= max_seq_k
    max_gap = 0.0
    if len(head) > 1 and not budget.exhausted:
        new_head, best_f, proven, gap = _bnb_sequence_tier(
            (), head, tail,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            now_s=now_s, eff_defer=eff_defer, cfg=cfg, budget=budget,
            incumbent_order=head, incumbent_f=best_f,
        )
        best = new_head + tail
        seq_proven = seq_proven and proven
        max_gap = gap
    elif len(head) > 1:
        seq_proven = False

    if best_f > f_before - 1e-9:
        best = start_seq
        best_f = f_before

    return RepairOutcome(
        pairs=best,
        triggered=True,
        improved=(best_f < f_before - 1e-9),
        optimality_proven=seq_proven and not budget.exhausted,
        nodes_expanded=budget.n_nodes,
        budget_exhausted=budget.exhausted,
        incumbent_gap=round(max_gap, 6),
        f_before=f_before,
        f_after=best_f,
        solve_ms=(perf_counter_ns() - started_ns) / 1e6,
        kitting_swaps=kitting_swaps,
        carrier_swaps=0,
        solver_name=solver_name,
        sequencing_optimality_proven=seq_proven and not budget.exhausted,
        joint_optimality_proven=False,
        n_objective=budget.n_objective,
        n_lower_bound=budget.n_lower_bound,
        n_swap_attempts=budget.n_swap_attempts,
        evals_used=budget.used,
        eval_budget=budget.max_evals,
    )


def run_camv_bounded_repair(
    incumbent_pairs: Sequence[Pair],
    reference_pairs: Sequence[Pair],
    edges: Mapping[Pair, Any] | Sequence[Any],
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    now_s: float,
    *,
    aged_threshold_s: float = 420.0,
    disp_total_s: float = 180.0,
    disp_trip_s: float = 90.0,
    max_seq_k: int = 8,
    max_nodes: int = 512,
    max_evals: int | None = None,
    defer_s: float | None = None,
    cfg: ActionMarginalConfig = ActionMarginalConfig(),
    selection_competition: bool = False,
    force_trigger: bool = False,
) -> RepairOutcome:
    """CAMV-RH event-triggered kitting/selection swap + carrier 2-swap + admissible-LB B&B under unified EvalBudget."""
    started_ns = perf_counter_ns()
    incumbent = tuple(incumbent_pairs)
    reference = tuple(reference_pairs)
    edge_map = _edge_dict(edges)
    eff_defer = cfg.defer_penalty_s if defer_s is None else float(defer_s)
    eff_budget = max(0, int(max_nodes if max_evals is None else max_evals))
    budget = EvalBudget(max_evals=eff_budget)

    triggered, _ = should_trigger_repair(
        incumbent, universe_jobs=universe_jobs, job_meta=job_meta,
        pair_intervals=pair_intervals, selection_competition=selection_competition,
    )
    if force_trigger:
        triggered = True
    if not triggered or not incumbent:
        return RepairOutcome(
            pairs=incumbent, triggered=triggered, improved=False,
            optimality_proven=False, nodes_expanded=0, budget_exhausted=False,
            incumbent_gap=0.0, f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6, solver_name='camv_rh',
            sequencing_optimality_proven=False, joint_optimality_proven=False,
            eval_budget=budget.max_evals,
        )

    if not budget.reserve_objective():
        return RepairOutcome(
            pairs=incumbent, triggered=True, improved=False,
            optimality_proven=False, nodes_expanded=0, budget_exhausted=True,
            incumbent_gap=0.0, f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6, solver_name='camv_rh',
            sequencing_optimality_proven=False, joint_optimality_proven=False,
            eval_budget=budget.max_evals,
        )

    f_before = evaluate_dag_batch_objective(
        incumbent, job_meta=job_meta, wagon_dags=wagon_dags,
        self_costs=self_costs, pair_intervals=pair_intervals,
        universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
    )
    is_feasible = _make_feasibility_checker(
        incumbent, reference, edge_map, universe_jobs, mandatory_jobs, disp_total_s, disp_trip_s,
    )
    best = incumbent
    best_f = f_before
    kitting_swaps = 0
    carrier_swaps = 0

    # Step A: non-additive kitting-pair + unselected-job closure swaps (pre-charged).
    if selection_competition and not budget.exhausted:
        best, best_f, kitting_swaps = _try_selection_swaps(
            best, best_f, edge_map=edge_map, is_feasible=is_feasible,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            mandatory_jobs=mandatory_jobs, now_s=now_s, eff_defer=eff_defer,
            cfg=cfg, budget=budget, kitting_only=False,
        )

    # Step B: pre-sequencing carrier 2-swaps (pre-charged).
    if not budget.exhausted:
        best, best_f, carrier_swaps = _try_carrier_2swaps(
            best, best_f, edge_map=edge_map, is_feasible=is_feasible,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            now_s=now_s, eff_defer=eff_defer, cfg=cfg, budget=budget,
        )

    # Step C: admissible-LB Branch-and-Bound sequencing over final matching (pre-charged).
    head, tail = best[:max_seq_k], best[max_seq_k:]
    seq_proven = len(best) <= max_seq_k
    max_gap = 0.0
    if len(head) > 1 and not budget.exhausted:
        new_head, best_f, proven, gap = _bnb_sequence_tier(
            (), head, tail,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            now_s=now_s, eff_defer=eff_defer, cfg=cfg, budget=budget,
            incumbent_order=head, incumbent_f=best_f,
        )
        best = new_head + tail
        seq_proven = seq_proven and proven
        max_gap = gap
    elif len(head) > 1:
        seq_proven = False

    # Step D: post-sequencing carrier 2-swap check (invalidates sequencing proof if matching mutates!).
    if not budget.exhausted:
        best, best_f, post_cswaps = _try_carrier_2swaps(
            best, best_f, edge_map=edge_map, is_feasible=is_feasible,
            job_meta=job_meta, wagon_dags=wagon_dags, self_costs=self_costs,
            pair_intervals=pair_intervals, universe_jobs=universe_jobs,
            now_s=now_s, eff_defer=eff_defer, cfg=cfg, budget=budget,
        )
        carrier_swaps += post_cswaps
        if post_cswaps > 0:
            seq_proven = False

    if best_f > f_before - 1e-9:
        best = incumbent
        best_f = f_before

    return RepairOutcome(
        pairs=best,
        triggered=True,
        improved=(best_f < f_before - 1e-9),
        optimality_proven=seq_proven and not budget.exhausted,
        nodes_expanded=budget.n_nodes,
        budget_exhausted=budget.exhausted,
        incumbent_gap=round(max_gap, 6),
        f_before=f_before,
        f_after=best_f,
        solve_ms=(perf_counter_ns() - started_ns) / 1e6,
        kitting_swaps=kitting_swaps,
        carrier_swaps=carrier_swaps,
        solver_name='camv_rh',
        sequencing_optimality_proven=seq_proven and not budget.exhausted,
        joint_optimality_proven=False,
        n_objective=budget.n_objective,
        n_lower_bound=budget.n_lower_bound,
        n_swap_attempts=budget.n_swap_attempts,
        evals_used=budget.used,
        eval_budget=budget.max_evals,
    )


def run_ils_rh_competitor(
    incumbent_pairs: Sequence[Pair],
    reference_pairs: Sequence[Pair],
    edges: Mapping[Pair, Any] | Sequence[Any],
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    now_s: float,
    *,
    aged_threshold_s: float = 420.0,
    disp_total_s: float = 180.0,
    disp_trip_s: float = 90.0,
    max_evals: int = 256,
    defer_s: float | None = None,
    cfg: ActionMarginalConfig = ActionMarginalConfig(),
    selection_competition: bool = False,
    force_trigger: bool = False,
) -> RepairOutcome:
    """Rolling-horizon Iterated Local Search competitor under unified pre-charged EvalBudget."""
    started_ns = perf_counter_ns()
    start_seq = tuple(reference_pairs)
    edge_map = _edge_dict(edges)
    eff_defer = cfg.defer_penalty_s if defer_s is None else float(defer_s)
    budget = EvalBudget(max_evals=max(0, int(max_evals)))

    if (len(start_seq) <= 1 and not selection_competition) or not start_seq:
        return RepairOutcome(
            pairs=start_seq, triggered=False, improved=False, optimality_proven=False,
            nodes_expanded=0, budget_exhausted=False, incumbent_gap=0.0,
            f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6, solver_name='ils_rh',
            sequencing_optimality_proven=False, joint_optimality_proven=False,
            eval_budget=budget.max_evals,
        )

    if not budget.reserve_objective():
        return RepairOutcome(
            pairs=start_seq, triggered=True, improved=False, optimality_proven=False,
            nodes_expanded=0, budget_exhausted=True, incumbent_gap=0.0,
            f_before=0.0, f_after=0.0,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6, solver_name='ils_rh',
            sequencing_optimality_proven=False, joint_optimality_proven=False,
            eval_budget=budget.max_evals,
        )

    f_before = evaluate_dag_batch_objective(
        start_seq, job_meta=job_meta, wagon_dags=wagon_dags,
        self_costs=self_costs, pair_intervals=pair_intervals,
        universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
    )
    is_feasible = _make_feasibility_checker(
        start_seq, start_seq, edge_map, universe_jobs, mandatory_jobs, disp_total_s, disp_trip_s,
    )
    all_agents = sorted({a for a, _ in edge_map})
    kitting_swaps = 0
    carrier_swaps = 0

    def score(seq: Sequence[Pair]) -> float | None:
        if not budget.reserve_objective():
            return None
        return evaluate_dag_batch_objective(
            seq, job_meta=job_meta, wagon_dags=wagon_dags,
            self_costs=self_costs, pair_intervals=pair_intervals,
            universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
        )

    def local_search(cur: tuple[Pair, ...], cur_f: float) -> tuple[tuple[Pair, ...], float]:
        nonlocal kitting_swaps, carrier_swaps
        while not budget.exhausted:
            best_n = None
            best_nf = cur_f
            move_kind = ''
            n = len(cur)
            for i in range(n):
                for j in range(i + 1, n):
                    cand = list(cur)
                    cand[i], cand[j] = cand[j], cand[i]
                    budget.n_swap_attempts += 1
                    val = score(cand)
                    if val is None:
                        return (best_n, best_nf) if best_n is not None else (cur, cur_f)
                    if val < best_nf - 1e-9:
                        best_nf, best_n, move_kind = val, tuple(cand), 'swap'
                for j in range(n):
                    if abs(i - j) <= 1:
                        continue
                    cand = list(cur)
                    item = cand.pop(i)
                    cand.insert(j, item)
                    budget.n_swap_attempts += 1
                    val = score(cand)
                    if val is None:
                        return (best_n, best_nf) if best_n is not None else (cur, cur_f)
                    if val < best_nf - 1e-9:
                        best_nf, best_n, move_kind = val, tuple(cand), 'relocate'
            for i in range(n):
                for j in range(i + 1, n):
                    ai, ji = cur[i]
                    aj, jj = cur[j]
                    if (aj, ji) not in edge_map or (ai, jj) not in edge_map:
                        continue
                    cand = list(cur)
                    cand[i], cand[j] = (aj, ji), (ai, jj)
                    if not is_feasible(cand):
                        continue
                    budget.n_swap_attempts += 1
                    val = score(cand)
                    if val is None:
                        return (best_n, best_nf) if best_n is not None else (cur, cur_f)
                    if val < best_nf - 1e-9:
                        best_nf, best_n, move_kind = val, tuple(cand), 'carrier'
            if selection_competition:
                sel_jobs = {j for _, j in cur}
                used_agents = {a for a, _ in cur}
                free_agents = [a for a in all_agents if a not in used_agents]
                for new_jid in universe_jobs:
                    if new_jid in sel_jobs:
                        continue
                    for idx, (old_aid, old_jid) in enumerate(cur):
                        if old_jid in mandatory_jobs:
                            continue
                        for aid in (old_aid, *free_agents):
                            if (aid, new_jid) not in edge_map:
                                continue
                            cand = list(cur)
                            cand[idx] = (aid, new_jid)
                            if not is_feasible(cand):
                                continue
                            budget.n_swap_attempts += 1
                            val = score(cand)
                            if val is None:
                                return (best_n, best_nf) if best_n is not None else (cur, cur_f)
                            if val < best_nf - 1e-9:
                                best_nf, best_n, move_kind = val, tuple(cand), 'select'
            if best_n is None:
                break
            cur, cur_f = best_n, best_nf
            if move_kind == 'carrier':
                carrier_swaps += 1
            elif move_kind == 'select':
                kitting_swaps += 1
        return cur, cur_f

    best, best_f = local_search(start_seq, f_before)

    kick_step = 0
    while not budget.exhausted and kick_step < 4 and len(best) >= 3:
        kick_step += 1
        n = len(best)
        a = kick_step % n
        b = (kick_step * 2 + 1) % n
        if a == b:
            continue
        kicked = list(best)
        kicked[a], kicked[b] = kicked[b], kicked[a]
        kf = score(kicked)
        if kf is None:
            break
        cand, cand_f = local_search(tuple(kicked), kf)
        if cand_f < best_f - 1e-9:
            best, best_f = cand, cand_f

    if best_f > f_before - 1e-9:
        best = start_seq
        best_f = f_before

    return RepairOutcome(
        pairs=best,
        triggered=True,
        improved=(best_f < f_before - 1e-9),
        optimality_proven=False,
        nodes_expanded=budget.used,
        budget_exhausted=budget.exhausted,
        incumbent_gap=0.0,
        f_before=f_before,
        f_after=best_f,
        solve_ms=(perf_counter_ns() - started_ns) / 1e6,
        kitting_swaps=kitting_swaps,
        carrier_swaps=carrier_swaps,
        solver_name='ils_rh',
        sequencing_optimality_proven=False,
        joint_optimality_proven=False,
        n_objective=budget.n_objective,
        n_lower_bound=budget.n_lower_bound,
        n_swap_attempts=budget.n_swap_attempts,
        evals_used=budget.used,
        eval_budget=budget.max_evals,
    )


def run_cpsat_rh_competitor(
    incumbent_pairs: Sequence[Pair],
    reference_pairs: Sequence[Pair],
    edges: Mapping[Pair, Any] | Sequence[Any],
    job_meta: Mapping[int, Mapping[str, Any]],
    wagon_dags: Mapping[int, WagonResidualDag],
    self_costs: Mapping[Pair, float],
    pair_intervals: Mapping[Pair, Sequence[tuple[str, float, float]]],
    universe_jobs: Sequence[int],
    mandatory_jobs: frozenset[int],
    now_s: float,
    *,
    aged_threshold_s: float = 420.0,
    disp_total_s: float = 180.0,
    disp_trip_s: float = 90.0,
    time_limit_s: float = 0.005,
    deterministic_budget: bool = False,
    deterministic_limit: float = 0.01,
    max_seq_k: int = 8,
    defer_s: float | None = None,
    cfg: ActionMarginalConfig = ActionMarginalConfig(),
    selection_competition: bool = False,
    force_trigger: bool = False,
) -> RepairOutcome:
    """Rolling-horizon exact CP-SAT disjunctive shared-resource sequencer (wall-clock or deterministic budget)."""
    started_ns = perf_counter_ns()
    incumbent = tuple(incumbent_pairs)
    eff_defer = cfg.defer_penalty_s if defer_s is None else float(defer_s)
    f_before = evaluate_dag_batch_objective(
        incumbent, job_meta=job_meta, wagon_dags=wagon_dags,
        self_costs=self_costs, pair_intervals=pair_intervals,
        universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
    )
    triggered, _ = should_trigger_repair(
        incumbent, universe_jobs=universe_jobs, job_meta=job_meta,
        pair_intervals=pair_intervals, selection_competition=selection_competition,
    )
    if force_trigger:
        triggered = True
    if not triggered or len(incumbent) <= 1:
        return RepairOutcome(
            pairs=incumbent, triggered=triggered, improved=False,
            optimality_proven=False, nodes_expanded=0, budget_exhausted=False,
            incumbent_gap=0.0, f_before=f_before, f_after=f_before,
            solve_ms=(perf_counter_ns() - started_ns) / 1e6, solver_name='cpsat_rh',
            sequencing_optimality_proven=False, joint_optimality_proven=False,
            n_objective=1, evals_used=1,
        )

    from ortools.sat.python import cp_model

    seq_pairs = incumbent[:max_seq_k]
    tail_pairs = incumbent[max_seq_k:]
    n = len(seq_pairs)
    scale = 10
    max_horizon = int(sum(max(1.0, float(self_costs[p])) for p in seq_pairs) * scale) + 20000
    model = cp_model.CpModel()

    delays = [model.NewIntVar(0, max_horizon, f'd_{i}') for i in range(n)]
    deliv_offset = [model.NewIntVar(0, max_horizon * 2, f'tau_{i}') for i in range(n)]
    for i, pair in enumerate(seq_pairs):
        sc_int = max(0, round(float(self_costs[pair]) * scale))
        model.Add(deliv_offset[i] == delays[i] + sc_int)

    by_resource: dict[str, list[tuple[int, int, int]]] = {}
    for i, pair in enumerate(seq_pairs):
        for key, enter_s, leave_s in pair_intervals.get(pair, ()):
            e_int = max(0, round(enter_s * scale))
            l_int = max(e_int + 1, round(leave_s * scale))
            by_resource.setdefault(key, []).append((i, e_int, l_int - e_int))

    for key in sorted(by_resource):
        entries = by_resource[key]
        if len(entries) < 2:
            continue
        ivars = []
        for idx, (i, e_int, dur_int) in enumerate(entries):
            st = model.NewIntVar(0, max_horizon * 2, f'rs_{key}_{idx}')
            en = model.NewIntVar(0, max_horizon * 2, f're_{key}_{idx}')
            model.Add(st == delays[i] + e_int)
            model.Add(en == st + dur_int)
            ivars.append(model.NewIntervalVar(st, dur_int, en, f'iv_{key}_{idx}'))
        model.AddNoOverlap(ivars)

    seq_job_idx = {jid: i for i, (_, jid) in enumerate(seq_pairs)}
    obj_terms = []
    obj_scale = 100

    for i in range(n):
        obj_terms.append(round(cfg.delay_weight * obj_scale) * delays[i])

    def _ready_expr(wid: int, stage: str, base_ready_int: int, jobs_for_stage: list[int]):
        candidates = [base_ready_int]
        for jid in jobs_for_stage:
            if jid in seq_job_idx:
                candidates.append(deliv_offset[seq_job_idx[jid]])
            else:
                min_sc = float(job_meta[jid].get('min_self_cost_s', 0.0))
                candidates.append(max(0, round((eff_defer + min_sc) * scale)))
        if len(candidates) == 1:
            return candidates[0]
        v = model.NewIntVar(0, max_horizon * 4, f'r_{wid}_{stage}')
        model.AddMaxEquality(v, candidates)
        return v

    stage_jobs_by_wagon: dict[int, dict[str, list[int]]] = {}
    for jid in sorted(universe_jobs):
        meta = job_meta[jid]
        if meta.get('kind') == 'asrs_replenish' or meta.get('is_asrs_replenish', False):
            continue
        wid = int(meta['wagon_id'])
        st = str(meta['stage_key'])
        stage_jobs_by_wagon.setdefault(wid, {}).setdefault(st, []).append(jid)

    for wid in sorted(wagon_dags):
        dag = wagon_dags[wid]
        sjobs = stage_jobs_by_wagon.get(wid, {})

        def r_int(st: str):
            base_r = max(0, round((float(dag.branch_ready_s.get(st, now_s)) - now_s) * scale))
            return _ready_expr(wid, st, base_r, sjobs.get(st, []))

        def p_int(st: str) -> int:
            return max(0, round(float(dag.branch_rem_s.get(st, 0.0)) * scale))

        if dag.nested_blocks:
            if 'bogie' in dag.branch_returned:
                t_bogie = 0
            else:
                t_td = model.NewIntVar(0, max_horizon * 4, f'td_{wid}')
                model.Add(t_td == r_int('bogie_disassemble') + p_int('bogie_disassemble'))
                c_in = model.NewIntVar(0, max_horizon * 4, f'cin_{wid}')
                model.AddMaxEquality(c_in, [t_td, r_int('bogie_core')])
                t_core = model.NewIntVar(0, max_horizon * 4, f'tc_{wid}')
                model.Add(t_core == c_in + p_int('bogie_core'))
                if 'wheelset' in dag.branch_returned:
                    t_wheel = 0
                else:
                    w_in = model.NewIntVar(0, max_horizon * 4, f'win_{wid}')
                    model.AddMaxEquality(w_in, [t_td, r_int('wheelset')])
                    t_wheel = model.NewIntVar(0, max_horizon * 4, f'tw_{wid}')
                    model.Add(t_wheel == w_in + p_int('wheelset'))
                b_in = model.NewIntVar(0, max_horizon * 4, f'bin_{wid}')
                model.AddMaxEquality(b_in, [t_core, t_wheel, r_int('bogie_reassemble'), r_int('bogie')])
                t_bogie = model.NewIntVar(0, max_horizon * 4, f'tb_{wid}')
                model.Add(t_bogie == b_in + p_int('bogie_reassemble'))
            t_coupler = 0 if 'coupler' in dag.branch_returned else (r_int('coupler') + p_int('coupler'))
            t_brake = 0 if 'brake' in dag.branch_returned else (r_int('brake') + p_int('brake'))
            t_valve = 0 if 'brake_valve' in dag.branch_returned else (r_int('brake_valve') + p_int('brake_valve'))
            c_join = model.NewIntVar(0, max_horizon * 4, f'cj_{wid}')
            model.AddMaxEquality(c_join, [t_bogie, t_coupler, t_brake, t_valve, r_int('assembly')])
        else:
            b_terms = [
                (0 if b in dag.branch_returned else (r_int(b) + p_int(b)))
                for b in ('bogie', 'wheelset', 'coupler', 'brake', 'brake_valve')
            ]
            c_join = model.NewIntVar(0, max_horizon * 4, f'cj_{wid}')
            model.AddMaxEquality(c_join, [*b_terms, r_int('assembly')])

        p_fin = max(0, round(float(dag.final_assembly_rem_s) * scale))
        c_var = model.NewIntVar(0, max_horizon * 4, f'comp_{wid}')
        model.Add(c_var == c_join + p_fin)

        due_off = round((float(dag.due_s) - now_s) * scale)
        tard_var = model.NewIntVar(0, max_horizon * 4, f'tard_{wid}')
        model.Add(tard_var >= c_var - due_off)
        pre_var = model.NewIntVar(0, max(0, due_off), f'pre_{wid}')
        if due_off > 0:
            model.Add(pre_var <= due_off)
            model.Add(pre_var >= c_var - tard_var)
        w = max(1.0, float(dag.tardiness_weight))
        obj_terms.append(round(w * obj_scale) * tard_var)
        if due_off > 0:
            obj_terms.append(round(cfg.dag_slack_weight * w * dag.ref_urgency * obj_scale) * pre_var)

    for jid in sorted(universe_jobs):
        meta = job_meta[jid]
        if (meta.get('kind') == 'asrs_replenish' or meta.get('is_asrs_replenish', False)) and jid in seq_job_idx:
            coeff = round(cfg.beta_asrs * max(1.0, float(meta.get('weight', 1.0))) * float(meta.get('held_urgency', 0.0)) * obj_scale)
            if coeff > 0:
                obj_terms.append(coeff * deliv_offset[seq_job_idx[jid]])

    model.Minimize(sum(obj_terms))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    if deterministic_budget:
        solver.parameters.max_deterministic_time = max(1e-4, float(deterministic_limit))
    else:
        solver.parameters.max_time_in_seconds = max(0.001, float(time_limit_s))
    status = solver.Solve(model)

    best = incumbent
    best_f = f_before
    proven = False
    exhausted = False
    gap = 0.0
    n_obj = 1
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        sol_idx = sorted(range(n), key=lambda i: (solver.Value(delays[i]), i))
        cand = tuple(seq_pairs[i] for i in sol_idx) + tail_pairs
        val = evaluate_dag_batch_objective(
            cand, job_meta=job_meta, wagon_dags=wagon_dags,
            self_costs=self_costs, pair_intervals=pair_intervals,
            universe_jobs=universe_jobs, now_s=now_s, defer_s=eff_defer, cfg=cfg,
        )
        n_obj += 1
        if val < best_f - 1e-9:
            best = cand
            best_f = val
        proven = (status == cp_model.OPTIMAL) and (len(incumbent) <= max_seq_k)
        exhausted = (status == cp_model.FEASIBLE)
        if exhausted:
            gap = max(0.0, (solver.ObjectiveValue() - solver.BestObjectiveBound()) / (scale * obj_scale))
    else:
        exhausted = True

    return RepairOutcome(
        pairs=best,
        triggered=True,
        improved=(best_f < f_before - 1e-9),
        optimality_proven=proven,
        nodes_expanded=int(solver.NumBranches()),
        budget_exhausted=exhausted,
        incumbent_gap=round(gap, 6),
        f_before=f_before,
        f_after=best_f,
        solve_ms=(perf_counter_ns() - started_ns) / 1e6,
        solver_name='cpsat_rh',
        sequencing_optimality_proven=proven,
        joint_optimality_proven=False,
        n_objective=n_obj,
        evals_used=n_obj,
    )
