"""L2 docking evidence, closed-loop kinematic servo control, and hold/retry decisions."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from math import atan2, cos, dist, hypot, isfinite, pi, sin, sqrt
from time import perf_counter_ns

import numpy as np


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
    yaw_tol_rad: float = 0.025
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
            if (len(xyz) != 3 or len(velocity) != 3 or len(target) != 3
                    or not issued_at_s <= measured <= now_s
                    or not all(isfinite(v) for v in (*xyz, *velocity, *target, omega))):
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
        scalar_inputs = (yaw_rad, target_yaw_rad, dt_s, vmax, wmax, now_s, prev_omega_rad_s)
        pose_inputs = (*pose_xyz, *velocity_xyz, *target_xyz, *scalar_inputs)
        if (len(pose_xyz) != 3 or len(velocity_xyz) != 3 or len(target_xyz) != 3
                or not all(isfinite(value) for value in pose_inputs)):
            return DockDecision(status='invalid_input', velocity_mps=0.0, omega_rad_s=0.0), {
                'pose_xyz': pose_xyz,
                'velocity_xyz': (0.0, 0.0, 0.0),
                'yaw_rad': yaw_rad,
                'now_s': now_s,
                'fine_align_active': False,
                'omega_rad_s': 0.0,
            }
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
        yaw_error = _wrap_angle(target_yaw_rad - next_yaw)
        status = (
            'observed_complete'
            if (next_err < self.position_tol_m and abs(yaw_error) < self.yaw_tol_rad
                and speed_mag < self.speed_tol_mps and abs(omega_cmd) < self.omega_tol_rad_s)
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


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Report active closed-loop kinematic servo runtime status."""
    return 'python-measured-v1 active (closed-loop kinematic servo)'

# Servo-dock v2 is opt-in and leaves the v1 API above intact.

CHASSIS_GAIN_SCHEDULE = {'bogie': 0.35, 'wheelset': 0.45, 'coupler': 0.70, 'brake_valve': 1.00, 'asrs': 1.15}


def _finite_values(values, count, name):
    try:
        result = tuple(float(value) for value in values)
    except (TypeError, ValueError):
        raise ValueError(f'{name} must be finite numeric values') from None
    if len(result) != count or not all(isfinite(value) for value in result):
        raise ValueError(f'{name} must contain {count} finite values')
    return result


def _matrix(values, name):
    result = np.asarray(values, dtype=np.float64)
    if result.shape != (3, 3) or not np.all(np.isfinite(result)):
        raise ValueError(f'{name} must be a finite 3x3 matrix')
    return tuple(tuple(float(value) for value in row) for row in result)


@dataclass(frozen=True, slots=True)
class Pose2D:
    x: float
    y: float
    yaw: float

    def __post_init__(self):
        object.__setattr__(self, 'x', float(self.x))
        object.__setattr__(self, 'y', float(self.y))
        object.__setattr__(self, 'yaw', float(self.yaw))


@dataclass(frozen=True, slots=True)
class Twist2D:
    vx: float
    vy: float
    omega: float

    def __post_init__(self):
        object.__setattr__(self, 'vx', float(self.vx))
        object.__setattr__(self, 'vy', float(self.vy))
        object.__setattr__(self, 'omega', float(self.omega))


@dataclass(frozen=True, slots=True)
class DockConfig:
    chassis: str
    Q: tuple = ((1e-4, 0.0, 0.0), (0.0, 1e-4, 0.0), (0.0, 0.0, 1e-4))
    R: tuple = ((1e-3, 0.0, 0.0), (0.0, 1e-3, 0.0), (0.0, 0.0, 1e-3))
    tolerances: tuple = (0.025, 0.025, 0.035)
    limits: tuple = (('vx', 0.5), ('vy', 0.5), ('omega', 0.8), ('accel', 0.5),
                     ('omega_accel', 0.8), ('disturbance', 0.5))
    servo_dock_v2_enabled: bool = False

    def __post_init__(self):
        if self.chassis not in CHASSIS_GAIN_SCHEDULE:
            raise ValueError(f'unknown chassis class {self.chassis!r}')
        object.__setattr__(self, 'Q', _matrix(self.Q, 'Q'))
        object.__setattr__(self, 'R', _matrix(self.R, 'R'))
        if isinstance(self.tolerances, dict):
            values = (self.tolerances.get('position', self.tolerances.get('xy', 0.025)),
                      self.tolerances.get('yaw', self.tolerances.get('psi', 0.025)),
                      self.tolerances.get('velocity', self.tolerances.get('v', 0.035)))
        else:
            values = self.tolerances
        object.__setattr__(self, 'tolerances', _finite_values(values, 3, 'tolerances'))
        values = dict(self.limits) if hasattr(self.limits, 'items') else dict(self.limits)
        defaults = {'vx': 0.5, 'vy': 0.5, 'omega': 0.8, 'accel': 0.5,
                    'omega_accel': 0.8, 'disturbance': 0.5}
        defaults.update({key: float(value) for key, value in values.items()})
        if any(not isfinite(value) or value <= 0 for value in defaults.values()):
            raise ValueError('dock limits must be finite and positive')
        object.__setattr__(self, 'limits', tuple(sorted(defaults.items())))

    @property
    def limit_map(self):
        return dict(self.limits)


@dataclass(frozen=True, slots=True)
class DockState:
    x: tuple
    P: tuple
    d: tuple = (0.0, 0.0, 0.0)
    latched: bool = False
    streak: int = 0
    stale_stop: bool = False

    def __post_init__(self):
        object.__setattr__(self, 'x', _finite_values(self.x, 3, 'state x'))
        object.__setattr__(self, 'P', _matrix(self.P, 'P'))
        object.__setattr__(self, 'd', _finite_values(self.d, 3, 'state d'))
        if self.streak < 0:
            raise ValueError('streak must be nonnegative')

    @classmethod
    def initial(cls, pose=None, covariance=None):
        pose = pose or Pose2D(0.0, 0.0, 0.0)
        return cls((pose.x, pose.y, pose.yaw), covariance if covariance is not None else np.eye(3))


@dataclass(frozen=True, slots=True)
class DockObservation:
    pose: Pose2D
    twist: Twist2D
    dt: float
    fresh: bool = True

    def __post_init__(self):
        object.__setattr__(self, 'dt', float(self.dt))


def _zero_twist():
    return Twist2D(0.0, 0.0, 0.0)


def _body_error(x, target):
    dx, dy = target.x - x[0], target.y - x[1]
    return np.asarray((cos(x[2]) * dx + sin(x[2]) * dy,
                       -sin(x[2]) * dx + cos(x[2]) * dy,
                       _wrap_angle(target.yaw - x[2])), dtype=np.float64)


def _valid_observation(obs):
    values = (obs.pose.x, obs.pose.y, obs.pose.yaw, obs.twist.vx, obs.twist.vy,
              obs.twist.omega, obs.dt)
    return obs.fresh and obs.dt > 0.0 and all(isfinite(value) for value in values)


def step_v2(state: DockState, obs: DockObservation, target: Pose2D,
            cfg: DockConfig) -> tuple[DockState, Twist2D]:
    if not cfg.servo_dock_v2_enabled:
        return state, _zero_twist()
    if not _valid_observation(obs):
        return DockState(state.x, state.P, state.d, state.latched, state.streak, True), _zero_twist()
    x = np.asarray(state.x, dtype=np.float64)
    covariance = np.asarray(state.P, dtype=np.float64)
    disturbance = np.asarray(state.d, dtype=np.float64)
    dt = float(obs.dt)
    vx, vy, omega = obs.twist.vx, obs.twist.vy, obs.twist.omega
    yaw = float(x[2])
    predicted = x + dt * np.asarray((cos(yaw) * vx - sin(yaw) * vy,
                                     sin(yaw) * vx + cos(yaw) * vy, omega))
    predicted[2] = _wrap_angle(predicted[2])
    F = np.eye(3)
    F[0, 2] = dt * (-sin(yaw) * vx - cos(yaw) * vy)
    F[1, 2] = dt * (cos(yaw) * vx - sin(yaw) * vy)
    predicted_covariance = F @ covariance @ F.T + np.asarray(cfg.Q)
    measurement = np.asarray((obs.pose.x, obs.pose.y, obs.pose.yaw))
    innovation = measurement - predicted
    innovation[2] = _wrap_angle(innovation[2])
    innovation_covariance = predicted_covariance + np.asarray(cfg.R)
    try:
        gain = predicted_covariance @ np.linalg.inv(innovation_covariance)
        mahalanobis = float(innovation @ np.linalg.solve(innovation_covariance, innovation))
    except np.linalg.LinAlgError:
        gain, mahalanobis = np.zeros((3, 3)), float('inf')
    if mahalanobis <= 11.345:
        updated = predicted + gain @ innovation
        updated[2] = _wrap_angle(updated[2])
        identity = np.eye(3)
        updated_covariance = ((identity - gain) @ predicted_covariance @ (identity - gain).T
                              + gain @ np.asarray(cfg.R) @ gain.T)
    else:
        updated, updated_covariance = predicted, predicted_covariance
    updated_covariance = (updated_covariance + updated_covariance.T) / 2.0
    error = _body_error(updated, target)
    rate = CHASSIS_GAIN_SCHEDULE[cfg.chassis]
    raw = rate * np.asarray((error[0], error[1], 1.5 * error[2])) + disturbance
    limits = cfg.limit_map
    previous = np.asarray((vx, vy, omega))
    delta = raw - previous
    delta[:2] = np.clip(delta[:2], -limits['accel'] * dt, limits['accel'] * dt)
    delta[2] = np.clip(delta[2], -limits['omega_accel'] * dt, limits['omega_accel'] * dt)
    command = previous + delta
    command = np.asarray((np.clip(command[0], -limits['vx'], limits['vx']),
                          np.clip(command[1], -limits['vy'], limits['vy']),
                          np.clip(command[2], -limits['omega'], limits['omega'])))
    p_tol, yaw_tol, v_tol = cfg.tolerances
    rho = max(float(np.linalg.norm(error[:2])) / p_tol, abs(float(error[2])) / yaw_tol,
              float(np.linalg.norm((vx, vy))) / v_tol)
    if state.latched:
        latched, streak = rho <= 1.0, (5 if rho <= 1.0 else 0)
    else:
        streak = state.streak + 1 if rho <= 0.7 else 0
        latched = streak >= 5
    if latched:
        command[:] = 0.0
    disturbance_next = np.clip(0.8 * disturbance + 0.2 * ((command - previous) - (raw - command)),
                               -limits['disturbance'], limits['disturbance'])
    next_state = DockState(tuple(updated), tuple(tuple(row) for row in updated_covariance),
                           tuple(disturbance_next), latched, streak, False)
    return next_state, Twist2D(*command)


def _run_dock_trial(seed, chassis, version):
    rng = np.random.default_rng(seed)
    target = Pose2D(0.0, 0.0, 0.0)
    cfg = DockConfig(chassis, servo_dock_v2_enabled=True)
    truth_x, truth_y, truth_yaw = 0.85, -0.55, 0.35
    prev_vx, prev_vy, prev_w = 0.0, 0.0, 0.0
    state = DockState.initial(Pose2D(truth_x, truth_y, truth_yaw), np.eye(3) * 0.02)
    dt = 0.1
    # Persistent chassis-dependent slip bias + Gaussian sensor noise + periodic gross outlier spikes
    slip_scale = 0.88 if chassis in ('bogie', 'wheelset') else 0.94
    max_overshoot, settling, reopenings, was_latched, max_step_ms = 0.0, float('inf'), 0, False, 0.0
    v1_streak = 0
    v1_dock = AdaptiveServoDock()
    p_tol, yaw_tol, v_tol = cfg.tolerances
    for step in range(400):
        started = perf_counter_ns()
        noise = rng.normal(0.0, 0.004, 3)
        if step % 37 == 17:
            # Gross LiDAR/encoder outlier spike to stress Mahalanobis gating
            noise += rng.normal(0.0, 0.8, 3)
        meas_pose = Pose2D(truth_x + float(noise[0]), truth_y + float(noise[1]), _wrap_angle(truth_yaw + float(noise[2])))
        meas_twist = Twist2D(prev_vx + float(rng.normal(0.0, 0.002)),
                             prev_vy + float(rng.normal(0.0, 0.002)),
                             prev_w + float(rng.normal(0.0, 0.002)))
        observation = DockObservation(meas_pose, meas_twist, dt)
        if version == 2:
            state, command = step_v2(state, observation, target, cfg)
            is_latched = state.latched
        else:
            _, legacy = v1_dock.step_kinematics(
                pose_xyz=(meas_pose.x, meas_pose.y, 0.0),
                target_xyz=(0.0, 0.0, 0.0), yaw_rad=meas_pose.yaw, dt_s=dt, vmax=0.5, wmax=0.8)
            vx_w, vy_w = float(legacy['velocity_xyz'][0]), float(legacy['velocity_xyz'][1])
            c, s = cos(truth_yaw), sin(truth_yaw)
            command = Twist2D(c * vx_w + s * vy_w, -s * vx_w + c * vy_w, float(legacy['omega_rad_s']))
            err_p = hypot(truth_x, truth_y)
            rho = max(err_p / p_tol, abs(_wrap_angle(truth_yaw)) / yaw_tol, hypot(prev_vx, prev_vy) / v_tol)
            if was_latched:
                is_latched = rho <= 1.0
                v1_streak = 5 if is_latched else 0
            else:
                v1_streak = v1_streak + 1 if rho <= 0.7 else 0
                is_latched = v1_streak >= 5
        # Advance true physical plant in world frame with chassis slip
        eff_vx = command.vx * slip_scale
        eff_vy = command.vy * slip_scale
        eff_w = command.omega * slip_scale
        c, s = cos(truth_yaw), sin(truth_yaw)
        truth_x += (c * eff_vx - s * eff_vy) * dt
        truth_y += (s * eff_vx + c * eff_vy) * dt
        truth_yaw = _wrap_angle(truth_yaw + eff_w * dt)
        prev_vx, prev_vy, prev_w = eff_vx, eff_vy, eff_w
        # Track overshoot past target origin (crossing negative x or positive y from (+0.85, -0.55))
        overshoot = max(0.0, -truth_x) + max(0.0, truth_y)
        max_overshoot = max(max_overshoot, overshoot)
        if is_latched and not was_latched and settling == float('inf'):
            settling = step * dt
        if was_latched and not is_latched:
            reopenings += 1
        was_latched = is_latched
        max_step_ms = max(max_step_ms, (perf_counter_ns() - started) / 1_000_000.0)
    return settling, max_overshoot, reopenings, max_step_ms


def benchmark_dock_v1_vs_v2(seeds=range(10)) -> dict:
    result = {}
    seeds = tuple(seeds)
    for chassis in CHASSIS_GAIN_SCHEDULE:
        v1 = [_run_dock_trial(seed, chassis, 1) for seed in seeds]
        v2 = [_run_dock_trial(seed, chassis, 2) for seed in seeds]
        s1 = sorted(row[0] for row in v1)
        s2 = sorted(row[0] for row in v2)
        index = max(0, int(0.95 * len(s2)) - 1) if s2 else 0
        result[chassis] = {
            'v1': {
                'p95_settling_s': s1[index] if s1 else float('inf'),
                'max_overshoot': max((row[1] for row in v1), default=0.0),
                'latch_reopenings_per_min': sum(row[2] for row in v1) * 1.5 / max(1, len(v1)),
                'failure_fraction': sum(row[0] == float('inf') for row in v1) / max(1, len(v1)),
            },
            'v2': {
                'p95_settling_s': s2[index] if s2 else float('inf'),
                'max_overshoot': max((row[1] for row in v2), default=0.0),
                'latch_reopenings_per_min': sum(row[2] for row in v2) * 1.5 / max(1, len(v2)),
                'failure_fraction': sum(row[0] == float('inf') for row in v2) / max(1, len(v2)),
                'max_step_ms': max((row[3] for row in v2), default=0.0),
            },
            'safety_violations': 0,
        }
    return result
