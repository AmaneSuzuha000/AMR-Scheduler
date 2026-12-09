"""Check causal v2 levers and retrospective production certificates."""

from collections import deque
from dataclasses import replace
from itertools import combinations, permutations
from json import loads
from pathlib import Path
from statistics import quantiles
from time import perf_counter_ns
from types import SimpleNamespace

import pytest

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig, _matching_size
from amr_sched.algorithms.deta import DETA
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rust_reservation import is_rust_core_available
from amr_sched.unified_runtime.authority import OptimizationAuthority
from amr_sched.unified_runtime.integrated_model import BOGIE_BLOCKS, VEHICLE_TYPES
from amr_sched.unified_runtime.production_ceiling import _pooled_window, compute_production_ceiling_v2
from amr_sched.unified_runtime.session import UnifiedSession
from experiments.v2140_sota_frontier.run_wp2_dev_v2140 import (
    M1, STRONG, VARIANTS, PriorityAdmission, _ceiling, _inputs, _run, settings,
)


FULL = 'V5_Full_TwoTier'
DEV_SEED = 10021
native = pytest.mark.skipif(not is_rust_core_available(), reason='Production traces use native reservations and CBF')


def _session(arm=FULL, *, workload=None, **kwargs):
    options = settings(arm)
    options.update(kwargs)
    return UnifiedSession.from_preset(
        'v2140-tests', 'railway03_slp', preset='M2-Ext', workload=(workload if workload is not None else
            make_workload(DEV_SEED, waves=3, wagons_per_wave=1, wave_period_s=20000)),
        config=RunConfig(seed=DEV_SEED, fleet_size=19, horizon_s=60000), tick_s=1000,
        repair_class_mix='standard', station_priority_mode='spt', **options,
    )


def _trace(engine):
    return (engine.event_log, engine.process_intervals, dict(engine.calendar.bookings), dict(engine.calendar.follow_bookings),
            tuple((j.id, j.agent, j.picked_s, j.delivered_s) for j in engine.jobs), engine.commitment_guard.snapshot())


def _legs(engine, wid=0):
    wagon = engine.wagons[wid]
    for component in ('bogie', 'wheelset', 'coupler', 'brake_valve'):
        a = engine._wagon_facility('bogie' if component == 'wheelset' else 'disassembly', wagon)
        b = engine._wagon_facility(component, wagon)
        engine._create_job(component, a, b, 'nested_outbound' if component == 'wheelset' else 'outbound', wagon)
    return engine.jobs[-4:]


def _costs(engine, jobs, agents):
    cache = {}
    return {(a.id, j.id): score for a in agents for j in jobs if (score := engine._cost(a, j, cache)) is not None}


def test_default_off_switch_and_config():
    defaults = CoReSchedJointConfig()
    assert not any(getattr(defaults, flag) for flag in VARIANTS[FULL])
    a = _session(STRONG)
    b = _session(STRONG, enable_core_sched_joint=False, core_sched_config=settings(FULL)['core_sched_config'])
    for at in (0, 1900, 5200, 12000):
        assert a.step_to(at) == b.step_to(at)
        assert _trace(a._engine) == _trace(b._engine)
    assert a._engine._core_sched_joint is b._engine._core_sched_joint is None


@native
@pytest.mark.parametrize('arm,legacy_arm', [(STRONG, STRONG), (M1, 'S1_M1_Governor')])
def test_cdf14de_frozen_dev_trace_parity(arm, legacy_arm):
    artifact = Path(__file__).resolve().parents[1] / 'experiments/v2130_core_sched_ie/wp2_dev_ablation.json'
    previous = next(r for r in loads(artifact.read_bytes())['runs']
                    if (r['regime'], r['fleet'], r['seed'], r['arm']) == ('R1', 24, DEV_SEED, legacy_arm))
    current = _run(('R1', 24, DEV_SEED, arm))
    for key in ('completed_wagons', 'within_3h_from_arrival_rate', 'reservation_wait_share',
                'restricted_turnaround_from_arrival_s', 'safety', 'cbf_evaluations', 'strict_conservation_ok'):
        assert current[key] == previous[key], key
    # v2 classifies the entire cohort retrospectively, unlike the v2130 rework label.
    assert [{k: v for k, v in row.items() if k != 'rework'} for row in current['wagon_outcomes']] == [
        {k: v for k, v in row.items() if k != 'rework'} for row in previous['wagon_outcomes']]
    assert current['joint_audit'] == dict(at_shift=previous['joint_at_shift'], after_followup=previous['joint_after_followup'])


def test_full_v2_causal_decisions_with_adversarial_unobservable_tape():
    a, b = (_session()._engine for _ in range(2))
    for engine in (a, b):
        engine.now = 1600
        _legs(engine)
    for wid, arrival in tuple(b._exogenous_arrivals.items()):
        if arrival > b.now:
            b._exogenous_arrivals[wid] += 50000
            b.wagons[wid].spec = replace(b.wagons[wid].spec, release_s=arrival + 50000, assembly_s=42_000)
    assert b._rework and not b._rework_revealed
    for key in b._rework:
        b._rework[key] = not b._rework[key]

    def decisions(engine):
        c = engine._core_sched_joint
        c.observe_load(engine)
        c.govern(engine)
        queue = deque([engine.wagons[0]])
        jobs = engine.jobs
        agents = engine._dispatchable_idle()
        costs = _costs(engine, jobs, agents)
        ranks = c.transport_priorities(engine, jobs, agents, costs)
        blocked = c.scarcity_blocks(engine, jobs, agents, costs)
        admitted = {aid_jid: c.allows_home_dispatch(engine, engine.agents[aid_jid[0]], depart=engine.now + 100,
                                                      job=engine.pending[aid_jid[1]]) for aid_jid in costs}
        return (c.station_priority(engine, queue, 'bogie_disassemble'), c.remaining_lower_bound(engine, queue[0]),
                ranks, blocked, admitted, engine._joint_guidance, c.audit())

    assert decisions(a) == decisions(b)
    a._dispatch()
    b._dispatch()
    assert _trace(a) == _trace(b)


@native
def test_future_tape_mutation_preserves_live_prefix():
    a, b = (_session() for _ in range(2))
    assert a.step_to(1800) == b.step_to(1800)
    changed = b._engine
    for wid, arrival in tuple(changed._exogenous_arrivals.items()):
        if arrival > changed.now:
            changed._exogenous_arrivals[wid] += 10000
            changed.wagons[wid].spec = replace(changed.wagons[wid].spec, release_s=arrival + 10000)
    hidden = {key for key in changed._rework.keys() - changed._rework_revealed if key[1] == 'wheelset'}
    assert hidden
    for key in hidden:
        changed._rework[key] = not changed._rework[key]
    assert a.step_to(2200) == b.step_to(2200)
    assert hidden.isdisjoint(changed._rework_revealed)
    assert _trace(a._engine) == _trace(changed)


def test_station_tiers_tightest_first_then_aging_and_missed_spt():
    workload = make_workload(DEV_SEED, waves=1, wagons_per_wave=3, release_jitter_s=0)
    engine = _session(workload=workload, wagon_class_overrides={0: 'LIGHT', 1: 'HEAVY', 2: 'LIGHT'})._engine
    c = engine._core_sched_joint
    engine.now = 500
    queue = deque(engine.wagons.values())
    assert c.station_priority(engine, queue, 'bogie_core') == 1
    engine.now = 3500
    assert c.station_priority(engine, queue, 'bogie_core') != 1  # an already missed HEAVY cannot displace a feasible LIGHT
    engine.now = 5700
    engine._joint_station_entered.update({(0, 'bogie_core'): 5000, (1, 'bogie_core'): 100, (2, 'bogie_core'): 5000})
    assert c.station_priority(engine, queue, 'bogie_core') == 1
    engine.now = 11000
    engine._joint_station_entered.update({(i, 'bogie_core'): 10000 for i in range(3)})
    assert c.station_priority(engine, queue, 'bogie_core') in (0, 2)


def test_branch_paths_tiers_and_matching_order_without_cost_distortion():
    engine = _session()._engine
    engine.now = 1800
    bogie, wheelset, coupler, brake = jobs = _legs(engine)
    agents = engine._dispatchable_idle()
    costs = _costs(engine, jobs, agents)
    c = engine._core_sched_joint
    snapshot = costs.copy()
    ranks = c.transport_priorities(engine, jobs, agents, costs)
    ordered = sorted(jobs, key=lambda job: ranks[job.id])
    assert [job.id for job in ordered[:2]] == [bogie.id, wheelset.id]
    assert all(ranks[j.id][0] == 1 for j in jobs)
    assert costs == snapshot
    wagon = engine.wagons[0]
    paths = c._remaining(engine, wagon)[1]
    assembly = c._work(engine, wagon, 'assembly')
    assert c.branch_remaining_lb(engine, wagon, coupler) == paths['coupler'] + assembly
    assert c.branch_remaining_lb(engine, wagon, wheelset) == (paths['wheelset'] + c._work(engine, wagon, 'bogie_reassemble')
                                                            + c._trip(engine, 'bogie', 'bogie', 'assembly') + assembly)
    for policy in (PriorityAdmission(), DETA()):
        assert policy.propose(engine.now, jobs[::-1], agents, costs, job_priority=ranks)[0].job_id == bogie.id
    engine.now += 5000
    brake.released_s = engine.now - c.config.max_bypass_age_s
    ranks = c.transport_priorities(engine, jobs, agents, costs)
    assert [ranks[j.id][0] for j in jobs] == [2, 2, 1, 0]
    assert ranks[wheelset.id] < ranks[bogie.id]


def test_exact_residual_scarcity_with_overlapping_payload_capabilities():
    engine = _session()._engine
    engine.now = 1000
    c = engine._core_sched_joint
    bogie, wheelset, coupler, _ = _legs(engine)
    names = ('Universal_Heavy_AGV', 'Flex_Medium_AGV', 'Frame_AGV', 'Wheelset_AGV', 'Light_Flat_AGV')
    universal, flex, frame, dedicated, light = fleet = [SimpleNamespace(id=i, vehicle=VEHICLE_TYPES[name])
                                                         for i, name in enumerate(names)]
    jobs = [bogie, wheelset, coupler]

    def costs(agents):
        return {(a.id, j.id): 16 for a in agents for j in jobs if a.vehicle.permits(j.component, PAYLOAD_UNITS[j.component])}

    assert _matching_size({bogie.id: [universal.id], wheelset.id: [universal.id]}) == 1
    # Requires an augmenting path that moves bogie from universal to frame.
    assert _matching_size({bogie.id: [universal.id, frame.id], wheelset.id: [universal.id]}) == 2
    agents = [universal, flex, light]
    base = costs(agents)
    assert c.scarcity_blocks(engine, jobs, agents, base) == {(flex.id, coupler.id)}
    assert base == costs(agents)
    assert c.audit()['scarcity_guards'] == 1
    assert not c.scarcity_blocks(engine, jobs, fleet, costs(fleet))
    # No protection from unreleased critical jobs.
    wheelset.released_s = engine.now + 1
    assert not c.scarcity_blocks(engine, jobs, agents, base)
    wheelset.released_s = engine.now
    coupler.released_s = engine.now - c.config.max_bypass_age_s
    assert not c.scarcity_blocks(engine, jobs, agents, base)
    coupler.released_s = engine.now
    slack = c._branch_slack(engine, coupler)[0]
    c.config = replace(c.config, noncritical_slack_threshold_s=slack)
    assert not c.scarcity_blocks(engine, jobs, agents, base)


def test_two_tier_trunk_keeps_m1_and_strict_authority():
    with pytest.raises(PermissionError, match='A0_FIXED_STRICT'):
        _session(authority_level=OptimizationAuthority.A1_FIXED_TRAFFIC_ORG)
    engine = _session()._engine
    assert engine.authority_level == OptimizationAuthority.A0_FIXED_STRICT
    engine.now = 1700
    c = engine._core_sched_joint
    bogie, wheelset, coupler, _ = _legs(engine)
    agent = engine.agents[-1]
    assert c.allows_home_dispatch(engine, agent, job=coupler, depart=engine.now + 30)
    assert not c.allows_home_dispatch(engine, agent, job=coupler, depart=engine.now + 31)
    assert c.allows_home_dispatch(engine, agent, job=bogie, depart=engine.now + 120)
    assert not c.allows_home_dispatch(engine, agent, job=bogie, depart=engine.now + 121)
    engine.idle.difference_update(range(c.config.noncritical_trunk_busy_cap))
    assert not c.allows_home_dispatch(engine, agent, job=coupler)
    engine.pending.pop(bogie.id)
    engine.pending.pop(wheelset.id)
    assert c.allows_home_dispatch(engine, agent, job=coupler)
    coupler.released_s = engine.now - c.config.max_bypass_age_s
    assert c.allows_home_dispatch(engine, agent, job=coupler, depart=engine.now + 120)
    assert not c.allows_home_dispatch(engine, agent, job=coupler, depart=engine.now + 121)
    assert c.audit()['noncritical_trunk_deferrals'] == 2


def test_pooled_energetic_certificate_against_exact_tiny_schedules():
    # Two mandatory operations of duration 2 per wagon, on alternative identical slots.
    # The single-slot exact oracle enumerates job subsets and nonpreemptive operation orders.
    rows = [((0, 4, 2), (2, 6, 2)), ((0, 4, 2), (2, 6, 2)), ((1, 6, 2), (3, 8, 2))]

    def feasible(subset):
        ops = tuple((i, j) for i in subset for j in range(2))
        for order in permutations(ops):
            if any(order.index((i, 0)) > order.index((i, 1)) for i in subset):
                continue
            finish = 0
            for i, j in order:
                release, deadline, work = rows[i][j]
                finish = max(finish, release) + work
                if finish > deadline:
                    break
            else:
                return True
        return False

    exact = max(k for k in range(4) if any(feasible(subset) for subset in combinations(range(3), k)))
    assert exact == _pooled_window(rows, 1)[2] == 2
    assert _pooled_window(rows, 2)[2] == 3
    assert _pooled_window([], 2) == (0., 0., 0)


@pytest.mark.parametrize('regime,fleet', [('R1_Mix', 19), ('R5_Cal', 20)])
def test_realized_heavy_rework_can_cross_the_mathematical_deadline(regime, fleet):
    # The frozen development recipes do not cross 3h in isolation. Keep their
    # regime settings and exercise this boundary with a longer teardown recipe.
    settings_, workload = _inputs(regime, DEV_SEED)
    wid = workload.wagons[0].id
    bound = _ceiling(regime, fleet, DEV_SEED)
    assert bound.scope == 'retrospective_realized_rework_clairvoyant_ub'
    spec = workload.wagons[0]

    def ceiling(extra_work, flags):
        return compute_production_ceiling_v2(
            'railway03_slp', Workload((replace(spec, disassembly_s=spec.disassembly_s + extra_work),)),
            fleet_size=fleet, shift_hours=settings_.shift_hours, bay_capacities_override=settings_.bays,
            seed=DEV_SEED, repair_class_mix=settings_.class_mix, wagon_class_overrides={wid: 'HEAVY'},
            realized_rework={wid: flags},
        )

    nominal = ceiling(0, set())
    extra = (10800 - nominal.critical_path_min_duration_s[wid] - 100) / 1.28
    light_deadline = ceiling(extra, set())
    realized = ceiling(extra, {'wheelset', 'bogie'})
    assert light_deadline.max_within_3h_from_arrival_ub == 1
    assert realized.max_completed_wagons_ub == 1
    assert realized.max_within_3h_from_arrival_ub == realized.individually_feasible_3h_count == 0
    assert realized.provably_unreachable_3h_wagons == (wid,)
    assert realized.mandatory_operation_work_s[wid]['wheelset'] - light_deadline.mandatory_operation_work_s[wid]['wheelset'] == pytest.approx(300)
    assert sum(realized.mandatory_operation_work_s[wid][op] - light_deadline.mandatory_operation_work_s[wid][op]
               for op in BOGIE_BLOCKS) == pytest.approx(300)


@native
@pytest.mark.parametrize('regime,fleet', [('R1', 14), ('R1_Mix', 19), ('R3_Cal', 20), ('R5_Cal', 20)])
def test_ceiling_bounds_live_full_v2_traces(regime, fleet):
    row = _run((regime, fleet, DEV_SEED, FULL))
    assert not row['ceiling_v2_inversion']
    assert row['completed_wagons'] <= row['ceiling_v2']['max_completed_wagons_ub']
    assert row['within_3h_from_arrival_count'] <= row['ceiling_v2']['max_within_3h_from_arrival_ub']
    assert row['cbf_evaluations'] > 0 and not any(row['safety'].values())
    assert row['strict_conservation_ok'] and row['event_time_balance_ok']


def test_enabled_dispatch_control_overhead_p95_below_2ms():
    workload = make_workload(DEV_SEED, waves=1, wagons_per_wave=6, release_jitter_s=0)
    engine = _session(workload=workload)._engine
    engine.now = 800
    for wid in engine.wagons:
        _legs(engine, wid)
    c = engine._core_sched_joint
    jobs, agents = engine.jobs, engine._dispatchable_idle()
    costs = _costs(engine, jobs, agents)
    pairs = [(engine.agents[aid], engine.pending[jid]) for aid, jid in costs]

    def dispatch_control():
        c.observe_load(engine)
        c.govern(engine)
        c.transport_priorities(engine, jobs, agents, costs)
        c.scarcity_blocks(engine, jobs, agents, costs)
        for agent, job in pairs:
            c.allows_home_dispatch(engine, agent, job=job, depart=engine.now + 60)

    dispatch_control()  # Warm the immutable loaded-leg minima.
    elapsed = []
    for _ in range(150):
        start = perf_counter_ns()
        dispatch_control()
        elapsed.append((perf_counter_ns() - start) / 1e6)
    p95 = quantiles(elapsed, n=100)[94]
    print(f'Enabled dispatch controller p95: {p95:.3f} ms')
    assert p95 < 2.0
