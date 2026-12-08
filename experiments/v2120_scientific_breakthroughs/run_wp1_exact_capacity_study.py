"""Run the WP1 integer-calendar reference and paired fixed-layout online probes."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from time import perf_counter

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES
from amr_sched.rf_mars.hetero_fleet import VehicleClass
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.exact_fixed_layout_cpsat import (
    A0, REPLAY_SCOPE, ExactFixedLayoutProblem, ExactVehicle, solve_exact_fixed_layout,
)
from amr_sched.unified_runtime.fixed_layout_capacity import (
    CHAIN, RETURN, CapacityDecomposition, FixedLayoutCapacityAnalyzer, ODDemand,
)
from amr_sched.unified_runtime.map_maturity import dock_ids
from amr_sched.unified_runtime.models import plain
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import ScenarioSpec
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    arm_options, digest, dump, scenario,
)

OUTPUT = Path(__file__).with_name('wp1_exact_capacity_study.json')
M2_MAPS = ('railway03_slp', 'Workshop-B', 'Workshop-E', 'unseen_comb_yard', 'unseen_u_depot')
FULL_MAPS = ('Workshop-B', 'Workshop-E', 'unseen_comb_yard', 'unseen_u_depot', 'railway03_slp', 'MAP01_v2', 'Workshop-F')
SEED = 10021
MOTIF_CLASS = VehicleClass('MotifCarrier', 2.0, 2.0, 1, 1, 2, frozenset({'brake_valve'}))
LIGHT_CLASS = next(c for c in NON_NESTED_CLASSES if c.name == 'Light_Flat_AGV')


def _node(key, x, y, kind, slots=1):
    return dict(id=key, x=x, y=y, kind=kind, capacity=dict(slots=slots, units=slots))


def _edge(a, b, length, *, two_way=True, slots=1):
    return dict(id=f'{a}_{b}', physical_path_id=f'{a}_{b}', source=a, target=b, length_m=length,
                speed_limit_mps=2, two_way=two_way, capacity=slots, max_vehicle_units=1)


def _motif(name, nodes, edges, *, follow=()):
    bundle = {'G3': {'headway_following': follow}} if follow else {}
    return ScenarioSpec(scenario_id=name, bounds_m=(80, 50), nodes=nodes, edges=edges, runtime_bundle=bundle)


def _demands(pairs):
    return tuple(ODDemand(a, b, component='brake_valve') for a, b in pairs)


def motif_definitions():
    left = _node('a', 10, 10, 'dock')
    right = _node('b', 30, 10, 'dock')
    parks = (_node('park_l', 10, 5, 'staging', 2), _node('park_r', 30, 5, 'staging'))
    spurs = (_edge('park_l', 'a', 2), _edge('park_r', 'b', 2))
    opposing = _demands((('a', 'b'), ('b', 'a')))
    convoy = _motif('motif_follow_convoy', (left, right, *parks), (*spurs, _edge('a', 'b', 16, slots=3)),
                    follow=({'id': 'corridor', 'physical_path_ids': ('a_b',), 'headway_s': 3},))
    bridge = _motif('motif_exclusive_reversal', (left, right, *parks), (*spurs, _edge('a', 'b', 8)))
    loop_nodes = (left, right, _node('c', 20, 20, 'dock'), _node('entrance', 10, 5, 'buffer'),
                  _node('park', 10, 1, 'staging', 3))
    loop_edges = (_edge('park', 'entrance', 8), _edge('entrance', 'a', 3),
                  _edge('a', 'b', 3, two_way=False), _edge('b', 'c', 3, two_way=False),
                  _edge('c', 'a', 3, two_way=False))
    loop = _motif('motif_continuous_chaining', loop_nodes, loop_edges)
    buffer = _motif('motif_buffer_blocking', (left, right, _node('x', 20, 10, 'buffer'),
                    _node('park_w', 20, 5, 'staging', 4)),
                    (_edge('a', 'x', 3), _edge('x', 'b', 3), _edge('x', 'park_w', 2)))
    return ((convoy, 3, opposing, (4, 4), 88), (bridge, 3, opposing, (4, 4), 102),
            (loop, 3, _demands((('a', 'b'), ('b', 'c'), ('c', 'a'))), (3, 3, 3), 48),
            (buffer, 4, opposing, (4, 4), 125))


class _Online(RFMarsEngine):
    def __init__(self, spec, fleet, horizon, arm, vehicle=None, mode=CHAIN, physical_feedback=False):
        self._study_vehicle = vehicle
        options = arm_options(A0.value, arm)
        if mode == RETURN:
            options.update(dispatch_chaining=False, enable_smart_chaining=False, enable_fixed_layout_convoy=False)
        super().__init__(spec, Workload(()), RunConfig(seed=SEED, fleet_size=fleet, horizon_s=horizon),
                         traffic_native=False, reservation_backend='python_fallback',
                         physical_feedback=physical_feedback, fleet_model='non_nested_5class', **options)

    def _fleet_mix(self, size):
        return (self._study_vehicle,) * size if self._study_vehicle is not None else super()._fleet_mix(size)


def _run_online(engine, demands, limits, mode):
    # All finite offers are available at time zero in both online and exact models.
    job_od = {}
    for round_index in range(max(limits)):
        for i, (demand, offered) in enumerate(zip(demands, limits, strict=True)):
            if round_index < offered:
                engine._create_job(demand.component, demand.sources[0], demand.targets[0], 'saturated')
                job_od[engine.jobs[-1].id] = i
    engine._settle()
    engine._advance_to(engine.config.horizon_s)
    deliveries = Counter(job_od[job.id] for job in engine.jobs if job.delivered_s is not None)
    predecessors = {event[3]: event[2] for event in engine.event_log if event[1] == 'chained_dispatch'}
    closed, seen = Counter(), set()
    for _, milestone, job_id, *_ in engine.event_log:
        if milestone != 'home':
            continue
        while job_id in job_od and job_id not in seen:
            seen.add(job_id)
            closed[job_od[job_id]] += 1
            job_id = predecessors.get(job_id)
    by_od = tuple(deliveries[i] for i in range(len(demands)))
    closed_by_od = tuple(closed[i] for i in range(len(demands)))
    weights = tuple(int(d.weight) for d in demands)
    counted = closed_by_od if mode == RETURN else by_od
    batches = min(n // r for n, r in zip(counted, weights, strict=True))
    safety = dict(collisions=engine.collisions, headway_violations=engine.headway_violations,
                  exclusive_violations=engine.exclusive_violations, deadlocks=len(engine.monitor.deadlocks))
    if any(safety.values()):
        raise AssertionError(f'Unsafe online probe {engine.topology.name}: {safety}')
    return dict(l2_jph=batches * sum(weights) * 3600 / engine.config.horizon_s,
                deliveries_by_od=by_od, closed_deliveries_by_od=closed_by_od, batches=batches, safety=safety,
                chained_dispatches=engine._chained_dispatches)


def _fleet(engine):
    return tuple(ExactVehicle(a.vehicle, a.home) for a in engine.agents)


def _row(spec, fleet, demands, limits, horizon, *, time_limit, vehicle=None, mode=CHAIN, m1=False,
         compressed=False, slot_cap=None, extraction=None):
    started = perf_counter()
    b0 = _Online(spec, fleet, horizon, 'B0', vehicle, mode)
    b3 = None if m1 else _Online(spec, fleet, horizon, 'B3', vehicle, mode)
    if b3 is not None and _fleet(b0) != _fleet(b3):
        raise AssertionError('Online baselines differ in fleet or initial placement')
    problem = ExactFixedLayoutProblem(spec, _fleet(b0), horizon, demands, mode, all_simple_paths=m1,
                                      job_limits=limits, max_jobs_per_vehicle=slot_cap, event_compressed=compressed)
    bound = FixedLayoutCapacityAnalyzer().analyze(spec, runtime=b0, od_demands=demands, chaining_mode=mode,
                                                   finite_horizon_s=horizon)
    online_b0 = _run_online(b0, demands, limits, mode)
    online_b3 = _run_online(b3, demands, limits, mode) if b3 is not None else None
    result = solve_exact_fixed_layout(problem, time_limit_s=time_limit)
    baseline = bound.u2_strengthened_math_ub_jph
    analytical = bound.decomposition.u_tight_jph
    u_best = min(analytical, result.finite_offer_ub) if result.finite_offer_ub is not None else analytical
    replay = result.replay
    online = max(online_b0['l2_jph'], online_b3['l2_jph'] if online_b3 else 0)
    replayed = replay.l2_kit_jph if replay else None
    decomposition = CapacityDecomposition.from_evidence(
        baseline, u_best, online, replayed, result.solver_bound_scope,
        same_scope=bound.decomposition.upper_bound_tightening_jph is not None)
    initial_fleet = plain(problem.fleet)
    for member in initial_fleet:
        member['vehicle_class']['compatible'] = sorted(member['vehicle_class']['compatible'])
    return dict(scenario_id=spec.scenario_id, source_scenario=extraction['parent'] if extraction else spec.scenario_id,
                authority=A0.value, chaining_mode=mode, fleet=fleet, initial_fleet=initial_fleet, horizon_s=horizon,
                od_demands=plain(demands), job_limits=limits, time_step_s=1, all_simple_paths=m1, k_paths=problem.k_paths,
                event_compressed=compressed, execution_slots=result.execution_slots, time_limit_s=time_limit,
                binding_choke=bound.binding_choke, u1=bound.u1_structural_cut_jph, u2_v211=baseline, u_tight=analytical, u_best=u_best,
                solver_ub=result.solver_ub, solver_bound_scope=result.solver_bound_scope, finite_offer_ub=result.finite_offer_ub,
                l_replayed=replayed,
                l_online_b0=online_b0['l2_jph'], l_online_b3=online_b3['l2_jph'] if online_b3 else None,
                l_ref=decomposition.l_ref_jph, proven_scheduling_headroom=decomposition.proven_scheduling_headroom_jph,
                unresolved_gap_width=decomposition.unresolved_gap_width_jph,
                upper_bound_tightening=decomposition.upper_bound_tightening_jph,
                replay_verified=replay is not None, replay_errors=0, status=result.status,
                residual_gap=result.residual_gap, wall_s=perf_counter() - started, solver_wall_s=result.solver_wall_s,
                global_offer_ceiling_attained=result.global_offer_ceiling_attained, extraction=extraction,
                replay=asdict(replay) if replay else None, online_b0=online_b0, online_b3=online_b3,
                certificates=plain(bound.certificates), trajectories=plain(result.trajectories))


def _shortest(adjacency, start, target):
    queue = deque([start])
    paths = {start: (start,)}
    while queue:
        node = queue.popleft()
        if node == target:
            return paths[node]
        for next_node in adjacency.get(node, ()):
            if next_node not in paths:
                paths[next_node] = (*paths[node], next_node)
                queue.append(next_node)
    return ()


def _dock_pair(engine):
    spec = engine._fixed_layout_spec
    docks = [n for n in dock_ids(spec) if n in engine.topology.nodes and n not in engine.topology.staging]
    carrier = engine.agents[0].vehicle
    home = engine.agents[0].home
    # Traffic centrality of the authored lane among mutually reachable local OD paths.
    paths = []
    centrality = Counter()
    for a, b in combinations(docks, 2):
        ab = engine.router.path(carrier, a, b, state='loaded')
        ba = engine.router.path(carrier, b, a, state='loaded')
        out = engine.router.path(carrier, home, a)
        back = engine.router.path(carrier, a, home)
        if ab and ba and out and back:
            common = set(arc.resource for arc in ab) & {arc.resource for arc in ba}
            shared = common or {arc.resource for arc in (*ab, *ba)}
            centrality.update(shared)
            paths.append((a, b, ab, ba, shared))
    if not paths:
        raise ValueError(f'{spec.scenario_id} has no eligible opposing dock pair')
    def priority(row):
        a, b, ab, ba, shared = row
        travel = sum(engine.router.arc_time(carrier, arc) for arc in (*ab, *ba))
        return travel / max(centrality[r] for r in shared), travel, a, b
    a, b, ab, ba, shared = min(paths, key=priority)
    choke = min(shared, key=lambda r: (-centrality[r], r))
    return a, b, ab, ba, choke, centrality[choke]


def extract_core(sid, fleet=4):
    parent = scenario(sid)
    base = _Online(parent, fleet, 240, 'B0', None if parent.asset_origin == 'CUSTOM_UPLOAD' else LIGHT_CLASS)
    a, b, ab, ba, choke, frequency = _dock_pair(base)
    nodes = {a, b}
    used_homes = {agent.home for agent in base.agents}
    paths = [ab, ba]
    for home in sorted(used_homes):
        for path in (base.router.path(base.agents[0].vehicle, home, a),
                     base.router.path(base.agents[0].vehicle, a, home)):
            if path is None:
                raise ValueError(f'{sid}: extracted parking is disconnected')
            paths.append(path)
    nodes.update(n for path in paths for arc in path for n in (arc.source, arc.target))
    selected = {arc.resource for path in paths for arc in path}
    rows = [dict(n) for n in parent.nodes if n['id'] in nodes]
    raw_ids = {n['id'] for n in rows}
    edges = [dict(e) for e in parent.edges if e['source'] in nodes and e['target'] in nodes]
    if parent.asset_origin != 'CUSTOM_UPLOAD':
        for home in sorted(used_homes - raw_ids):
            node = base.topology.nodes[home]
            rows.append(_node(home, node.x, node.y, 'staging', node.capacity.slots))
            arc = next(arc for arc in base.topology.outgoing[home] if arc.resource in selected)
            edges.append(dict(_edge(home, arc.target, arc.length_m), resource=arc.resource,
                              speed_limit_mps=arc.speed_limit_mps, max_vehicle_units=arc.max_vehicle_units))
        # The formal runtime uses G6 to identify its docks.
        for row in rows:
            if row['id'] in {a, b}:
                row['kind'] = 'dock'
    bundle = plain(parent.runtime_bundle)
    physical = {e.get('physical_path_id', e['id']) for e in edges}
    if 'G3' in bundle:
        g3 = bundle['G3']
        for field in ('resources', 'exclusive_lock', 'headway_following'):
            g3[field] = [dict(g, physical_path_ids=sorted(physical.intersection(g['physical_path_ids'])))
                         for g in g3.get(field, ()) if physical.intersection(g['physical_path_ids'])]
        ids = {g['id'] for field in ('exclusive_lock', 'headway_following') for g in g3[field]}
        g3['conflict_pairs'] = [pair for pair in g3.get('conflict_pairs', ()) if set(pair) <= ids]
    if 'G6' in bundle:
        bundle['G6']['points'] = [p for p in bundle['G6']['points'] if p['node_id'] in nodes]
    for field in ('parking_nodes', 'safe_wait_nodes'):
        if field in bundle:
            bundle[field] = [p for p in bundle[field] if p.get('node_id', p.get('id')) in nodes]
    if 'conflict_locks' in bundle:
        edge_ids = {e['id'] for e in edges}
        narrowed = []
        for group in bundle['conflict_locks']:
            paths = [p for p in group.get('physical_path_ids', ()) if p in physical]
            members = [p for p in group.get('edge_ids', ()) if p in edge_ids]
            node = group.get('node_id')
            if node is not None and node not in nodes:
                group = {k: v for k, v in group.items() if k != 'node_id'}
            if paths or members or any(node in (e['source'], e['target']) for e in edges):
                narrowed.append(dict(group, **({'physical_path_ids': paths} if 'physical_path_ids' in group else {}),
                                     **({'edge_ids': members} if 'edge_ids' in group else {})))
        bundle['conflict_locks'] = narrowed
    stations = (dict(id='left', bay_ids=(a,)), dict(id='right', bay_ids=(b,)))
    spec = replace(parent, scenario_id=f'{sid}_core', asset_id=f'{sid}_core', nodes=tuple(rows), edges=tuple(edges),
                   stations=stations, bays=(), runtime_bundle=bundle)
    graph = defaultdict(set)
    for edge in spec.edges:
        graph[edge['source']].add(edge['target'])
        graph[edge['target']].add(edge['source'])
    if not all(_shortest(graph, a, n) for n in nodes):
        raise AssertionError('Extracted core is disconnected')
    info = dict(parent=sid, parent_asset_sha256=parent.asset_sha256, choke=choke, choke_pair_frequency=frequency,
                retained_nodes=sorted(nodes), retained_edges=sorted(e['id'] for e in spec.edges), home_nodes=sorted(used_homes))
    return spec, _demands(((a, b), (b, a))), info


def _m1(index):
    spec, fleet, demands, limits, horizon = motif_definitions()[index]
    row = _row(spec, fleet, demands, limits, horizon, time_limit=60, vehicle=MOTIF_CLASS, m1=True)
    if spec.scenario_id == 'motif_continuous_chaining':
        row['return_to_parking'] = _row(spec, fleet, demands, limits, horizon, time_limit=60,
                                        vehicle=MOTIF_CLASS, mode=RETURN, m1=True)
    print(f'M1 {spec.scenario_id} {row["status"]} {row["l_replayed"]}', flush=True)
    return row


def _m2(sid):
    spec, demands, extraction = extract_core(sid)
    row = _row(spec, 4, demands, (12, 12), 480, time_limit=120,
               vehicle=None if spec.asset_origin == 'CUSTOM_UPLOAD' else LIGHT_CLASS, slot_cap=3,
               extraction=extraction)
    print(f'M2 {sid} {row["status"]} {row["l_replayed"]}', flush=True)
    return row


def _full(sid):
    spec = scenario(sid)
    vehicle = None if spec.asset_origin == 'CUSTOM_UPLOAD' else LIGHT_CLASS
    probe = _Online(spec, 20, 1200, 'B0', vehicle)
    a, b, *_ = _dock_pair(probe)
    row = _row(spec, 20, _demands(((a, b), (b, a))), (60, 60), 1200,
               time_limit=120, vehicle=vehicle, compressed=True, slot_cap=2)
    print(f'Full {sid} {row["status"]} {row["l_replayed"]}', flush=True)
    return row


def run_study():
    # Each CP-SAT model searches on one worker. Independent maps run concurrently.
    with ProcessPoolExecutor(max_workers=7) as pool:
        m1 = list(pool.map(_m1, range(len(motif_definitions()))))
        m2 = list(pool.map(_m2, M2_MAPS))
        m1_all_optimal = all(row['status'] == 'OPTIMAL' and row['residual_gap'] == 0 and row['replay_verified'] and
                             row['global_offer_ceiling_attained'] and
                             row['u_tight'] + 1e-8 >= row['solver_ub'] == row['l_replayed'] >= row['l_online_b0']
                             for row in m1)
        m2_replay_verified_all = all(row['replay_verified'] for row in m2)
        m2_any_improvement_over_b0 = any(row['replay_verified'] and row['l_replayed'] > row['l_online_b0'] for row in m2)
        passed = m1_all_optimal and m2_replay_verified_all and m2_any_improvement_over_b0
        full = list(pool.map(_full, FULL_MAPS)) if passed else []
    all_rows = [*m1, *m2, *full, *(r['return_to_parking'] for r in m1 if 'return_to_parking' in r)]
    result = dict(schema='amr.v2120.wp1.fixed_layout_exact_capacity.v1', run_id='v2120_wp1',
                  m1=m1, m2=m2, full_maps=full, replay_scope=REPLAY_SCOPE,
                  source_sha256={path: sha256((OUTPUT.parents[2] / path).read_text(encoding='utf-8').encode()).hexdigest()
                                 for path in ('amr_sched/unified_runtime/exact_fixed_layout_cpsat.py',
                                              'amr_sched/unified_runtime/fixed_layout_capacity.py',
                                              'amr_sched/unified_runtime/map_maturity.py')},
                  stop_rule=dict(m1_all_optimal=m1_all_optimal, m2_replay_verified_all=m2_replay_verified_all,
                                 m2_any_improvement_over_b0=m2_any_improvement_over_b0, passed=passed),
                  l_online_definition='Best paired online whole-batch rate, measured at the common horizon',
                  objective='Whole delivered recipe batches, with closed batches recorded separately',
                  bound_inversions=sum(row['u_best'] + 1e-8 < row['l_ref'] for row in all_rows),
                  replay_errors=sum(row['replay_errors'] for row in all_rows))
    result['content_sha256'] = digest(result)
    return result


def main():
    result = run_study()
    dump(OUTPUT, result)
    print(f'Stop rule {result["stop_rule"]["passed"]}, {len(result["full_maps"])} full maps, '
          f'{result["bound_inversions"]} bound inversions, {result["replay_errors"]} replay errors', flush=True)


if __name__ == '__main__':
    main()
