"""Mission A gates: live console, commitment transaction, and sealed diagnostics."""
import json
import re
import subprocess
from dataclasses import asdict
from hashlib import sha256
from itertools import product
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from amr_sched.cvcr.commitment import (
    TIER_CONDITIONAL, TIER_EXECUTING_HARD, TIER_IRREVOCABLE, TIER_SOFT, TIER_UNCOMMITTED,
)
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.reservation import Interval
from amr_sched.unified_runtime.commitment_guard import CommitmentPolicyConfig
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v270_commitment_dynamic_opt.p1_capacity_bounds import Operation, capacity_bound, path_windows
from experiments.v270_commitment_dynamic_opt.run_p1_failure_and_ie_diag import (
    FLEET_METRICS, PILOTS, PLACEMENTS, SCHEDULE_PROBES, SWEEPS,
)
from web import server

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / 'experiments/v270_commitment_dynamic_opt'


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'RUNS', {})
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    with TestClient(server.app) as client:
        yield client


def test_live_console_research_and_urgent(api):
    defaults = api.get('/api/config').json()
    config = dict(layout='railway03_slp', seed=748, n_tasks=3, n_agvs=4,
                  model_preset='M2-Std', enable_hj_coopt=True, release_policy='paced_window_1x',
                  shift_days=2, repair_class_mix='balanced', work_budget_matched=True,
                  station_priority_mode='spt', enable_commitment_preemption=True)
    for key in ('shift_days', 'enable_hj_coopt', 'repair_class_mix', 'work_budget_matched',
                'station_priority_mode', 'enable_commitment_preemption'):
        assert key in defaults['fields'] and key in defaults['defaults']
    assert defaults['defaults']['release_policy'] == 'static'
    assert 'paced_window_1x' in defaults['research_release_policies']
    response = api.post('/api/run', json=config)
    assert response.status_code == 200, response.text
    sid = response.json()['session_id']
    e = server.RUNS[sid].session._engine
    assert e.hj_coopt is not None and e.release_policy == 'conwip_gated'
    assert e.workload == build_release_workload(748, policy='paced_window_1x', daily_wagons=3, days=2)
    assert e.integrated_config.repair_class_mix == 'balanced'
    assert e.integrated_config.work_budget_matched and e.integrated_config.station_priority_mode == 'spt'
    status = api.get('/api/status', params={'session_id': sid}).json()
    # Mission A's status contract is unchanged; v2.7 event/shadow audits are frame fields.
    added_audits = {'event_time_accounting', 'cvcr_audit', 'pdg_audit'}
    assert set(e.research_kpis()) - added_audits <= set(status)
    assert added_audits <= set(server.RUNS[sid].session.latest_frame.state['rf_mars'])
    assert status['commitment_audit']['policy']['enable_preempt_unpicked']
    assert status['within_3h_from_arrival_ratio'] == 0
    assert status['within_3h_from_disassembly_ratio'] is None or status['within_3h_from_disassembly_ratio'] == 0
    before = status['state_revision']
    response = api.post('/api/urgent', params={'run_id': sid}, json=dict(
        pickup=e.topology.facilities['disassembly'][0], dropoff=e.topology.facilities['coupler'][0],
        component='coupler', allow_preempt_unpicked=False))
    assert response.status_code == 200, response.text
    assert response.json()['component'] == 'coupler' and not response.json()['preempted_unpicked']
    assert response.json()['state_revision'] == before + 1
    assert api.get('/api/status', params={'session_id': sid}).json()['commitment_audit']['preempt_attempts'] == 0


def test_default_web_workload_keeps_one_wave(api):
    response = api.post('/api/run', json=dict(layout='MAP01_v2', seed=421, n_tasks=3))
    assert response.status_code == 200, response.text
    e = server.RUNS[response.json()['session_id']].session._engine
    assert e.workload == make_workload(421, waves=1, wagons_per_wave=3)
    assert not e.commitment_guard.config.enable_preempt_unpicked


def new_job(e, *, due=300, wagon=None):
    e._create_job('brake_valve', e.topology.facilities['disassembly'][0],
                  e.topology.facilities['brake_valve'][0], 'urgent', wagon)
    job = e.jobs[-1]
    job.due_s = due
    return job


def soft_fixture(monkeypatch, *, config=CommitmentPolicyConfig(True)):
    e = RFMarsEngine('railway03_slp', Workload(()), RunConfig(fleet_size=1, horizon_s=9000),
                     commitment_policy=config)
    old = new_job(e, due=3000)
    plan = e.calendar.plan

    def delay(steps, ready, owner, **kw):
        return plan(steps, max(60, ready) if owner == str(old.id) else ready, owner, **kw)

    monkeypatch.setattr(e.calendar, 'plan', delay)
    a = e.agents[0]
    e._assign(a, old)
    return e, a, old, new_job(e, due=300)


def bookings(e):
    return {k: tuple(v) for k, v in e.calendar.bookings.items()}, {
        k: tuple(v) for k, v in e.calendar.follow_bookings.items()}


def test_all_five_commitment_tiers_and_receipt_precedence(monkeypatch):
    e, a, old, new = soft_fixture(monkeypatch)
    guard = e.commitment_guard
    assert guard.job_tier(e, old, a) == TIER_SOFT
    assert guard.job_tier(e, new) == TIER_UNCOMMITTED
    e._has_pickup_receipt = lambda j: j is old
    assert guard.job_tier(e, old, a) == TIER_EXECUTING_HARD
    assert not e.try_preempt_unpicked(a, new)
    e._has_pickup_receipt = None
    e.tour_departures[old.id] = 0
    assert guard.job_tier(e, old, a) == TIER_EXECUTING_HARD
    assert not e.try_preempt_unpicked(a, new)
    old.picked_s = 0
    assert not e.try_preempt_unpicked(a, new)
    old.delivered_s = 1
    assert guard.job_tier(e, old, a) == TIER_IRREVOCABLE
    assert not e.try_preempt_unpicked(a, new)
    assert guard.audit.preempt_rejected_hard_tier == 4
    assert guard.audit.material_preemption_loss == 0
    workload = make_workload(730, waves=1, wagons_per_wave=1, release_jitter_s=0)
    plant = RFMarsEngine('MAP01_v2', workload, RunConfig(horizon_s=14400))
    wid = workload.wagons[0].id
    assert guard.operation_tier(plant, wid, 'assembly') == TIER_CONDITIONAL
    assert guard.operation_tier(plant, wid, 'disassembly') == TIER_UNCOMMITTED
    plant.step_to(1)
    assert guard.operation_tier(plant, wid, 'disassembly') == TIER_EXECUTING_HARD
    plant.step_to(workload.wagons[0].disassembly_s)
    assert guard.operation_tier(plant, wid, 'disassembly') == TIER_IRREVOCABLE


@pytest.mark.parametrize('failure', ['infeasible', 'after_commit', 'after_install'])
def test_owner_release_idempotence_and_atomic_rollback(monkeypatch, failure):
    e, a, old, new = soft_fixture(monkeypatch)
    original = bookings(e)
    assert any(original[0].values())
    saved = e.calendar.release_owner(str(old.id))
    epoch = e.calendar.epoch
    empty_token = e.calendar.release_owner(str(old.id))
    assert empty_token == ({}, {}) and e.calendar.epoch == epoch
    assert not any(x[2] == str(old.id) for entries in e.calendar.bookings.values() for x in entries)
    e.calendar.restore_tail(str(old.id), saved)
    e.calendar.restore_tail(str(old.id), empty_token)
    assert original == bookings(e)
    assert all(not e.calendar.table.is_node_free(k, Interval(start, end), 1)
               for k, entries in original[0].items() for start, end, _ in entries)
    before = (asdict(old), asdict(new), e.events[:], e.event_log[:], dict(e.pending), e.job_granted_s.copy(),
              e._departure_generation.copy(), set(e.idle), e.calendar.epoch)
    if failure == 'infeasible':
        monkeypatch.setattr(e, '_route', lambda *a, **k: None)
    else:
        owner, method = (e.calendar, 'commit') if failure == 'after_commit' else (e, '_install_assignment')
        real = getattr(owner, method)

        def failing(*args):
            real(*args)
            raise RuntimeError('forced failure after mutation')

        monkeypatch.setattr(owner, method, failing)
    assert not e.try_preempt_unpicked(a, new)
    assert a.job is old and original == bookings(e)
    assert before == (asdict(old), asdict(new), e.events[:], e.event_log[:], dict(e.pending), e.job_granted_s.copy(),
                      e._departure_generation.copy(), set(e.idle), e.calendar.epoch)
    audit = e.commitment_guard.audit
    assert (audit.preempt_rollbacks, audit.preempt_accepted, audit.material_preemption_loss) == (1, 0, 0)


def test_urgent_reassigns_existing_pending_and_revokes_generation(monkeypatch):
    e, a, old, new = soft_fixture(monkeypatch)
    stale = next(args for _, _, callback, args in e.events if callback == e._depart)
    response = e.inject_urgent(existing_job_id=new.id, due_slack_s=200, allow_preempt_unpicked=True)
    assert response['preempted_unpicked'] and response['expedited'] and response['due_step'] == 200
    assert len(e.jobs) == 2 and e.pending[old.id] is old
    assert old.agent is None and old.assigned_s is None and old.id not in e.job_granted_s
    assert a.job is new and new.id in e.tour_departures
    prior = e.event_log[:]
    e._depart(*stale)
    assert e.event_log == prior and old.id not in e.tour_departures
    audit = e.commitment_guard.audit
    assert (audit.preempt_accepted, audit.preempt_churn_cost_s, audit.material_preemption_loss) == (1, 180., 0)


def test_urgency_cooldown_and_job_cap(monkeypatch):
    e, a, old, new = soft_fixture(monkeypatch)
    guard = e.commitment_guard
    new.due_s = old.due_s - 419
    assert not e.try_preempt_unpicked(a, new) and guard.audit.preempt_rejected_urgency_gain == 1
    new.due_s = old.due_s - 420
    guard._last_carrier_preemption[a.id] = e.now
    assert not e.try_preempt_unpicked(a, new) and guard.audit.preempt_rejected_cooldown == 1
    guard._last_carrier_preemption.clear()
    guard._preemptions[old.id] = guard.config.max_preemptions_per_job
    assert not e.try_preempt_unpicked(a, new) and guard.audit.preempt_rejected_max_preemptions == 1
    assert guard.audit.material_preemption_loss == 0 and a.job is old


def test_capacity_lp_known_serial_and_fractional_bounds():
    bay = 'bay:disassembly:A'
    ops = {'prep': Operation('prep', (), ((bay, 3000.),), 3000.),
           'leg': Operation('leg', ('prep',), (('agv:compatible', 1000.),), 1000.),
           'assembly': Operation('assembly', ('leg',), (('bay:assembly:A', 2000.),), 2000.)}
    capacities = {bay: 1, 'bay:assembly:A': 1, 'agv:compatible': 1, 'agv:incompatible': 100}
    assert path_windows(ops)[0] == 6000
    cal = ShiftCalendar.preset(8)
    cohort = [(0, ops), (0, ops), (0, ops)]
    # Only 4,500 s of disassembly lies inside the admissible windows.
    result = capacity_bound(cohort, capacities, 7500, cal, bin_s=500)
    assert result['fractional_upper'] == pytest.approx(1.5) and result['U'] == 1
    assert capacity_bound(cohort, capacities, 7500, cal)['fractional_upper'] >= 1.5
    assert capacity_bound(cohort, capacities, 10000, cal, deadline_window=5999)['U'] == 0
    assert capacity_bound(cohort, {**capacities, 'agv:compatible': 0}, 10000, cal)['U'] == 0


def test_registry_and_traceability():
    document = ROOT / 'docs/REQUIREMENTS_TRACEABILITY_MATRIX.md'
    text = document.read_text(encoding='utf8')
    for start, count in [('R', 6), ('RC', 6)]:
        assert all(f'| {start}{i} |' in text for i in range(1, count + 1))
    assert all(f'| {view} |' in text for view in '看动调研')
    assert all(f'| {stream} —' in text for stream in 'ABCDEF')
    versioned = set(subprocess.check_output(['git', 'ls-files'], cwd=ROOT, encoding='utf8',
                                             stdin=subprocess.DEVNULL, stderr=subprocess.PIPE).splitlines())
    for row in (l for l in text.splitlines() if l.startswith('| ') and not l.startswith('| ---') and '](' in l):
        targets = re.findall(r'\]\(([^)]+)\)', row)
        assert targets and all((document.parent / path).resolve().relative_to(ROOT).as_posix() in versioned
                               for path in targets)
    registry = json.loads((HERE / 'track_h_registry.json').read_bytes())
    assets = registry['assets']
    assert registry['schema_version'] == 1 and len(assets) == len({a['asset_id'] for a in assets}) == 12
    assert {'5-Tier Commitment', 'Preempt-Unpicked'} <= {a['asset_id'] for a in assets if a['current_level'] == 'I4'}
    for a in assets:
        assert set(a) == {'asset_id', 'source_paths', 'runtime_call_site', 'current_level', 'target_level',
                          'parity_gate', 'promotion_evidence'}
        assert a['source_paths'] and all((ROOT / p).exists() for p in a['source_paths'] + a['promotion_evidence'])
        assert a['parity_gate'] and 'I0' <= a['current_level'] <= a['target_level'] <= 'I5'


def test_p1_p2_full_design_monotone_bounds_and_manifest():
    p1 = json.loads((HERE / 'p1_bounds_and_fleet_ie.json').read_bytes())
    p2 = json.loads((HERE / 'p2_commitment_preemption_pilot.json').read_bytes())
    assert p1['run_id'] == p2['run_id'] == 'v270_mission_a'
    assert 1 <= p1['workers'] == p2['workers'] <= 16
    runs = p1['bounds_runs']
    assert len(runs) == 25
    assert {r['seed'] for r in runs} == set(range(10011, 10016))
    assert len(p1['s3_resource_runs']) == 25
    assert {(r['seed'], r['arm']) for r in p1['s3_schedule_runs']} == set(
        product(range(10031, 10036), SCHEDULE_PROBES))
    assert {(r['seed'], r['arm']) for r in p1['s3_resource_runs']} == set(product(range(10031, 10036), SWEEPS))
    for r in runs + p1['s3_resource_runs']:
        q = r['bounds']
        for key in ('shift', 'arrival_3h'):
            v = q[key]
            assert 0 <= v['C'] <= v['U'] <= v['D'] == r['N_offered']
            assert v['D'] - v['C'] == v['unavoidable_deficit'] + v['remaining_headroom']
        assert q['arrival_3h']['U'] <= q['shift']['U']
        assert q['shift']['C'] == r['N_completed']
        assert q['cp_infeasible_3h_count'] == sum(w['infeasible_3h'] for w in q['wagons'])
        assert q['cp_infeasible_3h_count'] + q['cp_potentially_recoverable_count'] == q['shift']['D']
    ie = p1['fleet_ie_runs']
    assert len(ie) == 120
    assert {(r['seed'], r['offered_wagons'], r['agvs'], r['berths'], r['placement']) for r in ie} == set(
        product(range(10001, 10006), (50, 75), (40, 70, 100), (36, 43), PLACEMENTS))
    assert len(p1['fleet_ie_effects']) == 6 and len(p1['fleet_ie_paired']) == 30
    grid = p1['sizing_runs']
    assert len(grid) == 144
    assert {(r['seed'], r['offered_wagons'], r['shift_hours'], r['agvs']) for r in grid} == set(
        product(range(10001, 10004), (50, 60, 80, 100), (8, 16, 24), (40, 60, 80, 100)))
    assert len(p1['sizing_table']) == 12 and all(set(FLEET_METRICS) <= set(r) for r in grid)
    assert len(p2['runs']) == 60 and len(p2['paired_deltas']) == 20
    assert all(sum(r['commitment_audit']['preempt_accepted'] for r in p2['runs'] if r['arm'] == arm) > 0
               for arm in PILOTS[1:])
    assert {(r['seed'], r['regime'], r['arm']) for r in p2['runs']} == set(
        product(range(10021, 10026), ('R1', 'R3_Cal', 'R4_Cal', 'R5_Cal'), PILOTS))
    assert all(r['collisions'] == r['hard_tier_violations'] == r['commitment_audit']['material_preemption_loss'] == 0
               for r in p2['runs'])
    manifest = {name: digest for digest, name in (line.split() for line in (HERE / 'manifest.sha256').read_text().splitlines())}
    assert {'track_h_registry.json', 'p1_bounds_and_fleet_ie.json', 'p2_commitment_preemption_pilot.json'} <= set(manifest)
    assert set(manifest) == {path.name for path in HERE.glob('*.json')}
    for name, digest in manifest.items():
        assert sha256((HERE / name).read_bytes()).hexdigest() == digest
