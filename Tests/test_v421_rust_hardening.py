"""Wave 2A Rust FFI hardening regressions: magic tags, overflow, poisoning, LOS."""
from __future__ import annotations

import ctypes as ct
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "crates" / "target" / "release"


def _lib_name(stem):
    if sys.platform == "win32":
        return stem + ".dll"
    if sys.platform == "darwin":
        return "lib" + stem + ".dylib"
    return "lib" + stem + ".so"


class CStepSummary(ct.Structure):
    _fields_ = [
        ("wall_collisions", ct.c_uint32),
        ("peer_collisions", ct.c_uint32),
        ("intruder_collisions", ct.c_uint32),
        ("min_clear_m", ct.c_double),
        ("wait_steps", ct.c_uint32),
        ("active_steps", ct.c_uint32),
    ]


V, U, I, D, N, B, S, H, L = (
    ct.c_void_p, ct.c_uint32, ct.c_int32, ct.c_double,
    ct.c_size_t, ct.c_uint8, ct.c_char_p, ct.c_uint16, ct.c_int64,
)


@pytest.fixture(scope="module")
def adaptive():
    path = RELEASE / _lib_name("adaptive_traffic_core")
    if not path.is_file():
        pytest.skip("build the release Rust workspace first: " + str(path))
    lib = ct.CDLL(str(path))
    lib.atc_ctx_create.argtypes = []
    lib.atc_ctx_create.restype = V
    lib.atc_ctx_destroy.argtypes = [V]
    lib.atc_ctx_destroy.restype = None
    lib.atc_ctx_is_poisoned.argtypes = [V]
    lib.atc_ctx_is_poisoned.restype = I
    lib.atc_ctx_recover_reset.argtypes = [V]
    lib.atc_ctx_recover_reset.restype = I
    lib.atc_ctx_add_node.argtypes = [V, S, N, D, D]
    lib.atc_ctx_add_node.restype = H
    lib.atc_ctx_add_edge.argtypes = [V, S, S, U, D, N, N]
    lib.atc_ctx_add_edge.restype = ct.c_bool
    lib.atc_ctx_set_dt.argtypes = [V, D]
    lib.atc_ctx_set_dt.restype = None
    lib.atc_ctx_init_field.argtypes = [V, U, U, D, D, U, U, U, I, I]
    lib.atc_ctx_init_field.restype = None
    lib.atc_ctx_exec_decay.argtypes = [V, D]
    lib.atc_ctx_exec_decay.restype = None
    lib.atc_ctx_exec_add.argtypes = [V, H, I, D, I]
    lib.atc_ctx_exec_add.restype = None
    lib.atc_ctx_plan.argtypes = [
        V, I, H, H, U, S, U, D, D, D, D, B, B, N, N, D, U, L, N, B, B, B,
        ct.c_uint64, ct.POINTER(H), ct.POINTER(U), N, ct.POINTER(U), ct.POINTER(N),
    ]
    lib.atc_ctx_plan.restype = I
    lib.atc_world_create.argtypes = [B, *([D] * 5), ct.POINTER(D), N, ct.POINTER(D), N]
    lib.atc_world_create.restype = V
    lib.atc_world_destroy.argtypes = [V]
    lib.atc_world_destroy.restype = None
    lib.atc_world_wall_clearance.argtypes = [V, D, D, D, D, D, B]
    lib.atc_world_wall_clearance.restype = D
    lib.atc_world_has_los.argtypes = [V, D, D, D, D]
    lib.atc_world_has_los.restype = B
    lib.atc_step_batch.argtypes = [V, V, N, V, N, D, D, B, D, D, D, D, D, N, V]
    lib.atc_step_batch.restype = ct.c_bool
    return lib


@pytest.fixture(scope="module")
def reservation():
    from amr_sched.rust_reservation import _LIB_PATH, is_rust_core_available

    assert is_rust_core_available() and _LIB_PATH
    lib = ct.CDLL(str(_LIB_PATH))
    lib.reservation_table_create.restype = V
    lib.reservation_table_destroy.argtypes = [V]
    lib.reservation_table_destroy.restype = None
    lib.reservation_table_total_reservations.argtypes = [V]
    lib.reservation_table_total_reservations.restype = N
    lib.reservation_table_reserve_node.argtypes = [V, S, L, L, S]
    lib.reservation_table_reserve_node.restype = ct.c_bool
    lib.ledger_create.restype = V
    lib.ledger_destroy.argtypes = [V]
    lib.ledger_destroy.restype = None
    lib.ledger_commit_hop.argtypes = [V, S, S, S, L, L]
    lib.ledger_commit_hop.restype = ct.c_bool
    lib.ledger_has_active_commitment.argtypes = [V, S]
    lib.ledger_has_active_commitment.restype = ct.c_bool
    lib.ledger_active_count.argtypes = [V]
    lib.ledger_active_count.restype = N
    return lib


def _ctx_graph(lib):
    ctx = lib.atc_ctx_create()
    assert ctx
    assert lib.atc_ctx_add_node(ctx, b"A", 1, 0.0, 0.0) == 0
    assert lib.atc_ctx_add_node(ctx, b"B", 1, 1.0, 0.0) == 1
    assert lib.atc_ctx_add_edge(ctx, b"A", b"B", 1, 1.0, 1, 1)
    return ctx


def _plan(lib, ctx, *, mode=0, horizon=64, goal_park_until=-1):
    nodes = (H * 64)()
    arrivals = (U * 64)()
    waits = U()
    expansions = N()
    return lib.atc_ctx_plan(
        ctx, mode, 0, 1, 0, b"proposal", horizon, 1.0, 0.5, 0.01, 0.01, 1, 1,
        3, 8, 1.0, 0, goal_park_until, 1200, 1, 1, 1, 0,
        nodes, arrivals, len(nodes), ct.byref(waits), ct.byref(expansions),
    )


def test_plan_rejects_out_of_range_horizon_without_poisoning(adaptive):
    for mode in (0, 2):
        ctx = _ctx_graph(adaptive)
        try:
            for horizon in ((1 << 31), 0xFFFFFFFF):
                assert _plan(adaptive, ctx, mode=mode, horizon=horizon) == -1
                assert adaptive.atc_ctx_is_poisoned(ctx) == 0
        finally:
            adaptive.atc_ctx_destroy(ctx)


def test_step_batch_rejects_invalid_substeps(adaptive):
    world = adaptive.atc_world_create(1, -10.0, -10.0, 10.0, 10.0, 1.0, None, 0, None, 0)
    assert world
    try:
        for substeps in (0, 65):
            out = CStepSummary()
            ok = adaptive.atc_step_batch(
                world, None, 0, None, 0, 0.3, 0.0, 0, 0.1,
                1.0, 1.0, 1.0, 1.0, substeps, ct.byref(out),
            )
            assert ok is False
        out = CStepSummary()
        ok = adaptive.atc_step_batch(
            world, None, 0, None, 0, 0.3, 0.0, 0, 0.1,
            1.0, 1.0, 1.0, 1.0, 1, ct.byref(out),
        )
        assert ok is True
    finally:
        adaptive.atc_world_destroy(world)


def test_exec_density_rejects_non_finite_and_clamps_horizon(adaptive):
    ctx = _ctx_graph(adaptive)
    try:
        adaptive.atc_ctx_init_field(ctx, 1, 1, 1.0, 1.0, 1, 2, 3, 64, 0)
        adaptive.atc_ctx_exec_decay(ctx, float("nan"))
        adaptive.atc_ctx_exec_decay(ctx, float("inf"))
        adaptive.atc_ctx_exec_decay(ctx, 1.5)
        adaptive.atc_ctx_exec_decay(ctx, -0.1)
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
        adaptive.atc_ctx_exec_add(ctx, 0, 0, float("nan"), 1_000_000)
        adaptive.atc_ctx_exec_add(ctx, 0, 0, float("inf"), 1_000_000)
        adaptive.atc_ctx_exec_add(ctx, 0, 0, -1.0, 1_000_000)
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
        start = time.monotonic()
        adaptive.atc_ctx_exec_add(ctx, 0, 0, 1.0, 1_000_000)
        assert time.monotonic() - start < 1.0
        adaptive.atc_ctx_exec_decay(ctx, 0.5)
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
    finally:
        adaptive.atc_ctx_destroy(ctx)


def test_plan_rejects_out_of_range_goal_park_until(adaptive):
    ctx = _ctx_graph(adaptive)
    try:
        assert _plan(adaptive, ctx, goal_park_until=(1 << 33)) == -1
        assert _plan(adaptive, ctx, goal_park_until=(1 << 32)) == -1
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
        assert _plan(adaptive, ctx, goal_park_until=-1) >= 1
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
    finally:
        adaptive.atc_ctx_destroy(ctx)


def test_wrong_type_handles_are_ignored_by_magic_validation(adaptive, reservation):
    table = reservation.reservation_table_create()
    ledger = reservation.ledger_create()
    assert table and ledger
    try:
        reservation.ledger_destroy(table)
        assert reservation.reservation_table_total_reservations(table) == 0
        assert reservation.reservation_table_reserve_node(table, b"A", 0, 5, b"agv")
        assert reservation.reservation_table_total_reservations(table) == 1
        reservation.reservation_table_destroy(ledger)
        assert reservation.ledger_active_count(ledger) == 0
        assert reservation.ledger_commit_hop(ledger, b"agv", b"A", b"B", 0, 5)
        assert reservation.ledger_active_count(ledger) == 1
        assert reservation.ledger_has_active_commitment(ledger, b"agv")
        assert not reservation.ledger_has_active_commitment(table, b"agv")
        assert reservation.ledger_active_count(table) == 0
    finally:
        reservation.reservation_table_destroy(table)
        reservation.ledger_destroy(ledger)

    world = adaptive.atc_world_create(1, -10.0, -10.0, 10.0, 10.0, 1.0, None, 0, None, 0)
    ctx = adaptive.atc_ctx_create()
    assert world and ctx
    try:
        adaptive.atc_ctx_destroy(world)
        assert adaptive.atc_world_wall_clearance(world, 0.0, 0.0, 0.0, 0.3, 0.0, 0) == pytest.approx(9.7)
        assert adaptive.atc_world_has_los(world, 0.0, 0.0, 5.0, 5.0) == 1
        adaptive.atc_world_destroy(ctx)
        assert adaptive.atc_ctx_is_poisoned(ctx) == 0
        assert adaptive.atc_ctx_add_node(ctx, b"A", 1, 0.0, 0.0) == 0
        assert adaptive.atc_ctx_add_node(ctx, b"B", 1, 1.0, 0.0) == 1
        assert adaptive.atc_ctx_add_edge(ctx, b"A", b"B", 1, 1.0, 1, 1)
        assert _plan(adaptive, ctx) >= 1
    finally:
        adaptive.atc_world_destroy(world)
        adaptive.atc_ctx_destroy(ctx)


class _StubCalendar:
    closures = {}
    epoch = 0


class _StubFinal:
    resource = "node:G"
    seconds = 5


class _PoisonedPlanDll:
    def atc_ctx_res_clear(self, ctx):
        pass

    def atc_ctx_init_field(self, *args):
        pass

    def atc_ctx_plan(self, *args):
        return -1

    def atc_ctx_is_poisoned(self, ctx):
        return 1

    def atc_ctx_destroy(self, ctx):
        pass


def test_native_wrapper_reports_poisoned_context():
    from amr_sched.unified_runtime._adaptive_traffic_native import NativeCandidate, library

    dll = library()
    assert dll is not None
    assert hasattr(dll, "atc_ctx_is_poisoned")
    assert hasattr(dll, "atc_ctx_recover_reset")

    real_ctx = dll.atc_ctx_create()
    assert real_ctx
    probe = NativeCandidate.__new__(NativeCandidate)
    probe._lock = threading.RLock()
    probe.dll = dll
    probe.ctx = real_ctx
    assert probe.is_poisoned() is False
    dll.atc_ctx_destroy(real_ctx)
    probe.ctx = None
    assert probe.is_poisoned() is True

    candidate = NativeCandidate.__new__(NativeCandidate)
    candidate._lock = threading.RLock()
    candidate.dll = _PoisonedPlanDll()
    candidate.ctx = 1
    calendar = _StubCalendar()
    candidate.ids = {"S": 0, "G": 1}
    candidate.arcs = {}
    candidate.projection = {
        "epoch": (id(calendar), calendar.epoch, 0),
        "edges": (),
        "nodes": (),
        "cache": {},
    }
    candidate._ids2 = (H * 2)()
    candidate._ticks2 = (I * 2)()
    candidate.nodes_out = (H * 512)()
    candidate.times_out = (U * 512)()
    assert candidate.is_poisoned() is True
    with pytest.raises(RuntimeError, match="poisoned"):
        candidate.plan(calendar, "S", _StubFinal(), 0, 10, ())
