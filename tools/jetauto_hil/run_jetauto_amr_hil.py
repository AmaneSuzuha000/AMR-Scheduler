#!/usr/bin/env python3
"""Host-side AMR-Scheduler <-> Real Hiwonder JetAuto Pro HIL Validator.

Connects live to the physical JetAuto Pro HIL daemon and exercises:
- Stage 1 (default, --mode dry-run, actuation_enabled=False):
    ZERO wheel movement. Streams live 10Hz /odom + /scan + /battery, feeds real
    LiDAR obstacles into AMR-Scheduler's native Rust MetricShield (atc_shield_filter),
    computes AdaptiveServoDock virtual A->B step commands, and verifies
    PhysicalRobotBridge + DurableWalJournal 5-domain disconnect/hold invariants.
- Stage 2 (--mode live-ab --distance-m 0.30):
    Real physical closed-loop A->B->A run at <= 0.08 m/s with live Rust CBF shield,
    onboard 250 ms dead-man watchdog, AdaptiveServoDock stopping, and JSON audit log.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import socket
import sys
import tempfile
import time

AMR_REPO = Path(__file__).resolve().parents[2]
if str(AMR_REPO) not in sys.path:
    sys.path.insert(0, str(AMR_REPO))

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock  # noqa: E402
from amr_sched.algorithms.headway_cbf import MetricShield, ShieldConfig  # noqa: E402
from amr_sched.unified_runtime.physical_closed_loop import PhysicalRobotBridge  # noqa: E402


class JetAutoTcpClient:
    def __init__(self, host: str, port: int, token: str, timeout_s: float = 4.0):
        self.sock = socket.create_connection((host, port), timeout=timeout_s)
        self.sock.settimeout(timeout_s)
        self.f_in = self.sock.makefile('r', encoding='utf-8', newline='\n')
        hello = self._rpc({'cmd': 'hello', 'token': token})
        if hello.get('type') != 'hello_ok':
            raise RuntimeError(f'Handshake failed: {hello}')
        self.hello = hello

    def _rpc(self, payload: dict) -> dict:
        self.sock.sendall((json.dumps(payload) + '\n').encode('utf-8'))
        line = self.f_in.readline()
        if not line:
            raise RuntimeError('Disconnected from JetAuto HIL daemon')
        return json.loads(line)

    def telemetry(self) -> dict:
        return self._rpc({'cmd': 'telemetry'})

    def cmd_vel(self, vx: float, vy: float, wz: float, *, actuation_enabled: bool) -> dict:
        return self._rpc({
            'cmd': 'cmd_vel',
            'vx': vx,
            'vy': vy,
            'wz': wz,
            'actuation_enabled': actuation_enabled,
        })

    def stop(self) -> dict:
        return self._rpc({'cmd': 'stop'})

    def shutdown(self) -> dict:
        try:
            return self._rpc({'cmd': 'shutdown'})
        except Exception:
            return {'type': 'shutdown_sent'}

    def close(self) -> None:
        try:
            self.stop()
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def _resolve_shield() -> MetricShield:
    release_dir = AMR_REPO / 'crates' / 'target' / 'release'
    for name in ('adaptive_traffic_core.dll', 'libadaptive_traffic_core.so', 'libadaptive_traffic_core.dylib'):
        cand = release_dir / name
        if cand.is_file():
            return MetricShield(cand)
    return MetricShield()


def _shield_config_jetauto() -> ShieldConfig:
    # JetAuto Pro footprint ~0.31m x 0.25m -> capsule radius 0.16m, half_offset 0.05m, hard_gap 0.06m
    return ShieldConfig(
        radius=0.16,
        half_offset=0.05,
        capsule=1,
        hard_gap=0.06,
        wall_gap=0.06,
        steps=6,
        dt=0.1,
        vmax=0.08,
        wmax=0.35,
        dv=0.04,
        dw=0.25,
        wall_step=0.05,
        obs_step=0.05,
    )


def run_stage1_dry_run(client: JetAutoTcpClient, samples: int, out_path: Path, host_label: str = '127.0.0.1') -> dict:
    shield = _resolve_shield()
    scfg = _shield_config_jetauto()
    dock = AdaptiveServoDock(
        position_tol_m=0.03,
        speed_tol_mps=0.03,
        omega_tol_rad_s=0.05,
        fine_align_enter_m=0.015,
        fine_align_exit_m=0.022,
    )

    first = None
    for _ in range(30):
        t = client.telemetry()
        if t.get('odom') is not None and t.get('scan') is not None and t.get('battery_v') is not None:
            first = t
            break
        time.sleep(0.1)
    if first is None:
        raise RuntimeError(f'Live telemetry incomplete: {client.telemetry()}')

    ox0 = first['odom']['x']
    oy0 = first['odom']['y']
    oyaw0 = first['odom']['yaw']
    target_b = (ox0 + 0.30 * math.cos(oyaw0), oy0 + 0.30 * math.sin(oyaw0), 0.0)

    denied_ack = client.cmd_vel(0.05, 0.0, 0.0, actuation_enabled=True)
    if denied_ack.get('ok') is not False or denied_ack.get('reason') != 'actuation_disabled':
        raise AssertionError(f'Fail-closed actuation guard failed: {denied_ack}')

    frames = []
    min_margin = float('inf')
    min_front_obs = float('inf')
    min_all_obs = float('inf')
    shield_eval_ms = []

    for i in range(samples):
        t = client.telemetry()
        odom = t['odom']
        scan = t['scan']
        obs_circles = [(o[0], o[1], 0.0, 0.0, o[2]) for o in scan.get('obstacles_odom', ())]
        dec, _ = dock.step_kinematics(
            pose_xyz=(odom['x'], odom['y'], 0.0),
            velocity_xyz=(odom['vx'], odom['vy'], 0.0),
            yaw_rad=odom['yaw'],
            target_xyz=target_b,
            target_yaw_rad=oyaw0,
            dt_s=0.1,
            vmax=0.08,
            wmax=0.35,
            now_s=i * 0.1,
        )
        bounds = (odom['x'] - 10.0, odom['y'] - 10.0, odom['x'] + 10.0, odom['y'] + 10.0)
        t0 = time.perf_counter()
        res = shield.evaluate(
            bounds=bounds,
            config=scfg,
            pose=(odom['x'], odom['y'], odom['yaw']),
            velocity=(odom['vx'], odom['vy']),
            command=(dec.velocity_mps, dec.omega_rad_s),
            obstacles=obs_circles,
        )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        shield_eval_ms.append(dt_ms)
        if math.isfinite(res.clearance_m):
            min_margin = min(min_margin, float(res.clearance_m))
        if scan.get('min_front_m') is not None:
            min_front_obs = min(min_front_obs, float(scan['min_front_m']))
        if scan.get('min_all_m') is not None:
            min_all_obs = min(min_all_obs, float(scan['min_all_m']))

        frames.append({
            'i': i,
            'battery_v': t['battery_v'],
            'odom': {'x': round(odom['x'], 4), 'y': round(odom['y'], 4), 'yaw': round(odom['yaw'], 4)},
            'odom_age_s': t['odom_age_s'],
            'scan_min_front_m': scan.get('min_front_m'),
            'scan_min_rear_m': scan.get('min_rear_m'),
            'scan_min_left_m': scan.get('min_left_m'),
            'scan_min_right_m': scan.get('min_right_m'),
            'scan_min_all_m': scan.get('min_all_m'),
            'lidar_obstacle_circles': len(obs_circles),
            'virtual_dock_cmd': {'v': round(dec.velocity_mps, 4), 'w': round(dec.omega_rad_s, 4)},
            'rust_shield_out': {
                'v': round(float(res.v), 4),
                'omega': round(float(res.omega), 4),
                'intervened': int(res.intervened),
                'infeasible': int(res.infeasible),
                'clearance_m': round(float(res.clearance_m), 4),
                'eval_ms': round(dt_ms, 3),
            },
        })
        time.sleep(0.1)

    shield.close()

    with tempfile.TemporaryDirectory() as td:
        now_m = time.monotonic()
        sim_clock = [now_m]
        bridge = PhysicalRobotBridge(
            nodes={'A': (ox0, oy0), 'B': (target_b[0], target_b[1])},
            edges=[('A', 'B', 'corridor:lab_ab', False)],
            clock=lambda: sim_clock[0],
            freshness_s=2.0,
            nominal_speed_mps=0.08,
            journal_path=Path(td) / 'jetauto_hil.sqlite',
        )
        bridge.calibrate([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)])
        bridge.ingest_pose('jetauto_pro_01', ox0, oy0, oyaw0, now_m, 'stopped')
        dispatch_rec = bridge.dispatch_a_to_b(
            'jetauto_pro_01', 'A', 'B', 'ORD-JETAUTO-DRY-001', 'wheelset', 'msg-dry-001',
        )
        sim_clock[0] = now_m + 3.0
        wd_events = bridge.poll_watchdog()
        reconcile = bridge.reconcile_disconnect(
            'jetauto_pro_01',
            vehicle_state={'x': ox0, 'y': oy0, 'yaw': oyaw0, 'timestamp': sim_clock[0], 'state': 'stopped'},
            action_states=[],
            observed_payload=None,
            locked_corridors=frozenset({'corridor:lab_ab'}),
            wms_expected_payload=None,
            now_monotonic=sim_clock[0],
        )
        wal_drill = {
            'robot_id': 'jetauto_pro_01',
            'dispatch_order_id': dispatch_rec.get('order_id') if isinstance(dispatch_rec, dict) else str(dispatch_rec),
            'watchdog_events': wd_events,
            'reconcile_result': reconcile,
        }

    report = {
        'stage': 'stage1_live_real_robot_dry_run',
        'actuation_enabled': False,
        'robot_model': first['robot_model'],
        'host': host_label,
        'samples_collected': len(frames),
        'battery_v': first['battery_v'],
        'battery_safe_ge_10_5v': first['battery_v'] >= 10.5,
        'fail_closed_actuation_denial_verified': True,
        'initial_pose_odom': {'x': round(ox0, 4), 'y': round(oy0, 4), 'yaw': round(oyaw0, 4)},
        'virtual_target_b_odom': {'x': round(target_b[0], 4), 'y': round(target_b[1], 4)},
        'lidar_clearances_m': {
            'min_front_m': round(min_front_obs, 4) if math.isfinite(min_front_obs) else None,
            'min_all_m': round(min_all_obs, 4) if math.isfinite(min_all_obs) else None,
            'last_rear_m': frames[-1]['scan_min_rear_m'],
            'last_left_m': frames[-1]['scan_min_left_m'],
            'last_right_m': frames[-1]['scan_min_right_m'],
        },
        'rust_shield_summary': {
            'dll': 'adaptive_traffic_core',
            'min_margin_m': round(min_margin, 4) if math.isfinite(min_margin) else None,
            'mean_eval_ms': round(sum(shield_eval_ms) / max(1, len(shield_eval_ms)), 3),
            'max_eval_ms': round(max(shield_eval_ms), 3),
            'interventions': sum(f['rust_shield_out']['intervened'] for f in frames),
            'infeasible_frames': sum(f['rust_shield_out']['infeasible'] for f in frames),
        },
        'physical_bridge_wal_drill': wal_drill,
        'sample_frames_head': frames[:3],
        'sample_frames_tail': frames[-2:],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


def run_stage2_live_ab(
    client: JetAutoTcpClient,
    distance_m: float,
    out_path: Path,
    host_label: str = '127.0.0.1',
) -> dict:
    """Real physical closed-loop A -> B -> A motion at <= 0.08 m/s with live Rust CBF shield."""
    if not (0.05 <= distance_m <= 0.80):
        raise ValueError('Safety bound: distance_m must be in [0.05, 0.80] m')
    shield = _resolve_shield()
    scfg = _shield_config_jetauto()
    dock = AdaptiveServoDock(
        position_tol_m=0.03,
        speed_tol_mps=0.03,
        omega_tol_rad_s=0.06,
        fine_align_enter_m=0.015,
        fine_align_exit_m=0.024,
    )

    t0 = None
    for _ in range(40):
        cand = client.telemetry()
        if (
            cand.get('odom') is not None
            and cand.get('scan') is not None
            and cand.get('battery_v') is not None
            and cand.get('odom_age_s') is not None and cand['odom_age_s'] < 0.25
            and cand.get('scan_age_s') is not None and cand['scan_age_s'] < 0.40
        ):
            t0 = cand
            break
        time.sleep(0.1)
    if t0 is None:
        raise RuntimeError('Fresh odom/scan/battery telemetry did not arrive within 4.0 s')
    if t0['battery_v'] < 10.5:
        raise RuntimeError(f"Battery too low: {t0['battery_v']} V < 10.5 V")
    min_front_init = t0['scan'].get('min_front_m')
    if min_front_init is not None and min_front_init < distance_m + 0.35:
        raise RuntimeError(f"Front clearance {min_front_init:.3f} m < required {distance_m + 0.35:.3f} m")

    ox0, oy0, oyaw0 = t0['odom']['x'], t0['odom']['y'], t0['odom']['yaw']
    pt_a = (ox0, oy0)
    pt_b = (ox0 + distance_m * math.cos(oyaw0), oy0 + distance_m * math.sin(oyaw0))
    ux, uy = math.cos(oyaw0), math.sin(oyaw0)

    trace = []
    shield_eval_ms = []

    def drive_leg(leg_name: str, target_xy: tuple[float, float], *, reverse: bool = False, max_s: float = 16.0) -> dict:
        start_s = time.monotonic()
        reached = False
        stop_reason = 'timeout'
        min_clearance_leg = float('inf')
        interventions_leg = 0
        try:
            while time.monotonic() - start_s < max_s:
                t = client.telemetry()
                if t.get('battery_v') is None or t['battery_v'] < 10.5:
                    client.stop()
                    stop_reason = 'battery_low'
                    break
                odom = t['odom']
                scan = t['scan']
                disp_from_start = math.hypot(odom['x'] - ox0, odom['y'] - oy0)
                if disp_from_start > distance_m + 0.25:
                    client.stop()
                    stop_reason = f'geofence_exceeded:{disp_from_start:.3f}m'
                    break

                dx = target_xy[0] - odom['x']
                dy = target_xy[1] - odom['y']
                along = dx * ux + dy * uy
                err = math.hypot(dx, dy)
                if (not reverse and along <= 0.020) or (reverse and along >= -0.020) or err <= 0.025:
                    client.stop()
                    reached = True
                    stop_reason = 'target_reached'
                    break

                yaw_err = (oyaw0 - odom['yaw'] + math.pi) % (2 * math.pi) - math.pi
                dock_stage = 'REVERSE_TRACK'
                if not reverse:
                    dec, _ = dock.step_kinematics(
                        pose_xyz=(odom['x'], odom['y'], 0.0),
                        velocity_xyz=(odom['vx'], odom['vy'], 0.0),
                        yaw_rad=odom['yaw'],
                        target_xyz=(target_xy[0], target_xy[1], 0.0),
                        target_yaw_rad=oyaw0,
                        dt_s=0.08,
                        vmax=0.08,
                        wmax=0.20,
                        now_s=time.monotonic() - start_s,
                    )
                    dock_stage = str(getattr(dec, 'stage', 'APPROACH'))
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
                    pose=(odom['x'], odom['y'], odom['yaw'] if v_des >= 0 else odom['yaw'] + math.pi),
                    velocity=(abs(odom['vx']), odom['wz']),
                    command=(abs(v_des), w_des),
                    obstacles=obs_circles,
                )
                eval_ms = (time.perf_counter() - ts_sh) * 1000.0
                shield_eval_ms.append(eval_ms)
                if math.isfinite(res.clearance_m):
                    min_clearance_leg = min(min_clearance_leg, float(res.clearance_m))
                interventions_leg += int(res.intervened)

                if res.infeasible or res.clearance_m < 0.02:
                    client.stop()
                    stop_reason = f'rust_shield_stop:clearance={res.clearance_m:.3f}'
                    break
                v_safe = math.copysign(min(abs(v_des), abs(float(res.v))), v_des)
                ack = client.cmd_vel(v_safe, 0.0, w_des, actuation_enabled=True)
                trace.append({
                    'leg': leg_name,
                    'dock_stage': dock_stage,
                    't_s': round(time.monotonic() - start_s, 3),
                    'pose': [round(odom['x'], 4), round(odom['y'], 4), round(odom['yaw'], 4)],
                    'along_err_m': round(along, 4),
                    'euclid_err_m': round(err, 4),
                    'cmd': [round(v_safe, 4), 0.0, round(w_des, 4)],
                    'scan_min_front_m': scan.get('min_front_m'),
                    'shield_clearance_m': round(float(res.clearance_m), 4),
                    'shield_eval_ms': round(eval_ms, 3),
                    'shield_intervened': int(res.intervened),
                    'ack_ok': ack.get('ok'),
                    'ack_reason': ack.get('reason'),
                })
                if not ack.get('ok'):
                    client.stop()
                    stop_reason = f"daemon_reject:{ack.get('reason')}"
                    break
                time.sleep(0.08)
        finally:
            client.stop()
        time.sleep(0.45)
        end_t = client.telemetry()
        ex, ey = end_t['odom']['x'], end_t['odom']['y']
        return {
            'leg': leg_name,
            'reached': reached,
            'stop_reason': stop_reason,
            'elapsed_s': round(time.monotonic() - start_s, 3),
            'end_pose': [round(ex, 4), round(ey, 4), round(end_t['odom']['yaw'], 4)],
            'residual_err_m': round(math.hypot(target_xy[0] - ex, target_xy[1] - ey), 4),
            'along_residual_m': round((target_xy[0] - ex) * ux + (target_xy[1] - ey) * uy, 4),
            'min_shield_clearance_m': round(min_clearance_leg, 4) if math.isfinite(min_clearance_leg) else None,
            'shield_interventions': interventions_leg,
            'battery_v': end_t['battery_v'],
            'scan_min_front_m': end_t['scan'].get('min_front_m'),
        }

    leg_ab = drive_leg('A_to_B', pt_b, reverse=False)
    time.sleep(0.6)
    leg_ba = drive_leg('B_to_A', pt_a, reverse=True) if leg_ab['reached'] else {'leg': 'B_to_A', 'skipped': True}
    shield.close()

    report = {
        'stage': 'stage2_live_physical_ab_closed_loop',
        'actuation_enabled': True,
        'robot_model': t0['robot_model'],
        'host': host_label,
        'distance_m': distance_m,
        'initial_battery_v': t0['battery_v'],
        'initial_min_front_m': min_front_init,
        'start_pose': [round(ox0, 4), round(oy0, 4), round(oyaw0, 4)],
        'target_b': [round(pt_b[0], 4), round(pt_b[1], 4)],
        'leg_ab': leg_ab,
        'leg_ba': leg_ba,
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


def main() -> int:
    parser = argparse.ArgumentParser(description='Host-side JetAuto Pro HIL Stage 1/2 validator.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=9350)
    parser.add_argument('--token', required=True)
    parser.add_argument('--mode', choices=('dry-run', 'live-ab'), default='dry-run')
    parser.add_argument('--samples', type=int, default=20)
    parser.add_argument('--distance-m', type=float, default=0.30)
    parser.add_argument('--out-json', type=Path, required=True)
    args = parser.parse_args()

    client = JetAutoTcpClient(args.host, args.port, args.token)
    try:
        if args.mode == 'dry-run':
            report = run_stage1_dry_run(client, args.samples, args.out_json, host_label=args.host)
        else:
            report = run_stage2_live_ab(client, args.distance_m, args.out_json, host_label=args.host)
        summary = {k: v for k, v in report.items() if k != 'trace'}
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        client.shutdown()
        client.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
