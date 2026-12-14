"""Wave 2 P1 regression tests: bounded fleet stream, FM-08 obstruction, VDA 5050 v3.0.1, 5-domain reconciliation, custody & legacy guard."""
from __future__ import annotations

import json
import socket
import threading
import time
import warnings
from pathlib import Path

import pytest

from amr_sched.cvcr.transaction import LEGACY_ARCHIVE_FROZEN, NativeTransactionOwner
from amr_sched.live import LiveServer, build_sim
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.custody import CustodyError, CustodyStore
from amr_sched.unified_runtime.dynamic_recovery import CausalRepairConePlanner
from amr_sched.unified_runtime.hil_transport import MqttVda5050Transport
from amr_sched.unified_runtime.models import HolderId, KittingMode, WorkpieceId
from amr_sched.unified_runtime.physical_closed_loop import (
    PhysicalRobotBridge,
)
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine

ROOT = Path(__file__).resolve().parents[1]


def _server(**kwargs):
    return LiveServer(build_sim(1, 1, 0), **kwargs)


def test_live_stream_non_loopback_requires_credentials_and_tls():
    """FM-06: Non-loopback bind refuses to start without auth_token and TLS."""
    server = _server(host='0.0.0.0')
    with pytest.raises(ValueError, match='auth_token and TLS'):
        server.serve_forever()


def test_live_stream_frame_size_guard_and_slow_reader_nonblocking():
    """FM-06: Oversized frames drop cleanly and a stalled slow client never blocks broadcast or healthy peers."""
    server = _server(max_frame_bytes=4, queue_size=1)
    server._broadcast(b'12345')
    assert server.oversized_frames == 1

    # Real loopback sockets: slow reader never reads; fast reader drains smoothly while server broadcasts rapidly.
    live = _server(host='127.0.0.1', port=0, rate=50.0, queue_size=4)
    srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv_sock.bind(('127.0.0.1', 0))
    port = srv_sock.getsockname()[1]
    srv_sock.listen(8)

    def _accept():
        srv_sock.settimeout(0.2)
        while not live._stop.is_set():
            try:
                conn, _ = srv_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=live._serve_client, args=(conn,), daemon=True).start()

    accept_thread = threading.Thread(target=_accept, daemon=True)
    accept_thread.start()
    slow = socket.create_connection(('127.0.0.1', port), timeout=3)
    fast = socket.create_connection(('127.0.0.1', port), timeout=3)
    try:
        try:
            slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
        except OSError:
            pass
        deadline = time.monotonic() + 3.0
        while len(live._slots) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(live._slots) == 2
        writers = [slot.writer for slot in live._slots]

        payload = (json.dumps({'type': 'frame', 'pad': 'x' * 4096}) + '\n').encode()
        t0 = time.monotonic()
        for _ in range(40):
            live._broadcast(payload)
        elapsed = time.monotonic() - t0
        assert elapsed < 1.0, f'_broadcast blocked on slow client ({elapsed:.2f}s)'

        fast.settimeout(2.0)
        f_reader = fast.makefile('r', encoding='utf-8')
        seen_types = [json.loads(f_reader.readline())['type'] for _ in range(3)]
        assert 'frame' in seen_types
    finally:
        live.stop()
        for sock in (slow, fast, srv_sock):
            try:
                sock.close()
            except OSError:
                pass
        accept_thread.join(timeout=2)
    # Confirm dedicated per-client writer threads terminate cleanly after disconnect/shutdown.
    for w in writers:
        if w is not None:
            w.join(timeout=2.0)
            assert not w.is_alive()


def test_vda5050_v301_order_instant_actions_state_and_railway03_graph_adapter():
    """FM-07: Validate VDA 5050 v3.0.1 channels, retain=True denial, stitching, and Railway03 adapter."""
    # Order update monotonicity & base-node stitching
    old = {'orderId': 'o', 'orderUpdateId': 1, 'nodes': [{'nodeId': 'n', 'sequenceId': 2, 'released': True}]}
    valid = {'orderId': 'o', 'orderUpdateId': 2, 'nodes': [{'nodeId': 'n', 'sequenceId': 2, 'released': True}]}
    MqttVda5050Transport.validate_order_update(old, valid)
    with pytest.raises(ValueError):
        MqttVda5050Transport.validate_order_update(old, dict(valid, orderUpdateId=1))
    with pytest.raises(ValueError):
        MqttVda5050Transport.validate_order_update(old, dict(valid, nodes=[{'nodeId': 'x', 'sequenceId': 4, 'released': True}]))

    # CWE-294: retain=True denied for actuating channels
    with pytest.raises(ValueError, match='CWE-294'):
        MqttVda5050Transport.prepare_publish('uagv/v3/m/s/order', {}, retain=True)
    with pytest.raises(ValueError, match='CWE-294'):
        MqttVda5050Transport.prepare_publish('uagv/v3/m/s/instantActions', {}, retain=True)

    # VDA 5050 v3.0.1 instantActions encodes & decodes cleanly (verifies factsheet branch does not reject it)
    ia_topic = MqttVda5050Transport.format_topic('acme', 'agv01', 'instantActions', major='v3')
    assert ia_topic == 'uagv/v3/acme/agv01/instantActions'
    ia_payload = {
        'headerId': 1,
        'timestamp': '2026-12-10T00:00:00Z',
        'version': '3.0.1',
        'manufacturer': 'acme',
        'serialNumber': 'agv01',
        'actions': [{'actionId': 'a1', 'actionType': 'startPause', 'blockingType': 'HARD'}],
    }
    topic, wire, opts = MqttVda5050Transport.prepare_publish(ia_topic, ia_payload, retain=False)
    assert topic == ia_topic and opts == {'retain': False}
    decoded_ia = MqttVda5050Transport.decode_message(ia_topic, wire)
    assert decoded_ia['actions'][0]['actionType'] == 'startPause'

    # VDA 5050 v3.0.1 order with zoneSet & releaseLossBehavior
    order_topic = MqttVda5050Transport.format_topic('acme', 'agv01', 'order', major='v3')
    order_payload = {
        'headerId': 2,
        'timestamp': '2026-12-10T00:00:01Z',
        'version': '3.0.1',
        'manufacturer': 'acme',
        'serialNumber': 'agv01',
        'orderId': 'ord-1',
        'orderUpdateId': 0,
        'nodes': [{'nodeId': 'N1', 'sequenceId': 0, 'released': True,
                   'nodePosition': {'x': 1.0, 'y': 2.0, 'theta': 0.0, 'mapId': 'm'}, 'actions': []}],
        'edges': [],
        'zoneSet': {'zoneSetId': 'z1', 'zones': []},
        'releaseLossBehavior': 'stop',
    }
    decoded_order = MqttVda5050Transport.decode_message(
        order_topic, MqttVda5050Transport.encode_message(order_topic, order_payload)
    )
    assert decoded_order['releaseLossBehavior'] == 'stop'

    with pytest.raises(Exception):
        MqttVda5050Transport.encode_message(order_topic, {**order_payload, 'releaseLossBehavior': 'ignore'})

    # VDA 5050 v3.0.1 state with RETRIABLE actionStatus
    state_topic = MqttVda5050Transport.format_topic('acme', 'agv01', 'state', major='v3')
    state_payload = {
        'headerId': 3,
        'timestamp': '2026-12-10T00:00:02Z',
        'version': '3.0.1',
        'manufacturer': 'acme',
        'serialNumber': 'agv01',
        'orderId': 'ord-1',
        'orderUpdateId': 0,
        'lastNodeId': 'N1',
        'lastNodeSequenceId': 0,
        'driving': False,
        'operatingMode': 'AUTOMATIC',
        'nodeStates': [],
        'edgeStates': [],
        'actionStates': [{'actionId': 'a2', 'actionStatus': 'RETRIABLE'}],
        'batteryState': {'batteryCharge': 90.0, 'charging': False},
        'errors': [],
        'safetyState': {'eStop': 'NONE', 'fieldViolation': False},
    }
    decoded_state = MqttVda5050Transport.decode_message(
        state_topic, MqttVda5050Transport.encode_message(state_topic, state_payload)
    )
    assert decoded_state['actionStates'][0]['actionStatus'] == 'RETRIABLE'

    # Pure in-memory conversion of frozen Railway03 nav graph (zero mutation)
    nav_path = ROOT / 'scenes' / 'benchmarks' / 'v1' / 'railway03' / 'ros2_vda5050_nav_graph.json'
    raw = json.loads(nav_path.read_text(encoding='utf-8'))
    adapted = MqttVda5050Transport.adapt_nav_graph_to_vda5050(raw)
    assert adapted['version'] == '3.0.1'
    assert adapted['zoneSet']['releaseLossBehavior'] == 'stop'
    assert len(adapted['nodes']) == len(raw.get('nodes', [])) and len(adapted['nodes']) > 0
    assert 'orientation' in adapted['nodes'][0]['nodePosition']
    assert adapted['nodes'][0]['nodePosition']['allowedDeviationXY'] == pytest.approx(0.25)


def test_five_domain_disconnect_reconciliation_blocks_redispatch_until_all_pass():
    """FM-07: PhysicalRobotBridge holds robot across disconnect until all 5 reconciliation domains pass."""
    t_now = [10.0]
    bridge = PhysicalRobotBridge(
        nodes={'A': (0.0, 0.0), 'B': (5.0, 0.0)},
        edges=[('A', 'B', ('corridor:AB',), True)],
        clock=lambda: t_now[0],
        freshness_s=5.0,
    )
    bridge.calibrate([(0.0, 0.0), (5.0, 0.0), (0.0, 5.0)], [(0.0, 0.0), (5.0, 0.0), (0.0, 5.0)])
    bridge.ingest_pose('r1', 0.0, 0.0, 0.0, 10.0, 'stopped')

    # 1. Vehicle state stale -> fails closed & blocks dispatch_a_to_b
    res1 = bridge.reconcile_disconnect(
        'r1',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': 1.0, 'state': 'stopped'},
        action_states=[],
        observed_payload=None,
        locked_corridors={'corridor:AB'},
        wms_expected_payload=None,
    )
    assert not res1['reconciled'] and not res1['can_redispatch']
    assert 'vehicle_state_unverified' in res1['mismatches']
    with pytest.raises(RuntimeError, match='disconnect reconciliation'):
        bridge.dispatch_a_to_b('r1', 'A', 'B', 'ord-blocked', 'bogie', 'msg-1')

    # 2. Ambiguous in-flight pick action -> fails closed
    res2 = bridge.reconcile_disconnect(
        'r1',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': 10.0, 'state': 'stopped'},
        action_states=[{'actionType': 'pick', 'actionStatus': 'RETRIABLE'}],
        observed_payload=None,
        locked_corridors={'corridor:AB'},
        wms_expected_payload=None,
    )
    assert not res2['reconciled'] and 'action_state_ambiguous' in res2['mismatches']

    # 3. Physical payload mismatch -> fails closed
    res3 = bridge.reconcile_disconnect(
        'r1',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': 10.0, 'state': 'stopped'},
        action_states=[],
        observed_payload='wheelset',
        locked_corridors={'corridor:AB'},
        wms_expected_payload=None,
    )
    assert not res3['reconciled'] and 'physical_payload_mismatch' in res3['mismatches']

    # 4. Missing corridor lock -> fails closed
    res4 = bridge.reconcile_disconnect(
        'r1',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': 10.0, 'state': 'stopped'},
        action_states=[],
        observed_payload=None,
        locked_corridors=set(),
        wms_expected_payload=None,
    )
    assert not res4['reconciled'] and 'corridor_lock_mismatch' in res4['mismatches']

    # 5. All five domains verified -> hold cleared and dispatch succeeds
    res5 = bridge.reconcile_disconnect(
        'r1',
        vehicle_state={'x': 0.0, 'y': 0.0, 'yaw': 0.0, 'timestamp': 10.0, 'state': 'stopped'},
        action_states=[{'actionType': 'pick', 'actionStatus': 'FINISHED'}],
        observed_payload=None,
        locked_corridors={'corridor:AB'},
        wms_expected_payload=None,
    )
    assert res5['reconciled'] and res5['can_redispatch'] and res5['mismatches'] == []
    dispatched = bridge.dispatch_a_to_b('r1', 'A', 'B', 'ord-ok', 'bogie', 'msg-2')
    assert dispatched['actuation_enabled'] is False and dispatched['order_id'] == 'ord-ok'


def test_stranded_carrier_physical_obstruction_and_cone_closure():
    """FM-08: immobilize_carrier locks non-safe resources, surfaces in repair cone, and requires clearance token."""
    engine = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=1800, fleet_size=6))
    # Advance until a carrier is on a non-staging road lane or non-safe node, or place carrier 0 on a road lane.
    road_lane = next(r for r in engine._arc_endpoints if r[0].startswith('lane:') and not r[0].startswith('lane:rf-mars-parking'))[0]
    engine.agents[0].resource = road_lane
    epoch_before = engine.calendar.epoch

    rec = engine.immobilize_carrier(0, reason='drive_fault', clearance_token='ops-clear-001')
    assert road_lane in rec['blocked_resources']
    assert engine.active_closures[road_lane] >= 1
    assert engine.calendar.epoch == epoch_before + 1
    assert 0 in engine._fleet_unavailable

    # Repair cone immediately includes the physically obstructed lane.
    cone = CausalRepairConePlanner.build(engine, rework=set(), depleted=set())
    assert road_lane in cone.closed_resources

    # Wrong token cannot clear obstruction.
    with pytest.raises(ValueError, match='clearance token'):
        engine.clear_carrier_obstruction(0, clearance_token='wrong-token')
    assert engine.active_closures[road_lane] >= 1

    # Matching token clears closures and restores carrier availability.
    assert engine.clear_carrier_obstruction(0, clearance_token='ops-clear-001') is True
    assert engine.active_closures[road_lane] == 0
    assert 0 not in engine._fleet_unavailable
    assert 0 not in engine._carrier_obstructions

    # schedule_fleet_outage default physical_block=False preserves zero closures; True injects & clears.
    non_safe_node = next(
        nid for nid, node in engine.topology.nodes.items()
        if nid not in engine.topology.staging and not getattr(node, 'safe_wait', False)
    )
    engine2 = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=1200, fleet_size=6))
    engine2.agents[1].resource = f'node:{non_safe_node}'
    engine2.schedule_fleet_outage(100, 300, [1], physical_block=False)
    engine2.run(150)
    assert not any(ev[1] == 'carrier_obstruction' for ev in engine2.event_log)

    engine3 = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=1200, fleet_size=6))
    engine3.agents[1].resource = f'node:{non_safe_node}'
    engine3.schedule_fleet_outage(100, 300, [1], physical_block=True)
    engine3.run(150)
    assert any(ev[1] == 'carrier_obstruction' and ev[2] == 1 for ev in engine3.event_log)
    engine3.run(350)
    assert any(ev[1] == 'carrier_obstruction_cleared' and ev[2] == 1 for ev in engine3.event_log)
    assert 1 not in engine3._carrier_obstructions


def test_custody_retire_workpiece_frees_unitless_slot_and_tracks_version():
    """FM-10: retire_workpiece clears unitless holder slot deadlock, bounds history, and tracks version."""
    store = CustodyStore(max_holder_history=4)
    bay = HolderId('bay_A')
    store.set_capacity(bay, 1)
    v0 = store.version
    wp1 = WorkpieceId('wp-1')
    wp2 = WorkpieceId('wp-2')
    store.register_workpiece(
        wp1, kitting_mode=KittingMode.INTERCHANGEABLE_POOL, current_holder=bay, eligible_family='coupler', assigned_unit=None
    )
    assert store.version > v0

    # Slot is occupied by unitless workpiece; second registration fails.
    with pytest.raises(CustodyError):
        store.register_workpiece(
            wp2, kitting_mode=KittingMode.INTERCHANGEABLE_POOL, current_holder=bay, eligible_family='coupler', assigned_unit=None
        )

    # Retiring wp-1 frees the bay slot immediately and preserves immutable audit.
    retired = store.retire_workpiece(wp1, reason='scrapped', operator_id='op-42')
    assert retired.workpiece_id == wp1
    assert store.retired_workpieces[wp1]['reason'] == 'scrapped'
    assert store.retired_workpieces[wp1]['operator_id'] == 'op-42'

    # Slot is now free for wp-2!
    store.register_workpiece(
        wp2, kitting_mode=KittingMode.INTERCHANGEABLE_POOL, current_holder=bay, eligible_family='coupler', assigned_unit=None
    )

    # Version increments across checkpoint/restore rollback.
    snap = store.checkpoint()
    v_before = store.version
    store.restore(snap)
    assert store.version > v_before


def test_legacy_transaction_owner_frozen_and_rejects_unified_runtime():
    """FM-09: Legacy NativeTransactionOwner is frozen, warns on init, and rejects unified engine/session."""
    assert LEGACY_ARCHIVE_FROZEN is True

    class _DummyLegacy:
        pass

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        owner = NativeTransactionOwner(_DummyLegacy())
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)
    assert owner is not None

    engine = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=60, fleet_size=2))
    with pytest.raises(TypeError):
        NativeTransactionOwner(engine, legacy_ok=True)
