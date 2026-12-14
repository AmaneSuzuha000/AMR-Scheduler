"""R2 P0.4 — atomic corridor evacuation regression tests.

Covers the opt-in side-exit contract added in
``amr_sched/unified_runtime/corridor_evacuation.py``:

* the feature is off by default and leaves the baseline ledger byte-identical;
* a carrier immobilized while occupying a road lane freezes at its pose and the
  in-flight followers trapped in the sealed corridor group are re-planned over
  open side spurs onto a free staging berth, G3-verified before commit;
* the evacuated carrier's unpicked job returns to the pool and is re-dispatched
  from its new home berth, while the frozen carrier keeps custody of its own job;
* an infeasible sweep fails explicitly with a reason code instead of raising or
  driving a carrier into a closed resource.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.traffic import Step
from amr_sched.unified_runtime import corridor_evacuation as ce
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.spatiotemporal_planner import WAIT

CARRIER = 9
TRAPPED = 0
FAULT_S = 690
REFUGE = 'rf-mars-parking-0'


def _preset(flag: bool):
    session = UnifiedSession.from_preset('test-r2p04', 'railway03_slp', preset='M2-Ext',
                                        enable_corridor_evacuation=flag)
    return session._engine


def _digest(engine, *, include_events: bool = True) -> str:
    data = dict(
        events=[tuple(int(x) if isinstance(x, (int, float)) else str(x) for x in row)
                for row in engine.event_log],
        bookings={r: [[int(a), int(b), str(o)] for a, b, o in rows]
                  for r, rows in sorted(engine.calendar.bookings.items())},
        follow={r: [list(x) for x in rows]
                for r, rows in sorted(engine.calendar.follow_bookings.items())},
        agents=[(a.id, a.resource, a.index, a.home,
                 None if a.job is None else a.job.id,
                 None if a.job is None else a.job.picked_s,
                 None if a.job is None else a.job.delivered_s) for a in engine.agents],
        pending=sorted(engine.pending),
        idle=sorted(engine.idle),
    )
    if not include_events:
        data.pop('events')
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _main_arterial_block(engine) -> tuple:
    group = engine.calendar.follow_meta[engine.agents[CARRIER].resource]['group_id']
    return (engine.agents[CARRIER].resource,
            f'corridor:{group}',
            *(lane for lane, meta in engine.calendar.follow_meta.items() if meta['group_id'] == group))


def test_evacuation_off_by_default_and_baseline_record_unchanged():
    engine = RFMarsEngine(config=RunConfig(seed=10021, horizon_s=1800, fleet_size=6))
    assert engine._corridor_evacuation is False
    assert engine._frozen_carrier_steps == {}
    lane = next(resource for resource, _source in engine._arc_endpoints
                if resource.startswith('lane:') and not resource.startswith('lane:rf-mars-parking'))
    engine.agents[0].resource = lane
    record = engine.immobilize_carrier(0, reason='drive_fault', clearance_token='ops-clear-r2')
    assert record['evacuation'] is None
    assert engine._frozen_carrier_steps == {}
    assert engine.clear_carrier_obstruction(0, clearance_token='ops-clear-r2') is True
    assert 0 not in engine._fleet_unavailable


def test_clean_scene_ledger_identical_with_flag_on_and_off():
    off = _preset(False)
    off.run(3000)
    on = _preset(True)
    on.run(3000)
    assert _digest(off) == _digest(on)
    assert (off.collisions, off.headway_violations, off.exclusive_violations) == (0, 0, 0)
    assert off._corridor_evacuation is False and on._corridor_evacuation is True
    assert on._frozen_carrier_steps == {} and on._evacuation_returns == {}


def test_in_flight_follower_evacuated_over_open_side_spur_and_job_resumes():
    engine = _preset(True)
    engine.run(FAULT_S)
    carrier = engine.agents[CARRIER]
    trapped = engine.agents[TRAPPED]
    assert carrier.resource.startswith('lane:main_arterial')
    assert trapped.index >= 0 and trapped.job is not None and trapped.job.picked_s is None
    faulted_pose = (carrier.resource, carrier.index)

    record = engine.immobilize_carrier(CARRIER, reason='drive_fault')
    evacuation = record['evacuation']
    assert evacuation['applied'] is True
    assert evacuation['infeasible'] == ()
    assert evacuation['evacuated'] == ((TRAPPED, REFUGE, 5, 699),)
    assert evacuation['corridors'] == ('corridor_main_arterial',)
    assert carrier.resource in evacuation['lanes']
    # The faulted carrier freezes at its actual occupied pose.
    assert CARRIER in engine._frozen_carrier_steps
    assert CARRIER in engine._fleet_unavailable
    assert engine.active_closures[carrier.resource] > 0
    assert engine.active_closures['corridor:corridor_main_arterial'] > 0

    engine.run(3000)

    planned = [row for row in engine.event_log if row[1] == 'corridor_evacuation_planned']
    returned = [row for row in engine.event_log if row[1] == 'corridor_evacuation_returned']
    assert planned == [(FAULT_S, 'corridor_evacuation_planned', 0, TRAPPED, REFUGE, 699)]
    assert returned == [(756, 'corridor_evacuation_returned', 0, TRAPPED, REFUGE)]

    # The evacuated carrier parked on the refuge berth and later left it again for work.
    assert (engine.agents[TRAPPED].home, engine.agents[TRAPPED].resource) == (REFUGE, f'node:{REFUGE}')
    assert engine._berth_pending.get(TRAPPED) is None
    assert engine._evacuation_returns == {}

    # Frozen carrier: no stale callback motion, custody of its own job preserved.
    assert (carrier.resource, carrier.index) == faulted_pose
    assert carrier.job is not None and carrier.job.id == 1 and carrier.job.picked_s is None
    assert engine.agents[TRAPPED].job is not None and engine.agents[TRAPPED].job.id == 0

    assert engine.headway_violations == 0
    assert engine.exclusive_violations == 0
    assert engine.collisions == 0


def test_repeated_fault_sweep_is_deterministic():
    digests = []
    for _ in range(2):
        engine = _preset(True)
        engine.run(FAULT_S)
        engine.immobilize_carrier(CARRIER, reason='drive_fault')
        engine.run(3000)
        digests.append(_digest(engine))
    assert digests[0] == digests[1]


def test_no_bypass_path_is_reported_explicitly_without_mutation():
    engine = _preset(True)
    engine.run(FAULT_S)
    before = _digest(engine, include_events=False)
    everything = tuple(sorted(engine.topology.resources))
    outcome = ce.plan_corridor_evacuation(engine, CARRIER, everything)
    assert outcome.applied is False
    assert outcome.infeasible == ((TRAPPED, ce.NO_BYPASS_PATH),)
    assert _digest(engine, include_events=False) == before  # rollout only: no lease, step or job mutated
    assert [(row[0], row[1], row[3], row[4]) for row in engine.event_log
            if row[1] == 'corridor_evacuation_infeasible'] == [(FAULT_S, 'corridor_evacuation_infeasible',
                                                                TRAPPED, ce.NO_BYPASS_PATH)]


def test_loaded_carrier_is_never_teleported_by_an_evacuation():
    engine = _preset(True)
    engine.run(FAULT_S)
    job = engine.agents[TRAPPED].job
    job.picked_s = FAULT_S  # cargo on board, not yet delivered
    outcome = ce.plan_corridor_evacuation(engine, CARRIER, _main_arterial_block(engine))
    assert outcome.applied is False
    assert outcome.infeasible == ((TRAPPED, ce.LOADED_CARRIER_UNSUPPORTED),)
    assert engine.agents[TRAPPED].job is job and engine._evacuation_returns == {}


def test_clearing_a_frozen_carrier_releases_the_corridor_but_keeps_it_parked():
    engine = _preset(True)
    engine.run(FAULT_S)
    carrier = engine.agents[CARRIER]
    record = engine.immobilize_carrier(CARRIER, reason='drive_fault')
    assert engine.clear_carrier_obstruction(CARRIER, clearance_token=record['clearance_token']) is True
    assert CARRIER not in engine._carrier_obstructions
    for resource in record['blocked_resources']:
        assert engine.active_closures[resource] == 0
    # Physically broken unit stays unavailable at its pose; recovery is a later contract.
    assert CARRIER in engine._fleet_unavailable
    assert CARRIER in engine._frozen_carrier_steps
    assert (carrier.resource, carrier.index) == (record['resource'], 20)


def test_tail_steps_mark_the_mid_lane_transition_and_home_terminal():
    engine = _preset(False)
    arcs = engine.topology.outgoing['main_arterial__tile_68']
    vehicle = engine.agents[0].vehicle
    tail = ce._tail_steps(engine, vehicle, arcs[:1], 'rf-mars-parking-0', transit_wait=True)
    assert tail[0].resource == 'node:main_arterial__tile_68'
    assert tail[0].milestone == WAIT and tail[0].seconds == 1
    assert tail[1].resource == arcs[0].resource
    assert tail[-1].resource == 'node:rf-mars-parking-0'
    assert tail[-1].milestone == 'home' and tail[-1].seconds == 0
    plain = ce._tail_steps(engine, vehicle, arcs[:1], 'rf-mars-parking-0')
    assert plain[0].resource == arcs[0].resource
    assert isinstance(plain[1], Step)


def test_outcome_record_is_json_safe():
    outcome = ce.EvacuationOutcome(
        carrier_id=9,
        blocked_resources=('corridor:corridor_main_arterial',),
        evacuated=((0, REFUGE, 5, 699),),
        infeasible=((3, ce.BERTH_CAPACITY),),
        lanes=frozenset({'lane:x'}),
        corridors=frozenset({'corridor_main_arterial'}),
        reverse=((0, 2),),
    )
    record = outcome.record()
    assert record['applied'] is True
    assert json.loads(json.dumps(record))['evacuated'] == [[0, REFUGE, 5, 699]]
    assert record['lanes'] == ('lane:x',)
    assert json.loads(json.dumps(record))['reverse'] == [[0, 2]]
    assert ce.EvacuationOutcome(carrier_id=9, blocked_resources=()).applied is False


def _forced_reverse_block(engine) -> tuple:
    """Seal the trapped carrier's own lane plus every forward first hop.

    The only legal motion left is backing out over the lane it just drove.
    """
    trapped = engine.agents[TRAPPED]
    lane = trapped.resource
    origin = engine._arc_endpoints[(lane, engine._lane_source_node(trapped))]
    return (lane, *(arc.resource for arc in engine.topology.outgoing[origin]))


def test_forced_reverse_retreat_backs_out_of_the_sealed_lane():
    engine = _preset(True)
    engine.run(FAULT_S)
    trapped = engine.agents[TRAPPED]
    lane, old_index = trapped.resource, trapped.index
    before = _digest(engine, include_events=False)

    outcome = ce.plan_corridor_evacuation(engine, CARRIER, _forced_reverse_block(engine))
    assert outcome.applied is True
    assert outcome.reverse == ((TRAPPED, 1),)
    assert outcome.record()['reverse'] == ((TRAPPED, 1),)
    assert outcome.evacuated == ((TRAPPED, REFUGE, 5, 699),)
    # Rollout only touched the trapped carrier, never the sealed resources.
    assert _digest(engine, include_events=False) != before
    assert engine.agents[TRAPPED].resource == lane

    reverse = [step for step in trapped.steps if step.evacuation_reverse]
    assert len(reverse) == 1 and reverse[0].resource == lane
    arc = next(arc for arc in engine.topology.arcs
               if arc.resource == lane and arc.target == engine._lane_source_node(trapped))
    nominal = engine.router.arc_time(trapped.vehicle, arc)
    assert reverse[0].seconds == math.ceil(nominal * ce.REVERSE_SPEED_FACTOR)
    assert reverse[0].seconds >= math.ceil(nominal)
    # Mid-lane tails acknowledge the origin node before backing out.
    first = trapped.steps[old_index + 1]
    assert (first.resource, first.milestone, first.seconds) == (f'node:{arc.source}', WAIT, 1)
    assert trapped.steps[old_index + 2] is reverse[0]
    assert engine._evacuation_exempt[TRAPPED] == frozenset({lane})

    engine.run(3000)
    assert (trapped.home, trapped.resource) == (REFUGE, f'node:{REFUGE}')
    assert engine._evacuation_exempt == {}
    assert engine._evacuation_returns == {}
    assert (engine.collisions, engine.headway_violations, engine.exclusive_violations) == (0, 0, 0)


def test_forced_reverse_retreat_is_deterministic():
    digests = []
    for _ in range(2):
        engine = _preset(True)
        engine.run(FAULT_S)
        ce.plan_corridor_evacuation(engine, CARRIER, _forced_reverse_block(engine))
        engine.run(3000)
        digests.append(_digest(engine))
    assert digests[0] == digests[1]


def test_reverse_tail_honours_the_authored_direction_and_slows_the_clock():
    engine = _preset(False)
    engine.run(FAULT_S)
    carrier = engine.agents[CARRIER]
    lane = carrier.resource
    source = engine._lane_source_node(carrier)
    arc = next(arc for arc in engine.topology.arcs if arc.resource == lane and arc.target == source)
    nominal = engine.router.arc_time(carrier.vehicle, arc)
    authored = engine.calendar.follow_directions.get((lane, arc.source, arc.target), 1)
    travelled = engine.calendar.follow_directions.get((lane, arc.target, arc.source), 1)
    # The carrier drove the lane against its authored flow; backing out now uses
    # the authored direction of the reverse arc, which is what the follow claim
    # must declare.
    assert authored == 1 and travelled == -1

    reverse = ce._tail_steps(engine, carrier.vehicle, (arc,), REFUGE, reverse_hops=1)
    assert reverse[0].evacuation_reverse is True
    assert reverse[0].direction == authored
    assert reverse[0].seconds == math.ceil(nominal * ce.REVERSE_SPEED_FACTOR)

    forward = ce._tail_steps(engine, carrier.vehicle, (arc,), REFUGE)
    assert forward[0].evacuation_reverse is False
    assert forward[0].direction == 0
    assert forward[0].seconds == nominal


def test_sealed_hops_ranks_the_rear_car_first():
    engine = _preset(True)
    engine.run(FAULT_S)
    trapped = engine.agents[TRAPPED]
    chain = ce._retreat_chain(engine, trapped)
    assert len(chain) >= 2
    assert ce._sealed_hops(engine, trapped, frozenset()) == 0
    assert ce._sealed_hops(engine, trapped, frozenset({chain[0].resource})) == 1
    assert ce._sealed_hops(engine,
                           trapped,
                           frozenset({chain[0].resource, chain[1].resource})) == 2


def test_refuge_shortage_fails_the_whole_sweep_without_mutation(monkeypatch):
    engine = _preset(True)
    engine.run(FAULT_S)
    # A second in-flight follower makes the cohort larger than the single refuge
    # the patched venue exposes; the sweep must refuse before touching any lease.
    clone = copy.copy(engine.agents[TRAPPED])
    clone.id = 42
    engine.agents = [*engine.agents, clone]
    # Only one unallocated refuge remains: every other berth is either a return
    # home for the fleet or occupied.
    spare = 'rf-mars-parking-20'
    monkeypatch.setattr(ce, '_open_refuge', lambda eng, berth, blocked: berth == spare)
    before = _digest(engine, include_events=False)

    blocked = (*_main_arterial_block(engine), engine.agents[TRAPPED].resource)
    outcome = ce.plan_corridor_evacuation(engine, CARRIER, blocked)
    assert outcome.applied is False
    assert outcome.evacuated == ()
    assert outcome.infeasible == ((TRAPPED, ce.INSUFFICIENT_REFUGES),
                                 (42, ce.INSUFFICIENT_REFUGES))
    assert _digest(engine, include_events=False) == before
    rows = [row for row in engine.event_log if row[1] == ce.EVACUATION_INFEASIBLE]
    assert len(rows) == 1
    assert rows[0][3] == dict(trapped=(TRAPPED, 42), available_refuges=1,
                              reason=ce.INSUFFICIENT_REFUGES)
