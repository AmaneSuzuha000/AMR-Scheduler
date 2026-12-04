"""L5 analytical capacity and CAPEX comparison on a pinned observation."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite

from . import EXPERIMENTS, probe_cpp
from .ca_sg_ladp import SOURCE as WORKSHOP_SOURCE

SOURCE = EXPERIMENTS / 'l5_bottleneck_system' / 'p07_system_v9.cpp'


@dataclass(frozen=True, slots=True)
class SizingAssumptions:
    """Increment counts, optional unit costs and a bay utilization threshold."""

    added_bays: int = 1
    added_carriers: int = 1
    bay_unit_cost: float | None = None
    carrier_unit_cost: float | None = None
    saturated_at: float = .85

    def __post_init__(self):
        """Validate the independent comparison inputs."""
        if (any(type(count) is not int or count <= 0 for count in (self.added_bays, self.added_carriers))
                or not 0 < self.saturated_at <= 1
                or any(value is not None and (not isfinite(value) or value < 0)
                       for value in (self.bay_unit_cost, self.carrier_unit_cost))):
            raise ValueError('Invalid CAPEX sizing assumptions')


def compare(*, stations, fleet_size, fleet_work_s, working_s, fleet_window_s, assumptions):
    """Estimate equivalent wagon capacity from observed service and transport demand.

    Each stage is visited once and its observed full service means are pooled across
    interchangeable bays. Fleet service demand is the sum of all eight tours per
    fully observed wagon. The result is a steady-state bound for that observed mix.
    """
    groups = defaultdict(list)
    bays = []
    for station in sorted(stations, key=lambda row: (row['stage'], str(row['id']))):
        utilization = min(1.0, station['busy_s'] / working_s) if working_s else None
        bays.append(dict(id=station['id'], stage=station['stage'], utilization=utilization,
                         queued=len(station['queue']), saturated=utilization is not None
                         and utilization >= assumptions.saturated_at))
        groups[station['stage']].append(station)
    saturated = sorted((bay for bay in bays if bay['saturated']),
                       key=lambda row: (-row['queued'], -row['utilization'], row['stage'], str(row['id'])))
    observed = {}
    for stage, members in sorted(groups.items()):
        samples = [seconds for member in members for seconds in member['finished_service_s']]
        if samples and sum(samples) > 0:
            observed[stage] = (len(members), sum(samples) / len(samples))
    reason = None
    target = saturated[0]['stage'] if saturated else None
    if not working_s or not fleet_window_s:
        reason = 'No elapsed working interval'
    elif not fleet_size or not fleet_work_s or sum(fleet_work_s) <= 0 or not observed or len(observed) != len(groups):
        reason = 'Insufficient completed bay service or wagon tour observations'
    if reason:
        return dict(estimate_available=False, unavailable_reason=reason, bays=bays, saturated_bays=saturated,
                    bottleneck=None, comparison=None)
    fleet_demand = sum(fleet_work_s) / len(fleet_work_s)

    def capacity(bays_added, carriers_added):
        """Apply the same observed workload to one independent sizing case."""
        bounds = [(working_s * (count + (bays_added if stage == target else 0)) / service, stage)
                  for stage, (count, service) in observed.items()]
        bounds.append((fleet_window_s * (fleet_size + carriers_added) / fleet_demand, 'fleet'))
        return min(bounds)

    baseline, bottleneck = capacity(0, 0)
    if target is None:
        # Compare the tightest bay stage even when current demand has not saturated it.
        target = min(observed, key=lambda stage: (observed[stage][0] / observed[stage][1], stage))
    bay_capacity, bay_constraint = capacity(assumptions.added_bays, 0)
    fleet_capacity, fleet_constraint = capacity(0, assumptions.added_carriers)
    bay_cost = assumptions.bay_unit_cost
    fleet_cost = assumptions.carrier_unit_cost
    return dict(estimate_available=True, unavailable_reason=None, bays=bays, saturated_bays=saturated,
                bottleneck=bottleneck, comparison=dict(
                    unit='equivalent_wagons_per_observed_interval', baseline_capacity=baseline,
                    bay_addition=dict(stage=target, added=assumptions.added_bays, capacity=bay_capacity,
                                      delta=bay_capacity - baseline, bottleneck=bay_constraint,
                                      cost=None if bay_cost is None else assumptions.added_bays * bay_cost),
                    fleet_only=dict(added=assumptions.added_carriers, capacity=fleet_capacity,
                                    delta=fleet_capacity - baseline, bottleneck=fleet_constraint,
                                    cost=None if fleet_cost is None else assumptions.added_carriers * fleet_cost)))


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Check the Track D synthetic workload ABI with its included workshop kernel."""
    return probe_cpp(SOURCE, ('init_model', 'init_corridors', 'p07_run', 'set_dock_pivots'), build=build,
                     includes=(WORKSHOP_SOURCE,))
