# -*- coding: utf-8 -*-
"""VDA 5050 v3.0.1 MQTT adapter with a hard actuation interlock (W5).

The adapter is deliberately narrow. It knows the ``uagv/v{major}/{manufacturer}/
{serialNumber}/{channel}`` topic grammar, the message header of VDA 5050
v2.0.0/v3.0.1, and nothing about the site MQTT broker. Publishing is guarded by
three independent barriers:

* **Retained commands are impossible.** ``retain=True`` on ``order`` or
  ``instantActions`` raises :class:`Vda5050ProtocolError` before any payload is
  inspected, because a retained motor command is replayed to every late
  subscriber (CWE-294 style replay).
* **Actuation is off by default.** With ``actuation_enabled=False`` a request
  that is not a dry run raises :class:`ActuationDisabledError`, and the denied
  attempt is written to the append-only audit log.
* **Dry run is a real audit.** ``dry_run=True`` validates the complete message
  and records an immutable :class:`Vda5050AuditRecord` without touching a
  broker, so an order can be protocol-audited in loopback with no paho-mqtt
  installation at all.

``VALIDATION_TIER`` states the honesty boundary: topic/header/order semantics
are verified in HIL loopback, while the physical robot and its onboard order
execution remain unverified pending on-site commissioning.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from threading import RLock
import hashlib
import json
import re
from typing import Any, Protocol, runtime_checkable

#: Version this adapter writes and the value asserted in published headers.
VDA5050_VERSION = '3.0.1'
#: Honesty boundary: HIL-verified protocol, on-site robot still unverified.
VALIDATION_TIER = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'

#: Accepted header versions; the major must match the topic major level.
SUPPORTED_VERSIONS = frozenset({'3.0.1', '2.0.0'})
TOPIC_ROOT = 'uagv'
#: ``v3`` is the writable grammar, ``v2`` is read-only compatibility.
TOPIC_MAJORS = frozenset({'v2', 'v3'})
CHANNEL_ORDER = 'order'
CHANNEL_STATE = 'state'
CHANNEL_CONNECTION = 'connection'
CHANNEL_FACTSHEET = 'factsheet'
CHANNEL_INSTANT_ACTIONS = 'instantActions'
CHANNELS = (
    CHANNEL_ORDER,
    CHANNEL_STATE,
    CHANNEL_CONNECTION,
    CHANNEL_FACTSHEET,
    CHANNEL_INSTANT_ACTIONS,
)
#: Channels that move a physical robot and therefore forbid MQTT retention.
COMMAND_CHANNELS = frozenset({CHANNEL_ORDER, CHANNEL_INSTANT_ACTIONS})
HEADER_FIELDS = ('headerId', 'timestamp', 'version', 'manufacturer', 'serialNumber')
RETENTION_DENIAL = 'retain=True is forbidden for VDA 5050 commands'
#: Command QoS: VDA 5050 requires at-least-once delivery for orders.
COMMAND_QOS = 1
ACTION_STATUSES = frozenset({
    'WAITING', 'INITIALIZING', 'RUNNING', 'PAUSED', 'FINISHED',
    'FAILED', 'RETRIABLE',
})
BLOCKING_TYPES = frozenset({'NONE', 'SOFT', 'HARD'})
CONNECTION_STATES = frozenset({'ONLINE', 'OFFLINE', 'CONNECTIONBROKEN'})

_LEVEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9._~-]{0,127}')
_RFC3339_UTC = re.compile(
    r'([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})'
    r'(?:\.[0-9]{1,9})?(?:Z|\+00:00)'
)


class ActuationDisabledError(PermissionError):
    """Raised when a live command is attempted without an actuation grant."""


class Vda5050ProtocolError(ValueError):
    """Raised when a topic or payload violates the VDA 5050 contract."""


class Vda5050TransportError(RuntimeError):
    """Raised when an injected MQTT transport fails to publish."""


def validate_rfc3339_utc(ts: str) -> bool:
    """Return True only for a strict RFC 3339 timestamp expressed in UTC.

    Accepted shape: ``YYYY-MM-DDTHH:MM:SS[.1-9 digits](Z|+00:00)`` with real
    calendar values. Uppercase ``T`` and a UTC offset only are required on
    purpose: the site convention is one wire spelling, so a producer that emits
    ``+08:00`` or a naive local timestamp is rejected instead of silently being
    reinterpreted by the scheduler clock. Leap seconds (``:60``) are rejected
    because they have no unambiguous epoch mapping.
    """
    if not isinstance(ts, str):
        return False
    match = _RFC3339_UTC.fullmatch(ts)
    if match is None:
        return False
    try:
        datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return False
    return True


def _check_level(value: object, label: str) -> str:
    """Validate one concrete MQTT topic level (no wildcard, no traversal)."""
    if not isinstance(value, str):
        raise Vda5050ProtocolError(f'VDA 5050 {label} must be a string')
    if not _LEVEL.fullmatch(value):
        raise Vda5050ProtocolError(
            f'VDA 5050 {label} {value!r} must match {_LEVEL.pattern!r} '
            '(no wildcards, separators, spaces or leading dots)'
        )
    if '..' in value:
        raise Vda5050ProtocolError(
            f'VDA 5050 {label} {value!r} must not contain path traversal'
        )
    return value


@dataclass(frozen=True)
class Vda5050Topic:
    """A concrete, fully validated VDA 5050 MQTT topic."""

    manufacturer: str
    serial_number: str
    channel: str
    major: str = 'v3'

    def __post_init__(self) -> None:
        _check_level(self.manufacturer, 'manufacturer')
        _check_level(self.serial_number, 'serialNumber')
        if self.channel not in CHANNELS:
            raise Vda5050ProtocolError(
                f'unknown VDA 5050 channel {self.channel!r}; expected one of {CHANNELS}'
            )
        if self.major not in TOPIC_MAJORS:
            raise Vda5050ProtocolError(
                f'unsupported VDA 5050 topic major {self.major!r}; expected one of '
                f'{sorted(TOPIC_MAJORS)}'
            )

    @property
    def topic(self) -> str:
        """Full ``uagv/...`` topic string."""
        return f'{TOPIC_ROOT}/{self.major}/{self.manufacturer}/{self.serial_number}/{self.channel}'

    @property
    def is_command(self) -> bool:
        """True for channels that can move a physical robot."""
        return self.channel in COMMAND_CHANNELS

    @property
    def version_major(self) -> str:
        """Header major implied by the topic major level."""
        return self.major[1:]

    @property
    def is_legacy(self) -> bool:
        """True for the read-only ``uagv/v2/...`` compatibility grammar."""
        return self.major == 'v2'

    def __str__(self) -> str:
        return self.topic

    @classmethod
    def parse(cls, topic: str) -> 'Vda5050Topic':
        """Parse and fully validate a topic string."""
        if not isinstance(topic, str):
            raise Vda5050ProtocolError(
                f'VDA 5050 topic must be a string, got {type(topic).__name__}'
            )
        if not topic or len(topic) > 512:
            raise Vda5050ProtocolError('VDA 5050 topic must be 1..512 characters')
        if any(char in topic for char in '+#'):
            raise Vda5050ProtocolError(
                'VDA 5050 topic must not contain MQTT wildcards "+" or "#"'
            )
        if any(char.isspace() or not char.isprintable() for char in topic):
            raise Vda5050ProtocolError(
                'VDA 5050 topic must not contain whitespace or control characters'
            )
        parts = topic.split('/')
        if len(parts) != 5:
            raise Vda5050ProtocolError(
                'VDA 5050 topic must have exactly 5 levels '
                '(uagv/{v2|v3}/{manufacturer}/{serialNumber}/{channel}), '
                f'got {len(parts)}'
            )
        root, major, manufacturer, serial_number, channel = parts
        if root != TOPIC_ROOT:
            raise Vda5050ProtocolError(
                f'VDA 5050 topic root must be {TOPIC_ROOT!r}, got {root!r}'
            )
        return cls(manufacturer=manufacturer, serial_number=serial_number,
                   channel=channel, major=major)

    @classmethod
    def build(cls, manufacturer: str, serial_number: str, channel: str, *,
              major: str = 'v3') -> 'Vda5050Topic':
        """Build a validated topic from its concrete levels."""
        return cls(manufacturer=manufacturer, serial_number=serial_number,
                   channel=channel, major=major)


def _reject_constant(name: str) -> Any:
    raise ValueError(f'non-finite JSON constant {name!r} is not allowed')


def _unique_object(pairs: Sequence[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f'duplicate JSON key {key!r}')
        obj[key] = value
    return obj


def _decode_json(raw: Any) -> dict[str, Any]:
    """Decode a VDA 5050 payload from text, bytes, or an already-decoded mapping."""
    if isinstance(raw, Mapping):
        try:
            body = json.dumps(dict(raw), ensure_ascii=False, allow_nan=False,
                              sort_keys=True, separators=(',', ':'))
        except (TypeError, ValueError) as exc:
            raise Vda5050ProtocolError(f'payload is not JSON encodable: {exc}') from exc
    elif isinstance(raw, (bytes, bytearray)):
        try:
            body = bytes(raw).decode('utf-8')
        except UnicodeDecodeError as exc:
            raise Vda5050ProtocolError('payload bytes are not valid UTF-8') from exc
    elif isinstance(raw, str):
        body = raw
    else:
        raise Vda5050ProtocolError(
            f'payload must be str, bytes or mapping, got {type(raw).__name__}'
        )
    try:
        data = json.loads(body, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except ValueError as exc:
        raise Vda5050ProtocolError(f'invalid VDA 5050 JSON payload: {exc}') from exc
    if not isinstance(data, dict):
        raise Vda5050ProtocolError(
            f'VDA 5050 payload must be a JSON object, got {type(data).__name__}'
        )
    return data


def _encode_json(data: Mapping[str, Any]) -> bytes:
    """Canonical UTF-8 wire bytes for a validated payload."""
    try:
        text = json.dumps(dict(data), ensure_ascii=False, allow_nan=False,
                          sort_keys=True, separators=(',', ':'))
    except (TypeError, ValueError) as exc:
        raise Vda5050ProtocolError(
            f'VDA 5050 payload is not canonically encodable: {exc}'
        ) from exc
    return text.encode('utf-8')


def _sha256(wire: bytes) -> str:
    return hashlib.sha256(wire).hexdigest()


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _require_text(data: Mapping[str, Any], key: str, label: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise Vda5050ProtocolError(f'{label} requires a non-empty {key!r} string')
    if len(value) > 256:
        raise Vda5050ProtocolError(f'{label} {key!r} must be at most 256 characters')
    return value


def _require_int(data: Mapping[str, Any], key: str, label: str, *,
                 limit: int = 2 ** 32) -> int:
    value = data.get(key)
    if type(value) is not int or not 0 <= value < limit:
        raise Vda5050ProtocolError(
            f'{label} requires an integer {key!r} in [0, {limit}), '
            f'got {value!r}'
        )
    return value


def validate_header(data: Mapping[str, Any], topic: Vda5050Topic) -> None:
    """Validate the VDA 5050 header and the topic/payload identity match."""
    missing = [name for name in HEADER_FIELDS if name not in data]
    if missing:
        raise Vda5050ProtocolError(f'VDA 5050 payload is missing header fields {missing}')
    _require_int(data, 'headerId', 'VDA 5050 header')
    if not validate_rfc3339_utc(data['timestamp']):
        raise Vda5050ProtocolError(
            f'VDA 5050 header timestamp {data["timestamp"]!r} is not a strict '
            'RFC 3339 UTC timestamp'
        )
    version = data['version']
    if version not in SUPPORTED_VERSIONS:
        raise Vda5050ProtocolError(
            f'unsupported VDA 5050 version {version!r}; expected one of '
            f'{sorted(SUPPORTED_VERSIONS)}'
        )
    if not isinstance(version, str) or version.split('.')[0] != topic.version_major:
        raise Vda5050ProtocolError(
            f'VDA 5050 version {version!r} does not match topic major '
            f'{topic.major!r}'
        )
    manufacturer = data['manufacturer']
    serial_number = data['serialNumber']
    if (manufacturer, serial_number) != (topic.manufacturer, topic.serial_number):
        raise Vda5050ProtocolError(
            'VDA 5050 topic identity does not match the payload identity: '
            f'topic=({topic.manufacturer!r}, {topic.serial_number!r}) '
            f'payload=({manufacturer!r}, {serial_number!r})'
        )


def _validate_actions(actions: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(actions, list):
        raise Vda5050ProtocolError(f'{label} requires an actions list')
    validated: list[dict[str, Any]] = []
    for index, action in enumerate(actions):
        if not isinstance(action, dict):
            raise Vda5050ProtocolError(f'{label} action #{index} must be an object')
        _require_text(action, 'actionId', f'{label} action #{index}')
        _require_text(action, 'actionType', f'{label} action #{index}')
        if action.get('blockingType') not in BLOCKING_TYPES:
            raise Vda5050ProtocolError(
                f'{label} action #{index} blockingType must be one of '
                f'{sorted(BLOCKING_TYPES)}'
            )
        parameters = action.get('actionParameters')
        if parameters is not None:
            if not isinstance(parameters, list):
                raise Vda5050ProtocolError(
                    f'{label} action #{index} actionParameters must be a list'
                )
            for param in parameters:
                if (not isinstance(param, dict) or 'key' not in param
                        or 'value' not in param):
                    raise Vda5050ProtocolError(
                        f'{label} action #{index} actionParameter needs key and value'
                    )
        validated.append(deepcopy(action))
    return validated


def _validate_nodes(nodes: Any) -> list[dict[str, Any]]:
    if not isinstance(nodes, list) or not nodes:
        raise Vda5050ProtocolError('VDA 5050 order requires a non-empty nodes list')
    validated: list[dict[str, Any]] = []
    for index, node in enumerate(nodes):
        label = f'order node #{index}'
        if not isinstance(node, dict):
            raise Vda5050ProtocolError(f'{label} must be an object')
        _require_text(node, 'nodeId', label)
        _require_int(node, 'sequenceId', label)
        released = node.get('released', True)
        if not isinstance(released, bool):
            raise Vda5050ProtocolError(f'{label} released must be a boolean')
        position = node.get('nodePosition')
        if position is not None:
            if not isinstance(position, dict):
                raise Vda5050ProtocolError(f'{label} nodePosition must be an object')
            for axis in ('x', 'y'):
                if not _is_number(position.get(axis)):
                    raise Vda5050ProtocolError(
                        f'{label} nodePosition.{axis} must be a finite number'
                    )
            if 'theta' in position and not _is_number(position['theta']):
                raise Vda5050ProtocolError(
                    f'{label} nodePosition.theta must be a finite number'
                )
            if 'mapId' in position and (not isinstance(position['mapId'], str)
                                        or not position['mapId']):
                raise Vda5050ProtocolError(
                    f'{label} nodePosition.mapId must be a non-empty string'
                )
            deviation = position.get('allowedDeviationXY')
            if deviation is not None and (not _is_number(deviation) or deviation < 0):
                raise Vda5050ProtocolError(
                    f'{label} nodePosition.allowedDeviationXY must be >= 0'
                )
        if 'actions' in node:
            _validate_actions(node['actions'], label)
        validated.append(deepcopy(node))
    return validated


def _validate_edges(edges: Any) -> list[dict[str, Any]]:
    if not isinstance(edges, list):
        raise Vda5050ProtocolError('VDA 5050 order requires an edges list')
    validated: list[dict[str, Any]] = []
    for index, edge in enumerate(edges):
        label = f'order edge #{index}'
        if not isinstance(edge, dict):
            raise Vda5050ProtocolError(f'{label} must be an object')
        _require_text(edge, 'edgeId', label)
        _require_int(edge, 'sequenceId', label)
        _require_text(edge, 'startNodeId', label)
        _require_text(edge, 'endNodeId', label)
        released = edge.get('released', True)
        if not isinstance(released, bool):
            raise Vda5050ProtocolError(f'{label} released must be a boolean')
        if 'actions' in edge:
            _validate_actions(edge['actions'], label)
        validated.append(deepcopy(edge))
    return validated


def _validate_chain(nodes: Sequence[dict[str, Any]],
                    edges: Sequence[dict[str, Any]]) -> None:
    """Enforce the VDA 5050 node/edge sequence chain (continuity + interleave)."""
    items: list[tuple[int, str, Any]] = [
        (node['sequenceId'], 'node', node) for node in nodes
    ] + [(edge['sequenceId'], 'edge', edge) for edge in edges]
    sequence_ids = [item[0] for item in items]
    if len(set(sequence_ids)) != len(sequence_ids):
        raise Vda5050ProtocolError(
            'VDA 5050 order sequenceId values must be unique across nodes and edges'
        )
    ordered = sorted(items, key=lambda item: item[0])
    base = ordered[0][0]
    for offset, (sequence_id, kind, _item) in enumerate(ordered):
        if sequence_id != base + offset:
            raise Vda5050ProtocolError(
                'VDA 5050 order sequenceId chain has a gap: expected '
                f'{base + offset} but found {sequence_id}'
            )
        expected_kind = 'node' if offset % 2 == 0 else 'edge'
        if kind != expected_kind:
            raise Vda5050ProtocolError(
                f'VDA 5050 order sequenceId {sequence_id} must be a {expected_kind}, '
                f'found a {kind} (nodes and edges must alternate)'
            )
    if ordered[0][1] != 'node':
        raise Vda5050ProtocolError('VDA 5050 order must start with a node')
    for index in range(1, len(ordered) - 1, 2):
        edge = ordered[index][2]
        start_node = ordered[index - 1][2]
        end_node = ordered[index + 1][2]
        if edge['startNodeId'] != start_node['nodeId']:
            raise Vda5050ProtocolError(
                f'VDA 5050 edge {edge["edgeId"]!r} startNodeId '
                f'{edge["startNodeId"]!r} does not match preceding node '
                f'{start_node["nodeId"]!r}'
            )
        if edge['endNodeId'] != end_node['nodeId']:
            raise Vda5050ProtocolError(
                f'VDA 5050 edge {edge["edgeId"]!r} endNodeId '
                f'{edge["endNodeId"]!r} does not match following node '
                f'{end_node["nodeId"]!r}'
            )


def validate_order(data: Mapping[str, Any]) -> None:
    """Validate an ``order`` payload including node/edge continuity."""
    order_id = _require_text(data, 'orderId', 'VDA 5050 order')
    if not order_id.strip():
        raise Vda5050ProtocolError('VDA 5050 order requires a non-empty orderId')
    _require_int(data, 'orderUpdateId', 'VDA 5050 order')
    nodes = _validate_nodes(data.get('nodes'))
    edges = _validate_edges(data.get('edges'))
    _validate_chain(nodes, edges)
    zone_set = data.get('zoneSet')
    if zone_set is not None:
        if (not isinstance(zone_set, dict) or 'zoneSetId' not in zone_set
                or not isinstance(zone_set.get('zones'), list)):
            raise Vda5050ProtocolError(
                'VDA 5050 zoneSet requires zoneSetId and a zones list'
            )
    behavior = data.get('releaseLossBehavior')
    if behavior is not None and behavior not in {'stop', 'continue', 'evacuate'}:
        raise Vda5050ProtocolError(
            "VDA 5050 releaseLossBehavior must be 'stop', 'continue' or 'evacuate'"
        )


def validate_instant_actions(data: Mapping[str, Any]) -> None:
    """Validate an ``instantActions`` payload."""
    actions = _validate_actions(data.get('actions'), 'VDA 5050 instantActions')
    if not actions:
        raise Vda5050ProtocolError('VDA 5050 instantActions requires at least one action')
    if 'orderId' in data:
        _require_text(data, 'orderId', 'VDA 5050 instantActions')
    if 'orderUpdateId' in data:
        _require_int(data, 'orderUpdateId', 'VDA 5050 instantActions')


def validate_state(data: Mapping[str, Any]) -> None:
    """Validate an observed ``state`` payload (read-only telemetry)."""
    order_id = data.get('orderId')
    if not isinstance(order_id, str):
        raise Vda5050ProtocolError('VDA 5050 state requires a string orderId')
    _require_int(data, 'orderUpdateId', 'VDA 5050 state')
    for key in ('nodeStates', 'edgeStates', 'actionStates', 'errors', 'informations'):
        if key in data and not isinstance(data[key], list):
            raise Vda5050ProtocolError(f'VDA 5050 state {key} must be a list')
    for index, action in enumerate(data.get('actionStates') or []):
        if not isinstance(action, dict):
            raise Vda5050ProtocolError(f'VDA 5050 state actionState #{index} must be an object')
        status = action.get('actionStatus')
        if status is not None and status not in ACTION_STATUSES:
            raise Vda5050ProtocolError(
                f'VDA 5050 state actionStatus {status!r} must be one of '
                f'{sorted(ACTION_STATUSES)}'
            )
    for key in ('driving', 'paused'):
        if key in data and not isinstance(data[key], bool):
            raise Vda5050ProtocolError(f'VDA 5050 state {key} must be a boolean')
    if 'lastNodeId' in data and not isinstance(data['lastNodeId'], str):
        raise Vda5050ProtocolError('VDA 5050 state lastNodeId must be a string')
    if 'lastNodeSequenceId' in data and type(data['lastNodeSequenceId']) is not int:
        raise Vda5050ProtocolError(
            'VDA 5050 state lastNodeSequenceId must be an integer'
        )
    position = data.get('agvPosition')
    if position is not None:
        if not isinstance(position, dict):
            raise Vda5050ProtocolError('VDA 5050 state agvPosition must be an object')
        for axis in ('x', 'y', 'theta'):
            if not _is_number(position.get(axis)):
                raise Vda5050ProtocolError(
                    f'VDA 5050 state agvPosition.{axis} must be a finite number'
                )
        if 'positionInitialized' in position and not isinstance(
                position['positionInitialized'], bool):
            raise Vda5050ProtocolError(
                'VDA 5050 state agvPosition.positionInitialized must be a boolean'
            )
    battery = data.get('batteryState')
    if battery is not None:
        if not isinstance(battery, dict):
            raise Vda5050ProtocolError('VDA 5050 state batteryState must be an object')
        charge = battery.get('batteryCharge')
        if charge is not None and (not _is_number(charge) or not 0 <= charge <= 100):
            raise Vda5050ProtocolError(
                'VDA 5050 state batteryCharge must be a number in [0, 100]'
            )
    safety = data.get('safetyState')
    if safety is not None:
        if not isinstance(safety, dict):
            raise Vda5050ProtocolError('VDA 5050 state safetyState must be an object')
        estop = safety.get('eStop')
        if estop is not None and estop not in {'AUTOACK', 'MANUAL', 'REMOTE', 'NONE'}:
            raise Vda5050ProtocolError(
                f'VDA 5050 state safetyState.eStop {estop!r} is not a known value'
            )
        if 'fieldViolation' in safety and not isinstance(safety['fieldViolation'], bool):
            raise Vda5050ProtocolError(
                'VDA 5050 state safetyState.fieldViolation must be a boolean'
            )


def validate_factsheet(data: Mapping[str, Any]) -> None:
    """Validate an observed ``factsheet`` payload."""
    sections = [key for key in data if key not in HEADER_FIELDS]
    if not sections:
        raise Vda5050ProtocolError('VDA 5050 factsheet requires at least one section')
    for key in sections:
        if not isinstance(data[key], dict):
            raise Vda5050ProtocolError(
                f'VDA 5050 factsheet section {key!r} must be an object'
            )


def validate_connection(data: Mapping[str, Any]) -> None:
    """Validate an observed ``connection`` payload."""
    if data.get('connectionState') not in CONNECTION_STATES:
        raise Vda5050ProtocolError(
            f'VDA 5050 connectionState must be one of {sorted(CONNECTION_STATES)}'
        )


@runtime_checkable
class MqttPublishTransport(Protocol):
    """Minimal paho-mqtt compatible publish hook."""

    def publish(self, topic: str, payload: bytes, *, qos: int, retain: bool) -> Any:
        """Publish ``payload`` on ``topic``."""
        ...


@dataclass(frozen=True)
class Vda5050AuditRecord:
    """One append-only audit entry for a publish or a denied publish."""

    sequence: int
    outcome: str
    channel: str
    topic: str
    manufacturer: str
    serial_number: str
    dry_run: bool
    retain: bool
    header_id: int | None = None
    timestamp: str | None = None
    version: str | None = None
    order_id: str | None = None
    order_update_id: int | None = None
    payload_sha256: str | None = None
    detail: str = ''
    validation_tier: str = VALIDATION_TIER

    def as_record(self) -> dict[str, Any]:
        """Return a JSON-safe dictionary form of the record."""
        return {
            'sequence': self.sequence,
            'outcome': self.outcome,
            'channel': self.channel,
            'topic': self.topic,
            'manufacturer': self.manufacturer,
            'serial_number': self.serial_number,
            'dry_run': self.dry_run,
            'retain': self.retain,
            'header_id': self.header_id,
            'timestamp': self.timestamp,
            'version': self.version,
            'order_id': self.order_id,
            'order_update_id': self.order_update_id,
            'payload_sha256': self.payload_sha256,
            'detail': self.detail,
            'validation_tier': self.validation_tier,
        }


@dataclass(frozen=True)
class _PreparedCommand:
    """A fully validated command that has not been sent anywhere yet."""

    topic: Vda5050Topic
    payload: dict[str, Any]
    wire: bytes
    payload_sha256: str
    header_id: int
    timestamp: str
    version: str
    order_id: str | None
    order_update_id: int | None
    retain: bool


class LoopbackMqttTransport:
    """In-process publish sink used for deterministic loopback protocol tests."""

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self._fail_with = fail_with
        self._published: list[tuple[str, bytes, int, bool]] = []

    @property
    def published(self) -> tuple[tuple[str, bytes, int, bool], ...]:
        """Immutable view of ``(topic, payload, qos, retain)`` tuples."""
        return tuple(self._published)

    def publish(self, topic: str, payload: bytes, *, qos: int = 0,
                retain: bool = False) -> Any:
        """Record one publish instead of opening a broker connection."""
        if self._fail_with is not None:
            raise self._fail_with
        self._published.append((topic, bytes(payload), int(qos), bool(retain)))
        return {'rc': 0, 'mid': len(self._published)}


class Vda5050MqttAdapter:
    """Strict VDA 5050 v3.0.1 command/telemetry adapter with an actuation lock."""

    def __init__(self, *, manufacturer: str, serial_number: str,
                 actuation_enabled: bool = False,
                 transport: Any = None,
                 validation_tier: str = VALIDATION_TIER) -> None:
        identity = Vda5050Topic.build(manufacturer, serial_number, CHANNEL_ORDER)
        if not isinstance(actuation_enabled, bool):
            raise ValueError('actuation_enabled must be a boolean')
        if actuation_enabled and transport is None:
            raise ValueError(
                'actuation_enabled=True requires a publish transport; '
                'refusing to grant actuation without a concrete sink'
            )
        if transport is not None and not callable(transport) and not hasattr(
                transport, 'publish'):
            raise ValueError(
                'transport must be a paho-mqtt like object with publish() or a '
                f'callable, got {type(transport).__name__}'
            )
        if not isinstance(validation_tier, str) or not validation_tier:
            raise ValueError('validation_tier must be a non-empty string')
        self._manufacturer = identity.manufacturer
        self._serial_number = identity.serial_number
        self._actuation_enabled = actuation_enabled
        self._transport = transport
        self._validation_tier = validation_tier
        self._audit: list[Vda5050AuditRecord] = []
        self._observations: list[dict[str, Any]] = []
        self._sequence = 0
        self._lock = RLock()

    @property
    def manufacturer(self) -> str:
        """Configured VDA 5050 manufacturer identity."""
        return self._manufacturer

    @property
    def serial_number(self) -> str:
        """Configured VDA 5050 serialNumber identity."""
        return self._serial_number

    @property
    def actuation_enabled(self) -> bool:
        """Whether live publishing was explicitly granted at construction."""
        return self._actuation_enabled

    @property
    def validation_tier(self) -> str:
        """Honesty boundary carried by every record this adapter writes."""
        return self._validation_tier

    @property
    def audit_log(self) -> tuple[Vda5050AuditRecord, ...]:
        """Append-only, immutable audit trail in write order."""
        with self._lock:
            return tuple(self._audit)

    @property
    def observations(self) -> tuple[dict[str, Any], ...]:
        """Read-only telemetry observations ingested so far."""
        with self._lock:
            return tuple(deepcopy(row) for row in self._observations)

    def topic(self, channel: str, *, major: str = 'v3') -> Vda5050Topic:
        """Build a topic for this robot identity."""
        return Vda5050Topic.build(self._manufacturer, self._serial_number, channel,
                                  major=major)

    def format_topic(self, channel: str, *, major: str = 'v3') -> str:
        """Return the full topic string for this robot identity."""
        return self.topic(channel, major=major).topic

    def _record(self, *, outcome: str, prepared: _PreparedCommand | None,
                topic: Vda5050Topic, dry_run: bool, retain: bool,
                detail: str = '') -> Vda5050AuditRecord:
        with self._lock:
            self._sequence += 1
            record = Vda5050AuditRecord(
                sequence=self._sequence,
                outcome=outcome,
                channel=topic.channel,
                topic=topic.topic,
                manufacturer=topic.manufacturer,
                serial_number=topic.serial_number,
                dry_run=dry_run,
                retain=retain,
                header_id=prepared.header_id if prepared else None,
                timestamp=prepared.timestamp if prepared else None,
                version=prepared.version if prepared else None,
                order_id=prepared.order_id if prepared else None,
                order_update_id=prepared.order_update_id if prepared else None,
                payload_sha256=prepared.payload_sha256 if prepared else None,
                detail=detail,
                validation_tier=self._validation_tier,
            )
            self._audit.append(record)
            return record

    def _prepare(self, topic: Any, payload: Any, *, expect_channel: str,
                 retain: bool) -> _PreparedCommand:
        """Validate topic, retention policy and payload in a fixed order."""
        if not isinstance(retain, bool):
            raise Vda5050ProtocolError('retain must be a boolean')
        parsed = Vda5050Topic.parse(topic)
        if parsed.channel != expect_channel:
            raise Vda5050ProtocolError(
                f'expected a VDA 5050 {expect_channel!r} topic, got {parsed.channel!r}'
            )
        if parsed.channel in COMMAND_CHANNELS and retain:
            raise Vda5050ProtocolError(RETENTION_DENIAL)
        if (parsed.manufacturer, parsed.serial_number) != (
                self._manufacturer, self._serial_number):
            raise Vda5050ProtocolError(
                'VDA 5050 topic identity does not match this adapter: '
                f'topic=({parsed.manufacturer!r}, {parsed.serial_number!r}) '
                f'adapter=({self._manufacturer!r}, {self._serial_number!r})'
            )
        data = _decode_json(payload)
        validate_header(data, parsed)
        if parsed.channel == CHANNEL_ORDER:
            validate_order(data)
            order_id = data['orderId']
            order_update_id = data['orderUpdateId']
        elif parsed.channel == CHANNEL_INSTANT_ACTIONS:
            validate_instant_actions(data)
            order_id = data.get('orderId')
            order_update_id = data.get('orderUpdateId')
        else:  # pragma: no cover - expect_channel guards this
            raise Vda5050ProtocolError(
                f'{parsed.channel!r} is not a VDA 5050 command channel'
            )
        wire = _encode_json(data)
        return _PreparedCommand(
            topic=parsed,
            payload=data,
            wire=wire,
            payload_sha256=_sha256(wire),
            header_id=data['headerId'],
            timestamp=data['timestamp'],
            version=data['version'],
            order_id=order_id,
            order_update_id=order_update_id,
            retain=retain,
        )

    def _sent_through_transport(self, prepared: _PreparedCommand) -> Any:
        """Hand validated wire bytes to the injected transport."""
        transport = self._transport
        try:
            if transport is None:
                raise Vda5050TransportError('no publish transport configured')
            if hasattr(transport, 'publish'):
                return transport.publish(prepared.topic.topic, prepared.wire,
                                         qos=COMMAND_QOS, retain=prepared.retain)
            return transport(prepared.topic.topic, prepared.wire,
                             qos=COMMAND_QOS, retain=prepared.retain)
        except Vda5050TransportError:
            raise
        except Exception as exc:
            raise Vda5050TransportError(
                f'VDA 5050 {prepared.topic.channel} publish failed: {exc}'
            ) from exc

    def _receipt(self, prepared: _PreparedCommand, record: Vda5050AuditRecord,
                 *, sent: bool) -> dict[str, Any]:
        return {
            'channel': prepared.topic.channel,
            'topic': prepared.topic.topic,
            'manufacturer': prepared.topic.manufacturer,
            'serial_number': prepared.topic.serial_number,
            'header_id': prepared.header_id,
            'timestamp': prepared.timestamp,
            'version': prepared.version,
            'order_id': prepared.order_id,
            'order_update_id': prepared.order_update_id,
            'retain': prepared.retain,
            'qos': COMMAND_QOS,
            'dry_run': record.dry_run,
            'sent': sent,
            'payload_sha256': prepared.payload_sha256,
            'validation_tier': self._validation_tier,
            'audit_sequence': record.sequence,
        }

    def _publish(self, prepared: _PreparedCommand, *, dry_run: bool) -> dict[str, Any]:
        if not isinstance(dry_run, bool):
            raise Vda5050ProtocolError('dry_run must be a boolean')
        if dry_run:
            record = self._record(outcome='DRY_RUN', prepared=prepared,
                                  topic=prepared.topic, dry_run=True,
                                  retain=prepared.retain,
                                  detail='validated in loopback; nothing was sent')
            return self._receipt(prepared, record, sent=False)
        if not self._actuation_enabled:
            record = self._record(
                outcome='DENIED_ACTUATION_DISABLED', prepared=prepared,
                topic=prepared.topic, dry_run=False, retain=prepared.retain,
                detail='actuation_enabled=False; live command refused',
            )
            raise ActuationDisabledError(
                'live VDA 5050 publish requires actuation_enabled=True; '
                f'{prepared.topic.channel} on {prepared.topic.topic} refused '
                f'({self._validation_tier}, audit #{record.sequence})'
            )
        self._sent_through_transport(prepared)
        record = self._record(outcome='SENT', prepared=prepared,
                              topic=prepared.topic, dry_run=False,
                              retain=prepared.retain, detail='published once')
        return self._receipt(prepared, record, sent=True)

    def publish_order(self, topic: str, payload: Any, *, retain: bool = False,
                      dry_run: bool = True) -> dict[str, Any]:
        """Validate (and, if granted, publish) one ``order`` message."""
        prepared = self._prepare(topic, payload, expect_channel=CHANNEL_ORDER,
                                 retain=retain)
        return self._publish(prepared, dry_run=dry_run)

    def publish_instant_action(self, topic: str, payload: Any, *,
                               retain: bool = False,
                               dry_run: bool = True) -> dict[str, Any]:
        """Validate (and, if granted, publish) one ``instantActions`` message."""
        prepared = self._prepare(topic, payload,
                                 expect_channel=CHANNEL_INSTANT_ACTIONS,
                                 retain=retain)
        return self._publish(prepared, dry_run=dry_run)

    def _ingest(self, topic: Any, raw_json: Any, *, channel: str,
                validate: Callable[[Mapping[str, Any]], None]) -> dict[str, Any]:
        parsed = Vda5050Topic.parse(topic)
        if parsed.channel != channel:
            raise Vda5050ProtocolError(
                f'expected a VDA 5050 {channel!r} topic, got {parsed.channel!r}'
            )
        data = _decode_json(raw_json)
        validate_header(data, parsed)
        validate(data)
        record = {
            'channel': parsed.channel,
            'topic': parsed.topic,
            'manufacturer': parsed.manufacturer,
            'serial_number': parsed.serial_number,
            'validation_tier': self._validation_tier,
            'payload': data,
        }
        with self._lock:
            self._observations.append(deepcopy(record))
            if len(self._observations) > 1024:
                del self._observations[: len(self._observations) - 1024]
        return deepcopy(data)

    def ingest_state(self, topic: str, raw_json: Any) -> dict[str, Any]:
        """Validate and record an observed ``state`` message (read-only)."""
        return self._ingest(topic, raw_json, channel=CHANNEL_STATE,
                            validate=validate_state)

    def ingest_factsheet(self, topic: str, raw_json: Any) -> dict[str, Any]:
        """Validate and record an observed ``factsheet`` message (read-only)."""
        return self._ingest(topic, raw_json, channel=CHANNEL_FACTSHEET,
                            validate=validate_factsheet)

    def ingest_connection(self, topic: str, raw_json: Any) -> dict[str, Any]:
        """Validate and record an observed ``connection`` message (read-only)."""
        return self._ingest(topic, raw_json, channel=CHANNEL_CONNECTION,
                            validate=validate_connection)


__all__ = (
    'ACTION_STATUSES',
    'BLOCKING_TYPES',
    'CHANNELS',
    'CHANNEL_CONNECTION',
    'CHANNEL_FACTSHEET',
    'CHANNEL_INSTANT_ACTIONS',
    'CHANNEL_ORDER',
    'CHANNEL_STATE',
    'COMMAND_CHANNELS',
    'COMMAND_QOS',
    'CONNECTION_STATES',
    'HEADER_FIELDS',
    'RETENTION_DENIAL',
    'SUPPORTED_VERSIONS',
    'TOPIC_MAJORS',
    'TOPIC_ROOT',
    'VALIDATION_TIER',
    'VDA5050_VERSION',
    'ActuationDisabledError',
    'LoopbackMqttTransport',
    'MqttPublishTransport',
    'Vda5050AuditRecord',
    'Vda5050MqttAdapter',
    'Vda5050ProtocolError',
    'Vda5050Topic',
    'Vda5050TransportError',
    'validate_connection',
    'validate_factsheet',
    'validate_header',
    'validate_instant_actions',
    'validate_order',
    'validate_rfc3339_utc',
    'validate_state',
)
