#!/usr/bin/env python3
"""On-robot ROS 2 Humble HIL bridge daemon for Hiwonder JetAuto Pro.

Safety invariants (non-negotiable):
- Default actuation_enabled = False (read-only telemetry unless --allow-actuation is passed).
- NEVER opens /dev/ttyACM0 directly; NEVER calls GetBusServoState; NEVER starts bringup.
- Hard velocity clamps: |vx| <= 0.08 m/s, |vy| <= 0.06 m/s, |wz| <= 0.35 rad/s.
- Hard battery interlock: refuses actuation and stops if battery < 10.5 V.
- 250 ms dead-man watchdog: automatically publishes 5x zero Twist to /controller/cmd_vel
  on command timeout, disconnect, stale odom/scan, or obstacle < 0.25 m.
"""
from __future__ import annotations

import argparse
import hmac
import json
import math
import socket
import threading
import time

MAX_VX_MPS = 0.08
MAX_VY_MPS = 0.06
MAX_WZ_RAD_S = 0.35
MIN_BATTERY_V = 10.5
WATCHDOG_TIMEOUT_S = 0.25
FRONT_STOP_M = 0.25
MAX_LINE_BYTES = 65536


def _yaw_from_quat(x: float, y: float, z: float, w: float) -> float:
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    return math.atan2(siny_cosp, cosy_cosp)


def _create_ros_node_class():
    import rclpy  # noqa: F401
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import UInt16

    class JetAutoHilNode(Node):
        def __init__(self, *, allow_actuation: bool = False):
            super().__init__('amr_jetauto_hil_bridge')
            self.allow_actuation = bool(allow_actuation)
            self._lock = threading.RLock()
            self._odom: dict | None = None
            self._odom_mono: float = 0.0
            self._scan_summary: dict | None = None
            self._scan_mono: float = 0.0
            self._battery_v: float | None = None
            self._battery_mono: float = 0.0

            self._last_cmd_mono: float = 0.0
            self._active_motion: bool = False
            self._estop_latched: bool = False
            self._estop_reason: str | None = None
            self._cmd_count: int = 0
            self._zero_stop_count: int = 0

            qos_sensor = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
            qos_reliable = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)

            self.create_subscription(Odometry, '/odom', self._on_odom, qos_reliable)
            self.create_subscription(LaserScan, '/scan', self._on_scan, qos_sensor)
            self.create_subscription(UInt16, '/ros_robot_controller/battery', self._on_battery, qos_reliable)
            self._cmd_pub = self.create_publisher(Twist, '/controller/cmd_vel', qos_reliable)
            self.create_timer(0.05, self._watchdog_tick)

        def _on_odom(self, msg: Odometry) -> None:
            p = msg.pose.pose.position
            q = msg.pose.pose.orientation
            v = msg.twist.twist.linear
            w = msg.twist.twist.angular
            vals = (p.x, p.y, q.x, q.y, q.z, q.w, v.x, v.y, w.z)
            if not all(math.isfinite(val) for val in vals):
                return
            yaw = _yaw_from_quat(q.x, q.y, q.z, q.w)
            with self._lock:
                self._odom = {
                    'x': float(p.x),
                    'y': float(p.y),
                    'yaw': float(yaw),
                    'vx': float(v.x),
                    'vy': float(v.y),
                    'wz': float(w.z),
                    'frame_id': msg.header.frame_id,
                    'child_frame_id': msg.child_frame_id,
                }
                self._odom_mono = time.monotonic()

        def _on_battery(self, msg: UInt16) -> None:
            volts = float(msg.data) / 1000.0
            if not math.isfinite(volts) or volts <= 0.0:
                return
            with self._lock:
                self._battery_v = volts
                self._battery_mono = time.monotonic()
                if volts < MIN_BATTERY_V and self._active_motion:
                    self._publish_zero_locked(reason=f'battery_low:{volts:.3f}V', latch=True)

        def _on_scan(self, msg: LaserScan) -> None:
            now = time.monotonic()
            with self._lock:
                odom = dict(self._odom) if self._odom is not None else {'x': 0.0, 'y': 0.0, 'yaw': 0.0}
            ranges = msg.ranges
            n = len(ranges)
            if n == 0:
                return
            if not (math.isfinite(msg.angle_min) and math.isfinite(msg.angle_increment)):
                return
            min_all = float('inf')
            min_front = float('inf')
            min_rear = float('inf')
            min_left = float('inf')
            min_right = float('inf')
            sectors: dict[int, tuple[float, float]] = {}
            rmin = max(0.08, float(msg.range_min))
            rmax = min(8.0, float(msg.range_max))
            for i, r in enumerate(ranges):
                if not math.isfinite(r) or r <= 0.0 or r > rmax:
                    continue
                if r < rmin:
                    # Positive ultra-near / contact returns sit below range_min; clamp them
                    # into the valid band instead of skipping so the front stop still fires.
                    r = rmin
                ang = msg.angle_min + i * msg.angle_increment
                ang = (ang + math.pi) % (2.0 * math.pi) - math.pi
                if r < min_all:
                    min_all = r
                if -math.pi / 4 <= ang <= math.pi / 4 and r < min_front:
                    min_front = r
                elif (ang >= 3 * math.pi / 4 or ang <= -3 * math.pi / 4) and r < min_rear:
                    min_rear = r
                elif math.pi / 4 < ang < 3 * math.pi / 4 and r < min_left:
                    min_left = r
                elif -3 * math.pi / 4 < ang < -math.pi / 4 and r < min_right:
                    min_right = r
                if r <= 3.0:
                    sec = int(((ang + math.pi) / (2.0 * math.pi)) * 36) % 36
                    prev = sectors.get(sec)
                    if prev is None or r < prev[0]:
                        sectors[sec] = (r, ang)

            ox, oy, oyaw = odom['x'], odom['y'], odom['yaw']
            obstacles_odom = []
            for r, ang in sectors.values():
                world_ang = oyaw + ang
                obstacles_odom.append([
                    round(ox + r * math.cos(world_ang), 4),
                    round(oy + r * math.sin(world_ang), 4),
                    0.06,
                ])

            with self._lock:
                self._scan_summary = {
                    'num_rays': n,
                    'min_all_m': round(min_all, 4) if math.isfinite(min_all) else None,
                    'min_front_m': round(min_front, 4) if math.isfinite(min_front) else None,
                    'min_rear_m': round(min_rear, 4) if math.isfinite(min_rear) else None,
                    'min_left_m': round(min_left, 4) if math.isfinite(min_left) else None,
                    'min_right_m': round(min_right, 4) if math.isfinite(min_right) else None,
                    'obstacles_odom': obstacles_odom,
                }
                self._scan_mono = now

        def _publish_zero_locked(self, *, reason: str, latch: bool = False) -> None:
            zero = Twist()
            for _ in range(5):
                self._cmd_pub.publish(zero)
            self._active_motion = False
            self._zero_stop_count += 1
            if latch:
                self._estop_latched = True
                self._estop_reason = reason

        def _watchdog_tick(self) -> None:
            now = time.monotonic()
            with self._lock:
                if not self._active_motion:
                    return
                if now - self._last_cmd_mono > WATCHDOG_TIMEOUT_S:
                    self._publish_zero_locked(reason='watchdog_timeout', latch=False)
                elif self._odom_mono == 0.0 or (now - self._odom_mono) > 0.5:
                    self._publish_zero_locked(reason='stale_odom', latch=True)
                elif self._battery_v is not None and self._battery_v < MIN_BATTERY_V:
                    self._publish_zero_locked(reason=f'battery_low:{self._battery_v:.3f}V', latch=True)

        def telemetry(self) -> dict:
            now = time.monotonic()
            with self._lock:
                return {
                    'type': 'telemetry',
                    'ts_mono': round(now, 4),
                    'robot_model': 'Hiwonder_JetAuto_Pro',
                    'allow_actuation': self.allow_actuation,
                    'estop_latched': self._estop_latched,
                    'estop_reason': self._estop_reason,
                    'active_motion': self._active_motion,
                    'cmd_count': self._cmd_count,
                    'zero_stop_count': self._zero_stop_count,
                    'battery_v': round(self._battery_v, 3) if self._battery_v is not None else None,
                    'battery_age_s': round(now - self._battery_mono, 3) if self._battery_mono else None,
                    'odom': dict(self._odom) if self._odom is not None else None,
                    'odom_age_s': round(now - self._odom_mono, 3) if self._odom_mono else None,
                    'scan': dict(self._scan_summary) if self._scan_summary is not None else None,
                    'scan_age_s': round(now - self._scan_mono, 3) if self._scan_mono else None,
                }

        def apply_cmd_vel(self, req: dict) -> dict:
            now = time.monotonic()
            with self._lock:
                if req.get('cmd') == 'stop':
                    self._publish_zero_locked(reason='explicit_stop', latch=False)
                    return {'type': 'ack', 'ok': True, 'applied': [0.0, 0.0, 0.0], 'reason': 'explicit_stop'}
                if req.get('cmd') == 'clear_estop':
                    self._estop_latched = False
                    self._estop_reason = None
                    return {'type': 'ack', 'ok': True, 'reason': 'estop_cleared'}

                if not self.allow_actuation or not bool(req.get('actuation_enabled', False)):
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'actuation_disabled'}
                if self._estop_latched:
                    self._publish_zero_locked(reason=self._estop_reason or 'estop_latched', latch=True)
                    return {
                        'type': 'ack',
                        'ok': False,
                        'applied': [0.0, 0.0, 0.0],
                        'reason': f'estop_latched:{self._estop_reason}',
                    }
                if self._battery_v is None or self._battery_v < MIN_BATTERY_V:
                    self._publish_zero_locked(reason='battery_low', latch=True)
                    return {
                        'type': 'ack',
                        'ok': False,
                        'applied': [0.0, 0.0, 0.0],
                        'reason': f'battery_low:{self._battery_v}',
                    }
                if self._odom_mono == 0.0 or (now - self._odom_mono) > 0.4:
                    self._publish_zero_locked(reason='stale_odom', latch=True)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'stale_odom'}
                if self._scan_mono == 0.0 or (now - self._scan_mono) > 0.6:
                    self._publish_zero_locked(reason='stale_scan', latch=True)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'stale_scan'}

                try:
                    vx = float(req.get('vx', 0.0))
                    vy = float(req.get('vy', 0.0))
                    wz = float(req.get('wz', 0.0))
                except (TypeError, ValueError):
                    self._publish_zero_locked(reason='invalid_cmd', latch=True)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'invalid_cmd'}

                if not all(math.isfinite(x) for x in (vx, vy, wz)):
                    self._publish_zero_locked(reason='nonfinite_cmd', latch=True)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'nonfinite_cmd'}

                scan = self._scan_summary or {}
                if vx > 0.0 and scan.get('min_front_m') is not None and scan['min_front_m'] < FRONT_STOP_M:
                    self._publish_zero_locked(reason=f"front_obstacle:{scan['min_front_m']}m", latch=False)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'front_obstacle_stop'}
                if vx < 0.0 and scan.get('min_rear_m') is not None and scan['min_rear_m'] < FRONT_STOP_M:
                    self._publish_zero_locked(reason=f"rear_obstacle:{scan['min_rear_m']}m", latch=False)
                    return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'rear_obstacle_stop'}

                vx = max(-MAX_VX_MPS, min(MAX_VX_MPS, vx))
                vy = max(-MAX_VY_MPS, min(MAX_VY_MPS, vy))
                wz = max(-MAX_WZ_RAD_S, min(MAX_WZ_RAD_S, wz))
                msg = Twist()
                msg.linear.x = vx
                msg.linear.y = vy
                msg.angular.z = wz
                self._cmd_pub.publish(msg)
                self._last_cmd_mono = now
                self._active_motion = (abs(vx) > 1e-6 or abs(vy) > 1e-6 or abs(wz) > 1e-6)
                self._cmd_count += 1
                return {'type': 'ack', 'ok': True, 'applied': [vx, vy, wz], 'reason': 'applied'}

        def emergency_stop(self) -> None:
            with self._lock:
                self._publish_zero_locked(reason='shutdown_or_disconnect', latch=False)

    return JetAutoHilNode


def serve_tcp(
    node,
    host: str,
    port: int,
    token: str,
    stop_event: threading.Event,
    max_idle_s: float,
) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(1)
    srv.settimeout(0.5)
    last_activity = time.monotonic()
    print(f'JETAUTO_HIL_READY host={host} port={port} allow_actuation={node.allow_actuation}', flush=True)
    try:
        while not stop_event.is_set():
            if time.monotonic() - last_activity > max_idle_s:
                stop_event.set()
                break
            try:
                conn, _addr = srv.accept()
            except socket.timeout:
                continue
            last_activity = time.monotonic()
            conn.settimeout(2.0)
            authed = False
            try:
                f_in = conn.makefile('r', encoding='utf-8', newline='\n')
                while not stop_event.is_set():
                    raw = f_in.readline(MAX_LINE_BYTES + 1)
                    if not raw:
                        break
                    if len(raw) > MAX_LINE_BYTES or not raw.endswith('\n'):
                        # Unframed or oversize line: reject before it can grow the buffer.
                        conn.sendall((json.dumps({'type': 'error', 'reason': 'line_too_long'}) + '\n').encode('utf-8'))
                        break
                    last_activity = time.monotonic()
                    line = raw.strip()
                    if not line:
                        continue
                    try:
                        req = json.loads(line)
                    except json.JSONDecodeError:
                        conn.sendall((json.dumps({'type': 'error', 'reason': 'bad_json'}) + '\n').encode('utf-8'))
                        continue
                    cmd = req.get('cmd')
                    if not authed:
                        provided = str(req.get('token', ''))
                        if cmd == 'hello' and hmac.compare_digest(provided, token):
                            authed = True
                            resp = {
                                'type': 'hello_ok',
                                'allow_actuation': node.allow_actuation,
                                'limits': {
                                    'max_vx_mps': MAX_VX_MPS,
                                    'max_vy_mps': MAX_VY_MPS,
                                    'max_wz_rad_s': MAX_WZ_RAD_S,
                                    'min_battery_v': MIN_BATTERY_V,
                                    'watchdog_timeout_s': WATCHDOG_TIMEOUT_S,
                                    'front_stop_m': FRONT_STOP_M,
                                },
                            }
                            conn.sendall((json.dumps(resp) + '\n').encode('utf-8'))
                        else:
                            conn.sendall((json.dumps({'type': 'error', 'reason': 'unauthorized'}) + '\n').encode('utf-8'))
                            break
                        continue

                    if cmd == 'telemetry':
                        resp = node.telemetry()
                    elif cmd in ('cmd_vel', 'stop', 'clear_estop'):
                        resp = node.apply_cmd_vel(req)
                    elif cmd == 'shutdown':
                        node.emergency_stop()
                        conn.sendall((json.dumps({'type': 'ack', 'ok': True, 'reason': 'shutting_down'}) + '\n').encode('utf-8'))
                        stop_event.set()
                        break
                    else:
                        resp = {'type': 'error', 'reason': f'unknown_cmd:{cmd}'}
                    conn.sendall((json.dumps(resp) + '\n').encode('utf-8'))
            except Exception:
                pass
            finally:
                node.emergency_stop()
                try:
                    conn.close()
                except Exception:
                    pass
    finally:
        node.emergency_stop()
        srv.close()


def main() -> int:
    import rclpy

    parser = argparse.ArgumentParser(description='On-robot ROS 2 Humble HIL daemon for Hiwonder JetAuto Pro.')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=9350)
    parser.add_argument('--token', required=True)
    parser.add_argument('--allow-actuation', action='store_true', default=False)
    parser.add_argument('--max-idle-s', type=float, default=120.0)
    args = parser.parse_args()

    node_cls = _create_ros_node_class()
    rclpy.init()
    node = node_cls(allow_actuation=args.allow_actuation)
    stop_event = threading.Event()
    t = threading.Thread(
        target=serve_tcp,
        args=(node, args.host, args.port, args.token, stop_event, args.max_idle_s),
        daemon=True,
    )
    t.start()
    try:
        while rclpy.ok() and not stop_event.is_set():
            rclpy.spin_once(node, timeout_sec=0.05)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        node.emergency_stop()
        node.destroy_node()
        rclpy.shutdown()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
