"""Phase 2 Wave 1 security and physical-safety regressions.

# W1-SecHIL verification report

Run w1_sechil on base 97fb3db.

The exclusive writable-file list excludes final_report.md. This module's
documentation contains the report within the authorized ownership boundary.
The existing final_report.md contains another run's report.

## Modified files

- web/server.py implements viewer-only and operator RBAC, constant-time HTTP
  and WebSocket token checks, trimmed CORS validation, a bounded token bucket,
  map upload limits, atomic revision-pinned projections, expected_revision
  conflicts, and rejection of an empty tpg_mode.
- web/live_source.py serializes attach/detach and joins the previous listener.
- amr_sched/unified_runtime/physical_closed_loop.py flattens corridor claims,
  persists disconnect holds and safety epochs, restores fail-closed recovery,
  and inhibits held dispatch, intent replay, and arrival confirmation.
- amr_sched/unified_runtime/durable_journal.py atomically checkpoints physical
  state and matching safety metadata and detects absent or corrupt safety data.
- amr_sched/unified_runtime/custody.py rejects retired workpiece registration.
- amr_sched/unified_runtime/mes_wms_adapter.py validates replenishment receipts
  against open requests in both in-memory and durable operation.
- amr_sched/unified_runtime/hil_transport.py rejects retained observations,
  foreign identities, and stale MQTT headers, timestamps, and order sequences.
- amr_sched/live.py validates TLS and tokens before both bind entry points and
  bounds each client's queue size.
- amr_sched/cvcr/transaction.py restores complete Python or native reservation
  checkpoints after commit exceptions, including unrelated reservations.
- tools/live_bridge/live_bridge.py stops stale-odometry actuation in the
  controller and bridge loop and rejects navigation until fresh poses arrive.
- tools/live_bridge/nav2_scheduler.py defaults telemetry to loopback, requires
  explicit remote opt-in, bounds clients and worker queues, moves sends into
  workers, and records cancel-ack failures.
- Tests/test_phase2_w1_security_hil.py adds 62 regression cases, including all
  32 five-domain combinations and failed safety-checkpoint write rollback.

## Verification

The required seven-suite pytest selection passed with exit 0 and 111 tests.

| Suite | Passed |
| --- | --- |
| test_phase2_w1_security_hil.py | 62 |
| test_v2150_wave1_p0.py | 7 |
| test_v2150_wave2_p1.py | 7 |
| test_v2150_wave3_p2.py | 7 |
| test_v320_r3_endpoints.py | 11 |
| test_v300_live_performance_gates.py | 10 |
| test_repo_engineering_lints.py | 7 |
| Total | 111 |

python -B tools/verify_demo_b.py passed with exit 0 and PASS. It received
200 frames and observed 16 state transitions.

Additional durable HIL, Nav2 lifecycle, CVCR fault-recovery, and fleet-admission
suites passed 67 tests with two legacy-owner deprecation warnings.

The whitespace check passed with Git's cr-at-eol setting for the existing
Nav2 source line-ending convention. Frozen paths have zero content diff.

## Implementation choices and verification scope

Snapshots reuse UnifiedSession's monotonic publication revision counter. Map
uploads are capped at 2 MiB, 1000 nodes, and 4000 edges per graph collection.
Rate state holds at most 10000 clients. Invalid rates fall back to 250 RPS.
Live queues accept sizes from 1 through 1024. Nav2 telemetry allows 16 clients
with eight queued messages per client. A supplied safety_epoch pins fresh
five-domain reconciliation to the current durable epoch.

Gazebo actuation, Nav2 socket stalls, cancel acknowledgement, and MQTT ingress
were verified using mocks. Demo B exercised real loopback TCP transport.
"""
from __future__ import annotations

import ast
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from queue import Empty, Full, Queue
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request
from starlette.responses import JSONResponse

from amr_sched.unified_runtime.custody import CustodyError, CustodyStore
from amr_sched.unified_runtime.hil_transport import MqttVda5050Transport
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.models import KittingMode
from amr_sched.unified_runtime.physical_closed_loop import PhysicalRobotBridge, Pose
from web import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv('AMR_API_TOKEN', raising=False)
    monkeypatch.delenv('AMR_VIEWER_TOKEN', raising=False)
    monkeypatch.setenv('AMR_RATE_LIMIT_RPS', '1000000')
    monkeypatch.setenv('AMR_RATE_LIMIT_BURST', '1000000')
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path / 'runs')
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    server.RUNS.clear()
    server._rate_state.clear()
    with TestClient(server.app) as value:
        yield value
    server.RUNS.clear()
    server._rate_state.clear()


@pytest.mark.parametrize('operator,viewer', [('', ''), ('api', ''), ('', 'viewer'), ('api', 'viewer')])
def test_auth_matrix(client, monkeypatch, operator, viewer):
    monkeypatch.setenv('AMR_API_TOKEN', operator)
    monkeypatch.setenv('AMR_VIEWER_TOKEN', viewer)
    body = {'tasks': [{'task_id': 'a', 'preferred_robot': 'r', 'earliest_start_s': 0, 'duration_s': 1}]}
    for token in ('', 'wrong', 'api', 'viewer'):
        headers = {'Authorization': f'Bearer {token}'} if token else {}
        authenticated = bool(token and token in (operator, viewer))
        expected_read = 200 if not (operator or viewer) or authenticated else 401
        expected_write = 200
        if operator or viewer:
            expected_write = 401 if not authenticated else (200 if token == operator else 403)
        assert client.get('/api/config', headers=headers).status_code == expected_read
        assert client.post('/api/r3/dispatch', headers=headers, json=body).status_code == expected_write


def test_viewer_only_websocket_requires_auth(client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    monkeypatch.setenv('AMR_VIEWER_TOKEN', 'viewer')
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect('/ws'):
            pass
    assert exc.value.code == 1008


def test_cors_whitespace_wildcard_is_rejected(monkeypatch):
    monkeypatch.setenv('AMR_API_TOKEN', 'api')
    monkeypatch.setenv('AMR_CORS_ORIGINS', ' *')
    with pytest.raises(RuntimeError):
        server._validate_network_security('0.0.0.0')


def test_nonfinite_rate_stays_active_and_clients_are_bounded(monkeypatch):
    monkeypatch.delenv('AMR_API_TOKEN', raising=False)
    monkeypatch.delenv('AMR_VIEWER_TOKEN', raising=False)
    monkeypatch.setenv('AMR_RATE_LIMIT_RPS', 'nan')
    monkeypatch.setenv('AMR_RATE_LIMIT_BURST', '1')
    monkeypatch.setattr(server.time, 'monotonic', lambda: 10.0)
    server._rate_state.clear()

    async def run():
        async def ok(_request):
            return JSONResponse({})

        async def request(ip):
            scope = {'type': 'http', 'method': 'GET', 'path': '/api/status',
                     'headers': [], 'client': (ip, 1), 'scheme': 'http', 'query_string': b''}
            return await server._control_security(Request(scope), ok)

        assert (await request('first')).status_code == 200
        assert (await request('first')).status_code == 429
        for index in range(server.RATE_MAX_ENTRIES + 3):
            assert (await request(str(index))).status_code == 200
        assert len(server._rate_state) == server.RATE_MAX_ENTRIES

    try:
        asyncio.run(run())
    finally:
        server._rate_state.clear()


def test_map_caps_precede_registry_validation(client, monkeypatch):
    registry = Mock()
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry', registry)
    assert client.post('/api/maps/register', content=b'x' * (server.MAX_MAP_BODY_BYTES + 1)).status_code == 413
    assert client.post('/api/maps/register', json={'nodes': [{}] * (server.MAX_MAP_NODES + 1)}).status_code == 422
    assert client.post('/api/maps/register', json={
        'payload': {'six_graph_bundle': {'G2': {'edges': [{}] * (server.MAX_MAP_EDGES + 1)}}}
    }).status_code == 422
    registry.register.assert_not_called()


def test_chunked_map_body_is_bounded(client, monkeypatch):
    registry = Mock()
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry', registry)
    response = client.post('/api/maps/register', content=iter([b'x' * 1048576] * 3))
    assert response.status_code == 413
    registry.register.assert_not_called()


def _launch(client):
    response = client.post('/api/run', json=dict(
        n_agvs=4, n_tasks=4, max_steps=5000, speed=1,
        layout='MAP01_v2', enable_r3_runtime=True))
    assert response.status_code == 200, response.text
    session_id = response.json()['session_id']
    return session_id


@pytest.mark.parametrize('endpoint', ['/api/r3', '/api/integration/snapshot'])
def test_snapshot_revision_is_atomic(client, monkeypatch, endpoint):
    session_id = _launch(client)
    session = server.RUNS[session_id].session
    original_publish = session._publish
    observed = []

    def publish(frame):
        original_publish(frame)
        if endpoint == '/api/r3':
            observed.append((frame.state_revision, deepcopy(session.r3_projection())))
        else:
            observed.append((frame.state_revision, {'workorders': session.mes_wms.list_workorders()}))

    monkeypatch.setattr(session, '_publish', publish)
    with session._writer:
        publish(session.latest_frame)
    params = {'session_id': session_id}
    if endpoint.endswith('snapshot'):
        params['name'] = 'mes_workorders'

    def write():
        for _ in range(8):
            session.step(0.1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(write)
        responses = [client.get(endpoint, params=params).json() for _ in range(8)]
        worker.result(timeout=10)
    by_revision = dict(observed)
    for response in responses:
        revision = response['state_revision']
        expected = by_revision[revision]
        if endpoint == '/api/r3':
            expected = dict(expected, revision=revision)
            assert response['data'] == expected
        else:
            assert response['data']['payload'] == expected
    latest = client.get(endpoint, params=params).json()
    assert client.get(endpoint, params=dict(params, expected_revision=latest['state_revision'])).status_code == 200
    assert client.get(endpoint, params=dict(params, expected_revision=latest['state_revision'] + 1)).status_code == 409
    # Publish at fixed simulation time to exercise revision independence from engine.now.
    with session._writer:
        previous = session.latest_frame
        session._publish(replace(previous, state_revision=previous.state_revision + 1, frame_seq=previous.frame_seq + 1))
    current = client.get(endpoint, params=params).json()
    assert current['sim_time_s'] == latest['sim_time_s']
    assert current['state_revision'] > latest['state_revision']
    if endpoint == '/api/r3':
        assert current['data']['revision'] == current['state_revision']


def test_empty_tpg_mode_is_rejected(client):
    assert client.post('/api/r3/dispatch', json={'tasks': [], 'tpg_mode': ''}).status_code in {400, 422}


def _bridge(path):
    return PhysicalRobotBridge({'A': (0, 0), 'B': (5, 0)},
                               [('A', 'B', ('ab',), False)],
                               clock=lambda: 10.0, freshness_s=5.0, journal_path=path)


def _active_bridge(path):
    bridge = _bridge(path)
    bridge.calibrate([(0, 0), (5, 0)], [(0, 0), (5, 0)])
    bridge._clock = lambda: 9.0
    bridge.ingest_pose('r', 0, 0, 0, 9.0, 'stopped')
    from amr_sched.unified_runtime.physical_closed_loop import MockWireBroker
    bridge.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')
    bridge._clock = lambda: 10.0
    bridge.send_intent('pickup', MockWireBroker())
    bridge.ingest_pose('r', 0, 0, 0, 10.0, 'aligned')
    bridge.confirm_arrival('order', 'r', 'A', 10.0, 'delivery')
    bridge.send_intent('delivery', MockWireBroker())
    return bridge


def _domains(mask, epoch=None):
    observed = 'bogie' if mask & 16 else 'unexpected'
    return dict(vehicle_state=dict(x=0.0, y=0.0, yaw=0.0, timestamp=10.0,
                                   state='stopped' if mask & 1 else 'moving'),
                action_states=[] if mask & 2 else [{'actionStatus': 'RUNNING', 'actionType': 'pick'}],
                locked_corridors={'ab'} if mask & 4 else set(),
                observed_payload=observed,
                wms_expected_payload=observed if mask & 8 else 'mismatch', safety_epoch=epoch)



@pytest.mark.parametrize('mask', range(32))
def test_all_five_domains_survive_restart(tmp_path, mask):
    path = tmp_path / 'hold.db'
    bridge = _active_bridge(path)
    held = bridge.reconcile_disconnect('r', **_domains(0))
    assert not held['reconciled']
    epoch = held['safety_epoch']
    assert bridge.state()['reservations'] == {'ab': 'order'}
    restarted = _bridge(path)
    assert restarted.state()['disconnect_holds'] == ['r']
    assert restarted.state()['safety_epoch'] == epoch
    restarted.recover_from_journal({'r': Pose(0, 0, 0, 10.0, 'stopped')}, {'r': 'delivery'})
    with pytest.raises(RuntimeError, match='held'):
        restarted.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')
    with pytest.raises(RuntimeError, match='held'):
        restarted.send_intent('pickup', Mock())
    result = restarted.reconcile_disconnect('r', **_domains(mask, epoch))
    assert result['reconciled'] is (mask == 31)
    assert result['domains'] == dict(vehicle_state=bool(mask & 1), action_states=bool(mask & 2),
                                      corridor_leases=bool(mask & 4), physical_payload=bool(mask & 8),
                                      mes_wms_state=bool(mask & 16))
    after = _bridge(path)
    assert after.state()['disconnect_holds'] == ([] if mask == 31 else ['r'])
    if mask == 31:
        assert restarted.dispatch_a_to_b('r', 'A', 'B', 'order', 'bogie', 'pickup')['order_id'] == 'order'
    else:
        with pytest.raises(RuntimeError, match='held'):
            restarted.confirm_arrival('order', 'r', 'B', 10.0, 'finish')


@pytest.mark.parametrize('damage', ['missing', 'corrupt', 'missing_field', 'corrupt_field'])
def test_missing_or_corrupt_safety_record_fails_closed(tmp_path, damage):
    path = tmp_path / 'hold.db'
    bridge = _active_bridge(path)
    bridge.reconcile_disconnect('r', **_domains(0))
    with bridge._wal.transaction() as db:
        if damage == 'missing':
            db.execute("DELETE FROM checkpoints WHERE stream='physical_safety'")
        elif damage == 'corrupt':
            db.execute("UPDATE checkpoints SET payload='broken-json' WHERE stream='physical_safety'")
        else:
            _, saved = bridge._wal.read(db, 'physical')
            if damage == 'missing_field':
                saved.pop('disconnect_holds')
            else:
                saved['disconnect_holds'] = 'corrupt'
            db.execute("UPDATE checkpoints SET payload=? WHERE stream='physical'", (json.dumps(saved),))
    restarted = _bridge(path)
    restarted.recover_from_journal({'r': Pose(0, 0, 0, 10.0, 'stopped')}, {'r': 'delivery'})
    assert restarted.state()['disconnect_holds'] == ['r']
    with pytest.raises(RuntimeError, match='held'):
        restarted.dispatch_a_to_b('r', 'A', 'B', 'another', 'bogie', 'new')


def test_old_safety_epoch_cannot_release_hold(tmp_path):
    bridge = _active_bridge(tmp_path / 'hold.db')
    epoch = bridge.reconcile_disconnect('r', **_domains(0))['safety_epoch']
    assert not bridge.reconcile_disconnect('r', **_domains(31, epoch - 1))['reconciled']
    assert bridge.state()['disconnect_holds'] == ['r']


def test_failed_safety_checkpoint_write_preserves_hold(tmp_path, monkeypatch):
    path = tmp_path / 'hold.db'
    bridge = _active_bridge(path)
    epoch = bridge.reconcile_disconnect('r', **_domains(0))['safety_epoch']
    original_write = bridge._wal.write

    def fail_safety_write(db, stream, revision, payload):
        if stream == 'physical_safety':
            raise RuntimeError('injected safety checkpoint failure')
        return original_write(db, stream, revision, payload)

    monkeypatch.setattr(bridge._wal, 'write', fail_safety_write)
    with pytest.raises(RuntimeError, match='injected'):
        bridge.reconcile_disconnect('r', **_domains(31, epoch))
    assert bridge.state()['disconnect_holds'] == ['r']
    restarted = _bridge(path)
    assert restarted.state()['disconnect_holds'] == ['r']
    assert restarted.state()['safety_epoch'] == epoch


def test_stale_gazebo_controller_stops_and_requires_fresh_pose():
    from tools.live_bridge.live_bridge import GazeboOdomVehicle
    vehicle = GazeboOdomVehicle.__new__(GazeboOdomVehicle)
    vehicle._lock = threading.Lock()
    vehicle._goal, vehicle._path = 'goal', [(1.0, 0.0)]
    vehicle.x = vehicle.y = vehicle.yaw = 0.0
    vehicle.reach_tol, vehicle.heading_tol = 0.1, 0.2
    vehicle._speed, vehicle.max_speed, vehicle.turn_rate = 0.3, 0.3, 1.0
    vehicle.pose_age = Mock(return_value=10.0)
    vehicle._publish_cmd = Mock()
    vehicle.stop = Mock(wraps=vehicle.stop)
    vehicle._control_once()
    vehicle.stop.assert_called_once()
    vehicle._publish_cmd.assert_called_with(0.0, 0.0)
    assert not vehicle._path
    vehicle._control_once()
    vehicle._publish_cmd.assert_called_with(0.0, 0.0)
    vehicle.pose_age.return_value = 0.0
    vehicle.nav('fresh', [(1.0, 0.0)])
    vehicle._control_once()
    vehicle._publish_cmd.assert_called_with(0.3, 0.0)


def test_bridge_stops_stale_vehicle_before_telemetry(monkeypatch):
    from tools.live_bridge.live_bridge import BridgeServer
    vehicle = Mock()
    vehicle.step.return_value = (0.0, 0.0, 0.0)
    vehicle.pose_age.return_value = 10.0
    bridge = BridgeServer(vehicle, actuation_enabled=True, port=0)
    bridge._client = Mock()
    def send(_message):
        vehicle.stop.assert_called()
        bridge._stop.set()
    bridge.send = send
    monkeypatch.setattr('tools.live_bridge.live_bridge.time.sleep', lambda _duration: None)
    bridge._accept = Mock()
    try:
        bridge.serve()
        vehicle.stop.assert_called_once()
    finally:
        bridge.stop()


def test_live_queue_and_both_bind_entry_points(monkeypatch):
    from amr_sched import live
    with pytest.raises(ValueError, match='queue_size'):
        live.LiveServer(Mock(), queue_size=0)
    with pytest.raises(ValueError, match='queue_size'):
        live.LiveServer(Mock(), queue_size=1025)
    monkeypatch.setattr(live, 'FrameBuilder', Mock())
    with pytest.raises(ValueError, match='TLS'):
        live.LiveServer(Mock(), host='0.0.0.0').serve_forever()
    with pytest.raises(ValueError, match='TLS'):
        live.main(['--host', '0.0.0.0', '--max-steps', '1'])


def test_attach_calls_join_previous_listener(monkeypatch):
    from web import live_source
    links = []
    class Link:
        def __init__(self, *_args, **_kwargs):
            self.thread = threading.Thread(target=lambda: self.stopped.wait())
            self.stopped = threading.Event()
            links.append(self)
        def start(self):
            self.thread.start()
        def stop(self):
            self.stopped.set()
            self.thread.join()
    monkeypatch.setattr(live_source, 'LiveLink', Link)
    registry = live_source.LiveRegistry()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _index: registry.attach('127.0.0.1', 1, frame='map'), range(16)))
    assert sum(link.thread.is_alive() for link in links) == 1
    registry.detach()
    assert all(not link.thread.is_alive() for link in links)


@pytest.mark.parametrize('native', [False, True])
def test_reservation_rollback_after_release(monkeypatch, native):
    from amr_sched.allocation.greedy import GreedyAllocator
    from amr_sched.cvcr.policy import CandidateProposal
    from amr_sched.cvcr.snapshot import NativeSnapshotCapture
    from amr_sched.cvcr.transaction import NativeTransactionOwner
    from amr_sched.entities import Agv, AgvState, Task, TaskStatus
    from amr_sched.layouts import build_layout
    from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
    from amr_sched.reservation import Interval, ReservationTable
    from amr_sched.rust_reservation import RustReservationTable
    from amr_sched.simulation import SimulationConfig, Simulator
    sim = Simulator(network=build_layout('ring'),
                    tasks=[Task('task', pickup='W1', dropoff='W2', release_step=0, due_step=100)],
                    agvs=[Agv('old', start_node='W1', cur_node='W1'),
                          Agv('new', start_node='W2', cur_node='W2')],
                    planner=SpaceTimeAStarPlanner(max_speed=1.0, dt=1.0),
                    allocator=GreedyAllocator(), config=SimulationConfig(dt=1.0, max_steps=100))
    sim.reset()
    sim._res = RustReservationTable() if native else ReservationTable()
    sim.tasks[0].status = TaskStatus.ASSIGNED
    sim.tasks[0].assigned_agv = 'old'
    sim.agvs[0].cur_task = 'task'
    sim.agvs[0].state = AgvState.TO_PICKUP
    sim._res.reserve_node('W1', Interval(0, 5), 'old')
    sim._res.reserve_edge('W1', 'W2', Interval(5, 10), 'old')
    sim._res.reserve_node('W3', Interval(1, 9), 'unrelated')
    before = deepcopy((sim._res._node, sim._res._edge))
    snap = NativeSnapshotCapture.capture(sim, [], hide_future_releases=False)
    proposal = CandidateProposal(schema='test', policy_id='test', snapshot_digest=snap.compute_digest(),
        affected_robots=['old', 'new'], affected_tasks=['task'], affected_operations=[],
        proposed_assignment={'task': 'new'}, proposed_routes={}, proposed_bays={}, proposed_crews={},
        predicted_obj=0.0, predicted_makespan=10, candidate_digest='candidate', telemetry={})
    released = []
    original_release = sim._res.release_all
    def fail_after_release(robot):
        original_release(robot)
        released.append(robot)
        raise RuntimeError('injected after release_all')
    monkeypatch.setattr(sim._res, 'release_all', fail_after_release)
    with pytest.raises(RuntimeError, match='injected'):
        NativeTransactionOwner(sim, [], legacy_ok=True).validate_and_commit(proposal)
    assert released == ['old']
    assert (sim._res._node, sim._res._edge) == before
    assert not sim._res.is_node_free('W1', Interval(0, 5), 1)
    assert not sim._res.is_node_free('W3', Interval(1, 9), 1)
    assert not sim._res.is_edge_free('W1', 'W2', Interval(5, 10), 1)


def test_retired_workpiece_cannot_be_registered_again():
    store = CustodyStore()
    kwargs = dict(kitting_mode=KittingMode.SERIAL_MATCHED, current_holder='bay', expected_serial='s')
    store.register_workpiece('wp', **kwargs)
    store.retire_workpiece('wp', reason='scrapped', operator_id='operator')
    with pytest.raises(CustodyError, match='retired'):
        store.register_workpiece('wp', **kwargs)


@pytest.mark.parametrize('durable', [False, True])
def test_replenishment_receipt_requires_open_request(tmp_path, durable):
    store = MesWmsStore(initial_inventory={'bearing': 0},
                        journal_path=tmp_path / 'stock.db' if durable else None)
    before = store.list_inventory()
    with pytest.raises(ValueError, match='request'):
        store.complete_replenishment('unknown', 'bearing', 8, time_s=0.0)
    assert store.list_inventory() == before
    _, request = store.reserve_or_hold('bearing', 1, subline='bogie', hold_key='hold')
    with pytest.raises(ValueError, match='request'):
        store.complete_replenishment(request['replenish_id'], 'bearing', request['qty'] + 1, time_s=0.0)
    store.complete_replenishment(request['replenish_id'], 'bearing', request['qty'], time_s=0.0)
    assert store.complete_replenishment(request['replenish_id'], 'bearing', request['qty'], time_s=0.0) == []


def test_mqtt_rejects_retained_stale_and_regressing_orders(monkeypatch):
    client = SimpleNamespace(connect=Mock(), loop_start=Mock(), loop_stop=Mock(), disconnect=Mock())
    import sys
    monkeypatch.setitem(sys.modules, 'paho', SimpleNamespace(mqtt=SimpleNamespace(client=SimpleNamespace(Client=lambda: client))))
    monkeypatch.setitem(sys.modules, 'paho.mqtt', SimpleNamespace(client=SimpleNamespace(Client=lambda: client)))
    monkeypatch.setitem(sys.modules, 'paho.mqtt.client', SimpleNamespace(Client=lambda: client))
    transport = MqttVda5050Transport('factory', 'robot')
    topic = transport.format_topic('factory', 'robot', 'state')
    def message(header, update=1, node=2, retain=False):
        payload = dict(headerId=header, timestamp='2026-01-01T00:00:00Z', version='2.0.0',
                       manufacturer='factory', serialNumber='robot', orderId='order',
                       orderUpdateId=update, lastNodeId='A', lastNodeSequenceId=node,
                       driving=False, nodeStates=[], edgeStates=[], actionStates=[], errors=[],
                       batteryState={'batteryCharge': 80, 'charging': False}, operatingMode='AUTOMATIC',
                       safetyState={'eStop': 'NONE', 'fieldViolation': False})
        return SimpleNamespace(topic=topic, retain=retain, payload=json.dumps(payload).encode())
    for msg, rejected in [(message(100, retain=True), True), (message(2), False),
                          (message(1), True), (message(3, update=0), True),
                          (message(4, node=1), True), (message(5, update=2, node=3), False)]:
        transport._on_message(None, None, msg)
        if rejected:
            with pytest.raises(ValueError):
                transport.receive(timeout=0.01)
        else:
            assert transport.receive(timeout=0.01)[1]['headerId'] == json.loads(msg.payload)['headerId']
    transport.close()


def _nav2_scope():
    path = Path(__file__).resolve().parents[1] / 'tools/live_bridge/nav2_scheduler.py'
    tree = ast.parse(path.read_text(encoding='utf8'))
    definitions = [node for node in tree.body if isinstance(node, ast.ClassDef)
                   and node.name in {'_DisplayClient', 'SchedulerNode'}]
    scope = dict(Queue=Queue, Empty=Empty, Full=Full, threading=threading, time=time,
                 RouteFollower=object, DEMO_FRAME=None, MAX_DISPLAY_CLIENTS=2,
                 frame_to_line=lambda frame: json.dumps(frame).encode())
    import socket
    scope['socket'] = socket
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), scope)
    return scope


def test_nav2_stalled_display_cannot_block_timer_and_client_cap():
    scope = _nav2_scope()
    entered, release = threading.Event(), threading.Event()
    conn = Mock()
    def stalled(_payload):
        entered.set()
        release.wait(2)
    conn.sendall.side_effect = stalled
    client = scope['_DisplayClient'](conn, b'hello')
    node = scope['SchedulerNode'].__new__(scope['SchedulerNode'])
    node.display_clients = [client]
    node.listener = None
    assert entered.wait(1)
    try:
        started = time.monotonic()
        for index in range(20):
            node.broadcast({'tick': index})
        assert time.monotonic() - started < 0.05
        assert client.queue.qsize() <= 8
        assert client.stopped.is_set()
        conn.sendall.assert_called_once()
    finally:
        release.set()
        client.close()
    node.display_clients = [SimpleNamespace(stopped=threading.Event(), publish=Mock()) for _ in range(2)]
    rejected = Mock()
    node.listener = SimpleNamespace(accept=lambda: (rejected, ('127.0.0.1', 1)))
    node.broadcast({})
    rejected.close.assert_called_once()
    assert len(node.display_clients) == 2
    defaults = scope['SchedulerNode'].__init__.__kwdefaults__
    assert defaults['display_host'] == '127.0.0.1'
    with pytest.raises(ValueError, match='Remote display'):
        scope['SchedulerNode'](sim=None, log_path=None, port=0, display_host='0.0.0.0')


def test_nav2_cancel_ack_failure_is_recorded():
    scope = _nav2_scope()
    node = scope['SchedulerNode'].__new__(scope['SchedulerNode'])
    node.closed = False
    node.native_goal_id = 'goal'
    node.record = Mock()
    logger = Mock()
    node.get_logger = lambda: logger
    future = Mock()
    future.cancelled.return_value = False
    future.result.side_effect = RuntimeError('cancel failed')
    node.on_reconcile_cancel(future)
    node.record.assert_called_with('native_cancel_error', goal_id='goal', reason='cancel failed')
    logger.error.assert_called_once()
