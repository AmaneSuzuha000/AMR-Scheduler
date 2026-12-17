"""Optimistic mixed-clock DAG windows and open-calendar energetic bounds.

The certificates in this module relax resource sequencing.  They are necessary
conditions for a physical schedule, never sufficient conditions for accepting
one.  Calendar-pausing work is measured in open seconds; lags and operations
marked non-pausing always advance on the continuous elapsed-time clock.
"""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from math import floor, isfinite
from numbers import Real

from .shift_takt import DAY_S, ShiftCalendar

CALENDAR_GRAPH_CONTRACT = 'stage-h-mixed-clock-resumable-work-continuous-lag-v1'
CALENDAR_CERTIFICATE_SCOPE = 'optimistic_necessary_condition_not_physical_acceptance'
_TOLERANCE = 1e-7


def finite_time(value, name='time'):
    """Return a finite timestamp as a float, with stable validation errors."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f'{name} must be a real number')
    result = float(value)
    if not isfinite(result):
        raise ValueError(f'{name} must be finite')
    return result


def work_amount(value, name='work'):
    """Return a finite, nonnegative amount of work or elapsed duration."""
    result = finite_time(value, name)
    if result < 0:
        raise ValueError(f'{name} must be nonnegative')
    return result


def capacity_amount(value):
    """Return a finite, nonnegative pooled processor capacity."""
    return work_amount(value, 'capacity')


def _calendar(value):
    if not isinstance(value, ShiftCalendar):
        raise TypeError('calendar must be a ShiftCalendar')
    return value


def _daily_open(calendar):
    return sum(b - a for a, b in calendar.intervals)


def _day_overlap(calendar, day, start, end):
    """Open overlap inside one relative day; its callers clip the other days."""
    base = calendar.epoch_s + day * DAY_S
    return sum(
        max(0.0, min(end, base + b) - max(start, base + a))
        for a, b in calendar.intervals
    )


def open_overlap(calendar: ShiftCalendar, start, end) -> float:
    """Return open seconds in ``[start, end)`` without iterating every day."""
    calendar = _calendar(calendar)
    start = finite_time(start, 'start')
    end = finite_time(end, 'end')
    if start >= end:
        return 0.0
    first = floor((start - calendar.epoch_s) / DAY_S)
    last = floor((end - calendar.epoch_s) / DAY_S)
    if first == last:
        return float(_day_overlap(calendar, first, start, end))
    result = _day_overlap(calendar, first, start, calendar.epoch_s + (first + 1) * DAY_S)
    result += (last - first - 1) * _daily_open(calendar)
    result += _day_overlap(calendar, last, calendar.epoch_s + last * DAY_S, end)
    return float(result)


def latest_start(calendar: ShiftCalendar, latest_finish, work) -> float:
    """Return the latest start whose pausing work finishes by ``latest_finish``.

    This is the backward inverse of :meth:`ShiftCalendar.add_work`.  A positive
    amount of work cannot newly complete during a closure, so a finish deadline
    in a closure resolves to the preceding closing boundary.  Zero-duration
    milestones remain exactly at their supplied finish, including in closures.
    Full closed days are skipped arithmetically rather than iterated.
    """
    calendar = _calendar(calendar)
    finish = finite_time(latest_finish, 'latest_finish')
    remaining = work_amount(work)
    if remaining == 0:
        return finish

    daily = _daily_open(calendar)
    day = floor((finish - calendar.epoch_s) / DAY_S)
    cursor = finish
    while True:
        base = calendar.epoch_s + day * DAY_S
        for a, b in reversed(calendar.intervals):
            interval_start = base + a
            interval_finish = min(cursor, base + b)
            if interval_finish <= interval_start:
                continue
            available = interval_finish - interval_start
            if remaining <= available:
                return float(interval_finish - remaining)
            remaining -= available
            cursor = interval_start

        # All usable pieces in ``day`` have been consumed.  If an exact number
        # of daily quotas remains, its latest start is that day's first opening.
        whole_days, partial = divmod(remaining, daily)
        whole_days = int(whole_days)
        if partial == 0:
            target_day = day - whole_days
            return float(calendar.epoch_s + target_day * DAY_S + calendar.intervals[0][0])
        day -= whole_days + 1
        cursor = calendar.epoch_s + (day + 1) * DAY_S
        remaining = partial


@dataclass(frozen=True, slots=True)
class CalendarOperation:
    """Independent optimistic time windows for one wagon operation."""

    earliest_start: float
    earliest_finish: float
    latest_start: float
    latest_finish: float
    work: float
    pauses_for_calendar: bool = True


@dataclass(frozen=True, slots=True)
class CalendarWindowCut:
    """The strongest selected-cohort certificate at one tested time interval."""

    left: float
    right: float
    max_selected: int
    selected_energy: float
    open_capacity: float


def _graph(predecessors, work):
    try:
        graph = {node: tuple(parents) for node, parents in predecessors.items()}
    except AttributeError as exc:
        raise TypeError('predecessors must be a mapping') from exc
    if not isinstance(work, dict) and not hasattr(work, 'keys'):
        raise TypeError('work must be a mapping')
    if graph.keys() != work.keys():
        raise ValueError('Each operation must have one work amount and known predecessors')
    if any(parent not in graph for parents in graph.values() for parent in parents):
        raise ValueError('Each operation must have known predecessors')
    if any(len(set(parents)) != len(parents) for parents in graph.values()):
        raise ValueError('An operation cannot list the same predecessor twice')
    try:
        order = tuple(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError('The operation graph must be acyclic') from exc
    return graph, order


def _pausing_flags(pausing, graph):
    if pausing is None:
        return dict.fromkeys(graph, True)
    if not hasattr(pausing, 'keys'):
        raise TypeError('pausing must be a mapping or None')
    if not pausing.keys() <= graph.keys():
        raise ValueError('pausing contains an unknown operation')
    flags = {node: pausing.get(node, True) for node in graph}
    if any(type(flag) is not bool for flag in flags.values()):
        raise TypeError('pausing values must be bool')
    return flags


def _lag_lookup(lags, graph):
    if lags is None:
        return {}
    if not hasattr(lags, 'items'):
        raise TypeError('lags must map (predecessor, successor) pairs to durations')
    edges = {(parent, node) for node, parents in graph.items() for parent in parents}
    result = {}
    for edge, value in lags.items():
        if not isinstance(edge, tuple) or len(edge) != 2 or edge not in edges:
            raise ValueError(f'Unknown lag edge: {edge!r}')
        result[edge] = work_amount(value, 'lag')
    return result


def _validate_pools(pools, graph):
    if pools is None:
        return
    if not hasattr(pools, 'values'):
        raise TypeError('pools must be a mapping')
    for operations in pools.values():
        if any(node not in graph for node in operations):
            raise ValueError('A pool contains an unknown operation')


def calendar_operation_windows(predecessors, work, lags=None, *, calendar, release, due,
                               pausing=None, pools=None) -> dict[str, CalendarOperation]:
    """Compute independent forward/backward windows on the two time clocks.

    ``lags`` maps each ``(predecessor, successor)`` edge to a nonnegative
    continuous elapsed duration.  ``pausing`` may be a partial mapping; omitted
    operations pause for the calendar by default.  ``pools`` is accepted here
    so callers can validate the same graph/pool declaration used by the cuts.
    """
    calendar = _calendar(calendar)
    graph, order = _graph(predecessors, work)
    amounts = {node: work_amount(value, f'work[{node!r}]') for node, value in work.items()}
    flags = _pausing_flags(pausing, graph)
    edge_lags = _lag_lookup(lags, graph)
    _validate_pools(pools, graph)
    release = finite_time(release, 'release')
    due = finite_time(due, 'due')

    earliest_start, earliest_finish = {}, {}
    for node in order:
        start = max(
            [release, *(earliest_finish[parent] + edge_lags.get((parent, node), 0.0)
                        for parent in graph[node])],
        )
        earliest_start[node] = start
        earliest_finish[node] = (calendar.add_work(start, amounts[node]) if flags[node]
                                 else start + amounts[node])

    successors = {node: [] for node in graph}
    for node, parents in graph.items():
        for parent in parents:
            successors[parent].append(node)
    latest_start_by_node, latest_finish = {}, {}
    for node in reversed(order):
        child_infeasible = any(
            latest_start_by_node[child] < earliest_start[child] - _TOLERANCE
            for child in successors[node]
        )
        finish = min(
            [due, *(latest_start_by_node[child] - edge_lags.get((node, child), 0.0)
                    for child in successors[node])],
        )
        start = (latest_start(calendar, finish, amounts[node]) if flags[node]
                 else finish - amounts[node])
        latest_finish[node] = finish
        if child_infeasible or finish < earliest_start[node] - _TOLERANCE or start < earliest_start[node] - _TOLERANCE:
            start = earliest_start[node] - 1.0
        latest_start_by_node[node] = start

    return {
        node: CalendarOperation(
            earliest_start[node], earliest_finish[node], latest_start_by_node[node],
            latest_finish[node], amounts[node], flags[node],
        )
        for node in graph
    }


def _cut_at(rows, operations, left, right, capacity, calendar):
    wagon_energy = []
    for windows in rows:
        energy = 0.0
        for node in operations:
            op = windows[node]
            outside = (open_overlap(calendar, op.earliest_start, left)
                       + open_overlap(calendar, right, op.latest_finish))
            energy += max(0.0, op.work - outside)
        wagon_energy.append(energy)
    ordered = sorted(wagon_energy)
    available = capacity * open_overlap(calendar, left, right)
    selected = 0
    selected_energy = 0.0
    for energy in ordered:
        if selected_energy + energy > available + _TOLERANCE:
            break
        selected_energy += energy
        selected += 1
    return CalendarWindowCut(float(left), float(right), selected, float(selected_energy), float(available))


def pooled_energy_cut(windows_by_wagon, operations_by_pool, capacity, *, calendar) -> CalendarWindowCut:
    """Bound selectable wagons by mandatory pooled open-time energy.

    Every positive-width pair of sorted earliest-start/latest-finish edges is
    tested, including intervals spanning any number of inner edges.  Operations
    on the continuous clock are rejected: elapsed time during a closure is not
    interchangeable with the open-time capacity used by this certificate.
    """
    calendar = _calendar(calendar)
    capacity = capacity_amount(capacity)
    operations = tuple(operations_by_pool)
    if len(set(operations)) != len(operations):
        raise ValueError('A pooled cut cannot contain duplicate operations')
    if not hasattr(windows_by_wagon, 'values'):
        raise TypeError('windows_by_wagon must be a mapping')
    rows = []
    for wagon, windows in windows_by_wagon.items():
        if not hasattr(windows, '__getitem__'):
            raise TypeError(f'windows for wagon {wagon!r} must be a mapping')
        try:
            selected = tuple(windows[node] for node in operations)
        except KeyError as exc:
            raise ValueError(f'Wagon {wagon!r} is missing pooled operation {exc.args[0]!r}') from exc
        if any(not isinstance(op, CalendarOperation) for op in selected):
            raise TypeError('Pooled windows must contain CalendarOperation values')
        if any(not op.pauses_for_calendar for op in selected):
            raise ValueError('Open-calendar energy cuts require every pooled operation to pause')
        rows.append(windows)

    edges = sorted({
        float(edge)
        for windows in rows
        for node in operations
        for edge in (windows[node].earliest_start, windows[node].latest_finish)
    })
    if not edges:
        return CalendarWindowCut(0.0, 0.0, len(rows), 0.0, 0.0)
    if len(edges) == 1:
        return CalendarWindowCut(edges[0], edges[0], len(rows), 0.0, 0.0)

    best = _cut_at(rows, operations, edges[0], edges[-1], capacity, calendar)
    for index, left in enumerate(edges[:-1]):
        for right in edges[index + 1:]:
            candidate = _cut_at(rows, operations, left, right, capacity, calendar)
            if candidate.max_selected < best.max_selected:
                best = candidate
    return best


def calendar_completion_bound(predecessors, work_by_wagon, *, arrivals, due_by_wagon,
                              pools, capacities, calendar, lags=None, pausing=None) -> int:
    """Return an optimistic upper bound on independently due-feasible wagons.

    Wagons are excluded only when their resource-free earliest terminal finish
    misses their due time.  Every declared pool must contain pausing operations
    exclusively; mixed or continuous-only pools raise ``ValueError`` rather
    than silently creating an unsound open-calendar cut.
    """
    calendar = _calendar(calendar)
    if not all(hasattr(value, 'keys') for value in (work_by_wagon, arrivals, due_by_wagon, pools, capacities)):
        raise TypeError('Wagon data, pools and capacities must be mappings')
    if not (work_by_wagon.keys() == arrivals.keys() == due_by_wagon.keys()):
        raise ValueError('Every wagon must have work, an arrival and a due time')
    if pools.keys() != capacities.keys():
        raise ValueError('Every pool must have exactly one capacity')
    graph, _ = _graph(
        predecessors,
        work_by_wagon[next(iter(work_by_wagon))] if work_by_wagon else dict.fromkeys(predecessors, 0),
    )
    flags = _pausing_flags(pausing, graph)
    pool_operations = {name: tuple(operations) for name, operations in pools.items()}
    _validate_pools(pool_operations, graph)
    pool_capacities = {name: capacity_amount(value) for name, value in capacities.items()}
    for operations in pool_operations.values():
        if any(not flags[node] for node in operations):
            raise ValueError('Every operation in a declared pool must pause for the calendar')

    successors = {node: [] for node in graph}
    for node, parents in graph.items():
        for parent in parents:
            successors[parent].append(node)
    terminals = tuple(node for node in graph if not successors[node])
    eligible = {}
    for wagon, work in work_by_wagon.items():
        arrival = finite_time(arrivals[wagon], f'arrival[{wagon!r}]')
        due = finite_time(due_by_wagon[wagon], f'due[{wagon!r}]')
        windows = calendar_operation_windows(
            predecessors, work, lags, calendar=calendar, release=arrival, due=due,
            pausing=pausing, pools=pool_operations,
        )
        independent_finish = max((windows[node].earliest_finish for node in terminals), default=arrival)
        if independent_finish <= due + _TOLERANCE:
            eligible[wagon] = windows

    bound = len(eligible)
    for name, operations in pool_operations.items():
        cut = pooled_energy_cut(eligible, operations, pool_capacities[name], calendar=calendar)
        bound = min(bound, cut.max_selected)
    return int(bound)
