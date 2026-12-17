"""Stage H1: mixed-clock production-ceiling integration and soundness checks."""

from itertools import combinations
from random import Random

from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.authority import OptimizationAuthority
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.production_calendar import (
    calendar_operation_windows,
    pooled_energy_cut,
)
from amr_sched.unified_runtime.production_ceiling import (
    _pooled_window,
    compute_production_ceiling_v2,
)
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar

_OPEN_POOLS = {
    'disassembly', 'bogie_disassemble', 'bogie_core', 'bogie_reassemble',
    'bogie', 'coupler', 'brake_valve', 'assembly',
}
_MIXED_SCOPE = 'mixed_clock_optimistic_necessary_condition_not_physical_acceptance'


def require(condition, message):
    """Keep checks active under ``python -O``."""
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


def _six_wagons():
    return make_workload(
        10021, waves=6, wagons_per_wave=1, wave_period_s=10800, release_jitter_s=0,
    )


def _simulated_completions(workload, hours, scale):
    session = UnifiedSession.from_preset(
        'stage-h1-calendar-integration', 'railway03_slp', preset='M2-Ext', workload=workload,
        config=RunConfig(seed=10021, fleet_size=20, horizon_s=hours * 3600),
        shift_calendar=ShiftCalendar.preset(hours), authority_level=OptimizationAuthority.A0_FIXED_STRICT,
        fixed_layout_contract=True, wheelset_device_scale=scale,
    )
    session.step_to(hours * 3600)
    return sum(
        wagon.completed_s is not None and wagon.completed_s <= hours * 3600
        for wagon in session._engine.wagons.values()
    )


def test_legacy_default_parity_and_explicit_mode_validation():
    workload = _six_wagons()
    default = compute_production_ceiling_v2('railway03_slp', workload, shift_hours=16)
    explicit = compute_production_ceiling_v2(
        'railway03_slp', workload, shift_hours=16, calendar_mode='continuous_legacy',
    )
    require(default == explicit, 'Explicit continuous_legacy changed any legacy report field')
    require(default.calendar_mode == 'continuous_legacy', 'Wrong default calendar mode')
    require(default.certificate_scope == 'continuous_relaxed_necessary_condition', 'Wrong legacy certificate scope')
    require(default.open_pool_cuts == {}, 'Legacy mode unexpectedly emitted open-calendar cuts')
    require(default.elapsed_pools_excluded_from_open_cut == (), 'Legacy mode emitted mixed-clock exclusions')
    require_raises(
        ValueError,
        lambda: compute_production_ceiling_v2(
            'railway03_slp', workload, shift_hours=16, calendar_mode='invalid',
        ),
        'Invalid calendar_mode must raise ValueError even under -O',
    )


def test_24_hour_calendar_recovers_continuous_finish_and_individual_deadline_count():
    workload = _six_wagons()
    legacy = compute_production_ceiling_v2('railway03_slp', workload, shift_hours=24)
    mixed = compute_production_ceiling_v2(
        'railway03_slp', workload, shift_hours=24, calendar_mode='mixed_clock_calendar',
    )
    require(mixed.min_finish_s.keys() == legacy.min_finish_s.keys(), '24h cohort changed')
    for wagon, finish in legacy.min_finish_s.items():
        require(abs(mixed.min_finish_s[wagon] - finish) <= 1e-6,
                f'24h finish mismatch for wagon {wagon}: {mixed.min_finish_s[wagon]} != {finish}')
    require(mixed.individually_feasible_3h_count == legacy.individually_feasible_3h_count,
            '24h individually feasible 3h count changed')
    require(mixed.provably_unreachable_3h_wagons == legacy.provably_unreachable_3h_wagons,
            '24h unreachable wagon set changed')
    require(mixed.certificate_scope == _MIXED_SCOPE, 'Mixed certificate overclaims physical acceptance')


def test_partial_calendars_split_pools_and_dominate_real_m2_ext_completions():
    workload = _six_wagons()
    for hours in (8, 16):
        for scale in (1.0, 1.35):
            report = compute_production_ceiling_v2(
                'railway03_slp', workload, shift_hours=hours, wheelset_device_scale=scale,
                calendar_mode='mixed_clock_calendar',
            )
            elapsed = set(report.elapsed_pools_excluded_from_open_cut)
            require('wheelset' in elapsed, f'{hours}h/{scale}: whole wheelset pool was not excluded')
            device_pools = {pool for pool in report.pool_capacities if pool.startswith('wheelset:')}
            require(device_pools and device_pools <= elapsed,
                    f'{hours}h/{scale}: a continuous device pool was not excluded')
            require(set(report.open_pool_cuts) == _OPEN_POOLS,
                    f'{hours}h/{scale}: open cuts are not exactly the resumable RF pools')
            require(not (_OPEN_POOLS & elapsed), f'{hours}h/{scale}: open/elapsed pool sets overlap')
            for pool, cut in report.open_pool_cuts.items():
                require(report.shift_window_cuts[pool] == cut,
                        f'{hours}h/{scale}: open_pool_cuts disagrees with shift_window_cuts for {pool}')
                require(len(cut) == 3 and 0 <= cut[2] <= len(report.exogenous_arrivals),
                        f'{hours}h/{scale}: incoherent open cut for {pool}: {cut}')
            simulated = _simulated_completions(workload, hours, scale)
            require(simulated <= report.max_completed_wagons_ub,
                    f'{hours}h/{scale}: simulated {simulated} > bound {report.max_completed_wagons_ub}')
            require(0 <= report.max_within_3h_from_arrival_ub <= report.individually_feasible_3h_count,
                    f'{hours}h/{scale}: incoherent 3h bound')


def _tick_open(calendar, tick):
    offset = (tick - calendar.epoch_s) % 86400
    return any(left <= offset < right for left, right in calendar.intervals)


def _operation_occupancy(calendar, start, work, pausing, due):
    if work == 0:
        return start, ()
    if not pausing:
        return start + work, tuple(range(start, start + work))
    ticks = []
    tick = start
    while tick <= due and len(ticks) < work:
        if _tick_open(calendar, tick):
            ticks.append(tick)
        tick += 1
    return (tick, tuple(ticks)) if len(ticks) == work else (due + 1, ())


def _exact_subset_feasible(selected, instance):
    """Independent exhaustive integer-tick placement on both time clocks."""
    predecessors = instance['predecessors']
    remaining = set(predecessors)
    order = []
    while remaining:
        ready = sorted(node for node in remaining if all(p not in remaining for p in predecessors[node]))
        order.extend(ready)
        remaining.difference_update(ready)
    placements = [(wagon, node) for wagon in sorted(selected) for node in order]
    pool_names = sorted(instance['pools'])
    operation_pool = {
        node: pool for pool in pool_names for node in instance['pools'][pool]
    }
    horizon = max((instance['due_by_wagon'][wagon] for wagon in selected), default=0)
    occupancy = {pool: [0] * (horizon + 1) for pool in pool_names}
    finishes = {}

    def place(index):
        if index == len(placements):
            return True
        wagon, node = placements[index]
        lower = max(
            [instance['arrivals'][wagon], *(
                finishes[wagon, parent] + instance['lags'].get((parent, node), 0)
                for parent in predecessors[node]
            )],
        )
        due = instance['due_by_wagon'][wagon]
        work = instance['work_by_wagon'][wagon][node]
        pausing = instance['pausing'].get(node, True)
        pool = operation_pool.get(node)
        for start in range(lower, due + 1):
            finish, ticks = _operation_occupancy(instance['calendar'], start, work, pausing, due)
            if finish > due:
                break
            if pool is not None and any(
                    occupancy[pool][tick] >= instance['capacities'][pool] for tick in ticks):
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


def _exact_maximum(instance):
    wagons = tuple(
        wagon for wagon in sorted(instance['work_by_wagon'])
        if _exact_subset_feasible((wagon,), instance)
    )
    for size in range(len(wagons), -1, -1):
        for selected in combinations(wagons, size):
            if _exact_subset_feasible(selected, instance):
                return size
    return 0


def _optimistic_synthetic_bound(instance):
    """Apply open cuts only to pausing work and elapsed cuts to device pools."""
    eligible = {}
    elapsed_rows = {node: [] for node in instance['predecessors'] if not instance['pausing'][node]}
    successors = {node: [] for node in instance['predecessors']}
    for node, parents in instance['predecessors'].items():
        for parent in parents:
            successors[parent].append(node)
    terminals = tuple(node for node, children in successors.items() if not children)
    for wagon, work in instance['work_by_wagon'].items():
        windows = calendar_operation_windows(
            instance['predecessors'], work, instance['lags'], calendar=instance['calendar'],
            release=instance['arrivals'][wagon], due=instance['due_by_wagon'][wagon],
            pausing=instance['pausing'], pools={'open': instance['pools']['open']},
        )
        if max(windows[node].earliest_finish for node in terminals) <= instance['due_by_wagon'][wagon] + 1e-7:
            eligible[wagon] = windows
            for node in elapsed_rows:
                op = windows[node]
                elapsed_rows[node].append(((op.earliest_start, op.latest_finish, op.work),))
    open_cut = pooled_energy_cut(
        eligible, instance['pools']['open'], instance['capacities']['open'], calendar=instance['calendar'],
    )
    elapsed_bounds = [
        _pooled_window(rows, instance['capacities'][f'elapsed:{node}'])[2]
        for node, rows in elapsed_rows.items()
    ]
    return min(len(eligible), open_cut.max_selected, *elapsed_bounds)


def _synthetic_case(case):
    rng = Random(910_501 + case)
    shapes = (
        {'a': (), 'elapsed': ('a',), 'join': ('elapsed',)},
        {'a': (), 'b': ('a',), 'elapsed': ('a',), 'join': ('b', 'elapsed')},
        {'a': (), 'elapsed': ('a',), 'nested': ('elapsed',), 'b': ('a',), 'join': ('nested', 'b')},
    )
    predecessors = shapes[case % len(shapes)]
    calendars = (
        ShiftCalendar(((0, 6), (12, 19))),
        ShiftCalendar(((0, 4), (8, 14), (20, 26))),
        ShiftCalendar(((0, 4), (9, 15)), epoch_s=-86391),
        ShiftCalendar(((0, 10), (15, 22))),
    )
    wagons = tuple(range(3 if case % 4 == 0 else 2))
    pausing = {node: node != 'elapsed' for node in predecessors}
    pools = {'open': tuple(node for node in predecessors if pausing[node])}
    capacities = {'open': 2 if len(wagons) == 3 else 1 + int(case % 3 == 0)}
    for node in predecessors:
        if not pausing[node]:
            pools[f'elapsed:{node}'] = (node,)
            capacities[f'elapsed:{node}'] = 1
    return {
        'predecessors': predecessors,
        'work_by_wagon': {wagon: {node: rng.randrange(4) for node in predecessors} for wagon in wagons},
        'arrivals': {wagon: rng.randrange(19) for wagon in wagons},
        'due_by_wagon': {wagon: rng.randrange(25, 34) for wagon in wagons},
        'lags': {
            (parent, node): rng.randrange(4)
            for node, parents in predecessors.items() for parent in parents
        },
        'pausing': pausing,
        'pools': pools,
        'capacities': capacities,
        'calendar': calendars[case % len(calendars)],
    }


def test_12_synthetic_mixed_clock_cases_dominate_independent_exact_enumerator():
    for case in range(12):
        instance = _synthetic_case(case)
        exact = _exact_maximum(instance)
        bound = _optimistic_synthetic_bound(instance)
        require(exact <= bound,
                f'Synthetic case {case}: exact {exact} > optimistic bound {bound}; {instance!r}')
        require(0 <= bound <= len(instance['work_by_wagon']),
                f'Synthetic case {case}: bound outside cohort range')


def test_workshop_f_16_hour_50_wagon_bounds_are_coherent():
    workload = build_release_workload(10021, daily_wagons=50)
    legacy = compute_production_ceiling_v2('Workshop-F', workload, shift_hours=16, fleet_size=100)
    mixed = compute_production_ceiling_v2(
        'Workshop-F', workload, shift_hours=16, fleet_size=100, calendar_mode='mixed_clock_calendar',
    )
    for report in (legacy, mixed):
        cohort_size = len(report.exogenous_arrivals)
        require(0 <= report.max_completed_wagons_ub <= cohort_size, 'Workshop-F completion bound is incoherent')
        require(0 <= report.max_within_3h_from_arrival_ub <= report.individually_feasible_3h_count <= cohort_size,
                'Workshop-F deadline bounds are incoherent')
        require(all(0 <= cut[2] <= cohort_size for cut in report.shift_window_cuts.values()),
                'Workshop-F shift cut is incoherent')
    require(set(mixed.open_pool_cuts) == _OPEN_POOLS, 'Workshop-F open pool split is wrong')
    require('wheelset' in mixed.elapsed_pools_excluded_from_open_cut,
            'Workshop-F continuous wheelset route received an open cut')
