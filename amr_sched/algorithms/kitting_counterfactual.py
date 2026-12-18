"""Tiny deterministic hand model for Stage-I kitting counterfactual controls.

Minutes here are deliberately separate from the seconds on the real RF-MARS map.
The enumerator covers only the authored permutations; it is not a global scheduler
or a source of policy rankings.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import permutations
from math import isfinite
from typing import Any

HEURISTICS = ("fastest", "edd", "slack", "last_missing")


class HandModelError(ValueError):
    """An authored model, schedule, or intervention is invalid."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise HandModelError(message)


def _number(value: Any, label: str, *, positive: bool = False) -> float:
    _require(
        not isinstance(value, bool) and isinstance(value, (int, float))
        and isfinite(float(value)),
        f"{label} must be finite",
    )
    result = float(value)
    _require(result > 0 if positive else result >= 0, f"{label} has an invalid sign")
    return result


@dataclass(frozen=True, slots=True)
class Job:
    job_id: str
    trip_minutes: float
    due_minutes: float
    sibling_ready_minutes: float = 0.0
    release_minutes: float = 0.0
    origin: str = "H"
    destination: str = "H"

    def __post_init__(self) -> None:
        _require(bool(self.job_id), "Job identity is empty")
        _number(self.trip_minutes, f"{self.job_id} trip", positive=True)
        for label in ("due_minutes", "sibling_ready_minutes", "release_minutes"):
            _number(getattr(self, label), f"{self.job_id} {label}")
        _require(bool(self.origin) and bool(self.destination), "Job locations are empty")


@dataclass(frozen=True, slots=True)
class Vehicle:
    vehicle_id: str
    location: str = "H"
    available_minutes: float = 0.0

    def __post_init__(self) -> None:
        _require(bool(self.vehicle_id) and bool(self.location), "Vehicle identity/location is empty")
        _number(self.available_minutes, f"{self.vehicle_id} availability")


@dataclass(frozen=True, slots=True)
class Road:
    left: str
    right: str
    minutes: float

    def __post_init__(self) -> None:
        _require(bool(self.left) and bool(self.right) and self.left != self.right,
                 "A road needs two distinct locations")
        _number(self.minutes, "Road minutes", positive=True)


@dataclass(frozen=True, slots=True)
class HandModel:
    jobs: tuple[Job, ...]
    vehicles: tuple[Vehicle, ...] = (Vehicle("V0"),)
    continuation: tuple[Job, ...] = ()
    roads: tuple[Road, ...] = ()
    now_minutes: float = 0.0

    def __post_init__(self) -> None:
        _require(bool(self.jobs) and bool(self.vehicles), "Jobs and vehicles are required")
        for label, rows in (("job", (*self.jobs, *self.continuation)), ("vehicle", self.vehicles)):
            identities = [row.job_id if label == "job" else row.vehicle_id for row in rows]
            _require(len(identities) == len(set(identities)), f"Duplicate {label} identity")
        _number(self.now_minutes, "Model time")
        undirected = [frozenset((road.left, road.right)) for road in self.roads]
        _require(len(undirected) == len(set(undirected)), "Duplicate road")
        for vehicle in self.vehicles:
            _require(vehicle.available_minutes >= self.now_minutes,
                     "Vehicle availability precedes model time")

    def distance(self, left: str, right: str) -> float:
        if left == right:
            return 0.0
        for road in self.roads:
            if {road.left, road.right} == {left, right}:
                return float(road.minutes)
        raise HandModelError(f"No authored road between {left!r} and {right!r}")


def _step(model: HandModel, vehicle: Vehicle, location: str, available: float, job: Job) -> tuple[dict[str, Any], float, str]:
    approach = model.distance(location, job.origin)
    ready_start = max(available, float(job.release_minutes), model.now_minutes)
    pickup = ready_start + approach
    completion = pickup + float(job.trip_minutes)
    join = max(completion, float(job.sibling_ready_minutes))
    row = {
        "vehicle_id": vehicle.vehicle_id,
        "job_id": job.job_id,
        "from_location": location,
        "origin": job.origin,
        "destination": job.destination,
        "release_minutes": float(job.release_minutes),
        "vehicle_available_minutes": available,
        "ready_start_minutes": ready_start,
        "approach_minutes": approach,
        "pickup_minutes": pickup,
        "completion_minutes": completion,
        "sibling_ready_minutes": float(job.sibling_ready_minutes),
        "join_minutes": join,
        "due_minutes": float(job.due_minutes),
        "tardiness_minutes": max(0.0, join - float(job.due_minutes)),
        "last_missing_at_ready_start": float(job.sibling_ready_minutes) <= ready_start,
    }
    return row, completion, job.destination


def evaluate_schedule(
    model: HandModel,
    assignments: Mapping[str, Sequence[str]],
    continuation: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Evaluate explicit per-vehicle sequences, including released future work.

    Empty travel before a job's release is not prepositioned: its approach starts
    no earlier than both vehicle availability and that release.
    """
    vehicles = {row.vehicle_id: row for row in model.vehicles}
    jobs = {row.job_id: row for row in (*model.jobs, *model.continuation)}
    current_ids = {row.job_id for row in model.jobs}
    continuation_ids = {row.job_id for row in model.continuation}
    _require(set(assignments) == set(vehicles), "Assignment vehicles differ from the model")
    if continuation is None:
        _require(len(vehicles) == 1 or not model.continuation,
                 "Multi-vehicle continuation must be explicit")
        only = next(iter(vehicles))
        continuation = {
            key: (tuple(row.job_id for row in model.continuation) if key == only else ())
            for key in vehicles
        }
    _require(set(continuation) == set(vehicles), "Continuation vehicles differ from the model")
    used_current = [job_id for rows in assignments.values() for job_id in rows]
    used_future = [job_id for rows in continuation.values() for job_id in rows]
    _require(len(used_current) == len(set(used_current)) and set(used_current) == current_ids,
             "Current jobs must each occur exactly once")
    _require(len(used_future) == len(set(used_future)) and set(used_future) == continuation_ids,
             "Continuation jobs must each occur exactly once")
    vehicle_rows = []
    all_steps = []
    for vehicle_id in sorted(vehicles):
        vehicle = vehicles[vehicle_id]
        location = vehicle.location
        available = float(vehicle.available_minutes)
        steps = []
        order = (*assignments[vehicle_id], *continuation[vehicle_id])
        for job_id in order:
            _require(job_id in jobs, f"Unknown job {job_id!r}")
            row, available, location = _step(model, vehicle, location, available, jobs[job_id])
            steps.append(row)
        vehicle_rows.append({
            "vehicle_id": vehicle_id,
            "order": list(order),
            "available_minutes": available,
            "location": location,
            "steps": steps,
        })
        all_steps.extend(steps)
    return {
        "time_unit": "minutes",
        "assignments": {key: list(value) for key, value in sorted(assignments.items())},
        "continuation": {key: list(value) for key, value in sorted(continuation.items())},
        "vehicles": vehicle_rows,
        "steps": all_steps,
        "total_tardiness_minutes": sum(row["tardiness_minutes"] for row in all_steps),
        "end_locations": {row["vehicle_id"]: row["location"] for row in vehicle_rows},
    }


def heuristic_order(model: HandModel, name: str, vehicle_id: str = "V0") -> tuple[str, ...]:
    """Construct one current-job order; continuation remains fixed and unreleased now."""
    _require(name in HEURISTICS, f"Unknown heuristic {name!r}")
    vehicle = next((row for row in model.vehicles if row.vehicle_id == vehicle_id), None)
    _require(vehicle is not None, f"Unknown vehicle {vehicle_id!r}")
    jobs = {row.job_id: row for row in model.jobs}
    remaining = set(jobs)
    location = vehicle.location
    available = float(vehicle.available_minutes)
    order = []
    while remaining:
        eligible = [jobs[job_id] for job_id in remaining if jobs[job_id].release_minutes <= available]
        if not eligible:
            available = min(jobs[job_id].release_minutes for job_id in remaining)
            eligible = [jobs[job_id] for job_id in remaining if jobs[job_id].release_minutes <= available]

        def key(job: Job) -> tuple[Any, ...]:
            approach = model.distance(location, job.origin)
            start = max(available, float(job.release_minutes), model.now_minutes)
            completion = start + approach + float(job.trip_minutes)
            if name == "fastest":
                return (approach + float(job.trip_minutes), job.due_minutes, job.job_id)
            if name == "edd":
                return (job.due_minutes, job.job_id)
            if name == "slack":
                slack = float(job.due_minutes) - max(completion, float(job.sibling_ready_minutes))
                return (slack, job.due_minutes, job.job_id)
            last_missing = float(job.sibling_ready_minutes) <= start
            return (not last_missing, job.due_minutes, job.job_id)

        chosen = min(eligible, key=key)
        _, available, location = _step(model, vehicle, location, available, chosen)
        order.append(chosen.job_id)
        remaining.remove(chosen.job_id)
    return tuple(order)


def enumerate_tiny(model: HandModel, vehicle_id: str = "V0") -> dict[str, Any]:
    """Enumerate at most 24 current permutations on one vehicle."""
    _require(len(model.jobs) <= 4 and len(model.continuation) <= 2,
             "Tiny enumeration is bounded to four current and two continuation jobs")
    _require(any(row.vehicle_id == vehicle_id for row in model.vehicles), "Unknown enumeration vehicle")
    schedules = []
    for order in permutations(row.job_id for row in model.jobs):
        result = evaluate_schedule(model, {vehicle_id: order})
        schedules.append({
            "order": list(order),
            "total_tardiness_minutes": result["total_tardiness_minutes"],
            "schedule": result,
        })
    best = min(row["total_tardiness_minutes"] for row in schedules)
    return {
        "scope": "all permutations of this authored tiny one-vehicle case only",
        "evaluated_schedule_count": len(schedules),
        "enumerated_min_total_tardiness_minutes": best,
        "enumerated_min_orders": [row["order"] for row in schedules
                                  if row["total_tardiness_minutes"] == best],
        "schedules": schedules,
    }


def classify_intervention(before: Sequence[str], after: Sequence[str]) -> dict[str, Any]:
    """Keep deferral, equal-count replacement, and reordering controls distinct."""
    left, right = tuple(before), tuple(after)
    _require(len(left) == len(set(left)) and len(right) == len(set(right)),
             "Intervention actions must be unique")
    _require(bool(left) and bool(right), "Empty interventions are outside this taxonomy")
    if left == right:
        return {"kind": "equivalent_same_action", "before": list(left), "after": list(right)}
    if len(left) == len(right) and set(left) == set(right):
        changed = [index for index, (a, b) in enumerate(zip(left, right, strict=True)) if a != b]
        _require(len(changed) == 2 and left[changed[0]] == right[changed[1]]
                 and left[changed[1]] == right[changed[0]],
                 "Equal-job interventions must be one explicit swap")
        return {"kind": "swap", "positions": changed, "before": list(left), "after": list(right)}
    if len(right) == len(left) - 1:
        omitted = [job_id for job_id in left if job_id not in right]
        retained = [job_id for job_id in left if job_id in right]
        _require(len(omitted) == 1 and retained == list(right) and set(right) < set(left),
                 "Deferral-only must omit one job without replacing or reordering others")
        return {"kind": "deferral_only", "deferred_job_id": omitted[0],
                "before": list(left), "after": list(right)}
    if len(left) == len(right):
        changed = [index for index, (a, b) in enumerate(zip(left, right, strict=True)) if a != b]
        _require(len(changed) == 1 and len(set(left) - set(right)) == 1
                 and len(set(right) - set(left)) == 1,
                 "Equal-count replacement must change one position and one identity")
        index = changed[0]
        return {"kind": "equal_count_replacement", "position": index,
                "removed_job_id": left[index], "added_job_id": right[index],
                "before": list(left), "after": list(right)}
    raise HandModelError("Intervention is neither deferral-only, replacement, swap, nor equivalent")
