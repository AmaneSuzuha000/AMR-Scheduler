"""RF-MARS adaptation of BMF-FJ from experiments/bogie_non_nested_v11."""

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from math import isclose

from amr_sched.cvcr.commitment import classify_commitments
from amr_sched.cvcr.snapshot import NativeSnapshot
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS, VehicleClass
from amr_sched.rf_mars.schema import BRANCHES


def _vehicle(name, speed, acceleration, footprint, dock, *components):
    capacity = max(PAYLOAD_UNITS[component] for component in components)
    return VehicleClass(name, speed, acceleration, capacity, footprint, dock, frozenset(components))


NON_NESTED_CLASSES: tuple[VehicleClass, ...] = (
    _vehicle('Frame_AGV', 0.70, 0.3, 3, 15, 'bogie'),
    _vehicle('Wheelset_AGV', 0.95, 0.5, 2, 12, 'wheelset'),
    _vehicle('Universal_Heavy_AGV', 0.80, 0.3, 3, 15, 'bogie', 'wheelset'),
    _vehicle('Flex_Medium_AGV', 1.05, 0.5, 2, 10, 'wheelset', 'coupler'),
    _vehicle('Light_Flat_AGV', 1.35, 0.8, 1, 8, 'coupler', 'brake_valve'),
)
_COMPONENT_SUBSETS = tuple(
    frozenset(subset) for size in range(1, len(BRANCHES) + 1) for subset in combinations(BRANCHES, size)
)


def is_capability_matrix_nested(classes=NON_NESTED_CLASSES) -> bool:
    """Check whether the payload-qualified capability rows form an inclusion chain."""
    rows = [frozenset(c for c in BRANCHES if vehicle.permits(c, PAYLOAD_UNITS[c])) for vehicle in classes]
    return all(a <= b or b <= a for a, b in combinations(rows, 2))


def non_nested_rf_fleet(fleet_size: int) -> tuple[VehicleClass, ...]:
    """Repeat the five-class mix with full branch coverage in every supported prefix."""
    if fleet_size < 2:
        raise ValueError('The non-nested fleet needs at least two vehicles to cover all four branches')
    frame, wheelset, heavy, flex, light = NON_NESTED_CLASSES
    pattern = (heavy, light, frame, wheelset, flex)
    return tuple(pattern[i % len(pattern)] for i in range(fleet_size))


def _hall_prices(now_s, demand, fleet):
    """Enumerate all Hall cuts and price the largest pressure increase from a diversion."""
    capabilities = {
        agent: frozenset(c for c in BRANCHES if vehicle.permits(c, PAYLOAD_UNITS[c]))
        for agent, (vehicle, _) in fleet.items()
    }
    supply = {agent: max(0.0, 1.0 - max(0, free_s - now_s) / 450.0)
              for agent, (_, free_s) in fleet.items()}
    prices = {(agent, component): 0.0 for agent, row in capabilities.items() for component in row}
    max_sigma = 0.0
    for subset in _COMPONENT_SUBSETS:
        neighborhood = [agent for agent, row in capabilities.items() if row & subset]
        subset_demand = sum(demand[c] for c in BRANCHES if c in subset)
        subset_supply = sum(supply[agent] for agent in neighborhood)
        sigma = subset_demand / (0.5 + subset_supply)
        max_sigma = max(max_sigma, sigma)
        if subset_demand:
            for agent in neighborhood:
                post = subset_demand / (0.5 + max(0.0, subset_supply - max(0.4, supply[agent])))
                for component in capabilities[agent] - subset:
                    pair = agent, component
                    prices[pair] = max(prices[pair], post - sigma)
    return prices, max_sigma


def _fork_join_credit(now_s, delivery_s, context):
    """Evaluate the join delay caused by adding 90 seconds to this branch."""
    due_s = context.get('due_s', float('inf'))
    siblings = context.get('sibling_branches')
    if context.get('wagon') is None or not siblings:
        return 0.0, due_s - delivery_s

    return_s = delivery_s
    if context.get('phase') == 'outbound':
        return_s += context.get('service_s', 0) + context.get('return_transport_s', 95)
    sibling_s = now_s
    for component, info in siblings.items():
        if component != context.get('component'):
            estimate = info.get('returned_s')
            if estimate is None:
                estimate = info.get('estimated_return_s')
            if estimate is not None:
                sibling_s = max(sibling_s, estimate)
    join_s = max(sibling_s, return_s)
    delta_join = max(sibling_s, return_s + 90) - join_s
    slack_s = due_s - context.get('assembly_s', 0) - join_s
    slack_boost = 1.45 if slack_s < 240 else 1.15 if slack_s < 600 else 1.0
    return 0.65 * delta_join * slack_boost, slack_s


_STEPS_OFFSETS_BY_ID: dict[int, tuple[tuple, int, int]] = {}


def tour_end_times(tour):
    """Read delivery and home-ready times from the certified tour milestones."""
    depart = tour.depart_s
    steps = tour.steps
    if type(steps) is tuple:
        sid = id(steps)
        hit = _STEPS_OFFSETS_BY_ID.get(sid)
        if hit is not None and hit[0] is steps:
            return depart + hit[1], depart + hit[2]
        end = 0
        delivery = None
        for step in steps:
            end += step.seconds
            if step.milestone == 'delivered':
                delivery = end
        d_off = end if delivery is None else delivery
        if len(_STEPS_OFFSETS_BY_ID) >= 4096:
            _STEPS_OFFSETS_BY_ID.clear()
        _STEPS_OFFSETS_BY_ID[sid] = (steps, d_off, end)
        return depart + d_off, depart + end
    end = depart
    delivery = None
    for step in steps:
        end += step.seconds
        if getattr(step, 'milestone', None) == 'delivered':
            delivery = end
    return end if delivery is None else delivery, end


def _default_audit():
    return dict(calls=0, hall_pressure_events=0, max_subset_sigma=0.0,
                fork_join_critical_picks=0, non_nested_verified=not is_capability_matrix_nested())


@dataclass(frozen=True, slots=True)
class BMFFJDispatcher:
    """Price eligible assignments and rank commitment-preserving RF-MARS tours."""

    policy: str = 'BMF-FJ'
    _audit: dict = field(default_factory=_default_audit, repr=False, compare=False)

    def score_dispatch(
        self, now_s, jobs, fleet, delivery_times, *, projected_legs=(), job_context=None, fleet_classes=None,
    ):
        """Score eligible pairs using queued work, forecast leg releases and carrier availability."""
        self._audit['calls'] += 1
        self._audit['non_nested_verified'] = not is_capability_matrix_nested(
            tuple(fleet_classes) if fleet_classes is not None else tuple(vehicle for vehicle, _ in fleet.values())
        )
        demand = Counter(job.component for job in jobs)
        for component, ready_s in projected_legs:
            demand[component] += 0.55 * max(0.25, 1.0 - max(0, ready_s - now_s) / 900.0)
        prices, sigma = _hall_prices(now_s, demand, fleet)
        self._audit['max_subset_sigma'] = max(self._audit['max_subset_sigma'], sigma)
        self._audit['hall_pressure_events'] += int(any(price > 0 for price in prices.values()))

        by_id = {job.id: job for job in jobs}
        soonest = {}
        for (_, job_id), delivery_s in delivery_times.items():
            soonest[job_id] = min(soonest.get(job_id, delivery_s), delivery_s)
        costs = {}
        for (agent, job_id), delivery_s in delivery_times.items():
            job = by_id[job_id]
            context = (job_context or {}).get(job_id, {'due_s': job.due_s})
            credit, slack_s = _fork_join_credit(now_s, delivery_s, context)
            urgency = 1.0 + 3.0 * min(2.5, max(0.0, (400.0 - slack_s) / 400.0)) + 0.6 * (credit > 0)
            excess = delivery_s - soonest[job_id]
            age = max(0, now_s - job.released_s)
            costs[agent, job_id] = (
                15.0 * (job.due_s - now_s) + (delivery_s - now_s) + urgency * excess
                - 1.5 * credit - 2.0 * age + 350.0 * prices[agent, job.component]
            )
        # DETA's integer assignment matrix expects nonnegative costs. A common shift preserves their ranking.
        offset = min(0.0, min(costs.values(), default=0.0))
        return {pair: round(cost - offset) for pair, cost in costs.items()}

    def propose(self, primary, alternate=None, *, task=None, now_s=0, context=None, candidates=None):
        """Select an existing certified tour while preserving frozen tasks."""
        self._audit['calls'] += 1
        pool = tuple(tour for tour in (candidates or (primary, alternate)) if tour is not None)
        if not pool:
            raise ValueError('At least one tour proposal is required')
        if task is not None:
            snapshot = NativeSnapshot(schema='rf-mars.tentative-tour.v1', tick=now_s, version={},
                                      world_fingerprint='', robots=[], tasks=[task], operations=[],
                                      reservations=[], now_monotonic=0)
            if task.task_id in classify_commitments(snapshot).frozen_tasks:
                return primary

        scored = []
        for tour in pool:
            delivery_s, home_s = tour_end_times(tour)
            credit, _ = _fork_join_credit(now_s, delivery_s, context or {})
            scored.append((home_s + (delivery_s - now_s) - credit, tour, credit))
        _, selected, credit = min(scored, key=lambda item: item[0])
        self._audit['fork_join_critical_picks'] += int(credit > 0)
        return selected

    def audit_summary(self) -> dict:
        """Report decision calls, Hall pressure and selected join-sensitive tours."""
        return dict(self._audit)


def probe_native(build=False):
    """Smoke-check the in-process RF-MARS policy and its capability matrix."""
    fleet = non_nested_rf_fleet(2)
    demand = Counter(bogie=1)
    prices, sigma = _hall_prices(0, demand, dict(enumerate((vehicle, 0) for vehicle in fleet)))
    context = dict(wagon=0, component='bogie', phase='return', due_s=1000,
                   sibling_branches={'wheelset': {'returned_s': 90}})
    credit, _ = _fork_join_credit(0, 100, context)
    if (len(_COMPONENT_SUBSETS) == 15 and not is_capability_matrix_nested()
            and isclose(sigma, 2 / 3) and isclose(prices[0, 'wheelset'], 4 / 3)
            and isclose(credit, 58.5)):
        return 'BMF-FJ: Python smoke check passed (15 Hall cuts and fork-join credit)'
    return 'BMF-FJ: Python smoke check failed'
