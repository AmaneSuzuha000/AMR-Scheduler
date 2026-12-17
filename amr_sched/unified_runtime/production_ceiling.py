"""Clairvoyant finite-window production ceilings for the strict A0 M2-Ext shop."""

from dataclasses import dataclass, field
from math import floor, isfinite
from typing import Literal

import numpy as np

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.simulator import RunConfig
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES

from .authority import OptimizationAuthority
from .fixed_layout_capacity import FixedLayoutCapacityAnalyzer, ODDemand
from .integrated_model import BOGIE_BLOCKS
from .production_calendar import calendar_operation_windows, pooled_energy_cut
from .session import UnifiedSession
from .shift_takt import ShiftCalendar


@dataclass(frozen=True)
class ProductionCeilingReport:
    """Report cohort bounds and their independent finite-window certificates."""

    exogenous_arrivals: dict[int, float]
    single_wagon_min_turnaround_s: dict[int, float]
    bay_capacity_max_completed: int
    trunk_capacity_max_completed: int
    max_completed_wagons_ub: int
    max_within_3h_from_arrival_ub: int
    bay_cuts: dict[str, int]
    trunk_cuts: dict[str, int]
    trunk_minimum_work_s: dict[str, tuple[float, float]]
    deadline_window_cuts: dict[str, tuple[float, float, int]]
    shift_hours: int
    deadline_s: float


_TRIPS = (
    ('bogie', 'disassembly', 'bogie'), ('wheelset', 'bogie', 'wheelset'), ('wheelset', 'wheelset', 'bogie'),
    ('bogie', 'bogie', 'assembly'), ('coupler', 'disassembly', 'coupler'), ('coupler', 'coupler', 'assembly'),
    ('brake_valve', 'disassembly', 'brake_valve'), ('brake_valve', 'brake_valve', 'assembly'),
)
_PREDECESSORS = {
    'disassembly': (), 'bogie_out': ('disassembly',), 'bogie_disassemble': ('bogie_out',),
    'bogie_core': ('bogie_disassemble',), 'wheelset_out': ('bogie_disassemble',), 'wheelset': ('wheelset_out',),
    'wheelset_back': ('wheelset',), 'bogie_reassemble': ('bogie_core', 'wheelset_back'),
    'bogie_back': ('bogie_reassemble',), 'coupler_out': ('disassembly',), 'coupler': ('coupler_out',),
    'coupler_back': ('coupler',), 'brake_valve_out': ('disassembly',), 'brake_valve': ('brake_valve_out',),
    'brake_valve_back': ('brake_valve',), 'assembly': ('bogie_back', 'coupler_back', 'brake_valve_back'),
}
_ROAD = ('bogie_out', 'wheelset_out', 'wheelset_back', 'bogie_back', 'coupler_out', 'coupler_back',
         'brake_valve_out', 'brake_valve_back')
_BAYS = tuple(op for op in _PREDECESSORS if op not in _ROAD)


def _longest_sides(work):
    earliest, tail = {}, dict.fromkeys(work, 0.)
    for op, parents in _PREDECESSORS.items():
        earliest[op] = max((earliest[parent] + work[parent] for parent in parents), default=0.)
    for op in reversed(_PREDECESSORS):
        for parent in _PREDECESSORS[op]:
            tail[parent] = max(tail[parent], work[op] + tail[op])
    return earliest, tail


def _deadline_window(rows, capacity):
    """Apply energetic cuts to optimistic operation windows for any selected subset."""
    if not rows:
        return 0., 0., 0
    release, latest, work = np.array(rows, dtype=float).T
    edges = np.unique(np.concatenate((release, latest)))
    best = (float(edges[0]), float(edges[-1]), len(rows))
    for i, left in enumerate(edges[:-1]):
        right = edges[i + 1:]
        # Mandatory processor-time within the tested window after assigning
        # as much of each job's work as possible to times outside it.
        before = np.maximum(0., np.minimum(left, latest) - release)
        after = np.maximum(0., latest - np.maximum(right[:, None], release))
        energy = np.maximum(0., work - before - after)
        lightest = np.cumsum(np.sort(energy, axis=1), axis=1)
        budget = capacity * (right - left)
        bounds = np.count_nonzero(lightest <= budget[:, None] + 1e-7, axis=1)
        best_index = int(np.argmin(bounds))
        if bounds[best_index] < best[2]:
            best = float(left), float(right[best_index]), int(bounds[best_index])
    return best


def compute_production_ceiling(spec, workload, *, shift_hours, bay_capacities_override=None, fleet_size=20,
                               repair_class_mix='standard', seed=10021, deadline_s=10800, wagon_class_overrides=None) -> ProductionCeilingReport:
    """Bound completions for the same half-open arrival cohort as the production score.

    Instantiate the strict M2-Ext plant to resolve its authored graph, locks,
    process times and parallel slots. No events are executed. Nominal work,
    independent shortest loaded legs and relaxed availability ignore rework,
    empty tours, resource precedence conflicts and dispatch decisions.

    Shift cuts count only work mandatory for an assembly completed by shift end.
    Deadline cuts allow service past shift end up to each arrival's own deadline.
    """
    if not isfinite(deadline_s) or deadline_s <= 0:
        raise ValueError('Arrival deadline must be finite and positive')
    shift = ShiftCalendar.preset(shift_hours)
    horizon = shift_hours * 3600
    session = UnifiedSession.from_preset(
        'production-ceiling', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet_size, horizon_s=horizon + deadline_s), shift_calendar=shift,
        authority_level=OptimizationAuthority.A0_FIXED_STRICT, fixed_layout_contract=True,
        bay_capacities_override=bay_capacities_override, repair_class_mix=repair_class_mix,
        wagon_class_overrides=wagon_class_overrides,
    )
    engine = session._engine
    cohort = {wid: arrival for wid, arrival in engine._exogenous_arrivals.items() if 0 <= arrival < horizon}
    spec = engine._fixed_layout_spec
    sites = engine.topology.facilities
    demands = tuple(ODDemand(sites[a], sites[b], component=component) for component, a, b in _TRIPS)
    travel, lock_work = FixedLayoutCapacityAnalyzer().mandatory_loaded_cuts(spec, demands, runtime=engine)
    trunk_cuts = {resource: floor(capacity * horizon / seconds + 1e-9)
                  for resource, (capacity, seconds) in lock_work.items()}
    capacities = {op: len(sites[engine._bogie_bay_aliases.get(op, op)]) * engine._bay_capacities.get(op, 1)
                  for op in _BAYS}
    # The wheelset branch is a serial device route with independent station
    # slots. Pool all mandatory device bay-seconds into one optimistic cut.
    devices = {stage['id']: session._wheelset_device_work(stage['id']) for stage in FULL_STAGES}
    capacities['wheelset'] = sum(len(session._whole_line.runtime.bays[device]) for device in devices)
    minimum_turn = {}
    finite_work = {op: [] for op in _BAYS}
    deadline_work = {op: [] for op in _BAYS}
    for wid, arrival in cohort.items():
        wagon = engine.wagons[wid]
        work = {op: engine._duration(wagon, op, nominal=True) for op in _BAYS}
        work['wheelset'] = sum(engine.wheelset_device_time(wid, seconds) if engine.integrated_config.class_enabled
                               else seconds for seconds in devices.values())
        work.update(zip(_ROAD, travel))
        before, after = _longest_sides(work)
        minimum = before['assembly'] + work['assembly']
        minimum_turn[wid] = float(minimum)
        for op in _BAYS:
            if arrival + minimum <= horizon + 1e-7:
                finite_work[op].append(work[op])
            if minimum <= deadline_s + 1e-7:
                deadline_work[op].append((arrival + before[op], arrival + deadline_s - after[op], work[op]))
    bay_cuts = {op: int(np.count_nonzero(np.cumsum(sorted(finite_work[op])) <= capacities[op] * horizon + 1e-7))
                for op in _BAYS}
    windows = {op: _deadline_window(deadline_work[op], capacities[op]) for op in _BAYS}
    bay_bound = min(bay_cuts.values(), default=len(cohort))
    trunk_bound = min(trunk_cuts.values(), default=len(cohort))
    return ProductionCeilingReport(
        cohort, minimum_turn, bay_bound, trunk_bound, min(len(cohort), bay_bound, trunk_bound),
        min(w[2] for w in windows.values()), bay_cuts, trunk_cuts, lock_work, windows, shift_hours, deadline_s,
    )


@dataclass(frozen=True)
class ProductionCeilingV2Report:
    """Certified retrospective cohort bounds and the per-wagon lower bounds."""

    scope: str
    exogenous_arrivals: dict[int, float]
    min_finish_s: dict[int, float]
    critical_path_min_duration_s: dict[int, float]
    mandatory_operation_work_s: dict[int, dict[str, float]]
    realized_rework: dict[int, tuple[str, ...]]
    individually_feasible_3h_count: int
    provably_unreachable_3h_wagons: tuple[int, ...]
    max_completed_wagons_ub: int
    max_within_3h_from_arrival_ub: int
    pool_capacities: dict[str, int]
    shift_window_cuts: dict[str, tuple[float, float, int]]
    deadline_window_cuts: dict[str, tuple[float, float, int]]
    trunk_cuts: dict[str, int]
    shift_hours: int


    calendar_mode: str = 'continuous_legacy'
    certificate_scope: str = 'continuous_relaxed_necessary_condition'
    open_pool_cuts: dict[str, tuple[float, float, int]] = field(default_factory=dict)
    elapsed_pools_excluded_from_open_cut: tuple[str, ...] = ()


def _pooled_window(rows, capacity):
    """Sum each wagon's mandatory energy across its operations in this pool."""
    if not rows:
        return 0., 0., 0
    release, latest, work = np.array(rows, dtype=float).transpose(2, 0, 1)
    if work.shape[1] == 1:
        return _deadline_window([wagon[0] for wagon in rows], capacity)
    edges = np.unique(np.concatenate((release.ravel(), latest.ravel())))
    best = float(edges[0]), float(edges[-1]), len(rows)
    for i, left in enumerate(edges[:-1]):
        right = edges[i + 1:]
        before = np.maximum(0., np.minimum(left, latest) - release)
        after = np.maximum(0., latest - np.maximum(right[:, None, None], release))
        energy = np.maximum(0., work - before - after).sum(axis=2)
        lightest = np.cumsum(np.sort(energy, axis=1), axis=1)
        bounds = np.count_nonzero(lightest <= capacity * (right[:, None] - left) + 1e-7, axis=1)
        index = int(np.argmin(bounds))
        if bounds[index] < best[2]:
            best = float(left), float(right[index]), int(bounds[index])
    return best


def _loaded_leg_minimum(engine, component, origin, target):
    """Relax carrier continuity and bay choice, retaining loaded routing and docks."""
    representatives = {agent.vehicle: agent for agent in engine.agents}
    return min((distance - (a != b) + 2 * engine._approved_dock_s(agent, None)
                for vehicle, agent in representatives.items() if vehicle.permits(component, PAYLOAD_UNITS[component])
                for a in engine.topology.facilities[origin] for b in engine.topology.facilities[target]
                if (distance := engine.router.distance(vehicle, a, b, state='loaded')) is not None), default=float('inf'))


def compute_production_ceiling_v2(scenario, workload, *, shift_hours, bay_capacities_override=None, fleet_size=20,
                                  repair_class_mix='standard', seed=10021, wagon_class_overrides=None,
                                  realized_rework: dict[int, set[str]] | None = None,
                                  wheelset_device_scale=1.0,
                                  calendar_mode: Literal['continuous_legacy', 'mixed_clock_calendar'] = 'continuous_legacy',
                                  ) -> ProductionCeilingV2Report:
    """Bound strict M2-Ext completions using the realized recipe and no event execution.

    Independent shortest legs and infinite carriers relax the runtime constraints.
    Legacy mode also treats every bay as continuously open. Mixed-clock mode pauses
    only resumable RF bay work; road legs and the coupled wheelset route remain on
    the continuous elapsed clock. Each objective has its own eligible cohort.
    """
    if calendar_mode not in {'continuous_legacy', 'mixed_clock_calendar'}:
        raise ValueError(f'Unknown calendar_mode: {calendar_mode!r}')
    deadline = 10800
    calendar = ShiftCalendar.preset(shift_hours)
    horizon = shift_hours * 3600
    session = UnifiedSession.from_preset(
        'production-ceiling-v2', scenario, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet_size, horizon_s=horizon + deadline),
        shift_calendar=calendar, authority_level=OptimizationAuthority.A0_FIXED_STRICT,
        fixed_layout_contract=True, bay_capacities_override=bay_capacities_override, repair_class_mix=repair_class_mix,
        wagon_class_overrides=wagon_class_overrides, wheelset_device_scale=wheelset_device_scale,
    )
    engine = session._engine
    sites = engine.topology.facilities
    cohort = {wid: at for wid, at in engine._exogenous_arrivals.items() if 0 <= at < horizon}
    if realized_rework is not None:
        for wid in cohort:
            for component in ('bogie', 'wheelset'):
                engine._rework[wid, component] = component in realized_rework.get(wid, ())
    rework = {wid: tuple(c for c in ('bogie', 'wheelset') if engine._rework.get((wid, c), False)) for wid in cohort}
    engine._rework_revealed.update((wid, c) for wid, flags in rework.items() for c in flags)

    demands = tuple(ODDemand(sites[a], sites[b], component=c) for c, a, b in _TRIPS)
    _, lock_work = FixedLayoutCapacityAnalyzer().mandatory_loaded_cuts(engine._fixed_layout_spec, demands, runtime=engine)
    trunk = {resource: floor(capacity * horizon / seconds + 1e-9)
             for resource, (capacity, seconds) in lock_work.items()}
    travel = dict(zip(_ROAD, (_loaded_leg_minimum(engine, *leg) for leg in _TRIPS)))
    if not all(map(isfinite, travel.values())):
        raise ValueError('No eligible loaded route for a mandatory production leg')

    line = session._whole_line.runtime
    devices = tuple(place.id for place in line.places if place.device)
    capacities = {op: len(sites[engine._bogie_bay_aliases.get(op, op)]) * engine._bay_capacities.get(op, 1)
                  for op in _BAYS if op != 'wheelset'}
    # The runtime can serve different bogie blocks concurrently at one facility.
    # Its independent slot counters set the capacity of the combined pool.
    capacities['bogie'] = sum(capacities[op] for op in BOGIE_BLOCKS)
    capacities['wheelset'] = sum(len(line.bays[device]) for device in devices)
    pools = {op: (op,) for op in capacities if op not in {'bogie', 'wheelset'}}
    pools['bogie'] = BOGIE_BLOCKS
    pools['wheelset'] = tuple(f'wheelset:{device}' for device in devices)
    for device in devices:
        key = f'wheelset:{device}'
        capacities[key] = len(line.bays[device])
        pools[key] = (key,)

    open_pool_names = (
        'disassembly', 'bogie_disassemble', 'bogie_core', 'bogie_reassemble',
        'bogie', 'coupler', 'brake_valve', 'assembly',
    )
    open_pools = {name: pools[name] for name in open_pool_names}
    elapsed_pool_names = tuple(name for name in pools if name not in open_pools)
    pausing = {op: op not in {*_ROAD, 'wheelset'} for op in _PREDECESSORS}

    minimum_turn, finish, mandatory = {}, {}, {}
    shift_rows = {pool: [] for pool in pools}
    deadline_rows = {pool: [] for pool in pools}
    calendar_shift_rows = {pool: {} for pool in open_pools}
    calendar_deadline_rows = {pool: {} for pool in open_pools}
    for wid, arrival in cohort.items():
        wagon = engine.wagons[wid]
        work = {op: engine._duration(wagon, op, nominal=engine._bogie_bay_aliases.get(op, op) not in rework[wid])
                for op in _BAYS}
        # The calibrated device times sum to _duration(wagon, 'wheelset').
        # The wheelset transfer and unload commands consume time off the device pool.
        device_offset = {}
        elapsed = 0.
        for place in line.places[1:]:
            elapsed += 10.
            if place.device:
                start = elapsed
                seconds = session._wheelset_device_work(place.id)
                if engine.integrated_config.class_enabled:
                    seconds = engine.wheelset_device_time(wid, seconds, magnetic=(place.id == 'magnetic'
                                                                                 and 'wheelset' in rework[wid]))
                elif place.id == 'magnetic' and (wid * 31 + 17 + seed) % 8 == 0:
                    seconds += 300.
                elapsed += seconds
                device_offset[f'wheelset:{place.id}'] = (start, elapsed, seconds)
        wheelset_elapsed = elapsed + 10.
        mandatory[wid] = {**work, 'wheelset': sum(row[2] for row in device_offset.values()),
                          **{op: row[2] for op, row in device_offset.items()}}
        work.update(travel, wheelset=wheelset_elapsed)
        before, after = _longest_sides(work)
        minimum = before['assembly'] + work['assembly']
        minimum_turn[wid], finish[wid] = minimum, arrival + minimum

        def add_rows(rows, due):
            windows = {op: (arrival + before[op], due - after[op], work[op]) for op in _BAYS if op != 'wheelset'}
            windows.update({op: (arrival + before['wheelset'] + start,
                                 due - after['wheelset'] - (wheelset_elapsed - end), seconds)
                            for op, (start, end, seconds) in device_offset.items()})
            for pool, ops in pools.items():
                rows[pool].append(tuple(windows[op] for op in ops))

        def add_mixed_rows(windows, rows, open_rows):
            wheelset_window = windows['wheelset']
            device_windows = {
                op: (wheelset_window.earliest_start + start,
                     wheelset_window.latest_finish - (wheelset_elapsed - end), seconds)
                for op, (start, end, seconds) in device_offset.items()
            }
            # Elapsed devices remain energetic continuous-time cuts. Their mixed
            # [ES, LF] windows may span closures because the devices never pause.
            for pool in elapsed_pool_names:
                rows[pool].append(tuple(device_windows[op] for op in pools[pool]))
            for pool in open_pools:
                open_rows[pool][wid] = windows

        if calendar_mode == 'mixed_clock_calendar':
            shift_windows = calendar_operation_windows(
                _PREDECESSORS, work, calendar=calendar, release=arrival, due=horizon,
                pausing=pausing, pools=open_pools,
            )
            finish[wid] = shift_windows['assembly'].earliest_finish
            if shift_windows['assembly'].earliest_finish <= horizon + 1e-7:
                add_mixed_rows(shift_windows, shift_rows, calendar_shift_rows)
            if shift_windows['assembly'].earliest_finish <= arrival + deadline + 1e-7:
                due_windows = calendar_operation_windows(
                    _PREDECESSORS, work, calendar=calendar, release=arrival, due=arrival + deadline,
                    pausing=pausing, pools=open_pools,
                )
                add_mixed_rows(due_windows, deadline_rows, calendar_deadline_rows)
        else:
            if finish[wid] <= horizon + 1e-7:
                add_rows(shift_rows, horizon)
            if minimum <= deadline:
                add_rows(deadline_rows, arrival + deadline)

    open_pool_cuts = {}
    elapsed_pools_excluded = ()
    certificate_scope = 'continuous_relaxed_necessary_condition'
    if calendar_mode == 'mixed_clock_calendar':
        open_shift = {
            pool: pooled_energy_cut(calendar_shift_rows[pool], ops, capacities[pool], calendar=calendar)
            for pool, ops in open_pools.items()
        }
        open_deadline = {
            pool: pooled_energy_cut(calendar_deadline_rows[pool], ops, capacities[pool], calendar=calendar)
            for pool, ops in open_pools.items()
        }
        shift_cuts = {
            pool: ((open_shift[pool].left, open_shift[pool].right, open_shift[pool].max_selected)
                   if pool in open_pools else _pooled_window(shift_rows[pool], capacities[pool]))
            for pool in pools
        }
        deadline_cuts = {
            pool: ((open_deadline[pool].left, open_deadline[pool].right, open_deadline[pool].max_selected)
                   if pool in open_pools else _pooled_window(deadline_rows[pool], capacities[pool]))
            for pool in pools
        }
        open_pool_cuts = {
            pool: (cut.left, cut.right, cut.max_selected) for pool, cut in open_shift.items()
        }
        elapsed_pools_excluded = elapsed_pool_names
        certificate_scope = 'mixed_clock_optimistic_necessary_condition_not_physical_acceptance'
        unreachable = tuple(wid for wid, arrival in cohort.items() if finish[wid] > arrival + deadline + 1e-7)
    else:
        shift_cuts = {p: _pooled_window(rows, capacities[p]) for p, rows in shift_rows.items()}
        deadline_cuts = {p: _pooled_window(rows, capacities[p]) for p, rows in deadline_rows.items()}
        unreachable = tuple(wid for wid in cohort if minimum_turn[wid] > deadline)
    return ProductionCeilingV2Report(
        'retrospective_realized_rework_clairvoyant_ub', cohort, finish, minimum_turn, mandatory, rework,
        len(cohort) - len(unreachable), unreachable,
        min([len(cohort), *trunk.values(), *(cut[2] for cut in shift_cuts.values())]),
        min(cut[2] for cut in deadline_cuts.values()), capacities, shift_cuts, deadline_cuts, trunk, shift_hours,
        calendar_mode=calendar_mode, certificate_scope=certificate_scope, open_pool_cuts=open_pool_cuts,
        elapsed_pools_excluded_from_open_cut=elapsed_pools_excluded,
    )
