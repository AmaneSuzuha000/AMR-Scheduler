"""Direct native shield regressions for exhaustion and moving-obstacle scratch reuse."""

from __future__ import annotations

import ctypes as ct
import hashlib
import json
import math
import os
from pathlib import Path
from random import Random

import pytest

from amr_sched.algorithms.headway_cbf import Circle, MetricShield, ShieldConfig, ShieldResult

ROOT = Path(__file__).resolve().parents[2]
# Corpus lives outside the repository; point AMR_SHIELD_REFERENCE_JSON at a local copy.
REFERENCE = ROOT / "Tests" / "rust_ffi" / "data" / "r2_shield_reference.json"
REFERENCE_SHA256 = "d366314c09f8256383325b04fe7cd7793b3946d3b1513c0850ba7b49cfc8d35c"
FLOAT_CONFIG_FIELDS = [name for name, kind in ShieldConfig._fields_ if kind is ct.c_double]
SCALAR_FIELDS = [
    "x", "y", "theta", "v", "omega", "v_cmd", "omega_cmd", "center_w", "wx", "wy",
    "obs_pos_std", "obs_vel_std", "speed_factor", "info_delay_s",
]


@pytest.fixture(scope="module")
def native():
    filename = "adaptive_traffic_core.dll" if os.name == "nt" else "libadaptive_traffic_core.so"
    shield = MetricShield(path=ROOT / "crates" / "target" / "release" / filename)
    world = shield.create(1, -12.0, -12.0, 12.0, 12.0, 1.0, None, 0, None, 0)
    assert world
    try:
        yield shield, world
    finally:
        shield.destroy(world)


def _config(capsule=False):
    return ShieldConfig(.3, .4 if capsule else 0., int(capsule), .1, .1, 4, .1,
                        1., 1., 2., 2., .05, .05)


def _call(native, config, obstacles=(), *, pose=(0., 0., 0.), velocity=(0., 0.),
          command=(.8, .3), hardened=False, n_obs=None, null_obstacles=False, **overrides):
    """Call atc_shield_filter directly, including its native status and diagnostics."""
    shield, world = native
    values = dict(zip(SCALAR_FIELDS[:7], (*pose, *velocity, *command), strict=True))
    values.update(center_w=0., wx=0., wy=0., obs_pos_std=0., obs_vel_std=0.,
                  speed_factor=1., info_delay_s=0.)
    assert overrides.keys() <= values.keys()
    values.update(overrides)
    circles = (Circle * len(obstacles))(*(Circle(*o) for o in obstacles))
    out = ShieldResult()
    ok = shield.filter(
        world, ct.byref(config), *(values[key] for key in SCALAR_FIELDS[:7]),
        None if null_obstacles else circles, len(circles) if n_obs is None else n_obs,
        values["center_w"], 0, values["wx"], values["wy"], values["obs_pos_std"],
        values["obs_vel_std"], values["speed_factor"], values["info_delay_s"],
        hardened, ct.byref(out),
    )
    return ok, out


def _bits(result):
    ok, out = result
    return [ok, out.v.hex(), out.omega.hex(), out.intervened, out.infeasible,
            out.clearance_m.hex()]


def _assert_stop(result):
    _, out = result
    assert (out.v, out.omega, out.intervened, out.infeasible) == (0., 0., 1, 1)
    assert math.isfinite(out.clearance_m) and out.clearance_m < 0.


def _clip(value, low, high):
    return min(max(value, low), high)


def _wrap(angle):
    return (angle + math.pi) % math.tau - math.pi


def _samples(config, velocity, command, *, substeps=False, speed_factor=1.):
    """Independent unicycle/braking reference with explicit sample times."""
    x = y = theta = 0.
    v, omega = velocity
    vt, wt = command
    dv, dw = config.dv * config.dt, config.dw * config.dt
    if substeps:
        vt = _clip(vt, 0., config.vmax * speed_factor)
        v = _clip(v + _clip(vt - v, -dv, dv), 0., config.vmax)
        omega = _clip(omega + _clip(wt - omega, -dw, dw), -config.wmax, config.wmax)
        nx, ny = x + v * math.cos(theta) * config.dt, y + v * math.sin(theta) * config.dt
        dtheta = _wrap(_wrap(theta + omega * config.dt) - theta)
        return [(x + (nx - x) * (k * .2), y + (ny - y) * (k * .2),
                 _wrap(theta + dtheta * (k * .2)), (k * .2) * config.dt)
                for k in range(1, 6)]
    samples = []
    for step in range(1, config.steps + 1):
        target_v = vt if step == 1 else 0.
        target_w = wt if step <= 2 else 0.
        v = _clip(v + _clip(target_v - v, -dv, dv), 0., config.vmax)
        omega = _clip(omega + _clip(target_w - omega, -dw, dw), -config.wmax, config.wmax)
        x += v * math.cos(theta) * config.dt
        y += v * math.sin(theta) * config.dt
        theta = _wrap(theta + omega * config.dt)
        samples.append((x, y, theta, step * config.dt))
    return samples


def _oracle_gaps(config, obstacles, samples, *, frozen=False):
    """Brute-force every obstacle at its own sample time using Python math."""
    gaps = []
    for x, y, theta, time in samples:
        if frozen:
            time = samples[0][3]
        centers = [(x, y)]
        if config.capsule and config.half_offset > 1e-6:
            dx = math.cos(theta) * config.half_offset
            dy = math.sin(theta) * config.half_offset
            centers = [(x + dx, y + dy), (x - dx, y - dy)]
        gaps.append(min(
            [9.] + [math.hypot(ox + vx * time - cx, oy + vy * time - cy)
                    - (config.radius + radius)
                    for ox, oy, vx, vy, radius in obstacles for cx, cy in centers]
        ))
    return gaps


def _padded_obstacles(obstacle, count):
    obstacles = [(1000., 1000., 0., 0., .2)] * (count - 1)
    obstacles.insert(0 if count == 64 else 64, obstacle)
    return obstacles


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_inner_candidate_exhaustion(native, capsule, hardened):
    config = _config(capsule)
    obstacles = [(config.half_offset + .3, 0., 0., 0., .3)]
    velocity = (.8, .2)
    yaw_rates = (.3, 0., -1., .3 + .55, .3 - .55, 1., .3 - 1.1)
    margins = [min(_oracle_gaps(config, obstacles, _samples(config, velocity, (vt, wt))))
               - config.hard_gap
               for vt in (.8 * .8, .8 * .55, .8 * .3, .8 * .12, 0.) for wt in yaw_rates]
    assert len(margins) == 35 and max(margins) < 0.
    result = _call(native, config, obstacles, velocity=velocity, hardened=hardened)
    _assert_stop(result)
    assert result[0]
    assert result[1].clearance_m == pytest.approx(max(margins), abs=1e-12, rel=0.)


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_inner_pass_outer_substep_exhaustion(native, capsule, hardened):
    config = _config(capsule)
    obstacle = (config.half_offset, 1.5, 0., -30., .3)
    obstacles = [obstacle]
    margin = min(_oracle_gaps(config, obstacles, _samples(config, (0., 0.), (.8, .3))))
    assert margin - config.hard_gap > 0.
    # The independent horizon witness passes while every outer candidate fails.
    outer_scores = []
    for vt in (.65 * .8, .35 * .8, 0., .8):
        for wt in (.3, 0., 0., -1., 1., -.9, .9):
            gaps = _oracle_gaps(config, obstacles, _samples(config, (0., 0.), (vt, wt),
                                                            substeps=True))
            outer_scores.append(min(gaps) - config.obs_step)
    assert len(outer_scores) == 28 and max(outer_scores) < 0.
    result = _call(native, config, obstacles, hardened=hardened)
    _assert_stop(result)
    assert result[0]
    assert result[1].clearance_m == pytest.approx(max(outer_scores), abs=1e-12, rel=0.)
    # Slow the same obstacle so its first substep is the closest sample while
    # keeping the horizon safe. This control confirms that the FFI can pass motion.
    control = _call(native, config, [(obstacle[0], 1.5, 0., -1., .3)], hardened=hardened)
    assert control[0] and control[1].infeasible == 0 and control[1].v > 0.


@pytest.mark.parametrize("count", [64, 65, 100, 128])
@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("phase", ["horizon", "substep"])
@pytest.mark.parametrize("speed_factor", [1., .35])
def test_moving_obstacles_across_stack_heap_boundary(
    native, count, capsule, hardened, phase, speed_factor,
):
    config = _config(capsule)
    if phase == "horizon":
        obstacle = (config.half_offset + 1.2, 0., -3., 0., .3)
        command = (0., 0.)
    else:
        obstacle = (config.half_offset, 1.5, 0., -30., .3)
        command = (.8, .3)
    obstacles = _padded_obstacles(obstacle, count)
    samples = _samples(config, (0., 0.), command, substeps=phase == "substep",
                       speed_factor=speed_factor)
    gaps = _oracle_gaps(config, obstacles, samples)
    assert gaps[0] > config.hard_gap
    assert min(gaps[1:]) < 0.
    assert min(_oracle_gaps(config, obstacles, samples, frozen=True)) > 0.
    result = _call(native, config, obstacles, command=command, hardened=hardened,
                   speed_factor=speed_factor)
    baseline = _call(native, config, _padded_obstacles(obstacle, 64), command=command,
                     hardened=hardened, speed_factor=speed_factor)
    _assert_stop(result)
    assert _bits(result) == _bits(baseline)
    if phase == "horizon":
        candidate_margins = [
            min(_oracle_gaps(config, obstacles, _samples(config, (0., 0.), (0., wt))))
            - config.hard_gap for wt in (0., -1., .55, -.55, 1.)
        ]
        assert result[1].clearance_m == pytest.approx(max(candidate_margins),
                                                     abs=1e-12, rel=0.)
    else:
        horizon = _oracle_gaps(config, obstacles, _samples(config, (0., 0.), command))
        assert min(horizon) - config.hard_gap > 0.


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_initially_unsafe_zero_request_and_unavoidable_moving_conflict(native, capsule, hardened):
    config = _config(capsule)
    for velocity, obstacle in [
        ((0., 0.), (config.half_offset, 0., 0., 0., .3)),
        ((1., .2), (config.half_offset + .9, 0., -3., 0., .3)),
    ]:
        result = _call(native, config, [obstacle], velocity=velocity,
                       command=(0., 0.), hardened=hardened)
        _assert_stop(result)


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("field", FLOAT_CONFIG_FIELDS)
@pytest.mark.parametrize("invalid", [-.1, math.nan, math.inf, -math.inf])
def test_invalid_configuration(native, capsule, hardened, field, invalid):
    config = _config(capsule)
    setattr(config, field, invalid)
    _assert_stop(_call(native, config, hardened=hardened))


@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("steps", [-1, 0])
def test_invalid_horizon(native, hardened, steps):
    config = _config()
    config.steps = steps
    _assert_stop(_call(native, config, hardened=hardened))


@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("field", SCALAR_FIELDS)
@pytest.mark.parametrize("invalid", [math.nan, math.inf, -math.inf])
def test_nonfinite_scalars(native, hardened, field, invalid):
    _assert_stop(_call(native, _config(), hardened=hardened, **{field: invalid}))


@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("field", ["obs_pos_std", "obs_vel_std", "speed_factor", "info_delay_s"])
def test_negative_physical_scalars(native, hardened, field):
    _assert_stop(_call(native, _config(), hardened=hardened, **{field: -.1}))


@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("field", range(5))
@pytest.mark.parametrize("invalid", [math.nan, math.inf, -math.inf])
def test_nonfinite_obstacles(native, hardened, field, invalid):
    obstacle = [2., 0., 0., 0., .3]
    obstacle[field] = invalid
    _assert_stop(_call(native, _config(), [obstacle], hardened=hardened))


@pytest.mark.parametrize("hardened", [False, True])
def test_invalid_obstacle_radius_pointer_and_count(native, hardened):
    _assert_stop(_call(native, _config(), [(2., 0., 0., 0., -.1)], hardened=hardened))
    _assert_stop(_call(native, _config(), n_obs=1, null_obstacles=True, hardened=hardened))
    _assert_stop(_call(native, _config(), n_obs=4097, null_obstacles=True, hardened=hardened))


@pytest.mark.parametrize("hardened", [False, True])
@pytest.mark.parametrize("field", ["vmax", "wmax", "dv", "dw", "dt"])
def test_finite_configuration_product_overflow(native, hardened, field):
    config = _config()
    config.dt = 2.
    setattr(config, field, 1.7e308)
    _assert_stop(_call(native, config, hardened=hardened, speed_factor=2.))


@pytest.mark.parametrize("hardened", [False, True])
def test_zero_physical_limits_are_preserved(native, hardened):
    config = _config()
    for field in FLOAT_CONFIG_FIELDS:
        if field != "dt":
            setattr(config, field, 0.)
    ok, out = _call(native, config, hardened=hardened, speed_factor=0.)
    assert ok and (out.v, out.omega, out.infeasible) == (0., 0., 0)



@pytest.mark.parametrize("count", [64, 65, 100, 128])
@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_feasible_moving_obstacle_boundary_bit_exact(native, count, capsule, hardened):
    config = _config(capsule)
    obstacle = (config.half_offset + 2., .2, -.5, -.1, .3)
    baseline = _call(native, config, _padded_obstacles(obstacle, 64), hardened=hardened)
    result = _call(native, config, _padded_obstacles(obstacle, count), hardened=hardened)
    assert result[0] and result[1].infeasible == 0 and result[1].v > 0.
    assert _bits(result) == _bits(baseline)


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_wall_only_outer_exhaustion(native, capsule, hardened):
    shield, _ = native
    config = _config(capsule)
    extent = .5 + config.half_offset
    world = shield.create(1, -extent, -12., extent, 12., 1., None, 0, None, 0)
    assert world
    try:
        passing = _call((shield, world), config, hardened=hardened)
        assert passing[0] and passing[1].infeasible == 0 and passing[1].v > 0.
        config.wall_step = .25
        result = _call((shield, world), config, hardened=hardened)
        _assert_stop(result)
        first_angle = config.dw * config.dt * config.dt * .2
        expected = extent - config.half_offset * math.cos(first_angle) - config.radius
        assert result[1].clearance_m == pytest.approx(expected - config.wall_step,
                                                     abs=1e-12, rel=0.)
    finally:
        shield.destroy(world)


@pytest.mark.parametrize("capsule", [False, True])
@pytest.mark.parametrize("hardened", [False, True])
def test_randomized_direct_ffi_infeasible_always_stops(native, capsule, hardened):
    random = Random(310021)
    seen = set()
    for index in range(160):
        config = _config(capsule)
        obstacle = (random.uniform(-.3, 2.), random.uniform(-1., 1.),
                    random.uniform(-3., 1.), random.uniform(-2., 2.), .3)
        count = (64, 65, 100, 128)[index % 4]
        result = _call(native, config, _padded_obstacles(obstacle, count),
                       velocity=(random.random(), random.uniform(-1., 1.)),
                       command=(random.random(), random.uniform(-1., 1.)),
                       hardened=hardened, speed_factor=random.uniform(.1, 1.))
        assert result[0]
        seen.add(result[1].infeasible)
        if result[1].infeasible:
            _assert_stop(result)
    assert seen == {0, 1}


@pytest.mark.parametrize("hardened", [False, True])
def test_zero_time_step_is_invalid(native, hardened):
    config = _config()
    config.dt = 0.
    _assert_stop(_call(native, config, hardened=hardened))


def test_all_small_feasible_reference_entries_bit_exact(native):
    ref_env = os.environ.get("AMR_SHIELD_REFERENCE_JSON")
    ref_path = Path(ref_env) if ref_env else REFERENCE
    if not ref_path.is_file():
        pytest.skip("External scratch shield reference corpus not present in this environment")
    raw = ref_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == REFERENCE_SHA256
    corpus = json.loads(raw)
    cases = [case for case in corpus["feasible_reference"] if len(case["obstacles"]) <= 64]
    assert len(cases) == 72
    for index, case in enumerate(cases):
        result = _call(
            native, ShieldConfig(*case["config"]), case["obstacles"], pose=case["pose"],
            velocity=case["velocity"], command=case["command"], hardened=case["hardened"],
            obs_pos_std=.01, obs_vel_std=.02, info_delay_s=.04,
        )
        assert _bits(result) == case["result"], (index, case, _bits(result))
    assert hashlib.sha256(ref_path.read_bytes()).hexdigest() == REFERENCE_SHA256
