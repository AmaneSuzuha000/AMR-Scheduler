"""Physical-feedback, online decisions, selective recovery, and W3 custody regressions."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from heapq import heapify
from inspect import signature
import json
from math import ceil
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from amr_sched.algorithms.headway_cbf import HeadwayCBF, MetricShield, ShieldResult
from amr_sched.algorithms.online_crc_lns import (
    OnlineCRCLNSConfig, OnlineCRCLNSCoordinator, RollingItem, StationChoice,
)
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import _fork, executor_replay
from amr_sched.unified_runtime.dynamic_recovery import (
    DynamicRecoveryConfig, PersistentEscapeMemory, SelectiveDynamicRecoveryController,
)
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T6
from experiments.v2100_codesign_sota.run_w1_layout_codesign import _spec, run_production
from experiments.v2100_codesign_sota.run_w2_crc_lns_v3_holdout import ARMS, CASES, HERE, OUTPUT
from experiments.v2100_codesign_sota import finalize_v2100, run_w3_blind_confirmation_v2100 as blind


@pytest.mark.parametrize('mode', (T0, T6))
def test_l3_physical_feedback_full_shift(mode):
    row = run_production(_spec('L3_twin_arterial'), seed=10021, regime='R1', planner=mode,
                         physical_feedback=True)
    assert row['cbf_evaluations'] > 0
    assert row['horizon_s'] == 86400
    assert row['safety']['cbf_unapplied_interventions'] == 0
    assert not any(row['safety'].values())
    assert row['strict_conservation_ok'] and row['event_time_balance_ok']


def test_online_crc_coupled_search_replays_and_obeys_budget():
    candidates = (
        RollingItem(2, 'wheelset', 3, 1500, 30, 400, (StationChoice('A', 30, 530), StationChoice('B', 50, 0))),
        RollingItem(1, 'wheelset', 4, 20, 45, 120, (StationChoice('A', 45, 530), StationChoice('B', 55, 0)), 3),
        RollingItem(1, 'bogie', 5, 0, 150, weight=2),
    )
    first, second = OnlineCRCLNSCoordinator(), OnlineCRCLNSCoordinator()
    assert first.replan(200, lambda *, deadline_s: iter(candidates)) and second.replan(200, lambda *, deadline_s: iter(candidates))
    for name in ('wagon_priority_boost', 'transport_urgency_bonus', 'preferred_station_map'):
        guidance = getattr(first, name)
        assert guidance and guidance == getattr(second, name)
    assert first.preferred_station_map[1, 'wheelset'] == 'B'
    assert first.audit()['eta_feedback_samples'] == 3
    assert 0 < first.audit()['max_replan_ms'] <= 150
    assert first.audit()['over_budget_replans'] == 0
    assert not first.replan(201, lambda: pytest.fail('interval was ignored'))
    with pytest.raises(ValueError):
        OnlineCRCLNSConfig(budget_ms=151)


def _engine(**options):
    return RFMarsEngine(config=RunConfig(seed=10021, horizon_s=3600, fleet_size=12), **options)


def test_runtime_disabled_policy_matches_legacy_defaults():
    defaults = signature(RFMarsEngine).parameters
    assert defaults['traffic_planner_mode'].default == T0
    for key in ('enable_online_crc_lns', 'enable_dynamic_recovery', 'enable_pdg_liveness',
                'enable_commitment_preemption'):
        assert defaults[key].default is False
    left = _engine()
    right = _engine(enable_online_crc_lns=False, online_crc_lns_config=OnlineCRCLNSConfig(max_iters=1),
                    enable_dynamic_recovery=False, dynamic_recovery_config=DynamicRecoveryConfig())
    left.run()
    right.run()
    assert left.event_log == right.event_log
    assert left.calendar.bookings == right.calendar.bookings
    assert left.research_kpis() == right.research_kpis()
    assert left.online_crc_lns_audit == left.dynamic_recovery_audit == {'enabled': False}


def test_online_pending_and_execution_commitments():
    engine = _engine(enable_online_crc_lns=True, traffic_planner_mode=T6)
    engine.run(300)
    assert engine.online_crc_lns_audit['decisions_applied'] == 0
    pickup = engine.topology.facilities['brake_valve'][0]
    dropoff = engine.topology.facilities['assembly'][0]
    engine.inject_urgent(pickup, dropoff, component='brake_valve', due_slack_s=240)
    engine.run(1200)
    assert engine.online_crc_lns_audit['eta_feedback_samples'] > 0
    assert engine.online_crc_lns_audit['decisions_applied'] > 0
    assert engine.online_crc_lns_audit['over_budget_replans'] == 0
    assert engine.online_crc_lns_audit['commitment_rejections'] == 0
    committed = next(j for j in engine.jobs if j.picked_s is not None)
    prior = vars(committed).copy()
    engine.pending[committed.id] = committed
    assert committed.id not in {i.job_id for i in engine._online_snapshot()}
    assert vars(committed) == prior
    del engine.pending[committed.id]


def test_selective_admission_and_persistent_rework_recovery():
    controller = SelectiveDynamicRecoveryController()
    engine = SimpleNamespace(now=10., active_wagons=5, process_topology_mode='nested_blocks',
                             _on_material_admission=lambda w, _: ('seal',) if w.spec.id == 1 else (),
                             _wagon_facility=lambda stage, w: f'{stage}-{w.spec.id}', facility_queues=defaultdict(list),
                             _bay_outages={('bogie_core', 'bogie_core-3'): 15}, _bay_capacities={},
                             _duration=lambda w, stage: 12000,
                             _exogenous_arrivals=dict.fromkeys(range(1, 6), 0),
                             has_class_rework=lambda wid, _: wid in {1, 2, 4}, _material_held_wagons={},
                             _has_release_pressure=lambda: True)
    wagons = [SimpleNamespace(spec=SimpleNamespace(id=i)) for i in range(1, 6)]
    engine.facility_queues['bogie_core', 'bogie_core-2'].append(wagons[1])
    assert [controller.blocked(engine, w) for w in wagons[:3]] == [True, False, True]
    controller.on_admission(engine, wagons[1])
    assert controller.counts['healthy_bypasses'] == 1
    assert controller.counts['selective_deferrals'] == 2
    controller.on_rework_entry(engine, 1)
    controller.on_rework_entry(engine, 2)
    assert not controller.surge and not controller.blocked(engine, wagons[4])
    controller.on_rework_entry(engine, 4)
    assert controller.surge and controller.counts['rework_surge_activations'] == 1
    assert controller.blocked(engine, wagons[4])
    controller.on_delivery(engine, SimpleNamespace(wagon=4, phase='nested_return', component='wheelset'))
    assert not controller.surge and not controller.blocked(engine, wagons[4])
    memory = PersistentEscapeMemory(10, 60)
    corridor = ('wheelset', 'a', 'b', 'p')
    memory.record(corridor, 0, False)
    assert memory.cooling(corridor, 9) and not memory.cooling(corridor, 10)
    memory.record(corridor, 10, False)
    assert memory.cooling(corridor, 29) and not memory.cooling(corridor, 30)
    memory.record(corridor, 30, True)
    assert memory.preference(corridor, 30) > memory.preference(corridor, 90) > 0
    assert not memory.cooling(corridor, 30) and memory.hits == 2


def test_holdout_integrity_and_solver_custody():
    artifact = json.loads(OUTPUT.read_bytes())
    assert artifact['complete'] and artifact['solver_sha256'] == sha256((HERE / 'crc_lns_v3.py').read_bytes()).hexdigest()
    assert [tuple(row[k] for k in ('seed', 'W')) for row in artifact['instances']] == list(CASES)
    assert set(artifact['arms']) == set(ARMS)
    summary = artifact['summary']
    assert summary['instances'] == summary['dual_certified_instances'] == 12
    assert summary['schedules'] == 84
    assert summary['verifier_violations'] == summary['negative_bound_gaps'] == 0
    for row in artifact['instances']:
        assert row['lower_bounds']['dual_certified']
        assert all(a['valid'] and a['certified_gap_percent'] >= 0 for a in row['arms'].values())
    assert all(row['holm_p'] >= row['wilcoxon_p'] for row in artifact['comparisons'].values())


def test_blind_runner_smoke_resumes_verifies_hashes_and_refreshes_safety(tmp_path):
    # Verify the factorial structure without allocating the blind seed panel.
    plan = blind.cases((10021,))
    assert sum(k[0] == 'production' for k in plan) == 28
    assert sum(k[0] == 'saturated' for k in plan) == 6
    command = [sys.executable, '-B', '-m', blind.__name__, '--smoke', '--out-dir', str(tmp_path), '--workers', '3']
    subprocess.run(command, cwd=blind.ROOT, check=True, timeout=90)
    spec_path = tmp_path / blind.SPEC
    frozen = json.loads(spec_path.read_bytes())
    report = json.loads((tmp_path / blind.OUTPUT).read_bytes())
    assert frozen['seeds'] == report['seeds'] == [10021]
    assert report['frozen_protocol_sha256'] == sha256(spec_path.read_bytes()).hexdigest()
    assert frozen['source_sha256'] == blind.source_hashes()
    assert frozen['text_hash_policy'] == 'lf_canonical_utf8'
    assert frozen['binary_hash_policy'] == 'raw_bytes'
    assert report['panel_complete'] and report['safety_pass'] and report['expected_runs'] == 3
    assert len(report['comparisons']) == len(frozen['comparisons']) == 10
    safety = report['applicable_safety_split']
    assert safety['production']['checks']['cbf_violations'] == {'applicable_runs': 2, 'violations': 0}
    assert safety['saturated']['checks']['cbf_violations'] == {'applicable_runs': 0, 'violations': 0}
    assert all(r['safety_refreshed_through_s'] == r['horizon_s'] + r['followup_s'] for r in report['runs'])
    assert all(r['cbf_evaluations'] == r['eligible_planar_motion_steps'] > 0
               for r in report['runs'] if r['physical_shield_evaluated'])
    assert all(r['dynamic_recovery_audit']['commitment_violations'] == 0
               for r in report['runs'] if r.get('dynamic_recovery_audit', {}).get('enabled'))
    subprocess.run([*command, '--resume'], cwd=blind.ROOT, check=True, timeout=30)
    corrupted = deepcopy(report)
    row = corrupted['runs'][0]
    del row['shift_end']['wagon_completions']
    row['row_sha256'] = blind.digest({k: v for k, v in row.items() if k != 'row_sha256'})
    blind._dump(tmp_path / blind.OUTPUT, corrupted)
    with pytest.raises(ValueError, match='Invalid W3 row.*shift_end'):
        blind.run_panel(tmp_path, workers=3, smoke=True, resume=True)
    blind._dump(tmp_path / blind.OUTPUT, report)
    with blind._panel_lock(tmp_path / blind.OUTPUT):
        with pytest.raises(FileExistsError):
            blind.run_panel(tmp_path, workers=3, smoke=True, resume=True)
    frozen['source_sha256']['amr_sched/unified_runtime/rf_mars_engine.py'] = '0' * 64
    spec_path.write_text(json.dumps(frozen), encoding='utf-8')
    with pytest.raises(ValueError, match='Frozen protocol differs'):
        blind.freeze(spec_path, smoke=True, require_existing=True)

def test_standalone_recovery_initializes_and_preserves_dispatch_chaining():
    for chaining in (False, True):
        engine = _engine(enable_dynamic_recovery=True, hj_coopt=None, dispatch_chaining=chaining)
        engine.step(300)
        assert engine.now == 300 and engine.hj_coopt is None
        assert engine.dispatch_chaining is chaining
        assert engine.dynamic_recovery_audit['enabled'] is True


def _production_case(cell, arm=blind.RECOVERY):
    key = ('production', blind.LAYOUTS[0], cell, arm, 10021)
    return blind._case_specs((key,))[0]


def test_native_cbf_type_error_fails_closed(monkeypatch):
    spec = _production_case('R1')
    session, _, _ = blind._production_session(spec)
    engine = session._engine

    def broken_shield(self, **kwargs):
        raise TypeError('injected native shield failure')

    monkeypatch.setattr(MetricShield, 'evaluate', broken_shield)
    with pytest.raises(TypeError, match='injected native shield failure'):
        session._advance(1800)
    assert engine.eligible_planar_motion_steps == 1 and engine.cbf_evaluations == 0
    row = dict(case=spec['case'], horizon_s=1800, followup_s=0, safety_refreshed_through_s=1800,
               safety=dict.fromkeys(blind.COUNTERS, 0), physical_shield_evaluated=True,
               cbf_evaluations=engine.cbf_evaluations, eligible_planar_motion_steps=engine.eligible_planar_motion_steps,
               strict_conservation_ok=True, event_time_balance_ok=True, followup_end={'wagon_completions': 0})
    audit = blind._safety([row])['production']
    assert not audit['passed'] and audit['checks']['native_cbf_evaluated']['violations'] == 1
    row['cbf_evaluations'] = 1
    assert blind._safety([row])['production']['passed']
    for counter in blind.COUNTERS:
        invalid = dict(row, safety={**row['safety'], counter: None})
        assert not blind._safety([invalid])['production']['passed'], counter


def test_custom_temporal_only_headway_fails_closed_with_physical_feedback():
    class TemporalOnly(HeadwayCBF):
        def allows(self, owner, now_s, resources, *, planar_state=None):
            return super().allows(owner, now_s, resources)

    engine = _engine(headway=TemporalOnly(metric_shield=MetricShield()), physical_feedback=True)
    with pytest.raises(RuntimeError, match='requires a fresh native planar decision'):
        engine.run()
    assert engine.eligible_planar_motion_steps == 1 and engine.cbf_evaluations == 0
    assert engine.headway_violations == 1
    assert not any(kind == 'MotionGrant' and resource.startswith('lane:')
                   and not resource.startswith('lane:rf-mars-parking')
                   for _, kind, *_, resource in engine.event_log)


def test_custom_headway_cannot_mutate_planar_command_in_place():
    class CommandMutator(HeadwayCBF):
        def allows(self, owner, now_s, resources, *, planar_state=None):
            if planar_state is not None:
                planar_state['command'] = (0.0, 0.0)
            return super().allows(owner, now_s, resources, planar_state=planar_state)

    engine = _engine(headway=CommandMutator(metric_shield=MetricShield()), physical_feedback=True)
    with pytest.raises(RuntimeError, match='requires a fresh native planar decision'):
        engine.run()
    assert engine.eligible_planar_motion_steps == 1 and engine.cbf_evaluations == 0
    assert engine.headway_violations == 1


@pytest.mark.parametrize('shield_action', ('steering', 'small_steering', 'intervening_recheck'))
def test_native_cbf_grants_only_the_approved_straight_lane_command(monkeypatch, shield_action):
    session, _, _ = blind._production_session(_production_case('R1'))
    engine = session._engine
    shield = engine._headway.metric_shield
    native_evaluate = shield.evaluate
    rebook = engine._cbf_rebook_tail
    samples, rebooks = [], []

    def evaluate(**snapshot):
        samples.append((engine.now, snapshot))
        if len(samples) == 1:
            omega = -.80 if shield_action == 'steering' else 5e-4 if shield_action == 'small_steering' else 0.
            return ShieldResult(.55, omega, 1, 0, 0.)
        if len(samples) == 2 and shield_action == 'intervening_recheck':
            return ShieldResult(.25, 0., 1, 0, 0.)
        return native_evaluate(**snapshot)

    def record_rebook(agent, source, steps, *, min_hold_s=0):
        rebooks.append((agent.id, agent.job.id, source, steps[0], min_hold_s))
        return rebook(agent, source, steps, min_hold_s=min_hold_s)

    monkeypatch.setattr(shield, 'evaluate', evaluate)
    monkeypatch.setattr(engine, '_cbf_rebook_tail', record_rebook)
    session._advance(1800)
    assert len(rebooks) == 1 and engine._cbf_unapplied_interventions == 0
    agent, job, source, step, hold = rebooks[0]
    started, original = samples[0]
    grant = min(e[0] for e in engine.event_log if e[1:] == ('MotionGrant', job, agent, step.resource))
    expect_recheck = shield_action == 'intervening_recheck'
    assert engine.cbf_recheck_evaluations == int(expect_recheck)
    assert engine.cbf_evaluations == engine.eligible_planar_motion_steps
    if expect_recheck:
        checked_at, rechecked = samples[1]
        assert checked_at == started
        assert {k: v for k, v in rechecked.items() if k != 'command'} == {
            k: v for k, v in original.items() if k != 'command'}
        target = engine._arc_endpoints[step.resource, source]
        length = engine._traffic_arc_index[source, target, step.resource].length_m
        slowed_s = max(round(length / original['command'][0]) + 1, ceil(length / .55))
        assert rechecked['command'] == (length / slowed_s, 0.)
    assert hold == 2 and grant >= started + hold
    assert engine._cbf_safe_stops == 1 and engine._cbf_speed_interventions == 0
    assert any(t == grant and snap['pose'] == original['pose'] for t, snap in samples[1:])


def test_hidden_rework_draw_preserves_remaining_work_admission_plan_and_recovery(monkeypatch):
    session, _, _ = blind._production_session(_production_case(blind.S3))
    engine = session._engine
    engine._release_hold_queue[:] = list(engine.wagons.values())[:8]
    engine._release_burst_until_s = 1200
    engine.active_wagons = 3
    hj = engine.hj_coopt
    hj.config = replace(hj.config, enable_kit_3h_wip_control=True)
    recovery = engine._dynamic_recovery
    online = engine._online_crc_lns
    captured = []

    def record_score(engine, ranked, index):
        captured[:] = ranked
        return index

    monkeypatch.setattr(hj, 'protect_window', record_score)

    def decisions():
        recovery.review(engine)
        remaining = tuple(engine._downstream_context(w, 'disassembly') for w in engine._release_hold_queue)
        index = hj.admission(engine)
        assert captured and index is not None
        assert online.replan(engine.now, engine._online_snapshot, force=True)
        guidance = tuple(getattr(online, name).copy() for name in (
            'wagon_priority_boost', 'transport_urgency_bonus', 'preferred_station_map'))
        return (remaining, tuple(captured), index, guidance, recovery.cone, recovery.recovering, recovery.surge,
                tuple(recovery.blocked(engine, w) for w in engine._release_hold_queue))

    before = decisions()
    for wagon in engine._release_hold_queue:
        key = wagon.spec.id, 'wheelset'
        assert key not in engine._rework_revealed and not engine.has_class_rework(*key)
        engine._rework[key] = not engine._rework[key]
    online.clear_guidance()
    assert decisions() == before
    wagon = engine._release_hold_queue[0]
    key = wagon.spec.id, 'wheelset'
    prior = engine._duration(wagon, 'wheelset')
    engine.reveal_rework(*key)
    assert engine.has_class_rework(*key) == engine._rework[key]
    assert engine._duration(wagon, 'wheelset') != prior


def test_cvcr_d2_ignores_unannounced_faults_and_hidden_rework():
    spec = _production_case(blind.D2)
    session, _, _ = blind._production_session(spec)
    session.run(2000)
    engine = session._engine
    future_faults = [row for row in engine.events if row[0] == 2700]
    assert len(future_faults) == 2
    fork, shadow = _fork(engine, None)
    assert all(row[0] != 2700 for row in fork.events)
    shadow._advance(3100)
    assert not any(e[1] in {'fault_bay_outage', 'fault_lane_closure'} for e in fork.event_log)
    scheduled = executor_replay(engine, horizon=3100)
    assert scheduled is not None
    engine.events[:] = [row for row in engine.events if row not in future_faults]
    heapify(engine.events)
    assert executor_replay(engine, horizon=3100) == scheduled
    for key in engine._rework.keys() - engine._rework_revealed:
        engine._rework[key] = not engine._rework[key]
    assert executor_replay(engine, horizon=3100) == scheduled
    engine.events.extend(future_faults)
    heapify(engine.events)
    engine._announced_events.update(row[1] for row in future_faults)
    announced, shadow = _fork(engine, None)
    shadow._advance(3100)
    assert {'fault_bay_outage', 'fault_lane_closure'} <= {e[1] for e in announced.event_log}


def test_w3_paired_missing_or_nan_endpoint_raises():
    protocol = blind.protocol(smoke=True, workers=3)
    comparison = next(c for c in protocol['comparisons'] if c[-1] == 'wagon_completions')
    left, right = protocol['assignment'][:2]
    hashes = dict.fromkeys(('demand_sha256', 'cohort_sha256', 'shock_trace_sha256'), 'abc')
    first = dict(case=left, shift_end={'wagon_completions': 1}, **hashes)
    for endpoints in ({}, {'wagon_completions': float('nan')}):
        with pytest.raises(ValueError, match='Missing or non-finite primary endpoint'):
            blind.paired([first, dict(case=right, shift_end=endpoints, **hashes)], [10021], [comparison])


def test_track2b_interactions_are_registered_and_share_global_holm(monkeypatch):
    seeds = tuple(range(1, 9))  # Synthetic paired outcomes only.
    monkeypatch.setattr(blind, '_blind_seeds', lambda: seeds)
    monkeypatch.setattr(blind, 'BLIND_RUNS', 34 * len(seeds))
    monkeypatch.setattr(blind, '_case_specs', lambda assignment, **kw: [])
    monkeypatch.setattr(blind, 'source_hashes', dict)
    protocol = blind.protocol()
    registered = [c for c in protocol['comparisons'] if c[0] == 'track2b']
    interactions = [c for c in registered if c[9:]]
    assert len(protocol['comparisons']) == 348
    assert {(c[4], c[8]) for c in interactions} == {
        (arm, metric) for arm in (blind.T3, blind.T6) for metric in blind.SATURATED_METRICS}
    assert all((c[3], c[5], c[6], c[9]) == (blind.LAYOUTS[1], blind.LAYOUTS[1], T0, blind.LAYOUTS[0])
               for c in interactions)
    rates = ((10, 12, 15), (20, 23, 29))
    waits = ((.7, .6, .5), (.6, .45, .35))
    rows = [dict(case=key, shift_end=dict(jobs_per_hour=rates[i][j] + seed, reservation_wait_share=waits[i][j]),
                 demand_sha256=str(seed), cohort_sha256=str(seed), shock_trace_sha256='synthetic')
            for key in protocol['assignment'] if key[0] == 'saturated'
            for _, layout, _, arm, seed in [key]
            for i, j in [(blind.LAYOUTS.index(layout), (T0, blind.T3, blind.T6).index(arm))]]
    results = blind.paired(rows, seeds, registered)
    realized = {(r['arm'], r['metric']): r for r in results if 'interaction_control_layout' in r}
    assert {k: r['mean_delta'] for k, r in realized.items()} == {
        (blind.T3, 'jobs_per_hour'): 1, (blind.T6, 'jobs_per_hour'): 4,
        (blind.T3, 'reservation_wait_share'): -.05, (blind.T6, 'reservation_wait_share'): -.05}
    for row in realized.values():
        assert row['n_pairs'] == len(seeds) and row['p_value'] == 2 / 2 ** len(seeds)
        assert row['p_holm'] == len(registered) * row['p_value']
    control = blind._contrast_cases(interactions[0], seeds[0])[-1]
    with pytest.raises(ValueError, match='Missing paired case'):
        blind.paired([r for r in rows if tuple(r['case']) != control], seeds, interactions)
    next(r for r in rows if tuple(r['case']) == control)['cohort_sha256'] = 'bad'
    with pytest.raises(ValueError, match='Unpaired.*cohort_sha256'):
        blind.paired(rows, seeds, interactions)


def test_finalizer_renders_every_blind_cell_and_both_rework_windows():
    shift = dict(wagon_completions=3, within_3h_from_arrival_ratio=.2, within_3h_from_disassembly_ratio=.4,
                 restricted_turnaround_from_arrival_s=500, wheelset_rework_completions=1,
                 wheelset_rework_offered=3, wheelset_rework_completion_rate=1 / 3, non_rework_completions=2,
                 non_rework_offered=5, wheelset_rework_unfinished_count=2, wheelset_rework_admitted=2,
                 wheelset_rework_mean_admission_wait_s=20)
    followup = dict(shift, wagon_completions=5, wheelset_rework_completions=3, wheelset_rework_completion_rate=1.,
                    wheelset_rework_unfinished_count=0, wheelset_rework_admitted=3,
                    wheelset_rework_mean_admission_wait_s=60)
    rows = [dict(case=list(key), shift_end=shift.copy(), followup_end=followup.copy()) if key[0] == 'production'
            else dict(case=list(key), shift_end=dict(jobs_per_hour=24, reservation_wait_share=.45))
            for key in blind.cases((10021, 10022))]  # Synthetic report values.
    for row in rows:
        if row['case'][0] == 'production' and row['case'][-1] == 10022:
            row['shift_end'].update(wheelset_rework_admitted=1, wheelset_rework_mean_admission_wait_s=50)
    lines = []
    finalize_v2100._blind_tables(lines, {'runs': rows})
    tables = '\n'.join(lines).split('### Track ')[1:]
    for table, count in zip(tables[:2], (12, 18)):
        assert table.count('#### Shift end') == table.count('#### Post-follow-up') == 2
        assert table.count('| 2 / 6 | 0.333333 | 4 / 10 | 4 | 30.0 |') == count
        assert table.count('| 6 / 6 | 1.0 | 4 / 10 | 0 | 60.0 |') == count
        assert table.count('| 3 | 0.2 | 0.4 | 500 |') == table.count('| 5 | 0.2 | 0.4 | 500 |') == count
    assert len(tables) == 3 and tables[2].count('| 2 | 24 | 0.45 |') == 6


def test_finalizer_rejects_zero_run_w3_artifact(tmp_path):
    blind._dump(tmp_path / blind.OUTPUT, dict(smoke=False, panel_complete=True, runs=[], expected_runs=0,
                                            safety_pass=True, safety_failures=[]))
    with pytest.raises(ValueError, match='680 blind cases'):
        finalize_v2100.render(tmp_path, tmp_path / 'unused.json')


def test_w3_seal_binds_live_native_assets_and_cargo(tmp_path):
    frozen = blind.freeze(tmp_path / blind.SPEC, smoke=True)
    manifest = frozen['source_sha256']
    required = {'amr_sched/unified_runtime/session.py', 'amr_sched/algorithms/headway_cbf.py',
                'tools/wheelset_scene/whole_line_runtime.py', 'results/MANIFEST.json',
                'scenes/benchmarks/v1/railway03/rf_mars_runtime_bundle.json',
                'scenes/benchmarks/v1/manifest.sha256', 'crates/Cargo.lock', 'crates/Cargo.toml',
                'crates/adaptive_traffic_core/Cargo.toml', 'crates/reservation_core/Cargo.toml',
                'experiments/v2100_codesign_sota/finalize_v2100.py'}
    assert required <= manifest.keys()
    for native in blind._native_paths().values():
        assert sha256(native.read_bytes()).hexdigest() in manifest.values()
    assert MetricShield().library_path.relative_to(blind.ROOT).as_posix() in manifest


def test_w3_source_hashes_canonicalize_text_but_preserve_native_bytes(tmp_path, monkeypatch):
    suite = tmp_path / 'experiments' / 'v2100_codesign_sota'
    suite.mkdir(parents=True)
    (tmp_path / 'results').mkdir()
    (tmp_path / 'results' / 'MANIFEST.json').write_bytes(b'{}')
    (tmp_path / 'pyproject.toml').write_bytes(b'[project]')
    script = suite / 'sealed.py'
    binary = tmp_path / 'metric_shield.dll'
    lf, crlf = b'x = 1\ny = 2\n', b'x = 1\r\ny = 2\r\n'
    monkeypatch.setattr(blind, 'ROOT', tmp_path)
    monkeypatch.setattr(blind, 'HERE', suite)
    monkeypatch.setattr(blind, '_native_paths', lambda: {'metric_shield': binary})
    script.write_bytes(lf)
    binary.write_bytes(b'\x00' + lf)
    first = blind.source_hashes()
    script.write_bytes(crlf)
    binary.write_bytes(b'\x00' + crlf)
    second = blind.source_hashes()
    name = script.relative_to(tmp_path).as_posix()
    assert first[name] == second[name] == sha256(lf).hexdigest()
    assert first[binary.name] == sha256(b'\x00' + lf).hexdigest()
    assert second[binary.name] == sha256(b'\x00' + crlf).hexdigest() != first[binary.name]


def test_cooperative_deadline_stops_snapshot_and_scoring(monkeypatch):
    import amr_sched.algorithms.online_crc_lns as online_module
    import amr_sched.unified_runtime.rf_mars_engine as engine_module

    engine = _engine(enable_online_crc_lns=True)
    engine._release_hold_queue[:] = list(engine.wagons.values())
    policy = engine._online_crc_lns
    checks = iter([0., 0., .2]).__next__
    monkeypatch.setattr(engine_module, 'perf_counter', checks)
    with pytest.raises(TimeoutError, match='snapshot deadline'):
        tuple(engine._online_snapshot(deadline_s=.15))
    clock = iter([0., 0., .151, .151]).__next__
    monkeypatch.setattr(online_module, 'perf_counter', clock)
    items = [RollingItem(1, 'bogie', i, 10., 20.) for i in range(4)]
    assert not policy.replan(0, lambda *, deadline_s: iter(items), force=True)
    assert policy.audit()['budget_mode'] == 'cooperative_wall_clock'
    assert policy.audit()['over_budget_replans'] == 1 and not policy.wagon_priority_boost


def test_crlf_frozen_spec_preserves_canonical_digest(tmp_path):
    spec = tmp_path / blind.SPEC
    blind.freeze(spec, smoke=True)
    lf_bytes = spec.read_bytes()
    lf_digest = blind._spec_digest(spec)
    spec.write_bytes(lf_bytes.replace(b'\n', b'\r\n'))
    assert b'\r\n' in spec.read_bytes()
    assert blind._spec_digest(spec) == lf_digest
    assert blind.freeze(spec, smoke=True, require_existing=True)['native_binary_platform']


def test_finalizer_comparison_table_aligns_interaction_column():
    rows = [
        dict(track='track2b', cell='100_AGV', window='shift_end', layout='L3_twin_arterial', arm='T6_sgm_memir',
             reference_layout='L3_twin_arterial', reference_arm='T0_contiguous', metric='jobs_per_hour',
             n_pairs=20, mean_delta=16.05, p_value=1e-6, p_holm=0.00066),
        dict(track='track2b', cell='100_AGV', window='shift_end', layout='L3_twin_arterial', arm='T6_sgm_memir',
             reference_layout='L3_twin_arterial', reference_arm='T0_contiguous',
             interaction_control_layout='L0_frozen', metric='jobs_per_hour',
             n_pairs=20, mean_delta=15.80, p_value=1e-6, p_holm=0.00066),
    ]
    lines = []
    finalize_v2100._comparison_table(lines, rows)
    table_lines = [ln for ln in lines if ln.startswith('|')]
    assert len(table_lines) == 4
    for ln in table_lines:
        assert len(ln.split('|')) == 15  # 13 columns + leading/trailing empty segments
    ordinary_cells = [c.strip() for c in table_lines[2].split('|')[1:-1]]
    inter_cells = [c.strip() for c in table_lines[3].split('|')[1:-1]]
    assert ordinary_cells[7] == '' and ordinary_cells[8] == 'jobs_per_hour' and ordinary_cells[12] == '0.00066'
    assert inter_cells[7] == 'L0_frozen' and inter_cells[8] == 'jobs_per_hour' and inter_cells[12] == '0.00066'
