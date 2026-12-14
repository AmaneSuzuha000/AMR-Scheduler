"""L2 temporal headway checks, platoon corridor separation, and live native metric shield."""

from __future__ import annotations

import ctypes as ct
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from math import isfinite
from pathlib import Path
from typing import Any

from . import ROOT

_DLL_NAME = 'adaptive_traffic_core.dll' if os.name == 'nt' else 'libadaptive_traffic_core.so'
_DLL_ROOT = ROOT / 'crates'
DLL = Path(os.environ.get('AMR_ADAPTIVE_TRAFFIC_CORE_PATH', _DLL_ROOT / 'target' / 'release')) / _DLL_NAME
if not DLL.exists():
    DLL = _DLL_ROOT / 'adaptive_traffic_core' / 'target' / 'release' / _DLL_NAME


@dataclass(frozen=True, slots=True)
class ResourceState:
    """Current occupancy, headway separation, and directional corridor metadata."""

    resource: str
    occupant: str | int | None = None
    cleared_at_s: float | None = None
    last_owner: str | int | None = None
    headway_s: float = 0
    reserved: bool = True
    allow_following: bool = False
    direction: int = 0
    active_directions: frozenset[int] = frozenset()
    last_entry_s: float | None = None


@dataclass(frozen=True, slots=True)
class HeadwayDecision:
    """Outcome of temporal headway verification and optional planar CBF filtering."""

    allowed: bool
    filtered_v: float | None = None
    filtered_omega: float | None = None
    intervened: bool = False
    infeasible: bool = False
    clearance_m: float | None = None
    temporal_violation: bool = False


def _default_audit() -> dict[str, Any]:
    return {
        'checks': 0,
        'denials': 0,
        'follow_checks': 0,
        'native_calls': 0,
        'native_interventions': 0,
        'native_infeasible_blocks': 0,
        'min_clearance_m': None,
    }


@dataclass(frozen=True, slots=True)
class HeadwayCBF:
    """Fail closed on invalid/conflicting leases and optionally verify planar CBF geometry."""

    metric_shield: Any | None = field(default=None, compare=False)
    _audit: dict[str, Any] = field(default_factory=_default_audit, repr=False, compare=False)

    def evaluate(self, owner, now_s, resources, *, planar_state=None) -> HeadwayDecision:
        """Verify temporal leases/headway and return the filtered native CBF decision."""
        self._audit['checks'] += 1
        if owner is None or not isfinite(now_s) or not resources:
            self._audit['denials'] += 1
            return HeadwayDecision(allowed=False, temporal_violation=True)

        for state in resources:
            if not state.reserved or not isfinite(state.headway_s) or state.headway_s < 0:
                self._audit['denials'] += 1
                return HeadwayDecision(allowed=False, temporal_violation=True)
            if state.allow_following:
                self._audit['follow_checks'] += 1
                if state.occupant is not None:
                    self._audit['denials'] += 1
                    return HeadwayDecision(allowed=False, temporal_violation=True)
                if state.active_directions - {state.direction}:
                    self._audit['denials'] += 1
                    return HeadwayDecision(allowed=False, temporal_violation=True)
                if state.last_entry_s is not None and (
                    not isfinite(state.last_entry_s) or now_s < state.last_entry_s + state.headway_s
                ):
                    self._audit['denials'] += 1
                    return HeadwayDecision(allowed=False, temporal_violation=True)
            else:
                if state.occupant is not None:
                    self._audit['denials'] += 1
                    return HeadwayDecision(allowed=False, temporal_violation=True)
                if state.cleared_at_s is not None and not (
                    isfinite(state.cleared_at_s)
                    and state.cleared_at_s <= now_s
                    and (state.last_owner == owner or now_s >= state.cleared_at_s + state.headway_s)
                ):
                    self._audit['denials'] += 1
                    return HeadwayDecision(allowed=False, temporal_violation=True)

        if self.metric_shield is not None and planar_state is not None:
            heavy_options = {}
            if planar_state.get('heavy_dynamics') is not None:
                heavy_options['heavy_dynamics'] = planar_state['heavy_dynamics']
            res = self.metric_shield.evaluate(
                bounds=planar_state['bounds'],
                config=planar_state['config'],
                pose=planar_state['pose'],
                velocity=planar_state['velocity'],
                command=planar_state['command'],
                obstacles=planar_state.get('obstacles', ()),
                boxes=planar_state.get('boxes', ()),
                **heavy_options,
            )
            self._audit['native_calls'] += 1
            intervened = bool(res.intervened) or (res.v, res.omega) != tuple(planar_state['command'])
            infeasible = bool(res.infeasible)
            self._audit['native_interventions'] += int(intervened)
            clearance = float(res.clearance_m) if isfinite(res.clearance_m) else None
            prev_min = self._audit['min_clearance_m']
            if clearance is not None:
                self._audit['min_clearance_m'] = clearance if prev_min is None else min(prev_min, clearance)
            if infeasible:
                self._audit['native_infeasible_blocks'] += 1
                self._audit['denials'] += 1
            decision = HeadwayDecision(
                allowed=not infeasible,
                filtered_v=float(res.v),
                filtered_omega=float(res.omega),
                intervened=intervened,
                infeasible=infeasible,
                clearance_m=clearance,
            )
            self._audit['_last_native_evaluation'] = (
                {
                    'bounds': tuple(planar_state['bounds']),
                    'config': planar_state['config'],
                    'pose': tuple(planar_state['pose']),
                    'velocity': tuple(planar_state['velocity']),
                    'command': tuple(planar_state['command']),
                    'obstacles': tuple(planar_state.get('obstacles', ())),
                    'boxes': tuple(planar_state.get('boxes', ())),
                    **heavy_options,
                },
                decision,
            )
            return decision
        return HeadwayDecision(allowed=True)

    @property
    def last_decision(self) -> HeadwayDecision | None:
        return self._audit.get('_last_decision')

    def allows(self, owner, now_s, resources, *, planar_state=None):
        """Check every swept resource (exclusive or headway-following) and live metric shield."""
        decision = self.evaluate(owner, now_s, resources, planar_state=planar_state)
        self._audit['_last_decision'] = decision
        return decision.allowed

    def audit_summary(self) -> dict[str, Any]:
        """Return live CBF/shield telemetry for inclusion in traffic_audit."""
        return {k: v for k, v in self._audit.items() if not k.startswith('_')} | {
            'native_shield_attached': self.metric_shield is not None
        }


class ShieldConfig(ct.Structure):
    """CShieldConfig layout from adaptive_traffic_core."""

    _fields_ = [('radius', ct.c_double), ('half_offset', ct.c_double), ('capsule', ct.c_uint8),
                ('hard_gap', ct.c_double), ('wall_gap', ct.c_double), ('steps', ct.c_int32),
                *((key, ct.c_double) for key in ('dt', 'vmax', 'wmax', 'dv', 'dw', 'wall_step', 'obs_step'))]


class Circle(ct.Structure):
    """One measured obstacle with planar velocity and a conservative radius."""

    _fields_ = [(key, ct.c_double) for key in ('x', 'y', 'vx', 'vy', 'radius')]


class ShieldResult(ct.Structure):
    """Native bounded velocity and intervention evidence."""

    _fields_ = [('v', ct.c_double), ('omega', ct.c_double), ('intervened', ct.c_uint8),
                ('infeasible', ct.c_uint8), ('clearance_m', ct.c_double)]


class HeavyDynamicsParams(ct.Structure):
    """V1 CHeavyDynamicsParams layout, with SI units for all six fields."""

    _fields_ = [(key, ct.c_double) for key in (
        'base_mass_kg', 'payload_mass_kg', 'mu_friction',
        'brake_decel_loaded_mps2', 'brake_latency_s', 'yaw_inertia_scale',
    )]


def _valid_heavy(params):
    values = [getattr(params, name) for name, _ in HeavyDynamicsParams._fields_]
    return (all(isfinite(value) for value in values)
            and params.base_mass_kg > 0 and params.payload_mass_kg >= 0
            and params.mu_friction > 0 and params.brake_decel_loaded_mps2 > 0
            and params.brake_latency_s >= 0 and params.yaw_inertia_scale >= 1)


@dataclass(frozen=True, slots=True)
class HeavyDynamicsConfig:
    """Simulation-verified braking envelope requiring onsite commissioning calibration."""

    base_mass_kg: float
    payload_mass_kg: float
    mu_friction: float
    brake_decel_loaded_mps2: float
    brake_latency_s: float
    yaw_inertia_scale: float

    def __post_init__(self):
        if not _valid_heavy(self):
            raise ValueError('Invalid heavy-load dynamics')


class MetricShield:
    """Native metric filter with a bounded, lock-protected static-world LRU cache."""

    def __init__(self, path=DLL, max_world_cache: int = 16):
        """Bind the typed ABI and retain at most max_world_cache world handles."""
        if isinstance(max_world_cache, bool) or not isinstance(max_world_cache, int) or max_world_cache < 1:
            raise ValueError('max_world_cache must be a positive integer')
        self._lock = threading.RLock()
        self._world_cache = OrderedDict()
        self._max_world_cache = max_world_cache
        self._cache_hits = self._cache_misses = self._cache_evictions = 0
        self._closed = False
        library = ct.CDLL(str(path))
        self.library_path = Path(library._name).resolve(strict=True)
        d, u8, pointer, size = ct.c_double, ct.c_uint8, ct.c_void_p, ct.c_size_t
        self.create = library.atc_world_create
        self.create.argtypes = [u8, *([d] * 5), ct.POINTER(d), size, ct.POINTER(d), size]
        self.create.restype = pointer
        self.destroy = library.atc_world_destroy
        self.destroy.argtypes, self.destroy.restype = [pointer], None
        self.filter = library.atc_shield_filter
        self.filter.argtypes = [pointer, ct.POINTER(ShieldConfig), *([d] * 7), ct.POINTER(Circle), size,
                                d, u8, *([d] * 6), u8, ct.POINTER(ShieldResult)]
        self.filter.restype = ct.c_bool
        self.filter_heavy = getattr(library, 'atc_shield_filter_heavy', None)
        if self.filter_heavy is not None:
            self.filter_heavy.argtypes = [*self.filter.argtypes, ct.POINTER(HeavyDynamicsParams)]
            self.filter_heavy.restype = ct.c_bool

    def cache_stats(self) -> dict:
        """Return a telemetry snapshot under the same lock used by evaluate/close."""
        with self._lock:
            return dict(hits=self._cache_hits, misses=self._cache_misses,
                        evictions=self._cache_evictions, active_handles=len(self._world_cache),
                        max_entries=self._max_world_cache)

    def close(self):
        """Idempotently release cached worlds and close this shield."""
        with self._lock:
            while self._world_cache:
                _, handle = self._world_cache.popitem(last=False)
                self.destroy(handle)
            self._closed = True

    def __enter__(self):
        with self._lock:
            if self._closed:
                raise RuntimeError('MetricShield is closed')
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def evaluate(self, *, bounds, config, pose, velocity, command, obstacles=(), boxes=(),
                 heavy_dynamics: HeavyDynamicsConfig | HeavyDynamicsParams | None = None):
        """Filter a planar sample, retaining the lock through native handle use."""
        with self._lock:
            if self._closed:
                raise RuntimeError('MetricShield is closed')
            return self._evaluate_locked(bounds=bounds, config=config, pose=pose, velocity=velocity,
                                         command=command, obstacles=obstacles, boxes=boxes,
                                         heavy_dynamics=heavy_dynamics)

    def _evaluate_locked(self, *, bounds, config, pose, velocity, command, obstacles=(), boxes=(),
                         heavy_dynamics=None):
        try:
            bounds = tuple(float(x) for x in bounds)
            boxes = tuple(tuple(float(v) for v in box) for box in boxes)
            if not (len(bounds) == 4 and len(pose) == 3 and len(velocity) == len(command) == 2
                    and bounds[0] < bounds[2] and bounds[1] < bounds[3]
                    and all(isfinite(x) for x in (*bounds, *pose, *velocity, *command))
                    and all(len(box) == 4 and all(isfinite(v) for v in box)
                            and box[0] <= box[2] and box[1] <= box[3] for box in boxes)):
                return ShieldResult(0.0, 0.0, 1, 1, -1.0)
            if len(obstacles) > 4096:
                return ShieldResult(0.0, 0.0, 1, 1, -1.0)
            values = [tuple(getattr(o, name) for name, _ in Circle._fields_)
                      if isinstance(o, Circle) else tuple(float(v) for v in o) for o in obstacles]
            if any(len(o) != 5 or not all(isfinite(v) for v in o) or o[4] < 0 for o in values):
                return ShieldResult(0.0, 0.0, 1, 1, -1.0)
            circles = (Circle * len(values))(*(Circle(*o) for o in values))
        except (TypeError, ValueError, OverflowError):
            return ShieldResult(0.0, 0.0, 1, 1, -1.0)
        heavy = None
        if heavy_dynamics is not None:
            if not isinstance(heavy_dynamics, (HeavyDynamicsConfig, HeavyDynamicsParams)) or not _valid_heavy(heavy_dynamics):
                return ShieldResult(0.0, 0.0, 1, 1, -1.0)
            if self.filter_heavy is None:
                return ShieldResult(0.0, 0.0, 1, 1, -1.0)
            heavy = HeavyDynamicsParams(*(getattr(heavy_dynamics, name)
                                          for name, _ in HeavyDynamicsParams._fields_))
        key = (bounds, boxes)
        world = self._world_cache.get(key)
        if world is not None:
            self._cache_hits += 1
            self._world_cache.move_to_end(key)
        else:
            self._cache_misses += 1
            packed_boxes = (ct.c_double * (4 * len(boxes)))(*(x for box in boxes for x in box))
            world = self.create(1, *bounds, 1.0, packed_boxes, len(boxes), None, 0)
            if not world:
                raise RuntimeError('Native shield world allocation failed')
            self._world_cache[key] = world
            if len(self._world_cache) > self._max_world_cache:
                _, evicted = self._world_cache.popitem(last=False)
                self.destroy(evicted)
                self._cache_evictions += 1
        result = ShieldResult()
        args = (world, ct.byref(config), *pose, *velocity, *command, circles, len(circles),
                0, 0, 0, 0, 0, 0, 1, 0, 1, ct.byref(result))
        ok = self.filter(*args) if heavy is None else self.filter_heavy(*args, ct.byref(heavy))
        if not ok or result.infeasible:
            return ShieldResult(0.0, 0.0, 1, 1, -1.0)
        return result


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Execute the Rust adaptive_traffic_core metric shield smoke check."""
    try:
        shield = MetricShield()
        result = shield.evaluate(bounds=(-10, -10, 10, 10), pose=(0, 0, 0), velocity=(0, 0),
                                 command=(0.2, 0), config=ShieldConfig(.3, 0, 0, .1, .1, 8, .1, 1, 1, 2, 2, .05, .05))
        return f'{DLL.name}: atc_shield_filter smoke check passed' if (
            not result.infeasible and isfinite(result.v) and result.v > 0) else 'atc_shield_filter smoke check failed'
    except (OSError, AttributeError, RuntimeError) as exc:
        return f'atc_shield_filter unavailable ({type(exc).__name__})'
