"""Verify E4 selection, native probes, fallback determinism, and motion interlocks."""

from hashlib import sha256
from types import SimpleNamespace

import pytest

from amr_sched.algorithms import headway_cbf, probe_cpp
from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.ca_sg_ladp import WEIGHTS
from amr_sched.algorithms.deta import DETA, RouteRequest
from amr_sched.algorithms.headway_cbf import HeadwayCBF, ResourceState
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import (
    AlgorithmRegistry, CustodyStore, DataSourceMode, ObservationEnvelope, ReceiptStage, UnifiedSession, WholeLineAdapter,
)
from tools.wheelset_scene.whole_line_runtime import WholeLineRuntime, whole_line_places


def _session(registry, **options):
    """Build a reproducible live session covering RF-MARS and WholeLine."""
    session = UnifiedSession('algorithms', workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
                             config=RunConfig(horizon_s=600), tick_s=60, wall_clock=lambda: 0,
                             algorithm_registry=registry, **options)
    session.admit_whole_line('piece', 0, observation=dict(entity='piece', time_s=0,
        xyz=whole_line_places()[0].target, velocity=(0, 0, 0), omega=0, probe=0, probe_velocity=0))
    return session


def test_native_probes_and_live_fallback_are_reported_independently():
    """Compile all five experiment ABIs and execute the matched metric provider."""
    registry = AlgorithmRegistry(probe_experiments=True)
    providers = {p.provider_id: p for p in registry.resolve(planner='DETA', seed=7)}
    assert 'control_kernel_v9.cpp: native smoke check passed' in providers['Headway-CBF'].native_probe
    assert 'docking_loop_v9.cpp: native smoke check passed' in providers['AdaptiveServo_Dock'].native_probe
    assert 'live_v9.cpp: native smoke check passed' in providers['DETA'].native_probe
    assert 'workshop_ca_ladp.cpp: ABI exports loaded' in providers['CA-SG-LADP'].native_probe
    assert 'p07_system_v9.cpp: ABI exports loaded' in providers['Bottleneck-CAPEX'].native_probe
    assert all(p.backend == 'python_fallback' and p.seed == 7 and p.fallback_reason for p in providers.values())
    assert providers['CA-SG-LADP'].weight_digest == sha256(WEIGHTS.read_bytes()).hexdigest()
    metric = registry.resolve_provider('L2', 'Headway-CBF', capabilities='metric_shield')
    assert metric.provenance.backend == 'native' and metric.provenance.fallback_reason is None
    assert 'atc_shield_filter smoke check passed' in metric.provenance.native_probe
    candidate = dict(bounds=(-10, -10, 10, 10), pose=(0, 0, 0), velocity=(0, 0), command=(.2, 0),
                     config=headway_cbf.ShieldConfig(.3, 0, 0, .1, .1, 8, .1, 1, 1, 2, 2, .05, .05))
    assert bytes(metric.implementation.evaluate(**candidate)) == bytes(metric.implementation.evaluate(**candidate))
    assert metric.implementation.evaluate(**candidate, obstacles=(headway_cbf.Circle(.2, 0, 0, 0, .3),)).infeasible


def test_failed_native_discovery_and_forced_determinism(monkeypatch):
    """Exercise unavailable source/compiler/ABI and replay exact selected provenance."""
    with monkeypatch.context() as patch:
        patch.setattr('amr_sched.algorithms.shutil.which', lambda _: None)
        assert 'g++ unavailable' in probe_cpp(headway_cbf.SOURCE, ('missing',), build=True)
        assert 'source unavailable' in probe_cpp(headway_cbf.SOURCE.with_name('missing.cpp'), (), build=True)
    assert 'AttributeError' in probe_cpp(headway_cbf.SOURCE, ('missing',), build=True)
    registry = AlgorithmRegistry(force_fallback=True)
    step, run = _session(registry), _session(registry, planner='DETA')
    run.run()
    for expected in run.frames:
        assert step.step() == expected
        assert all(p.input_revision == expected.state_revision for p in expected.algorithms)
        assert all(p.fallback_reason == 'forced by configuration' for p in expected.algorithms
                   if p.provider_id != 'rf_mars_guarded_reservations')
    playback = UnifiedSession('replay', mode=DataSourceMode.OFFLINE_REPLAY, recording=run.frames)
    for expected in run.frames:
        recorded = playback.step()
        assert recorded.algorithms == expected.algorithms and recorded.state == expected.state
        assert recorded.data_source is DataSourceMode.OFFLINE_REPLAY and not recorded.actuation_enabled


@pytest.mark.parametrize('choices', [
    {'planner': 'CA-SG-LADP'}, {'algorithm_selections': {'L4': 'DETA'}},
    {'planner': 'DETA', 'algorithm_selections': {'L3': 'SG-LADP'}},
    {'algorithm_selections': {'L2': {'version': 'adaptive-traffic-c-abi-v1'}}},
    {'algorithm_selections': {'L2.docking': 'Headway-CBF'}},
    {'algorithm_selections': {'L5': {'capabilities': ['actuation']}}},
])
def test_incompatible_combinations_fail_at_creation(choices):
    """Reject an unsupported policy, version, capability, or role before execution."""
    with pytest.raises(ValueError, match='Incompatible'):
        _session(AlgorithmRegistry(force_fallback=True), **choices)


@pytest.mark.parametrize('policy', ['CA-SG-LADP', 'SG-LADP', 'Plan_RHO'])
def test_planning_policy_is_selectable(policy):
    """Resolve all supported L4 policies and report the active implementation."""
    session = _session(AlgorithmRegistry(force_fallback=True), algorithm_selections={'L4': policy})
    selected = next(p for p in session.status()['algorithms'] if p['layer'] == 'L4')
    assert selected['provider_id'] == policy
    assert session._engine._rolling_policy.policy == policy


def test_deta_stable_ties_capability_and_waiting_promotion():
    """Match stable IDs, honor sparse eligibility, and promote an overdue wait."""
    jobs = [SimpleNamespace(id=name, released_s=0, due_s=10) for name in ('j2', 'j1')]
    carriers = [SimpleNamespace(id=name) for name in ('c2', 'c1')]
    costs = {(c.id, j.id): 1 for c in carriers for j in jobs}
    deta = DETA(120)
    expected = (RouteRequest('j1', 'c1'), RouteRequest('j2', 'c2'))
    assert deta.propose(10, jobs, carriers, costs) == expected
    assert deta.propose(10, jobs[::-1], carriers[::-1], costs) == expected
    jobs[0].released_s, jobs[0].due_s = 110, 1
    assert deta.propose(120, jobs, carriers[:1], costs) == (RouteRequest('j1', 'c2'),)
    assert deta.propose(120, jobs, carriers, {('c1', 'j2'): 3}) == (RouteRequest('j2', 'c1'),)


def test_headway_interlocks_precede_every_published_grant(monkeypatch):
    """Audit both grant paths and verify a denied entry fails closed."""
    original = HeadwayCBF.allows
    checks = []

    def audit(self, owner, now, resources):
        """Capture every decision on the path to the otherwise normal grant."""
        permitted = original(self, owner, now, resources)
        checks.append((owner, now, resources, permitted))
        return permitted

    registry = AlgorithmRegistry(force_fallback=True)
    session = _session(registry)
    with monkeypatch.context() as patch:
        patch.setattr(HeadwayCBF, 'allows', lambda *args: False)
        first = session.step_to(0)
        assert not any(r.stage is ReceiptStage.MOTION_GRANT for r in first.receipts)
        assert not first.state['whole_line']['commands']
        with pytest.raises(AssertionError, match='Headway gate denied'):
            session.step()
        assert session.latest_frame is first
    monkeypatch.setattr(HeadwayCBF, 'allows', audit)
    session = _session(registry)
    frame = session.run()
    rf_grants = [event for event in frame.state['rf_mars']['events'] if event[1] == 'MotionGrant']
    whole_grants = [receipt for receipt in frame.receipts if receipt.stage is ReceiptStage.MOTION_GRANT]
    rf_checks = [(owner, now, rs[0].resource) for owner, now, rs, allowed in checks if type(owner) is int and allowed]
    assert rf_grants and rf_checks == [(c, now, resource) for now, _, _, c, resource in rf_grants]
    whole_checks = [(owner, now, rs[0].resource) for owner, now, rs, allowed in checks if type(owner) is str and allowed]
    assert whole_grants and whole_checks == [(r.job_id, r.time_s, r.carrier_id) for r in whole_grants]
    assert not original(HeadwayCBF(), 'new', 3, (ResourceState('lane', cleared_at_s=2, headway_s=2),))
    assert not original(HeadwayCBF(), 'new', 5, (ResourceState('lane', reserved=False),))


def test_docking_retry_retains_claims_and_checks_headway(monkeypatch):
    """A timed-out transfer keeps both claims until screened retry and measured arrival."""
    runtime = WholeLineRuntime('retry', timeout_s=1)
    custody = CustodyStore()
    adapter = WholeLineAdapter(runtime, custody=custody)

    def sample(entity, time, xyz):
        """Build a fresh stopped sample for one axis."""
        return dict(entity=entity, time_s=time, xyz=xyz, velocity=(0, 0, 0), omega=0, probe=0, probe_velocity=0)

    origin = runtime.places[0].target
    assert adapter.admit('piece', 0, observation=sample('piece', 0, origin))
    first, = adapter.dispatch(0)
    adapter.advance_time(1)
    assert runtime.commands[first['id']]['status'] == 'failed'
    worker = runtime.workers['piece']
    stopped = {name: sample(name, 1, origin) for name in {'piece', *worker.items, *worker.components}}
    with monkeypatch.context() as patch:
        patch.setattr(HeadwayCBF, 'allows', lambda *args: False)
        assert adapter.retry(first['id'], 1, observations=stopped) is None
        assert runtime.carrier_commands[first['carrier_id']] == first['id']
        assert adapter.bay_reservations[first['bay_id']] == 'piece'
        assert sum(r.stage is ReceiptStage.MOTION_GRANT for r in custody.receipts) == 1
    second = adapter.retry(first['id'], 1, observations=stopped)
    assert second['attempt'] == first['attempt'] + 1 and second['id'] != first['id']
    assert second['bay_id'] == first['bay_id'] and second['carrier_id'] == first['carrier_id']
    evidence = ObservationEnvelope(source_id='pose', seq=1, sim_time_s=1.05,
        state_revision=second['state_revision'], job_id='piece', stage_id=second['stage_id'],
        carrier_id=second['carrier_id'], bay_id=second['bay_id'], attempt=second['attempt'], unit_id='measured-piece',
        evidence=sample('piece', 1.05, runtime.places[1].target))
    assert adapter.observe(evidence)
    assert adapter.bay_occupants == {second['bay_id']: 'piece'} and not adapter.bay_reservations


def test_docking_hold_fresh_evidence_and_timeout():
    """Treat velocity output and measured completion as separate fields."""
    dock = AdaptiveServoDock()
    args = dict(issued_at_s=0, timeout_s=3, target=(1, 2, 0))
    assert dock.evaluate(**args, now_s=1, evidence={}).status == 'pending'
    evidence = dict(xyz=(1, 2, 0), velocity=(0, 0, 0), omega=0, time_s=1)
    assert dock.evaluate(**args, now_s=1.3, evidence=evidence).status == 'pending'
    result = dock.evaluate(**args, now_s=1.1, evidence=evidence)
    assert (result.status, result.position_error_m, result.velocity_mps) == ('observed_complete', 0, 0)
    assert dock.evaluate(**args, now_s=3, evidence=evidence).status == 'failed'
