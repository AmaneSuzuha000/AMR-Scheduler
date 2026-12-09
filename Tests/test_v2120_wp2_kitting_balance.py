"""Frozen WP2 scoring, policy regressions and paired artifact verification."""
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from types import SimpleNamespace

import pytest

from amr_sched.algorithms.deta import DETA
from amr_sched.algorithms.hj_coopt import HJCoOpt, HJCoOptConfig
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine, _GuardedCalendar
from experiments.v2110_fixed_layout_cross_topo import run_p2_p3_fleet_sizing_and_ablation as legacy
from experiments.v2120_scientific_breakthroughs import run_wp2_kitting_balance_ablation as wp2
from experiments.v2120_scientific_breakthroughs import scoring_contract as score
from experiments.v2120_scientific_breakthroughs.run_wp1_exact_capacity_study import MOTIF_CLASS, motif_definitions


def _job(jid, *, released=0, assigned=None, picked=..., delivered=None, origin='a', destination='b'):
    if picked is ...:
        picked = assigned if delivered is not None else None
    return SimpleNamespace(id=jid, released_s=released, assigned_s=assigned, picked_s=picked, delivered_s=delivered,
                           origin=origin, destination=destination, component='brake_valve', payload=1,
                           due_s=float('inf'), wagon=None)


def test_frozen_saturated_cuts_deduplicate_and_count_only_physical_deliveries():
    jobs = [_job(0, assigned=3, delivered=1500), _job(1, assigned=4, delivered=3600),
            _job(2, assigned=10, delivered=4200), _job(3, released=300, assigned=7000),
            _job(4, released=3800, assigned=7200, delivered=14400), _job(5, released=200),
            _job(99, assigned=10, delivered=15)]
    groups = {0: 'A', 1: 'A', 2: 'B', 3: 'A', 4: 'A', 5: 'B'}
    events = [(200, 'home', 99, 0), (1500, 'chained_dispatch', 0, 2, 0),
              (3700, 'home', 1, 1), (4500, 'home', 2, 0), (4501, 'home', 2, 0)]

    def at(horizon):
        snapshot = [SimpleNamespace(**{k: (None if k in {'assigned_s', 'picked_s', 'delivered_s'} and v is not None
                                              and v > horizon else v) for k, v in vars(j).items()})
                    for j in (*jobs, jobs[0], jobs[2]) if j.released_s <= horizon]
        return score.score_saturated_run(snapshot, groups, {'A': 2, 'B': 1}, (e for e in events if e[0] <= horizon),
                                         horizon, reservation_wait_s=25, deadhead_s=111)

    one, four = at(3600), at(14400)
    assert one['generated_by_od'] == {'A': 3, 'B': 2}
    assert one['delivered_by_od'] == {'A': 2, 'B': 0}
    assert one['wip_by_od'] == {'A': 0, 'B': 1}
    assert one['backlog_by_od'] == {'A': 1, 'B': 1}
    assert one['max_wait_s_by_od'] == {'A': 3300, 'B': 3400}
    assert one['starvation_ratio'] == pytest.approx(1e9)
    assert one['home_returns_count'] == 1 and one['total_unique_deliveries'] == 2
    assert one['l2_kit_jph'] == one['l2_closed_jph'] == 0
    assert four['delivered_by_od'] == {'A': 3, 'B': 1}
    assert four['closed_by_od'] == {'A': 2, 'B': 1}
    assert four['l2_kit_jph'] == .75 and four['l2_closed_jph'] == .5
    assert four['l2_closed_formula'] == 'uniform_od_legacy_v211'
    assert four['total_unique_deliveries'] == 4 and four['chains_count'] == 1
    assert four['starvation_ratio'] == 1.5
    assert (four['reservation_wait_s'], four['deadhead_s']) == (25, 111)


def test_frozen_keyed_score_tracks_exogenous_arrivals_through_each_deadline():
    wagons = {1: SimpleNamespace(disassembly_start_s=2400, completed_s=7200),
              2: SimpleNamespace(disassembly_start_s=86000, completed_s=96300),
              3: SimpleNamespace(disassembly_start_s=3800, completed_s=14600),
              4: SimpleNamespace(disassembly_start_s=None, completed_s=None),
              5: SimpleNamespace(disassembly_start_s=87400, completed_s=95000)}
    arrivals = {1: 100, 2: 85500, 3: 3000, 4: 85000, 5: 86400}
    admission = {1: 1200, 2: 85800, 3: 3700, 5: 87000}
    result = score.score_production_run(wagons, arrivals, admission, {2, 3},
                                        window_end_s=86400, observed_through_s=97200)
    assert result['eligible_wagons'] == 4
    assert result['completed_wagons'] == 2
    assert result['within_3h_from_arrival_rate'] == .5
    assert result['within_3h_from_disassembly_rate'] == 1
    assert result['restricted_turnaround_from_arrival_s'] == (7100 + 3 * 10800) / 4
    assert result['rework']['completion_rate'] == .5 and result['rework']['admission_wait_s'] == 500
    assert result['non_rework']['admission_wait_s'] == 1100
    assert result['wagon_outcomes'][1]['deadline_s'] == 96300
    with pytest.raises(ValueError, match='Arrival deadline unobserved'):
        snapshot = {**wagons, 2: SimpleNamespace(disassembly_start_s=86000, completed_s=None)}
        score.score_production_run(snapshot, arrivals, admission, {2, 3},
                                   window_end_s=86400, observed_through_s=96000)


def test_legacy_defaults_replay_frozen_workshop_e(monkeypatch):
    cfg = HJCoOptConfig()
    assert not cfg.enable_kitting_balanced_dispatch and not cfg.enable_mix_guarded_chaining
    default = wp2.options
    frozen = json.loads(legacy.OUTPUT.read_text(encoding='utf-8'))['ablation']
    spec = legacy.scenario('Workshop-E')
    for arm, old_arm in ((wp2.B0, 'B0'), (wp2.B3, 'B3'), (wp2.B4, 'B4')):
        case = legacy.make_case('Workshop-E', 20, legacy.A0, old_arm, 10021)
        control = legacy.FixedLayoutProbe(spec, case)

        def explicit_flags(name):
            options = default(name)
            options['enable_mix_guarded_chaining'] = False
            if options['hj_coopt'] is not None:
                options['hj_coopt'] = replace(options['hj_coopt'], enable_kitting_balanced_dispatch=False,
                                               enable_mix_guarded_chaining=False)
            return options

        monkeypatch.setattr(wp2, 'options', explicit_flags)
        explicit = wp2.WP2Probe(spec, dict(case, arm=arm))
        for engine in (control, explicit):
            engine._settle()
            engine._advance_to(case['horizon_s'])
        assert explicit.event_log == control.event_log
        assert explicit.jobs == control.jobs
        assert explicit._event_agv_s == control._event_agv_s
        assert explicit.calendar.bookings == control.calendar.bookings
        old = next(row for row in frozen if row['case'] == case)
        assert explicit.bounds()['l2'] == old['bounds']['l2']
        assert sum(j.delivered_s is not None for j in explicit.jobs) == old['completed_transports']
        assert explicit._event_agv_s['waiting_reservation_s'] == old['reservation_wait_s']


def test_stage_2a_single_switch_reproduces_workshop_e_paradox():
    before, after = wp2.options(wp2.B4), wp2.options(wp2.S2A)
    assert replace(before['hj_coopt'], enable_chain_agv_dispatch=False) == after['hj_coopt']
    assert {k: v for k, v in before.items() if k != 'hj_coopt'} == {k: v for k, v in after.items() if k != 'hj_coopt'}
    rows = [wp2.run_case(legacy.make_case('Workshop-E', 20, legacy.A0, arm, 10021))
            for arm in (wp2.B4, wp2.S2A)]
    a, b = (row['saturation'] for row in rows)
    assert rows[0]['demand_sha256'] == rows[1]['demand_sha256']
    assert b['l2_kit_jph'] > a['l2_kit_jph'] and b['total_unique_deliveries'] < a['total_unique_deliveries']
    assert b['starvation_ratio'] < a['starvation_ratio']


def test_bounded_deficit_does_not_flood_a_blocked_or_infeasible_od():
    healthy = _job(10001, released=100)
    blocked = _job(10002, released=100, origin='x', destination='y')
    infeasible = _job(10003, released=100, origin='z', destination='x')
    prior = [_job(i, assigned=1, delivered=3) for i in range(10000)]
    vehicle = SimpleNamespace(permits=lambda *args: True)
    agent = SimpleNamespace(id=0, vehicle=vehicle, job=None)
    engine = SimpleNamespace(now=100, jobs=[*prior, healthy, blocked, infeasible], agents=[agent])
    policy = HJCoOpt(HJCoOptConfig(enable_kitting_balanced_dispatch=True))
    deficits = policy.mix_deficits(engine, [healthy, blocked])
    assert deficits[healthy.id] == 0 and deficits[blocked.id] == 5000
    assert 119 < policy.deficit_boost(deficits[blocked.id]) < 120
    jobs = [blocked, infeasible, healthy]
    costs = policy.dispatch_costs(engine, [agent], jobs, {(0, healthy.id): 40, (0, blocked.id): 500})
    assert (0, infeasible.id) not in costs
    requests = DETA().propose(engine.now, jobs, [agent], {k: round(v) for k, v in costs.items()},
                              blocked_jobs={blocked.id}, prefer_costs=True)
    assert [r.job_id for r in requests] == [healthy.id]


class _MotifEngine(RFMarsEngine):
    def _fleet_mix(self, size):
        return (MOTIF_CLASS,) * size


def test_mix_guarded_chain_commits_safe_continuous_dock_tours():
    spec, _, demand, _, _ = motif_definitions()[2]
    engine = _MotifEngine(spec, Workload(()), RunConfig(seed=10021, fleet_size=1, horizon_s=200),
                          authority_level=legacy.A0, enable_mix_guarded_chaining=True, traffic_native=False)
    assert isinstance(engine.calendar, _GuardedCalendar)
    for _ in range(3):
        for od in demand:
            engine._create_job(od.component, od.sources[0], od.targets[0], 'saturated')
    engine._settle()
    engine._advance_to(200)
    chains = [ev for ev in engine.event_log if ev[1] == 'chained_dispatch']
    assert len(chains) >= 3 and engine._traffic_counts['mix_chain_verified'] == len(chains)
    assert any(engine.jobs[before].destination == engine.jobs[after].origin for _, _, before, after, _ in chains)
    assert all(j.delivered_s is not None for j in engine.jobs)
    assert engine.collisions == engine.headway_violations == engine.exclusive_violations == engine.capability_violations == 0
    assert engine.commitment_guard.audit.hard_tier_preempt_violations == 0
    with pytest.raises(PermissionError, match='A0_FIXED_STRICT'):
        _MotifEngine(spec, Workload(()), RunConfig(fleet_size=1, horizon_s=200),
                     authority_level=legacy.A1, enable_mix_guarded_chaining=True)


@pytest.fixture(scope='module')
def artifact():
    return json.loads(wp2.OUTPUT.read_text(encoding='utf-8'))


def test_full_wp2_artifact(artifact):
    assert artifact['run_id'] == 'v2120_wp2' and 8 <= artifact['workers'] <= 12
    assert artifact['content_sha256'] == legacy.digest({k: v for k, v in artifact.items() if k != 'content_sha256'})
    reconciliation = artifact['source_reconciliation']
    assert reconciliation['historical_scoring_sha256'] == artifact['protocol']['scoring_sha256']
    v2130_successor_sources = {
        'amr_sched/unified_runtime/rf_mars_engine.py':
            '63151c5be2c392afd4f12d374b3dd7a108e907dd40e10994bafb94322a8db8d6',
        'amr_sched/unified_runtime/fixed_layout_capacity.py':
            '66241139c4a0fb7d76262e68abd0f74de7bc5fd8585a351077bbd5cc8c832511',
    }
    reconciled = reconciliation['current_source_sha256']
    current = wp2.current_source_hashes(artifact['source_sha256'])
    assert current.keys() == reconciled.keys() and len(reconciled) == 8
    assert {path: sha for path, sha in current.items() if sha != reconciled[path]} == v2130_successor_sources
    assert reconciliation['current_scoring_sha256'] == sha256(Path(score.__file__).read_text(encoding='utf-8').encode()).hexdigest()
    assert reconciliation['rechecked_cases'] and reconciliation['outcome'] == 'MATCHED'
    assert artifact['protocol']['stage_order'] == ['2A', '2B', '2C']
    assert artifact['protocol']['dev_seeds'] == [10021, 10022, 10023]
    assert artifact['protocol']['raw_delivery_ni_margin'] == -.03
    assert artifact['protocol']['arrival_compliance_ni_margin'] == -.015
    assert artifact['bound_inversions'] == 0 and not any(artifact['safety_totals'].values())
    assert artifact['stage_2a']['workshop_e_steady_paradox_replicated']
    assert artifact['stage_2a']['production_outcomes_identical']
    diagnostic = artifact['v211_diagnostic_replication']
    assert diagnostic['tuning_eligible'] is False and diagnostic['stage'] == '2A'
    cases = [row['case'] for row in artifact['runs']]
    assert Counter(map(legacy.digest, cases)) == Counter(map(legacy.digest, wp2.plan(wp2.ARMS)))
    assert Counter(legacy.digest(row['case']) for row in diagnostic['runs']) == Counter(
        map(legacy.digest, wp2.plan((wp2.B4, wp2.S2A), diagnostic=True)))
    assert artifact['arm_options'][wp2.B4]['hj_coopt'] == asdict(wp2.options(wp2.B4)['hj_coopt'])
    inputs = defaultdict(set)
    for row in (*artifact['runs'], *diagnostic['runs']):
        case = row['case']
        inputs[(*wp2._stratum(case), case['seed'])].add((row['demand_sha256'], row['disturbance_sha256']))
        legacy.verify_shock_exposure(row, case)
        assert row['event_time_balance_ok'] and not any(row['safety'].values())
        if case['physical_feedback']:
            assert len(row['shield_sha256']) == 64 and 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']
        if row['saturation'] is not None:
            s, b = row['saturation'], row['bounds']
            assert b['u1'] + 1e-9 >= b['u2'] and b['u_tight'] + 1e-9 >= b['l1_kit'] >= b['l2_kit'] >= b['l2_closed']
            assert s['total_unique_deliveries'] == sum(s['delivered_by_od'].values()) <= row['completed_transports']
            assert s['l2_kit_jph'] == len(s['delivered_by_od']) * min(s['delivered_by_od'].values()) * 3600 / s['horizon_s']
            assert s['l2_closed_jph'] == len(s['closed_by_od']) * min(s['closed_by_od'].values()) * 3600 / s['horizon_s']
            for group, generated in s['generated_by_od'].items():
                assert generated == sum(s[k][group] for k in ('delivered_by_od', 'backlog_by_od', 'wip_by_od'))
                assert 0 <= s['closed_by_od'][group] <= s['delivered_by_od'][group]
        else:
            p = row['production']
            assert p['window_end_s'] == 86400 and p['wms_conservation_ok']
            wagons = p['wagon_outcomes']
            assert len({w['wagon_id'] for w in wagons}) == p['eligible_wagons'] == len(wagons)
            assert all(w['arrival_s'] < 86400 and w['deadline_s'] == w['arrival_s'] + 10800 <= p['observed_through_s']
                       for w in wagons)
            assert sum(w['completed_s'] is not None and w['completed_s'] <= w['deadline_s'] for w in wagons
                       ) == p['within_3h_from_arrival_count']
    assert all(len(hashes) == 1 for hashes in inputs.values())
    decision = artifact['decision']
    assert decision['stage_2c_promoted'] == (not any(decision['stage_2c_failing_strata'].values()))
    assert (decision['candidate'] == wp2.S2C) == decision['stage_2c_promoted']


def test_mix_guard_empirically_improves_workshop_e_balance(artifact):
    panel = defaultdict(list)
    for row in artifact['runs']:
        case = row['case']
        if case['scenario_id'] == 'Workshop-E' and case['horizon_s'] == 3600 and case['shock'] == 'steady':
            panel[case['arm']].append(row['saturation']['starvation_ratio'])
    assert median(panel[wp2.S2C]) < median(panel[wp2.B4])
    assert sum(r.get('mix_chain_audit', {}).get('mix_chain_verified', 0) for r in artifact['runs']
               if r['case']['arm'] == wp2.S2C) > 0


@pytest.mark.parametrize('jobs,events,match', [
    ([_job(1), _job(1, origin='x')], [], 'Conflicting duplicate'),
    ([_job(1, delivered=9)], [], 'missing or inconsistent'),
    ([_job(1, assigned=1, picked=None, delivered=9)], [], 'missing or inconsistent'),
    ([_job(1, assigned=1, picked=9, delivered=8)], [], 'missing or inconsistent'),
    ([_job(1, released=5, assigned=4)], [], 'missing or inconsistent'),
    ([_job(1, released=float('nan'))], [], 'non-finite'),
    ([_job(1, assigned=2, picked=3, delivered=11)], [], 'observation cut'),
    ([_job(1)], [(float('inf'), 'home', 1)], 'non-finite'),
])
def test_saturated_scoring_rejects_conflicting_or_invalid_evidence(jobs, events, match):
    with pytest.raises(ValueError, match=match):
        score.score_saturated_run(jobs, {1: 'A'}, {'A': 1}, events, 10, reservation_wait_s=0, deadhead_s=0)


@pytest.mark.parametrize('admitted,start,done,match', [
    (5, 4, None, 'inconsistent'), (None, 4, None, 'inconsistent'), (2, None, 10, 'inconsistent'),
    (2, 4, float('nan'), 'non-finite'), (2, 4, 12001, 'observation cut'),
])
def test_production_scoring_rejects_inconsistent_milestones(admitted, start, done, match):
    with pytest.raises(ValueError, match=match):
        score.score_production_run({1: SimpleNamespace(disassembly_start_s=start, completed_s=done)},
                                   {1: 1}, {1: admitted}, set(), window_end_s=1000, observed_through_s=12000)
