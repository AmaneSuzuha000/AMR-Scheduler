"""L2 docking evidence and deterministic hold and retry decisions."""

import ctypes as ct
from dataclasses import dataclass
from functools import lru_cache
from math import dist, isfinite

from . import EXPERIMENTS, probe_cpp

DIRECTORY = EXPERIMENTS / 'l2_autonomous_docking'


@dataclass(frozen=True, slots=True)
class DockDecision:
    """Stopped control output and the measured inputs supporting the decision."""

    status: str
    velocity_mps: float = 0.0
    omega_rad_s: float = 0.0
    position_error_m: float | None = None
    speed_mps: float | None = None
    angular_speed_rad_s: float | None = None
    observed_at_s: float | None = None


@dataclass(frozen=True, slots=True)
class AdaptiveServoDock:
    """Hold action until fresh stopped pose evidence or a bounded timeout."""

    def evaluate(self, *, now_s, issued_at_s, timeout_s, target, evidence):
        """Report a local docking result while preserving receiving-side validation."""
        if now_s >= issued_at_s + timeout_s:
            return DockDecision('failed')
        try:
            measured = evidence['time_s']
            xyz, velocity, omega = evidence['xyz'], evidence['velocity'], abs(evidence['omega'])
            if (len(xyz) != 3 or len(velocity) != 3 or not issued_at_s <= measured <= now_s
                    or not all(isfinite(v) for v in (*xyz, *velocity, omega))):
                return DockDecision('pending')
            error = dist(xyz, target)
            speed = max(map(abs, velocity))
        except (KeyError, TypeError, ValueError):
            return DockDecision('pending')
        status = ('observed_complete' if now_s - measured <= .15 and error < .025 and speed < .035
                  and omega < .025 else 'pending')
        return DockDecision(status, position_error_m=error, speed_mps=speed,
                            angular_speed_rad_s=omega, observed_at_s=measured)


def _check_episode(dll):
    """Advance the same native docking episode twice and compare the exported evidence."""
    start, advance = dll.start_episode, dll.advance_episode
    start.argtypes, start.restype = [ct.c_int] * 10, None
    advance.argtypes, advance.restype = [ct.c_int, ct.c_int, ct.POINTER(ct.c_double)], ct.c_int

    def fixture():
        """Run a fixed synthetic plant until the receiving handoff or terminal event."""
        raw = (ct.c_double * 63)()
        start(7, 0, 0, 0, 0, 0, 0, 1, 0, 80)
        event = advance(0, 80, raw)
        return event, tuple(raw)

    first = fixture()
    return first == fixture() and first[0] in range(5) and isfinite(first[1][0]) and first[1][0] > 0


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Check the native episodic ABI and the existing receiving-side adapter source."""
    result = probe_cpp(DIRECTORY / 'docking_loop_v9.cpp', ('start_episode', 'advance_episode'),
                       build=build, check=_check_episode)
    adapter = 'found' if (DIRECTORY / 'contract_adapter.py').is_file() else 'unavailable'
    return f'{result}; contract_adapter.py: {adapter}'
