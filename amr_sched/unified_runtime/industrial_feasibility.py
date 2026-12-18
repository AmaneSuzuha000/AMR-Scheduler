"""Stage I1 independent feasibility and executed-fact business views.

The release oracle relaxes sequencing and transport: its bounds are necessary,
not evidence that a physical schedule or field target is feasible.  All process
work pauses during calendar closures.  Release windows are half open and the
three-hour deadline is inclusive.  Public results contain JSON primitives only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from math import ceil, floor, isfinite
from numbers import Real
from typing import Any

from .physical_bom import (
    BatchingContract,
    ExpectedDemandLedger,
    ExpectedLegSpec,
    expected_legs_for_wagon,
    generate_wagon_bom_9part,
)
from .shift_takt import DAY_S, ShiftCalendar

SCHEMA_VERSION = "stage-i1-industrial-feasibility/1"
TURNAROUND_LIMIT_S = 10_800.0
STAGE_KEYS = (
    "disassembly",
    "bogie_disassemble",
    "bogie_core",
    "bogie_reassemble",
    "wheelset",
    "coupler",
    "brake_valve",
    "assembly",
)
_WAGON_MULTIPLIERS = {
    "disassembly": 1,
    "bogie_disassemble": 2,
    "bogie_core": 2,
    "bogie_reassemble": 2,
    "wheelset": 4,
    "coupler": 2,
    "brake_valve": 1,
    "assembly": 1,
}
# This is an operation template, not an ordering of user dictionaries.  Two
# bogies and their child wheelsets are represented by multipliers for energy;
# the core and wheelset branches remain concurrent for the critical path.
_PREDECESSORS = {
    "disassembly": (),
    "bogie_disassemble": ("disassembly",),
    "bogie_core": ("bogie_disassemble",),
    "wheelset": ("bogie_disassemble",),
    "coupler": ("disassembly",),
    "brake_valve": ("disassembly",),
    "bogie_reassemble": ("bogie_core", "wheelset"),
    "assembly": ("bogie_reassemble", "coupler", "brake_valve"),
}
_TOPOLOGICAL_KEYS = (
    "disassembly",
    "bogie_disassemble",
    "coupler",
    "brake_valve",
    "bogie_core",
    "wheelset",
    "bogie_reassemble",
    "assembly",
)
_CHILDREN = {
    stage: tuple(child for child in _TOPOLOGICAL_KEYS if stage in _PREDECESSORS[child])
    for stage in _TOPOLOGICAL_KEYS
}
_TOLERANCE = 1e-7


def _number(value: Any, name: str, *, nonnegative: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite real number")
    result = float(value)
    if not isfinite(result) or nonnegative and result < 0.0:
        qualifier = "nonnegative " if nonnegative else ""
        raise ValueError(f"{name} must be a finite {qualifier}real number")
    return result


def _open_overlap(calendar: ShiftCalendar, start: float, end: float) -> float:
    """Independent open-second overlap for [start, end), across any days."""
    if start >= end:
        return 0.0
    first = floor((start - calendar.epoch_s) / DAY_S)
    last = floor((end - calendar.epoch_s) / DAY_S)
    daily = float(sum(right - left for left, right in calendar.intervals))

    def day_overlap(day: int, left: float, right: float) -> float:
        base = calendar.epoch_s + day * DAY_S
        return sum(
            max(0.0, min(right, base + b) - max(left, base + a))
            for a, b in calendar.intervals
        )

    if first == last:
        return float(day_overlap(first, start, end))
    total = day_overlap(first, start, calendar.epoch_s + (first + 1) * DAY_S)
    total += (last - first - 1) * daily
    total += day_overlap(last, calendar.epoch_s + last * DAY_S, end)
    return float(total)


def _add_open_work(calendar: ShiftCalendar, ready: float, work: float) -> float:
    """Independent forward clock; exact work may finish at a closing edge."""
    if work == 0.0:
        return ready
    daily = float(sum(right - left for left, right in calendar.intervals))
    cursor = ready
    day = floor((cursor - calendar.epoch_s) / DAY_S)
    remaining = work
    while True:
        base = calendar.epoch_s + day * DAY_S
        for left, right in calendar.intervals:
            start = max(cursor, base + left)
            finish = base + right
            if start >= finish:
                continue
            available = finish - start
            if remaining <= available:
                return float(start + remaining)
            remaining -= available
            cursor = finish
        # Skip only whole days that cannot contain the finishing operation.
        skipped = max(0, ceil(remaining / daily) - 1)
        remaining -= skipped * daily
        day += skipped + 1
        cursor = calendar.epoch_s + day * DAY_S


def _latest_open_start(calendar: ShiftCalendar, finish: float, work: float) -> float:
    if work == 0.0:
        return finish
    daily = float(sum(right - left for left, right in calendar.intervals))
    cursor = finish
    day = floor((cursor - calendar.epoch_s) / DAY_S)
    remaining = work
    while True:
        base = calendar.epoch_s + day * DAY_S
        for left, right in reversed(calendar.intervals):
            start = base + left
            end = min(cursor, base + right)
            if end <= start:
                continue
            available = end - start
            if remaining <= available:
                return float(end - remaining)
            remaining -= available
            cursor = start
        skipped = max(0, ceil(remaining / daily) - 1)
        remaining -= skipped * daily
        day -= skipped + 1
        cursor = calendar.epoch_s + (day + 1) * DAY_S


def _operation_windows(
    times: Mapping[str, float], calendar: ShiftCalendar, release: float, deadline: float
) -> dict[str, tuple[float, float, float, float]]:
    """Return earliest-start/finish and latest-start/finish by stage key."""
    earliest_start: dict[str, float] = {}
    earliest_finish: dict[str, float] = {}
    for stage in _TOPOLOGICAL_KEYS:
        start = max(
            [release, *(earliest_finish[parent] for parent in _PREDECESSORS[stage])]
        )
        earliest_start[stage] = start
        earliest_finish[stage] = _add_open_work(calendar, start, times[stage])
    latest_start: dict[str, float] = {}
    latest_finish: dict[str, float] = {}
    for stage in reversed(_TOPOLOGICAL_KEYS):
        finish = min(
            [deadline, *(latest_start[child] for child in _CHILDREN[stage])]
        )
        latest_finish[stage] = finish
        latest_start[stage] = _latest_open_start(calendar, finish, times[stage])
    return {
        stage: (
            earliest_start[stage], earliest_finish[stage],
            latest_start[stage], latest_finish[stage],
        )
        for stage in STAGE_KEYS
    }


def _releases(releases_s: Mapping[str, Real] | Sequence[Real]) -> list[tuple[str, float]]:
    if isinstance(releases_s, Mapping):
        source = list(releases_s.items())
    elif isinstance(releases_s, Sequence) and not isinstance(releases_s, (str, bytes)):
        source = list(enumerate(releases_s))
    else:
        raise ValueError("releases_s must be a mapping of IDs to seconds or a sequence")
    result = []
    seen = set()
    for release_id, value in source:
        key = str(release_id)
        if key in seen:
            raise ValueError(f"duplicate release ID {key!r}")
        seen.add(key)
        result.append((key, _number(value, f"release {key!r}")))
    result.sort(key=lambda row: (row[1], row[0]))
    return result


def _pool_declaration(
    times: Mapping[str, Real], pool_by_stage: Mapping[str, str] | None
) -> tuple[dict[str, float], dict[str, tuple[str, ...]], dict[str, str]]:
    if not isinstance(times, Mapping) or set(times) != set(STAGE_KEYS):
        raise ValueError(f"per_piece_times_s must define exactly {STAGE_KEYS!r}")
    normalized = {
        stage: _number(times[stage], f"per_piece_times_s[{stage!r}]")
        for stage in STAGE_KEYS
    }
    if pool_by_stage is None:
        pools = {stage: stage for stage in STAGE_KEYS}
    else:
        if not isinstance(pool_by_stage, Mapping) or set(pool_by_stage) != set(STAGE_KEYS):
            raise ValueError("pool_by_stage must map every stage key to a pool")
        pools = dict(pool_by_stage)
    for stage, pool in pools.items():
        if not isinstance(pool, str) or not pool:
            raise ValueError(f"pool for {stage!r} must be a nonempty string")
    members = {
        pool: tuple(stage for stage in STAGE_KEYS if pools[stage] == pool)
        for pool in sorted(set(pools.values()))
    }
    return normalized, members, pools


def _energetic_upper(
    rows: list[dict[str, Any]], members: tuple[str, ...],
    times: Mapping[str, float], capacity: int, calendar: ShiftCalendar,
) -> int:
    if not rows:
        return 0
    if capacity == 0:
        positive = any(
            times[stage] > 0.0
            for row in rows for stage in members
        )
        return len(rows) if not positive else 0
    edges = sorted({
        edge
        for row in rows
        for stage in members
        for edge in (row["windows"][stage][0], row["windows"][stage][3])
    })
    best = len(rows)
    for index, left in enumerate(edges[:-1]):
        for right in edges[index + 1:]:
            available = capacity * _open_overlap(calendar, left, right)
            energies = []
            for row in rows:
                energy = 0.0
                for stage in members:
                    earliest, _, _, latest = row["windows"][stage]
                    outside = (
                        _open_overlap(calendar, earliest, left)
                        + _open_overlap(calendar, right, latest)
                    )
                    energy += max(0.0, times[stage] - outside) * _WAGON_MULTIPLIERS[stage]
                energies.append((energy, row["release_id"]))
            selected = 0
            used = 0.0
            for energy, _ in sorted(energies):
                if used + energy > available + _TOLERANCE:
                    break
                used += energy
                selected += 1
            best = min(best, selected)
            if best == 0:
                return 0
    return int(best)


def release_feasibility_oracle(
    per_piece_times_s: Mapping[str, Real],
    releases_s: Mapping[str, Real] | Sequence[Real],
    *,
    calendar: ShiftCalendar,
    pool_by_stage: Mapping[str, str] | None = None,
    pool_capacities: Mapping[str, int] | None = None,
    target_wagons: int | None = None,
    turnaround_limit_s: Real = TURNAROUND_LIMIT_S,
) -> dict[str, Any]:
    """Return independent critical-path, energetic and bay lower bounds.

    ``pool_by_stage`` uses stage keys, never mapping insertion order.  Reusing a
    pool name deliberately shares its capacity.  ``pool_capacities=None`` means
    unlimited pools; supplied capacities must cover exactly the declared pools.
    The bay lower bound sizes the full ``target_wagons`` work content over one
    calendar day, independently of whether every release can meet its deadline.
    """
    if not isinstance(calendar, ShiftCalendar):
        raise ValueError("calendar must be a ShiftCalendar")
    times, pools, pool_by_stage = _pool_declaration(per_piece_times_s, pool_by_stage)
    releases = _releases(releases_s)
    allowance = _number(turnaround_limit_s, "turnaround_limit_s")
    if allowance <= 0.0:
        raise ValueError("turnaround_limit_s must be positive")
    target = len(releases) if target_wagons is None else target_wagons
    if type(target) is not int or target < 0:
        raise ValueError("target_wagons must be a nonnegative integer")
    if pool_capacities is not None:
        if not isinstance(pool_capacities, Mapping) or set(pool_capacities) != set(pools):
            raise ValueError("pool_capacities must cover exactly the declared pools")
        if any(type(value) is not int or value < 0 for value in pool_capacities.values()):
            raise ValueError("pool capacities must be nonnegative integers")

    critical_path_s = float(
        times["disassembly"]
        + max(
            times["bogie_disassemble"]
            + max(times["bogie_core"], times["wheelset"])
            + times["bogie_reassemble"],
            times["coupler"],
            times["brake_valve"],
        )
        + times["assembly"]
    )
    work_by_stage = {
        stage: float(times[stage] * _WAGON_MULTIPLIERS[stage]) for stage in STAGE_KEYS
    }
    work_by_pool = {
        pool: float(sum(work_by_stage[stage] for stage in members))
        for pool, members in pools.items()
    }
    rows = []
    violating = []
    for release_id, release in releases:
        deadline = release + allowance
        windows = _operation_windows(times, calendar, release, deadline)
        finish = windows["assembly"][1]
        feasible = finish <= deadline + _TOLERANCE
        if not feasible:
            violating.append(release_id)
        rows.append({
            "release_id": release_id,
            "release_s": release,
            "deadline_s": deadline,
            "open_seconds_until_deadline": _open_overlap(calendar, release, deadline),
            "independent_finish_s": finish,
            "individually_feasible": feasible,
            "windows": windows,
        })
    eligible = [row for row in rows if row["individually_feasible"]]
    upper = len(eligible)
    if pool_capacities is not None:
        for pool, members in pools.items():
            upper = min(
                upper,
                _energetic_upper(
                    eligible, members, times, pool_capacities[pool], calendar,
                ),
            )

    daily_open = _open_overlap(
        calendar, float(calendar.epoch_s), float(calendar.epoch_s + DAY_S)
    )
    minimum_bays = {
        pool: int(ceil(target * work / daily_open)) if work else 0
        for pool, work in work_by_pool.items()
    }
    public_rows = [
        {key: value for key, value in row.items() if key != "windows"}
        for row in rows
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "optimistic_necessary_condition_not_physical_or_field_acceptance",
        "time_unit": "seconds",
        "deadline_rule": "independent_finish_s <= release_s + turnaround_limit_s",
        "window_rule": "calendar windows are half open; deadline is inclusive",
        "turnaround_limit_s": allowance,
        "critical_path_s": critical_path_s,
        "per_piece_times_s": dict(times),
        "wagon_multipliers": {stage: _WAGON_MULTIPLIERS[stage] for stage in STAGE_KEYS},
        "work_s_per_wagon_by_stage": work_by_stage,
        "pool_by_stage": {stage: pool_by_stage[stage] for stage in STAGE_KEYS},
        "work_s_per_wagon_by_pool": work_by_pool,
        "daily_open_seconds": daily_open,
        "target_wagons": target,
        "minimum_bays_by_pool": minimum_bays,
        "total_dedicated_bays": sum(minimum_bays.values()),
        "offered_release_count": len(rows),
        "individually_eligible_count": len(eligible),
        "work_conserving_upper_count": int(upper),
        "deadline_violating_release_ids": violating,
        "pool_capacities": (
            None if pool_capacities is None else {pool: pool_capacities[pool] for pool in pools}
        ),
        "releases": public_rows,
    }


def _field(row: Any, *names: str, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        for name in names:
            if name in row:
                return row[name]
        return default
    for name in names:
        if hasattr(row, name):
            return getattr(row, name)
    return default


def verify_released_demand(
    ledger: ExpectedDemandLedger,
    released_jobs: Iterable[Any],
    job_legs: Mapping[Any, ExpectedLegSpec],
) -> dict[str, Any]:
    """Independently reconcile actual released jobs with nine-part BOM demand.

    Expected counts are regenerated from the static BOM and batching contract.
    The existing ledger and ``job_legs`` are read-only sources of observed job /
    leg identity; this function never records, synthesizes, or deduplicates a
    release into the ledger.
    """
    if not isinstance(ledger, ExpectedDemandLedger):
        raise ValueError("ledger must be an ExpectedDemandLedger")
    if not isinstance(job_legs, Mapping):
        raise ValueError("job_legs must be a mapping")
    snapshot = ledger.snapshot()
    expected: dict[str, ExpectedLegSpec] = {}
    per_wagon: dict[str, int] = {}
    unique_parts = {}
    contract_counts_valid = True
    for wagon_id, contract in snapshot.wagon_contracts:
        if not isinstance(contract, BatchingContract):
            raise ValueError("ledger contains an invalid batching contract")
        parts = generate_wagon_bom_9part(wagon_id)
        unique_parts[str(wagon_id)] = len({part.instance_id for part in parts})
        legs = expected_legs_for_wagon(wagon_id, contract)
        per_wagon[str(wagon_id)] = len(legs)
        required_count = 18 if contract.name == "single_part" else 12
        contract_counts_valid = contract_counts_valid and len(legs) == required_count
        for leg in legs:
            if leg.leg_key in expected:
                raise ValueError(f"duplicate independent leg {leg.leg_key!r}")
            expected[leg.leg_key] = leg

    actual_rows = list(released_jobs)
    actual_ids: list[str] = []
    actual_leg_keys: list[str] = []
    validated_leg_keys: set[str] = set()
    malformed_job_ids: list[str] = []
    release_time_mismatches: list[str] = []
    identity_mismatch_ids: set[str] = set()
    ledger_releases = {row.leg_key: row for row in snapshot.releases}
    ledger_job_ids = {row.job_id for row in snapshot.releases}
    for index, job in enumerate(actual_rows):
        raw_id = _field(job, "id", "job_id")
        job_id = str(raw_id)
        actual_ids.append(job_id)
        try:
            leg = job_legs.get(raw_id)
            if leg is None and raw_id not in job_legs:
                # Accommodate JSON round-tripped integer keys without inventing identity.
                leg = job_legs.get(job_id)
        except TypeError as exc:
            raise ValueError(f"job {index} has an unhashable ID") from exc
        if raw_id is None or isinstance(raw_id, bool) or not isinstance(leg, ExpectedLegSpec):
            malformed_job_ids.append(job_id or f"index:{index}")
            continue
        actual_leg_keys.append(leg.leg_key)
        observed = ledger_releases.get(leg.leg_key)
        identity_ok = observed is not None and observed.job_id == job_id
        if _field(job, "leg_key", default=leg.leg_key) != leg.leg_key:
            identity_ok = False
        if not identity_ok:
            identity_mismatch_ids.add(job_id)
        if observed is not None:
            released_s = _number(
                _field(job, "released_s"), f"job {job_id!r} released_s"
            )
            if released_s != observed.time_s:
                release_time_mismatches.append(job_id)
                identity_ok = False
        if identity_ok:
            validated_leg_keys.add(leg.leg_key)

    duplicate_job_ids = sorted({key for key in actual_ids if actual_ids.count(key) > 1})
    duplicate_leg_keys = sorted({key for key in actual_leg_keys if actual_leg_keys.count(key) > 1})
    actual_unique = set(actual_leg_keys)
    ledger_keys = set(ledger_releases)
    identity_mismatch_ids.update(ledger_job_ids - set(actual_ids))
    identity_mismatches = sorted(identity_mismatch_ids)
    ledger_expected = {leg.leg_key: leg for leg in snapshot.expected_legs}
    expected_ledger_mismatches = sorted(
        set(expected).symmetric_difference(ledger_expected)
        | {key for key in expected.keys() & ledger_expected.keys()
           if expected[key] != ledger_expected[key]}
    )
    matched = validated_leg_keys & set(expected) - set(duplicate_leg_keys)
    missing = sorted(set(expected) - actual_unique)
    unexpected = sorted(actual_unique - set(expected))
    unobserved_by_ledger = sorted(actual_unique - ledger_keys)
    missing_actual_jobs = sorted(ledger_keys - actual_unique)
    no_discrepancy = not any((
        duplicate_job_ids, duplicate_leg_keys, malformed_job_ids,
        release_time_mismatches, identity_mismatches, expected_ledger_mismatches,
        missing, unexpected, unobserved_by_ledger, missing_actual_jobs,
    ))
    counts_match = (
        len(expected) == len(matched) == len(actual_rows) == len(snapshot.releases)
        and no_discrepancy
    )
    valid = (
        counts_match and contract_counts_valid
        and all(count == 9 for count in unique_parts.values())
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "observed_identity_source": "existing ExpectedDemandLedger snapshot and job_legs",
        "unique_units_per_wagon": unique_parts,
        "expected_legs_per_wagon": per_wagon,
        "expected_legs_count": len(expected),
        "actual_released_jobs_count": len(actual_rows),
        "ledger_released_jobs_count": len(snapshot.releases),
        "matched_released_legs_count": len(matched),
        "counts_match": counts_match,
        "valid": valid,
        "duplicate_job_ids": duplicate_job_ids,
        "duplicate_leg_keys": duplicate_leg_keys,
        "malformed_job_ids": malformed_job_ids,
        "release_time_mismatches": release_time_mismatches,
        "identity_mismatches": identity_mismatches,
        "expected_ledger_mismatches": expected_ledger_mismatches,
        "missing_unreleased_leg_keys": missing,
        "unexpected_leg_keys": unexpected,
        "unobserved_by_ledger_leg_keys": unobserved_by_ledger,
        "missing_actual_job_leg_keys": missing_actual_jobs,
    }


def business_acceptance_view(
    wagon_records: Iterable[Mapping[str, Any]],
    *,
    window_start_s: Real,
    window_end_s: Real,
    observed_through_s: Real,
    daily_target_wagons: int = 50,
    turnaround_limit_s: Real = TURNAROUND_LIMIT_S,
    historical_threshold: Real = 0.90,
) -> dict[str, Any]:
    """Separate strict external-arrival, historical and daily business KPIs.

    Records are never filtered by admission or processing start.  Strict cohorts,
    deadlines and WIP use ``external_arrival_s``; missing values have a separately
    labelled ``release_s`` proxy and make strict evaluation fail closed.
    Censored/unknown cohorts cannot pass either percentage gate.
    """
    start = _number(window_start_s, "window_start_s")
    end = _number(window_end_s, "window_end_s")
    through = _number(observed_through_s, "observed_through_s")
    allowance = _number(turnaround_limit_s, "turnaround_limit_s")
    threshold = _number(historical_threshold, "historical_threshold")
    if not 0.0 <= start < end <= through or allowance <= 0.0 or not 0.0 <= threshold <= 1.0:
        raise ValueError("require 0 <= start < end <= observed_through, positive SLA and 0..1 threshold")
    if type(daily_target_wagons) is not int or daily_target_wagons < 0:
        raise ValueError("daily_target_wagons must be a nonnegative integer")

    rows = []
    seen = set()
    for index, source in enumerate(wagon_records):
        if not isinstance(source, Mapping):
            raise ValueError(f"wagon record {index} must be a mapping")
        wagon_id = str(source.get("wagon_id", index))
        if wagon_id in seen:
            raise ValueError(f"duplicate wagon ID {wagon_id!r}")
        seen.add(wagon_id)
        release = _number(
            source.get("release_s"), f"wagon {wagon_id!r} release_s", nonnegative=False
        )
        external_value = source.get("external_arrival_s")
        external = (
            None if external_value is None
            else _number(
                external_value, f"wagon {wagon_id!r} external_arrival_s", nonnegative=False
            )
        )
        arrival = release if external is None else external
        unknown = "completed_s" not in source or source.get("missing_outcome", False) is True
        if type(source.get("missing_outcome", False)) is not bool:
            raise ValueError(f"wagon {wagon_id!r} missing_outcome must be bool")
        completed_value = source.get("completed_s")
        completed = (
            None if completed_value is None
            else _number(
                completed_value, f"wagon {wagon_id!r} completed_s", nonnegative=False
            )
        )
        if unknown and completed is not None:
            raise ValueError(f"wagon {wagon_id!r} has unknown and completed outcomes")
        if completed is not None and (completed < release or completed < arrival):
            raise ValueError(f"wagon {wagon_id!r} completion precedes its arrival/release")
        rows.append({
            "wagon_id": wagon_id,
            "release_s": release,
            "arrival_s": arrival,
            "external": external is not None,
            "completed_s": completed,
            "unknown": unknown,
            "admitted": source.get("disassembly_start_s") is not None,
        })

    def open_at(row: Mapping[str, Any], time_s: float) -> bool:
        return row["arrival_s"] < time_s and (
            row["completed_s"] is None or row["completed_s"] >= time_s
        )

    release_cohort = [row for row in rows if start <= row["release_s"] < end]
    external_cohort = [
        row for row in rows
        if row["external"] and start <= row["arrival_s"] < end
    ]
    arrived_daily = [row for row in rows if start <= row["arrival_s"] < end]
    completed_daily = [
        row for row in rows
        if row["completed_s"] is not None
        and row["completed_s"] <= through
        and start <= row["completed_s"] < end
    ]
    wip_start = sum(open_at(row, start) for row in rows)
    wip_end = sum(open_at(row, end) for row in rows)
    if wip_start + len(arrived_daily) - len(completed_daily) != wip_end:
        raise RuntimeError("WIP conservation failed")

    def summarize(cohort: list[dict[str, Any]], clock: str) -> dict[str, Any]:
        classes = dict.fromkeys(
            ("on_time", "late", "overdue_open", "right_censored", "unknown"), 0
        )
        for row in cohort:
            deadline = row[clock] + allowance
            completed = row["completed_s"]
            if row["unknown"]:
                classification = "unknown"
            elif completed is not None and completed <= through:
                classification = "on_time" if completed <= deadline else "late"
            elif through > deadline:
                classification = "overdue_open"
            else:
                classification = "right_censored"
            classes[classification] += 1
        count = len(cohort)
        unresolved = classes["right_censored"] + classes["unknown"]
        fraction = classes["on_time"] / count if count else None
        evaluable = count > 0 and unresolved == 0
        return {
            "count": count, "counts": classes, "unresolved": unresolved,
            "fraction": fraction, "evaluable": evaluable,
            "met": evaluable and classes["on_time"] == count,
        }

    strict = summarize(external_cohort, "arrival_s")
    proxy = summarize(release_cohort, "release_s")
    proxy_ids = [row["wagon_id"] for row in rows if not row["external"]]
    external_complete = bool(rows) and not proxy_ids
    strict_evaluable = external_complete and strict["evaluable"]
    strict_met = strict_evaluable and strict["met"]
    historical_evaluable = proxy["evaluable"]
    historical_rate = proxy["fraction"] if historical_evaluable else None
    historical_met = bool(
        historical_evaluable and historical_rate is not None
        and historical_rate >= threshold
    )
    ending_open = [row for row in rows if open_at(row, end)]
    ending_unknown = sum(row["unknown"] for row in ending_open)
    return {
        "schema_version": SCHEMA_VERSION,
        "time_unit": "seconds",
        "observation": {
            "window_start_s": start,
            "window_end_s": end,
            "observed_through_s": through,
            "followup_s": through - end,
            "release_window_rule": "[window_start_s, window_end_s)",
            "external_arrival_window_rule": "[window_start_s, window_end_s)",
            "daily_completion_rule": "completed_s in [window_start_s, window_end_s)",
        },
        "strict_external_arrival_3h": {
            "target_rate": 1.0,
            "allowance_s": allowance,
            "deadline_rule": "completed_s <= external_arrival_s + allowance_s",
            "clock_basis": (
                "external_arrival_s" if external_complete
                else "release_s_proxy_external_arrival_clock_missing"
            ),
            "proxy_release_wagon_ids": proxy_ids,
            "release_cohort_count": strict["count"],
            "external_arrival_cohort_count": strict["count"],
            "external_arrival_records_complete": external_complete,
            "on_time_fraction": strict["fraction"],
            "counts": strict["counts"],
            "unresolved_count": strict["unresolved"],
            "met": strict_met,
            "evaluable": strict_evaluable,
        },
        "release_clock_proxy_3h": {
            "target_rate": 1.0,
            "allowance_s": allowance,
            "deadline_rule": "completed_s <= release_s + allowance_s",
            "clock_basis": "release_s_proxy_not_external_arrival",
            "release_cohort_count": proxy["count"],
            "on_time_fraction": proxy["fraction"],
            "counts": proxy["counts"],
            "unresolved_count": proxy["unresolved"],
            "met": proxy["met"],
            "evaluable": proxy["evaluable"],
            "not_strict_external_acceptance": True,
        },
        "historical_90pct_screen": {
            "threshold": threshold,
            "rate": historical_rate,
            "evaluable": historical_evaluable,
            "met": historical_met,
            "reason": (
                None if historical_evaluable
                else "empty, right-censored, or unknown release cohort"
            ),
            "not_a_strict_acceptance_substitute": True,
        },
        "daily_completion": {
            "completed_wagons": len(completed_daily),
            "target_wagons": daily_target_wagons,
            "met": len(completed_daily) >= daily_target_wagons,
            "release_cohort_wagons": proxy["count"],
            "definition": "all completions in the daily window, not only that window's release cohort",
        },
        "wip": {
            "window_start": wip_start,
            "window_end": wip_end,
            "backlog_drift": wip_end - wip_start,
            "ending_incomplete_or_unknown": len(ending_open),
            "ending_unknown": ending_unknown,
            "ending_not_admitted": sum(not row["admitted"] for row in ending_open),
            "holds_outside_admission_included": True,
            "boundary_rule": (
                "external_arrival_s < boundary and (completed_s is None or completed_s >= boundary)"
                if external_complete else
                "release_s < boundary and (completed_s is None or completed_s >= boundary)"
                if len(proxy_ids) == len(rows) else
                "external_arrival_s (release_s proxy when missing) < boundary and "
                "(completed_s is None or completed_s >= boundary)"
            ),
        },
        "model_targets_met": (
            strict_met and len(completed_daily) >= daily_target_wagons and ending_unknown == 0
        ),
        "field_acceptance": False,
        "field_acceptance_reason": (
            "executed model records and release proxies do not establish external-clock field acceptance"
        ),
    }


__all__ = (
    "SCHEMA_VERSION",
    "STAGE_KEYS",
    "TURNAROUND_LIMIT_S",
    "business_acceptance_view",
    "release_feasibility_oracle",
    "verify_released_demand",
)
