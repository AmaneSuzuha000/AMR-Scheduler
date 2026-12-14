"""Wave 1B regressions for native reservations, SIPP, and docking controls."""

from __future__ import annotations

import ctypes as ct
import gc
import math
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.network import Edge, Network, Node
from amr_sched.planners.rust_sipp_planner import RustSippPlanner
from amr_sched.planners.rust_spacetime_astar import RustSlotField, RustSpaceTimeAStarPlanner
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rust_reservation import RustReservationTable, RustReservationTransaction

ROOT = Path(__file__).resolve().parents[1]


def _network():
    network = Network()
    for index, name in enumerate(('S', 'U', 'V', 'G')):
        network.add_node(Node(name, float(index), 0.0))
    for source, target, length in (('S', 'V', 1.0), ('S', 'U', 2.0),
                                    ('U', 'V', 2.0), ('V', 'G', 1.0)):
        network.add_edge(Edge(source, target, length))
    return network


def test_transaction_clone_subprocess_destruction_and_handle_kind():
    script = '''
import gc
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable, RustReservationTransaction, _LIB

table = RustReservationTable()
tx = RustReservationTransaction('owner')
tx.stage_node('S', Interval(1, 2))
tx.stage_edge('S', 'G', Interval(2, 4))
clone = tx.clone_fast()
assert clone._ptr != tx._ptr
assert clone.staged_count == tx.staged_count == 2
assert clone.commit(table)
assert not table.is_node_free('S', Interval(1, 2), 1)
assert tx.staged_count == 2
assert not _LIB.reservation_transaction_clone(table._ptr)
assert not _LIB.reservation_table_clone(tx._ptr)
assert not _LIB.reservation_transaction_clone(None)
_LIB.reservation_table_destroy(tx._ptr)
_LIB.transaction_destroy(table._ptr)
assert tx.staged_count == 2
assert table.total_reservations() == 2
del clone, tx, table
gc.collect()
'''
    result = subprocess.run([sys.executable, '-B', '-c', script], cwd=ROOT,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ''


def test_concurrent_table_transaction_and_slot_field():
    network = _network()
    table = RustReservationTable()
    planner = RustSpaceTimeAStarPlanner(use_sipp=True)
    field = planner.create_slot_field(network, max_track_horizon=500)
    assert isinstance(field, RustSlotField)
    tx = RustReservationTransaction('shared')
    tx.stage_node('shared-node', Interval(0, 2))

    def worker(index):
        for step in range(30):
            owner = f'worker-{index}-{step}'
            node = f'isolated-{index}'
            table.reserve_node(node, Interval(step * 3, step * 3 + 1), owner)
            staged = table.begin_transaction(owner)
            staged.stage_node(node, Interval(step * 3 + 1, step * 3 + 2))
            assert staged.staged_count == 1
            assert staged.commit(table)
            assert tx.staged_count == 1
            if index == 0:
                tx.commit(table)
            field.add_agv_path(owner, [('S', 0), ('V', 1), ('G', 2)])
            assert math.isfinite(field.phi('V', 1))
            assert math.isfinite(field.slot_Phi('V', 1))
            clone = field.clone()
            assert clone.restore_from(field)
            path, _ = planner.plan_leg(network, 'S', 'G', 5, table, field,
                                       owner, 30, gamma=0.0)
            assert path is not None and path.nodes[-1] == 'G'
            field.remove_agv(owner)
            table.release_all(owner)
            del clone, staged

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(worker, index) for index in range(8)]
        for future in futures:
            future.result(timeout=30)
    assert tx.staged_count == 1
    assert table.total_reservations() == 1
    gc.collect()


def test_sipp_preserves_early_expensive_feasible_arrival():
    network = _network()
    table = RustReservationTable()
    table.reserve_edge('V', 'G', Interval(2, 20), 'closure')
    planner = RustSpaceTimeAStarPlanner(use_sipp=True)
    # S->V arrives at 1 with cost 80. S->U->V arrives at 4 with cost 4.
    planner._get_or_build_graph(network, time_aware=True)
    from amr_sched.planners.rust_spacetime_astar import _PLANNER_LIB
    assert _PLANNER_LIB.planner_graph_set_traffic_batch(
        planner._cached_graph_ptr, b'S\tV\t632\n') == 1
    path, _ = planner.plan_leg(network, 'S', 'G', 0, table, None, 'query', 10,
                               alpha=1.0, gamma=0.0)
    assert path is not None
    assert path.nodes == ['V', 'G']
    assert path.arrival_steps == [1, 2]


@pytest.mark.parametrize('weight', [-1.0, float('nan'), float('inf')])
@pytest.mark.parametrize('parameter', ['alpha', 'gamma'])
def test_sipp_rejects_invalid_weights(weight, parameter):
    planner = RustSpaceTimeAStarPlanner(use_sipp=True)
    path, _ = planner.plan_leg(_network(), 'S', 'G', 0, RustReservationTable(),
                               None, 'query', 30, **{parameter: weight})
    assert path is None


def test_sipp_rejects_oversized_parking_and_bounds_inner_scan():
    planner = RustSpaceTimeAStarPlanner(use_sipp=True, max_expansions=100)
    network, table = _network(), RustReservationTable()
    path, _ = planner.plan_leg(network, 'S', 'G', 0, table, None, 'query', 30,
                               goal_park_until=2**32)
    assert path is None
    table.reserve_edge('V', 'G', Interval(0, 2**32 - 1), 'closure')
    path, _ = planner.plan_leg(network, 'S', 'G', 0, table, None, 'query', 2**32 - 1,
                               max_expansions_override=40, gamma=0.0)
    assert path is None
    assert planner.last_expansions <= 40


@pytest.mark.parametrize('planner_type', [RustSippPlanner,
                                         lambda: RustSpaceTimeAStarPlanner(use_sipp=True)])
def test_graph_cache_detects_mutation(planner_type):
    network = _network()
    planner, table = planner_type(), RustReservationTable()
    assert planner.plan(network, 'S', 'G', 0, table, 'query', 30).arrival_steps[-1] == 2
    network.add_node(Node('H', 4.0, 0.0))
    network.add_edge(Edge('G', 'H', 3.0))
    path = planner.plan(network, 'S', 'H', 0, table, 'query', 30)
    assert path.nodes[-1] == 'H' and path.arrival_steps[-1] == 5


def test_python_planner_keeps_intermediate_wait_arrival():
    network = Network()
    for index, name in enumerate(('S', 'V', 'G')):
        network.add_node(Node(name, float(index), 0.0))
    network.add_edge(Edge('S', 'V', 1.0))
    network.add_edge(Edge('V', 'G', 1.0))
    table = ReservationTable()
    table.reserve_edge('V', 'G', Interval(1, 5), 'closure')
    path = SpaceTimeAStarPlanner().plan(network, 'S', 'G', 0, table, 'query', 20)
    assert path.nodes == ['V', 'G']
    assert path.arrival_steps == [1, 6]
    assert path.wait_steps == 4


@pytest.mark.parametrize('target', [(float('nan'), 0.0, 0.0), (0.0, 0.0, float('inf'))])
def test_dock_nonfinite_target_stops(target):
    decision, state = AdaptiveServoDock().step_kinematics(
        pose_xyz=(0.0, 0.0, 0.0), target_xyz=target)
    assert decision.velocity_mps == decision.omega_rad_s == 0.0
    assert state['velocity_xyz'] == (0.0, 0.0, 0.0)
    assert decision.status != 'observed_complete'


def test_dock_opposite_yaw_requires_alignment():
    decision, _ = AdaptiveServoDock().step_kinematics(
        pose_xyz=(0.0, 0.0, 0.0), target_xyz=(0.0, 0.0, 0.0),
        yaw_rad=0.0, target_yaw_rad=math.pi)
    assert decision.status != 'observed_complete'
    assert decision.velocity_mps == 0.0
    assert abs(decision.omega_rad_s) > 0.0


@pytest.mark.parametrize('table_type', [ReservationTable, RustReservationTable])
def test_utilization_and_duplicate_owner_capacity(table_type):
    table = table_type()
    table.reserve_node('V', Interval(0, 3), 'owner')
    table.reserve_node('V', Interval(1, 4), 'owner')
    table.reserve_edge('S', 'V', Interval(2, 6), 'owner')
    table.transfer_pins('owner', ['V'])
    assert table.is_node_free('V', Interval(1, 2), 2)
    assert not table.is_node_free('V', Interval(1, 2), 1)
    assert table.utilization(10, 2, 1) == pytest.approx(10 / 30)


def test_batch_ffi_rejects_invalid_buffers():
    from amr_sched.planners.rust_spacetime_astar import _PLANNER_LIB as lib

    planner, table, network = RustSpaceTimeAStarPlanner(use_sipp=True), RustReservationTable(), _network()
    graph = planner._get_or_build_graph(network)
    query_count, stride = 4, 8
    starts = (ct.c_uint16 * query_count)(*[planner._idx_map['S']] * query_count)
    goals = (ct.c_uint16 * query_count)(*[planner._idx_map['G']] * query_count)
    times = (ct.c_uint32 * query_count)()
    horizons = (ct.c_uint32 * query_count)(*[30] * query_count)
    owners = (ct.c_char_p * query_count)(*[b'query'] * query_count)
    nodes = (ct.c_uint16 * (query_count * stride))()
    arrivals = (ct.c_uint32 * (query_count * stride))()
    lengths = (ct.c_int32 * query_count)(*[-99] * query_count)
    waits = (ct.c_uint32 * query_count)()
    expansions = (ct.c_size_t * query_count)()
    prefix = (planner._planner, graph, table._ptr)
    inputs = (query_count, starts, goals, times, horizons, owners)

    def call(extended, *, count=query_count, width=stride, node_buffer=nodes,
             arrival_buffer=arrivals, length_buffer=lengths, wait_buffer=waits):
        args = (count, *inputs[1:])
        outputs = (width, node_buffer, arrival_buffer, length_buffer, wait_buffer)
        if extended:
            return lib.planner_batch_plan_sipp_indexed_ex(
                *prefix, None, *args, 1.0, 0.0, 0, *outputs, expansions)
        return lib.planner_batch_plan_sipp_indexed(*prefix, *args, *outputs)

    for extended in (False, True):
        assert call(extended, width=0, node_buffer=None, arrival_buffer=None) == 0
        assert call(extended, node_buffer=None) == 0
        assert call(extended, arrival_buffer=ct.cast(nodes, ct.POINTER(ct.c_uint32))) == 0
        assert call(extended, wait_buffer=ct.cast(lengths, ct.POINTER(ct.c_uint32))) == 0
        misaligned = ct.cast(ct.byref(arrivals, 1), ct.POINTER(ct.c_uint32))
        assert call(extended, arrival_buffer=misaligned) == 0
        assert call(extended, count=ct.c_size_t(-1).value) == 0
        assert call(extended, width=ct.c_size_t(-1).value) == 0
        assert list(lengths) == [-99] * query_count
        assert call(extended) == query_count
        assert list(lengths) == [2] * query_count
        for index in range(query_count):
            lengths[index] = -99


def test_native_initialization_preserves_exception_cause(monkeypatch):
    from amr_sched.unified_runtime import _adaptive_traffic_native as native

    original = OSError('native dependency could not be loaded')

    def fail_load(_path):
        raise original

    monkeypatch.setattr(native.C, 'CDLL', fail_load)
    monkeypatch.setattr(native.Path, 'is_file', lambda _path: True)
    with pytest.raises(RuntimeError, match='Native adaptive traffic initialization failed') as caught:
        native.library.__wrapped__()
    assert caught.value.__cause__ is original


def test_interval_union_discards_reversed_and_empty_rows():
    from amr_sched.unified_runtime._adaptive_traffic_native import _union

    rows = [(5, 2), (3, 3), (-4, 1), (1, 2), (8, 12)]
    assert _union(rows, 0, 10) == [(0, 2), (8, 10)]
    assert _union(rows, 4, 4) == []
    assert _union(rows, 5, 1) == []


def test_safe_intervals_match_point_queries_through_python_sipp():
    for capacity in range(1, 4):
        network = Network()
        network.add_node(Node('S', 0.0, 0.0))
        network.add_node(Node('V', 1.0, 0.0, capacity=capacity))
        network.add_node(Node('G', 2.0, 0.0))
        network.add_edge(Edge('S', 'V', 1.0))
        network.add_edge(Edge('V', 'G', 1.0))
        table = RustReservationTable()
        table.transfer_pins('pinned', ['V'])
        table.reserve_node('V', Interval(2, 7), 'pinned')
        table.reserve_node('V', Interval(3, 8), 'finite')
        table.reserve_node('V', Interval(4, 9), 'finite')
        planner = RustSippPlanner()
        for owner in ('pinned', 'finite', 'query'):
            for time in range(1, 12):
                path = planner.plan(network, 'S', 'G', time - 1, table, owner, time + 2)
                assert (path is not None) == table.is_node_free(
                    'V', Interval(time, time + 1), capacity, owner)


@pytest.mark.parametrize('module_name,planner_type', [
    ('amr_sched.planners.rust_sipp_planner', RustSippPlanner),
    ('amr_sched.planners.rust_spacetime_astar',
     lambda: RustSpaceTimeAStarPlanner(use_sipp=True)),
])
def test_graph_cache_retries_failed_rebuild(monkeypatch, module_name, planner_type):
    import importlib

    module = importlib.import_module(module_name)
    planner, network, table = planner_type(), _network(), RustReservationTable()
    assert planner.plan(network, 'S', 'G', 0, table, 'query', 30) is not None
    previous = planner._cached_graph_ptr
    network.add_node(Node('H', 4.0, 0.0))
    network.add_edge(Edge('G', 'H', 1.0))

    def fail_build(*_args, **_kwargs):
        raise ValueError('graph construction failed')

    with monkeypatch.context() as context:
        context.setattr(module, 'build_indexed_rust_graph', fail_build)
        with pytest.raises(ValueError, match='graph construction failed'):
            planner.plan(network, 'S', 'H', 0, table, 'query', 30)
        assert planner._cached_graph_ptr == previous
    assert planner.plan(network, 'S', 'H', 0, table, 'query', 30).nodes[-1] == 'H'
