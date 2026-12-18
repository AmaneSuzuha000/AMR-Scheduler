"""Stage I D0 development-only delivery benchmark primitives.

A task is exactly one pickup-to-delivery request.  This module adapts the
historical discrete-time ``Simulator``; it does not create another simulator or
authorize physical execution.  Full-grid execution requires an explicit CLI
flag, while validation and smoke modes are deterministic and local.
"""

from __future__ import annotations

import math
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
from pathlib import Path
from typing import Any

from amr_sched.allocation.base import AllocationStrategy
from amr_sched.allocation.dispatch import DispatchRule
from amr_sched.allocation.rule_based import RuleBasedAllocator
from amr_sched.entities import Agv, Task, TaskPriority, TaskStatus
from amr_sched.network import Edge, Network, Node, NodeKind
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.scenarios import DueModel, ScenarioConfig, generate_scenario
from amr_sched.simulation import SimulationConfig, Simulator

SCHEMA_VERSION = "stage-i-d0-delivery/1"
ROOT = Path(__file__).resolve().parents[1]
TASK_SCALES = (20, 50, 100)
FLEET_SCALES = (2, 4, 6)
TRAFFIC_LEVELS: Mapping[str, int] = {"low": 1800, "medium": 600, "high": 150}
DEVELOPMENT_SEEDS = tuple(range(91001, 91011))
SMOKE_TASKS = 4
SMOKE_FLEET = 2
SMOKE_MAX_STEPS = 5_000
FULL_MAX_STEPS = 60_000
EXPECTED_FULL_ROWS = 540
EXPECTED_FULL_PAIRS = 270
ATTRIBUTED_CONFLICT_REASON = (
    "legacy SimulationResult.conflict_wait_count is fleet-aggregate; "
    "no task/vehicle-attributed conflict-event telemetry is retained"
)
ASSIGNMENT_UTILIZATION_REASON = (
    "legacy SimulationResult.agv_utilization is mean busy/(busy+idle) steps, "
    "not committed-assignment interval telemetry"
)

# Frozen before any D0 execution.  These are implementation identities, not a
# ranking or a claim that either policy is strongest.
@dataclass(frozen=True)
class PolicySpec:
    policy_id: str
    dispatch: str
    assign: str
    rationale: str


POLICY_SPECS = (
    PolicySpec(
        "reference_fcfs_nearest",
        DispatchRule.FIFO.value,
        "nearest",
        "historical release-order FCFS with task-ordered nearest feasible AGV assignment",
    ),
    PolicySpec(
        "native_edd_hungarian",
        DispatchRule.EDD.value,
        "hungarian",
        "historical independent-deadline EDD with native maximum-cardinality min-cost matching",
    ),
)
POLICY_IDS = tuple(spec.policy_id for spec in POLICY_SPECS)
EXECUTION_CONTRACT = {
    "simulator": "amr_sched.simulation.Simulator",
    "planner": "amr_sched.planners.spacetime_astar.SpaceTimeAStarPlanner",
    "dt_seconds": 1.0,
    "load_seconds": 5.0,
    "unload_seconds": 5.0,
    "process_seconds": 0.0,
    "reservation_window": 1,
    "planning_horizon_steps": FULL_MAX_STEPS,
    "deadlock_timeout_steps": 200,
    "idle_retreat": True,
    "planner_tie_break_noise": 0.0,
    "algorithm_seed": 0,
    "calendar": "fixed one-second discrete clock; legacy Simulator has no shift calendar",
    "execution_clock_mode": "actual_arrival",
    "handling_clock": "actual final-hop arrival plus full handling dwell",
    "task_clock_evidence": "actual events recorded regardless of execution_telemetry",
    "task_clock_provenance": "observed final-hop arrival or zero-hop colocated arrival",
    "external_execution": False,
    "actuation_enabled": False,
}
SOURCE_PATHS = (
    "amr_sched/entities.py",
    "amr_sched/network.py",
    "amr_sched/scenarios.py",
    "amr_sched/simulation.py",
    "amr_sched/allocation/base.py",
    "amr_sched/allocation/dispatch.py",
    "amr_sched/allocation/rule_based.py",
    "amr_sched/planners/spacetime_astar.py",
    "amr_sched/stage_i_delivery.py",
    "tools/benchmark_stage_i_delivery.py",
)


def _canonical_bytes(payload: Any) -> bytes:
    import json

    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def canonical_sha256(payload: Any) -> str:
    return sha256(_canonical_bytes(payload)).hexdigest()


def source_manifest() -> dict[str, str]:
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE_PATHS}


def _git_bytes(arguments: Sequence[str], stdin: bytes | None = None) -> bytes:
    try:
        completed = subprocess.run(
            ["git", *arguments], cwd=ROOT, input=stdin,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
    except OSError as exc:
        raise ValueError("Git source provenance is unavailable") from exc
    if completed.returncode:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()[:200]
        raise ValueError(f"Git source provenance failed: {detail or 'unknown Git error'}")
    return completed.stdout


def _git_text(arguments: Sequence[str], stdin: bytes | None = None) -> str:
    return _git_bytes(arguments, stdin).decode("utf-8").strip()


def source_provenance() -> dict[str, Any]:
    """Identify HEAD and distinguish raw checkout bytes from cleaned Git blobs."""
    commit = _git_text(["rev-parse", "--verify", "HEAD"])
    if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit) is None:
        raise ValueError("Git HEAD is not a full commit SHA")
    dirty_paths = sorted(filter(None, _git_text([
        "diff", "--name-only", "-z", "HEAD", "--",
    ]).split("\0")))
    tree: dict[str, str] = {}
    for record in _git_bytes(["ls-tree", "-z", "HEAD", "--", *SOURCE_PATHS]).split(b"\0"):
        if record:
            metadata, name = record.split(b"\t", 1)
            tree[name.decode("utf-8")] = metadata.decode("ascii").split()[2]
    missing = [name for name in SOURCE_PATHS if not (ROOT / name).is_file()]
    if missing:
        raise ValueError(f"missing tracked source provenance: {', '.join(missing)}")
    working_blobs: dict[str, str] = {}
    committed_blobs: dict[str, str] = {}
    committed_sha256: dict[str, str] = {}
    raw_differences: list[str] = []
    for name in SOURCE_PATHS:
        raw = (ROOT / name).read_bytes()
        working_blobs[name] = _git_text(["hash-object", f"--path={name}", "--stdin"], raw)
        committed = tree.get(name)
        if committed is None:
            raise ValueError(f"source is missing from HEAD: {name}")
        committed_blobs[name] = committed
        committed_raw = _git_bytes(["cat-file", "blob", committed])
        committed_sha256[name] = sha256(committed_raw).hexdigest()
        if raw != committed_raw:
            raw_differences.append(name)
    sources_dirty = sorted(set(dirty_paths) & set(SOURCE_PATHS))
    blob_filter_differences = [
        name for name in SOURCE_PATHS if working_blobs[name] != committed_blobs[name]
    ]
    return {
        "schema": "stage-i-git-source-provenance/1",
        "git_commit": commit,
        "tracked_dirty": bool(dirty_paths),
        "tracked_dirty_paths": dirty_paths,
        "sources_dirty": sources_dirty,
        "source_git_blob_sha1": working_blobs,
        "committed_git_blob_sha1": committed_blobs,
        "committed_source_sha256": committed_sha256,
        "git_blob_clean_filter_differences": blob_filter_differences,
        "raw_checkout_differs_from_committed_blob": raw_differences,
        "raw_byte_disclosure": (
            "source_sha256 hashes exact checkout bytes; Git blob IDs apply clean filters; "
            "raw and clean-filter differences separately disclose CRLF normalization and tracked edits"
        ),
    }


def provenance_rejection_reasons(
    provenance: Mapping[str, Any], *, require_clean: bool
) -> list[str]:
    reasons: list[str] = []
    commit = provenance.get("git_commit")
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit) is None:
        reasons.append("missing full Git commit SHA")
    for name in SOURCE_PATHS:
        if name not in provenance.get("source_git_blob_sha1", {}):
            reasons.append(f"missing working Git blob provenance: {name}")
        if name not in provenance.get("committed_git_blob_sha1", {}):
            reasons.append(f"missing committed Git blob provenance: {name}")
    if require_clean:
        if provenance.get("tracked_dirty") is not False:
            reasons.append("tracked checkout is dirty or its dirty state is unknown")
        if provenance.get("sources_dirty"):
            reasons.append("executed sources differ from the identified commit")
        if provenance.get("raw_checkout_differs_from_committed_blob") and not isinstance(
            provenance.get("raw_checkout_differs_from_committed_blob"), list
        ):
            reasons.append("raw checkout byte disclosure is malformed")
    return reasons


@dataclass(frozen=True)
class TaskTape:
    task_id: str
    pickup: str
    dropoff: str
    release_step: int
    due_step: int
    priority: int


@dataclass(frozen=True)
class FleetTape:
    agv_id: str
    max_speed: float
    start_node: str
    load_time: float
    unload_time: float


@dataclass(frozen=True)
class WorkTape:
    """Complete immutable exogenous input; no allocator or policy state."""

    n_tasks: int
    n_agvs: int
    traffic: str
    seed: int
    release_window: int
    tasks: tuple[TaskTape, ...]
    fleet: tuple[FleetTape, ...]
    nodes: tuple[tuple[str, float, float, str, int], ...]
    edges: tuple[tuple[str, str, float, float, int], ...]

    @property
    def pair_id(self) -> str:
        return f"{self.n_tasks}t-{self.n_agvs}a-{self.traffic}-s{self.seed}"

    @property
    def cell_id(self) -> str:
        return f"{self.n_tasks}t-{self.n_agvs}a-{self.traffic}"

    def payload(self) -> dict[str, Any]:
        return {
            "schema": "stage-i-d0-work-tape/1",
            "task_unit": "one independent pickup-to-delivery request",
            "development_only": True,
            "n_tasks": self.n_tasks,
            "n_agvs": self.n_agvs,
            "traffic": self.traffic,
            "release_window_steps": self.release_window,
            "exogenous_seed": self.seed,
            "od_generator": "amr_sched.scenarios.generate_scenario",
            "deadline_model": DueModel.TRAVEL_ONLY.value,
            "deadline_slack": 3.0,
            "urgent_ratio": 0.0,
            "material_mix": False,
            "tasks": [
                {
                    "task_id": task.task_id,
                    "pickup": task.pickup,
                    "dropoff": task.dropoff,
                    "release_step": task.release_step,
                    "due_step": task.due_step,
                    "priority": task.priority,
                }
                for task in self.tasks
            ],
            "fleet": [
                {
                    "agv_id": agv.agv_id,
                    "max_speed": agv.max_speed,
                    "start_node": agv.start_node,
                    "load_time": agv.load_time,
                    "unload_time": agv.unload_time,
                }
                for agv in self.fleet
            ],
            "network": {"nodes": self.nodes, "edges": self.edges},
        }

    @property
    def sha256(self) -> str:
        return canonical_sha256(self.payload())

    @property
    def fleet_sha256(self) -> str:
        return canonical_sha256(self.payload()["fleet"])

    def od_and_deadline_signature(self) -> tuple[tuple[str, str, str, int], ...]:
        # generate_scenario sorts by release then ID; compression may therefore
        # reorder identical task records. Compare semantic identity, not list order.
        return tuple(sorted(
            (task.task_id, task.pickup, task.dropoff, task.due_step - task.release_step)
            for task in self.tasks
        ))

    def release_signature(self) -> tuple[tuple[str, int, int], ...]:
        return tuple(sorted(
            (task.task_id, task.release_step, task.due_step) for task in self.tasks
        ))

    def materialize(self) -> tuple[Network, list[Task], list[Agv]]:
        """Return fresh mutable simulator objects with identical tape fields."""
        network = Network()
        for node_id, x, y, kind, capacity in self.nodes:
            network.add_node(Node(node_id, x, y, NodeKind(kind), capacity))
        for src, dst, length, speed_limit, capacity in self.edges:
            network.add_edge(Edge(src, dst, length, speed_limit, capacity))
        tasks = [
            Task(
                task.task_id,
                task.pickup,
                task.dropoff,
                release_step=task.release_step,
                due_step=task.due_step,
                priority=TaskPriority(task.priority),
            )
            for task in self.tasks
        ]
        fleet = [
            Agv(
                agv.agv_id,
                max_speed=agv.max_speed,
                start_node=agv.start_node,
                load_time=agv.load_time,
                unload_time=agv.unload_time,
            )
            for agv in self.fleet
        ]
        return network, tasks, fleet


def build_work_tape(n_tasks: int, n_agvs: int, traffic: str, seed: int) -> WorkTape:
    if type(n_tasks) is not int or n_tasks <= 0:
        raise ValueError("n_tasks must be a positive integer")
    if type(n_agvs) is not int or n_agvs <= 0:
        raise ValueError("n_agvs must be a positive integer")
    if traffic not in TRAFFIC_LEVELS:
        raise ValueError(f"unknown traffic level {traffic!r}")
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a nonnegative integer")
    scenario = ScenarioConfig(
        n_tasks=n_tasks,
        n_agvs=n_agvs,
        seed=seed,
        urgent_ratio=0.0,
        release_window=TRAFFIC_LEVELS[traffic],
        deadline_slack=3.0,
        due_model=DueModel.TRAVEL_ONLY,
        max_speed=1.0,
        dt=1.0,
        aisle_capacity=2,
        n_workstations=6,
        material_mix=False,
    )
    network, tasks, fleet = generate_scenario(scenario)
    tape = WorkTape(
        n_tasks=n_tasks,
        n_agvs=n_agvs,
        traffic=traffic,
        seed=seed,
        release_window=TRAFFIC_LEVELS[traffic],
        tasks=tuple(
            TaskTape(
                task.task_id,
                task.pickup,
                task.dropoff,
                task.release_step,
                task.due_step,
                task.priority.value,
            )
            for task in tasks
        ),
        fleet=tuple(
            FleetTape(
                agv.agv_id,
                agv.max_speed,
                agv.start_node,
                agv.load_time,
                agv.unload_time,
            )
            for agv in fleet
        ),
        nodes=tuple(
            (node.node_id, node.x, node.y, node.kind.value, node.capacity)
            for node in sorted(network.nodes.values(), key=lambda item: item.node_id)
        ),
        edges=tuple(
            (src, dst, edge.length, edge.speed_limit, edge.capacity)
            for (src, dst), edge in sorted(network.edges.items())
        ),
    )
    validate_work_tape(tape)
    return tape


def validate_work_tape(tape: WorkTape) -> None:
    if type(tape.n_tasks) is not int or tape.n_tasks <= 0:
        raise ValueError("tape n_tasks must be a positive integer")
    if type(tape.n_agvs) is not int or tape.n_agvs <= 0:
        raise ValueError("tape n_agvs must be a positive integer")
    if type(tape.seed) is not int or tape.seed < 0:
        raise ValueError("tape seed must be a nonnegative integer")
    if tape.n_tasks != len(tape.tasks) or tape.n_agvs != len(tape.fleet):
        raise ValueError("tape dimensions do not match task/fleet records")
    if tape.traffic not in TRAFFIC_LEVELS or tape.release_window != TRAFFIC_LEVELS[tape.traffic]:
        raise ValueError("traffic release window differs from the frozen design")
    task_ids = [task.task_id for task in tape.tasks]
    agv_ids = [agv.agv_id for agv in tape.fleet]
    if len(set(task_ids)) != len(task_ids) or len(set(agv_ids)) != len(agv_ids):
        raise ValueError("duplicate task or AGV identity in work tape")
    node_by_id = {row[0]: row for row in tape.nodes}
    if len(node_by_id) != len(tape.nodes):
        raise ValueError("duplicate network node identity")
    starts = Counter(agv.start_node for agv in tape.fleet)
    for start, count in starts.items():
        if start not in node_by_id or count > node_by_id[start][4]:
            raise ValueError("fleet start exceeds a registered node's capacity")
    network, tasks, _ = tape.materialize()
    for task, source in zip(tasks, tape.tasks, strict=True):
        if task.due_step is None or task.due_step < task.release_step:
            raise ValueError("every foreground task requires an independent valid deadline")
        if not 0 <= task.release_step < tape.release_window:
            raise ValueError("task release lies outside its traffic window")
        if task.pickup == task.dropoff or task.dropoff not in network.shortest_travel_times(
            task.pickup, 1.0
        ):
            raise ValueError(f"task {source.task_id} has an incompatible OD pair")


def policy_manifest() -> list[dict[str, str]]:
    return [
        {
            "policy_id": spec.policy_id,
            "native_name": f"{spec.dispatch}+{spec.assign}",
            "allocator": "amr_sched.allocation.rule_based.RuleBasedAllocator",
            "dispatch": spec.dispatch,
            "assign": spec.assign,
            "rationale": spec.rationale,
            "strength_claim": "none; identities frozen before D0 execution",
        }
        for spec in POLICY_SPECS
    ]


def design_manifest(*, execution_telemetry: bool = False) -> dict[str, Any]:
    if type(execution_telemetry) is not bool:
        raise ValueError("execution_telemetry must be a bool")
    policies = policy_manifest()
    return {
        "schema": "stage-i-d0-design/1",
        "development_only": True,
        "task_unit": "one independent pickup-to-delivery request; never a wagon or operation",
        "task_scales": list(TASK_SCALES),
        "fleet_scales": list(FLEET_SCALES),
        "traffic": {
            level: {
                "release_window_steps": window,
                "generator": "same seeded OD/deadline-lead draws; only release window changes",
            }
            for level, window in TRAFFIC_LEVELS.items()
        },
        "development_seeds": list(DEVELOPMENT_SEEDS),
        "seed_role": "exogenous generate_scenario tape only; algorithm/planner seed fixed to zero",
        "policies": policies,
        "policy_set_sha256": canonical_sha256(policies),
        "execution_contract": EXECUTION_CONTRACT,
        "expected_rows": EXPECTED_FULL_ROWS,
        "expected_pairs": EXPECTED_FULL_PAIRS,
        "rows_per_cell": len(DEVELOPMENT_SEEDS) * len(POLICY_SPECS),
        "pairing_unit": "(n_tasks, n_agvs, traffic, exogenous_seed)",
        "execution_telemetry_enabled": execution_telemetry,
        "telemetry_limitations": {
            "fleet_assignment_utilization": ASSIGNMENT_UTILIZATION_REASON,
            "attributed_conflict_count": ATTRIBUTED_CONFLICT_REASON,
        },
        "actuation_enabled": False,
    }


def validate_design() -> dict[str, Any]:
    reasons: list[str] = []
    if len(set(POLICY_IDS)) != len(POLICY_IDS):
        reasons.append("duplicate frozen policy identity")
    if len(set(DEVELOPMENT_SEEDS)) != len(DEVELOPMENT_SEEDS):
        reasons.append("duplicate development seed")
    calculated = (
        len(TASK_SCALES)
        * len(FLEET_SCALES)
        * len(TRAFFIC_LEVELS)
        * len(DEVELOPMENT_SEEDS)
        * len(POLICY_SPECS)
    )
    if calculated != EXPECTED_FULL_ROWS:
        reasons.append(f"grid product {calculated} != {EXPECTED_FULL_ROWS}")
    if calculated // len(POLICY_SPECS) != EXPECTED_FULL_PAIRS:
        reasons.append("full pair count differs from the grid product")
    tapes = 0
    compared_traffic_groups = 0
    cell_seeds: dict[tuple[int, int, str], list[int]] = defaultdict(list)
    for n_tasks, n_agvs, seed in product(TASK_SCALES, FLEET_SCALES, DEVELOPMENT_SEEDS):
        levels = {
            traffic: build_work_tape(n_tasks, n_agvs, traffic, seed) for traffic in TRAFFIC_LEVELS
        }
        tapes += len(levels)
        for traffic in levels:
            cell_seeds[(n_tasks, n_agvs, traffic)].append(seed)
        signatures = {level: tape.od_and_deadline_signature() for level, tape in levels.items()}
        if len(set(signatures.values())) != 1:
            reasons.append(f"OD/deadline lead changed across traffic: {n_tasks}/{n_agvs}/{seed}")
        if len({tape.release_signature() for tape in levels.values()}) != len(TRAFFIC_LEVELS):
            reasons.append(f"traffic input is not observable: {n_tasks}/{n_agvs}/{seed}")
        if len({tape.sha256 for tape in levels.values()}) != len(TRAFFIC_LEVELS):
            reasons.append(f"traffic tape hashes alias: {n_tasks}/{n_agvs}/{seed}")
        compared_traffic_groups += 1
    if tapes != EXPECTED_FULL_PAIRS:
        reasons.append(f"generated tape count {tapes} != {EXPECTED_FULL_PAIRS}")
    for cell, seeds in sorted(cell_seeds.items()):
        if len(seeds) != len(DEVELOPMENT_SEEDS) or set(seeds) != set(DEVELOPMENT_SEEDS):
            reasons.append(f"duplicate/missing stochastic identity in {cell}")
    return {
        "valid": not reasons,
        "reasons": reasons,
        "expected_rows": EXPECTED_FULL_ROWS,
        "expected_pairs": EXPECTED_FULL_PAIRS,
        "tapes_validated": tapes,
        "traffic_groups_compared": compared_traffic_groups,
        "simulator_runs": 0,
    }


def validate_task_clock_evidence(
    evidence: Any,
    *,
    expected_task_ids: Sequence[str] | None = None,
    require_complete: bool = False,
    exact_handling: bool = True,
) -> list[str]:
    """Independently check event order, full dwell ticks, release and deadlines."""
    reasons: list[str] = []
    if not isinstance(evidence, dict) or not isinstance(evidence.get("tasks"), list):
        return ["missing task clock evidence"]
    if evidence.get("execution_clock_mode") != "actual_arrival":
        reasons.append("task clock evidence is not in actual_arrival mode")
    if evidence.get("arrival_provenance") != "observed final-hop arrival or zero-hop colocated arrival":
        reasons.append("task clock arrival provenance is missing or invalid")
    dt = evidence.get("dt_seconds")
    if isinstance(dt, bool) or not isinstance(dt, (int, float)) or not math.isfinite(dt) or dt <= 0:
        reasons.append("invalid task clock dt")
        dt = 1.0
    events = evidence["tasks"]
    ids = [event.get("task_id") if isinstance(event, dict) else None for event in events]
    if len(set(ids)) != len(ids) or None in ids:
        reasons.append("missing or duplicate task clock identity")
    if expected_task_ids is not None and ids != list(expected_task_ids):
        reasons.append("task clock identities differ from the work tape")

    def integer(value: Any) -> bool:
        return type(value) is int and value >= 0

    for event in events:
        if not isinstance(event, dict):
            reasons.append("malformed task clock event")
            continue
        task_id = event.get("task_id", "<unknown>")
        prefix = f"{task_id}: "
        complete = event.get("complete_step")
        due = event.get("due_step")
        if require_complete and complete is None:
            reasons.append(prefix + "completion event is missing")
        if due is not None and not integer(due):
            reasons.append(prefix + "invalid due step")
        for key in (
            "due_step", "pickup_arrival_step", "pickup_step",
            "dropoff_arrival_step", "complete_step", "release_step",
        ):
            value = event.get(key)
            if value is not None and not integer(value):
                reasons.append(prefix + f"invalid {key}")
            seconds_key = key.removesuffix("_step") + "_seconds"
            if value is not None and event.get(seconds_key) != value * dt:
                reasons.append(prefix + f"{seconds_key} does not match its event step and dt")
        for key, arrival_key in (
            ("load_handling", "pickup_arrival_step"),
            ("unload_handling", "dropoff_arrival_step"),
        ):
            handling = event.get(key)
            if not isinstance(handling, dict):
                reasons.append(prefix + f"missing {key}")
                continue
            start, end = handling.get("start_step"), handling.get("end_step")
            required = handling.get("required_steps")
            if not integer(required) or required < 1:
                reasons.append(prefix + f"invalid {key} required duration")
                continue
            if handling.get("required_seconds") != required * dt:
                reasons.append(prefix + f"{key} required seconds drift")
            if start is None and end is None:
                if event.get(arrival_key) is not None:
                    reasons.append(prefix + f"{key} arrival has no handling interval")
                continue
            if not integer(start) or not integer(end) or end < start:
                reasons.append(prefix + f"invalid {key} interval")
                continue
            if event.get(arrival_key) != start:
                reasons.append(prefix + f"{key} does not start at actual arrival")
            duration = end - start
            if duration < required or exact_handling and duration != required:
                reasons.append(prefix + f"{key} does not preserve its full handling dwell")
            ticks = handling.get("active_wait_ticks")
            if not isinstance(ticks, list) or any(not integer(tick) for tick in ticks):
                reasons.append(prefix + f"invalid {key} active waits")
                continue
            if len(set(ticks)) != len(ticks) or ticks != sorted(ticks):
                reasons.append(prefix + f"duplicate/unordered {key} active waits")
            if any(tick < start or tick >= end for tick in ticks):
                reasons.append(prefix + f"{key} active wait lies outside its handling interval")
            if handling.get("active_wait_steps") != len(ticks):
                reasons.append(prefix + f"{key} active wait count differs from its ticks")
            if handling.get("active_wait_seconds") != len(ticks) * dt:
                reasons.append(prefix + f"{key} active wait seconds drift")
            waits = handling.get("authorization_wait_ticks")
            if not isinstance(waits, list) or any(not integer(tick) for tick in waits):
                reasons.append(prefix + f"invalid {key} authorization waits")
            elif handling.get("authorization_wait_steps") != len(waits):
                reasons.append(prefix + f"{key} authorization wait count drift")
            if complete is not None:
                if exact_handling and ticks != list(range(start, end)):
                    reasons.append(prefix + f"completed {key} lacks an actual tick for every dwell step")
                if exact_handling and handling.get("completed_step") != end:
                    reasons.append(prefix + f"{key} completion differs from its actual handling end")
        if complete is None:
            continue
        required_events = (
            "pickup_arrival_step", "pickup_step", "dropoff_arrival_step", "release_step",
        )
        if any(event.get(key) is None for key in required_events):
            reasons.append(prefix + "completed task lacks arrival/pickup/release evidence")
            continue
        if not event["pickup_arrival_step"] <= event["pickup_step"] <= event["dropoff_arrival_step"] <= complete:
            reasons.append(prefix + "arrival/pickup/dropoff/completion events are out of order")
        if event["release_step"] != complete + 1:
            reasons.append(prefix + "release is not completion step plus one")
        if exact_handling:
            if event["pickup_step"] < event["load_handling"]["end_step"]:
                reasons.append(prefix + "pickup precedes completed load handling")
            if complete != event["unload_handling"]["end_step"]:
                reasons.append(prefix + "completion differs from unload handling end")
        if due is not None and event.get("on_time") is not (complete <= due):
            reasons.append(prefix + "deadline classification differs from actual completion")
    return reasons


class AuditedAllocator(AllocationStrategy):
    """Delegate genuine decisions to a native allocator and reject bad pairs."""

    def __init__(self, delegate: AllocationStrategy, policy_id: str) -> None:
        self.delegate = delegate
        self.policy_id = policy_id
        self.name = f"audited:{delegate.name}"
        self.calls = 0
        self.nonempty_calls = 0
        self.proposed_pairs = 0
        self.decisions: list[dict[str, Any]] = []

    @property
    def decision_sha256(self) -> str:
        return canonical_sha256(self.decisions)

    def allocate(
        self,
        network: Network,
        idle_agvs: list[Agv],
        pending_tasks: list[Task],
        current_step: int,
        max_speed: float,
        travel_time_cache: dict[tuple[str, str], float],
    ) -> list[tuple[Agv, Task]]:
        self.calls += 1
        pairs = self.delegate.allocate(
            network, idle_agvs, pending_tasks, current_step, max_speed, travel_time_cache
        )
        if not isinstance(pairs, list):
            raise ValueError("native allocator must return a list of pairs")
        idle_by_id = {agv.agv_id: agv for agv in idle_agvs}
        pending_by_id = {task.task_id: task for task in pending_tasks}
        used_agvs: set[str] = set()
        used_tasks: set[str] = set()
        for pair in pairs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError("allocator returned a malformed pair")
            agv, task = pair
            if not isinstance(agv, Agv) or not isinstance(task, Task):
                raise ValueError("allocator pair must contain Agv and Task objects")
            if idle_by_id.get(agv.agv_id) is not agv or pending_by_id.get(task.task_id) is not task:
                raise ValueError("allocator returned an unregistered or stale pair identity")
            if agv.agv_id in used_agvs or task.task_id in used_tasks:
                raise ValueError("allocator returned duplicate AGV/task identities in one decision")
            if task.release_step > current_step:
                raise ValueError("allocator returned an unreleased task")
            used_agvs.add(agv.agv_id)
            used_tasks.add(task.task_id)
            self.decisions.append(
                {"step": current_step, "agv_id": agv.agv_id, "task_id": task.task_id}
            )
        if pairs:
            self.nonempty_calls += 1
            self.proposed_pairs += len(pairs)
        return pairs


def _make_allocator(policy_id: str) -> AuditedAllocator:
    matches = [spec for spec in POLICY_SPECS if spec.policy_id == policy_id]
    if len(matches) != 1:
        raise ValueError(f"unknown or ambiguous policy {policy_id!r}")
    spec = matches[0]
    return AuditedAllocator(RuleBasedAllocator(DispatchRule(spec.dispatch), spec.assign), policy_id)


def _execution(max_steps: int) -> dict[str, Any]:
    return {**EXECUTION_CONTRACT, "max_steps": max_steps, "planning_horizon_steps": max_steps}


def _base_row(tape: WorkTape, policy_id: str, max_steps: int) -> dict[str, Any]:
    execution = _execution(max_steps)
    return {
        "schema_version": SCHEMA_VERSION,
        "row_id": f"{tape.pair_id}:{policy_id}",
        "pair_id": tape.pair_id,
        "cell_id": tape.cell_id,
        "policy_id": policy_id,
        "native_policy_name": next(
            f"{spec.dispatch}+{spec.assign}" for spec in POLICY_SPECS if spec.policy_id == policy_id
        ),
        "n_tasks": tape.n_tasks,
        "n_agvs": tape.n_agvs,
        "traffic": tape.traffic,
        "release_window_steps": tape.release_window,
        "exogenous_seed": tape.seed,
        "stochastic_identity": f"stage-i-d0-development/{tape.seed}",
        "work_tape_sha256": tape.sha256,
        "fleet_tape_sha256": tape.fleet_sha256,
        "execution_sha256": canonical_sha256(execution),
        "execution": execution,
        "task_unit": "one independent pickup-to-delivery request",
        "status": "NOT_RUN",
        "valid": False,
        "exception": None,
        "finished_step": None,
        "tasks_total": tape.n_tasks,
        "tasks_completed": 0,
        "tasks_failed": 0,
        "failed_task_ids": [],
        "unfinished_task_ids": [task.task_id for task in tape.tasks],
        "makespan_seconds": None,
        "makespan_reason": "simulation has not run",
        "observed_last_delivery_seconds": None,
        "punctuality_rate": None,
        "punctuality_reason": "simulation has not run",
        "observed_on_time_fraction": None,
        "fleet_assignment_utilization": None,
        "fleet_assignment_utilization_reason": ASSIGNMENT_UTILIZATION_REASON,
        "observed_agv_busy_utilization": None,
        "observed_agv_busy_utilization_reason": "simulation has not run",
        "attributed_conflict_count": None,
        "attributed_conflict_reason": ATTRIBUTED_CONFLICT_REASON,
        "aggregate_conflict_wait_count": None,
        "aggregate_conflict_wait_steps": None,
        "policy_call_count": 0,
        "policy_nonempty_call_count": 0,
        "policy_proposed_pair_count": 0,
        "policy_decision_sha256": canonical_sha256([]),
        "genuine_policy_call": False,
        "collision_events": None,
        "hard_failures": None,
        "deadlock_breaks": None,
        "planning_retries": None,
        "fleet_observations": [],
        "task_clock_evidence": None,
        "task_clock_validation": {"valid": False, "reasons": ["simulation has not run"]},
        "actuation_enabled": False,
    }


def _null_after_error(row: dict[str, Any], exc: Exception, audit: AuditedAllocator) -> None:
    row.update(
        {
            "status": "ERROR",
            "exception": {"type": type(exc).__name__, "message": str(exc)[:500]},
            "makespan_reason": "simulation exception; no executed closed-scope makespan",
            "punctuality_reason": "simulation exception; outcomes are missing",
            "observed_agv_busy_utilization_reason": "simulation exception; busy telemetry unavailable",
            "policy_call_count": audit.calls,
            "policy_nonempty_call_count": audit.nonempty_calls,
            "policy_proposed_pair_count": audit.proposed_pairs,
            "policy_decision_sha256": audit.decision_sha256,
        }
    )


def run_case(tape: WorkTape, policy_id: str, *, max_steps: int = FULL_MAX_STEPS,
             execution_telemetry: bool = False) -> dict[str, Any]:
    """Execute one arm and retain incomplete or invalid outcomes in its row."""
    if type(max_steps) is not int or max_steps <= 0:
        raise ValueError("max_steps must be a positive integer")
    if type(execution_telemetry) is not bool:
        raise ValueError("execution_telemetry must be a bool")
    row = _base_row(tape, policy_id, max_steps)
    audit = _make_allocator(policy_id)
    try:
        validate_work_tape(tape)
        network, tasks, fleet = tape.materialize()
        config = SimulationConfig(
            dt=1.0,
            max_steps=max_steps,
            planning_horizon=max_steps,
            record_trajectory=False,
            seed=0,
            load_time=5.0,
            unload_time=5.0,
            process_time=0.0,
            reservation_window=1,
            deadlock_timeout=200,
            idle_retreat=True,
            execution_telemetry=execution_telemetry,
            execution_clock_mode="actual_arrival",
        )
        result = Simulator(
            network,
            tasks,
            fleet,
            SpaceTimeAStarPlanner(max_speed=1.0, dt=1.0, tie_break_noise=0.0, seed=0),
            audit,
            config,
        ).run()
        expected_ids = [task.task_id for task in tape.tasks]
        actual_ids = [task.task_id for task in result.tasks]
        if actual_ids != expected_ids or len(set(actual_ids)) != len(actual_ids):
            raise ValueError("executed task identities differ from the immutable work tape")
        completed = [task for task in result.tasks if task.status is TaskStatus.COMPLETED]
        clock_reasons = validate_task_clock_evidence(
            result.task_clock_evidence,
            expected_task_ids=expected_ids,
            require_complete=all(task.status is TaskStatus.COMPLETED for task in result.tasks),
            exact_handling=True,
        )
        row["task_clock_evidence"] = result.task_clock_evidence
        row["task_clock_validation"] = {"valid": not clock_reasons, "reasons": clock_reasons}
        failed = [task.task_id for task in result.tasks if task.status is TaskStatus.FAILED]
        unfinished = [task.task_id for task in result.tasks if task.status is not TaskStatus.COMPLETED]
        closed = len(completed) == tape.n_tasks
        last_delivery = max(
            (task.complete_step for task in completed if task.complete_step is not None), default=None
        )
        busy_utilization = result.agv_utilization()
        if not math.isfinite(busy_utilization):
            busy_utilization = None
        on_time_fraction = result.on_time_rate()
        if not math.isfinite(on_time_fraction):
            on_time_fraction = None
        assigned_counts = Counter(task.assigned_agv for task in result.tasks if task.assigned_agv)
        row.update(
            {
                "finished_step": result.finished_step,
                "tasks_completed": len(completed),
                "tasks_failed": len(failed),
                "failed_task_ids": failed,
                "unfinished_task_ids": unfinished,
                "makespan_seconds": result.makespan_seconds() if closed else None,
                "makespan_reason": None if closed else "unfinished/failed tasks censor closed-scope makespan",
                "observed_last_delivery_seconds": (
                    last_delivery * result.config.dt if last_delivery is not None else None
                ),
                "punctuality_rate": result.on_time_rate() if closed else None,
                "punctuality_reason": (
                    None if closed else "unfinished/failed tasks censor final task punctuality"
                ),
                "observed_on_time_fraction": on_time_fraction,
                "observed_agv_busy_utilization": busy_utilization,
                "observed_agv_busy_utilization_reason": (
                    None if busy_utilization is not None else "non-finite or empty-fleet busy telemetry"
                ),
                "aggregate_conflict_wait_count": result.conflict_wait_count(),
                "aggregate_conflict_wait_steps": result.conflict_wait_steps(),
                "policy_call_count": audit.calls,
                "policy_nonempty_call_count": audit.nonempty_calls,
                "policy_proposed_pair_count": audit.proposed_pairs,
                "policy_decision_sha256": audit.decision_sha256,
                "collision_events": result.collision_events,
                "hard_failures": result.hard_failures,
                "deadlock_breaks": result.deadlock_breaks,
                "planning_retries": result.planning_retries,
                "fleet_observations": [
                    {
                        "agv_id": agv.agv_id,
                        "busy_steps": agv.busy_steps,
                        "idle_steps": agv.idle_steps,
                        "blocked_steps": agv.blocked_steps,
                        "assigned_task_count": assigned_counts[agv.agv_id],
                    }
                    for agv in result.agvs
                ],
            }
        )
        if execution_telemetry:
            telemetry = result.execution_telemetry
            if telemetry is None:
                raise ValueError("enabled execution telemetry produced no observations")
            row.update({
                "execution_telemetry_enabled": True,
                "fleet_assignment_utilization": telemetry["fleet_assignment_utilization"],
                "fleet_assignment_utilization_reason": (
                    None if telemetry["fleet_assignment_utilization"] is not None
                    else "empty observed denominator"
                ),
                "attributed_conflict_count": telemetry["attributed_conflict_count"],
                "attributed_conflict_reason": None,
                "attributed_conflict_wait_steps": telemetry["attributed_conflict_wait_steps"],
                "execution_telemetry": {
                    **telemetry,
                    "legacy_four_kpis": {
                        "makespan_seconds": row["makespan_seconds"],
                        "punctuality_rate": row["punctuality_rate"],
                        "observed_agv_busy_utilization": busy_utilization,
                        "aggregate_conflict_wait_count": result.conflict_wait_count(),
                    },
                    "execution_four_kpis": {
                        "makespan_seconds": row["makespan_seconds"],
                        "punctuality_rate": row["punctuality_rate"],
                        "fleet_assignment_utilization": telemetry["fleet_assignment_utilization"],
                        "attributed_conflict_count": telemetry["attributed_conflict_count"],
                    },
                },
            })
        genuine = audit.calls > 0 and audit.proposed_pairs > 0 and any(assigned_counts.values())
        row["genuine_policy_call"] = genuine
        faults = []
        if not closed:
            faults.append("incomplete")
        if result.hard_failures or result.collision_events:
            faults.append("hard failure/collision")
        if not genuine:
            faults.append("no genuine nonempty native policy decision")
        if clock_reasons:
            faults.append("invalid actual task execution clocks")
        execution_fault = bool(failed or result.hard_failures or result.collision_events)
        row["status"] = (
            "COMPLETE" if not faults else
            "INCOMPLETE" if not closed and not execution_fault and genuine else
            "INVALID"
        )
        row["valid"] = not faults
        if faults:
            row["exception"] = {"type": "OutcomeGate", "message": "; ".join(faults)}
    except Exception as exc:
        _null_after_error(row, exc, audit)
    return row


def validate_pair_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    reasons: list[str] = []
    if len(rows) != len(POLICY_SPECS):
        reasons.append("pair does not contain exactly two rows")
    pair_ids = {row.get("pair_id") for row in rows}
    policy_ids = {row.get("policy_id") for row in rows}
    if len(pair_ids) != 1:
        reasons.append("pair IDs differ")
    if policy_ids != set(POLICY_IDS) or len(policy_ids) != len(rows):
        reasons.append("paired policy identities are missing or duplicated")
    for field in (
        "work_tape_sha256",
        "fleet_tape_sha256",
        "execution_sha256",
        "exogenous_seed",
        "n_tasks",
        "n_agvs",
        "traffic",
    ):
        if len({row.get(field) for row in rows}) != 1:
            reasons.append(f"paired field differs: {field}")
    return {
        "pair_id": next(iter(pair_ids)) if len(pair_ids) == 1 else None,
        "valid": not reasons,
        "reasons": reasons,
    }


def validate_row_identities(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    reasons: list[str] = []
    row_ids = [row.get("row_id") for row in rows]
    if len(set(row_ids)) != len(row_ids):
        reasons.append("duplicate row identity")
    pairs: dict[Any, list[Mapping[str, Any]]] = defaultdict(list)
    cell_policy_seeds: set[tuple[Any, Any, Any]] = set()
    for row in rows:
        pair_id = row.get("pair_id")
        pairs[pair_id].append(row)
        key = (row.get("cell_id"), row.get("policy_id"), row.get("stochastic_identity"))
        if key in cell_policy_seeds:
            reasons.append(f"duplicate stochastic identity within cell/policy: {key}")
        cell_policy_seeds.add(key)
    for pair_id, pair_rows in sorted(pairs.items(), key=lambda item: str(item[0])):
        audit = validate_pair_rows(pair_rows)
        reasons.extend(f"{pair_id}: {reason}" for reason in audit["reasons"])
    return reasons


def run_pair(
    n_tasks: int,
    n_agvs: int,
    traffic: str,
    seed: int,
    *,
    max_steps: int = FULL_MAX_STEPS,
    execution_telemetry: bool = False,
) -> dict[str, Any]:
    """Build one tape, then run both frozen policies on fresh materializations."""
    try:
        tape = build_work_tape(n_tasks, n_agvs, traffic, seed)
    except Exception as exc:
        # Generation failures are fatal design errors, not fabricated simulator rows.
        raise ValueError(f"cannot build paired work tape: {exc}") from exc
    rows = [
        run_case(tape, policy_id, max_steps=max_steps, execution_telemetry=execution_telemetry)
        for policy_id in POLICY_IDS
    ]
    return {**validate_pair_rows(rows), "rows": rows}


def verify_source_report(report: Mapping[str, Any], *, require_clean: bool = False) -> list[str]:
    """Recompute all executed-source identities; never trust embedded hashes alone."""
    embedded = report.get("provenance")
    if not isinstance(embedded, Mapping):
        return ["missing Git source provenance"]
    reasons = provenance_rejection_reasons(embedded, require_clean=require_clean)
    current = source_provenance()
    if report.get("source_sha256") != source_manifest():
        reasons.append("raw source SHA-256 manifest does not match the checkout")
    for key in (
        "git_commit", "tracked_dirty", "tracked_dirty_paths", "sources_dirty",
        "source_git_blob_sha1", "committed_git_blob_sha1", "committed_source_sha256",
        "git_blob_clean_filter_differences",
        "raw_checkout_differs_from_committed_blob",
    ):
        if embedded.get(key) != current[key]:
            reasons.append(f"source provenance differs from checkout: {key}")
    for key in ("git_commit", "tracked_dirty", "tracked_dirty_paths"):
        if report.get(key) != current[key]:
            reasons.append(f"top-level source identity differs from checkout: {key}")
    return reasons


def verify_delivery_report(
    report: Mapping[str, Any], *, verify_sources: bool = False, require_clean: bool = False
) -> dict[str, Any]:
    """Reusable D0 report verifier for clocks, KPIs, design and optional sources."""
    reasons: list[str] = []
    telemetry = report.get("execution_telemetry_enabled", False) is True
    if report.get("design") != design_manifest(execution_telemetry=telemetry):
        reasons.append("conditional design manifest differs from the execution mode")
    rows = report.get("rows")
    if not isinstance(rows, list):
        reasons.append("report rows are missing")
        rows = []
    for row in rows:
        row_id = row.get("row_id", "<unknown>") if isinstance(row, dict) else "<malformed>"
        if not isinstance(row, dict):
            reasons.append(f"{row_id}: malformed row")
            continue
        evidence = row.get("task_clock_evidence")
        clock_reasons = validate_task_clock_evidence(
            evidence, require_complete=row.get("status") == "COMPLETE", exact_handling=True,
        )
        reasons.extend(f"{row_id}: {reason}" for reason in clock_reasons)
        events = evidence.get("tasks", []) if isinstance(evidence, dict) else []
        if len(events) != row.get("tasks_total"):
            reasons.append(f"{row_id}: task evidence count differs from tasks_total")
        completed = [event["complete_step"] for event in events if event.get("complete_step") is not None]
        if row.get("makespan_seconds") is not None and completed:
            expected = max(completed) * evidence["dt_seconds"]
            if row["makespan_seconds"] != expected:
                reasons.append(f"{row_id}: makespan differs from actual completion events")
        due = [event for event in events if event.get("due_step") is not None]
        if row.get("punctuality_rate") is not None and due:
            expected = sum(event.get("on_time") is True for event in due) / len(due)
            if row["punctuality_rate"] != expected:
                reasons.append(f"{row_id}: punctuality differs from actual completion events")
    if verify_sources:
        reasons.extend(verify_source_report(report, require_clean=require_clean))
    return {"valid": not reasons, "reasons": reasons}


def run_suite(*, smoke: bool, development_only: bool, full_grid: bool = False,
              execution_telemetry: bool = False) -> dict[str, Any]:
    if type(execution_telemetry) is not bool:
        raise ValueError("execution_telemetry must be a bool")
    if not development_only:
        raise ValueError("D0 execution requires explicit development_only=True")
    if smoke == full_grid:
        raise ValueError("select exactly one of smoke or full_grid")
    # Freeze policy/design/source identities before constructing or running pairs.
    design = design_manifest(execution_telemetry=execution_telemetry)
    provenance = source_provenance()
    if full_grid:
        reasons = provenance_rejection_reasons(provenance, require_clean=True)
        if reasons:
            raise ValueError("full grid rejected: " + "; ".join(reasons))
    sources = source_manifest()
    max_steps = SMOKE_MAX_STEPS if smoke else FULL_MAX_STEPS
    if smoke:
        specifications = [
            (SMOKE_TASKS, SMOKE_FLEET, traffic, DEVELOPMENT_SEEDS[0])
            for traffic in TRAFFIC_LEVELS
        ]
    else:
        specifications = list(
            product(TASK_SCALES, FLEET_SCALES, TRAFFIC_LEVELS, DEVELOPMENT_SEEDS)
        )
    pairs = [
        run_pair(*spec, max_steps=max_steps, execution_telemetry=execution_telemetry)
        for spec in specifications
    ]
    rows = [row for pair in pairs for row in pair["rows"]]
    identity_reasons = validate_row_identities(rows)
    pair_reasons = [reason for pair in pairs for reason in pair["reasons"]]
    invalid = sum(not row["valid"] for row in rows)
    expected_rows = len(specifications) * len(POLICY_SPECS)
    complete = len(rows) == expected_rows and not invalid and not identity_reasons and not pair_reasons
    status = "PASS" if complete else "INCOMPLETE" if invalid and len(rows) == expected_rows else "FAIL"
    report = {
        "schema_version": SCHEMA_VERSION,
        "mode": "smoke" if smoke else "development-full",
        "development_only": True,
        "design": design,
        "source_sha256": sources,
        "provenance": provenance,
        "git_commit": provenance["git_commit"],
        "tracked_dirty": provenance["tracked_dirty"],
        "tracked_dirty_paths": provenance["tracked_dirty_paths"],
        "status": status,
        "expected_rows": expected_rows,
        "row_count": len(rows),
        "invalid_or_incomplete_rows": invalid,
        "identity_reasons": identity_reasons,
        "pair_audits": [
            {"pair_id": pair["pair_id"], "valid": pair["valid"], "reasons": pair["reasons"]}
            for pair in pairs
        ],
        "rows": rows,
        "actuation_enabled": False,
    }
    if execution_telemetry:
        report["execution_telemetry_enabled"] = True
    verification = verify_delivery_report(
        report, verify_sources=full_grid, require_clean=full_grid)
    report["verification"] = verification
    if not verification["valid"]:
        report["status"] = "FAIL"
    return report
