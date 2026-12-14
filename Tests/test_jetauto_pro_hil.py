"""Regression tests for fail-closed ROS 2 TCP HIL bridge safety invariants."""
from __future__ import annotations

import json
import math
from pathlib import Path
import threading
import time

import pytest

from amr_sched.unified_runtime.physical_closed_loop import PhysicalRobotBridge
from tools.jetauto_hil import amr_hil_daemon
from tools.jetauto_hil.run_jetauto_amr_hil import (
    JetAutoTcpClient,
    run_stage1_dry_run,
)

ROOT = Path(__file__).resolve().parents[1]


class _MockJetAutoNode:
    """In-memory mock matching JetAutoHilNode TCP contract for offline CI verification."""

    def __init__(self, *, allow_actuation: bool = False):
        self.allow_actuation = allow_actuation
        self.emergency_stops = 0
        self._pose = {'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'vx': 0.0, 'vy': 0.0, 'wz': 0.0}

    def telemetry(self) -> dict:
        return {
            'type': 'telemetry',
            'ts_mono': round(time.monotonic(), 4),
            'robot_model': 'Hiwonder_JetAuto_Pro',
            'allow_actuation': self.allow_actuation,
            'estop_latched': False,
            'estop_reason': None,
            'active_motion': False,
            'cmd_count': 0,
            'zero_stop_count': self.emergency_stops,
            'battery_v': 11.8,
            'battery_age_s': 0.01,
            'odom': dict(self._pose),
            'odom_age_s': 0.01,
            'scan': {
                'num_rays': 360,
                'min_all_m': 1.5,
                'min_front_m': 1.5,
                'min_rear_m': None,
                'min_left_m': 1.8,
                'min_right_m': 1.7,
                'obstacles_odom': [[1.5, 0.0, 0.06], [0.0, 1.8, 0.06]],
            },
            'scan_age_s': 0.02,
        }

    def apply_cmd_vel(self, req: dict) -> dict:
        if req.get('cmd') == 'stop':
            self.emergency_stops += 1
            return {'type': 'ack', 'ok': True, 'applied': [0.0, 0.0, 0.0], 'reason': 'explicit_stop'}
        if not self.allow_actuation or not bool(req.get('actuation_enabled', False)):
            return {'type': 'ack', 'ok': False, 'applied': [0.0, 0.0, 0.0], 'reason': 'actuation_disabled'}
        vx = max(-amr_hil_daemon.MAX_VX_MPS, min(amr_hil_daemon.MAX_VX_MPS, float(req.get('vx', 0.0))))
        vy = max(-amr_hil_daemon.MAX_VY_MPS, min(amr_hil_daemon.MAX_VY_MPS, float(req.get('vy', 0.0))))
        wz = max(-amr_hil_daemon.MAX_WZ_RAD_S, min(amr_hil_daemon.MAX_WZ_RAD_S, float(req.get('wz', 0.0))))
        return {'type': 'ack', 'ok': True, 'applied': [vx, vy, wz], 'reason': 'applied'}

    def emergency_stop(self) -> None:
        self.emergency_stops += 1


def _start_mock_server(node: _MockJetAutoNode, token: str):
    import socket

    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()

    stop_event = threading.Event()
    thread = threading.Thread(
        target=amr_hil_daemon.serve_tcp,
        args=(node, '127.0.0.1', port, token, stop_event, 15.0),
        daemon=True,
    )
    thread.start()
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.05)
    return port, stop_event, thread


def test_jetauto_daemon_hard_safety_limits():
    assert amr_hil_daemon.MAX_VX_MPS <= 0.08
    assert amr_hil_daemon.MAX_VY_MPS <= 0.06
    assert amr_hil_daemon.MAX_WZ_RAD_S <= 0.35
    assert amr_hil_daemon.MIN_BATTERY_V >= 10.5
    assert amr_hil_daemon.WATCHDOG_TIMEOUT_S <= 0.25
    assert amr_hil_daemon.FRONT_STOP_M >= 0.25
    assert math.isclose(amr_hil_daemon._yaw_from_quat(0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4)), math.pi / 2, abs_tol=1e-6)


def test_jetauto_tcp_protocol_auth_and_fail_closed_dry_run(tmp_path):
    token = 'unit-test-token-jetauto'
    node = _MockJetAutoNode(allow_actuation=False)
    port, stop_event, thread = _start_mock_server(node, token)
    try:
        with pytest.raises(RuntimeError, match='Handshake failed'):
            JetAutoTcpClient('127.0.0.1', port, 'wrong-token')

        client = JetAutoTcpClient('127.0.0.1', port, token)
        try:
            out_json = tmp_path / 'stage1_mock.json'
            report = run_stage1_dry_run(client, samples=3, out_path=out_json, host_label='127.0.0.1')
            assert report['actuation_enabled'] is False
            assert report['fail_closed_actuation_denial_verified'] is True
            assert report['samples_collected'] == 3
            reconcile = report['physical_bridge_wal_drill']['reconcile_result']
            assert reconcile['reconciled'] is True
            assert reconcile['can_redispatch'] is True
            assert all(reconcile['domains'].values())
        finally:
            client.shutdown()
            client.close()
    finally:
        stop_event.set()
        thread.join(timeout=3.0)
    assert node.emergency_stops >= 1


def test_physical_bridge_active_corridor_disconnect_reconciliation(tmp_path):
    """Regression guard for the corridor-set unhashable TypeError discovered during Stage 1 HIL."""
    sim_clock = [1000.0]
    bridge = PhysicalRobotBridge(
        nodes={'A': (0.0, 0.0), 'B': (0.30, 0.0)},
        edges=[('A', 'B', 'corridor:lab_ab', False)],
        clock=lambda: sim_clock[0],
        freshness_s=2.0,
        nominal_speed_mps=0.08,
        journal_path=tmp_path / 'jetauto_reconcile.sqlite',
    )
    bridge.calibrate([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)])
    bridge.ingest_pose('jetauto_pro_01', 0.0, 0.0, 0.0, sim_clock[0], 'stopped')
    bridge.dispatch_a_to_b('jetauto_pro_01', 'A', 'B', 'ORD-JETAUTO-REG-001', 'wheelset', 'msg-reg-001')
    sim_clock[0] += 3.0
    bridge.poll_watchdog()
    res = bridge.reconcile_disconnect(
        'jetauto_pro_01',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': sim_clock[0], 'state': 'stopped'},
        action_states=[],
        observed_payload=None,
        locked_corridors=frozenset({'corridor:lab_ab'}),
        wms_expected_payload=None,
        now_monotonic=sim_clock[0],
    )
    assert res['reconciled'] is True
    assert res['can_redispatch'] is True
    assert res['mismatches'] == []
    assert all(res['domains'].values())
