"""Stage H0.5/H1 standalone UOK-RH algorithmic witnesses.

Every runtime check uses require(), so this suite remains effective under -O.
"""
from __future__ import annotations

from dataclasses import replace
from statistics import fmean
from time import perf_counter

from amr_sched.algorithms.unified_shop_model import (
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    CausalWagon,
    extract_causal_shop_snapshot,
)
from amr_sched.algorithms.uok_rh import (
    EntityKeyedCRN,
    PrefixAction,
    UokRhConfig,
    compute_temporal_hall_opportunity_cost,
    rollout_prefix_action,
    solve_uok_rh,
    validate_prefix,
)
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class _Vehicle:
    def __init__(self, *components: str) -> None:
        self.components = frozenset(components)

    def permits(self, component: str, payload: int = 1) -> bool:
        del payload
        return component in self.components


def _leg(
    job_id: int,
    *,
    component: str = 'brake_valve',
    eligible: tuple[int, ...] = (1,),
    released: float = 0.0,
    due: float = 1000.0,
    empty: dict[int, float] | None = None,
    loaded: dict[int, float] | None = None,
    route: dict[int, tuple[tuple[str, float, float], ...]] | None = None,
    locked: bool = False,
) -> CausalTransportLeg:
    return CausalTransportLeg(
        job_id=job_id,
        wagon_id=job_id,
        component=component,
        phase='outbound',
        origin='origin',
        destination='destination',
        released_s=released,
        due_s=due,
        locked=locked,
        eligible_agents=eligible,
        empty_time_by_agent=empty or {aid: 0.0 for aid in eligible},
        loaded_time_by_agent=loaded or {aid: 10.0 for aid in eligible},
        dock_time_by_agent={aid: 5.0 for aid in eligible},
        route_intervals_by_agent=route or {},
    )


def _snapshot(
    legs: tuple[CausalTransportLeg, ...],
    *,
    available: dict[int, float] | None = None,
    classes: dict[int, _Vehicle] | None = None,
    wagons: tuple[CausalWagon, ...] = (),
    ops: tuple[CausalBayOp, ...] = (),
    future: tuple[CausalTransportLeg, ...] = (),
    bookings: dict[str, tuple[tuple[float, float], ...]] | None = None,
) -> CausalShopSnapshot:
    agents = available or {aid: 0.0 for leg in legs for aid in leg.eligible_agents}
    snapshot = CausalShopSnapshot(
        now_s=0.0,
        wagons=wagons,
        bay_ops=ops,
        bay_frontier_s={bay: 0.0 for op in ops for bay in op.compatible_bays},
        locked_transports=(),
        decision_transports=legs,
        agent_available_s=agents,
        agent_classes=classes or {aid: _Vehicle('brake_valve', 'wheelset') for aid in agents},
        inter_job_empty_s={},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
        calendar_bookings=bookings or {},
    )
    if future:
        # Current native snapshots use future recourse bay operations.  This
        # fixture also exercises the Stage H explicit future-transport alias.
        object.__setattr__(snapshot, 'future_transports', future)
    return snapshot


def _basic() -> CausalShopSnapshot:
    return _snapshot((
        _leg(1, eligible=(1, 2)),
        _leg(2, eligible=(1, 2)),
    ))


def test_validate_prefix_all_reason_codes_and_immutability() -> None:
    snap = _basic()
    valid = PrefixAction(((1, 1), (2, 2)))
    require(validate_prefix(snap, valid).valid, 'Injective available matching rejected')
    require(
        validate_prefix(snap, PrefixAction(((1, 1), (1, 2)))).reason_code == 'DUPLICATE_CARRIER',
        'Duplicate carrier not detected',
    )
    require(
        validate_prefix(snap, PrefixAction(((1, 1), (2, 1)))).reason_code == 'DUPLICATE_JOB',
        'Duplicate job not detected',
    )
    require(
        validate_prefix(snap, PrefixAction(((1, 99),))).reason_code == 'UNAVAILABLE_JOB',
        'Unknown job not detected',
    )
    ineligible = _snapshot((_leg(1, eligible=(2,)),), available={1: 0.0, 2: 0.0})
    require(
        validate_prefix(ineligible, PrefixAction(((1, 1),))).reason_code == 'INELIGIBLE_CARRIER',
        'Ineligible carrier not detected',
    )
    busy = _snapshot((_leg(1, eligible=(1,)),), available={1: 5.0})
    require(
        validate_prefix(busy, PrefixAction(((1, 1),))).reason_code == 'BUSY_OR_UNAVAILABLE_CARRIER',
        'Busy carrier not detected',
    )
    committed = _snapshot((_leg(1, locked=True),))
    require(
        validate_prefix(committed, PrefixAction(((1, 1),))).reason_code == 'UNCOMMITTED_VIOLATION',
        'Committed job not protected',
    )
    empty = PrefixAction(())
    require(
        validate_prefix(snap, empty).reason_code == 'EMPTY_WITHOUT_DEFER',
        'Empty implicit deferral accepted',
    )
    deferred = PrefixAction((), deferred_jobs=frozenset({1, 2}))
    require(validate_prefix(snap, deferred).valid, 'Explicit full deferral rejected')
    before = (
        snap.now_s,
        snap.decision_transports,
        dict(snap.agent_available_s),
        dict(snap.calendar_bookings),
        valid.ordered_pairs,
        valid.deferred_jobs,
    )
    validate_prefix(snap, valid)
    after = (
        snap.now_s,
        snap.decision_transports,
        dict(snap.agent_available_s),
        dict(snap.calendar_bookings),
        valid.ordered_pairs,
        valid.deferred_jobs,
    )
    require(before == after, 'Validation mutated snapshot or action')


def test_entity_keyed_crn_is_order_invariant_nominal_and_antithetic() -> None:
    crn = EntityKeyedCRN(7727)
    entities = tuple((f'wagon:{wagon}', f'op:{op}') for wagon, op in ((1, 'a'), (1, 'b'), (2, 'a')))
    forward = {(entity, op): crn.uniform(7, entity, op) for entity, op in entities}
    reverse = {(entity, op): crn.uniform(7, entity, op) for entity, op in reversed(entities)}
    require(forward == reverse, 'Evaluation order shifted an entity draw')
    other_candidate = crn.uniform(7, 'wagon:999', 'op:new')
    require(0.0 < other_candidate < 1.0, 'Uniform draw is not strictly interior')
    require(forward == {(e, o): crn.uniform(7, e, o) for e, o in entities}, 'Candidate changed CRN draws')
    require(crn.duration_multiplier(0, 'wagon:1', 'op:a') == 1.0, 'Scenario zero is not nominal')
    require(not crn.rework_triggered(0, 1, 'wheelset', 1.0), 'Scenario zero triggered rework')
    low, high = 1.0 - 2.0 * crn.duration_cv, 1.0 + 2.5 * crn.duration_cv
    for scenario in range(1, 9):
        value = crn.duration_multiplier(scenario, 'wagon:1', 'op:a')
        require(low <= value <= high, f'Duration draw outside support: {value}')
    odd = crn.duration_multiplier(1, 'wagon:1', 'op:a')
    even = crn.duration_multiplier(2, 'wagon:1', 'op:a')
    require(odd != even, 'Antithetic scenarios reused the same uniform draw')


def test_specialized_carrier_hall_witness_beats_myopic_incumbent() -> None:
    ordinary = _leg(
        1,
        eligible=(1, 2),
        empty={1: 0.0, 2: 20.0},
        loaded={1: 50.0, 2: 50.0},
    )
    urgent = _leg(
        2,
        component='wheelset',
        eligible=(1,),
        released=30.0,
        due=80.0,
    )
    snap = _snapshot(
        (ordinary,),
        classes={1: _Vehicle('wheelset', 'brake_valve'), 2: _Vehicle('brake_valve')},
        future=(urgent,),
    )
    myopic = PrefixAction(((1, 1),))
    flexible = PrefixAction(((2, 1),))
    myopic_price = compute_temporal_hall_opportunity_cost(snap, myopic, {1: 60.0})
    flexible_price = compute_temporal_hall_opportunity_cost(snap, flexible, {2: 80.0})
    require(myopic_price > 0.0, 'Diverting the unique specialized carrier was not priced')
    require(flexible_price == 0.0, 'Ordinary-only carrier incurred a false scarcity price')
    cfg = UokRhConfig(
        deterministic_budget=True,
        min_advantage_margin_s=0.01,
        max_evals=64,
        top_k_finalists=4,
    )
    solution = solve_uok_rh(snap, myopic, cfg)
    require(solution.improved, f'Hall-guided search did not commit: {solution}')
    require(solution.action.ordered_pairs == ((2, 1),), f'Wrong flexible assignment: {solution.action}')
    require(solution.chosen_cost < solution.incumbent_cost, 'Chosen cost did not improve')


def test_corridor_order_plateau_witness_discovers_better_order() -> None:
    shared_route = {
        1: (('lane:bottleneck', 0.0, 100.0),),
        2: (('lane:bottleneck', 0.0, 100.0),),
    }
    urgent = _leg(1, eligible=(1,), due=50.0, route=shared_route)
    relaxed = _leg(2, eligible=(2,), due=1000.0, route=shared_route)
    wagons = (
        CausalWagon(1, 0.0, 50.0, terminal_predecessors=('tr:1',)),
        CausalWagon(2, 0.0, 1000.0, terminal_predecessors=('tr:2',)),
    )
    snap = _snapshot((urgent, relaxed), wagons=wagons)
    incumbent = PrefixAction(((2, 2), (1, 1)))
    cfg = UokRhConfig(deterministic_budget=True, min_advantage_margin_s=0.01, max_evals=48)
    solution = solve_uok_rh(snap, incumbent, cfg)
    require(solution.improved, f'Order plateau was not escaped: {solution}')
    require(solution.action.ordered_pairs == ((1, 1), (2, 2)), 'Urgent job was not moved first')
    outcome = rollout_prefix_action(
        snap, solution.action, crn=EntityKeyedCRN(1), scenario_idx=0,
    )
    require(outcome.prefix_departures[1] == 0.0, 'First departure was delayed')
    require(outcome.prefix_departures[2] == 100.0, 'Exact corridor packing was not applied')


def _variance_snapshot() -> tuple[CausalShopSnapshot, PrefixAction, PrefixAction]:
    leg = _leg(1, eligible=(1, 2), loaded={1: 10.0, 2: 9.99})
    wagon = CausalWagon(1, 0.0, 1000.0, terminal_predecessors=('op:work',))
    op = CausalBayOp('op:work', 1, 'wheelset', 1000.0, ('bay:wheelset:0',), predecessors=('tr:1',))
    snap = _snapshot((leg,), wagons=(wagon,), ops=(op,))
    return snap, PrefixAction(((1, 1),)), PrefixAction(((2, 1),))


def _trial_advantages(use_crn: bool) -> list[float]:
    snap, baseline, candidate = _variance_snapshot()
    estimates: list[float] = []
    for trial in range(20):
        common = EntityKeyedCRN(9000 + trial, duration_cv=0.30, rework_prob_default=0.0)
        differences = []
        for scenario in range(1, 5):
            if use_crn:
                base_crn = candidate_crn = common
            else:
                base_crn = EntityKeyedCRN(100000 + 101 * trial + scenario, duration_cv=0.30, rework_prob_default=0.0)
                candidate_crn = EntityKeyedCRN(200000 + 103 * trial + scenario, duration_cv=0.30, rework_prob_default=0.0)
            base = rollout_prefix_action(snap, baseline, crn=base_crn, scenario_idx=scenario)
            other = rollout_prefix_action(snap, candidate, crn=candidate_crn, scenario_idx=scenario)
            differences.append(base.scalar_cost - other.scalar_cost)
        estimates.append(fmean(differences))
    return estimates


def _variance(values: list[float]) -> float:
    mean = fmean(values)
    return fmean([(value - mean) ** 2 for value in values])


def test_crn_strictly_reduces_paired_estimator_variance_over_20_trials() -> None:
    paired = _trial_advantages(True)
    independent = _trial_advantages(False)
    paired_var = _variance(paired)
    independent_var = _variance(independent)
    require(
        paired_var < independent_var,
        f'CRN did not reduce variance: paired={paired_var}, independent={independent_var}',
    )


def test_validation_gate_rejects_noisy_non_improving_candidate() -> None:
    snap, incumbent, _ = _variance_snapshot()
    cfg = UokRhConfig(
        deterministic_budget=True,
        n_search_scenarios=1,
        n_val_scenarios=4,
        use_crn=False,
        top_k_finalists=2,
        min_advantage_margin_s=0.0,
        lcb_z=1.0,
        max_evals=32,
        seed=17,
    )
    solution = solve_uok_rh(snap, incumbent, cfg)
    require(not solution.improved, f'Noisy candidate passed validation: {solution}')
    require(solution.action == incumbent, 'Rejected solution did not return exact incumbent')
    require(solution.gate_reason == 'VALIDATION_LCB', f'Unexpected gate: {solution.gate_reason}')


def test_deterministic_six_job_twelve_agent_budget_and_repeatability() -> None:
    legs = tuple(
        _leg(index + 1, eligible=tuple(range(12)), loaded={aid: 10.0 + index for aid in range(12)})
        for index in range(6)
    )
    snap = _snapshot(legs, available={aid: 0.0 for aid in range(12)})
    incumbent = PrefixAction(tuple((aid, aid + 1) for aid in range(6)))
    cfg = UokRhConfig(
        deterministic_budget=True,
        max_evals=64,
        top_k_finalists=4,
        min_advantage_margin_s=0.0,
    )
    started = perf_counter()
    first = solve_uok_rh(snap, incumbent, cfg)
    elapsed_ms = (perf_counter() - started) * 1000.0
    second = solve_uok_rh(snap, incumbent, cfg)
    require(validate_prefix(snap, first.action).valid, '6x12 solution is invalid')
    require(first == replace(second, solve_ms=first.solve_ms), 'Deterministic budget was not repeatable')
    require(elapsed_ms < 25.0, f'6x12 deterministic solve took {elapsed_ms:.3f} ms')


def test_live_snapshot_smoke_and_solve_latency() -> None:
    spec = load_scenario('railway03_slp')
    workload = make_workload(
        13101,
        waves=1,
        wagons_per_wave=3,
        wave_period_s=1200,
        release_jitter_s=0,
    )
    session = UnifiedSession.from_preset(
        'stage-h1-uok-rh-smoke',
        spec,
        preset='M2-Ext-Unified',
        workload=workload,
        config=RunConfig(seed=13101, fleet_size=4, horizon_s=6000),
        deterministic_v400_budget=True,
    )
    session.step_to(900)
    snap = extract_causal_shop_snapshot(session._engine, preserve_route_visits=True)
    incumbent = PrefixAction((), deferred_jobs=frozenset(
        leg.job_id for leg in snap.decision_transports
    ))
    require(validate_prefix(snap, incumbent).valid, 'Live explicit-defer incumbent is invalid')
    cfg = UokRhConfig(
        budget_ms=80.0,
        deterministic_budget=True,
        max_evals=40,
        top_k_finalists=3,
        min_advantage_margin_s=0.0,
    )
    solution = solve_uok_rh(snap, incumbent, cfg)
    require(validate_prefix(snap, solution.action).valid, 'Live solution is not executable')
    require(solution.solve_ms < 100.0, f'Live solve took {solution.solve_ms:.3f} ms')
    print(
        f'LIVE_UOK_RH epoch={cfg.epoch_index} now_s={snap.now_s:.1f} '
        f'jobs={len(snap.decision_transports)} solve_ms={solution.solve_ms:.3f}'
    )


def test_long_booking_chain_and_latency_lcb_gate() -> None:
    # 80 contiguous bookings must pack cleanly in a single linear pass (>64 intervals).
    bookings = {'bay:wheelset:0': tuple((float(i * 10), float((i + 1) * 10)) for i in range(80))}
    leg = _leg(1, eligible=(1,))
    op = CausalBayOp('op:work', 1, 'wheelset', 15.0, ('bay:wheelset:0',), predecessors=('tr:1',))
    wagon = CausalWagon(1, 0.0, 2000.0, terminal_predecessors=('op:work',))
    snap = _snapshot((leg,), wagons=(wagon,), ops=(op,), bookings=bookings)
    out = rollout_prefix_action(snap, PrefixAction(((1, 1),)), crn=EntityKeyedCRN(7), scenario_idx=0)
    require(out.wagon_completion_s[1] == 815.0, f'Expected 815.0 after 80 bookings, got {out.wagon_completion_s[1]}')

    # Huge latency penalty (seconds unit, not milliseconds) must block marginal improvement.
    ordinary = _leg(1, eligible=(1, 2), empty={1: 0.0, 2: 20.0}, loaded={1: 50.0, 2: 50.0})
    urgent = _leg(2, component='wheelset', eligible=(1,), released=30.0, due=80.0)
    hall_snap = _snapshot(
        (ordinary,),
        classes={1: _Vehicle('wheelset', 'brake_valve'), 2: _Vehicle('brake_valve')},
        future=(urgent,),
    )
    blocked = solve_uok_rh(
        hall_snap,
        PrefixAction(((1, 1),)),
        UokRhConfig(
            deterministic_budget=True,
            min_advantage_margin_s=0.01,
            latency_penalty_per_s=1e9,
            max_evals=32,
        ),
    )
    require(not blocked.improved, f'Latency penalty failed to block marginal commit: {blocked}')
