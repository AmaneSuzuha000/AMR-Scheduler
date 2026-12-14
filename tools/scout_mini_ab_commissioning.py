#!/usr/bin/env python3
"""SCOUT Mini commissioning preflight; never sends a physical motion command."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from ipaddress import ip_address
import json
from math import atan2, cos, dist, isfinite, sin
from pathlib import Path
import re
import ssl
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.hil_transport import (  # noqa: E402
    MqttVda5050Transport, run_closed_loop_hil_twin_demo,
)
from amr_sched.unified_runtime.physical_closed_loop import (  # noqa: E402
    CalibratedSE2Transform, VALIDATION_TIER,
)

_SCOPE = dict(actuation_enabled=False, physical_validation=False, validation_tier=VALIDATION_TIER)
_FRAME = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:/[A-Za-z][A-Za-z0-9_]*)*')
_ENV = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
_DRILLS = ('nominal', 'pose_drift', 'comms_timeout')


def _named_frame(value, field):
    if not isinstance(value, str) or not _FRAME.fullmatch(value):
        raise ValueError(f'{field}: expected a concrete frame or ROS name')
    return value


def _finite(value):
    try:
        return type(value) in (float, int) and isfinite(value)
    except OverflowError:
        return False


def _point(value, field):
    if not isinstance(value, list) or len(value) != 2 or not all(_finite(v) for v in value):
        raise ValueError(f'{field}: expected two finite coordinates in metres')
    return tuple(value)


def _survey(row, field):
    if not isinstance(row, dict):
        raise ValueError(f'{field}: expected map_xy_m and world_xy_m')
    return (_point(row.get('map_xy_m'), f'{field}.map_xy_m'),
            _point(row.get('world_xy_m'), f'{field}.world_xy_m'))


def _calibrate(manifest):
    row = manifest.get('calibration')
    if not isinstance(row, dict):
        raise ValueError('calibration: expected an object')
    frame_in, frame_out = (_named_frame(row.get(key), f'calibration.{key}')
                           for key in ('map_frame', 'world_frame'))
    if frame_in == frame_out:
        raise ValueError('calibration: map_frame and world_frame must identify distinct frames')
    rows = row.get('landmarks')
    if not isinstance(rows, list) or len(rows) < 3:
        raise ValueError('calibration.landmarks: expected at least three surveyed landmark pairs')
    points, targets = zip(*(_survey(item, f'calibration.landmarks[{i}]') for i, item in enumerate(rows)))
    a = points[0]
    if len(set(points)) != len(points) or len(set(targets)) != len(targets) or not any(
            abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > 1e-8
            for i, b in enumerate(points[1:], 2) for c in points[i:]):
        raise ValueError('calibration.landmarks: expected distinct, non-collinear landmarks')
    transform = CalibratedSE2Transform.fit(points, targets)
    if not all(_finite(value) for value in asdict(transform).values()):
        raise ValueError('calibration: non-finite SE(2) fit')
    check_residual = None
    if 'check_landmark' in row:
        check, target = _survey(row['check_landmark'], 'calibration.check_landmark')
        if check in points or target in targets:
            raise ValueError('calibration.check_landmark: must be independent of the fit')
        check_residual = dist(transform.map_to_world(*check), target)
        if not check_residual <= .05:
            raise ValueError('calibration.check_landmark: residual exceeds 0.05 m')
    return frame_in, frame_out, transform, check_residual


def _waypoints(manifest, transform):
    rows = manifest.get('waypoints')
    if not isinstance(rows, dict) or set(rows) != {'A', 'B'}:
        raise ValueError('waypoints: expected exactly A and B')
    output = {}
    for key in ('A', 'B'):
        row = rows[key]
        if not isinstance(row, dict) or not isinstance(row.get('node_id'), str) or not row['node_id'].strip():
            raise ValueError(f'waypoints.{key}.node_id: expected a site map node ID')
        x, y = _point(row.get('map_xy_m'), f'waypoints.{key}.map_xy_m')
        yaw = row.get('map_yaw_rad')
        if not _finite(yaw):
            raise ValueError(f'waypoints.{key}.map_yaw_rad: expected a finite yaw')
        world = transform.map_to_world(x, y)
        if not all(_finite(v) for v in world):
            raise ValueError(f'waypoints.{key}: transformed pose is not finite')
        output[key] = dict(node_id=row['node_id'], map_xy_m=[x, y], map_yaw_rad=yaw,
                           world_xy_m=list(world), world_yaw_rad=atan2(sin(yaw + transform.yaw),
                                                                      cos(yaw + transform.yaw)))
    a, b = output['A'], output['B']
    if a['node_id'] == b['node_id'] or dist(a['map_xy_m'], b['map_xy_m']) <= 1e-8:
        raise ValueError('waypoints: A and B must identify distinct map locations')
    return output


def _ros_config(row, frame):
    if not isinstance(row, dict):
        raise ValueError('ros2: expected an object')
    namespace = row.get('namespace')
    if not isinstance(namespace, str) or not namespace.startswith('/'):
        raise ValueError('ros2.namespace: expected an absolute namespace')
    if namespace != '/':
        _named_frame(namespace[1:], 'ros2.namespace')
    domain = row.get('domain_id')
    if type(domain) is not int or not 0 <= domain <= 232:
        raise ValueError('ros2.domain_id: expected an integer from 0 to 232')
    if row.get('frame_id') != frame:
        raise ValueError('ros2.frame_id must match the calibrated waypoint output frame')
    return dict(namespace=namespace, domain_id=domain, frame_id=frame,
                action=namespace.rstrip('/') + '/navigate_through_poses')


def _mqtt_config(row, frame, base_dir):
    if not isinstance(row, dict):
        raise ValueError('mqtt: expected an object')
    host, port = row.get('host'), row.get('port')
    if not isinstance(host, str) or not host:
        raise ValueError('mqtt.host: expected a DNS name or IP, not a URL')
    try:
        ip_address(host)
    except ValueError:
        if len(host) > 253 or not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label)
                                      for label in host.removesuffix('.').split('.')):
            raise ValueError('mqtt.host: expected a DNS name or IP, not a URL') from None
    if type(port) is not int or not 1 <= port <= 65535 or row.get('tls') is not True:
        raise ValueError('mqtt: expected a valid TCP port and tls=true')
    if row.get('map_id') != frame:
        raise ValueError('mqtt.map_id must match the calibrated waypoint output frame')
    if {'username', 'password', 'token'} & row.keys():
        raise ValueError('mqtt: use credential environment references, not inline secrets')
    for field in ('username_env', 'password_env'):
        if not isinstance(row.get(field), str) or not _ENV.fullmatch(row[field]):
            raise ValueError(f'mqtt.{field}: expected an environment variable name')
    if row['username_env'] == row['password_env']:
        raise ValueError('mqtt: username and password must use distinct environment references')
    ca = row.get('ca_file')
    if not isinstance(ca, str) or not ca.strip():
        raise ValueError('mqtt.ca_file: expected a path to a broker CA certificate')
    try:
        ssl.create_default_context(cafile=str(base_dir / ca))
    except (OSError, ValueError):
        raise ValueError('mqtt.ca_file: could not load a CA certificate') from None
    topic = MqttVda5050Transport.format_topic(row.get('manufacturer'), row.get('serial_number'), 'order')
    return dict(host=host, port=port, tls=True, map_id=frame, order_topic=topic,
                credential_references_validated=True, credential_values_checked=False)


def dry_run_manifest(path: Path) -> dict:
    """Validate the local manifest offline; no DNS, DDS, MQTT, or credential reads."""
    manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict):
        raise ValueError('manifest: expected a JSON object')
    if manifest.get('actuation_enabled', False) is not False:
        raise ValueError('manifest: actuation_enabled must be false')
    source, destination, transform, check_residual = _calibrate(manifest)
    waypoints = _waypoints(manifest, transform)
    interface = manifest.get('command_interface')
    if interface not in ('ros2', 'mqtt') or interface not in manifest:
        raise ValueError('command_interface: select one configured interface (ros2 or mqtt)')
    config = {}
    if 'ros2' in manifest:
        config['ros2'] = _ros_config(manifest['ros2'], destination)
    if 'mqtt' in manifest:
        config['mqtt'] = _mqtt_config(manifest['mqtt'], destination, path.parent)
    return dict(_SCOPE, mode='dry_run_manifest', passed=True, simulation_only=False,
                network_checked=False, dispatch_attempted=False, arrival_verified=False,
                command_interface=interface, config=config, waypoints=waypoints,
                calibration=dict(asdict(transform), map_frame=source, world_frame=destination,
                                 check_landmark_residual_m=check_residual))


def twin_loopback(*, drill='nominal', subprocess_worker=True) -> dict:
    """Dispatch the frozen Railway03 A→B leg via the verified loopback transport."""
    audit = run_closed_loop_hil_twin_demo(drill=drill, subprocess_worker=subprocess_worker)
    receipts = [row for row in audit['timeline'] if row['phase'] == 'DELIVERY_RECEIPT']
    return dict(audit, **_SCOPE, mode='twin_loopback', simulation_only=True,
                network_checked=False, dispatch_attempted=bool(audit['vda_orders_sent']),
                start_node='dock_mainline', goal_node='dock_bogie_sub_line',
                arrival_verified=bool(audit['passed'] and len(receipts) == 1 and receipts[0]['wms_status'] == 'RECEIVED'),
                arrival_receipt=receipts[0] if receipts else None)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('twin_loopback', 'dry_run_manifest'), default='twin_loopback')
    parser.add_argument('--manifest', type=Path, help='Site calibration, waypoints, and transport JSON')
    parser.add_argument('--drill', choices=_DRILLS, help='Run a nominal, drift, or timeout loopback drill')
    worker_options = parser.add_mutually_exclusive_group()
    worker_options.add_argument('--thread-worker', dest='subprocess_worker', action='store_false')
    worker_options.add_argument('--subprocess-worker', dest='subprocess_worker', action='store_true')
    parser.set_defaults(subprocess_worker=True)
    parser.add_argument('--json-out', type=Path, help='Also write the JSON audit to this file')
    parser.add_argument('--i-confirm-onsite-estop-and-safety-signoff', action='store_true',
                        help='Does not arm either mode; live dispatch requires a separate approved deployment')
    args = parser.parse_args(argv)
    try:
        if args.i_confirm_onsite_estop_and_safety_signoff:
            raise ValueError('Live actuation refused: these modes do not connect to or authenticate to site endpoints. '
                             'Use the separately approved site controller after safety sign-off.')
        if args.mode == 'dry_run_manifest':
            if args.manifest is None or args.drill is not None:
                raise ValueError('dry_run_manifest requires --manifest and does not accept --drill')
            audit = dry_run_manifest(args.manifest)
        else:
            if args.manifest is not None:
                raise ValueError('twin_loopback uses frozen twin waypoints; use dry_run_manifest for site waypoints')
            audit = twin_loopback(drill=args.drill or 'nominal', subprocess_worker=args.subprocess_worker)
    except (ValueError, OSError, EOFError, RuntimeError, OverflowError) as exc:
        audit = dict(_SCOPE, mode=args.mode, simulation_only=args.mode == 'twin_loopback', passed=False,
                     arrival_verified=False, error=str(exc))
    text = json.dumps(audit, ensure_ascii=True, allow_nan=False, indent=2)
    if args.json_out:
        args.json_out.write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0 if audit['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
