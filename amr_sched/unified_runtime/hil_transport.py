"""Loopback HIL transport, kinematic worker, and passive site protocol adapters."""
from __future__ import annotations

from contextlib import ExitStack, suppress
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from math import atan2, cos, dist, isclose, isfinite, pi, sin
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import select
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic, monotonic_ns
from typing import Protocol

from jsonschema.exceptions import ValidationError

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.headway_cbf import MetricShield, ShieldConfig

from .durable_journal import DurableWalJournal, canonical_json
from .mes_wms_adapter import MesWmsStore
from .physical_closed_loop import (
    POSE_STATES, VALIDATION_TIER, WIRE_SCHEMAS, CalibratedSE2Transform, PhysicalRobotBridge,
    Pose, _normalize_ack, decode_wire, encode_wire,
)

ROOT = Path(__file__).resolve().parents[2]
GRAPH = ROOT / 'scenes/benchmarks/v1/railway03/ros2_vda5050_nav_graph.json'
DRILLS = ('nominal', 'comms_timeout', 'pose_drift', 'bridge_crash_restart')
_MAX_LINE = 256 * 1024
_IO_TIMEOUT = 8.0
_DT_NS = 200_000_000
_NS = 1_000_000_000
_DT = _DT_NS / _NS
_FRESHNESS = 2.0
_ROBOT = 'SCOUT-TWIN-01'
_START = 'mainline_pad_entry'
_PICKUP = 'dock_mainline'
_DROPOFF = 'dock_bogie_sub_line'
_DOCK_YAWS = {_PICKUP: -pi / 2, _DROPOFF: pi / 2}
_FRAME_ID = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:/[A-Za-z][A-Za-z0-9_]*)*')
_RFC3339 = re.compile(
    r'[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?'
    r'(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])'
)
_FROM_BRIDGE = frozenset({'vda_order', 'nav2_goal', 'tick', 'snapshot_request', 'delivery_receipt'})
_FROM_WORKER = frozenset({'ack', 'vda_state', 'nav2_feedback', 'snapshot'})


class HilTransportAdapter(Protocol):
    """Receiver contract used by the durable bridge outbox."""

    deduplicates_message_ids: bool

    def send(self, command: dict) -> dict: ...

    def close(self) -> None: ...


def _utc_timestamp():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _check_timestamp(value):
    if not isinstance(value, str) or not _RFC3339.fullmatch(value):
        raise ValueError('Expected an RFC 3339 timestamp with an explicit offset')
    datetime.fromisoformat(value[:-1] + '+00:00' if value[-1] in 'Zz' else value)


def _stamp(ns):
    sec, nanosec = divmod(ns, _NS)
    return dict(sec=sec, nanosec=nanosec)


def _check_stamp(stamp):
    if (not isinstance(stamp, dict) or stamp.keys() != {'sec', 'nanosec'}
            or type(stamp['sec']) is not int or not 0 <= stamp['sec'] < 2**31
            or type(stamp['nanosec']) is not int or not 0 <= stamp['nanosec'] < _NS):
        raise ValueError('Invalid ROS header.stamp seconds or nanoseconds')


def _check_ros_pose(pose, frame_id=None):
    header = pose['header']
    _check_stamp(header['stamp'])
    frame = header['frame_id']
    if not _FRAME_ID.fullmatch(frame) or (frame_id is not None and frame != frame_id):
        raise ValueError('Invalid ROS frame_id or unexpected frame')
    q = pose['pose']['orientation']
    if not isclose(sum(v * v for v in q.values()), 1., abs_tol=1e-6):
        raise ValueError('ROS orientation must be a unit quaternion')


def _wire_details(kind, payload):
    if kind.startswith('vda_'):
        _check_timestamp(payload['timestamp'])
    elif kind == 'nav2_goal':
        frame = payload['poses'][0]['header']['frame_id']
        for pose in payload['poses']:
            _check_ros_pose(pose, frame)
    else:
        _check_ros_pose(payload['current_pose'])
        _check_stamp(payload['navigation_time'])
        _check_stamp(payload['estimated_time_remaining'])


def _encode_payload(kind, payload):
    wire = encode_wire(kind, payload)
    _wire_details(kind, payload)
    return wire


def _decode_payload(kind, wire):
    payload = decode_wire(kind, wire)
    _wire_details(kind, payload)
    return payload


def _loads(wire):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate wire object key')
        return obj

    return json.loads(wire.decode('utf-8'), object_pairs_hook=unique)


def _validate_frame(frame, kinds):
    if not isinstance(frame, dict) or frame.keys() != {'kind', 'message_id', 'payload'}:
        raise ValueError('Invalid HIL frame envelope')
    kind, mid, body = frame['kind'], frame['message_id'], frame['payload']
    if not isinstance(kind, str) or kind not in kinds or not isinstance(body, dict):
        raise ValueError('Unexpected HIL frame type or direction')
    if not isinstance(mid, str) or not mid or len(mid) > 160:
        raise ValueError('Invalid HIL message_id')
    if kind in WIRE_SCHEMAS:
        _encode_payload(kind, body)
    elif kind == 'ack':
        if (body.keys() != {'message_id', 'accepted', 'timestamp', 'validation_tier', 'actuation_enabled'}
                or body['actuation_enabled'] is not False or body['validation_tier'] != VALIDATION_TIER):
            raise ValueError('Invalid bridge ACK envelope')
        _normalize_ack(body, mid)
        _check_timestamp(body['timestamp'])
    elif kind in {'tick', 'snapshot_request'}:
        if (body.keys() != {'stamp_ns'} or type(body['stamp_ns']) is not int
                or not 0 <= body['stamp_ns'] < 2**31 * _NS):
            raise ValueError('Invalid simulation clock stamp')
    elif kind == 'snapshot':
        if (body.keys() != {'active_message_id', 'motion', 'feedback', 'pid', 'shield'}
                or (body['active_message_id'] is not None and not isinstance(body['active_message_id'], str))
                or body['motion'] not in POSE_STATES or type(body['pid']) is not int or body['pid'] <= 0
                or body['shield'] not in {'native_metric_shield', 'python_swept_footprint'}):
            raise ValueError('Invalid worker snapshot')
        _encode_payload('nav2_feedback', body['feedback'])
    elif body != {'wms_status': 'RECEIVED'}:
        raise ValueError('Invalid delivery receipt')


class _JsonLineSocket:
    def __init__(self, sock):
        self.sock = sock
        self.buffer = bytearray()
        self.sock.settimeout(_IO_TIMEOUT)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def read(self, timeout=_IO_TIMEOUT):
        deadline = monotonic() + timeout
        while (end := self.buffer.find(b'\n')) == -1:
            if len(self.buffer) >= _MAX_LINE:
                raise ValueError('HIL frame exceeds size limit')
            if not select.select([self.sock], [], [], max(0., deadline - monotonic()))[0]:
                raise TimeoutError('HIL receive timed out')
            chunk = self.sock.recv(min(65536, _MAX_LINE - len(self.buffer)))
            if not chunk:
                if self.buffer:
                    raise ConnectionError('Truncated HIL frame')
                raise EOFError('HIL peer closed')
            self.buffer.extend(chunk)
        line = bytes(self.buffer[:end + 1])
        del self.buffer[:end + 1]
        return line

    def write(self, line):
        if len(line) > _MAX_LINE:
            raise ValueError('HIL frame exceeds size limit')
        self.sock.sendall(line)

    def close(self):
        with suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()


def _line(data):
    return canonical_json(data).encode('utf-8') + b'\n'


class LocalSocketHilBroker:
    """Relay one bridge and one worker over an ephemeral loopback-only listener.

    A peer disconnect ends the session. A bridge object can restart while its
    transport stays connected. Dispatch ACKs come from the worker, via the relay.
    """

    def __init__(self):
        self._closed = Event()
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._peers = {}
        self._error = None
        try:
            self._listener.bind(('127.0.0.1', 0))
            self._listener.listen(2)
            self._listener.settimeout(.1)
            self.address = self._listener.getsockname()
            self._thread = Thread(target=self._relay, name=f'HIL-broker-{self.address[1]}')
            self._thread.start()
        except BaseException:
            self._listener.close()
            raise

    def _relay(self):
        roles = {}
        try:
            while len(self._peers) < 2 and not self._closed.is_set():
                try:
                    sock, _ = self._listener.accept()
                except TimeoutError:
                    continue
                peer = _JsonLineSocket(sock)
                self._peers[sock] = peer
                if self._closed.is_set():
                    return
                role = _loads(peer.read())
                if role not in ('bridge', 'worker') or any(r == role for p, r in roles.items() if p != sock):
                    raise ValueError('Duplicate or unknown HIL peer role')
                roles[sock] = role
            while not self._closed.is_set():
                ready = [sock for sock, peer in self._peers.items() if b'\n' in peer.buffer]
                if not ready:
                    ready = select.select(list(self._peers), [], [], .1)[0]
                for sock in ready:
                    line = self._peers[sock].read()
                    _validate_frame(_loads(line), _FROM_BRIDGE if roles[sock] == 'bridge' else _FROM_WORKER)
                    other = next(peer for key, peer in self._peers.items() if key != sock)
                    other.write(line)
        except EOFError:
            pass
        except (OSError, ValueError, TypeError, ValidationError) as exc:
            if not self._closed.is_set():
                self._error = exc
        finally:
            for peer in self._peers.values():
                peer.close()
            self._listener.close()

    def close(self):
        self._closed.set()
        self._listener.close()
        for peer in self._peers.copy().values():
            peer.close()
        self._thread.join()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        self.close()
        if exc_type is None and self._error is not None:
            raise ConnectionError('HIL broker rejected a frame') from self._error


class SocketHilTransport:
    deduplicates_message_ids = True

    def __init__(self, address, *, role='bridge'):
        if role not in ('bridge', 'worker') or address[0] != '127.0.0.1':
            raise ValueError('Expected a bridge or worker role and an IPv4 loopback address')
        self._outbound, self._inbound = ((_FROM_BRIDGE, _FROM_WORKER) if role == 'bridge'
                                          else (_FROM_WORKER, _FROM_BRIDGE))
        sock = socket.create_connection(address, timeout=_IO_TIMEOUT)
        try:
            self._channel = _JsonLineSocket(sock)
            self._channel.write(_line(role))
        except BaseException:
            sock.close()
            raise

    def send_frame(self, kind, message_id, payload):
        frame = dict(kind=kind, message_id=message_id, payload=payload)
        _validate_frame(frame, self._outbound)
        self._channel.write(_line(frame))

    def receive(self, *, timeout=_IO_TIMEOUT):
        frame = _loads(self._channel.read(timeout))
        _validate_frame(frame, self._inbound)
        return frame

    def send(self, command):
        mid = command['message_id']
        if command['validation_tier'] != VALIDATION_TIER or command['actuation_enabled'] is not False:
            raise ValueError('Socket command must carry the HIL scope')
        # Validate the complete pair before either frame is written.
        _encode_payload('vda_order', command['vda5050'])
        _encode_payload('nav2_goal', command['nav2'])
        self.send_frame('vda_order', mid, command['vda5050'])
        self.send_frame('nav2_goal', mid, command['nav2'])
        frame = self.receive()
        if frame['kind'] != 'ack' or frame['message_id'] != mid:
            raise ValueError('Expected a receiver ACK for the dispatched message_id')
        return frame['payload']

    def close(self):
        self._channel.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class MqttVda5050Transport:
    """Passive VDA 5050 v2 observation and pure order serialization for site staging."""

    deduplicates_message_ids = False
    SUPPORTED_VDA_VERSIONS = frozenset({'2.0.0', '2.1.0', '3.0.0', '3.0.1'})
    _CHANNELS = frozenset({'order', 'instantActions', 'state', 'connection', 'factsheet', 'visualization'})
    _HEADER = {'headerId', 'timestamp', 'version', 'manufacturer', 'serialNumber'}

    def __init__(self, manufacturer, serial_number):
        self.manufacturer = manufacturer
        self.serial_number = serial_number
        self.format_topic(manufacturer, serial_number, 'order')
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:
            raise RuntimeError('paho-mqtt is required for live MQTT transport') from exc
        self._client = (mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
                        if hasattr(mqtt, 'CallbackAPIVersion') else mqtt.Client())
        self._received = Queue(maxsize=256)
        self._overflow = Event()
        self._started = False
        self._last_header = {}
        self._last_order = None
        self._receive_lock = Lock()
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    @staticmethod
    def format_topic(manufacturer, serial_number, channel, *, major='v2'):
        for level in (manufacturer, serial_number):
            if (not isinstance(level, str) or not level or any(c in level for c in '/+#')
                    or any(c.isspace() or not c.isprintable() for c in level)):
                raise ValueError('Expected concrete VDA manufacturer and serialNumber topic levels')
        if channel not in MqttVda5050Transport._CHANNELS:
            raise ValueError('Unknown VDA 5050 topic channel')
        if major not in {'v2', 'v3'}:
            raise ValueError('Unsupported VDA topic major')
        return f'uagv/{major}/{manufacturer}/{serial_number}/{channel}'

    @classmethod
    def decode_message(cls, topic, wire):
        parts = topic.split('/')
        if len(parts) != 5 or parts[0] != 'uagv' or parts[1] not in {'v2', 'v3'} or cls.format_topic(*parts[2:], major=parts[1]) != topic:
            raise ValueError('Expected a VDA 5050 v2 or v3 topic')
        major = parts[1]
        manufacturer, serial_number, channel = parts[2:]
        if channel in {'order', 'state'}:
            data = _decode_payload(f'vda_{channel}', wire)
        else:
            data = _loads(wire.encode('utf-8') if isinstance(wire, str) else wire)
            canonical_json(data)
            if (not isinstance(data, dict) or not cls._HEADER <= data.keys()
                    or type(data['headerId']) is not int or not 0 <= data['headerId'] < 2**32
                    or data['version'] not in cls.SUPPORTED_VDA_VERSIONS
                    or data['version'].split('.')[0] != major[1:]):
                raise ValueError('Invalid VDA 5050 observation header')
            _check_timestamp(data['timestamp'])
            if channel == 'connection':
                if (data.keys() != cls._HEADER | {'connectionState'}
                        or data['connectionState'] not in ('ONLINE', 'OFFLINE', 'CONNECTIONBROKEN')):
                    raise ValueError('Invalid VDA connection payload')
            elif channel == 'factsheet':
                if (data.keys() == cls._HEADER
                        or any(not isinstance(data[key], dict) for key in data.keys() - cls._HEADER)):
                    raise ValueError('Expected VDA factsheet sections as objects')
            elif channel == 'visualization':
                if 'agvPosition' in data and not isinstance(data['agvPosition'], dict):
                    raise ValueError('Invalid VDA visualization payload')
        if (data.get('version') not in cls.SUPPORTED_VDA_VERSIONS
                or data['version'].split('.')[0] != major[1:]):
            raise ValueError('VDA payload version does not match topic major')
        if (data['manufacturer'], data['serialNumber']) != (manufacturer, serial_number):
            raise ValueError('VDA topic identity does not match payload')
        if channel == 'instantActions':
            if not {'actions'} <= data.keys() or not isinstance(data['actions'], list):
                raise ValueError('instantActions requires an actions list')
            for action in data['actions']:
                if (not isinstance(action, dict) or not {'actionId', 'actionType', 'blockingType'} <= action.keys()
                        or not isinstance(action['actionId'], str) or not action['actionId']
                        or not isinstance(action['actionType'], str) or not action['actionType']
                        or action['blockingType'] not in {'NONE', 'SOFT', 'HARD'}):
                    raise ValueError('Invalid instantAction')
        if channel == 'order':
            if 'zoneSet' in data and (not isinstance(data['zoneSet'], dict) or not {'zoneSetId', 'zones'} <= data['zoneSet'].keys() or not isinstance(data['zoneSet']['zones'], list)):
                raise ValueError('Invalid zoneSet')
            if 'releaseLossBehavior' in data and data['releaseLossBehavior'] not in {'stop', 'continue', 'evacuate'}:
                raise ValueError('Invalid releaseLossBehavior')
        if channel == 'state':
            for action in data.get('actionStates', []):
                if action.get('actionStatus') not in {'WAITING', 'INITIALIZING', 'RUNNING', 'PAUSED', 'FINISHED', 'FAILED', 'RETRIABLE'}:
                    raise ValueError('Invalid actionStatus')
            if 'errorLevel' in data and data['errorLevel'] not in {'WARNING', 'FATAL', 'CRITICAL', 'URGENT'}:
                raise ValueError('Invalid errorLevel')
        return data

    @classmethod
    def encode_message(cls, topic, data):
        wire = canonical_json(data).encode('utf-8')
        cls.decode_message(topic, wire)
        return wire

    @classmethod
    def validate_order_update(cls, previous_order, next_order):
        if not isinstance(next_order, dict): raise ValueError('order must be an object')
        if previous_order is None or next_order.get('orderId') != previous_order.get('orderId'):
            if next_order.get('orderUpdateId') != 0: raise ValueError('New orderId requires orderUpdateId 0')
            return
        if next_order.get('orderUpdateId', -1) <= previous_order.get('orderUpdateId', -1): raise ValueError('orderUpdateId must increase')
        old = [n for n in previous_order.get('nodes', []) if n.get('released') is True]
        new = [n for n in next_order.get('nodes', []) if n.get('released') is True]
        if old and new and (old[-1].get('nodeId'), old[-1].get('sequenceId')) != (new[0].get('nodeId'), new[0].get('sequenceId')):
            raise ValueError('Released order base does not stitch')

    @classmethod
    def prepare_publish(cls, topic, payload, *, retain=False):
        channel = topic.rsplit('/', 1)[-1]
        if retain and channel in {'order', 'instantActions'}:
            raise ValueError('MQTT retain=True is forbidden for VDA 5050 order/instantActions (CWE-294)')
        wire = cls.encode_message(topic, payload)
        return topic, wire, dict(retain=retain)

    @staticmethod
    def adapt_nav_graph_to_vda5050(graph_dict, *, version='3.0.1', allowed_deviation_xy_m=0.25):
        if version not in MqttVda5050Transport.SUPPORTED_VDA_VERSIONS:
            raise ValueError('Unsupported VDA version')
        nodes_src = graph_dict.get('nodes', [])
        edges_src = graph_dict.get('edges', [])
        nodes = []
        for i, row in enumerate(nodes_src):
            pos = row.get('nodePosition', {})
            nodes.append(dict(nodeId=str(row.get('nodeId', row.get('id', row.get('name', i)))), sequenceId=i * 2,
                              released=bool(row.get('released', True)),
                              nodePosition=dict(x=float(pos.get('x', row.get('x', 0))),
                                                y=float(pos.get('y', row.get('y', 0))),
                                                mapId=str(pos.get('mapId', 'map')),
                                                orientation=float(pos.get('orientation', pos.get('theta', row.get('yaw', 0)))),
                                                allowedDeviationXY=float(allowed_deviation_xy_m)), actions=[]))
        edges = [dict(edgeId=str(row.get('edgeId', row.get('id', i))), sequenceId=i * 2 + 1,
                      released=bool(row.get('released', True)),
                      startNodeId=str(row.get('startNodeId', row.get('from', ''))),
                      endNodeId=str(row.get('endNodeId', row.get('to', ''))), actions=[])
                 for i, row in enumerate(edges_src)]
        return dict(version=version, nodes=nodes, edges=edges,
                    zoneSet=dict(zoneSetId='default', zones=[], releaseLossBehavior='stop'))

    def _on_connect(self, client, _userdata, _flags, reason, *_):
        if reason == 0:
            client.subscribe([(self.format_topic(self.manufacturer, self.serial_number, channel),
                               0 if channel == 'state' else 1)
                              for channel in ('state', 'connection', 'factsheet')])

    def _on_message(self, _client, _userdata, message):
        try:
            self._received.put_nowait((message.topic, message.payload, bool(getattr(message, 'retain', False))))
        except Full:
            self._overflow.set()

    def connect(self, host, *, port=8883, tls_context=None, username=None, password=None):
        if self._started:
            raise RuntimeError('MQTT observation is already running')
        self._client.tls_set_context(tls_context)
        if username is not None:
            self._client.username_pw_set(username, password)
        try:
            self._client.connect(host, port)
            self._client.loop_start()
        except BaseException:
            self._client.disconnect()
            raise
        self._started = True

    def receive(self, *, timeout=_IO_TIMEOUT):
        with self._receive_lock:
            if self._overflow.is_set():
                raise RuntimeError('MQTT observation queue overflowed. Reconcile before reusing it.')
            try:
                topic, wire, retained = self._received.get(timeout=timeout)
            except Empty as exc:
                raise TimeoutError('MQTT observation timed out') from exc
            if retained:
                raise ValueError('Retained MQTT telemetry is unsafe')
            payload = self.decode_message(topic, wire)
            parts = topic.split('/')
            if (parts[2], parts[3]) != (self.manufacturer, self.serial_number):
                raise ValueError('Observation belongs to another vehicle')
            channel = parts[4]
            header = payload['headerId']
            timestamp = datetime.fromisoformat(payload['timestamp'].upper().replace('Z', '+00:00'))
            previous = self._last_header.get(channel)
            if previous is not None and (header <= previous[0] or timestamp < previous[1]):
                raise ValueError('Out-of-order MQTT telemetry')
            order = None
            if channel == 'state' and payload.get('orderId'):
                order = (payload['orderId'], payload['orderUpdateId'], payload['lastNodeSequenceId'])
                if self._last_order is not None and order[0] == self._last_order[0]:
                    if order[1] < self._last_order[1] or order[2] < self._last_order[2]:
                        raise ValueError('Out-of-order MQTT order sequence')
            self._last_header[channel] = (header, timestamp)
            if order is not None:
                self._last_order = order
            return topic, payload

    def send(self, command):
        raise RuntimeError('Physical MQTT order publication is disabled at the HIL validation tier')

    def close(self):
        if self._started:
            try:
                self._client.disconnect()
            finally:
                self._client.loop_stop()
                self._started = False


class Ros2Nav2ActionTransport:
    """Passive Nav2 action discovery and AMCL observation with a closed velocity gate."""

    action_name = '/navigate_through_poses'
    amcl_pose_topic = '/amcl_pose'
    cmd_vel_topic = '/cmd_vel'
    deduplicates_message_ids = False

    def __init__(self, *, frame_id='map', freshness_s=2., clock=monotonic):
        if not _FRAME_ID.fullmatch(frame_id) or not isfinite(freshness_s) or freshness_s <= 0:
            raise ValueError('Invalid ROS frame or watchdog freshness')
        try:
            import rclpy  # noqa: F401
        except ImportError as exc:
            raise RuntimeError('rclpy is required for live ROS 2 Nav2 transport') from exc
        self.frame_id = frame_id
        self._freshness = freshness_s
        self._clock = clock
        self._observation = None
        self._node = self._subscription = self._action_client = None

    @staticmethod
    def convert_goal(goal, *, frame_id=None, stamp=None):
        """Convert the HIL envelope to the ROS action field mapping in pure Python.

        Callers must transform coordinates before changing their frame label.
        An explicit ROS-clock stamp can replace the HIL simulation-clock stamp.
        """
        _encode_payload('nav2_goal', goal)
        poses = decode_wire('nav2_goal', canonical_json(goal))['poses']
        if stamp is not None:
            _check_stamp(stamp)
        for pose in poses:
            _check_ros_pose(pose, frame_id)
            if stamp is not None:
                pose['header']['stamp'] = dict(stamp)
        return dict(poses=poses, behavior_tree='')

    @classmethod
    def to_ros_goal(cls, goal, *, frame_id=None, stamp=None):
        """Build a NavigateThroughPoses.Goal for list and nav_msgs/Goals releases."""
        from geometry_msgs.msg import PoseStamped
        from nav2_msgs.action import NavigateThroughPoses

        data = cls.convert_goal(goal, frame_id=frame_id, stamp=stamp)
        msg = NavigateThroughPoses.Goal()
        poses = []
        for row in data['poses']:
            pose = PoseStamped()
            pose.header.frame_id = row['header']['frame_id']
            pose.header.stamp.sec = row['header']['stamp']['sec']
            pose.header.stamp.nanosec = row['header']['stamp']['nanosec']
            for part in ('position', 'orientation'):
                for key, value in row['pose'][part].items():
                    setattr(getattr(pose.pose, part), key, float(value))
            poses.append(pose)
        if hasattr(msg.poses, 'goals'):
            msg.poses.header = poses[0].header
            msg.poses.goals = poses
        else:
            msg.poses = poses
        msg.behavior_tree = data['behavior_tree']
        return msg

    @staticmethod
    def convert_feedback(feedback, *, frame_id=None):
        """Validate the Nav2 feedback field mapping before extracting a pose."""
        _encode_payload('nav2_feedback', feedback)
        _check_ros_pose(feedback['current_pose'], frame_id)
        return feedback

    def bind(self, node):
        from geometry_msgs.msg import PoseWithCovarianceStamped
        from nav2_msgs.action import NavigateThroughPoses
        from rclpy.action import ActionClient
        from rclpy.qos import qos_profile_sensor_data

        if self._node is not None:
            raise RuntimeError('ROS 2 observation is already bound')
        client = ActionClient(node, NavigateThroughPoses, self.action_name)
        try:
            subscription = node.create_subscription(PoseWithCovarianceStamped, self.amcl_pose_topic,
                                                    self._on_amcl, qos_profile_sensor_data)
        except BaseException:
            client.destroy()
            raise
        self._node, self._action_client, self._subscription = node, client, subscription

    def _on_amcl(self, message):
        header, pose = message.header, message.pose.pose
        row = dict(header=dict(frame_id=header.frame_id, stamp=dict(sec=header.stamp.sec,
                                                                   nanosec=header.stamp.nanosec)),
                   pose=dict(position={k: getattr(pose.position, k) for k in ('x', 'y', 'z')},
                             orientation={k: getattr(pose.orientation, k) for k in ('x', 'y', 'z', 'w')}))
        try:
            _encode_payload('nav2_feedback', _feedback(row, 0., 0, 0))
            _check_ros_pose(row, self.frame_id)
        except (ValueError, TypeError, ValidationError):
            self._observation = None
            return
        stamp = row['header']['stamp']
        stamp_ns = stamp['sec'] * _NS + stamp['nanosec']
        sample = self._observation
        if sample is None or stamp_ns > sample[1]:
            self._observation = (self._clock(), stamp_ns, row)

    def action_ready(self, *, timeout_s=0.):
        return self._action_client is not None and self._action_client.wait_for_server(timeout_sec=timeout_s)

    def latest_pose(self):
        sample = self._observation
        if sample is not None and 0 <= self._clock() - sample[0] <= self._freshness:
            return _loads(_line(sample[2]))
        return None

    def gate_cmd_vel(self):
        return dict(linear_x=0., angular_z=0., actuation_enabled=False,
                    reason='HIL_ACTUATION_DISABLED' if self.latest_pose() is not None else 'COMMS_TIMEOUT')

    def send(self, command):
        raise RuntimeError('Physical Nav2 goal dispatch is disabled at the HIL validation tier')

    def close(self):
        if self._node is not None:
            self._node.destroy_subscription(self._subscription)
            self._action_client.destroy()
            self._node = self._subscription = self._action_client = None
        self._observation = None


@dataclass(frozen=True)
class _TwinMap:
    nodes: dict
    edges: dict
    boxes: tuple
    bounds: tuple
    landmarks: tuple
    surveyed: tuple
    transform: CalibratedSE2Transform

    @classmethod
    def load(cls):
        graph = json.loads(GRAPH.read_text(encoding='utf-8'))
        nodes = {row['nodeId']: (row['nodePosition']['x'], row['nodePosition']['y']) for row in graph['nodes']}
        edges = {(row['startNodeId'], row['endNodeId']): row for row in graph['edges']}
        boxes = tuple(tuple(row['bounds'][key] for key in ('x_min_m', 'y_min_m', 'x_max_m', 'y_max_m'))
                      for row in graph['obstacles'])
        xs, ys = zip(*nodes.values())
        bounds = (min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
        landmarks = tuple(nodes[key] for key in ('arterial_x8', _PICKUP, _DROPOFF))
        # A fixed synthetic survey exercises translation and yaw with small measurement noise.
        surveyed = tuple((13.0 + cos(.17)*x - sin(.17)*y + dx, -8.0 + sin(.17)*x + cos(.17)*y + dy)
                         for (x, y), (dx, dy) in zip(landmarks, ((.01, 0.), (-.01, .01), (0., -.01))))
        return cls(nodes, edges, boxes, bounds, landmarks, surveyed, CalibratedSE2Transform.fit(landmarks, surveyed))

    def open_bridge(self, path, clock):
        edges = [(a, b, edge['corridor_resource_id'], True) for (a, b), edge in self.edges.items()]
        return PhysicalRobotBridge(self.nodes, edges, clock=clock, freshness_s=_FRESHNESS,
                                   dock_yaws=_DOCK_YAWS, nominal_speed_mps=.65, journal_path=path)


def _wrap(angle):
    return atan2(sin(angle), cos(angle))


def _pose_stamped(x, y, yaw, ns):
    return dict(header=dict(stamp=_stamp(ns), frame_id='world'),
                pose=dict(position=dict(x=x, y=y, z=0.), orientation=dict(x=0., y=0.,
                                                                        z=sin(yaw/2), w=cos(yaw/2))))


def _planar(row):
    p, q = row['pose']['position'], row['pose']['orientation']
    return p['x'], p['y'], atan2(2 * (q['w']*q['z'] + q['x']*q['y']), 1 - 2 * (q['y']**2 + q['z']**2))


def _feedback(pose, remaining_m, remaining_poses, navigation_ns):
    return dict(current_pose=pose, distance_remaining=remaining_m, number_of_poses_remaining=remaining_poses,
                number_of_recoveries=0, navigation_time=_stamp(navigation_ns),
                estimated_time_remaining=_stamp(round(remaining_m / .65 * _NS)))


class _TwinShield:
    """Use the installed MetricShield or a conservative single-step footprint check."""

    def __init__(self, site):
        self.site = site
        try:
            self.native = MetricShield()
        except (OSError, AttributeError):
            self.native = None
        self.name = 'native_metric_shield' if self.native is not None else 'python_swept_footprint'
        self.config = ShieldConfig(.28, 0, 0, .06, .06, 4, _DT, .8, 1.8, 8., 12., .05, .05)

    def filter(self, pose, velocity, command):
        if self.native is not None:
            result = self.native.evaluate(bounds=self.site.bounds, boxes=self.site.boxes, config=self.config,
                                          pose=pose, velocity=velocity, command=command)
            return (0., 0.) if result.infeasible else (result.v, result.omega)
        # Enclose all positions the disk could sweep within a single integration step.
        x, y, _ = pose
        padding = .34 + abs(command[0]) * _DT
        left, bottom, right, top = self.site.bounds
        inside = left < x - padding and x + padding < right and bottom < y - padding and y + padding < top
        clear = all(x + padding < a or x - padding > c or y + padding < b or y - padding > d
                    for a, b, c, d in self.site.boxes)
        return command if inside and clear else (0., 0.)


class KinematicRobotWorker:
    """Own the plant state and execute only the released, matched VDA and Nav2 path."""

    def __init__(self, address, *, drill='nominal'):
        if drill not in DRILLS:
            raise ValueError(f'Unknown HIL drill {drill!r}')
        self.address = address
        self.drill = drill
        self.site = _TwinMap.load()
        self.shield = _TwinShield(self.site)
        self.servo = AdaptiveServoDock()
        self.pose = (*self.site.nodes[_START], -pi / 2)
        self.velocity = (0., 0.)
        self.motion = 'stopped'
        self.active = None
        self.order = None
        self._received = {}
        self._stamp_ns = -1
        self._nav_ns = 0
        self._step = 0
        self._last = self._base_end = 0
        self._faulted = False

    def _install(self, mid, order, goal):
        previous = self._received.get(mid)
        if previous is not None:
            old_order, old_goal, ack = previous
            if (old_order, old_goal) != (order, goal):
                raise ValueError('Receiver message_id payload mismatch')
            return ack
        nodes, edges = order['nodes'], order['edges']
        update = order['orderUpdateId']
        if order['serialNumber'] != _ROBOT or order['manufacturer'] != 'HIL':
            raise ValueError('Dispatch addresses an unexpected HIL robot')
        base_end = max(i for i, node in enumerate(nodes) if node['released'])
        if update == 0 and self.order is None:
            first = 0
            if (goal['phase'] != 'PICKUP' or nodes[0]['nodeId'] != _START or base_end == len(nodes) - 1
                    or nodes[base_end]['nodeId'] != _PICKUP):
                raise ValueError('Expected a released pickup base and an unreleased loaded horizon')
            goal_nodes = nodes[:base_end + 1]
        elif (update == 1 and self.active is not None and self.order['orderUpdateId'] == 0
              and self._last == self._base_end and self.motion == 'aligned'):
            first = self._last
            if (goal['phase'] != 'DROPOFF' or order['orderId'] != self.order['orderId']
                    or base_end != len(nodes) - 1 or nodes[-1]['nodeId'] != _DROPOFF
                    or [(n['nodeId'], n['nodePosition']) for n in nodes]
                    != [(n['nodeId'], n['nodePosition']) for n in self.order['nodes']]):
                raise ValueError('Loaded update must release the original horizon after pickup alignment')
            goal_nodes = nodes[first + 1:]
        else:
            raise ValueError('Unexpected VDA orderUpdateId or pickup handoff state')
        if (any((edge['startNodeId'], edge['endNodeId']) not in self.site.edges for edge in edges)
                or len(goal_nodes) != len(goal['poses'])):
            raise ValueError('VDA directed edges or Nav2 base length do not match the frozen graph')
        for node in nodes:
            name, p = node['nodeId'], node['nodePosition']
            x, y = self.site.transform.map_to_world(*self.site.nodes[name])
            yaw = _DOCK_YAWS.get(name, 0.) + self.site.transform.yaw
            if p['mapId'] != 'world' or dist((x, y, yaw), (p['x'], p['y'], p['theta'])) > 1e-7:
                raise ValueError('VDA pose does not match the calibrated frozen graph')
        for node, pose in zip(goal_nodes, goal['poses']):
            p = node['nodePosition']
            x, y, yaw = _planar(pose)
            if (pose['header']['frame_id'] != p['mapId'] or abs(pose['pose']['position']['z']) > 1e-8
                    or dist((x, y), (p['x'], p['y'])) > 1e-7 or abs(_wrap(yaw - p['theta'])) > 1e-7):
                raise ValueError('VDA released base and Nav2 goal disagree')
        self.order, self.active = order, mid
        self._last, self._base_end = first, base_end
        self._step = self._nav_ns = 0
        self.motion = 'stopped'
        ack = dict(message_id=mid, accepted=True, timestamp=_utc_timestamp(),
                   validation_tier=VALIDATION_TIER, actuation_enabled=False)
        self._received[mid] = (order, goal, ack)
        return ack

    def _advance(self):
        if self._last == self._base_end or self._faulted:
            return
        nodes = self.order['nodes']
        source, target = (node['nodeId'] for node in nodes[self._last:self._last + 2])
        tx, ty = self.site.nodes[target]
        x, y, yaw = self.pose
        error = dist((x, y), (tx, ty))
        vmax = self.site.edges[source, target]['maxSpeed']
        final = self._last + 1 == self._base_end
        desired_yaw = _DOCK_YAWS.get(target, 0.)
        if final and error < .75:
            decision, _ = self.servo.step_kinematics(pose_xyz=(x, y, 0.), yaw_rad=yaw,
                                                    target_xyz=(tx, ty, 0.), target_yaw_rad=desired_yaw,
                                                    dt_s=_DT, vmax=vmax, wmax=1.8)
            command = decision.velocity_mps, decision.omega_rad_s
        else:
            heading = _wrap(atan2(ty - y, tx - x) - yaw)
            command = (min(vmax, error / _DT) if abs(heading) < .025 else 0.,
                       max(-1.8, min(1.8, 4. * heading)))
        self.velocity = v, omega = self.shield.filter(self.pose, self.velocity, command)
        yaw = _wrap(yaw + omega * _DT)
        self.pose = x + v * cos(yaw) * _DT, y + v * sin(yaw) * _DT, yaw
        self.motion = 'moving' if self.velocity != (0., 0.) else 'stopped'
        position_error = dist(self.pose[:2], (tx, ty))
        if not final and position_error < .02:
            self._last += 1
        elif (final and position_error < self.servo.position_tol_m and self.motion == 'stopped'
              and abs(_wrap(yaw - desired_yaw)) < .02):
            self._last += 1
            self.motion = 'aligned'

    def _telemetry(self):
        x, y = self.site.transform.map_to_world(*self.pose[:2])
        yaw = self.pose[2] + self.site.transform.yaw
        remaining_count = self._base_end - self._last
        remaining_m = 0.
        if remaining_count:
            waypoints = [self.pose[:2], *(self.site.nodes[node['nodeId']]
                         for node in self.order['nodes'][self._last + 1:self._base_end + 1])]
            remaining_m = sum(dist(a, b) for a, b in zip(waypoints, waypoints[1:]))
        return _feedback(_pose_stamped(x, y, yaw, self._stamp_ns), remaining_m, remaining_count, self._nav_ns)

    def _vda_state(self):
        order = self.order
        state = {key: order[key] for key in ('version', 'manufacturer', 'serialNumber', 'orderId', 'orderUpdateId')}
        last = order['nodes'][self._last]
        state.update(headerId=self._stamp_ns // _DT_NS % (2**32), timestamp=_utc_timestamp(),
                     lastNodeId=last['nodeId'], lastNodeSequenceId=last['sequenceId'], driving=self.motion == 'moving',
                     nodeStates=[{key: n[key] for key in ('nodeId', 'sequenceId', 'released')}
                                 for n in order['nodes'][self._last + 1:]],
                     edgeStates=[{key: e[key] for key in ('edgeId', 'sequenceId', 'released')}
                                 for e in order['edges'][self._last:]], actionStates=[], errors=[],
                     batteryState=dict(batteryCharge=100, charging=False), operatingMode='AUTOMATIC',
                     safetyState=dict(eStop='NONE', fieldViolation=False))
        return state

    def _sample(self, transport, kind, mid, body):
        ns = body['stamp_ns']
        if self._stamp_ns >= 0 and ns - self._stamp_ns != _DT_NS:
            raise ValueError('Non-monotonic or skipped simulation-clock step')
        self._stamp_ns = ns
        if kind == 'snapshot_request':
            transport.send_frame('snapshot', mid, dict(active_message_id=self.active, motion=self.motion,
                                 feedback=self._telemetry(), pid=os.getpid(), shield=self.shield.name))
            return
        if mid != self.active:
            raise ValueError('Tick does not match the active bridge message_id')
        self._step += 1
        self._nav_ns += _DT_NS
        if self.order['orderUpdateId'] == 1 and self._step == 24:
            if self.drill == 'comms_timeout':
                self._faulted, self.motion, self.velocity = True, 'stopped', (0., 0.)
            elif self.drill == 'pose_drift':
                self._faulted = True
                self.pose = self.pose[0] + .9, self.pose[1], self.pose[2]
        if self._faulted and self.drill == 'comms_timeout':
            return
        self._advance()
        transport.send_frame('vda_state', mid, self._vda_state())
        transport.send_frame('nav2_feedback', mid, self._telemetry())

    def run(self):
        """Service the TCP session until the bridge closes its endpoint."""
        with SocketHilTransport(self.address, role='worker') as transport:
            try:
                while True:
                    frame = transport.receive()
                    kind, mid, body = frame['kind'], frame['message_id'], frame['payload']
                    if kind == 'vda_order':
                        goal = transport.receive()
                        if goal['kind'] != 'nav2_goal' or goal['message_id'] != mid:
                            raise ValueError('VDA order and Nav2 goal must share a message_id')
                        transport.send_frame('ack', mid, self._install(mid, body, goal['payload']))
                    elif kind in {'tick', 'snapshot_request'}:
                        self._sample(transport, kind, mid, body)
                    elif (kind == 'delivery_receipt' and mid == self.active and self.order['orderUpdateId'] == 1
                          and self._last == self._base_end and self.motion == 'aligned'):
                        self.active = None
                    else:
                        raise ValueError('Unexpected bridge frame for the worker phase')
            except EOFError:
                return


class _HilRun:
    def __init__(self, path, transport, drill):
        self.path, self.transport, self.drill = path, transport, drill
        self.site = _TwinMap.load()
        self.start_ns = self.now_ns = monotonic_ns()
        self.bridge = self._open_bridge()
        self.wms = MesWmsStore(initial_inventory={'bogie': 1}, journal_path=path)
        self.timeline = []
        self.order_id = 'railway03-hil-order-1'
        self.message_id = 'railway03-hil-pickup-1'
        self.delivery_id = 'railway03-hil-dropoff-1'
        self.receipt_id = 'railway03-hil-receipt-1'
        self.vda_orders = self.nav_goals = self.vda_states = self.nav_feedback = self.samples = 0
        self.dock_errors = {}
        self.recovery = {}
        self.pickup = None
        self.arrival_rejected = False
        self.pickup_paused = False

    def _open_bridge(self):
        # Every call opens a new bridge object. The journal scopes each connection to one transaction.
        return self.site.open_bridge(self.path, lambda: self.now_ns / _NS)

    def _event(self, phase, **details):
        self.timeline.append(dict(phase=phase, sim_time_s=(self.now_ns - self.start_ns) / _NS, **details))

    def _expect(self, kind, mid, *, timeout=_IO_TIMEOUT):
        frame = self.transport.receive(timeout=timeout)
        if (frame['kind'], frame['message_id']) != (kind, mid):
            raise ValueError(f'Expected {kind} for {mid}')
        return frame['payload']

    def _pose(self, feedback, motion):
        row = feedback['current_pose']
        _check_ros_pose(row, 'world')
        if row['header']['stamp'] != _stamp(self.now_ns):
            raise ValueError('Worker feedback does not share the bridge simulation-clock tick')
        self.samples += 1
        return Pose(*_planar(row), self.now_ns / _NS, motion)

    def _ingest(self, pose):
        accepted = self.bridge.ingest_pose(_ROBOT, pose.x, pose.y, pose.yaw, pose.ts_monotonic, pose.state)
        if accepted['accepted'] is not True:
            raise ValueError('Bridge rejected a worker pose sample')

    def _snapshot(self, active_message_id):
        self.now_ns += _DT_NS
        mid = f'snapshot-{self.samples + 1}'
        self.transport.send_frame('snapshot_request', mid, {'stamp_ns': self.now_ns})
        snapshot = self._expect('snapshot', mid)
        if snapshot['active_message_id'] != active_message_id or snapshot['pid'] != self.worker_pid:
            raise ValueError('Worker snapshot does not match the expected receiver identity')
        self.shield = snapshot['shield']
        return self._pose(snapshot['feedback'], snapshot['motion'])

    def _send_intent(self):
        self.bridge.send_intent(self.message_id, self.transport)
        self.vda_orders += 1
        self.nav_goals += 1
        self._event('MOTION_DISPATCH', message_id=self.message_id, order_update_id=self.vda_orders - 1)

    def _tick(self, update):
        self.now_ns += _DT_NS
        self.transport.send_frame('tick', self.message_id, {'stamp_ns': self.now_ns})
        state = self._expect('vda_state', self.message_id, timeout=_FRESHNESS)
        self.vda_states += 1
        feedback = self._expect('nav2_feedback', self.message_id, timeout=_FRESHNESS)
        self.nav_feedback += 1
        if (state['manufacturer'], state['serialNumber'], state['orderId'], state['orderUpdateId']) != (
                'HIL', _ROBOT, self.order_id, update):
            raise ValueError('VDA state does not match the active robot and order phase')
        if feedback['number_of_poses_remaining'] == 0:
            final = _PICKUP if update == 0 else _DROPOFF
            if state['driving'] or state['lastNodeId'] != final or feedback['distance_remaining'] != 0:
                raise ValueError('VDA and Nav2 arrival reports disagree')
            motion = 'aligned'
        else:
            motion = 'moving' if state['driving'] else 'stopped'
        pose = self._pose(feedback, motion)
        self._ingest(pose)
        return pose

    def _recover(self, *, completed):
        saved = self.bridge.state()
        del self.bridge
        self.bridge = self._open_bridge()
        reopened = self.bridge.state()
        try:
            self.bridge.dispatch_a_to_b(_ROBOT, _PICKUP, _DROPOFF, 'recovery-probe', 'bogie', 'recovery-probe')
        except RuntimeError as exc:
            if 'Reconcile all robot poses' not in str(exc):
                raise
            blocked = True
        else:
            blocked = False
        active = None if completed else self.message_id
        snapshot = self._snapshot(active)
        restored = self.bridge.recover_from_journal({_ROBOT: snapshot}, {_ROBOT: active})
        keys = ('reservations', 'occupied_corridors', 'custody', 'wms_transactions', 'corridor_poses')
        preserved = all(saved[key] == reopened[key] == restored[key] for key in keys)
        self.wms = MesWmsStore(journal_path=self.path)
        label = 'post_delivery' if completed else 'mid_order'
        self.recovery[label] = dict(admission_blocked=blocked, recovery_required=reopened['recovery_required'],
                                    reconciled=not restored['recovery_required'], state_preserved=preserved,
                                    occupied_corridors=restored['occupied_corridors'],
                                    corridor_poses=restored['corridor_poses'], custody=restored['custody'])
        self._event('OCCUPANCY_RECONCILED', checkpoint=label, active_message_id=active,
                    corridors=sorted(restored['corridor_poses']))
        return blocked and reopened['recovery_required'] and not restored['recovery_required'] and preserved

    def _leg(self, update):
        # A bounded 360 s of virtual motion. Socket I/O uses the real host clock.
        for step in range(1, 1801):
            try:
                pose = self._tick(update)
            except TimeoutError:
                if self.drill != 'comms_timeout' or update != 1 or step != 24:
                    raise
                self.now_ns += round(_FRESHNESS * _NS)
                self.bridge.poll_watchdog()
                return None
            if step == 1:
                self._event('TELEMETRY_FEEDBACK', order_update_id=update)
            if self.bridge.state()['orders'][self.order_id]['hold_reason']:
                return None
            if update == 1 and step == 24 and self.drill == 'bridge_crash_restart':
                self.recovery['mid_order_ok'] = self._recover(completed=False)
                self.recovery['pickup_replay'] = self.wms.apply_physical_receipt(self.pickup)['idempotent_replay']
            if pose.state == 'aligned':
                return pose
        raise RuntimeError('Kinematic leg did not arrive within the simulation bound')

    def _confirm(self, node, mid, pose):
        self.dock_errors[node] = dist((pose.x, pose.y), self.site.transform.map_to_world(*self.site.nodes[node]))
        if self.bridge.state()['orders'][self.order_id]['docking_stage'] != 'HANDOFF_CONFIRM':
            raise RuntimeError('Expected the bridge to confirm docking evidence before material transfer')
        self._event('HANDOFF_CONFIRM', node=node, alignment_error_m=self.dock_errors[node])
        receipt = self.bridge.confirm_arrival(self.order_id, _ROBOT, node, pose.ts_monotonic, mid)
        self.wms.apply_physical_receipt(receipt)
        return receipt

    def execute(self, worker_pid):
        self.worker_pid = worker_pid
        calibration = self.bridge.calibrate(self.site.landmarks, self.site.surveyed)
        self._event('MAP_CALIBRATED', residual_m=calibration['max_residual_m'])
        self._ingest(self._snapshot(None))
        self.wms.create_or_expedite_workorder(self.order_id, wagon_id='HIL-01', message_id='railway03-hil-mes-1')
        self.bridge.dispatch_a_to_b(_ROBOT, _PICKUP, _DROPOFF, self.order_id, 'bogie', self.message_id)
        self._event('TASK_CREATED', order_id=self.order_id)
        self._send_intent()
        pose = self._leg(0)
        if pose is None:
            return self._result(calibration, False)
        waiting = self._snapshot(self.message_id)
        self.pickup_paused = (waiting.state == 'aligned' and (waiting.x, waiting.y, waiting.yaw)
                              == (pose.x, pose.y, pose.yaw))
        self._ingest(waiting)
        self.pickup = self._confirm(_PICKUP, self.delivery_id, waiting)
        self._event('CUSTODY_TRANSFER', holder=self.pickup['holder'], wms_status=self.pickup['wms_status'])
        self.message_id = self.delivery_id
        self._send_intent()
        baseline = self.bridge.state()
        pose = self._leg(1)
        if pose is None:
            passed = self._verify_hold(baseline)
        else:
            receipt = self._confirm(_DROPOFF, self.receipt_id, pose)
            self._event('DELIVERY_RECEIPT', message_id=receipt['message_id'], wms_status=receipt['wms_status'])
            self.transport.send_frame('delivery_receipt', self.message_id, {'wms_status': receipt['wms_status']})
            passed = self._verify_delivery(receipt)
        return self._result(calibration, passed)

    def _verify_hold(self, baseline):
        state = self.bridge.state()
        reason = state['orders'][self.order_id]['hold_reason']
        self._event('HOLD_LATCHED', reason=reason, corridors=sorted(state['reservations']))
        try:
            self.bridge.confirm_arrival(self.order_id, _ROBOT, _DROPOFF, self.now_ns / _NS, self.receipt_id)
        except ValueError as exc:
            rejection = ('Missing, stale, or future monotonic timestamp' if reason == 'COMMS_TIMEOUT'
                         else 'Arrival requires fresh matched stopped/aligned evidence at the current dock')
            if str(exc) != rejection:
                raise
            self.arrival_rejected = True
        expected = {'comms_timeout': 'COMMS_TIMEOUT', 'pose_drift': 'EXECUTION_DRIFT'}.get(self.drill)
        return (expected is not None and reason == expected and self.arrival_rejected
                and bool(state['reservations']) and state['reservations'] == baseline['reservations']
                and state['custody'] == baseline['custody'] == {self.order_id: f'robot:{_ROBOT}'}
                and [row['wms_status'] for row in state['wms_transactions']] == ['IN_TRANSIT']
                and [row['tx_type'] for row in self.wms.list_transactions()] == ['PICK'])

    def _verify_delivery(self, receipt):
        recovery_ok = self.drill == 'nominal'
        if self.drill == 'bridge_crash_restart':
            self.recovery['post_delivery_ok'] = self._recover(completed=True)
            replay = self.bridge.confirm_arrival(self.order_id, _ROBOT, _DROPOFF,
                                                 receipt['ts_monotonic'], self.receipt_id)
            self.recovery['delivery_replay'] = (receipt == replay
                                              and self.wms.apply_physical_receipt(replay)['idempotent_replay'])
            recovery_ok = (self.recovery.get('mid_order_ok', False) and self.recovery['post_delivery_ok']
                           and self.recovery['pickup_replay'] and self.recovery['delivery_replay']
                           and bool(self.recovery['mid_order']['corridor_poses'])
                           and bool(self.recovery['post_delivery']['occupied_corridors']))
        state = self.bridge.state()
        with DurableWalJournal(self.path).transaction() as db:
            journal_ok = all(DurableWalJournal.dispatch(db, mid)['state'] == 'ARRIVED_COMMITTED'
                             for mid in ('railway03-hil-pickup-1', self.delivery_id))
        return (recovery_ok and journal_ok and not state['reservations'] and bool(state['occupied_corridors'])
                and state['orders'][self.order_id]['complete'] and state['orders'][self.order_id]['hold_reason'] is None
                and state['custody'] == {self.order_id: f'bay:{_DROPOFF}'}
                and state['inventory_at_bay'] == {_DROPOFF: {'bogie': 1}}
                and [row['wms_status'] for row in state['wms_transactions']] == ['IN_TRANSIT', 'RECEIVED']
                and [row['tx_type'] for row in self.wms.list_transactions()] == ['PICK', 'PUTAWAY'])

    def _result(self, calibration, passed):
        state = self.bridge.state()
        order = state['orders'][self.order_id]
        conservation = self.wms.inventory_conservation_audit()['ok']
        passed = bool(passed and self.vda_orders == self.nav_goals == 2 and 0 < self.vda_states == self.nav_feedback
                      and self.pickup_paused and conservation and max(self.dock_errors.values(), default=1.) <= .15
                      and calibration['max_residual_m'] <= .05)
        return dict(validation_tier=VALIDATION_TIER, actuation_enabled=False, transport='local_tcp_jsonlines',
                    scenario='railway03_slp', drill=self.drill, se2_residual_m=calibration['max_residual_m'],
                    recovery_scope=('in_process_bridge_reopen_and_wal_reconciliation'
                                    if self.drill == 'bridge_crash_restart' else None),
                    telemetry_hz=1 / _DT, vda_orders_sent=self.vda_orders, vda_states_received=self.vda_states,
                    nav2_goals_sent=self.nav_goals, nav2_feedback_received=self.nav_feedback, pose_samples=self.samples,
                    wire_schema_validation_rate=1., dock_events=state['dock_events'], dock_alignment_m=self.dock_errors,
                    pickup_paused=self.pickup_paused, wms_transactions=state['wms_transactions'],
                    wms_inventory_movements=self.wms.list_transactions(), custody=state['custody'],
                    corridor_holds=state['reservations'], occupied_corridors=state['occupied_corridors'],
                    hold_reason=order['hold_reason'], pose_error_m=order['pose_error_m'],
                    fault_count=int(order['hold_reason'] is not None), false_arrival_rejected=self.arrival_rejected,
                    recovery=self.recovery, worker_pid=self.worker_pid, bridge_pid=os.getpid(),
                    metric_shield=self.shield, passed=passed, timeline=self.timeline)


def _join_process(process):
    try:
        _, errors = process.communicate(timeout=_IO_TIMEOUT)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise RuntimeError('HIL worker subprocess failed to exit after socket close') from None
    if process.returncode:
        raise RuntimeError(f'HIL worker subprocess exited {process.returncode}: {errors.strip()}')


def _join_thread(thread, errors):
    thread.join()
    if not errors.empty():
        raise RuntimeError('HIL worker thread failed') from errors.get_nowait()


def _start_worker(stack, address, drill, subprocess_worker):
    if subprocess_worker:
        env = os.environ | dict(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1',
                                PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
        process = subprocess.Popen([sys.executable, '-B', str(ROOT / 'tools/run_hil_closed_loop_demo.py'),
                                    '--worker-port', str(address[1]), '--drill', drill], cwd=ROOT,
                                   env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True, encoding='utf-8')
        stack.callback(_join_process, process)
        return process.pid
    errors = Queue()

    def run_worker():
        try:
            KinematicRobotWorker(address, drill=drill).run()
        except BaseException as exc:
            errors.put(exc)

    thread = Thread(target=run_worker, name=f'HIL-worker-{address[1]}')
    thread.start()
    stack.callback(_join_thread, thread, errors)
    return os.getpid()


def run_closed_loop_hil_twin_demo(*, scenario='railway03_slp', drill='nominal', journal_path=None,
                                 subprocess_worker=False) -> dict:
    """Execute the Railway03 plant over loopback TCP and return the durable audit trace.

    A supplied journal path must be fresh. The recovery drill replaces the bridge
    object in process and reconciles from the same SQLite WAL journal while the
    broker and kinematic worker remain alive.
    """
    if scenario != 'railway03_slp' or drill not in DRILLS:
        raise ValueError(f'Unsupported HIL scenario or drill: {scenario!r}, {drill!r}')
    with ExitStack() as stack:
        if journal_path is None:
            directory = stack.enter_context(TemporaryDirectory(prefix='amr-hil-'))
            path = Path(directory) / 'hil.db'
        else:
            path = Path(journal_path)
            if any(p.exists() and p.stat().st_size for p in (path, Path(f'{path}-wal'), Path(f'{path}-shm'))):
                raise ValueError('The HIL demo requires a fresh journal path')
        broker = stack.enter_context(LocalSocketHilBroker())
        worker_pid = _start_worker(stack, broker.address, drill, subprocess_worker)
        transport = stack.enter_context(SocketHilTransport(broker.address))
        return _HilRun(path, transport, drill).execute(worker_pid)
