"""Release-DLL regressions for heavy shield V2, context recovery, and MVCC."""

from __future__ import annotations

import ctypes as ct
import math
import random
import struct
from concurrent.futures import ThreadPoolExecutor

import pytest

from amr_sched.algorithms.headway_cbf import MetricShield
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import (
    CHeavyDynamicsParams,
    CHeavyDynamicsParamsV2,
    CShieldCircle,
    CShieldConfig,
    CShieldResult,
    HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP,
    RES_ERR_EPOCH_MISMATCH,
    RustReservationEpochMismatch,
    RustReservationTable,
    _LIB,
    bind_shield_v2,
    is_rust_core_available,
)

G = 9.80665


@pytest.fixture(scope="module")
def native():
    assert is_rust_core_available(), "Build the release workspace DLLs before running this suite"
    with MetricShield() as shield:
        lib = bind_shield_v2(ct.CDLL(str(shield.library_path)))
        lib.atc_ctx_create.argtypes = []
        lib.atc_ctx_create.restype = ct.c_void_p
        lib.atc_ctx_destroy.argtypes = [ct.c_void_p]
        lib.atc_ctx_destroy.restype = None
        lib.atc_ctx_add_node.argtypes = [ct.c_void_p, ct.c_char_p, ct.c_size_t, ct.c_double, ct.c_double]
        lib.atc_ctx_add_node.restype = ct.c_uint16
        lib.atc_ctx_res_reserve_node.argtypes = [ct.c_void_p, ct.c_uint16, ct.c_int64, ct.c_int64, ct.c_char_p]
        lib.atc_ctx_res_reserve_node.restype = ct.c_bool
        lib.atc_ctx_field_slot_phi.argtypes = [ct.c_void_p, ct.c_uint16, ct.c_int32]
        lib.atc_ctx_field_slot_phi.restype = ct.c_double
        yield shield, lib


@pytest.fixture
def world(native):
    shield, _ = native
    handle = shield.create(1, -50.0, -50.0, 50.0, 50.0, 1.0, None, 0, None, 0)
    assert handle
    try:
        yield handle
    finally:
        shield.destroy(handle)


def config(*, steps=5, dt=0.1, capsule=False):
    return CShieldConfig(0.3, 0.4 if capsule else 0.0, capsule, 0.0, 0.0,
                         steps, dt, 3.0, 3.0, 2.0, 4.0, 0.0, 0.0)


def heavy(*, flags=0, acceleration=0.0):
    return CHeavyDynamicsParamsV2(
        CHeavyDynamicsParams(1800.0, 900.0, 0.15, 2.0, 0.55, 1.0),
        acceleration, 0.8, 0.5, 1.0, 0.8, flags, 0,
    )


def args(world, cfg, *, pose=(0.0, 0.0, 0.0), velocity=(0.0, 0.0),
         command=(0.0, 0.0), obstacles=(), hardened=False, speed_factor=1.0):
    circles = (CShieldCircle * len(obstacles))(*(CShieldCircle(*o) for o in obstacles))
    return (world, ct.byref(cfg), *pose, *velocity, *command, circles, len(circles),
            0.0, 0, 0.0, 0.0, 0.0, 0.0, speed_factor, 0.0, hardened)


def call(native, world, cfg, params=None, **kwargs):
    _, lib = native
    params = params or heavy()
    return lib.atc_shield_filter_heavy_v2(*args(world, cfg, **kwargs), ct.byref(params))


def bits(out):
    # Compare IEEE bits of defined fields, excluding ABI padding bytes.
    return (struct.pack("d", out.v), struct.pack("d", out.omega), out.intervened,
            out.infeasible, struct.pack("d", out.clearance_m))


def assert_closed(out):
    assert (out.v, out.omega, out.intervened, out.infeasible) == (0.0, 0.0, 1, 1)
    assert math.isfinite(out.clearance_m) and out.clearance_m < 0.0


def test_v2_layout():
    assert ct.sizeof(CHeavyDynamicsParams) == 48
    assert CHeavyDynamicsParamsV2.v1.offset == 0
    assert CHeavyDynamicsParamsV2.a_obs_max_mps2.offset == 48
    assert CHeavyDynamicsParamsV2.flags.offset == 88
    assert CHeavyDynamicsParamsV2.reserved.offset == 92
    assert ct.sizeof(CHeavyDynamicsParamsV2) == 96


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_zero_acceleration_dispatch_bit_parity(native, world, capsule, hardened):
    shield, _ = native
    rng = random.Random(4101)
    for count in (0, 1, 16, 17, 64):
        for _ in range(12):
            cfg = config(capsule=capsule)
            params = heavy()
            obstacles = [(rng.uniform(-5, 5), rng.uniform(-5, 5), rng.uniform(-1, 1),
                          rng.uniform(-1, 1), rng.uniform(0.1, 0.5)) for _ in range(count)]
            values = args(world, cfg, velocity=(rng.uniform(0, 1.5), rng.uniform(-1, 1)),
                          command=(rng.uniform(0, 2), rng.uniform(-1, 1)), obstacles=obstacles,
                          hardened=hardened, speed_factor=0.7)
            v1 = CShieldResult()
            assert shield.filter_heavy(*values, ct.byref(v1), ct.byref(params.v1))
            v2 = native[1].atc_shield_filter_heavy_v2(*values, ct.byref(params))
            assert bits(v2) == bits(v1)


@pytest.mark.parametrize("count", [1, 17, 128])
@pytest.mark.parametrize("steps,dt", [(1, 0.2), (5, 0.1), (8, 0.1)])
def test_dynamic_radius_uses_elapsed_lookahead(native, world, count, steps, dt):
    obstacles = [(4.0, 0.0, 0.2, 0.0, 0.2)] + [(30.0, 30.0, 0.0, 0.0, 0.1)] * (count - 1)
    cfg = config(steps=steps, dt=dt)
    out = call(native, world, cfg, heavy(acceleration=2.0), obstacles=obstacles)
    times = [k * dt for k in range(1, steps + 1)]
    expected = min(4.0 + 0.2 * t - 0.5 - t * t for t in times)
    assert out.infeasible == 0
    assert out.clearance_m == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("count", [1, 32])
def test_dynamic_radius_capsule_centers(native, world, capsule, count):
    cfg = config(capsule=capsule)
    obstacles = [(4.0, 0.0, 0.0, 0.0, 0.2)] + [(30.0, 30.0, 0.0, 0.0, 0.1)] * (count - 1)
    out = call(native, world, cfg, heavy(acceleration=2.0), obstacles=obstacles)
    expected = 4.0 - 0.5 - 0.5**2 - (0.4 if capsule else 0.0)
    assert out.infeasible == 0
    assert out.clearance_m == pytest.approx(expected)


def test_dynamic_acceleration_inflates_swept_substeps(native, world):
    cfg = config(steps=1, dt=1.0)
    obstacles = [(-3.0, 0.6, 6.0, 0.0, 0.2)]
    baseline = call(native, world, cfg, obstacles=obstacles)
    assert baseline.infeasible == 0
    assert baseline.clearance_m == pytest.approx(math.hypot(3.0, 0.6) - 0.5)
    # At t=1 the accelerated reachability disk remains clear. At t=0.6 its
    # radius has grown by 0.36 m, intersecting the swept robot footprint.
    assert math.hypot(3.0, 0.6) - 0.5 - 1.0 > 0.0
    assert math.hypot(0.6, 0.6) - 0.5 - 0.36 < 0.0
    assert_closed(call(native, world, cfg, heavy(acceleration=2.0), obstacles=obstacles))


def test_dynamic_radius_growth_blocks_previously_safe_stop(native, world):
    cfg = config()
    obstacles = [(1.0, 0.0, 0.0, 0.0, 0.2)]
    assert call(native, world, cfg, obstacles=obstacles).infeasible == 0
    assert_closed(call(native, world, cfg, heavy(acceleration=10.0), obstacles=obstacles))


@pytest.mark.parametrize("loaded", [False, True])
def test_oil_floor_braking_distance_and_unsafe_motion(native, loaded):
    shield, _ = native
    params = heavy(flags=HEAVY_V2_FLAG_ENHANCED_BRAKING_ZMP)
    if not loaded:
        params.v1.payload_mass_kg = 0.0
    deceleration = 0.15 * G * 1800.0 / (1800.0 + params.v1.payload_mass_kg)
    distance = 0.55 + 1.0 / (2.0 * deceleration)
    assert distance >= 0.885
    assert distance == pytest.approx(1.059858106488964 if loaded else 0.889905404325976)
    open_world = shield.create(1, -50.0, -50.0, 50.0, 50.0, 1.0, None, 0, None, 0)
    assert open_world
    try:
        out = call(native, open_world, config(steps=1), params, velocity=(1.0, 0.0),
                   command=(1.0, 0.0), obstacles=[(8.0, 0.0, 0.0, 0.0, 0.2)])
        assert out.infeasible == 0
        # The shield subtracts padding relative to nominal u^2/(2*a)=0.25 m.
        native_distance = (8.0 - 0.1 - 0.5) - out.clearance_m + 0.25
        assert native_distance == pytest.approx(distance, abs=1e-12)
    finally:
        shield.destroy(open_world)
    wall = (ct.c_double * 4)(1.0, -5.0, 1.2, 5.0)
    handle = shield.create(1, -50.0, -50.0, 50.0, 50.0, 1.0, wall, 1, None, 0)
    assert handle
    try:
        out = call(native, handle, config(steps=1), params, velocity=(1.0, 0.0), command=(1.0, 0.0))
        assert_closed(out)
    finally:
        shield.destroy(handle)


def test_friction_circle_padding_increases_with_lateral_demand(native, world):
    cfg = config(steps=1)
    params = heavy(flags=1)
    obstacles = [(0.0, 8.0, 0.0, 0.0, 0.2)]
    straight = call(native, world, cfg, params, velocity=(1.0, 0.0), command=(1.0, 0.0), obstacles=obstacles)
    turning = call(native, world, cfg, params, velocity=(1.0, 1.0), command=(1.0, 1.0), obstacles=obstacles)
    base = 0.15 * G * 1800.0 / 2700.0
    coupled = base * math.sqrt(1.0 - (1.0 / (0.8 * G))**2)
    assert straight.infeasible == turning.infeasible == 0
    assert straight.clearance_m - turning.clearance_m == pytest.approx(0.5 / coupled - 0.5 / base)


@pytest.mark.parametrize("sign", [-1, 1])
def test_zmp_rejects_initial_lateral_instability(native, world, sign):
    params = heavy(flags=1)
    params.h_cg_m = 5.0
    limit = 0.8 * G * 0.5 / 5.0
    assert limit == pytest.approx(0.784532)
    assert_closed(call(native, world, config(), params, velocity=(1.0, sign), command=(1.0, 0.0)))


@pytest.mark.parametrize("sign", [-1, 1])
def test_unsafe_command_is_rejected_and_safe_candidate_selected(native, world, sign):
    params = heavy(flags=1)
    params.h_cg_m = 5.0
    limit = 0.8 * G * 0.5 / 5.0
    out = call(native, world, config(), params, command=(2.0, sign * 2.0))
    assert out.intervened == 1
    assert out.infeasible == 0
    assert abs(out.v * out.omega) <= limit
    assert (out.v, out.omega) != (2.0, sign * 2.0)


def test_swept_transition_interior_is_checked(native, world):
    params = heavy(flags=1)
    params.h_cg_m = 40.0
    # Both endpoint products vanish. The requested transition peaks at 0.25.
    out = call(native, world, config(steps=1), params, velocity=(1.0, 0.0), command=(0.0, 1.0))
    assert out.intervened == 1
    assert abs(out.v * out.omega) <= 0.8 * G * 0.5 / 40.0


@pytest.mark.parametrize("field,value", [
    ("flags", 2), ("flags", 0xFFFFFFFF), ("reserved", 1),
    ("a_obs_max_mps2", -0.1), ("a_obs_max_mps2", math.nan),
    ("a_obs_max_mps2", math.inf), ("mu_lat", math.nan),
    ("half_track_m", math.inf), ("h_cg_m", math.nan), ("eta_zmp", math.inf),
])
def test_invalid_v2_fields_fail_closed(native, world, field, value):
    params = heavy()
    setattr(params, field, value)
    assert_closed(call(native, world, config(), params))


@pytest.mark.parametrize("field,value", [
    ("mu_lat", 0.0), ("mu_lat", -1.0), ("half_track_m", 0.0),
    ("h_cg_m", 0.0), ("eta_zmp", 0.0), ("eta_zmp", 1.01),
])
def test_enhanced_validation_fail_closed(native, world, field, value):
    params = heavy(flags=1)
    setattr(params, field, value)
    assert_closed(call(native, world, config(), params))


@pytest.mark.parametrize("field", ["base_mass_kg", "payload_mass_kg", "mu_friction",
                                    "brake_decel_loaded_mps2", "brake_latency_s", "yaw_inertia_scale"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_nonfinite_v1_fields_fail_closed(native, world, field, value):
    params = heavy(flags=1)
    setattr(params.v1, field, value)
    assert_closed(call(native, world, config(), params))


@pytest.mark.parametrize("field", ["a_obs_max_mps2", "mu_lat", "half_track_m", "h_cg_m", "eta_zmp"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_nonfinite_v2_fields_fail_closed(native, world, field, value):
    params = heavy(flags=1)
    setattr(params, field, value)
    assert_closed(call(native, world, config(), params))


def test_friction_limit_and_invalid_v1_fail_closed(native, world):
    params = heavy(flags=1)
    params.half_track_m = 100.0
    params.mu_lat = 0.1
    assert_closed(call(native, world, config(), params, velocity=(1.0, params.mu_lat * G)))
    params = heavy()
    params.v1.base_mass_kg = 0.0
    assert_closed(call(native, world, config(), params))


def test_v2_null_and_oversized_ffi_fail_closed(native, world):
    lib = native[1]
    cfg = config()
    params = heavy()
    values = list(args(world, cfg))
    assert_closed(lib.atc_shield_filter_heavy_v2(*values, None))
    values[0] = None
    assert_closed(lib.atc_shield_filter_heavy_v2(*values, ct.byref(params)))
    values[0] = world
    values[1] = None
    assert_closed(lib.atc_shield_filter_heavy_v2(*values, ct.byref(params)))
    values[1] = ct.byref(cfg)
    values[9] = None
    values[10] = 1
    assert_closed(lib.atc_shield_filter_heavy_v2(*values, ct.byref(params)))
    values[10] = 4097
    assert_closed(lib.atc_shield_filter_heavy_v2(*values, ct.byref(params)))


def test_context_native_panic_poison_latch_and_reset(native):
    lib = native[1]
    assert lib.atc_ctx_is_poisoned(None) == -1
    assert lib.atc_ctx_recover_reset(None) == -1
    ctx = lib.atc_ctx_create()
    assert ctx
    try:
        assert lib.atc_ctx_is_poisoned(ctx) == 0
        # Exceed the existing u16 graph node limit through the public FFI.
        # The native panic must be contained, with the detached context invalidated.
        for index in range(65535):
            assert lib.atc_ctx_add_node(ctx, f"node-{index}".encode(), 1, 0.0, 0.0) == index
        assert lib.atc_ctx_add_node(ctx, b"overflow", 1, 0.0, 0.0) == 65535
        assert lib.atc_ctx_is_poisoned(ctx) == 1
        assert lib.atc_ctx_add_node(ctx, b"blocked", 1, 0.0, 0.0) == 65535
        assert not lib.atc_ctx_res_reserve_node(ctx, 0, 0, 5, b"robot")
        assert math.isinf(lib.atc_ctx_field_slot_phi(ctx, 0, 0))
        assert lib.atc_ctx_recover_reset(ctx) == 0
        assert lib.atc_ctx_is_poisoned(ctx) == 0
        assert lib.atc_ctx_add_node(ctx, b"fresh", 1, 0.0, 0.0) == 0
        assert lib.atc_ctx_res_reserve_node(ctx, 0, 0, 5, b"robot")
    finally:
        lib.atc_ctx_destroy(ctx)


def test_epoch_mutations_and_noops():
    table = RustReservationTable()
    iv = Interval(0, 5)
    assert table.epoch() == 0
    table.clear()
    table.reset_all()
    table.release_all("absent")
    table.release_node("A", iv, "absent")
    table.release_edge("A", "B", iv, "absent")
    table.purge_before(10)
    table.transfer_pins("robot", [])
    table.reserve_node("A", Interval(0, 0), "robot")
    table.reserve_edge("A", "B", Interval(0, 0), "robot")
    assert table.epoch() == 0
    table.reserve_node("A", iv, "robot")
    table.reserve_edge("A", "B", iv, "robot")
    assert table.epoch() == 2
    assert not table.is_node_free("A", iv, capacity=1)
    assert table.epoch() == 2
    table.release_node("A", iv, "robot")
    assert table.epoch() == 3
    table.release_edge("A", "B", iv, "robot")
    assert table.epoch() == 4
    table.release_edge("A", "B", iv, "robot")
    assert table.epoch() == 4
    table.reserve_node("A", iv, "robot")
    table.reserve_edge("A", "B", iv, "robot")
    table.release_all("robot")
    assert table.epoch() == 7
    table.reserve_node("A", iv, "robot")
    table.purge_before(5)
    assert table.epoch() == 9
    table.purge_before(5)
    assert table.epoch() == 9
    table.transfer_pins("robot", ["A"], [("A", "B")])
    assert table.epoch() == 10
    table.transfer_pins("robot", ["A", "A"], [("A", "B")])
    table.clear()
    assert table.epoch() == 10
    table.reset_all()
    assert table.epoch() == 11
    table.reset_all()
    assert table.epoch() == 11


def test_mvcc_mismatch_discards_staging_without_writes():
    table = RustReservationTable()
    tx = table.begin_transaction("robot", expected_epoch=table.epoch())
    tx.stage_node("A", Interval(0, 5))
    tx.stage_edge("A", "B", Interval(5, 10))
    assert table.epoch() == 0
    assert tx.can_commit(table)
    table.reserve_node("A", Interval(0, 5), "other")
    assert table.epoch() == 1
    assert not tx.can_commit(table)
    with pytest.raises(RustReservationEpochMismatch) as caught:
        tx.commit(table)
    assert (caught.value.expected, caught.value.actual) == (0, 1)
    assert tx.staged_count == 0
    assert table.total_reservations() == 1
    assert table.epoch() == 1
    assert table.is_edge_free("A", "B", Interval(5, 10), capacity=1)
    assert table.snapshot(0, 10) == {"A": [(0, 5, "other")]}


def test_mvcc_success_conflict_rollback_and_legacy_compatibility():
    table = RustReservationTable()
    assert table.commit_at_epoch("robot", 0, nodes=[("A", Interval(0, 5), 1)],
                                 edges=[("A", "B", Interval(5, 10), 1)])
    assert table.epoch() == 2
    assert table.total_reservations() == 2
    assert not table.commit_at_epoch("conflict", 2, nodes=[("A", Interval(0, 5), 1)])
    assert table.epoch() == 2
    assert table.commit_at_epoch("empty", 2)
    assert table.epoch() == 2
    staged = table.begin_transaction("rollback", expected_epoch=2)
    staged.stage_node("C", Interval(0, 5))
    staged.rollback()
    assert table.epoch() == 2
    legacy = table.begin_transaction("legacy")
    legacy.stage_node("C", Interval(0, 5))
    table.reserve_node("D", Interval(0, 5), "other")
    assert legacy.commit(table)
    assert table.epoch() == 4
    assert "C" in table.snapshot(0, 5)


@pytest.mark.parametrize("value", [-1, 2**64, True, 1.5])
def test_python_epoch_range_validation(value):
    table = RustReservationTable()
    with pytest.raises(ValueError):
        table.begin_transaction("robot", expected_epoch=value)
    assert table.epoch() == 0


def test_native_mvcc_error_status_and_invalid_handles():
    assert is_rust_core_available()
    table = RustReservationTable()
    epoch = ct.c_uint64(99)
    assert _LIB.res_table_epoch(None, ct.byref(epoch)) == -1
    assert epoch.value == 99
    assert _LIB.res_table_epoch(table._ptr, None) == -1
    assert not _LIB.res_tx_begin_at_epoch(None, b"robot", 0)
    assert not _LIB.res_tx_begin_at_epoch(table._ptr, None, 0)
    assert not _LIB.res_tx_begin_at_epoch(table._ptr, b"robot", 1)
    tx = _LIB.res_tx_begin_at_epoch(table._ptr, b"robot", 0)
    assert tx
    try:
        assert _LIB.res_table_epoch(tx, ct.byref(epoch)) == -1
        assert not _LIB.res_tx_begin_at_epoch(tx, b"robot", 0)
        assert _LIB.res_tx_commit_status(None, table._ptr) == -1
        assert _LIB.res_tx_commit_status(table._ptr, tx) == -1
        assert _LIB.transaction_stage_node(tx, b"A", 0, 5, 1)
        table.reserve_node("unrelated", Interval(10, 15), "other")
        assert _LIB.res_tx_commit_status(tx, table._ptr) == RES_ERR_EPOCH_MISMATCH == -4101
        assert _LIB.transaction_staged_count(tx) == 0
        assert _LIB.res_tx_commit_status(tx, table._ptr) == -1
        assert table.epoch() == 1
        assert table.total_reservations() == 1
    finally:
        _LIB.transaction_destroy(tx)


def test_restore_preserves_monotonic_epoch_and_clone_snapshot():
    table = RustReservationTable()
    table.reserve_node("A", Interval(0, 5), "robot")
    snapshot = table.clone_fast()
    assert snapshot.epoch() == 1
    tx = table.begin_transaction("stale", expected_epoch=1)
    tx.stage_node("C", Interval(0, 5))
    table.reserve_node("B", Interval(0, 5), "robot")
    assert table.restore_from(snapshot)
    assert table.epoch() == 3
    assert table.restore_from(snapshot)
    assert table.epoch() == 3
    with pytest.raises(RustReservationEpochMismatch):
        tx.commit(table)
    assert table.total_reservations() == 1
    assert snapshot.epoch() == 1


def test_concurrent_epoch_bound_commits_have_one_winner():
    table = RustReservationTable()
    transactions = [table.begin_transaction(f"robot-{i}", expected_epoch=0) for i in range(12)]
    for i, tx in enumerate(transactions):
        tx.stage_node(f"node-{i}", Interval(0, 5))

    def commit(tx):
        try:
            return tx.commit(table)
        except RustReservationEpochMismatch:
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(commit, transactions))
    assert sum(results) == 1
    assert table.total_reservations() == 1
    assert table.epoch() == 1


def test_epoch_bound_transaction_clone_preserves_snapshot():
    table = RustReservationTable()
    tx = table.begin_transaction("robot", expected_epoch=0)
    tx.stage_node("A", Interval(0, 5))
    clone = tx.clone_fast()
    assert clone.commit(table)
    assert table.epoch() == 1
    with pytest.raises(RustReservationEpochMismatch):
        tx.commit(table)
    assert table.total_reservations() == 1


def test_initial_stale_epoch_rejected_by_python_helpers():
    table = RustReservationTable()
    table.reserve_node("A", Interval(0, 5), "other")
    with pytest.raises(RustReservationEpochMismatch) as caught:
        table.begin_transaction("robot", expected_epoch=0)
    assert (caught.value.expected, caught.value.actual) == (0, 1)
    with pytest.raises(RustReservationEpochMismatch):
        table.commit_at_epoch("robot", 0, nodes=[("B", Interval(0, 5), 1)])
    assert table.epoch() == 1
    assert table.total_reservations() == 1


def test_zmp_boundary_and_speed_factor_prediction(native, world):
    params = heavy(flags=1)
    params.h_cg_m = 5.0
    limit = 0.8 * G * 0.5 / 5.0
    out = call(native, world, config(), params, velocity=(1.0, limit), command=(1.0, limit))
    assert out.infeasible == 0
    assert out.intervened == 0
    out = call(native, world, config(), params, velocity=(0.5, 1.0),
               command=(0.7, 1.0), speed_factor=2.0, hardened=True)
    assert out.infeasible == 0
    assert abs(out.v * out.omega) <= limit
