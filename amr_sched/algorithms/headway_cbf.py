"""L2 temporal headway checks and the optional native metric shield."""

import ctypes as ct
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
import os

from . import EXPERIMENTS, ROOT, probe_cpp

SOURCE = EXPERIMENTS / 'l2_headway_separation' / 'control_kernel_v9.cpp'
DLL = ROOT / 'crates' / 'adaptive_traffic_core' / 'target' / 'release' / (
    'adaptive_traffic_core.dll' if os.name == 'nt' else 'libadaptive_traffic_core.so')


@dataclass(frozen=True, slots=True)
class ResourceState:
    """Current exclusive occupancy, clearance time and required headway."""

    resource: str
    occupant: str | int | None = None
    cleared_at_s: float | None = None
    last_owner: str | int | None = None
    headway_s: float = 0
    reserved: bool = True


@dataclass(frozen=True, slots=True)
class HeadwayCBF:
    """Fail closed on invalid, conflicting or unreserved temporal motion."""

    def allows(self, owner, now_s, resources):
        """Check every swept resource before publishing any grant or occupancy."""
        return bool(owner is not None and isfinite(now_s) and resources and all(
            state.reserved and state.occupant is None and isfinite(state.headway_s) and state.headway_s >= 0
            and (state.cleared_at_s is None or (
                isfinite(state.cleared_at_s) and state.cleared_at_s <= now_s
                and (state.last_owner == owner or now_s >= state.cleared_at_s + state.headway_s)))
            for state in resources))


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


class MetricShield:
    """Native metric filter for planar simulation samples with explicit world bounds."""

    def __init__(self, path=DLL):
        """Validate required exports and bind the typed Rust ABI."""
        library = ct.CDLL(str(path))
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

    def evaluate(self, *, bounds, config, pose, velocity, command, obstacles=(), boxes=()):
        """Filter candidate velocity against a bounded world and current samples."""
        if not (len(bounds) == 4 and len(pose) == 3 and len(velocity) == len(command) == 2
                and bounds[0] < bounds[2] and bounds[1] < bounds[3]
                and all(isfinite(x) for x in (*bounds, *pose, *velocity, *command))):
            raise ValueError('Invalid native shield inputs')
        circles = (Circle * len(obstacles))(*obstacles)
        packed_boxes = (ct.c_double * (4 * len(boxes)))(*(x for box in boxes for x in box))
        world = self.create(1, *bounds, 1.0, packed_boxes, len(boxes), None, 0)
        if not world:
            raise RuntimeError('Native shield world allocation failed')
        try:
            result = ShieldResult()
            if not self.filter(world, ct.byref(config), *pose, *velocity, *command, circles, len(circles),
                               0, 0, 0, 0, 0, 0, 1, 0, 1, ct.byref(result)):
                raise RuntimeError('Native shield rejected the input')
            return result
        finally:
            self.destroy(world)


def _check_kernel(dll):
    """Execute the C++ swept-kernel self-check."""
    check = dll.check_kernel
    check.argtypes, check.restype = [], ct.c_int
    return check() == 0


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Execute the Rust shield and optionally check the C++ research kernel ABI."""
    try:
        shield = MetricShield()
        result = shield.evaluate(bounds=(-10, -10, 10, 10), pose=(0, 0, 0), velocity=(0, 0),
                                 command=(0.2, 0), config=ShieldConfig(.3, 0, 0, .1, .1, 8, .1, 1, 1, 2, 2, .05, .05))
        rust = f'{DLL.name}: atc_shield_filter smoke check passed' if (
            not result.infeasible and isfinite(result.v) and result.v > 0) else 'atc_shield_filter smoke check failed'
    except (OSError, AttributeError, RuntimeError) as exc:
        rust = f'atc_shield_filter unavailable ({type(exc).__name__})'
    cpp = probe_cpp(SOURCE, ('run_episode', 'check_kernel', 'run_stream'), build=build, check=_check_kernel)
    return f'{rust}; {cpp}'
