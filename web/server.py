"""Drive scheduling sessions and deliver their committed frames to the web console.

Legacy runs use ``Simulator`` and unified runs use ``UnifiedSession``. The
server handles lifecycle, persistence, revision-pinned projections, and one
WebSocket stream per selected session. Deferred bridge telemetry is read-only.
"""

from __future__ import annotations

import asyncio
import csv
from hashlib import sha256
import inspect
import io
import logging
import hmac
import re
import json
import math
import os
import random
import sys
import tempfile
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from threading import Lock, RLock
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Body, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from amr_sched.allocation.baseline import (FifoShortestAllocator,
                                           NearestShortestAllocator)
from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.algorithms.bottleneck_capex import SizingAssumptions
from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.algorithms.wink_tpg import MODE_ENABLED
from amr_sched.integration.mes_wms_gateway import (
    CallableGatewayAdapter, GatewayNotConfigured, GatewayRegistry)
from amr_sched.unified_runtime.r3_runtime import R3Config, R3Runtime
from amr_sched.unified_runtime.spatiotemporal_planner import CONSOLE_MODES, T0, T6
from amr_sched.entities import Agv, Task, TaskPriority, TaskStatus
from amr_sched.layouts import LAYOUTS, build_layout
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.planners.static_dijkstra import StaticDijkstraPlanner
from amr_sched.reschedule import ReschedulePolicy
from amr_sched.scenarios import DueModel, ScenarioConfig, generate_scenario
from amr_sched.simulation import SimulationConfig, Simulator
from tools.live_bridge.gz_frame import DEMO_FRAME
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.schema import STAGES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession, describe_presets, projections, resolve_preset, scenario_loader, validate_runtime_bundle, validate_scenario
from amr_sched.unified_runtime.algorithm_registry import AlgorithmRegistry, default_algorithm_registry
from amr_sched.unified_runtime.authority import AuthorityGuard, OptimizationAuthority, ThreeLayerFingerprint
from amr_sched.unified_runtime.custom_map_registry import (
    CustomMapRegistry, CustomMapTier, _ab_graph, _parking, compare_ab_planners, custom_capacity_view,
)
from amr_sched.unified_runtime.fixed_layout_capacity import (
    CHAIN, RETURN, FixedLayoutCapacityAnalyzer, daily_wagon_feasibility,
)
from amr_sched.unified_runtime.ie_workbench import analyze_ie_decision, canonical_sha256, render_ie_decision_markdown
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY, MapMaturityLevel, certify_map_maturity, require_m2_ext_map
from amr_sched.unified_runtime.traffic_org_a1 import organize_traffic
from amr_sched.unified_runtime.hil_transport import DRILLS, VALIDATION_TIER, run_closed_loop_hil_twin_demo
from amr_sched.unified_runtime.layout_codesign import (
    CODESIGN_LEVELS, build_codesign_layout, compute_structural_capacity_bound, validate_six_graph_bundle,
)
from amr_sched.unified_runtime.models import AssignedUnit, DataSourceMode, FrameEnvelope, KittingMode, ObservationEnvelope, UnitId, plain
from amr_sched.unified_runtime.shift_takt import SHIFT_HOURS, ShiftCalendar
from amr_sched.unified_runtime.order_release import RELEASE_POLICIES, build_release_workload
from amr_sched.unified_runtime.physical_closed_loop import PhysicalRobotBridge
from tools.wheelset_scene.whole_line_runtime import whole_line_places
from web.live_source import DEFAULT_STALE_AFTER, LiveRegistry, recorded_frame, source_status

#: The one live bridge overlay. Empty until the operator attaches one -- the console has
#: always been able to draw its own Simulation; this is the only channel by which a pose
#: from outside this process reaches the canvas.
LIVE = LiveRegistry()


log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = Path(os.environ.get('AMR_WEB_RUNS_DIR', ROOT / 'results' / 'web_runs'))
_RUN_ID_RE = re.compile(r'^[0-9A-Za-z][0-9A-Za-z_.-]{0,79}$')


def _run_dir(run_id: str) -> Path:
    '''Resolve a run id to its directory, refusing any path traversal outside RUNS_DIR.'''
    if (not isinstance(run_id, str) or not _RUN_ID_RE.match(run_id)
            or '..' in run_id or '/' in run_id or '\\' in run_id):
        raise HTTPException(404, "No such run")
    base = RUNS_DIR.resolve()
    candidate = (RUNS_DIR / run_id).resolve()
    if candidate == base or base not in candidate.parents:
        raise HTTPException(404, "No such run")
    return RUNS_DIR / run_id


STATIC_DIR = Path(__file__).resolve().parent / "static"
BENCHMARK_EVIDENCE = ROOT / 'scenes' / 'benchmarks' / 'v1' / 'evidence'
V2100_EVIDENCE = BENCHMARK_EVIDENCE  # Back-compat alias for tests
PRODUCT_TRAFFIC_MODES = ('T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir')
PRODUCT_RELEASE_POLICIES = ('static', 'uniform_1x', 'conwip_gated')
RESEARCH_DEFAULTS = dict(layout_variant=CODESIGN_LEVELS[0], enable_online_crc_lns=False,
                         enable_dynamic_recovery=False)
A0, A1, A2 = OptimizationAuthority
CORE_GOVERNOR = 'S1_M1_Governor'
CORE_KITTING = 'S3_M1_M2_M3_Kitting'
FIXED_FLAGS = ('enable_smart_chaining', 'enable_fixed_layout_convoy', 'enable_a1_traffic_org', 'fixed_layout_contract')
SESSION_EVIDENCE = ('authority_level', 'map_maturity', 'custom_map_sha256', 'fixed_layout_flags',
                    'hil_boundary', 'actuation_enabled', 'session_scope')

ALLOCATORS = {
    "greedy": GreedyAllocator,
    "nearest": NearestShortestAllocator,
    "fifo": FifoShortestAllocator,
}
PLANNERS = {
    "static": StaticDijkstraPlanner,
    "spacetime": SpaceTimeAStarPlanner,
}
POLICIES = {
    "none": ReschedulePolicy.NONE,
    "preempt_unpicked": ReschedulePolicy.PREEMPT_UNPICKED,
    "preempt_any": ReschedulePolicy.PREEMPT_ANY,
}

@dataclass
class RunHandle:
    """Full state of one run. Owned by the server, not stored inside the Simulator."""

    run_id: str
    sim: Simulator
    cfg: dict[str, Any]
    created: str
    frames: list[dict[str, Any]] = field(default_factory=list)
    state: str = "running"          # running / paused / finished / stopped
    started_at: float = field(default_factory=time.monotonic)
    speed: float = 0.0              # steps/second; 0 means unlimited (finish as fast as possible)
    speed_credit: float = 0.0       # fractional step budget carried between iterations
    finished_step: int | None = None
    summary: dict[str, Any] | None = None
    #: 每步一条的轻量记录，专供回放。frames 是每 200 步一个快照（给实时推送用，
    #: 体积大），拿来回放会只剩十几帧、车一跳一跳；回放要的是逐帧连续。
    tape: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task | None = None
    writer: asyncio.Lock = field(default_factory=asyncio.Lock)
    resumed: bool = False

    ws_lock: RLock = field(default_factory=RLock)
    ws_messages: dict[tuple, str] = field(default_factory=dict)
    frame_event: asyncio.Event | None = None

    def now_frame(self) -> dict[str, Any]:
        """Return the current frame without advancing the simulation."""
        with self.ws_lock:
            return self.frames[-1]


@dataclass
class UnifiedRun:
    """Web lifecycle and retained wire frames for one unified runtime."""

    run_id: str
    session: UnifiedSession
    cfg: dict[str, Any]
    created: str
    speed: float
    map: dict[str, Any]
    scenario: scenario_loader.ScenarioSpec
    recording: tuple[FrameEnvelope, ...] = ()
    state: str = 'running'
    finished_step: float | None = None
    summary: dict[str, Any] | None = None
    frames: list[dict[str, Any]] = field(default_factory=list)
    tape: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task | None = None
    writer: asyncio.Lock = field(default_factory=asyncio.Lock)
    started_at: float = field(default_factory=time.monotonic)
    observation_id: tuple[str, int] | None = None
    resumed: bool = False
    faults_injected: list[dict[str, Any]] = field(default_factory=list)
    recorded_wires: tuple[dict[str, Any], ...] = ()
    committed: FrameEnvelope = field(init=False)
    heatmap_cache_key: tuple | None = None
    heatmap_cache_revision: int | None = None
    heatmap_cache: dict[str, Any] | None = None

    ws_lock: RLock = field(default_factory=RLock)
    ws_messages: dict[tuple, str] = field(default_factory=dict)
    frame_event: asyncio.Event | None = None

    def now_frame(self) -> dict[str, Any]:
        """Return the current wire frame without creating a revision."""
        with self.ws_lock:
            return self.frames[-1]


RUNS: dict[str, RunHandle | UnifiedRun] = {}
FRAME_RETENTION = 256
MAX_ACTIVE_RUNS = int(os.environ.get("AMR_MAX_ACTIVE_RUNS", "16"))
RUN_TTL_S = float(os.environ.get("AMR_RUN_TTL_S", "3600"))
#: Whether to start the background advance task automatically. Disabled in tests so
#: _drive_sync has full control of the pace; otherwise every TestClient request
#: lets the background task creep one step and step-count assertions become flaky.
AUTO_DRIVE = True


def _yaw_deg(sim, transit) -> float | None:
    """Heading in degrees along the current edge, or None when standing on a node.

    Purely a display aid: the simulator carries no orientation state, so this is
    derived from the edge direction and must not be read as a measured heading.
    """
    if not transit:
        return None
    a = sim.network.nodes.get(transit[0])
    b = sim.network.nodes.get(transit[1])
    if a is None or b is None:
        return None
    dx, dy = b.x - a.x, b.y - a.y
    if dx == 0 and dy == 0:
        return None
    return round(math.degrees(math.atan2(dy, dx)), 1)


def _frame(h: RunHandle) -> dict[str, Any]:
    """Pack the simulator's current state into one frame for the front end to draw."""
    sim = h.sim
    step = sim._step_cursor
    agvs = []
    for a in sim.agvs:
        tr = sim._transit.get(a.agv_id)
        pos = "%s->%s" % (tr[0], tr[1]) if tr else (a.cur_node or "")
        # Continuous position along the current edge.
        # "pos" alone only says which edge the vehicle is on; the front end needs
        # "progress" (0..1) to place the marker between the two endpoints.
        # "xy" is computed here from the simulator node coordinates so the browser
        # never has to guess or carry a second geometry model.
        progress = 0.0
        xy = None
        if tr:
            src_n = sim.network.nodes.get(tr[0])
            dst_n = sim.network.nodes.get(tr[1])
            if src_n is not None and dst_n is not None:
                dep, arr = int(tr[2]), int(tr[3])
                span = max(1, arr - dep)
                progress = min(1.0, max(0.0, (step - dep) / span))
                xy = [round(src_n.x + (dst_n.x - src_n.x) * progress, 3),
                      round(src_n.y + (dst_n.y - src_n.y) * progress, 3)]
        elif a.cur_node:
            n = sim.network.nodes.get(a.cur_node)
            if n is not None:
                xy = [round(n.x, 3), round(n.y, 3)]
        job = sim._jobs.get(a.agv_id)
        rest: list[str] = []
        if job is not None and job.hops:
            rest = [x.dst for x in job.hops[job.idx:]]
        agvs.append({
            "id": a.agv_id,
            "node": a.cur_node,
            "pos": pos,
            "progress": round(progress, 4),
            "xy": xy,
            "yaw": _yaw_deg(sim, tr),
            "source": "sim",
            "t": step,
            "state": a.state.value,
            "task": job.task_id if job is not None else None,
            "path": rest,
            "busy": a.busy_steps,
            "blocked": a.blocked_steps,
        })
    counts = {"pending": 0, "assigned": 0, "picked": 0, "completed": 0,
              "failed": 0}
    for t in sim.tasks:
        k = t.status.value
        if k in counts:
            counts[k] += 1
    return {
        "run_id": h.run_id,
        "step": step,
        "state": h.state,
        "speed": h.speed,
        "agvs": agvs,
        "counts": counts,
        "n_tasks": len(sim.tasks),
        "n_agvs": len(sim.agvs),
        "deadlock_breaks": sim._deadlock_breaks,
        "preemptions": sim._preemptions,
        "finished_step": h.finished_step,
        "summary": _json_value(h.summary),
    }


def _nodes_of(net) -> dict[str, Any]:
    """Nodes and edges for drawing a network (sent once, never changes)."""
    out = []
    for n in net.nodes.values():
        out.append({"id": n.node_id, "kind": n.kind.value,
                    "x": round(n.x, 3), "y": round(n.y, 3),
                    "capacity": n.capacity})
    edges = []
    for u in net.nodes:
        for e in net.out_edges(u):
            edges.append({"src": e.src, "dst": e.dst,
                          "length": round(e.length, 3),
                          "capacity": e.capacity})
    return {"nodes": out, "edges": edges}


def _nodes(h: RunHandle) -> list[dict[str, Any]]:
    """The map payload for a run, kept as a one-element list for the existing callers."""
    return [_nodes_of(h.sim.network)]

def _json_value(value):
    """Encode undefined numeric metrics as JSON null at the console boundary."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


#: Bulky read-only projections served only by their revision-pinned HTTP endpoint.
#: They must never ride a WebSocket keyframe, which has a hard 55,000 B budget.
WS_HTTP_ONLY_KEYS = ('v400', 'v400_projection')


def _ws_frame_payload(wire: dict[str, Any]) -> dict[str, Any]:
    """Project a live display frame without mutating retained evidence or replay."""
    payload = dict(wire)
    for key in WS_HTTP_ONLY_KEYS:
        payload.pop(key, None)
    state_value = payload.get('state')
    if isinstance(state_value, dict) and any(key in state_value for key in WS_HTTP_ONLY_KEYS):
        payload['state'] = {key: value for key, value in state_value.items()
                            if key not in WS_HTTP_ONLY_KEYS}
    kpis_value = payload.get('kpis')
    if isinstance(kpis_value, dict) and any(key in kpis_value for key in WS_HTTP_ONLY_KEYS):
        payload['kpis'] = {key: value for key, value in kpis_value.items()
                           if key not in WS_HTTP_ONLY_KEYS}
    if wire.get('data_source') != DataSourceMode.SIMULATION_LIVE.value or not isinstance(payload.get('state'), dict):
        return payload
    payload['ws_projection_version'] = 2
    for key in ('receipts', 'custody', 'carriers', 'lines'):
        payload.pop(key, None)
    state = dict(payload['state'])
    payload['state'] = state
    state.pop('coupled_lineage', None)  # Available via the revision-pinned custody projection.
    subline = state.get('subline_kitting')
    if isinstance(subline, dict) and 'sublines' in subline:
        # The MES / WMS panel reads subline totals. G4 operation detail stays on HTTP.
        sublines = {
            name: {key: value for key, value in counts.items() if key != 'g4_operations'}
            for name, counts in subline['sublines'].items()
        }
        state['subline_kitting'] = dict(subline, sublines=sublines)
        kpis = wire.get('kpis') or {}
        if kpis.get('subline_kitting') == subline:
            payload['kpis'] = {key: value for key, value in kpis.items() if key != 'subline_kitting'}
    if 'whole_line' in state:
        whole_line = state['whole_line']
        completed = whole_line.get('completed', ())
        jobs = whole_line.get('jobs')
        jobs_iter = jobs.values() if isinstance(jobs, dict) else (jobs if isinstance(jobs, (list, tuple)) else ())
        state['whole_line'] = {
            'active': True,
            'completed_wagons': len(completed),
            'active_wagons': sum(isinstance(job, dict) and job.get('state') != 'complete' for job in jobs_iter),
        }
    if 'rf_mars' in state:
        rf = dict(state['rf_mars'])
        state['rf_mars'] = rf
        for key in ('events', 'wagons', 'lines', 'traffic_audit', 'bottleneck_forecast'):
            rf.pop(key, None)
        if rf.get('v400_flags') is not None:
            rf.pop('v400_flags', None)
            rf.pop('v400_metrics', None)
        # The forecast is ~3 KB per frame; it stays on the HTTP frame and on the
        # revision-pinned ``/api/bottleneck`` projection the console panel reads.
        # fleetMotion reads both station arrays, with the top-level stations taking precedence.
        if 'stations' in rf and rf['stations'] == wire.get('stations'):
            del rf['stations']
        try:
            cutoff = float(wire.get('sim_time_s', 0.0)) - 60.0
        except (TypeError, ValueError):
            cutoff = -60.0
        reservations = {}
        for resource, entries in rf.get('reservations', {}).items():
            retained = [entry for entry in entries if entry[1] >= cutoff]
            if retained:
                reservations[resource] = retained
        # The canvas reconstructs motion from lane, node, and follow-gate bookings.
        # Keep the nonempty reservation signal on frames carrying only lock bookings.
        rf['reservations'] = {
            resource: entries for resource, entries in reservations.items()
            if not resource.startswith(('group:', 'conflict:'))
        } or reservations
        if 'event_time_accounting' in rf:
            accounting = rf['event_time_accounting']
            # The controls sum these records per resource. Preserve those exact totals.
            waits = {}
            for shift in accounting.get('selected_plan_incremental_shift_s', ()):
                resource = shift['resource']
                waits[resource] = waits.get(resource, 0.0) + shift['seconds']
            rf['event_time_accounting'] = {
                key: value for key, value in accounting.items() if not isinstance(value, (dict, list, tuple))
            }
            rf['event_time_accounting']['selected_plan_incremental_shift_s'] = [
                {'resource': resource, 'seconds': seconds} for resource, seconds in waits.items()
            ]
    if 'mes_wms' in state:
        mes = dict(state['mes_wms'])
        state['mes_wms'] = mes
        summary = dict(mes.get('summary') or {})
        summary.setdefault('transaction_count', len(mes.get('transactions', ())))
        summary.pop('subline_summary', None)
        mes['summary'] = summary
        mes.pop('transactions', None)
    return payload


_WS_MESSAGES_FALLBACK_LOCK = RLock()


def _ws_lock_of(h) -> RLock:
    """Return the handle's thread lock, falling back for duck-typed test handles."""
    lock = getattr(h, 'ws_lock', None)
    return lock if lock is not None else _WS_MESSAGES_FALLBACK_LOCK


def _ws_message(h, wire: dict[str, Any], kind: str = 'frame', reset: bool = False) -> str:
    """Serialize each retained live frame once, shared by every socket reader."""
    frame_seq = wire.get('frame_seq')
    controls = ((h.state, h.speed) if kind in ('snapshot', 'status')
                else (wire.get('lifecycle', h.state), wire.get('speed', h.speed)))
    key = (frame_seq, kind, reset, *controls)
    lock = _ws_lock_of(h)
    with lock:
        cached = h.ws_messages.get(key)
    if cached is not None:
        return cached
    payload = dict(_ws_frame_payload(wire), type=kind, snapshot_reset=reset, cursor=frame_seq)
    if kind == 'status':
        payload = dict(_status(h, wire), type='status', summary=_json_value(h.summary))
    if kind == 'snapshot':
        payload.update(lifecycle=h.state, speed=h.speed, summary=_json_value(h.summary))
    text = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    with lock:
        h.ws_messages[key] = text
    return text


def _retain_frame(h: RunHandle | UnifiedRun, frame: dict[str, Any],
                  tape_entry: dict[str, Any] | None) -> None:
    """Append one committed frame (and unified tape row) while ``h.ws_lock`` is held."""
    unified = isinstance(h, UnifiedRun)
    h.frames.append(frame)
    if unified and tape_entry is not None:
        h.tape.append(tape_entry)
        if len(h.tape) > FRAME_RETENTION:
            del h.tape[:-FRAME_RETENTION]
    if len(h.frames) > (FRAME_RETENTION if unified else 4000):
        del h.frames[:-(FRAME_RETENTION if unified else 3000)]
    oldest = h.frames[0]['frame_seq']
    retained = [item for item in list(h.ws_messages.items()) if item[0][0] >= oldest]
    h.ws_messages = dict(retained)


def _publish(h: RunHandle | UnifiedRun) -> dict[str, Any]:
    """Retain a committed wire snapshot and wake the session's socket readers."""
    if isinstance(h, UnifiedRun):
        h.committed = h.session.latest_frame
        frame = _unified_wire(h)
        tape_entry = dict(t=frame['sim_time_s'], **_session_evidence(h.cfg),
                          online_crc_lns_audit=frame['online_crc_lns_audit'],
                          dynamic_recovery_audit=frame['dynamic_recovery_audit'],
                          core_sched_joint=frame['core_sched_joint'],
                          a=[dict(i=a['id'], s=a['state'],
                                  x=(a.get('xy') or (None, None))[0],
                                  y=(a.get('xy') or (None, None))[1], n=a['node'], yaw=None)
                             for a in frame['agvs']])
        with h.ws_lock:
            _retain_frame(h, frame, tape_entry)
    else:
        freshness = dict(availability='simulated', fresh=True, age_s=0)
        frame = _frame(h)
        with h.ws_lock:
            seq = h.frames[-1]['frame_seq'] + 1 if h.frames else 0
            algorithms = [dict(layer='planner', provider_id=h.cfg['planner'], version='legacy',
                               backend='python', input_revision=seq)]
            frame.update(source_status(DataSourceMode.SIMULATION_LIVE), schema_version='1.0.0',
                         session_id=h.run_id, frame_seq=seq, state_revision=seq, lifecycle=h.state,
                         algorithms=algorithms, input_freshness=freshness,
                         sim_time_s=h.sim._step_cursor,
                         source_provenance={'scenario_id': h.cfg['layout'], 'runtime': 'legacy'},
                         corridor_wait_heatmap={'nodes': [], 'corridors': [], 'max_waiting_s': 0.0},
                         sgm_memir=None, **_research_wire(h.cfg, {}))
            _retain_frame(h, frame, None)
    _ws_message(h, frame)
    return frame


async def _driver(h: RunHandle) -> None:
    """Background advance entry point: push frame by frame at the given speed,
    broadcasting as it goes.

    Under TestClient, asyncio.create_task is not driven by the event loop, so a
    synchronous ``_drive_sync()`` is provided that reuses the same advance logic
    for tests to call directly.
    """
    sim = h.sim
    h._started = True
    sim.reset()
    last = time.monotonic()
    try:
        while not sim.is_finished():
            paused = False
            stopped = False
            async with h.writer:
                if h.state == "stopped":
                    stopped = True
                elif h.state == "paused":
                    paused = True
                else:
                    # speed = simulation steps per second; 0 means unlimited
                    if h.speed and h.speed > 0:
                        # Accumulate the fractional step budget across iterations.
                        # Clamping to at least one step per iteration (the previous
                        # behaviour) silently enforced a floor of ~20 steps/s at a 50 ms
                        # loop period, so any requested speed below that ran too fast.
                        # Carrying the remainder makes slow speeds actually slow.
                        h.speed_credit += h.speed * (time.monotonic() - last)
                        budget = int(h.speed_credit)
                        h.speed_credit -= budget
                        budget = min(budget, 2000)
                    else:
                        budget = 200
                    # The CPU-bound step loop must never run on FastAPI's event loop:
                    # `run_in_threadpool(_advance_block(h, budget))` keeps /ws and every
                    # control endpoint responsive while a legacy run advances, exactly
                    # like _unified_driver does for the unified runtime.
                    await run_in_threadpool(lambda: _advance_block(h, budget))
                    _signal_frame_event(h)
            if stopped:
                break
            last = time.monotonic()
            if paused:
                await asyncio.sleep(0.05)
                continue
            if h.speed and h.speed > 0:
                await asyncio.sleep(max(0.01, 0.05))
            else:
                await asyncio.sleep(0)
        async with h.writer:
            if h.state != "stopped":
                h.state = "finished"
                h.finished_step = sim._step_cursor
                h.summary = sim._build_result().summary()
                _publish(h)
                _signal_frame_event(h)
                await run_in_threadpool(_persist, h)
    except Exception as exc:  # pragma: no cover - defensive
        h.state = "error"
        h.summary = {"error": str(exc)}
        _publish(h)
        _signal_frame_event(h)


def _advance_block(h: RunHandle, budget: int) -> int:
    """Advance N steps and record one frame, shared by the async and sync drivers.

    reset() is called automatically on the first invocation so callers need not
    remember to initialize first; otherwise session state such as _load_end does
    not exist yet and blows up inside _try_assign.
    """
    sim = h.sim
    if not getattr(h, "_started", False):
        sim.reset()
        h._started = True
    advanced = 0
    for _ in range(budget):
        if not sim.step_once():
            break
        advanced += 1
        # 回放要逐帧，所以 tape 在**步循环里**记，不是每批记一条：一次 _advance_block
        # 可能推进 200 步，按批记就把 200 步压成一个点，回放会一跳一跳。
        h.tape.append(_tape_entry(h))
        if len(h.tape) > 40_000:
            del h.tape[:10_000]
    if advanced:
        _publish(h)
    return advanced


def _tape_entry(h: RunHandle) -> dict[str, Any]:
    """One replay record per step: where each vehicle was and what it was doing.

    Deliberately holds only what the map draws. A full frame carries the task list,
    counters and route geometry, which is ~40x larger and would make a 10-minute run
    too big to keep in memory or serve over HTTP.
    """
    sim = h.sim
    step = sim._step_cursor
    items = []
    for a in sim.agvs:
        tr = sim._transit.get(a.agv_id)
        xy = _xy_of(sim, a, tr, step)
        items.append({
            "i": a.agv_id,
            "s": a.state.value,
            "x": None if xy is None else xy[0],
            "y": None if xy is None else xy[1],
            "yaw": _yaw_deg(sim, tr),
            "n": a.cur_node,
        })
    return {"t": step, "a": items}


def _xy_of(sim, agv, transit, step: int) -> list[float] | None:
    """Interpolated position along the current edge, or the node it is standing on."""
    if transit:
        src = sim.network.nodes.get(transit[0])
        dst = sim.network.nodes.get(transit[1])
        if src is not None and dst is not None:
            dep, arr = int(transit[2]), int(transit[3])
            span = max(1, arr - dep)
            p = min(1.0, max(0.0, (step - dep) / span))
            return [round(src.x + (dst.x - src.x) * p, 3),
                    round(src.y + (dst.y - src.y) * p, 3)]
    if agv.cur_node:
        n = sim.network.nodes.get(agv.cur_node)
        if n is not None:
            return [round(n.x, 3), round(n.y, 3)]
    return None


def _drive_sync(h: RunHandle, block: int = 200) -> None:
    """Synchronously drive a run to its final state. For tests and batch use."""
    h.sim.reset()
    h._started = True
    guard = 0
    while not h.sim.is_finished():
        if h.state in ("stopped", "paused"):
            return
        _advance_block(h, block)
        guard += 1
        if guard > 100_000:
            raise RuntimeError("synchronous driver did not terminate")
    h.state = "finished"
    h.finished_step = h.sim._step_cursor
    h.summary = h.sim._build_result().summary()
    _publish(h)
    _persist(h)


def _persist(h: RunHandle | UnifiedRun) -> None:
    """Persist one complete run to results/web_runs/<id>/."""
    d = RUNS_DIR / h.run_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text(
        json.dumps(h.cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "summary.json").write_text(
        json.dumps(h.summary or {}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    with _ws_lock_of(h):
        frames_snapshot = list(h.frames[-2000:])
        tape_snapshot = list(h.tape)
    (d / "frames.json").write_text(
        json.dumps(frames_snapshot, ensure_ascii=False), encoding="utf-8")
    (d / "tape.json").write_text(
        json.dumps(tape_snapshot, ensure_ascii=False), encoding="utf-8")
    if isinstance(h, UnifiedRun):
        if h.cfg.get('custom_map_sha256'):
            (d / 'custom_scenario.json').write_text(
                json.dumps(h.scenario.to_dict(), ensure_ascii=False), encoding='utf-8')
        rf = h.committed.state.get('rf_mars', {})
        for name, key, columns in (
            ('tasks', 'transports', ('id', 'origin', 'destination', 'component', 'phase', 'released_s', 'delivered_s')),
            ('agvs', 'carriers', ('id', 'vehicle_class', 'resource', 'transport_id')),
        ):
            with (d / f'{name}.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(('task_id', *columns[1:]) if name == 'tasks' else columns)
                writer.writerows(tuple(row[c] for c in columns) for row in rf.get(key, ()))
        return
    sim = h.sim
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["task_id", "pickup", "dropoff", "priority", "status",
                "assigned_agv", "release_step", "due_step",
                "pickup_step", "complete_step"])
    for t in sim.tasks:
        w.writerow([t.task_id, t.pickup, t.dropoff, t.priority.value,
                    t.status.value, t.assigned_agv or "", t.release_step,
                    t.due_step if t.due_step is not None else "",
                    t.pickup_step if t.pickup_step is not None else "",
                    t.complete_step if t.complete_step is not None else ""])
    (d / "tasks.csv").write_text(buf.getvalue(), encoding="utf-8-sig")
    buf2 = io.StringIO()
    w2 = csv.writer(buf2)
    w2.writerow(["agv_id", "start_node", "busy_steps", "idle_steps",
                 "blocked_steps", "loaded_steps", "deadhead_steps"])
    for a in sim.agvs:
        w2.writerow([a.agv_id, a.start_node, a.busy_steps, a.idle_steps,
                     a.blocked_steps, a.loaded_steps, a.deadhead_steps])
    (d / "agvs.csv").write_text(buf2.getvalue(), encoding="utf-8-sig")

@asynccontextmanager
async def lifespan(_app):
    """Stop drivers and release the bridge when the application shuts down."""
    try:
        yield
    finally:
        tasks = [h.task for h in RUNS.values() if h.task and not h.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        LIVE.detach()


app = FastAPI(title="Multi-AGV Scheduling Console", lifespan=lifespan)


def _api_tokens():
    return os.environ.get('AMR_API_TOKEN', ''), os.environ.get('AMR_VIEWER_TOKEN', '')


def _validate_network_security(host):
    operator, _ = _api_tokens()
    origins = [origin.strip() for origin in os.environ.get('AMR_CORS_ORIGINS', '').split(',') if origin.strip()]
    if host not in {'127.0.0.1', '::1', 'localhost'} and (not operator or not origins or '*' in origins):
        raise RuntimeError('Non-loopback API bind requires AMR_API_TOKEN and an explicit CORS allowlist')


_cors_origins = [x.strip() for x in os.environ.get('AMR_CORS_ORIGINS', '').split(',') if x.strip()]
RATE_MAX_ENTRIES = 10_000
MAX_MAP_BODY_BYTES = 2 * 1024 * 1024
MAX_MAP_NODES = 1000
MAX_MAP_EDGES = 4000
_rate_state = OrderedDict()
_rate_lock = Lock()


def _rate_setting(name, default, *, minimum=0):
    try:
        value = float(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= minimum else default


@app.middleware('http')
async def _control_security(request, call_next):
    operator, viewer = _api_tokens()
    if request.url.path.startswith('/api/') and (operator or viewer) and request.method != 'OPTIONS':
        header = request.headers.get('authorization', '')
        token = header[7:] if header.lower().startswith('bearer ') else ''
        good_op = bool(operator) and hmac.compare_digest(token.encode(), operator.encode())
        good_view = bool(viewer) and hmac.compare_digest(token.encode(), viewer.encode())
        if not (good_op or good_view):
            return JSONResponse({'detail': 'Unauthorized'}, status_code=401)
        if not good_op and request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            return JSONResponse({'detail': 'Forbidden'}, status_code=403)
    limit = _rate_setting('AMR_RATE_LIMIT_RPS', 250.0) if os.environ.get('AMR_RATE_LIMIT_RPS') else 0.0
    if limit > 0 and request.url.path.startswith('/api/'):
        burst = _rate_setting('AMR_RATE_LIMIT_BURST', 250.0, minimum=1)
        key = request.client.host if request.client else 'unknown'
        now = time.monotonic()
        with _rate_lock:
            tokens, previous = _rate_state.pop(key, (burst, now))
            tokens = min(burst, tokens + max(0, now - previous) * limit)
            allowed = tokens >= 1
            _rate_state[key] = (tokens - 1 if allowed else tokens, now)
            if len(_rate_state) > RATE_MAX_ENTRIES:
                _rate_state.popitem(last=False)
        if not allowed:
            return JSONResponse({'detail': 'Rate limit exceeded'}, status_code=429)
    return await call_next(request)


# Registered after _control_security so Starlette inserts CORS outermost: 401/403/429
# responses still carry Access-Control-Allow-Origin, and preflights need no bearer token.
app.add_middleware(CORSMiddleware, allow_origins=_cors_origins, allow_origin_regex=None if _cors_origins else r'^https?://(127\.0\.0\.1|localhost)(:\d+)?$', allow_methods=['*'], allow_headers=['*'], allow_credentials=False)

_DEFAULT_CUSTOM_MAP_REGISTRY = CustomMapRegistry(
    os.environ.get('AMR_CUSTOM_MAPS_DIR') or os.environ.get('AMR_CUSTOM_MAP_DIR'))
app.state.custom_map_registry = _DEFAULT_CUSTOM_MAP_REGISTRY


def _custom_map_registry() -> CustomMapRegistry:
    '''Return the live registry even if app.state's entry was torn down or cleared.'''
    registry = getattr(app.state, 'custom_map_registry', None)
    return registry if registry is not None else _DEFAULT_CUSTOM_MAP_REGISTRY


class AlgorithmSelection(BaseModel):
    """A provider selector with optional version and capability constraints."""

    model_config = ConfigDict(extra='forbid')
    provider_id: str | None = None
    version: str | None = None
    capabilities: list[str] = Field(default_factory=list)


class RunRequest(BaseModel):
    """Validate both legacy simulator and unified runtime launch options."""

    model_config = ConfigDict(extra='forbid')
    layout: str = Field(default="ring")
    n_tasks: int = Field(default=50, ge=1, le=300)
    n_agvs: int = Field(default=4, ge=1, le=200, strict=True)
    seed: int = Field(default=0, ge=0, le=99999)
    aisle_capacity: int = Field(default=2, ge=1, le=4)
    urgent_ratio: float = Field(default=0.15, ge=0.0, le=1.0)
    policy: str = Field(default="preempt_unpicked")
    planner: str = Field(default="static")
    allocator: str = Field(default="greedy")
    max_steps: int = Field(default=120_000, ge=100, le=400_000)
    speed: float = Field(default=0.0, ge=0.0, le=50_000.0)
    mode: DataSourceMode = DataSourceMode.SIMULATION_LIVE
    algorithms: dict[str, str | AlgorithmSelection] = Field(default_factory=dict)
    shift_hours: Literal[8, 16, 20, 24] = 24
    kitting_mode: KittingMode = KittingMode.INTERCHANGEABLE_POOL
    replay_run_id: str | None = None
    reservation_backend: Literal['auto', 'native', 'python_fallback'] = 'auto'
    conflict_lock_mode: Literal['boundary', 'legacy_union'] = 'boundary'
    bay_capacity_mode: Literal['b7_single_dock', 'g4_parallel_bays'] = 'b7_single_dock'
    fleet_model: Literal['legacy_nested', 'non_nested_5class'] = 'legacy_nested'
    dispatch_chaining: bool = False
    admission_control_mode: Literal['legacy_fifo', 'escrow_gated'] = 'legacy_fifo'
    physical_feedback: bool = False
    whole_line_timing_mode: Literal['fast', 'realistic_g4'] = 'fast'
    process_topology_mode: Literal['flat_4branch', 'nested_blocks'] = 'flat_4branch'
    wms_inventory_mode: Literal['legacy_accounting', 'strict_causal'] = 'legacy_accounting'
    asrs_physical_dispatch: bool = False
    f2_disturbance_profile: Literal['nominal', 'perturbed'] = 'nominal'
    release_policy: Literal[
        'static', 'conwip_gated', 'rho_release', 'paced_window_1x', 'uniform_1x', 'edd_spt_sequence',
        'batch_2x', 'batch_5x', 'batch_5x_dense', 'batch_10x',
    ] = 'static'
    shift_days: int = Field(default=1, ge=1, le=4)
    enable_hj_coopt: bool = False
    layout_variant: str = CODESIGN_LEVELS[0]
    enable_online_crc_lns: bool = False
    enable_core_sched_joint: bool = False
    core_sched_variant: Literal['S1_M1_Governor', 'S3_M1_M2_M3_Kitting'] = CORE_GOVERNOR
    enable_dynamic_recovery: bool = False
    traffic_planner_mode: Literal['T0_contiguous', 'T1_path_berth', 'T2_segmented_buffer',
                                  'T3_ea_cpsipp', 'T4_meso_cpsipp', 'T5_closed_loop',
                                  'T6_sgm_memir'] = T0
    enable_traffic_production_feedback: bool = False
    repair_class_mix: str | None = None
    work_budget_matched: bool = False
    station_priority_mode: str = 'fifo'
    enable_commitment_preemption: bool = False
    enable_pdg_liveness: bool = False
    enable_r3_runtime: bool = False
    #: v400 projection track (M2-Ext-V4). Off by default; ignored by runtimes that
    #: do not declare it yet so the console stays compatible across the W1 merge.
    enable_v400: bool = False
    wip_cap: int = Field(default=6, ge=1, le=50)
    model_preset: Literal['custom', 'M2-Lite', 'M2-Std', 'M2-Ext', 'M2-Ext-V4'] | None = None
    execution_strategy: Literal['standard', 'a0_core_sched', 'a0_convoy', 'a1_traffic_org', 'a2_codesign'] | None = None


    authority_level: OptimizationAuthority = A0
    enable_smart_chaining: bool = False
    enable_fixed_layout_convoy: bool = False
    enable_a1_traffic_org: bool = False
    fixed_layout_contract: bool = False

    @model_validator(mode='before')
    @classmethod
    def apply_execution_strategy(cls, values):
        """Resolve an optional product profile before validating legacy flags."""
        if not isinstance(values, dict) or values.get('execution_strategy') is None:
            return values
        strategy = values['execution_strategy']
        if strategy not in {'standard', 'a0_core_sched', 'a0_convoy', 'a1_traffic_org', 'a2_codesign'}:
            return values
        resolved = dict(values, authority_level='A0_FIXED_STRICT', layout_variant='L0_frozen',
                        enable_core_sched_joint=False, enable_smart_chaining=False,
                        enable_fixed_layout_convoy=False, enable_a1_traffic_org=False,
                        fixed_layout_contract=False, core_sched_variant=CORE_GOVERNOR)
        if strategy == 'a0_core_sched':
            resolved['enable_core_sched_joint'] = True
        elif strategy == 'a0_convoy':
            resolved['enable_fixed_layout_convoy'] = True
            resolved['enable_smart_chaining'] = True
        elif strategy == 'a1_traffic_org':
            resolved.update(authority_level='A1_FIXED_TRAFFIC_ORG', enable_a1_traffic_org=True)
        elif strategy == 'a2_codesign':
            resolved.update(authority_level='A2_LAYOUT_CODESIGN', fixed_layout_contract=False,
                            layout_variant=values.get('layout_variant', 'L1_dock_decoupled'))
            if resolved['layout_variant'] == 'L0_frozen':
                resolved['layout_variant'] = 'L1_dock_decoupled'
        return resolved

    @field_validator('layout_variant')
    @classmethod
    def validate_layout_variant(cls, value: str) -> str:
        if value not in CODESIGN_LEVELS:
            raise ValueError(f'layout_variant must be one of {", ".join(CODESIGN_LEVELS)}')
        return value


class UrgentRequest(BaseModel):
    pickup: str | None = None
    dropoff: str | None = None
    due_slack: int = Field(default=300, ge=1, le=100_000)
    component: str = 'brake_valve'
    existing_job_id: int | None = Field(default=None, ge=0)
    wagon_id: int | None = Field(default=None, ge=0)
    allow_preempt_unpicked: bool | None = None
    message_id: str | None = Field(default=None, min_length=1, max_length=200)


class SpeedRequest(BaseModel):
    speed: float = Field(ge=0.0, le=50_000.0)


def _custom_map(map_id):
    try:
        return _custom_map_registry().get(map_id)
    except KeyError as exc:
        raise HTTPException(404, f'Unknown custom map: {map_id}') from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _scenario(layout):
    if layout.startswith('custom:'):
        return _custom_map(layout).spec
    try:
        return scenario_loader.load_scenario(layout)
    except KeyError as exc:
        raise HTTPException(400, f'Unknown layout: {layout}') from exc


@lru_cache(maxsize=len(CODESIGN_LEVELS))
def _railway_codesign(level):
    return build_codesign_layout(_scenario('railway03_slp'), level)


def _what_if_spec(layout, level):
    if level == CODESIGN_LEVELS[0]:
        return _scenario(layout)
    if layout != 'railway03_slp' or level not in CODESIGN_LEVELS:
        raise ValueError('Layout variants L1-L3 require railway03_slp and a recognized co-design level')
    return _railway_codesign(level)


def _scenario_map(spec):
    """Keep the console graph contract alongside the registered physical metadata."""
    data = spec.to_dict()
    bundle = data.pop('runtime_bundle')
    codesign = (bundle or {}).get('codesign')
    if codesign:
        data.update(scenario_id=codesign['base_scenario_id'], layout_variant=codesign['level'])
    data.setdefault('layout_variant', CODESIGN_LEVELS[0])
    coordinates = {n['id']: (n['x'], n['y']) for n in data['nodes']}
    kinds = {'station': 'STATION', 'service_dock': 'STATION', 'dock': 'STATION', 'staging': 'BUFFER'}
    for node in data['nodes']:
        node['kind'] = kinds.get(node.get('kind', node.get('type')), 'AISLE')
    for edge in data['edges']:
        src, dst = edge['source'], edge['target']
        edge.update(src=src, dst=dst, length=edge.get('length_m', math.dist(coordinates[src], coordinates[dst])))
    graph = {key: data[key] for key in ('nodes', 'edges')}
    canonical = json.dumps(graph, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    data['graph_sha256'] = sha256(canonical.encode('utf-8')).hexdigest()
    return data


def _recorded_wire_for_frame(h: UnifiedRun, frame: dict[str, Any]) -> dict[str, Any] | None:
    """Return the recorded source wire frame corresponding to a replayed commit."""
    if not h.recorded_wires:
        return None
    prov = frame.get('source_provenance')
    recorded_seq = prov.get('recorded_frame_seq') if isinstance(prov, dict) else None
    cursor = getattr(h.session, '_cursor', 0) - 1
    if 0 <= cursor < len(h.recorded_wires):
        candidate = h.recorded_wires[cursor]
        if recorded_seq is None or candidate.get('frame_seq') == recorded_seq:
            return candidate
    if recorded_seq is not None:
        for candidate in h.recorded_wires:
            if candidate.get('frame_seq') == recorded_seq:
                return candidate
    return None


def _recorded_research_config(source, frames):
    resolved = {}
    for key, default in RESEARCH_DEFAULTS.items():
        found = [source[key]] if key in source else []
        for frame in frames:
            provenance = frame.get('source_provenance') or {}
            if key in provenance:
                found.append(provenance[key])
            if key in frame:
                found.append(frame[key])
        for value in found:
            if type(value) is not type(default) or (key == 'layout_variant' and value not in CODESIGN_LEVELS):
                raise ValueError(f'Invalid recorded {key}')
            if value != found[0]:
                raise ValueError(f'Inconsistent recorded {key} across header and frames')
        resolved[key] = found[0] if found else default
    return resolved


def _research_wire(config, rf):
    return dict({key: config.get(key, default) for key, default in RESEARCH_DEFAULTS.items()},
                online_crc_lns_audit=rf.get('online_crc_lns_audit', {'enabled': False}),
                dynamic_recovery_audit=rf.get('dynamic_recovery_audit', {'enabled': False}))


def _core_sched_telemetry(config, rf, source_wire=None):
    if source_wire is not None and 'core_sched_joint' in source_wire:
        return source_wire['core_sched_joint']
    audit = rf.get('core_sched_joint_audit')
    if audit is None:
        return None
    return dict(audit, enabled=True, variant=config.get('core_sched_variant'), wait_share=audit['rolling_wait_share'])


def _unified_wire(h):
    frame = h.committed.to_dict()
    state = frame['state']
    rf = state.get('rf_mars', {}) if isinstance(state, dict) else {}
    legacy = state.get('legacy_console')
    if legacy is not None:
        display = legacy
    else:
        agvs = []
        for carrier in rf.get('carriers', ()):
            node = carrier.get('node_id', carrier.get('source_node_id'))
            agvs.append(dict(id=carrier['id'], node=node, pos=node, xy=carrier.get('xy'),
                             path=[], task=carrier['transport_id'],
                             state='IDLE' if carrier['transport_id'] is None else 'TO_PICKUP'))
        completed = sum(w.get('completed_s') is not None for w in rf.get('wagons', ()))
        display = dict(agvs=agvs, counts={'completed': completed}, n_tasks=h.cfg['n_tasks'],
                       deadlock_breaks=0, preemptions=0)
    source_wire = _recorded_wire_for_frame(h, frame)
    telemetry_source = source_wire if source_wire is not None else frame
    effective_mode, _, hj_effective_flags = _effective_traffic_status(h, rf, telemetry_source)
    research = _research_wire(h.cfg, rf)
    evidence = _session_evidence(h.cfg)
    state.update(research, **evidence)
    frame['kpis'].update(research)
    frame['source_provenance'].update({key: research[key] for key in RESEARCH_DEFAULTS})
    frame.update(evidence)
    frame['source_provenance'].update(evidence)
    return dict(frame, **display, **research, run_id=h.run_id, step=frame['sim_time_s'], n_agvs=len(display['agvs']),
                lifecycle=h.state, speed=h.speed, finished_step=h.finished_step, summary=h.summary,
                traffic_planner_mode=effective_mode,
                hj_effective_flags=hj_effective_flags,
                corridor_wait_heatmap=_corridor_wait_heatmap(h, rf),
                sgm_memir=_sgm_memir_payload(h, rf, telemetry_source),
                traffic_counters=_traffic_counters_payload(h, telemetry_source),
                core_sched_joint=_core_sched_telemetry(h.cfg, rf, source_wire))


def _raw_recording(run_id) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    """Retrieve a recorded run's config and raw wire frames from memory or disk."""
    h = RUNS.get(run_id)
    if h is not None:
        with _ws_lock_of(h):
            frames = [dict(frame) for frame in h.frames]
        return h.cfg, tuple(frames)
    record = get_run(run_id)
    frames = record['frames']
    if frames and 'state_revision' not in frames[0]:
        # Older persisted runs have only legacy frame fields and no versioned metadata.
        frames = [dict(frame, session_id=run_id, frame_seq=i, state_revision=i,
                       sim_time_s=frame['step'], **source_status(DataSourceMode.SIMULATION_LIVE))
                  for i, frame in enumerate(frames)]
    return record['config'], tuple(frames)


def _recording(run_id):
    """Retrieve a recorded run from memory or from the existing history store."""
    cfg, frames = _raw_recording(run_id)
    return cfg, tuple(map(recorded_frame, frames))


def _hj_coopt_for_options(
    traffic_planner_mode: str,
    enable_traffic_production_feedback: bool,
    enable_hj_coopt: bool,
) -> HJCoOptConfig | None:
    """Resolve the exact HJCoOptConfig for a unified run request."""
    if enable_traffic_production_feedback:
        if traffic_planner_mode == T6:
            return HJCoOptConfig(
                enable_traffic_production_feedback=True,
                enable_regime_gated_feedback=True,
                enable_kit_3h_wip_control=False,
                enable_cvcr_preempt_gate=True,
                enable_pdg_recovery=True,
                enable_bottleneck_intervention=True,
            )
        return HJCoOptConfig(
            enable_traffic_production_feedback=True,
            enable_kit_3h_wip_control=True,
            enable_cvcr_preempt_gate=True,
            enable_pdg_recovery=True,
            enable_bottleneck_intervention=True,
        )
    if enable_hj_coopt:
        return HJCoOptConfig()
    return None


def _hj_flags_from_config(hj_cfg: HJCoOptConfig | None) -> dict[str, bool]:
    """Extract all effective per-flag booleans from an HJCoOptConfig instance."""
    return {
        key: bool(getattr(hj_cfg, key)) if hj_cfg is not None else False
        for key in _HJ_EFFECTIVE_KEYS
    }


def _session_evidence(config):
    return {key: config[key] for key in SESSION_EVIDENCE if key in config}


def _recorded_session_evidence(source, frames):
    evidence = {}
    for key in SESSION_EVIDENCE:
        # Older recordings also have actuation_enabled, but no authority metadata.
        if key == 'actuation_enabled':
            continue
        values = [row[key] for row in (source, *frames) if key in row]
        if values:
            if any(value != values[0] for value in values[1:]):
                raise ValueError(f'Inconsistent recorded {key}')
            evidence[key] = values[0]
    return evidence


def _supports_custom_production(spec):
    """The RF-MARS production adapter consumes the canonical G4/G5 schema and workload."""
    baseline = _scenario('railway03_slp').runtime_bundle
    bundle = spec.runtime_bundle
    return all(bundle.get(section) == baseline.get(section) for section in ('G4', 'G5')) and all(
        bundle.get('stage_map', {}).get(stage) for stage in STAGES)


def _configure_session(req, config, spec, custom):
    authority = req.authority_level
    variant = config['layout_variant'] != CODESIGN_LEVELS[0]
    if variant and 'authority_level' not in req.model_fields_set:
        authority = A2  # Compatibility for v2.10 callers selecting L1-L3.
    if req.enable_core_sched_joint:
        if authority == A2:
            raise ValueError('CoRe-Sched joint optimization requires strict A0 fixed-layout authority, not A2 co-design')
        if authority != A0:
            raise ValueError('CoRe-Sched joint optimization requires A0_FIXED_STRICT')
    flags = {key: getattr(req, key) for key in FIXED_FLAGS}
    AuthorityGuard.require_traffic_organization(authority, flags['enable_a1_traffic_org'])
    if flags['enable_fixed_layout_convoy'] and authority != A0:
        raise ValueError('B2 Strict-A0 Convoy requires A0_FIXED_STRICT')
    if variant != (authority == A2):
        raise ValueError('A2 Layout Co-Design requires an L1-L3 railway03_slp clone; A0/A1 require L0')
    if authority == A2:
        if any(flags.values()):
            raise ValueError('Track A fixed-layout flags cannot run on an A2 co-design clone')
        baseline = ThreeLayerFingerprint.from_scenario(_scenario(config['layout']))
        AuthorityGuard.verify(A2, baseline, ThreeLayerFingerprint.from_scenario(spec))
        audit = validate_six_graph_bundle(spec, fleet_size=req.n_agvs)
        if not audit.valid:
            raise ValueError(f'A2 six-graph validation failed: {audit.errors}')
    report = _map_maturity_report(spec)
    if req.model_preset in M2_EXT_PRESETS and authority != A2:
        require_m2_ext_map(spec, req.n_agvs)
    maturity = custom.maturity if custom else report.level.name if report.level is not None else None
    production = custom is not None and req.model_preset in {'M2-Lite', 'M2-Std', *M2_EXT_PRESETS}
    if production and custom.tier != CustomMapTier.PRODUCTION_MAP:
        raise ValueError(f'{custom.map_id} ({maturity}) does not support production presets; MV5 required')
    explicit_a0 = authority == A0 and 'authority_level' in req.model_fields_set
    fixed = custom is not None or any(flags.values()) or authority == A1 or explicit_a0 or req.enable_core_sched_joint
    if fixed and (maturity is None or MapMaturityLevel[maturity] < MapMaturityLevel.MV3):
        raise ValueError(f'{spec.scenario_id} ({maturity}) supports navigation preview only for Track A; fleet sessions require MV3')
    if (fixed or custom) and req.mode is not DataSourceMode.SIMULATION_LIVE:
        raise ValueError('Fixed-layout controls require live simulation')
    if custom:
        if production and (any(flags.values()) or authority != A0 or not _supports_custom_production(spec)):
            raise ValueError('Custom production requires canonical G4/G5 and the A0 production adapter')
        if req.model_preset in M2_EXT_PRESETS and (report.level is None or report.level < MapMaturityLevel.MV5):
            raise ValueError('M2-Ext requires physical-feedback route evidence')
        slots = _custom_parking_slots(spec, report.authored_parking_slots)
        if req.n_agvs > slots:
            raise ValueError(f'{custom.map_id}: fleet exceeds {slots} authored parking slots')
        if req.physical_feedback and not production:
            raise ValueError('Fleet probes require the authored custom-map simulation adapter')
    flags['fixed_layout_contract'] = fixed
    return dict(authority_level=authority.value if fixed or authority == A2 else None, map_maturity=maturity,
                **({'custom_map_sha256': spec.asset_sha256} if custom else {}), fixed_layout_flags=flags,
                hil_boundary=HIL_BOUNDARY, actuation_enabled=False,
                session_scope='custom_production' if production else 'fleet_probe' if custom else 'unified_runtime')


#: The M2-Ext family shares every map-maturity and slot guard; ``M2-Ext-V4`` only
#: adds the v400 projection track on top of the canonical nested profile.
M2_EXT_PRESETS = ('M2-Ext', 'M2-Ext-V4')


def _accepts_session_kwarg(name: str) -> bool:
    """Whether the imported ``UnifiedSession`` declares one optional keyword.

    ``enable_v400`` is added by the v400 runtime merge. The web console ships
    independently of that merge, so an optional keyword is forwarded only when the
    installed ``UnifiedSession.__init__`` really accepts it.
    """
    try:
        return name in inspect.signature(UnifiedSession.__init__).parameters
    except (TypeError, ValueError):  # pragma: no cover - C-extension session
        return False


def _resolved_preset_cfg(name: str | None) -> dict[str, Any]:
    """Resolve an M2 preset name, tolerating a not-yet-merged ``M2-Ext-V4``.

    ``M2-Ext-V4`` is the v400 projection profile. Until the runtime registers it the
    console must still launch: the request keeps its ``enable_v400`` intent and the
    canonical ``M2-Ext`` options are used, instead of failing with a 500.
    """
    if name is None or name == 'custom':
        return {}
    try:
        return resolve_preset(name)
    except ValueError:
        if name in M2_EXT_PRESETS:
            return resolve_preset('M2-Ext')
        raise


def _replay_session_spec(run_id, config):
    """Pin uploaded geometry to the original run, even after registry deletion."""
    if not config['layout'].startswith('custom:'):
        return _what_if_spec(config['layout'], config['layout_variant'])
    handle = RUNS.get(run_id)
    if isinstance(handle, UnifiedRun):
        spec = handle.scenario
    else:
        path = RUNS_DIR / run_id / 'custom_scenario.json'
        if not path.is_file():
            raise ValueError('The recording has no pinned custom map snapshot')
        data = json.loads(path.read_text(encoding='utf-8'))
        data.pop('node_count', None)
        spec = scenario_loader.ScenarioSpec(**data)
    if spec.scenario_id != config['layout'] or spec.asset_sha256 != config.get('custom_map_sha256'):
        raise ValueError('The replay custom map does not match the recorded identity')
    return spec


def _new_unified(req, run_id, created):
    recording = ()
    raw_frames: tuple[dict[str, Any], ...] = ()
    config = req.model_dump(mode='json')
    if req.enable_core_sched_joint and req.mode is not DataSourceMode.SIMULATION_LIVE:
        raise ValueError('CoRe-Sched requires live simulation')
    if req.mode is DataSourceMode.OFFLINE_REPLAY:
        if not req.replay_run_id:
            raise ValueError('OFFLINE_REPLAY requires replay_run_id')
        source, raw_frames = _raw_recording(req.replay_run_id)
        recording = tuple(map(recorded_frame, raw_frames))
        if not recording:
            raise ValueError('The source run has no recorded frames')
        if 'layout' in req.model_fields_set and req.layout != source['layout']:
            raise ValueError('Replay layout must match the recorded layout')
        for key in ('layout', 'n_tasks', 'n_agvs', 'shift_hours'):
            if key in source:
                config[key] = source[key]
        config.pop('authority_level', None)
        config.update(_recorded_research_config(source, raw_frames))
        config.update(_recorded_session_evidence(source, raw_frames))
        # Never let RunRequest defaults masquerade as recorded source-config metadata.
        for key in (
            'traffic_planner_mode', 'enable_traffic_production_feedback',
            'enable_hj_coopt', 'hj_effective_flags', 'enable_core_sched_joint', 'core_sched_variant',
        ):
            if key in source:
                val = source[key]
                config[key] = dict(val) if isinstance(val, dict) else val
            else:
                config.pop(key, None)
    elif req.replay_run_id is not None:
        raise ValueError('replay_run_id requires OFFLINE_REPLAY')

    elif req.mode is DataSourceMode.PHYSICAL_F3_DEFERRED and any(
        config[key] != default for key, default in RESEARCH_DEFAULTS.items()
    ):
        raise ValueError('What-if layouts and research algorithms require live simulation')

    if recording:
        spec = _replay_session_spec(req.replay_run_id, config)
        config.setdefault('authority_level', (A0 if config['layout_variant'] == CODESIGN_LEVELS[0] else A2).value)
        config.setdefault('fixed_layout_flags', dict.fromkeys(FIXED_FLAGS, False))
        level = _map_maturity_report(spec).level
        config.setdefault('map_maturity', level.name if level is not None else None)
        config.update(hil_boundary=HIL_BOUNDARY, actuation_enabled=False)
    else:
        custom = _custom_map(req.layout) if req.layout.startswith('custom:') else None
        spec = custom.spec if custom else _what_if_spec(config['layout'], config['layout_variant'])
        config.update(_configure_session(req, config, spec, custom))
    fixed_flags = config['fixed_layout_flags']
    fleet_probe = config.get('session_scope') == 'fleet_probe'
    custom_production = not recording and config.get('session_scope') == 'custom_production'
    runtime_spec = (replace(spec, edges=tuple({'two_way': False, **edge} for edge in spec.edges))
                    if custom_production else spec)
    preset_cfg = _resolved_preset_cfg(req.model_preset)
    def _opt(field_name: str):
        if field_name in req.model_fields_set:
            return getattr(req, field_name)
        return preset_cfg.get(field_name, getattr(req, field_name))

    req_selections = {
        layer: value.model_dump(exclude_none=True) if isinstance(value, AlgorithmSelection) else value
        for layer, value in req.algorithms.items()
    }
    selections = {**preset_cfg.get('algorithm_selections', {}), **req_selections}
    planner = req.planner if req.planner not in PLANNERS else None
    if 'planner' in req.model_fields_set and req.planner == 'spacetime':
        raise ValueError('spacetime is only available with the legacy simulator')
    registry = AlgorithmRegistry(force_fallback=True) if req.reservation_backend == 'python_fallback' else None
    release = _opt('release_policy')
    paced = release in RELEASE_POLICIES
    workload = (build_release_workload(req.seed, policy=release if paced else 'uniform_1x',
                                      daily_wagons=req.n_tasks, days=req.shift_days)
                if paced or req.shift_days > 1 else make_workload(req.seed, waves=1, wagons_per_wave=req.n_tasks))
    if fleet_probe:
        workload = Workload(())  # Only explicitly injected transport demand, no fabricated production.
    if (paced or req.shift_days > 1) and 'max_steps' not in req.model_fields_set:
        config['max_steps'] = max(req.max_steps, req.shift_days * 86400)
    hj_coopt = _hj_coopt_for_options(
        req.traffic_planner_mode,
        req.enable_traffic_production_feedback,
        req.enable_hj_coopt,
    )
    if req.mode is not DataSourceMode.OFFLINE_REPLAY:
        config['traffic_planner_mode'] = req.traffic_planner_mode
        config['enable_traffic_production_feedback'] = bool(
            hj_coopt.enable_traffic_production_feedback if hj_coopt is not None else False
        )
        config['hj_effective_flags'] = _hj_flags_from_config(hj_coopt)
    kitting_variant = req.core_sched_variant == CORE_KITTING
    core_config = CoReSchedJointConfig(enable_deadline_pacer=kitting_variant,
                                      enable_kitting_critical_chain=kitting_variant, enable_joint_cvcr_search=False)
    # ``enable_v400`` only exists once the W1 runtime merge lands. Forward it exactly
    # when the imported signature declares it, and stay silent (v400 disabled by the
    # runtime itself) before that, so no release depends on merge order.
    v400_kwargs = {'enable_v400': req.enable_v400} if _accepts_session_kwarg('enable_v400') else {}
    session = UnifiedSession(
        run_id, runtime_spec, mode=req.mode, recording=recording, planner=planner, algorithm_selections=selections,
        config=RunConfig(fleet_size=req.n_agvs, seed=req.seed, horizon_s=config['max_steps']),
        shift_calendar=ShiftCalendar.preset(req.shift_hours), reservation_backend=req.reservation_backend,
        algorithm_registry=registry,
        workload=workload,
        freshness_s=DEFAULT_STALE_AFTER, frame_retention=FRAME_RETENTION,
        couple_wheelset_line=not fleet_probe, kitting_mode=_opt('kitting_mode'),
        conflict_lock_mode=_opt('conflict_lock_mode'), bay_capacity_mode=_opt('bay_capacity_mode'),
        fleet_model=_opt('fleet_model'), dispatch_chaining=_opt('dispatch_chaining'),
        admission_control_mode=_opt('admission_control_mode'), physical_feedback=_opt('physical_feedback'),
        whole_line_timing_mode=_opt('whole_line_timing_mode'),
        process_topology_mode=_opt('process_topology_mode'),
        wms_inventory_mode=_opt('wms_inventory_mode'),
        asrs_physical_dispatch=_opt('asrs_physical_dispatch'),
        f2_disturbance_profile=_opt('f2_disturbance_profile'),
        release_policy='static' if paced else release,
        hj_coopt=hj_coopt,
        traffic_planner_mode=req.traffic_planner_mode, traffic_audit=True,
        repair_class_mix=req.repair_class_mix, work_budget_matched=req.work_budget_matched,
        station_priority_mode=req.station_priority_mode,
        enable_commitment_preemption=req.enable_commitment_preemption,
        enable_pdg_liveness=req.enable_pdg_liveness,
        enable_r3_runtime=req.enable_r3_runtime,
        enable_online_crc_lns=config['enable_online_crc_lns'],
        enable_core_sched_joint=req.enable_core_sched_joint, core_sched_config=core_config,
        enable_dynamic_recovery=config['enable_dynamic_recovery'],
        wip_cap=req.wip_cap,
        model_preset=(req.model_preset if preset_cfg else None),
        authority_level=config['authority_level'], **(fixed_flags if not recording else {}),
        **v400_kwargs,
    )
    if custom_production:
        engine = session._engine
        stage_map = spec.runtime_bundle['stage_map']
        if any(tuple(engine.topology.facilities[stage]) != tuple(stage_map[stage]) for stage in STAGES):
            raise ValueError('Custom production stage docks do not match the RF-MARS adapter bindings')
        if engine._parking_audit.get('overflow_berths'):
            raise ValueError('Custom production would require unauthored parking')
    if req.mode is DataSourceMode.OFFLINE_REPLAY and recording:
        session.replay_next()
    # Legacy recordings and bridge poses use the legacy network coordinate system.
    if ((recording and 'legacy_console' in recording[0].state)
            or (req.mode is DataSourceMode.PHYSICAL_F3_DEFERRED and spec.scenario_id == 'workshop')):
        graph = _nodes_of(build_layout(spec.scenario_id))
    else:
        graph = _scenario_map(spec)
    if recording and source.get('effective_config'):
        config['effective_config'] = dict(source['effective_config'])
    elif not recording:
        for key in preset_cfg:
            if hasattr(req, key):
                config[key] = plain(_opt(key))
        config['algorithms'] = selections
        config['effective_config'] = {key: value for key, value in config.items() if key != 'effective_config'}
    h = UnifiedRun(run_id, session, config, created, req.speed, graph, spec, recording, recorded_wires=raw_frames)
    if len(recording) == 1:
        _finish(h, 'finished')
    return h


def _advance_unified(h, budget):
    """Execute one bounded tick or consume one recorded frame."""
    if h.session.mode is DataSourceMode.OFFLINE_REPLAY:
        return h.session.replay_next()
    if h.session.mode is DataSourceMode.PHYSICAL_F3_DEFERRED:
        target = max(h.committed.sim_time_s, time.monotonic() - h.started_at)
        evidence = LIVE.observation(sim_time_s=target, revision=h.committed.state_revision)
        if evidence is not None and evidence.identity != h.observation_id:
            if evidence.sim_time_s < h.committed.sim_time_s:
                evidence = replace(evidence, sim_time_s=h.committed.sim_time_s)
            h.session.submit_observation(evidence)
            h.observation_id = evidence.identity
        return h.session.step_to(target)
    return h.session.step_to(min(h.cfg['max_steps'], h.committed.sim_time_s + budget))


def _finish(h, state):
    h.state = state
    h.finished_step = h.session.latest_frame.sim_time_s
    rf = h.session.latest_frame.state.get('rf_mars', {})
    engine = h.session._engine
    offered = len(engine.workload.wagons) if engine is not None else h.cfg['n_tasks']
    h.summary = dict(makespan_seconds=h.finished_step, tasks_total=offered,
                     tasks_completed=sum(w['completed_s'] is not None for w in rf.get('wagons', ())))


def _advance_and_publish_unified(h: UnifiedRun, budget: int, replayed: int) -> int:
    """Run one unified tick + wire projection + WS JSON serialization off the event loop."""
    _advance_unified(h, budget)
    replayed += bool(h.recording)
    if h.session.mode is DataSourceMode.SIMULATION_LIVE and h.session.latest_frame.sim_time_s >= h.cfg['max_steps']:
        _finish(h, 'finished')
    elif h.recording and replayed == len(h.recording):
        _finish(h, 'finished')
    _publish(h)
    return replayed


def _signal_frame_event(h: RunHandle | UnifiedRun) -> None:
    ev = h.frame_event
    if ev is not None:
        h.frame_event = asyncio.Event()
        ev.set()


async def _unified_driver(h):
    """Pace a unified source and publish only successfully committed runtime frames."""
    last = time.monotonic()
    next_tick = last
    credit = 0.0
    replayed = 1 if h.recording else 0
    try:
        while h.state in ('running', 'paused'):
            delay = 0.25 if h.session.mode is DataSourceMode.PHYSICAL_F3_DEFERRED else max(0.001, next_tick - time.monotonic())
            await asyncio.sleep(delay)
            now = time.monotonic()
            elapsed, last = min(0.12, max(0.0, now - last)), now
            # Target crisp ~25 Hz keyframes with bounded per-tick sim advance so one
            # slow dispatch never triggers a large-budget catch-up death spiral.
            next_tick = now + 0.04
            async with h.writer:
                if h.state != 'running':
                    continue
                if h.session.mode is DataSourceMode.SIMULATION_LIVE and h.speed:
                    max_budget = 12 if h.speed <= 240 else (40 if h.speed <= 1000 else 200)
                    credit = min(float(max_budget), credit + elapsed * h.speed)
                    budget = min(max_budget, int(credit))
                    credit -= budget
                    if not budget:
                        continue
                else:
                    budget = 60
                replayed = await run_in_threadpool(_advance_and_publish_unified, h, budget, replayed)
                _signal_frame_event(h)
        if h.state == 'finished' and h.session.mode is DataSourceMode.SIMULATION_LIVE:
            await run_in_threadpool(_persist, h)
    except Exception as exc:
        log.exception("Unified driver failed for run %s", h.run_id)
        h.state = 'error'
        h.summary = {'error': str(exc)}
        try:
            _publish(h)
        except Exception:
            log.exception("Unified driver could not publish error state for run %s", h.run_id)
    finally:
        _signal_frame_event(h)


def _start_driver(h):
    if AUTO_DRIVE and h.state == 'running' and (h.task is None or h.task.done()):
        driver = _unified_driver if isinstance(h, UnifiedRun) else _driver
        h.task = asyncio.create_task(driver(h))


def _read_evidence(filename):
    path = V2100_EVIDENCE / filename
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=1)
def _w1_codesign_evidence():
    summary = _read_evidence('w1_codesign_summary.json')
    if (isinstance(summary, dict) and summary.get('schema') == 'amr.v300.w1_codesign_summary.v1'
            and isinstance(summary.get('empirical_w1'), dict) and isinstance(summary.get('capex'), dict)):
        check = dict(summary)
        digest_hex = check.pop('content_sha256', None)
        if digest_hex == canonical_sha256(check):
            return summary['empirical_w1'], summary['capex']
    report = _read_evidence('w1_layout_codesign.json')
    if (not isinstance(report, dict) or report.get('schema') != 'amr.v2100.w1.layout_codesign.v1'
            or report.get('panel_complete') is not True or report.get('safety_failures') != []):
        return None, None
    protocol = report['protocol']
    planner, production_regime = T6, 'R5_Cal'
    cells = {(row['layout'], row['suite'], row['cell']): row for row in report['cell_means']
             if row['planner'] == planner and row['n'] == len(protocol['seeds'])}
    levels = {}
    for level in CODESIGN_LEVELS:
        saturated = cells.get((level, '1A', 100))
        production = cells.get((level, '1B', production_regime))
        if saturated and production:
            levels[level] = dict(
                **{key: saturated[key] for key in ('jobs_per_hour', 'mean_traveling', 'peak_traveling')},
                **{key: production[key] for key in ('within_3h_from_arrival_ratio', 'within_3h_from_disassembly_ratio')},
            )
    empirical = dict(source='empirical_w1', run_id=report['run_id'], planner=planner, saturated_fleet_size=100,
                     saturated_horizon_s=protocol['saturated_horizon_s'], seeds=protocol['seeds'],
                     production_regime=production_regime, levels=levels)
    capex = report['capex']
    fields = ('investment', 'layout', 'cost', 'delta_jobs_per_hour', 'delta_mean_traveling',
              'delta_wait_share', 'pareto_optimal', 'safety_passed')
    portfolio = dict(source='empirical_w1', planner=capex['planner'], regime=capex['regime'],
                     capex_budget=capex['capex_budget'],
                     options=[{key: row[key] for key in fields} for row in capex['investments']])
    return empirical, portfolio


@lru_cache(maxsize=len(CODESIGN_LEVELS))
def _structural_cut(level):
    return compute_structural_capacity_bound(_railway_codesign(level))


@lru_cache(maxsize=32)
def _codesign_analysis(fleet_size):
    levels = {}
    for level in CODESIGN_LEVELS:
        cut = _structural_cut(level)
        audit = validate_six_graph_bundle(_railway_codesign(level), fleet_size=fleet_size)
        levels[level] = dict(source='analytical', cycle_rank=cut.cycle_rank, bridges=cut.bridges,
                             safe_wait_nodes=cut.safe_wait_count, validator_valid=audit.valid,
                             validator_errors=audit.errors, cut_capacity_ceiling_jobs_per_h=cut.max_jobs_per_hour_bound,
                             top_chokes=cut.resources[:5])
    return levels


def _analytical_capex(levels):
    # Cumulative illustrative civil-work costs in the W1 model's cost units.
    options, best_ceiling = [], -math.inf
    for level, cost in zip(CODESIGN_LEVELS, (0.0, 25.0, 50.0, 100.0)):
        ceiling = levels[level]['cut_capacity_ceiling_jobs_per_h']
        frontier = ceiling is not None and ceiling > best_ceiling
        options.append(dict(investment=level, layout=level, cost=cost, pareto_optimal=frontier,
                            cut_capacity_ceiling_jobs_per_h=ceiling))
        if frontier:
            best_ceiling = ceiling
    return dict(source='analytical', options=options)


@app.get('/api/codesign/analyze')
def codesign_analyze(fleet_size: int = 100, include_capex: bool = True) -> dict[str, Any]:
    fleet_size = max(10, min(200, fleet_size))
    levels = _codesign_analysis(fleet_size)
    empirical, portfolio = _w1_codesign_evidence()
    return dict(scenario_id='railway03_slp', fleet_size=fleet_size, levels=levels, empirical_w1=empirical,
                capex=(portfolio or _analytical_capex(levels)) if include_capex else None)


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {
        "layouts": ['ring', 'grid', 'hub', 'workshop'],
        "planners": sorted(PLANNERS),
        "allocators": sorted(ALLOCATORS),
        "policies": sorted(POLICIES),
        "defaults": RunRequest().model_dump(),
    }


def _custom_parking_slots(spec, default):
    # The lightweight format also permits a node-to-capacity mapping.
    parking = _parking({'parking_nodes': spec.runtime_bundle.get('parking_nodes')}, {n['id']: n for n in spec.nodes})
    return sum(parking.values()) if parking else default


def _map_maturity_report(spec):
    parking = spec.runtime_bundle.get('parking_nodes')
    if hasattr(parking, 'items'):
        bundle = dict(spec.runtime_bundle, parking_nodes=[dict(node_id=node, capacity=slots)
                                                         for node, slots in parking.items()])
        spec = replace(spec, runtime_bundle=bundle)
    return certify_map_maturity(spec)


def _map_catalog_row(spec, *, custom=None):
    report = _map_maturity_report(spec)
    certification = report.to_dict()
    maturity = custom.maturity if custom else certification['level']
    level = MapMaturityLevel[maturity] if maturity else None
    modes = ['route_ab', 'capacity'] if spec.nodes and spec.edges else []
    if custom is None or (level is not None and level >= MapMaturityLevel.MV3):
        modes.append('SIMULATION_LIVE')
    if level is not None and level >= MapMaturityLevel.MV3:
        modes.append('fixed_layout_fleet')
    if custom is None and level is not None and level >= MapMaturityLevel.MV5:
        modes.append('M2-Ext')
    gaps = list(report.blockers_for_next_level)
    unreachable = set(report.unreachable_od_pairs)
    if custom:
        gaps.extend((*custom.missing_for_production, *custom.validation_errors))
        unreachable.update(custom.unreachable_od_pairs)
        certification.update(level=maturity, graph_assessment_level=report.to_dict()['level'])
        if custom.tier == CustomMapTier.PRODUCTION_MAP:
            if _supports_custom_production(spec):
                modes.extend(('M2-Lite', 'M2-Std'))
                if report.level is not None and report.level >= MapMaturityLevel.MV5:
                    modes.append('M2-Ext')
            else:
                gaps.append('Custom production sessions require canonical G4/G5 adapter bindings')
        certification.update(authored_parking_slots=_custom_parking_slots(spec, report.authored_parking_slots))
    certification.update(blockers_for_next_level=list(dict.fromkeys(gaps)), unreachable_od_pairs=sorted(unreachable))
    return dict(scenario_id=spec.scenario_id, canonical_id=spec.scenario_id, node_count=spec.node_count,
                edge_count=len(spec.edges), asset_origin=spec.asset_origin, asset_sha256=spec.asset_sha256,
                maturity=maturity, authored_parking_slots=certification['authored_parking_slots'], supported_modes=modes,
                gaps=list(dict.fromkeys(gaps)), certification=certification, unreachable_od_pairs=sorted(unreachable))


@lru_cache(maxsize=32)
def _builtin_workbench_map(map_id):
    spec = scenario_loader.load_scenario(map_id)
    return spec, _map_catalog_row(spec)


@lru_cache(maxsize=1)
def _built_in_catalog():
    return [row | _builtin_workbench_map(row['scenario_id'])[1] | {'tier': row['tier']}
            for row in scenario_loader.get_scenario_catalog(include_legacy=False)]


def _registration_result(result):
    data = result.to_dict()
    if result.accepted:
        data.update(_map_catalog_row(result.spec, custom=result), tier=result.tier,
                    is_primary=True, role='custom',
                    custom_map_sha256=result.spec.asset_sha256)
    else:
        gaps = list(dict.fromkeys((*result.missing_for_production, *result.validation_errors)))
        data.update(certification=dict(level=result.maturity, blockers_for_next_level=gaps,
                                       unreachable_od_pairs=result.unreachable_od_pairs), gaps=gaps)
    return data


@app.get('/api/scenarios/catalog')
def scenario_catalog():
    custom = _custom_map_registry().list_maps()
    return {'scenarios': [*_built_in_catalog(), *(_registration_result(row) | {'tier': 'custom_maps',
                'is_primary': True, 'role': 'custom', 'custom_tier': row.tier} for row in custom)]}


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    if request.url.path in {'/api/ie/analyze', '/api/ie/report'}:
        # Echo the diagnostic, not non-JSON input such as a parsed infinity.
        return JSONResponse(status_code=422, content={'detail': [
            {key: error[key] for key in ('loc', 'msg', 'type')} for error in exc.errors()]})
    return await request_validation_exception_handler(request, exc)


class IEAnalysisRequest(BaseModel):
    """Validate fixed-layout engineering targets and optional fleet sizes."""

    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    scenario_id: str = Field(min_length=1)
    target_wagons_per_day: int = Field(default=50, gt=0, strict=True)
    target_turnaround_min: float = Field(default=180., gt=0, strict=True)
    shift_hours: Literal[8, 16, 24] = 24
    fleet_candidates: list[int] | None = Field(default=None, max_length=200)

    @field_validator('fleet_candidates', mode='before')
    @classmethod
    def _validate_fleet(cls, value):
        if value is not None and (not isinstance(value, list) or any(type(n) is not int or n < 1 for n in value)):
            raise ValueError('fleet_candidates must contain positive integers')
        return value


class IEReportRequest(IEAnalysisRequest):
    """Select a download format for a decision report."""

    format: Literal['json', 'markdown'] = 'json'


def _ie_analysis(req):
    try:
        return analyze_ie_decision(req.scenario_id,
                                   **req.model_dump(exclude={'scenario_id', 'format'}),
                                   custom_registry=_custom_map_registry())
    except KeyError as exc:
        raise HTTPException(404, f'Unknown scenario {req.scenario_id}') from exc
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post('/api/ie/analyze')
def ie_analyze(req: IEAnalysisRequest):
    """Return the versioned engineering decision for a catalog or registered map."""
    return _ie_analysis(req)


@app.post('/api/ie/report')
def ie_report(req: IEReportRequest):
    """Export the shared decision and its deterministic Markdown rendering."""
    report = _ie_analysis(req)
    return dict(report=report, markdown=render_ie_decision_markdown(report), content_sha256=report['content_sha256'])


@app.get('/api/demos')
def demo_manifest():
    """List the five reproducible simulation and TCP loopback presets."""
    sample_templates = CustomMapRegistry.get_sample_templates()
    fleet_sample = next((row for row in (sample_templates.values() if isinstance(sample_templates, dict) else ())
                         if isinstance(row, dict) and row.get('declared_tier') == 'FLEET_MAP'), None)
    demos = [
        dict(id='demo_onboarding_ab', workbench='workshop', scenario_id='custom:v2130-showcase-ab',
             preset=dict(payload=dict(fleet_sample or {}, scenario_id='v2130-showcase-ab'),
                         start_node='A', goal_node='B')),
        dict(id='demo_ie_sizing', workbench='engineering', scenario_id='railway03_slp',
             preset=dict(target_wagons_per_day=50, target_turnaround_min=180., shift_hours=24,
                         fleet_candidates=[12, 19, 20, 24])),
        dict(id='demo_railway03_core_sched', workbench='production', scenario_id='railway03_slp',
             preset=dict(model_preset='M2-Ext', n_agvs=24, n_tasks=50, shift_hours=24, max_steps=86400, speed=180,
                         reservation_backend='native', authority_level=A0.value, release_policy='uniform_1x',
                         traffic_planner_mode=T6, fixed_layout_contract=True, enable_core_sched_joint=True,
                         core_sched_variant=CORE_GOVERNOR)),
        dict(id='demo_100agv_concurrency', workbench='fleet', scenario_id='Workshop-F',
             preset=dict(model_preset='custom', n_agvs=100, n_tasks=45, shift_hours=8, max_steps=28800, speed=180,
                         reservation_backend='native', authority_level=A0.value, fixed_layout_contract=True,
                         traffic_planner_mode=T6, non_nested_fleet=True, g4_parallel_bays=True)),
        dict(id='demo_hil_recovery', workbench='analytics', scenario_id='railway03_slp',
             preset=dict(drill='comms_timeout', worker_mode='thread', enable_dynamic_recovery=True)),
    ]
    boundary = dict(hardware_boundary=HIL_BOUNDARY, actuation_enabled=False)
    return dict(schema='amr.v2130.guided_showcase.v1', demos=[dict(demo, **boundary) for demo in demos], **boundary)


@app.get('/api/maps/templates')
def custom_map_templates():
    return {'templates': CustomMapRegistry.get_sample_templates()}


@app.get('/api/maps/custom')
def list_custom_maps():
    return {'maps': [_registration_result(row) for row in _custom_map_registry().list_maps()]}


@app.post('/api/maps/register')
async def register_custom_map(request: Request):
    """Accept a raw map or {payload, declared_tier}; never overwrite implicitly."""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_MAP_BODY_BYTES:
            raise HTTPException(413, 'Map body exceeds 2 MiB')
        raw.extend(chunk)
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(422, 'Invalid map JSON') from exc
    if not isinstance(body, dict):
        raise HTTPException(422, 'Map body must be an object')
    pending = [body]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            for key, maximum in (('nodes', MAX_MAP_NODES), ('edges', MAX_MAP_EDGES)):
                collection = value.get(key)
                if isinstance(collection, (list, dict)) and len(collection) > maximum:
                    raise HTTPException(422, f'Map {key} exceeds {maximum} entries')
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    try:
        if 'payload' in body:
            if set(body) - {'payload', 'declared_tier'}:
                raise ValueError('The registration envelope accepts only payload and declared_tier')
            result = _custom_map_registry().register(body['payload'], declared_tier=body.get('declared_tier'))
        else:
            result = _custom_map_registry().register(body)
    except (ValueError, KeyError, TypeError, OverflowError, AttributeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    data = _registration_result(result)
    if not result.accepted:
        raise HTTPException(422, data)
    return data


@app.delete('/api/maps/custom/{slug}')
def delete_custom_map(slug: str):
    map_id = f'custom:{slug}'
    try:
        deleted = _custom_map_registry().delete(map_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, f'Unknown custom map: {map_id}')
    return dict(map_id=map_id, deleted=True)


def _workbench_map(map_id):
    if map_id.startswith('custom:'):
        custom = _custom_map(map_id)
        return custom.spec, custom
    try:
        return _builtin_workbench_map(map_id)[0], None
    except KeyError as exc:
        raise HTTPException(404, f'Unknown map: {map_id}') from exc


def _preview_geometry(spec):
    return dict(scenario_id=spec.scenario_id, nodes=[dict(id=n['id'], x=n['x'], y=n['y']) for n in spec.nodes],
                edges=[dict(id=e['id'], source=e['source'], target=e['target'],
                            centerline=e.get('centerline_m', e.get('centerline'))) for e in spec.edges])


@app.get('/api/maps/{map_id}/geometry')
def map_geometry(map_id: str):
    spec, _ = _workbench_map(map_id)
    return plain(_preview_geometry(spec))


class CapacityOptions(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    authority_level: Literal['A0_FIXED_STRICT', 'A1_FIXED_TRAFFIC_ORG'] = A0.value
    fleet_size: int = Field(default=20, ge=1, le=200)
    shift_hours: int = Field(default=8)
    jobs_per_wagon: float | None = Field(default=None, gt=0, le=1_000_000)
    wagons_per_job: float | None = Field(default=None, ge=0.000001, le=1_000_000)
    chaining_mode: Literal['return_to_parking', 'continuous_chaining'] = CHAIN

    @field_validator('shift_hours')
    @classmethod
    def _validate_shift_hours(cls, value: int) -> int:
        if value not in (8, 16, 24):
            raise ValueError('shift_hours must be 8, 16, or 24')
        return value


def _map_capacity(map_id, options):
    spec, custom = _workbench_map(map_id)
    meta = _map_catalog_row(spec, custom=custom) if custom else _builtin_workbench_map(map_id)[1]
    authority = OptimizationAuthority(options.authority_level)
    if authority == A1 and 'fixed_layout_fleet' not in meta['supported_modes']:
        raise HTTPException(422, 'A1 capacity requires MV3 fleet traffic metadata')
    if options.jobs_per_wagon is not None and options.wagons_per_job is not None:
        raise HTTPException(422, 'Specify jobs_per_wagon or wagons_per_job, not both')
    q = options.jobs_per_wagon or (1 / options.wagons_per_job if options.wagons_per_job else None)
    try:
        a1 = organize_traffic(spec) if authority == A1 else None
        analysis_spec = a1.spec if a1 else spec
        analysis_spec, profiles = custom_capacity_view(analysis_spec) if custom else (analysis_spec, None)
        analyzer = FixedLayoutCapacityAnalyzer()
        bounds = {}
        for mode in (RETURN, CHAIN):
            report = analyzer.analyze(analysis_spec, fleet_size=options.fleet_size, vehicle_profiles=profiles,
                                      authority_level=authority, jobs_per_wagon=q, chaining_mode=mode,
                                      working_hours=(options.shift_hours,))
            bounds[mode] = dict(report.to_dict(), U1=report.u1_structural_cut_jph, U2=report.u2_strengthened_math_ub_jph)
        selected = bounds[options.chaining_mode]
        q = selected['jobs_per_wagon']
        mu = selected['U2']
        daily = dict(formula='Q_max <= mu * H / q', mu_jobs_per_hour=mu, shift_hours=options.shift_hours,
                     jobs_per_wagon=q, q_max=daily_wagon_feasibility(mu, options.shift_hours, q) if q else None,
                     is_upper_bound=True, q_source='user' if options.jobs_per_wagon or options.wagons_per_job else
                     ('authored_bom' if q else None))
    except (ValueError, RuntimeError, PermissionError, ArithmeticError, TypeError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return plain(dict(selected, map_id=map_id, map_maturity=meta['maturity'], bounds=bounds,
                      daily_wagon_feasibility=daily, map_unreachable_od_pairs=meta['unreachable_od_pairs'],
                      gaps=meta['gaps'], applicability_contract=dict(
                          Facility=dict(map_id=map_id, asset_sha256=spec.asset_sha256,
                                        authored_parking_slots=meta['authored_parking_slots']),
                          Traffic_Rules=dict(authority_level=authority, a1_overlay=a1.telemetry() if a1 else None,
                                             assumptions=selected['assumptions']),
                          Demand=dict(profile=selected['scope']['demand_profile'], jobs_per_wagon=q),
                          Fleet=dict(size=options.fleet_size, mix=selected['scope']['fleet_mix'],
                                     exceeds_authored_parking=options.fleet_size > meta['authored_parking_slots']),
                          Policy=dict(family=selected['scope']['policy_family'], chaining_mode=options.chaining_mode)),
                      hil_boundary=HIL_BOUNDARY, actuation_enabled=False))


@app.post('/api/maps/{map_id}/capacity')
def map_capacity_post(map_id: str, options: CapacityOptions = Body(default_factory=CapacityOptions)):
    return _map_capacity(map_id, options)


@app.get('/api/maps/{map_id}/capacity')
def map_capacity_get(map_id: str, options: CapacityOptions = Query()):
    return _map_capacity(map_id, options)


class ABOptions(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    start_node: str = Field(min_length=1)
    goal_node: str = Field(min_length=1)
    vehicle_class: str = 'standard'
    load_state: Literal['empty', 'loaded'] = 'empty'
    congestion_seed: int | None = Field(default=None, ge=0, le=2**32 - 1)
    background_load: float = Field(default=0, ge=0, le=1)


@app.post('/api/maps/{map_id}/route_ab')
def map_route_ab(map_id: str, options: ABOptions):
    spec, custom = _workbench_map(map_id)
    reservations = []
    if options.background_load and spec.edges:
        # Reproducible one-lane traversal; compare all planners against the same calendar.
        edge = random.Random(options.congestion_seed or 0).choice(sorted(spec.edges, key=lambda e: e['id']))
        reservations = [dict(edge_id=edge['id'], start_s=0, end_s=math.ceil(options.background_load * 60))]
    try:
        result = compare_ab_planners(spec, options.start_node, options.goal_node,
                                     vehicle_class=options.vehicle_class, background_reservations=reservations)
        _, _, _, _, _, _, _, lane_locks, _, _ = _ab_graph(spec, options.vehicle_class, options.goal_node, set())
        best = min((r['distance_m'] for r in result['results'] if r['feasible']), default=None)
        for route in result['results']:
            route['lock_crossings'] = (sum(len(lane_locks.get(step['resource'], ()))
                                          for step in route['timeline_steps'] if step['kind'] == 'travel')
                                       if route['feasible'] else None)
            route['detour_ratio'] = (route['distance_m'] / best if best else 1.0) if route['feasible'] else None
    except (ValueError, RuntimeError, KeyError, TypeError, ArithmeticError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return plain(dict(result, map_id=map_id, geometry=_preview_geometry(spec),
                      map_maturity=custom.maturity if custom else _builtin_workbench_map(map_id)[1]['maturity'],
                      load_state=options.load_state, load_state_applied=False,
                      load_state_scope='A/B compares the selected vehicle profile; no load-state-specific dynamics',
                      detour_reference='shortest_feasible_compared_distance', background_reservations=reservations,
                      hil_boundary=HIL_BOUNDARY, actuation_enabled=False))


@app.get("/api/map")
def map_only(layout: str = "ring", unified: bool = False,
             layout_variant: str = CODESIGN_LEVELS[0]) -> dict[str, Any]:
    """Serve an unstarted layout in the selected simulator's coordinate system."""
    if layout in LAYOUTS and not unified and layout_variant == CODESIGN_LEVELS[0]:
        return _nodes_of(build_layout(layout))
    try:
        return _scenario_map(_what_if_spec(layout, layout_variant))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post('/api/sessions')
async def start_session(req: RunRequest) -> dict[str, Any]:
    return await _start_run(req, unified=True)


@app.post("/api/run")
async def start_run(req: RunRequest) -> dict[str, Any]:
    return await _start_run(req)


async def _start_run(req: RunRequest, *, unified=False) -> dict[str, Any]:
    if req.allocator not in ALLOCATORS:
        raise HTTPException(400, "Unknown allocator: %s" % req.allocator)
    if req.policy not in POLICIES:
        raise HTTPException(400, "Unknown policy: %s" % req.policy)

    created = datetime.now(timezone.utc)
    run_id = created.strftime('%Y%m%dT%H%M%S') + '-' + uuid.uuid4().hex[:6]
    track_a_options = ('authority_level' in req.model_fields_set or any(getattr(req, key) for key in FIXED_FLAGS)
                       or req.enable_core_sched_joint or req.execution_strategy is not None)
    if (unified or track_a_options or req.layout not in LAYOUTS or req.planner not in PLANNERS or req.algorithms
            or any(getattr(req, key) != default for key, default in RESEARCH_DEFAULTS.items())
            or req.mode is not DataSourceMode.SIMULATION_LIVE or req.replay_run_id is not None
            or {
                'shift_hours', 'reservation_backend', 'kitting_mode', 'conflict_lock_mode',
                'bay_capacity_mode', 'fleet_model', 'dispatch_chaining',
                'admission_control_mode', 'physical_feedback', 'whole_line_timing_mode',
                'process_topology_mode', 'wms_inventory_mode', 'asrs_physical_dispatch',
                'f2_disturbance_profile', 'release_policy', 'wip_cap', 'model_preset',
            } & req.model_fields_set or req.n_agvs > 12):
        try:
            h = await run_in_threadpool(_new_unified, req, run_id, created.isoformat())
        except (ValueError, RuntimeError, PermissionError) as exc:
            raise HTTPException(422 if unified or track_a_options or req.layout.startswith('custom:') else 400,
                                str(exc)) from exc
        frame = _publish(h)
        _register_run(h)
        _start_driver(h)
        return {'run_id': run_id, 'session_id': run_id, 'runtime_track': 'unified', 'map': h.map, 'frame': frame,
                'effective_config': h.cfg.get('effective_config', {})}

    # Legacy layouts routed here run the single-layer discrete simulator without T1-T6 or feedback.
    if req.traffic_planner_mode != T0 or req.enable_traffic_production_feedback:
        raise HTTPException(
            422,
            "T1-T6 spatiotemporal planners and traffic-production feedback require a unified runtime layout (e.g. railway03_slp)",
        )

    # The ring layout is the main study instance; grid/hub are used for portability checks
    if req.layout == "workshop":
        # The workshop has real process semantics: a task is a material moving along a
        # material route, from a station/stock node to a handover node. Remapping tasks
        # onto arbitrary nodes (what the grid/hub branch below does) would produce
        # deliveries no process would ever order, so it is not allowed here.
        from amr_sched.workshop import build_scenario

        net, tasks, agvs = build_scenario(
            n_tasks=req.n_tasks,
            n_agvs=req.n_agvs,
            seed=req.seed,
            urgent_ratio=req.urgent_ratio,
        )
    elif req.layout == "ring":
        sc = ScenarioConfig(
            n_tasks=req.n_tasks, n_agvs=req.n_agvs, seed=req.seed,
            aisle_capacity=req.aisle_capacity,
            urgent_ratio=req.urgent_ratio)
        net, tasks, agvs = generate_scenario(sc)
    else:
        net = build_layout(req.layout, aisle_capacity=req.aisle_capacity)
        sc = ScenarioConfig(
            n_tasks=req.n_tasks, n_agvs=req.n_agvs, seed=req.seed,
            aisle_capacity=req.aisle_capacity,
            urgent_ratio=req.urgent_ratio)
        _n, tasks, agvs = generate_scenario(sc)
        # Remap tasks and vehicles onto the nodes of this layout
        nodes = [n.node_id for n in net.nodes.values()]
        for i, t in enumerate(tasks):
            t.pickup = nodes[i % len(nodes)]
            t.dropoff = nodes[(i * 7 + 3) % len(nodes)]
        for i, a in enumerate(agvs):
            a.start_node = nodes[i % len(nodes)]

    planner = PLANNERS[req.planner]()
    sim = Simulator(
        net, tasks, agvs, planner, ALLOCATORS[req.allocator](),
        SimulationConfig(
            max_steps=req.max_steps, seed=req.seed,
            record_trajectory=False,
            reschedule_policy=POLICIES[req.policy]),
    )
    h = RunHandle(run_id=run_id, sim=sim, cfg=req.model_dump(mode='json'),
                  created=created.isoformat(), speed=req.speed)
    frame = _publish(h)
    _register_run(h)
    _start_driver(h)
    return {'run_id': run_id, 'session_id': run_id, 'runtime_track': 'legacy', 'map': _nodes(h)[0], 'frame': frame}

def _register_run(handle):
    now = time.monotonic()
    terminal = {"finished", "stopped", "error"}
    for key, existing in list(RUNS.items()):
        started = getattr(existing, "started_at", now)
        if existing.state in terminal and now - started > RUN_TTL_S:
            RUNS.pop(key, None)
    if len(RUNS) >= MAX_ACTIVE_RUNS:
        terminal_runs = [(getattr(item, "started_at", now), key) for key, item in RUNS.items() if item.state in terminal]
        if terminal_runs:
            RUNS.pop(min(terminal_runs)[1], None)
    if len(RUNS) >= MAX_ACTIVE_RUNS:
        raise HTTPException(429, detail={"error_code": "MAX_ACTIVE_RUNS_EXCEEDED", "message": "Maximum active session quota reached"})
    RUNS[handle.run_id] = handle


def _get_handle(session_id=None, run_id=None):
    if session_id is not None and run_id is not None and session_id != run_id:
        raise HTTPException(400, 'Conflicting session identifiers')
    h = RUNS.get(session_id if session_id is not None else run_id)
    if h is None:
        raise HTTPException(404, 'No such session')
    return h


def _pinned(h, revision):
    frame = h.now_frame()
    if revision is not None and (type(revision) is not int or revision != frame['state_revision']):
        raise HTTPException(409, f"Revision {revision} unavailable. Latest revision is {frame['state_revision']}")
    return frame


_HJ_EFFECTIVE_KEYS = (
    'enable_traffic_production_feedback',
    'enable_regime_gated_feedback',
    'enable_kit_3h_wip_control',
    'enable_cvcr_preempt_gate',
    'enable_pdg_recovery',
    'enable_bottleneck_intervention',
)


def _sgm_memir_payload(h, rf: dict[str, Any], frame: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Return JSON-safe SGM-MEMIR diagnostics when T6_sgm_memir is active, else None."""
    if isinstance(h, UnifiedRun):
        engine = h.session._engine
        if engine is not None:
            raw = getattr(engine, 'sgm_memir_diagnostics', None)
            if raw is None:
                treatment = getattr(engine, '_traffic_treatment', None)
                sgm_memir = getattr(treatment, 'sgm_memir', None) if treatment is not None else None
                if sgm_memir is not None:
                    raw = sgm_memir.diagnostics()
            if raw is not None:
                return _json_value(plain(raw))
    if isinstance(frame, dict) and isinstance(frame.get('sgm_memir'), dict):
        return _json_value(plain(frame['sgm_memir']))
    audit = rf.get('traffic_audit') if isinstance(rf, dict) else None
    raw = audit.get('sgm_memir_diagnostics') if isinstance(audit, dict) else None
    return _json_value(plain(raw)) if raw is not None else None


def _traffic_counters_payload(h, frame: dict[str, Any] | None = None) -> dict[str, int] | None:
    """Return JSON-safe engine traffic counters for unified live and replay telemetry."""
    if isinstance(h, UnifiedRun):
        if h.session._engine is not None:
            counts = getattr(h.session._engine, '_traffic_counts', None)
            if counts is not None:
                return {str(k): int(v) for k, v in counts.items()}
            return None
        if isinstance(frame, dict):
            recorded_counts = frame.get('traffic_counters')
            if isinstance(recorded_counts, dict):
                return {str(k): int(v) for k, v in recorded_counts.items()}
            state = frame.get('state')
            rf = state.get('rf_mars') if isinstance(state, dict) else None
            audit = rf.get('traffic_audit') if isinstance(rf, dict) else None
            audit_counts = audit.get('traffic_counters') if isinstance(audit, dict) else None
            if isinstance(audit_counts, dict):
                return {str(k): int(v) for k, v in audit_counts.items()}
    return None


def _resolve_resource_targets(
    resource: str,
    map_nodes: set[str],
    lane_to_edges: dict[str, list[tuple[str, str]]],
    lock_to_edges: dict[str, list[tuple[str, str]]],
    group_to_edges: dict[str, list[tuple[str, str]]],
) -> tuple[set[str], dict[tuple[str, str], tuple[str, str]]]:
    """Map calendar/shift resource keys onto node ids and canonical map edges."""
    target_nodes: set[str] = set()
    target_edges: dict[tuple[str, str], tuple[str, str]] = {}

    def add_edge(src: str, dst: str) -> None:
        if src in map_nodes and dst in map_nodes and src != dst:
            key = (src, dst) if src <= dst else (dst, src)
            target_edges.setdefault(key, (src, dst))

    def match_node_tokens(text: str) -> None:
        if text in map_nodes:
            target_nodes.add(text)
            return
        for part in text.replace('__', ':').split(':'):
            if part in map_nodes:
                target_nodes.add(part)
            elif part.startswith('intersection_') and part[len('intersection_'):] in map_nodes:
                target_nodes.add(part[len('intersection_'):])

    if resource.startswith('node:'):
        nid = resource[5:]
        if nid in map_nodes:
            target_nodes.add(nid)
    elif resource.startswith('conflict:'):
        rest = resource[9:]
        match_node_tokens(rest)
        for src, dst in lock_to_edges.get(resource, ()):
            add_edge(src, dst)
    elif resource.startswith(('group:', 'opposing:')):
        rest = resource.split(':', 1)[1]
        match_node_tokens(rest)
        for src, dst in lock_to_edges.get(resource, ()):
            add_edge(src, dst)
    elif resource.startswith('edge:'):
        body = resource[5:]
        if '->' in body:
            src, dst = body.split('->', 1)
            add_edge(src.strip(), dst.strip())
    elif resource.startswith('follow_gate:'):
        parts = resource.split(':', 2)
        if len(parts) == 3:
            for src, dst in lane_to_edges.get(parts[2], ()):
                add_edge(src, dst)
            if not target_edges:
                for src, dst in group_to_edges.get(f'corridor:{parts[1]}', ()):
                    add_edge(src, dst)
    elif resource.startswith('follow:'):
        inner = resource[7:]
        for src, dst in lane_to_edges.get(inner, ()) or group_to_edges.get(inner, ()):
            add_edge(src, dst)
        if not target_edges and '-' in inner:
            a, b = inner.split('-', 1)
            add_edge(a, b)
    elif resource.startswith('corridor:'):
        for src, dst in group_to_edges.get(resource, ()):
            add_edge(src, dst)
        if not target_edges:
            body = resource[9:]
            if '-' in body:
                a, b = body.split('-', 1)
                add_edge(a, b)
    elif resource.startswith('lane:'):
        for src, dst in lane_to_edges.get(resource, ()):
            add_edge(src, dst)
        if not target_edges:
            parts = resource.split(':')
            if len(parts) >= 3:
                add_edge(parts[-2], parts[-1])
    return target_nodes, target_edges


def _corridor_wait_heatmap(h, rf: dict[str, Any]) -> dict[str, Any]:
    """Build normalized spatial congestion / lock-wait heatmap for nodes and corridors."""
    if not isinstance(h, UnifiedRun):
        return {'nodes': [], 'corridors': [], 'max_waiting_s': 0.0}

    key = (h.run_id, rf.get('sim_time_s', h.committed.sim_time_s), len(rf.get('reservations', {})))
    with h.ws_lock:
        revision = h.committed.state_revision
        if (h.heatmap_cache_key == key and h.heatmap_cache_revision == revision
                and h.heatmap_cache is not None):
            return h.heatmap_cache
    built = _build_corridor_wait_heatmap(h, rf)
    with h.ws_lock:
        h.heatmap_cache = built
        h.heatmap_cache_key = key
        h.heatmap_cache_revision = revision
    return built


def _build_corridor_wait_heatmap(h, rf: dict[str, Any]) -> dict[str, Any]:
    """Compute the spatial projection for one logical frontier."""
    map_nodes = {str(n['id']) for n in h.map.get('nodes', ()) if 'id' in n}
    lane_to_edges: dict[str, list[tuple[str, str]]] = {}
    lock_to_edges: dict[str, list[tuple[str, str]]] = {}
    group_to_edges: dict[str, list[tuple[str, str]]] = {}

    for edge in h.map.get('edges', ()):
        src, dst = str(edge.get('src', '')), str(edge.get('dst', ''))
        phys = edge.get('physical_path_id')
        if phys and src and dst:
            lane_to_edges.setdefault(f'lane:{phys}', []).append((src, dst))
            lane_to_edges.setdefault(f'lane:{phys}:{src}:{dst}', []).append((src, dst))

    engine = h.session._engine
    if engine is not None:
        for arc in engine.topology.arcs:
            lane_to_edges.setdefault(arc.resource, []).append((arc.source, arc.target))
        for lane_res, lock_entries in engine.calendar.locks.items():
            edges = lane_to_edges.get(lane_res, ())
            for lock_key, _pad in lock_entries:
                if edges:
                    lock_to_edges.setdefault(lock_key, []).extend(edges)
        for lane_res, meta in engine.calendar.follow_meta.items():
            edges = lane_to_edges.get(lane_res, ())
            group_id = meta.get('group_id')
            if group_id and edges:
                group_to_edges.setdefault(f'corridor:{group_id}', []).extend(edges)

    resource_waits: dict[str, float] = {}
    accounting = rf.get('event_time_accounting') or {}
    for shift in accounting.get('selected_plan_incremental_shift_s', ()):
        res = shift.get('resource')
        sec = shift.get('seconds', 0.0)
        if res and isinstance(sec, (int, float)) and math.isfinite(sec) and sec > 0.0:
            resource_waits[res] = resource_waits.get(res, 0.0) + float(sec)

    resource_leases: dict[str, int] = {}
    if engine is not None:
        now = float(engine.now)
        for res, entries in engine.calendar.bookings.items():
            active_count = sum(
                1 for start, end, *_ in entries if float(start) <= now < float(end)
            )
            if active_count > 0:
                resource_leases[res] = active_count

    node_waits: dict[str, float] = {}
    node_leases: dict[str, int] = {}
    corridor_map: dict[tuple[str, str], dict[str, Any]] = {}

    for res, wait_s in resource_waits.items():
        if wait_s <= 0.0 or not math.isfinite(wait_s):
            continue
        target_nodes, target_edges = _resolve_resource_targets(
            res, map_nodes, lane_to_edges, lock_to_edges, group_to_edges,
        )
        for nid in target_nodes:
            node_waits[nid] = node_waits.get(nid, 0.0) + wait_s
        for key, (src, dst) in target_edges.items():
            entry = corridor_map.get(key)
            if entry is None:
                corridor_map[key] = {'resource': res, 'src': src, 'dst': dst, 'waiting_s': wait_s, 'active_leases': 0}
            else:
                entry['waiting_s'] += wait_s

    for res, lease_count in resource_leases.items():
        target_nodes, target_edges = _resolve_resource_targets(
            res, map_nodes, lane_to_edges, lock_to_edges, group_to_edges,
        )
        for nid in target_nodes:
            node_leases[nid] = node_leases.get(nid, 0) + lease_count
        for key, (src, dst) in target_edges.items():
            entry = corridor_map.get(key)
            if entry is None:
                corridor_map[key] = {'resource': res, 'src': src, 'dst': dst, 'waiting_s': 0.0, 'active_leases': lease_count}
            else:
                entry['active_leases'] += lease_count

    max_wait = max(
        [0.0, *node_waits.values(), *(item['waiting_s'] for item in corridor_map.values())],
    )
    if not math.isfinite(max_wait) or max_wait < 0.0:
        max_wait = 0.0

    all_node_ids = set(node_waits) | set(node_leases)
    if not all_node_ids and not corridor_map:
        return {'nodes': [], 'corridors': [], 'max_waiting_s': 0.0}

    nodes_out = [
        {
            'id': nid,
            'waiting_s': round(node_waits.get(nid, 0.0), 3),
            'intensity': round(min(1.0, max(0.0, node_waits.get(nid, 0.0) / max_wait)), 4) if max_wait > 0.0 else 0.0,
            'active_leases': int(node_leases.get(nid, 0)),
        }
        for nid in sorted(all_node_ids, key=lambda item: (-node_waits.get(item, 0.0), -node_leases.get(item, 0), item))
        if node_waits.get(nid, 0.0) > 0.0 or node_leases.get(nid, 0) > 0
    ][:80]
    corridors_out = [
        {
            'resource': item['resource'],
            'src': item['src'],
            'dst': item['dst'],
            'waiting_s': round(item['waiting_s'], 3),
            'intensity': round(min(1.0, max(0.0, item['waiting_s'] / max_wait)), 4) if max_wait > 0.0 else 0.0,
            'active_leases': int(item['active_leases']),
        }
        for item in sorted(
            corridor_map.values(),
            key=lambda item: (-item['waiting_s'], -item['active_leases'], item['src'], item['dst']),
        )
        if item['waiting_s'] > 0.0 or item['active_leases'] > 0
    ][:100]
    return _json_value({
        'nodes': nodes_out,
        'corridors': corridors_out,
        'max_waiting_s': round(max_wait, 3),
    })


def _effective_traffic_status(
    h,
    rf: dict[str, Any],
    frame: dict[str, Any] | None = None,
) -> tuple[str, bool, dict[str, bool]]:
    if isinstance(h, UnifiedRun):
        engine = h.session._engine
        if engine is not None:
            hj_cfg = engine.hj_coopt.config if engine.hj_coopt is not None else None
            flags = _hj_flags_from_config(hj_cfg)
            return engine.traffic_planner_mode, flags['enable_traffic_production_feedback'], flags

        is_replay = h.session.mode is DataSourceMode.OFFLINE_REPLAY or bool(h.recording)
        audit = rf.get('traffic_audit') if isinstance(rf, dict) else None
        audit = audit if isinstance(audit, dict) else {}
        cfg_mode = h.cfg.get('traffic_planner_mode') if is_replay else None
        frame_mode = frame.get('traffic_planner_mode') if (is_replay and isinstance(frame, dict)) else None
        audit_mode = audit.get('traffic_planner_mode') if is_replay else None
        if audit_mode not in CONSOLE_MODES:
            has_sgm = is_replay and (
                audit.get('sgm_memir_diagnostics') is not None
                or (isinstance(frame, dict) and frame.get('sgm_memir') is not None)
            )
            audit_mode = T6 if has_sgm else None
        mode = (
            cfg_mode if cfg_mode in CONSOLE_MODES
            else frame_mode if frame_mode in CONSOLE_MODES
            else audit_mode if audit_mode in CONSOLE_MODES
            else T0
        )

        stored_flags = h.cfg.get('hj_effective_flags') if is_replay else None
        frame_flags = frame.get('hj_effective_flags') if (is_replay and isinstance(frame, dict)) else None
        if isinstance(stored_flags, dict):
            flags = {key: bool(stored_flags.get(key, False)) for key in _HJ_EFFECTIVE_KEYS}
        elif isinstance(frame_flags, dict):
            flags = {key: bool(frame_flags.get(key, False)) for key in _HJ_EFFECTIVE_KEYS}
        else:
            feedback = bool(h.cfg.get('enable_traffic_production_feedback', False)) if is_replay else False
            hj_cfg = _hj_coopt_for_options(mode, feedback, bool(h.cfg.get('enable_hj_coopt', False))) if is_replay else None
            flags = _hj_flags_from_config(hj_cfg)
        return mode, flags['enable_traffic_production_feedback'], flags
    return T0, False, {key: False for key in _HJ_EFFECTIVE_KEYS}


def _status(h, frame):
    keys = ('session_id', 'frame_seq', 'state_revision', 'mode', 'data_source', 'algorithms',
            'schema_version', 'input_freshness', 'source_provenance', 'actuation_enabled', 'sim_time_s', 'n_agvs')
    state = frame.get('state')
    rf = state.get('rf_mars', {}) if isinstance(state, dict) else {}
    research_fields = ('within_3h_from_disassembly_ratio', 'mean_turnaround_from_disassembly_s',
                       'within_3h_from_arrival_ratio', 'restricted_turnaround_from_arrival_s',
                       'active_concurrent_agvs', 'peak_concurrent_agvs', 'effective_transport_ratio', 'commitment_audit')
    accounting = rf.get('event_time_accounting') or {}
    traffic_fields = ('peak_traveling_agvs', 'peak_busy_agvs', 'waiting_reservation_s', 'reservation_wait_share')
    shifts = accounting.get('selected_plan_incremental_shift_s', ())
    waits = {}
    for shift in shifts:
        key = shift['resource']
        waits[key] = waits.get(key, 0.) + shift['seconds']
    top_lock_waits = [dict(resource=key, waiting_s=waits[key])
                      for key in sorted(waits, key=lambda key: (-waits[key], key))[:10]]
    effective_mode, effective_feedback, hj_effective_flags = _effective_traffic_status(h, rf, frame)
    return dict({key: frame[key] for key in keys}, **{key: value for key, value in _session_evidence(frame).items()
                                                      if key not in keys},
                **{key: rf.get(key) for key in research_fields},
                **_research_wire(h.cfg, rf), top_lock_waits=top_lock_waits,
                **{key: accounting.get(key) for key in traffic_fields},
                traffic_planner_mode=effective_mode,
                enable_traffic_production_feedback=effective_feedback,
                hj_effective_flags=hj_effective_flags,
                corridor_wait_heatmap=_corridor_wait_heatmap(h, rf),
                sgm_memir=_sgm_memir_payload(h, rf, frame),
                traffic_counters=_traffic_counters_payload(h, frame),
                core_sched_joint=frame.get('core_sched_joint'),
                run_id=h.run_id, state=h.state,
                lifecycle=h.state, speed=h.speed, cursor=frame['frame_seq'],
                layout=h.cfg['layout'], configured_n_agvs=h.cfg['n_agvs'], shift_hours=h.cfg['shift_hours'])


@app.get('/api/scenarios')
async def scenarios(session_id: str | None = None, run_id: str | None = None,
                    state_revision: int | None = None):
    """Discover runnable scenarios and their sealed layout assets."""
    pin = _selection_status(session_id, run_id, state_revision)
    catalog = []
    for layout in scenario_loader.list_scenarios():
        scenario = _scenario(layout).to_dict()
        catalog.append({key: value for key, value in scenario.items() if key not in ('nodes', 'edges', 'areas', 'runtime_bundle')})
    return dict(pin, scenarios=catalog)


def _selection_status(session_id, run_id, revision):
    if session_id is None and run_id is None:
        if revision is not None:
            raise HTTPException(409, 'A session is required to pin a revision')
        return {}
    h = _get_handle(session_id, run_id)
    return _status(h, _pinned(h, revision))


@app.get('/api/config')
async def configuration(session_id: str | None = None, run_id: str | None = None,
                        state_revision: int | None = None):
    """Return request limits, runtime options, and optionally the resolved providers."""
    pin = _selection_status(session_id, run_id, state_revision)
    schema = RunRequest.model_json_schema()
    fields = schema['properties']
    return dict(pin, defaults=RunRequest().model_dump(mode='json'), fields=fields,
                limits={name: {k: field[k] for k in ('minimum', 'maximum') if k in field}
                        for name, field in fields.items() if 'minimum' in field},
                layouts=scenario_loader.list_scenarios(), providers=default_algorithm_registry().describe(),
                shift_presets=SHIFT_HOURS, kitting_modes=[mode.value for mode in KittingMode],
                research_release_policies=RELEASE_POLICIES,
                product_release_policies=list(PRODUCT_RELEASE_POLICIES),
                traffic_planner_modes=list(CONSOLE_MODES),
                product_traffic_modes=list(PRODUCT_TRAFFIC_MODES),
                model_presets=[p for p in describe_presets() if p['id'] in {'M2-Std', 'M2-Ext'}],
                codesign_levels=CODESIGN_LEVELS,
                data_sources=[mode.value for mode in DataSourceMode])


@app.get('/api/status')
async def status(session_id: str | None = None, run_id: str | None = None,
                 state_revision: int | None = None):
    """Read the committed cursor and lifecycle without publishing a frame."""
    h = _get_handle(session_id, run_id)
    return _status(h, _pinned(h, state_revision))


class ResumeRequest(BaseModel):
    """Optionally carry the session identity and committed pin in the request body."""

    model_config = ConfigDict(extra='forbid')
    session_id: str | None = None
    run_id: str | None = None
    state_revision: int | None = None


@app.post('/api/resume')
async def resume(req: ResumeRequest | None = None, session_id: str | None = None,
                 run_id: str | None = None, state_revision: int | None = None):
    """Resume at the committed frontier without incrementing either cursor."""
    if req is not None:
        if any(a is not None and b is not None and a != b for a, b in (
            (session_id, req.session_id), (run_id, req.run_id), (state_revision, req.state_revision)
        )):
            raise HTTPException(400, 'Conflicting resume parameters')
        session_id = session_id if session_id is not None else req.session_id
        run_id = run_id if run_id is not None else req.run_id
        state_revision = state_revision if state_revision is not None else req.state_revision
    h = _get_handle(session_id, run_id)
    frame = _pinned(h, state_revision)
    if h.state in ('paused', 'restored'):
        h.state = 'running'
        h.resumed = True
        _start_driver(h)
        _signal_frame_event(h)
    elif h.state != 'running' or not h.resumed:
        raise HTTPException(409, f'Cannot resume a {h.state} session')
    return _status(h, frame)


def _projection(session_id, run_id, revision, project, *, frame_seq=None):
    h = _get_handle(session_id, run_id)
    if frame_seq is None:
        wire = _pinned(h, revision)
    else:
        with _ws_lock_of(h):
            frames = list(h.frames)
        wire = next(
            (f for f in reversed(frames) if f['frame_seq'] == frame_seq and f['state_revision'] == revision),
            None,
        )
        if wire is None:
            raise HTTPException(409, 'The requested frame and revision are no longer available together')
    frame = h.committed if isinstance(h, UnifiedRun) and wire is h.now_frame() else recorded_frame(wire)
    return project(frame, frame.state_revision).to_dict()


@app.get('/api/gantt')
async def gantt(session_id: str | None = None, run_id: str | None = None, state_revision: int | None = None,
                frame_seq: int | None = None):
    """Project production and transport lanes from one commit."""
    return _projection(session_id, run_id, state_revision, projections.project_gantt, frame_seq=frame_seq)


@app.get('/api/bottleneck')
async def bottleneck(session_id: str | None = None, run_id: str | None = None, state_revision: int | None = None,
                     frame_seq: int | None = None, added_bays: int = Query(1, ge=1, le=200),
                     added_carriers: int = Query(1, ge=1, le=200), bay_unit_cost: float | None = Query(None, ge=0, allow_inf_nan=False),
                     carrier_unit_cost: float | None = Query(None, ge=0, allow_inf_nan=False)):
    """Expose the causal forecast and bounded sizing cases on the pinned frame."""
    assumptions = SizingAssumptions(added_bays, added_carriers, bay_unit_cost, carrier_unit_cost)
    result = _projection(session_id, run_id, state_revision, lambda frame, revision:
                         projections.project_capex_baseline(frame, revision, assumptions=assumptions), frame_seq=frame_seq)
    data = result['data']
    comparison = data['comparison'] or {}
    data['baseline'] = dict(capacity=comparison.get('baseline_capacity'),
                            bottleneck=data['bottleneck'], available=data['estimate_available'])
    data['baseline']['unit'] = comparison.get('unit', 'equivalent_wagons_per_observed_interval')
    return result


#: Read-only integration sources are bound per session by ``_integration_registry``.


def _integration_registry(handle: UnifiedRun) -> GatewayRegistry:
    """Bind read-only MES/WMS callables to one unified session."""
    store = handle.session.mes_wms
    registry = GatewayRegistry()
    registry.register(CallableGatewayAdapter(
        'mes_workorders', lambda: {'workorders': store.list_workorders()}))
    registry.register(CallableGatewayAdapter(
        'wms_inventory', lambda: {'inventory': store.list_inventory()}))
    return registry


def _r3_envelope(kind: str, handle: UnifiedRun, data: dict[str, Any]) -> dict[str, Any]:
    """Wrap R3 data in the same revision-pinned envelope as other projections."""
    frame = handle.session.latest_frame
    mode = frame.mode.value if hasattr(frame.mode, 'value') else frame.mode
    return {
        'kind': kind,
        'run_id': handle.run_id,
        'session_id': frame.session_id,
        'state_revision': frame.state_revision,
        'frame_seq': frame.frame_seq,
        'sim_time_s': frame.sim_time_s,
        'data_source': mode,
        'data': data,
    }


@app.get('/api/r3')
async def r3_projection(session_id: str | None = None, run_id: str | None = None,
                        expected_revision: int | None = None):
    """Expose the flag-gated R3 activation projection on the current revision."""
    handle = _unified_handle(session_id, run_id)
    with handle.session._writer:
        revision = handle.session.latest_frame.state_revision
        if expected_revision is not None and expected_revision != revision:
            raise HTTPException(409, 'Session revision changed')
        data = handle.session.r3_projection()
        if 'revision' in data:
            data = dict(data, revision=revision)
        return _r3_envelope('r3', handle, data)


def _v400_disabled_summary(revision: int | None) -> dict[str, Any]:
    """Clean read-only answer for a runtime that has no v400 projection."""
    return {'enabled': False, 'state_revision': revision, 'v400': {'enabled': False}}


@app.get('/api/runs/{run_id}/v400')
async def run_v400_projection(run_id: str, session_id: str | None = None,
                              state_revision: int | None = None) -> dict[str, Any]:
    """Expose the revision-pinned v400 projection of one unified run.

    Guards mirror ``/api/runs/{run_id}/r3`` and ``/api/bottleneck``: the shared
    auth/RBAC middleware covers every ``/api/*`` path, an unknown session is 404, a
    legacy (non-unified) track is 409, and a stale pin is 409. The payload is served
    only here -- never inside a WebSocket keyframe, which has a 55,000 B budget.
    """
    h = _get_handle(session_id, run_id)
    if not isinstance(h, UnifiedRun):
        raise HTTPException(409, 'The v400 projection requires a unified runtime session')
    async with h.writer:
        frame = h.now_frame()
        revision = frame['state_revision']
        if state_revision is not None and state_revision != revision:
            raise HTTPException(409, f'Revision {state_revision} unavailable. Latest revision is {revision}')
        project = getattr(h.session, 'v400_projection', None)
        data = _json_value(plain(project())) if callable(project) else {'enabled': False}
        if not isinstance(data, dict):
            data = {'enabled': False}
        inner = dict(data['v400']) if isinstance(data.get('v400'), dict) else dict(data)
        enabled = bool(data.get('enabled', inner.get('enabled', False)))
        inner.setdefault('enabled', enabled)
        envelope = _r3_envelope('v400', h, inner)
        envelope['enabled'] = enabled
        envelope['v400'] = inner
        return envelope


class R3DispatchRequest(BaseModel):
    """Bounded task/edge payload for the switchable precedence graph."""

    model_config = ConfigDict(extra='forbid')
    tasks: list[dict[str, Any]] = Field(default_factory=list, max_length=2000)
    edges: list[dict[str, Any]] = Field(default_factory=list, max_length=8000)
    tpg_mode: str | None = Field(default=None, min_length=1)


@app.post('/api/r3/dispatch')
async def r3_dispatch(req: R3DispatchRequest, session_id: str | None = None,
                      run_id: str | None = None):
    """Return a deterministic dispatch order without mutating any session state."""
    runtime: R3Runtime | None = None
    handle = None
    if session_id is not None or run_id is not None:
        handle = _unified_handle(session_id, run_id)
        engine = getattr(handle.session, '_engine', None)
        runtime = getattr(engine, 'r3', None)
    if runtime is None or req.tpg_mode is not None:
        try:
            config = R3Config(enabled=True, tpg_mode=MODE_ENABLED if req.tpg_mode is None else req.tpg_mode)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        runtime = R3Runtime(config)
    result = runtime.dispatch_order(req.tasks, req.edges)
    if handle is not None:
        return _r3_envelope('r3_dispatch', handle, result)
    return result


@app.get('/api/integration/sources')
async def integration_sources(session_id: str | None = None, run_id: str | None = None):
    """List the read-only MES/WMS sources bound to one unified session."""
    handle = _unified_handle(session_id, run_id)
    registry = _integration_registry(handle)
    return {
        'run_id': handle.run_id,
        'session_id': handle.session.latest_frame.session_id,
        'sources': [
            {'name': name, 'available': registry.get(name).available(), 'mode': 'read_only'}
            for name in registry.names()
        ],
    }


@app.get('/api/integration/snapshot')
async def integration_snapshot(name: str = Query(..., min_length=1, max_length=64),
                               session_id: str | None = None, run_id: str | None = None,
                               expected_revision: int | None = None):
    """Fetch one deep-copied, digest-addressed integration snapshot."""
    handle = _unified_handle(session_id, run_id)
    with handle.session._writer:
        registry = _integration_registry(handle)
        try:
            gateway = registry.get(name)
        except KeyError:
            raise HTTPException(404, f'No such integration source: {name}') from None
        frame = handle.session.latest_frame
        if expected_revision is not None and expected_revision != frame.state_revision:
            raise HTTPException(409, 'Session revision changed')
        try:
            snapshot = gateway.fetch(now_s=int(frame.sim_time_s))
        except GatewayNotConfigured as exc:
            raise HTTPException(409, str(exc)) from exc
        return _r3_envelope('integration', handle, {'name': name, **snapshot.as_record()})


@app.get('/api/custody')
async def custody(session_id: str | None = None, run_id: str | None = None, state_revision: int | None = None,
                  job_id: str | None = None, workpiece_id: str | None = None, frame_seq: int | None = None):
    """Expose the kitting graph and optionally narrow the custody and receipt records."""
    result = _projection(session_id, run_id, state_revision, projections.project_kitting, frame_seq=frame_seq)
    data = result['data']
    if job_id is not None or workpiece_id is not None:
        data['receipts'] = [r for r in data['receipts'] if (job_id is None or r['job_id'] == job_id)
                            and (workpiece_id is None or r['workpiece_id'] == workpiece_id)]
        ids = {r['workpiece_id'] for r in data['receipts']}
        data['custody'] = [p for p in data['custody']
                           if (job_id is None or p['workpiece_id'] in ids)
                           and (workpiece_id is None or p['workpiece_id'] == workpiece_id)]
    for piece in data['custody']:
        unit = piece['assigned_unit']
        serial = unit['serial_no'] if unit is not None else None
        piece.update(actual_unit=unit, actual_serial=serial,
                     assigned_serial=piece['expected_serial'] or serial)
    return result


@app.post("/api/pause")
async def pause(run_id: str) -> dict[str, Any]:
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    if isinstance(h, UnifiedRun):
        async with h.writer:
            if h.state not in ('paused', 'running'):
                raise HTTPException(409, f'Cannot pause a {h.state} session')
            h.state = 'running' if h.state == 'paused' else 'paused'
            h.resumed = h.state == 'running'
            _start_driver(h)
            _signal_frame_event(h)
    else:
        async with h.writer:
            if h.state not in ('paused', 'running'):
                raise HTTPException(409, f'Cannot pause a {h.state} session')
            h.state = 'running' if h.state == 'paused' else 'paused'
            h.resumed = h.state == 'running'
            _start_driver(h)
            _signal_frame_event(h)
    return {'run_id': run_id, 'state': h.state}


@app.post('/api/step')
async def step_run(run_id: str | None = None, session_id: str | None = None):
    """Commit one logical second of a paused live simulation under its writer lock."""
    handle = _get_handle(session_id, run_id)
    if not isinstance(handle, UnifiedRun):
        raise HTTPException(400, 'Step requires a unified session')
    async with handle.writer:
        if handle.state != 'paused' or handle.session.mode is not DataSourceMode.SIMULATION_LIVE:
            raise HTTPException(409, 'Step requires a paused live simulation')
        await run_in_threadpool(_advance_unified, handle, 1)
        if handle.session.latest_frame.sim_time_s >= handle.cfg['max_steps']:
            _finish(handle, 'finished')
            await run_in_threadpool(_persist, handle)
        published = _publish(handle)
        _signal_frame_event(handle)
        return published


@app.post("/api/speed")
async def speed(run_id: str, req: SpeedRequest) -> dict[str, Any]:
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    h.speed = req.speed
    _signal_frame_event(h)
    return {"run_id": run_id, "speed": h.speed}


@app.post("/api/stop")
async def stop(run_id: str) -> dict[str, Any]:
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    if isinstance(h, UnifiedRun):
        async with h.writer:
            if h.state in ('running', 'paused'):
                _finish(h, 'stopped')
                if h.session.mode is DataSourceMode.SIMULATION_LIVE:
                    await run_in_threadpool(_persist, h)
                _signal_frame_event(h)
        return {'run_id': run_id, 'state': h.state, 'step': h.finished_step}
    async with h.writer:
        if h.state in ('running', 'paused'):
            h.state = "stopped"
            h.finished_step = h.sim._step_cursor
            h.summary = h.sim._build_result().summary()
            _publish(h)
            await run_in_threadpool(_persist, h)
            _signal_frame_event(h)
    return {"run_id": run_id, "state": h.state, "step": h.finished_step}


@app.post("/api/urgent")
async def insert_urgent(run_id: str, req: UrgentRequest) -> dict[str, Any]:
    """Insert one urgent task during a run."""
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    if isinstance(h, UnifiedRun):
        if h.session.mode is not DataSourceMode.SIMULATION_LIVE or h.session._engine is None:
            raise HTTPException(409, "Urgent injection requires a live SIMULATION_LIVE session")
        async with h.writer:
            try:
                res, frame = h.session.inject_urgent(
                    req.pickup, req.dropoff, due_slack_s=req.due_slack, component=req.component,
                    existing_job_id=req.existing_job_id, wagon_id=req.wagon_id,
                    allow_preempt_unpicked=req.allow_preempt_unpicked, message_id=req.message_id,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            _publish(h)
        return {"run_id": run_id, "session_id": run_id, "state_revision": frame.state_revision, **res}
    if req.pickup is None or req.dropoff is None:
        raise HTTPException(400, 'Legacy urgent requests require pickup and dropoff')
    sim = h.sim
    now = sim._step_cursor
    tid = "U%04d" % (len([t for t in sim.tasks if t.priority is TaskPriority.URGENT]) + 1)
    task = Task(
        task_id=tid, pickup=req.pickup, dropoff=req.dropoff,
        release_step=now, due_step=now + req.due_slack,
        priority=TaskPriority.URGENT)
    sim.tasks.append(task)
    sim._task_by_id[tid] = task
    _publish(h)
    return {"run_id": run_id, "task_id": tid, "step": now,
            "due_step": task.due_step}



class HilRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class HilTwinRequest(HilRequest):
    drill: Literal['nominal', 'comms_timeout', 'pose_drift', 'bridge_crash_restart'] = 'nominal'
    worker_mode: Literal['thread', 'subprocess'] = 'thread'


_latest_twin_audit: dict[str, Any] | None = None


@lru_cache(maxsize=1)
def _hil_baseline():
    audit = _read_evidence('w4_hil_closed_loop_audit.json')
    if not isinstance(audit, dict) or audit.get('validation_tier') != VALIDATION_TIER:
        return None
    if 'drills' in audit:
        nominal = next((row for row in audit['drills'] if row['drill'] == 'nominal'), None)
        return {**nominal, 'drills': audit['drills']} if nominal is not None else None
    return audit


@app.get('/api/physical/hil_status')
def hil_status():
    return dict(status=VALIDATION_TIER, actuation_enabled=False, drills=DRILLS,
                latest_audit=_latest_twin_audit, baseline=_hil_baseline())


@app.post('/api/physical/run_twin_demo')
def run_twin_demo(req: HilTwinRequest = Body(default_factory=HilTwinRequest)):
    global _latest_twin_audit
    audit = run_closed_loop_hil_twin_demo(drill=req.drill, subprocess_worker=req.worker_mode == 'subprocess')
    hold = audit['hold_reason']
    if hold:
        leases_preserved = audit['passed'] and bool(audit['corridor_holds'])
    elif req.drill == 'bridge_crash_restart':
        leases_preserved = audit['recovery'].get('mid_order', {}).get('state_preserved', False)
    else:
        leases_preserved = None
    result = dict(audit, status=audit['validation_tier'], worker_mode=req.worker_mode,
                  verdict='passed' if audit['passed'] else 'failed', fault_latches=[hold] if hold else [],
                  leases_preserved=leases_preserved, wms_custody_status=audit['wms_transactions'][-1]['wms_status']
                  if audit['wms_transactions'] else None)
    _latest_twin_audit = result
    return result


class PhysicalCalibration(HilRequest):
    map_points: list[tuple[float, float]] = Field(min_length=2, max_length=100)
    world_points: list[tuple[float, float]] = Field(min_length=2, max_length=100)
    max_residual_m: float = Field(default=.05, ge=0, le=.05)


class PhysicalPose(HilRequest):
    robot_id: str = Field(min_length=1, max_length=128)
    x: float
    y: float
    yaw: float
    ts_monotonic: float = Field(ge=0)
    state: Literal['moving', 'stopped', 'aligned', 'holding', 'fault']


class PhysicalDispatch(HilRequest):
    robot_id: str = Field(min_length=1, max_length=128)
    pickup_node: str = Field(min_length=1, max_length=128)
    dropoff_node: str = Field(min_length=1, max_length=128)
    order_id: str = Field(min_length=1, max_length=128)
    component: str = 'brake_valve'
    message_id: str = Field(min_length=1, max_length=128)


class PhysicalArrival(HilRequest):
    order_id: str = Field(min_length=1, max_length=128)
    robot_id: str = Field(min_length=1, max_length=128)
    node_id: str = Field(min_length=1, max_length=128)
    ts_monotonic: float = Field(ge=0)
    message_id: str = Field(min_length=1, max_length=128)


def _hil_journal_path() -> Path:
    configured = os.environ.get('AMR_HIL_JOURNAL_PATH')
    if configured:
        path = Path(configured)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    return Path(tempfile.mkdtemp(prefix='amr-hil-wal-')) / 'hil_wal.sqlite3'


@lru_cache(maxsize=1)
def _physical_hil():
    # Separate HIL protocol fixture, not the deferred live-observation overlay.
    spec = _scenario('railway03_slp')
    nodes = {n['id']: (n['x'], n['y']) for n in spec.nodes}
    g3 = spec.runtime_bundle['G3']
    resources = {}
    for group in g3['resources']:
        for path in group['physical_path_ids']:
            resources.setdefault(path, set()).add(group['id'])
    # Give intersecting named resources a common HIL lease as well.
    conflicts = {}
    for left, right in g3['conflict_pairs']:
        key = 'conflict:' + '|'.join(sorted((left, right)))
        conflicts.setdefault(left, set()).add(key)
        conflicts.setdefault(right, set()).add(key)
    edges = []
    for edge in spec.edges:
        a, b = edge['source'], edge['target']
        path = edge.get('physical_path_id') or '|'.join(sorted((a, b)))
        groups = resources.get(path, set())
        leases = {path, *groups, *(c for group in groups for c in conflicts.get(group, ()))}
        edges.append((a, b, leases, edge.get('directed', not edge.get('two_way', True))))
    return PhysicalRobotBridge(nodes, edges, journal_path=_hil_journal_path())


def _physical_command(action, req):
    try:
        return getattr(_physical_hil(), action)(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post('/api/physical/calibrate')
async def physical_calibrate(req: PhysicalCalibration):
    return _physical_command('calibrate', req)


@app.post('/api/physical/pose')
async def physical_pose(req: PhysicalPose):
    return _physical_command('ingest_pose', req)


@app.post('/api/physical/dispatch_a_to_b')
async def physical_dispatch(req: PhysicalDispatch):
    return _physical_command('dispatch_a_to_b', req)


@app.post('/api/physical/confirm_arrival')
async def physical_arrival(req: PhysicalArrival):
    return _physical_command('confirm_arrival', req)


@app.get('/api/physical/state')
async def physical_state():
    return _physical_hil().state()


class OrderRequest(BaseModel):
    station: str = Field(description="被点击的工位节点 id")


#: 工艺允许的取送对，只读一次。每次点击都去读一遍场景文件没有必要。
_LEGAL_PAIRS: list[tuple[str, str]] | None = None


def _legal_pairs() -> list[tuple[str, str]]:
    global _LEGAL_PAIRS
    if _LEGAL_PAIRS is None:
        from amr_sched.workshop import legal_task_pairs
        _LEGAL_PAIRS = legal_task_pairs()
    return _LEGAL_PAIRS


@app.post("/api/order")
async def place_order(run_id: str, req: OrderRequest) -> dict[str, Any]:
    """点击工位下单：把点到的节点当配送目标，取货点按工艺允许的路线自动配对。

    为什么不是"点一下就从料库送到这里"：车间里每种物料允许的取送对是工艺决定的，
    随手编一个取货点可能造出一条现实中不存在的运输路线。所以只在**工艺允许的对**
    里挑，并把挑中的那一对原样回给调用方——点了 W_BODY 却从别处取货，界面上必须
    看得见，不能靠猜。
    """
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    if isinstance(h, UnifiedRun):
        if h.session.mode is not DataSourceMode.SIMULATION_LIVE or h.session._engine is None:
            raise HTTPException(409, "Station orders require a live SIMULATION_LIVE session")
        station = (req.station or "").strip()
        if not station:
            raise HTTPException(400, "station 不能为空")
        async with h.writer:
            try:
                res = h.session._engine.inject_order(station)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            now = h.session.latest_frame.sim_time_s
            frame = h.session.step_to(now)
            _publish(h)
        return {"run_id": run_id, "session_id": run_id, "state_revision": frame.state_revision, **res}
    sim = h.sim
    station = (req.station or "").strip()
    if not station:
        raise HTTPException(400, "station 不能为空")
    if station not in getattr(sim.network, "nodes", {}):
        raise HTTPException(400, "网络里没有这个节点: %s" % station)

    pairs = [p for p in _legal_pairs()
             if p[0] in sim.network.nodes and p[1] in sim.network.nodes]
    if not pairs:
        raise HTTPException(400, "当前场景没有工艺路线，不能按工位下单")

    as_dropoff = sorted({p[0] for p in pairs if p[1] == station})
    as_pickup = sorted({p[1] for p in pairs if p[0] == station})
    clicked_role = ""
    if as_dropoff:
        pickup, dropoff, clicked_role = as_dropoff[0], station, "dropoff"
    elif as_pickup:
        pickup, dropoff, clicked_role = station, as_pickup[0], "pickup"
    else:
        raise HTTPException(
            400, "该节点不在任何物料路线上，不能下单: %s" % station)

    now = sim._step_cursor
    tid = "O%04d" % (len([t for t in sim.tasks if t.task_id.startswith("O")]) + 1)
    task = Task(
        task_id=tid, pickup=pickup, dropoff=dropoff,
        release_step=now, due_step=now + 600,
        priority=TaskPriority.NORMAL)
    sim.tasks.append(task)
    sim._task_by_id[tid] = task
    _publish(h)
    return {"run_id": run_id, "task_id": tid, "step": now,
            "pickup": pickup, "dropoff": dropoff,
            "clicked": station,
            "clicked_role": clicked_role,
            "network_nodes": len(sim.network.nodes)}

class FaultRequest(BaseModel):
    """Structured disturbance or kitting fault injection for unified live verification."""

    model_config = ConfigDict(extra='forbid')
    run_id: str | None = None
    session_id: str | None = None
    kind: Literal['bay_outage', 'lane_closure', 'wrong_serial', 'handoff_delay']
    target: str | None = None
    duration_s: float = Field(default=300.0, ge=1.0, le=7200.0)
    serial_no: str = Field(default='WS-ERR-999')


def _serial_probe_identity(job, piece):
    assigned = piece.get('assigned_unit') or {}
    expected = piece.get('expected_serial') or assigned.get('serial_no') or piece.get('assigned_serial')
    unit_id = assigned.get('unit_id') or (f'unit-{job}' if job.startswith('WS-W') else job)
    return expected, UnitId(unit_id)


@app.post("/api/fault")
async def inject_fault_endpoint(req: FaultRequest, run_id: str | None = None,
                                session_id: str | None = None) -> dict[str, Any]:
    """Inject a controlled fault or serial mismatch into a live unified session."""
    rid = run_id or session_id or req.run_id or req.session_id
    if not rid:
        raise HTTPException(400, "run_id or session_id is required")
    h = RUNS.get(rid)
    if h is None:
        raise HTTPException(404, "No such run")
    if not isinstance(h, UnifiedRun) or h.session.mode is not DataSourceMode.SIMULATION_LIVE or h.session._engine is None:
        raise HTTPException(409, "Fault injection requires a live unified SIMULATION_LIVE session")

    async with h.writer:
        now = h.session.latest_frame.sim_time_s
        if req.kind in ('lane_closure', 'bay_outage'):
            info = h.session._engine.inject_fault(req.kind, target=req.target, duration_s=req.duration_s)
            h.session.add_alert(f'FAULT_{req.kind.upper()}', f"Injected {req.kind} on {info.get('resource') or info.get('bay')}", **info)
            frame = h.session.step_to(now)
        elif req.kind == 'handoff_delay':
            h.session.set_handoff_delay(req.duration_s)
            info = {'kind': 'handoff_delay', 'duration_s': req.duration_s, 'step': now}
            h.session.add_alert('FAULT_HANDOFF_DELAY', f"Injected WholeLine handoff delay +{req.duration_s:.1f}s", **info)
            frame = h.session.step_to(now)
        else:
            savepoint = h.session.checkpoint()
            with _ws_lock_of(h):
                published = h.committed, list(h.frames), list(h.tape)
            try:
                places = whole_line_places()
                admitted = h.session.latest_frame
                custody_by_id = {c['workpiece_id']: c for c in admitted.custody}
                active_cmds = admitted.state.get('whole_line', {}).get('pending_commands', ())
                command = next(
                    (
                        c
                        for c in active_cmds
                        if c.get('kind') == 'transfer'
                        and custody_by_id.get(c['job_id'], {}).get('kitting_mode') == 'SERIAL_MATCHED'
                        and _serial_probe_identity(c['job_id'], custody_by_id[c['job_id']])[0]
                    ),
                    None,
                )
                if command is not None:
                    job = command['job_id']
                    expected, unit_id = _serial_probe_identity(job, custody_by_id[job])
                    expected = str(expected)
                    obs0 = dict(entity=job, xyz=places[0].target, velocity=(0, 0, 0), omega=0,
                                probe=0, probe_velocity=0, time_s=now)
                else:
                    job = f"fault-serial-{len(h.faults_injected) + 1}"
                    expected = 'WS-EXP-001'
                    unit_id = UnitId(job)
                    obs0 = dict(entity=job, xyz=places[0].target, velocity=(0, 0, 0), omega=0,
                                probe=0, probe_velocity=0, time_s=now)
                    if h.session._whole_line.runtime.available_bay(places[0].id) is None:
                        raise HTTPException(409, 'WholeLine infeed unavailable for serial fault probe')
                    try:
                        h.session.admit_whole_line(job, now, observation=obs0, expected_serial=expected,
                                                   assigned_unit=AssignedUnit(unit_id, expected))
                        admitted = h.session.step_to(now)
                    except ValueError as exc:
                        if str(exc) != f'WholeLine admission rejected: {job}':
                            raise
                        raise HTTPException(409, 'WholeLine infeed unavailable for serial fault probe') from exc
                    command = next((c for c in admitted.state['whole_line']['pending_commands'] if c['job_id'] == job), None)
                    if command is None:
                        raise HTTPException(409, "Could not issue WholeLine transfer for serial fault probe")
                prior = next(p for p in admitted.custody if p['workpiece_id'] == job)
                def receipts(frame):
                    return tuple(r for r in frame.receipts if r.workpiece_id == prior['workpiece_id'])

                bad_serial = req.serial_no if req.serial_no != expected else f"{req.serial_no}-MISMATCH"
                target = next(p.target for p in places if p.id == command['stage_id'])
                # Use a tiny sub-tick offset so coincident whole-line scheduled arrivals do not fire on the probed workpiece.
                step_delta = 0.01 if now < float(h.cfg['max_steps']) else 0.0
                at = min(float(h.cfg['max_steps']), now + step_delta)
                h.session.submit_observation(ObservationEnvelope(
                    source_id='operator_serial_fault_probe', seq=len(h.faults_injected) + 1, sim_time_s=at,
                    state_revision=command['state_revision'], job_id=job, stage_id=command['stage_id'],
                    carrier_id=command['carrier_id'], bay_id=command['bay_id'], command_id=command['id'],
                    unit_id=unit_id, serial_no=bad_serial,
                    evidence={**obs0, 'xyz': target, 'time_s': at},
                ))
                frame = h.session.step_to(at)
                piece = next((p for p in frame.custody if p['workpiece_id'] == job), None)
                if (piece is None or prior.get('rejected_serial') == bad_serial
                        or piece.get('rejected_serial') != bad_serial
                        or piece['current_holder'] != prior['current_holder']
                        or receipts(frame) != receipts(admitted)):
                    raise HTTPException(409, 'Serial probe did not record a fresh mismatch with unchanged custody')
                info = {
                    'kind': 'wrong_serial', 'workpiece_id': job, 'expected_serial': expected,
                    'injected_serial': bad_serial,
                    'rejected_serial': piece['rejected_serial'],
                    'custody_unchanged': piece['current_holder'],
                }
                h.session.add_alert('FAULT_WRONG_SERIAL_REJECTED',
                                    f"Serial mismatch rejected for {job}: got {bad_serial}, expected {expected}", **info)
                frame = h.session.step_to(at)
                _publish(h)
            except Exception as exc:
                h.session.restore(savepoint)
                with _ws_lock_of(h):
                    h.committed, h.frames[:], h.tape[:] = published
                if isinstance(exc, HTTPException):
                    raise
                raise HTTPException(409, 'Serial fault probe failed') from exc
            h.faults_injected.append(info)
            return {'run_id': rid, 'session_id': rid, 'fault': info, 'state_revision': frame.state_revision}
        h.faults_injected.append(info)
        _publish(h)
    return {'run_id': rid, 'session_id': rid, 'fault': info, 'state_revision': frame.state_revision}


@app.get("/api/map/validate")
def validate_map_get(layout: str = "railway03_slp", fleet_size: int | None = Query(None, ge=1, le=200),
                     layout_variant: str = CODESIGN_LEVELS[0]) -> dict[str, Any]:
    """Validate a registered layout against G1-G6, class clearance, and parking audits."""
    try:
        spec = _what_if_spec(layout, layout_variant)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return validate_scenario(spec, fleet_size=fleet_size).to_dict()


@app.post("/api/map/validate")
def validate_map_post(bundle: dict[str, Any] = Body(...),
                      fleet_size: int | None = Query(None, ge=1, le=200),
                      scenario_id: str | None = Query(None)) -> dict[str, Any]:
    """Validate a custom uploaded six-graph JSON bundle without mutating active scenarios."""
    resolved_id = str(scenario_id or bundle.get('scenario_id') or 'custom_upload')
    return validate_runtime_bundle(
        bundle, scenario_id=resolved_id, fleet_size=fleet_size, asset_origin='CUSTOM_UPLOAD',
    ).to_dict()


class LiveAttachRequest(BaseModel):
    host: str = "127.0.0.1"
    port: int = 9300


@app.post("/api/live/attach")
def live_attach(req: LiveAttachRequest) -> dict[str, Any]:
    """Attach a read-only bridge connection and start drawing it.

    Deliberately refuses to paper over a dead socket: if the bridge is not listening the
    connect raises and the caller gets a 502 with the reason, rather than an attached-but-
    empty overlay that looks like a vehicle which never moved.
    """
    if req.host not in {'127.0.0.1', '::1', 'localhost'} and os.environ.get('AMR_ALLOW_LAN_LIVE_BRIDGE') != '1':
        raise HTTPException(403, 'Live bridge host must be loopback')
    try:
        link = LIVE.attach(req.host, req.port, frame=DEMO_FRAME)
    except OSError as exc:
        log.warning("live bridge connection failed for configured target: %s", type(exc).__name__)
        raise HTTPException(502, "Cannot reach live bridge")
    return {"attached": True, "host": link.host, "port": link.port,
            "frame_in_use": "demo", "live": LIVE.snapshot()}


@app.delete("/api/live")
def live_detach() -> dict[str, Any]:
    LIVE.detach()
    return {"attached": False}


@app.get("/api/live")
def live_state() -> dict[str, Any]:
    snap = LIVE.snapshot()
    return {"attached": snap is not None, "live": snap}


@app.get("/api/runs")
def list_runs() -> list[dict[str, Any]]:
    """Run history: in-memory runs plus those already persisted to disk."""
    out = []
    seen = set()
    for rid, h in RUNS.items():
        seen.add(rid)
        out.append({"run_id": rid, "config": h.cfg, "state": h.state,
                    "step": h.finished_step, "summary": _json_value(h.summary),
                    "created": h.created, "runtime_track": 'unified' if isinstance(h, UnifiedRun) else 'legacy'})
    for d in sorted(RUNS_DIR.iterdir() if RUNS_DIR.exists() else []):
        if not d.is_dir() or d.name in seen:
            continue
        try:
            cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
            sm = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({"run_id": d.name, "config": cfg, "state": "finished",
                    "step": sm.get("makespan_seconds"), "summary": sm,
                    "created": d.name[:15], "runtime_track": 'unified' if cfg.get('runtime_track') == 'unified' else 'legacy'})
    out.sort(key=lambda r: r["run_id"], reverse=True)
    return out


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    h = RUNS.get(run_id)
    if h is not None:
        with _ws_lock_of(h):
            frames = list(h.frames[-400:])
            state = h.state
            summary = h.summary
        return {"run_id": run_id, "config": h.cfg, "summary": _json_value(summary),
                "frames": frames, "state": state,
                "runtime_track": 'unified' if isinstance(h, UnifiedRun) else 'legacy'}
    d = _run_dir(run_id)
    if not all((d / name).exists() for name in ("config.json", "summary.json", "frames.json")):
        raise HTTPException(404, "No such run")
    return {
        "run_id": run_id,
        "config": json.loads((d / "config.json").read_text(encoding="utf-8")),
        "runtime_track": 'unified' if json.loads((d / "config.json").read_text(encoding="utf-8")).get('runtime_track') == 'unified' else 'legacy',
        "summary": json.loads((d / "summary.json").read_text(encoding="utf-8")),
        "frames": json.loads((d / "frames.json").read_text(encoding="utf-8")),
        "state": "finished",
    }


@app.get("/api/runs/{run_id}/replay")
def replay_run(run_id: str, start: int = 0, limit: int = 2000) -> dict[str, Any]:
    """回放：按步号取一段逐帧位置记录。

    分页而不是整包返回：一轮 40 分钟的运行有一万多个 step，一次全发会把浏览器
    卡住，而且回放本来就是"一段一段看"。`total` 让前端知道还有多少。
    """
    h = RUNS.get(run_id)
    if h is not None:
        with _ws_lock_of(h):
            tape = list(h.tape)
            meta = {"config": h.cfg, "state": h.state, "summary": h.summary}
    else:
        d = _run_dir(run_id)
        if not d.exists():
            raise HTTPException(404, "No such run")
        f = d / "tape.json"
        if not f.exists() or not (d / "config.json").exists() or not (d / "summary.json").exists():
            raise HTTPException(
                404, "这一轮没有回放记录（tape.json 不存在）。回放记录是后加的，"
                     "早于它的运行只能看 summary 和 csv 导出。")
        tape = json.loads(f.read_text(encoding="utf-8"))
        meta = {"config": json.loads((d / "config.json").read_text(encoding="utf-8")),
                "state": "finished",
                "summary": json.loads((d / "summary.json").read_text(encoding="utf-8"))}
    start = max(0, start)
    limit = max(1, min(limit, 5000))
    return {"run_id": run_id, "total": len(tape), "start": start, **_session_evidence(meta["config"]),
            "frames": tape[start:start + limit], **meta}


@app.get("/api/runs/{run_id}/export", response_class=PlainTextResponse)
def export_run(run_id: str, kind: str = "tasks") -> PlainTextResponse:
    d = _run_dir(run_id)
    if kind not in {'tasks', 'agvs'}:
        raise HTTPException(404, "No such export file")
    f = d / ("%s.csv" % kind)
    if not f.exists():
        raise HTTPException(404, "No such export file")
    return PlainTextResponse(f.read_text(encoding="utf-8-sig"),
                             media_type="text/csv; charset=utf-8")


@app.get('/api/sessions/{session_id}/audit_bundle')
def session_audit_bundle(session_id: str) -> JSONResponse:
    return audit_bundle(session_id)


@app.get("/api/runs/{run_id}/audit_bundle")
def audit_bundle(run_id: str) -> JSONResponse:
    """Export a self-contained verifiable JSON audit bundle with SHA-256 digest."""
    h = RUNS.get(run_id)
    if h is None:
        raise HTTPException(404, "No such run")
    if not isinstance(h, UnifiedRun):
        raise HTTPException(409, "Audit bundles require a unified runtime session")
    if isinstance(h, UnifiedRun):
        frame = h.committed
        spec = h.scenario
        graph = h.map if 'graph_sha256' in h.map else _scenario_map(spec)
        map_audit = validate_scenario(spec, fleet_size=h.cfg.get('n_agvs')).to_dict()
        rf = plain(frame.state.get('rf_mars', {}))
        payload = {
            'schema_version': frame.schema_version,
            **_session_evidence(h.cfg),
            'run_id': run_id,
            'status': _status(h, h.now_frame()),
            'scenario_provenance': {
                'scenario_id': graph['scenario_id'],
                'layout_variant': graph['layout_variant'],
                'node_count': len(graph['nodes']),
                'edge_count': len(graph['edges']),
                'graph_sha256': graph['graph_sha256'],
                'asset_origin': spec.asset_origin,
                'asset_sha256': spec.asset_sha256,
                'source_paths': list(spec.source_paths),
                'six_graph_audit': map_audit,
                **{key: h.cfg[key] for key in ('map_maturity', 'custom_map_sha256') if key in h.cfg},
            },
            'map': graph,
            'algorithms': plain(frame.algorithms),
            'traffic_audit': rf.get('traffic_audit'),
            'kpis': plain(frame.kpis),
            'coupled_lineage': plain(frame.state.get('coupled_lineage', {})),
            'subline_kitting': plain(frame.state.get('subline_kitting', {})),
            'mes_wms': plain(frame.state.get('mes_wms', {})),
            'custody': plain(frame.custody),
            'receipts': [plain(r) for r in frame.receipts],
            'alerts': plain(frame.alerts),
            'faults_injected': h.faults_injected,
        }
    else:
        payload = {
            'schema_version': 'legacy-1.0',
            'run_id': run_id,
            'status': {'run_id': run_id, 'state': h.state, 'step': h.sim._step_cursor},
            'summary': _json_value(h.summary),
            'faults_injected': [],
        }
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    payload['bundle_sha256'] = sha256(canonical).hexdigest()
    return JSONResponse(
        content=payload,
        headers={'Content-Disposition': f'attachment; filename="{run_id}_audit_bundle.json"'},
    )


class MesWorkorderRequest(BaseModel):
    """Create or expedite an MES overhaul workorder synchronized with a live unified run."""

    model_config = ConfigDict(extra='forbid')
    message_id: str | None = Field(default=None, min_length=1, max_length=200)
    workorder_id: str | None = None
    wagon_id: str | None = None
    job_id: str | None = None
    priority: str = Field(default='expedited', min_length=1, max_length=32)
    kitting_mode: KittingMode | None = None
    sublines: list[str] | str | None = None
    notes: str = Field(default='', max_length=500)
    expedite: bool = True


class WmsTransactionRequest(BaseModel):
    """Record a validated ASRS WMS stock movement synchronized with a live unified run."""

    model_config = ConfigDict(extra='forbid')
    message_id: str | None = Field(default=None, min_length=1, max_length=200)
    tx_type: str = Field(min_length=1, max_length=32)
    sku: str = Field(min_length=1, max_length=64)
    qty: float = Field(default=1, gt=0, le=100_000)
    subline: str = Field(default='asrs_warehouse', min_length=1, max_length=64)
    workorder_id: str | None = None
    note: str = Field(default='', max_length=500)


def _unified_handle(session_id: str | None, run_id: str | None) -> UnifiedRun:
    h = _get_handle(session_id, run_id)
    if not isinstance(h, UnifiedRun):
        raise HTTPException(409, "MES/WMS endpoints require a unified runtime session")
    return h


@app.get("/api/mes/workorders")
def list_mes_workorders(session_id: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Return synchronized MES overhaul workorders and four-subline summary."""
    h = _unified_handle(session_id, run_id)
    doc = h.session.mes_wms.to_dict()
    return {
        'run_id': h.run_id,
        'session_id': h.run_id,
        'workorders': doc['workorders'],
        'summary': doc['summary'],
    }


@app.post("/api/mes/workorders")
async def post_mes_workorder(
    req: MesWorkorderRequest, session_id: str | None = None, run_id: str | None = None,
) -> dict[str, Any]:
    """Create or expedite an MES workorder in the active live unified session."""
    h = _unified_handle(session_id, run_id)
    if h.session.mode is not DataSourceMode.SIMULATION_LIVE:
        raise HTTPException(409, "MES workorder updates require a live SIMULATION_LIVE session")
    async with h.writer:
        try:
            wo = h.session.record_mes_workorder(
                req.workorder_id, wagon_id=req.wagon_id, job_id=req.job_id,
                priority=req.priority, kitting_mode=(req.kitting_mode.value if req.kitting_mode else None),
                sublines=req.sublines, notes=req.notes, expedite=req.expedite, message_id=req.message_id,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        now = h.session.latest_frame.sim_time_s
        frame = h.session.latest_frame if wo.get('idempotent_replay') else h.session.step_to(now)
        if not wo.get('idempotent_replay'):
            _publish(h)
    return {
        'run_id': h.run_id,
        'session_id': h.run_id,
        'workorder': wo,
        'summary': h.session.mes_wms.to_dict()['summary'],
        'state_revision': frame.state_revision,
    }


@app.get("/api/wms/inventory")
def list_wms_inventory(session_id: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Return current ASRS SKU stock balances for the unified runtime session."""
    h = _unified_handle(session_id, run_id)
    inventory = h.session.mes_wms.list_inventory()
    return {
        'run_id': h.run_id,
        'session_id': h.run_id,
        'inventory': inventory,
        'sku_count': len(inventory),
    }


@app.get("/api/wms/transactions")
def list_wms_transactions(
    session_id: str | None = None, run_id: str | None = None,
    limit: int | None = Query(None, ge=1, le=5000),
) -> dict[str, Any]:
    """Return auditable ASRS pick/consume/empty-fixture-return/putaway/replenish logs."""
    h = _unified_handle(session_id, run_id)
    txs = h.session.mes_wms.list_transactions(limit=limit)
    return {
        'run_id': h.run_id,
        'session_id': h.run_id,
        'transactions': txs,
        'count': len(txs),
    }


@app.post("/api/wms/transactions")
async def post_wms_transaction(
    req: WmsTransactionRequest, session_id: str | None = None, run_id: str | None = None,
) -> dict[str, Any]:
    """Record a validated WMS inventory transaction in the active live unified session."""
    h = _unified_handle(session_id, run_id)
    if h.session.mode is not DataSourceMode.SIMULATION_LIVE:
        raise HTTPException(409, "WMS inventory transactions require a live SIMULATION_LIVE session")
    async with h.writer:
        try:
            tx = h.session.record_wms_transaction(
                req.tx_type, req.sku, req.qty,
                subline=req.subline, workorder_id=req.workorder_id, note=req.note, strict=True, message_id=req.message_id,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        now = h.session.latest_frame.sim_time_s
        frame = h.session.latest_frame if tx.get('idempotent_replay') else h.session.step_to(now)
        if not tx.get('idempotent_replay'):
            _publish(h)
    return {
        'run_id': h.run_id,
        'session_id': h.run_id,
        'transaction': tx,
        'inventory': h.session.mes_wms.list_inventory(),
        'state_revision': frame.state_revision,
    }


def _ws_coalesce_live(h: RunHandle | UnifiedRun, pending: list[dict[str, Any]]) -> bool:
    """Whether a live socket may jump straight to the newest queued keyframe.

    Only an actively driven live run coalesces: every intermediate frame it queued
    describes a pose the simulation has already left behind, so delivering them one
    by one is pure ghosting plus serialization cost. Recorded replay (and any idle
    catch-up without a running driver) keeps strict frame-by-frame delivery.
    """
    if len(pending) < 2:
        return False
    latest = pending[-1]
    if latest.get('data_source') == DataSourceMode.OFFLINE_REPLAY.value:
        return False
    if isinstance(h, UnifiedRun) and h.session.mode is DataSourceMode.OFFLINE_REPLAY:
        return False
    task = getattr(h, 'task', None)
    return h.state == 'running' and task is not None and not task.done()


MAX_WS_CONNECTIONS = 64
_active_ws_connections = 0


@app.websocket('/ws')
async def ws_endpoint(ws: WebSocket, session_id: str | None = None, run_id: str | None = None,
                      after_frame_seq: int | None = None, cursor: int | None = None):
    """Send snapshots and retained frames in order from exactly one session."""
    global _active_ws_connections
    operator, viewer = _api_tokens()
    if operator or viewer:
        header = ws.headers.get('authorization', '')
        token = header[7:] if header.lower().startswith('bearer ') else ws.query_params.get('token', '')
        good_op = bool(operator) and hmac.compare_digest(token.encode(), operator.encode())
        good_view = bool(viewer) and hmac.compare_digest(token.encode(), viewer.encode())
        if not (good_op or good_view):
            await ws.close(code=1008, reason='Unauthorized')
            return
    if _active_ws_connections >= MAX_WS_CONNECTIONS:
        await ws.close(code=1013, reason='Too many WebSocket connections')
        return
    _active_ws_connections += 1
    receive = None
    try:
        await ws.accept()
        if session_id is not None and run_id is not None and session_id != run_id:
            await ws.close(code=1008, reason='Conflicting session identifiers')
            return
        run_id = session_id if session_id is not None else run_id
        if after_frame_seq is not None and cursor is not None and cursor != after_frame_seq:
            await ws.close(code=1008, reason='Conflicting frame cursors')
            return
        cursor = after_frame_seq if after_frame_seq is not None else cursor
        h = RUNS.get(run_id) if run_id is not None else None
        if run_id is not None and h is None:
            await ws.close(code=1008, reason='Unknown session')
            return
        receive = asyncio.create_task(ws.receive())
        controls_sent = None
        while True:
            if h is None and RUNS:
                h = RUNS[next(reversed(RUNS))]
            if h is not None:
                with _ws_lock_of(h):
                    frames = list(h.frames)
                frame = frames[-1]
                oldest, latest = frames[0]['frame_seq'], frame['frame_seq']
                reset = cursor is not None and not oldest <= cursor <= latest
                if cursor is None or reset:
                    controls_sent = h.state, h.speed
                    await asyncio.wait_for(ws.send_text(_ws_message(h, frame, 'snapshot', reset)), timeout=1.0)
                    cursor = latest
                else:
                    pending = frames[cursor - oldest + 1:]
                    if _ws_coalesce_live(h, pending):
                        # A live socket only needs the newest committed state. Replaying a
                        # burst of 5-20 stale keyframes burns ~1 MB of JSON and paints
                        # ghosting intermediate poses, so jump to the head of the queue and
                        # keep `cursor` monotonic. Single frames and OFFLINE_REPLAY keep
                        # exact frame-by-frame delivery so revision pins stay aligned.
                        pending = pending[-1:]
                    for update in pending:
                        cursor = update['frame_seq']
                        controls_sent = update['lifecycle'], update['speed']
                        await asyncio.wait_for(ws.send_text(_ws_message(h, update)), timeout=1.0)
                # Controls can change without advancing the committed frame.
                controls = h.state, h.speed
                current = h.now_frame()
                if cursor == current['frame_seq'] and controls_sent != controls:
                    controls_sent = controls
                    await asyncio.wait_for(ws.send_text(_ws_message(h, current, 'status')), timeout=1.0)
            waiters = [receive]
            frame_wait = None
            if h is not None:
                if h.frame_event is None:
                    h.frame_event = asyncio.Event()
                ev = h.frame_event
                if h.now_frame()['frame_seq'] == cursor and (h.state, h.speed) == controls_sent:
                    frame_wait = asyncio.create_task(ev.wait())
                    waiters.append(frame_wait)
                else:
                    # Newer frame or control state already ready — push on next iteration immediately.
                    continue
            done, _ = await asyncio.wait(waiters, timeout=0.05, return_when=asyncio.FIRST_COMPLETED)
            if frame_wait is not None and not frame_wait.done():
                frame_wait.cancel()
            if receive in done:
                message = receive.result()
                if message['type'] == 'websocket.disconnect':
                    return
                if message.get('text') == 'ping':
                    await asyncio.wait_for(ws.send_text('{"type":"pong"}'), timeout=1.0)
                receive = asyncio.create_task(ws.receive())
    except (WebSocketDisconnect, OSError, asyncio.TimeoutError):
        pass
    finally:
        _active_ws_connections -= 1
        if receive is not None:
            receive.cancel()
            await asyncio.gather(receive, return_exceptions=True)


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> Any:
    idx = STATIC_DIR / "index.html"
    if idx.exists():
        return FileResponse(str(idx))
    return JSONResponse({"error": "missing static/index.html"}, status_code=500)


def _self_check() -> int:
    """Boot the real server, run one job over real HTTP, and report.

    Why this exists
    ---------------
    ``Tests/test_web_console.py`` uses FastAPI's TestClient, which never drives the
    asyncio task that ``start_run`` creates. Those tests therefore exercise the state
    machine but **not** the path a browser actually takes: ``create_task(_driver)``.
    If the background driver stopped advancing, every one of them would still pass --
    the console would simply sit at step 0 in front of the user.

    So this mode runs the thing the browser runs: a real uvicorn server on a real
    socket, a real POST, a real background task, and nobody calling ``_drive_sync``.
    """
    import socket
    import threading
    from tempfile import TemporaryDirectory

    import uvicorn

    global AUTO_DRIVE, RUNS_DIR
    AUTO_DRIVE = True
    RUNS.clear()
    previous_runs_dir = RUNS_DIR
    with TemporaryDirectory(prefix='amr-web-self-check-') as temp, socket.socket() as listener:
        RUNS_DIR = Path(temp)
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', timeout_graceful_shutdown=5))
        worker = threading.Thread(target=server.run, kwargs={'sockets': [listener]})
        worker.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started and worker.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            if not server.started:
                print('SELF-CHECK FAIL: server did not start')
                return 1
            return _check_run_over_http(port)
        finally:
            server.should_exit = True
            worker.join()
            RUNS_DIR = previous_runs_dir


def _check_run_over_http(port: int) -> int:
    """Exercise the driver over direct loopback HTTP."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base_url = "http://127.0.0.1:%d" % port
    body = json.dumps({"layout": "ring", "n_tasks": 4, "n_agvs": 2, "seed": 1,
                       "speed": 0, "max_steps": 60000}).encode("utf-8")
    request = urllib.request.Request(base_url + "/api/run", data=body,
                                     headers={"Content-Type": "application/json"})
    with opener.open(request, timeout=30) as fh:
        run_id = json.loads(fh.read())["run_id"]
    print("SELF-CHECK run_id=%s" % run_id)

    started = time.monotonic()
    record: dict[str, Any] = {}
    while time.monotonic() - started < 120:
        with opener.open(base_url + "/api/runs/" + run_id, timeout=30) as fh:
            record = json.loads(fh.read())
        if record.get("state") in ("finished", "error", "stopped"):
            break
        time.sleep(0.2)

    elapsed = time.monotonic() - started
    summary = record.get("summary") or {}
    state = record.get("state")
    completed = summary.get("tasks_completed")
    print("SELF-CHECK state=%s completed=%s elapsed=%.1fs frames=%d"
          % (state, completed, elapsed, len(record.get("frames") or [])))
    ok = state == "finished" and completed == 4
    print("SELF-CHECK %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Multi-AGV scheduling console")
    parser.add_argument("--self-check", action="store_true",
                        help="start a real server, drive one job over HTTP, exit")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int,
                        default=int(os.environ.get("AMR_WEB_PORT", "8077")))
    args = parser.parse_args()

    if args.self_check:
        raise SystemExit(_self_check())
    _validate_network_security(args.host)

    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()