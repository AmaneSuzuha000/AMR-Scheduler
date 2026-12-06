"""In-process SCOUT/ROS 2/VDA 5050 HIL contract. No hardware I/O or actuation.

Poses and confirmations must share the bridge host's monotonic time domain.
Leases are deliberately exclusive and conservative. A hold is latched; a stale
robot never silently frees an occupied corridor or loses its material.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from heapq import heappop, heappush
from math import atan2, cos, dist, isfinite, sin
from threading import RLock
from time import monotonic

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS

VALIDATION_TIER = 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
POSE_STATES = frozenset({'moving', 'stopped', 'aligned', 'holding', 'fault'})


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


class PhysicalRobotBridge:
    def __init__(self, nodes, edges, *, clock=monotonic, freshness_s=2., arrival_tolerance_m=.15,
                 corridor_radius_m=.35, max_pose_error_m=.5, max_eta_drift_s=15., nominal_speed_mps=.5,
                 dock_yaws=None):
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
        self._leases = {}
        self._ledger = {}
        self._journal = []
        self._messages = {}
        self._dock_events = []

    def calibrate(self, map_points, world_points, *, max_residual_m=.05):
        with self._lock:
            if any(not o.complete for o in self._orders.values()):
                raise ValueError('Cannot replace calibration with active or held orders')
            candidate = CalibratedSE2Transform.fit(map_points, world_points, max_residual_m=max_residual_m)
            self._calibration = candidate
            self._poses.clear()
            return dict(validation_tier=VALIDATION_TIER, **asdict(candidate))

    def _assert_time(self, ts, now):
        if not isfinite(ts) or not 0 <= now-ts <= self._freshness:
            raise ValueError('Missing, stale, or future monotonic timestamp')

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
                         projected.get(c, set()) - {order.robot_id} for c in order.corridors):
                order.hold_reason = 'CORRIDOR_OCCUPANCY_MISMATCH'
            elif order.pose_error_m > self._max_error or order.eta_drift_s > self._max_eta_drift:
                order.hold_reason = 'EXECUTION_DRIFT'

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

    def dispatch_a_to_b(self, robot_id, pickup_node, dropoff_node, order_id, component, message_id):
        with self._lock:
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
            if any(c in self._leases or projections.get(c, set()) - {robot_id} for c in corridors):
                raise ValueError('A required corridor is reserved or occupied')
            path = ingress + loaded[1:]
            vda_nodes, nav_poses = [], []
            for index, node in enumerate(path):
                x, y = self._calibration.map_to_world(*self._nodes[node])
                yaw = self._dock_yaws.get(node, 0.) + self._calibration.yaw
                vda_nodes.append(dict(nodeId=node, sequenceId=2*index, released=index < len(ingress), actions=[],
                                      nodePosition=dict(x=x, y=y, theta=yaw, mapId='world')))
                nav_poses.append(dict(header=dict(frame_id='world'), pose=dict(position=dict(x=x, y=y, z=0.),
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
            self._leases.update(dict.fromkeys(corridors, order_id))
            self._dock_events.append(dict(order_id=order_id, stage='APPROACH', leg=0))
            self._messages[message_id] = fingerprint, result
            return deepcopy(result)

    def confirm_arrival(self, order_id, robot_id, node_id, ts_monotonic, message_id):
        with self._lock:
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
                for c in order.corridors:
                    del self._leases[c]
            result = dict(accepted=True, validation_tier=VALIDATION_TIER, actuation_enabled=False, **receipt)
            if picked:
                # Release the loaded horizon only after the pickup has been observed.
                vda = deepcopy(order.vda_base)
                vda.update(headerId=len(self._messages), timestamp=datetime.now(timezone.utc).isoformat(), orderUpdateId=1)
                for item in (*vda['nodes'], *vda['edges']):
                    item['released'] = True
                result.update(vda5050=vda, nav2=dict(action='NavigateThroughPoses', poses=order.dropoff_poses,
                                                    phase='DROPOFF'))
            self._messages[message_id] = fingerprint, result
            return deepcopy(result)

    def state(self):
        with self._lock:
            now = self._clock()
            self._watchdog(now)
            inventory = defaultdict(Counter)
            for receipt in self._ledger.values():
                if receipt['wms_status'] == 'RECEIVED':
                    inventory[receipt['node_id']][receipt['component']] += 1
            return deepcopy(dict(validation_tier=VALIDATION_TIER, actuation_enabled=False, now_monotonic=now,
                calibration=asdict(self._calibration) if self._calibration else None,
                poses={r: dict(**asdict(p), stale=now-p.ts_monotonic > self._freshness) for r, p in self._poses.items()},
                orders={i: dict(robot_id=o.robot_id, complete=o.complete, docking_stage=o.docking_stage,
                                leg=o.leg, hold_reason=o.hold_reason, pose_error_m=o.pose_error_m,
                                eta_drift_s=o.eta_drift_s, recovery=(None if not o.hold_reason else
                                    'PRESERVE_CUSTODY_AND_LEASES' if o.leg else 'REQUIRE_STOP_PROOF_BEFORE_REPLAN'))
                        for i, o in self._orders.items()},
                reservations=self._leases, corridor_poses={c: sorted(rs) for c, rs in
                                                             (self._project() if self._calibration else {}).items()},
                custody={i: r['holder'] for i, r in self._ledger.items()},
                inventory_at_bay={n: dict(items) for n, items in inventory.items()},
                wms_transactions=self._journal, dock_events=self._dock_events))
