# -*- coding: utf-8 -*-
"""W5 industrial protocol adapters: OPC UA, VDA 5050 v3.0.1 MQTT, MES/WMS outbox.

Every test runs entirely in-process (deterministic loopback backends, mock MQTT
sinks, mock REST transports) and asserts the fail-closed safety invariants:

* OPC UA freshness/read faults never report a healthy interlock;
* VDA 5050 retained commands and live actuation are hard-denied by default;
* the MES/WMS outbox keeps exact state across a crash, never delivers twice, and
  rejects non-loopback production endpoints while actuation is disabled.
"""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from importlib.util import find_spec
import hashlib
import json
from pathlib import Path

import sqlite3

import pytest

from amr_sched.integration import mes_wms_gateway
from amr_sched.integration.mes_wms_rest_outbox import (
    OUTBOX_COLUMNS,
    PROTOCOL_VALIDATION_TIER as OUTBOX_TIER,
    STATUS_DELIVERED,
    STATUS_PENDING,
    STATUS_RETRY,
    EndpointPolicyError,
    IdempotentRestOutbox,
    MessageIdConflict,
    OutboxResponse,
    PayloadConflict,
    is_loopback_url,
    payload_digest,
)
from amr_sched.integration.opcua_adapter import (
    PROTOCOL_VALIDATION_TIER as OPCUA_TIER,
    ESTOP_ALIAS,
    INTERLOCK_ESTOP,
    INTERLOCK_OK,
    INTERLOCK_READ_FAULT,
    INTERLOCK_STALE,
    OpcUaClientConfig,
    OpcUaInterlockState,
    OpcUaNodeBinding,
    OpcUaReadOnlyAdapter,
    read_only_surface,
)
from amr_sched.integration.vda5050_mqtt_adapter import (
    VALIDATION_TIER as VDA_TIER,
    VDA5050_VERSION,
    ActuationDisabledError,
    LoopbackMqttTransport,
    Vda5050MqttAdapter,
    Vda5050ProtocolError,
    Vda5050Topic,
    Vda5050TransportError,
    validate_rfc3339_utc,
)

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / 'amr_sched' / 'integration'

MANUFACTURER = 'acme-amr'
SERIAL = 'SCOUT-TWIN-01'
TIMESTAMP = '2026-01-01T00:00:00Z'
TOPIC_ORDER = f'uagv/v3/{MANUFACTURER}/{SERIAL}/order'
TOPIC_INSTANT = f'uagv/v3/{MANUFACTURER}/{SERIAL}/instantActions'
TOPIC_STATE = f'uagv/v3/{MANUFACTURER}/{SERIAL}/state'
TOPIC_FACTSHEET = f'uagv/v3/{MANUFACTURER}/{SERIAL}/factsheet'
LOCAL_URL = 'http://127.0.0.1:8080/mes/orders'


# --------------------------------------------------------------------------- #
# Fixtures and payload builders
# --------------------------------------------------------------------------- #
def _header(**overrides):
    """Return a valid VDA 5050 header with optional overrides."""
    data = {
        'headerId': 1,
        'timestamp': TIMESTAMP,
        'version': VDA5050_VERSION,
        'manufacturer': MANUFACTURER,
        'serialNumber': SERIAL,
    }
    data.update(overrides)
    return data


def _order(**overrides):
    """Return a minimal but complete VDA 5050 v3.0.1 order."""
    data = _header(
        orderId='ORD-1',
        orderUpdateId=0,
        nodes=[
            {'nodeId': 'n1', 'sequenceId': 0, 'released': True, 'actions': [],
             'nodePosition': {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'mapId': 'shop'}},
            {'nodeId': 'n2', 'sequenceId': 2, 'released': True, 'actions': [],
             'nodePosition': {'x': 2.0, 'y': 0.0, 'theta': 0.0, 'mapId': 'shop'}},
        ],
        edges=[
            {'edgeId': 'e1', 'sequenceId': 1, 'released': True, 'actions': [],
             'startNodeId': 'n1', 'endNodeId': 'n2'},
        ],
    )
    data.update(overrides)
    return data


def _instant(**overrides):
    """Return a minimal instantActions payload."""
    data = _header(
        orderId='ORD-1',
        orderUpdateId=0,
        actions=[{'actionId': 'a1', 'actionType': 'pick', 'blockingType': 'HARD',
                  'actionParameters': [{'key': 'station', 'value': 'S1'}]}],
    )
    data.update(overrides)
    return data


def _state(**overrides):
    """Return a minimal state payload."""
    data = _header(
        orderId='ORD-1',
        orderUpdateId=0,
        lastNodeId='n1',
        lastNodeSequenceId=0,
        driving=True,
        paused=False,
        agvPosition={'x': 1.0, 'y': 2.0, 'theta': 0.5, 'mapId': 'shop',
                     'positionInitialized': True},
        batteryState={'batteryCharge': 88.5, 'charging': False},
        safetyState={'eStop': 'NONE', 'fieldViolation': False},
        nodeStates=[{'nodeId': 'n1', 'sequenceId': 0, 'released': True}],
        edgeStates=[],
        actionStates=[{'actionId': 'a1', 'actionType': 'pick',
                       'actionStatus': 'FINISHED'}],
        errors=[],
        informations=[],
    )
    data.update(overrides)
    return data


def _factsheet(**overrides):
    """Return a minimal factsheet payload."""
    data = _header(typeSpecification={'seriesName': 'SCOUT'},
                   physicalParameters={'speedMax': 1.5})
    data.update(overrides)
    return data


def _canonical_digest(payload) -> str:
    """sha256 of the canonical JSON encoding used on the VDA wire."""
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _opcua_adapter(backend, *, max_age_s=5, bindings=None, name='opcua-safety-plc'):
    """Build an OPC UA adapter over a deterministic loopback backend."""
    bound = bindings if bindings is not None else (
        OpcUaNodeBinding('ns=2;s=SafetyPLC.EStop', ESTOP_ALIAS),
        OpcUaNodeBinding('ns=2;s=Cell.DoorClosed', 'cell_door_closed'),
    )
    return OpcUaReadOnlyAdapter(name, bindings=bound, read_backend=backend,
                                max_age_s=max_age_s)


# --------------------------------------------------------------------------- #
# OPC UA adapter
# --------------------------------------------------------------------------- #
def test_opcua_healthy_snapshot_reports_no_estop():
    adapter = _opcua_adapter(lambda: {'obs_s': 100, 'values': {
        ESTOP_ALIAS: False, 'cell_door_closed': True}})
    assert adapter.available() is True
    assert adapter.name == 'opcua-safety-plc'
    assert adapter.max_age_s == 5

    state = adapter.read_interlock(now_s=100)
    assert isinstance(state, OpcUaInterlockState)
    assert state.safety_plc_estop is False
    assert state.stale is False
    assert state.interlock_code == INTERLOCK_OK
    assert state.captured_s == 100
    assert state.age_s == 0
    assert state.values == {ESTOP_ALIAS: False, 'cell_door_closed': True}
    assert state.validation_tier == OPCUA_TIER
    assert state.actuation_blocked is False

    snapshot = adapter.fetch(now_s=100)
    assert snapshot.source == 'opcua-safety-plc'
    assert snapshot.captured_s == 100
    assert snapshot.payload['interlock_code'] == INTERLOCK_OK
    assert snapshot.payload['read_only'] is True
    assert snapshot.payload['validation_tier'] == OPCUA_TIER
    assert snapshot.digest == mes_wms_gateway.snapshot_digest(snapshot.payload)
    # Identical data at a later instant keeps the same digest even though the
    # freshness age moves; the digest covers the interlock content only.
    assert adapter.fetch(now_s=101).payload['age_s'] == 1


def test_opcua_stale_heartbeat_fails_closed():
    adapter = _opcua_adapter(lambda: {'obs_s': 100, 'values': {
        ESTOP_ALIAS: False, 'cell_door_closed': True}}, max_age_s=5)
    state = adapter.read_interlock(now_s=106)
    assert state.interlock_code == INTERLOCK_STALE
    assert state.stale is True
    assert state.safety_plc_estop is True
    assert state.actuation_blocked is True
    assert state.captured_s == 100
    assert state.age_s == 6
    assert 'max_age_s=5' in state.values['adapter_error']
    # Exactly at the boundary the heartbeat is still accepted.
    assert adapter.read_interlock(now_s=105).interlock_code == INTERLOCK_OK


def test_opcua_missing_and_future_timestamps_fail_closed():
    missing = _opcua_adapter(lambda: {ESTOP_ALIAS: False})
    state = missing.read_interlock(now_s=10)
    assert state.interlock_code == INTERLOCK_STALE
    assert state.stale is True and state.safety_plc_estop is True
    assert state.captured_s == -1 and state.age_s == -1
    assert 'timestamp missing' in state.values['adapter_error']

    future = _opcua_adapter(lambda: {'obs_s': 99, ESTOP_ALIAS: False})
    state = future.read_interlock(now_s=10)
    assert state.interlock_code == INTERLOCK_STALE
    assert state.age_s == -89
    assert 'future' in state.values['adapter_error']

    malformed = _opcua_adapter(lambda: {'obs_s': '99', ESTOP_ALIAS: False})
    assert malformed.read_interlock(now_s=10).interlock_code == INTERLOCK_READ_FAULT


def test_opcua_estop_active_fails_closed():
    adapter = _opcua_adapter(lambda: {'obs_s': 50, 'values': {
        ESTOP_ALIAS: True, 'cell_door_closed': True}})
    state = adapter.read_interlock(now_s=50)
    assert state.interlock_code == INTERLOCK_ESTOP
    assert state.safety_plc_estop is True
    assert state.stale is False
    assert state.actuation_blocked is True
    # A healthy read still produces a snapshot, but the snapshot is fail-closed.
    snapshot = adapter.fetch(now_s=50)
    assert snapshot.payload['safety_plc_estop'] is True
    assert snapshot.payload['interlock_code'] == INTERLOCK_ESTOP


def test_opcua_backend_exception_fails_closed():
    def broken():
        raise ConnectionError('ua session dropped')

    adapter = _opcua_adapter(broken)
    state = adapter.read_interlock(now_s=7)
    assert state.interlock_code == INTERLOCK_READ_FAULT
    assert state.safety_plc_estop is True
    assert state.stale is True
    assert 'ConnectionError' in state.values['adapter_error']
    assert 'ua session dropped' in state.values['adapter_error']
    snapshot = adapter.fetch(now_s=7)
    assert snapshot.payload['safety_plc_estop'] is True
    assert snapshot.payload['interlock_code'] == INTERLOCK_READ_FAULT

    def reporting_error():
        return {'error': 'BadNodeIdUnknown'}

    assert _opcua_adapter(reporting_error).read_interlock(
        now_s=1).interlock_code == INTERLOCK_READ_FAULT
    assert _opcua_adapter(lambda: ['not', 'a', 'mapping']).read_interlock(
        now_s=1).interlock_code == INTERLOCK_READ_FAULT


def test_opcua_missing_required_node_or_bad_type_fails_closed():
    missing = _opcua_adapter(lambda: {'obs_s': 5, 'values': {ESTOP_ALIAS: False}})
    state = missing.read_interlock(now_s=5)
    assert state.interlock_code == INTERLOCK_READ_FAULT
    assert 'cell_door_closed' in state.values['adapter_error']

    mistyped = _opcua_adapter(lambda: {'obs_s': 5, 'values': {
        ESTOP_ALIAS: 'maybe', 'cell_door_closed': True}})
    assert mistyped.read_interlock(now_s=5).interlock_code == INTERLOCK_READ_FAULT

    no_estop_binding = OpcUaReadOnlyAdapter(
        'opcua-plc', bindings=(OpcUaNodeBinding('ns=2;s=Door', 'cell_door_closed'),),
        read_backend=lambda: {'obs_s': 5, 'cell_door_closed': True})
    state = no_estop_binding.read_interlock(now_s=5)
    assert state.interlock_code == INTERLOCK_READ_FAULT
    assert state.safety_plc_estop is True

    # An accepted E-stop spelling is honoured even without a matching binding;
    # an explicitly bound alias always wins over the alternative spellings.
    door_only = (OpcUaNodeBinding('ns=2;s=Cell.DoorClosed', 'cell_door_closed',
                                  required=False),)
    spelled = _opcua_adapter(lambda: {'obs_s': 5, 'values': {'e_stop': False}},
                             bindings=door_only)
    assert spelled.read_interlock(now_s=5).interlock_code == INTERLOCK_OK
    spelled_estop = _opcua_adapter(lambda: {'obs_s': 5, 'values': {'e_stop': True}},
                                   bindings=door_only)
    assert spelled_estop.read_interlock(now_s=5).interlock_code == INTERLOCK_ESTOP

    optional = _opcua_adapter(lambda: {'obs_s': 5, 'values': {ESTOP_ALIAS: False}},
                              bindings=(
                                  OpcUaNodeBinding('ns=2;s=SafetyPLC.EStop', ESTOP_ALIAS),
                                  OpcUaNodeBinding('ns=2;s=Cell.DoorClosed',
                                                   'cell_door_closed', required=False),
                              ))
    assert optional.read_interlock(now_s=5).interlock_code == INTERLOCK_OK


def test_opcua_unconfigured_and_asyncua_optional_paths_fail_closed():
    adapter = OpcUaReadOnlyAdapter('opcua-safety-plc')
    assert adapter.available() is False
    with pytest.raises(mes_wms_gateway.GatewayNotConfigured):
        adapter.fetch(now_s=1)
    state = adapter.read_interlock(now_s=1)
    assert state.interlock_code == INTERLOCK_READ_FAULT
    assert state.safety_plc_estop is True

    config = OpcUaClientConfig(endpoint_url='opc.tcp://127.0.0.1:4840')
    live = OpcUaReadOnlyAdapter('plc-live', client_config=config)
    if find_spec('asyncua') is None:
        assert live.available() is False
        with pytest.raises(mes_wms_gateway.GatewayNotConfigured) as info:
            live.fetch(now_s=1)
        assert 'asyncua' in str(info.value)
        assert live.read_interlock(now_s=1).interlock_code == INTERLOCK_READ_FAULT
    else:  # pragma: no cover - only when the optional client is installed
        assert live.available() is True

    with pytest.raises(ValueError):
        OpcUaClientConfig(endpoint_url='http://127.0.0.1:4840')
    with pytest.raises(ValueError):
        OpcUaClientConfig(endpoint_url='opc.tcp://')
    with pytest.raises(ValueError):
        OpcUaReadOnlyAdapter('x', read_backend=lambda: {}, client_config=config)
    with pytest.raises(ValueError):
        OpcUaReadOnlyAdapter('x', read_backend={'not': 'callable'})
    with pytest.raises(ValueError):
        _opcua_adapter(lambda: {}, max_age_s=-1)
    with pytest.raises(ValueError):
        _opcua_adapter(lambda: {}, bindings=(
            OpcUaNodeBinding('ns=2;s=A', 'dup'),
            OpcUaNodeBinding('ns=2;s=B', 'dup'),
        ))
    with pytest.raises(ValueError):
        OpcUaNodeBinding('ns=2;s=A', 'a', value_type='datetime')


def test_opcua_is_strictly_read_only_and_registers_as_gateway():
    adapter = _opcua_adapter(lambda: {'obs_s': 5, 'values': {
        ESTOP_ALIAS: False, 'cell_door_closed': True}})
    assert read_only_surface(adapter) == ('available', 'fetch', 'read_interlock')
    forbidden = ('write', 'write_value', 'set_value', 'call_method',
                 'write_attribute', 'publish', 'commit', 'post')
    for name in forbidden:
        assert not hasattr(adapter, name)
    # The module docstring may *name* the forbidden services, but the code must
    # never reference them: no attribute access and no call anywhere.
    tree = ast.parse((INTEGRATION / 'opcua_adapter.py').read_text(encoding='utf-8'))
    referenced = (
        {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        | {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    )
    assert referenced & set(forbidden) == set()

    assert isinstance(adapter, mes_wms_gateway.ReadOnlyGateway)
    registry = mes_wms_gateway.GatewayRegistry()
    registry.register(adapter)
    registry.register(OpcUaReadOnlyAdapter('opcua-unconfigured'))
    registry.register(mes_wms_gateway.CallableGatewayAdapter('mes-main', lambda: {'ok': 1}))
    assert registry.names() == ('mes-main', 'opcua-safety-plc', 'opcua-unconfigured')
    rows = registry.snapshot_all(now_s=5)
    assert [row['name'] for row in rows] == list(registry.names())
    by_name = {row['name']: row for row in rows}
    interlock = by_name['opcua-safety-plc']
    assert interlock['payload']['interlock_code'] == INTERLOCK_OK
    assert interlock['payload']['safety_plc_estop'] is False
    assert interlock['digest'] == mes_wms_gateway.snapshot_digest(interlock['payload'])
    assert set(by_name['opcua-unconfigured']) == {'name', 'error'}
    json.dumps(list(rows))


def test_opcua_interlock_state_rejects_inconsistent_construction():
    with pytest.raises(ValueError):
        OpcUaInterlockState(safety_plc_estop=False, stale=True,
                            interlock_code=INTERLOCK_OK, captured_s=0, age_s=0,
                            values={})
    with pytest.raises(ValueError):
        OpcUaInterlockState(safety_plc_estop=True, stale=True,
                            interlock_code='NOT_A_CODE', captured_s=0, age_s=0,
                            values={})
    state = OpcUaInterlockState(safety_plc_estop=False, stale=False,
                                interlock_code=INTERLOCK_OK, captured_s=3, age_s=0,
                                values={'nested': {'a': 1}})
    record = state.as_record()
    record['values']['nested']['a'] = 99
    assert state.values == {'nested': {'a': 1}}
    assert record['validation_tier'] == OPCUA_TIER


# --------------------------------------------------------------------------- #
# VDA 5050 v3.0.1 MQTT adapter
# --------------------------------------------------------------------------- #
def test_vda_topic_grammar_accepts_concrete_identities_only():
    topic = Vda5050Topic.parse(TOPIC_ORDER)
    assert (topic.manufacturer, topic.serial_number, topic.channel) == (
        MANUFACTURER, SERIAL, 'order')
    assert topic.major == 'v3' and topic.is_command is True and topic.is_legacy is False
    assert str(topic) == TOPIC_ORDER == topic.topic
    assert Vda5050Topic.build(MANUFACTURER, SERIAL, 'state').topic == TOPIC_STATE
    legacy = Vda5050Topic.parse(f'uagv/v2/{MANUFACTURER}/{SERIAL}/state')
    assert (legacy.major, legacy.is_legacy, legacy.is_command) == ('v2', True, False)

    rejected = (
        f'uagv/v3/{MANUFACTURER}/{SERIAL}/order/extra',   # six levels
        f'uagv/v3/{MANUFACTURER}/{SERIAL}',               # four levels
        'uagv/v4/acme/robot-1/order',                      # unsupported major
        'uagv/v3/+/robot-1/order',                         # wildcard
        'uagv/v3/acme/#/order',                            # wildcard
        'uagv/v3/acme/../order',                           # traversal
        'uagv/v3/acme/robot-1/telemetry',                  # unknown channel
        'uagv/v3//robot-1/order',                          # empty level
        'uagv/v3/acme/robot 1/order',                      # space
        f'other/v3/{MANUFACTURER}/{SERIAL}/order',         # wrong root
        '',                                                # empty
    )
    for candidate in rejected:
        with pytest.raises(Vda5050ProtocolError):
            Vda5050Topic.parse(candidate)
    with pytest.raises(Vda5050ProtocolError):
        Vda5050Topic.parse(TOPIC_ORDER.encode('utf-8'))
    with pytest.raises(Vda5050ProtocolError):
        Vda5050Topic.build(MANUFACTURER, SERIAL, 'order', major='v9')


def test_vda_rfc3339_timestamp_validation_is_strict():
    accepted = (
        '2026-01-01T00:00:00Z',
        '2026-12-31T23:59:59+00:00',
        '2026-06-15T08:30:15.123Z',
        '2026-06-15T08:30:15.123456789Z',
        '2024-02-29T12:00:00Z',
    )
    rejected = (
        '2026-01-01T00:00:00',        # naive local time
        '2026-01-01T00:00:00+08:00',  # non-UTC offset
        '2026-01-01t00:00:00z',       # lowercase designators
        '2026-13-01T00:00:00Z',       # month 13
        '2026-01-32T00:00:00Z',       # day 32
        '2026-01-01T24:00:00Z',       # hour 24
        '2026-02-29T00:00:00Z',       # not a leap year
        '2026-01-01T00:00:60Z',       # leap second
        '2026-01-01T00:00:00.Z',      # empty fraction
        '2026-01-01T00:00:00.1234567890Z',
        ' 2026-01-01T00:00:00Z',
        '2026-01-01T00:00:00Z ',
        '20260101T000000Z',
        '',
    )
    for value in accepted:
        assert validate_rfc3339_utc(value) is True, value
    for value in rejected:
        assert validate_rfc3339_utc(value) is False, value
    for value in (None, 20260101, b'2026-01-01T00:00:00Z'):
        assert validate_rfc3339_utc(value) is False


def test_vda_header_and_identity_mismatches_are_rejected():
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL)
    bad_payloads = (
        _order(serialNumber='OTHER-ROBOT'),
        _order(manufacturer='other-vendor'),
        _order(headerId='1'),
        _order(headerId=True),
        _order(headerId=-1),
        _order(headerId=2 ** 32),
        _order(timestamp='2026-01-01T00:00:00'),
        _order(timestamp='2026-01-01T00:00:00+02:00'),
        _order(version='9.9.9'),
        _order(version='2.0.0'),          # major mismatch with the v3 topic
    )
    for payload in bad_payloads:
        with pytest.raises(Vda5050ProtocolError):
            adapter.publish_order(TOPIC_ORDER, payload)

    missing = _order()
    del missing['serialNumber']
    with pytest.raises(Vda5050ProtocolError) as info:
        adapter.publish_order(TOPIC_ORDER, missing)
    assert 'serialNumber' in str(info.value)

    # A v2 topic only accepts a 2.0.0 header.
    legacy = f'uagv/v2/{MANUFACTURER}/{SERIAL}/order'
    with pytest.raises(Vda5050ProtocolError):
        adapter.publish_order(legacy, _order())
    assert adapter.publish_order(legacy, _order(version='2.0.0'))['sent'] is False
    # A topic naming another robot cannot be published by this adapter.
    with pytest.raises(Vda5050ProtocolError):
        adapter.publish_order(f'uagv/v3/{MANUFACTURER}/OTHER-ROBOT/order', _order())
    # The channel must match the call.
    with pytest.raises(Vda5050ProtocolError):
        adapter.publish_order(TOPIC_STATE, _order())


def test_vda_order_continuity_and_identity_fields_are_enforced():
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL)
    gapped = _order(nodes=[
        {'nodeId': 'n1', 'sequenceId': 0, 'released': True, 'actions': [],
         'nodePosition': {'x': 0.0, 'y': 0.0, 'mapId': 'shop'}},
        {'nodeId': 'n2', 'sequenceId': 4, 'released': True, 'actions': [],
         'nodePosition': {'x': 1.0, 'y': 0.0, 'mapId': 'shop'}},
    ], edges=[{'edgeId': 'e1', 'sequenceId': 1, 'released': True, 'actions': [],
               'startNodeId': 'n1', 'endNodeId': 'n2'}])
    with pytest.raises(Vda5050ProtocolError) as info:
        adapter.publish_order(TOPIC_ORDER, gapped)
    assert 'gap' in str(info.value)

    out_of_order = _order(nodes=[
        {'nodeId': 'n1', 'sequenceId': 0, 'released': True, 'actions': [],
         'nodePosition': {'x': 0.0, 'y': 0.0, 'mapId': 'shop'}},
        {'nodeId': 'n2', 'sequenceId': 1, 'released': True, 'actions': [],
         'nodePosition': {'x': 1.0, 'y': 0.0, 'mapId': 'shop'}},
    ], edges=[])
    with pytest.raises(Vda5050ProtocolError) as info:
        adapter.publish_order(TOPIC_ORDER, out_of_order)
    assert 'alternate' in str(info.value)

    broken_edge = _order(edges=[{'edgeId': 'e1', 'sequenceId': 1, 'released': True,
                                 'actions': [], 'startNodeId': 'n1',
                                 'endNodeId': 'n9'}])
    with pytest.raises(Vda5050ProtocolError) as info:
        adapter.publish_order(TOPIC_ORDER, broken_edge)
    assert 'n9' in str(info.value)

    duplicate_sequence = _order(edges=[{'edgeId': 'e1', 'sequenceId': 0,
                                        'released': True, 'actions': [],
                                        'startNodeId': 'n1', 'endNodeId': 'n2'}])
    with pytest.raises(Vda5050ProtocolError):
        adapter.publish_order(TOPIC_ORDER, duplicate_sequence)

    for broken in (
        _order(orderId=''),
        _order(orderUpdateId=True),
        _order(orderUpdateId=-1),
        _order(nodes=[]),
        _order(edges='nope'),
        _order(releaseLossBehavior='teleport'),
        _order(zoneSet={'zoneSetId': 'z1'}),
        _order(nodes=[{'nodeId': 'n1', 'sequenceId': 0, 'released': True,
                       'nodePosition': {'x': 'left', 'y': 0.0, 'mapId': 'shop'}}],
               edges=[]),
    ):
        with pytest.raises(Vda5050ProtocolError):
            adapter.publish_order(TOPIC_ORDER, broken)

    for broken_instant in (
        _instant(actions=[]),
        _instant(actions=[{'actionId': 'a1', 'actionType': 'pick'}]),
        _instant(actions=[{'actionId': 'a1', 'actionType': 'pick',
                           'blockingType': 'URGENT'}]),
        _instant(actions=[{'actionId': '', 'actionType': 'pick',
                           'blockingType': 'NONE'}]),
    ):
        with pytest.raises(Vda5050ProtocolError):
            adapter.publish_instant_action(TOPIC_INSTANT, broken_instant)


def test_vda_retained_commands_are_hard_denied():
    transport = LoopbackMqttTransport()
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                                 transport=transport)
    for topic, payload, publish in (
        (TOPIC_ORDER, _order(), adapter.publish_order),
        (TOPIC_INSTANT, _instant(), adapter.publish_instant_action),
    ):
        with pytest.raises(Vda5050ProtocolError) as info:
            publish(topic, payload, retain=True, dry_run=True)
        assert str(info.value) == 'retain=True is forbidden for VDA 5050 commands'
        with pytest.raises(Vda5050ProtocolError):
            publish(topic, payload, retain=True, dry_run=False)
        # The retention gate fires before payload inspection and before audit.
        with pytest.raises(Vda5050ProtocolError):
            publish(topic, {'not': 'a vda message'}, retain=True, dry_run=True)
    assert transport.published == ()
    assert adapter.audit_log == ()


def test_vda_actuation_disabled_blocks_every_live_publish():
    transport = LoopbackMqttTransport()
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                                 transport=transport)
    assert adapter.actuation_enabled is False
    assert adapter.validation_tier == VDA_TIER == 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
    assert issubclass(ActuationDisabledError, PermissionError)
    assert not issubclass(ActuationDisabledError, ValueError)

    for topic, payload, publish in (
        (TOPIC_ORDER, _order(), adapter.publish_order),
        (TOPIC_INSTANT, _instant(), adapter.publish_instant_action),
    ):
        with pytest.raises(ActuationDisabledError) as info:
            publish(topic, payload, dry_run=False)
        assert 'actuation_enabled=True' in str(info.value)
        assert VDA_TIER in str(info.value)
    assert transport.published == ()
    assert [record.outcome for record in adapter.audit_log] == [
        'DENIED_ACTUATION_DISABLED', 'DENIED_ACTUATION_DISABLED']
    assert all(record.dry_run is False for record in adapter.audit_log)

    # The default is a dry run: validation succeeds and nothing is published.
    receipt = adapter.publish_order(TOPIC_ORDER, _order())
    assert receipt['dry_run'] is True and receipt['sent'] is False
    assert transport.published == ()
    # Enabling actuation without a sink is refused at construction.
    with pytest.raises(ValueError):
        Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                           actuation_enabled=True)
    with pytest.raises(ValueError):
        Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                           actuation_enabled='yes')
    with pytest.raises(Vda5050ProtocolError):
        Vda5050MqttAdapter(manufacturer='bad manufacturer', serial_number=SERIAL)


def test_vda_dry_run_records_an_immutable_audit_trail():
    transport = LoopbackMqttTransport()
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                                 transport=transport)
    order_receipt = adapter.publish_order(TOPIC_ORDER, _order())
    instant_receipt = adapter.publish_instant_action(TOPIC_INSTANT, _instant())
    assert order_receipt['payload_sha256'] == _canonical_digest(_order())
    assert instant_receipt['payload_sha256'] == _canonical_digest(_instant())
    assert order_receipt['audit_sequence'] == 1
    assert instant_receipt['audit_sequence'] == 2
    assert order_receipt['order_id'] == 'ORD-1'
    assert order_receipt['order_update_id'] == 0
    assert order_receipt['qos'] == 1 and order_receipt['retain'] is False

    log = adapter.audit_log
    assert isinstance(log, tuple) and len(log) == 2
    assert [record.channel for record in log] == ['order', 'instantActions']
    assert [record.outcome for record in log] == ['DRY_RUN', 'DRY_RUN']
    assert log[0].payload_sha256 == order_receipt['payload_sha256']
    assert log[0].header_id == 1 and log[0].version == VDA5050_VERSION
    assert log[0].validation_tier == VDA_TIER
    assert json.loads(json.dumps(log[0].as_record()))['topic'] == TOPIC_ORDER
    with pytest.raises(FrozenInstanceError):
        log[0].outcome = 'SENT'  # type: ignore[misc]
    with pytest.raises(AttributeError):
        adapter.audit_log = ()  # type: ignore[misc]
    assert transport.published == ()


def test_vda_enabled_actuation_publishes_once_through_the_transport():
    transport = LoopbackMqttTransport()
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL,
                                 actuation_enabled=True, transport=transport)
    receipt = adapter.publish_order(TOPIC_ORDER, _order(), dry_run=False)
    assert receipt['sent'] is True and receipt['dry_run'] is False
    assert receipt['retain'] is False and receipt['qos'] == 1
    assert len(transport.published) == 1
    topic, wire, qos, retain = transport.published[0]
    assert (topic, qos, retain) == (TOPIC_ORDER, 1, False)
    assert json.loads(wire.decode('utf-8')) == _order()
    assert adapter.audit_log[-1].outcome == 'SENT'

    # Retention stays forbidden even with actuation granted.
    with pytest.raises(Vda5050ProtocolError):
        adapter.publish_order(TOPIC_ORDER, _order(), retain=True, dry_run=False)
    assert len(transport.published) == 1

    failing = Vda5050MqttAdapter(
        manufacturer=MANUFACTURER, serial_number=SERIAL, actuation_enabled=True,
        transport=LoopbackMqttTransport(fail_with=OSError('broker down')))
    with pytest.raises(Vda5050TransportError):
        failing.publish_order(TOPIC_ORDER, _order(), dry_run=False)

    callable_transport = []
    as_callable = Vda5050MqttAdapter(
        manufacturer=MANUFACTURER, serial_number=SERIAL, actuation_enabled=True,
        transport=lambda topic, payload, *, qos, retain: callable_transport.append(
            (topic, payload, qos, retain)))
    as_callable.publish_instant_action(TOPIC_INSTANT, _instant(), dry_run=False)
    assert callable_transport[0][0] == TOPIC_INSTANT
    assert callable_transport[0][2:] == (1, False)


def test_vda_state_and_factsheet_ingestion_is_read_only():
    adapter = Vda5050MqttAdapter(manufacturer=MANUFACTURER, serial_number=SERIAL)
    state = adapter.ingest_state(TOPIC_STATE, json.dumps(_state()))

    assert adapter.ingest_state(TOPIC_STATE,
                                json.dumps(_state()).encode('utf-8'))['driving'] is True
    factsheet = adapter.ingest_factsheet(TOPIC_FACTSHEET, json.dumps(_factsheet()))
    assert factsheet['typeSpecification'] == {'seriesName': 'SCOUT'}

    # Ingested telemetry is detached from the caller's object.
    state['driving'] = False
    assert adapter.observations[0]['payload']['driving'] is True

    duplicate_key = '{"headerId":1,"timestamp":"%s","version":"3.0.1",' \
                    '"manufacturer":"%s","serialNumber":"%s","orderId":"A",' \
                    '"orderId":"B","orderUpdateId":0}' % (
                        TIMESTAMP, MANUFACTURER, SERIAL)
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_STATE, duplicate_key)
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_STATE, json.dumps(_state(batteryState={
            'batteryCharge': float('nan')})))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_STATE, json.dumps(_state(serialNumber='OTHER')))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_ORDER, json.dumps(_state()))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_STATE, json.dumps(_state(actionStates=[
            {'actionId': 'a1', 'actionStatus': 'PROBABLY'}])))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_state(TOPIC_STATE, json.dumps([1, 2, 3]))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_factsheet(TOPIC_FACTSHEET, json.dumps(_header()))
    with pytest.raises(Vda5050ProtocolError):
        adapter.ingest_factsheet(TOPIC_FACTSHEET,
                                 json.dumps(_header(typeSpecification='flat')))

    assert adapter.audit_log == ()  # telemetry never touches the command audit


# --------------------------------------------------------------------------- #
# MES/WMS SQLite WAL REST outbox
# --------------------------------------------------------------------------- #
def test_outbox_uses_wal_full_sync_and_idempotent_replay(tmp_path):
    outbox = IdempotentRestOutbox(tmp_path / 'outbox.sqlite')
    try:
        assert outbox.journal_mode == 'wal'
        assert outbox.synchronous_mode == 2  # PRAGMA synchronous=FULL
        with sqlite3.connect(tmp_path / 'outbox.sqlite') as probe:
            columns = tuple(row[1] for row in probe.execute(
                'PRAGMA table_info(outbox)'))
        assert columns == OUTBOX_COLUMNS
        assert outbox.actuation_enabled is False
        assert OUTBOX_TIER == 'PROTOCOL_VERIFIED_PENDING_SITE_PLC'

        payload = {'order': 'WO-1', 'qty': 3, 'note': 'ünïcode ok'}
        first = outbox.enqueue('key-1', 'msg-1', LOCAL_URL, payload, now_s=100)
        assert first['inserted'] is True and first['duplicate'] is False
        assert first['status'] == STATUS_PENDING and first['attempts'] == 0
        assert first['next_retry_s'] == 100
        assert first['payload_sha256'] == payload_digest(payload)
        assert len(outbox) == 1

        replay = outbox.enqueue('key-1', 'msg-1', LOCAL_URL, payload, now_s=999)
        assert replay['duplicate'] is True and replay['inserted'] is False
        assert replay['message_id_matches'] is True
        assert replay['created_s'] == 100 and replay['updated_s'] == 100
        assert replay['next_retry_s'] == 100  # replay never rewinds a retry clock
        assert len(outbox) == 1
        # Key order of the payload does not change the digest.
        assert outbox.enqueue('key-1', 'msg-1', LOCAL_URL,
                              {'note': 'ünïcode ok', 'qty': 3, 'order': 'WO-1'},
                              now_s=1000)['duplicate'] is True
    finally:
        outbox.close()


def test_outbox_rejects_payload_and_message_id_conflicts(tmp_path):
    outbox = IdempotentRestOutbox(tmp_path / 'outbox.sqlite')
    try:
        outbox.enqueue('key-1', 'msg-1', LOCAL_URL, {'qty': 1}, now_s=10)
        with pytest.raises(PayloadConflict) as info:
            outbox.enqueue('key-1', 'msg-1', LOCAL_URL, {'qty': 2}, now_s=11)
        assert isinstance(info.value, ValueError)
        assert 'sha256' in str(info.value)
        # The stored row is untouched by the rejected replay.
        assert json.loads(outbox.get('key-1')['payload_json']) == {'qty': 1}

        with pytest.raises(MessageIdConflict) as info:
            outbox.enqueue('key-2', 'msg-1', LOCAL_URL, {'qty': 1}, now_s=12)
        assert isinstance(info.value, ValueError)

        with pytest.raises(ValueError):
            outbox.enqueue('', 'msg-2', LOCAL_URL, {'qty': 1}, now_s=1)
        with pytest.raises(ValueError):
            outbox.enqueue('key-3', 'msg-3', LOCAL_URL, {'qty': 1}, now_s=1.5)
        with pytest.raises(ValueError):
            outbox.enqueue('key-3', 'msg-3', LOCAL_URL, ['not', 'a', 'mapping'],
                           now_s=1)
        with pytest.raises(ValueError):
            outbox.enqueue('key-3', 'msg-3', LOCAL_URL, {'bad': float('inf')},
                           now_s=1)
        with pytest.raises(ValueError):
            outbox.enqueue('key-3', 'msg-3', LOCAL_URL, {'qty': 1}, now_s=1,
                           method='GET')
        assert len(outbox) == 1
    finally:
        outbox.close()


def test_outbox_transient_failures_back_off_exponentially(tmp_path):
    outbox = IdempotentRestOutbox(tmp_path / 'outbox.sqlite', base_backoff_s=10)
    try:
        outbox.enqueue('key-1', 'msg-1', LOCAL_URL, {'order': 'WO-1'}, now_s=100)
        seen: list[int] = []

        def flaky(request):
            seen.append(request.attempts)
            if request.attempts < 3:
                raise ConnectionError('wms 503')
            return OutboxResponse(ok=True, status_code=202, detail='accepted')

        first = outbox.flush(now_s=100, transport=flaky)
        assert (first['attempted'], first['delivered'], first['retried']) == (1, 0, 1)
        row = outbox.get('key-1')
        assert row['status'] == STATUS_RETRY
        assert row['attempts'] == 1
        assert row['next_retry_s'] == 110  # 10 * 2 ** 0
        assert 'ConnectionError' in row['last_error']

        # Not yet due: nothing is attempted and the retry clock is untouched.
        assert outbox.flush(now_s=109, transport=flaky)['attempted'] == 0
        second = outbox.flush(now_s=110, transport=flaky)
        assert second['attempted'] == 1
        row = outbox.get('key-1')
        assert row['attempts'] == 2
        assert row['next_retry_s'] == 130  # 110 + 10 * 2 ** 1

        third = outbox.flush(now_s=130, transport=flaky)
        assert (third['attempted'], third['delivered'], third['retried']) == (1, 1, 0)
        row = outbox.get('key-1')
        assert row['status'] == STATUS_DELIVERED
        assert row['attempts'] == 3
        assert row['last_error'] == 'accepted'
        assert seen == [1, 2, 3]
        assert outbox.backoff_s(1) == 10
        assert outbox.backoff_s(4) == 80

        # A delivered row is never attempted again.
        assert outbox.flush(now_s=10_000, transport=flaky)['attempted'] == 0
        assert seen == [1, 2, 3]
    finally:
        outbox.close()


def test_outbox_crash_restart_reconciles_without_duplicate_delivery(tmp_path):
    path = tmp_path / 'outbox.sqlite'
    deliveries: list[str] = []

    def transport(request):
        deliveries.append(request.idempotency_key)
        return {'status': 200, 'body': 'ok'}

    outbox = IdempotentRestOutbox(path, base_backoff_s=5)
    for index in range(3):
        outbox.enqueue(f'key-{index}', f'msg-{index}', LOCAL_URL,
                       {'order': f'WO-{index}'}, now_s=100 + index)
    assert outbox.flush(now_s=200, transport=transport)['delivered'] == 3
    # One more row is queued and then the process "dies" without a flush.
    outbox.enqueue('key-3', 'msg-3', LOCAL_URL, {'order': 'WO-3'}, now_s=201)
    # A failed attempt on a fresh row must keep its attempt counter across restart.
    outbox.enqueue('key-4', 'msg-4', LOCAL_URL, {'order': 'WO-4'}, now_s=202)
    outbox.close()

    reopened = IdempotentRestOutbox(path, base_backoff_s=5)
    try:
        summary = reopened.reconcile_summary()
        assert summary['journal_mode'] == 'wal'
        assert summary['synchronous'] == 2
        assert summary['total'] == 5
        assert summary['counts'] == {STATUS_PENDING: 2, STATUS_RETRY: 0,
                                     STATUS_DELIVERED: 3}
        assert summary['outstanding'] == 2
        assert summary['delivered'] == 3
        assert summary['oldest_outstanding_s'] == 201
        assert summary['validation_tier'] == OUTBOX_TIER
        assert summary['endpoint_policy'] == 'loopback-only'

        def failing(_request):
            raise TimeoutError('wms timeout')

        attempt = reopened.flush(now_s=203, transport=failing)
        assert attempt['retried'] == 2
        assert reopened.get('key-3')['attempts'] == 1
        assert reopened.get('key-4')['next_retry_s'] == 208
        reopened.close()

        recovered = IdempotentRestOutbox(path, base_backoff_s=5)
        try:
            assert recovered.get('key-3')['status'] == STATUS_RETRY
            assert recovered.get('key-3')['attempts'] == 1
            assert recovered.get('key-3')['next_retry_s'] == 208
            result = recovered.flush(now_s=208, transport=transport)
            assert result['delivered'] == 2
            assert sorted(deliveries) == ['key-0', 'key-1', 'key-2', 'key-3', 'key-4']
            assert len(deliveries) == len(set(deliveries))  # zero duplicates
            # Everything is terminal now: a further flush cannot re-send.
            assert recovered.flush(now_s=10_000, transport=transport)[
                'attempted'] == 0
            final = recovered.reconcile_summary()
            assert final['counts'] == {STATUS_PENDING: 0, STATUS_RETRY: 0,
                                       STATUS_DELIVERED: 5}
            assert final['delivered_fraction'] == 1.0
            assert final['max_attempts'] == 2
        finally:
            recovered.close()
    finally:
        reopened.close()


def test_outbox_enforces_the_loopback_endpoint_guard(tmp_path):
    outbox = IdempotentRestOutbox(tmp_path / 'outbox.sqlite')
    try:
        for remote in ('https://mes.example.com/api/orders',
                       'http://10.20.30.40:8080/wms',
                       'https://wms.corp.internal/outbox'):
            with pytest.raises(EndpointPolicyError) as info:
                outbox.enqueue('key-remote', 'msg-remote', remote, {'a': 1}, now_s=1)
            assert isinstance(info.value, ValueError)
            assert 'loopback' in str(info.value)
        for bad in ('ftp://127.0.0.1/outbox',
                    'http://user:pw@127.0.0.1/outbox',
                    '//127.0.0.1/outbox',
                    'http://127.0.0.1/outbox ',
                    'http:///outbox',
                    'http://127.0.0.1:0/outbox',
                    'http://127.0.0.1:99999/outbox'):
            with pytest.raises(EndpointPolicyError):
                outbox.validate_endpoint(bad)
        for good in (LOCAL_URL, 'http://localhost:8080/x', 'http://[::1]:8080/x',
                     'https://127.0.0.2/y'):
            assert is_loopback_url(good) is True
            outbox.enqueue(f'key-{good}', f'msg-{good}', good, {'a': 1}, now_s=1)
        assert is_loopback_url('https://mes.example.com/x') is False
        assert len(outbox) == 4
    finally:
        outbox.close()

    # An injected in-process transport makes an otherwise remote URL auditable.
    mocked = IdempotentRestOutbox(tmp_path / 'mocked.sqlite',
                                 in_process_transport=lambda request: True)
    try:
        assert mocked.enqueue('key-1', 'msg-1', 'https://mes.example.com/api',
                              {'a': 1}, now_s=5)['inserted'] is True
        result = mocked.flush(now_s=5)
        assert result['delivered'] == 1
        assert mocked.get('key-1')['status'] == STATUS_DELIVERED
    finally:
        mocked.close()

    # An explicit actuation grant also lifts the loopback restriction.
    armed = IdempotentRestOutbox(tmp_path / 'armed.sqlite', actuation_enabled=True)
    try:
        assert armed.actuation_enabled is True
        assert armed.reconcile_summary()['endpoint_policy'] == 'any http(s) endpoint'
        with pytest.raises(ValueError):
            armed.flush(now_s=1)  # no transport, no delivery attempt
        armed.enqueue('key-1', 'msg-1', 'https://mes.example.com/api', {'a': 1},
                      now_s=5)
        assert armed.flush(now_s=5, transport=lambda request: None)[
            'delivered'] == 1
    finally:
        armed.close()


def test_outbox_summary_cli_surface_is_json_safe(tmp_path):
    path = tmp_path / 'outbox.sqlite'
    outbox = IdempotentRestOutbox(path)
    try:
        outbox.enqueue('key-1', 'msg-1', LOCAL_URL, {'order': 'WO-1'}, now_s=10)
        summary = outbox.reconcile_summary()
        assert summary['counts'] == {STATUS_PENDING: 1, STATUS_RETRY: 0,
                                     STATUS_DELIVERED: 0}
        assert summary['earliest_retry_due_s'] == 10
        assert summary['max_attempts'] == 0
        assert summary['last_error'] == ''
        assert str(path) in summary['path']
        json.dumps(summary)
        json.dumps(list(outbox.records()))
        assert outbox.records()[0]['payload_json'] == '{"order":"WO-1"}'
        with pytest.raises(KeyError):
            outbox.get('missing-key')
    finally:
        outbox.close()
        with pytest.raises(RuntimeError):
            outbox.flush(now_s=1, transport=lambda request: True)
