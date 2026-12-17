"""Stage H0: independent integer-tick verification of mixed-calendar bounds."""

from itertools import combinations
from random import Random

from amr_sched.unified_runtime.production_calendar import (
    CALENDAR_CERTIFICATE_SCOPE,
    CALENDAR_GRAPH_CONTRACT,
    CalendarOperation,
    calendar_completion_bound,
    calendar_operation_windows,
    latest_start,
    open_overlap,
    pooled_energy_cut,
)
from amr_sched.unified_runtime.shift_takt import DAY_S, ShiftCalendar


def require(condition, message):
    """Keep every test check active when Python runs with ``-O``."""
    if not condition:
        raise AssertionError(message)


def require_raises(exception_type, callback, message):
    try:
        callback()
    except exception_type:
        return
    except Exception as exc:
        raise AssertionError(f'{message}: wrong exception {exc!r}') from exc
    raise AssertionError(f'{message}: no exception raised')


def _tick_open(calendar, tick):
    """Independent calendar membership; deliberately no production math calls."""
    offset = (tick - calendar.epoch_s) % 86_400
    return any(left <= offset < right for left, right in calendar.intervals)


def _operation_occupancy(calendar, start, work, pausing, limit):
    """Return independent finish and occupied ticks for one candidate start."""
    if work == 0:
        return start, ()
    if not pausing:
        return start + work, tuple(range(start, start + work))
    occupied = []
    tick = start
    while tick <= limit and len(occupied) < work:
        if _tick_open(calendar, tick):
            occupied.append(tick)
        tick += 1
    if len(occupied) != work:
        return limit + 1, ()
    return tick, tuple(occupied)


def _exact_subset_feasible(selected, predecessors, work_by_wagon, arrivals, due_by_wagon,
                           pools, capacities, calendar, lags, pausing):
    """Exhaustively place starts in a fixed topological order.

    Fixing a topological placement order does not remove schedules: predecessor
    finish bounds are known when each operation is placed, while already placed
    occupancy can always be worked around by later operations.  Occupancy is
    global to a pool, so two operations of one wagon cannot share one bay tick.
    """
    remaining = set(predecessors)
    order = []
    while remaining:
        ready = sorted(node for node in remaining if all(p not in remaining for p in predecessors[node]))
        if not ready:
            raise ValueError('The exact oracle requires a DAG')
        order.extend(ready)
        remaining.difference_update(ready)

    wagon_order = sorted(selected, key=repr)
    placements = [(wagon, node) for wagon in wagon_order for node in order]
    pool_names = sorted(pools, key=repr)
    pool_index = {name: index for index, name in enumerate(pool_names)}
    operation_pool = {
        node: pool_index[name]
        for name in pool_names
        for node in pools[name]
    }
    horizon = max((due_by_wagon[wagon] for wagon in selected), default=0)
    occupancy = [[0] * (horizon + 1) for _ in pool_names]
    limits = [capacities[name] for name in pool_names]
    finishes = {}

    def place(index):
        if index == len(placements):
            return True
        wagon, node = placements[index]
        lower = max(
            [arrivals[wagon], *(finishes[wagon, parent] + lags.get((parent, node), 0)
                               for parent in predecessors[node])],
        )
        due = due_by_wagon[wagon]
        work = work_by_wagon[wagon][node]
        pauses = pausing.get(node, True)
        pool = operation_pool.get(node)
        for start in range(lower, due + 1):
            finish, ticks = _operation_occupancy(calendar, start, work, pauses, due)
            if finish > due:
                break
            if pool is not None and any(occupancy[pool][tick] >= limits[pool] for tick in ticks):
                continue
            if pool is not None:
                for tick in ticks:
                    occupancy[pool][tick] += 1
            finishes[wagon, node] = finish
            if place(index + 1):
                return True
            del finishes[wagon, node]
            if pool is not None:
                for tick in ticks:
                    occupancy[pool][tick] -= 1
        return False

    return place(0)


def exact_max_feasible_completions(predecessors, work_by_wagon, *, arrivals, due_by_wagon,
                                   pools, capacities, calendar, lags=None, pausing=None):
    """Independent exact integer-tick optimum, including empty-milestone DAGs."""
    lags = {} if lags is None else lags
    pausing = {} if pausing is None else pausing
    wagons = tuple(
        wagon for wagon in sorted(work_by_wagon, key=repr)
        if _exact_subset_feasible(
            (wagon,), predecessors, work_by_wagon, arrivals, due_by_wagon,
            pools, capacities, calendar, lags, pausing,
        )
    )
    for size in range(len(wagons), -1, -1):
        for selected in combinations(wagons, size):
            if _exact_subset_feasible(
                    selected, predecessors, work_by_wagon, arrivals, due_by_wagon,
                    pools, capacities, calendar, lags, pausing):
                return size
    return 0


def test_contract_and_open_overlap_empty_closure_and_negative_spans():
    require(CALENDAR_GRAPH_CONTRACT == 'stage-h-mixed-clock-resumable-work-continuous-lag-v1',
            'Unexpected mixed-clock graph contract')
    require(CALENDAR_CERTIFICATE_SCOPE == 'optimistic_necessary_condition_not_physical_acceptance',
            'The certificate must not claim physical acceptance')
    calendar = ShiftCalendar(((0, 10),))
    require(open_overlap(calendar, 8, 8) == 0.0, 'Empty overlap must be zero')
    require(open_overlap(calendar, 12, 8) == 0.0, 'Reversed overlap must be zero')
    require(open_overlap(calendar, 8, 12) == 2.0, 'Closing boundary overlap is wrong')
    require(open_overlap(calendar, 10, DAY_S + 2) == 2.0, 'Closure/resume overlap is wrong')
    require(open_overlap(calendar, -DAY_S + 8, 2) == 4.0, 'Negative-day overlap is wrong')
    require(open_overlap(calendar, -2 * DAY_S - 20, 2 * DAY_S + 2) == 42.0,
            'Bulk multi-day overlap is wrong')


def test_latest_start_pause_resume_finish_at_close_and_large_negative_days():
    calendar = ShiftCalendar(((0, 10),))
    require(calendar.add_work(8, 2) == 10, 'Setup must finish exactly at close')
    require(latest_start(calendar, 10, 2) == 8, 'Finish-at-close inverse failed')
    require(calendar.add_work(8, 4) == DAY_S + 2, 'Setup must pause and resume')
    require(latest_start(calendar, DAY_S + 2, 4) == 8, 'Pause/resume inverse failed')
    require(latest_start(calendar, 15, 2) == 8, 'Closure deadline must use the preceding close')
    require(latest_start(calendar, 5, 2) == 3, 'Open-time inverse failed')
    require(latest_start(calendar, 25, 0) == 25, 'Zero milestone moved inside a closure')
    require(latest_start(calendar, -5, 2) == -DAY_S + 8, 'Negative closure inverse failed')
    negative_start = latest_start(calendar, -DAY_S - 5, 2)
    require(calendar.add_work(negative_start, 2) <= -DAY_S - 5,
            'Negative inverse does not finish by its deadline')
    distant_finish = 300 * DAY_S + 10
    require(latest_start(calendar, distant_finish, 3010) == 0,
            'Backward inverse did not skip full days arithmetically')
    require(calendar.add_work(0, 3010) == distant_finish, 'Large forward inverse identity failed')


def test_release_in_closure_and_zero_duration_milestone_dag():
    calendar = ShiftCalendar(((0, 10),))
    windows = calendar_operation_windows(
        {'a': ()}, {'a': 2}, calendar=calendar, release=20, due=DAY_S + 2,
    )
    require(windows['a'].earliest_start == 20, 'Release timestamp itself must be retained')
    require(windows['a'].earliest_finish == DAY_S + 2, 'Closed release did not resume')
    require(windows['a'].latest_start == DAY_S, 'Backward closed release window is wrong')

    graph = {'root': (), 'left': ('root',), 'right': ('root',), 'join': ('left', 'right')}
    milestones = calendar_operation_windows(
        graph, dict.fromkeys(graph, 0), {('root', 'left'): 2}, calendar=calendar,
        release=20, due=22,
    )
    require(all(op.earliest_start == op.earliest_finish for op in milestones.values()),
            'Zero work must not consume time')
    require(milestones['left'].earliest_start == 22, 'Zero milestone ignored a continuous lag')
    require(milestones['left'].latest_start == 22, 'Zero milestone backward window is wrong')
    require(milestones['root'].latest_start == 20, 'Zero root acquired a fictitious prior-day window')


def test_parallel_predecessor_join_with_continuous_lags_crossing_closure():
    calendar = ShiftCalendar(((0, 10),))
    graph = {'a': (), 'b': (), 'join': ('a', 'b')}
    lags = {('a', 'join'): 20, ('b', 'join'): 2}
    windows = calendar_operation_windows(
        graph, {'a': 2, 'b': 4, 'join': 2}, lags,
        calendar=calendar, release=6, due=DAY_S + 2,
    )
    require(windows['a'].earliest_finish == 8 and windows['b'].earliest_finish == 10,
            'Parallel predecessors were serialized')
    require(windows['join'].earliest_start == 28, 'Join did not use the maximum lagged finish')
    require(windows['join'].earliest_finish == DAY_S + 2, 'Join did not pause across closure')
    require(windows['a'].latest_start == 8, 'Continuous lag/backward closure interaction is wrong')
    require(windows['b'].latest_start == 6, 'Independent successor backward window is wrong')


def test_exact_oracle_rejects_intra_wagon_overlap_and_admits_two_bays():
    graph = {'a': (), 'b': (), 'join': ('a', 'b')}
    work = {0: {'a': 4, 'b': 4, 'join': 0}}
    arguments = dict(
        predecessors=graph, work_by_wagon=work, arrivals={0: 0}, due_by_wagon={0: 6},
        pools={'bay': ('a', 'b')}, calendar=ShiftCalendar.preset(24), pausing=None,
    )
    one = exact_max_feasible_completions(**arguments, capacities={'bay': 1})
    two = exact_max_feasible_completions(**arguments, capacities={'bay': 2})
    require(one == 0, 'Exact oracle allowed same-wagon self-overlap on one bay')
    require(two == 1, 'Exact oracle failed to admit parallel work on two bays')
    require(calendar_completion_bound(**arguments, capacities={'bay': 1}) == 0,
            'One-bay energetic bound did not exclude the infeasible wagon')
    require(calendar_completion_bound(**arguments, capacities={'bay': 2}) == 1,
            'Two-bay energetic bound rejected parallel admission')


def test_multi_edge_spanning_cut_is_strictly_tighter_than_adjacent_only():
    calendar = ShiftCalendar.preset(24)
    rows = ((0, 4, 2), (0, 4, 3), (2, 7, 2))
    windows = {
        wagon: {
            'op': CalendarOperation(start, start + work, finish - work, finish, work),
        }
        for wagon, (start, finish, work) in enumerate(rows)
    }
    cut = pooled_energy_cut(windows, ('op',), 1, calendar=calendar)
    require(cut.max_selected == 2, 'Spanning energetic cut missed the two-wagon bound')
    require((cut.left, cut.right) == (0.0, 4.0), 'Wrong multi-edge interval selected')
    require(cut.selected_energy == 2.0 and cut.open_capacity == 4.0,
            'Selected prefix energy/open capacity does not reconcile')

    # Independent continuous-time recomputation of adjacent intervals only.
    adjacent_bounds = []
    edges = sorted({edge for start, finish, work in rows for edge in (start, finish)})
    for left, right in zip(edges, edges[1:]):
        energies = sorted(
            max(0, work - max(0, min(left, finish) - start) - max(0, finish - max(right, start)))
            for start, finish, work in rows
        )
        total = 0
        selected = 0
        for energy in energies:
            if total + energy > right - left + 1e-7:
                break
            total += energy
            selected += 1
        adjacent_bounds.append(selected)
    require(min(adjacent_bounds) == 3, 'The fixture no longer defeats adjacent-only cuts')


def test_non_pausing_pool_rejection_and_terminal_only_exclusion():
    calendar = ShiftCalendar.preset(24)
    continuous = CalendarOperation(0, 3, 2, 5, 3, False)
    require(pooled_energy_cut({0: {}}, (), 1, calendar=calendar).max_selected == 1,
            'An empty pool must not constrain the cohort')
    require_raises(
        ValueError,
        lambda: pooled_energy_cut({0: {'op': continuous}}, ('op',), 1, calendar=calendar),
        'Continuous operation received an open-calendar cut',
    )
    graph = {'open': (), 'elapsed': ('open',)}
    require_raises(
        ValueError,
        lambda: calendar_completion_bound(
            graph, {0: {'open': 1, 'elapsed': 1}}, arrivals={0: 0}, due_by_wagon={0: 5},
            pools={'mixed': ('open', 'elapsed')}, capacities={'mixed': 1}, calendar=calendar,
            pausing={'elapsed': False},
        ),
        'Mixed pool was not rejected',
    )
    bound = calendar_completion_bound(
        {'op': ()}, {0: {'op': 2}, 1: {'op': 2}}, arrivals={0: 0, 1: 0},
        due_by_wagon={0: 4, 1: 1}, pools={'bay': ('op',)}, capacities={'bay': 10},
        calendar=calendar,
    )
    require(bound == 1, 'Independent terminal deadline miss was not excluded exactly once')
    require(calendar_completion_bound(
        {'op': ()}, {}, arrivals={}, due_by_wagon={}, pools={'bay': ('op',)},
        capacities={'bay': 1}, calendar=calendar,
    ) == 0, 'Empty cohort must have a zero bound')


def test_24_hour_calendar_recovers_continuous_formulas():
    calendar = ShiftCalendar.preset(24)
    graph = {'a': (), 'b': ('a',)}
    for pausing in (None, {'a': False, 'b': False}):
        windows = calendar_operation_windows(
            graph, {'a': 5, 'b': 7}, {('a', 'b'): 3}, calendar=calendar,
            release=10, due=100, pausing=pausing,
        )
        require((windows['a'].earliest_start, windows['a'].earliest_finish) == (10, 15),
                '24h forward start/finish differs from continuous time')
        require((windows['b'].earliest_start, windows['b'].earliest_finish) == (18, 25),
                '24h continuous lag recovery failed')
        require((windows['b'].latest_start, windows['b'].latest_finish) == (93, 100),
                '24h terminal backward window differs from continuous time')
        require((windows['a'].latest_start, windows['a'].latest_finish) == (85, 90),
                '24h predecessor backward window differs from continuous time')
    require(open_overlap(calendar, -100, 250) == 350, '24h open overlap is not elapsed time')
    for finish in (-20, 0, 7, 100):
        for work in (0, 1, 12):
            require(latest_start(calendar, finish, work) == finish - work,
                    '24h backward inverse differs from subtraction')


def _random_instance(case):
    rng = Random(741_203 + case)
    shapes = (
        {'a': (), 'b': ('a',), 'c': ('b',)},
        {'a': (), 'b': ('a',), 'c': ('a',), 'join': ('b', 'c')},
        {'a': (), 'b': ('a',), 'c': ('a',), 'nested': ('b',), 'join': ('c', 'nested')},
    )
    predecessors = shapes[case % len(shapes)]
    calendars = (
        ShiftCalendar.preset(24),
        ShiftCalendar(((0, 6), (12, 19))),
        ShiftCalendar(((0, 4), (8, 14), (20, 26))),
        ShiftCalendar(((0, 4), (9, 15)), epoch_s=-86_391),
        ShiftCalendar(((0, 10), (15, 22))),
    )
    calendar = calendars[case % len(calendars)]
    wagon_count = 2 + (case % 4 == 0)
    wagons = tuple(range(wagon_count))
    work = {
        wagon: {node: rng.randrange(4) for node in predecessors}
        for wagon in wagons
    }
    arrivals = {wagon: rng.randrange(8) for wagon in wagons}
    dues = {wagon: rng.randrange(24, 31) for wagon in wagons}
    lags = {
        (parent, node): rng.randrange(4)
        for node, parents in predecessors.items()
        for parent in parents
    }
    pausing = {node: rng.random() < 0.8 for node in predecessors}
    pausing[next(iter(predecessors))] = True
    pooled_operations = tuple(node for node in predecessors if pausing[node])
    pools = {'open-pool': pooled_operations}
    capacities = {'open-pool': 2 if wagon_count == 3 else 1 + (case % 5 == 0)}
    return dict(
        predecessors=predecessors, work_by_wagon=work, arrivals=arrivals, due_by_wagon=dues,
        pools=pools, capacities=capacities, calendar=calendar, lags=lags, pausing=pausing,
    )


def test_80_seeded_instances_match_independent_exact_oracle_soundness():
    checked = 0
    for case in range(80):
        instance = _random_instance(case)
        exact = exact_max_feasible_completions(**instance)
        bound = calendar_completion_bound(**instance)
        require(bound >= exact, f'Exact-oracle soundness failed on case {case}: {exact} > {bound}; {instance!r}')
        require(0 <= bound <= len(instance['work_by_wagon']),
                f'Bound outside cohort range on case {case}: {bound}')
        checked += 1
    require(checked == 80, 'The differential campaign did not execute all 80 seeded instances')
