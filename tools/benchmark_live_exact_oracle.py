"""P3/P4 Live-Extracted Exact CP-SAT Oracle & Matched-Budget Regime Benchmark.

Extracts real live decision-state snapshots directly from ``UnifiedSession``
trajectories across two regimes:
  1. Nominal fleet (19-20 AGVs, standard R1/R5_Tight/S3/S4 strata)
  2. Constrained fleet (8-10 AGVs on R1/S3/S4 where genuine feasible selection
     competition ``len(universe_jobs) > cardinality`` occurs!)

Preserves original candidate universes without truncation, freezes the snapshot
manifest JSON BEFORE solving, solves every snapshot with exact CP-SAT (zero
survivorship bias: retains every status/timeout with exact certified lower bound
L and tightened upper bound U), and evaluates all online algorithms under a
unified pre-charged ``EvalBudget`` sweep (64, 128, 256, 512) plus CP-SAT
(5 ms, 20 ms, deterministic 0.01).
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import ortools
from ortools.sat.python import cp_model

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
for p in (str(ROOT), str(TOOLS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from amr_sched.algorithms import action_marginal_value as amv  # noqa: E402
from amr_sched.algorithms import rolling_exact_repair as repair  # noqa: E402
from amr_sched.algorithms import unified_dual_coord as coord  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.sgm_memir_traffic import empty_and_loaded_lane_seconds  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402
from tools.benchmark_stage_e_confirmatory import STRATA_SPECS, materialize_tape  # noqa: E402

SCALE = 10  # decisecond integer scaling (10 ticks = 1.0 s)
BUDGETS = (64, 128, 256, 512)
BOUND_SCOPE = (
    'exact_global_optimum_of_live_extracted_single_epoch_joint_selection_'
    'carrier_assignment_kitting_and_corridor_sequencing_domain'
)


def _ticks(seconds: float) -> int:
    return round(float(seconds) * SCALE)


def _source_hashes() -> dict[str, str]:
    rels = (
        'tools/benchmark_live_exact_oracle.py',
        'amr_sched/algorithms/action_marginal_value.py',
        'amr_sched/algorithms/rolling_exact_repair.py',
        'amr_sched/algorithms/unified_dual_coord.py',
        'amr_sched/unified_runtime/rf_mars_engine.py',
    )
    return {r: sha256((ROOT / r).read_bytes()).hexdigest() for r in rels}


def _extract_from_trajectory(
    *,
    regime: str,
    stratum: str,
    seed: int,
    fleet_override: int | None,
    want_selection_comp: bool,
    limit: int,
    horizon_s: int = 7200,
) -> list[dict]:
    """Run one live trajectory and capture unmodified decision-state snapshots."""
    spec = STRATA_SPECS[stratum]
    window = min(spec['hours'] * 3600, horizon_s)
    fleet = spec['fleet'] if fleet_override is None else int(fleet_override)
    workload, overrides, _ = materialize_tape(stratum, seed, window_s=window)

    session = UnifiedSession.from_preset(
        f'live-extract-{regime}-{stratum}-{seed}', 'railway03_slp', preset='M2-Ext',
        workload=workload, config=RunConfig(seed=seed, fleet_size=fleet, horizon_s=window),
        tick_s=window, frame_retention=1, shift_calendar=ShiftCalendar.preset(spec['hours']),
        repair_class_mix=spec['mix'], station_priority_mode='dual_critical_path',
        bay_capacities_override=spec['bays'], due_allowance_multiplier=spec['due'],
        fleet_model='non_nested_5class', physical_feedback=True, reservation_backend='native',
        causal_rework=True, enable_dynamic_recovery=True, enable_pdg_liveness=True,
        enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
        initial_inventory=spec['initial_inventory'], safety_stock=spec['safety_stock'],
        reorder_qty=spec['reorder_qty'], supply_dispatch_mode='joint',
        v400_coupling='orthogonal', deterministic_v400_budget=True,
        unified_coord_mode='match_only', enable_fast_cvcr_tx=True,
        **overrides,
    )
    engine = session._engine
    cfg = engine._unified_coord_cfg
    am_cfg = engine._action_marginal_cfg
    orig_dispatch = engine._unified_coord_dispatch
    captured: list[dict] = []
    last_cap_tick = -999.0

    def hooked_dispatch(escrow_jobs, agents, costs, blocked, routes):
        nonlocal last_cap_tick
        cooldown = 15.0 if want_selection_comp else 60.0
        min_jobs = 2 if want_selection_comp else 3
        min_agents = 1 if want_selection_comp else 2
        if len(captured) < limit and (engine.now - last_cap_tick) >= cooldown and engine.now >= 240.0:
            escrow_by_id = {j.id: j for j in escrow_jobs if j.id not in blocked}
            agent_ids = {a.id for a in agents}
            if len(escrow_by_id) >= min_jobs and len(agent_ids) >= min_agents:
                # Build exact live snapshot inputs mirroring rf_mars_engine._unified_coord_dispatch.
                deficit_urgency: dict[tuple[str, str], tuple[float, float]] = {}
                for hold_key, (stage, bay, wagon) in engine._material_held_wagons.items():
                    wid = wagon.spec.id
                    rem, queued, _ = engine._downstream_context(wagon, stage)
                    slack = engine._wagon_due(wagon) - engine.now - rem - queued
                    from amr_sched.unified_runtime.integrated_model import PROFILES
                    w = float(PROFILES[engine._repair_classes[wid]].tardiness_weight) if engine.integrated_config.class_enabled else 1.0
                    u = coord.compute_marginal_production_value(
                        {'due_date_slack_s': slack, 'tardiness_weight': w, 'on_critical_branch': True}, cfg=cfg,
                    ) / max(1e-9, cfg.r_max_s)
                    sub = engine._bogie_bay_aliases.get(stage, stage)
                    sku = str(hold_key[-1]) if isinstance(hold_key, tuple) and hold_key else ''
                    for dkey in ((sku, sub), ('', sub)):
                        if dkey not in deficit_urgency or (u, w) > deficit_urgency[dkey]:
                            deficit_urgency[dkey] = (u, w)

                claimed: set[tuple[str, str]] = set()
                job_meta: dict[int, dict] = {}
                wagon_dags: dict[int, dict] = {}
                job_relief: dict[int, float] = {}
                for jid in sorted(escrow_by_id):
                    job = escrow_by_id[jid]
                    origin_stage = engine._bogie_bay_aliases.get(job.component, job.component)
                    origin_q = len(engine.facility_queues.get((job.component, job.origin), ()))
                    origin_cap = max(1, int(engine._bay_capacities.get(origin_stage, 1)))
                    origin_pressure = min(1.0, origin_q / float(origin_cap))
                    dest_stage = engine._bogie_bay_aliases.get(job.component, job.component)
                    dest_q = len(engine.facility_queues.get((job.component, job.destination), ()))
                    dest_busy = sum(1 for (_, bay) in engine.facility_busy if bay == job.destination)
                    dest_cap = max(1, int(engine._bay_capacities.get(dest_stage, 1)))
                    dest_starving = (dest_q == 0 and dest_busy < dest_cap)
                    job_age = max(0.0, float(engine.now - job.released_s))
                    if job.phase == 'asrs_replenish':
                        meta_asrs = getattr(engine, '_asrs_job_meta', {}).get(jid, {})
                        sku = str(meta_asrs.get('sku', job.component))
                        sub = str(meta_asrs.get('subline', dest_stage))
                        dkey = (sku, sub) if (sku, sub) in deficit_urgency else ('', sub)
                        if dkey in deficit_urgency and dkey not in claimed:
                            urg, held_w = deficit_urgency[dkey]
                            claimed.add(dkey)
                        else:
                            urg = 0.25 if dest_starving else 0.0
                            held_w = 1.5
                        relief = coord.compute_marginal_production_value(
                            {'is_asrs_replenish': True, 'blocked_wagon_urgency': urg, 'dest_starving': dest_starving}, cfg=cfg,
                        )
                        job_meta[jid] = {
                            'kind': 'asrs_replenish', 'is_asrs_replenish': True,
                            'wagon_id': None, 'stage_key': dest_stage,
                            'weight': 3.0 if urg > 0.5 else held_w, 'held_urgency': urg,
                            'due_s': float(job.due_s), 'slack_s': float(job.due_s) - float(engine.now),
                            'job_age_s': job_age, 'released_s': float(job.released_s),
                            'last_kit': False, 'dest_starving': dest_starving, 'min_self_cost_s': float('inf'),
                        }
                    else:
                        jctx = engine._job_context(job)
                        wagon = engine.wagons.get(job.wagon)
                        if wagon is not None:
                            paths = engine._remaining_machine_paths(wagon)
                            max_p = max(paths.values(), default=0.0)
                            on_crit = (max_p > 0.0 and paths.get(dest_stage, 0.0) >= max_p - 1e-6)
                            unreturned = sum(1 for b in wagon.branches.values() if b.returned_s is None)
                            last_kit = (unreturned == 1 and job.phase in {'return', 'nested_return'})
                            if wagon.spec.id not in wagon_dags:
                                dag = engine._build_wagon_residual_dag(wagon)
                                wagon_dags[wagon.spec.id] = {
                                    'wagon_id': dag.wagon_id, 'due_s': dag.due_s,
                                    'tardiness_weight': dag.tardiness_weight, 'nested_blocks': dag.nested_blocks,
                                    'final_assembly_rem_s': dag.final_assembly_rem_s,
                                    'branch_rem_s': dict(dag.branch_rem_s),
                                    'branch_returned': sorted(dag.branch_returned),
                                    'branch_ready_s': dict(dag.branch_ready_s),
                                    'ref_urgency': dag.ref_urgency,
                                }
                        else:
                            on_crit, last_kit = False, False
                        slack_s = float(jctx.get('downstream_bottleneck_slack_s', float(job.due_s) - engine.now))
                        relief = coord.compute_marginal_production_value(
                            {
                                'due_date_slack_s': slack_s, 'tardiness_weight': float(jctx.get('tardiness_weight', 1.0)),
                                'on_critical_branch': on_crit, 'last_missing_kitting_branch': last_kit,
                                'origin_pressure': origin_pressure, 'dest_starving': dest_starving,
                            }, cfg=cfg,
                        )
                        job_meta[jid] = {
                            'kind': 'production', 'is_asrs_replenish': False,
                            'wagon_id': int(wagon.spec.id) if wagon is not None else None,
                            'stage_key': str(job.component),
                            'weight': float(jctx.get('tardiness_weight', 1.0)), 'held_urgency': 0.0,
                            'due_s': float(engine._wagon_due(wagon) if wagon is not None else job.due_s),
                            'slack_s': slack_s, 'job_age_s': job_age, 'released_s': float(job.released_s),
                            'last_kit': last_kit, 'dest_starving': dest_starving, 'min_self_cost_s': float('inf'),
                        }
                    job_relief[jid] = relief

                edges_ser = []
                pair_phys: dict[str, float] = {}
                pair_ivs: dict[str, list] = {}
                min_phys: dict[int, float] = {}
                for (aid, jid), sc in sorted(costs.items()):
                    if aid not in agent_ids or jid not in escrow_by_id:
                        continue
                    job = escrow_by_id[jid]
                    agent = engine.agents[aid]
                    steps = routes.get((aid, jid)) or engine._route(agent, job)
                    if not steps:
                        continue
                    empty_s, loaded_s = empty_and_loaded_lane_seconds(steps)
                    phys_s = max(1.0, float(empty_s + loaded_s) + 2.0 * float(agent.vehicle.dock_s))
                    step_res = engine._unified_step_resources(steps, engine.now)
                    ivs = amv.build_route_intervals(
                        step_res, float(engine.now),
                        origin_key=f'orig:{job.origin}', dest_key=f'dest:{job.destination}',
                        total_duration_s=phys_s, bay_hold_s=15.0,
                    )
                    pkey = f'{aid}:{jid}'
                    pair_phys[pkey] = round(phys_s, 3)
                    pair_ivs[pkey] = [[k, round(e, 3), round(l, 3)] for k, e, l in ivs]
                    if phys_s < min_phys.get(jid, float('inf')):
                        min_phys[jid] = phys_s
                    edges_ser.append({
                        'agent_id': aid, 'job_id': jid,
                        'self_cost_s': round(float(sc), 3),
                        'phys_cost_s': round(phys_s, 3),
                        'empty_travel_s': round(float(empty_s), 3),
                        'production_relief_s': round(float(job_relief[jid]), 6),
                        'job_age_s': round(float(job_meta[jid]['job_age_s']), 3),
                        'job_released_s': round(float(job.released_s), 3),
                    })

                if edges_ser:
                    e_objs = [
                        coord.JointMatchEdge(
                            agent_id=e['agent_id'], job_id=e['job_id'], self_cost_s=e['self_cost_s'],
                            empty_travel_s=e['empty_travel_s'], production_relief_s=e['production_relief_s'],
                            job_age_s=e['job_age_s'], job_released_s=e['job_released_s'],
                        )
                        for e in edges_ser
                    ]
                    m0 = coord.solve_lexicographic_joint_match(e_objs, cfg=cfg, enable_pricing=False, enable_relief=False)
                    univ = sorted({e['job_id'] for e in edges_ser})
                    for jid in univ:
                        job_meta[jid]['min_self_cost_s'] = round(min_phys.get(jid, 0.0), 3)
                    # Check resource overlap on M0 reference pairs.
                    res_seen: set[str] = set()
                    has_overlap = False
                    for a, j in m0.reference.items():
                        ks = {row[0] for row in pair_ivs.get(f'{a}:{j}', ())}
                        if res_seen & ks:
                            has_overlap = True
                            break
                        res_seen.update(ks)
                    w_counts: dict[int, int] = {}
                    for jid in univ:
                        wid = job_meta[jid]['wagon_id']
                        if wid is not None:
                            w_counts[wid] = w_counts.get(wid, 0) + 1
                    kitting_pair = any(c >= 2 for c in w_counts.values())
                    want_ok = (
                        (m0.selection_competition and m0.cardinality >= 1)
                        if want_selection_comp
                        else (m0.cardinality >= 3 and (has_overlap or kitting_pair))
                    )
                    if want_ok:
                        eff_defer = max(am_cfg.defer_penalty_s, max(pair_phys.values(), default=0.0))
                        captured.append({
                            'id': f'{regime}_{stratum}_s{seed}_t{int(engine.now)}_{len(captured):02d}',
                            'regime': regime,
                            'stratum': stratum,
                            'seed': seed,
                            'fleet_size': fleet,
                            'now_s': float(engine.now),
                            'cardinality': m0.cardinality,
                            'n_agents': len({e['agent_id'] for e in edges_ser}),
                            'n_jobs': len(univ),
                            'selection_competition': bool(m0.selection_competition),
                            'kitting_pair_present': bool(kitting_pair),
                            'has_resource_overlap': bool(has_overlap),
                            'mandatory_jobs': sorted(m0.mandatory_jobs),
                            'universe_jobs': univ,
                            'eff_defer_s': round(eff_defer, 3),
                            'edges': edges_ser,
                            'pair_phys_costs': pair_phys,
                            'pair_intervals': pair_ivs,
                            'job_meta': {str(k): job_meta[k] for k in univ},
                            'wagon_dags': {str(k): v for k, v in sorted(wagon_dags.items())},
                        })
                        last_cap_tick = float(engine.now)
        return orig_dispatch(escrow_jobs, agents, costs, blocked, routes)

    engine._unified_coord_dispatch = hooked_dispatch
    session.run(window)
    return captured


def _hydrate(snap: dict):
    now_s = float(snap['now_s'])
    dags = {
        int(k): amv.WagonResidualDag(
            wagon_id=int(v['wagon_id']), due_s=float(v['due_s']),
            tardiness_weight=float(v['tardiness_weight']), nested_blocks=bool(v['nested_blocks']),
            final_assembly_rem_s=float(v['final_assembly_rem_s']),
            branch_rem_s={bk: float(bv) for bk, bv in v['branch_rem_s'].items()},
            branch_returned=frozenset(v['branch_returned']),
            branch_ready_s={bk: float(bv) for bk, bv in v['branch_ready_s'].items()},
            ref_urgency=float(v['ref_urgency']),
        )
        for k, v in snap['wagon_dags'].items()
    }
    jmeta = {int(k): dict(v) for k, v in snap['job_meta'].items()}
    edges = tuple(
        coord.JointMatchEdge(
            agent_id=int(e['agent_id']), job_id=int(e['job_id']),
            self_cost_s=float(e['self_cost_s']), empty_travel_s=float(e['empty_travel_s']),
            production_relief_s=float(e['production_relief_s']),
            job_age_s=float(e['job_age_s']), job_released_s=float(e['job_released_s']),
        )
        for e in snap['edges']
    )
    pair_phys = {
        (int(k.split(':')[0]), int(k.split(':')[1])): float(v)
        for k, v in snap['pair_phys_costs'].items()
    }
    pair_ivs = {
        (int(k.split(':')[0]), int(k.split(':')[1])): tuple((str(r[0]), float(r[1]), float(r[2])) for r in v)
        for k, v in snap['pair_intervals'].items()
    }
    univ = tuple(int(j) for j in snap['universe_jobs'])
    mand = frozenset(int(j) for j in snap['mandatory_jobs'])
    return now_s, dags, jmeta, edges, pair_phys, pair_ivs, univ, mand, float(snap['eff_defer_s'])


def _verify_and_score(snap: dict, ordered_pairs, cfg: coord.UnifiedCoordConfig, am_cfg: amv.ActionMarginalConfig) -> float:
    now_s, dags, jmeta, edges, pair_phys, pair_ivs, univ, mand, eff_defer = _hydrate(snap)
    pairs = tuple((int(a), int(j)) for a, j in ordered_pairs)
    edge_map = {(e.agent_id, e.job_id): e for e in edges}
    m0 = coord.solve_lexicographic_joint_match(edges, cfg=cfg, enable_pricing=False, enable_relief=False)
    if len(pairs) != m0.cardinality:
        raise ValueError(f'{snap["id"]}: cardinality mismatch {len(pairs)} != {m0.cardinality}')
    if len({a for a, _ in pairs}) != len(pairs) or len({j for _, j in pairs}) != len(pairs):
        raise ValueError(f'{snap["id"]}: duplicate agent or job')
    if not mand.issubset({j for _, j in pairs}):
        raise ValueError(f'{snap["id"]}: missing mandatory aged job')
    if any(p not in edge_map for p in pairs):
        raise ValueError(f'{snap["id"]}: inadmissible edge')
    d0 = sum(edge_map[p].empty_travel_s for p in m0.reference.items())
    d_act = sum(edge_map[p].empty_travel_s for p in pairs)
    if d_act > d0 + cfg.disp_total_s + 1e-6:
        raise ValueError(f'{snap["id"]}: total displacement exceeded ({d_act} > {d0 + cfg.disp_total_s})')
    min_emp: dict[int, float] = {}
    for e in edges:
        if e.empty_travel_s < min_emp.get(e.job_id, float('inf')):
            min_emp[e.job_id] = e.empty_travel_s
    ref_emp_by_job = {j: edge_map[(a, j)].empty_travel_s for a, j in m0.reference.items()}
    for a, j in pairs:
        trip_base = max(min_emp[j], ref_emp_by_job.get(j, 0.0))
        if edge_map[(a, j)].empty_travel_s > trip_base + cfg.disp_trip_s + 1e-6:
            raise ValueError(f'{snap["id"]}: trip displacement exceeded on {(a, j)}')
    val = amv.evaluate_dag_batch_objective(
        pairs, job_meta=jmeta, wagon_dags=dags, self_costs=pair_phys,
        pair_intervals=pair_ivs, universe_jobs=univ, now_s=now_s, defer_s=eff_defer, cfg=am_cfg,
    )
    if not math.isfinite(val):
        raise ValueError(f'{snap["id"]}: nonfinite objective')
    return float(val)


def solve_live_exact_oracle(
    snap: dict, *, time_limit_s: float = 10.0,
    cfg: coord.UnifiedCoordConfig = coord.UnifiedCoordConfig(),
    am_cfg: amv.ActionMarginalConfig = amv.ActionMarginalConfig(),
) -> dict:
    """Exact CP-SAT global oracle over the full unmodified live snapshot universe."""
    started = perf_counter()
    now_s, dags, jmeta, edges, pair_phys, pair_ivs, univ, mand, eff_defer = _hydrate(snap)
    m0 = coord.solve_lexicographic_joint_match(edges, cfg=cfg, enable_pricing=False, enable_relief=False)
    k_card = m0.cardinality
    edge_map = {(e.agent_id, e.job_id): e for e in edges}
    pairs = tuple(sorted(edge_map))
    agents = sorted({a for a, _ in pairs})
    resources = sorted({k for spans in pair_ivs.values() for k, _, _ in spans})
    route_maps = {
        p: {k: (_ticks(e), _ticks(l)) for k, e, l in pair_ivs.get(p, ())}
        for p in pairs
    }

    now_t = _ticks(now_s)
    max_leave = max((l for rm in route_maps.values() for _, l in rm.values()), default=10)
    max_cost = max((_ticks(v) for v in pair_phys.values()), default=10)
    max_path = max(
        (sum(_ticks(v) for v in d.branch_rem_s.values()) + _ticks(d.final_assembly_rem_s) for d in dags.values()),
        default=10,
    )
    horizon = now_t + k_card * max(1, max_leave) + max_cost + _ticks(eff_defer) + max_path + 500

    model = cp_model.CpModel()
    chosen = {p: model.NewBoolVar(f'x_{p[0]}_{p[1]}') for p in pairs}
    for aid in agents:
        model.Add(sum(chosen[p] for p in pairs if p[0] == aid) <= 1)

    selected = {}
    ranks = {}
    for idx, jid in enumerate(univ):
        selected[jid] = model.NewBoolVar(f'sel_{jid}')
        model.Add(sum(chosen[p] for p in pairs if p[1] == jid) == selected[jid])
        if jid in mand:
            model.Add(selected[jid] == 1)
        ranks[jid] = model.NewIntVar(0, k_card + len(univ), f'rank_{jid}')
        model.Add(ranks[jid] < k_card).OnlyEnforceIf(selected[jid])
        model.Add(ranks[jid] == k_card + idx).OnlyEnforceIf(selected[jid].Not())
    model.Add(sum(selected.values()) == k_card)
    model.AddAllDifferent(list(ranks.values()))

    # Exact displacement guard matching online feasibility.
    d0 = sum(edge_map[p].empty_travel_s for p in m0.reference.items())
    model.Add(sum(_ticks(edge_map[p].empty_travel_s) * chosen[p] for p in pairs) <= _ticks(d0 + cfg.disp_total_s))
    min_emp: dict[int, float] = {}
    for e in edges:
        if e.empty_travel_s < min_emp.get(e.job_id, float('inf')):
            min_emp[e.job_id] = e.empty_travel_s
    ref_emp_by_job = {j: edge_map[(a, j)].empty_travel_s for a, j in m0.reference.items()}
    for p in pairs:
        trip_base = max(min_emp[p[1]], ref_emp_by_job.get(p[1], 0.0))
        if edge_map[p].empty_travel_s > trip_base + cfg.disp_trip_s + 1e-8:
            model.Add(chosen[p] == 0)

    intervals = {r: [] for r in resources}
    res_spans = {}
    delays = []
    costs = []
    deliveries = {}
    for jid in univ:
        jpairs = [p for p in pairs if p[1] == jid]
        delay = model.NewIntVar(0, horizon, f'd_{jid}')
        model.Add(delay == 0).OnlyEnforceIf(selected[jid].Not())
        delays.append(delay)
        cost_v = model.NewIntVar(0, max_cost + 1, f'c_{jid}')
        model.Add(cost_v == sum(_ticks(pair_phys[p]) * chosen[p] for p in jpairs))
        costs.append(cost_v)
        deliveries[jid] = model.NewIntVar(0, horizon * 2, f'deliv_{jid}')
        model.Add(deliveries[jid] == now_t + delay + cost_v).OnlyEnforceIf(selected[jid])
        model.Add(
            deliveries[jid] == now_t + _ticks(eff_defer + float(jmeta[jid].get('min_self_cost_s', 0.0)))
        ).OnlyEnforceIf(selected[jid].Not())
        for res in resources:
            apairs = [p for p in jpairs if res in route_maps[p]]
            if not apairs:
                continue
            act = model.NewBoolVar(f'act_{jid}_{res}')
            model.Add(act == sum(chosen[p] for p in apairs))
            ent = sum(route_maps[p][res][0] * chosen[p] for p in apairs)
            lve = sum(route_maps[p][res][1] * chosen[p] for p in apairs)
            st = model.NewIntVar(0, horizon * 2, f'st_{jid}_{res}')
            en = model.NewIntVar(0, horizon * 2, f'en_{jid}_{res}')
            sz = model.NewIntVar(0, max_leave + 1, f'sz_{jid}_{res}')
            model.Add(st == delay + ent)
            model.Add(en == delay + lve)
            model.Add(sz == lve - ent)
            intervals[res].append(model.NewOptionalIntervalVar(st, sz, en, act, f'iv_{jid}_{res}'))
            res_spans[(jid, res)] = (act, st, en)

    for i, ji in enumerate(univ):
        for jj in univ[i + 1:]:
            shared_res = [r for r in resources if (ji, r) in res_spans and (jj, r) in res_spans]
            if not shared_res:
                continue
            before = model.NewBoolVar(f'bef_{ji}_{jj}')
            model.Add(ranks[ji] < ranks[jj]).OnlyEnforceIf(before)
            model.Add(ranks[ji] > ranks[jj]).OnlyEnforceIf(before.Not())
            for r in shared_res:
                ai, si, ei = res_spans[(ji, r)]
                aj, sj, ej = res_spans[(jj, r)]
                model.Add(sj >= ei).OnlyEnforceIf([before, ai, aj])
                model.Add(si >= ej).OnlyEnforceIf([before.Not(), ai, aj])

    for ivs in intervals.values():
        if len(ivs) >= 2:
            model.AddNoOverlap(ivs)

    def maximum(name, exprs):
        v = model.NewIntVar(0, horizon * 3, name)
        model.AddMaxEquality(v, exprs)
        return v

    terms = []
    for wid in sorted(dags):
        dag = dags[wid]

        def ready(stage):
            s_dels = [
                deliveries[jid] for jid in univ
                if not jmeta[jid].get('is_asrs_replenish', False)
                and jmeta[jid].get('wagon_id') == wid
                and jmeta[jid].get('stage_key') == stage
            ]
            base_r = max(now_t, _ticks(dag.branch_ready_s.get(stage, now_s)))
            if not s_dels:
                return base_r
            return maximum(f'w{wid}_{stage}_r', [base_r, *s_dels])

        def rem(stage):
            return _ticks(max(0.0, dag.branch_rem_s.get(stage, 0.0)))

        if dag.nested_blocks:
            if 'bogie' in dag.branch_returned:
                bogie = now_t
            else:
                td = ready('bogie_disassemble') + rem('bogie_disassemble')
                core = maximum(f'w{wid}_core', [td, ready('bogie_core')]) + rem('bogie_core')
                wheel = now_t if 'wheelset' in dag.branch_returned else (
                    maximum(f'w{wid}_wheel', [td, ready('wheelset')]) + rem('wheelset')
                )
                bogie = maximum(
                    f'w{wid}_bogie', [core, wheel, ready('bogie_reassemble'), ready('bogie')]
                ) + rem('bogie_reassemble')
            b_ends = [bogie]
            for st in ('coupler', 'brake', 'brake_valve'):
                b_ends.append(now_t if st in dag.branch_returned else ready(st) + rem(st))
        else:
            b_ends = [
                now_t if st in dag.branch_returned else ready(st) + rem(st)
                for st in ('bogie', 'wheelset', 'coupler', 'brake', 'brake_valve')
            ]

        comp = maximum(f'w{wid}_comp', [*b_ends, ready('assembly')]) + _ticks(dag.final_assembly_rem_s)
        due_t = _ticks(dag.due_s)
        tard = maximum(f'w{wid}_tard', [0, comp - due_t])
        pre_t = model.NewIntVar(0, max(0, horizon * 3), f'w{wid}_pre')
        # Match evaluate_dag_batch_objective: pre_tard = max(0, min(comp, due) - now)
        if due_t <= now_t:
            model.Add(pre_t == 0)
        else:
            min_cd = model.NewIntVar(0, horizon * 3, f'w{wid}_mcd')
            model.AddMinEquality(min_cd, [comp, due_t])
            model.AddMaxEquality(pre_t, [0, min_cd - now_t])
        w = Fraction(str(round(max(1.0, dag.tardiness_weight), 6)))
        u = Fraction(str(round(dag.ref_urgency, 6)))
        terms.append((w, tard))
        terms.append((Fraction(str(am_cfg.dag_slack_weight)) * w * u, pre_t))

    for jid in univ:
        if jmeta[jid].get('is_asrs_replenish', False):
            w_a = Fraction(str(round(max(1.0, float(jmeta[jid].get('weight', 1.0))), 6)))
            u_a = Fraction(str(round(float(jmeta[jid].get('held_urgency', 0.0)), 6)))
            if u_a > 0:
                a_el = model.NewIntVar(0, horizon * 2, f'asrs_el_{jid}')
                model.AddMaxEquality(a_el, [0, deliveries[jid] - now_t])
                terms.append((Fraction(str(am_cfg.beta_asrs)) * w_a * u_a, a_el))

    terms.extend((Fraction(str(am_cfg.delay_weight)), d) for d in delays)
    terms.extend((Fraction(str(am_cfg.self_cost_weight)), c) for c in costs)
    terms.extend((Fraction(str(am_cfg.delay_weight)) * _ticks(eff_defer), 1 - selected[j]) for j in univ)

    denom = math.lcm(*(c.denominator for c, _ in terms)) if terms else 1
    # Keep integer coefficients bounded cleanly (round to 1e-4 precision if lcm explodes).
    if denom > 10_000:
        denom = 10_000
        model.Minimize(sum(round(float(c) * denom) * v for c, v in terms))
    else:
        model.Minimize(sum(int(c * denom) * v for c, v in terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status_code = solver.Solve(model)
    status = solver.StatusName(status_code)
    out = {
        'status': status,
        'optimal': status_code == cp_model.OPTIMAL,
        'solve_ms': round(1000.0 * (perf_counter() - started), 3),
        'solver_wall_ms': round(1000.0 * solver.WallTime(), 3),
        'time_limit_s': float(time_limit_s),
        'bound_scope': BOUND_SCOPE,
        'f': None,
        'best_bound_f': None,
        'ordered_pairs': None,
        'independently_verified': False,
    }
    if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        sched = sorted((p for p in pairs if solver.Value(chosen[p])), key=lambda p: solver.Value(ranks[p[1]]))
        eval_f = _verify_and_score(snap, sched, cfg, am_cfg)
        lb_f = solver.BestObjectiveBound() / (SCALE * denom)
        out.update(
            f=round(eval_f, 6),
            best_bound_f=round(min(lb_f, eval_f), 6),
            ordered_pairs=[list(p) for p in sched],
            independently_verified=True,
        )
    elif solver.BestObjectiveBound() > 0:
        out['best_bound_f'] = round(solver.BestObjectiveBound() / (SCALE * denom), 6)
    return out


def evaluate_snapshot(snap: dict, oracle: dict) -> dict:
    cfg = coord.UnifiedCoordConfig()
    am_cfg = amv.ActionMarginalConfig()
    now_s, dags, jmeta, edges, pair_phys, pair_ivs, univ, mand, eff_defer = _hydrate(snap)
    edge_map = {(e.agent_id, e.job_id): e for e in edges}
    rho_by_job = {e.job_id: e.production_relief_s for e in edges}
    m0 = coord.solve_lexicographic_joint_match(edges, cfg=cfg, enable_pricing=False, enable_relief=False)
    ref_pairs = tuple(sorted(
        m0.reference.items(),
        key=lambda p: (
            0 if jmeta[p[1]]['job_age_s'] >= cfg.aged_threshold_s else 1,
            float(jmeta[p[1]]['due_s']), edge_map[p].self_cost_s, p[0], p[1],
        ),
    ))
    common = dict(
        edges=edge_map, job_meta=jmeta, wagon_dags=dags,
        self_costs=pair_phys, pair_intervals=pair_ivs,
        universe_jobs=univ, mandatory_jobs=mand, now_s=now_s,
        disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
        defer_s=eff_defer, cfg=am_cfg,
        selection_competition=bool(snap['selection_competition']),
    )

    # Precompute CAMV action_saving_s edges once.
    max_phys_by_job: dict[int, float] = {}
    for (_, jid), ps in pair_phys.items():
        if ps > max_phys_by_job.get(jid, 0.0):
            max_phys_by_job[jid] = ps
    action_edges = []
    for e in edges:
        meta = jmeta[e.job_id]
        wid = meta['wagon_id']
        dag = dags.get(wid) if wid is not None else None
        saving, _ = amv.compute_action_marginal_saving(
            dag, stage_key=str(meta['stage_key']),
            physical_delivery_s=pair_phys[(e.agent_id, e.job_id)],
            ref_slow_delivery_s=max_phys_by_job[e.job_id], now_s=now_s,
            last_missing_kitting=bool(meta.get('last_kit', False)),
            dest_starving=bool(meta.get('dest_starving', False)),
            is_asrs_replenish=bool(meta.get('is_asrs_replenish', False)),
            held_weight=float(meta.get('weight', 1.0)),
            held_urgency=float(meta.get('held_urgency', 0.0)),
            cfg=am_cfg,
        )
        action_edges.append(replace(e, action_saving_s=saving))

    results: dict[str, dict] = {}

    def record(name: str, pairs, solve_ms: float, outcome=None):
        val = _verify_and_score(snap, pairs, cfg, am_cfg)
        entry = {
            'f': round(val, 6),
            'solve_ms': round(solve_ms, 4),
            'evals_used': outcome.evals_used if outcome is not None else 0,
            'n_objective': outcome.n_objective if outcome is not None else 0,
            'n_lower_bound': outcome.n_lower_bound if outcome is not None else 0,
            'budget_exhausted': outcome.budget_exhausted if outcome is not None else False,
            'sequencing_optimality_proven': outcome.sequencing_optimality_proven if outcome is not None else False,
        }
        results[name] = entry

    # Static baselines
    t0 = perf_counter()
    record('EDD_ref', ref_pairs, 1000.0 * (perf_counter() - t0))

    t0 = perf_counter()
    mj = coord.solve_lexicographic_joint_match(edges, cfg=cfg, enable_pricing=False, enable_relief=True)
    j_ord = tuple(sorted(
        mj.selected.items(),
        key=lambda p: (
            0 if jmeta[p[1]]['job_age_s'] >= cfg.aged_threshold_s else 1,
            -rho_by_job[p[1]], edge_map[p].self_cost_s, p[0], p[1],
        ),
    ))
    record('C_joint_no_price', j_ord, 1000.0 * (perf_counter() - t0))

    # Matched-budget sweep across {64, 128, 256, 512}
    for b in BUDGETS:
        t0 = perf_counter()
        out = repair.run_ils_rh_competitor(ref_pairs, ref_pairs, max_evals=b, **common)
        record(f'B_ils_rh_e{b}', out.pairs, 1000.0 * (perf_counter() - t0), out)

        t0 = perf_counter()
        out = repair.run_m0_bnb_repair(ref_pairs, allow_kitting_swaps=False, max_evals=b, **common)
        record(f'M0_BnB_e{b}', out.pairs, 1000.0 * (perf_counter() - t0), out)

        t0 = perf_counter()
        out = repair.run_m0_bnb_repair(ref_pairs, allow_kitting_swaps=True, max_evals=b, **common)
        record(f'M0_BnB_swap_e{b}', out.pairs, 1000.0 * (perf_counter() - t0), out)

        t0 = perf_counter()
        mc = coord.solve_lexicographic_joint_match(
            action_edges, cfg=cfg, enable_pricing=False, enable_relief=True, enable_action_loss=True,
        )
        c_inc = tuple(sorted(
            mc.selected.items(),
            key=lambda p: (
                0 if jmeta[p[1]]['job_age_s'] >= cfg.aged_threshold_s else 1,
                -rho_by_job[p[1]], edge_map[p].self_cost_s, p[0], p[1],
            ),
        ))
        out = repair.run_camv_bounded_repair(c_inc, ref_pairs, max_evals=b, **common)
        record(f'CAMV_RH_e{b}', out.pairs, 1000.0 * (perf_counter() - t0), out)

    # CP-SAT rolling-horizon controls
    for tag, kw in (
        ('B_cpsat_rh_5ms', {'time_limit_s': 0.005, 'deterministic_budget': False}),
        ('B_cpsat_rh_20ms', {'time_limit_s': 0.020, 'deterministic_budget': False}),
        ('B_cpsat_rh_det', {'deterministic_budget': True, 'deterministic_limit': 0.01}),
    ):
        t0 = perf_counter()
        out = repair.run_cpsat_rh_competitor(ref_pairs, ref_pairs, **kw, **common)
        record(tag, out.pairs, 1000.0 * (perf_counter() - t0), out)

    # Tighten U across oracle + all independently verified competitors (zero survivorship bias).
    all_fs = [v['f'] for v in results.values()]
    if oracle['f'] is not None:
        all_fs.append(oracle['f'])
    u_tight = min(all_fs)
    lb_cert = oracle['best_bound_f']
    for name, entry in results.items():
        h = entry['f']
        gap_lb = max(0.0, h - u_tight)
        gap_ub = max(0.0, h - lb_cert) if lb_cert is not None else None
        entry['gap_abs_lb'] = round(gap_lb, 6)
        entry['gap_abs_ub'] = round(gap_ub, 6) if gap_ub is not None else None
        entry['gap_pct_lb'] = round(100.0 * gap_lb / max(1e-6, u_tight), 4)
        entry['gap_pct_ub'] = round(100.0 * gap_ub / max(1e-6, lb_cert), 4) if (gap_ub is not None and lb_cert and lb_cert > 0) else None
        if oracle['optimal'] and oracle['f'] is not None:
            g = max(0.0, h - oracle['f'])
            entry['exact_gap_pct'] = round(100.0 * g / max(1e-6, oracle['f']), 4)
            entry['exact_hit'] = int(g <= 0.5)
        else:
            entry['exact_gap_pct'] = None
            entry['exact_hit'] = None
    return {'tightened_upper_bound_f': round(u_tight, 6), 'algorithms': results}


def _summarize_group(rows: list[dict], algo_names: list[str]) -> dict:
    cert_rows = [r for r in rows if r['oracle']['optimal']]
    out = {
        'n_total': len(rows),
        'n_certified_optimal': len(cert_rows),
        'certification_rate': round(len(cert_rows) / len(rows), 4) if rows else 0.0,
        'algorithms': {},
    }
    for name in algo_names:
        all_e = [r['evaluation']['algorithms'][name] for r in rows]
        cert_e = [r['evaluation']['algorithms'][name] for r in cert_rows]
        ub_vals = [e['gap_pct_ub'] for e in all_e if e['gap_pct_ub'] is not None]
        lb_vals = [e['gap_pct_lb'] for e in all_e]
        ms_vals = sorted(e['solve_ms'] for e in all_e)
        p95_ms = ms_vals[max(0, math.ceil(0.95 * len(ms_vals)) - 1)] if ms_vals else 0.0
        out['algorithms'][name] = {
            'certified_mean_gap_pct': round(statistics.mean(e['exact_gap_pct'] for e in cert_e), 4) if cert_e else None,
            'certified_max_gap_pct': round(max(e['exact_gap_pct'] for e in cert_e), 4) if cert_e else None,
            'certified_exact_hits': sum(int(e['exact_hit']) for e in cert_e),
            'all_mean_gap_pct_lb': round(statistics.mean(lb_vals), 4) if lb_vals else None,
            'all_mean_gap_pct_ub': round(statistics.mean(ub_vals), 4) if ub_vals else None,
            'median_solve_ms': round(statistics.median(ms_vals), 4) if ms_vals else 0.0,
            'p95_solve_ms': round(p95_ms, 4),
            'mean_evals_used': round(statistics.mean(e['evals_used'] for e in all_e), 2) if all_e else 0.0,
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-json', type=Path, required=True)
    parser.add_argument('--n-nominal', type=int, default=24)
    parser.add_argument('--n-constrained', type=int, default=24)
    parser.add_argument('--oracle-time-limit-s', type=float, default=10.0)
    args = parser.parse_args()

    hashes_before = _source_hashes()
    snapshots: list[dict] = []

    # 1. Extract nominal fleet snapshots across 4 strata.
    nom_plan = [
        ('R1_19', 13101), ('R1_19', 13102), ('R1_19', 13103),
        ('R5_Cal_20_Tight', 13301), ('R5_Cal_20_Tight', 13302), ('R5_Cal_20_Tight', 13303),
        ('S3_HeavyReworkSurge_Tight', 13401), ('S3_HeavyReworkSurge_Tight', 13402), ('S3_HeavyReworkSurge_Tight', 13403),
        ('S4_TightStock_Supply', 13501), ('S4_TightStock_Supply', 13502), ('S4_TightStock_Supply', 13503),
    ]
    per_run = max(2, math.ceil(args.n_nominal / len(nom_plan)))
    for st, sd in nom_plan:
        if len(snapshots) >= args.n_nominal:
            break
        got = _extract_from_trajectory(
            regime='nominal_fleet', stratum=st, seed=sd, fleet_override=None,
            want_selection_comp=False, limit=min(per_run, args.n_nominal - len(snapshots)),
            horizon_s=10800,
        )
        snapshots.extend(got)

    # 2. Extract constrained-fleet snapshots with genuine feasible selection_competition.
    con_plan = [
        ('R1_19', 13101, 5), ('R1_19', 13102, 5), ('R1_19', 13103, 6),
        ('S3_HeavyReworkSurge_Tight', 13401, 5), ('S3_HeavyReworkSurge_Tight', 13402, 6), ('S3_HeavyReworkSurge_Tight', 13403, 5),
        ('R5_Cal_20_Tight', 13301, 5), ('R5_Cal_20_Tight', 13302, 6), ('R5_Cal_20_Tight', 13303, 5),
        ('S4_TightStock_Supply', 13501, 5), ('S4_TightStock_Supply', 13502, 6), ('S4_TightStock_Supply', 13503, 5),
    ]
    con_snaps: list[dict] = []
    per_con = max(3, math.ceil(args.n_constrained / len(con_plan)))
    for st, sd, fl in con_plan:
        if len(con_snaps) >= args.n_constrained:
            break
        got = _extract_from_trajectory(
            regime='constrained_fleet', stratum=st, seed=sd, fleet_override=fl,
            want_selection_comp=True, limit=min(per_con, args.n_constrained - len(con_snaps)),
            horizon_s=10800,
        )
        con_snaps.extend(got)
    snapshots.extend(con_snaps)

    # Freeze snapshot manifest BEFORE solving!
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    snap_manifest_path = args.out_json.with_suffix('.snapshots.json')
    snap_manifest_path.write_text(json.dumps({
        'n_snapshots': len(snapshots),
        'n_nominal': sum(1 for s in snapshots if s['regime'] == 'nominal_fleet'),
        'n_constrained': sum(1 for s in snapshots if s['regime'] == 'constrained_fleet'),
        'n_selection_competition': sum(1 for s in snapshots if s['selection_competition']),
        'n_kitting_pair_present': sum(1 for s in snapshots if s['kitting_pair_present']),
        'ortools_version': ortools.__version__,
        'source_sha256': hashes_before,
        'snapshots': snapshots,
    }, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f'FROZE {len(snapshots)} LIVE SNAPSHOTS -> {snap_manifest_path} '
          f'(sel_comp={sum(s["selection_competition"] for s in snapshots)}, '
          f'kitting={sum(s["kitting_pair_present"] for s in snapshots)})', flush=True)

    rows = []
    for idx, snap in enumerate(snapshots, start=1):
        oracle = solve_live_exact_oracle(snap, time_limit_s=args.oracle_time_limit_s)
        ev = evaluate_snapshot(snap, oracle)
        rows.append({
            'id': snap['id'],
            'regime': snap['regime'],
            'stratum': snap['stratum'],
            'seed': snap['seed'],
            'fleet_size': snap['fleet_size'],
            'now_s': snap['now_s'],
            'cardinality': snap['cardinality'],
            'n_agents': snap['n_agents'],
            'n_jobs': snap['n_jobs'],
            'selection_competition': snap['selection_competition'],
            'kitting_pair_present': snap['kitting_pair_present'],
            'oracle': oracle,
            'evaluation': ev,
        })
        print(f'[{idx}/{len(snapshots)}] {snap["id"]} K={snap["cardinality"]} J={snap["n_jobs"]} '
              f'selComp={snap["selection_competition"]} kit={snap["kitting_pair_present"]} '
              f'oracle={oracle["status"]}({oracle["solve_ms"]:.0f}ms)', flush=True)

    algo_names = list(rows[0]['evaluation']['algorithms'].keys()) if rows else []
    summary = {
        'overall': _summarize_group(rows, algo_names),
        'by_regime': {
            reg: _summarize_group([r for r in rows if r['regime'] == reg], algo_names)
            for reg in ('nominal_fleet', 'constrained_fleet')
        },
        'by_selection_competition': {
            'false': _summarize_group([r for r in rows if not r['selection_competition']], algo_names),
            'true': _summarize_group([r for r in rows if r['selection_competition']], algo_names),
        },
        'by_kitting_pair': {
            'false': _summarize_group([r for r in rows if not r['kitting_pair_present']], algo_names),
            'true': _summarize_group([r for r in rows if r['kitting_pair_present']], algo_names),
        },
    }

    hashes_after = _source_hashes()
    if hashes_before != hashes_after:
        raise RuntimeError('Source files mutated during live exact oracle benchmark')

    report = {
        'study': 'stage_f_live_extracted_exact_oracle',
        'ortools_version': ortools.__version__,
        'oracle_time_limit_s': args.oracle_time_limit_s,
        'budgets': list(BUDGETS),
        'bound_scope': BOUND_SCOPE,
        'source_sha256': hashes_before,
        'summary': summary,
        'instances': rows,
    }
    args.out_json.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    ov = summary['overall']
    print(f'\nLIVE ORACLE SUMMARY: {ov["n_certified_optimal"]}/{ov["n_total"]} OPTIMAL '
          f'({ov["certification_rate"]*100:.1f}%)', flush=True)
    for name in ('EDD_ref', 'C_joint_no_price', 'B_ils_rh_e256', 'M0_BnB_e256',
                 'M0_BnB_swap_e256', 'CAMV_RH_e256', 'B_cpsat_rh_5ms', 'B_cpsat_rh_20ms', 'B_cpsat_rh_det'):
        if name in ov['algorithms']:
            a = ov['algorithms'][name]
            print(f'  {name:18s} cert_gap={a["certified_mean_gap_pct"]}% '
                  f'all_ub={a["all_mean_gap_pct_ub"]}% hits={a["certified_exact_hits"]}/{ov["n_certified_optimal"]} '
                  f'med={a["median_solve_ms"]:.2f}ms p95={a["p95_solve_ms"]:.2f}ms evals={a["mean_evals_used"]:.1f}')


if __name__ == '__main__':
    main()
