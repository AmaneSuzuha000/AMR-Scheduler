"""Independent small exact-oracle, commit safety and online causality gates."""
from dataclasses import replace
from heapq import heappop, heappush

import pytest

from amr_sched.reservation import ReservationTable
from amr_sched.rf_mars.hetero_fleet import MEDIUM
from amr_sched.rf_mars.schema import Arc, Capacity, Node, STAGES, Topology, Zone
from amr_sched.rf_mars.traffic import Closure, RoadRouter, Step
from amr_sched.unified_runtime._adaptive_traffic_native import library
from amr_sched.unified_runtime.meso_traffic_bridge import MesoTrafficBridge, P
from amr_sched.unified_runtime.rf_mars_engine import _GuardedCalendar, _Claim
from amr_sched.unified_runtime.spatiotemporal_planner import (
    T0, T2, T3, WAIT, StaleTrajectory, TrajectoryRejected, UnifiedEACPSIPPPlanner,
    segmented_steps, verify_guarded_trajectory,
)
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import SaturatedEngine, run_saturated


def micro(kind):
    nodes = {n: Node(n, i, 0, 'z', 'staging' if n == 's' else 'dock' if n == 'g' else 'junction', Capacity(1, 3))
             for i, n in enumerate(('s', 'x', 'y', 'g', 'u', 'v', 'w'))}
    pairs = [('s', 'x'), ('x', 'y'), ('y', 'g'), ('u', 'v'), ('v', 'w'), ('w', 'g')]
    if kind in ('clearance', 'native_detour'):
        pairs += [('s', 'g')]
    arcs = tuple(Arc(a, b, f'lane:{a}{b}', 1, 1, Capacity(2, 6),
                     1 if (a, b) == ('s', 'g') and kind == 'clearance' else 3) for a, b in pairs)
    topo = Topology('G3 oracle', (Zone('z', '', 'test', ()),), nodes, arcs,
                    {n: ('g',) for n in STAGES}, ('s',))
    locks, follow, directions = {}, {}, {}
    if kind == 'reversal':
        follow = {k: dict(group_id='arterial', headway_s=2, capacity=2) for k in ('lane:xy', 'lane:uv')}
        directions = {('lane:uv', 'u', 'v'): -1, ('lane:xy', 'x', 'y'): 1}
    if kind in ('spur', 'intersection'):
        lock = 'group:bay_spur_4' if kind == 'spur' else 'conflict:corridor1:corridor2'
        resources = ('lane:xy', 'lane:uv', 'lane:vw', 'lane:wg') if kind == 'spur' else ('lane:xy', 'lane:uv')
        locks = {r: ((lock, 1),) for r in resources}
    closures = [Closure('lane:xy', 0, 12, 'test')] if kind in ('closure', 'forbidden_wait') else []
    if kind == 'blocked_haven':
        closures = [Closure('lane:xy', 0, 12, 'test'), Closure('node:s', 4, 30, 'test')]
    cal = _GuardedCalendar(closures, locks, ReservationTable, follow, directions)
    if kind in ('spur', 'intersection', 'reversal'):
        road = (Step('lane:uv', MEDIUM.travel_s(arcs[3])), Step('node:v', 1))
        _, _, claims = cal.plan(road, 4, 'opposing', start_node='u')
        cal.commit(claims)
    if kind == 'delayed_clearance':
        cal.commit(((_Claim('lane:xy', 3, 13, 'prior'),), ()))
    return topo, cal


def oracle(topology, calendar, vehicle, limit):
    """Brute-force (node,t) Dijkstra; resources checked by direct interval scans."""
    q, visited = [(0, 's')], set()
    overlaps = lambda a, b, c, d: a < d and c < b
    while q:
        time, node = heappop(q)
        if (node, time) in visited or time > limit:
            continue
        visited.add((node, time))
        if node == 'g':
            return time
        def blocked(resource, start, occupied_end, lease_end):
            return (any(overlaps(start, occupied_end, a, b) for a, b in calendar.closures.get(resource, ())) or
                    any(overlaps(start, lease_end, a, b) for a, b, _ in calendar.bookings.get(resource, ())))
        if node == 's' and not blocked('node:s', time, time + 1, time + 1):
            heappush(q, (time + 1, node))
        for arc in topology.outgoing[node]:
            if arc.max_vehicle_units < vehicle.footprint:
                continue
            target, lane = arc.target, arc.resource
            arrive = time + vehicle.travel_s(arc)
            available = not blocked(f'node:{target}', arrive, arrive + 1, arrive + 1)
            if lane in calendar.follow_meta:
                meta = calendar.follow_meta[lane]
                direction = calendar.follow_directions[lane, node, target]
                group = meta['group_id']
                if any(direction != d and overlaps(time, arrive + 1, a, b + 1)
                       for a, b, d, _ in calendar.follow_bookings.get(f'corridor:{group}', ())):
                    available = False
                same = 0
                for a, b, d, _, h, *_ in calendar.follow_bookings.get(lane, ()):
                    if d != direction:
                        available &= not overlaps(time, arrive + 1, a, b + 1)
                    else:
                        same += overlaps(time, arrive, a, b)
                        available &= abs(time - a) >= h and (arrive - b if time >= a else b - arrive) >= h
                available &= same < meta['capacity']
                available &= not blocked(lane, time, arrive, arrive)
                available &= not blocked(f'follow_gate:{group}:{lane}', time, time + meta['headway_s'], time + meta['headway_s'])
            else:
                available &= not blocked(lane, time, arrive, arrive + 1)
            for lock, pad in calendar.locks.get(lane, ()):
                available &= not blocked(lock, time, arrive, arrive + pad)
            if available:
                heappush(q, (arrive + 1, target))
    return None


MICROS = ('native_detour', 'forbidden_wait', 'reversal', 'spur', 'intersection', 'delayed_clearance',
          'clearance', 'blocked_haven', 'closure')


def compare(kind, native):
    topo, cal = micro(kind)
    planner = UnifiedEACPSIPPPlanner(RoadRouter(topo), native=native, max_expansions=5000)
    limit = 24
    expected = oracle(topo, cal, MEDIUM, limit)
    steps = planner.plan_leg(cal, MEDIUM, 's', Step('node:g', 1), 0, limit, 'candidate')
    if steps:
        verify_guarded_trajectory(cal, topo, steps, depart=0, ready=0, owner='candidate', start_node='s',
                                  end_node='g', vehicle=MEDIUM, planned_epoch=cal.epoch)
    return dict(kind=kind, native_requested=native, expected_arrival_s=expected,
                actual_arrival_s=sum(s.seconds for s in steps) if steps else None, **planner.telemetry)


@pytest.mark.parametrize('kind', MICROS)
@pytest.mark.parametrize('native', [False, True])
def test_g3_exact_time_expanded_oracle(kind, native):
    if native and library() is None:
        pytest.skip('adaptive traffic native library unavailable; Python gates still run')
    row = compare(kind, native)
    assert row['actual_arrival_s'] == row['expected_arrival_s'], row
    if native:
        assert row['native_calls'] == 1
        if kind == 'native_detour':
            assert row.get('native_selected') == 1


def test_verifier_rejects_unsafe_hold_forged_leases_and_stale_epoch():
    topo, cal = micro('forbidden_wait')
    arc = topo.arcs[0]
    unsafe = (Step(arc.resource, MEDIUM.travel_s(arc)), Step('node:x', 4),
              Step('lane:xy', MEDIUM.travel_s(topo.arcs[1])), Step('node:y', 1))
    params = dict(ready=0, depart=0, owner='job', start_node='s', vehicle=MEDIUM, planned_epoch=cal.epoch)
    with pytest.raises(TrajectoryRejected, match='illegal hold'):
        verify_guarded_trajectory(cal, topo, unsafe, **params)
    good = unsafe[:1] + (Step('node:x', 1),)
    bundle = verify_guarded_trajectory(cal, topo, good, **params)
    with pytest.raises(TrajectoryRejected, match='supplied leases'):
        verify_guarded_trajectory(cal, topo, good, claims=((), ()), **params)
    assert not cal.bookings
    cal.commit((tuple(_Claim(c.resource, c.start, c.end, c.owner) for c in bundle[0]), bundle[1]))
    with pytest.raises(StaleTrajectory):
        verify_guarded_trajectory(cal, topo, good, **params)


def test_causal_meso_price_damping_and_immutable_calendar():
    _, cal = micro('spur')
    p = replace(P, bucket_width=2, forecast=8, curvature=4., damping=.25)
    bridge = MesoTrafficBridge(p, p_max=3.)
    original = {key: list(rows) for key, rows in cal.bookings.items()}
    bridge.observe(1, 'group:bay_spur_4', 30)
    bridge.update(cal, 2)
    assert bridge.diagnostics['observed_resources'] == 1
    first = bridge.prices.copy()
    bridge.update(cal, 2)
    assert bridge.prices == first
    assert all(0 <= v <= 3 for v in bridge.prices.values())
    assert bridge.toll(cal, 'lane:xy', 4) > 0
    assert bridge.toll(cal, 'lane:sx', 4) == 0
    bridge.update(cal, 3)
    assert bridge.prices['group:bay_spur_4', 2] >= first['group:bay_spur_4', 2]
    assert cal.bookings == original
    with pytest.raises(ValueError, match='noncausal'):
        bridge.observe(1, 'lane:xy', 1)
    with pytest.raises(ValueError, match='backwards'):
        bridge.update(cal, 1)


@pytest.mark.parametrize('mode', [T2, T3])
def test_guarded_large_fleet_bursts_outage_and_slow_dock(mode):
    def configure(e):
        # Off-road unavailability is drain-only. Register slower docking before
        # granting any motion; an unexpected physical overrun is not simulated.
        e.schedule_fleet_outage(0, 220, range(8))
        for a in e.agents:
            a.vehicle = replace(a.vehicle, dock_s=a.vehicle.dock_s + 12)
        e.inject_fault('bay_outage', target=e.topology.facilities['bogie'][0], duration_s=200)
    row = run_saturated(10021, 100, mode, horizon_s=2400, configure=configure)
    assert row['backlog'] > 0 and row['completed_transports'] > 0
    assert row['event_time_balance_ok'] and row['strict_conservation_ok']
    assert not any(row[k] for k in ('collisions', 'deadlocks', 'headway_violations', 'infeasible_blocks', 'g3_verifier_rejections'))


def test_full_staging_cannot_be_overbooked():
    engine = SaturatedEngine(10021, 100, 120, T2)
    # Claim every spare authored berth with an unavailable parked carrier in
    # the berth accounting view; not a synthetic motion or lock relaxation.
    slots = sum(engine.topology.nodes[h].capacity.slots for h in engine.topology.staging)
    assert slots == len(engine.agents)
    a = engine.agents[0]
    assert engine._traffic_treatment._berths(engine, a, engine.topology.facilities['bogie'][0]) == []


def test_segmented_full_bundle_lease_includes_dock_wait_and_exit():
    topo0, _ = micro('clearance')
    nodes = dict(topo0.nodes)
    nodes['x'] = replace(nodes['x'], kind='dock')
    nodes['y'] = replace(nodes['y'], kind='dock')
    arcs = [*topo0.arcs, Arc('y', 's', 'lane:ys', 1, 1, Capacity(1, 3), 3)]
    topo = Topology(topo0.name, topo0.zones, nodes, tuple(arcs), topo0.facilities, topo0.staging)
    cal = _GuardedCalendar([Closure('lane:xy', 0, 12, 'test')], {}, ReservationTable)
    vehicle = replace(MEDIUM, dock_s=2)
    legs = ((Step('lane:sx', 3), Step('node:x', 2, 'picked')),
            (Step('lane:xy', 3), Step('node:y', 2, 'delivered')),
            (Step('lane:ys', 3), Step('node:s', 0, 'home')))
    steps, depart, _ = segmented_steps(cal, topo, legs, ('s', 'x', 'y'), ready=0, owner='job', vehicle=vehicle)
    assert depart == 0 and Step('node:x', 7, WAIT) in steps
    leases, follow = verify_guarded_trajectory(cal, topo, steps, ready=0, depart=depart, owner='job',
                      vehicle=vehicle, start_node='s', planned_epoch=cal.epoch, transfer_nodes=('x','y','s'))
    assert ('node:x', 3, 12) in [(c.resource, c.start, c.end) for c in leases]
    assert ('lane:xy', 12, 16) in [(c.resource, c.start, c.end) for c in leases]
    assert not cal.bookings and not follow  # Candidate generation and verification commit nothing.
    cal.commit(((_Claim('node:x', 6, 9, 'other_pickup'),), ()))
    with pytest.raises(TrajectoryRejected, match='node:x'):
        verify_guarded_trajectory(cal, topo, steps, ready=0, depart=depart, owner='job', vehicle=vehicle,
                                  start_node='s', planned_epoch=cal.epoch)


@pytest.mark.parametrize('native', [False, True])
def test_routing_shadow_cost_changes_choice_without_relaxing_g3(native):
    if native and library() is None:
        pytest.skip('adaptive traffic native library unavailable')
    topo, _ = micro('native_detour')
    # A hot direct lane remains legal; the unpriced shortest path can use it.
    cal = _GuardedCalendar((), {'lane:sg': (('conflict:hot', 0),)}, ReservationTable)
    # The leg is still free during [0,3); a reservation in the same forecast
    # bucket after that leg generates the toll.
    bridge = MesoTrafficBridge(replace(P, bucket_width=12, curvature=24., damping=1.), p_max=12.)
    cal.commit(((_Claim('conflict:hot', 3, 12, 'already_committed'),), ()))
    bridge.update(cal, 0)
    planner = UnifiedEACPSIPPPlanner(RoadRouter(topo), native=native)
    args = cal, MEDIUM, 's', Step('node:g', 1), 0, 25, 'probe'
    shortest = planner.plan_leg(*args)
    priced = planner.plan_leg(*args, price=lambda key, t: bridge.toll(cal, key, t))
    assert shortest[0].resource == 'lane:sg'
    assert priced[0].resource == 'lane:sx'
    for route in (shortest, priced):
        verify_guarded_trajectory(cal, topo, route, ready=0, depart=0, owner='probe', vehicle=MEDIUM,
                                  start_node='s', planned_epoch=cal.epoch, end_node='g')


def test_default_t0_and_explicit_audit_have_identical_runtime_outcomes():
    from amr_sched.rf_mars.simulator import RunConfig
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
    config = RunConfig(seed=10021, fleet_size=24, horizon_s=5400)
    a = RFMarsEngine('railway03_slp', config=config)
    b = RFMarsEngine('railway03_slp', config=config, traffic_planner_mode=T0, traffic_audit=True)
    a.run(); b.run()
    assert a.event_log == b.event_log and a.tour_departures == b.tour_departures
    x, y = a.research_kpis(), b.research_kpis()
    assert all(x[k] == y[k] for k in x if k != 'event_time_accounting')
    assert all(v == y['event_time_accounting'][k] for k, v in x['event_time_accounting'].items())
    assert a.calendar.bookings == b.calendar.bookings
    assert a.calendar.follow_bookings == b.calendar.follow_bookings



@pytest.mark.parametrize('cap', [Capacity(4, 15), Capacity(5, 12), Capacity(4, 12)])
def test_fifth_universal_heavy_follow_traversal_rejected(cap):
    from amr_sched.algorithms.bmf_fj import non_nested_rf_fleet
    from amr_sched.rf_mars.kitting_dag import Workload
    from amr_sched.rf_mars.simulator import RunConfig
    from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine

    e = RFMarsEngine('railway03_slp', Workload(()), RunConfig(fleet_size=1, horizon_s=60))
    arc = next(a for a in e.topology.arcs if 'main_arterial__001' in a.resource)
    assert arc.capacity == Capacity(4, 12)
    assert e.calendar.follow_meta[arc.resource]['capacity'] == 4
    assert e.calendar.follow_meta[arc.resource]['max_units'] == 12
    vehicle = next(v for v in non_nested_rf_fleet(100) if v.name == 'Universal_Heavy_AGV')
    arc = replace(arc, capacity=cap)
    topo = replace(e.topology, arcs=(arc,))
    cal = _GuardedCalendar((), {}, ReservationTable,
                           {arc.resource: dict(group_id='arterial', headway_s=2, capacity=cap.slots, max_units=cap.units)})
    duration = vehicle.travel_s(arc)
    assert duration > 8 and vehicle.footprint == 3
    steps = (Step(arc.resource, duration), Step(f'node:{arc.target}', 1))
    for at in (0, 2, 4, 6):
        depart, _, bundle = cal.plan(steps, at, str(at), start_node=arc.source, footprint=vehicle.footprint)
        assert depart == at
        verify_guarded_trajectory(cal, topo, steps, ready=at, depart=at, owner=str(at), start_node=arc.source,
                                  vehicle=vehicle, planned_epoch=cal.epoch, claims=bundle)
        cal.commit(bundle)
    assert all(row[5] == 3 for row in cal.follow_bookings[arc.resource])
    depart, _, bundle = cal.plan(steps, 8, 'fifth', start_node=arc.source, footprint=vehicle.footprint)
    assert depart == duration
    with pytest.raises(TrajectoryRejected, match='FOLLOW conflict'):
        verify_guarded_trajectory(cal, topo, steps, ready=8, depart=8, owner='fifth', start_node=arc.source,
                                  vehicle=vehicle, planned_epoch=cal.epoch)
    verify_guarded_trajectory(cal, topo, steps, ready=depart, depart=depart, owner='fifth', start_node=arc.source,
                              vehicle=vehicle, planned_epoch=cal.epoch, claims=bundle)


def test_follow_capacity_measures_simultaneous_occupancy():
    lane = 'lane:xy'
    meta = dict(group_id='arterial', headway_s=0, capacity=2, max_units=6)
    cal = _GuardedCalendar((), {}, ReservationTable, {lane: meta})
    cal.follow_bookings[lane] = [(0, 3, 1, 'first', 0), (3, 8, 1, 'second', 0)]
    assert cal._next_follow_conflict(meta, lane, 1, 2, 7) is None
    from amr_sched.unified_runtime.spatiotemporal_planner import follow_capacity_conflict
    assert follow_capacity_conflict(cal.follow_bookings[lane], 2, 7, 3, 2, 6) is None
    assert follow_capacity_conflict(cal.follow_bookings[lane], 2, 7, 3, 2, 5) == 3


def test_follow_prune_fifo_and_corridor_closure_parity():
    topo, _ = micro('clearance')
    lane = 'lane:xy'
    meta = dict(group_id='arterial', headway_s=2, capacity=2, max_units=6)
    cal = _GuardedCalendar((), {}, ReservationTable, {lane: meta})
    cal.follow_bookings[lane] = [(0, 3, -1, 'opposing', 2)]
    cal.follow_bookings['corridor:arterial'] = [(0, 3, -1, 'opposing')]
    cal.commit(((_Claim('node:x', 1, 4, 'occupied'),), ()))
    cal.prune(3)
    assert cal.bookings['node:x'] and cal.follow_bookings['corridor:arterial']
    assert cal._next_follow_conflict(meta, lane, 1, 3, 6) == 4
    cal.prune(4)
    assert not cal.bookings['node:x'] and not cal.follow_bookings['corridor:arterial']
    assert cal.follow_bookings[lane]
    cal.prune(5)
    assert not cal.follow_bookings[lane]
    cal.follow_bookings[lane] = [(5, 12, 1, 'existing', 2)]
    assert cal._next_follow_conflict(meta, lane, 1, 0, 11) == 7
    assert cal.plan((Step(lane, 11),), 0, 'fifo')[0] == 7
    assert cal.plan((Step(lane, 11),), 0, 'fifo', preserve_legacy_fifo=True)[0] == 14
    cal.follow_bookings.clear()
    cal.closures['corridor:arterial'].append((0, 9))
    steps = (Step(lane, MEDIUM.travel_s(topo.arcs[1])), Step('node:y', 1))
    depart, blocker, bundle = cal.plan(steps, 0, 'new', start_node='x', footprint=MEDIUM.footprint)
    assert (depart, blocker) == (9, 'corridor:arterial')
    verify = dict(owner='new', start_node='x', vehicle=MEDIUM, planned_epoch=cal.epoch)
    with pytest.raises(TrajectoryRejected, match='FOLLOW conflict'):
        verify_guarded_trajectory(cal, topo, steps, ready=0, depart=0, **verify)
    verify_guarded_trajectory(cal, topo, steps, ready=depart, depart=depart, claims=bundle, **verify)


@pytest.mark.parametrize('marker', ['', 'picked', 'delivered'])
def test_verifier_rejects_initial_unmarked_dwell_and_short_service(marker):
    topo, cal = micro('clearance')
    vehicle = replace(MEDIUM, dock_s=30)
    steps = (Step('node:x', 1, marker), Step('lane:xy', vehicle.travel_s(topo.arcs[1])), Step('node:y', 1))
    with pytest.raises(TrajectoryRejected, match='docking duration' if marker else 'unmarked initial dwell'):
        verify_guarded_trajectory(cal, topo, steps, ready=0, depart=0, owner='probe', start_node='x',
                                  vehicle=vehicle, planned_epoch=cal.epoch)


@pytest.mark.parametrize('mode', [T2, T3])
def test_owned_home_opens_at_45_seconds(mode):
    topo, _ = micro('clearance')
    nodes = {**topo.nodes, **{n: replace(topo.nodes[n], kind='dock') for n in ('x', 'y')}}
    arcs = (*topo.arcs, Arc('y', 's', 'lane:ys', 1, 1, Capacity(1, 3)))
    topo = replace(topo, nodes=nodes, arcs=arcs)
    cal = _GuardedCalendar([Closure('lane:sx', 0, 45, 'access')], {}, ReservationTable)
    vehicle = replace(MEDIUM, dock_s=2)
    legs = ((Step('lane:sx', 3), Step('node:x', 2, 'picked')),
            (Step('lane:xy', 3), Step('node:y', 2, 'delivered')),
            (Step('lane:ys', 3), Step('node:s', 0, 'home')))
    starts = ('s', 'x', 'y')
    if mode == T2:
        steps, depart, _ = segmented_steps(cal, topo, legs, starts, ready=0, owner='job', vehicle=vehicle)
    else:
        planner = UnifiedEACPSIPPPlanner(RoadRouter(topo), native=False)
        _, depart, steps = planner.tour_candidates(cal, vehicle, starts, legs, 0, 'job', 100)[0]
    assert depart == 45 and steps[0].resource == 'lane:sx'
    verify_guarded_trajectory(cal, topo, steps, ready=0, depart=depart, owner='job', start_node='s',
                              vehicle=vehicle, planned_epoch=cal.epoch, transfer_nodes=('x', 'y', 's'))


def test_sipp_later_pickup_arrival_unlocks_onward_tour():
    topo, _ = micro('clearance')
    nodes = {**topo.nodes, **{n: replace(topo.nodes[n], kind='dock') for n in ('x', 'y')}}
    topo = replace(topo, nodes=nodes, arcs=(*topo.arcs, Arc('y', 's', 'lane:ys', 1, 1, Capacity(1, 3))))
    cal = _GuardedCalendar([Closure('lane:xy', 0, 50, 'outbound'), Closure('node:x', 8, 12, 'dock')],
                           {}, ReservationTable)
    vehicle = replace(MEDIUM, dock_s=2)
    legs = ((Step('lane:sx', 3), Step('node:x', 2, 'picked')),
            (Step('lane:xy', 3), Step('node:y', 2, 'delivered')),
            (Step('lane:ys', 3), Step('node:s', 0, 'home')))
    starts = ('s', 'x', 'y')
    assert segmented_steps(cal, topo, legs, starts, ready=0, owner='job', vehicle=vehicle) is None
    planner = UnifiedEACPSIPPPlanner(RoadRouter(topo), native=False)
    _, depart, steps = planner.tour_candidates(cal, vehicle, starts, legs, 0, 'job', 90)[0]
    assert (depart, Step('node:x', 30, WAIT) in steps) == (15, True)
    verify_guarded_trajectory(cal, topo, steps, ready=0, depart=depart, owner='job', start_node='s',
                              vehicle=vehicle, planned_epoch=cal.epoch, transfer_nodes=('x', 'y', 's'))


def test_macro_price_uses_a_legal_future_reservation_slot():
    topo, _ = micro('clearance')
    steps = (Step('lane:sx', MEDIUM.travel_s(topo.arcs[0])), Step('node:x', 1))
    cal = _GuardedCalendar([Closure('lane:sx', 0, 450, 'test')], {}, ReservationTable)
    cal.commit(((_Claim('lane:sx', 454, 479, 'future-tour'),), ()))
    bridge = MesoTrafficBridge()
    bridge.update(cal, 0)
    assert bridge.diagnostics['bucket_width_s'] * bridge.diagnostics['forecast_buckets'] == 660
    assert bridge.tour_penalty(cal, steps, 0) == 0
    assert 0 < bridge.legal_slot_penalty(cal, steps, 0, 'probe', 's', MEDIUM.footprint) <= bridge.p_max
