"""Live v400 integration, legacy parity, and fail-closed dispatch regression gates."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from amr_sched.algorithms import coop_lns2_pbs, wink_tpg
from amr_sched.algorithms.deta import RouteRequest
from amr_sched.algorithms.v400_control import ControlState, Forecast, V400Flags
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime import rf_mars_engine as engine_module
from amr_sched.unified_runtime import session as session_module
from amr_sched.unified_runtime.presets import MODEL_PRESETS, describe_presets, resolve_preset


ROOT = Path(__file__).resolve().parents[1]


def _session(*, preset='M2-Ext-V4', horizon_s=6000, tick_s=600, session_class=UnifiedSession, **options):
    return session_class.from_preset(
        'v410-wiring', preset=preset, scenario='railway03_slp',
        workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
        config=RunConfig(fleet_size=24, horizon_s=horizon_s),
        tick_s=tick_s, wall_clock=lambda: 0, **options,
    )


def _completion_times(session):
    return {wid: wagon.completed_s for wid, wagon in session._engine.wagons.items()}


@pytest.fixture(scope='module')
def baseline_session_class():
    """Execute the two original modules in isolated globals using the pinned baseline.

    The pre-squash commit is absent from some clones (public squashed history); in that
    case return None so the live flag-off determinism assertions still run unconditionally.
    """
    probe = subprocess.run(
        ['git', 'cat-file', '-e', '4240dd6d^{commit}'], cwd=ROOT,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if probe.returncode != 0:
        return None
    namespaces = []
    for module, path in (
        (engine_module, 'amr_sched/unified_runtime/rf_mars_engine.py'),
        (session_module, 'amr_sched/unified_runtime/session.py'),
    ):
        source = subprocess.run(
            ['git', 'show', f'4240dd6d:{path}'], cwd=ROOT,
            capture_output=True, text=True, encoding='utf-8', check=True,
            stdin=subprocess.DEVNULL,
        ).stdout
        namespace = {'__name__': module.__name__, '__package__': module.__package__}
        exec(compile(source, f'4240dd6d/{path}', 'exec'), namespace)
        namespaces.append(namespace)
    namespaces[1]['RFMarsEngine'] = namespaces[0]['RFMarsEngine']
    return namespaces[1]['UnifiedSession']


_V420_STATION_ADDITIVE_KEYS = frozenset({'active_wagons', 'slot_capacity'})


def _normalize_frame_for_4240dd6d(payload):
    assert _V420_STATION_ADDITIVE_KEYS == {'active_wagons', 'slot_capacity'}
    out = deepcopy(payload)
    if 'stations' in out:
        out['stations'] = [
            {k: v for k, v in st.items() if k not in _V420_STATION_ADDITIVE_KEYS}
            for st in out['stations']
        ]
    rf = out.get('state', {}).get('rf_mars')
    if isinstance(rf, dict) and 'stations' in rf:
        rf['stations'] = [
            {k: v for k, v in st.items() if k not in _V420_STATION_ADDITIVE_KEYS}
            for st in rf['stations']
        ]
    return out


def _normalize_snapshot_for_4240dd6d(snapshot):
    out = dict(snapshot)
    if 'stations' in out:
        out['stations'] = tuple(
            {k: v for k, v in st.items() if k not in _V420_STATION_ADDITIVE_KEYS}
            for st in out['stations']
        )
    return out


def _normalize_coupled_critical_paths_for_4240dd6d(payload, baseline_payload, current):
    """Ignore only the reviewed planning diagnostic delta after pinning its new value."""
    out = deepcopy(payload) if 'state' in payload else dict(payload)
    paths = out['state']['rf_mars']['critical_paths'] if 'state' in out else out['critical_paths']
    baseline_paths = (baseline_payload['state']['rf_mars']['critical_paths']
                      if 'state' in baseline_payload else baseline_payload['critical_paths'])
    assert paths.keys() == baseline_paths.keys()
    normalized = {}
    for wid, row in paths.items():
        wagon = current._engine.wagons[int(wid)]
        expected = engine_module.critical_path(
            engine_module.KITTING_PREDECESSORS, current._engine._dag_durations(wagon),
        )
        assert row['lower_bound_s'] == expected.lower_bound_s
        assert tuple(row['path']) == expected.path
        normalized[wid] = {
            **dict(row),
            'path': baseline_paths[wid]['path'],
            'lower_bound_s': baseline_paths[wid]['lower_bound_s'],
        }
    if 'state' in out:
        out['state']['rf_mars']['critical_paths'] = normalized
    else:
        out['critical_paths'] = normalized
    return out


@pytest.mark.parametrize('flags', [None, V400Flags()])
def test_flag_off_is_bit_exact_to_4240dd6d(baseline_session_class, flags):
    baseline = None
    if baseline_session_class is not None:
        baseline = _session(preset='M2-Ext', session_class=baseline_session_class)
    reference = _session(preset='M2-Ext')
    current = _session(preset='M2-Ext', enable_v400=False, v400_flags=flags)
    # Flag-off determinism is verified unconditionally on every clone.
    assert current.latest_frame.to_dict() == reference.latest_frame.to_dict()
    assert 'v400_metrics' not in current._engine.snapshot()
    assert 'v400_flags' not in current.latest_frame.source_provenance
    assert current.v400_projection()['enabled'] is False
    if baseline is not None:
        current_initial = _normalize_frame_for_4240dd6d(current.latest_frame.to_dict())
        baseline_initial = baseline.latest_frame.to_dict()
        assert _normalize_coupled_critical_paths_for_4240dd6d(
            current_initial, baseline_initial, current,
        ) == baseline_initial
        assert set(current._engine.snapshot()) == set(baseline._engine.snapshot())
        baseline.run()
    else:
        assert set(current._engine.snapshot()) == set(reference._engine.snapshot())
    reference.run()
    current.run()
    assert current.frames == reference.frames
    assert current.latest_frame.kpis == reference.latest_frame.kpis
    assert _completion_times(current) == _completion_times(reference)
    assert current._engine.snapshot() == reference._engine.snapshot()
    assert 'v400_metrics' not in current._engine.snapshot()
    assert 'v400_flags' not in current.latest_frame.source_provenance
    assert current.v400_projection()['enabled'] is False
    if baseline is None:
        return
    for curr_frame, base_frame in zip(current.frames, baseline.frames, strict=True):
        cd, bd = curr_frame.to_dict(), base_frame.to_dict()
        assert cd['carriers'] == bd['carriers']
        assert cd['kpis'] == bd['kpis']
        assert cd['state']['rf_mars']['wagons'] == bd['state']['rf_mars']['wagons']
        assert cd['state']['rf_mars']['transports'] == bd['state']['rf_mars']['transports']
        assert cd['state']['rf_mars']['reservations'] == bd['state']['rf_mars']['reservations']
    assert current.latest_frame.kpis == baseline.latest_frame.kpis
    assert _completion_times(current) == _completion_times(baseline)
    current_snapshot = _normalize_snapshot_for_4240dd6d(current._engine.snapshot())
    baseline_snapshot = baseline._engine.snapshot()
    assert _normalize_coupled_critical_paths_for_4240dd6d(
        current_snapshot, baseline_snapshot, current,
    ) == baseline_snapshot


def test_coupled_wheelset_nominal_source_alignment_explicit():
    session = _session(preset='M2-Ext')
    wagon = session._engine.wagons[0]
    durations = session._engine._dag_durations(wagon)
    assert durations['wheelset.service'] == session._engine._duration(wagon, 'wheelset')
    assert session._engine._coupled_wheelset_work_s == session.wheelset_device_nominal_s


def test_preset_variant_preserves_legacy_inventory_and_exposes_metadata():
    assert set(MODEL_PRESETS) == {'M2-Lite', 'M2-Std', 'M2-Ext'}
    assert len(describe_presets()) == 3
    variants = {row['id']: row for row in describe_presets(include_variants=True)}
    assert variants['M2-Ext-V4']['options'] == resolve_preset('M2-Ext-V4')
    assert variants['M2-Ext-V4']['options']['enable_v400'] is True
    assert variants['M2-Ext-Matched']['options']['work_budget_matched'] is True


def test_v4_live_run_completes_safely_with_all_controls_and_json_projection():
    session = _session()
    engine = session._engine
    assert engine.traffic_planner_mode == 'T6_sgm_memir'
    config = engine._core_sched_joint.config
    assert config.enable_online_m4 and config.m4_eval_mode == 'rcpsp'
    assert config.enable_m4_independent_deta_priority
    assert config.enable_m4_binding_queue_priority and config.enable_m4_counterfactual_gate
    assert config.enable_branch_dispatch_v2 is False
    assert engine._corridor_evacuation is not None
    assert engine.r3 is not None
    session.run()
    frame = session.latest_frame
    assert frame.source_provenance['scenario_id'] == 'railway03_slp'
    assert session._physical_feedback is True
    assert frame.source_provenance['v400_enabled'] is True
    assert frame.actuation_enabled is False
    assert engine.collisions == 0 and engine.capability_violations == 0
    assert all(value is not None for value in _completion_times(session).values())
    metrics = engine.snapshot()['v400_metrics']
    for metric in ('shadow_price_updates', 'externality_matches', 'wink_tpg_coordinated'):
        assert metrics[metric] > 0
    assert metrics['lns2_pbs_triggered'] == metrics['lns2_pbs_committed'] + metrics['lns2_pbs_rejected']
    projection = session.v400_projection()
    assert projection['state_revision'] == frame.state_revision
    assert projection['sim_time_s'] == frame.sim_time_s
    assert projection['enabled'] is True
    assert projection['v400']['metrics'] == metrics
    assert projection['v400']['flags'] == V400Flags.full_closed_loop().as_record()
    assert json.loads(json.dumps(projection)) == projection
    projection['v400']['metrics']['shadow_price_updates'] = -1
    assert engine._v400_metrics['shadow_price_updates'] > 0


def test_v400_checkpoint_restore_reproduces_all_frames_and_control_metrics():
    session = _session()
    session.step_to(1200)
    checkpoint = session.checkpoint()
    assert checkpoint.engine.v400_state is not None
    assert checkpoint.engine.v400_metrics['externality_matches'] > 0
    expected = session.run()
    frames = session.frames
    snapshot = session._engine.snapshot()
    metrics = dict(session._engine._v400_metrics)
    completion = _completion_times(session)
    projection = session.v400_projection()
    session.restore(checkpoint)
    assert session.run() == expected
    assert session.frames == frames
    assert session._engine.snapshot() == snapshot
    assert session._engine._v400_metrics == metrics
    assert _completion_times(session) == completion
    assert session.v400_projection() == projection


def test_enabled_flags_activate_session_defaults_without_enable_switch():
    # Stage B+ orthogonal default: a flag activates only its stated mechanism and
    # prerequisites; it no longer silently switches on T6/core-sched/corridor/R3.
    session = _session(preset='M2-Ext', v400_flags=V400Flags(shadow_prices=True))
    assert session.v400_projection()['enabled'] is True
    assert session._engine.traffic_planner_mode == 'T0_contiguous'
    assert session._engine._core_sched_joint is None
    assert session._engine._corridor_evacuation is False
    assert session._engine.r3 is None
    assert session._engine.v400_flags == V400Flags(shadow_prices=True)
    config = session.v400_config_projection()
    assert config['coupling_mode'] == 'orthogonal'
    assert config['effective_config']['traffic_planner_mode'] == 'T0_contiguous'


def test_legacy_coupling_mode_reproduces_implicit_defaults():
    session = _session(preset='M2-Ext', v400_coupling='legacy_coupled',
                       v400_flags=V400Flags(shadow_prices=True))
    assert session.v400_projection()['enabled'] is True
    assert session._engine.traffic_planner_mode == 'T6_sgm_memir'
    assert session._engine._core_sched_joint is not None
    assert session._engine._corridor_evacuation is True
    assert session._engine.r3 is not None
    config = session.v400_config_projection()
    assert config['coupling_mode'] == 'legacy_coupled'
    assert {row['target'] for row in config['dependencies']} >= {
        'traffic_planner_mode:T6_sgm_memir', 'enable_core_sched_joint', 'enable_corridor_evacuation',
    }


def test_optional_r3_charge_deferral_callback(monkeypatch):
    from amr_sched.unified_runtime.r3_runtime import R3Runtime

    callbacks = []
    monkeypatch.setattr(R3Runtime, 'set_charge_deferral_callback',
                        lambda self, callback: callbacks.append(callback), raising=False)
    session = _session()
    assert len(callbacks) == 1
    assert callbacks[0].__self__ is session._engine
    assert callbacks[0](0, 0.1, 0.2, 0.3) is False


def test_failed_publication_rolls_back_v400_state_and_retries_identically(monkeypatch):
    current, expected = _session(horizon_s=1200), _session(horizon_s=1200)
    original = current._build_frame
    initial = current.latest_frame
    metrics = dict(current._engine._v400_metrics)

    def fail(*args):
        raise RuntimeError('publication failed')

    monkeypatch.setattr(current, '_build_frame', fail)
    with pytest.raises(RuntimeError, match='publication failed'):
        current.step_to(600)
    assert current.latest_frame is initial
    assert current._engine._v400_metrics == metrics
    monkeypatch.setattr(current, '_build_frame', original)
    assert current.step_to(600) == expected.step_to(600)
    assert current._engine._v400_metrics == expected._engine._v400_metrics


def test_aging_tiers_preserve_maximum_cardinality_and_matching_fails_closed(monkeypatch):
    engine = _session()._engine
    engine.now = 600
    engine.pending = {
        10: SimpleNamespace(id=10, released_s=0, origin='a'),
        11: SimpleNamespace(id=11, released_s=180, origin='b'),
        12: SimpleNamespace(id=12, released_s=480, origin='c'),
        13: SimpleNamespace(id=13, released_s=481, origin='d'),
    }
    assert [engine._v400_aging_tier(engine.pending[j]) for j in engine.pending] == [0, 0, 1, 2]
    engine._v400_state = ControlState(600)
    engine._v400_forecast = Forecast(600, {'a': 0.0}, {'a': 0.0})
    requests = [RouteRequest(10, 0), RouteRequest(12, 1)]
    costs = {(0, 10): 8.0, (0, 12): 2.0, (1, 10): 3.0, (1, 12): 9.0}
    routes = {pair: (SimpleNamespace(resource='node:test', seconds=10),) for pair in costs}
    actual = engine._v400_externality_requests(requests, costs, routes)
    assert len(actual) == 2
    assert {r.job_id for r in actual} == {10, 12}
    assert len({r.carrier_id for r in actual}) == 2

    def invalid(*args, **kwargs):
        return {0: 10}

    monkeypatch.setattr(engine_module, 'constrained_externality_match', invalid)
    assert engine._v400_externality_requests(requests, costs, routes) == requests

    def fail(*args, **kwargs):
        raise ValueError('matching failed')

    monkeypatch.setattr(engine_module, 'constrained_externality_match', fail)
    assert engine._v400_externality_requests(requests, costs, routes) == requests


def test_conwip_throttles_only_unprotected_releases(monkeypatch):
    engine = _session()._engine
    engine._v400_control_tick()
    original = engine_module.conwip_admit
    observed = []

    def gate(bay, now, state, last, *, protected=False):
        observed.append(protected)
        if not protected:
            engine._v400_last_release_by_bay[bay] = now
            state = ControlState(int(now), saturated_bays=frozenset({bay}))
        return original(bay, now, state, last, protected=protected)

    monkeypatch.setattr(engine_module, 'conwip_admit', gate)
    engine.step_to(600)
    assert observed
    assert engine._v400_metrics['conwip_throttled'] > 0
    assert engine.collisions == 0


@pytest.mark.parametrize('failure', ['stale', 'invalid', 'exception'])
def test_lns2_rejects_patches_without_calendar_mutation(monkeypatch, failure):
    engine = _session()._engine
    real_repair = coop_lns2_pbs.repair
    checked = []

    def repair(snapshot, config):
        assert (config.max_agents, config.max_nodes, config.budget_ns) == (8, 64, 8_000_000)
        assert snapshot.snapshot_version == engine.calendar.epoch
        with pytest.raises(TypeError):
            snapshot.agents['mutation'] = None
        before = (deepcopy(engine.calendar.bookings), engine.calendar.epoch)
        if failure == 'exception':
            raise ValueError('repair failed')
        patch = real_repair(snapshot, config)
        if patch is not None:
            if failure == 'stale':
                patch = replace(patch, expected_version=patch.expected_version - 1)
            else:
                patch = replace(patch, trajectories={})
        assert before == (engine.calendar.bookings, engine.calendar.epoch)
        checked.append(True)
        return patch

    monkeypatch.setattr(coop_lns2_pbs, 'repair', repair)
    engine.step_to(600)
    assert engine._v400_metrics['lns2_pbs_triggered'] > 0
    assert engine._v400_metrics['lns2_pbs_committed'] == 0
    assert engine._v400_metrics['lns2_pbs_rejected'] == engine._v400_metrics['lns2_pbs_triggered']
    assert checked or failure == 'exception'
    assert engine.collisions == 0 and engine.capability_violations == 0


def test_wink_cycle_failure_preserves_dispatch_and_calendar(monkeypatch):
    engine = _session()._engine
    engine.v400_flags = replace(engine.v400_flags, coop_lns2_pbs=False)
    job = SimpleNamespace(id=100, component='bogie', destination='test')
    engine.pending[job.id] = job
    monkeypatch.setattr(engine, '_route', lambda *args: ())
    requests = [RouteRequest(job.id, 0)]
    costs = {(0, job.id): 10.0}
    bookings = deepcopy(engine.calendar.bookings)
    epoch = engine.calendar.epoch

    def cycle(graph, telemetry, deadline, **options):
        assert len(graph.tasks()) == 1
        raise ValueError('precedence cycle')

    monkeypatch.setattr(wink_tpg, 'coordinate', cycle)
    assert engine._v400_order_dispatch(requests, costs) == requests
    assert engine._v400_metrics['wink_tpg_cycle_fallbacks'] > 0
    assert engine.calendar.epoch == epoch
    assert engine.calendar.bookings == bookings


def test_learned_selector_shadow_and_promoted_evaluation(monkeypatch):
    from amr_sched.algorithms import learned_repair_selector

    engine = _session(v400_flags=V400Flags(learned_repair_selector=True))._engine
    engine.pending = {1: SimpleNamespace(id=1, component='bogie', destination='a')}
    monkeypatch.setattr(engine, '_route', lambda *args: ())
    requests = [RouteRequest(1, 0)]
    costs = {(0, 1): 10.0}
    evaluations = []
    real_select = learned_repair_selector.select

    def select(*args, **kwargs):
        evaluations.append(args)
        return real_select(*args, **kwargs)

    monkeypatch.setattr(learned_repair_selector, 'select', select)
    assert engine._v400_order_dispatch(requests, costs) == requests
    assert engine._v400_metrics['learned_shadow_evals'] == 1
    assert evaluations
    engine.configure_v400_learned_selector(learned_repair_selector.fit(()), promoted=True)
    assert engine._v400_order_dispatch(requests, costs) == requests
    assert engine._v400_metrics['learned_promoted_selections'] == 1
    with pytest.raises(ValueError, match='verified repair model'):
        engine.configure_v400_learned_selector(None, promoted=True)


def test_charge_deferral_is_bounded_and_preserves_hard_reserve():
    engine = _session()._engine
    agent = engine.agents[0]
    agent_id = agent.id
    engine.pending = {100: SimpleNamespace(destination='hot-bay', component='bogie', payload=1)}
    engine.agents = [SimpleNamespace(id=agent_id, vehicle=SimpleNamespace(
        permits=lambda component, payload: True))]
    engine.idle = {agent_id}
    engine._v400_state = ControlState(0, saturated_bays=frozenset({'hot-bay'}))
    assert engine.v400_may_defer_charging(agent_id, 0.9, 0.2, 0.3) is True
    engine.now = 59
    assert engine.v400_may_defer_charging(agent_id, 0.9, 0.2, 0.3) is True
    engine.now = 60
    assert engine.v400_may_defer_charging(agent_id, 0.9, 0.2, 0.3) is False
    assert engine.v400_may_defer_charging(agent_id, 0.4, 0.2, 0.3) is False
    assert engine.v400_may_defer_charging(agent_id, 0.1, 0.2, 0.3) is False


def test_shadow_price_snapshots_are_copyable_and_evict_elapsed_bins():
    from amr_sched.algorithms.v400_control import CalendarSnapshot, ResourceLease, update_shadow_prices

    snapshot = CalendarSnapshot((ResourceLease('lane', 0, 1800),), {'lane': 1.0})
    forecast = Forecast(0, {'lane': 1.0}, {'lane': 1.0})
    state = update_shadow_prices(ControlState(), snapshot, forecast, now_s=0)
    assert state.prices['lane', 0] > 0
    assert deepcopy(state) == state
    assert deepcopy(forecast) == forecast
    later = update_shadow_prices(state, snapshot, Forecast(60, {'lane': 1.0}, {'lane': 1.0}), now_s=60)
    assert all(60 <= start < 1860 for _, start in later.prices)
    assert state.prices['lane', 0] > 0
