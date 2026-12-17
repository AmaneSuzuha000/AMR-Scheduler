"""H0-A corridor fallback and opt-in multi-visit reservation checks."""
from __future__ import annotations

from random import Random

from amr_sched.algorithms.action_marginal_value import build_route_intervals
from amr_sched.algorithms.unified_shop_model import (
    CausalShopSnapshot,
    CausalTransportLeg,
    DecisionVector,
    UnifiedShopModel,
    first_unblocked_departure,
    route_visit_intervals,
)


def require(cond: bool, msg: str) -> None:
    """Keep verification active when Python runs with optimization enabled."""
    if not cond:
        raise AssertionError(msg)


def _conflict_free(
    departure: float,
    visits,
    bookings,
) -> bool:
    return all(
        not (departure + a < e and departure + b > s)
        for key, a, b in visits
        if b > a
        for s, e in bookings.get(key, ())
        if e > s
    )


def _brute_force_earliest(available: int, visits, bookings) -> float:
    """Independent integer-tick enumerator used by the differential test."""
    departure = available
    while not _conflict_free(departure, visits, bookings):
        departure += 1
    return float(departure)


def test_long_booking_chain_uses_exact_earliest_fallback() -> None:
    visits = (('corridor', 0.0, 10.0),)
    chained = tuple((float(i * 10), float((i + 1) * 10)) for i in range(45))
    bookings = {'corridor': tuple(reversed(chained))}

    departure = first_unblocked_departure(0.0, visits, bookings)

    require(departure == 450.0, f'Expected departure 450, got {departure}')
    require(_conflict_free(departure, visits, bookings), 'Long-chain departure still conflicts')
    require(not _conflict_free(departure - 1.0, visits, bookings), 'Departure is not earliest')


def test_endpoint_touching_has_no_spurious_delay() -> None:
    visits = (('corridor', 0.0, 10.0),)
    require(
        first_unblocked_departure(0.0, visits, {'corridor': ((10.0, 20.0),)}) == 0.0,
        'A visit ending at a booking start must be allowed',
    )
    require(
        first_unblocked_departure(10.0, visits, {'corridor': ((0.0, 10.0),)}) == 10.0,
        'A visit starting at a booking end must be allowed',
    )


def test_route_visit_intervals_preserve_multi_visit_gap() -> None:
    steps = (
        (105.0, 110.0, ('corridor',)),
        (140.0, 145.0, ('corridor',)),
    )
    kwargs = {
        'origin_key': 'origin',
        'dest_key': 'destination',
        'total_duration_s': 50.0,
    }
    preserved = route_visit_intervals(steps, 100.0, **kwargs)
    collapsed = build_route_intervals(steps, 100.0, **kwargs)
    preserved_corridor = tuple((a, b) for key, a, b in preserved if key == 'corridor')
    collapsed_corridor = tuple((a, b) for key, a, b in collapsed if key == 'corridor')

    require(
        preserved_corridor == ((5.0, 10.0), (40.0, 45.0)),
        f' separate visits were merged: {preserved_corridor}',
    )
    require(collapsed_corridor == ((5.0, 45.0),), f'Unexpected baseline: {collapsed_corridor}')

    # At departure 120 the two visits touch opposite ends of [130, 160).
    # The collapsed [125, 165) reservation instead overlaps that booking.
    bookings = {'corridor': ((130.0, 160.0),)}
    preserved_departure = first_unblocked_departure(100.0, preserved, bookings)
    collapsed_departure = first_unblocked_departure(100.0, collapsed, bookings)
    require(preserved_departure == 120.0, f'Gap was not usable: {preserved_departure}')
    require(collapsed_departure == 155.0, f'Unexpected collapsed departure: {collapsed_departure}')
    require(_conflict_free(preserved_departure, preserved, bookings), 'Preserved visits conflict')


def test_cascading_conflict_rechecks_earlier_resource() -> None:
    visits = (
        ('A', 0.0, 10.0),
        ('B', 20.0, 30.0),
    )
    bookings = {
        'A': ((30.0, 45.0),),
        'B': ((20.0, 50.0),),
    }

    departure = first_unblocked_departure(0.0, visits, bookings)

    require(departure == 45.0, f'Expected cascading departure 45, got {departure}')
    require(_conflict_free(departure, visits, bookings), 'Cascading departure conflicts')
    require(not _conflict_free(30.0, visits, bookings), 'Fixture does not cascade back to A')


def test_first_unblocked_departure_matches_integer_brute_force() -> None:
    rng = Random(20260319)
    for case in range(40):
        available = rng.randrange(0, 11)
        visits = []
        bookings = {}
        for resource_index in range(rng.randrange(1, 4)):
            key = f'r{resource_index}'
            cursor = rng.randrange(0, 6)
            for _ in range(rng.randrange(1, 4)):
                start = cursor + rng.randrange(0, 8)
                end = start + rng.randrange(1, 9)
                visits.append((key, float(start), float(end)))
                cursor = end + rng.randrange(0, 8)
            resource_bookings = []
            for _ in range(rng.randrange(0, 7)):
                start = rng.randrange(-10, 100)
                end = start + rng.randrange(0, 13)
                resource_bookings.append((float(start), float(end)))
            rng.shuffle(resource_bookings)
            bookings[key] = tuple(resource_bookings)
        rng.shuffle(visits)

        actual = first_unblocked_departure(float(available), visits, bookings)
        expected = _brute_force_earliest(available, visits, bookings)
        require(
            actual == expected,
            f'Case {case}: exact={actual}, brute={expected}, visits={visits}, bookings={bookings}',
        )
        require(_conflict_free(actual, visits, bookings), f'Case {case}: result conflicts')


def test_unified_shop_model_long_calendar_chain_fallback() -> None:
    visits = (('corridor', 0.0, 10.0),)
    chained = tuple((float(i * 10), float((i + 1) * 10)) for i in range(45))
    # Reverse order makes the legacy loop advance only one booking per pass.
    bookings = {'corridor': tuple(reversed(chained))}
    leg = CausalTransportLeg(
        job_id=1,
        wagon_id=None,
        component='bogie',
        phase='outbound',
        origin='origin',
        destination='destination',
        released_s=0.0,
        due_s=1000.0,
        eligible_agents=(0,),
        empty_time_by_agent={0: 7.0},
        loaded_time_by_agent={0: 20.0},
        dock_time_by_agent={0: 5.0},
        route_intervals_by_agent={0: visits},
    )
    snapshot = CausalShopSnapshot(
        now_s=0.0,
        wagons=(),
        bay_ops=(),
        bay_frontier_s={},
        locked_transports=(),
        decision_transports=(leg,),
        agent_available_s={0: 0.0},
        agent_classes={0: object()},
        inter_job_empty_s={},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
        calendar_bookings=bookings,
    )
    model = UnifiedShopModel(snapshot)
    decision = DecisionVector(
        transport_assignments={1: 0},
        transport_order=(1,),
        bay_assignments={},
        bay_queues={},
    )

    overrides = model._compute_corridor_release_overrides(decision)

    require(overrides == {'tr:1': 457.0}, f'Unexpected release overrides: {overrides}')
    departure = overrides['tr:1'] - 7.0
    require(departure == 450.0, f'Expected integrated departure 450, got {departure}')
    require(_conflict_free(departure, visits, bookings), 'Integrated departure still conflicts')
