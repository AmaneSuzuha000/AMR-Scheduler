"""Clairvoyant finite-window production ceilings for the strict A0 M2-Ext shop."""

from dataclasses import dataclass
from math import floor, isfinite

import numpy as np

from amr_sched.rf_mars.simulator import RunConfig
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES

from .authority import OptimizationAuthority
from .fixed_layout_capacity import FixedLayoutCapacityAnalyzer, ODDemand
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
