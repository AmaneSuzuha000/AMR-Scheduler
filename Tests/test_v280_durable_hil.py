"""RC6 restart and strict wire-loopback acceptance."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from jsonschema import ValidationError

from amr_sched.unified_runtime.durable_journal import DurableWalJournal
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_closed_loop import (
    MockWireBroker, PhysicalClosedLoopBridge, Pose, VALIDATION_TIER, decode_wire,
)
from amr_sched.unified_runtime.session import UnifiedSession


class Receiver:
    deduplicates_message_ids = True

    def __init__(self, path, crash=False):
        self.path = path
        self.crash = crash

    def send(self, command):
        mid = command['message_id']
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS received (mid TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            body = json.dumps(command, sort_keys=True)
            db.execute('INSERT OR IGNORE INTO received VALUES (?,?)', (mid, body))
            assert db.execute('SELECT payload FROM received WHERE mid=?', (mid,)).fetchone() == (body,)
        if self.crash:
            os._exit(91)
        return dict(message_id=mid, accepted=True)


def bridge_at(path, clock):
    return PhysicalClosedLoopBridge({'H': (0, 0), 'A': (1, 0), 'B': (2, 0)},
                                    [('H', 'A', 'a', False), ('A', 'B', 'b', False)],
                                    clock=lambda: clock[0], journal_path=path)


def dispatch(bridge):
    return bridge.dispatch_a_to_b('R1', 'A', 'B', 'order-1', 'bogie', 'pickup-1')


def crash_robot(path, receiver_path, boundary):
    clock = [0.]
    bridge = bridge_at(path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    bridge.ingest_pose('R2', 10, 0, 0, 0., 'stopped')
    if boundary == 'commit':
        write = bridge._wal.write

        def write_then_crash(*args):
            write(*args)
            os._exit(91)

        bridge._wal.write = write_then_crash
    dispatch(bridge)
    if boundary != 'pre_send':
        bridge.send_intent('pickup-1', Receiver(receiver_path, crash=boundary == 'post_send'))
    os._exit(91)


def crash_stock(path):
    store = MesWmsStore(initial_inventory={'bearing': 3}, journal_path=path)
    store.create_or_expedite_workorder('WO-1', wagon_id='1', message_id='mes-1')
    store.record_transaction('PICK', 'bearing', qty=2, message_id='stock-1')
    os._exit(91)


def child(expression, *args):
    command = [sys.executable, '-c', expression, *map(str, args)]
    return subprocess.run(
        command, cwd=Path(__file__).resolve().parents[1], timeout=30, check=False,
        stdin=subprocess.DEVNULL,
    ).returncode


@pytest.mark.parametrize('boundary', ['commit', 'pre_send', 'post_send', 'post_ack'])
def test_robot_process_crash_and_occupancy_first(tmp_path, boundary):
    path, receiver_path = tmp_path / 'wal.db', tmp_path / 'receiver.db'
    assert child('from Tests.test_v280_durable_hil import crash_robot; import sys; crash_robot(*sys.argv[1:])',
                 path, receiver_path, boundary) == 91
    clock = [50.]
    bridge = bridge_at(path, clock)
    assert bridge.state()['recovery_required']
    with pytest.raises(RuntimeError, match='Reconcile'):
        dispatch(bridge)
    poses = dict(R1=Pose(0, 0, 0, 50., 'stopped'), R2=Pose(10, 0, 0, 50., 'stopped'))
    with pytest.raises(ValueError, match='Every known robot'):
        bridge.recover_from_journal({'R1': poses['R1']}, {'R1': None})
    seen = 'pickup-1' if boundary in {'post_send', 'post_ack'} else None
    if boundary != 'commit':
        assert set(bridge.state()['reservations']) == {'a', 'b'}
        with pytest.raises(ValueError, match='conflicts'):
            bridge.recover_from_journal(dict(poses, R2=Pose(.5, 0, 0, 50., 'stopped')), {'R1': seen, 'R2': None})
        assert set(bridge.state()['reservations']) == {'a', 'b'}
    if boundary in {'post_send', 'post_ack'}:
        with pytest.raises(ValueError, match='None'):
            bridge.recover_from_journal(poses, {'R1': None, 'R2': None})
    bridge.recover_from_journal(poses, {'R1': seen, 'R2': None})
    command = dispatch(bridge)
    assert command['validation_tier'] == VALIDATION_TIER
    receiver = Receiver(receiver_path)
    assert bridge.send_intent('pickup-1', receiver)['accepted']
    assert bridge.send_intent('pickup-1', receiver)['accepted']
    clock[0] += 1
    bridge.ingest_pose('R1', 1, 0, 0, clock[0], 'aligned')
    receipt = bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
    assert bridge.state()['custody'] == {'order-1': 'robot:R1'}
    assert receipt['vda5050']['orderUpdateId'] == 1
    with pytest.raises(RuntimeError, match='requires ACKED'):
        clock[0] += 1
        bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
        bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')
    assert bridge.send_intent('delivery-1', receiver)['accepted']
    arrived = bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')
    assert arrived['wms_status'] == 'RECEIVED'
    assert bridge.state()['inventory_at_bay'] == {'B': {'bogie': 1}}
    assert bridge.state()['reservations'] == {}
    assert bridge.state()['occupied_corridors'] == {'b': 'exit:R1:order-1'}
    with closing(sqlite3.connect(receiver_path)) as db, db:
        assert db.execute('SELECT mid FROM received ORDER BY mid').fetchall() == [('delivery-1',), ('pickup-1',)]
    with DurableWalJournal(path).transaction() as db:
        assert db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
        assert db.execute('PRAGMA synchronous').fetchone()[0] == 2
        assert {r[0] for r in db.execute('SELECT state FROM dispatch_intents')} == {'ARRIVED_COMMITTED'}
    restarted = bridge_at(path, clock)
    assert restarted.state()['wms_transactions'][-1]['message_id'] == 'arrived-1'
    assert restarted.state()['inventory_at_bay'] == {'B': {'bogie': 1}}
    receiver_path.unlink()
    assert not receiver_path.exists()


def test_mes_and_replenishment_idempotent_after_process_crash(tmp_path):
    path = tmp_path / 'shared.db'
    assert child('from Tests.test_v280_durable_hil import crash_stock; import sys; crash_stock(sys.argv[1])', path) == 91
    store = MesWmsStore(journal_path=path)
    assert store.create_or_expedite_workorder('WO-1', wagon_id='1', message_id='mes-1')['idempotent_replay']
    assert store.record_transaction('PICK', 'bearing', qty=2, message_id='stock-1')['idempotent_replay']
    with pytest.raises(ValueError, match='different payload'):
        store.record_transaction('PICK', 'bearing', qty=1, message_id='stock-1')
    ok, request = store.reserve_or_hold('bearing', 2, subline='bogie', hold_key='bay-1')
    assert not ok
    receipt = (request['replenish_id'], 'bearing', request['qty'])
    assert len(store.complete_replenishment(*receipt, time_s=1., message_id='receipt-1')) == 1
    resumed = MesWmsStore(journal_path=path)
    assert resumed.complete_replenishment(*receipt, time_s=2., message_id='receipt-1') == []
    assert resumed.complete_replenishment(*receipt, time_s=3., message_id='receipt-2') == []
    assert [row['tx_type'] for row in resumed.list_transactions()] == ['PICK', 'REPLENISH', 'PICK']
    assert resumed.inventory_conservation_audit()['ok']


def test_strict_vda_and_nav2_wire_loopback(tmp_path):
    clock = [0.]
    bridge = bridge_at(tmp_path / 'wal.db', clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    command = dispatch(bridge)
    broker = MockWireBroker()
    assert bridge.send_intent('pickup-1', broker)['validation_tier'] == VALIDATION_TIER
    broker.send(command)
    assert len(broker.wire) == 1
    mid, order, goal, state, feedback = broker.wire[0]
    assert mid == 'pickup-1'
    assert decode_wire('vda_order', order)['orderId'] == decode_wire('vda_state', state)['orderId'] == 'order-1'
    assert decode_wire('nav2_goal', goal)['phase'] == 'PICKUP'
    assert decode_wire('nav2_feedback', feedback)['number_of_poses_remaining'] == 0
    for kind, wire in (('vda_order', order), ('vda_state', state), ('nav2_goal', goal), ('nav2_feedback', feedback)):
        with pytest.raises(ValidationError):
            decode_wire(kind, json.dumps(dict(json.loads(wire), extra=True)))
    with pytest.raises(ValueError, match='Duplicate'):
        decode_wire('vda_order', b'{"nodes":[],"nodes":[]}')
    bad_order = json.loads(order)
    bad_order['timestamp'] = 'definitely not a date'
    with pytest.raises(ValidationError):
        decode_wire('vda_order', json.dumps(bad_order))
    decoded_goal = decode_wire('nav2_goal', goal)
    assert decoded_goal['poses'][0]['header']['stamp'] == {'sec': 0, 'nanosec': 0}
    bad_goal = json.loads(goal)
    bad_goal['poses'][0]['header']['stamp']['nanosec'] = 1_000_000_000
    with pytest.raises(ValidationError):
        decode_wire('nav2_goal', json.dumps(bad_goal))


def crash_arrival(path, receiver_path, phase):
    clock = [0.]
    bridge = bridge_at(path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    bridge.ingest_pose('R2', 10, 0, 0, 0., 'stopped')
    dispatch(bridge)
    receiver = Receiver(receiver_path)
    bridge.send_intent('pickup-1', receiver)
    clock[0] = 1.
    bridge.ingest_pose('R1', 1, 0, 0, clock[0], 'aligned')
    if phase == 'dropoff_commit':
        bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
        bridge.send_intent('delivery-1', receiver)
        clock[0] = 2.
        bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
    write = bridge._wal.write

    def write_then_crash(*args):
        write(*args)
        os._exit(91)

    bridge._wal.write = write_then_crash
    if phase == 'pickup_commit':
        bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
    else:
        bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')


@pytest.mark.parametrize('phase', ['pickup_commit', 'dropoff_commit'])
def test_pickup_and_dropoff_commit_crash_boundaries(tmp_path, phase):
    path, receiver_path = tmp_path / 'wal.db', tmp_path / 'receiver.db'
    assert child('from Tests.test_v280_durable_hil import crash_arrival; import sys; crash_arrival(*sys.argv[1:])',
                 path, receiver_path, phase) == 91
    clock = [50.]
    bridge = bridge_at(path, clock)
    assert bridge.state()['recovery_required']
    if phase == 'pickup_commit':
        poses = dict(R1=Pose(1, 0, 0, 50., 'aligned'), R2=Pose(10, 0, 0, 50., 'stopped'))
        bridge.recover_from_journal(poses, {'R1': 'pickup-1', 'R2': None})
        assert bridge.state()['custody'] == {}
        clock[0] += 1
        bridge.ingest_pose('R1', 1, 0, 0, clock[0], 'aligned')
        pickup = bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
        assert pickup['wms_status'] == 'IN_TRANSIT'
        assert bridge.send_intent('delivery-1', Receiver(receiver_path))['accepted']
        clock[0] += 1
        bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
        dropoff = bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')
        assert dropoff['wms_status'] == 'RECEIVED'
    else:
        poses = dict(R1=Pose(2, 0, 0, 50., 'aligned'), R2=Pose(10, 0, 0, 50., 'stopped'))
        bridge.recover_from_journal(poses, {'R1': 'delivery-1', 'R2': None})
        assert bridge.state()['custody'] == {'order-1': 'robot:R1'}
        assert bridge.state()['inventory_at_bay'] == {}
        clock[0] += 1
        bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
        dropoff = bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')
        assert dropoff['wms_status'] == 'RECEIVED'
    assert bridge.state()['inventory_at_bay'] == {'B': {'bogie': 1}}
    receiver_path.unlink()


def test_dropoff_residual_occupancy_blocks_recalibration_until_cleared(tmp_path):
    path, receiver_path = tmp_path / 'wal.db', tmp_path / 'receiver.db'
    clock = [0.]
    bridge = bridge_at(path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    bridge.ingest_pose('R2', 10, 0, 0, 0., 'stopped')
    dispatch(bridge)
    receiver = Receiver(receiver_path)
    bridge.send_intent('pickup-1', receiver)
    clock[0] = 1.
    bridge.ingest_pose('R1', 1, 0, 0, clock[0], 'aligned')
    bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
    bridge.send_intent('delivery-1', receiver)
    clock[0] = 2.
    bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
    bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')
    assert bridge.state()['reservations'] == {}
    assert bridge.state()['occupied_corridors'] == {'b': 'exit:R1:order-1'}
    with pytest.raises(ValueError, match='occupied'):
        bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge2 = bridge_at(path, clock)
    assert bridge2.state()['recovery_required']
    assert bridge2.state()['occupied_corridors'] == {'b': 'exit:R1:order-1'}
    bridge2.recover_from_journal(
        dict(R1=Pose(2, 0, 0, 2., 'aligned'), R2=Pose(10, 0, 0, 2., 'stopped')),
        {'R1': None, 'R2': None},
    )
    with pytest.raises(ValueError, match='occupied'):
        bridge2.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    clock[0] = 3.
    bridge2.ingest_pose('R1', 3.0, 0, 0, clock[0], 'stopped')
    assert bridge2.state()['occupied_corridors'] == {}
    bridge2.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    receiver_path.unlink()


def test_comms_timeout_hold_durable_in_send_intent_and_state(tmp_path):
    path, receiver_path = tmp_path / 'wal.db', tmp_path / 'receiver.db'
    clock = [0.]
    bridge = bridge_at(path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    dispatch(bridge)
    clock[0] = 5.0
    with pytest.raises(RuntimeError, match='absent, held, or complete'):
        bridge.send_intent('pickup-1', Receiver(receiver_path))
    assert bridge.state()['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'
    restarted = bridge_at(path, clock)
    assert restarted.state()['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'
    restarted.recover_from_journal({'R1': Pose(0, 0, 0, 5., 'stopped')}, {'R1': None})
    assert restarted.state()['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'
    with pytest.raises(RuntimeError, match='absent, held, or complete'):
        restarted.send_intent('pickup-1', Receiver(receiver_path))
    # Also verify durable state()/poll_watchdog() latches COMMS_TIMEOUT across restart.
    path2 = tmp_path / 'wal2.db'
    clock2 = [0.]
    b2 = bridge_at(path2, clock2)
    b2.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    b2.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    dispatch(b2)
    clock2[0] = 5.0
    assert b2.state()['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'
    assert bridge_at(path2, clock2).state()['orders']['order-1']['hold_reason'] == 'COMMS_TIMEOUT'


def test_recover_from_journal_rejects_moving_robot_and_uncertain_dispatches(tmp_path):
    path = tmp_path / 'wal.db'
    clock = [0.]
    bridge = bridge_at(path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    dispatch(bridge)

    class FailOnSend:
        deduplicates_message_ids = True

        def send(self, command):
            raise ConnectionError('link dropped after WAL SENT')

    with pytest.raises(ConnectionError):
        bridge.send_intent('pickup-1', FailOnSend())

    class NoDedup:
        def send(self, command):
            raise AssertionError('Uncertain dispatch must not replay without deduplication')

    with pytest.raises(RuntimeError, match='deduplication'):
        bridge.send_intent('pickup-1', NoDedup())

    restarted = bridge_at(path, clock)
    with pytest.raises(ValueError, match='None'):
        restarted.recover_from_journal({'R1': Pose(0, 0, 0, 0., 'stopped')}, {'R1': None})
    with pytest.raises(ValueError, match='Moving robot'):
        restarted.recover_from_journal({'R1': Pose(0.1, 0, 0, 0., 'moving')}, {'R1': None})
    with pytest.raises(ValueError, match='receiver reported'):
        restarted.recover_from_journal({'R1': Pose(0, 0, 0, 0., 'stopped')}, {'R1': 'other-id'})


def test_reserve_or_hold_idempotent_across_restart(tmp_path):
    path = tmp_path / 'wms.db'
    store = MesWmsStore(initial_inventory={'bearing': 5}, journal_path=path)
    ok, _ = store.reserve_or_hold('bearing', 2, subline='wheelset', hold_key='k1')
    assert ok
    assert {r['sku']: r['qty'] for r in store.list_inventory()}['bearing'] == 3
    ok2, req2 = store.reserve_or_hold('bearing', 2, subline='wheelset', hold_key='k1')
    assert ok2 and req2 is None
    assert {r['sku']: r['qty'] for r in store.list_inventory()}['bearing'] == 3
    resumed = MesWmsStore(journal_path=path)
    ok3, req3 = resumed.reserve_or_hold('bearing', 2, subline='wheelset', hold_key='k1')
    assert ok3 and req3 is None
    assert {r['sku']: r['qty'] for r in resumed.list_inventory()}['bearing'] == 3
    with pytest.raises(ValueError, match='hold_key'):
        resumed.reserve_or_hold('bearing', 1, subline='wheelset', hold_key='k1')
    assert resumed.inventory_conservation_audit()['ok']


def test_shared_physical_receipt_reconciliation_and_session_durability(tmp_path):
    clock = [0.]
    hil_path, wms_path, rec_path = tmp_path / 'hil.db', tmp_path / 'wms.db', tmp_path / 'rec.db'
    bridge = bridge_at(hil_path, clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    dispatch(bridge)
    receiver = Receiver(rec_path)
    bridge.send_intent('pickup-1', receiver)
    clock[0] = 1.
    bridge.ingest_pose('R1', 1, 0, 0, clock[0], 'aligned')
    pickup = bridge.confirm_arrival('order-1', 'R1', 'A', clock[0], 'delivery-1')
    bridge.send_intent('delivery-1', receiver)
    clock[0] = 2.
    bridge.ingest_pose('R1', 2, 0, 0, clock[0], 'aligned')
    dropoff = bridge.confirm_arrival('order-1', 'R1', 'B', clock[0], 'arrived-1')

    store = MesWmsStore(initial_inventory={'bogie': 3}, journal_path=wms_path)
    tx_pick = store.apply_physical_receipt(pickup)
    assert tx_pick['tx_type'] == 'PICK' and not tx_pick['idempotent_replay']
    tx_put = store.apply_physical_receipt(dropoff)
    assert tx_put['tx_type'] == 'PUTAWAY' and not tx_put['idempotent_replay']
    assert store.apply_physical_receipt(pickup)['idempotent_replay']
    assert store.apply_physical_receipt(dropoff)['idempotent_replay']

    resumed = MesWmsStore(journal_path=wms_path)
    assert resumed.apply_physical_receipt(pickup)['idempotent_replay']
    assert resumed.apply_physical_receipt(dropoff)['idempotent_replay']
    assert [(t['tx_type'], t['qty_before'], t['qty_after']) for t in resumed.list_transactions()] == [
        ('PICK', 3, 2),
        ('PUTAWAY', 2, 3),
    ]
    assert resumed.inventory_conservation_audit()['ok']

    sess_path = tmp_path / 'session.db'
    session = UnifiedSession('dur-1', 'MAP01_v2', journal_path=sess_path)
    session.record_mes_workorder('WO-9001', wagon_id='91', message_id='wo-9001')
    session.record_wms_transaction('PICK', 'bearing', 2, message_id='sess-pick-1')
    resumed_session = UnifiedSession.from_preset('dur-2', preset='M2-Lite', journal_path=sess_path)
    assert resumed_session.mes_wms.has_message('create_or_expedite_workorder', 'wo-9001')
    assert resumed_session.mes_wms.has_message('record_transaction', 'sess-pick-1')
    rec_path.unlink()


def test_send_intent_enforces_bridge_owned_ack_envelope(tmp_path):
    clock = [0.]
    bridge = bridge_at(tmp_path / 'wal.db', clock)
    bridge.calibrate([(0, 0), (2, 0)], [(0, 0), (2, 0)])
    bridge.ingest_pose('R1', 0, 0, 0, 0., 'stopped')
    dispatch(bridge)

    class ForgedActuationReceiver:
        deduplicates_message_ids = True

        def send(self, command):
            return dict(message_id=command['message_id'], accepted=True, actuation_enabled=True)

    with pytest.raises(ValueError, match='actuation'):
        bridge.send_intent('pickup-1', ForgedActuationReceiver())

    class ForgedTierReceiver:
        deduplicates_message_ids = True

        def send(self, command):
            return dict(message_id=command['message_id'], accepted=True, validation_tier='ONSITE_VERIFIED')

    with pytest.raises(ValueError, match='validation_tier'):
        bridge.send_intent('pickup-1', ForgedTierReceiver())

    class ExtraKeyReceiver:
        deduplicates_message_ids = True

        def send(self, command):
            return dict(message_id=command['message_id'], accepted=True, smuggled='nope')

    with pytest.raises(ValueError, match='disallowed'):
        bridge.send_intent('pickup-1', ExtraKeyReceiver())

    class MinimalReceiver:
        deduplicates_message_ids = True

        def send(self, command):
            return dict(message_id=command['message_id'], accepted=True)

    ack = bridge.send_intent('pickup-1', MinimalReceiver())
    assert ack == dict(
        message_id='pickup-1',
        accepted=True,
        validation_tier=VALIDATION_TIER,
        actuation_enabled=False,
    )
