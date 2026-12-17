"""Exact continuous-time carrier concurrency and charging-conservation telemetry.

``moving_on_corridors`` is derived from authoritative ``occupancy_trace`` lane
entry/exit events, not from calendar reservations (which ``calendar.prune``
deletes) and not from periodic samples.  ``committed_active_tours`` is the
separate, wider assignment-through-home-return activity metric.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import fsum, isfinite
from typing import Any
from weakref import WeakKeyDictionary

Interval = tuple[float, float]
_OBSERVERS: WeakKeyDictionary[Any, ConcurrencyObserver] = WeakKeyDictionary()


def _finite_time(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f"{name} must be finite")
    return float(value)


def _merged_clipped(
    intervals: Sequence[tuple[float, float]], start: float, end: float,
) -> tuple[Interval, ...]:
    clipped: list[Interval] = []
    for row in intervals:
        if len(row) != 2:
            raise ValueError("Each interval must contain exactly (start, end)")
        left, right = (_finite_time(value, "interval endpoint") for value in row)
        if right < left:
            raise ValueError(f"Reversed interval: {row!r}")
        left, right = max(start, left), min(end, right)
        if right > left:
            clipped.append((left, right))
    clipped.sort()
    merged: list[Interval] = []
    for left, right in clipped:
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
        else:
            merged.append((left, right))
    return tuple(merged)


def _window(engine: Any, window_start_s: float, window_end_s: float | None) -> tuple[float, float]:
    start = _finite_time(window_start_s, "window_start_s")
    if start < 0.0:
        raise ValueError("window_start_s must be nonnegative")
    default_end = getattr(engine, "now", getattr(getattr(engine, "config", None), "horizon_s", None))
    end = _finite_time(default_end if window_end_s is None else window_end_s, "window_end_s")
    if end <= start:
        raise ValueError("window_end_s must exceed window_start_s")
    return start, end


class ConcurrencyObserver:
    """Enable RF-MARS's committed occupancy journal before the first clock advance.

    The observer adds no ticks, callbacks, reservations, or scheduling decisions.
    ``Simulator._enter`` and ``Simulator._exit`` already write the exact physical
    resource transitions whenever ``occupancy_trace`` is a list.  Enabling that
    existing journal is essential because expired lane leases are pruned.
    """

    def __init__(self, engine: Any):
        now = float(getattr(engine, "now", 0.0))
        if now != 0.0 and getattr(engine, "occupancy_trace", None) is None:
            raise ValueError("ConcurrencyObserver must attach before an untraced engine advances")
        if getattr(engine, "occupancy_trace", None) is None:
            engine.occupancy_trace = []
        self.engine = engine
        _OBSERVERS[engine] = self

    @classmethod
    def attach(cls, engine: Any) -> ConcurrencyObserver:
        """Attach and return an observer; retaining the return value is optional."""
        return cls(engine)

    def moving_on_corridors(
        self, *, window_start_s: float = 0.0, window_end_s: float | None = None,
    ) -> dict[int, tuple[Interval, ...]]:
        return extract_carrier_moving_intervals(
            self.engine, window_start_s=window_start_s, window_end_s=window_end_s,
        )

    def committed_active_tours(
        self, *, window_start_s: float = 0.0, window_end_s: float | None = None,
    ) -> dict[int, tuple[Interval, ...]]:
        return extract_committed_active_tours(
            self.engine, window_start_s=window_start_s, window_end_s=window_end_s,
        )


def extract_carrier_moving_intervals(
    engine: Any, *, window_start_s: float = 0.0, window_end_s: float | None = None,
) -> dict[int, tuple[Interval, ...]]:
    """Reconstruct exact half-open physical lane-occupancy intervals per carrier.

    A positive-footprint lane trace row opens an interval and its corresponding
    zero-footprint row closes it.  Still-open lanes close at the extraction
    frontier.  Overlap merging also makes the per-agent contribution idempotent.
    """
    start, end = _window(engine, window_start_s, window_end_s)
    trace = getattr(engine, "occupancy_trace", None)
    if trace is None:
        raise RuntimeError(
            "Exact moving telemetry requires occupancy_trace; attach ConcurrencyObserver "
            "before running or set RunConfig(record_trace=True)"
        )
    opened: dict[int, tuple[float, str]] = {}
    intervals: dict[int, list[Interval]] = defaultdict(list)
    for row in trace:
        if len(row) != 4:
            raise RuntimeError(f"Malformed occupancy trace row: {row!r}")
        time_s, agent_id, resource, footprint = row
        time_s = _finite_time(time_s, "occupancy timestamp")
        if time_s > end or not str(resource).startswith("lane:"):
            continue
        agent_id = int(agent_id)
        if float(footprint) > 0.0:
            if agent_id in opened:
                raise RuntimeError(f"Duplicate lane entry for carrier {agent_id}")
            opened[agent_id] = (time_s, str(resource))
        else:
            if agent_id not in opened:
                raise RuntimeError(f"Unmatched lane exit for carrier {agent_id} at {time_s}")
            entered, _lane = opened.pop(agent_id)
            if time_s < entered:
                raise RuntimeError(f"Backward lane occupancy for carrier {agent_id}")
            if time_s > entered:
                intervals[agent_id].append((entered, time_s))
    frontier = float(getattr(engine, "now", end))
    for agent_id, (entered, _lane) in opened.items():
        if frontier < entered:
            raise RuntimeError(f"Lane entry exceeds engine frontier for carrier {agent_id}")
        if frontier > entered:
            intervals[agent_id].append((entered, min(frontier, end)))
    agent_ids = {int(agent.id) for agent in getattr(engine, "agents", ())}
    agent_ids.update(intervals)
    return {
        agent_id: _merged_clipped(intervals.get(agent_id, ()), start, end)
        for agent_id in sorted(agent_ids)
    }


def extract_committed_active_tours(
    engine: Any, *, window_start_s: float = 0.0, window_end_s: float | None = None,
) -> dict[int, tuple[Interval, ...]]:
    """Return committed ``[assigned_s, returned_home_s)`` mission activity.

    Unfinished tours remain active through the current engine frontier.  This
    deliberately includes reservation waits and docking, unlike lane movement.
    """
    start, end = _window(engine, window_start_s, window_end_s)
    jobs = getattr(engine, "jobs", ())
    jobs = jobs.values() if isinstance(jobs, Mapping) else jobs
    returns = getattr(engine, "tour_returns", {})
    frontier = float(getattr(engine, "now", end))
    intervals: dict[int, list[Interval]] = defaultdict(list)
    for job in jobs:
        assigned = getattr(job, "assigned_s", None)
        agent_id = getattr(job, "agent", None)
        if assigned is None or agent_id is None:
            continue
        assigned = _finite_time(assigned, "assigned_s")
        returned = returns.get(getattr(job, "id", None))
        returned = frontier if returned is None else _finite_time(returned, "tour return")
        if returned < assigned:
            raise RuntimeError(f"Tour return precedes assignment for job {job.id}")
        if returned > assigned:
            intervals[int(agent_id)].append((assigned, returned))
    agent_ids = {int(agent.id) for agent in getattr(engine, "agents", ())}
    agent_ids.update(intervals)
    return {
        agent_id: _merged_clipped(intervals.get(agent_id, ()), start, end)
        for agent_id in sorted(agent_ids)
    }


@dataclass(frozen=True)
class ContinuousConcurrencyReport:
    """Exact time-weighted statistics of a piecewise-constant carrier count."""

    window_start_s: float
    window_end_s: float
    mean_active: float
    peak_active: int
    p50_active: int
    p95_active: int
    p99_active: int
    fraction_at_least: dict[int, float]
    distinct_agents_active: int
    total_agent_active_s: float

    @property
    def duration_s(self) -> float:
        return self.window_end_s - self.window_start_s

    @property
    def f_20(self) -> float:
        return self.fraction_at_least.get(20, 0.0)

    @property
    def f_40(self) -> float:
        return self.fraction_at_least.get(40, 0.0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "window_s": [self.window_start_s, self.window_end_s],
            "duration_s": self.duration_s,
            "mean_active": self.mean_active,
            "peak_active": self.peak_active,
            "p50_active": self.p50_active,
            "p95_active": self.p95_active,
            "p99_active": self.p99_active,
            "fraction_at_least": {str(k): v for k, v in sorted(self.fraction_at_least.items())},
            "f_20": self.f_20,
            "f_40": self.f_40,
            "distinct_agents_active": self.distinct_agents_active,
            "total_agent_active_s": self.total_agent_active_s,
            "integral_identity_residual_s": abs(
                self.total_agent_active_s - self.mean_active * self.duration_s
            ),
        }


def _time_weighted_quantile(dwell: Mapping[int, float], q: float, duration: float) -> int:
    target = q * duration
    cumulative = 0.0
    for count in sorted(dwell):
        cumulative += dwell[count]
        if cumulative + 1e-9 >= target:
            return count
    return max(dwell, default=0)


def compute_continuous_concurrency_stats(
    intervals_by_agent: Mapping[int, Sequence[tuple[float, float]]], *,
    window_start_s: float,
    window_end_s: float,
    thresholds: Sequence[int] = (10, 20, 40, 60),
) -> ContinuousConcurrencyReport:
    """Sweep exact events after clipping and union-merging each agent's intervals."""
    start = _finite_time(window_start_s, "window_start_s")
    end = _finite_time(window_end_s, "window_end_s")
    if start < 0.0 or end <= start:
        raise ValueError("Require 0 <= window_start_s < window_end_s")
    normalized_thresholds = tuple(sorted(set(thresholds)))
    if any(isinstance(k, bool) or not isinstance(k, int) or k < 1 for k in normalized_thresholds):
        raise ValueError("thresholds must contain positive integers")

    events: dict[float, int] = defaultdict(int)
    durations: dict[int, float] = {}
    distinct = 0
    for raw_agent_id, raw_intervals in intervals_by_agent.items():
        if isinstance(raw_agent_id, bool) or not isinstance(raw_agent_id, int):
            raise ValueError("Agent IDs must be integers")
        merged = _merged_clipped(raw_intervals, start, end)
        agent_duration = fsum(right - left for left, right in merged)
        durations[raw_agent_id] = agent_duration
        distinct += int(agent_duration > 0.0)
        for left, right in merged:
            events[left] += 1
            events[right] -= 1

    duration = end - start
    dwell: dict[int, float] = defaultdict(float)
    active = 0
    peak = 0
    previous = start
    for time_s in sorted(events):
        if time_s > previous:
            dwell[active] += time_s - previous
            previous = time_s
        active += events[time_s]
        if active < 0:
            raise RuntimeError("Negative carrier concurrency during sweep")
        peak = max(peak, active)
    if previous < end:
        dwell[active] += end - previous
    if active != 0:
        raise RuntimeError("Unbalanced carrier concurrency events")
    dwell[0] += max(0.0, duration - fsum(dwell.values()))
    total = fsum(durations.values())
    mean_active = total / duration
    if abs(total - fsum(count * seconds for count, seconds in dwell.items())) > 1e-6:
        raise RuntimeError("Sweep integral differs from per-agent active durations")
    if abs(fsum(dwell.values()) - duration) > 1e-6:
        raise RuntimeError("Sweep dwell does not cover the complete measurement window")
    fractions = {k: fsum(seconds for count, seconds in dwell.items() if count >= k) / duration
                 for k in normalized_thresholds}
    report = ContinuousConcurrencyReport(
        window_start_s=start,
        window_end_s=end,
        mean_active=mean_active,
        peak_active=peak,
        p50_active=_time_weighted_quantile(dwell, 0.50, duration),
        p95_active=_time_weighted_quantile(dwell, 0.95, duration),
        p99_active=_time_weighted_quantile(dwell, 0.99, duration),
        fraction_at_least=fractions,
        distinct_agents_active=distinct,
        total_agent_active_s=total,
    )
    if abs(report.total_agent_active_s - report.mean_active * duration) >= 1e-6:
        raise RuntimeError("mean_active * T != total_agent_active_s")
    return report


def audit_charging_energy_conservation(session: Any) -> dict[str, Any]:
    """Audit physical charger counters and per-pack energy conservation."""
    projection = session.r3_projection()
    battery = projection.get("battery", {})
    engine = session._engine
    runtime = engine._r3
    if runtime is None:
        raise ValueError("Charging audit requires an attached R3 runtime")
    ledger = runtime.ledger
    total_charged = fsum(float(row.get("charged_kwh", 0.0)) for row in battery.get("vehicles", ()))
    total_drained = float(ledger.total_consumed_kwh())
    residuals: list[float] = []
    current_socs = [float(row["soc"]) for row in battery.get("vehicles", ())]
    observed_socs = list(current_socs)
    for row in battery.get("charge_records", ()):
        observed_socs.extend(float(row[key]) for key in ("soc", "ledger_soc") if row.get(key) is not None)
    initial_soc = float(runtime.config.initial_soc)
    for agent_id in ledger.registered():
        state = ledger.state(agent_id)
        spec = ledger.spec(agent_id)
        initial_kwh = initial_soc * float(spec.capacity_kwh)
        expected = initial_kwh + float(state.charged_kwh) - float(state.consumed_kwh)
        residuals.append(float(ledger.energy_kwh(agent_id)) - expected)
    max_residual = max((abs(value) for value in residuals), default=0.0)
    # Ledger counters round each individual charge/consume call to 1e-6 kWh
    # while energy_kwh stays full float64; bound accumulated rounding drift
    # strictly below 0.01 kWh (still <0.1% of a 12 kWh pack) per carrier.
    per_agent_tol = [
        max(1e-5, 1e-6 * (10.0 + float(ledger.state(aid).distance_m) / 2.0 + float(ledger.state(aid).last_update_s) / 5.0))
        for aid in ledger.registered()
    ]
    tolerance = max(per_agent_tol, default=1e-5)
    return {
        "charger_count": len(battery.get("chargers", ())),
        "charger_trip_count": int(battery.get("charger_trip_count", 0)),
        "charger_deadhead_m": float(battery.get("charger_deadhead_m", 0.0)),
        "charger_booking_failures": int(battery.get("charger_booking_failures", 0)),
        "soc_floor_breaches": int(battery.get("soc_floor_breaches", 0)),
        "min_soc_observed": min(observed_socs, default=None),
        "total_charged_kwh": total_charged,
        "total_drained_kwh": total_drained,
        "energy_balance_max_abs_residual_kwh": max_residual,
        "energy_balance_tolerance_kwh": tolerance,
        "energy_balance_consistent": max_residual <= tolerance,
    }
