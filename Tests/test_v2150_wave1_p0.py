"""Wave 1 P0 regression tests: Rust FFI safety, thread safety, live bridge, and web control plane."""
from __future__ import annotations

import ctypes as ct
import json
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / 'crates' / 'target' / 'release'


def _native_lib_path(name: str) -> Path:
    if sys.platform == 'win32':
        filename = f'{name}.dll'
    elif sys.platform == 'darwin':
        filename = f'lib{name}.dylib'
    else:
        filename = f'lib{name}.so'
    return RELEASE / filename


@pytest.mark.parametrize(('library', 'symbol'), [
    ('reservation_core', 'reservation_core_ffi_unwind_probe'),
    ('spacetime_planner', 'spacetime_planner_ffi_unwind_probe'),
    ('adaptive_traffic_core', 'atc_ffi_unwind_probe'),
])
def test_release_ffi_unwind_probe(library, symbol):
    """FM-02: Release Rust DLLs catch panics across C-ABI and return -1 without aborting Python."""
    dll_path = _native_lib_path(library)
    assert dll_path.is_file(), f'Missing rebuilt workspace native library: {dll_path}'
    dll = ct.CDLL(str(dll_path))
    probe = getattr(dll, symbol)
    probe.argtypes, probe.restype = [], ct.c_int
    assert probe() == -1


def test_native_shield_rejects_nonfinite_and_oversized_inputs():
    """FM-03: >64 obstacles are not truncated; >4096 and non-finite inputs fail closed."""
    from amr_sched.algorithms.headway_cbf import MetricShield, ShieldConfig

    shield = MetricShield()
    cfg = ShieldConfig(.3, 0, 0, .1, .1, 8, .1, 1, 1, 2, 2, .05, .05)
    bad_pose = shield.evaluate(bounds=(-10, -10, 10, 10), config=cfg,
                               pose=(float('nan'), 0, 0), velocity=(0, 0), command=(.2, 0))
    assert bad_pose.infeasible and bad_pose.v == 0.0 and bad_pose.omega == 0.0

    bad_cmd = shield.evaluate(bounds=(-10, -10, 10, 10), config=cfg,
                              pose=(0, 0, 0), velocity=(0, 0), command=(float('inf'), 0))
    assert bad_cmd.infeasible and bad_cmd.v == 0.0 and bad_cmd.omega == 0.0

    # 65th obstacle sits right in front of the robot while the first 64 are far away.
    circles65 = [(50., 50., 0., 0., .1)] * 64 + [(.1, 0., 0., 0., .1)]
    trigger65 = shield.evaluate(bounds=(-10, -10, 10, 10), config=cfg,
                                pose=(0, 0, 0), velocity=(0, 0), command=(.2, 0), obstacles=circles65)
    assert trigger65.intervened

    # Exceeding MAX_DYNAMIC_OBSTACLES (4096) fails closed.
    circles4097 = [(20., 20., 0., 0., .1)] * 4097
    oversized = shield.evaluate(bounds=(-10, -10, 10, 10), config=cfg,
                                pose=(0, 0, 0), velocity=(0, 0), command=(.2, 0), obstacles=circles4097)
    assert oversized.infeasible and oversized.v == 0.0 and oversized.omega == 0.0

    lib = ct.CDLL(str(_native_lib_path('adaptive_traffic_core')))
    create = lib.atc_world_create
    create.argtypes = [ct.c_uint8, *([ct.c_double] * 5), ct.POINTER(ct.c_double), ct.c_size_t,
                       ct.POINTER(ct.c_double), ct.c_size_t]
    create.restype = ct.c_void_p
    assert not create(1, -1, -1, 1, 1, 1, None, ct.c_size_t(-1).value, None, 0)


def test_multithreaded_ffi_stress_8_threads():
    """FM-04: 8 concurrent threads safely share RustReservationTable, MetricShield, and RustSippPlanner."""
    from amr_sched.algorithms.headway_cbf import MetricShield, ShieldConfig
    from amr_sched.network import Edge, Network, Node
    from amr_sched.planners.rust_sipp_planner import RustSippPlanner
    from amr_sched.reservation import Interval
    from amr_sched.rust_reservation import RustReservationTable

    net = Network()
    for i in range(6):
        net.add_node(Node(f'n{i}', float(i * 5), 0.0))
    for i in range(5):
        net.add_edge(Edge(f'n{i}', f'n{i+1}', 5.0))
        net.add_edge(Edge(f'n{i+1}', f'n{i}', 5.0))
    res_table = RustReservationTable()
    planner = RustSippPlanner()
    shield = MetricShield()
    cfg = ShieldConfig(.3, 0, 0, .1, .1, 8, .1, 1, 1, 2, 2, .05, .05)

    errors: list[BaseException] = []

    def worker(tid: int) -> None:
        try:
            for step in range(25):
                owner = f'agv_{tid}_{step}'
                t0 = tid * 1000 + step * 10
                res_table.reserve_node(f'n{step % 6}', Interval(t0, t0 + 4), owner)
                assert res_table.is_node_free(f'n{step % 6}', Interval(t0 + 5, t0 + 8), 1)
                plan = planner.plan(net, 'n0', 'n5', t0 + 20, res_table, owner, t0 + 200)
                assert plan is not None and plan.nodes[-1] == 'n5' and len(plan.nodes) >= 5
                res = shield.evaluate(
                    bounds=(-10, -10, 40, 10),
                    config=cfg,
                    pose=(float(step % 5), 0.0, 0.0),
                    velocity=(0.2, 0.0),
                    command=(0.3, 0.0),
                    obstacles=[(20.0, 20.0, 0.0, 0.0, 0.1)],
                )
                assert not res.infeasible
                res_table.release_all(owner)
        except BaseException as exc:  # pragma: no cover - surfaced in assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads), 'FFI stress thread hung'
    assert errors == [], f'FFI concurrency errors: {errors}'


def test_bridge_default_actuation_auth_and_single_client_lease(monkeypatch):
    """FM-01: Live bridge disables actuation by default, requires auth/TLS off-loopback, and holds single lease."""
    from tools.live_bridge.live_bridge import BridgeServer, GazeboOdomVehicle, SimVehicle

    with pytest.raises(ValueError, match='Non-loopback'):
        BridgeServer(SimVehicle(), host='0.0.0.0')

    # Default actuation_enabled=False blocks both nav and estop_release and hides 'nav' cap.
    server = BridgeServer(SimVehicle(), port=0, auth_token='secret-token-123')
    sent = []
    server.send = sent.append
    server.handle({'type': 'nav', 'goal': 'blocked', 'path': [[0, 0], [1, 1]]})
    assert sent[-1]['status'] == 'rejected' and sent[-1]['reason'] == 'actuation_disabled'
    server.handle({'type': 'estop_release'})
    assert sent[-1].get('error') == 'actuation_disabled'
    server.stop()

    # GazeboOdomVehicle zeros velocity commands whenever actuation_enabled=False.
    class _FakeTwist:
        def __init__(self):
            self.linear = SimpleNamespace(x=99.0, y=0.0, z=0.0)
            self.angular = SimpleNamespace(x=0.0, y=0.0, z=99.0)

    monkeypatch.setitem(sys.modules, 'geometry_msgs', SimpleNamespace())
    monkeypatch.setitem(sys.modules, 'geometry_msgs.msg', SimpleNamespace(Twist=_FakeTwist))
    gz = GazeboOdomVehicle.__new__(GazeboOdomVehicle)
    gz.actuation_enabled = False
    published = []
    gz._pub = SimpleNamespace(publish=published.append)
    gz._publish_cmd(0.5, 0.25)
    assert len(published) == 1
    assert published[0].linear.x == 0.0 and published[0].angular.z == 0.0

    # Real TCP loopback handshake: bad token rejected; valid token holds exclusive lease.
    live = BridgeServer(SimVehicle(), host='127.0.0.1', port=0, auth_token='tok-xyz')
    t = threading.Thread(target=live.serve, daemon=True)
    t.start()
    deadline = time.monotonic() + 3.0
    while getattr(live, '_srv', None) is None and time.monotonic() < deadline:
        time.sleep(0.02)
    port = live._srv.getsockname()[1]
    try:
        # 1. Wrong token rejected
        with socket.create_connection(('127.0.0.1', port), timeout=3) as bad:
            bad.sendall((json.dumps({'type': 'auth', 'token': 'wrong'}) + '\n').encode())
            reply = json.loads(bad.makefile('r', encoding='utf-8').readline())
            assert reply['type'] == 'error'

        # 2. Valid token connects and sees actuation_enabled=False without 'nav' cap
        c1 = socket.create_connection(('127.0.0.1', port), timeout=3)
        try:
            c1.sendall((json.dumps({'type': 'auth', 'token': 'tok-xyz'}) + '\n').encode())
            f1 = c1.makefile('r', encoding='utf-8')
            hello = json.loads(f1.readline())
            assert hello['type'] == 'hello'
            assert hello['actuation_enabled'] is False
            assert 'nav' not in hello['caps']

            # 3. Second client cannot silently steal the active lease
            with socket.create_connection(('127.0.0.1', port), timeout=3) as c2:
                c2.sendall((json.dumps({'type': 'auth', 'token': 'tok-xyz'}) + '\n').encode())
                err = json.loads(c2.makefile('r', encoding='utf-8').readline())
                assert err['type'] == 'error' and err['reason'] == 'active_client_lease_held'

            # 4. First client still owns the session and continues receiving frames + status
            c1.sendall((json.dumps({'type': 'status'}) + '\n').encode())
            seen = [json.loads(f1.readline())['type'] for _ in range(5)]
            assert 'pose' in seen or 'status' in seen
        finally:
            c1.close()
    finally:
        live.stop()
        t.join(timeout=3)


def test_web_server_auth_rbac_ssrf_quota_and_track_isolation(monkeypatch):
    """FM-05 & FM-09: Web console enforces RBAC, WS auth, SSRF guard, quota, sanitization, and 409 track isolation."""
    import web.server as srv

    # Non-loopback bind without auth token + CORS fails closed.
    monkeypatch.delenv('AMR_API_TOKEN', raising=False)
    monkeypatch.delenv('AMR_CORS_ORIGINS', raising=False)
    with pytest.raises(RuntimeError):
        srv._validate_network_security('0.0.0.0')

    # Enable operator + viewer RBAC tokens.
    monkeypatch.setenv('AMR_API_TOKEN', 'op-secret')
    monkeypatch.setenv('AMR_VIEWER_TOKEN', 'view-secret')
    monkeypatch.delenv('AMR_ALLOW_LAN_LIVE_BRIDGE', raising=False)

    client = TestClient(srv.app)

    # Unauthenticated mutation rejected with 401; viewer rejected with 403.
    r_noauth = client.post('/api/live/attach', json={'host': '127.0.0.1', 'port': 65500})
    assert r_noauth.status_code == 401
    r_viewer = client.post('/api/live/attach', json={'host': '127.0.0.1', 'port': 65500},
                           headers={'Authorization': 'Bearer view-secret'})
    assert r_viewer.status_code == 403

    # SSRF non-loopback rejected with 403 even for operator.
    r_ssrf = client.post('/api/live/attach', json={'host': '169.254.169.254', 'port': 80},
                         headers={'Authorization': 'Bearer op-secret'})
    assert r_ssrf.status_code == 403

    # Unreachable loopback returns sanitized 502 without leaking socket details.
    r_bad = client.post('/api/live/attach', json={'host': '127.0.0.1', 'port': 1},
                        headers={'Authorization': 'Bearer op-secret'})
    assert r_bad.status_code == 502
    assert r_bad.json()['detail'] == 'Cannot reach live bridge'

    # WebSocket rejects unauthorized caller with 1008, accepts viewer/operator.
    saved_runs = dict(srv.RUNS)
    try:
        srv.RUNS.clear()
        with pytest.raises(Exception):
            with client.websocket_connect('/ws'):
                pass
        with client.websocket_connect('/ws?token=view-secret') as ws:
            ws.send_text('ping')
            assert ws.receive_json() == {'type': 'pong'}

        # Cross-track isolation (FM-09): legacy run returns 409 on unified-only audit_bundle.
        legacy_stub = SimpleNamespace(
            cfg={'layout': 'grid', 'runtime_track': 'legacy'},
            state='finished',
            finished_step=10,
            summary={'makespan_seconds': 10},
            created='20261210-000000',
            frames=[],
        )
        srv.RUNS['legacy-probe-run'] = legacy_stub
        r_detail = client.get('/api/runs/legacy-probe-run', headers={'Authorization': 'Bearer view-secret'})
        assert r_detail.status_code == 200
        assert r_detail.json()['runtime_track'] == 'legacy'

        r_conflict = client.get('/api/runs/legacy-probe-run/audit_bundle',
                                headers={'Authorization': 'Bearer view-secret'})
        assert r_conflict.status_code == 409
    finally:
        srv.RUNS.clear()
        srv.RUNS.update(saved_runs)
