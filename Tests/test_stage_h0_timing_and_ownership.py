"""Stage H0 wheelset timing, coupled planning, and single-writer regressions."""

from math import isclose

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession, map_maturity
from amr_sched.unified_runtime.integrated_model import stage_multiplier
from amr_sched.unified_runtime.rf_mars_engine import BRANCHES
from tools.wheelset_scene.front_flow import ORIGIN
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES


def require(condition, message='Stage H0 requirement failed'):
    """Keep regression checks active when pytest runs under python -O."""
    if not condition:
        raise AssertionError(message)


def _observation(job_id):
    return dict(entity=job_id, xyz=ORIGIN, velocity=(0, 0, 0), omega=0,
                probe=0, probe_velocity=0, time_s=0)


def _session(name, *, scale=1.0, class_enabled=False, coupled=True):
    class_options = {'repair_class_mix': 'standard'} if class_enabled else {}
    return UnifiedSession(
        name,
        workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
        config=RunConfig(fleet_size=8, horizon_s=2400, seed=2001),
        tick_s=120,
        wall_clock=lambda: 0,
        couple_wheelset_line=coupled,
        wheelset_device_scale=scale,
        **class_options,
    )


def _observed_device_durations(session):
    """Measure execution from issued commands and accepted measured completions."""
    runtime = session._whole_line.runtime
    completions = [
        event for event in runtime.events
        if event['event'] == 'DEVICE_COMPLETE' and event['job'] == 'WS-W0'
    ]
    durations = {}
    for event in completions:
        command = runtime.commands[event['command_id']]
        require(command['kind'] == 'device', 'completion must belong to a device command')
        stage = command['stage_id'].split(':', 1)[0]
        require(stage not in durations, f'duplicate observed device completion for {stage}')
        durations[stage] = event['observed_at'] - command['issued_at']
    require(set(durations) == {stage['id'] for stage in FULL_STAGES},
            'the run must execute and observe every WholeLine device stage')
    return durations


@pytest.mark.parametrize('class_enabled', [False, True], ids=['class-disabled', 'class-enabled'])
@pytest.mark.parametrize('coupled', [False, True], ids=['uncoupled', 'coupled'])
def test_device_scale_nominal_planning_and_observed_execution(class_enabled, coupled):
    sessions = {
        scale: _session(
            f'h0-{scale}-{class_enabled}-{coupled}', scale=scale,
            class_enabled=class_enabled, coupled=coupled,
        )
        for scale in (1.0, 1.35)
    }
    for scale, session in sessions.items():
        engine = session._engine
        wagon = engine.wagons[0]
        nominal_recipe = sum(session._nominal_wheelset_work(stage['id']) for stage in FULL_STAGES)
        require(isclose(session.wheelset_device_nominal_s, scale * nominal_recipe,
                        rel_tol=1e-12, abs_tol=1e-12),
                'device scale must multiply the complete nominal recipe')
        require(session._integrated.class_enabled is class_enabled,
                'test matrix must select the requested planning class')
        if coupled:
            require(engine._coupled_wheelset_work_s == session.wheelset_device_nominal_s,
                    'coupled planning must use the scaled WholeLine nominal source')
            planned_base = session.wheelset_device_nominal_s
        else:
            require(engine._coupled_wheelset_work_s is None,
                    'uncoupled planning must not receive WholeLine work')
            planned_base = wagon.spec.service_s[BRANCHES.index('wheelset')]
        if class_enabled:
            expected_planning = (
                planned_base * stage_multiplier(engine._repair_classes[wagon.spec.id], 'wheelset')
                + engine._serial_hold_or_rework_s(wagon, 'wheelset')
            ) * engine.machine_work_scale
        else:
            expected_planning = planned_base + engine._serial_hold_or_rework_s(wagon, 'wheelset')
        require(isclose(engine._duration(wagon, 'wheelset'), expected_planning,
                        rel_tol=1e-12, abs_tol=1e-12),
                'planning duration must use the selected nominal source without changing holds')
        durations = engine._dag_durations(wagon)
        require(durations['wheelset.service'] == engine._duration(wagon, 'wheelset'),
                'DAG and direct planning durations must agree')

        if not coupled:
            session.admit_whole_line('WS-W0', 0, observation=_observation('WS-W0'))
        session.run()
        require('WS-W0' in session._whole_line.runtime.completed,
                'single-wagon WholeLine execution must complete')
        if coupled:
            lineage = session.latest_frame.state['coupled_lineage']['WS-W0']
            require(lineage['whole_line_admitted_s'] is not None,
                    'coupled execution must use the automatic measured infeed handoff')
            require(lineage['whole_line_completed_s'] is not None,
                    'automatic coupled handoff must complete the WholeLine aggregate')

    baseline = _observed_device_durations(sessions[1.0])
    scaled = _observed_device_durations(sessions[1.35])
    for stage in FULL_STAGES:
        stage_id = stage['id']
        require(isclose(scaled[stage_id], 1.35 * baseline[stage_id],
                        rel_tol=1e-12, abs_tol=1e-9),
                f'observed {stage_id} execution must scale by 1.35x')


@pytest.mark.parametrize('scale', [0, -0.5, float('nan'), float('inf')])
def test_invalid_device_scale_is_rejected(scale):
    with pytest.raises(ValueError, match='wheelset_device_scale must be finite and positive') as caught:
        UnifiedSession('h0-invalid-scale', wheelset_device_scale=scale)
    require('finite and positive' in str(caught.value), 'invalid scale must explain the validation rule')


def _ownership_checkpoint(session):
    return (
        session._clock.checkpoint(),
        session._whole_line.checkpoint(),
        session._custody.checkpoint(),
        session.latest_frame,
        session.frames,
    )


def test_coupled_single_writer_rejects_canonical_and_alias_without_mutation():
    session = _session('h0-ownership', coupled=True)
    before = _ownership_checkpoint(session)
    for job_id, workpiece_id in (('WS-W0', None), ('custom-job', 'WS-W0')):
        with pytest.raises(ValueError, match='WholeLine ownership conflict.*direct admission is forbidden'):
            session.admit_whole_line(
                job_id, 0, observation=_observation(job_id), workpiece_id=workpiece_id,
            )
        require(_ownership_checkpoint(session) == before,
                'rejected direct admission must not mutate clock, WholeLine, custody, or frames')


def test_uncoupled_direct_admission_and_coupled_automatic_handoff_positive_controls():
    uncoupled = _session('h0-uncoupled-control', coupled=False)
    sequence = uncoupled.admit_whole_line('WS-W0', 0, observation=_observation('WS-W0'))
    require(sequence == 0, 'uncoupled direct admission must be schedulable')
    uncoupled.run()
    require('WS-W0' in uncoupled.latest_frame.state['whole_line']['completed'],
            'uncoupled direct admission must execute to completion')

    coupled = _session('h0-coupled-control', coupled=True)
    coupled.run()
    lineage = coupled.latest_frame.state['coupled_lineage']['WS-W0']
    require(lineage['outbound_delivered_s'] is not None,
            'RF outbound delivery must trigger the coupled handoff')
    require(lineage['whole_line_admitted_s'] >= lineage['outbound_delivered_s'],
            'automatic measured infeed admission must follow RF delivery')
    require('WS-W0' in coupled.latest_frame.state['whole_line']['completed'],
            'coupled automatic handoff must execute to completion')


def test_m2_ext_unified_fixed_layout_invokes_same_maturity_gate(monkeypatch):
    gate_calls = []
    constructed = []

    def record_gate(spec, fleet_size):
        gate_calls.append((spec.scenario_id, fleet_size))

    class ProbeSession(UnifiedSession):
        def __init__(self, session_id, scenario, **kwargs):
            constructed.append((session_id, scenario.scenario_id, kwargs))

    monkeypatch.setattr(map_maturity, 'require_m2_ext_map', record_gate)
    for preset in ('M2-Ext', 'M2-Ext-Unified'):
        ProbeSession.from_preset(
            f'h0-gate-{preset}', 'railway03_slp', preset=preset,
            workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
            config=RunConfig(fleet_size=7, horizon_s=2400),
            fixed_layout_contract=True,
        )
    require(gate_calls == [('railway03_slp', 7), ('railway03_slp', 7)],
            'M2-Ext-Unified must invoke the identical MV5 map-maturity gate')
    require([row[2]['model_preset'] for row in constructed] == ['M2-Ext', 'M2-Ext-Unified'],
            'parity probe must construct both requested presets')
