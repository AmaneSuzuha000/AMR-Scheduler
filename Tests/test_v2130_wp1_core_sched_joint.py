"""Verify CoRe-Sched causality, transactional safety and physical production cuts."""

from dataclasses import replace
from time import perf_counter

import pytest

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rust_reservation import is_rust_core_available
from amr_sched.unified_runtime.authority import OptimizationAuthority
from amr_sched.unified_runtime.cvcr_bridge import (
    UnifiedJointProposal, _fork, export_native_snapshot, validate_and_commit_joint_proposal,
)
from amr_sched.unified_runtime.production_ceiling import _deadline_window, compute_production_ceiling
from amr_sched.unified_runtime.session import UnifiedSession
from experiments.v2130_core_sched_ie.run_wp2_dev_ablation import CONFIG, STAGED, _inputs, _run
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import A0, scenario


def _session(*, fleet=20, features=None, workload=None, **options):
    return UnifiedSession.from_preset(
        'wp1-test', 'railway03_slp', preset='M2-Ext', workload=(
            make_workload(10021, waves=2, wagons_per_wave=1, wave_period_s=20000) if workload is None else workload),
        config=RunConfig(seed=10021, fleet_size=fleet, horizon_s=32000), tick_s=1000,
        physical_feedback=True, authority_level=A0, fixed_layout_contract=True, repair_class_mix='standard',
        **({'enable_core_sched_joint': features, 'core_sched_config': CONFIG} if features is not None else {}),
        **options,
    )


def _proposal(engine, **updates):
    return replace(UnifiedJointProposal(engine.calendar.epoch, engine.now), **updates)


def _writer_evidence(engine):
    return (engine._joint_guidance, tuple(engine.event_log), tuple(engine.process_intervals),
            tuple((j.id, j.agent, j.picked_s, j.delivered_s) for j in engine.jobs),
            engine.calendar.epoch, dict(engine.calendar.bookings), dict(engine.calendar.follow_bookings),
            {w.spec.id: w.completed_s for w in engine.wagons.values()}, engine.commitment_guard.snapshot())


@pytest.mark.parametrize(('layout', 'n_agvs', 'slots'), [('railway02', 4, 0), ('railway03_slp', 25, 24)])
def test_joint_session_rejects_fleets_above_authored_capacity(layout, n_agvs, slots):
    with pytest.raises(ValueError, match=fr'exceeds {slots} usable authored slots'):
        UnifiedSession('joint-capacity', layout, workload=Workload(()), config=RunConfig(fleet_size=n_agvs),
                       enable_core_sched_joint=True)


def test_joint_session_rejects_a1_authority():
    with pytest.raises(PermissionError, match='CoRe-Sched joint optimization requires A0_FIXED_STRICT'):
        UnifiedSession('joint-a1', 'railway03_slp', workload=Workload(()), config=RunConfig(fleet_size=19),
                       enable_core_sched_joint=True, authority_level=OptimizationAuthority.A1_FIXED_TRAFFIC_ORG)


def test_joint_session_defaults_to_strict_a0():
    session = UnifiedSession('joint-a0', 'railway03_slp', workload=Workload(()), config=RunConfig(fleet_size=19),
                             enable_core_sched_joint=True)
    engine = session._engine
    assert engine.authority_level == OptimizationAuthority.A0_FIXED_STRICT
    assert engine._parking_audit['overflow_berths'] == engine._parking_audit['overflow_vehicles'] == 0


def test_default_off_session_trace_is_bit_exact():
    """An explicit off switch and an omitted switch produce identical committed traces."""
    baseline, explicit = _session(), _session(features=False)
    for time in (0, 2100, 5200, 12000):
        base_frame, off_frame = baseline.step_to(time), explicit.step_to(time)
        assert base_frame == off_frame
        assert _writer_evidence(baseline._engine) == _writer_evidence(explicit._engine)
        assert explicit._engine._core_sched_joint is None


def test_future_arrivals_and_unrevealed_rework_have_identical_decisions():
    """Perturb the unobservable tape while preserving all decisions at the current frontier."""
    live, changed = _session(features=True), _session(features=True)
    for session in (live, changed):
        session.step_to(1900)
    a, b = live._engine, changed._engine
    future = next(wid for wid, at in b._exogenous_arrivals.items() if at > b.now)
    b._exogenous_arrivals[future] += 10000
    b.wagons[future].spec = replace(b.wagons[future].spec, release_s=b._exogenous_arrivals[future])
    hidden = b._rework.keys() - b._rework_revealed
    assert hidden
    for key in hidden:
        b._rework[key] = not b._rework[key]
    assert export_native_snapshot(a).compute_digest() == export_native_snapshot(b).compute_digest()
    for engine in (a, b):
        engine._core_sched_joint._last_replan = -float('inf')
        engine._core_sched_joint.observe_load(engine)
        engine._core_sched_joint.govern(engine)
        engine._core_sched_joint.replan(engine)
    assert a._joint_guidance == b._joint_guidance
    assert a._core_sched_joint.remaining_lower_bound(a, a.wagons[0]) == b._core_sched_joint.remaining_lower_bound(b, b.wagons[0])
    assert {k: v for k, v in a._core_sched_joint.audit().items() if k != 'max_search_ms'} == {
        k: v for k, v in b._core_sched_joint.audit().items() if k != 'max_search_ms'}


def test_governor_hysteresis_dwell_home_and_immediate_scarce_recall():
    """Park only existing home occupants and override dwell when coverage is at risk."""
    session = _session(features=True, fleet=24, workload=Workload(()))
    engine = session._engine
    control = engine._core_sched_joint
    occupancy = {key: set(values) for key, values in engine.occupants.items()}
    homes = tuple((a.home, a.resource) for a in engine.agents)
    control.govern(engine)
    parked = engine._joint_guidance.paused_carriers
    assert len(parked) == 4
    assert all(engine.agents[i].resource == f'node:{engine.agents[i].home}' for i in parked)
    assert engine._parking_audit['overflow_berths'] == engine._parking_audit['overflow_vehicles'] == 0
    assert occupancy == {key: set(values) for key, values in engine.occupants.items()}
    assert homes == tuple((a.home, a.resource) for a in engine.agents)

    control.config = replace(control.config, single_trunk_fleet_knee=24)
    control.govern(engine)
    assert engine._joint_guidance.paused_carriers == parked
    engine.now = control.config.min_dwell_s
    control.govern(engine)
    assert engine._joint_guidance.paused_carriers == frozenset()

    control.config = replace(control.config, single_trunk_fleet_knee=20, congestion_confirm_s=1)
    engine.now = 2 * control.config.min_dwell_s
    control.govern(engine)
    aid = next(i for i in engine._joint_guidance.paused_carriers if engine.agents[i].vehicle.permits('brake_valve', 1))
    engine._fleet_unavailable.update(a.id for a in engine.agents if a.id != aid and a.vehicle.permits('brake_valve', 1))
    dock, = engine.topology.facilities['disassembly']
    engine._create_job('brake_valve', dock, dock, 'urgent')
    control.govern(engine)
    assert aid not in engine._joint_guidance.paused_carriers
    assert control.audit()['demand_recalls'] == 1

    engine._fleet_unavailable.clear()
    engine.idle.difference_update(range(6))
    control.account(0, 600, waiting=4, busy=6)
    control.observe_load(engine)
    engine.now += 1
    control.observe_load(engine)
    assert control.congested
    control.wait_share = (control.config.park_wait_threshold + control.config.recall_wait_threshold) / 2
    control.observe_load(engine)
    assert control.congested
    control.wait_share = control.config.recall_wait_threshold
    control.observe_load(engine)
    assert not control.congested


def test_pause_transaction_validates_all_classes_at_once():
    """Reject a collective hold that removes the last active brake-valve carrier."""
    engine = _session(features=True, workload=Workload(()))._engine
    dock, = engine.topology.facilities['disassembly']
    engine._create_job('brake_valve', dock, dock, 'urgent')
    engine._create_job('bogie', dock, dock, 'urgent')
    ids = frozenset(a.id for a in engine.agents if a.vehicle.permits('brake_valve', 1))
    for aid in ids:
        assert validate_and_commit_joint_proposal(engine, _proposal(engine, paused_carriers=frozenset({aid}))).accepted
    old = engine._joint_guidance
    assert validate_and_commit_joint_proposal(engine, _proposal(engine, paused_carriers=ids)).reason == 'unsafe_carrier_pause'
    assert engine._joint_guidance is old


def test_joint_commit_accepts_and_rejects_without_partial_writes():
    """Validate frontiers, deadlines, stations, both hard tiers and physical parking."""
    engine = _session(features=True)._engine
    wid = 0
    engine.now = engine._exogenous_arrivals[wid]
    assembly = (wid, 'assembly')
    station, = engine.topology.facilities['assembly']
    valid = _proposal(engine, preferred_stations=((assembly, station),), station_sequence=(assembly,),
                      paused_carriers=frozenset({0}))
    assert validate_and_commit_joint_proposal(engine, valid).accepted
    old = _writer_evidence(engine)
    for proposal, deadline, reason in (
        (replace(valid, snapshot_epoch=-1), None, 'stale_epoch'),
        (replace(valid, snapshot_tick=engine.now - 1), None, 'stale_tick'),
        (valid, perf_counter() - 1, 'deadline_exceeded'),
        (replace(valid, preferred_stations=((assembly, 'fake-bay'),)), None, 'invalid_station'),
        (replace(valid, paused_carriers=frozenset({len(engine.agents)})), None, 'unsafe_carrier_pause'),
    ):
        receipt = validate_and_commit_joint_proposal(engine, proposal, deadline_s=deadline)
        assert not receipt.accepted and receipt.reason == reason
        assert _writer_evidence(engine) == old
    dock, = engine.topology.facilities['disassembly']
    engine._create_job('bogie', dock, dock, 'urgent')
    job = engine.jobs[-1]
    for attr in ('loading_started_s', 'delivered_s'):
        setattr(job, attr, engine.now)
        old = _writer_evidence(engine)
        assert validate_and_commit_joint_proposal(engine, replace(valid, carrier_priority=(job.id,))).reason == 'hard_tier_violation'
        assert _writer_evidence(engine) == old
        setattr(job, attr, None)
    engine._op_start_s[assembly] = engine.now
    assert validate_and_commit_joint_proposal(engine, valid).reason == 'hard_tier_violation'
    del engine._op_start_s[assembly]
    engine.process_intervals.append((wid, 'assembly', station, 0, engine.now))
    assert validate_and_commit_joint_proposal(engine, valid).reason == 'hard_tier_violation'
    assert engine._joint_guidance is old[0]


def test_joint_forecast_clones_guidance_and_state():
    """Forked decisions and controller telemetry leave the live writer untouched."""
    session = _session(features=True, fleet=24)
    session.step_to(2200)
    engine = session._engine
    before = _writer_evidence(engine)
    clone, shadow = _fork(engine, None)
    assert shadow._engine is clone
    assert clone._core_sched_joint is not engine._core_sched_joint
    assert clone._core_sched_joint.audit() == engine._core_sched_joint.audit()
    assert clone._joint_guidance == engine._joint_guidance
    assert validate_and_commit_joint_proposal(clone, _proposal(clone, paused_carriers=frozenset())).accepted
    assert _writer_evidence(engine) == before


@pytest.mark.skipif(not is_rust_core_available(), reason='Production acceptance uses native reservations and planar CBF')
@pytest.mark.parametrize('regime,fleet', [('R1', 24), ('R1_Mix', 19), ('R3_Cal', 20), ('R5_Cal', 20)])
def test_production_ceiling_dominates_real_completions(regime, fleet):
    """Check shift and arrival-window ceilings for the actual staged production cohort."""
    seed = 10021
    spec, (settings, workload) = scenario('railway03_slp'), _inputs(regime, seed)
    bound = compute_production_ceiling(spec, workload, shift_hours=settings.shift_hours,
                                      bay_capacities_override=settings.bays, fleet_size=fleet,
                                      repair_class_mix=settings.class_mix, seed=seed)
    row = _run((regime, fleet, seed, STAGED[2], CONFIG, True))
    assert bound.exogenous_arrivals == {w['wagon_id']: w['arrival_s'] for w in row['wagon_outcomes']}
    assert row['completed_wagons'] <= bound.max_completed_wagons_ub
    assert row['within_3h_from_arrival_count'] <= bound.max_within_3h_from_arrival_ub
    assert bound.trunk_minimum_work_s
    for wagon in row['wagon_outcomes']:
        if wagon['completed_s'] is not None:
            assert bound.single_wagon_min_turnaround_s[wagon['wagon_id']] <= wagon['completed_s'] - wagon['arrival_s']
    assert not any(row['safety'].values())


def test_overlapping_deadlines_imply_a_strict_cohort_cut():
    """Two of four equal jobs fit one shared bay in their identical deadline windows."""
    assert _deadline_window([(5, 15, 4)] * 4, 1) == (5., 15., 2)
