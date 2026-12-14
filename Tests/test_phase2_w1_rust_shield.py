"""Direct DLL regressions for the unified Rust physical-safety shield."""

from __future__ import annotations

import ctypes as ct
import math
import random
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "crates" / "target" / "release"


class ShieldConfig(ct.Structure):
    _fields_ = [
        ("radius_m", ct.c_double),
        ("half_offset_m", ct.c_double),
        ("is_capsule", ct.c_uint8),
        ("hard_min_clear_m", ct.c_double),
        ("wall_min_clear_m", ct.c_double),
        ("horizon_steps", ct.c_int32),
        ("dt", ct.c_double),
        ("max_v", ct.c_double),
        ("max_omega", ct.c_double),
        ("max_dv_dt", ct.c_double),
        ("max_dw_dt", ct.c_double),
        ("min_substep_wall_m", ct.c_double),
        ("min_substep_obs_m", ct.c_double),
    ]


class ShieldResult(ct.Structure):
    _fields_ = [
        ("v_cmd", ct.c_double),
        ("omega_cmd", ct.c_double),
        ("intervened", ct.c_uint8),
        ("infeasible", ct.c_uint8),
        ("pred_min_clear_m", ct.c_double),
    ]


class HeavyDynamics(ct.Structure):
    _fields_ = [
        ("base_mass_kg", ct.c_double),
        ("payload_mass_kg", ct.c_double),
        ("mu_friction", ct.c_double),
        ("brake_decel_loaded_mps2", ct.c_double),
        ("brake_latency_s", ct.c_double),
        ("yaw_inertia_scale", ct.c_double),
    ]


class RobotState(ct.Structure):
    _fields_ = [
        ("x", ct.c_double),
        ("y", ct.c_double),
        ("theta", ct.c_double),
        ("v", ct.c_double),
        ("omega", ct.c_double),
        ("speed_factor", ct.c_double),
        ("service_rem_s", ct.c_double),
        ("phase_active", ct.c_uint8),
        ("cmd_v", ct.c_double),
        ("cmd_w", ct.c_double),
    ]


class ShieldCircle(ct.Structure):
    _fields_ = [
        ("x", ct.c_double),
        ("y", ct.c_double),
        ("vx", ct.c_double),
        ("vy", ct.c_double),
        ("radius", ct.c_double),
    ]


class StepSummary(ct.Structure):
    _fields_ = [
        ("wall_collisions", ct.c_uint32),
        ("peer_collisions", ct.c_uint32),
        ("intruder_collisions", ct.c_uint32),
        ("min_clear_m", ct.c_double),
        ("wait_steps", ct.c_uint32),
        ("active_steps", ct.c_uint32),
    ]


def _library() -> ct.CDLL:
    if sys.platform == "win32":
        filename = "adaptive_traffic_core.dll"
    elif sys.platform == "darwin":
        filename = "libadaptive_traffic_core.dylib"
    else:
        filename = "libadaptive_traffic_core.so"
    path = RELEASE / filename
    assert path.is_file(), f"Build the release Rust library first: {path}"
    lib = ct.CDLL(str(path))
    lib.atc_world_create.argtypes = [
        ct.c_uint8,
        *([ct.c_double] * 5),
        ct.POINTER(ct.c_double),
        ct.c_size_t,
        ct.POINTER(ct.c_double),
        ct.c_size_t,
    ]
    lib.atc_world_create.restype = ct.c_void_p
    lib.atc_world_destroy.argtypes = [ct.c_void_p]
    lib.atc_world_destroy.restype = None
    lib.atc_world_wall_clearance.argtypes = [
        ct.c_void_p,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_uint8,
    ]
    lib.atc_world_wall_clearance.restype = ct.c_double
    lib.atc_world_has_los.argtypes = [
        ct.c_void_p,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
    ]
    lib.atc_world_has_los.restype = ct.c_uint8
    lib.atc_shield_filter_heavy.argtypes = [
        ct.c_void_p,
        ct.POINTER(ShieldConfig),
        *([ct.c_double] * 7),
        ct.POINTER(ShieldCircle),
        ct.c_size_t,
        ct.c_double,
        ct.c_uint8,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_uint8,
        ct.POINTER(ShieldResult),
        ct.POINTER(HeavyDynamics),
    ]
    lib.atc_shield_filter_heavy.restype = ct.c_bool
    lib.atc_step_batch.argtypes = [
        ct.c_void_p,
        ct.POINTER(RobotState),
        ct.c_size_t,
        ct.POINTER(ShieldCircle),
        ct.c_size_t,
        ct.c_double,
        ct.c_double,
        ct.c_uint8,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        ct.c_size_t,
        ct.POINTER(StepSummary),
    ]
    lib.atc_step_batch.restype = ct.c_bool
    return lib


@pytest.fixture(scope="module")
def native():
    return _library()


def _world(native, boxes=(), capsules=(), *, cell_size=1.0):
    boxes_flat = (ct.c_double * (4 * len(boxes)))(*(value for box in boxes for value in box)) if boxes else None
    caps_flat = (
        (ct.c_double * (5 * len(capsules)))(*(value for cap in capsules for value in cap))
        if capsules
        else None
    )
    handle = native.atc_world_create(
        0,
        0.0,
        0.0,
        0.0,
        0.0,
        cell_size,
        boxes_flat,
        len(boxes),
        caps_flat,
        len(capsules),
    )
    assert handle
    return handle


def test_t3a_02_long_capsule_and_heavy_braking_query_static_bvh(native):
    long_box = _world(native, [(3.0, -0.1, 3.2, 0.1)])
    try:
        clearance = native.atc_world_wall_clearance(long_box, 0.0, 0.0, 0.0, 0.3, 3.1, 1)
        assert clearance == pytest.approx(-0.4)
    finally:
        native.atc_world_destroy(long_box)

    braking_world = _world(native, [(8.0, -0.1, 8.2, 0.1)])
    try:
        config = ShieldConfig(0.3, 3.1, 1, 0.1, 0.0, 1, 0.1, 3.0, 1.0, 2.0, 2.0, 0.0, 0.0)
        heavy = HeavyDynamics(100.0, 0.0, 1.0, 1.0, 1.0, 1.0)
        result = ShieldResult()
        valid = native.atc_shield_filter_heavy(
            braking_world,
            ct.byref(config),
            0.0,
            0.0,
            0.0,
            3.0,
            0.0,
            3.0,
            0.0,
            None,
            0,
            1.0,
            0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            0,
            ct.byref(result),
            ct.byref(heavy),
        )
        assert valid
        assert result.infeasible == 1
        assert result.pred_min_clear_m < 0.0
    finally:
        native.atc_world_destroy(braking_world)


def test_t3a_03_corridor_clearance_does_not_hide_static_box(native):
    world = _world(native, [(1.0, -1.0, 2.0, 1.0)], [(-5.0, 0.0, 5.0, 0.0, 2.0)])
    try:
        clearance = native.atc_world_wall_clearance(world, 1.5, 0.0, 0.0, 0.3, 0.0, 0)
        assert clearance == pytest.approx(-0.8)
    finally:
        native.atc_world_destroy(world)


def test_t3a_04_nonfinite_and_oversized_ffi_values_fail_closed(native):
    huge_box = (ct.c_double * 4)(1.0e308, 0.0, 1.0e308, 1.0)
    rejected_world = native.atc_world_create(
        0, 0.0, 0.0, 0.0, 0.0, 1.0, huge_box, 1, None, 0
    )
    assert not rejected_world

    world = _world(native)
    try:
        config = ShieldConfig(0.3, 0.0, 0, 0.1, 0.1, 2, 0.1, 1.0, 1.0, 2.0, 2.0, 0.05, 0.05)
        result = ShieldResult()
        valid = native.atc_shield_filter_heavy(
            world,
            ct.byref(config),
            1.0e308,
            0.0,
            0.0,
            0.0,
            0.0,
            0.2,
            0.0,
            None,
            0,
            1.0,
            0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            0,
            ct.byref(result),
            None,
        )
        assert not valid
        assert result.infeasible == 1
        assert result.pred_min_clear_m < 0.0
    finally:
        native.atc_world_destroy(world)


def test_t3a_05_huge_static_box_uses_one_bvh_leaf_without_grid_expansion(native):
    start = time.perf_counter()
    world = _world(native, [(-1.0e9, -1.0e9, 1.0e9, 1.0e9)])
    elapsed = time.perf_counter() - start
    try:
        assert elapsed < 0.05
        assert native.atc_world_wall_clearance(world, 0.0, 0.0, 0.0, 0.3, 0.0, 0) < 0.0
    finally:
        native.atc_world_destroy(world)


def test_t3a_14_closed_segment_box_los_blocks_diagonal_corner_crossing(native):
    world = _world(native, [(0.0, 0.0, 1.0, 1.0)])
    try:
        assert native.atc_world_has_los(world, -1.0, -1.0, 2.0, 2.0) == 0
    finally:
        native.atc_world_destroy(world)


def test_t3a_15_invalid_batch_dynamics_state_returns_negative_failure(native):
    world = _world(native)
    robot = RobotState(float("nan"), 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0, 0.2, 0.0)
    summary = StepSummary()
    try:
        valid = native.atc_step_batch(
            world,
            ct.byref(robot),
            1,
            None,
            0,
            0.3,
            0.0,
            0,
            0.1,
            1.0,
            1.0,
            2.0,
            2.0,
            5,
            ct.byref(summary),
        )
        assert not valid
        assert math.isnan(robot.x)
        assert summary.min_clear_m < 0.0
    finally:
        native.atc_world_destroy(world)


def _box_signed_distance(box, x, y):
    dx = max(box[0] - x, x - box[2])
    dy = max(box[1] - y, y - box[3])
    if dx <= 0.0 and dy <= 0.0:
        return max(dx, dy)
    return math.hypot(max(dx, 0.0), max(dy, 0.0))


def test_randomized_bvh_has_zero_false_clear_classifications(native):
    rng = random.Random(0xB7A5)
    boxes = []
    for _ in range(240):
        x = rng.uniform(-25.0, 25.0)
        y = rng.uniform(-25.0, 25.0)
        boxes.append((x, y, x + rng.uniform(0.05, 1.5), y + rng.uniform(0.05, 1.5)))
    world = _world(native, boxes)
    try:
        for _ in range(600):
            x = rng.uniform(-25.0, 25.0)
            y = rng.uniform(-25.0, 25.0)
            theta = rng.uniform(-math.pi, math.pi)
            radius = rng.uniform(0.05, 0.6)
            half_offset = rng.uniform(0.0, 3.5)
            capsule = rng.randrange(2)
            offsets = (half_offset, -half_offset) if capsule and half_offset > 1e-6 else (0.0,)
            exhaustive = min(
                _box_signed_distance(box, x + math.cos(theta) * offset, y + math.sin(theta) * offset)
                - radius
                for box in boxes
                for offset in offsets
            )
            indexed = native.atc_world_wall_clearance(
                world, x, y, theta, radius, half_offset, capsule
            )
            if exhaustive < 0.0:
                assert indexed < 0.0, (x, y, theta, radius, half_offset, exhaustive, indexed)
                assert indexed == pytest.approx(exhaustive, abs=1e-10)
    finally:
        native.atc_world_destroy(world)
