"""Exact single-epoch offline oracle gaps on twelve canonical dispatch instances.

Run with ``python -B tools/benchmark_exact_oracle_gap.py --out-json
 docs/research/stage_eplus_exact_oracle_gap.json``.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms import action_marginal_value as amv  # noqa: E402
from amr_sched.algorithms import rolling_exact_repair as repair  # noqa: E402
from amr_sched.algorithms import unified_dual_coord as coord  # noqa: E402
from ortools.sat.python import cp_model  # noqa: E402

SCALE = 10
BOUND_SCOPE = (
    'exact_global_optimum_of_single_epoch_joint_assignment_kitting_and_corridor_sequencing_domain'
)
ALGORITHMS = ('EDD_ref', 'C_joint_no_price', 'B_ils_rh', 'B_cpsat_rh_5ms', 'CAMV_RH')
CATEGORIES = ('action_speed_diff', 'kitting_complementarity', 'corridor_contention')


def ticks(value: float) -> int:
    result = round(float(value) * SCALE)
    if abs(result / SCALE - float(value)) > 1e-8:
        raise ValueError(f'Non-decisecond input {value!r}')
    return result


@dataclass(frozen=True)
class CanonicalInstance:
    name: str
    category: str
    seed: int
    agents: tuple[int, ...]
    jobs: dict[int, dict[str, Any]]
    wagons: dict[int, dict[str, Any]]
    costs: dict[tuple[int, int], float]
    routes: dict[tuple[int, int], tuple[tuple[str, float, float], ...]]
    mandatory_jobs: tuple[int, ...]
    cardinality: int
    now_s: float = 0.0
    defer_penalty_s: float = 90.0


def generate_instances() -> list[CanonicalInstance]:
    """Generate fixed, reproducible data, with no outcome-dependent filtering."""
    instances = []
    for idx in range(12):
        rng = Random(20261216 + idx)
        category = CATEGORIES[idx // 4]
        variant = idx % 4
        wagon_count = 4 + variant % 2
        carrier_count = 4 + variant % 2
        if category == 'kitting_complementarity':
            job_count = 6 + variant % 2
        elif category == 'corridor_contention':
            job_count = 5 + variant % 2
        else:
            job_count = carrier_count + int(variant >= 2)
        agents = tuple(range(carrier_count))
        wagons = {}
        for wid in range(wagon_count):
            wagons[wid] = dict(
                due_s=float((26 if wid % 2 == 0 else 76) + rng.randrange(8)),
                weight=1 + wid % 3,
                assembly_s=float(8 + rng.randrange(8)),
                topology='nested_blocks' if category == 'kitting_complementarity' else 'flat',
            )
        jobs = {}
        for jid in range(job_count):
            if category == 'kitting_complementarity' and jid < 4:
                wid = jid // 2
                branch = ('bogie_core', 'wheelset')[jid % 2]
            else:
                wid = (jid if category != 'kitting_complementarity' else jid - 2) % wagon_count
                branch = 'bogie' if jid % 2 == 0 else 'coupler'
                if category != 'kitting_complementarity' and jid >= wagon_count:
                    branch = 'coupler' if wid % 2 == 0 else 'bogie'
            jobs[jid] = dict(
                wagon_id=wid,
                branch=branch,
                due_s=wagons[wid]['due_s'],
                weight=wagons[wid]['weight'],
                remaining_s=float(6 + rng.randrange(15)),
                age_s=500.0 if jid == job_count - 1 else float(rng.randrange(180)),
                released_s=-500.0 if jid == job_count - 1 else 0.0,
            )
        costs = {}
        routes = {}
        for aid in agents:
            for jid in jobs:
                # The carrier that is fast for one route can be slow for another.
                speed_class = (aid + 2 * jid + variant) % carrier_count
                duration = float(10 + 7 * speed_class + rng.randrange(5))
                costs[aid, jid] = duration
                enter = float(1 + (2 * aid + jid) % 5)
                hold = float(4 + (aid + 3 * jid + variant) % 7)
                occupancy = [('lane:main', enter, enter + hold)]
                if category == 'corridor_contention' and variant % 2:
                    second_enter = enter + hold + 1.0
                    second_leave = second_enter + float(2 + (aid + jid) % 4)
                    occupancy.append(('conflict:junction', second_enter, second_leave))
                    costs[aid, jid] = max(duration, second_leave + 1.0)
                else:
                    costs[aid, jid] = max(duration, enter + hold + 1.0)
                routes[aid, jid] = tuple(occupancy)
        for jid, meta in jobs.items():
            meta['stage_key'] = meta['branch']
            meta['job_age_s'] = meta['age_s']
            meta['job_released_s'] = meta['released_s']
            meta['min_self_cost_s'] = min(costs[aid, jid] for aid in agents)
        instances.append(CanonicalInstance(
            name=f'{category}_{variant + 1:02d}', category=category,
            seed=20261216 + idx, agents=agents, jobs=jobs, wagons=wagons,
            costs=costs, routes=routes, mandatory_jobs=(job_count - 1,),
            cardinality=carrier_count,
        ))
    return instances

@dataclass(frozen=True)
class BatchContext:
    instance: CanonicalInstance
    wagon_dags: dict[int, Any]
    edges: tuple[Any, ...]
    reference: Any
    match_cfg: Any
    objective_cfg: Any

    def objective(self, ordered_pairs) -> float:
        return amv.evaluate_dag_batch_objective(
            ordered_pairs, job_meta=self.instance.jobs, wagon_dags=self.wagon_dags,
            self_costs=self.instance.costs, pair_intervals=self.instance.routes,
            universe_jobs=tuple(self.instance.jobs), now_s=self.instance.now_s,
            defer_s=self.instance.defer_penalty_s, cfg=self.objective_cfg,
        )


def prepare_instance(instance: CanonicalInstance) -> BatchContext:
    dags = {}
    for wid, wagon in instance.wagons.items():
        pending = {meta['stage_key']: meta['remaining_s']
                   for meta in instance.jobs.values() if meta['wagon_id'] == wid}
        nested = wagon['topology'] == 'nested_blocks'
        returned = set(('bogie', 'wheelset', 'coupler', 'brake')) - set(pending)
        if nested and {'bogie_core', 'wheelset'} & set(pending):
            returned.discard('bogie')
            pending.update(bogie_disassemble=2.0, bogie_reassemble=4.0)
        dags[wid] = amv.WagonResidualDag(
            wagon_id=wid, due_s=wagon['due_s'], tardiness_weight=wagon['weight'],
            nested_blocks=nested, final_assembly_rem_s=wagon['assembly_s'],
            branch_rem_s=pending, branch_returned=frozenset(returned),
            branch_ready_s={}, ref_urgency=0.5,
        )
    cfg = coord.UnifiedCoordConfig()
    edges = []
    for (aid, jid), cost in instance.costs.items():
        meta = instance.jobs[jid]
        dag = dags[meta['wagon_id']]
        # rho is a job-only value, computed against its fastest admissible route.
        fastest = meta['min_self_cost_s']
        rho = coord.compute_marginal_production_value(dict(
            slack_s=dag.due_s - fastest - meta['remaining_s'] - dag.final_assembly_rem_s,
            tardiness_weight=dag.tardiness_weight, on_critical_branch=True,
            last_missing_kitting_branch=True,
        ), cfg=cfg)
        edges.append(coord.JointMatchEdge(
            agent_id=aid, job_id=jid, self_cost_s=cost,
            empty_travel_s=cost, production_relief_s=rho,
            job_age_s=meta['age_s'], job_released_s=meta['released_s'],
        ))
    reference = coord.solve_lexicographic_joint_match(
        edges, cfg=cfg, enable_pricing=False, enable_relief=False,
    )
    if reference.cardinality != instance.cardinality:
        raise ValueError('Canonical instance cardinality differs from M_0')
    if set(reference.mandatory_jobs) != set(instance.mandatory_jobs):
        raise ValueError('Canonical mandatory jobs differ from matching contract')
    return BatchContext(instance, dags, tuple(edges), reference, cfg, amv.ActionMarginalConfig())


def verify_schedule(ctx: BatchContext, ordered_pairs) -> float:
    inst = ctx.instance
    pairs = tuple(tuple(pair) for pair in ordered_pairs)
    agents = [aid for aid, _ in pairs]
    jobs = [jid for _, jid in pairs]
    if len(pairs) != inst.cardinality or len(set(agents)) != len(pairs) or len(set(jobs)) != len(pairs):
        raise ValueError(f'{inst.name} violates cardinality or assignment uniqueness')
    if not set(inst.mandatory_jobs).issubset(jobs):
        raise ValueError(f'{inst.name} omits mandatory aged jobs')
    if any(pair not in inst.costs for pair in pairs):
        raise ValueError(f'{inst.name} uses an inadmissible carrier-job edge')
    edge_map = {(e.agent_id, e.job_id): e for e in ctx.edges}
    ref_empty = sum(edge_map[pair].empty_travel_s for pair in ctx.reference.reference.items())
    actual_empty = sum(edge_map[pair].empty_travel_s for pair in pairs)
    if actual_empty > ref_empty + ctx.match_cfg.disp_total_s + 1e-8:
        raise ValueError(f'{inst.name} exceeds total displacement allowance')
    for pair in pairs:
        fastest = min(e.empty_travel_s for e in ctx.edges if e.job_id == pair[1])
        if edge_map[pair].empty_travel_s > fastest + ctx.match_cfg.disp_trip_s + 1e-8:
            raise ValueError(f'{inst.name} exceeds per-trip displacement allowance')
    result = ctx.objective(pairs)
    if not math.isfinite(result):
        raise ValueError(f'{inst.name} produced a nonfinite objective')
    return result


def solve_batch_exact_oracle(ctx: BatchContext) -> dict[str, Any]:
    """Optimize the evaluator's full ordered-matching domain with exact integers.

    Each job chooses at most one admissible carrier, and global ranks order
    selected jobs. Resource precedence and positive delay regularization yield
    the evaluator's earliest starts at the optimum. Optional
    no-overlap intervals additionally expose each shared-resource disjunction.
    All objective coefficients are converted to exact rational integer weights.
    """
    started = perf_counter()
    inst = ctx.instance
    model = cp_model.CpModel()
    pairs = tuple(sorted(inst.costs))
    resources = sorted({key for spans in inst.routes.values() for key, _, _ in spans})
    route_maps = {pair: {key: (ticks(enter), ticks(leave)) for key, enter, leave in spans}
                  for pair, spans in inst.routes.items()}
    if any(len(route_maps[pair]) != len(inst.routes[pair]) for pair in pairs):
        raise ValueError('The oracle requires merged intervals for each route resource')
    now = ticks(inst.now_s)
    max_leave = max(leave for route in route_maps.values() for _, leave in route.values())
    max_cost = max(ticks(cost) for cost in inst.costs.values())
    max_path = max(sum(ticks(v) for v in dag.branch_rem_s.values())
                   + ticks(dag.final_assembly_rem_s) for dag in ctx.wagon_dags.values())
    horizon = now + inst.cardinality * max_leave + max_cost + ticks(inst.defer_penalty_s) + max_path + 1
    chosen = {pair: model.NewBoolVar(f'x_{pair[0]}_{pair[1]}') for pair in pairs}
    for aid in inst.agents:
        model.Add(sum(chosen[pair] for pair in pairs if pair[0] == aid) <= 1)
    selected = {}
    ranks = {}
    for index, jid in enumerate(inst.jobs):
        selected[jid] = model.NewBoolVar(f'selected_{jid}')
        model.Add(sum(chosen[pair] for pair in pairs if pair[1] == jid) == selected[jid])
        if jid in inst.mandatory_jobs:
            model.Add(selected[jid] == 1)
        ranks[jid] = model.NewIntVar(0, inst.cardinality + len(inst.jobs), f'rank_{jid}')
        model.Add(ranks[jid] < inst.cardinality).OnlyEnforceIf(selected[jid])
        model.Add(ranks[jid] == inst.cardinality + index).OnlyEnforceIf(selected[jid].Not())
    model.Add(sum(selected.values()) == inst.cardinality)
    model.AddAllDifferent(list(ranks.values()))
    edge_map = {(e.agent_id, e.job_id): e for e in ctx.edges}
    ref_empty = sum(edge_map[pair].empty_travel_s for pair in ctx.reference.reference.items())
    model.Add(sum(ticks(edge_map[pair].empty_travel_s) * chosen[pair] for pair in pairs)
              <= ticks(ref_empty + ctx.match_cfg.disp_total_s))
    for pair in pairs:
        fastest = min(e.empty_travel_s for e in ctx.edges if e.job_id == pair[1])
        if edge_map[pair].empty_travel_s > fastest + ctx.match_cfg.disp_trip_s + 1e-8:
            model.Add(chosen[pair] == 0)

    # Global ranks impose one consistent dispatch order across every resource.
    # Strictly positive delay regularization makes earliest starts optimal.
    intervals = {resource: [] for resource in resources}
    resource_spans = {}
    delays = []
    costs = []
    deliveries = {}
    for jid, meta in inst.jobs.items():
        job_pairs = [pair for pair in pairs if pair[1] == jid]
        delay = model.NewIntVar(0, horizon, f'delay_{jid}')
        model.Add(delay == 0).OnlyEnforceIf(selected[jid].Not())
        delays.append(delay)
        cost = model.NewIntVar(0, max_cost, f'cost_{jid}')
        model.Add(cost == sum(ticks(inst.costs[pair]) * chosen[pair] for pair in job_pairs))
        costs.append(cost)
        deliveries[jid] = model.NewIntVar(0, horizon, f'delivery_{jid}')
        model.Add(deliveries[jid] == now + delay + cost).OnlyEnforceIf(selected[jid])
        model.Add(deliveries[jid] == now + ticks(inst.defer_penalty_s + meta['min_self_cost_s'])).OnlyEnforceIf(selected[jid].Not())
        for resource in resources:
            active_pairs = [pair for pair in job_pairs if resource in route_maps[pair]]
            active = model.NewBoolVar(f'active_{jid}_{resource}')
            model.Add(active == sum(chosen[pair] for pair in active_pairs))
            enter = sum(route_maps[pair][resource][0] * chosen[pair] for pair in active_pairs)
            leave = sum(route_maps[pair][resource][1] * chosen[pair] for pair in active_pairs)
            start = model.NewIntVar(0, horizon, f'start_{jid}_{resource}')
            end = model.NewIntVar(0, horizon, f'end_{jid}_{resource}')
            size = model.NewIntVar(0, max_leave, f'size_{jid}_{resource}')
            model.Add(start == delay + enter)
            model.Add(end == delay + leave)
            model.Add(size == leave - enter)
            intervals[resource].append(model.NewOptionalIntervalVar(
                start, size, end, active, f'interval_{jid}_{resource}'))
            resource_spans[jid, resource] = active, start, end
    job_ids = tuple(inst.jobs)
    for index, jid in enumerate(job_ids):
        for other in job_ids[index + 1:]:
            before = model.NewBoolVar(f'before_{jid}_{other}')
            model.Add(ranks[jid] < ranks[other]).OnlyEnforceIf(before)
            model.Add(ranks[jid] > ranks[other]).OnlyEnforceIf(before.Not())
            for resource in resources:
                active_i, start_i, end_i = resource_spans[jid, resource]
                active_j, start_j, end_j = resource_spans[other, resource]
                model.Add(start_j >= end_i).OnlyEnforceIf([before, active_i, active_j])
                model.Add(start_i >= end_j).OnlyEnforceIf([before.Not(), active_i, active_j])
    for resource_intervals in intervals.values():
        model.AddNoOverlap(resource_intervals)

    def maximum(name, expressions):
        value = model.NewIntVar(0, horizon, name)
        model.AddMaxEquality(value, expressions)
        return value

    terms = []
    for wid, dag in ctx.wagon_dags.items():
        def ready(stage):
            stage_deliveries = [deliveries[jid] for jid, meta in inst.jobs.items()
                                if meta['wagon_id'] == wid and meta['stage_key'] == stage]
            return maximum(f'w{wid}_{stage}_ready',
                           [now, ticks(dag.branch_ready_s.get(stage, inst.now_s)), *stage_deliveries])

        def remaining(stage):
            return ticks(max(0.0, dag.branch_rem_s.get(stage, 0.0)))

        if dag.nested_blocks:
            if 'bogie' in dag.branch_returned:
                bogie = now
            else:
                teardown = ready('bogie_disassemble') + remaining('bogie_disassemble')
                core = maximum(f'w{wid}_core', [teardown, ready('bogie_core')]) + remaining('bogie_core')
                wheel = now if 'wheelset' in dag.branch_returned else maximum(
                    f'w{wid}_wheel', [teardown, ready('wheelset')]) + remaining('wheelset')
                bogie = maximum(f'w{wid}_bogie',
                                [core, wheel, ready('bogie_reassemble'), ready('bogie')]) + remaining('bogie_reassemble')
            branch_ends = [bogie]
            for stage in ('coupler', 'brake'):
                branch_ends.append(now if stage in dag.branch_returned else ready(stage) + remaining(stage))
        else:
            branch_ends = [now if stage in dag.branch_returned else ready(stage) + remaining(stage)
                           for stage in ('bogie', 'wheelset', 'coupler', 'brake')]
        completion = maximum(f'w{wid}_completion', [*branch_ends, ready('assembly')]) + ticks(dag.final_assembly_rem_s)
        tardiness = maximum(f'w{wid}_tardiness', [0, completion - ticks(dag.due_s)])
        pre_tard = model.NewIntVar(0, horizon, f'w{wid}_pre_tard')
        model.Add(pre_tard == completion - now - tardiness)
        weight = Fraction(str(max(1.0, dag.tardiness_weight)))
        terms.append((weight, tardiness))
        terms.append((Fraction(str(ctx.objective_cfg.dag_slack_weight))
                      * weight * Fraction(str(dag.ref_urgency)), pre_tard))
    terms.extend((Fraction(str(ctx.objective_cfg.delay_weight)), delay) for delay in delays)
    terms.extend((Fraction(str(ctx.objective_cfg.self_cost_weight)), cost) for cost in costs)
    terms.extend((Fraction(str(ctx.objective_cfg.delay_weight)) * ticks(inst.defer_penalty_s),
                  1 - selected[jid]) for jid in inst.jobs)
    denominator = math.lcm(*(coefficient.denominator for coefficient, _ in terms))
    objective = sum(int(coefficient * denominator) * value for coefficient, value in terms)
    model.Minimize(objective)
    validation_error = model.Validate()
    if validation_error:
        raise ValueError(validation_error)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status_code = solver.Solve(model)
    status = solver.StatusName(status_code)
    result = dict(status=status, optimal=status_code == cp_model.OPTIMAL,
                  bound_scope=BOUND_SCOPE, solve_ms=1000.0 * (perf_counter() - started),
                  solver_wall_ms=1000.0 * solver.WallTime(), time_limit_s=10.0,
                  num_search_workers=1, random_seed=0,
                  objective_integer_denominator=SCALE * denominator)
    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f'{inst.name} oracle returned {status}')
    schedule = sorted((pair for pair in pairs if solver.Value(chosen[pair])),
                      key=lambda pair: solver.Value(ranks[pair[1]]))
    evaluated = verify_schedule(ctx, schedule)
    modeled = solver.ObjectiveValue() / (SCALE * denominator)
    if not math.isclose(evaluated, modeled, rel_tol=1e-10, abs_tol=1e-7):
        raise RuntimeError(f'{inst.name} CP/evaluator mismatch {modeled} versus {evaluated}')
    result.update(f=evaluated, modeled_f=modeled, ordered_pairs=schedule,
                  best_bound_f=solver.BestObjectiveBound() / (SCALE * denominator),
                  independently_verified=True)
    if not result['optimal']:
        raise RuntimeError(f'{inst.name} oracle status {status} cannot certify an exact gap')
    return result


def evaluate_online_algorithms(ctx: BatchContext, oracle: dict[str, Any]) -> dict[str, Any]:
    inst = ctx.instance
    edge_map = {(edge.agent_id, edge.job_id): edge for edge in ctx.edges}
    rho_by_job = {edge.job_id: edge.production_relief_s for edge in ctx.edges}
    reference_pairs = tuple(sorted(ctx.reference.reference.items(),
                                   key=lambda pair: (inst.jobs[pair[1]]['due_s'], pair[1], pair[0])))
    common = dict(
        reference_pairs=reference_pairs, edges=edge_map,
        job_meta=inst.jobs, wagon_dags=ctx.wagon_dags,
        self_costs=inst.costs, pair_intervals=inst.routes,
        universe_jobs=tuple(inst.jobs), mandatory_jobs=frozenset(inst.mandatory_jobs),
        now_s=inst.now_s, aged_threshold_s=ctx.match_cfg.aged_threshold_s,
        disp_total_s=ctx.match_cfg.disp_total_s, disp_trip_s=ctx.match_cfg.disp_trip_s,
        defer_s=inst.defer_penalty_s, cfg=ctx.objective_cfg,
        selection_competition=len(inst.jobs) > inst.cardinality,
    )
    results = {}
    for algorithm in ALGORITHMS:
        started = perf_counter()
        details = {}
        if algorithm == 'EDD_ref':
            match = coord.solve_lexicographic_joint_match(
                ctx.edges, cfg=ctx.match_cfg, enable_pricing=False, enable_relief=False)
            ordered_pairs = sorted(match.reference.items(),
                                   key=lambda pair: (inst.jobs[pair[1]]['due_s'], pair[1], pair[0]))
        elif algorithm == 'C_joint_no_price':
            match = coord.solve_lexicographic_joint_match(
                ctx.edges, cfg=ctx.match_cfg, enable_pricing=False, enable_relief=True)
            ordered_pairs = sorted(match.selected.items(),
                                   key=lambda pair: (-rho_by_job[pair[1]], pair[1], pair[0]))
        elif algorithm == 'B_ils_rh':
            outcome = repair.run_ils_rh_competitor(
                incumbent_pairs=reference_pairs, max_evals=256, **common)
            ordered_pairs = outcome.pairs
            details = dict(outcome=asdict(outcome), max_evals=256)
        elif algorithm == 'B_cpsat_rh_5ms':
            outcome = repair.run_cpsat_rh_competitor(
                incumbent_pairs=reference_pairs, time_limit_s=0.005, **common)
            ordered_pairs = outcome.pairs
            details = dict(outcome=asdict(outcome), time_limit_s=0.005)
        else:
            max_cost_by_job = {}
            for edge in ctx.edges:
                if edge.self_cost_s > max_cost_by_job.get(edge.job_id, 0.0):
                    max_cost_by_job[edge.job_id] = edge.self_cost_s
            action_edges = []
            for edge in ctx.edges:
                meta = inst.jobs[edge.job_id]
                saving, _ = amv.compute_action_marginal_saving(
                    ctx.wagon_dags[meta['wagon_id']], stage_key=meta['stage_key'],
                    physical_delivery_s=edge.self_cost_s,
                    ref_slow_delivery_s=max_cost_by_job[edge.job_id], now_s=inst.now_s,
                    last_missing_kitting=True,
                )
                action_edges.append(replace(edge, action_saving_s=saving))
            match = coord.solve_lexicographic_joint_match(
                action_edges, cfg=ctx.match_cfg, enable_pricing=False,
                enable_relief=True, enable_action_loss=True)
            incumbent = sorted(match.selected.items(),
                               key=lambda pair: (-rho_by_job[pair[1]], pair[1], pair[0]))
            outcome = repair.run_camv_bounded_repair(
                incumbent_pairs=incumbent, max_nodes=512, **common)
            ordered_pairs = outcome.pairs
            details = dict(outcome=asdict(outcome), max_nodes=512,
                           action_changed_assignment=match.action_changed_assignment)
        solve_ms = 1000.0 * (perf_counter() - started)
        value = verify_schedule(ctx, ordered_pairs)
        gap_abs = value - oracle['f']
        if gap_abs < -1e-7:
            raise RuntimeError(f"{inst.name}/{algorithm} beats the proved oracle by {-gap_abs}")
        results[algorithm] = dict(
            f=value, gap_abs=gap_abs, gap_pct=100.0 * gap_abs / max(1e-6, oracle['f']),
            solve_ms=solve_ms, exact_hits=int(gap_abs <= 0.5),
            ordered_pairs=ordered_pairs, independently_verified=True, **details,
        )
    return results


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result = {}
    for algorithm in ALGORITHMS:
        outcomes = [row['algorithms'][algorithm] for row in rows]
        hits = sum(outcome['exact_hits'] for outcome in outcomes)
        result[algorithm] = dict(
            instances=len(rows), mean_gap_pct=statistics.mean(o['gap_pct'] for o in outcomes),
            max_gap_pct=max(o['gap_pct'] for o in outcomes),
            median_solve_ms=statistics.median(o['solve_ms'] for o in outcomes),
            exact_hits=hits, exact_hits_fraction=hits / len(rows),
            exact_hits_over_instances=f'{hits}/{len(rows)}',
        )
    return result


def serialize_instance(ctx: BatchContext) -> dict[str, Any]:
    inst = ctx.instance
    dags = {}
    for wid, dag in ctx.wagon_dags.items():
        dags[str(wid)] = dict(
            wagon_id=dag.wagon_id, due_s=dag.due_s,
            tardiness_weight=dag.tardiness_weight, nested_blocks=dag.nested_blocks,
            final_assembly_rem_s=dag.final_assembly_rem_s,
            branch_rem_s=dict(dag.branch_rem_s), branch_ready_s=dict(dag.branch_ready_s),
            branch_returned=sorted(dag.branch_returned), ref_urgency=dag.ref_urgency,
        )
    return dict(
        name=inst.name, category=inst.category, seed=inst.seed,
        agents=inst.agents, universe_jobs=tuple(inst.jobs), cardinality=inst.cardinality,
        mandatory_jobs=inst.mandatory_jobs, now_s=inst.now_s,
        defer_s=inst.defer_penalty_s, job_meta=inst.jobs, wagon_dags=dags,
        objective_config=asdict(ctx.objective_cfg), matching_config=asdict(ctx.match_cfg),
        edges=[dict(agent_id=aid, job_id=jid, self_cost_s=inst.costs[aid, jid],
                    empty_travel_s=inst.costs[aid, jid],
                    intervals=inst.routes[aid, jid]) for aid, jid in sorted(inst.costs)],
        reference_matching=sorted(ctx.reference.reference.items()),
    )


def source_hashes() -> dict[str, str]:
    paths = (
        'tools/benchmark_exact_oracle_gap.py',
        'amr_sched/algorithms/action_marginal_value.py',
        'amr_sched/algorithms/rolling_exact_repair.py',
        'amr_sched/algorithms/unified_dual_coord.py',
    )
    return {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path,
                        default=Path('docs/research/stage_eplus_exact_oracle_gap.json'))
    args = parser.parse_args()
    initial_hashes = source_hashes()
    rows = []
    for instance in generate_instances():
        context = prepare_instance(instance)
        oracle = solve_batch_exact_oracle(context)
        algorithms = evaluate_online_algorithms(context, oracle)
        rows.append(dict(instance=serialize_instance(context), oracle=oracle, algorithms=algorithms))
    if source_hashes() != initial_hashes:
        raise RuntimeError('Benchmark source changed during execution. Rerun against stable sources.')
    if len(rows) != 12 or any(not row['oracle']['optimal'] for row in rows):
        raise RuntimeError('Twelve globally OPTIMAL oracle results are required')
    overall = summarize(rows)
    categories = {category: summarize([row for row in rows if row['instance']['category'] == category])
                  for category in CATEGORIES}
    payload = dict(
        run_id='run_sol_oracle_gap', source_sha256=initial_hashes,
        bound_scope=BOUND_SCOPE, time_units_per_second=SCALE,
        oracle_time_limit_s=10.0, oracle_num_search_workers=1, oracle_random_seed=0,
        exact_hit_tolerance=0.5, instances=rows,
        summary=dict(overall=overall, per_category=categories),
        domain=dict(
            universe='all generated jobs, frozen before any algorithm runs',
            selection='maximum cardinality with mandatory oldest-first aged subset from M_0',
            admissibility='generated edges plus total and per-trip matching displacement limits',
            sequencing='ordered pairs with earliest route-relative resource readiness recurrence',
            completion='shared evaluate_dag_batch_objective nested/flat wagon DAGs',
            reference_urgency=0.5,
            latency='wall time around each online algorithm, including CAMV action valuation',
        ),
    )
    encoded = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    output = args.out_json
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(encoded, encoding='utf-8')
    print('CP-SAT global oracle OPTIMAL 12/12, independently verified 12/12')
    print(f"{'Category / algorithm':<48} {'Mean gap %':>11} {'Max gap %':>11} {'Median ms':>11} {'Hits':>7}")
    for category, summary in [('overall', overall), *categories.items()]:
        for algorithm, values in summary.items():
            print(f"{category + ' / ' + algorithm:<48} {values['mean_gap_pct']:11.3f} "
                  f"{values['max_gap_pct']:11.3f} {values['median_solve_ms']:11.3f} "
                  f"{values['exact_hits_over_instances']:>7}")
    print(f'JSON written to {output.as_posix()}')


if __name__ == '__main__':
    main()
