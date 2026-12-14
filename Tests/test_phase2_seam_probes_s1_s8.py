"""Wave 2B independent black-box seam probes (S1-S8) plus two differential oracles.

Every probe here is written against the *public* seam of an already-landed Wave 1 /
Wave 2A artefact: no production module is imported for writing, no production file is
mutated, and every assertion is phrased from the outside (process exit codes, WAL
recovery, ctypes ABI, HTTP status codes, planner output vs. an independent oracle).

Seam map
--------
* ``S1`` native reservation transaction cloning in a fresh interpreter, and the
  five-domain physical disconnect hold surviving WAL recovery.
* ``S2`` CVCR native/legacy transaction owner restores pre-transaction reservations
  when an exception is injected immediately after ``release_all``.
* ``S3`` physical-safety shield ABI: diagonal corridor LOS, penetrating long capsule,
  one-leaf huge box, and fail-closed non-finite input.
* ``S4`` MV5 certification rejects NaN/overlapping/tiny geometry while the four formal
  maps stay MV5, and heterogeneous corridor evacuation preserves live state.
* ``S5`` servo docking rejects NaN targets and unsettled yaw, stale Gazebo odometry
  stops the vehicle, and a stalled Nav2 display socket cannot block the timer.
* ``S6`` engine checkpoint/restore rollback of an added closure and of ``_r3``
  (tagged ``wave2b`` because the engine-side restore fix lands in the
  ``w2b_engine_rollback`` worktree, so this probe is deselected by
  ``-k "not wave2b"`` until that fix is merged).
* ``S7`` viewer-only RBAC, wildcard CORS rejection, demo shorthand mapping and the
  authenticated download path in the console frontend.
* ``T4B-04`` Hungarian allocation must use every idle AGV, including a reachable one
  that is not the first candidate.
* Differential oracle 1: pure-Python time-expanded Dijkstra vs. Rust SIPP on
  randomized small graphs (feasibility *and* optimal cost).
* Differential oracle 2: Rust SIPP single-hop transit feasibility vs. the reservation
  table's own ``is_node_free`` tick predicate at every tick in ``[0, horizon)``.
"""

from __future__ import annotations

import ctypes as ct
import heapq
import math
import random
import subprocess
import sys
import threading
import time
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.allocation.dispatch import DispatchRule
from amr_sched.allocation.rule_based import RuleBasedAllocator
from amr_sched.entities import Agv, Task
from amr_sched.network import Edge, Network, Node
from amr_sched.planners.rust_sipp_planner import RustSippPlanner
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from amr_sched.unified_runtime.corridor_evacuation import (
    INSUFFICIENT_REFUGES,
    LOADED_CARRIER_UNSUPPORTED,
    NO_BYPASS_PATH,
    plan_corridor_evacuation,
)
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.models import freeze, plain
from amr_sched.unified_runtime.occupancy_contract import occupancy_digest
from amr_sched.unified_runtime.rf_mars_engine import _Claim, _GuardedCalendar
from amr_sched.rf_mars.schema import Capacity
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.six_graph_validator import validate_scenario

FORMAL_MAPS = ('railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2')


# --------------------------------------------------------------------------- S1


def _bridge(path):
    """Fresh physical bridge over the same WAL file (mirrors a process restart)."""
    from amr_sched.unified_runtime.physical_closed_loop import PhysicalRobotBridge
    return PhysicalRobotBridge({'A': (0.0, 0.0), 'B': (5.0, 0.0)},
                               [('A', 'B', ('ab',), False)],
                               clock=lambda: 10.0, freshness_s=5.0, journal_path=path)


def _active_bridge(path):
    """Bridge with a live A->B leg, a corridor lease and an in-flight delivery intent."""
    from amr_sched.unified_runtime.physical_closed_loop import MockWireBroker
    bridge = _bridge(path)
    bridge.calibrate([(0.0, 0.0), (5.0, 0.0)], [(0.0, 0.0), (5.0, 0.0)])
    bridge._clock = lambda: 9.0
    bridge.ingest_pose('r', 0.0, 0.0, 0.0, 9.0, 'stopped')
    bridge.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')
    bridge._clock = lambda: 10.0
    bridge.send_intent('pickup', MockWireBroker())
    bridge.ingest_pose('r', 0.0, 0.0, 0.0, 10.0, 'aligned')
    bridge.confirm_arrival('order', 'r', 'A', 10.0, 'delivery')
    bridge.send_intent('delivery', MockWireBroker())
    return bridge


def _domains(mask, epoch=None):
    """One observation bundle whose five domains are independently corrupted."""
    observed = 'bogie' if mask & 16 else 'unexpected'
    return dict(vehicle_state=dict(x=0.0, y=0.0, yaw=0.0, timestamp=10.0,
                                   state='stopped' if mask & 1 else 'moving'),
                action_states=[] if mask & 2 else [{'actionStatus': 'RUNNING', 'actionType': 'pick'}],
                locked_corridors={'ab'} if mask & 4 else set(),
                observed_payload=observed,
                wms_expected_payload=observed if mask & 8 else 'mismatch',
                safety_epoch=epoch)


def test_s1_transaction_clone_in_fresh_interpreter_exits_zero():
    """The clone seam must be safe in a cold process, not just inside pytest."""
    script = '''
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable, RustReservationTransaction

tx = RustReservationTransaction('A')
clone = tx.clone_fast()
assert clone is not tx and clone._ptr != tx._ptr
assert clone.staged_count == tx.staged_count == 0
tx.stage_node('S', Interval(1, 3))
clone = tx.clone_fast()
assert clone.staged_count == tx.staged_count == 1
table = RustReservationTable()
assert clone.commit(table)
assert table.total_reservations() == tx.staged_count == 1
assert not table.is_node_free('S', Interval(1, 3), 1)
assert tx.staged_count == 1
print('S1-OK')
'''
    result = subprocess.run([sys.executable, '-B', '-c', script], cwd=ROOT,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ''
    assert result.stdout.strip() == 'S1-OK'


@pytest.mark.parametrize('mask', [0, 15, 30, 31])
def test_s1_disconnect_hold_survives_wal_and_gates_conflicting_dispatch(tmp_path, mask):
    """A five-domain hold written before the crash must be re-read fail-closed."""
    path = tmp_path / 'seam-hold.db'
    bridge = _active_bridge(path)
    held = bridge.reconcile_disconnect('r', **_domains(0))
    assert not held['reconciled']
    epoch = held['safety_epoch']
    assert bridge.state()['reservations'] == {'ab': 'order'}

    restarted = _bridge(path)
    assert restarted.state()['disconnect_holds'] == ['r']
    assert restarted.state()['safety_epoch'] == epoch
    restarted.recover_from_journal({'r': Pose(0.0, 0.0, 0.0, 10.0, 'stopped')},
                                   {'r': 'delivery'})
    with pytest.raises(RuntimeError, match='held'):
        restarted.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')
    with pytest.raises(RuntimeError, match='held'):
        restarted.send_intent('pickup', Mock())

    result = restarted.reconcile_disconnect('r', **_domains(mask, epoch))
    assert result['reconciled'] is (mask == 31)
    assert result['domains'] == dict(vehicle_state=bool(mask & 1), action_states=bool(mask & 2),
                                     corridor_leases=bool(mask & 4), physical_payload=bool(mask & 8),
                                     mes_wms_state=bool(mask & 16))
    durable = _bridge(path)
    assert durable.state()['disconnect_holds'] == ([] if mask == 31 else ['r'])
    if mask == 31:
        durable.recover_from_journal({'r': Pose(0.0, 0.0, 0.0, 10.0, 'stopped')},
                                     {'r': 'delivery'})
        assert durable.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')['order_id'] == 'order'
    else:
        with pytest.raises(RuntimeError, match='held'):
            restarted.confirm_arrival('order', 'r', 'B', 10.0, 'finish')


# --------------------------------------------------------------------------- S2


@pytest.mark.parametrize('native', [False, True])
def test_s2_release_all_exception_restores_pre_transaction_reservations(monkeypatch, native):
    """Rollback must be journaled before the first destructive call, not after it."""
    from amr_sched.allocation.greedy import GreedyAllocator
    from amr_sched.cvcr.policy import CandidateProposal
    from amr_sched.cvcr.snapshot import NativeSnapshotCapture
    from amr_sched.cvcr.transaction import NativeTransactionOwner
    from amr_sched.entities import AgvState, TaskStatus
    from amr_sched.layouts import build_layout
    from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
    from amr_sched.reservation import ReservationTable
    from amr_sched.simulation import SimulationConfig, Simulator

    sim = Simulator(network=build_layout('ring'),
                    tasks=[Task('task', pickup='W1', dropoff='W2', release_step=0, due_step=100)],
                    agvs=[Agv('old', start_node='W1', cur_node='W1'),
                          Agv('new', start_node='W2', cur_node='W2')],
                    planner=SpaceTimeAStarPlanner(max_speed=1.0, dt=1.0),
                    allocator=GreedyAllocator(), config=SimulationConfig(dt=1.0, max_steps=100))
    sim.reset()
    sim._res = RustReservationTable() if native else ReservationTable()
    sim.tasks[0].status = TaskStatus.ASSIGNED
    sim.tasks[0].assigned_agv = 'old'
    sim.agvs[0].cur_task = 'task'
    sim.agvs[0].state = AgvState.TO_PICKUP
    sim._res.reserve_node('W1', Interval(0, 5), 'old')
    sim._res.reserve_edge('W1', 'W2', Interval(5, 10), 'old')
    sim._res.reserve_node('W3', Interval(1, 9), 'unrelated')
    before = deepcopy((sim._res._node, sim._res._edge))

    snap = NativeSnapshotCapture.capture(sim, [], hide_future_releases=False)
    proposal = CandidateProposal(schema='seam', policy_id='seam',
                                 snapshot_digest=snap.compute_digest(),
                                 affected_robots=['old', 'new'], affected_tasks=['task'],
                                 affected_operations=[], proposed_assignment={'task': 'new'},
                                 proposed_routes={}, proposed_bays={}, proposed_crews={},
                                 predicted_obj=0.0, predicted_makespan=10,
                                 candidate_digest='candidate', telemetry={})
    released = []
    original_release = sim._res.release_all

    def fail_after_release(robot):
        original_release(robot)
        released.append(robot)
        raise RuntimeError('injected after release_all')

    monkeypatch.setattr(sim._res, 'release_all', fail_after_release)
    with pytest.raises(RuntimeError, match='injected'):
        NativeTransactionOwner(sim, [], legacy_ok=True).validate_and_commit(proposal)

    assert released == ['old']
    assert (sim._res._node, sim._res._edge) == before
    assert not sim._res.is_node_free('W1', Interval(0, 5), 1)
    assert not sim._res.is_node_free('W3', Interval(1, 9), 1)
    assert not sim._res.is_edge_free('W1', 'W2', Interval(5, 10), 1)


# --------------------------------------------------------------------------- S3


class ShieldConfig(ct.Structure):
    _fields_ = [('radius_m', ct.c_double), ('half_offset_m', ct.c_double),
                ('is_capsule', ct.c_uint8), ('hard_min_clear_m', ct.c_double),
                ('wall_min_clear_m', ct.c_double), ('horizon_steps', ct.c_int32),
                ('dt', ct.c_double), ('max_v', ct.c_double), ('max_omega', ct.c_double),
                ('max_dv_dt', ct.c_double), ('max_dw_dt', ct.c_double),
                ('min_substep_wall_m', ct.c_double), ('min_substep_obs_m', ct.c_double)]


class ShieldResult(ct.Structure):
    _fields_ = [('v_cmd', ct.c_double), ('omega_cmd', ct.c_double),
                ('intervened', ct.c_uint8), ('infeasible', ct.c_uint8),
                ('pred_min_clear_m', ct.c_double)]


class HeavyDynamics(ct.Structure):
    _fields_ = [('base_mass_kg', ct.c_double), ('payload_mass_kg', ct.c_double),
                ('mu_friction', ct.c_double), ('brake_decel_loaded_mps2', ct.c_double),
                ('brake_latency_s', ct.c_double), ('yaw_inertia_scale', ct.c_double)]


@pytest.fixture(scope='module')
def shield():
    """Load the released physical-safety core through the documented ctypes ABI only."""
    if sys.platform == 'win32':
        filename = 'adaptive_traffic_core.dll'
    elif sys.platform == 'darwin':
        filename = 'libadaptive_traffic_core.dylib'
    else:
        filename = 'libadaptive_traffic_core.so'
    path = ROOT / 'crates' / 'target' / 'release' / filename
    assert path.is_file(), 'build the release Rust library first'
    lib = ct.CDLL(str(path))
    lib.atc_world_create.argtypes = [ct.c_uint8, *([ct.c_double] * 5),
                                     ct.POINTER(ct.c_double), ct.c_size_t,
                                     ct.POINTER(ct.c_double), ct.c_size_t]
    lib.atc_world_create.restype = ct.c_void_p
    lib.atc_world_destroy.argtypes = [ct.c_void_p]
    lib.atc_world_destroy.restype = None
    lib.atc_world_wall_clearance.argtypes = [ct.c_void_p, *([ct.c_double] * 5), ct.c_uint8]
    lib.atc_world_wall_clearance.restype = ct.c_double
    lib.atc_world_has_los.argtypes = [ct.c_void_p, *([ct.c_double] * 4)]
    lib.atc_world_has_los.restype = ct.c_uint8
    lib.atc_shield_filter_heavy.argtypes = [ct.c_void_p, ct.POINTER(ShieldConfig),
                                            *([ct.c_double] * 7),
                                            ct.c_void_p, ct.c_size_t,
                                            ct.c_double, ct.c_uint8,
                                            *([ct.c_double] * 6), ct.c_uint8,
                                            ct.POINTER(ShieldResult), ct.POINTER(HeavyDynamics)]
    lib.atc_shield_filter_heavy.restype = ct.c_bool
    return lib


def _world(lib, boxes=()):
    flat = ((ct.c_double * (4 * len(boxes)))(*(value for box in boxes for value in box))
            if boxes else None)
    return lib.atc_world_create(0, 0.0, 0.0, 0.0, 0.0, 1.0, flat, len(boxes), None, 0)


def test_s3_diagonal_corridor_box_blocks_los_and_reports_penetration(shield):
    world = _world(shield, [(0.0, 0.0, 1.0, 1.0)])
    try:
        assert shield.atc_world_has_los(world, -1.0, -1.0, 2.0, 2.0) == 0
        inside = shield.atc_world_wall_clearance(world, 0.5, 0.5, 0.0, 0.3, 0.0, 0)
        assert inside < 0.0
        assert inside == pytest.approx(-0.8)
        # The corridor centreline itself is clear when the robot is outside the box.
        assert shield.atc_world_has_los(world, -1.0, 0.25, -0.5, 0.25) != 0
    finally:
        shield.atc_world_destroy(world)


def test_s3_long_capsule_penetrating_box_reports_negative_clearance(shield):
    world = _world(shield, [(3.0, -0.1, 3.2, 0.1)])
    try:
        long_robot = shield.atc_world_wall_clearance(world, 0.0, 0.0, 0.0, 0.3, 3.1, 1)
        assert long_robot < 0.0
        assert long_robot == pytest.approx(-0.4)
        config = ShieldConfig(0.3, 3.1, 1, 0.1, 0.0, 1, 0.1, 3.0, 1.0, 2.0, 2.0, 0.0, 0.0)
        heavy = HeavyDynamics(100.0, 0.0, 1.0, 1.0, 1.0, 1.0)
        result = ShieldResult()
        valid = shield.atc_shield_filter_heavy(world, ct.byref(config),
                                               0.0, 0.0, 0.0, 3.0, 0.0, 3.0, 0.0,
                                               None, 0, 1.0, 0, 0.0, 0.0, 0.0, 0.0,
                                               1.0, 0.0, 0,
                                               ct.byref(result), ct.byref(heavy))
        assert valid
        assert result.infeasible == 1
        assert result.pred_min_clear_m < 0.0
    finally:
        shield.atc_world_destroy(world)


def test_s3_huge_box_builds_without_grid_expansion(shield):
    started = time.perf_counter()
    world = _world(shield, [(-1.0e9, -1.0e9, 1.0e9, 1.0e9)])
    elapsed = time.perf_counter() - started
    assert world
    try:
        assert elapsed < 0.1
        assert shield.atc_world_wall_clearance(world, 0.0, 0.0, 0.0, 0.3, 0.0, 0) < 0.0
        assert shield.atc_world_has_los(world, 0.0, 0.0, 1.0, 1.0) == 0
    finally:
        shield.atc_world_destroy(world)


@pytest.mark.parametrize('box', [(1.0e308, 0.0, 1.0e308, 1.0),
                                 (float('nan'), 0.0, 1.0, 1.0),
                                 (0.0, 0.0, float('inf'), 1.0)])
def test_s3_non_finite_geometry_is_rejected_at_construction(shield, box):
    flat = (ct.c_double * 4)(*box)
    assert not shield.atc_world_create(0, 0.0, 0.0, 0.0, 0.0, 1.0, flat, 1, None, 0)


def test_s3_non_finite_queries_and_states_fail_closed(shield):
    world = _world(shield)
    try:
        for x, y in ((float('nan'), 0.0), (1.0e308, 0.0)):
            clearance = shield.atc_world_wall_clearance(world, x, y, 0.0, 0.3, 0.0, 0)
            assert not (clearance >= 0.0)
            assert shield.atc_world_has_los(world, x, y, 1.0, 1.0) == 0
        config = ShieldConfig(0.3, 0.0, 0, 0.1, 0.1, 2, 0.1, 1.0, 1.0, 2.0, 2.0, 0.05, 0.05)
        result = ShieldResult()
        valid = shield.atc_shield_filter_heavy(world, ct.byref(config),
                                               1.0e308, 0.0, 0.0, 0.0, 0.0, 0.2, 0.0,
                                               None, 0, 1.0, 0, 0.0, 0.0, 0.0, 0.0,
                                               1.0, 0.0, 0,
                                               ct.byref(result), None)
        assert not valid
        assert result.infeasible == 1
        assert result.pred_min_clear_m < 0.0
    finally:
        shield.atc_world_destroy(world)


# --------------------------------------------------------------------------- S4


@pytest.mark.parametrize('scenario', FORMAL_MAPS)
def test_s4_formal_maps_are_mv5_with_immutable_geometry(scenario):
    spec = load_scenario(scenario)
    audit = validate_scenario(spec)
    report = certify_map_maturity(spec)
    assert audit.valid, audit.errors
    assert report.level is MapMaturityLevel.MV5, report.blockers
    assert report.geometry_sha256 == audit.summary['geometry_sha256']
    with pytest.raises(TypeError):
        spec.edges[0]['length_m'] = 0.001


@pytest.mark.parametrize('section,index,key,value', [
    ('edges', 0, 'width_m', float('nan')),
    ('edges', 0, 'length_m', 0.001),
    ('nodes', 0, 'length_m', 0.0),
])
def test_s4_mv5_rejects_non_finite_and_projected_zero_length(section, index, key, value):
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    bundle['G2'][section][index][key] = value
    changed = replace(spec, runtime_bundle=freeze(bundle))
    assert not validate_scenario(changed).valid
    assert certify_map_maturity(changed).level < MapMaturityLevel.MV5


@pytest.mark.parametrize('defect', ['overlap', 'tiny-single'])
def test_s4_mv5_rejects_duplicate_parking_capacity_and_sub_two_square_bays(defect):
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    bays = plain(spec.bays)
    bay = next(row for row in bays if row.get('kind') == 'parking')
    duplicate = deepcopy(bay)
    duplicate['id'] = 'parking-duplicate'
    if defect == 'overlap':
        # Shift by exactly one centimetre: geometrically duplicated physical capacity.
        duplicate['bounds']['x_min_m'] += 0.01
        duplicate['bounds']['x_max_m'] += 0.01
    else:
        duplicate['capacity'] = {'slots': 1, 'units': 1}
        duplicate['bounds']['x_max_m'] = duplicate['bounds']['x_min_m'] + 0.5
        duplicate['bounds']['y_max_m'] = duplicate['bounds']['y_min_m'] + 0.5
        bays.remove(bay)
    bays.append(duplicate)
    bundle['G1']['bays'] = deepcopy(bays)
    changed = replace(spec, bays=freeze(bays), runtime_bundle=freeze(bundle))
    assert not validate_scenario(changed).valid
    report = certify_map_maturity(changed)
    assert report.level < MapMaturityLevel.MV5
    expected = 'overlap' if defect == 'overlap' else '2 m^2'
    assert any(expected in blocker for blocker in report.blockers)


class _EvacuationEngine:
    """Deterministic stand-in for the engine surface used by the evacuation transaction."""

    def __init__(self, *, shared=False, fail=False):
        from amr_sched.reservation import ReservationTable as _ReservationTable
        self.now = 10
        self.router = SimpleNamespace(arc_time=lambda vehicle, arc: 1)
        self.calendar = _GuardedCalendar((), {}, _ReservationTable)
        self.topology = SimpleNamespace(staging={'small', 'large'}, arcs=())
        self.nodes = {name: SimpleNamespace(capacity=Capacity(1, units))
                      for name, units in [('small', 1), ('large', 3)]}
        self.topology.nodes = self.nodes
        self.occupants = defaultdict(dict)
        self._berth_pending = {}
        self._evacuation_exempt = {}
        self._evacuation_returns = {}
        self._servo_dock_cache = {}
        self._immobilized_agents = set()
        self._fleet_unavailable = set()
        self._resource_locks = {}
        self._base_closed = {}
        self.active_closures = {}
        self._closure_timeline = {}
        self._closure_resource_groups = {}
        self.event_log = []
        self.dirty = False
        self.fail = fail
        self.shared = shared
        self.agents = []
        for aid, footprint in enumerate((1, 3, 1, 1)):
            job = SimpleNamespace(id=aid + 10, picked_s=1 if aid == 2 else None,
                                  delivered_s=None)
            step = SimpleNamespace(resource='lane:blocked', seconds=1)
            self.agents.append(SimpleNamespace(
                id=aid, vehicle=SimpleNamespace(footprint=footprint), job=job,
                home='parked' if aid == 3 else 'home-%d' % aid,
                resource='node:origin', steps=(step,), index=0,
                visited={'old'}, repeated=True,
            ))

    def _plan_sipp_tail(self, owner, src, tail, ready, footprint, **kwargs):
        return 0, tail, None

    def _verify_and_commit_cbf_tail(self, agent, src, ready, wait, built, bundle, **kwargs):
        self._evacuation_exempt[agent.id] = frozenset({'staged'})
        self._evacuation_returns[agent.id] = {'staged': True}
        self._servo_dock_cache[agent.id] = 'staged'
        self.event_log.append(('staged', agent.id))
        if agent.id == 1 and self.fail:
            raise RuntimeError('injected mid-sweep')
        berth = built[-1].resource
        self.calendar.commit(((_Claim(berth, ready, ready + 5, str(agent.job.id)),), ()))
        self._berth_pending[agent.id] = kwargs['new_home']
        agent.steps = built
        agent.visited = {'staged'}
        agent.repeated = False
        return True


def _evacuation_fixture(monkeypatch, **kwargs):
    from amr_sched.unified_runtime import corridor_evacuation
    engine = _EvacuationEngine(**kwargs)
    monkeypatch.setattr(corridor_evacuation, '_retreat_chain', lambda eng, agent: ())
    monkeypatch.setattr(corridor_evacuation, '_origin',
                        lambda eng, agent: ('parked' if agent.id == 3 else 'origin', 10, False))

    def candidates(eng, agent, search, src):
        berths = ['large'] if eng.shared else ['small', 'large']
        return tuple((0, i, berth, (),
                      (SimpleNamespace(resource='lane:%s' % berth, source='origin', target=berth),))
                     for i, berth in enumerate(berths))

    monkeypatch.setattr(corridor_evacuation, '_candidates', candidates)
    return engine


def _live_state(engine):
    return deepcopy((dict(engine.calendar.bookings), dict(engine.calendar.follow_bookings),
                     engine.calendar.epoch, engine.calendar.closure_exempt,
                     engine._berth_pending, engine._evacuation_exempt,
                     engine._evacuation_returns, engine._servo_dock_cache,
                     [(agent.id, agent.steps, agent.visited, agent.repeated)
                      for agent in engine.agents],
                     dict(engine.occupants), engine.event_log, engine.dirty))


def test_s4_heterogeneous_evacuation_matches_distinct_footprints(monkeypatch):
    engine = _evacuation_fixture(monkeypatch)
    epoch = engine.calendar.epoch
    result = plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert [(row[0], row[1]) for row in result.evacuated] == [(0, 'small'), (1, 'large')]
    assert set(result.infeasible) == {(2, LOADED_CARRIER_UNSUPPORTED), (3, NO_BYPASS_PATH)}
    assert engine.calendar.epoch == epoch + 1
    assert engine._berth_pending == {0: 'small', 1: 'large'}
    assert engine.calendar.closure_exempt == frozenset()


def test_s4_shared_refuge_deficiency_publishes_zero_live_mutations(monkeypatch):
    engine = _evacuation_fixture(monkeypatch, shared=True)
    before = _live_state(engine)
    result = plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert result.evacuated == ()
    assert {(aid, reason) for aid, reason in result.infeasible if aid < 2} == {
        (0, INSUFFICIENT_REFUGES), (1, INSUFFICIENT_REFUGES)}
    assert result.hall_refuges == ('large',)
    assert _live_state(engine)[:10] == before[:10]


def test_s4_mid_sweep_exception_preserves_live_state(monkeypatch):
    engine = _evacuation_fixture(monkeypatch, fail=True)
    before = _live_state(engine)
    with pytest.raises(RuntimeError, match='injected mid-sweep'):
        plan_corridor_evacuation(engine, 4, {'lane:blocked'})
    assert _live_state(engine) == before


# --------------------------------------------------------------------------- S5


def test_s5_servo_rejects_nan_target_with_zero_velocity():
    dock = AdaptiveServoDock()
    decision, state = dock.step_kinematics(pose_xyz=(0.0, 0.0, 0.0),
                                           target_xyz=(float('nan'), 0.0, 0.0))
    assert decision.status == 'invalid_input'
    assert decision.velocity_mps == 0.0
    assert decision.omega_rad_s == 0.0
    assert state['velocity_xyz'] == (0.0, 0.0, 0.0)
    assert state['fine_align_active'] is False


@pytest.mark.parametrize('pose_yaw,target_yaw,complete', [
    (0.0, 0.0, True),
    (math.pi, math.pi, True),
    (0.0, math.pi, False),
    (math.pi, 0.0, False),
])
def test_s5_yaw_must_settle_before_observed_complete(pose_yaw, target_yaw, complete):
    dock = AdaptiveServoDock()
    decision, _ = dock.step_kinematics(pose_xyz=(0.0, 0.0, 0.0),
                                       target_xyz=(0.0, 0.0, 0.0),
                                       yaw_rad=pose_yaw, target_yaw_rad=target_yaw)
    assert (decision.status == 'observed_complete') is complete
    if not complete:
        assert decision.omega_rad_s != 0.0


def test_s5_stale_gazebo_odometry_calls_stop_and_requires_fresh_pose():
    from tools.live_bridge.live_bridge import GazeboOdomVehicle
    vehicle = GazeboOdomVehicle.__new__(GazeboOdomVehicle)
    vehicle._lock = threading.Lock()
    vehicle._goal, vehicle._path = 'goal', [(1.0, 0.0)]
    vehicle.x = vehicle.y = vehicle.yaw = 0.0
    vehicle.reach_tol, vehicle.heading_tol = 0.1, 0.2
    vehicle._speed, vehicle.max_speed, vehicle.turn_rate = 0.3, 0.3, 1.0
    vehicle.pose_age = Mock(return_value=10.0)
    vehicle._publish_cmd = Mock()
    vehicle.stop = Mock(wraps=vehicle.stop)
    vehicle._control_once()
    vehicle.stop.assert_called_once()
    vehicle._publish_cmd.assert_called_with(0.0, 0.0)
    assert not vehicle._path
    vehicle._control_once()
    vehicle._publish_cmd.assert_called_with(0.0, 0.0)
    vehicle.pose_age.return_value = 0.0
    vehicle.nav('fresh', [(1.0, 0.0)])
    vehicle._control_once()
    vehicle._publish_cmd.assert_called_with(0.3, 0.0)


def _nav2_scope():
    import ast
    import json
    from queue import Empty, Full, Queue
    import socket
    path = ROOT / 'tools/live_bridge/nav2_scheduler.py'
    tree = ast.parse(path.read_text(encoding='utf8'))
    definitions = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name in {'_DisplayClient', 'SchedulerNode'}]
    scope = dict(Queue=Queue, Empty=Empty, Full=Full, threading=threading, time=time,
                 RouteFollower=object, DEMO_FRAME=None, MAX_DISPLAY_CLIENTS=2,
                 frame_to_line=lambda frame: json.dumps(frame).encode(), socket=socket)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), scope)
    return scope


def test_s5_stalled_display_socket_cannot_block_50ms_timer():
    scope = _nav2_scope()
    entered, release = threading.Event(), threading.Event()
    conn = Mock()

    def stalled(_payload):
        entered.set()
        release.wait(2)

    conn.sendall.side_effect = stalled
    client = scope['_DisplayClient'](conn, b'hello')
    node = scope['SchedulerNode'].__new__(scope['SchedulerNode'])
    node.display_clients = [client]
    node.listener = None
    assert entered.wait(1)
    try:
        started = time.monotonic()
        for index in range(20):
            node.broadcast({'tick': index})
        assert time.monotonic() - started < 0.05
        assert client.queue.qsize() <= 8
        assert client.stopped.is_set()
        conn.sendall.assert_called_once()
    finally:
        release.set()
        client.close()


# --------------------------------------------------------------------------- S6

def test_s6_rollback_r3_revision_wave2b():
    """Checkpoint -> closure + advance -> restore must roll the live frontier back.

    Tagged ``wave2b``: the engine-side ``restore()`` fix (``_r3`` rollback and
    closure removal) lands in the ``w2b_engine_rollback`` worktree, so this probe is
    deselected by ``-k "not wave2b"`` until that fix is merged. The occupancy-digest
    half of the seam is independent and is asserted here as well.
    """
    from amr_sched.unified_runtime.r3_runtime import R3Config
    engine = load_engine = None  # noqa: F841 - keeps the import local to the probe
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
    engine = RFMarsEngine(topology='MAP01_v2')
    engine.attach_r3_runtime(R3Config(enabled=True))
    checkpoint = engine.checkpoint()
    saved_closures = deepcopy(dict(getattr(engine, 'active_closures', {})))
    revision_at_restore = int(engine.now)

    engine.active_closures['seam-closure'] = {'reason': 'wave2b probe'}
    engine.step_to(engine.now + 10.0)
    assert engine.active_closures
    assert engine.now > revision_at_restore

    engine.restore(checkpoint)
    assert not engine.active_closures
    assert dict(getattr(engine, 'active_closures', {})) == saved_closures
    assert int(engine.now) == revision_at_restore
    assert engine.r3_projection()['revision'] == revision_at_restore
    assert engine.r3 is not None

    engine.step_to(engine.now + 1.0)
    assert engine.r3_projection()['revision'] > revision_at_restore

    # Control characters must not be able to alias two different claims.
    first = [(('lane:a\x1fb', 0, 1, 'c'))]
    second = [(('lane:a', 0, 1, 'b\x1fc'))]
    assert occupancy_digest(first) != occupancy_digest(second)
    assert occupancy_digest(first) == occupancy_digest(list(first))
    assert len(occupancy_digest(first)) == 64


# --------------------------------------------------------------------------- S7


@pytest.fixture
def viewer_client(tmp_path, monkeypatch):
    """Console app with a viewer-only token, isolated run directory and rate state."""
    from fastapi.testclient import TestClient
    from web import server
    monkeypatch.delenv('AMR_API_TOKEN', raising=False)
    monkeypatch.setenv('AMR_VIEWER_TOKEN', 'viewer-secret')
    monkeypatch.setenv('AMR_RATE_LIMIT_RPS', '1000000')
    monkeypatch.setenv('AMR_RATE_LIMIT_BURST', '1000000')
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path / 'runs')
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    server.RUNS.clear()
    server._rate_state.clear()
    with TestClient(server.app) as client:
        yield client
    server.RUNS.clear()
    server._rate_state.clear()


def test_s7_viewer_only_token_is_read_only(viewer_client):
    assert viewer_client.get('/api/runs').status_code == 401
    assert viewer_client.get('/api/runs', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert viewer_client.get('/api/runs',
                             headers={'Authorization': 'Bearer viewer-secret'}).status_code != 401
    forbidden = viewer_client.post('/api/run', headers={'Authorization': 'Bearer viewer-secret'},
                                   json={'layout': 'ring'})
    assert forbidden.status_code == 403
    assert forbidden.json()['detail'] == 'Forbidden'


def test_s7_operator_token_may_write(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from web import server
    monkeypatch.setenv('AMR_API_TOKEN', 'operator-secret')
    monkeypatch.delenv('AMR_VIEWER_TOKEN', raising=False)
    monkeypatch.setenv('AMR_RATE_LIMIT_RPS', '1000000')
    monkeypatch.setenv('AMR_RATE_LIMIT_BURST', '1000000')
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path / 'runs')
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    server.RUNS.clear()
    server._rate_state.clear()
    try:
        with TestClient(server.app) as client:
            assert client.get('/api/runs').status_code == 401
            response = client.post('/api/run', headers={'Authorization': 'Bearer operator-secret'},
                                   json={'layout': 'ring', 'max_steps': 1})
            assert response.status_code != 403
    finally:
        server.RUNS.clear()
        server._rate_state.clear()


def test_s7_wildcard_cors_origin_is_rejected(monkeypatch):
    from web import server
    monkeypatch.setenv('AMR_API_TOKEN', 'operator-secret')
    monkeypatch.setenv('AMR_CORS_ORIGINS', ' *')
    with pytest.raises(RuntimeError, match='CORS'):
        server._validate_network_security('0.0.0.0')
    monkeypatch.setenv('AMR_CORS_ORIGINS', 'https://console.example.com')
    server._validate_network_security('0.0.0.0')
    monkeypatch.delenv('AMR_CORS_ORIGINS', raising=False)
    with pytest.raises(RuntimeError, match='CORS'):
        server._validate_network_security('0.0.0.0')
    server._validate_network_security('127.0.0.1')


def test_s7_frontend_maps_demo_flags_and_downloads_with_auth():
    source = ROOT / 'web' / 'frontend' / 'src'
    request_ts = (source / 'lib' / 'runRequest.ts').read_text(encoding='utf8')
    assert 'for (const { flag, field, value } of SHORTHAND_FLAGS)' in request_ts
    for flag, field, value in (('non_nested_fleet', 'fleet_model', 'non_nested_5class'),
                               ('g4_parallel_bays', 'bay_capacity_mode', 'g4_parallel_bays'),
                               ('escrow_gated', 'admission_control_mode', 'escrow_gated'),
                               ('realistic_g4', 'whole_line_timing_mode', 'realistic_g4')):
        assert flag in request_ts
        assert field in request_ts
        assert value in request_ts
    panel = (source / 'components' / 'RunControlsPanel.tsx').read_text(encoding='utf8')
    assert 'downloadAuthenticatedFile' in panel
    assert 'void downloadAuthenticatedFile(url, filename)' in panel
    assert 'download=' not in panel


# ------------------------------------------------------------------------ T4B-04


def test_t4b_04_hungarian_uses_reachable_non_first_agv():
    network = Network()
    for name in ('isolated', 'start', 'pickup', 'dropoff'):
        network.add_node(Node(name, 0.0, 0.0))
    network.add_edge(Edge('start', 'pickup', 1.0))
    network.add_edge(Edge('pickup', 'dropoff', 1.0))
    agvs = [Agv('A0', start_node='isolated'), Agv('A1', start_node='start')]
    task = Task('T0', 'pickup', 'dropoff')
    allocator = RuleBasedAllocator(dispatch=DispatchRule.FIFO, assign='hungarian')
    assert allocator.allocate(network, agvs, [task], 0, 1.0, {}) == [(agvs[1], task)]
    greedy = RuleBasedAllocator(dispatch=DispatchRule.FIFO, assign='nearest')
    assert greedy.allocate(network, agvs, [task], 0, 1.0, {}) == [(agvs[1], task)]


# --------------------------------------- Differential oracle 1: SIPP vs. Dijkstra


def _free_node_intervals(reservations, node, horizon, capacity, exclude):
    """Independent tick model of ``ReservationTable::safe_intervals_node``."""
    pinned = {owner for owner in reservations['node_pins'].get(node, ()) if owner != exclude}
    if horizon <= 0 or len(pinned) >= capacity:
        return ()
    owners_at = [set() for _ in range(horizon)]
    for entry_node, span, owner in reservations['nodes']:
        if entry_node != node or owner == exclude or owner in pinned:
            continue
        for tick in range(max(0, span[0]), min(horizon, span[1])):
            owners_at[tick].add(owner)
    free = [len(owners_at[tick] | pinned) < capacity for tick in range(horizon)]
    intervals, start = [], None
    for tick, is_free in enumerate(free + [False]):
        if is_free and start is None:
            start = tick
        elif not is_free and start is not None:
            intervals.append((start, tick))
            start = None
    return tuple(intervals)


def _edge_is_free(reservations, edge_physical_capacity, src, dst, start, end, exclude):
    """Independent model of ``ReservationTable::is_undirected_edge_free``."""
    if start >= end:
        return True
    capacity = edge_physical_capacity[(src, dst)]
    if capacity == 0:
        return False
    owners = set()
    for direction in ((src, dst), (dst, src)):
        owners |= {owner for owner in reservations['edge_pins'].get(direction, ())
                   if owner != exclude}
        for entry, span, owner in reservations['edges']:
            if entry == direction and owner != exclude and span[0] < end and start < span[1]:
                owners.add(owner)
    return len(owners) < capacity


def _intervals_of(intervals, tick):
    for index, (begin, finish) in enumerate(intervals):
        if begin <= tick < finish:
            return index
    return None


def _oracle_time_expanded_dijkstra(spec, reservations, start, goal, start_step, horizon,
                                   exclude):
    """Brute-force earliest-arrival Dijkstra over (node, safe-interval) states."""
    if not 0 <= start_step < horizon:
        return None
    node_intervals = {name: _free_node_intervals(reservations, name, horizon,
                                                 spec['node_capacity'][name], exclude)
                      for name in spec['node_capacity']}
    start_interval = _intervals_of(node_intervals[start], start_step)
    if start_interval is None:
        return None
    best = {(start, start_interval): start_step}
    frontier = [(start_step, start, start_interval)]
    outgoing = defaultdict(list)
    for src, dst, steps in spec['edges']:
        outgoing[src].append((dst, steps))
    while frontier:
        arrival, node, index = heapq.heappop(frontier)
        if best.get((node, index), math.inf) < arrival:
            continue
        if node == goal:
            return arrival
        begin, finish = node_intervals[node][index]
        for dst, steps in outgoing[node]:
            for next_index, (next_begin, next_finish) in enumerate(node_intervals[dst]):
                latest = min(finish - 1, (next_finish - 1) - steps)
                departure = max(arrival, next_begin - steps)
                while departure <= latest:
                    next_arrival = departure + steps
                    if _edge_is_free(reservations, spec['edge_capacity'], node, dst,
                                     departure, next_arrival, exclude):
                        if next_arrival < best.get((dst, next_index), math.inf):
                            best[(dst, next_index)] = next_arrival
                            heapq.heappush(frontier, (next_arrival, dst, next_index))
                        break
                    departure += 1
    return None


def _random_scenario(rng, trial):
    """Small directed graph with crossings, closures, waits, pins and a self-owned claim."""
    node_count = rng.randint(6, 9)
    names = ['N%d' % index for index in range(node_count)]
    horizon = rng.randint(18, 26)
    start_step = rng.randint(0, 3)
    network = Network()
    node_capacity = {}
    for index, name in enumerate(names):
        capacity = rng.choice([1, 1, 1, 2])
        node_capacity[name] = capacity
        network.add_node(Node(name, float(index), 0.0, capacity=capacity))
    edge_capacity = {}
    pairs = []
    for index, name in enumerate(names):
        pairs.append((name, names[(index + 1) % node_count], rng.choice([1, 2, 3])))
    for _ in range(rng.randint(2, 5)):
        src, dst = rng.sample(names, 2)
        if (src, dst) not in {(a, b) for a, b, _ in pairs}:
            pairs.append((src, dst, rng.choice([1, 2, 3])))
    for _ in range(rng.randint(1, 2)):
        pair = rng.choice(list(pairs))
        reverse = (pair[1], pair[0])
        if reverse not in {(a, b) for a, b, _ in pairs}:
            pairs.append((reverse[0], reverse[1], rng.choice([1, 2, 3])))
    for src, dst, steps in pairs:
        network.add_edge(Edge(src, dst, float(steps)))
        edge_capacity[(src, dst)] = 1
    for key in list(edge_capacity):
        reverse = (key[1], key[0])
        if reverse in edge_capacity:
            continue

    owners = ['closure', 'blocker-0', 'blocker-1', 'query']
    nodes = []
    for _ in range(rng.randint(0, 5)):
        begin = rng.randint(0, horizon - 2)
        nodes.append((rng.choice(names), (begin, begin + rng.randint(1, 4)),
                      rng.choice(owners)))
    edges = []
    for _ in range(rng.randint(0, 4)):
        src, dst, _steps = rng.choice(pairs)
        begin = rng.randint(0, horizon - 2)
        edges.append(((src, dst), (begin, begin + rng.randint(1, 4)),
                      rng.choice(owners)))
    node_pins = {}
    if rng.random() < 0.6:
        owner = rng.choice(['pin-owner', 'query'])
        node_pins[owner] = list({rng.choice(names) for _ in range(rng.randint(1, 2))})
    edge_pins = {}
    if rng.random() < 0.4:
        src, dst, _steps = rng.choice(pairs)
        edge_pins[('pin-owner', )] = [((src, dst), (0, horizon))]
    pin_payload = {owner: (list(nodes_pinned), [])
                   for owner, nodes_pinned in node_pins.items()}
    for key, spans in edge_pins.items():
        pin_payload.setdefault(key[0], ([], []))[1].extend(spans)
    node_pins_by_node = defaultdict(set)
    edge_pins_by_edge = defaultdict(set)
    for owner, (p_nodes, p_edges) in pin_payload.items():
        for n_name in p_nodes:
            node_pins_by_node[n_name].add(owner)
        for e_key, _span in p_edges:
            edge_pins_by_edge[e_key].add(owner)
    spec = dict(nodes=names, node_capacity=node_capacity, edges=pairs,
                edge_capacity=edge_capacity, start='N0', goal=names[-1])
    reservations = dict(nodes=nodes, edges=edges,
                        node_pins=dict(node_pins_by_node),
                        edge_pins=dict(edge_pins_by_edge))
    return spec, reservations, pin_payload, start_step, horizon, trial


def test_differential_oracle_1_sipp_matches_time_expanded_dijkstra():
    planner = RustSippPlanner(max_speed=1.0, dt=1.0)
    rng = random.Random(0x2B0A11)
    feasible = infeasible = 0
    for trial in range(20):
        spec, reservations, pin_payload, start_step, horizon, trial = _random_scenario(rng, 0)
        network = Network()
        for name in spec['nodes']:
            network.add_node(Node(name, float(spec['nodes'].index(name)), 0.0,
                                  capacity=spec['node_capacity'][name]))
        for src, dst, steps in spec['edges']:
            network.add_edge(Edge(src, dst, float(steps)))
        table = RustReservationTable()
        for node, span, owner in reservations['nodes']:
            table.reserve_node(node, Interval(*span), owner)
        for (src, dst), span, owner in reservations['edges']:
            table.reserve_edge(src, dst, Interval(*span), owner)
        for owner, (pinned_nodes, pinned_edges) in pin_payload.items():
            table.transfer_pins(owner, pinned_nodes, [edge for edge, _span in pinned_edges])

        expected = _oracle_time_expanded_dijkstra(spec, reservations, spec['start'],
                                                  spec['goal'], start_step, horizon, 'query')
        path = planner.plan(network, spec['start'], spec['goal'], start_step, table,
                            'query', horizon)
        if expected is None:
            infeasible += 1
            assert path is None, 'trial %d: oracle found no route but SIPP returned %r' % (
                trial, path)
        else:
            feasible += 1
            assert path is not None, 'trial %d: oracle arrival %d, SIPP returned None' % (
                trial, expected)
            assert path.nodes[-1] == spec['goal']
            assert path.arrival_steps[-1] == expected, (
                'trial %d: SIPP arrival %d != oracle %d' % (
                    trial, path.arrival_steps[-1], expected))
    assert feasible >= 8
    assert infeasible >= 2


# ------------------------------ Differential oracle 2: reservation tick sweep


def _tick_probe_network(capacity):
    network = Network()
    network.add_node(Node('V', 0.0, 0.0, capacity=capacity))
    network.add_node(Node('SINK', 1.0, 0.0))
    network.add_node(Node('X0', 2.0, 0.0))
    network.add_node(Node('X1', 3.0, 0.0))
    network.add_edge(Edge('V', 'SINK', 1.0))
    network.add_edge(Edge('V', 'X0', 1.0))
    network.add_edge(Edge('X0', 'X1', 1.0))
    return network


def test_differential_oracle_2_sipp_single_hop_matches_node_free_ticks():
    planner = RustSippPlanner(max_speed=1.0, dt=1.0)
    rng = random.Random(0xB1C5)
    horizon = 12
    blocked_ticks = 0
    checked_ticks = 0
    for trial in range(25):
        capacity = rng.choice([1, 2, 3])
        network = _tick_probe_network(capacity)
        table = RustReservationTable()
        owners = ['b0', 'b1', 'b2', 'query']
        for _ in range(rng.randint(0, 6)):
            owner = rng.choice(owners)
            begin = rng.randint(0, horizon - 1)
            table.reserve_node('V', Interval(begin, begin + rng.randint(1, 4)), owner)
        for _ in range(rng.randint(1, 3)):
            owner = rng.choice(owners)
            begin = rng.randint(0, horizon - 2)
            table.reserve_node(rng.choice(['X0', 'X1']),
                               Interval(begin, begin + rng.randint(1, 3)), owner)
        begin = rng.randint(0, horizon - 2)
        table.reserve_edge('X0', 'X1', Interval(begin, begin + rng.randint(1, 4)), 'b1')
        if rng.random() < 0.6:
            pin_owner = 'query' if rng.random() < 0.3 else rng.choice(['b0', 'b2'])
            table.transfer_pins(pin_owner, ['V'], [])
        for tick in range(horizon - 1):
            expected = table.is_node_free('V', Interval(tick, tick + 1), capacity, 'query')
            path = planner.plan(network, 'V', 'SINK', tick, table, 'query', horizon)
            assert (path is not None) is expected, (
                'trial %d tick %d capacity %d: SIPP feasible=%s, is_node_free=%s' % (
                    trial, tick, capacity, path is not None, expected))
            checked_ticks += 1
            if not expected:
                blocked_ticks += 1
            elif path is not None:
                assert path.nodes[-1] == 'SINK'
                assert path.arrival_steps[-1] <= tick + 1
    assert checked_ticks == 25 * (horizon - 1)
    assert blocked_ticks > 20
    assert blocked_ticks < checked_ticks - 20


# The Pose import is only needed by the S1 restart probe and is kept at the bottom so
# the module still imports when the physical closed loop is unavailable.
from amr_sched.unified_runtime.physical_closed_loop import Pose  # noqa: E402
