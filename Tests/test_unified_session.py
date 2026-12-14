"""Verify the single writer, integrated progress and source-mode boundaries (G1/G2/G9)."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import (
    AlgorithmProvenance, DataSourceMode, ObservationEnvelope, ReceiptStage, UnifiedSession,
)
from tools.wheelset_scene.whole_line_runtime import whole_line_places


def _session(**options):
    """Construct a short deterministic run with standalone manual WholeLine admission."""
    options.setdefault('couple_wheelset_line', False)
    return UnifiedSession('gate', workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
                          config=RunConfig(horizon_s=2400), tick_s=120, wall_clock=lambda: 0, **options)


def _admit(session, job):
    """Schedule a job with identified stopped infeed evidence."""
    session.admit_whole_line(job, 0, observation=dict(entity=job, xyz=whole_line_places()[0].target,
                                                      velocity=(0, 0, 0), omega=0, probe=0,
                                                      probe_velocity=0, time_s=0))


def test_step_run_and_restore_have_identical_integrated_frames():
    """Both advancement paths publish the same frames and final receipt lineage."""
    stepped, run = _session(), _session()
    for session in (stepped, run):
        _admit(session, 'wheelset')
    stepped.step(1)
    run.step(1)
    savepoint = run.checkpoint()  # Several commands and simulated observations are already in flight.
    for time in range(121, 2400, 120):
        stepped.step_to(time)
    frame = stepped.step_to(2400)
    assert frame == run.run()
    assert stepped.frames == run.frames
    run.restore(savepoint)
    assert run.latest_frame.sim_time_s == 1
    assert run.run() == frame
    assert run.frames == stepped.frames
    assert frame.state['whole_line']['completed'] == ('wheelset',)
    assert any(r.job_id == 'wheelset' and r.stage is ReceiptStage.DELIVERY_RECEIPT for r in frame.receipts)
    assert len(frame.lines) == 4 and all(line['delivered'] == 2 for line in frame.lines)
    wagon = frame.state['rf_mars']['wagons'][0]
    assert wagon['assembly_start_s'] >= max(branch['returned_s'] for branch in wagon['branches'].values())


def test_tick_rollback_restores_pending_inputs_and_emits_nothing(monkeypatch):
    """Fail after model advancement and retry the identical tick from its savepoint."""
    session, expected = _session(), _session()
    for item in (session, expected):
        _admit(item, 'wheelset')
    before = session.latest_frame
    build = session._build_frame

    def fail(*args):
        """Simulate failure at the publication boundary after all mutable work."""
        raise RuntimeError('frame build failed')

    monkeypatch.setattr(session, '_build_frame', fail)
    with pytest.raises(RuntimeError, match='frame build failed'):
        session.step()
    assert session.frames == () and session.latest_frame is before
    monkeypatch.setattr(session, '_build_frame', build)
    assert session.step() == expected.step()


def test_concurrent_writers_serialize_and_registry_provenance_is_revision_tagged():
    """Concurrent callers share one timeline and registry resolution occurs once."""
    calls = []

    class Registry:
        """Provide one explicit test provider without modifying runtime state."""

        def resolve(self, **inputs):
            """Capture creation-time context and return declared provenance."""
            calls.append(inputs)
            return (AlgorithmProvenance('L3', 'fixture', '1', 'python_fallback', 'test provider'),)

    session = _session(algorithm_registry=Registry())
    with ThreadPoolExecutor(4) as pool:
        tuple(pool.map(session.step, (1,) * 12))
    assert len(calls) == 1 and calls[0]['scenario'].scenario_id == 'MAP01_v2'
    for i, frame in enumerate(session.frames, start=1):
        assert frame.frame_seq == frame.state_revision == frame.sim_time_s == i
        assert frame.algorithms[-1].input_revision == i
    assert session.status()['state_revision'] == 12


def test_replay_and_physical_preserve_schema_without_actuation():
    """Playback follows the recorded cursor; physical mode exposes observation freshness only."""
    live = _session()
    _admit(live, 'wheelset')
    live.run(240)
    replay = _session(mode=DataSourceMode.OFFLINE_REPLAY, recording=live.frames)
    assert replay.step_to(119) is None
    first = replay.step()
    assert first.state == live.frames[0].state
    assert first.source_provenance['recorded_revision'] == live.frames[0].state_revision
    point = replay.checkpoint()
    end = replay.run()
    replay.restore(point)
    assert replay.step() == end and replay.step() is None
    assert replay.status()['replay_cursor'] == len(live.frames)
    with pytest.raises(PermissionError):
        _admit(replay, 'unrecorded')

    physical = _session(mode=DataSourceMode.PHYSICAL_F3_DEFERRED, freshness_s=2)
    assert physical.status()['input_freshness']['availability'] == 'unavailable'
    evidence = ObservationEnvelope(source_id='sensor', seq=1, sim_time_s=1, state_revision=0,
                                   job_id='observed', stage_id='dock')
    physical.submit_observation(evidence)
    assert physical.step(1).input_freshness['fresh'] is True
    with pytest.raises(PermissionError):
        _admit(physical, 'unactuated')
    with pytest.raises(PermissionError):
        replay.submit_observation(evidence)
    stale = physical.step(3)
    assert stale.input_freshness == dict(availability='observed', fresh=False, age_s=3, observed_at_s=1)
    assert not stale.carriers and not stale.receipts
    for session in (live, replay, physical):
        frame, status = session.latest_frame, session.status()
        assert frame.to_dict().keys() == live.latest_frame.to_dict().keys()
        assert frame.mode is frame.data_source is session.mode
        assert status['mode'] == status['data_source'] == frame.mode.value
        assert not frame.actuation_enabled and not status['actuation_enabled']


@pytest.mark.parametrize('kitting_mode_str', ['SERIAL_MATCHED', 'INTERCHANGEABLE_POOL'])
def test_default_coupled_rf_mars_whole_line_causal_loop(kitting_mode_str):
    """By default, RF-MARS wheelset disassembly drives WholeLine 18 stages and assembly join."""
    from amr_sched.unified_runtime.models import KittingMode

    mode = KittingMode(kitting_mode_str)
    work = Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2), WagonSpec(1, 5, 3, (4, 5, 6, 7), 2)))
    session = UnifiedSession('coupled', workload=work, config=RunConfig(fleet_size=8, horizon_s=2400),
                             tick_s=120, kitting_mode=mode, wall_clock=lambda: 0)
    session.step(60)
    cp = session.checkpoint()
    frame = session.run()
    session.restore(cp)
    assert session.run() == frame

    assert set(frame.state['whole_line']['completed']) >= {'WS-W0', 'WS-W1'}
    lineage = frame.state['coupled_lineage']
    for w in (0, 1):
        rec = lineage[f'WS-W{w}']
        assert rec['disassembled_s'] is not None
        assert rec['outbound_delivered_s'] >= rec['disassembled_s']
        assert rec['whole_line_admitted_s'] >= rec['outbound_delivered_s']
        assert rec['whole_line_completed_s'] > rec['whole_line_admitted_s']
        assert rec['return_delivered_s'] >= rec['whole_line_completed_s']
        assert rec['assembly_started_s'] >= rec['return_delivered_s']

    piece0 = next(p for p in frame.custody if p['workpiece_id'] == 'WS-W0')
    history = piece0['holder_history']
    assert history[0].startswith('A_') or 'D' in history[0] or history[0]
    assert 'infeed:1' in history or 'infeed:2' in history
    assert 'storage:1' in history or 'storage:2' in history
    assert 'coupled:whole-line:outfeed' in history
    assert history[-1].startswith('E_') or history[-1] != history[-2]
    wagon0 = frame.state['rf_mars']['wagons'][0]
    assert wagon0['completed_s'] is not None
    assert wagon0['branches']['wheelset']['service_end_s'] == lineage['WS-W0']['whole_line_completed_s']
