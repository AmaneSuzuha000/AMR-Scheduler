"""TCP HIL acceptance, restart evidence, and offline site protocol checks."""
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread, enumerate as threads
from time import monotonic_ns
from types import SimpleNamespace

from jsonschema import ValidationError
import pytest

from amr_sched.unified_runtime import hil_transport as hil
from amr_sched.unified_runtime.durable_journal import DurableWalJournal
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_closed_loop import MockWireBroker, PhysicalRobotBridge

TIER = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
ROOT = Path(__file__).resolve().parents[1]


def _assert_scope(result):
    assert result['validation_tier'] == TIER
    assert result['actuation_enabled'] is False
    assert result['transport'] == 'local_tcp_jsonlines'
    assert result['passed'] is True
    assert result['se2_residual_m'] <= .05
    assert result['wire_schema_validation_rate'] == 1.
    assert result['telemetry_hz'] >= 5
    assert result['pose_samples'] > 20
    assert result['vda_orders_sent'] == result['nav2_goals_sent'] == 2
    assert result['vda_states_received'] == result['nav2_feedback_received'] > 20
    assert result['pickup_paused'] is True
    assert max(result['dock_alignment_m'].values()) <= .15
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def _assert_delivery(result):
    _assert_scope(result)
    assert result['fault_count'] == 0
    assert result['hold_reason'] is None
    assert result['corridor_holds'] == {}
    assert result['occupied_corridors']
    assert result['custody'] == {'railway03-hil-order-1': 'bay:dock_bogie_sub_line'}
    assert [row['wms_status'] for row in result['wms_transactions']] == ['IN_TRANSIT', 'RECEIVED']
    assert [row['tx_type'] for row in result['wms_inventory_movements']] == ['PICK', 'PUTAWAY']
    assert [row['leg'] for row in result['dock_events'] if row['stage'] == 'HANDOFF_CONFIRM'] == [0, 1]
    assert [row['order_update_id'] for row in result['timeline'] if row['phase'] == 'MOTION_DISPATCH'] == [0, 1]
    phases = [row['phase'] for row in result['timeline']]
    assert phases[:4] == ['MAP_CALIBRATED', 'TASK_CREATED', 'MOTION_DISPATCH', 'TELEMETRY_FEEDBACK']
    assert phases.index('HANDOFF_CONFIRM') < phases.index('CUSTODY_TRANSFER') < phases.index('DELIVERY_RECEIPT')
    stamps = [row['sim_time_s'] for row in result['timeline']]
    assert stamps == sorted(stamps)


def _hil_threads():
    return {thread for thread in threads() if thread.name.startswith(('HIL-broker-', 'HIL-worker-'))}


def test_thread_tcp_full_closure_uses_python_shield_without_native_binary(tmp_path, monkeypatch):
    def unavailable():
        raise OSError('native binary unavailable')

    monkeypatch.setattr(hil, 'MetricShield', unavailable)
    before = _hil_threads()
    path = tmp_path / 'nominal.db'
    result = hil.run_closed_loop_hil_twin_demo(journal_path=path)
    _assert_delivery(result)
    assert result['worker_pid'] == result['bridge_pid'] == os.getpid()
    assert result['metric_shield'] == 'python_swept_footprint'
    assert _hil_threads() == before
    assert MesWmsStore(journal_path=path).inventory_conservation_audit()['ok']


def test_cli_subprocess_tcp_full_closure(tmp_path):
    output = tmp_path / 'trace.json'
    completed = subprocess.run(
        [sys.executable, '-B', str(ROOT / 'tools/run_hil_closed_loop_demo.py'), '--subprocess-worker',
         '--json-out', str(output)], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding='utf-8', timeout=45,
        env=os.environ | dict(PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1',
                              MKL_NUM_THREADS='1', PYTHONUTF8='1'),
    )
    assert completed.returncode == 0, completed.stderr
    assert 'PASS nominal' in completed.stdout and 'subprocess worker PID' in completed.stdout
    result = json.loads(output.read_text(encoding='utf-8'))
    _assert_delivery(result)
    assert result['worker_pid'] not in (result['bridge_pid'], os.getpid())


@pytest.mark.parametrize(('drill', 'hold'), [('comms_timeout', 'COMMS_TIMEOUT'), ('pose_drift', 'EXECUTION_DRIFT')])
def test_loaded_leg_hold_prevents_arrival_and_preserves_custody(tmp_path, drill, hold):
    before = _hil_threads()
    path = tmp_path / f'{drill}.db'
    result = hil.run_closed_loop_hil_twin_demo(drill=drill, journal_path=path)
    _assert_scope(result)
    assert result['hold_reason'] == hold and result['fault_count'] == 1
    assert result['corridor_holds']
    assert result['custody'] == {'railway03-hil-order-1': 'robot:SCOUT-TWIN-01'}
    assert result['false_arrival_rejected'] is True
    assert [row['wms_status'] for row in result['wms_transactions']] == ['IN_TRANSIT']
    assert [row['tx_type'] for row in result['wms_inventory_movements']] == ['PICK']
    assert [row['stage'] for row in result['dock_events'] if row['leg'] == 1] == []
    if drill == 'pose_drift':
        assert result['pose_error_m'] > .5
    with DurableWalJournal(path).transaction() as db:
        _, saved = DurableWalJournal.read(db, 'physical')
        assert saved['orders']['railway03-hil-order-1']['hold_reason'] == hold
        assert saved['leases'] == result['corridor_holds']
    assert _hil_threads() == before


def test_mid_order_and_residual_occupancy_recovery_over_subprocess_tcp(tmp_path):
    before = _hil_threads()
    path = tmp_path / 'recovery.db'
    result = hil.run_closed_loop_hil_twin_demo(drill='bridge_crash_restart', journal_path=path, subprocess_worker=True)
    _assert_delivery(result)
    assert result['worker_pid'] != result['bridge_pid'] == os.getpid()
    assert result['recovery_scope'] == 'in_process_bridge_reopen_and_wal_reconciliation'
    evidence = result['recovery']
    for checkpoint in ('mid_order', 'post_delivery'):
        for check in ('admission_blocked', 'recovery_required', 'reconciled', 'state_preserved'):
            assert evidence[checkpoint][check] is True
    assert evidence['mid_order']['corridor_poses']
    assert evidence['mid_order']['custody'] == {'railway03-hil-order-1': 'robot:SCOUT-TWIN-01'}
    assert evidence['post_delivery']['occupied_corridors'] == result['occupied_corridors']
    assert evidence['pickup_replay'] and evidence['delivery_replay']
    assert len({row['message_id'] for row in result['wms_transactions']}) == 2
    with DurableWalJournal(path).transaction() as db:
        assert db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
        assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
        assert [row[0] for row in db.execute('SELECT state FROM dispatch_intents ORDER BY rowid')] == [
            'ARRIVED_COMMITTED', 'ARRIVED_COMMITTED',
        ]
    store = MesWmsStore(journal_path=path)
    assert [row['tx_type'] for row in store.list_transactions()] == ['PICK', 'PUTAWAY']
    assert _hil_threads() == before
    with pytest.raises(ValueError, match='fresh journal'):
        hil.run_closed_loop_hil_twin_demo(journal_path=path)


def test_tcp_worker_ack_replay_does_not_rewind_and_sockets_close(tmp_path):
    site = hil._TwinMap.load()
    now = monotonic_ns()
    clock = [now / 1e9]
    bridge = site.open_bridge(tmp_path / 'tcp.db', lambda: clock[0])
    bridge.calibrate(site.landmarks, site.surveyed)
    x, y = site.transform.map_to_world(*site.nodes[hil._START])
    bridge.ingest_pose(hil._ROBOT, x, y, site.transform.yaw + hil._DOCK_YAWS[hil._PICKUP], clock[0], 'stopped')
    command = bridge.dispatch_a_to_b(hil._ROBOT, hil._PICKUP, hil._DROPOFF, 'order', 'bogie', 'pickup')
    errors = []
    before = _hil_threads()
    with hil.LocalSocketHilBroker() as broker:
        def worker():
            try:
                hil.KinematicRobotWorker(broker.address).run()
            except Exception as exc:
                errors.append(exc)

        thread = Thread(target=worker, name='HIL-worker-replay-test')
        thread.start()
        try:
            with hil.SocketHilTransport(broker.address) as transport:
                ack = bridge.send_intent('pickup', transport)
                assert ack == transport.send(command)
                assert ack['accepted'] and ack['message_id'] == 'pickup'
                assert ack['validation_tier'] == TIER and ack['actuation_enabled'] is False
                transport.send_frame('tick', 'pickup', {'stamp_ns': now})
                state, first = transport.receive(), transport.receive()
                assert state['kind'] == 'vda_state' and first['kind'] == 'nav2_feedback'
                assert ack == transport.send(command)
                transport.send_frame('snapshot_request', 'after-replay', {'stamp_ns': now + 200_000_000})
                snapshot = transport.receive()['payload']
                assert snapshot['active_message_id'] == 'pickup'
                assert snapshot['feedback']['current_pose']['pose'] == first['payload']['current_pose']['pose']
                assert snapshot['feedback']['navigation_time'] == first['payload']['navigation_time']
                changed = deepcopy(command)
                changed['vda5050']['headerId'] += 1
                with pytest.raises(EOFError):
                    transport.send(changed)
            assert transport._channel.sock.fileno() == -1
        finally:
            thread.join(timeout=10)
        assert not thread.is_alive()
        assert len(errors) == 1 and str(errors[0]) == 'Receiver message_id payload mismatch'
    assert broker._listener.fileno() == -1
    assert all(peer.sock.fileno() == -1 for peer in broker._peers.values())
    assert _hil_threads() == before
    with closing(socket.socket()) as probe:
        assert probe.connect_ex(broker.address) != 0


def test_tcp_broker_closes_idle_and_rejects_a_raw_invalid_ack():
    with hil.LocalSocketHilBroker() as idle:
        assert idle.address[0] == '127.0.0.1' and idle.address[1] > 0
    assert not idle._thread.is_alive()
    with pytest.raises(ConnectionError, match='broker rejected'):
        with hil.LocalSocketHilBroker() as broker, hil.SocketHilTransport(broker.address) as transport:
            with socket.create_connection(broker.address, timeout=3.) as raw:
                raw.sendall(b'"worker"\n')
                ack = dict(message_id='test-1', accepted=True, timestamp='2026-08-29T01:02:03+00:99',
                           validation_tier=TIER, actuation_enabled=False)
                raw.sendall(json.dumps(dict(kind='ack', message_id='test-1', payload=ack)).encode() + b'\n')
                with pytest.raises(EOFError):
                    transport.receive()
    assert not broker._thread.is_alive()


@pytest.fixture
def wire_examples():
    bridge = PhysicalRobotBridge({'H': (0, 0), 'A': (1, 0), 'B': (2, 0)},
                                 [('H', 'A', 'a', False), ('A', 'B', 'b', False)], clock=lambda: 0.)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    command = bridge.dispatch_a_to_b('R1', 'A', 'B', 'order-1', 'bogie', 'pick-1')
    mock = MockWireBroker()
    mock.send(command)
    return [json.loads(frame) for frame in mock.wire[0][1:]]


def test_mqtt_topic_identity_schema_and_missing_dependency(wire_examples, monkeypatch):
    order, goal, state, feedback = wire_examples
    adapter = hil.MqttVda5050Transport
    for channel, payload in [('order', order), ('state', state)]:
        topic = adapter.format_topic('HIL', 'R1', channel)
        assert topic == f'uagv/v2/HIL/R1/{channel}'
        wire = adapter.encode_message(topic, payload)
        assert adapter.decode_message(topic, wire) == payload
        with pytest.raises(ValueError, match='identity'):
            adapter.decode_message(adapter.format_topic('HIL', 'R2', channel), wire)
        with pytest.raises(ValidationError):
            adapter.encode_message(topic, dict(payload, unexpected=True))
        with pytest.raises((ValueError, ValidationError)):
            adapter.encode_message(topic, dict(payload, timestamp='2026-08-29T04:05:06+00:99'))
    with pytest.raises(ValueError, match='base/horizon'):
        adapter.encode_message('uagv/v2/HIL/R1/order', dict(order, edges=[]))
    for bad in ('#', 'bad/manufacturer', 'bad manufacturer'):
        with pytest.raises(ValueError, match='topic levels'):
            adapter.format_topic(bad, 'R1', 'order')
    header = {key: order[key] for key in adapter._HEADER}
    connection = dict(header, connectionState='ONLINE')
    factsheet = dict(header, typeSpecification={'seriesName': 'SCOUT'})
    for channel, payload in [('connection', connection), ('factsheet', factsheet)]:
        topic = adapter.format_topic('HIL', 'R1', channel)
        assert adapter.decode_message(topic, adapter.encode_message(topic, payload)) == payload
    with pytest.raises(ValueError, match='connection'):
        adapter.encode_message('uagv/v2/HIL/R1/connection', dict(connection, connectionState='READY'))
    monkeypatch.setitem(sys.modules, 'paho', None)
    monkeypatch.setitem(sys.modules, 'paho.mqtt.client', None)
    with pytest.raises(RuntimeError, match='^paho-mqtt is required for live MQTT transport$'):
        adapter('HIL', 'R1')


def test_ros_goal_conversion_stamp_frame_feedback_and_watchdog(wire_examples, monkeypatch):
    order, goal, state, feedback = wire_examples
    adapter = hil.Ros2Nav2ActionTransport
    assert (adapter.action_name, adapter.amcl_pose_topic, adapter.cmd_vel_topic) == (
        '/navigate_through_poses', '/amcl_pose', '/cmd_vel',
    )
    stamp = dict(sec=50, nanosec=1_234_567)
    converted = adapter.convert_goal(goal, frame_id='world', stamp=stamp)
    assert converted['behavior_tree'] == ''
    assert all(p['header'] == dict(frame_id='world', stamp=stamp) for p in converted['poses'])
    assert goal['poses'][0]['header']['stamp'] != stamp
    assert adapter.convert_feedback(feedback, frame_id='world') == feedback
    for bad_stamp in (dict(sec=-1, nanosec=0), dict(sec=1.0, nanosec=0), dict(sec=1, nanosec=1_000_000_000)):
        malformed = deepcopy(goal)
        malformed['poses'][0]['header']['stamp'] = bad_stamp
        with pytest.raises((ValueError, ValidationError)):
            adapter.convert_goal(malformed)
    for bad_frame in ('', '/world', 'world frame', 'map'):
        malformed = deepcopy(goal)
        malformed['poses'][0]['header']['frame_id'] = bad_frame
        with pytest.raises((ValueError, ValidationError)):
            adapter.convert_goal(malformed, frame_id='world')
    invalid = deepcopy(feedback)
    invalid['current_pose']['pose']['orientation']['w'] = 4.
    with pytest.raises(ValueError, match='unit quaternion'):
        adapter.convert_feedback(invalid)
    monkeypatch.setitem(sys.modules, 'rclpy', None)
    with pytest.raises(RuntimeError, match='rclpy is required'):
        adapter()
    monkeypatch.setitem(sys.modules, 'rclpy', SimpleNamespace())
    clock = [10.]
    live = adapter(frame_id='world', clock=lambda: clock[0])
    assert live.gate_cmd_vel()['reason'] == 'COMMS_TIMEOUT'
    pose = feedback['current_pose']['pose']
    msg = SimpleNamespace(header=SimpleNamespace(frame_id='world', stamp=SimpleNamespace(**stamp)),
                          pose=SimpleNamespace(pose=SimpleNamespace(position=SimpleNamespace(**pose['position']),
                                                                   orientation=SimpleNamespace(**pose['orientation']))))
    live._on_amcl(msg)
    assert live.latest_pose()['header']['stamp'] == stamp
    assert live.gate_cmd_vel() == dict(linear_x=0., angular_z=0., actuation_enabled=False,
                                      reason='HIL_ACTUATION_DISABLED')
    clock[0] += 3.
    live._on_amcl(msg)
    assert live.latest_pose() is None
    assert live.gate_cmd_vel()['reason'] == 'COMMS_TIMEOUT'
    with pytest.raises(RuntimeError, match='disabled'):
        live.send({'nav2': goal})
    live.close()
