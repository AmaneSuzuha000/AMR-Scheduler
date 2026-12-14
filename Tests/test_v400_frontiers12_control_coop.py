"""v4.0.0 Frontiers 1+2 Pass-A falsification gates (control, cooperation, WInk-TPG).

Every assertion is an executable falsifier of one published claim: an adversarial input
must be rejected, clamped, or otherwise fail closed, and the accepted path must reproduce
an exact computed value (never an approximate ``> 0``). Nothing here re-implements the
production algorithms; the helpers only measure what the modules really returned.
"""

from __future__ import annotations

from collections import Counter
import json
import subprocess
import sys
from hashlib import sha256
from itertools import combinations
from math import inf, nan
from pathlib import Path
from time import perf_counter_ns

import pytest

from amr_sched.algorithms.coop_lns2_pbs import (
    AgentRouteSpec,
    FleetSnapshot,
    RepairConfig,
    apply_plan_patch_cas,
    repair,
    should_trigger_repair,
)
from amr_sched.algorithms.v400_control import (
    CalendarSnapshot,
    ControlState,
    DispatchEdge,
    Forecast,
    ResourceLease,
    adjusted_cost,
    constrained_externality_match,
    conwip_allows_release,
    should_defer_discretionary_charge,
    update_prices,
    validate_forecast,
)
from amr_sched.algorithms.wink_tpg import (
    ExecutionEdge,
    ExecutionEvent,
    ExecutionSnapshot,
    coordinate,
)

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools' / 'verify_v400_kpi4_100agv_fullline.py'
def _deadline_ns() -> int:
    return perf_counter_ns() + 5_000_000_000


def forecast_ok(**pressure_900) -> Forecast:
    rows = dict(pressure_900)
    return Forecast(asof_s=0, saturation_900=rows, saturation_1800=dict(rows))


def lease(resource, start, end, *, weight=1.0, owner='', irrevocable=False) -> ResourceLease:
    return ResourceLease(resource, start, end, weight=weight, owner=owner, irrevocable=irrevocable)


# ---------------------------------------------------------------- group 1: update_prices


def test_update_prices_exact_lambda_clipping_eviction_and_integrity():
    calendar = CalendarSnapshot(
        leases=(lease('r', 0, 30),),
        capacities={'r': 1.0},
        downstream_bays={'r': frozenset({'bay'})},
    )
    forecast = Forecast(asof_s=0, saturation_900={'bay': 1.0}, saturation_1800={'bay': 1.0})
    state = update_prices(calendar, forecast, ControlState(), 0)
    # lambda(old=0, occupancy=1, pressure=1) = .8*0 + 1 + .25*1 - .75 = 0.5 exactly.
    assert state.prices['r', 0] == 0.5
    assert state.prices['r', 30] == 0.0  # occupancy 0 + pressure 1 -> -0.5 clipped to 0
    assert state.saturated_bays == frozenset({'bay'})
    assert state.epoch == 0

    # Upper clipping is exactly 2.0 even though .8*2 + 1 + .25 - .75 would be 2.1.
    hot = update_prices(calendar, forecast, ControlState(0, {('r', 0): 2.0}), 0)
    assert hot.prices['r', 0] == 2.0
    assert all(0.0 <= value <= 2.0 for value in hot.prices.values())

    # Bins whose end is at or before now are evicted; 60 absolute 30 s bins remain.
    fresh_60 = Forecast(asof_s=60, saturation_900={'bay': 1.0}, saturation_1800={'bay': 1.0})
    later = update_prices(calendar, fresh_60, state, 60)
    bins = sorted(bin_start for resource, bin_start in later.prices if resource == 'r')
    assert bins == list(range(60, 60 + 1800, 30))
    assert len(bins) == 60
    assert ('r', 0) not in later.prices and ('r', 30) not in later.prices

    # Occupancy above capacity is a reservation integrity fault, never a silent price.
    overbooked = CalendarSnapshot(
        leases=(lease('r', 0, 30), lease('r', 0, 30)),
        capacities={'r': 1.0},
        downstream_bays={'r': frozenset({'bay'})},
    )
    with pytest.raises(ValueError, match='reservation_integrity_fault'):
        update_prices(overbooked, forecast, ControlState(), 0)
    zero_capacity = CalendarSnapshot(leases=(lease('r', 0, 30),), capacities={'r': 0.0},
                                     downstream_bays={'r': frozenset({'bay'})})
    with pytest.raises(ValueError, match='reservation_integrity_fault'):
        update_prices(zero_capacity, forecast, ControlState(), 0)


def test_update_prices_reverts_stale_future_and_nan_forecasts_to_baseline():
    calendar = CalendarSnapshot(leases=(lease('r', 0, 30),), capacities={'r': 1.0},
                                downstream_bays={'r': frozenset({'bay'})})
    previous = ControlState(0, {('r', 0): 1.25}, frozenset({'bay'}), {'agv-1': 7})
    for bad in (
        Forecast(asof_s=-31, saturation_900={'bay': .5}, saturation_1800={'bay': .5}),  # stale
        Forecast(asof_s=10, saturation_900={'bay': .5}, saturation_1800={'bay': .5}),   # future
        Forecast(asof_s=nan, saturation_900={'bay': .5}, saturation_1800={'bay': .5}),
        Forecast(asof_s=0, saturation_900={'bay': nan}, saturation_1800={'bay': .5}),
        Forecast(asof_s=0, saturation_900={}, saturation_1800={'bay': .5}),
        Forecast(asof_s=0, saturation_900={'bay': 1.5}, saturation_1800={'bay': .5}),
    ):
        assert validate_forecast(bad, 0) is False
        reverted = update_prices(calendar, bad, previous, 0)
        assert dict(reverted.prices) == {}
        assert reverted.saturated_bays == frozenset()
        assert dict(reverted.deferred_since) == {'agv-1': 7}
    # The valid boundary cases still pass: exactly 30 s old and pressure exactly 0/1.
    assert validate_forecast(Forecast(asof_s=-30, saturation_900={'b': 0.0},
                                      saturation_1800={'b': 1.0}), 0) is True


def test_adjusted_cost_clamps_shadow_charge_and_never_discounts():
    edge = DispatchEdge(agent_id='a', job_id='j', self_cost=5.0,
                        resource_durations={('r', 0): 100.0}, aging_tier=0)
    state = ControlState(0, {('r', 0): 2.0})
    forecast = forecast_ok(bay=0.0)
    # 100 s * 2.0 = 200 shadow charge, clamped to the published 60 s ceiling.
    assert adjusted_cost(edge, state, forecast) == 65.0
    zero = DispatchEdge(agent_id='a', job_id='j', self_cost=5.0, resource_durations={('r', 0): 100.0})
    assert adjusted_cost(zero, ControlState(0, {('r', 0): -3.0}), forecast) == 5.0
    assert adjusted_cost(edge, state, Forecast(asof_s=-999, saturation_900={'b': .5},
                                               saturation_1800={'b': .5})) == 5.0
    with pytest.raises(ValueError):
        adjusted_cost(DispatchEdge('a', 'j', 1.0, {('r', 0): nan}), state, forecast)


# ------------------------------------------------- group 2: saturation hysteresis and CONWIP


def test_saturation_hysteresis_latch_hold_and_clear_points():
    calendar = CalendarSnapshot(leases=(), capacities={'r': 1.0}, downstream_bays={'r': frozenset()})

    def pressures(previous, bay, p900, p1800):
        forecast = Forecast(asof_s=0, saturation_900={bay: p900}, saturation_1800={bay: p1800})
        return update_prices(calendar, forecast, previous, 0).saturated_bays

    latched = pressures(ControlState(), 'bay', .90, .40)
    assert latched == frozenset({'bay'})               # >= 0.90 latches
    assert pressures(ControlState(), 'bay', .89, .40) == frozenset()  # 0.89 alone never latches
    assert pressures(ControlState(0, saturated_bays=frozenset({'bay'})), 'bay', .80, .10) == frozenset({'bay'})
    assert pressures(ControlState(0, saturated_bays=frozenset({'bay'})), 'bay', .75, .10) == frozenset()
    assert pressures(ControlState(0, saturated_bays=frozenset({'bay'})), 'bay', .10, .10) == frozenset()


def test_conwip_allows_release_one_per_minute_with_protected_bypass():
    saturated = ControlState(0, saturated_bays=frozenset({'bay'}))
    assert conwip_allows_release('other', 0, saturated, {}) is True
    assert conwip_allows_release('bay', 0, saturated, {}) is True           # no recorded release
    assert conwip_allows_release('bay', 30, saturated, {'bay': 0}) is False  # 30 s < 60 s cap
    assert conwip_allows_release('bay', 59.5, saturated, {'bay': 0}) is False
    assert conwip_allows_release('bay', 60, saturated, {'bay': 0}) is True   # exactly one per 60 s
    assert conwip_allows_release('bay', 0, saturated, {'bay': 0}, protected=True) is True


# ------------------------------------------- group 3: constrained externality matching


def _edge(agent, job, cost, tier, durations=None):
    return DispatchEdge(agent_id=agent, job_id=job, self_cost=cost,
                        resource_durations=durations or {}, aging_tier=tier)


def _raw_baseline(edges):
    """Raw self-cost match: an invalid forecast forces the un-priced baseline."""
    return constrained_externality_match(
        edges, ControlState(0),
        Forecast(asof_s=-999, saturation_900={'b': .0}, saturation_1800={'b': .0}))


def _cheapest_unconstrained(edges, state, forecast, cardinality, tiers):
    """Brute-force the cheapest admissible match of exactly ``cardinality`` pairs."""
    priced = {(e.agent_id, e.job_id): adjusted_cost(e, state, forecast) for e in edges}
    best = None
    for subset in combinations(edges, cardinality):
        agents = [e.agent_id for e in subset]
        jobs = [e.job_id for e in subset]
        if len(set(agents)) != cardinality or len(set(jobs)) != cardinality:
            continue
        total = sum(priced[e.agent_id, e.job_id] for e in subset)
        key = (total, sorted((e.agent_id, e.job_id) for e in subset))
        if best is None or key < best[0]:
            best = (key, subset)
    assert best is not None
    return Counter(tiers[e.job_id] for e in best[1]), best[0][0]


def test_constrained_match_preserves_cardinality_forced_pairs_and_tier_quotas():
    edges = (
        _edge('A', 'j1', 1.0, 0, {('r0', 0): 100.0}),
        _edge('A', 'j4', 2.0, 1),
        _edge('B', 'j2', 1.0, 0, {('r0', 0): 100.0}),
        _edge('B', 'j4', 1.5, 1),
        _edge('B', 'j1', 20.0, 0, {('r0', 0): 100.0}),
        _edge('C', 'j3', 1.0, 0, {('r0', 0): 100.0}),
        _edge('C', 'j4', 3.1, 1),
        _edge('C', 'j2', 20.0, 0, {('r0', 0): 100.0}),
    )
    tiers = {'j1': 0, 'j2': 0, 'j3': 0, 'j4': 1}
    baseline = _raw_baseline(edges)
    assert len(baseline) == 3
    quota = Counter(tiers[job] for job in baseline.values())
    assert quota == Counter({0: 3})

    extreme = ControlState(0, {('r0', 0): 2.0})  # maximum published shadow price
    hot = constrained_externality_match(edges, extreme, forecast_ok(bay=0.0))
    assert len(hot) == len(baseline) == 3
    assert Counter(tiers[job] for job in hot.values()) == quota
    # The quota is binding: the unconstrained priced optimum would trade a tier-1 job in.
    cheapest_quota, cheapest_cost = _cheapest_unconstrained(edges, extreme, forecast_ok(bay=0.0), 3, tiers)
    assert cheapest_quota != quota
    assert cheapest_cost < sum(adjusted_cost(e, extreme, forecast_ok(bay=0.0)) for e in edges
                               if (e.agent_id, e.job_id) in {(a, j) for a, j in hot.items()})

    # Forced pairs win even against a contradictory caller-supplied baseline.
    forced = {'A': 'j4'}
    recomputed = constrained_externality_match(edges, ControlState(0),
                                               Forecast(asof_s=-999, saturation_900={'b': .0},
                                                        saturation_1800={'b': .0}),
                                               forced=forced,
                                               baseline_match={'A': 'j1', 'B': 'j2', 'C': 'j3'})
    assert recomputed['A'] == 'j4'
    assert len(recomputed) == len(set(recomputed.values()))
    forced_hot = constrained_externality_match(edges, extreme, forecast_ok(bay=0.0), forced=forced)
    assert forced_hot['A'] == 'j4'
    assert len(forced_hot) == len(recomputed)
    assert Counter(tiers[job] for job in forced_hot.values()) == Counter(tiers[job] for job in recomputed.values())

    # Duplicate forced jobs are infeasible: fail closed to an empty match, never a partial one.
    assert constrained_externality_match(edges, extreme, forecast_ok(bay=0.0),
                                         forced={'A': 'j1', 'B': 'j1'}) == {}

    # An inadmissible edge table (non-finite self cost) fails closed to an empty match.
    poisoned = (*edges, _edge('D', 'j1', inf, 0))
    assert constrained_externality_match(poisoned, extreme, forecast_ok(bay=0.0)) == {}
    # A non-finite shadow charge is refused instead of being clipped into a fake price.
    with pytest.raises(OverflowError):
        adjusted_cost(DispatchEdge('a', 'j', 1.0, {('r0', 0): 1e308}), ControlState(0, {('r0', 0): 1e10}),
                      forecast_ok(bay=0.0))


# ------------------------------------ group 4: discretionary charge deferral boundaries


def test_should_defer_discretionary_charge_mandatory_reserve_and_60s_cap():
    saturated = ControlState(0, saturated_bays=frozenset({'charger'}))
    kwargs = dict(free_compatible_count=0, soc_now=100.0, worst_case_soc_need=20.0,
                  hard_reserve_soc=10.0)

    mandatory, state = should_defer_discretionary_charge('v1', 'charger', 0, saturated,
                                                         mandatory=True, **kwargs)
    assert mandatory is False and dict(state.deferred_since) == {}

    # Below the hard reserve the decision fails closed into immediate charging.
    unsafe, _ = should_defer_discretionary_charge(
        'v1', 'charger', 0, saturated, free_compatible_count=0, soc_now=29.0,
        worst_case_soc_need=20.0, hard_reserve_soc=10.0)
    assert unsafe is False
    # Exact boundary (soc - need == reserve) keeps the margin legal and defers.
    boundary, latched = should_defer_discretionary_charge('v1', 'charger', 0, saturated,
                                                          free_compatible_count=0, soc_now=30.0,
                                                          worst_case_soc_need=20.0, hard_reserve_soc=10.0)
    assert boundary is True
    assert dict(latched.deferred_since) == {'v1': 0}

    # The latch never slides: 59 s still defers, 60 s releases the charge.
    at_59, still = should_defer_discretionary_charge('v1', 'charger', 59, latched, **kwargs)
    assert at_59 is True and dict(still.deferred_since) == {'v1': 0}
    at_60, released = should_defer_discretionary_charge('v1', 'charger', 60, latched, **kwargs)
    assert at_60 is False and dict(released.deferred_since) == {}

    # Not saturated, or a second compatible charger free, or any negative energy input: no deferral.
    assert should_defer_discretionary_charge('v1', 'charger', 0, ControlState(), **kwargs)[0] is False
    assert should_defer_discretionary_charge('v1', 'charger', 0, saturated,
                                             free_compatible_count=2, soc_now=100.0,
                                             worst_case_soc_need=20.0, hard_reserve_soc=10.0)[0] is False
    assert should_defer_discretionary_charge('v1', 'charger', 0, saturated,
                                             free_compatible_count=0, soc_now=nan,
                                             worst_case_soc_need=20.0, hard_reserve_soc=10.0)[0] is False


# ----------------------------------------- group 5: cooperative LNS2 / PBS repair gates


def test_repair_trigger_thresholds_are_inclusive_and_strict():
    config = RepairConfig()
    assert should_trigger_repair(30.0, 0.0, 0.0, config) is True       # >= 30 s
    assert should_trigger_repair(29.999, 0.0, 0.0, config) is False
    assert should_trigger_repair(0.0, 130.0001, 100.0, config) is True  # > 1.30x
    assert should_trigger_repair(0.0, 130.0, 100.0, config) is False    # exactly 1.30x does not
    assert should_trigger_repair(0.0, 10.0, 0.0, config) is False       # free-flow 0 is never a detour
    with pytest.raises(ValueError):
        RepairConfig(max_agents=9)
    with pytest.raises(ValueError):
        RepairConfig(budget_ns=-1)


def _eight_agent_conflict_snapshot():
    delayed = AgentRouteSpec(
        agent_id='X', trajectory=(lease('runA', 0, 40, owner='X'), lease('runB', 200, 240, owner='X')),
        delay_s=40.0, route_len=240.0, free_flow_len=200.0, blocked_s=60.0, blockers={'Y': 60.0})
    blocker = AgentRouteSpec(
        agent_id='Y', trajectory=(lease('runA', 0, 60, owner='Y'),),
        delay_s=0.0, route_len=60.0, free_flow_len=60.0, blocked_s=10.0, blockers={'X': 10.0})
    others = [
        AgentRouteSpec(agent_id=f'O{index}', trajectory=(lease(f'own{index}', 0, 20, owner=f'O{index}'),),
                       delay_s=5.0, route_len=20.0, free_flow_len=20.0)
        for index in range(6)
    ]
    agents = {spec.agent_id: spec for spec in (delayed, blocker, *others)}
    assert len(agents) == 8
    return FleetSnapshot(snapshot_version=1, agents=agents, now_s=0.0)


def test_repair_strictly_improves_eight_agent_neighborhood_with_zero_collisions():
    snapshot = _eight_agent_conflict_snapshot()
    config = RepairConfig(max_agents=8, budget_ns=2_000_000_000)
    patch = repair(snapshot, config)
    assert patch is not None
    assert patch.expected_version == snapshot.snapshot_version
    assert set(patch.trajectories) == set(snapshot.agents)   # full 8-agent neighborhood
    delays = {a: spec.delay_s for a, spec in snapshot.agents.items()}
    distances = {a: spec.route_len for a, spec in snapshot.agents.items()}
    incumbent = (max(delays.values()), sum(delays.values()), sum(distances.values()))
    assert patch.objective[0] < incumbent[0]
    assert patch.objective[1] < incumbent[1]
    assert patch.objective[2] <= incumbent[2]
    assert patch.delays['X'] == 0.0

    # Independent collision check of the proposed plan: exclusive, half-open intervals.
    rows = sorted((l.start_s, a, l.resource_id, l.end_s)
                  for a, route in patch.trajectories.items() for l in route)
    owners = {}
    for start, _agent, resource, end in rows:
        assert end > start
        owners.setdefault(resource, []).append((start, end))
    for resource, spans in owners.items():
        spans.sort()
        for (s0, e0), (s1, e1) in zip(spans, spans[1:]):
            assert s1 >= e0, f'collision on {resource}: {(s0, e0)} vs {(s1, e1)}'
    assert len(patch.shadow_reservations) == sum(len(r) for r in patch.trajectories.values())


def test_cas_rejects_stale_versions_and_budget_zero_cancels_immediately():
    snapshot = _eight_agent_conflict_snapshot()
    patch = repair(snapshot, RepairConfig(budget_ns=2_000_000_000))
    assert patch is not None

    stale_version, stale_state = apply_plan_patch_cas(2, snapshot, patch)
    assert stale_version == 2
    assert stale_state is snapshot
    assert tuple(l for a in sorted(stale_state.agents) for l in stale_state.agents[a].trajectory) == \
        tuple(l for a in sorted(snapshot.agents) for l in snapshot.agents[a].trajectory)
    assert apply_plan_patch_cas(snapshot.snapshot_version, snapshot, None) == (
        snapshot.snapshot_version, snapshot)

    new_version, new_state = apply_plan_patch_cas(snapshot.snapshot_version, snapshot, patch)
    assert new_version == snapshot.snapshot_version + 1
    assert new_state.snapshot_version == new_version
    assert new_state.agents['X'].delay_s == 0.0
    assert new_state.agents['O0'].delay_s == snapshot.agents['O0'].delay_s
    assert new_state.agents['O0'].route_len == snapshot.agents['O0'].route_len

    started = perf_counter_ns()
    assert repair(snapshot, RepairConfig(budget_ns=0)) is None
    assert perf_counter_ns() - started < 1_000_000_000


# ----------------------------------------------- group 6: WInk-TPG execution graph


def _events():
    return {key: ExecutionEvent(event_id=key, agent_id=f'agv-{key}', earliest_s=0.0)
            for key in ('A', 'B', 'C')}


def _snapshot(events, edges, *, version=0, reversed_edges=frozenset(), validator=None):
    return ExecutionSnapshot(snapshot_version=version, events=events, tpg_edges=tuple(edges),
                             reversed_edges=reversed_edges, validator=validator)


def test_coordinate_propagates_topological_delays_and_rear_clearance_exactly():
    events = _events()
    edges = (ExecutionEdge('A', 'B', 5.0, 1, False), ExecutionEdge('B', 'C', 7.0, 1, False))
    snapshot = _snapshot(events, edges)
    patch = coordinate(snapshot, _snapshot(events, edges), _deadline_ns())
    assert patch is not None and patch.repair_requested is False
    assert dict(patch.propagated_times) == {'A': 0.0, 'B': 5.0, 'C': 12.0}

    # A late but acknowledged rear clearance dependency dominates the propagated time.
    late = dict(events)
    late['B'] = ExecutionEvent(event_id='B', agent_id='agv-B', earliest_s=0.0,
                               clearance_acknowledged=True, actual_s=20.0)
    patch = coordinate(_snapshot(late, edges), _snapshot(late, edges), _deadline_ns())
    assert patch is not None
    assert dict(patch.propagated_times) == {'A': 0.0, 'B': 20.0, 'C': 27.0}

    # A dependency that would arrive after an acknowledged clearance is unachievable.
    impossible = dict(events)
    impossible['A'] = ExecutionEvent(event_id='A', agent_id='agv-A', earliest_s=0.0,
                                     clearance_acknowledged=True, actual_s=100.0)
    impossible['B'] = ExecutionEvent(event_id='B', agent_id='agv-B', earliest_s=0.0,
                                     clearance_acknowledged=True, actual_s=20.0)
    assert coordinate(_snapshot(impossible, edges), _snapshot(impossible, edges), _deadline_ns()) is None


def test_coordinate_rejects_cyclic_reversal_and_accepts_one_acyclic_reversal():
    cycle_events = _events()
    cyclic_edges = (
        ExecutionEdge('A', 'B', 0.0, 1, False),
        ExecutionEdge('B', 'C', 0.0, 1, False),
        ExecutionEdge('A', 'C', 0.0, 2, True, reverse_before='C', reverse_after='A', reverse_delay_s=0.0),
    )
    accepted_calls = []
    cyclic_patch = coordinate(
        _snapshot(cycle_events, cyclic_edges, validator=lambda edges, times: accepted_calls.append(1) or True),
        _snapshot(cycle_events, cyclic_edges, validator=lambda edges, times: accepted_calls.append(1) or True),
        _deadline_ns())
    assert cyclic_patch is not None
    assert tuple(cyclic_patch.tpg_edges) == cyclic_edges  # full rollback, byte-identical edges
    assert cyclic_patch.reversed_edges == frozenset()
    assert accepted_calls == []                            # the candidate never became admissible

    # X -> Y (10 s) reversed to Y -> X removes the only delay: gain 10 s >= published 2 s.
    reversal_events = {
        'A': ExecutionEvent(event_id='A', agent_id='agv-A', earliest_s=0.0),
        'X': ExecutionEvent(event_id='X', agent_id='agv-X', earliest_s=0.0),
        'Y': ExecutionEvent(event_id='Y', agent_id='agv-Y', earliest_s=0.0),
    }
    reversal_edges = (
        ExecutionEdge('A', 'X', 0.0, 1, False),
        ExecutionEdge('X', 'Y', 10.0, 2, True, reverse_before='Y', reverse_after='X', reverse_delay_s=0.0),
    )
    seen = []
    validator = lambda candidate, times: seen.append((candidate, times)) or True  # noqa: E731
    patch = coordinate(
        _snapshot(reversal_events, reversal_edges, validator=validator),
        _snapshot(reversal_events, reversal_edges, validator=validator),
        _deadline_ns())
    assert patch is not None
    assert len(seen) == 1
    assert patch.propagated_times['Y'] == 0.0
    assert (patch.tpg_edges[1].before, patch.tpg_edges[1].after) == ('Y', 'X')
    assert patch.tpg_edges[1].switchable is False
    assert patch.reversed_edges == frozenset({'X|Y'})

    # The reversal is applied once only: feeding the history back forbids a second one.
    second = coordinate(
        _snapshot(reversal_events, patch.tpg_edges, reversed_edges=patch.reversed_edges, validator=validator),
        _snapshot(reversal_events, patch.tpg_edges, reversed_edges=patch.reversed_edges, validator=validator),
        _deadline_ns())
    assert second is not None
    assert len(seen) == 1
    assert second.reversed_edges == frozenset({'X|Y'})
    assert (second.tpg_edges[1].before, second.tpg_edges[1].after) == ('Y', 'X')


def test_coordinate_three_consecutive_holds_request_repair_once_with_10s_cooldown():
    events = {
        'A': ExecutionEvent(event_id='A', agent_id='agv-A', earliest_s=0.0),
        'B': ExecutionEvent(event_id='B', agent_id='agv-B', earliest_s=0.0, certified_stop=True),
    }
    edges = (ExecutionEdge('A', 'B', 20.0, 1, False),)
    first = coordinate(_snapshot(events, edges), _snapshot(events, edges), _deadline_ns(),
                       hold_counts={}, last_repair_s={}, now_s=0.0)
    assert first is not None
    assert dict(first.holds) == {'agv-B': 2.0}     # hold length capped at 2 s
    assert dict(first.hold_counts) == {'agv-B': 1}
    assert first.repair_requested is False

    third = coordinate(_snapshot(events, edges), _snapshot(events, edges), _deadline_ns(),
                       hold_counts={'agv-B': 2}, last_repair_s={}, now_s=0.0)
    assert third is not None
    assert dict(third.hold_counts) == {'agv-B': 3}
    assert third.repair_requested is True
    assert dict(third.last_repair_s) == {'agv-B': 0.0}

    cooling = coordinate(_snapshot(events, edges), _snapshot(events, edges), _deadline_ns(),
                         hold_counts={'agv-B': 3}, last_repair_s={'agv-B': 0.0}, now_s=9.9)
    assert cooling is not None
    assert cooling.repair_requested is False
    assert dict(cooling.hold_counts) == {'agv-B': 4}

    cooled = coordinate(_snapshot(events, edges), _snapshot(events, edges), _deadline_ns(),
                        hold_counts={'agv-B': 3}, last_repair_s={'agv-B': 0.0}, now_s=10.0)
    assert cooled is not None
    assert cooled.repair_requested is True
    assert dict(cooled.last_repair_s) == {'agv-B': 10.0}


# ------------------------------------------------- group 7: KPI-4 harness smoke subprocess


def test_kpi4_100agv_harness_smoke_run_is_honest_and_exits_zero(tmp_path):
    assert TOOL.is_file()
    assert not TOOL.read_bytes().startswith(b'\xef\xbb\xbf')  # no BOM in the harness
    target = tmp_path / 'kpi4.json'
    completed = subprocess.run(
        [sys.executable, '-B', str(TOOL), '--seeds', '0', '--horizon-s', '1800',
         '--fleet-size', '100', '--scenario', 'Workshop-F', '--out-json', str(target)],
        stdin=subprocess.DEVNULL, cwd=str(ROOT), capture_output=True, text=True, timeout=900)
    assert completed.returncode == 0, completed.stderr
    report = json.loads(target.read_text(encoding='utf-8'))
    assert report['schema_version'].startswith('v400-kpi4')
    assert report['scenario'] == 'Workshop-F'
    assert report['fleet_size'] == 100
    assert report['horizon_s'] == 1800
    assert report['actuation_enabled'] is False
    assert len(report['config_sha256']) == 64
    assert int(report['config_sha256'], 16) >= 0
    assert len(report['seeds']) == 1
    row = report['seeds'][0]
    assert row['seed'] == 0 and row['fleet_size'] == 100
    assert row['actuation_enabled'] is False
    assert row['collisions'] == 0 and row['deadlocks'] == 0
    assert row['reservation_conflicts'] == 0
    assert sum(row['class_counts'].values()) == 100
    assert row['class_counts']['Universal_Heavy_AGV'] + row['class_counts']['Wheelset_AGV'] \
        + row['class_counts']['Flex_Medium_AGV'] + row['class_counts']['Light'] == 100
    assert set(row['sublines_served']) == {'bogie', 'wheelset', 'coupler', 'brake_valve', 'asrs'}
    assert set(row['step_latency_ms']) == {'p50', 'p95', 'max'}
    assert 0.0 <= row['step_latency_ms']['p50'] <= row['step_latency_ms']['p95'] \
        <= row['step_latency_ms']['max']
    assert row['evidence']['steps_measured'] == 60      # 1800 s / 30 s tick
    assert row['evidence']['sim_time_s'] == 1800.0
    assert row['evidence']['committed_frame_seq'] == row['evidence']['state_revision'] == 60
    assert isinstance(report['all_seeds_pass'], bool)
    assert row['cross_line_agv_share'] == 1.0
    assert sha256(json.dumps(row, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def test_constrained_externality_match_rejects_inadmissible_or_duplicate_baseline():
    """P1-02 regression: inadmissible or duplicate-job caller baselines must never escape validation."""
    only_edge = (_edge('A', 'J1', 10.0, 0),)
    bad_forecast = Forecast(asof_s=-999, saturation_900={'b': 0.0}, saturation_1800={'b': 0.0})
    good_forecast = forecast_ok(b=0.5)
    state = ControlState(0)

    # Off-table job J2 under invalid forecast AND under valid forecast must be recomputed to A->J1.
    assert constrained_externality_match(
        only_edge, state, bad_forecast, baseline_match={'A': 'J2'}) == {'A': 'J1'}
    assert constrained_externality_match(
        only_edge, state, good_forecast, baseline_match={'A': 'J2'}) == {'A': 'J1'}

    # Duplicate-job baseline with forced={} must be recomputed into a valid matching.
    dup_edges = (_edge('A', 'J1', 5.0, 0), _edge('B', 'J1', 6.0, 0), _edge('B', 'J2', 7.0, 0))
    res = constrained_externality_match(
        dup_edges, state, bad_forecast, forced={}, baseline_match={'A': 'J1', 'B': 'J1'})
    assert len(res) == len(set(res.values())) == 2
    assert all((a, j) in {(e.agent_id, e.job_id) for e in dup_edges} for a, j in res.items())

    # If edges are empty (no admissible fallback exists), off-table baseline fails closed to {}.
    assert constrained_externality_match(
        (), state, bad_forecast, baseline_match={'A': 'J2'}) == {}


def test_kpi4_kpis_rejects_between_tick_transient_violation_and_manual_transfer():
    """P1-04 regression: exact integer cross-line gate, strict exclusive_violations, & mid-tick violations."""
    import types
    from tools import verify_v400_kpi4_100agv_fullline as harness

    manifest = {'Universal_Heavy_AGV': 1}

    def _make_fake_session(*, exclusive=0, collisions=0, agv_cross=2_499_999, manual_cross=0, has_excl=True):
        agent = types.SimpleNamespace(vehicle=types.SimpleNamespace(name='Universal_Heavy_AGV'), legs=2)
        wagon = types.SimpleNamespace(completed_s=100.0)
        job = types.SimpleNamespace(released_s=0.0, assigned_s=5.0, delivered_s=50.0)
        eng_ns = dict(
            now=30.0, agents=[agent], wagons={1: wagon}, jobs=[job],
            collisions=collisions, headway_violations=0,
            monitor=types.SimpleNamespace(closed=[]),
            event_time_accounting=lambda: {'peak_busy_agvs': 1},
        )
        if has_excl:
            eng_ns['exclusive_violations'] = exclusive
        engine = types.SimpleNamespace(**eng_ns)
        sublines = {
            'bogie': {'outbound_agv': 1, 'return_agv': 1},
            'wheelset': {'outbound_agv': 1, 'return_agv': 1},
            'coupler': {'outbound_agv': 1, 'return_agv': 1},
            'brake_valve': {'outbound_agv': 1, 'return_agv': 1},
            'asrs_warehouse': {'asrs_transfers': 1},
        }
        tracker = types.SimpleNamespace(to_dict=lambda: {
            'sublines': sublines,
            'cross_line_agv_transfers': agv_cross,
            'cross_line_manual_transfers': manual_cross,
        })
        frame = types.SimpleNamespace(actuation_enabled=False, frame_seq=1, state_revision=1)
        return types.SimpleNamespace(_engine=engine, subline_tracker=tracker, latest_frame=frame)

    # Baseline valid case passes.
    ok_row = harness._kpis(_make_fake_session(), 0, manifest, [1.0])
    assert ok_row['passed'] is True

    # 1 manual transfer out of 2,500,000 rounds to 1.000000 but MUST fail exact integer predicate.
    manual_row = harness._kpis(_make_fake_session(agv_cross=2_499_999, manual_cross=1), 0, manifest, [1.0])
    assert manual_row['cross_line_agv_share'] == 1.0
    assert manual_row['passed'] is False

    # Zero cross-line transfers MUST fail (never default to 1.0).
    zero_row = harness._kpis(_make_fake_session(agv_cross=0, manual_cross=0), 0, manifest, [1.0])
    assert zero_row['cross_line_agv_share'] == 0.0
    assert zero_row['passed'] is False

    # Missing exclusive_violations attribute MUST raise (no silent default to 0).
    with pytest.raises(AttributeError):
        harness._kpis(_make_fake_session(has_excl=False), 0, manifest, [1.0])

    # Producer-side between-tick temporal coverage proof on the real KPI-4 production harness session:
    # (a) _session() enables audit_exclusive=True synchronously on the real RFMarsEngine calendar;
    # (b) a transient overlap strictly between t=0 and t=30s increments engine.exclusive_violations;
    # (c) that violation persists past session.step_to(30.0) into _kpis() and triggers hard_failures().
    import argparse
    from amr_sched.unified_runtime.rf_mars_engine import _Claim
    ns = argparse.Namespace(scenario='Workshop-F', fleet_size=10, horizon_s=60, tick_s=30.0, enable_v400=True)
    small_manifest = harness.scaled_manifest(10)
    real_session = harness._session(0, ns, small_manifest)
    eng = real_session._engine
    assert eng.calendar.audit_exclusive is True
    assert eng.exclusive_violations == 0
    eng.calendar.commit((_Claim('node:mid_tick_probe', 5, 10, 'agv-1'),))
    with pytest.raises(RuntimeError, match='Guarded tour changed before reservation commit'):
        eng.calendar.commit((_Claim('node:mid_tick_probe', 6, 9, 'agv-2'),))
    eng.calendar.bookings['node:mid_tick_audit'] = [(5, 10, 'agv-1')]
    with pytest.raises(AssertionError, match='Overlapping exclusive lease'):
        eng.calendar.commit((_Claim('node:mid_tick_audit', 6, 9, 'agv-2'),))
    real_session.step_to(30.0)
    assert eng.exclusive_violations >= 1
    row = harness._kpis(real_session, 0, small_manifest, [1.0])
    assert row['reservation_conflicts'] >= 1
    assert row['passed'] is False
    assert any('reservation_conflicts' in msg for msg in harness.hard_failures({'fleet_size': 10, 'seeds': [row]}))
