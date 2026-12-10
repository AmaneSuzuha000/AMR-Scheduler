"""L2 docking evidence, closed-loop kinematic servo control, and hold/retry decisions."""

from __future__ import annotations

import ctypes as ct
from dataclasses import dataclass
from functools import lru_cache
from math import atan2, cos, dist, isfinite, pi, sin, sqrt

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


def _wrap_angle(theta: float) -> float:
    return (theta + pi) % (2.0 * pi) - pi


@dataclass(frozen=True, slots=True)
class AdaptiveServoDock:
    """Hold action until fresh stopped pose evidence, with closed-loop kinematic approach."""

    position_tol_m: float = 0.025
    speed_tol_mps: float = 0.035
    omega_tol_rad_s: float = 0.025
    fine_align_enter_m: float = 0.012
    fine_align_exit_m: float = 0.018
    vel_damping_gain: float = 0.25
    omega_damping_gain: float = 0.20

    def __post_init__(self) -> None:
        if not (0.0 < self.fine_align_enter_m < self.fine_align_exit_m <= self.position_tol_m):
            raise ValueError('Require 0 < fine_align_enter_m < fine_align_exit_m <= position_tol_m')
        if not (0.0 <= self.vel_damping_gain < 1.0 and 0.0 <= self.omega_damping_gain < 1.0):
            raise ValueError('Damping gains must lie in [0, 1)')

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
        status = (
            'observed_complete'
            if (now_s - measured <= 0.15 and error < self.position_tol_m
                and speed < self.speed_tol_mps and omega < self.omega_tol_rad_s)
            else 'pending'
        )
        return DockDecision(
            status, position_error_m=error, speed_mps=speed,
            angular_speed_rad_s=omega, observed_at_s=measured,
        )

    def step_kinematics(
        self,
        *,
        pose_xyz: tuple[float, float, float],
        velocity_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
        yaw_rad: float = 0.0,
        target_xyz: tuple[float, float, float],
        target_yaw_rad: float = 0.0,
        dt_s: float = 0.1,
        vmax: float = 0.5,
        wmax: float = 0.8,
        now_s: float = 0.0,
        fine_align_active: bool = False,
        prev_omega_rad_s: float = 0.0,
    ) -> tuple[DockDecision, dict]:
        """Compute one closed-loop proportional-damped kinematic servo step with dual-threshold hysteresis."""
        dx = target_xyz[0] - pose_xyz[0]
        dy = target_xyz[1] - pose_xyz[1]
        dz = target_xyz[2] - pose_xyz[2]
        err = sqrt(dx * dx + dy * dy + dz * dz)
        planar_err = hypot_xy = sqrt(dx * dx + dy * dy)
        heading_err = _wrap_angle((atan2(dy, dx) if planar_err > 1e-4 else target_yaw_rad) - yaw_rad)

        if fine_align_active:
            in_fine_align = not (err > self.fine_align_exit_m or hypot_xy > self.fine_align_exit_m)
        else:
            in_fine_align = err < self.fine_align_enter_m and hypot_xy < self.fine_align_enter_m

        if in_fine_align:
            v_cmd = 0.0
            yaw_err = _wrap_angle(target_yaw_rad - yaw_rad)
            raw_omega = 1.8 * yaw_err - self.omega_damping_gain * prev_omega_rad_s
            omega_cmd = max(-wmax, min(wmax, raw_omega))
            if abs(yaw_err) < 0.02 and abs(prev_omega_rad_s) < self.omega_tol_rad_s:
                omega_cmd = 0.0
        else:
            align = max(0.0, cos(heading_err))
            v_target = min(vmax, 1.4 * err) * align
            v_proj = velocity_xyz[0] * cos(yaw_rad) + velocity_xyz[1] * sin(yaw_rad)
            v_cmd = max(0.0, min(vmax, v_target - self.vel_damping_gain * max(0.0, v_proj - v_target)))
            raw_omega = 2.2 * heading_err - self.omega_damping_gain * prev_omega_rad_s
            omega_cmd = max(-wmax, min(wmax, raw_omega))

        next_yaw = _wrap_angle(yaw_rad + omega_cmd * dt_s)
        vx = v_cmd * cos(next_yaw)
        vy = v_cmd * sin(next_yaw)
        vz = max(-vmax, min(vmax, 1.4 * dz)) if not in_fine_align else 0.0
        next_xyz = (pose_xyz[0] + vx * dt_s, pose_xyz[1] + vy * dt_s, pose_xyz[2] + vz * dt_s)
        next_vel = (vx, vy, vz)
        next_t = now_s + dt_s
        next_err = dist(next_xyz, target_xyz)
        speed_mag = max(abs(vx), abs(vy), abs(vz))
        status = (
            'observed_complete'
            if next_err < self.position_tol_m and speed_mag < self.speed_tol_mps and abs(omega_cmd) < self.omega_tol_rad_s
            else 'pending'
        )
        decision = DockDecision(
            status=status,
            velocity_mps=v_cmd,
            omega_rad_s=omega_cmd,
            position_error_m=next_err,
            speed_mps=speed_mag,
            angular_speed_rad_s=abs(omega_cmd),
            observed_at_s=next_t,
        )
        next_state = {
            'pose_xyz': next_xyz,
            'velocity_xyz': next_vel,
            'yaw_rad': next_yaw,
            'now_s': next_t,
            'fine_align_active': in_fine_align,
            'omega_rad_s': omega_cmd,
        }
        return decision, next_state

    def simulate_approach(
        self,
        *,
        start_xyz: tuple[float, float, float],
        target_xyz: tuple[float, float, float],
        yaw_rad: float = 0.0,
        target_yaw_rad: float = 0.0,
        dt_s: float = 0.1,
        max_steps: int = 200,
    ) -> tuple[DockDecision, ...]:
        """Run closed-loop kinematic servo steps until observed_complete or max_steps."""
        state = {
            'pose_xyz': start_xyz,
            'velocity_xyz': (0.0, 0.0, 0.0),
            'yaw_rad': yaw_rad,
            'now_s': 0.0,
            'fine_align_active': False,
            'omega_rad_s': 0.0,
        }
        trace: list[DockDecision] = []
        for _ in range(max_steps):
            decision, state = self.step_kinematics(
                pose_xyz=state['pose_xyz'],
                velocity_xyz=state['velocity_xyz'],
                yaw_rad=state['yaw_rad'],
                target_xyz=target_xyz,
                target_yaw_rad=target_yaw_rad,
                dt_s=dt_s,
                now_s=state['now_s'],
                fine_align_active=state['fine_align_active'],
                prev_omega_rad_s=state['omega_rad_s'],
            )
            trace.append(decision)
            if decision.status == 'observed_complete':
                break
        return tuple(trace)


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
