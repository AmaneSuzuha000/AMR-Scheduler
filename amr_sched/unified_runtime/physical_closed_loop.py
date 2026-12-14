"""In-process SCOUT/ROS 2/VDA 5050 HIL contract. No hardware I/O or actuation.

Poses and confirmations must share the bridge host's monotonic time domain.
Leases are deliberately exclusive and conservative. A hold is latched; a stale
robot never silently frees an occupied corridor or loses its material.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import wraps
from heapq import heappop, heappush
import json
from math import atan2, cos, dist, isfinite, sin
from pathlib import Path
import re
from threading import RLock
from time import monotonic

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from .durable_journal import DurableWalJournal, canonical_json

VALIDATION_TIER = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
POSE_STATES = frozenset({'moving', 'stopped', 'aligned', 'holding', 'fault'})
_ALLOWED_ACK_KEYS = frozenset({'message_id', 'accepted', 'timestamp', 'reason', 'validation_tier', 'actuation_enabled'})
_RFC3339_RE = re.compile(r'^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$')


def _ros_stamp(ts_s: float) -> dict[str, int]:
    total_ns = max(0, int(round(ts_s * 1_000_000_000)))
    sec, nanosec = divmod(total_ns, 1_000_000_000)
    return dict(sec=sec, nanosec=nanosec)


def _normalize_ack(ack, message_id: str) -> dict:
    if not isinstance(ack, dict) or ack.get('message_id') != message_id or ack.get('accepted') is not True:
        raise ValueError('Uncertain send: receiver did not acknowledge the persistent message_id')
    unknown = set(ack) - _ALLOWED_ACK_KEYS
    if unknown:
        raise ValueError(f'Receiver acknowledgement contains disallowed keys: {sorted(unknown)}')
    if ack.get('actuation_enabled') not in (None, False):
        raise ValueError('Receiver acknowledgement cannot enable physical actuation')
    if ack.get('validation_tier') not in (None, VALIDATION_TIER):
        raise ValueError('Receiver acknowledgement carries an invalid validation_tier')
    normalized = dict(
        message_id=message_id,
        accepted=True,
        validation_tier=VALIDATION_TIER,
        actuation_enabled=False,
    )
    if ack.get('timestamp') is not None:
        if not isinstance(ack['timestamp'], str):
            raise ValueError('Receiver acknowledgement timestamp must be a string')
        normalized['timestamp'] = ack['timestamp']
    if ack.get('reason') is not None:
        if not isinstance(ack['reason'], str):
            raise ValueError('Receiver acknowledgement reason must be a string')
        normalized['reason'] = ack['reason']
    return normalized


@dataclass(frozen=True)
class CalibratedSE2Transform:
    yaw: float
    tx: float
    ty: float
    max_residual_m: float

    @classmethod
    def fit(cls, map_points, world_points, *, max_residual_m=0.05):
        points, targets = tuple(map_points), tuple(world_points)
        if (len(points) != len(targets) or len(points) < 2 or not 0 <= max_residual_m <= .05
                or any(len(p) != 2 or not all(map(isfinite, p)) for p in (*points, *targets))):
            raise ValueError('Expected matching finite 2D landmarks and a residual limit <= 0.05 m')
        n = len(points)
        mx, my = (sum(p[i] for p in points) / n for i in range(2))
        wx, wy = (sum(p[i] for p in targets) / n for i in range(2))
        cross = dot = 0.
        for (x, y), (u, v) in zip(points, targets):
            dot += (x-mx)*(u-wx) + (y-my)*(v-wy)
            cross += (x-mx)*(v-wy) - (y-my)*(u-wx)
        if abs(dot) + abs(cross) <= 1e-12:
            raise ValueError('Degenerate calibration landmarks')
        yaw = atan2(cross, dot)
        fit = cls(yaw, wx - cos(yaw)*mx + sin(yaw)*my, wy - sin(yaw)*mx - cos(yaw)*my, 0.)
        residual = max(dist(fit.map_to_world(*p), q) for p, q in zip(points, targets))
        if residual > max_residual_m + 1e-12:
            raise ValueError(f'Calibration residual {residual:.6f} m exceeds the limit')
        return cls(fit.yaw, fit.tx, fit.ty, residual)

    def map_to_world(self, x, y):
        c, s = cos(self.yaw), sin(self.yaw)
        return c*x - s*y + self.tx, s*x + c*y + self.ty

    def world_to_map(self, x, y):
        c, s = cos(self.yaw), sin(self.yaw)
        dx, dy = x-self.tx, y-self.ty
        return c*dx + s*dy, -s*dx + c*dy


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    yaw: float
    ts_monotonic: float
    state: str


@dataclass
class Order:
    robot_id: str
    component: str
    pickup_node: str
    dropoff_node: str
    paths: tuple[tuple[str, ...], tuple[str, ...]]
    corridors: frozenset[str]
    phase_started_s: float
    eta_s: float
    vda_base: dict
    dropoff_poses: list
    leg: int = 0
    docking_stage: str = 'APPROACH'
    hold_reason: str | None = None
    pose_error_m: float = 0.
    eta_drift_s: float = 0.

    @property
    def complete(self):
        return self.leg == 2


def _segment_distance(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = (0. if dx == dy == 0 else max(0., min(1., ((p[0]-a[0])*dx + (p[1]-a[1])*dy)/(dx*dx+dy*dy))))
    return dist(p, (a[0]+t*dx, a[1]+t*dy))


def _durable_physical(method):
    @wraps(method)
    def apply(self, *args, **kwargs):
        if self._wal is None:
            return method(self, *args, **kwargs)
        with self._lock:
            self._require_recovered()
            prior = self._physical_checkpoint()
            try:
                with self._wal.transaction() as db:
                    revision, _ = self._wal.read(db, 'physical')
                    if revision != self._wal_revision:
                        raise RuntimeError('Physical journal changed. Reopen and reconcile.')
                    self._wal_db = db
                    result = method(self, *args, **kwargs)
                    revision = self._wal.write_physical(db, revision, self._physical_checkpoint())
                self._wal_revision = revision
                return result
            except BaseException:
                self._load_physical(prior)
                raise
            finally:
                self._wal_db = None
    return apply


class PhysicalRobotBridge:
    def __init__(self, nodes, edges, *, clock=monotonic, freshness_s=2., arrival_tolerance_m=.15,
                 corridor_radius_m=.35, max_pose_error_m=.5, max_eta_drift_s=15., nominal_speed_mps=.5,
                 dock_yaws=None, journal_path: str | Path | None = None):
        """Edges are (source, target, resource ID(s), directed), in map coordinates."""
        self._nodes = {k: tuple(p) for k, p in nodes.items()}
        self._neighbors = defaultdict(list)
        self._segments = defaultdict(set)
        for u, v, corridor, directed in edges:
            resources = (corridor,) if isinstance(corridor, str) else tuple(sorted(set(corridor)))
            if u == v or any(n not in self._nodes for n in (u, v)) or not resources or not all(resources):
                raise ValueError('Invalid physical edge endpoints or reservation resources')
            self._neighbors[u].append((v, resources))
            if not directed:
                self._neighbors[v].append((u, resources))
            for resource in resources:
                self._segments[resource].add(tuple(sorted((u, v))))
        self._dock_yaws = dict(dock_yaws or {})
        if (not self._nodes or any(not k or len(p) != 2 or not all(map(isfinite, p)) for k, p in self._nodes.items())
                or any(k not in self._nodes or not isfinite(v) for k, v in self._dock_yaws.items())
                or not 0 < arrival_tolerance_m <= .15 or
                not all(isfinite(v) and v > 0 for v in (freshness_s, corridor_radius_m, max_pose_error_m,
                                                        max_eta_drift_s, nominal_speed_mps))):
            raise ValueError('Invalid HIL geometry or limits')
        self._clock, self._freshness, self._tol = clock, freshness_s, arrival_tolerance_m
        self._corridor_radius, self._max_error = corridor_radius_m, max_pose_error_m
        self._max_eta_drift, self._speed = max_eta_drift_s, nominal_speed_mps
        self._lock = RLock()
        self._calibration = None
        self._poses = {}
        self._orders = {}
        self._disconnect_holds = set()
        self._safety_epoch = 0
        self._leases = {}
        self._occupied_corridors = {}
        self._ledger = {}
        self._journal = []
        self._messages = {}
        self._dock_events = []
        self._wal = DurableWalJournal(journal_path) if journal_path is not None else None
        self._wal_db = None
        self._wal_revision = 0
        self._recovery_required = False
        if self._wal is not None:
            with self._wal.transaction() as db:
                self._wal_revision, saved = self._wal.read(db, 'physical')
                pending = self._wal.non_terminal_dispatches(db)
                if saved is not None:
                    self._load_physical(saved)
                    safety, verified = self._wal.read_physical_safety(db, self._wal_revision, saved)
                    self._disconnect_holds = set(safety['disconnect_holds'])
                    self._safety_epoch = safety['safety_epoch']
                    if not verified:
                        self._fail_closed_safety()
                        self._wal_revision = self._wal.write_physical(db, self._wal_revision,
                                                                     self._physical_checkpoint())
                    self._recovery_required = bool(
                        self._poses or self._leases or self._occupied_corridors or pending or self._disconnect_holds
                    )
                elif pending:
                    self._recovery_required = True

    def _physical_checkpoint(self):
        return deepcopy(dict(
            calibration=asdict(self._calibration) if self._calibration else None,
            poses={robot: asdict(pose) for robot, pose in self._poses.items()},
            orders={key: dict(asdict(order), corridors=sorted(order.corridors))
                    for key, order in self._orders.items()}, leases=self._leases,
            occupied_corridors=self._occupied_corridors,
            disconnect_holds=sorted(self._disconnect_holds), safety_epoch=self._safety_epoch,
            ledger=self._ledger, receipts=self._journal, messages=self._messages, dock_events=self._dock_events))

    def _load_physical(self, saved):
        cal = saved['calibration']
        self._calibration = CalibratedSE2Transform(**cal) if cal else None
        self._poses = {robot: Pose(**row) for robot, row in saved['poses'].items()}
        self._orders = {key: Order(**dict(row, paths=tuple(map(tuple, row['paths'])),
                                          corridors=frozenset(row['corridors'])))
                        for key, row in saved['orders'].items()}
        self._leases, self._ledger = saved['leases'], saved['ledger']
        self._occupied_corridors = dict(saved.get('occupied_corridors') or {})
        self._journal, self._dock_events = saved['receipts'], saved['dock_events']
        self._messages = {mid: (tuple(pair[0]), pair[1]) for mid, pair in saved['messages'].items()}
        if DurableWalJournal.valid_physical_safety(saved):
            self._disconnect_holds = set(saved['disconnect_holds'])
            self._safety_epoch = saved['safety_epoch']
        else:
            epoch = saved.get('safety_epoch')
            self._safety_epoch = epoch if type(epoch) is int and epoch >= 0 else 0
            self._disconnect_holds = set()

    def _fail_closed_safety(self):
        self._disconnect_holds.update(self._poses)
        self._disconnect_holds.update(order.robot_id for order in self._orders.values() if not order.complete)
        self._disconnect_holds.update(occ['robot_id'] for occ in self._occupied_corridors.values())
        self._safety_epoch += 1
        for order in self._orders.values():
            if not order.complete:
                order.hold_reason = 'disconnect_reconciliation_required'

    def _require_unheld(self, robot_id):
        if robot_id in self._disconnect_holds:
            raise RuntimeError(f'Robot {robot_id} is held pending five-domain disconnect reconciliation')

    def _require_recovered(self):
        if self._recovery_required:
            raise RuntimeError('Reconcile all robot poses and active dispatches before admitting traffic')

    def recover_from_journal(self, poses: dict[str, Pose], active_dispatches: dict[str, str | None]):
        """Reconcile fresh occupancy and receiver order IDs while preserving every lease."""
        with self._lock:
            if self._wal is None or self._calibration is None:
                raise RuntimeError('Recovery requires a calibrated durable journal')
            fleet = (
                set(self._poses) | self._disconnect_holds
                | {order.robot_id for order in self._orders.values() if not order.complete}
                | {occ['robot_id'] for occ in self._occupied_corridors.values()}
            )
            if not fleet <= poses.keys() or poses.keys() != active_dispatches.keys():
                raise ValueError('Every known robot requires a pose and a receiver dispatch snapshot')
            now = self._clock()
            for robot, pose in poses.items():
                self._assert_time(pose.ts_monotonic, now)
                if pose.state not in POSE_STATES or not all(map(isfinite, (pose.x, pose.y, pose.yaw))):
                    raise ValueError('Invalid reconciliation pose')
                if pose.state == 'moving' and active_dispatches.get(robot) is None:
                    raise ValueError(f'Moving robot {robot} cannot reconcile with active_dispatches[{robot!r}] is None')
            prior = self._physical_checkpoint()
            try:
                with self._wal.transaction() as db:
                    revision, _ = self._wal.read(db, 'physical')
                    if revision != self._wal_revision:
                        raise RuntimeError('Physical journal changed. Reopen and reconcile.')
                    for row in self._wal.non_terminal_dispatches(db):
                        robot = row['robot_id']
                        mid = row['message_id']
                        order = self._orders.get(row['order_id'])
                        if order is None or order.complete or order.robot_id != robot:
                            raise ValueError('Non-terminal dispatch intent does not match an active order')
                        if row['state'] in {'SENT', 'ACKED'}:
                            reported = active_dispatches.get(robot)
                            if reported is None:
                                raise ValueError(
                                    f'Robot {robot} has {row["state"]} dispatch {mid} in journal '
                                    f'but active_dispatches[{robot!r}] is None'
                                )
                            if reported != mid:
                                raise ValueError(
                                    f'Robot {robot} has {row["state"]} dispatch {mid} in journal '
                                    f'but receiver reported {reported!r}'
                                )
                    for robot, mid in active_dispatches.items():
                        if mid is None:
                            continue
                        entry = self._wal.dispatch(db, mid)
                        order = self._orders.get(entry['order_id'])
                        if (entry['robot_id'] != robot or order is None or order.complete
                                or entry['state'] not in {'SENT', 'ACKED'}):
                            raise ValueError('Unexpected active receiver dispatch')
                        if entry['state'] == 'SENT':
                            self._wal.transition(
                                db, mid, 'SENT', 'ACKED',
                                {'message_id': mid, 'accepted': True, 'reconciled': True,
                                 'validation_tier': VALIDATION_TIER, 'actuation_enabled': False},
                            )
                    self._poses = poses.copy()
                    occupied = self._project()
                    for order_id, order in self._orders.items():
                        if order.complete:
                            continue
                        if any(self._leases.get(c) != order_id for c in order.corridors):
                            raise ValueError('Persisted lease does not match active order')
                        if any(occupied.get(c, set()) - {order.robot_id} for c in order.corridors):
                            raise ValueError('Reconciled occupancy conflicts with a persisted lease')
                        order.phase_started_s = now
                        path = order.paths[order.leg]
                        order.eta_s = now + sum(dist(self._nodes[a], self._nodes[b])
                                                for a, b in zip(path, path[1:])) / self._speed
                        order.docking_stage = 'APPROACH'
                    for corridor in list(self._occupied_corridors):
                        occ_robot = self._occupied_corridors[corridor]['robot_id']
                        if occupied.get(corridor, set()) - {occ_robot}:
                            raise ValueError('Reconciled occupancy conflicts with residual corridor occupancy')
                        if occ_robot not in occupied.get(corridor, set()):
                            del self._occupied_corridors[corridor]
                    revision = self._wal.write_physical(db, self._wal_revision, self._physical_checkpoint())
                self._wal_revision = revision
            except BaseException:
                self._load_physical(prior)
                raise
            self._recovery_required = False
            return self.state()

    @_durable_physical
    def abort_pending_dispatch(self, message_id, *, receiver_active_message_id):
        """Abort an unsent pickup only after fresh, clear occupancy and receiver evidence."""
        if self._wal_db is None:
            raise RuntimeError('Aborting an outbox command requires a durable journal')
        entry = self._wal.dispatch(self._wal_db, message_id)
        order = self._orders[entry['order_id']]
        pose = self._poses[order.robot_id]
        self._assert_time(pose.ts_monotonic, self._clock())
        if (entry['state'] != 'PENDING_SEND' or order.leg != 0 or receiver_active_message_id is not None
                or pose.state != 'stopped'
                or any(self._project().get(c) or self._occupied_corridors.get(c) for c in order.corridors)):
            raise RuntimeError('Abort requires unsent pickup, stopped robot, and clear corridor evidence')
        self._wal.transition(self._wal_db, message_id, 'PENDING_SEND', 'ABORTED')
        for corridor in order.corridors:
            del self._leases[corridor]
        del self._orders[entry['order_id']]

    def send_intent(self, message_id, receiver):
        """Deliver an outbox intent. Uncertain sends require receiver deduplication."""
        with self._lock:
            self._require_recovered()
            if self._wal is None:
                raise RuntimeError('Sending requires a durable outbox')
            prior = self._physical_checkpoint()
            new_revision = self._wal_revision
            held_error = False
            try:
                with self._wal.transaction() as db:
                    revision, _ = self._wal.read(db, 'physical')
                    if revision != self._wal_revision:
                        raise RuntimeError('Physical journal changed. Reopen and reconcile.')
                    entry = self._wal.dispatch(db, message_id)
                    self._require_unheld(entry['robot_id'])
                    if entry['state'] in {'ACKED', 'ARRIVED_COMMITTED'}:
                        return json.loads(entry['acknowledgement'])
                    before_holds = {oid: o.hold_reason for oid, o in self._orders.items()}
                    self._watchdog(self._clock())
                    if {oid: o.hold_reason for oid, o in self._orders.items()} != before_holds:
                        new_revision = self._wal.write_physical(db, revision, self._physical_checkpoint())
                    order = self._orders.get(entry['order_id'])
                    if order is None or order.hold_reason or order.complete:
                        held_error = True
                    elif entry['state'] == 'PENDING_SEND':
                        self._wal.transition(db, message_id, 'PENDING_SEND', 'SENT')
                    elif entry['state'] != 'SENT' or not getattr(receiver, 'deduplicates_message_ids', False):
                        raise RuntimeError('Replay requires receiver deduplication or authoritative reconciliation')
                self._wal_revision = new_revision
            except BaseException:
                self._load_physical(prior)
                raise
            if held_error:
                raise RuntimeError('Physical order is absent, held, or complete')
            raw_ack = receiver.send(json.loads(entry['payload']))
            ack = _normalize_ack(raw_ack, message_id)
            with self._wal.transaction() as db:
                current = self._wal.dispatch(db, message_id)
                if current['state'] == 'SENT':
                    self._wal.transition(db, message_id, 'SENT', 'ACKED', ack)
                else:
                    ack = json.loads(current['acknowledgement'])
            return ack

    @_durable_physical
    def calibrate(self, map_points, world_points, *, max_residual_m=.05):
        with self._lock:
            if any(not o.complete for o in self._orders.values()):
                raise ValueError('Cannot replace calibration with active or held orders')
            if self._leases or self._occupied_corridors:
                raise ValueError('Cannot replace calibration while corridors are leased or occupied')
            if self._calibration is not None and any(self._project().values()):
                raise ValueError('Cannot replace calibration while a robot projects onto a corridor')
            if any(p.state not in {'stopped', 'aligned'} for p in self._poses.values()):
                raise ValueError('Cannot replace calibration while a robot is moving or faulted')
            if self._wal_db is not None and self._wal.non_terminal_dispatches(self._wal_db):
                raise ValueError('Cannot replace calibration with non-terminal dispatch intents in journal')
            candidate = CalibratedSE2Transform.fit(map_points, world_points, max_residual_m=max_residual_m)
            self._calibration = candidate
            self._poses.clear()
            return dict(validation_tier=VALIDATION_TIER, **asdict(candidate))

    def _assert_time(self, ts, now):
        if not isfinite(ts) or not 0 <= now-ts <= self._freshness:
            raise ValueError('Missing, stale, or future monotonic timestamp')

    @_durable_physical
    def reconcile_disconnect(self, robot_id: str, *, vehicle_state: dict, action_states: list[dict],
                             observed_payload: str | None, locked_corridors: set[str] | frozenset[str],
                             wms_expected_payload: str | None, now_monotonic: float | None = None,
                             safety_epoch: int | None = None) -> dict:
        with self._lock:
            now = self._clock() if now_monotonic is None else now_monotonic
            mismatches = []
            if safety_epoch is not None and (type(safety_epoch) is not int or safety_epoch != self._safety_epoch):
                mismatches.append('safety_epoch_mismatch')
            domains = {}
            try:
                x, y, yaw = (float(vehicle_state[k]) for k in ('x', 'y', 'yaw'))
                ts = float(vehicle_state['timestamp'])
                state = vehicle_state['state']
                good = all(map(isfinite, (x, y, yaw, ts, now))) and 0 <= now-ts <= self._freshness and state in {'stopped', 'aligned', 'holding'}
            except (KeyError, TypeError, ValueError):
                good = False; x = y = yaw = 0.
            domains['vehicle_state'] = bool(good)
            if not good: mismatches.append('vehicle_state_unverified')
            ambiguous = any((a.get('actionStatus') in {'RUNNING', 'INITIALIZING', 'RETRIABLE'} and
                             (str(a.get('actionType', '')).lower() in {'pick', 'drop', 'pickup', 'dropoff'} or
                              a.get('actionStatus') != 'PAUSED')) for a in action_states if isinstance(a, dict))
            domains['action_states'] = not ambiguous
            if ambiguous: mismatches.append('action_state_ambiguous')
            payload_ok = observed_payload == wms_expected_payload
            domains['physical_payload'] = payload_ok
            if not payload_ok: mismatches.append('physical_payload_mismatch')
            occupied = set()
            if good and self._calibration is not None:
                xy = self._calibration.world_to_map(x, y)
                for corridor, segments in self._segments.items():
                    if any(_segment_distance(xy, self._nodes[a], self._nodes[b]) <= self._corridor_radius for a, b in segments):
                        occupied.add(corridor)
            held = set()
            for order_id, order in self._orders.items():
                if order.robot_id == robot_id and not order.complete:
                    held.update(order.corridors)
            required = occupied | held
            corridor_ok = required <= set(locked_corridors)
            domains['corridor_leases'] = corridor_ok
            if not corridor_ok: mismatches.append('corridor_lock_mismatch')
            active = [o for o in self._orders.values() if o.robot_id == robot_id and not o.complete]
            custody_ok = all(o.leg == 0 or observed_payload == o.component for o in active)
            domains['mes_wms_state'] = custody_ok
            if not custody_ok: mismatches.append('mes_wms_custody_mismatch')
            self._safety_epoch += 1
            if mismatches:
                self._disconnect_holds.add(robot_id)
                for order in active: order.hold_reason = 'disconnect_reconciliation_required'
                return dict(reconciled=False, can_redispatch=False, mismatches=mismatches, domains=domains,
                            safety_epoch=self._safety_epoch)
            self._disconnect_holds.discard(robot_id)
            for order in active:
                if order.hold_reason == 'disconnect_reconciliation_required':
                    order.hold_reason = None
            self._journal.append(dict(event='disconnect_reconciled', robot_id=robot_id, timestamp=now,
                                      payload=observed_payload, corridors=sorted(required)))
            return dict(reconciled=True, can_redispatch=True, mismatches=[], domains=domains,
                        safety_epoch=self._safety_epoch)

    def _project(self):
        projections = defaultdict(set)
        for robot, pose in self._poses.items():
            xy = self._calibration.world_to_map(pose.x, pose.y)
            for corridor, segments in self._segments.items():
                if any(_segment_distance(xy, self._nodes[a], self._nodes[b]) <= self._corridor_radius
                       for a, b in segments):
                    projections[corridor].add(robot)
        return projections

    def _record_dock(self, order_id, order, stage):
        if order.docking_stage != stage:
            order.docking_stage = stage
            self._dock_events.append(dict(order_id=order_id, stage=stage, leg=order.leg))

    def _watchdog(self, now):
        projected = self._project() if self._calibration else {}
        for order_id, order in self._orders.items():
            if order.complete or order.hold_reason:
                continue
            pose = self._poses[order.robot_id]
            xy = self._calibration.world_to_map(pose.x, pose.y)
            path = order.paths[order.leg]
            order.pose_error_m = min((_segment_distance(xy, self._nodes[a], self._nodes[b])
                                      for a, b in zip(path, path[1:])), default=dist(xy, self._nodes[path[0]]))
            order.eta_drift_s = max(0., now-order.eta_s)
            if now - pose.ts_monotonic > self._freshness:
                order.hold_reason = 'COMMS_TIMEOUT'
            elif pose.state in {'holding', 'fault'}:
                order.hold_reason = 'ROBOT_NOT_READY'
            elif any(self._leases.get(c) not in (None, order_id) and order.robot_id in robots
                     for c, robots in projected.items()) or any(
                         projected.get(c, set()) - {order.robot_id} for c in order.corridors) or any(
                             (occ := self._occupied_corridors.get(c)) is not None
                             and occ['robot_id'] != order.robot_id and order.robot_id in robots
                             for c, robots in projected.items()):
                order.hold_reason = 'CORRIDOR_OCCUPANCY_MISMATCH'
            elif order.pose_error_m > self._max_error or order.eta_drift_s > self._max_eta_drift:
                order.hold_reason = 'EXECUTION_DRIFT'

    @_durable_physical
    def ingest_pose(self, robot_id, x, y, yaw, ts_monotonic, state):
        with self._lock:
            if self._calibration is None:
                raise ValueError('Calibration is required before pose ingestion')
            if not robot_id or state not in POSE_STATES or not all(map(isfinite, (x, y, yaw))):
                raise ValueError('Invalid robot pose or state')
            now = self._clock()
            self._watchdog(now)  # A new sample must not mask a lapse in communications.
            self._assert_time(ts_monotonic, now)
            past = self._poses.get(robot_id)
            if past and ts_monotonic <= past.ts_monotonic:
                return dict(accepted=False, reason='NON_MONOTONIC_POSE')
            pose = Pose(x, y, yaw, ts_monotonic, state)
            self._poses[robot_id] = pose
            self._watchdog(now)
            projected = self._project()
            for corridor in [c for c, occ in self._occupied_corridors.items() if occ['robot_id'] == robot_id]:
                if robot_id not in projected.get(corridor, set()):
                    del self._occupied_corridors[corridor]
            for order_id, order in self._orders.items():
                if order.robot_id != robot_id or order.complete or order.hold_reason:
                    continue
                goal = order.paths[order.leg][-1]
                xy = self._calibration.world_to_map(x, y)
                if ts_monotonic <= order.phase_started_s or dist(xy, self._nodes[goal]) > self._tol:
                    if order.docking_stage != 'DEPART':
                        self._record_dock(order_id, order, 'APPROACH')
                    continue
                if order.docking_stage in {'APPROACH', 'DEPART'}:
                    self._record_dock(order_id, order, 'ALIGN')
                desired_yaw = self._dock_yaws.get(goal)
                err = 0. if desired_yaw is None else yaw - self._calibration.yaw - desired_yaw
                aligned = state == 'aligned' and abs(atan2(sin(err), cos(err))) <= .15
                self._record_dock(order_id, order, 'HANDOFF_CONFIRM' if aligned else 'ALIGN')
            return dict(accepted=True, validation_tier=VALIDATION_TIER)

    def _path(self, source, target):
        heap, seen = [(0., (source,), ())], set()
        while heap:
            cost, path, resources = heappop(heap)
            node = path[-1]
            if node == target:
                return path, resources, cost
            if node not in seen:
                seen.add(node)
                for nxt, route_resources in self._neighbors[node]:
                    if nxt not in seen:
                        heappush(heap, (cost + dist(self._nodes[node], self._nodes[nxt]), (*path, nxt),
                                        (*resources, *route_resources)))
        raise ValueError('No directed map route connects the requested nodes')

    def _dedup(self, message_id, fingerprint):
        if not message_id:
            raise ValueError('A nonempty message_id is required')
        if message_id in self._messages:
            saved, result = self._messages[message_id]
            if saved != fingerprint:
                raise ValueError('message_id is already bound to a different request')
            return deepcopy(result)
        return None

    @_durable_physical
    def dispatch_a_to_b(self, robot_id, pickup_node, dropoff_node, order_id, component, message_id):
        with self._lock:
            self._require_unheld(robot_id)
            fingerprint = ('dispatch', robot_id, pickup_node, dropoff_node, order_id, component)
            if (prior := self._dedup(message_id, fingerprint)) is not None:
                return prior
            if (not order_id or order_id in self._orders or component not in PAYLOAD_UNITS or
                    pickup_node == dropoff_node or any(n not in self._nodes for n in (pickup_node, dropoff_node))):
                raise ValueError('Expected a new order, valid component, and distinct known nodes')
            now = self._clock()
            self._watchdog(now)
            pose = self._poses.get(robot_id)
            if not pose or pose.state not in {'stopped', 'aligned'}:
                raise ValueError('Dispatch requires a stopped robot with fresh telemetry')
            self._assert_time(pose.ts_monotonic, now)
            if any(o.robot_id == robot_id and not o.complete for o in self._orders.values()):
                raise ValueError('Robot already has an active order')
            xy = self._calibration.world_to_map(pose.x, pose.y)
            source = min(self._nodes, key=lambda n: (dist(xy, self._nodes[n]), n))
            if dist(xy, self._nodes[source]) > self._tol:
                raise ValueError('Dispatch pose must be at a registered map node')
            ingress, empty, elapsed = self._path(source, pickup_node)
            loaded, carrying, _ = self._path(pickup_node, dropoff_node)
            corridors = frozenset((*empty, *carrying))
            projections = self._project()
            if any(c in self._leases
                   or (c in self._occupied_corridors and self._occupied_corridors[c]['robot_id'] != robot_id)
                   or projections.get(c, set()) - {robot_id}
                   for c in corridors):
                raise ValueError('A required corridor is reserved or occupied')
            path = ingress + loaded[1:]
            stamp = _ros_stamp(now)
            vda_nodes, nav_poses = [], []
            for index, node in enumerate(path):
                x, y = self._calibration.map_to_world(*self._nodes[node])
                yaw = self._dock_yaws.get(node, 0.) + self._calibration.yaw
                vda_nodes.append(dict(nodeId=node, sequenceId=2*index, released=index < len(ingress), actions=[],
                                      nodePosition=dict(x=x, y=y, theta=yaw, mapId='world')))
                nav_poses.append(dict(header=dict(stamp=dict(stamp), frame_id='world'),
                                      pose=dict(position=dict(x=x, y=y, z=0.),
                                                orientation=dict(x=0., y=0., z=sin(yaw/2), w=cos(yaw/2)))))
            vda_edges = [dict(edgeId=f'{a}->{b}', sequenceId=2*i+1, released=i < len(ingress)-1, startNodeId=a,
                              endNodeId=b, actions=[]) for i, (a, b) in enumerate(zip(path, path[1:]))]
            result = dict(validation_tier=VALIDATION_TIER, actuation_enabled=False, order_id=order_id,
                          component=component, message_id=message_id,
                          vda5050=dict(headerId=len(self._messages), timestamp=datetime.now(timezone.utc).isoformat(),
                                       version='2.0.0', manufacturer='HIL', serialNumber=robot_id,
                                       orderId=order_id, orderUpdateId=0, nodes=vda_nodes, edges=vda_edges),
                          nav2=dict(action='NavigateThroughPoses', poses=nav_poses[:len(ingress)], phase='PICKUP'))
            self._orders[order_id] = Order(robot_id, component, pickup_node, dropoff_node, (ingress, loaded),
                                           corridors, now, now + elapsed/self._speed, result['vda5050'],
                                           nav_poses[len(ingress):])
            for c in corridors:
                self._occupied_corridors.pop(c, None)
            self._leases.update(dict.fromkeys(corridors, order_id))
            self._dock_events.append(dict(order_id=order_id, stage='APPROACH', leg=0))
            if self._wal_db is not None:
                self._wal.enqueue(self._wal_db, result)
            self._messages[message_id] = fingerprint, result
            return deepcopy(result)

    @_durable_physical
    def confirm_arrival(self, order_id, robot_id, node_id, ts_monotonic, message_id):
        with self._lock:
            self._require_unheld(robot_id)
            fingerprint = ('arrival', order_id, robot_id, node_id, ts_monotonic)
            if (prior := self._dedup(message_id, fingerprint)) is not None:
                return prior
            order = self._orders.get(order_id)
            if order is None or order.robot_id != robot_id:
                raise ValueError('Order and robot do not match')
            # Replay under a fresh message ID also cannot commit a prior phase.
            if order.complete or order.leg == 1 and node_id == order.pickup_node:
                return dict(accepted=False, reason='ALREADY_CONFIRMED')
            now = self._clock()
            self._watchdog(now)
            pose = self._poses[robot_id]
            self._assert_time(ts_monotonic, now)
            self._assert_time(pose.ts_monotonic, now)
            if (order.hold_reason or node_id != order.paths[order.leg][-1]
                    or order.docking_stage != 'HANDOFF_CONFIRM' or
                    not order.phase_started_s < pose.ts_monotonic <= ts_monotonic or
                    dist((pose.x, pose.y), self._calibration.map_to_world(*self._nodes[node_id])) > self._tol):
                raise ValueError('Arrival requires fresh matched stopped/aligned evidence at the current dock')
            picked = order.leg == 0
            if self._wal_db is not None:
                phase = 0 if picked else 1
                command_id = next(mid for mid, (_, outcome) in self._messages.items()
                                  if outcome.get('order_id') == order_id
                                  and outcome.get('vda5050', {}).get('orderUpdateId') == phase)
                self._wal.transition(self._wal_db, command_id, 'ACKED', 'ARRIVED_COMMITTED')
            holder = f'robot:{robot_id}' if picked else f'bay:{node_id}'
            receipt = dict(order_id=order_id, robot_id=robot_id, node_id=node_id, holder=holder,
                           component=order.component, ts_monotonic=ts_monotonic, message_id=message_id,
                           wms_status='IN_TRANSIT' if picked else 'RECEIVED')
            self._ledger[order_id] = receipt
            self._journal.append(receipt)
            self._record_dock(order_id, order, 'DEPART')
            order.leg += 1
            order.phase_started_s = ts_monotonic
            if picked:
                path = order.paths[1]
                order.eta_s = ts_monotonic + sum(dist(self._nodes[a], self._nodes[b]) for a, b in zip(path, path[1:]))/self._speed
            else:
                projected = self._project()
                for c in order.corridors:
                    del self._leases[c]
                    if robot_id in projected.get(c, set()):
                        self._occupied_corridors[c] = dict(
                            robot_id=robot_id, order_id=order_id, owner=f'exit:{robot_id}:{order_id}',
                        )
            result = dict(accepted=True, validation_tier=VALIDATION_TIER, actuation_enabled=False, **receipt)
            if picked:
                # Release the loaded horizon only after the pickup has been observed.
                vda = deepcopy(order.vda_base)
                vda.update(headerId=len(self._messages), timestamp=datetime.now(timezone.utc).isoformat(), orderUpdateId=1)
                for item in (*vda['nodes'], *vda['edges']):
                    item['released'] = True
                dropoff_poses = deepcopy(order.dropoff_poses)
                stamp = _ros_stamp(ts_monotonic)
                for pose_item in dropoff_poses:
                    pose_item['header']['stamp'] = dict(stamp)
                result.update(vda5050=vda, nav2=dict(action='NavigateThroughPoses', poses=dropoff_poses,
                                                    phase='DROPOFF'))
                if self._wal_db is not None:
                    self._wal.enqueue(self._wal_db, result)
            self._messages[message_id] = fingerprint, result
            return deepcopy(result)

    @_durable_physical
    def _persist_watchdog(self, now):
        self._watchdog(now)

    @_durable_physical
    def poll_watchdog(self):
        """Run the safety watchdog durably and return the updated bridge state."""
        with self._lock:
            now = self._clock()
            self._watchdog(now)
            return self._snapshot_state(now)

    def _snapshot_state(self, now):
        inventory = defaultdict(Counter)
        for receipt in self._ledger.values():
            if receipt['wms_status'] == 'RECEIVED':
                inventory[receipt['node_id']][receipt['component']] += 1
        return deepcopy(dict(validation_tier=VALIDATION_TIER, actuation_enabled=False, now_monotonic=now,
            recovery_required=self._recovery_required,
            disconnect_holds=sorted(self._disconnect_holds), safety_epoch=self._safety_epoch,
            calibration=asdict(self._calibration) if self._calibration else None,
            poses={r: dict(**asdict(p), stale=now-p.ts_monotonic > self._freshness) for r, p in self._poses.items()},
            orders={i: dict(robot_id=o.robot_id, complete=o.complete, docking_stage=o.docking_stage,
                            leg=o.leg, hold_reason=o.hold_reason, pose_error_m=o.pose_error_m,
                            eta_drift_s=o.eta_drift_s, recovery=(None if not o.hold_reason else
                                'PRESERVE_CUSTODY_AND_LEASES' if o.leg else 'REQUIRE_STOP_PROOF_BEFORE_REPLAN'))
                    for i, o in self._orders.items()},
            reservations=self._leases,
            occupied_corridors={c: occ['owner'] for c, occ in self._occupied_corridors.items()},
            corridor_poses={c: sorted(rs) for c, rs in (self._project() if self._calibration else {}).items()},
            custody={i: r['holder'] for i, r in self._ledger.items()},
            inventory_at_bay={n: dict(items) for n, items in inventory.items()},
            wms_transactions=self._journal, dock_events=self._dock_events))

    def state(self):
        with self._lock:
            now = self._clock()
            if not self._recovery_required:
                if self._wal is None:
                    self._watchdog(now)
                elif any(not o.complete and not o.hold_reason for o in self._orders.values()):
                    prior = self._physical_checkpoint()
                    before_holds = {oid: o.hold_reason for oid, o in self._orders.items()}
                    self._watchdog(now)
                    if {oid: o.hold_reason for oid, o in self._orders.items()} != before_holds:
                        self._load_physical(prior)
                        self._persist_watchdog(now)
            return self._snapshot_state(now)


PhysicalClosedLoopBridge = PhysicalRobotBridge


def _object(**fields):
    return dict(type='object', properties=fields, required=list(fields), additionalProperties=False)


def _array(items, minimum=0):
    return dict(type='array', items=items, minItems=minimum)


_TEXT = dict(type='string', minLength=1)
_NUMBER = dict(type='number')
_UINT = dict(type='integer', minimum=0, maximum=4294967295)
_STAMP = _object(sec=_UINT, nanosec=dict(type='integer', minimum=0, maximum=999999999))
_BOOL = dict(type='boolean')
_TIME = dict(type='string', format='date-time')
_EMPTY = dict(type='array', maxItems=0)
_COORDS = _object(x=_NUMBER, y=_NUMBER, z=_NUMBER)
_POSE = _object(header=_object(stamp=_STAMP, frame_id=_TEXT),
                pose=_object(position=_COORDS, orientation=_object(x=_NUMBER, y=_NUMBER, z=_NUMBER, w=_NUMBER)))
_VDA_HEADER = dict(headerId=_UINT, timestamp=_TIME, version=dict(enum=['2.0.0', '2.1.0', '3.0.0', '3.0.1']),
                   manufacturer=_TEXT, serialNumber=_TEXT, orderId=_TEXT, orderUpdateId=_UINT)
_NODE = _object(nodeId=_TEXT, sequenceId=_UINT, released=_BOOL, actions=_EMPTY,
                nodePosition=_object(x=_NUMBER, y=_NUMBER, theta=_NUMBER, mapId=_TEXT))
_EDGE = _object(edgeId=_TEXT, sequenceId=_UINT, released=_BOOL, startNodeId=_TEXT, endNodeId=_TEXT, actions=_EMPTY)
_NODE_STATE = _object(nodeId=_TEXT, sequenceId=_UINT, released=_BOOL)
_EDGE_STATE = _object(edgeId=_TEXT, sequenceId=_UINT, released=_BOOL)

# nav2_goal models the HIL envelope carrying ROS 2 NavigateThroughPoses.Goal poses
# (geometry_msgs/PoseStamped with header.stamp and header.frame_id) plus bridge action/phase.
WIRE_SCHEMAS = {
    'vda_order': dict(type='object', properties=dict(**_VDA_HEADER, nodes=_array(_NODE, 1), edges=_array(_EDGE), zoneSet=dict(type='object', properties=dict(zoneSetId=_TEXT, zones=_array(_TEXT), releaseLossBehavior=dict(enum=['stop','continue','evacuate'])), required=['zoneSetId','zones'], additionalProperties=False), releaseLossBehavior=dict(enum=['stop','continue','evacuate'])), required=list(_VDA_HEADER)+['nodes','edges'], additionalProperties=False),
    'vda_state': _object(**_VDA_HEADER, lastNodeId=_TEXT, lastNodeSequenceId=_UINT, driving=_BOOL,
                         nodeStates=_array(_NODE_STATE), edgeStates=_array(_EDGE_STATE), actionStates=_array(dict(type='object', additionalProperties=True)),
                         errors=_array(dict(type='object', additionalProperties=True)), errorLevel=dict(enum=['WARNING','FATAL','CRITICAL','URGENT']), batteryState=_object(batteryCharge=dict(type='number', minimum=0, maximum=100),
                                                          charging=_BOOL), operatingMode=dict(const='AUTOMATIC'),
                         safetyState=_object(eStop=dict(const='NONE'), fieldViolation=_BOOL)),
    'nav2_goal': _object(action=dict(const='NavigateThroughPoses'), poses=_array(_POSE, 1),
                         phase=dict(enum=['PICKUP', 'DROPOFF'])),
    'nav2_feedback': _object(current_pose=_POSE, distance_remaining=dict(type='number', minimum=0),
                             number_of_poses_remaining=_UINT, number_of_recoveries=_UINT,
                             navigation_time=_STAMP, estimated_time_remaining=_STAMP),
}
WIRE_SCHEMAS['vda_state']['required'].remove('errorLevel')


def _wire_format_checker():
    from jsonschema import FormatChecker

    checker = FormatChecker()

    @checker.checks('date-time')
    def _is_strict_rfc3339(value):
        if not isinstance(value, str) or not _RFC3339_RE.match(value):
            return False
        normalized = value[:-1] + '+00:00' if value[-1] in {'Z', 'z'} else value
        try:
            datetime.fromisoformat(normalized)
        except ValueError:
            return False
        return True

    return checker


def decode_wire(kind, wire):
    from jsonschema import Draft202012Validator

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate wire object key')
        return obj

    data = json.loads(wire, object_pairs_hook=unique)
    canonical_json(data)  # Reject infinities, including exponent overflow.
    Draft202012Validator(WIRE_SCHEMAS[kind], format_checker=_wire_format_checker()).validate(data)
    if kind == 'vda_order':
        nodes, edges = data['nodes'], data['edges']
        if (len(edges) != len(nodes) - 1 or not nodes[0]['released']
                or any(n['sequenceId'] != 2 * i for i, n in enumerate(nodes))
                or any(edge['sequenceId'] != 2 * i + 1 or edge['startNodeId'] != nodes[i]['nodeId']
                       or edge['endNodeId'] != nodes[i + 1]['nodeId']
                       or edge['released'] != nodes[i + 1]['released']
                       or nodes[i + 1]['released'] and not nodes[i]['released'] for i, edge in enumerate(edges))):
            raise ValueError('Discontinuous VDA order or invalid base/horizon boundary')
    return data


def encode_wire(kind, message):
    wire = canonical_json(message).encode('utf-8')
    decode_wire(kind, wire)
    return wire


class MockWireBroker:
    """Deterministic local wire receiver with persistent identity for the life of the broker."""
    deduplicates_message_ids = True

    def __init__(self):
        self._received = {}
        self.wire = []

    def send(self, command):
        mid = command['message_id']
        order_bytes = encode_wire('vda_order', command['vda5050'])
        goal_bytes = encode_wire('nav2_goal', command['nav2'])
        if mid in self._received:
            if self._received[mid] != (order_bytes, goal_bytes):
                raise ValueError('Receiver message_id payload mismatch')
        else:
            order = decode_wire('vda_order', order_bytes)
            goal = decode_wire('nav2_goal', goal_bytes)
            last = next(node for node in reversed(order['nodes']) if node['released'])
            state = {key: order[key] for key in _VDA_HEADER}
            state.update(lastNodeId=last['nodeId'], lastNodeSequenceId=last['sequenceId'], driving=False,
                         nodeStates=[{key: n[key] for key in _NODE_STATE['required']} for n in order['nodes'] if not n['released']],
                         edgeStates=[{key: e[key] for key in _EDGE_STATE['required']} for e in order['edges'] if not e['released']],
                         actionStates=[], errors=[], batteryState=dict(batteryCharge=100, charging=False),
                         operatingMode='AUTOMATIC', safetyState=dict(eStop='NONE', fieldViolation=False))
            zero = dict(sec=0, nanosec=0)
            feedback = dict(current_pose=goal['poses'][-1], distance_remaining=0, number_of_poses_remaining=0,
                            number_of_recoveries=0, navigation_time=zero, estimated_time_remaining=zero)
            reply = (encode_wire('vda_state', state), encode_wire('nav2_feedback', feedback))
            self._received[mid] = order_bytes, goal_bytes
            self.wire.append((mid, order_bytes, goal_bytes, *reply))
        return dict(message_id=mid, accepted=True, validation_tier=VALIDATION_TIER)
