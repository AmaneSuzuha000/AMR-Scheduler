#!/usr/bin/env python3
"""Stage 3 Advanced Real-Robot HIL Validation for AMR-Scheduler <-> Hiwonder JetAuto Pro.

Modes:
- l-dock (Stage 3A): Autonomous L-shaped workshop bay docking cycle:
    A --(0.40m)--> B --(+90 deg)--> C (0.30m bay dock + 1.0s dwell)
      --(reverse 0.30m)--> B --(-90 deg)--> A (reverse 0.40m).
- recover-to-a: Safe reverse recovery along traversed path back to A.
- dynamic-obstacle (Stage 3B): Slow forward run (<= 0.06 m/s) with elevated
    Rust CBF safety margin (hard_gap=0.16m) so a human/box placed ~0.35-0.48m ahead
    triggers live Rust CBF intervention -> 0.00 m/s full hold -> automatic resume
    after obstacle removal -> target docking -> return to A.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_jetauto_amr_hil import (  # noqa: E402
    AdaptiveServoDock,
    JetAutoTcpClient,
    ShieldConfig,
    _resolve_shield,
    _shield_config_jetauto,
)


def _wrap_angle(a: float) -> float:
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def _wait_fresh_preflight(client: JetAutoTcpClient, samples: int = 5) -> tuple[dict, float | None, float | None]:
    last = None
    min_front = float('inf')
    min_left = float('inf')
    collected = 0
    for _ in range(50):
        t = client.telemetry()
        if (
            t.get('odom') is not None
            and t.get('scan') is not None
            and t.get('battery_v') is not None
            and t.get('odom_age_s') is not None and t['odom_age_s'] < 0.25
            and t.get('scan_age_s') is not None and t['scan_age_s'] < 0.40
        ):
            last = t
            mf = t['scan'].get('min_front_m')
            ml = t['scan'].get('min_left_m')
            if mf is not None:
                min_front = min(min_front, float(mf))
            if ml is not None:
                min_left = min(min_left, float(ml))
            collected += 1
            if collected >= samples:
                break
        time.sleep(0.1)
    if last is None:
        raise RuntimeError('Fresh odom/scan/battery telemetry did not arrive within 5.0 s')
    if last['battery_v'] < 10.5:
        raise RuntimeError(f"Battery too low: {last['battery_v']} V < 10.5 V")
    return (
        last,
        round(min_front, 4) if math.isfinite(min_front) else None,
        round(min_left, 4) if math.isfinite(min_left) else None,
    )


def run_stage3a_l_dock(
    client: JetAutoTcpClient,
    forward_m: float,
    bay_m: float,
    out_path: Path,
    host_label: str = '127.0.0.1',
) -> dict:
    if not (0.10 <= forward_m <= 0.60 and 0.10 <= bay_m <= 0.50):
        raise ValueError('Safety bounds: forward_m in [0.10,0.60], bay_m in [0.10,0.50]')

    shield = _resolve_shield()
    scfg = _shield_config_jetauto()
    dock = AdaptiveServoDock(
        position_tol_m=0.03,
        speed_tol_mps=0.03,
        omega_tol_rad_s=0.06,
        fine_align_enter_m=0.015,
        fine_align_exit_m=0.024,
    )

    t0, min_front_init, min_left_init = _wait_fresh_preflight(client, samples=5)
    if min_front_init is not None and min_front_init < forward_m + 0.35:
        raise RuntimeError(f'Front clearance {min_front_init}m < required {forward_m + 0.35:.2f}m')
    if min_left_init is not None and min_left_init < bay_m + 0.35:
        raise RuntimeError(f'Left bay clearance {min_left_init}m < required {bay_m + 0.35:.2f}m')

    ox0, oy0, yaw_a = t0['odom']['x'], t0['odom']['y'], t0['odom']['yaw']
    yaw_bay = _wrap_angle(yaw_a + math.pi / 2.0)

    pt_a = (ox0, oy0)
    pt_b = (ox0 + forward_m * math.cos(yaw_a), oy0 + forward_m * math.sin(yaw_a))
    geofence_r = math.hypot(forward_m, bay_m) + 0.35

    trace: list[dict] = []
    shield_eval_ms: list[float] = []

    def drive_straight(
        leg_name: str,
        target_xy: tuple[float, float],
        axis_yaw: float,
        *,
        reverse: bool = False,
        max_s: float = 18.0,
    ) -> dict:
        ux, uy = math.cos(axis_yaw), math.sin(axis_yaw)
        start_s = time.monotonic()
        reached = False
        stop_reason = 'timeout'
        min_clr = float('inf')
        interventions = 0
        try:
            while time.monotonic() - start_s < max_s:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    stop_reason = 'battery_low'
                    break
                odom = t['odom']
                scan = t['scan']
                disp = math.hypot(odom['x'] - ox0, odom['y'] - oy0)
                if disp > geofence_r:
                    stop_reason = f'geofence_exceeded:{disp:.3f}m'
                    break
                dx = target_xy[0] - odom['x']
                dy = target_xy[1] - odom['y']
                along = dx * ux + dy * uy
                err = math.hypot(dx, dy)
                if (not reverse and along <= 0.020) or (reverse and along >= -0.020) or err <= 0.025:
                    reached = True
                    stop_reason = 'target_reached'
                    break

                yaw_err = _wrap_angle(axis_yaw - odom['yaw'])
                if not reverse:
                    dec, _ = dock.step_kinematics(
                        pose_xyz=(odom['x'], odom['y'], 0.0),
                        velocity_xyz=(odom['vx'], odom['vy'], 0.0),
                        yaw_rad=odom['yaw'],
                        target_xyz=(target_xy[0], target_xy[1], 0.0),
                        target_yaw_rad=axis_yaw,
                        dt_s=0.08,
                        vmax=0.08,
                        wmax=0.20,
                        now_s=time.monotonic() - start_s,
                    )
                    v_des = max(0.035, min(0.08, max(abs(dec.velocity_mps), 0.45 * along)))
                    w_des = max(-0.20, min(0.20, dec.omega_rad_s))
                else:
                    v_des = -max(0.035, min(0.08, 0.45 * abs(along)))
                    w_des = max(-0.20, min(0.20, 0.8 * yaw_err))

                obs_circles = [(o[0], o[1], 0.0, 0.0, o[2]) for o in scan.get('obstacles_odom', ())]
                bounds = (odom['x'] - 10.0, odom['y'] - 10.0, odom['x'] + 10.0, odom['y'] + 10.0)
                ts_sh = time.perf_counter()
                res = shield.evaluate(
                    bounds=bounds,
                    config=scfg,
                    pose=(odom['x'], odom['y'], odom['yaw'] if v_des >= 0 else _wrap_angle(odom['yaw'] + math.pi)),
                    velocity=(abs(odom['vx']), odom['wz']),
                    command=(abs(v_des), w_des),
                    obstacles=obs_circles,
                )
                ev_ms = (time.perf_counter() - ts_sh) * 1000.0
                shield_eval_ms.append(ev_ms)
                if math.isfinite(res.clearance_m):
                    min_clr = min(min_clr, float(res.clearance_m))
                interventions += int(res.intervened)

                if res.infeasible or res.clearance_m < 0.02:
                    stop_reason = f'rust_shield_stop:clearance={res.clearance_m:.3f}'
                    break
                v_safe = math.copysign(min(abs(v_des), abs(float(res.v))), v_des)
                ack = client.cmd_vel(v_safe, 0.0, w_des, actuation_enabled=True)
                trace.append({
                    'leg': leg_name,
                    't_s': round(time.monotonic() - start_s, 3),
                    'pose': [round(odom['x'], 4), round(odom['y'], 4), round(odom['yaw'], 4)],
                    'along_err_m': round(along, 4),
                    'euclid_err_m': round(err, 4),
                    'cmd': [round(v_safe, 4), 0.0, round(w_des, 4)],
                    'scan_min_front_m': scan.get('min_front_m'),
                    'shield_clearance_m': round(float(res.clearance_m), 4),
                    'shield_eval_ms': round(ev_ms, 3),
                    'shield_intervened': int(res.intervened),
                    'ack_ok': ack.get('ok'),
                    'ack_reason': ack.get('reason'),
                })
                if not ack.get('ok'):
                    stop_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)
        end_t = client.telemetry()
        ex, ey, eyaw = end_t['odom']['x'], end_t['odom']['y'], end_t['odom']['yaw']
        return {
            'leg': leg_name,
            'reached': reached,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose': [round(ex, 4), round(ey, 4), round(eyaw, 4)],
            'residual_err_m': round(math.hypot(target_xy[0] - ex, target_xy[1] - ey), 4),
            'yaw_err_rad': round(_wrap_angle(axis_yaw - eyaw), 4),
            'min_shield_clearance_m': round(min_clr, 4) if math.isfinite(min_clr) else None,
            'shield_interventions': interventions,
            'battery_v': end_t['battery_v'],
            'scan_min_front_m': end_t['scan'].get('min_front_m'),
        }

    def rotate_in_place(leg_name: str, target_yaw: float, *, max_s: float = 14.0) -> dict:
        start_s = time.monotonic()
        reached = False
        stop_reason = 'timeout'
        min_clr = float('inf')
        try:
            while time.monotonic() - start_s < max_s:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    stop_reason = 'battery_low'
                    break
                odom = t['odom']
                scan = t['scan']
                yaw_err = _wrap_angle(target_yaw - odom['yaw'])
                if abs(yaw_err) <= 0.032:
                    reached = True
                    stop_reason = 'heading_reached'
                    break
                wz = math.copysign(max(0.15, min(0.28, 0.9 * abs(yaw_err))), yaw_err)
                obs_circles = [(o[0], o[1], 0.0, 0.0, o[2]) for o in scan.get('obstacles_odom', ())]
                bounds = (odom['x'] - 10.0, odom['y'] - 10.0, odom['x'] + 10.0, odom['y'] + 10.0)
                ts_sh = time.perf_counter()
                res = shield.evaluate(
                    bounds=bounds,
                    config=scfg,
                    pose=(odom['x'], odom['y'], odom['yaw']),
                    velocity=(0.0, odom['wz']),
                    command=(0.0, wz),
                    obstacles=obs_circles,
                )
                ev_ms = (time.perf_counter() - ts_sh) * 1000.0
                shield_eval_ms.append(ev_ms)
                if math.isfinite(res.clearance_m):
                    min_clr = min(min_clr, float(res.clearance_m))
                if res.infeasible or res.clearance_m < 0.02:
                    stop_reason = f'rust_shield_stop:clearance={res.clearance_m:.3f}'
                    break
                ack = client.cmd_vel(0.0, 0.0, wz, actuation_enabled=True)
                trace.append({
                    'leg': leg_name,
                    't_s': round(time.monotonic() - start_s, 3),
                    'pose': [round(odom['x'], 4), round(odom['y'], 4), round(odom['yaw'], 4)],
                    'yaw_err_rad': round(yaw_err, 4),
                    'cmd': [0.0, 0.0, round(wz, 4)],
                    'scan_min_front_m': scan.get('min_front_m'),
                    'shield_clearance_m': round(float(res.clearance_m), 4),
                    'shield_eval_ms': round(ev_ms, 3),
                    'ack_ok': ack.get('ok'),
                    'ack_reason': ack.get('reason'),
                })
                if not ack.get('ok'):
                    stop_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)
        end_t = client.telemetry()
        ex, ey, eyaw = end_t['odom']['x'], end_t['odom']['y'], end_t['odom']['yaw']
        return {
            'leg': leg_name,
            'reached': reached,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose': [round(ex, 4), round(ey, 4), round(eyaw, 4)],
            'yaw_err_rad': round(_wrap_angle(target_yaw - eyaw), 4),
            'yaw_err_deg': round(math.degrees(_wrap_angle(target_yaw - eyaw)), 2),
            'min_shield_clearance_m': round(min_clr, 4) if math.isfinite(min_clr) else None,
            'battery_v': end_t['battery_v'],
            'scan_min_front_m': end_t['scan'].get('min_front_m'),
        }

    legs: list[dict] = []
    l1 = drive_straight('1_MAINLINE_A_TO_B', pt_b, yaw_a, reverse=False)
    legs.append(l1)
    if l1['reached']:
        l2 = rotate_in_place('2_TURN_LEFT90_TO_BAY', yaw_bay)
        legs.append(l2)
    else:
        l2 = {'reached': False}
    if l2['reached']:
        bx, by = l2['end_pose'][0], l2['end_pose'][1]
        pt_c_live = (bx + bay_m * math.cos(yaw_bay), by + bay_m * math.sin(yaw_bay))
        l3 = drive_straight('3_DOCK_B_TO_BAY_C', pt_c_live, yaw_bay, reverse=False)
        legs.append(l3)
        if l3['reached']:
            time.sleep(1.0)
            l4 = drive_straight('4_UNDOCK_BAY_C_TO_B', (bx, by), yaw_bay, reverse=True)
            legs.append(l4)
            if l4['reached']:
                l5 = rotate_in_place('5_TURN_RIGHT90_TO_MAINLINE', yaw_a)
                legs.append(l5)
                if l5['reached']:
                    l6 = drive_straight('6_RETURN_B_TO_A', pt_a, yaw_a, reverse=True)
                    legs.append(l6)

    shield.close()
    all_reached = len(legs) == 6 and all(leg.get('reached') for leg in legs)
    final_pose = legs[-1]['end_pose'] if legs else [ox0, oy0, yaw_a]
    roundtrip_err = math.hypot(final_pose[0] - ox0, final_pose[1] - oy0)
    roundtrip_yaw_deg = math.degrees(_wrap_angle(final_pose[2] - yaw_a))

    report = {
        'stage': 'stage3a_live_l_shaped_bay_docking',
        'actuation_enabled': True,
        'all_6_legs_reached': all_reached,
        'robot_model': t0['robot_model'],
        'host': host_label,
        'forward_m': forward_m,
        'bay_m': bay_m,
        'initial_battery_v': t0['battery_v'],
        'preflight_min_front_m': min_front_init,
        'preflight_min_left_m': min_left_init,
        'start_pose': [round(ox0, 4), round(oy0, 4), round(yaw_a, 4)],
        'target_b': [round(pt_b[0], 4), round(pt_b[1], 4)],
        'roundtrip_closure_err_m': round(roundtrip_err, 4),
        'roundtrip_yaw_drift_deg': round(roundtrip_yaw_deg, 2),
        'rust_shield_latency_ms': {
            'mean': round(sum(shield_eval_ms) / max(1, len(shield_eval_ms)), 3),
            'max': round(max(shield_eval_ms), 3) if shield_eval_ms else None,
            'evals': len(shield_eval_ms),
        },
        'legs': legs,
        'total_control_ticks': len(trace),
        'trace': trace,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


def run_stage3b_dynamic_obstacle(
    client: JetAutoTcpClient,
    distance_m: float,
    hard_gap_m: float,
    max_s: float,
    out_path: Path,
    host_label: str = '127.0.0.1',
) -> dict:
    """Slow forward creep (<= 0.06 m/s) with Rust CBF hold & automatic resume on obstacle clear."""
    if not (0.20 <= distance_m <= 0.70):
        raise ValueError('Safety bound: distance_m must be in [0.20, 0.70] m')

    shield = _resolve_shield()
    scfg = ShieldConfig(
        radius=0.16,
        half_offset=0.05,
        capsule=1,
        hard_gap=hard_gap_m,
        wall_gap=0.06,
        steps=8,
        dt=0.1,
        vmax=0.06,
        wmax=0.25,
        dv=0.03,
        dw=0.20,
        wall_step=0.05,
        obs_step=0.05,
    )
    dock = AdaptiveServoDock(
        position_tol_m=0.03,
        speed_tol_mps=0.03,
        omega_tol_rad_s=0.06,
        fine_align_enter_m=0.015,
        fine_align_exit_m=0.024,
    )

    t0, min_front_init, _ = _wait_fresh_preflight(client, samples=5)
    if min_front_init is not None and min_front_init < distance_m + 0.30:
        raise RuntimeError(f'Initial front clearance {min_front_init}m < required {distance_m + 0.30:.2f}m')

    ox0, oy0, yaw_a = t0['odom']['x'], t0['odom']['y'], t0['odom']['yaw']
    ux, uy = math.cos(yaw_a), math.sin(yaw_a)
    pt_a = (ox0, oy0)
    pt_b = (ox0 + distance_m * ux, oy0 + distance_m * uy)

    trace: list[dict] = []
    shield_eval_ms: list[float] = []
    events: list[dict] = []

    start_s = time.monotonic()
    reached_b = False
    stop_reason = 'timeout'
    in_cbf_hold = False
    clear_streak = 0
    cbf_hold_ticks = 0
    cbf_interventions = 0
    min_front_seen = float('inf')
    min_shield_clearance = float('inf')

    try:
        while time.monotonic() - start_s < max_s:
            t = client.telemetry()
            if t.get('battery_v') is None or t['battery_v'] < 10.5:
                stop_reason = 'battery_low'
                break
            odom = t['odom']
            scan = t['scan']
            if math.hypot(odom['x'] - ox0, odom['y'] - oy0) > distance_m + 0.25:
                stop_reason = 'geofence_exceeded'
                break

            dx = pt_b[0] - odom['x']
            dy = pt_b[1] - odom['y']
            along = dx * ux + dy * uy
            err = math.hypot(dx, dy)
            if along <= 0.020 or err <= 0.025:
                reached_b = True
                stop_reason = 'target_reached'
                break

            dec, _ = dock.step_kinematics(
                pose_xyz=(odom['x'], odom['y'], 0.0),
                velocity_xyz=(odom['vx'], odom['vy'], 0.0),
                yaw_rad=odom['yaw'],
                target_xyz=(pt_b[0], pt_b[1], 0.0),
                target_yaw_rad=yaw_a,
                dt_s=0.08,
                vmax=0.06,
                wmax=0.20,
                now_s=time.monotonic() - start_s,
            )
            v_des = max(0.035, min(0.06, max(abs(dec.velocity_mps), 0.35 * along)))
            w_des = max(-0.20, min(0.20, dec.omega_rad_s))

            obs_circles = [(o[0], o[1], 0.0, 0.0, o[2]) for o in scan.get('obstacles_odom', ())]
            bounds = (odom['x'] - 10.0, odom['y'] - 10.0, odom['x'] + 10.0, odom['y'] + 10.0)
            ts_sh = time.perf_counter()
            res = shield.evaluate(
                bounds=bounds,
                config=scfg,
                pose=(odom['x'], odom['y'], odom['yaw']),
                velocity=(abs(odom['vx']), odom['wz']),
                command=(v_des, w_des),
                obstacles=obs_circles,
            )
            ev_ms = (time.perf_counter() - ts_sh) * 1000.0
            shield_eval_ms.append(ev_ms)

            mf = scan.get('min_front_m')
            if mf is not None:
                min_front_seen = min(min_front_seen, float(mf))
            if math.isfinite(res.clearance_m):
                min_shield_clearance = min(min_shield_clearance, float(res.clearance_m))

            blocked = bool(
                res.infeasible
                or res.intervened
                or float(res.v) < 0.020
                or float(res.clearance_m) < 0.05
                or (mf is not None and float(mf) < (0.27 + hard_gap_m + 0.05))
            )
            if res.intervened or res.infeasible:
                cbf_interventions += 1

            t_now = round(time.monotonic() - start_s, 3)
            if blocked:
                clear_streak = 0
                cbf_hold_ticks += 1
                if not in_cbf_hold:
                    in_cbf_hold = True
                    events.append({
                        't_s': t_now,
                        'event': 'CBF_HOLD_ENGAGED',
                        'min_front_m': mf,
                        'shield_clearance_m': round(float(res.clearance_m), 4),
                        'shield_v_out': round(float(res.v), 4),
                        'shield_intervened': int(res.intervened),
                        'shield_infeasible': int(res.infeasible),
                        'pose': [round(odom['x'], 4), round(odom['y'], 4)],
                    })
                client.stop()
                applied_v = 0.0
                state_label = 'CBF_HOLD'
            else:
                if in_cbf_hold:
                    clear_streak += 1
                    if clear_streak >= 4:
                        in_cbf_hold = False
                        events.append({
                            't_s': t_now,
                            'event': 'CBF_HOLD_RELEASED_RESUME',
                            'min_front_m': mf,
                            'shield_clearance_m': round(float(res.clearance_m), 4),
                            'pose': [round(odom['x'], 4), round(odom['y'], 4)],
                        })
                    else:
                        client.stop()
                        applied_v = 0.0
                        state_label = 'CBF_CLEAR_DEBOUNCE'
                        trace.append({
                            't_s': t_now,
                            'state': state_label,
                            'pose': [round(odom['x'], 4), round(odom['y'], 4), round(odom['yaw'], 4)],
                            'along_err_m': round(along, 4),
                            'cmd_v': applied_v,
                            'scan_min_front_m': mf,
                            'shield_clearance_m': round(float(res.clearance_m), 4),
                            'shield_v_out': round(float(res.v), 4),
                            'shield_intervened': int(res.intervened),
                            'shield_infeasible': int(res.infeasible),
                            'shield_eval_ms': round(ev_ms, 3),
                        })
                        time.sleep(0.08)
                        continue
                applied_v = min(v_des, max(0.0, float(res.v)))
                ack = client.cmd_vel(applied_v, 0.0, w_des, actuation_enabled=True)
                state_label = 'CREEP_APPROACH'
                if not ack.get('ok'):
                    if ack.get('reason') == 'front_obstacle_stop':
                        in_cbf_hold = True
                        clear_streak = 0
                        applied_v = 0.0
                        state_label = 'DAEMON_FRONT_INTERLOCK_HOLD'
                    else:
                        stop_reason = f"daemon_reject:{ack.get('reason')}"
                        break

            trace.append({
                't_s': t_now,
                'state': state_label,
                'pose': [round(odom['x'], 4), round(odom['y'], 4), round(odom['yaw'], 4)],
                'along_err_m': round(along, 4),
                'cmd_v': round(applied_v, 4),
                'scan_min_front_m': mf,
                'shield_clearance_m': round(float(res.clearance_m), 4),
                'shield_v_out': round(float(res.v), 4),
                'shield_intervened': int(res.intervened),
                'shield_infeasible': int(res.infeasible),
                'shield_eval_ms': round(ev_ms, 3),
            })
            time.sleep(0.08)
    finally:
        client.stop()

    time.sleep(0.5)
    t_b = client.telemetry()
    bx, by = t_b['odom']['x'], t_b['odom']['y']
    err_b = math.hypot(pt_b[0] - bx, pt_b[1] - by)

    ret_reached = False
    ret_reason = 'skipped'
    ret_start = time.monotonic()
    if math.hypot(bx - ox0, by - oy0) > 0.03:
        ret_reason = 'timeout'
        try:
            while time.monotonic() - ret_start < 18.0:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    ret_reason = 'battery_low'
                    break
                odom = t['odom']
                along_ret = (pt_a[0] - odom['x']) * ux + (pt_a[1] - odom['y']) * uy
                if along_ret >= -0.020:
                    ret_reached = True
                    ret_reason = 'target_reached'
                    break
                v_ret = -max(0.035, min(0.07, 0.45 * abs(along_ret)))
                w_ret = max(-0.20, min(0.20, 0.8 * _wrap_angle(yaw_a - odom['yaw'])))
                ack = client.cmd_vel(v_ret, 0.0, w_ret, actuation_enabled=True)
                if not ack.get('ok'):
                    ret_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)

    t_end = client.telemetry()
    ex, ey = t_end['odom']['x'], t_end['odom']['y']
    shield.close()

    report = {
        'stage': 'stage3b_live_dynamic_obstacle_cbf_hold_resume',
        'actuation_enabled': True,
        'robot_model': t0['robot_model'],
        'host': host_label,
        'distance_m': distance_m,
        'cbf_hard_gap_m': hard_gap_m,
        'initial_battery_v': t0['battery_v'],
        'final_battery_v': t_end['battery_v'],
        'preflight_min_front_m': min_front_init,
        'min_front_seen_m': round(min_front_seen, 4) if math.isfinite(min_front_seen) else None,
        'min_shield_clearance_m': round(min_shield_clearance, 4) if math.isfinite(min_shield_clearance) else None,
        'cbf_hold_triggered': len(events) > 0,
        'cbf_hold_ticks': cbf_hold_ticks,
        'cbf_rust_interventions': cbf_interventions,
        'events': events,
        'forward_leg': {
            'reached': reached_b,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose_b': [round(bx, 4), round(by, 4), round(t_b['odom']['yaw'], 4)],
            'residual_err_b_m': round(err_b, 4),
        },
        'return_leg': {
            'reached': ret_reached,
            'stop_reason': ret_reason,
            'end_pose_a': [round(ex, 4), round(ey, 4), round(t_end['odom']['yaw'], 4)],
            'residual_err_a_m': round(math.hypot(pt_a[0] - ex, pt_a[1] - ey), 4),
        },
        'rust_shield_latency_ms': {
            'mean': round(sum(shield_eval_ms) / max(1, len(shield_eval_ms)), 3),
            'max': round(max(shield_eval_ms), 3) if shield_eval_ms else None,
            'evals': len(shield_eval_ms),
        },
        'total_control_ticks': len(trace),
        'trace': trace,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


def run_stage3a_recover_to_a(
    client: JetAutoTcpClient,
    pt_b: tuple[float, float],
    pt_a: tuple[float, float],
    yaw_a: float,
    yaw_bay: float,
    out_path: Path,
) -> dict:
    """Safely back out along exact traversed path: C_stop --(rev)--> B --(-90 deg)--> A."""
    t0, _, _ = _wait_fresh_preflight(client, samples=3)
    ox0, oy0, oyaw0 = t0['odom']['x'], t0['odom']['y'], t0['odom']['yaw']

    def reverse_along(leg_name: str, target_xy: tuple[float, float], axis_yaw: float, max_s: float = 16.0) -> dict:
        ux, uy = math.cos(axis_yaw), math.sin(axis_yaw)
        start_s = time.monotonic()
        reached = False
        stop_reason = 'timeout'
        try:
            while time.monotonic() - start_s < max_s:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    stop_reason = 'battery_low'
                    break
                odom = t['odom']
                dx = target_xy[0] - odom['x']
                dy = target_xy[1] - odom['y']
                along = dx * ux + dy * uy
                err = math.hypot(dx, dy)
                if along >= -0.020 or err <= 0.025:
                    reached = True
                    stop_reason = 'target_reached'
                    break
                v_des = -max(0.035, min(0.075, 0.45 * abs(along)))
                w_des = max(-0.20, min(0.20, 0.8 * _wrap_angle(axis_yaw - odom['yaw'])))
                ack = client.cmd_vel(v_des, 0.0, w_des, actuation_enabled=True)
                if not ack.get('ok'):
                    stop_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)
        end_t = client.telemetry()
        ex, ey, eyaw = end_t['odom']['x'], end_t['odom']['y'], end_t['odom']['yaw']
        return {
            'leg': leg_name,
            'reached': reached,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose': [round(ex, 4), round(ey, 4), round(eyaw, 4)],
            'residual_err_m': round(math.hypot(target_xy[0] - ex, target_xy[1] - ey), 4),
            'battery_v': end_t['battery_v'],
            'scan_min_front_m': end_t['scan'].get('min_front_m'),
        }

    def turn_to(leg_name: str, target_yaw: float, max_s: float = 14.0) -> dict:
        start_s = time.monotonic()
        reached = False
        stop_reason = 'timeout'
        try:
            while time.monotonic() - start_s < max_s:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    stop_reason = 'battery_low'
                    break
                odom = t['odom']
                yaw_err = _wrap_angle(target_yaw - odom['yaw'])
                if abs(yaw_err) <= 0.032:
                    reached = True
                    stop_reason = 'heading_reached'
                    break
                wz = math.copysign(max(0.15, min(0.28, 0.9 * abs(yaw_err))), yaw_err)
                ack = client.cmd_vel(0.0, 0.0, wz, actuation_enabled=True)
                if not ack.get('ok'):
                    stop_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)
        end_t = client.telemetry()
        ex, ey, eyaw = end_t['odom']['x'], end_t['odom']['y'], end_t['odom']['yaw']
        return {
            'leg': leg_name,
            'reached': reached,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose': [round(ex, 4), round(ey, 4), round(eyaw, 4)],
            'yaw_err_deg': round(math.degrees(_wrap_angle(target_yaw - eyaw)), 2),
            'battery_v': end_t['battery_v'],
            'scan_min_front_m': end_t['scan'].get('min_front_m'),
        }

    legs = []
    l1 = reverse_along('RECOVER_1_UNDOCK_TO_B', pt_b, yaw_bay)
    legs.append(l1)
    if l1['reached']:
        l2 = turn_to('RECOVER_2_TURN_RIGHT90', yaw_a)
        legs.append(l2)
        if l2['reached']:
            l3 = reverse_along('RECOVER_3_RETURN_TO_A', pt_a, yaw_a)
            legs.append(l3)

    final_t = client.telemetry()
    fx, fy, fyaw = final_t['odom']['x'], final_t['odom']['y'], final_t['odom']['yaw']
    report = {
        'stage': 'stage3a_recover_to_a',
        'recovered': len(legs) == 3 and all(x['reached'] for x in legs),
        'start_pose': [round(ox0, 4), round(oy0, 4), round(oyaw0, 4)],
        'final_pose': [round(fx, 4), round(fy, 4), round(fyaw, 4)],
        'closure_err_to_a_m': round(math.hypot(pt_a[0] - fx, pt_a[1] - fy), 4),
        'closure_yaw_err_deg': round(math.degrees(_wrap_angle(yaw_a - fyaw)), 2),
        'final_battery_v': final_t['battery_v'],
        'final_min_front_m': final_t['scan'].get('min_front_m'),
        'legs': legs,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description='Stage 3 JetAuto Pro L-dock and dynamic obstacle CBF validator.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=9350)
    parser.add_argument('--token', required=True)
    parser.add_argument('--mode', choices=('l-dock', 'recover-to-a', 'dynamic-obstacle'), required=True)
    parser.add_argument('--forward-m', type=float, default=0.40)
    parser.add_argument('--bay-m', type=float, default=0.30)
    parser.add_argument('--distance-m', type=float, default=0.45)
    parser.add_argument('--hard-gap-m', type=float, default=0.16)
    parser.add_argument('--max-s', type=float, default=35.0)
    parser.add_argument('--bx', type=float, default=0.2551)
    parser.add_argument('--by', type=float, default=0.3069)
    parser.add_argument('--ax', type=float, default=0.0143)
    parser.add_argument('--ay', type=float, default=0.0186)
    parser.add_argument('--yaw-a', type=float, default=0.875)
    parser.add_argument('--yaw-bay', type=float, default=2.4458)
    parser.add_argument('--out-json', type=Path, required=True)
    args = parser.parse_args()

    client = JetAutoTcpClient(args.host, args.port, args.token)
    try:
        if args.mode == 'l-dock':
            report = run_stage3a_l_dock(client, args.forward_m, args.bay_m, args.out_json, host_label=args.host)
        elif args.mode == 'recover-to-a':
            report = run_stage3a_recover_to_a(
                client, (args.bx, args.by), (args.ax, args.ay), args.yaw_a, args.yaw_bay, args.out_json
            )
        else:
            report = run_stage3b_dynamic_obstacle(
                client, args.distance_m, args.hard_gap_m, args.max_s, args.out_json, host_label=args.host
            )
        summary = {k: v for k, v in report.items() if k != 'trace'}
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        client.shutdown()
        client.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
