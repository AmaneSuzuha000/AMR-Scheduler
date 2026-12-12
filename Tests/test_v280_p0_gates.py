"""v2.8.0 P0 fault and original task-book numbering gates."""
from pathlib import Path
import re

import pytest

from Tests.test_unified_web_api import client, launch  # noqa: F401
from amr_sched.unified_runtime.models import AssignedUnit, UnitId
from tools.wheelset_scene.whole_line_runtime import whole_line_places
from web import server

ROOT = Path(__file__).resolve().parents[1]


def new_job(e, *, due=300, wagon=None):
    e._create_job('brake_valve', e.topology.facilities['disassembly'][0],
                  e.topology.facilities['brake_valve'][0], 'urgent', wagon)
    job = e.jobs[-1]
    job.due_s = due
    return job


@pytest.mark.parametrize('serial_matched', [True, False])
def test_wrong_serial_with_no_free_infeed(client, serial_matched):
    run = launch(client)
    handle = server.RUNS[run['session_id']]
    session = handle.session
    session._autofeedback = False
    place = whole_line_places()[0]
    runtime = session._whole_line.runtime
    for i in range(len(runtime.bays[place.id])):
        job = 'wheelset-mismatch' if i == 0 else f'infeed-filler-{i}'
        expected = 'WS-EXP-001' if i == 0 and serial_matched else None
        observation = dict(entity=job, xyz=place.target, velocity=(0, 0, 0), omega=0,
                           probe=0, probe_velocity=0, time_s=0)
        session.admit_whole_line(job, 0, observation=observation, expected_serial=expected,
                                 assigned_unit=AssignedUnit(UnitId('different-unit-' + job), expected))
    before = session.step_to(0)
    server._publish(handle)
    assert runtime.available_bay(place.id) is None
    assert any(c['job_id'] == 'wheelset-mismatch' for c in before.state['whole_line']['pending_commands'])
    response = client.post('/api/fault', json={'run_id': handle.run_id, 'kind': 'wrong_serial', 'serial_no': 'WS-WRONG'})
    if not serial_matched:
        assert response.status_code == 409, response.text
        assert session.latest_frame is before
        assert not handle.faults_injected
        return
    assert response.status_code == 200, response.text
    fault = response.json()['fault']
    assert fault['workpiece_id'] == 'wheelset-mismatch'
    assert fault['expected_serial'] == 'WS-EXP-001'
    assert fault['rejected_serial'] == 'WS-WRONG'
    after = session.latest_frame
    old = next(p for p in before.custody if p['workpiece_id'] == 'wheelset-mismatch')
    piece = next(p for p in after.custody if p['workpiece_id'] == 'wheelset-mismatch')
    assert piece['current_holder'] == old['current_holder'] == fault['custody_unchanged']
    assert after.receipts == before.receipts
    assert after.state['whole_line']['bay_reservations'] == before.state['whole_line']['bay_reservations']


def test_traceability_keeps_original_requirement_namespaces():
    trace = (ROOT / 'docs/REQUIREMENTS_TRACEABILITY_MATRIX.md').read_text(encoding='utf8')
    rows = dict(re.findall(r'^\| (\w+) \| ([^|]+?) \|', trace, re.M))
    task_path = ROOT / 'docs/任务书/任务书需求记录.md'
    if task_path.exists():
        task = task_path.read_text(encoding='utf8')
        original = re.search(r'2、学生应完成的任务  (.*?)\n', task)[1].split(' ')
        assert len(original) == 6
        for i, verbatim in enumerate(original, 1):
            assert rows[f'R{i}'] == verbatim
    else:
        for i in range(1, 7):
            assert f'R{i}' in rows and len(rows[f'R{i}']) >= 8
    titles = ('异构机器人自适应对接与转运', '全流程智能物流与物料追溯', '主副线协同与生产物流联合优化',
              '高并发异构集群时空协调', '高节拍产能与瓶颈预测干预', 'MES/WMS 集成管控、交接与 SOP')
    assert tuple(rows[f'RC{i}'] for i in range(1, 7)) == titles
    for prefix, count in (('R', 6), ('RC', 6), ('KPI', 5), ('TC', 8)):
        assert [int(x) for x in re.findall(rf'^\| {prefix}(\d+) \|', trace, re.M)] == list(range(1, count + 1))
    assert all(f'| {view} |' in trace for view in '看动调研')
    assert '≥50 wagons/day' in trace and not re.search(r'\b30\s*(?:wagons\s*)?/\s*day', trace, re.I)
    assert '"wheelset-1"' not in (ROOT / 'web/server.py').read_text(encoding='utf8')



@pytest.mark.parametrize('failure', ['no_command', 'unrecorded_observation', 'failed_observation'])
def test_wrong_serial_rolls_back_entire_probe(client, monkeypatch, failure):
    handle = server.RUNS[launch(client)['session_id']]
    session = handle.session
    session._autofeedback = False
    before = session.checkpoint()
    wire = handle.committed, list(handle.frames), list(handle.tape)
    with monkeypatch.context() as probe:
        if failure == 'no_command':
            probe.setattr(session._whole_line, 'active_commands', lambda: ())
        elif failure == 'unrecorded_observation':
            probe.setattr(session, 'submit_observation', lambda observation: None)
        else:
            submit = session.submit_observation
            def fail(observation):
                submit(observation)
                raise ValueError('failure after staging observation')
            probe.setattr(session, 'submit_observation', fail)
        response = client.post('/api/fault', json={'run_id': handle.run_id, 'kind': 'wrong_serial'})
    assert response.status_code == 409, response.text
    assert not handle.faults_injected
    assert session.latest_frame is before.latest
    assert session.checkpoint().clock == before.clock
    assert (handle.committed, handle.frames, handle.tape) == wire
    assert 'fault-serial-1' not in session._whole_line.runtime.jobs
    assert not any(piece['workpiece_id'] == 'fault-serial-1' for piece in session.latest_frame.custody)
    response = client.post('/api/fault', json={'run_id': handle.run_id, 'kind': 'wrong_serial'})
    assert response.status_code == 200, response.text
    assert response.json()['fault']['rejected_serial'] == 'WS-ERR-999'
    assert len(handle.frames) == len(wire[1]) + 1


@pytest.mark.parametrize('rollback', [False, True])
def test_preemption_rebinds_a_different_return_berth(monkeypatch, rollback):
    from amr_sched.algorithms.ca_sg_ladp import TourProposal
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    from amr_sched.unified_runtime.commitment_guard import CommitmentPolicyConfig
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine

    e = RFMarsEngine('railway03_slp', Workload(()), RunConfig(fleet_size=1, horizon_s=3600),
                     commitment_policy=CommitmentPolicyConfig(True), traffic_audit=True)
    agent = e.agents[0]
    old, new = new_job(e, due=3000), new_job(e, due=300)
    choices = [berth for berth in e.topology.staging if berth != agent.home]
    old_home, new_home = choices[:2]

    def plan(vehicle, job):
        home = old_home if job is old else new_home
        steps = e._route(vehicle, job, home=home)
        depart, conflict, leases = e.calendar.plan(steps, 60 if job is old else e.now, str(job.id),
                                     start_node=vehicle.home, footprint=vehicle.vehicle.footprint)
        return TourProposal(steps, depart, conflict, leases)

    monkeypatch.setattr(e, '_plan_assignment', plan)
    e._assign(agent, old)
    assert e._berth_pending == {agent.id: old_home}
    if rollback:
        install = e._install_assignment
        def fail(*args):
            install(*args)
            assert e._berth_pending == {agent.id: new_home}
            raise RuntimeError('failure after binding new berth')
        monkeypatch.setattr(e, '_install_assignment', fail)
        assert not e.try_preempt_unpicked(agent, new)
        assert e._berth_pending == {agent.id: old_home} and agent.job is old
    else:
        assert e.try_preempt_unpicked(agent, new)
        assert e._berth_pending == {agent.id: new_home} and agent.job is new
    job = agent.job
    e.pending.clear()
    departure = next(t for t, _, fn, args in e.events if fn == e._depart and args[1] == job.id)
    e.step_to(departure + sum(step.seconds for step in agent.steps))
    assert job.id in e.tour_returns
    e.step_to(e.now + 60)
    assert agent.resource == f'node:{agent.home}'
    assert agent.home == (old_home if rollback else new_home)
    assert agent.id not in e._berth_pending


@pytest.mark.parametrize('follow', [False, True])
def test_live_lane_closure_drains_future_committed_tour(monkeypatch, follow):
    from amr_sched.algorithms.ca_sg_ladp import TourProposal
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine

    e = RFMarsEngine('railway03_slp', Workload(()), RunConfig(fleet_size=1, horizon_s=3600))
    agent, job = e.agents[0], new_job(e)
    steps = e._route(agent, job)
    depart, conflict, leases = e.calendar.plan(steps, 18, str(job.id), start_node=agent.home,
                                               footprint=agent.vehicle.footprint)
    selected = TourProposal(steps, depart, conflict, leases)
    monkeypatch.setattr(e, '_plan_assignment', lambda *_: selected)
    e._assign(agent, job)
    assert depart == 18 and agent.index == -1 and e.now == 0
    lane = next(step.resource for step in steps if step.resource.startswith('lane:')
                and (not follow or step.resource in e.calendar.follow_meta))
    if follow:
        group = e.calendar.follow_meta[lane]['group_id']
        resources = (lane, f'corridor:{group}')
        books = e.calendar.follow_bookings
    else:
        resources = (lane,)
        books = e.calendar.bookings
        assert books[lane][0][0] >= depart
    last = max(row[1] for res in resources for row in books[res])
    closure = e.inject_fault('lane_closure', target=lane, duration_s=300)
    assert closure['start_s'] >= last
    e.step_to(depart + sum(step.seconds for step in steps))
    assert job.id in e.tour_returns and e.tour_departures[job.id] == 18
    assert e.headway_violations == e.collisions == 0
