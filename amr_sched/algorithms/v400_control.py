"""Deterministic v4 closed-loop controls over immutable reservation snapshots.

Price keys use absolute bin start seconds. ControlState.epoch is the logical
sampling time in seconds, so cost evaluation can reject stale forecasts too.
Matching dictionaries map vehicle IDs to job IDs. Durations are weighted seconds.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from math import fsum, isfinite
from types import MappingProxyType


def _snapshot(values):
    return MappingProxyType(dict(values))


@dataclass(frozen=True, slots=True)
class V400Flags:
    shadow_prices: bool = False
    causal_conwip: bool = False
    causal_deta: bool = False
    causal_charge_deferral: bool = False
    coop_lns2_pbs: bool = False
    active_wink_tpg: bool = False
    learned_repair_selector: bool = False
    corridor_evacuation: bool = False

    def __post_init__(self):
        if self.causal_deta and not self.shadow_prices:
            raise ValueError('causal_deta requires shadow_prices')

    @property
    def any_enabled(self) -> bool:
        return any((self.shadow_prices, self.causal_conwip, self.causal_deta,
                    self.causal_charge_deferral, self.coop_lns2_pbs, self.active_wink_tpg,
                    self.learned_repair_selector, self.corridor_evacuation))

    @classmethod
    def full_closed_loop(cls, *, include_learned_selector: bool = False) -> 'V400Flags':
        return cls(
            shadow_prices=True,
            causal_conwip=True,
            causal_deta=True,
            causal_charge_deferral=True,
            coop_lns2_pbs=True,
            active_wink_tpg=True,
            corridor_evacuation=True,
            learned_repair_selector=bool(include_learned_selector),
        )

    def as_record(self) -> dict[str, bool]:
        return {
            'shadow_prices': bool(self.shadow_prices),
            'causal_conwip': bool(self.causal_conwip),
            'causal_deta': bool(self.causal_deta),
            'causal_charge_deferral': bool(self.causal_charge_deferral),
            'coop_lns2_pbs': bool(self.coop_lns2_pbs),
            'active_wink_tpg': bool(self.active_wink_tpg),
            'learned_repair_selector': bool(self.learned_repair_selector),
            'corridor_evacuation': bool(self.corridor_evacuation),
        }


@dataclass(frozen=True)
class Forecast:
    asof_s: int
    saturation_900: Mapping[str, float]
    saturation_1800: Mapping[str, float]

    def __deepcopy__(self, memo):
        return self

    def __post_init__(self):
        object.__setattr__(self, 'saturation_900', _snapshot(self.saturation_900))
        object.__setattr__(self, 'saturation_1800', _snapshot(self.saturation_1800))


def validate_forecast(forecast, now_s, max_age_s=30) -> bool:
    try:
        return bool(
            isfinite(now_s) and isfinite(forecast.asof_s) and isfinite(max_age_s)
            and 0 <= now_s - forecast.asof_s <= max_age_s
            and forecast.saturation_900 and forecast.saturation_1800
            and all(isfinite(p) and 0 <= p <= 1 for row in
                    (forecast.saturation_900, forecast.saturation_1800) for p in row.values())
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class ControlState:
    epoch: int = 0
    prices: Mapping[tuple[str, int], float] = field(default_factory=dict)
    saturated_bays: frozenset[str] = frozenset()
    deferred_since: Mapping[str, int] = field(default_factory=dict)

    def __deepcopy__(self, memo):
        return self

    def __post_init__(self):
        object.__setattr__(self, 'prices', _snapshot(self.prices))
        object.__setattr__(self, 'saturated_bays', frozenset(self.saturated_bays))
        object.__setattr__(self, 'deferred_since', _snapshot(self.deferred_since))


@dataclass(frozen=True, slots=True)
class ResourceLease:
    """Half-open guarded interval, including clearance padding supplied by its owner."""

    resource_id: str
    start_s: float
    end_s: float
    weight: float = 1.0
    owner: str = ''
    irrevocable: bool = False

    def __post_init__(self):
        if (not all(isfinite(v) for v in (self.start_s, self.end_s, self.weight))
                or self.end_s < self.start_s or self.weight < 0):
            raise ValueError('invalid resource lease')


@dataclass(frozen=True)
class CalendarSnapshot:
    leases: tuple[ResourceLease, ...] = ()
    capacities: Mapping[str, float] = field(default_factory=dict)
    downstream_bays: Mapping[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, 'leases', tuple(self.leases))
        object.__setattr__(self, 'capacities', _snapshot(self.capacities))
        object.__setattr__(self, 'downstream_bays', _snapshot(
            (r, frozenset(b)) for r, b in self.downstream_bays.items()))


@dataclass(frozen=True)
class DispatchEdge:
    agent_id: str
    job_id: str
    self_cost: float
    resource_durations: Mapping[tuple[str, int], float] = field(default_factory=dict)
    relieving_bays: frozenset[str] = frozenset()
    aging_tier: object = 0

    def __post_init__(self):
        object.__setattr__(self, 'resource_durations', _snapshot(self.resource_durations))
        object.__setattr__(self, 'relieving_bays', frozenset(self.relieving_bays))


def _pressure(forecast, bay):
    return max(forecast.saturation_900.get(bay, 0.0), forecast.saturation_1800.get(bay, 0.0))


def update_prices(calendar, forecast, previous, now_s, *, downstream_bays=None,
                  capacities=None) -> ControlState:
    """Sample 60 absolute bins. Invalid forecasts reset affected controls to baseline."""
    previous = previous or ControlState()
    if not validate_forecast(forecast, now_s):
        return ControlState(now_s, deferred_since=previous.deferred_since)
    capacities = calendar.capacities if capacities is None else capacities
    downstream = calendar.downstream_bays if downstream_bays is None else downstream_bays
    resources = sorted(set(capacities) | set(downstream) | {l.resource_id for l in calendar.leases})
    leases = {r: [] for r in resources}
    for lease in calendar.leases:
        leases[lease.resource_id].append(lease)
    prices = {}
    start = 30 * (now_s // 30)
    for resource in resources:
        capacity = capacities.get(resource, 1.0)
        if not isfinite(capacity) or capacity <= 0:
            raise ValueError('reservation_integrity_fault')
        for bin_start in range(int(start), int(start) + 1800, 30):
            end = bin_start + 30
            if end <= now_s:
                continue
            occupancy = fsum(l.weight * max(0.0, min(l.end_s, end) - max(l.start_s, bin_start))
                             for l in leases[resource]) / (30.0 * capacity)
            if not isfinite(occupancy) or not 0 <= occupancy <= 1 + 1e-9:
                raise ValueError('reservation_integrity_fault')
            horizon = forecast.saturation_900 if end - now_s <= 900 else forecast.saturation_1800
            pressure = max((horizon.get(b, 0.0) for b in downstream.get(resource, ())), default=0.0)
            old = previous.prices.get((resource, bin_start), 0.0)
            if not isfinite(old):
                old = 0.0
            prices[resource, bin_start] = min(2.0, max(0.0, .8 * old + occupancy + .25 * pressure - .75))
    saturated = set(previous.saturated_bays)
    for bay in saturated | set(forecast.saturation_900) | set(forecast.saturation_1800):
        pressure = _pressure(forecast, bay)
        if pressure >= .90:
            saturated.add(bay)
        elif pressure <= .75:
            saturated.discard(bay)
    return ControlState(now_s, prices, frozenset(saturated), previous.deferred_since)


def update_shadow_prices(state: ControlState, snapshot: CalendarSnapshot, forecast: Forecast, *,
                         now_s: int, step_alpha: float = 0.05, max_price: float = 8.0) -> ControlState:
    """Update immutable bin prices from committed occupancy and causal forecast pressure."""
    if not isinstance(state, ControlState) or not isinstance(snapshot, CalendarSnapshot):
        raise TypeError('state and snapshot are required')
    if (not isfinite(step_alpha) or step_alpha < 0 or not isfinite(max_price) or max_price < 0
            or not validate_forecast(forecast, now_s)):
        return ControlState(int(now_s), state.prices, state.saturated_bays, state.deferred_since)
    resources = sorted(set(snapshot.capacities) | {lease.resource_id for lease in snapshot.leases}
                       | set(forecast.saturation_900) | set(forecast.saturation_1800))
    leases_by_resource = {resource: [] for resource in resources}
    for lease in snapshot.leases:
        leases_by_resource.setdefault(lease.resource_id, []).append(lease)
    start = 30 * (int(now_s) // 30)
    end_horizon = start + 1800
    bins = {key for key in state.prices if start <= key[1] < end_horizon}
    bins.update((resource, start) for resource in resources)
    for lease in snapshot.leases:
        first = max(start, 30 * (int(lease.start_s) // 30))
        last = min(end_horizon, lease.end_s)
        bins.update((lease.resource_id, bin_start) for bin_start in range(int(first), int(last), 30))
    bins = sorted(bins)
    prices = {}
    for resource, bin_start in bins:
        capacity = float(snapshot.capacities.get(resource, 1.0))
        if not isfinite(capacity) or capacity <= 0:
            continue
        end = bin_start + 30
        committed = fsum(
            lease.weight * max(0.0, min(lease.end_s, end) - max(lease.start_s, bin_start)) / 30.0
            for lease in leases_by_resource.get(resource, ())
        )
        future = max(forecast.saturation_900.get(resource, 0.0),
                     forecast.saturation_1800.get(resource, 0.0)) * capacity
        old = float(state.prices.get((resource, bin_start), 0.0))
        ratio = (committed + future) / capacity
        prices[resource, bin_start] = min(max_price, max(0.0, old + step_alpha * (ratio - 1.0)))
    saturated = set(state.saturated_bays)
    for bay in set(forecast.saturation_900) | set(forecast.saturation_1800):
        pressure = _pressure(forecast, bay)
        if pressure >= .90:
            saturated.add(bay)
        elif pressure <= .75:
            saturated.discard(bay)
    return ControlState(int(now_s), prices, frozenset(saturated), state.deferred_since)


def conwip_admit(bay_id, now_s, state, last_release_by_bay, *, protected=False) -> bool:
    return conwip_allows_release(bay_id, now_s, state, last_release_by_bay, protected=protected)


def should_defer_charging(agent_id, soc, reserve_soc, threshold_soc, *, state=None, now_s=0) -> bool:
    """Return whether a discretionary charge can wait while preserving reserve."""
    values = (soc, reserve_soc, threshold_soc)
    if any(not isfinite(value) for value in values):
        return False
    return bool(state is not None and soc >= threshold_soc and soc - reserve_soc >= threshold_soc
                and agent_id in state.saturated_bays and now_s - state.deferred_since.get(agent_id, now_s) < 60)


def adjusted_cost(edge, state, forecast) -> float:
    if not validate_forecast(forecast, state.epoch):
        return float(edge.self_cost)
    if any(not isfinite(d) or d < 0 for d in edge.resource_durations.values()):
        raise ValueError('invalid resource duration')
    charged = fsum(state.prices.get(key, 0.0) * d for key, d in edge.resource_durations.items())
    if not isfinite(charged):
        raise OverflowError('nonfinite shadow charge')
    # A shadow price is a congestion charge, so it can never become a discount.
    externality = min(60.0, max(0.0, charged))
    relief = 30.0 * max((min(1.0, max(0.0, (_pressure(forecast, b) - .75) / .25))
                        for b in edge.relieving_bays), default=0.0)
    cost = float(edge.self_cost) + externality - relief
    if not isfinite(cost):
        raise OverflowError('nonfinite adjusted cost')
    return cost


def _stable_key(value):
    return type(value).__name__, repr(value)


def _flow_match(edges, costs, forced, tiers, quotas=None, target=None):
    """Unit-capacity residual flow with exact tier sink capacities and Bellman-Ford."""
    selected = dict(forced)
    if (len(set(selected.values())) != len(selected)
            or any(pair not in edges for pair in selected.items())):
        raise ValueError('infeasible forced assignments')
    used = Counter(tiers[j] for j in selected.values())
    agents = sorted({a for a, _ in edges} - selected.keys(), key=_stable_key)
    jobs = sorted({j for _, j in edges} - set(selected.values()), key=_stable_key)
    tier_ids = sorted({tiers[j] for j in jobs} | set(used), key=_stable_key)
    source, sink = ('source',), ('sink',)
    graph = {}

    def add(u, v, capacity, cost):
        graph.setdefault(u, [])
        graph.setdefault(v, [])
        forward = [v, capacity, cost, len(graph[v])]
        backward = [u, 0, -cost, len(graph[u])]
        graph[u].append(forward)
        graph[v].append(backward)
        return forward

    for a in agents:
        add(source, ('agent', a), 1, 0.0)
    links = {}
    for a in agents:
        for j in jobs:
            if (a, j) in edges:
                links[a, j] = add(('agent', a), ('job', j), 1, costs[a, j])
    for j in jobs:
        add(('job', j), ('tier', tiers[j]), 1, 0.0)
    for tier in tier_ids:
        capacity = len(jobs) if quotas is None else quotas.get(tier, 0) - used[tier]
        if capacity < 0:
            raise ValueError('infeasible tier quota')
        add(('tier', tier), sink, capacity, 0.0)
    if source not in graph or sink not in graph:
        return selected
    nodes = tuple(graph)
    while target is None or len(selected) + sum(e[1] == 0 for e in links.values()) < target:
        distance = dict.fromkeys(nodes, float('inf'))
        distance[source] = 0.0
        parent = {}
        for _ in range(len(nodes) - 1):
            changed = False
            for u in nodes:
                if not isfinite(distance[u]):
                    continue
                for index, edge in enumerate(graph[u]):
                    v, capacity, cost, _ = edge
                    candidate = distance[u] + cost
                    if capacity and candidate < distance[v]:
                        if not isfinite(candidate):
                            raise OverflowError('flow cost overflow')
                        distance[v] = candidate
                        parent[v] = u, index
                        changed = True
            if not changed:
                break
        if sink not in parent:
            break
        v = sink
        while v != source:
            u, index = parent[v]
            edge = graph[u][index]
            edge[1] -= 1
            graph[v][edge[3]][1] += 1
            v = u
    selected.update((a, j) for (a, j), e in links.items() if e[1] == 0)
    return selected


def constrained_externality_match(edges, state, forecast, *, forced=(), aging_tiers=None,
                                  baseline_match=None) -> dict:
    """Preserve admissibility, forced pairs, cardinality and exact baseline job-tier counts.

    A caller-supplied ``baseline_match`` that contradicts ``forced`` is not admissible
    evidence, so it is recomputed from the raw self-costs instead of being returned as a
    silent violation of the caller's mandate. Infeasible inputs fail closed to an empty
    or unchanged baseline rather than to a match that drops a forced assignment.
    """
    edges = tuple(edges)
    table = {(e.agent_id, e.job_id): e for e in edges}
    forced = dict(forced)
    tiers = {e.job_id: e.aging_tier for e in edges}
    tiers.update(aging_tiers or {})
    def _baseline_admissible(cand) -> bool:
        if not isinstance(cand, dict):
            return False
        if len(set(cand.values())) != len(cand):
            return False
        if any((a, j) not in table for a, j in cand.items()):
            return False
        if any(j not in tiers for j in cand.values()):
            return False
        if any(cand.get(a) != j for a, j in forced.items()):
            return False
        return True

    baseline = dict(baseline_match) if baseline_match is not None else None
    try:
        costs = {pair: float(e.self_cost) for pair, e in table.items()}
        if any(not isfinite(c) or abs(c) > 1e150 for c in costs.values()):
            raise OverflowError('flow cost overflow')
        if not _baseline_admissible(baseline):
            baseline = _flow_match(table, costs, forced, tiers)
            if not _baseline_admissible(baseline):
                return {}
        if not validate_forecast(forecast, state.epoch):
            return baseline
        quotas = Counter(tiers[j] for j in baseline.values())
        adjusted = {pair: adjusted_cost(e, state, forecast) for pair, e in table.items()}
        if any(not isfinite(c) or abs(c) > 1e150 for c in adjusted.values()):
            raise OverflowError('flow cost overflow')
        result = _flow_match(table, adjusted, forced, tiers, quotas, len(baseline))
        if (not _baseline_admissible(result) or len(result) != len(baseline)
                or Counter(tiers[j] for j in result.values()) != quotas):
            return baseline
        return result
    except (ValueError, KeyError, TypeError, OverflowError):
        # Never emit an inadmissible, duplicate-job, or forced-dropping fallback.
        return dict(baseline) if _baseline_admissible(baseline) else {}


def conwip_allows_release(bay_id, now_s, state, last_release_by_bay, *, protected=False) -> bool:
    return (protected or bay_id not in state.saturated_bays
            or now_s - last_release_by_bay.get(bay_id, float('-inf')) >= 60)


def should_defer_discretionary_charge(vehicle_id, bay_id, now_s, state, *,
                                     free_compatible_count, soc_now, worst_case_soc_need,
                                     hard_reserve_soc, mandatory=False) -> tuple[bool, ControlState]:
    """Latch the first deferral time until charging proceeds, with a hard 60 second cap."""
    deferred = dict(state.deferred_since)
    energy = (soc_now, worst_case_soc_need, hard_reserve_soc)
    safe = (all(isfinite(v) and v >= 0 for v in energy)
            and soc_now - worst_case_soc_need >= hard_reserve_soc)
    eligible = (not mandatory and safe and bay_id in state.saturated_bays
                and 0 <= free_compatible_count <= 1)
    since = deferred.get(vehicle_id, now_s)
    defer = eligible and 0 <= now_s - since < 60
    if defer:
        deferred[vehicle_id] = since
    else:
        deferred.pop(vehicle_id, None)
    return defer, ControlState(state.epoch, state.prices, state.saturated_bays, deferred)
