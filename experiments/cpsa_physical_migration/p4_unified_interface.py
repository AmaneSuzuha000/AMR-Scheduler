"""P4: Unified Dual-Fidelity Transport Interface (`Discrete` <-> `Continuous P3.1`).

Exposes one strict abstract transport contract (`UnifiedTransportBackend`):
  - `SubmitTransportTask(task)`
  - `QueryETA(task_id)`
  - `QueryOccupancy(window)`
  - `QueryExecutionCommitment(entity_id)`
  - `ReceiveExecutionEvent(max_events)`

Connected symmetrically to BOTH:
  - `DiscreteTransportBackend`: wraps frozen `amr_sched.simulation.Simulator` (`dt=1.0 s`),
  - `P31PhysicalTransportBackend`: wraps verified `P3_1_PhysicalRecoverySim` (`L0-L3`
    selective physical recovery, corner-safe polyline tracking, decoupled bay capacity,
    no silent `empty_rt` overrides).

Guarantees de-confounded cross-fidelity evaluation:
  - Identical `UnifiedTaskSpec` & `UnifiedRobotSpec` inputs,
  - Symmetric `enforce_dispatch_time` enforcement on fixed schedule replay,
  - ZERO round-robin task stealing for unassigned tasks (`assigned_agv is None`),
  - Normalized `UnifiedBackendResult` telemetry + explicit right-censoring accounting.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
import math
import pathlib
import sys
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.allocation.base import AllocationStrategy
from amr_sched.allocation.rule_based import RuleBasedAllocator
from amr_sched.entities import Agv, AgvState, Task, TaskPriority, TaskStatus
from amr_sched.network import Network
from amr_sched.planners.rust_spacetime_astar import (
    RustSpaceTimeAStarPlanner,
    is_rust_planner_available,
)
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from amr_sched.simulation import SimulationConfig, Simulator
from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.foundation_audit.execution_interface import (
    UnifiedBackendResult,
    UnifiedLegRecord,
    UnifiedRobotSpec,
    UnifiedTaskSpec,
    _FixedDispatchAllocator,
    _parse_policy_rule,
    _shortest_path_length_m,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import (
    ContTask,
    MetricMap,
    RobotContinuousState,
)
from tools.live_bridge.fleet_config import point_execution_network


@dataclass(frozen=True)
class ETAResponse:
    """Backend-agnostic transport ETA & liveness response."""

    task_id: str
    status: str  # "pending" | "assigned" | "to_pickup" | "loading" | "to_dropoff" | "completed" | "unassigned" | "unknown"
    robot_id: str | None
    phase: str
    planned_eta_s: float | None
    expected_remaining_s: float
    slack_s: float | None
    is_delayed: bool
    is_physically_blocked: bool
    confidence: float
    backend: str


@dataclass(frozen=True)
class OccupancySnapshot:
    """Backend-agnostic spacetime occupancy snapshot across `[t0, t1)`."""

    t_s: float
    window_s: tuple[float, float]
    busy_robots: int
    idle_robots: int
    node_reservations: dict[str, tuple[str, ...]]
    bay_occupants: dict[str, tuple[str, ...]]
    hazard_edges: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class CommitmentState:
    """Committed robot/task execution state at query instant."""

    entity_id: str
    robot_id: str | None
    task_id: str | None
    phase: str
    physical_node: str
    route_nodes: tuple[str, ...]
    reserved_until_s: float
    stalled_s: float
    recovery_mode: str  # "nominal" | "L1_slack" | "L2_reroute" | "L3_sidestep" | "blocked" | "idle"
    shield_active: bool


@dataclass(frozen=True)
class ExecutionEvent:
    """Causal execution telemetry event emitted by either backend."""

    seq: int
    t_s: float
    event_type: str  # "TASK_SUBMITTED" | "TASK_DISPATCHED" | "PICKUP_DONE" | "TASK_COMPLETED" | "L2_REROUTE" | "L3_SIDESTEP" | "PHYSICAL_BLOCKED" | "COLLISION"
    robot_id: str | None
    task_id: str | None
    detail: str = ""


class UnifiedTransportBackend(ABC):
    """Unified dual-fidelity transport execution & coordination interface."""

    backend_name: str

    @abstractmethod
    def SubmitTransportTask(self, task: UnifiedTaskSpec) -> str:
        """Register or dynamically submit a transport task and return its `task_id`."""

    @abstractmethod
    def QueryETA(self, task_id: str) -> ETAResponse:
        """Query backend-consistent ETA, delay, and physical block status for `task_id`."""

    @abstractmethod
    def QueryOccupancy(self, window: tuple[float, float] | None = None) -> OccupancySnapshot:
        """Query spacetime node reservations and bay occupancy across `window` seconds."""

    @abstractmethod
    def QueryExecutionCommitment(self, entity_id: str) -> CommitmentState:
        """Query active execution commitment for a `robot_id` or `task_id`."""

    @abstractmethod
    def ReceiveExecutionEvent(self, max_events: int | None = None) -> list[ExecutionEvent]:
        """Pop queued execution events in causal chronological order."""

    @abstractmethod
    def step_until(self, target_t_s: float) -> bool:
        """Advance backend execution to `>= target_t_s` or episode termination; return `running`."""

    @abstractmethod
    def run(self) -> UnifiedBackendResult:
        """Run until completion or horizon and return normalized `UnifiedBackendResult`."""


class DiscreteTransportBackend(UnifiedTransportBackend):
    """P4 UnifiedTransportBackend adapter over frozen `amr_sched.simulation.Simulator`."""

    backend_name = "discrete"

    def __init__(
        self,
        scenario_id: str,
        network: Network,
        tasks: list[UnifiedTaskSpec],
        robots: list[UnifiedRobotSpec],
        *,
        policy: str = "fifo+greedy",
        dt: float = 1.0,
        horizon_s: float = 500.0,
        seed: int = 0,
        reservation_window: int = 1,
        point_execution: bool = True,
        fixed_dispatches: bool = False,
        enforce_dispatch_time: bool = True,
        use_rust: bool = True,
        extra_service_s: float = 0.0,
    ) -> None:
        self.scenario_id = str(scenario_id)
        self.dt = float(dt)
        self.horizon_s = float(horizon_s)
        self.seed = int(seed)
        self.policy = str(policy)
        self.fixed_dispatches = bool(fixed_dispatches)
        self.enforce_dispatch_time = bool(enforce_dispatch_time)
        self.extra_service_s = float(extra_service_s)
        self._eff_net = point_execution_network(network) if point_execution else network
        self._robots_spec = list(robots)
        self._task_specs: dict[str, UnifiedTaskSpec] = {}
        self._submitted_order: list[UnifiedTaskSpec] = []
        self._due_map_s: dict[str, float] = {}
        self._len_cache: dict[tuple[str, str], float] = {}
        self._events: deque[ExecutionEvent] = deque()
        self._event_seq: int = 0
        self._finished: bool = False

        max_spd = max((float(r.max_speed) for r in robots), default=1.0)
        mean_load = float(np.mean([r.load_s for r in robots])) if robots else 2.0
        mean_unload = float(np.mean([r.unload_s for r in robots])) if robots else 0.0
        max_steps = max(10, int(math.ceil(self.horizon_s / self.dt)))

        agv_objs = [
            Agv(
                agv_id=r.robot_id,
                max_speed=float(r.max_speed),
                start_node=r.start_node,
                load_time=float(r.load_s + self.extra_service_s),
                unload_time=float(r.unload_s),
            )
            for r in robots
        ]
        self._assign_map: dict[str, str] = {}
        self._dispatch_step_map: dict[str, int] = {}
        self._queue_order_map: dict[str, int] = {}
        per_agv_queues: dict[str, list[str]] = {}
        task_objs: list[Task] = []

        for t in sorted(tasks, key=lambda x: (x.queue_order, x.release_s, x.task_id)):
            t_obj = self._register_task_spec(t, min_step=0)
            task_objs.append(t_obj)
            if t.assigned_agv is not None:
                per_agv_queues.setdefault(str(t.assigned_agv), []).append(t.task_id)

        if self.fixed_dispatches:
            allocator: AllocationStrategy = _FixedDispatchAllocator(
                self._assign_map, self._dispatch_step_map, self._queue_order_map
            )
        else:
            disp_rule, assign_alg = _parse_policy_rule(self.policy)
            allocator = RuleBasedAllocator(disp_rule, assign_alg)

        if use_rust and is_rust_planner_available():
            planner = RustSpaceTimeAStarPlanner(max_speed=max_spd, dt=self.dt, max_expansions=6_000)
        else:
            planner = SpaceTimeAStarPlanner(max_speed=max_spd, dt=self.dt, max_expansions=6_000)

        cfg = SimulationConfig(
            dt=self.dt,
            max_steps=max_steps,
            seed=self.seed,
            load_time=mean_load + self.extra_service_s,
            unload_time=mean_unload,
            reservation_window=int(reservation_window),
            record_trajectory=False,
        )
        self.sim = Simulator(self._eff_net, task_objs, agv_objs, planner, allocator, config=cfg)
        self.sim.reset()
        if self.fixed_dispatches and not self.enforce_dispatch_time and per_agv_queues:
            self.sim.set_task_assignment_pins(self._assign_map)
            self.sim.set_task_queues(per_agv_queues)

        # Incremental telemetry & event diff trackers
        self._active_leg: dict[str, dict[str, Any]] = {}
        self._arrived_job_key: dict[str, tuple[str, str]] = {}
        self._legs: list[UnifiedLegRecord] = []
        self._prev_task_status: dict[str, TaskStatus] = {tk.task_id: tk.status for tk in self.sim.tasks}
        self._prev_collisions: int = 0

    def _emit(self, event_type: str, robot_id: str | None, task_id: str | None, detail: str = "") -> None:
        self._event_seq += 1
        self._events.append(
            ExecutionEvent(
                seq=self._event_seq,
                t_s=round(float(self.sim._step_cursor) * self.dt, 3),
                event_type=event_type,
                robot_id=robot_id,
                task_id=task_id,
                detail=detail,
            )
        )

    def _register_task_spec(self, t: UnifiedTaskSpec, *, min_step: int) -> Task:
        self._task_specs[t.task_id] = t
        self._submitted_order.append(t)
        rel_step = max(min_step, int(round(t.release_s / self.dt)))
        due_step = max(rel_step, int(round(t.due_s / self.dt))) if t.due_s is not None else None
        if t.due_s is not None:
            self._due_map_s[t.task_id] = float(t.due_s)
        prio = TaskPriority.URGENT if str(t.priority).lower() == "urgent" else TaskPriority.NORMAL
        if t.assigned_agv is not None:
            self._assign_map[t.task_id] = str(t.assigned_agv)
            d_step = (
                max(rel_step, int(round(t.dispatch_s / self.dt)))
                if (self.enforce_dispatch_time and t.dispatch_s is not None)
                else rel_step
            )
            self._dispatch_step_map[t.task_id] = d_step
            self._queue_order_map[t.task_id] = int(t.queue_order)
        return Task(
            task_id=t.task_id,
            pickup=t.pickup,
            dropoff=t.dropoff,
            release_step=rel_step,
            due_step=due_step,
            priority=prio,
        )

    def SubmitTransportTask(self, task: UnifiedTaskSpec) -> str:
        if task.task_id in self._task_specs:
            return task.task_id
        t_obj = self._register_task_spec(task, min_step=int(self.sim._step_cursor))
        if t_obj.pickup not in self._eff_net.nodes or t_obj.dropoff not in self._eff_net.nodes:
            raise ValueError(f"Unknown pickup/dropoff node in task {task.task_id}: {task.pickup}->{task.dropoff}")
        self.sim.tasks.append(t_obj)
        self.sim._task_by_id[t_obj.task_id] = t_obj
        if self.fixed_dispatches and not self.enforce_dispatch_time and task.assigned_agv is not None:
            q = dict(self.sim._pinned_task_queues)
            q.setdefault(str(task.assigned_agv), []).append(task.task_id)
            self.sim.set_task_assignment_pins(self._assign_map)
            self.sim.set_task_queues(q)
        self._prev_task_status[task.task_id] = t_obj.status
        self._finished = False
        self._emit("TASK_SUBMITTED", task.assigned_agv, task.task_id, f"{task.pickup}->{task.dropoff}")
        return task.task_id

    def _close_leg(self, rid: str, end_step: int, *, completed_flag: bool) -> None:
        st = self._active_leg.pop(rid, None)
        if st is None:
            return
        actual_s = max(0.0, float(end_step - st["start_step"]) * self.dt)
        planned_s = max(0.0, float(st["planned_end_step"] - st["start_step"]) * self.dt)
        sn, gn = st["start_node"], st["goal_node"]
        nu, nv = self._eff_net.node(sn), self._eff_net.node(gn)
        euc = float(math.hypot(nv.x - nu.x, nv.y - nu.y))
        gdist = _shortest_path_length_m(self._eff_net, sn, gn, self._len_cache)
        self._legs.append(
            UnifiedLegRecord(
                task_id=str(st["task_id"]),
                robot_id=rid,
                phase=str(st["phase"]),
                start_node=sn,
                goal_node=gn,
                planned_dur_s=round(planned_s, 3),
                actual_dur_s=round(actual_s, 3),
                deta_s=round(actual_s - planned_s, 3),
                euclidean_m=round(euc, 3),
                graph_shortest_m=round(gdist, 3),
                completed=completed_flag,
            )
        )

    def _step_once_with_telemetry(self) -> bool:
        if self._finished:
            return False
        cont = self.sim.step_once()
        if not cont:
            self._finished = True
            return False
        step_now = self.sim._step_cursor - 1
        # Emit task transitions
        for tk in self.sim.tasks:
            prev = self._prev_task_status.get(tk.task_id)
            if prev != tk.status:
                self._prev_task_status[tk.task_id] = tk.status
                if tk.status is TaskStatus.ASSIGNED:
                    self._emit("TASK_DISPATCHED", tk.assigned_agv, tk.task_id, f"step={step_now}")
                elif tk.status is TaskStatus.PICKED:
                    self._emit("PICKUP_DONE", tk.assigned_agv, tk.task_id, f"step={step_now}")
                elif tk.status is TaskStatus.COMPLETED:
                    self._emit("TASK_COMPLETED", tk.assigned_agv, tk.task_id, f"step={step_now}")
        if self.sim._collisions > self._prev_collisions:
            self._emit("COLLISION", None, None, f"count={self.sim._collisions}")
            self._prev_collisions = int(self.sim._collisions)

        for agv in self.sim.agvs:
            rid = agv.agv_id
            job = self.sim._jobs.get(rid)
            cur_state = self._active_leg.get(rid)
            if job is None or job.leg not in ("to_pickup", "to_dropoff"):
                if cur_state is not None:
                    self._close_leg(rid, step_now, completed_flag=False)
                self._arrived_job_key.pop(rid, None)
                continue
            jkey = (str(job.task_id), str(job.leg))
            if cur_state is None or (cur_state["task_id"], cur_state["phase"]) != jkey:
                if cur_state is not None:
                    self._close_leg(rid, step_now, completed_flag=False)
                if self._arrived_job_key.get(rid) == jkey:
                    continue
                if job.hops and job.idx < len(job.hops):
                    sn = job.hops[0].src
                    init_end = job.hops[-1].arrive
                    self._active_leg[rid] = {
                        "task_id": str(job.task_id),
                        "phase": str(job.leg),
                        "start_step": step_now,
                        "start_node": sn,
                        "goal_node": str(job.goal),
                        "planned_end_step": int(init_end),
                        "arrived": False,
                    }
                elif agv.cur_node == job.goal:
                    self._arrived_job_key[rid] = jkey
            cur_state = self._active_leg.get(rid)
            if (
                cur_state is not None
                and not cur_state["arrived"]
                and job.idx >= len(job.hops)
                and rid not in self.sim._transit
                and agv.cur_node == cur_state["goal_node"]
            ):
                cur_state["arrived"] = True
                self._arrived_job_key[rid] = jkey
                self._close_leg(rid, step_now + 1, completed_flag=True)
        return True

    def step_until(self, target_t_s: float) -> bool:
        target_step = int(math.ceil(float(target_t_s) / self.dt - 1e-9))
        while self.sim._step_cursor < target_step:
            if not self._step_once_with_telemetry():
                return False
        return not self._finished

    def QueryETA(self, task_id: str) -> ETAResponse:
        now_s = float(self.sim._step_cursor) * self.dt
        tk = self.sim._task_by_id.get(task_id)
        if tk is None:
            return ETAResponse(
                task_id=task_id,
                status="unknown",
                robot_id=None,
                phase="unknown",
                planned_eta_s=None,
                expected_remaining_s=0.0,
                slack_s=None,
                is_delayed=False,
                is_physically_blocked=False,
                confidence=0.0,
                backend=self.backend_name,
            )
        sp = self._task_specs.get(task_id)
        due_s = float(sp.due_s) if (sp and sp.due_s is not None) else None
        if tk.status is TaskStatus.COMPLETED and tk.complete_step is not None:
            comp_s = float(tk.complete_step) * self.dt
            slack = (due_s - comp_s) if due_s is not None else None
            return ETAResponse(
                task_id=task_id,
                status="completed",
                robot_id=tk.assigned_agv,
                phase="completed",
                planned_eta_s=round(comp_s, 3),
                expected_remaining_s=0.0,
                slack_s=round(slack, 3) if slack is not None else None,
                is_delayed=(slack < 0.0) if slack is not None else False,
                is_physically_blocked=False,
                confidence=1.0,
                backend=self.backend_name,
            )
        rid = tk.assigned_agv
        agv = next((a for a in self.sim.agvs if a.agv_id == rid), None) if rid else None
        job = self.sim._jobs.get(rid) if rid else None
        if job is not None and agv is not None:
            if job.hops and job.idx < len(job.hops):
                leg_end_s = float(job.hops[-1].arrive) * self.dt
                rem_leg_s = max(0.0, leg_end_s - now_s)
            else:
                rem_leg_s = 0.0
            tail_s = 0.0
            if job.leg == "to_pickup":
                tail_s = float(agv.load_time) + _shortest_path_length_m(
                    self._eff_net, tk.pickup, tk.dropoff, self._len_cache
                ) / max(0.25, float(agv.max_speed)) + float(agv.unload_time)
            elif job.leg == "to_dropoff":
                tail_s = float(agv.unload_time)
            eta_s = now_s + rem_leg_s + tail_s
            slack = (due_s - eta_s) if due_s is not None else None
            blocked = agv.state is AgvState.BLOCKED
            return ETAResponse(
                task_id=task_id,
                status=job.leg,
                robot_id=rid,
                phase=job.leg,
                planned_eta_s=round(eta_s, 3),
                expected_remaining_s=round(rem_leg_s + tail_s, 3),
                slack_s=round(slack, 3) if slack is not None else None,
                is_delayed=(eta_s > due_s) if due_s is not None else False,
                is_physically_blocked=blocked,
                confidence=0.90 if not blocked else 0.55,
                backend=self.backend_name,
            )
        # Pending / queued estimation via shortest pickup+dropoff path
        srv_s = float(sp.service_s) if sp is not None else 2.0
        d_pd = _shortest_path_length_m(self._eff_net, tk.pickup, tk.dropoff, self._len_cache)
        est_s = max(now_s, float(tk.release_step) * self.dt) + srv_s + d_pd
        slack = (due_s - est_s) if due_s is not None else None
        return ETAResponse(
            task_id=task_id,
            status=tk.status.value,
            robot_id=rid,
            phase="pending",
            planned_eta_s=round(est_s, 3),
            expected_remaining_s=round(max(0.0, est_s - now_s), 3),
            slack_s=round(slack, 3) if slack is not None else None,
            is_delayed=(est_s > due_s) if due_s is not None else False,
            is_physically_blocked=False,
            confidence=0.65,
            backend=self.backend_name,
        )

    def QueryOccupancy(self, window: tuple[float, float] | None = None) -> OccupancySnapshot:
        now_s = float(self.sim._step_cursor) * self.dt
        w0, w1 = window if window is not None else (now_s, now_s + max(self.dt, 2.0))
        s0 = max(0, int(math.floor(w0 / self.dt)))
        s1 = max(s0 + 1, int(math.ceil(w1 / self.dt)))
        snap = self.sim._res.snapshot(s0, s1)
        node_res: dict[str, tuple[str, ...]] = {
            nd: tuple(sorted({str(owner) for _, _, owner in items}))
            for nd, items in snap.items()
            if items
        }
        busy = sum(1 for a in self.sim.agvs if a.state is not AgvState.IDLE)
        return OccupancySnapshot(
            t_s=round(now_s, 3),
            window_s=(round(w0, 3), round(w1, 3)),
            busy_robots=busy,
            idle_robots=len(self.sim.agvs) - busy,
            node_reservations=node_res,
            bay_occupants={},
            hazard_edges=(),
        )

    def QueryExecutionCommitment(self, entity_id: str) -> CommitmentState:
        now_s = float(self.sim._step_cursor) * self.dt
        agv = next((a for a in self.sim.agvs if a.agv_id == entity_id), None)
        if agv is None:
            tk = self.sim._task_by_id.get(entity_id)
            if tk is not None and tk.assigned_agv is not None:
                agv = next((a for a in self.sim.agvs if a.agv_id == tk.assigned_agv), None)
        if agv is None:
            return CommitmentState(
                entity_id=entity_id,
                robot_id=None,
                task_id=None,
                phase="unknown",
                physical_node="",
                route_nodes=(),
                reserved_until_s=now_s,
                stalled_s=0.0,
                recovery_mode="idle",
                shield_active=False,
            )
        job = self.sim._jobs.get(agv.agv_id)
        route = tuple(h.dst for h in job.hops[job.idx :]) if (job and job.hops) else ()
        res_until = float(job.hops[-1].arrive) * self.dt if (job and job.hops) else now_s
        blocked = agv.state is AgvState.BLOCKED
        return CommitmentState(
            entity_id=entity_id,
            robot_id=agv.agv_id,
            task_id=(job.task_id if job is not None else (agv.cur_task.task_id if agv.cur_task else None)),
            phase=(job.leg if job is not None else agv.state.value),
            physical_node=str(agv.cur_node or agv.start_node),
            route_nodes=route,
            reserved_until_s=round(res_until, 3),
            stalled_s=round(float(agv.blocked_steps) * self.dt, 3),
            recovery_mode="blocked" if blocked else ("idle" if job is None else "nominal"),
            shield_active=False,
        )

    def ReceiveExecutionEvent(self, max_events: int | None = None) -> list[ExecutionEvent]:
        out: list[ExecutionEvent] = []
        limit = len(self._events) if max_events is None else max(0, int(max_events))
        while self._events and len(out) < limit:
            out.append(self._events.popleft())
        return out

    def run(self) -> UnifiedBackendResult:
        while self._step_once_with_telemetry():
            pass
        res = self.sim._build_result(self.sim._step_cursor)
        for rid in list(self._active_leg.keys()):
            self._close_leg(rid, res.finished_step, completed_flag=False)

        completions_s: dict[str, float] = {}
        assignments_out: dict[str, str] = {}
        due_cnt = 0
        on_time_cnt = 0
        tardiness_s = 0.0
        for tk in self.sim.tasks:
            if tk.assigned_agv is not None:
                assignments_out[tk.task_id] = str(tk.assigned_agv)
            if tk.complete_step is not None:
                comp_s = float(tk.complete_step) * self.dt
                completions_s[tk.task_id] = round(comp_s, 3)
            if tk.task_id in self._due_map_s:
                due_cnt += 1
                if tk.complete_step is not None:
                    comp_s = float(tk.complete_step) * self.dt
                    tard = max(0.0, comp_s - self._due_map_s[tk.task_id])
                    tardiness_s += tard
                    if tard <= 1e-6:
                        on_time_cnt += 1
                else:
                    tardiness_s += max(0.0, self.horizon_s - self._due_map_s[tk.task_id])

        comp_legs = [lg for lg in self._legs if lg.completed]
        mean_deta = float(np.mean([lg.deta_s for lg in comp_legs])) if comp_legs else 0.0
        mae_eta = float(np.mean([abs(lg.deta_s) for lg in comp_legs])) if comp_legs else 0.0
        denom_steps = max(1, len(self.sim.agvs) * max(1, res.finished_step))
        wait_ratio = float(res.conflict_wait_steps()) / float(denom_steps)
        raw_ms_s = float(res.makespan_seconds())
        mk_s = raw_ms_s if math.isfinite(raw_ms_s) else float(res.finished_step) * self.dt

        return UnifiedBackendResult(
            backend=self.backend_name,
            scenario_id=self.scenario_id,
            policy=self.policy,
            seed=self.seed,
            completed_tasks=len(res.completed_tasks()),
            total_tasks=len(self._task_specs),
            makespan_s=round(mk_s, 3),
            zero_collisions=(int(res.collision_events) == 0),
            collision_count=int(res.collision_events),
            wait_ratio=round(wait_ratio, 4),
            total_replans=int(res.replan_count),
            mean_deta_s=round(mean_deta, 3),
            mae_eta_s=round(mae_eta, 3),
            on_time_rate=round(on_time_cnt / max(1, due_cnt), 4),
            total_tardiness_s=round(tardiness_s, 3),
            task_completions_s=completions_s,
            task_assignments=assignments_out,
            leg_records=list(self._legs),
            meta={
                "dt": self.dt,
                "finished_step": int(res.finished_step),
                "horizon_s": self.horizon_s,
            },
        )


class _P31UnifiedBridgeSim(P3_1_PhysicalRecoverySim):
    """Exact-task & exact-robot P3.1 Continuous bridge without task stealing."""

    def __init__(
        self,
        mmap: MetricMap,
        tasks_spec: list[UnifiedTaskSpec],
        robots_spec: list[UnifiedRobotSpec],
        rec_cfg: P3_1Config = P3_1Config(),
        *,
        policy: str = "fifo+greedy",
        horizon_s: float = 400.0,
        seed: int = 6001,
        fixed_dispatches: bool = False,
        enforce_dispatch_time: bool = True,
        obs_noise_pos_m: float = 0.0,
        obs_noise_vel_mps: float = 0.0,
        reservation_lag_s: float = 0.0,
        reservation_dropout: float = 0.0,
        disturb_slow_prob: float = 0.0,
        n_intruders: int = 0,
        occluded_los: bool = False,
        robust_safety: bool = True,
    ) -> None:
        self._tasks_spec = list(tasks_spec)
        self._robots_spec = list(robots_spec)
        self._policy_key = policy
        self._fixed_dispatches = bool(fixed_dispatches)
        self._enforce_dispatch_time = bool(enforce_dispatch_time)
        self._spec_by_int_id: dict[int, UnifiedTaskSpec] = {}
        self._int_id_by_task_id: dict[str, int] = {}
        self._leg_task_id: dict[int, str] = {}
        self._fixed_queues: dict[str, deque[int]] = {}
        self._task_completions_s: dict[str, float] = {}
        self._task_assignments_out: dict[str, str] = {}
        self._travel_cache: dict[tuple[str, str], float] = {}
        self._events: deque[ExecutionEvent] = deque()
        self._event_seq: int = 0
        self._rule_allocator: RuleBasedAllocator | None = None
        if not self._fixed_dispatches and policy not in ("nearest", "nearest_idle"):
            disp_r, assign_a = _parse_policy_rule(policy)
            self._rule_allocator = RuleBasedAllocator(disp_r, assign_a)

        super().__init__(
            mmap,
            rec_cfg,
            n_robots=len(robots_spec),
            n_tasks=max(1, len(tasks_spec)),
            horizon_s=horizon_s,
            seed=seed,
            n_intruders=n_intruders,
            obs_noise_pos_m=obs_noise_pos_m,
            obs_noise_vel_mps=obs_noise_vel_mps,
            reservation_lag_s=reservation_lag_s,
            reservation_dropout=reservation_dropout,
            disturb_slow_prob=disturb_slow_prob,
            occluded_los=occluded_los,
            use_shield=True,
            use_right_of_way=True,
            robust_safety=robust_safety,
        )

    def _emit(self, event_type: str, robot_id: str | None, task_id: str | None, detail: str = "") -> None:
        self._event_seq += 1
        self._events.append(
            ExecutionEvent(
                seq=self._event_seq,
                t_s=round(float(self.t_s), 3),
                event_type=event_type,
                robot_id=robot_id,
                task_id=task_id,
                detail=detail,
            )
        )

    def _safe_coloc_xy(self, base_x: float, base_y: float, yaw: float, placed_xy: list[tuple[float, float]]) -> tuple[float, float]:
        if all(math.hypot(base_x - px, base_y - py) >= 1.20 for px, py in placed_xy):
            return base_x, base_y
        for rad in (1.25, 1.50, 1.05):
            for k in range(12):
                ang = (2.0 * math.pi * k) / 12.0
                cx = base_x + rad * math.cos(ang)
                cy = base_y + rad * math.sin(ang)
                if (
                    all(math.hypot(cx - px, cy - py) >= 1.15 for px, py in placed_xy)
                    and self.mmap.wall_clearance(cx, cy, yaw) >= 0.35
                ):
                    return cx, cy
        return base_x, base_y

    def reset(self) -> None:
        self._spec_by_int_id.clear()
        self._int_id_by_task_id.clear()
        self._leg_task_id.clear()
        self._fixed_queues.clear()
        self._task_completions_s.clear()
        self._task_assignments_out.clear()
        self._events.clear()
        self._event_seq = 0
        super().reset()

        # Clear base random spawn & tasks cleanly across BOTH macro & sub-tick tables
        self.robots.clear()
        self.robot_ids.clear()
        self.pending.clear()
        self.ready.clear()
        self.res_table = RustReservationTable.fast()
        if hasattr(self, "_sub_res_table"):
            self._sub_res_table = RustReservationTable.fast()
        self.field = self.planner.create_field()
        self._phys_locks.clear()
        if hasattr(self, "_sub_phys_locks"):
            self._sub_phys_locks.clear()
        self._active_pts.clear()
        self._active_leg_plans.clear()
        self._route_times_sec.clear()
        self._active_buf_s.clear()
        self._poly_cache.clear()
        self.active_legs.clear()
        self.closed_legs.clear()
        self._progress_anchor.clear()
        self._stall_ticks.clear()
        self._last_recovery_t_s.clear()
        self._yield_until_s.clear()
        self._hazard_edges_until.clear()

        div = self._sub_tick_div
        plan_rt = self.active_res_table
        placed_xy: list[tuple[float, float]] = []
        for rspec in self._robots_spec:
            nd = self.mmap.network.node(rspec.start_node)
            outs = self.mmap.network.out_edges(rspec.start_node)
            if outs:
                nb = self.mmap.network.node(outs[0].dst)
                yaw = math.atan2(nb.y - nd.y, nb.x - nd.x)
            else:
                yaw = 0.0
            rx, ry = self._safe_coloc_xy(float(nd.x), float(nd.y), yaw, placed_xy)
            placed_xy.append((rx, ry))
            self.robots[rspec.robot_id] = RobotContinuousState(
                robot_id=rspec.robot_id,
                x=rx,
                y=ry,
                theta=yaw,
                cur_node=rspec.start_node,
                route_nodes=[rspec.start_node],
                route_times=[0],
                route_idx=0,
            )
            self.robot_ids.append(rspec.robot_id)
            lock_end = 2 * div
            plan_rt.reserve_node(rspec.start_node, Interval(0, lock_end), rspec.robot_id)
            if div > 1:
                self._sub_phys_locks[rspec.robot_id] = (rspec.start_node, 0, lock_end)
            else:
                self._phys_locks[rspec.robot_id] = (rspec.start_node, 0, lock_end)
            self._prev_v[rspec.robot_id] = 0.0
            self._prev_a[rspec.robot_id] = 0.0
            self._progress_anchor[rspec.robot_id] = (rx, ry)
            self._stall_ticks[rspec.robot_id] = 0
            self._last_recovery_t_s[rspec.robot_id] = -999.0
            self._yield_until_s[rspec.robot_id] = -1.0

        ordered = sorted(self._tasks_spec, key=lambda t: (t.release_s, t.queue_order, t.task_id))
        pending_tmp: list[ContTask] = []
        for idx, ts in enumerate(ordered):
            due_val = float(ts.due_s) if ts.due_s is not None else float(self.horizon_s + 200.0)
            ct = ContTask(
                task_id=idx,
                pickup=ts.pickup,
                dropoff=ts.dropoff,
                release_s=float(ts.release_s),
                due_s=due_val,
                service_s=float(ts.service_s),
            )
            self._spec_by_int_id[idx] = ts
            self._int_id_by_task_id[ts.task_id] = idx
            pending_tmp.append(ct)
        self.pending = deque(sorted(pending_tmp, key=lambda c: c.release_s))

        if self._fixed_dispatches:
            for ts in sorted(self._tasks_spec, key=lambda x: (x.queue_order, x.dispatch_s or 0.0, x.task_id)):
                if ts.assigned_agv:
                    iid = self._int_id_by_task_id.get(ts.task_id)
                    if iid is not None:
                        self._fixed_queues.setdefault(str(ts.assigned_agv), deque()).append(iid)

    def submit_dynamic_task(self, ts: UnifiedTaskSpec) -> str:
        if ts.task_id in self._int_id_by_task_id:
            return ts.task_id
        iid = len(self._spec_by_int_id)
        self._tasks_spec.append(ts)
        self._spec_by_int_id[iid] = ts
        self._int_id_by_task_id[ts.task_id] = iid
        self.n_tasks = len(self._spec_by_int_id)
        due_val = float(ts.due_s) if ts.due_s is not None else float(self.horizon_s + 200.0)
        ct = ContTask(
            task_id=iid,
            pickup=ts.pickup,
            dropoff=ts.dropoff,
            release_s=max(float(self.t_s), float(ts.release_s)),
            due_s=due_val,
            service_s=float(ts.service_s),
        )
        if ct.release_s <= self.t_s + 1e-6:
            self.ready.append(ct)
        else:
            merged = sorted(list(self.pending) + [ct], key=lambda c: c.release_s)
            self.pending = deque(merged)
        if self._fixed_dispatches and ts.assigned_agv:
            self._fixed_queues.setdefault(str(ts.assigned_agv), deque()).append(iid)
        self._emit("TASK_SUBMITTED", ts.assigned_agv, ts.task_id, f"{ts.pickup}->{ts.dropoff}")
        return ts.task_id

    def _open_leg_record(
        self,
        rid: str,
        goal_node: str,
        t_tick: int,
        *,
        is_replan: bool,
        is_drift: bool,
        waited: int,
    ) -> None:
        super()._open_leg_record(
            rid, goal_node, t_tick, is_replan=is_replan, is_drift=is_drift, waited=waited
        )
        rb = self.robots.get(rid)
        if rid in self.active_legs and rb is not None and rb.cur_task is not None:
            sp = self._spec_by_int_id.get(rb.cur_task.task_id)
            if sp is not None:
                self._leg_task_id[self.active_legs[rid].leg_id] = sp.task_id

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        while self.pending and self.pending[0].release_s <= self.t_s + 1e-6:
            self.ready.append(self.pending.popleft())

        # Snapshot pre-step active phases to emit exact causal events when transitioning
        pre_state = {
            rid: (self.robots[rid].cur_task, self.robots[rid].phase)
            for rid in self.robot_ids
        }
        pre_l2 = self.l2_local_repairs
        pre_l3 = self.l3_coop_sidesteps
        pre_blk = self.physical_blocked_reports

        idle_rids = [
            rid
            for rid in self.robot_ids
            if self.robots[rid].phase == "idle" and self.robots[rid].service_rem_s <= 0.0
        ]
        if idle_rids and self.ready:
            if self._fixed_dispatches:
                ready_by_id = {ct.task_id: ct for ct in self.ready}
                used: set[int] = set()
                for rid in idle_rids:
                    q = self._fixed_queues.get(rid)
                    if not q:
                        continue
                    nxt_id = q[0]
                    ct = ready_by_id.get(nxt_id)
                    if ct is None:
                        continue
                    sp = self._spec_by_int_id[nxt_id]
                    if self._enforce_dispatch_time and sp.dispatch_s is not None and self.t_s + 1e-6 < sp.dispatch_s:
                        continue
                    q.popleft()
                    used.add(nxt_id)
                    rb = self.robots[rid]
                    rb.cur_task = ct
                    rb.phase = "to_pickup"
                    self._task_assignments_out[sp.task_id] = rid
                    self._emit("TASK_DISPATCHED", rid, sp.task_id, f"fixed q_ord={sp.queue_order}")
                    self._plan_robot(rid, ct.pickup, t_tick)
                if used:
                    self.ready = [ct for ct in self.ready if ct.task_id not in used]
            elif self._rule_allocator is not None:
                agv_proxies = [
                    Agv(agv_id=rid, max_speed=1.0, start_node=self.robots[rid].cur_node)
                    for rid in idle_rids
                ]
                ct_by_tid: dict[str, ContTask] = {}
                t_proxies: list[Task] = []
                for ct in self.ready:
                    sp = self._spec_by_int_id[ct.task_id]
                    ct_by_tid[sp.task_id] = ct
                    t_proxies.append(
                        Task(
                            task_id=sp.task_id,
                            pickup=sp.pickup,
                            dropoff=sp.dropoff,
                            release_step=int(round(sp.release_s)),
                            due_step=int(round(sp.due_s)) if sp.due_s is not None else None,
                            priority=TaskPriority.URGENT if sp.priority == "urgent" else TaskPriority.NORMAL,
                        )
                    )
                pairs = self._rule_allocator.allocate(
                    self.mmap.network,
                    agv_proxies,
                    t_proxies,
                    int(round(self.t_s)),
                    1.0,
                    self._travel_cache,
                )
                used_ids: set[int] = set()
                for agv_p, t_p in pairs:
                    ct = ct_by_tid[t_p.task_id]
                    used_ids.add(ct.task_id)
                    rb = self.robots[agv_p.agv_id]
                    rb.cur_task = ct
                    rb.phase = "to_pickup"
                    self._task_assignments_out[t_p.task_id] = agv_p.agv_id
                    self._emit("TASK_DISPATCHED", agv_p.agv_id, t_p.task_id, f"policy={self._policy_key}")
                    self._plan_robot(agv_p.agv_id, ct.pickup, t_tick)
                if used_ids:
                    self.ready = [ct for ct in self.ready if ct.task_id not in used_ids]

        # Strictly suppress base random/nearest_idle task stealing when under fixed/rule policy
        if self._fixed_dispatches or self._rule_allocator is not None:
            saved_ready = self.ready
            self.ready = []
            try:
                super()._macro_coordinate()
            finally:
                self.ready = saved_ready
        else:
            super()._macro_coordinate()
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if rb.cur_task is not None:
                    sp = self._spec_by_int_id[rb.cur_task.task_id]
                    if sp.task_id not in self._task_assignments_out:
                        self._task_assignments_out[sp.task_id] = rid
                        self._emit("TASK_DISPATCHED", rid, sp.task_id, "policy=nearest_idle")

        # Post-step transition capture (completions & pickup switches & L2/L3 events)
        for rid in self.robot_ids:
            old_ct, old_ph = pre_state[rid]
            rb = self.robots[rid]
            if old_ct is not None:
                sp = self._spec_by_int_id.get(old_ct.task_id)
                if sp is not None:
                    if old_ph == "to_pickup" and rb.phase == "to_dropoff":
                        self._emit("PICKUP_DONE", rid, sp.task_id, sp.pickup)
                    elif old_ph == "to_dropoff" and (rb.cur_task is None or rb.cur_task.task_id != old_ct.task_id):
                        if sp.task_id not in self._task_completions_s:
                            self._task_completions_s[sp.task_id] = round(float(self.t_s), 3)
                            self._emit("TASK_COMPLETED", rid, sp.task_id, sp.dropoff)
        if self.l2_local_repairs > pre_l2:
            self._emit("L2_REROUTE", None, None, f"total_l2={self.l2_local_repairs}")
        if self.l3_coop_sidesteps > pre_l3:
            self._emit("L3_SIDESTEP", None, None, f"total_l3={self.l3_coop_sidesteps}")
        if self.physical_blocked_reports > pre_blk:
            self._emit("PHYSICAL_BLOCKED", None, None, f"total_blk={self.physical_blocked_reports}")


class P31PhysicalTransportBackend(UnifiedTransportBackend):
    """P4 UnifiedTransportBackend adapter over verified `P3_1_PhysicalRecoverySim`."""

    backend_name = "continuous_p3_1"

    def __init__(
        self,
        scenario_id: str,
        mmap: MetricMap,
        tasks: list[UnifiedTaskSpec],
        robots: list[UnifiedRobotSpec],
        *,
        policy: str = "fifo+greedy",
        horizon_s: float = 400.0,
        seed: int = 6001,
        rec_cfg: P3_1Config = P3_1Config(),
        fixed_dispatches: bool = False,
        enforce_dispatch_time: bool = True,
        robust_safety: bool = True,
        obs_noise_pos_m: float = 0.0,
        obs_noise_vel_mps: float = 0.0,
        reservation_lag_s: float = 0.0,
        reservation_dropout: float = 0.0,
        disturb_slow_prob: float = 0.0,
        n_intruders: int = 0,
        occluded_los: bool = False,
    ) -> None:
        self.scenario_id = str(scenario_id)
        self.mmap = mmap
        self.policy = str(policy)
        self.horizon_s = float(horizon_s)
        self.seed = int(seed)
        self._tasks_input = list(tasks)
        self.sim = _P31UnifiedBridgeSim(
            mmap,
            tasks,
            robots,
            rec_cfg=rec_cfg,
            policy=policy,
            horizon_s=horizon_s,
            seed=seed,
            fixed_dispatches=fixed_dispatches,
            enforce_dispatch_time=enforce_dispatch_time,
            obs_noise_pos_m=obs_noise_pos_m,
            obs_noise_vel_mps=obs_noise_vel_mps,
            reservation_lag_s=reservation_lag_s,
            reservation_dropout=reservation_dropout,
            disturb_slow_prob=disturb_slow_prob,
            n_intruders=n_intruders,
            occluded_los=occluded_los,
            robust_safety=robust_safety,
        )
        self.sim.reset()
        self._controller = self.sim.build_controller()
        self._len_cache: dict[tuple[str, str], float] = {}
        self._done: bool = False
        self._last_res = None

    def SubmitTransportTask(self, task: UnifiedTaskSpec) -> str:
        self._done = False
        return self.sim.submit_dynamic_task(task)

    def QueryETA(self, task_id: str) -> ETAResponse:
        iid = self.sim._int_id_by_task_id.get(task_id)
        if iid is None:
            return ETAResponse(
                task_id=task_id,
                status="unknown",
                robot_id=None,
                phase="unknown",
                planned_eta_s=None,
                expected_remaining_s=0.0,
                slack_s=None,
                is_delayed=False,
                is_physically_blocked=False,
                confidence=0.0,
                backend=self.backend_name,
            )
        sp = self.sim._spec_by_int_id[iid]
        due_s = float(sp.due_s) if sp.due_s is not None else None
        if task_id in self.sim._task_completions_s:
            comp_s = self.sim._task_completions_s[task_id]
            slack = (due_s - comp_s) if due_s is not None else None
            return ETAResponse(
                task_id=task_id,
                status="completed",
                robot_id=self.sim._task_assignments_out.get(task_id),
                phase="completed",
                planned_eta_s=round(comp_s, 3),
                expected_remaining_s=0.0,
                slack_s=round(slack, 3) if slack is not None else None,
                is_delayed=(slack < 0.0) if slack is not None else False,
                is_physically_blocked=False,
                confidence=1.0,
                backend=self.backend_name,
            )

        now_s = float(self.sim.t_s)
        for rid in self.sim.robot_ids:
            rb = self.sim.robots[rid]
            if rb.cur_task is not None and rb.cur_task.task_id == iid:
                rtimes = self.sim._route_times_sec.get(rid)
                leg_eta = float(rtimes[-1]) if rtimes else now_s
                rem_leg = max(0.0, leg_eta - now_s)
                tail_s = 0.0
                if rb.phase == "to_pickup":
                    d_pd = _shortest_path_length_m(self.mmap.network, sp.pickup, sp.dropoff, self._len_cache)
                    tail_s = float(sp.service_s) + d_pd / 0.85
                eta_s = max(now_s, leg_eta) + tail_s
                stalled_s = float(self.sim._stall_ticks.get(rid, 0)) * DT_MICRO
                blocked = stalled_s >= self.sim.rec_cfg.stall_trigger_s
                slack = (due_s - eta_s) if due_s is not None else None
                return ETAResponse(
                    task_id=task_id,
                    status="loading" if rb.service_rem_s > 0.0 else rb.phase,
                    robot_id=rid,
                    phase=rb.phase,
                    planned_eta_s=round(eta_s, 3),
                    expected_remaining_s=round(rem_leg + tail_s, 3),
                    slack_s=round(slack, 3) if slack is not None else None,
                    is_delayed=(eta_s > due_s) if due_s is not None else False,
                    is_physically_blocked=blocked,
                    confidence=0.92 if not blocked else 0.50,
                    backend=self.backend_name,
                )

        d_pd = _shortest_path_length_m(self.mmap.network, sp.pickup, sp.dropoff, self._len_cache)
        est_s = max(now_s, float(sp.release_s)) + float(sp.service_s) + d_pd / 0.85
        slack = (due_s - est_s) if due_s is not None else None
        return ETAResponse(
            task_id=task_id,
            status="pending",
            robot_id=sp.assigned_agv,
            phase="pending",
            planned_eta_s=round(est_s, 3),
            expected_remaining_s=round(max(0.0, est_s - now_s), 3),
            slack_s=round(slack, 3) if slack is not None else None,
            is_delayed=(est_s > due_s) if due_s is not None else False,
            is_physically_blocked=False,
            confidence=0.65,
            backend=self.backend_name,
        )

    def QueryOccupancy(self, window: tuple[float, float] | None = None) -> OccupancySnapshot:
        now_s = float(self.sim.t_s)
        w0, w1 = window if window is not None else (now_s, now_s + 2.0)
        dt_p = float(self.sim.plan_dt_s)
        s0 = max(0, int(math.floor(w0 / dt_p)))
        s1 = max(s0 + 1, int(math.ceil(w1 / dt_p)))
        # Scan `node_conflicts` rather than `.snapshot()` because `RustReservationTable.fast()` returns empty snapshot dicts.
        span = Interval(s0, s1)
        plan_rt = self.sim.active_res_table
        node_res: dict[str, tuple[str, ...]] = {}
        for nid in sorted(self.mmap.network.nodes):
            owners = sorted({str(o) for o in plan_rt.node_conflicts(nid, span) if o != "__HAZARD__"})
            if owners:
                node_res[nid] = tuple(owners)
        bays: dict[str, tuple[str, ...]] = {}
        for stem in sorted(self.sim._spur_nodes):
            occ = self.sim._active_spur_occupants(stem, exclude_rid="__NONE__")
            if occ:
                bays[stem] = tuple(sorted(occ))
        hazards = tuple(sorted(self.sim._hazard_edges_until.keys()))
        busy = sum(1 for rid in self.sim.robot_ids if self.sim.robots[rid].phase != "idle")
        return OccupancySnapshot(
            t_s=round(now_s, 3),
            window_s=(round(w0, 3), round(w1, 3)),
            busy_robots=busy,
            idle_robots=len(self.sim.robot_ids) - busy,
            node_reservations=node_res,
            bay_occupants=bays,
            hazard_edges=hazards,
        )

    def QueryExecutionCommitment(self, entity_id: str) -> CommitmentState:
        now_s = float(self.sim.t_s)
        rid: str | None = entity_id if entity_id in self.sim.robots else None
        if rid is None:
            rid = self.sim._task_assignments_out.get(entity_id)
        if rid is None or rid not in self.sim.robots:
            return CommitmentState(
                entity_id=entity_id,
                robot_id=None,
                task_id=None,
                phase="unknown",
                physical_node="",
                route_nodes=(),
                reserved_until_s=now_s,
                stalled_s=0.0,
                recovery_mode="idle",
                shield_active=False,
            )
        rb = self.sim.robots[rid]
        stalled_s = float(self.sim._stall_ticks.get(rid, 0)) * DT_MICRO
        rtimes = self.sim._route_times_sec.get(rid)
        res_until = float(rtimes[-1]) if rtimes else now_s
        sp_tid = self.sim._spec_by_int_id[rb.cur_task.task_id].task_id if rb.cur_task is not None else None
        mode = "idle" if rb.phase == "idle" else ("blocked" if stalled_s >= self.sim.rec_cfg.stall_trigger_s else "nominal")
        return CommitmentState(
            entity_id=entity_id,
            robot_id=rid,
            task_id=sp_tid,
            phase=rb.phase,
            physical_node=str(rb.cur_node),
            route_nodes=tuple(rb.route_nodes[rb.route_idx :]) if rb.route_nodes else (),
            reserved_until_s=round(res_until, 3),
            stalled_s=round(stalled_s, 3),
            recovery_mode=mode,
            shield_active=bool(getattr(rb, "shield_active", False)),
        )

    def ReceiveExecutionEvent(self, max_events: int | None = None) -> list[ExecutionEvent]:
        out: list[ExecutionEvent] = []
        limit = len(self.sim._events) if max_events is None else max(0, int(max_events))
        while self.sim._events and len(out) < limit:
            out.append(self.sim._events.popleft())
        return out

    def step_until(self, target_t_s: float) -> bool:
        if self._done:
            return False
        goal_t = min(float(target_t_s), self.horizon_s)
        while self.sim.t_s + 1e-9 < goal_t:
            if self.sim.step(self._controller, controller_name=f"P4_P31_{self.policy}"):
                self._done = True
                return False
            # Also finish early once all known submitted tasks have completed
            if self.sim._spec_by_int_id and len(self.sim._task_completions_s) >= len(self.sim._spec_by_int_id):
                self._done = True
                return False
        return not self._done

    def run(self) -> UnifiedBackendResult:
        self.step_until(self.horizon_s)
        # Collect final episode stats cleanly without resetting already-stepped state
        # Re-use exact LegTelemetry + metric aggregation
        legs: list[UnifiedLegRecord] = []
        for lg in self.sim.closed_legs:
            if lg.end_t_s is None:
                continue
            actual_s = max(0.0, float(lg.end_t_s - lg.plan_t_s))
            planned_s = float(lg.planned_dur_s)
            nu = self.mmap.network.node(lg.start_node)
            nv = self.mmap.network.node(lg.goal_node)
            euc = float(math.hypot(nv.x - nu.x, nv.y - nu.y))
            gdist = _shortest_path_length_m(self.mmap.network, lg.start_node, lg.goal_node, self._len_cache)
            tid_str = self.sim._leg_task_id.get(lg.leg_id, f"leg_{lg.leg_id}")
            legs.append(
                UnifiedLegRecord(
                    task_id=tid_str,
                    robot_id=str(lg.robot_id),
                    phase=str(lg.phase),
                    start_node=str(lg.start_node),
                    goal_node=str(lg.goal_node),
                    planned_dur_s=round(planned_s, 3),
                    actual_dur_s=round(actual_s, 3),
                    deta_s=round(actual_s - planned_s, 3),
                    euclidean_m=round(euc, 3),
                    graph_shortest_m=round(gdist, 3),
                    completed=bool(lg.completed),
                )
            )

        all_specs = list(self.sim._spec_by_int_id.values())
        due_cnt = 0
        on_time_cnt = 0
        tardiness_s = 0.0
        for ts in all_specs:
            if ts.due_s is not None:
                due_cnt += 1
                comp_s = self.sim._task_completions_s.get(ts.task_id)
                if comp_s is not None:
                    tard = max(0.0, comp_s - float(ts.due_s))
                    tardiness_s += tard
                    if tard <= 1e-6:
                        on_time_cnt += 1
                else:
                    tardiness_s += max(0.0, self.horizon_s - float(ts.due_s))

        comp_legs = [lg for lg in legs if lg.completed]
        mean_deta = float(np.mean([lg.deta_s for lg in comp_legs])) if comp_legs else 0.0
        mae_eta = float(np.mean([abs(lg.deta_s) for lg in comp_legs])) if comp_legs else 0.0
        col_tot = int(self.sim.wall_collisions + self.sim.peer_collisions + self.sim.intruder_collisions)
        comp_cnt = len(self.sim._task_completions_s)
        mk_s = (
            max(self.sim._task_completions_s.values())
            if (comp_cnt == len(all_specs) and comp_cnt > 0)
            else float(self.sim.t_s)
        )
        wait_ratio = float(
            getattr(self.sim, "_wait_steps", 0)
            / max(1, int(getattr(self.sim, "_total_robot_steps", 1)))
        )

        return UnifiedBackendResult(
            backend=self.backend_name,
            scenario_id=self.scenario_id,
            policy=self.policy,
            seed=self.seed,
            completed_tasks=comp_cnt,
            total_tasks=len(all_specs),
            makespan_s=round(mk_s, 3),
            zero_collisions=(col_tot == 0),
            collision_count=col_tot,
            wait_ratio=round(wait_ratio, 4),
            total_replans=int(self.sim.replans),
            mean_deta_s=round(mean_deta, 3),
            mae_eta_s=round(mae_eta, 3),
            on_time_rate=round(on_time_cnt / max(1, due_cnt), 4),
            total_tardiness_s=round(tardiness_s, 3),
            task_completions_s=dict(self.sim._task_completions_s),
            task_assignments=dict(self.sim._task_assignments_out),
            leg_records=legs,
            meta={
                "eta_drift_replans": int(self.sim.eta_drift_replans),
                "l2_local_repairs": int(self.sim.l2_local_repairs),
                "l3_coop_sidesteps": int(self.sim.l3_coop_sidesteps),
                "stalled_robot_s": round(self.sim.total_stalled_micro_steps * DT_MICRO, 2),
                "independent_collision_events": int(self.sim.independent_collision_events),
                "horizon_s": self.horizon_s,
            },
        )
