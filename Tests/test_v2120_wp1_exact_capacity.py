"""Executable cut counterexamples and independent verification of the WP1 study."""

from dataclasses import replace
import json

import pytest

from amr_sched.rf_mars.traffic import Step
from amr_sched.unified_runtime.exact_fixed_layout_cpsat import (
    REPLAY_SCOPE, ExactFixedLayoutProblem, ExactVehicle, JobEvent, TimedTour, VehicleTrajectory,
    replay_and_verify_schedule, solve_exact_fixed_layout,
)
from amr_sched.unified_runtime.fixed_layout_capacity import (
    BOM, CHAIN, RETURN, FixedLayoutCapacityAnalyzer, ODDemand,
)
from amr_sched.unified_runtime.map_maturity import edge_speed
from amr_sched.unified_runtime.scenario_loader import get_scenario_catalog, load_scenario
from amr_sched.unified_runtime.spatiotemporal_planner import WAIT, TrajectoryRejected
from experiments.v2120_scientific_breakthroughs.run_wp1_exact_capacity_study import (
    FULL_MAPS, M2_MAPS, MOTIF_CLASS, OUTPUT, _Online, _demands, _edge, _motif, _node, digest, extract_core,
    motif_definitions, scenario,
)

CUTS = {
    'U1_STRUCTURAL_CUT', 'FLEET_LITTLE_LAW', 'FLOW_LP_DUAL_CERTIFIED', 'PRODUCTION_BAY_CUT',
    'EXCLUSIVE_GAP_CONSERVATION', 'EXCLUSIVE_DOCK_LOCK_COUPLING',
    'RETURN_TO_PARKING_LOCK_WORK', 'FINITE_WINDOW_BUFFER_REVERSAL',
}


def _node_step(node, seconds, milestone=''):
    return Step(f'node:{node}', seconds, milestone)


def _lane(a, b, seconds):
    return Step(f'lane:{a}_{b}:{min(a, b)}:{max(a, b)}', seconds)


def _tour(job, od, departure, *steps):
    events = []
    at = departure
    for step in steps:
        at += step.seconds
        if step.milestone in {'picked', 'delivered'}:
            events.append(JobEvent(job, od, step.milestone, step.resource.removeprefix('node:'), at))
    return TimedTour(departure, steps, tuple(events))


def _fleet(*placements):
    return tuple(ExactVehicle(MOTIF_CLASS, start, home) for start, home in placements)


def _two_docks(headway=None):
    follow = () if headway is None else ({'id': 'line', 'physical_path_ids': ('a_b',), 'headway_s': headway},)
    return _motif('two_docks', (_node('a', 10, 10, 'dock'), _node('b', 20, 10, 'dock'),
                  _node('park_a', 10, 5, 'staging'), _node('park_b', 20, 5, 'staging')),
                  (_edge('a', 'b', 10, slots=2 if follow else 1), _edge('park_a', 'a', 2),
                   _edge('park_b', 'b', 2)), follow=follow)


def _two_same_direction(headway, depart, horizon):
    problem = ExactFixedLayoutProblem(_two_docks(headway), _fleet(('a', 'park_b'), ('park_a', 'park_a')),
                                      horizon, _demands((('a', 'b'),)))
    first = _tour(0, 0, 0, _node_step('a', 2, 'picked'), _lane('a', 'b', 6), _node_step('b', 2, 'delivered'),
                  _lane('park_b', 'b', 2), _node_step('park_b', 0, 'home'))
    second = _tour(1, 0, depart, _lane('park_a', 'a', 2), _node_step('a', 2, 'picked'), _lane('a', 'b', 6),
                   _node_step('b', 2, 'delivered'))
    return problem, (VehicleTrajectory(0, (first,)), VehicleTrajectory(1, (second,)))


def test_two_follow_traversals_exceed_exclusive_full_drain_cut():
    problem, raw = _two_same_direction(headway=2, depart=0, horizon=12)
    result = replay_and_verify_schedule(problem, raw)
    assert result.deliveries_by_od == (2,)
    assert result.peak_follow_slots == 2
    assert result.l2_kit_jph > ((12 + 2) // (6 + 2)) * 3600 / 12


def test_two_vehicles_use_one_reversal_in_two_opposing_blocks():
    nodes = (_node('a1', 4, 8, 'dock'), _node('a2', 4, 12, 'dock'),
             _node('b1', 26, 8, 'dock'), _node('b2', 26, 12, 'dock'),
             _node('x', 10, 10, 'buffer'), _node('y', 20, 10, 'buffer'),
             _node('park', 10, 2, 'staging', 2))
    edges = (_edge('a1', 'x', 2), _edge('a2', 'x', 2), _edge('b1', 'y', 2), _edge('b2', 'y', 2),
             _edge('x', 'y', 12), _edge('park', 'x', 2))
    spec = replace(_motif('two_opposing_blocks', nodes, edges), runtime_bundle={'G3': {'exclusive_lock': (
        {'id': 'bridge', 'physical_path_ids': ('x_y',), 'headway_s': 2},)}})
    ods = _demands((('a1', 'b1'), ('a2', 'b2'), ('b1', 'a1'), ('b2', 'a2')))
    problem = ExactFixedLayoutProblem(spec, _fleet(('a1', 'park'), ('a2', 'park')), 44, ods)
    raw = (
        VehicleTrajectory(0, (
            _tour(0, 0, 0, _node_step('a1', 2, 'picked'), _lane('a1', 'x', 2), _node_step('x', 1),
                  _lane('x', 'y', 7), _node_step('y', 1), _lane('b1', 'y', 2), _node_step('b1', 2, 'delivered')),
            _tour(2, 2, 17, _node_step('b1', 2, 'picked'), _node_step('b1', 1, WAIT),
                  _lane('b1', 'y', 2), _node_step('y', 1), _lane('x', 'y', 7), _node_step('x', 1),
                  _lane('a1', 'x', 2), _node_step('a1', 2, 'delivered')))),
        VehicleTrajectory(1, (
            _tour(1, 1, 0, _node_step('a2', 2, 'picked'), _node_step('a2', 9, WAIT),
                  _lane('a2', 'x', 2), _node_step('x', 1), _lane('x', 'y', 7), _node_step('y', 1),
                  _lane('b2', 'y', 2), _node_step('b2', 2, 'delivered')),
            _tour(3, 3, 26, _node_step('b2', 2, 'picked'), _lane('b2', 'y', 2), _node_step('y', 2, WAIT),
                  _lane('x', 'y', 7), _node_step('x', 1), _lane('a2', 'x', 2), _node_step('a2', 2, 'delivered')))),
    )
    result = replay_and_verify_schedule(problem, raw)
    assert result.deliveries_by_od == (1, 1, 1, 1)
    bridge = _lane('x', 'y', 7).resource
    crossing_starts = []
    for vehicle in raw:
        for run in vehicle.tours:
            at = run.departure_s
            for step in run.steps:
                if step.resource == bridge:
                    crossing_starts.append((at, run.events[0].node[0]))
                at += step.seconds
    directions = [direction for _, direction in sorted(crossing_starts)]
    reversals = sum(a != b for a, b in zip(directions, directions[1:]))
    assert directions == ['a', 'a', 'b', 'b'] and reversals == 1
    # Prefix and suffix are five seconds each. The two within-block gaps are
    # mandatory too. Adding two reversal gaps would rule out the single kit.
    assert 2 * 5 + 4 * 7 + 2 * 2 + reversals * 2 == problem.horizon_s
    invalid_batch_ceiling = problem.horizon_s // (2 * 5 + 4 * 7 + 2 * 2 + 2 * 2)
    assert result.batches > invalid_batch_ceiling


def test_direct_chain_exceeds_wrong_parking_work_cut():
    spec = _motif('direct_chain', (_node('a', 10, 10, 'dock'), _node('b', 20, 10, 'dock'),
                  _node('park', 10, 1, 'staging')), (_edge('park', 'a', 10), _edge('a', 'b', 2)))
    problem = ExactFixedLayoutProblem(spec, _fleet(('park', 'park'),), 18, _demands((('a', 'b'), ('b', 'a'))))
    raw = (VehicleTrajectory(0, (
        _tour(0, 0, 0, _lane('park', 'a', 6), _node_step('a', 2, 'picked'), _lane('a', 'b', 2),
              _node_step('b', 2, 'delivered')),
        _tour(1, 1, 12, _node_step('b', 2, 'picked'), _lane('a', 'b', 2), _node_step('a', 2, 'delivered')))),)
    result = replay_and_verify_schedule(problem, raw)
    assert result.batches == result.direct_chains == 1
    assert result.l2_closed_jph == 0
    assert result.batches > 18 // (4 * 6)
    with pytest.raises(TrajectoryRejected, match='chaining contract'):
        replay_and_verify_schedule(replace(problem, chaining_mode=RETURN), raw)


def test_two_deliveries_exceed_false_parallel_dock_lock_sum():
    original = _two_docks()
    spec = replace(original, nodes=(*original.nodes, _node('c', 20, 15, 'dock')),
                   edges=(*original.edges, _edge('b', 'c', 2)))
    second_class = replace(MOTIF_CLASS, name='LongDock', dock_s=3)
    problem = ExactFixedLayoutProblem(spec, (ExactVehicle(MOTIF_CLASS, 'a', 'park_a'),
                                            ExactVehicle(second_class, 'c', 'park_b')), 10,
        (ODDemand('a', 'b', vehicle_class_id=MOTIF_CLASS.name), ODDemand('c', 'c', vehicle_class_id=second_class.name)))
    raw = (VehicleTrajectory(0, (_tour(0, 0, 0, _node_step('a', 2, 'picked'), _lane('a', 'b', 6),
                                      _node_step('b', 2, 'delivered')),)),
           VehicleTrajectory(1, (_tour(1, 1, 0, _node_step('c', 3, 'picked'), _node_step('c', 3, 'delivered')),)))
    result = replay_and_verify_schedule(problem, raw)
    assert result.deliveries_by_od == (1, 1)
    assert result.batches > 10 // (6 + 2 * 3)


def test_replay_rejects_one_second_exclusive_overlap():
    problem, legal = _two_same_direction(headway=None, depart=5, horizon=17)
    assert replay_and_verify_schedule(problem, legal).batches == 2
    # A six-second lane use starts at 7 instead of 9, overlapping [2,8) by 1 s.
    problem, collision = _two_same_direction(headway=None, depart=3, horizon=17)
    with pytest.raises(TrajectoryRejected, match='exclusive resource conflict: lane:'):
        replay_and_verify_schedule(problem, collision)


def test_replay_rejects_follow_headway_even_with_free_slots():
    problem, legal = _two_same_direction(headway=3, depart=1, horizon=13)
    assert replay_and_verify_schedule(problem, legal).peak_follow_slots == 2
    problem, conflict = _two_same_direction(headway=3, depart=0, horizon=13)
    with pytest.raises(TrajectoryRejected, match='FOLLOW conflict'):
        replay_and_verify_schedule(problem, conflict)


def test_replay_rejects_opposing_follow_overlap():
    problem = ExactFixedLayoutProblem(_two_docks(2), _fleet(('a', 'park_a'), ('b', 'park_b')), 10,
                                      _demands((('a', 'b'), ('b', 'a'))))
    movements = tuple(VehicleTrajectory(i, (_tour(i, i, 0, _node_step(p, 2, 'picked'), _lane('a', 'b', 6),
                          _node_step(q, 2, 'delivered')),)) for i, (p, q) in enumerate((('a', 'b'), ('b', 'a'))))
    with pytest.raises(TrajectoryRejected, match='FOLLOW conflict'):
        replay_and_verify_schedule(problem, movements)


def test_replay_rejects_fake_duplicate_and_mismatched_events():
    problem, raw = _two_same_direction(headway=2, depart=0, horizon=12)
    second = raw[1].tours[0]
    duplicate = replace(second, events=tuple(replace(e, job_id=0) for e in second.events))
    with pytest.raises(TrajectoryRejected, match='duplicate delivery'):
        replay_and_verify_schedule(problem, (raw[0], replace(raw[1], tours=(duplicate,))))
    ghost = replace(second, events=(second.events[0], replace(second.events[1], time_s=11)))
    with pytest.raises(TrajectoryRejected, match='match the replayed'):
        replay_and_verify_schedule(problem, (raw[0], replace(raw[1], tours=(ghost,))))


@pytest.mark.parametrize('sid', [r['scenario_id'] for r in get_scenario_catalog(include_legacy=True)] + list(M2_MAPS[-2:]))
def test_legacy_certificate_completeness_and_no_structural_inversion(sid):
    spec = scenario(sid) if sid.startswith('unseen_') else load_scenario(sid)
    report = FixedLayoutCapacityAnalyzer().analyze(spec)
    by_id = {c.cut_id: c for c in report.certificates}
    assert by_id.keys() == CUTS
    assert all(c.inequality and c.scope_preconditions and c.proof_summary and c.invalid_stronger_counterexample
               for c in by_id.values())
    assert report.u1_structural_cut_jph + 1e-9 >= report.u2_strengthened_math_ub_jph >= 0
    assert by_id['U1_STRUCTURAL_CUT'].active == report.feasible
    assert not by_id['RETURN_TO_PARKING_LOCK_WORK'].active
    assert report.decomposition is None


def test_small_exact_uses_integer_recipe_and_independent_objective():
    spec = _two_docks(2)
    demand = (ODDemand('a', 'b', 2), ODDemand('b', 'a', 1))
    problem = ExactFixedLayoutProblem(spec, _fleet(('park_a', 'park_a'), ('park_b', 'park_b')),
                                      48, demand, all_simple_paths=True, job_limits=(2, 1))
    result = solve_exact_fixed_layout(problem, time_limit_s=8)
    assert result.status == 'OPTIMAL'
    assert result.solver_bound_scope == 'restricted_problem_ub'
    assert result.global_offer_ceiling_attained and result.finite_offer_ub == result.solver_ub
    assert result.residual_gap == 0
    assert result.replay == replay_and_verify_schedule(problem, result.trajectories)
    assert result.replay.batches == 1 and result.replay.deliveries_by_od == (2, 1)


def _from_artifact(row, spec):
    fleet = []
    for member in row['initial_fleet']:
        fields = dict(member['vehicle_class'])
        fields['compatible'] = frozenset(fields['compatible'])
        fleet.append(ExactVehicle(type(MOTIF_CLASS)(**fields), member['start_node'], member['parking_node']))
    demands = tuple(ODDemand(**od) for od in row['od_demands'])
    problem = ExactFixedLayoutProblem(spec, tuple(fleet), row['horizon_s'], demands, row['chaining_mode'],
                                      all_simple_paths=row['all_simple_paths'], job_limits=tuple(row['job_limits']))
    trajectories = tuple(VehicleTrajectory(t['vehicle_id'], tuple(
        TimedTour(r['departure_s'], tuple(Step(**s) for s in r['steps']), tuple(JobEvent(**e) for e in r['events']))
        for r in t['tours'])) for t in row['trajectories'])
    return replay_and_verify_schedule(problem, trajectories)


@pytest.fixture(scope='module')
def artifact():
    row = json.loads(OUTPUT.read_bytes())
    expected = row.pop('content_sha256')
    assert digest(row) == expected
    return row


def test_m1_artifact_optimality_and_replay(artifact):
    motifs = {s.scenario_id: s for s, *_ in motif_definitions()}
    assert {row['scenario_id'] for row in artifact['m1']} == set(motifs)
    for row in artifact['m1']:
        assert row['status'] == 'OPTIMAL' and row['residual_gap'] == 0
        assert row['solver_bound_scope'] == 'restricted_problem_ub'
        assert row['finite_offer_ub'] == row['solver_ub'] and row['global_offer_ceiling_attained']
        assert row['u_tight'] + 1e-8 >= row['solver_ub'] == row['l_replayed'] >= row['l_online_b0']
        replay = _from_artifact(row, motifs[row['scenario_id']])
        assert replay.l2_kit_jph == row['l_replayed']
        active = {c['cut_id'] for c in row['certificates'] if c['active']}
        assert 'RETURN_TO_PARKING_LOCK_WORK' not in active
        if row['scenario_id'] == 'motif_follow_convoy':
            assert replay.peak_follow_slots >= 2 and replay.direction_reversals >= 1
            assert 8 * 9 + 7 * 3 > row['horizon_s']
        if row['scenario_id'] == 'motif_exclusive_reversal':
            assert 'FINITE_WINDOW_BUFFER_REVERSAL' in active and replay.direction_reversals >= 1
        if row['scenario_id'] == 'motif_continuous_chaining':
            closed = row['return_to_parking']
            assert replay.direct_chains > 0 and row['l_replayed'] > closed['u_tight']
            assert any(c['active'] for c in closed['certificates'] if c['cut_id'] == 'RETURN_TO_PARKING_LOCK_WORK')
        if row['scenario_id'] == 'motif_buffer_blocking':
            assert replay.peak_buffer_slots == 1


def test_study_stop_rule_and_full_map_replay_and_decomposition(artifact):
    assert artifact['run_id'] == 'v2120_wp1'
    assert artifact['replay_scope'] == REPLAY_SCOPE
    assert artifact['bound_inversions'] == artifact['replay_errors'] == 0
    assert tuple(row['source_scenario'] for row in artifact['m2']) == M2_MAPS
    assert tuple(row['source_scenario'] for row in artifact['full_maps']) == FULL_MAPS
    assert artifact['stop_rule'] == dict(m1_all_optimal=True, m2_replay_verified_all=True,
                                        m2_any_improvement_over_b0=True, passed=True)
    assert any(row['l_replayed'] > row['l_online_b0'] for row in artifact['m2'])
    for row in (*artifact['m2'], *artifact['full_maps']):
        sid = row['source_scenario']
        if row['extraction']:
            spec, _, metadata = extract_core(sid)
            assert metadata == row['extraction']
            assert 4 <= row['fleet'] <= 8 and len(spec.nodes) < len(scenario(sid).nodes)
        else:
            spec = scenario(sid)
            assert row['fleet'] == 20 and row['horizon_s'] == 1200
        assert row['solver_bound_scope'] == 'restricted_problem_ub'
        assert row['replay_verified'] and row['replay_errors'] == 0
        assert _from_artifact(row, spec).l2_kit_jph == row['l_replayed']
        online = max(row['l_online_b0'], row['l_online_b3'])
        assert row['l_ref'] == max(online, row['l_replayed'])
        assert row['proven_scheduling_headroom'] == row['l_ref'] - online
        assert row['unresolved_gap_width'] == pytest.approx(row['u_best'] - row['l_ref'])
        assert row['upper_bound_tightening'] == pytest.approx(row['u2_v211'] - row['u_best'])
        assert row['u1'] + 1e-8 >= row['u2_v211'] >= row['u_best'] >= row['l_ref']
        assert row['solver_wall_s'] <= row['time_limit_s'] + 2
        assert all(v == 0 for arm in ('online_b0', 'online_b3') for v in row[arm]['safety'].values())


def test_same_tour_exclusive_padding_can_merge_inside_a_shared_group():
    spec = _motif('merged_group', (_node('a', 10, 10, 'dock'), _node('b', 20, 10, 'dock'),
                  _node('x', 15, 10, 'buffer'), _node('park', 10, 2, 'staging')),
                  (_edge('park', 'a', 2), _edge('a', 'x', 2), _edge('x', 'b', 2)))
    spec = replace(spec, runtime_bundle={'G3': {'exclusive_lock': (
        {'id': 'shared', 'physical_path_ids': ('a_x', 'x_b'), 'headway_s': 5},)}})
    problem = ExactFixedLayoutProblem(spec, _fleet(('park', 'park'),), 11, _demands((('a', 'b'),)),
                                      all_simple_paths=True, job_limits=(1,))
    result = solve_exact_fixed_layout(problem, time_limit_s=5)
    assert result.status == 'OPTIMAL' and result.replay.deliveries_by_od == (1,)
    assert replay_and_verify_schedule(problem, result.trajectories) == result.replay


def test_dock_lock_certificate_uses_the_effective_exclusive_key():
    spec = _motif('dock_with_approach_lock', (_node('D_A', 10, 10, 'dock'), _node('D_B', 20, 10, 'dock'),
                  _node('codesign_x', 10, 14, 'buffer'), _node('park', 5, 10, 'staging')),
                  (_edge('park', 'D_A', 5), _edge('D_A', 'D_B', 10), _edge('codesign_x', 'D_A', 4)))
    demands = _demands((('D_A', 'D_B'), ('D_B', 'D_A')))
    engine = _Online(spec, 1, 60, 'B0', MOTIF_CLASS, physical_feedback=True)
    lock = 'conflict:physical_approach:D_A'
    assert lock in dict(engine.calendar.resources('node:D_A'))
    assert lock in dict(engine.calendar.resources(_lane('D_A', 'D_B', 6).resource))
    analysis = FixedLayoutCapacityAnalyzer().analyze(spec, runtime=engine, od_demands=demands, finite_horizon_s=60)
    coupling = next(c for c in analysis.certificates if c.cut_id == 'EXCLUSIVE_DOCK_LOCK_COUPLING')
    assert coupling.active and coupling.bound_jph > 0


def test_three_node_17second_off_home_return_witness_has_no_bound_inversion():
    spec = _motif('off_home_return_17s', (_node('a', 10, 10, 'dock'), _node('b', 20, 10, 'dock'),
                  _node('p', 10, 5, 'staging')), (_edge('p', 'a', 2), _edge('a', 'b', 8)))
    demands = _demands((('a', 'b'),))
    away = ExactFixedLayoutProblem(spec, _fleet(('a', 'p'),), 17, demands, job_limits=(1,))
    raw = (VehicleTrajectory(0, (_tour(0, 0, 0, _node_step('a', 2, 'picked'), _lane('a', 'b', 5),
                  _node_step('b', 2, 'delivered'), _lane('a', 'b', 5), _node_step('a', 1),
                  _lane('p', 'a', 2), _node_step('p', 0, 'home')),)),)
    replay = replay_and_verify_schedule(away, raw)
    assert sum(s.seconds for s in raw[0].tours[0].steps) == 17
    assert replay.closed_batches == replay.batches == 1
    with pytest.raises(ValueError, match='start at its home berth'):
        replace(away, chaining_mode=RETURN)
    closed = replace(away, fleet=_fleet(('p', 'p'),), chaining_mode=RETURN)
    exact = solve_exact_fixed_layout(closed, time_limit_s=5)
    assert exact.status == 'OPTIMAL' and exact.solver_ub == exact.replay.l2_kit_jph == 0
    with pytest.raises(TrajectoryRejected):
        replay_and_verify_schedule(closed, raw)

    engine = _Online(spec, 1, 17, 'B0', MOTIF_CLASS, RETURN)
    analyzer = FixedLayoutCapacityAnalyzer()
    kwargs = dict(runtime=engine, od_demands=demands, chaining_mode=RETURN, finite_horizon_s=17)
    home = analyzer.analyze(spec, **kwargs, l_replayed_jph=exact.replay.l2_kit_jph)
    opened = analyzer.analyze(spec, **kwargs, open_initial_inventory=True, l_replayed_jph=replay.l2_kit_jph)
    assert home.decomposition.u_tight_jph == exact.solver_ub == 0
    assert opened.u2_strengthened_math_ub_jph < replay.l2_kit_jph <= opened.decomposition.u_tight_jph
    assert opened.scope.open_initial_inventory and opened.decomposition.upper_bound_tightening_jph is None
    return_cut = 'RETURN_TO_PARKING_LOCK_WORK'
    assert next(c for c in home.certificates if c.cut_id == return_cut).active
    assert not next(c for c in opened.certificates if c.cut_id == return_cut).active


def test_bay_cut_requires_a_bom_production_objective():
    spec = _two_docks()
    analyzer = FixedLayoutCapacityAnalyzer()
    kwargs = dict(od_demands=_demands((('a', 'b'),)), jobs_per_wagon=8, bay_capacities={'bay': (1, 3600)})
    transport = analyzer.analyze(spec, **kwargs)
    production = analyzer.analyze(spec, demand_profile=BOM, **kwargs)
    assert transport.production_bay_ub_jph is None and transport.u2_strengthened_math_ub_jph > 8
    assert production.production_bay_ub_jph == production.u2_strengthened_math_ub_jph == 8
    assert not next(c for c in transport.certificates if c.cut_id == 'PRODUCTION_BAY_CUT').active
    assert next(c for c in production.certificates if c.cut_id == 'PRODUCTION_BAY_CUT').active


def test_speed_mps_sets_both_guarded_replay_and_capacity_travel_time():
    spec = _two_docks()
    edges = (dict(spec.edges[0], speed_mps=0.5), *spec.edges[1:])
    spec = replace(spec, edges=edges)
    assert edge_speed(edges[0]) == 0.5
    demand = _demands((('a', 'b'),))
    problem = ExactFixedLayoutProblem(spec, _fleet(('a', 'park_a'),), 25, demand, job_limits=(1,))
    result = solve_exact_fixed_layout(problem, time_limit_s=5)
    lane = next(s for s in result.trajectories[0].tours[0].steps if s.resource == _lane('a', 'b', 0).resource)
    assert lane.seconds == 21 and result.replay.batches == 1
    analyzer = FixedLayoutCapacityAnalyzer()
    authored = analyzer.analyze(spec, od_demands=demand)
    guarded = analyzer.analyze(spec, runtime=_Online(spec, 1, 25, 'B0', MOTIF_CLASS), od_demands=demand,
                               finite_horizon_s=25, l_replayed_jph=result.replay.l2_kit_jph)
    assert authored.u1_structural_cut_jph == pytest.approx(3600 / 20)
    assert guarded.u1_structural_cut_jph == pytest.approx(3600 / 21)
    assert guarded.decomposition.u_tight_jph >= result.replay.l2_kit_jph
