"""Shift calendars, interval KPIs and critical-path feasibility projections."""

from dataclasses import dataclass
from graphlib import TopologicalSorter
from math import floor, isfinite

DAY_S = 86_400
SHIFT_HOURS = (8, 16, 20, 24)


@dataclass(frozen=True, slots=True)
class ShiftCalendar:
    """Daily repeating half-open production windows relative to a shift epoch."""

    intervals: tuple[tuple[int, int], ...]
    epoch_s: int = 0

    def __post_init__(self):
        """Normalize and validate disjoint, ordered intervals."""
        intervals = tuple(sorted(map(tuple, self.intervals)))
        if (not intervals or type(self.epoch_s) is not int
                or any(type(a) is not int or type(b) is not int or not 0 <= a < b <= DAY_S for a, b in intervals)
                or any(left[1] > right[0] for left, right in zip(intervals, intervals[1:]))):
            raise ValueError('Expected disjoint open intervals within a day and a whole-second epoch')
        object.__setattr__(self, 'intervals', intervals)

    @classmethod
    def preset(cls, hours, *, epoch_s=0):
        """Construct one of the four standard production shifts."""
        if hours not in SHIFT_HOURS:
            raise ValueError('Expected an 8, 16, 20 or 24 hour shift')
        return cls(((0, int(hours * 3600)),), epoch_s)

    def windows(self, start_s, end_s):
        """Yield each open interval clipped to the requested time window."""
        if not isfinite(start_s) or not isfinite(end_s) or end_s < start_s:
            raise ValueError('Invalid KPI interval')
        first = floor((start_s - self.epoch_s) / DAY_S)
        last = floor((end_s - self.epoch_s) / DAY_S)
        for day in range(first, last + 1):
            epoch = self.epoch_s + day * DAY_S
            for a, b in self.intervals:
                lo, hi = max(start_s, epoch + a), min(end_s, epoch + b)
                if lo < hi:
                    yield lo, hi

    def is_open(self, time_s):
        """Test membership using the half-open interval convention."""
        offset = (time_s - self.epoch_s) % DAY_S
        return any(a <= offset < b for a, b in self.intervals)

    def overlap(self, start_s, end_s):
        """Return open seconds overlapping a time span."""
        return sum(b - a for a, b in self.windows(start_s, end_s))

    def next_open(self, time_s):
        """Return the earliest open time at or beyond the supplied frontier."""
        return next(self.windows(time_s, time_s + DAY_S))[0]

    def add_work(self, ready_s, work_s):
        """Find when work completes, pausing its consumption during closures."""
        if not isfinite(work_s) or work_s < 0:
            raise ValueError('Duration must be finite and nonnegative')
        if work_s == 0:
            return ready_s
        cursor = ready_s
        while True:
            for a, b in self.windows(cursor, cursor + DAY_S):
                if work_s <= b - a:
                    return a + work_s
                work_s -= b - a
            cursor += DAY_S


@dataclass(frozen=True, slots=True)
class ShiftKPIs:
    """Interval KPI values with units declared by field names."""

    start_s: float
    end_s: float
    working_hours: float
    in_shift_completions: int
    throughput_per_working_hour: float | None
    available_bay_hours: float
    busy_bay_hours: float
    idle_bay_hours: float
    utilization: float | None
    takt_s_per_wagon: float | None


def aggregate(calendar, start_s, end_s, *, completions=(), busy_intervals=(), capacity=0, target=0):
    """Compute open-capacity accounting using overlap and explicit ratio denominators."""
    if capacity < 0 or target < 0:
        raise ValueError('Capacity and target must be nonnegative')
    working = calendar.overlap(start_s, end_s)
    count = sum(start_s <= t < end_s and calendar.is_open(t) for t in completions)
    busy = sum(calendar.overlap(max(start_s, a), min(end_s, b))
               for a, b in busy_intervals if max(start_s, a) < min(end_s, b))
    available = capacity * working
    if busy > available:
        raise ValueError('Busy time exceeds open capacity')
    return ShiftKPIs(start_s, end_s, working / 3600, count,
                     count * 3600 / working if working else None, available / 3600,
                     busy / 3600, (available - busy) / 3600, busy / available if available else None,
                     working / target if target else None)


@dataclass(frozen=True, slots=True)
class CriticalPath:
    """Exact maximum-duration DAG path, in seconds."""

    lower_bound_s: float
    path: tuple[str, ...]


_TOPO_ORDER_CACHE: dict[tuple, tuple[dict, tuple]] = {}


def critical_path(predecessors, durations_s):
    """Find the longest predecessor path including handling and transport durations."""
    sig = tuple((node, tuple(parents)) for node, parents in predecessors.items())
    cached = _TOPO_ORDER_CACHE.get(sig)
    if cached is not None:
        graph, order = cached
    else:
        graph = {node: parents for node, parents in sig}
        if any(p not in graph for parents in graph.values() for p in parents):
            raise ValueError('Each DAG operation must have one duration and known predecessors')
        order = tuple(TopologicalSorter(graph).static_order())
        if len(_TOPO_ORDER_CACHE) >= 128:
            _TOPO_ORDER_CACHE.clear()
        _TOPO_ORDER_CACHE[sig] = (graph, order)
    if graph.keys() != durations_s.keys():
        raise ValueError('Each DAG operation must have one duration and known predecessors')
    if any(not isfinite(t) or t < 0 for t in durations_s.values()):
        raise ValueError('Operation durations must be finite and nonnegative')
    best = {}
    for node in order:
        parents = graph[node]
        if parents:
            duration, path = max(best[p] for p in parents)
        else:
            duration, path = 0, ()
        best[node] = duration + durations_s[node], (*path, node)
    return CriticalPath(*max(best.values(), default=(0, ())))


@dataclass(frozen=True, slots=True)
class BayQueue:
    """One eligible bay with confirmed availability and queued work seconds."""

    bay_id: str
    available_s: float
    queued_work_s: float = 0


@dataclass(frozen=True, slots=True)
class WagonSlack:
    """Calendar-adjusted due-time slack at the earliest eligible bay."""

    wagon_id: str
    station_id: str
    bay_id: str
    queued_work_s: float
    start_s: float
    finish_s: float
    slack_s: float
    feasibility_risk: bool


def wagon_slack(calendar, wagon_id, station_id, *, due_s, arrival_s, bays,
                service_s, downstream_s, now_s=0):
    """Project queue drain and remaining processing across shift closures."""
    choices = []
    for bay in bays:
        queue_finish = calendar.add_work(max(now_s, bay.available_s), bay.queued_work_s)
        start = calendar.next_open(max(queue_finish, arrival_s))
        finish = calendar.add_work(start, service_s + downstream_s)
        choices.append((finish, start, bay.bay_id, bay.queued_work_s))
    if not choices:
        return None
    finish, start, bay_id, work = min(choices)
    slack = due_s - finish
    return WagonSlack(wagon_id, station_id, bay_id, work, start, finish, slack, slack < 0)
