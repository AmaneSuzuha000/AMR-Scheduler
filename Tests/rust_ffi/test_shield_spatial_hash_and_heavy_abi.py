"""Exact dynamic-grid, world-handle lifetime and additive heavy-envelope regressions."""

from __future__ import annotations

import ctypes as ct
import math
from concurrent.futures import ThreadPoolExecutor
from random import Random

import pytest

from amr_sched.algorithms.headway_cbf import (
    Circle,
    HeadwayCBF,
    HeavyDynamicsConfig,
    HeavyDynamicsParams,
    MetricShield,
    ResourceState,
    ShieldConfig,
    ShieldResult,
)

COUNTS = [0, 1, 16, 17, 64, 65, 100, 128, 256]
BOUNDS = (-50., -50., 50., 50.)


@pytest.fixture(scope="module")
def native():
    with MetricShield() as shield:
        world = shield.create(1, *BOUNDS, 1., None, 0, None, 0)
        assert world
        try:
            yield shield, world
        finally:
            shield.destroy(world)


def config(capsule=False):
    return ShieldConfig(.3, .4 if capsule else 0., capsule, .1, .1, 8, .1,
                        1.5, 1., 2., 2., .05, .05)


def call(native, cfg, obstacles=(), *, pose=(0., 0., 0.), velocity=(.6, .2),
         command=(1., .3), hardened=False, speed_factor=1., heavy=False, params=None):
    shield, world = native
    circles = (Circle * len(obstacles))(*(Circle(*o) for o in obstacles))
    out = ShieldResult()
    args = (world, ct.byref(cfg), *pose, *velocity, *command, circles, len(circles),
            0., 0, 0., 0., .01, .02, speed_factor, .16, hardened, ct.byref(out))
    ok = shield.filter_heavy(*args, None if params is None else ct.byref(params)) if heavy else shield.filter(*args)
    return ok, out


def bits(result):
    ok, out = result
    return ok, out.v.hex(), out.omega.hex(), out.intervened, out.infeasible, out.clearance_m.hex()


def clip(v, low, high):
    return min(max(v, low), high)


def wrap(angle):
    return (angle + math.pi) % math.tau - math.pi


def oracle(cfg, obstacles, pose, velocity, command, hardened, speed_factor):
    """Independent full Python filter, scanning every obstacle at every sample."""
    x, y, theta = pose
    v, w = velocity
    delay = .14 * .16 if hardened and obstacles else 0.
    pos_std = .01 + delay

    def gaps(px, py, th, time):
        offsets = (cfg.half_offset, -cfg.half_offset) if cfg.capsule and cfg.half_offset > 1e-6 else (0.,)
        centers = [(px + math.cos(th) * off, py + math.sin(th) * off) for off in offsets]
        wall = min(min(cx - BOUNDS[0], BOUNDS[2] - cx, cy - BOUNDS[1], BOUNDS[3] - cy)
                   - cfg.radius for cx, cy in centers)
        obs = min([9.] + [math.hypot(ox + vx * time - cx, oy + vy * time - cy)
                         - (cfg.radius + radius) for ox, oy, vx, vy, radius in obstacles
                         for cx, cy in centers])
        return wall, obs

    def margin(vt, wt):
        px, py, th = pose
        pv, pw = velocity
        result = 9.
        for step in range(1, cfg.steps + 1):
            target_v = vt if step == 1 else 0.
            target_w = wt if step <= 2 else 0.
            pv = clip(pv + clip(target_v - pv, -cfg.dv * cfg.dt, cfg.dv * cfg.dt), 0., cfg.vmax)
            pw = clip(pw + clip(target_w - pw, -cfg.dw * cfg.dt, cfg.dw * cfg.dt), -cfg.wmax, cfg.wmax)
            px += pv * math.cos(th) * cfg.dt
            py += pv * math.sin(th) * cfg.dt
            th = wrap(th + pw * cfg.dt)
            time = step * cfg.dt
            wall, obs = gaps(px, py, th, time)
            result = min(result, wall - cfg.wall_gap)
            if obstacles:
                result = min(result, obs - cfg.hard_gap - 1.96 * math.hypot(pos_std, min(time, 1.) * .02))
        return result

    def substeps(vt, wt, factor):
        pv = clip(v + clip(clip(vt, 0., cfg.vmax * factor) - v,
                           -cfg.dv * cfg.dt, cfg.dv * cfg.dt), 0., cfg.vmax)
        pw = clip(w + clip(wt - w, -cfg.dw * cfg.dt, cfg.dw * cfg.dt), -cfg.wmax, cfg.wmax)
        nx, ny = x + pv * math.cos(theta) * cfg.dt, y + pv * math.sin(theta) * cfg.dt
        dtheta = wrap(wrap(theta + pw * cfg.dt) - theta)
        values = [gaps(x + (nx - x) * (k * .2), y + (ny - y) * (k * .2),
                       wrap(theta + dtheta * (k * .2)), k * .2 * cfg.dt) for k in range(1, 6)]
        return min([9.] + [a for a, _ in values]), min([9.] + [b for _, b in values])

    def swept(vt, wt):
        a = substeps(vt, wt, speed_factor)
        b = substeps(vt, wt, 1.) if hardened and abs(speed_factor - 1.) >= 1e-5 else a
        return min(a[0], b[0]), min(a[1], b[1])

    def failure(score):
        return 0., 0., 1, 1, score if math.isfinite(score) and score < 0. else -1.

    vr, wr = clip(command[0], 0., cfg.vmax), clip(command[1], -cfg.wmax, cfg.wmax)
    m = margin(vr, wr)
    intervened = 0
    if m < 0.:
        repulse = 0.
        if obstacles:
            near = min(obstacles, key=lambda o: math.hypot(o[0] - x, o[1] - y) - o[4])
            angle = wrap(math.atan2(near[1] - y, near[0] - x) - theta)
            repulse = clip(-1.65 if angle >= 0 else 1.65, -cfg.wmax, cfg.wmax)
        yaw = []
        for value in [wr, 0., repulse, 0., clip(wr + .55, -cfg.wmax, cfg.wmax),
                      clip(wr - .55, -cfg.wmax, cfg.wmax), clip(wr + 1.10, -cfg.wmax, cfg.wmax),
                      clip(wr - 1.10, -cfg.wmax, cfg.wmax), cfg.wmax, -cfg.wmax]:
            if not any(abs(value - old) < 1e-3 for old in yaw):
                yaw.append(value)
        best = -math.inf
        found = None
        for scale in [.80, .55, .30, .12, 0.]:
            for wt in yaw:
                vt = vr * scale if scale > 0. else 0.
                m = margin(vt, wt)
                if m >= 0.:
                    found = vt, wt, m
                    break
                best = max(best, m)
            if found is not None:
                break
        if found is None:
            return failure(best)
        vr, wr, m = found
        intervened = 1
    sw, so = swept(vr, wr)
    req_w, req_o = cfg.wall_step, cfg.obs_step + delay
    if sw >= req_w and (not obstacles or so >= req_o):
        return vr, wr, intervened, 0, m
    best = min(sw - req_w, so - req_o if obstacles else 9.)
    for vt in [.65 * vr, .35 * vr, 0., vr]:
        for wt in [wr, 0., w, -cfg.wmax, cfg.wmax, -.9, .9]:
            cw, co = swept(vt, wt)
            if cw >= req_w and (not obstacles or co >= req_o):
                m = margin(vt, wt)
                if m >= -1e-4:
                    return vt, wt, 1, 0, min(m, cw, co)
            best = max(best, min(cw - req_w, co - req_o if obstacles else 9.))
    return failure(best)


@pytest.mark.parametrize('count', COUNTS)
@pytest.mark.parametrize('layout', ['dense', 'sparse'])
@pytest.mark.parametrize('capsule', [False, True])
@pytest.mark.parametrize('hardened', [False, True])
def test_spatial_hash_full_brute_force_oracle(native, count, layout, capsule, hardened):
    rng = Random(94821 + count)
    cfg = config(capsule)
    for sample in range(5):
        if layout == 'dense':
            obstacles = [(rng.uniform(-8., 8.), rng.uniform(-8., 8.),
                          rng.uniform(-2., 2.), rng.uniform(-2., 2.), rng.uniform(.05, .8))
                         for _ in range(count)]
        else:
            obstacles = [(rng.uniform(5., 800.), rng.uniform(-400., 400.),
                          rng.uniform(-.5, .5), rng.uniform(-.5, .5), rng.uniform(.05, .8))
                         for _ in range(count)]
            if count:
                obstacles[-1] = (5. + sample * .4, .3, -.1, .03, .35)
        pose = (rng.uniform(-.2, .2), rng.uniform(-.2, .2), rng.uniform(-1., 1.))
        velocity = (rng.uniform(0., 1.), rng.uniform(-.5, .5))
        command = (rng.uniform(.2, 1.5), rng.uniform(-1., 1.))
        factor = .35 if sample % 2 else 1.
        expected = oracle(cfg, obstacles, pose, velocity, command, hardened, factor)
        ok, actual = call(native, cfg, obstacles, pose=pose, velocity=velocity,
                          command=command, hardened=hardened, speed_factor=factor)
        assert ok
        assert (actual.intervened, actual.infeasible) == expected[2:4]
        assert (actual.v, actual.omega, actual.clearance_m) == pytest.approx(
            (expected[0], expected[1], expected[4]), abs=1e-12, rel=0.)


def evaluate(shield, **kwargs):
    return shield.evaluate(bounds=kwargs.pop('bounds', BOUNDS), config=config(),
                           pose=(0., 0., 0.), velocity=(.6, .2), command=(1., .3), **kwargs)


def test_cache_10000_evaluations():
    with MetricShield() as shield:
        results = [evaluate(shield).v.hex() for _ in range(10000)]
        assert len(set(results)) == 1
        assert shield.cache_stats() == dict(hits=9999, misses=1, evictions=0,
                                           active_handles=1, max_entries=16)
        stats = shield.cache_stats()
        stats['active_handles'] = 900
        assert shield.cache_stats()['active_handles'] == 1
    shield.close()
    assert shield.cache_stats()['active_handles'] == 0
    with pytest.raises(RuntimeError, match='closed'):
        evaluate(shield)


def test_cache_lru_evictions_and_geometry_normalization():
    with MetricShield(max_world_cache=4) as shield:
        for i in range(20):
            evaluate(shield, bounds=(-50., -50., 50. + i, 50.))
            assert shield.cache_stats()['active_handles'] <= 4
        assert shield.cache_stats()['evictions'] == 16
        evaluate(shield, bounds=[-50, -50, 69, 50])
        assert shield.cache_stats()['hits'] == 1
        # Refresh the oldest entry, then verify the next oldest is evicted.
        evaluate(shield, bounds=(-50., -50., 66., 50.))
        evaluate(shield, bounds=(-50., -50., 80., 50.))
        before = shield.cache_stats()
        evaluate(shield, bounds=(-50., -50., 66., 50.))
        assert shield.cache_stats()['hits'] == before['hits'] + 1
        evaluate(shield, bounds=(-50., -50., 67., 50.))
        assert shield.cache_stats()['misses'] == before['misses'] + 1
    assert shield.cache_stats()['active_handles'] == 0


def test_cache_concurrent_8_by_250_calls():
    with MetricShield(max_world_cache=4) as shield:
        def worker(_):
            outputs = []
            for i in range(250):
                out = evaluate(shield, bounds=(-50., -50., 50. + i % 7, 50.))
                outputs.append((out.v.hex(), out.omega.hex(), out.clearance_m.hex()))
            return outputs
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(worker, range(8)))
        assert all(result == results[0] for result in results)
        assert shield.cache_stats()['hits'] + shield.cache_stats()['misses'] == 2000
        assert shield.cache_stats()['active_handles'] == 4
    assert shield.cache_stats()['active_handles'] == 0


@pytest.mark.parametrize('boxes', [[(1., 2., math.nan, 4.)], [(3., 2., 1., 4.)], [(1., 2.)]])
def test_invalid_geometry_does_not_enter_cache(boxes):
    with MetricShield() as shield:
        assert evaluate(shield, boxes=boxes).infeasible
        assert shield.cache_stats()['misses'] == 0


@pytest.mark.parametrize('capacity', [0, -1, 1.5, True])
def test_invalid_cache_capacity(capacity):
    with pytest.raises(ValueError):
        MetricShield(max_world_cache=capacity)


@pytest.mark.parametrize('count', COUNTS)
@pytest.mark.parametrize('hardened', [False, True])
def test_heavy_null_exact_legacy(native, count, hardened):
    obstacles = [(5. + i, .1, -.1, .01, .3) for i in range(count)]
    cfg = config(True)
    assert bits(call(native, cfg, obstacles, hardened=hardened)) == bits(
        call(native, cfg, obstacles, hardened=hardened, heavy=True))


def heavy_config():
    return HeavyDynamicsConfig(1500., 4000., .35, 1.8, .15, 1.6)


def test_heavy_load_brakes_earlier(native):
    cfg = config()
    heavy = HeavyDynamicsParams(1500., 4000., .35, 1.8, .15, 1.6)
    witness = []
    for distance in [3., 2., 1.5, 1.2, 1., .9]:
        obstacles = [(distance, 0., 0., 0., .3)]
        nominal = call(native, cfg, obstacles, velocity=(1., 0.), command=(1.5, 0.))[1]
        loaded = call(native, cfg, obstacles, velocity=(1., 0.), command=(1.5, 0.), heavy=True, params=heavy)[1]
        assert loaded.v <= nominal.v
        witness.append(loaded.v < nominal.v)
    assert any(witness)
    with MetricShield() as shield:
        unloaded = evaluate(shield, obstacles=[(1.1, 0., 0., 0., .3)])
        loaded = evaluate(shield, obstacles=[(1.1, 0., 0., 0., .3)], heavy_dynamics=heavy_config())
        assert loaded.v < unloaded.v
        assert loaded.v == evaluate(shield, obstacles=[(1.1, 0., 0., 0., .3)], heavy_dynamics=heavy).v


@pytest.mark.parametrize('field,invalid', [
    ('base_mass_kg', 0.), ('base_mass_kg', -1.), ('payload_mass_kg', -1.),
    ('mu_friction', 0.), ('mu_friction', -1.), ('brake_decel_loaded_mps2', 0.),
    ('brake_decel_loaded_mps2', -1.), ('brake_latency_s', -.1), ('yaw_inertia_scale', .99),
] + [(field, value) for field, _ in HeavyDynamicsParams._fields_ for value in [math.nan, math.inf, -math.inf]])
def test_invalid_heavy_fail_closed(native, field, invalid):
    params = HeavyDynamicsParams(1500., 4000., .35, 1.8, .15, 1.6)
    setattr(params, field, invalid)
    ok, out = call(native, config(), heavy=True, params=params)
    assert not ok
    assert (out.v, out.omega, out.intervened, out.infeasible, out.clearance_m) == (0., 0., 1, 1, -1.)
    with MetricShield() as shield:
        assert evaluate(shield, heavy_dynamics=params).infeasible
        assert shield.cache_stats()['active_handles'] == 0
    values = {name: getattr(params, name) for name, _ in HeavyDynamicsParams._fields_}
    with pytest.raises(ValueError):
        HeavyDynamicsConfig(**values)


@pytest.mark.parametrize('params', [
    HeavyDynamicsParams(1.7e308, 1.7e308, .35, 1.8, .15, 1.6),
    HeavyDynamicsParams(1500., 4000., 1.7e308, 1.8, .15, 1.6),
    HeavyDynamicsParams(1e-300, 1e300, .35, 1.8, .15, 1.6),
])
def test_heavy_derived_nonfinite_or_zero_decel(native, params):
    ok, out = call(native, config(), heavy=True, params=params)
    assert not ok and out.infeasible and out.v == out.omega == 0.


def test_headway_passes_optional_heavy_dynamics():
    class Recorder:
        def evaluate(self, **kwargs):
            self.kwargs = kwargs
            return ShieldResult(.2, 0., 0, 0, 1.)
    recorder = Recorder()
    cbf = HeadwayCBF(metric_shield=recorder)
    state = dict(bounds=BOUNDS, config=config(), pose=(0., 0., 0.),
                 velocity=(0., 0.), command=(.2, 0.))
    cbf.evaluate('ego', 1., [ResourceState('r')], planar_state=state)
    assert 'heavy_dynamics' not in recorder.kwargs
    state['heavy_dynamics'] = heavy_config()
    cbf.evaluate('ego', 1., [ResourceState('r')], planar_state=state)
    assert recorder.kwargs['heavy_dynamics'] is state['heavy_dynamics']


@pytest.mark.parametrize('failure', ['squared_speed', 'latency', 'zero_nominal_decel'])
def test_heavy_padding_overflow_fails_closed(native, failure):
    cfg = config()
    heavy = HeavyDynamicsParams(1500., 4000., .35, 1.8, .15, 1.6)
    velocity = (.6, .2)
    if failure == 'squared_speed':
        velocity = (1e200, 0.)
    elif failure == 'latency':
        heavy.brake_latency_s = 1.7e308
        velocity = (2., 0.)
    else:
        cfg.dv = 0.
    _, out = call(native, cfg, velocity=velocity, heavy=True, params=heavy)
    assert out.infeasible and out.v == out.omega == 0.
    assert math.isfinite(out.clearance_m) and out.clearance_m < 0.


def test_cache_real_handle_destruction_accounting():
    shield = MetricShield(max_world_cache=4)
    create, destroy = shield.create, shield.destroy
    live = set()
    destroyed = []

    def tracked_create(*args):
        handle = create(*args)
        assert handle and handle not in live
        live.add(handle)
        return handle

    def tracked_destroy(handle):
        assert handle in live
        live.remove(handle)
        destroyed.append(handle)
        destroy(handle)

    shield.create, shield.destroy = tracked_create, tracked_destroy
    try:
        for i in range(20):
            evaluate(shield, bounds=(-50., -50., 50. + i, 50.))
            assert len(live) == shield.cache_stats()['active_handles'] <= 4
        assert len(destroyed) == 16
    finally:
        shield.close()
    assert not live and len(destroyed) == 20
    shield.close()
    assert len(destroyed) == 20


def test_cache_boxes_key_and_legacy_only_dll_behavior():
    with MetricShield(max_world_cache=4) as shield:
        first = evaluate(shield, boxes=[(10., 10., 11., 11.)])
        second = evaluate(shield, boxes=[[10, 10, 11, 11]])
        assert first.v == second.v
        assert shield.cache_stats()['misses'] == shield.cache_stats()['hits'] == 1
        evaluate(shield, boxes=[(12., 10., 13., 11.)])
        assert shield.cache_stats()['active_handles'] == 2
        shield.filter_heavy = None
        assert not evaluate(shield).infeasible
        assert evaluate(shield, heavy_dynamics=heavy_config()).infeasible
