"""Executed-fact delivery KPIs for the RF-MARS runtime.

The four headline values retain the historical meanings of makespan, on-time
rate, assignment utilization and conflict-wait count, with explicit censoring
and unavailable-value reasons.  Nothing in this module is a safety certificate.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from math import ceil, isfinite
from typing import Any

H4_WAGON_DUE_ALLOWANCE_S = 10_800.0
_ACTIVITY_KINDS = frozenset({"empty", "loaded", "return", "wait", "charging", "unknown"})


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _window(start_s: Any, end_s: Any) -> tuple[float, float]:
    start = _number(start_s, "observation_start_s")
    end = _number(end_s, "observation_end_s")
    if start < 0.0 or end <= start:
        raise ValueError("observation window requires 0 <= start_s < end_s")
    return start, end


def _field(row: Any, name: str, default: Any = None) -> Any:
    return row.get(name, default) if isinstance(row, Mapping) else getattr(row, name, default)


def _key(value: Any) -> tuple[str, str]:
    return type(value).__name__, str(value)


def _interval(row: Any, index: int) -> tuple[Any, float, float, str]:
    if isinstance(row, Mapping):
        vehicle = row.get("vehicle_id", row.get("agent_id"))
        start = row.get("start_s")
        end = row.get("end_s")
        kind = row.get("kind", "unknown")
    else:
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) not in {3, 4}:
            raise ValueError(f"interval {index} must be (vehicle, start, end[, kind])")
        vehicle, start, end = row[:3]
        kind = row[3] if len(row) == 4 else "unknown"
    if vehicle is None:
        raise ValueError(f"interval {index} has no vehicle_id")
    begin = _number(start, f"interval {index} start_s")
    finish = _number(end, f"interval {index} end_s")
    if finish < begin:
        raise ValueError(f"interval {index} has invalid chronology")
    if kind not in _ACTIVITY_KINDS:
        raise ValueError(f"interval {index} has unknown activity kind {kind!r}")
    return vehicle, begin, finish, str(kind)


def _merged(
    rows: Sequence[Any] | None,
    start: float,
    effective_end: float,
    fleet_ids: tuple[Any, ...] | None,
) -> tuple[dict[Any, list[list[float]]], dict[Any, list[list[float]]]]:
    """Return clipped seconds and un-clipped episodes (for carry-in identity)."""
    grouped: dict[Any, list[tuple[float, float]]] = defaultdict(list)
    if rows is not None:
        known = set(fleet_ids) if fleet_ids is not None else None
        for index, row in enumerate(rows):
            vehicle, begin, finish, _ = _interval(row, index)
            if known is not None and vehicle not in known:
                raise ValueError(f"interval {index} references an unregistered vehicle {vehicle!r}")
            if finish == begin or finish <= start or begin >= effective_end:
                continue
            grouped[vehicle].append((begin, finish))
    clipped: dict[Any, list[list[float]]] = {}
    originals: dict[Any, list[list[float]]] = {}
    for vehicle, values in grouped.items():
        merged: list[list[float]] = []
        for begin, finish in sorted(values):
            if merged and begin <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], finish)
            else:
                merged.append([begin, finish])
        selected = [row for row in merged if row[1] > start and row[0] < effective_end]
        if selected:
            originals[vehicle] = selected
            clipped[vehicle] = [[max(start, a), min(effective_end, b)] for a, b in selected]
    return clipped, originals


def _total(groups: dict[Any, list[list[float]]]) -> float:
    return sum(b - a for rows in groups.values() for a, b in rows)


def _activity_seconds(
    rows: Sequence[Any] | None,
    start: float,
    end: float,
    fleet_ids: tuple[Any, ...] | None,
    assignment: dict[Any, list[list[float]]],
) -> dict[str, float | None]:
    result: dict[str, float | None] = {kind: 0.0 for kind in sorted(_ACTIVITY_KINDS)}
    result["charging"] = None
    observed_busy = _total(assignment)
    if rows is None:
        result["unknown"] = observed_busy
        return result
    known = set(fleet_ids) if fleet_ids is not None else None
    grouped: dict[Any, list[tuple[float, float, str]]] = defaultdict(list)
    for index, row in enumerate(rows):
        vehicle, begin, finish, kind = _interval(row, index)
        if known is not None and vehicle not in known:
            raise ValueError(f"activity interval {index} references an unregistered vehicle {vehicle!r}")
        begin, finish = max(start, begin), min(end, finish)
        if finish <= begin:
            continue
        if kind == "charging":
            raise ValueError("charging activity requires an explicit adapter; it cannot be inferred from events")
        contained = False
        for assigned_start, assigned_end in assignment.get(vehicle, ()):
            if assigned_end <= begin:
                continue
            contained = assigned_start <= begin and finish <= assigned_end
            break
        if not contained:
            raise ValueError(
                f"activity interval {index} exceeds committed assignments for vehicle {vehicle!r}"
            )
        grouped[vehicle].append((begin, finish, kind))
    for vehicle, values in grouped.items():
        previous_end = -1.0
        previous_kind = None
        labelled = 0.0
        for begin, finish, kind in sorted(values):
            if begin < previous_end and kind != previous_kind:
                raise ValueError(f"overlapping activity labels for vehicle {vehicle!r}")
            duration = finish - begin
            if begin < previous_end:
                # Same-label overlap is one executed activity, not two.
                duration -= min(finish, previous_end) - begin
            result[kind] += duration
            labelled += duration
            previous_end = max(previous_end, finish)
            previous_kind = kind
        busy = sum(b - a for a, b in assignment[vehicle])
        if labelled > busy + 1e-9:
            raise ValueError(f"activity intervals exceed assignments for vehicle {vehicle!r}")
        if labelled < busy:
            result["unknown"] += busy - labelled
    for vehicle, intervals in assignment.items():
        if vehicle not in grouped:
            result["unknown"] += sum(b - a for a, b in intervals)
    return result


def _json_job(job_id: Any, physical_id: Any = None) -> dict[str, Any]:
    if isinstance(job_id, bool) or not isinstance(job_id, (str, int, float)) or isinstance(job_id, float) and not isfinite(job_id):
        raise ValueError("job IDs must be finite JSON scalars")
    if physical_id is not None and not isinstance(physical_id, (str, int)):
        physical_id = str(physical_id)
    return {"job_id": job_id, "physical_job_id": physical_id}


def compute_delivery_kpis(
    *,
    jobs: Sequence[Mapping[str, Any]],
    fleet_size: int,
    observation_start_s: float,
    observation_end_s: float,
    observed_through_s: float | None = None,
    assignment_intervals: Sequence[Any] | None = None,
    activity_intervals: Sequence[Any] | None = None,
    conflict_wait_intervals: Sequence[Any] | None = None,
    telemetry_complete: bool = True,
    conflict_telemetry_complete: bool = True,
    full_production_closed: bool | None = None,
    fleet_ids: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Summarize independent executed-event fixtures without an engine.

    ``None`` interval collections mean unavailable telemetry; empty collections
    mean complete telemetry with no observed intervals.  Wait intervals are
    merged when they overlap or touch, including across resources and jobs.
    """
    start, end = _window(observation_start_s, observation_end_s)
    if type(fleet_size) is not int or fleet_size < 0:
        raise ValueError("fleet_size must be a nonnegative integer")
    through = end if observed_through_s is None else _number(observed_through_s, "observed_through_s")
    if through < start or through > end:
        raise ValueError("observed_through_s must lie inside the observation window")
    if fleet_ids is not None:
        fleet_ids = tuple(fleet_ids)
        if len(fleet_ids) != fleet_size or len(set(fleet_ids)) != fleet_size:
            raise ValueError("fleet_ids must uniquely match fleet_size")
    if type(telemetry_complete) is not bool or type(conflict_telemetry_complete) is not bool:
        raise ValueError("telemetry completeness flags must be bool")
    if full_production_closed is not None and type(full_production_closed) is not bool:
        raise ValueError("full_production_closed must be bool or None")
    complete_observation = through == end

    records: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for index, source in enumerate(jobs):
        if not isinstance(source, Mapping):
            raise ValueError(f"job {index} must be a mapping")
        identity = _json_job(source.get("job_id"), source.get("physical_job_id"))
        job_id = identity["job_id"]
        if job_id in seen:
            raise ValueError(f"duplicate job ID {job_id!r}")
        seen.add(job_id)
        release = _number(source.get("released_s"), f"job {job_id!r} released_s")
        if not start <= release < end:
            continue
        due_value = source.get("due_s")
        due = None if due_value is None else _number(due_value, f"job {job_id!r} due_s")
        delivered_value = source.get("delivered_s")
        delivered = None if delivered_value is None else _number(
            delivered_value, f"job {job_id!r} delivered_s"
        )
        missing = source.get("missing_outcome", False)
        if type(missing) is not bool:
            raise ValueError(f"job {job_id!r} missing_outcome must be bool")
        if missing and delivered is not None:
            raise ValueError(f"job {job_id!r} cannot be both missing and delivered")
        if delivered is not None and delivered < release:
            raise ValueError(f"job {job_id!r} was delivered before release")
        # A completion after the cutoff, or after a partial observation, is not
        # allowed to leak into the as-of report.
        visible_delivery = delivered is not None and delivered <= through
        status = "missing_outcome" if missing else "completed" if visible_delivery else "observed_pending"
        row = {
            **identity,
            "released_s": release,
            "due_s": due,
            "delivered_s": delivered if visible_delivery else None,
            "outcome": status,
            "due_basis": source.get("due_basis", "job_due_s"),
        }
        if visible_delivery and due is not None:
            row["deadline_class"] = "on_time" if delivered <= due else "late"
        elif due is None:
            row["deadline_class"] = "undated"
        elif missing:
            row["deadline_class"] = "missing_outcome"
        elif due < through:
            # A missed deadline is known even when later delivery is censored.
            row["deadline_class"] = "overdue_open"
        elif not complete_observation:
            row["deadline_class"] = "right_censored_open"
        else:
            # At the cutoff this is still open, even if a later engine state
            # already contains its eventual delivery. Exact deadlines remain inclusive.
            row["deadline_class"] = "not_yet_due_open"
        records.append(row)
    records.sort(key=lambda row: _key(row["job_id"]))

    completed = [row for row in records if row["outcome"] == "completed"]
    missing = [row for row in records if row["outcome"] == "missing_outcome"]
    pending = [row for row in records if row["outcome"] == "observed_pending"]
    scope_closed = not pending and not missing
    last_delivery = max((row["delivered_s"] for row in completed), default=None)
    if not records:
        elapsed_reason = "empty release cohort: no job was released in [start_s, end_s)"
    elif scope_closed:
        elapsed_reason = None
    else:
        elapsed_reason = "released-job scope is censored by pending or missing outcomes"
    elapsed = last_delivery - start if scope_closed and last_delivery is not None else None
    if scope_closed and records and last_delivery is None:
        raise RuntimeError("closed nonempty scope has no delivery")

    due_rows = [row for row in records if row["due_s"] is not None]
    missing_due = [row for row in due_rows if row["deadline_class"] == "missing_outcome"]
    censored_due = [row for row in due_rows if row["deadline_class"] == "right_censored_open"]
    unresolved_final = [
        row for row in due_rows
        if row["deadline_class"] in {"missing_outcome", "not_yet_due_open", "right_censored_open"}
    ]
    on_time = sum(row["deadline_class"] == "on_time" for row in due_rows)
    achieved_fraction = on_time / len(due_rows) if due_rows else None
    achieved_reason = None if due_rows else "no due-bearing jobs in the release cohort"
    if not due_rows:
        on_time_rate = None
        on_time_reason = achieved_reason
    elif missing_due:
        on_time_rate = None
        on_time_reason = "one or more due-bearing released jobs have missing outcomes"
    elif censored_due:
        on_time_rate = None
        on_time_reason = "one or more due-bearing released jobs have right-censored outcomes"
    else:
        on_time_rate = achieved_fraction
        on_time_reason = None
    if not due_rows:
        final_rate = None
        final_reason = achieved_reason
    elif unresolved_final:
        final_rate = None
        final_reason = "one or more due-bearing released jobs have unresolved final on-time outcomes"
    else:
        final_rate = achieved_fraction
        final_reason = None
    classes = {
        name: sum(row["deadline_class"] == name for row in records)
        for name in (
            "on_time", "late", "overdue_open", "not_yet_due_open",
            "right_censored_open", "undated", "missing_outcome",
        )
    }

    fleet_seconds = fleet_size * (through - start)
    assignment, _ = _merged(assignment_intervals, start, through, fleet_ids)
    observed_busy = _total(assignment)
    if assignment_intervals is None or not telemetry_complete:
        utilization = None
        utilization_reason = (
            "assignment telemetry was not enabled" if assignment_intervals is None
            else "assignment telemetry does not cover the complete requested observation"
        )
    elif fleet_size == 0:
        utilization = None
        utilization_reason = "whole-fleet utilization is undefined for an empty registered fleet"
    elif fleet_seconds == 0.0:
        utilization = None
        utilization_reason = "no fleet time has been observed inside the requested window"
    else:
        utilization = observed_busy / fleet_seconds
        utilization_reason = None

    activity_seconds = _activity_seconds(activity_intervals, start, through, fleet_ids, assignment)

    conflicts, original_conflicts = _merged(conflict_wait_intervals, start, through, fleet_ids)
    known_conflict_seconds = _total(conflicts)
    if conflict_wait_intervals is None:
        conflict_count = conflict_seconds = None
        conflict_reason = "executed conflict-attributed wait telemetry was not enabled"
    elif not conflict_telemetry_complete:
        conflict_count = conflict_seconds = None
        conflict_reason = "some executed waiting lacks causal conflict attribution; totals are not certified"
    else:
        conflict_seconds = known_conflict_seconds
        conflict_count = sum(len(rows) for rows in original_conflicts.values())
        conflict_reason = None
    carry_in = sum(a < start for rows in original_conflicts.values() for a, _ in rows)
    new_starts = sum(a >= start for rows in original_conflicts.values() for a, _ in rows)
    per_vehicle = []
    for vehicle in sorted(original_conflicts, key=_key):
        rows = original_conflicts[vehicle]
        per_vehicle.append({
            "vehicle_id": vehicle,
            "count": len(rows),
            "carry_in_count": sum(a < start for a, _ in rows),
            "new_start_count": sum(a >= start for a, _ in rows),
            "seconds": sum(b - a for a, b in conflicts[vehicle]),
        })

    if full_production_closed is None:
        production_reason = "released transport closure does not establish closure of all physical demand and processing"
    elif full_production_closed:
        production_reason = "caller supplied explicit full-production closure evidence"
    else:
        production_reason = "caller supplied explicit evidence that full production remains open"
    unavailable = [reason for reason in (utilization_reason, conflict_reason, on_time_reason) if reason]
    report = {
        "schema_version": 1,
        "observation_window": {
            "start_s": start, "end_s": end, "observed_through_s": through,
            "complete": complete_observation,
        },
        "delivery": {
            "release_cohort_rule": "released_s in [start_s, end_s)",
            "completion_rule": "executed delivered_s <= min(end_s, observed_through_s), cutoff inclusive",
            "released_jobs": len(records), "completed_jobs": len(completed),
            "unfinished_jobs": len(pending) + len(missing),
            "observed_pending_jobs": len(pending), "missing_outcome_jobs": len(missing),
            "right_censored_jobs": classes["right_censored_open"],
            "empty_release_cohort": not records,
            "released_job_scope_closed": scope_closed,
            "elapsed_to_last_delivery_s": elapsed, "elapsed_reason": elapsed_reason,
            "last_delivery_s": last_delivery,
            "last_delivery_reason": None if last_delivery is not None else "no completion observed through cutoff",
            "jobs": records,
        },
        "full_production_closure": {"closed": full_production_closed, "reason": production_reason},
        "on_time": {
            "rate": on_time_rate, "reason": on_time_reason,
            "rate_definition": (
                "observed achieved on-time fraction over all released due-bearing jobs; "
                "null when outcomes are missing or right-censored, not an eventual rate"
            ),
            "achieved_fraction": achieved_fraction,
            "achieved_fraction_reason": achieved_reason,
            "achieved_fraction_definition": (
                "on-time observed deliveries / all released due-bearing jobs, including open jobs"
            ),
            "final_rate": final_rate, "final_rate_reason": final_reason,
            "due_bearing_denominator": len(due_rows), "on_time": on_time,
            **{name: classes[name] for name in (
                "late", "overdue_open", "not_yet_due_open", "right_censored_open",
                "undated", "missing_outcome",
            )},
            "deadline_comparison": "delivered_s <= due_s (exact deadline is on time)",
            "h4_job_due_proxy": {
                "allowance_s": H4_WAGON_DUE_ALLOWANCE_S,
                "definition": "wagon_release_s + 10800; wagon-level proxy, not an independent transport-task SLA",
            },
            "independent_task_sla": {
                "available": False, "rate": None,
                "reason": "no independent executed task-SLA signal is supplied by the H4 lifecycle",
            },
        },
        "assignment_utilization": {
            "ratio": utilization, "reason": utilization_reason,
            "telemetry_complete": assignment_intervals is not None and telemetry_complete,
            "registered_fleet_size": fleet_size,
            "fleet_seconds_denominator": fleet_seconds,
            "assignment_busy_seconds": observed_busy if utilization is not None else None,
            "observed_assignment_busy_seconds": observed_busy,
            "definition": "clipped union of committed assignment through return/release; not moving time",
            "activity_split_seconds": activity_seconds,
            "charging_reason": "charging is not inferred from clipped charge levels or parking resources",
        },
        "conflict_waits": {
            "count": conflict_count, "seconds": conflict_seconds, "reason": conflict_reason,
            "telemetry_complete": conflict_wait_intervals is not None and conflict_telemetry_complete,
            "observed_attributed_seconds": known_conflict_seconds,
            "carry_in_count": carry_in if conflict_count is not None else None,
            "new_start_count": new_starts if conflict_count is not None else None,
            "observed_carry_in_count": carry_in, "observed_new_start_count": new_starts,
            "per_vehicle": per_vehicle,
            "merge_rule": "per vehicle, merge positive-duration conflict waits that overlap or touch, including across resources; resumed movement separates episodes",
        },
        "unknown_telemetry": unavailable,
        "limitations": [
            "released-job scope closure is not full production closure",
            "assignment busy is not movement and charging is not inferred from clipped charge levels",
            "this report is not a safety certification",
        ],
    }
    report.update({
        "makespan_seconds": elapsed, "makespan_reason": elapsed_reason,
        "on_time_rate": on_time_rate, "on_time_rate_reason": on_time_reason,
        "achieved_on_time_fraction": achieved_fraction,
        "on_time_final_rate": final_rate, "on_time_final_rate_reason": final_reason,
        "agv_utilization": utilization, "agv_utilization_reason": utilization_reason,
        "conflict_wait_count": conflict_count, "conflict_wait_seconds": conflict_seconds,
        "conflict_wait_reason": conflict_reason,
    })
    return report


class _DeliveryTelemetry:
    """Private engine-side collector; constructed only by the explicit opt-in."""

    def __init__(self, engine: Any, start: float, end: float) -> None:
        self.start = start
        self.end = end
        self.enabled_at = float(engine.now)
        self.fleet_ids = tuple(agent.id for agent in engine.agents)
        self.activities: list[tuple[Any, float, float, str]] = []
        self.conflicts: list[tuple[Any, float, float]] = []
        self.open_waits: dict[Any, dict[str, Any]] = {}
        self.plans: dict[int, tuple[Any, dict[str, Any]]] = {}
        self.unknown_wait = False

    def checkpoint(self) -> tuple[Any, ...]:
        return (
            list(self.activities), list(self.conflicts),
            {key: dict(value) for key, value in self.open_waits.items()},
            dict(self.plans), self.unknown_wait,
        )

    def restore(self, saved: tuple[Any, ...]) -> None:
        self.activities, self.conflicts, self.open_waits, self.plans, self.unknown_wait = saved

    def remember_plan(self, proposal: Any, ready_s: float, rows: Sequence[Any] | None) -> None:
        metadata = {
            "ready_s": ready_s,
            "integer_ready_s": float(ceil(ready_s)),
            "rows": None if rows is None else tuple(rows),
        }
        self.plans[id(proposal)] = (proposal, metadata)

    def assignment(self, agent: Any, selected: Any, now_s: float) -> None:
        # Replacement/preemption ends the old executed wait at this instant.
        self.close_wait(agent.id, now_s)
        if selected.depart_s <= now_s:
            return
        _, metadata = self.plans.pop(id(selected), (None, None))
        if metadata is None:
            self.open_waits[agent.id] = {"start_s": now_s, "rows": None, "integer_ready_s": float(ceil(now_s))}
        else:
            self.open_waits[agent.id] = {"start_s": now_s, **metadata}

    def departure(self, agent_id: Any, now_s: float) -> None:
        self.close_wait(agent_id, now_s)

    def close_wait(self, agent_id: Any, now_s: float) -> None:
        active = self.open_waits.pop(agent_id, None)
        if active is None:
            return
        if active["rows"] is None and now_s > active["start_s"]:
            self.unknown_wait = True
            return
        for offset_start, offset_end, _resource, cause in active["rows"] or ():
            if cause != "reservation":
                continue
            begin = active["integer_ready_s"] + offset_start
            finish = min(now_s, active["integer_ready_s"] + offset_end)
            if finish > begin:
                self.conflicts.append((agent_id, begin, finish))

    @staticmethod
    def _kind(agent: Any) -> str:
        job = agent.job
        if agent.index < 0:
            return "wait"
        if agent.steps and agent.steps[agent.index].milestone == "reserved_wait":
            return "wait"
        if agent.resource.startswith("lane:"):
            if job.delivered_s is not None:
                return "return"
            return "loaded" if job.picked_s is not None else "empty"
        if job.delivered_s is not None:
            return "return"
        return "unknown"

    def observe_clock(self, engine: Any, start_s: float, end_s: float) -> None:
        begin, finish = max(self.start, start_s), min(self.end, end_s)
        if finish <= begin:
            return
        for agent in engine.agents:
            if agent.id in engine.idle:
                continue
            kind = self._kind(agent)
            self.activities.append((agent.id, begin, finish, kind))
            if kind == "wait" and agent.id not in self.open_waits:
                # Intermediate reserved waits have no causal signal in the
                # existing Step tuple; never silently call them conflicts.
                self.unknown_wait = True


def _validate_mapping(physical_job_mapping: Any) -> None:
    if not isinstance(physical_job_mapping, Mapping):
        raise ValueError("physical_job_mapping must be a mapping")


def enable_delivery_kpis(
    engine: Any,
    physical_job_mapping: Mapping[Any, Any],
    observation_start_s: float,
    observation_end_s: float,
) -> None:
    """Enable telemetry before execution; no engine policy or event-log changes.

    Integration call::

        enable_delivery_kpis(engine, physical_jobs, 0.0, 86400.0)

    The same mapping and window must be passed to :func:`finalize_delivery_kpis`.
    """
    _validate_mapping(physical_job_mapping)
    start, end = _window(observation_start_s, observation_end_s)
    if getattr(engine, "_delivery_kpi_recorder", None) is not None:
        raise ValueError("delivery KPI telemetry is already enabled on this engine")
    engine._delivery_kpi_recorder = _DeliveryTelemetry(engine, start, end)


def _engine_jobs(engine: Any, physical_job_mapping: Mapping[Any, Any], start: float, end: float) -> list[dict[str, Any]]:
    engine_jobs = {job.id: job for job in engine.jobs}
    rows = []
    for job_id in sorted(physical_job_mapping, key=_key):
        metadata = physical_job_mapping[job_id]
        job = engine_jobs.get(job_id)
        release_value = _field(job, "released_s") if job is not None else _field(metadata, "released_s")
        if release_value is None:
            raise ValueError(f"mapped job {job_id!r} has no released_s; cohort membership is unknown")
        release_value = _number(release_value, f"mapped job {job_id!r} released_s")
        if not start <= release_value < end:
            continue
        wagon_release = _field(metadata, "wagon_release_s")
        wagon_id = _field(job, "wagon") if job is not None else None
        if wagon_release is None and wagon_id is not None and wagon_id in engine.wagons:
            wagon_release = engine.wagons[wagon_id].spec.release_s
        due = _field(job, "due_s") if job is not None else _field(metadata, "due_s")
        due_basis = "job_due_s"
        if wagon_release is not None:
            wagon_release = _number(wagon_release, f"mapped job {job_id!r} wagon_release_s")
        if wagon_release is not None and due is not None and float(due) == wagon_release + H4_WAGON_DUE_ALLOWANCE_S:
            due_basis = "h4_wagon_release_plus_10800_proxy"
        rows.append({
            "job_id": job_id,
            "physical_job_id": _field(metadata, "leg_key", _field(metadata, "physical_job_id")),
            "released_s": release_value,
            "due_s": due,
            "delivered_s": _field(job, "delivered_s") if job is not None else None,
            "missing_outcome": job is None,
            "due_basis": due_basis,
        })
    return rows


def finalize_delivery_kpis(
    engine: Any,
    physical_job_mapping: Mapping[Any, Any],
    observation_start_s: float,
    observation_end_s: float,
    *,
    full_production_closed: bool | None = None,
) -> dict[str, Any]:
    """Finalize a JSON-safe as-of report using the enable-call mapping/window.

    Integration call::

        report = finalize_delivery_kpis(engine, physical_jobs, 0.0, 86400.0)
    """
    _validate_mapping(physical_job_mapping)
    start, end = _window(observation_start_s, observation_end_s)
    if full_production_closed is not None and type(full_production_closed) is not bool:
        raise ValueError("full_production_closed must be bool or None")
    recorder = getattr(engine, "_delivery_kpi_recorder", None)
    through = min(end, float(engine.now))
    if through < start:
        raise ValueError("engine has not reached observation_start_s")
    if recorder is None:
        activities = conflicts = None
        complete = conflict_complete = False
        fleet_ids = tuple(agent.id for agent in engine.agents)
    else:
        if recorder.start != start or recorder.end != end:
            raise ValueError("finalize window differs from the enable_delivery_kpis window")
        if getattr(recorder, "finalized", False):
            raise ValueError("delivery KPI telemetry was already finalized")
        recorder.finalized = True
        for agent_id in tuple(recorder.open_waits):
            recorder.close_wait(agent_id, through)
        activities = list(recorder.activities)
        conflicts = list(recorder.conflicts)
        complete = recorder.enabled_at <= start
        conflict_complete = complete and not recorder.unknown_wait
        fleet_ids = recorder.fleet_ids
    return compute_delivery_kpis(
        jobs=_engine_jobs(engine, physical_job_mapping, start, end),
        fleet_size=len(engine.agents), fleet_ids=fleet_ids,
        observation_start_s=start, observation_end_s=end, observed_through_s=through,
        assignment_intervals=activities, activity_intervals=activities,
        conflict_wait_intervals=conflicts,
        telemetry_complete=complete, conflict_telemetry_complete=conflict_complete,
        full_production_closed=full_production_closed,
    )


__all__ = [
    "H4_WAGON_DUE_ALLOWANCE_S",
    "compute_delivery_kpis",
    "enable_delivery_kpis",
    "finalize_delivery_kpis",
]
