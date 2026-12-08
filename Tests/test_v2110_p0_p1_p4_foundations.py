"""Regression coverage for the v2.11.0 map, authority and capacity contracts."""

from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from math import hypot
from time import perf_counter

import pytest

from amr_sched.unified_runtime.authority import (
    A1ClearanceProof, A1SafetyCertificate, AuthorityGuard, OptimizationAuthority as A, ThreeLayerFingerprint,
    compute_dynamic_safety_margin,
)
from amr_sched.unified_runtime.fixed_layout_capacity import (
    BOM, CHAIN, RETURN, UNIFORM, FixedLayoutCapacityAnalyzer, ODDemand, daily_wagon_feasibility,
)
from amr_sched.unified_runtime.layout_codesign import build_codesign_layout
from amr_sched.unified_runtime.map_maturity import BLIND_SAFETY_KEYS, HIL_BOUNDARY, MapMaturityLevel as MV, certify_map_maturity
from amr_sched.unified_runtime.models import plain
from amr_sched.unified_runtime.scenario_loader import ScenarioSpec, get_scenario_catalog, list_scenarios, load_scenario
from experiments.v2110_fixed_layout_cross_topo.run_p4_baseline_capacity_diagnostic import (
    FLEETS, HORIZON, OUTPUT, PLANNERS, SEEDS,
)

ACTIVE = ('railway01', 'railway02', 'railway03_slp', 'MAP01_v2', 'Workshop-B', 'Workshop-E', 'Workshop-F',
          'wheelset_workshop_v2', 'ring', 'grid', 'hub')
ARCHIVED = {'MAP01_v1', 'MAP01_v1_staging', 'Workshop-A', 'Workshop-C', 'Workshop-D', 'MAP-02 v2', 'workshop'}


def test_catalog_counts_distinct_canonical_maps_and_keeps_legacy_loaders():
    active, full = get_scenario_catalog(), get_scenario_catalog(include_legacy=True)
    assert tuple(r['scenario_id'] for r in active) == ACTIVE
    assert len({r['canonical_id'] for r in active}) == 11
    assert {r['scenario_id'] for r in full if r['legacy']} == ARCHIVED
    assert list_scenarios() == sorted(set(ACTIVE) | ARCHIVED)
    assert {r['scenario_id'] for r in active if r['has_formal_six_graph_bundle']} == set(ACTIVE[:3])
    indexed = {r['scenario_id']: r for r in full}
    assert indexed['MAP-02 v2']['canonical_id'] == 'wheelset_workshop_v2'
    assert indexed['wheelset_workshop_v2']['aliases'] == ['MAP-02 v2']
    assert indexed['ring']['cycle_rank'] == 1 and indexed['ring']['bridge_count'] == 0
    assert indexed['grid']['cycle_rank'] == 4 and indexed['hub']['bridge_count'] == 8
    for sid in ARCHIVED:
        spec = load_scenario(sid)
        assert spec.scenario_id == sid and len(spec.nodes) == indexed[sid]['node_count']
    assert load_scenario('MAP-02 v2').edges == load_scenario('wheelset_workshop_v2').edges


def test_maturity_reports_authored_scope_and_full_independent_confirmation(tmp_path, monkeypatch):
    railway = load_scenario('railway03_slp')
    production = certify_map_maturity(railway)
    assert production.level is MV.MV5 and production.physical_feedback and not production.unreachable_od_pairs
    assert certify_map_maturity(railway, blind_confirmed=True).level is MV.MV5
    from experiments.v2110_fixed_layout_cross_topo import run_p7_cross_topo_blind_v2110 as p7

    spec_path, confirmation_path = tmp_path / p7.SPEC, tmp_path / p7.BLIND
    spec_path.write_text('{}', encoding='utf-8')
    safety = dict.fromkeys(BLIND_SAFETY_KEYS, 0)
    row = dict(case={'scenario_id': railway.scenario_id}, safety=safety, row_sha256='2' * 64)
    confirmation = dict(schema=p7.SCHEMA, status='complete', runs=[row])
    p7.dump(confirmation_path, confirmation)

    def validate(artifact, path):
        assert path == spec_path
        if artifact != confirmation:
            raise ValueError('Confirmation differs from the verified rows')
        return dict(unseen_asset_sha256={}, algorithm_freeze_sha256='3' * 64)

    monkeypatch.setattr(p7, 'validate_confirmation', validate)
    evidence = dict(scenario_id=railway.scenario_id, asset_sha256=railway.asset_sha256, schema=p7.SCHEMA,
                    status='complete', safety_pass=True, safety=safety, blind_runs=1, spec_sha256=p7.file_hash(spec_path),
                    confirmation_path=confirmation_path, spec_path=spec_path, row_sha256='2' * 64,
                    algo_freeze_sha256='3' * 64)
    verified = certify_map_maturity(railway, blind_evidence=evidence)
    for key, bad_value in dict(scenario_id='wrong', asset_sha256='wrong', safety_pass=1,
                               blind_runs=0, spec_sha256='x', status='partial', row_sha256='4' * 64,
                               algo_freeze_sha256='5' * 64, schema='unknown',
                               safety=dict(safety, exclusive_violations=1),
                               confirmation_path=tmp_path / 'missing.json').items():
        assert certify_map_maturity(railway, blind_confirmed=True,
                                    blind_evidence=dict(evidence, **{key: bad_value})).level is MV.MV5
    assert verified.level is MV.MV6 and verified.hardware_boundary == HIL_BOUNDARY and verified.blind_confirmed
    summary = {key: val for key, val in evidence.items() if key not in {'confirmation_path', 'spec_path'}}
    assert certify_map_maturity(railway, blind_evidence=summary).level is MV.MV5
    assert certify_map_maturity(railway, blind_evidence=dict(summary, spec_sha256='x')).level is MV.MV5
    p7.dump(confirmation_path, dict(confirmation, runs=[dict(row, safety=dict(safety, deadlocks=1))]))
    assert certify_map_maturity(railway, blind_evidence=evidence).level is MV.MV5
    assert certify_map_maturity(railway, fleet_size=25, blind_confirmed=True).level is MV.MV2
    for sid in ('MAP01_v2', 'Workshop-B', 'Workshop-E', 'Workshop-F'):
        assert certify_map_maturity(load_scenario(sid), blind_confirmed=True).level is MV.MV4
    stage_limited = certify_map_maturity(load_scenario('railway01'))
    assert stage_limited.level in {MV.MV3, MV.MV4} and stage_limited.blockers_for_next_level
    narrow = certify_map_maturity(load_scenario('railway02'))
    assert narrow.level is MV.MV2 and narrow.authored_parking_slots == 0
    assert 'parking' in narrow.blockers_for_next_level[0]
    partial = dict(plain(railway.runtime_bundle), physical_feedback=False)
    assert certify_map_maturity(replace(railway, runtime_bundle=partial)).level is MV.MV4


def test_stripped_disconnected_and_malformed_reports_surface_all_od_failures():
    authored = load_scenario('Workshop-B')
    stripped = replace(authored, nodes=tuple({k: n[k] for k in ('id', 'x', 'y')} for n in authored.nodes),
                       edges=tuple({k: e[k] for k in ('id', 'source', 'target', 'two_way')} for e in authored.edges))
    report = certify_map_maturity(stripped)
    assert report.level is MV.MV2 and len(report.blockers_for_next_level) == 3
    dock = authored.stations[0]['bay_ids'][0]
    disconnected = replace(authored, edges=tuple(e for e in authored.edges if dock not in (e['source'], e['target'])))
    report = certify_map_maturity(disconnected)
    docks = {n['id'] for n in authored.bays}
    assert report.level is MV.MV1 and report.connected_components == 2
    assert set(report.unreachable_od_pairs) == {(a, b) for a, b in product(docks, repeat=2) if a != b and dock in (a, b)}
    bad = replace(authored, edges=(*authored.edges, dict(authored.edges[0], target='unknown')))
    assert certify_map_maturity(bad).level is MV.MV0
    assert certify_map_maturity(replace(authored, edges=())).level is None


def _simple_map(*, park=True):
    nodes = tuple(dict(id=key, x=x, y=0.0, kind='staging' if key == 'p' else 'service_dock',
                       capacity=1, min_transit_s=0)
                  for key, x in ([('p', 0)] if park else []) + [('a', 10), ('b', 20)])
    edges = tuple(dict(id=f'{a}{b}', source=a, target=b, two_way=True, length_m=10, capacity=1,
                       width_m=3.8, speed_limit_mps=2, lock_mode='EXCLUSIVE', min_lock_clear_s=2)
                  for a, b in ((('p', 'a'), ('a', 'b')) if park else (('a', 'b'),)))
    return ScenarioSpec(scenario_id='simple', nodes=nodes, edges=edges, bays=nodes[-2:])


def _fingerprint(spec, **kwargs):
    return ThreeLayerFingerprint.from_scenario(spec, **kwargs)


def test_a0_and_a1_fingerprint_traffic_physical_and_fleet_process_independently():
    spec = _simple_map()
    base = _fingerprint(spec)
    follow = _fingerprint(replace(spec, edges=(dict(spec.edges[0], lock_mode='FOLLOW'), spec.edges[1])))
    wider = _fingerprint(replace(spec, edges=(dict(spec.edges[0], width_m=4.0), spec.edges[1])))
    more = _fingerprint(replace(spec, edges=(dict(spec.edges[0], capacity=2), spec.edges[1])))
    fleet = _fingerprint(spec, vehicle_profiles=[dict(id='v', width_m=1.2, speed_mps=2)])
    process = _fingerprint(spec, process_params={'minimum_service_s': 4, 'bom': {'wheelset': 8}})
    changes = ('physical_facility_sha256', 'traffic_rule_sha256', 'fleet_process_sha256')
    for candidate, expected in ((follow, changes[1]), (wider, changes[0]), (more, changes[1]),
                                (fleet, changes[2]), (process, changes[2])):
        assert tuple(k for k in changes if getattr(candidate, k) != getattr(base, k)) == (expected,)
        with pytest.raises(PermissionError):
            AuthorityGuard.verify(baseline_fp=base, candidate_fp=candidate)
        with pytest.raises(PermissionError):
            AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, base, candidate)
    assert AuthorityGuard.verify(baseline_fp=base, candidate_fp=base).changed_layers == ()


def test_a1_cert_checks_dynamic_stopping_distance_digests_and_dock_connectivity():
    spec = _simple_map()
    base = _fingerprint(spec)
    candidate = _fingerprint(replace(spec, edges=(dict(spec.edges[0], speed_limit_mps=1), spec.edges[1])))
    certificate = A1SafetyCertificate(base.traffic_rule_sha256, candidate.traffic_rule_sha256,
                                      (1.0, 0.5), (0.8, 0.4), 0.05, 0.2, 1.0, 'test:controlled-stop')
    audit = AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, base, candidate, a1_safety_certificate=certificate)
    expected = hypot(1, .5) / 2 + hypot(.8, .4) / 2 + .10 + .2 + .5
    assert audit.dynamic_clearance_m == pytest.approx(expected)
    assert compute_dynamic_safety_margin((1, .5), (.8, .4), .05, .2, 2, 1) > expected
    with pytest.raises(PermissionError, match='below dynamic margin'):
        AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, base, candidate,
                              a1_safety_certificate=replace(certificate, decel_mps2=.1))
    with pytest.raises(PermissionError, match='traffic digests'):
        AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, base, candidate,
                              a1_safety_certificate=replace(certificate, candidate_traffic_sha256='invalid'))
    one_way = _fingerprint(replace(spec, edges=(spec.edges[0], dict(spec.edges[1], two_way=False))))
    with pytest.raises(PermissionError, match='strong connectivity'):
        AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, base, one_way,
                              a1_safety_certificate=replace(certificate, candidate_traffic_sha256=one_way.traffic_rule_sha256))


def test_a1_rejects_exclusive_to_follow_even_with_clearance_proof():
    spec = _simple_map()
    spec = replace(spec, edges=(dict(spec.edges[0], two_way=False), spec.edges[1]))
    baseline = _fingerprint(spec)
    edge = dict(spec.edges[0], lock_mode='FOLLOW', headway_s=3, min_separation_m=2.5, speed_limit_mps=1)
    following = _fingerprint(replace(spec, edges=(edge, spec.edges[1])))
    proof = A1ClearanceProof('pa', 2.5, 'test:enforced-separation')
    cert = A1SafetyCertificate(baseline.traffic_rule_sha256, following.traffic_rule_sha256,
                               (1, .5), (.8, .4), .05, .2, 1, 'test:stopping-evidence', (proof,))
    with pytest.raises(PermissionError, match='EXCLUSIVE-to-FOLLOW'):
        AuthorityGuard.verify(A.A1_FIXED_TRAFFIC_ORG, baseline, following, a1_safety_certificate=cert)


def test_a2_only_verified_synchronized_non_frozen_clones():
    spec = load_scenario('railway03_slp')
    base = _fingerprint(spec)
    clone = build_codesign_layout(spec, 'L1_dock_decoupled')
    assert AuthorityGuard.verify(A.A2_LAYOUT_CODESIGN, base, _fingerprint(clone)).allowed
    with pytest.raises(PermissionError, match='non-frozen'):
        AuthorityGuard.verify(A.A2_LAYOUT_CODESIGN, base, _fingerprint(replace(spec)))
    with pytest.raises(PermissionError, match='six-graph clone'):
        AuthorityGuard.verify(A.A2_LAYOUT_CODESIGN, base, _fingerprint(replace(clone, runtime_bundle={})))
    with pytest.raises(PermissionError, match='synchronized'):
        AuthorityGuard.verify(A.A2_LAYOUT_CODESIGN, base, _fingerprint(replace(clone, edges=clone.edges[1:])))


def test_exact_lock_work_parking_flow_and_daily_wagon_feasibility():
    spec, analyzer = _simple_map(), FixedLayoutCapacityAnalyzer()
    demands = {('a', 'b'): 1}
    params = dict(od_demands=demands, fleet_size=10, min_dock_service_s=3, jobs_per_wagon=8)
    rt = analyzer.analyze(spec, chaining_mode=RETURN, **params)
    cont = analyzer.analyze(spec, chaining_mode=CHAIN, **params)
    assert rt.feasible and cont.feasible
    # The work cut debits five seconds of travel in each direction.
    # Returning to p additionally needs ap and pa on every tour.
    assert rt.u1_structural_cut_jph == pytest.approx(3600 / 10)
    assert cont.u2_strengthened_math_ub_jph == pytest.approx(3600 / 10)
    assert rt.fleet_min_cycle_s == pytest.approx(26)
    assert cont.fleet_min_cycle_s == pytest.approx(16)
    assert cont.u1_structural_cut_jph >= cont.u2_strengthened_math_ub_jph
    assert cont.daily_wagons == {h: daily_wagon_feasibility(cont.u2_strengthened_math_ub_jph, h, 8) for h in (8, 16, 24)}
    coupled = analyzer.analyze(spec, **params, demand_profile='business_bom', bay_capacities={'bogie': (1, 576)}, online_throughput=25,
                               reference_throughputs=(30,))
    assert coupled.u2_strengthened_math_ub_jph == 50 and coupled.binding_choke == 'production_bay:bogie'
    assert coupled.l1_feasible_ref_jph == 30 and coupled.l2_online_jph == 25 and coupled.relative_optimality_gap == .5
    with pytest.raises(ValueError, match='inverts'):
        analyzer.analyze(spec, **params, online_throughput=10000)
    with pytest.raises(ValueError, match='return_to_parking'):
        analyzer.analyze(spec, **params, chaining_mode=RETURN, policy_family='all_feasible_schedules')


def test_unreachable_business_mix_has_zero_bounds_even_with_reachable_work():
    spec = _simple_map()
    one_way = replace(spec, edges=(spec.edges[0], dict(spec.edges[1], two_way=False)))
    demand = [ODDemand('a', 'b', 3), ODDemand('b', 'a', 1), ODDemand('missing', 'b', 2)]
    report = FixedLayoutCapacityAnalyzer().analyze(one_way, od_demands=demand)
    assert not report.feasible and report.u1_structural_cut_jph == report.u2_strengthened_math_ub_jph == 0
    assert report.unreachable_od_pairs == (('b', 'a'), ('missing', 'b'))
    assert report.unreachable_demand_share == .5


def test_business_profiles_use_authored_transport_weights():
    analyzer = FixedLayoutCapacityAnalyzer()
    spec = load_scenario('railway03_slp')
    report = analyzer.analyze(spec, demand_profile=BOM)
    assert report.feasible and report.jobs_per_wagon == sum(r['trips_per_wagon'] for r in spec.runtime_bundle['material_routes'])
    existing = analyzer.analyze(load_scenario('Workshop-F'), demand_profile=BOM)
    assert existing.feasible and existing.jobs_per_wagon == 8
    traffic = analyzer.analyze(spec, demand_profile=UNIFORM)
    assert traffic.jobs_per_wagon is None and traffic.scope.demand_profile == UNIFORM


@pytest.mark.parametrize('sid', ACTIVE)
def test_all_canonical_maps_fast(sid):
    spec = load_scenario(sid)
    analyzer = FixedLayoutCapacityAnalyzer()
    for mode in (RETURN, CHAIN):
        started = perf_counter()
        report = analyzer.analyze(spec, chaining_mode=mode)
        assert perf_counter() - started < 1
        assert report.solver_elapsed_s < .3
        assert report.u1_structural_cut_jph + 1e-9 >= report.u2_strengthened_math_ub_jph >= 0
        assert report.scope.chaining_mode == mode and report.scope.scenario_id == sid
        assert report.u1_fastest_compatible_class_relaxation and report.l2_online_jph is None


def test_saved_panel_integrity_exact_gaps_and_zero_bound_inversions():
    raw = OUTPUT.read_bytes()
    assert b'\r' not in raw
    panel = json.loads(raw)
    digest = panel.pop('content_sha256')
    rebuilt = json.dumps(panel, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    assert sha256(rebuilt.encode()).hexdigest() == digest
    assert panel['run_id'] == 'v2110_p0_p1_p4' and panel['bound_inversions'] == 0
    navigation = panel['navigation']
    assert navigation['scope'] == 'MV2_NAVIGATION_DIAGNOSTIC' and navigation['scenario_id'] == 'railway02'
    assert navigation['navigation_vehicles'] == 1 and navigation['authored_parking_gap']
    assert navigation['overflow_berths'] == navigation['resident_fleet'] == navigation['authored_berths'] == 0
    assert navigation['u1'] >= navigation['u2'] > 0 and not navigation['unreachable_od_pairs']
    assert all(row['scenario_id'] != 'railway02' for field in ('runs', 'capacity', 'summary') for row in panel[field])
    assert panel['protocol']['seeds'] == list(SEEDS) and panel['protocol']['horizon_s'] == HORIZON
    assert set(panel['maturity']) == set(ACTIVE)
    expected = {(sid, fleet, p, seed) for sid, fleets in FLEETS.items() for fleet, p, seed in product(fleets, PLANNERS, SEEDS)}
    assert len(panel['runs']) == len(expected)
    assert {(r['scenario_id'], r['fleet'], r['planner'], r['seed']) for r in panel['runs']} == expected
    capacity = {(r['scenario_id'], r['fleet']): r for r in panel['capacity']}
    assert all(c['computation_s'] < 1 for c in capacity.values())
    for r in panel['runs']:
        c = capacity[r['scenario_id'], r['fleet']]
        assert r['l2_online_jph'] == min(r['complete_tours_by_od']) * len(c['od_demands']) * 3600 / HORIZON
        assert sum(r['complete_tours_by_od']) <= r['raw_delivery_jph']
        assert 0 <= r['reservation_wait_share'] <= 1 and 0 <= r['mean_traveling'] <= r['peak_traveling']
        for mode in (RETURN, CHAIN):
            bound = c['scopes'][mode]
            u1, u2, l2 = bound['u1_structural_cut_jph'], bound['u2_strengthened_math_ub_jph'], r['l2_online_jph']
            assert u1 + 1e-9 >= u2 >= bound['l1_feasible_ref_jph'] >= l2 >= 0
            assert r['bounds'][mode]['unreachable_od_pairs'] == bound['unreachable_od_pairs']
            assert bound['solver_elapsed_s'] < .3
            assert r['bounds'][mode]['relative_optimality_gap'] == (u2 - l2) / u2
            assert r['bounds'][mode]['binding_choke'] == bound['binding_choke']
    assert len(panel['summary']) == len(capacity)
    for row in panel['summary']:
        group = [r for r in panel['runs'] if (r['scenario_id'], r['fleet']) == (row['scenario_id'], row['fleet'])]
        best = max(group, key=lambda r: (r['l2_online_jph'], r['raw_delivery_jph']))
        assert (row['seed'], row['planner'], row['l2_online_jph']) == (best['seed'], best['planner'], best['l2_online_jph'])


def test_railway03_light_carrier_same_dock_closed_tour_bounds():
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine

    class ClosedTour(RFMarsEngine):
        def _install_assignment(self, agent, job, selected, shifts=(), *, start_node=None):
            super()._install_assignment(agent, job, selected, shifts, start_node=start_node)
            if len(self.jobs) < 151:
                self._create_job(job.component, job.origin, job.destination, job.phase)

    spec = load_scenario('railway03_slp')
    engine = ClosedTour(spec, Workload(()), RunConfig(seed=10021, fleet_size=2, horizon_s=2000),
                        physical_feedback=True, fleet_model='non_nested_5class', fixed_layout_contract=True,
                        enable_smart_chaining=True, dispatch_chaining=True)
    dock = engine.topology.facilities['brake_valve'][0]
    engine._create_job('brake_valve', dock, dock, 'test')
    engine._settle()
    engine._advance_to(2000)
    assert engine.agents[1].vehicle.dock_s == 8
    assert engine._approved_dock_s(engine.agents[1], engine.jobs[0]) == 4
    home_events = [e[0] for e in engine.event_log if e[1] == 'home']
    assert len(engine.idle) == 2 and len(home_events) == 1
    live = sum(job.delivered_s is not None for job in engine.jobs) * 3600 / home_events[0]
    assert live > 280 and engine.collisions == engine.headway_violations == engine.exclusive_violations == 0
    report = FixedLayoutCapacityAnalyzer().analyze(spec, runtime=engine,
        od_demands=[ODDemand(dock, dock, component='brake_valve')], online_throughput=live,
        reference_throughputs=(live,))
    assert live == report.l1_feasible_ref_jph <= report.u2_strengthened_math_ub_jph <= report.u1_structural_cut_jph


def test_two_link_exclusive_group_merges_padding_in_steady_state():
    from amr_sched.reservation import ReservationTable
    from amr_sched.rf_mars.traffic import Step
    from amr_sched.unified_runtime.rf_mars_engine import _GuardedCalendar

    # Two mandatory six-second traversals share one exclusive group.
    spec = _simple_map()
    edges = tuple(dict(e, physical_path_id=e['id'], resource=f'lane:{e["id"]}',
                       length_m=6, speed_limit_mps=1, min_lock_clear_s=1) for e in spec.edges)
    group = dict(id='shared', lock_mode='exclusive_lock', physical_path_ids=['pa', 'ab'], min_lock_clear_s=1)
    spec = replace(spec, edges=edges, runtime_bundle={'G3': {'exclusive_lock': [group]}})
    lanes = [e['resource'] for e in edges]
    calendar = _GuardedCalendar((), {lane: (('group:shared', 1),) for lane in lanes}, ReservationTable)
    calendar.audit_exclusive = True
    departures = []
    for index in range(20):
        order = lanes if index % 2 == 0 else lanes[::-1]
        depart, _, claims = calendar.plan(tuple(Step(lane, 6) for lane in order), index * 12, str(index))
        assert [(c.start, c.end) for c in claims[0] if c.resource == 'group:shared'] == [(depart, depart + 13)]
        calendar.commit(claims)
        departures.append(depart)
    assert set(b - a for a, b in zip(departures, departures[1:])) == {13}
    live = 3600 / 13
    assert live == pytest.approx(276.9230769) and calendar.exclusive_violations == 0
    # The service docks are the endpoints of the two-link traversals.
    report = FixedLayoutCapacityAnalyzer().analyze(spec, od_demands={('p', 'b'): 1, ('b', 'p'): 1},
        fleet_size=10, min_dock_service_s=1e-3, online_throughput=live, reference_throughputs=(live,))
    assert live == report.l1_feasible_ref_jph <= report.u2_strengthened_math_ub_jph <= report.u1_structural_cut_jph
