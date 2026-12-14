"""R2 differential replay, versioned M4 and causal four-subline regressions."""
from __future__ import annotations

from collections import deque
from dataclasses import replace
from graphlib import CycleError, TopologicalSorter
from math import fsum
from random import Random
from statistics import median
from time import perf_counter
from types import SimpleNamespace

import pytest

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.algorithms.incremental_shop_eval import (
    IncrementalShopEvaluator,
    ShopInstance,
    ShopOperation,
    ShopSlot,
)
from amr_sched.algorithms.online_crc_lns import OnlineCRCLNSCoordinator, RollingItem, StationChoice
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import (
    UnifiedJointProposal,
    execution_frontier_digest,
    export_native_snapshot,
    validate_and_commit_joint_proposal,
)
from amr_sched.unified_runtime.dynamic_recovery import (
    DynamicRecoveryConfig,
    SelectiveDynamicRecoveryController,
)
from amr_sched.unified_runtime.integrated_model import (
    IntegratedScheduleConfig,
    RepairClass,
    RepairProfile,
    expected_machine_work,
    rework,
    rework_seconds,
)
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.subline_tracker import SublineTracker


def shop48():
    """48 wagons with teardown, eight trips, four services and assembly joins."""
    rng = Random(202602)
    ops, queues, travel = [], {}, {}
    for wid in range(48):
        d = f'{wid}:disassembly'
        ops.append(ShopOperation(d, rng.randrange(50, 100), ('disassembly',)))
        queues.setdefault('disassembly', []).append(d)
        returns = []
        for c in BRANCHES:
            out, service, back = f'{wid}:{c}:out', f'{wid}:{c}', f'{wid}:{c}:back'
            carriers = (f'transport:{c}:0', f'transport:{c}:1')
            bays = (f'{c}:0', f'{c}:1')
            ops.extend((ShopOperation(out, rng.randrange(10, 30), carriers, (d,)),
                        ShopOperation(service, rng.randrange(100, 400), bays, (out,)),
                        ShopOperation(back, rng.randrange(10, 30), carriers, (service,))))
            for key, units in ((out, carriers), (service, bays), (back, carriers)):
                queues.setdefault(units[wid % 2], []).append(key)
            returns.append(back)
        a = f'{wid}:assembly'
        ops.append(ShopOperation(a, 80., ('assembly',), tuple(returns), due=3000. + wid * 50,
                                 weight=1. + wid % 3))
        queues.setdefault('assembly', []).append(a)
    # Sort shared transport queues by wagon so every authored branch remains causal.
    for unit, q in queues.items():
        frontier = f'locked:{unit}'
        ops.append(ShopOperation(frontier, 15., (unit,), locked=True))
        q.insert(0, frontier)
    for op in ops:
        if op.key.startswith('locked:'):
            continue
        for unit in op.units:
            queues.setdefault(unit, [])
            for prev in [None, *(p.key for p in ops if unit in p.units)]:
                travel[op.key, unit, prev] = float(rng.randrange(0, 8)) / 4
    return ShopInstance(tuple(ops), deadhead=travel), queues


def independent_oracle(instance, queues):
    """Full DAG construction using graphlib with separately implemented timing."""
    jobs = {op.key: op for op in instance.operations}
    graph, ingress = {}, {}
    for unit, queue in queues.items():
        prev = None
        for key in queue:
            graph[key] = set(jobs[key].predecessors)
            if prev is not None:
                graph[key].add(prev)
            ingress[key] = unit, prev
            prev = key
    try:
        order = tuple(TopologicalSorter(graph).static_order())
    except CycleError:
        return None
    slots = {}
    empty = []
    for key in order:
        unit, prev = ingress[key]
        op = jobs[key]
        travel = instance.deadhead.get((key, unit, prev), 0.)
        start = max(op.release, (slots[prev].end if prev is not None
                                else instance.unit_available.get(unit, 0.)) + travel,
                    max((slots[p].end for p in op.predecessors), default=0.))
        duration = instance.durations.get((key, unit), op.duration)
        slots[key] = ShopSlot(start, start + duration, unit)
        empty.append(travel)
    span = max(s.end for s in slots.values())
    tardy = fsum(op.weight * max(0., slots[op.key].end - op.due)
                 for op in instance.operations if op.due is not None)
    deadhead = fsum(empty)
    a, b, c = instance.weights
    return slots, (span, tardy, deadhead, a * span + b * tardy + c * deadhead)


def test_500_mutation_oracle_and_speed():
    instance, queues = shop48()
    evaluator = IncrementalShopEvaluator(instance, queues)
    rng = Random(21821)
    unlocked = [op for op in instance.operations if not op.locked]
    samples, valid, cycles = [], 0, 0
    for iteration in range(1800):
        op = rng.choice(unlocked)
        unit = rng.choice(op.units)
        peers = [k for k in evaluator.queues[unit] if not evaluator.jobs[k].locked and k != op.key]
        peer = rng.choice(peers) if peers else None
        if iteration % 2 and peer is not None and evaluator.slots[op.key].unit in evaluator.jobs[peer].units:
            edit = evaluator.swap(op.key, peer)
        else:
            edit = evaluator.relocate(op.key, unit, peer)
        trial = evaluator.evaluate(edit)
        full = evaluator.full_recompute_reference(edit)
        oracle = independent_oracle(instance, evaluator.queues | edit)
        assert (trial is None) == (full is None) == (oracle is None)
        if trial is None:
            cycles += 1
            continue
        valid += 1
        schedule, metrics = oracle
        assert evaluator.schedule(trial) == schedule == dict(full.slots)
        assert (trial.makespan, trial.tardiness, trial.deadhead, trial.objective) == metrics
        assert (full.makespan, full.tardiness, full.deadhead, full.objective) == metrics
        assert all(schedule[k] == evaluator.slots[k] for k in evaluator.jobs if evaluator.jobs[k].locked)
        if iteration % 7 == 0:
            evaluator.commit(trial)
        samples.append(trial.dirty_count)
    assert valid >= 500
    assert sum(samples) / valid < len(instance.operations)
    # A late adjacent swap exercises the small descendant replay path repeatedly.
    queue = evaluator.queues['assembly']
    edit = evaluator.swap(queue[-1], queue[-2])
    trial = evaluator.evaluate(edit)
    assert trial.dirty_count < len(instance.operations) / 10
    incremental, full_times = [], []
    for _ in range(7):
        start = perf_counter()
        for _ in range(60):
            evaluator.evaluate(edit)
        incremental.append((perf_counter() - start) / 60)
        start = perf_counter()
        for _ in range(60):
            evaluator.full_recompute_reference(edit)
        full_times.append((perf_counter() - start) / 60)
    assert median(incremental) < median(full_times)
    print({'mutations': 1800, 'valid': valid, 'cycles': cycles, 'max_error': 0.0,
           'nodes': len(instance.operations), 'mean_dirty': sum(samples) / valid,
           'speed_dirty': trial.dirty_count, 'incremental_ms': median(incremental) * 1000,
           'full_ms': median(full_times) * 1000, 'speedup': median(full_times) / median(incremental)})


def test_invalid_locked_cycles_and_transaction_generation():
    ops = (ShopOperation('lock', 5., ('u',), locked=True),
           ShopOperation('a', 3., ('u', 'v')), ShopOperation('b', 4., ('u', 'v'), ('a',)))
    evaluator = IncrementalShopEvaluator(ShopInstance(ops), {'u': ['lock', 'a', 'b'], 'v': []})
    original = evaluator.schedule()
    for move in (lambda: evaluator.relocate('lock', 'v'), lambda: evaluator.swap('lock', 'a'),
                 lambda: evaluator.relocate('a', 'u', 'lock'),
                 lambda: evaluator.evaluate({'u': ['a', 'lock', 'b']}),
                 lambda: evaluator.evaluate({'u': ['lock', 'a', 'a']}),
                 lambda: evaluator.evaluate({'u': ['lock', 'a']}),
                 lambda: evaluator.relocate('a', 'missing')):
        with pytest.raises(ValueError):
            move()
    assert evaluator.evaluate({'u': ['lock', 'b', 'a']}) is None
    assert evaluator.schedule() == original
    trial = evaluator.evaluate(evaluator.relocate('b', 'v'))
    evaluator.commit(trial)
    with pytest.raises(ValueError, match='Stale'):
        evaluator.commit(trial)
    with pytest.raises(ValueError, match='Duplicate'):
        IncrementalShopEvaluator(ShopInstance((ops[0], ops[0])), {'u': ['lock']})
    with pytest.raises(ValueError):
        IncrementalShopEvaluator(ShopInstance(ops), {'u': ['lock', 'a'], 'v': []})


def engine_one(**kwargs):
    workload = Workload((WagonSpec(0, 0, 20, (30, 30, 30, 30), 20),))
    return RFMarsEngine(workload=workload, config=RunConfig(seed=10021, horizon_s=7200, fleet_size=8), **kwargs)


def test_versioned_proposals_retain_guidance_and_preserve_frontier():
    engine = engine_one()
    proposal = UnifiedJointProposal(engine.calendar.epoch, engine.now, ((0, 'coupler'),),
                                    execution_frontier_digest=execution_frontier_digest(engine))
    assert validate_and_commit_joint_proposal(engine, proposal).accepted
    engine.calendar.epoch += 1
    assert validate_and_commit_joint_proposal(engine, proposal).reason == 'stale_epoch'
    assert engine._joint_guidance.station_sequence == ((0, 'coupler'),)
    fresh = replace(proposal, snapshot_epoch=engine.calendar.epoch)
    engine._op_start_s[0, 'disassembly'] = 0.
    before = dict(engine._op_start_s)
    assert validate_and_commit_joint_proposal(engine, fresh).reason == 'frontier_drift'
    assert engine._joint_guidance.station_sequence == ((0, 'coupler'),)
    fresh = replace(fresh, execution_frontier_digest=execution_frontier_digest(engine))
    assert validate_and_commit_joint_proposal(engine, replace(fresh, budget_exhausted=True)).reason == 'budget_exhausted'
    assert validate_and_commit_joint_proposal(engine, replace(fresh, snapshot_tick=-1)).reason == 'stale_tick'
    assert engine._joint_guidance.station_sequence == ((0, 'coupler'),)
    assert dict(engine._joint_proposal_counts) == {'accepted_proposals': 1, 'rejected_stale_epoch': 1,
                                                'rejected_frontier_drift': 1, 'rejected_budget_exhausted': 1,
                                                'rejected_stale_tick': 1}
    assert engine._op_start_s == before
    hard = replace(fresh, station_sequence=((0, 'disassembly'),))
    assert validate_and_commit_joint_proposal(engine, hard).reason == 'hard_tier_violation'
    assert validate_and_commit_joint_proposal(engine, replace(fresh, execution_frontier_digest=None)).accepted
    engine._op_start_s[0, 'coupler'] = 0.
    assert validate_and_commit_joint_proposal(engine, fresh).reason == 'frontier_drift'
    assert engine._joint_guidance.station_sequence == ()
    snapshot = export_native_snapshot(engine)
    assert snapshot.execution_frontier_digest == execution_frontier_digest(engine)
    with pytest.raises(AttributeError):
        snapshot.execution_frontier_digest = 'bad'


def test_online_m4_improvement_reproducibility_and_causal_snapshot():
    items = (RollingItem(1, 'coupler', 10, 100, 20, 120,
                         (StationChoice('A', 20, 600), StationChoice('B', 25, 0))),
             RollingItem(2, 'coupler', 11, 180, 20, 100,
                         (StationChoice('A', 20, 600), StationChoice('B', 25, 0))))
    a, b = OnlineCRCLNSCoordinator(), OnlineCRCLNSCoordinator()
    assert a.replan(0, lambda **kwargs: items, force=True)
    assert b.replan(0, lambda **kwargs: items, force=True)
    assert a.station_order == b.station_order
    assert a.preferred_station_map == b.preferred_station_map
    assert a.objective_delta < 0 and 0 <= a.dirty_ratio < 1
    engine = engine_one(enable_core_sched_joint=True, core_sched_config=CoReSchedJointConfig(enable_online_m4=True),
                        integrated_config=IntegratedScheduleConfig(repair_class_mix='balanced'), causal_rework=True)
    first = export_native_snapshot(engine)
    engine._rework = {k: not v for k, v in engine._rework.items()}
    second = export_native_snapshot(engine)
    assert first.compute_digest() == second.compute_digest()
    assert first.execution_frontier_digest == second.execution_frontier_digest
    controller = engine._core_sched_joint
    engine._release_hold_queue = [engine.wagons[0]]
    controller.replan(engine)
    assert controller.audit()['replans'] == 1


@pytest.mark.parametrize('component', BRANCHES)
def test_four_subline_causal_inspection_and_independent_surge(component):
    cfg = IntegratedScheduleConfig(enable_all_subline_rework=True,
                                   rework_probability_override=dict.fromkeys(BRANCHES, 1.))
    recovery = DynamicRecoveryConfig(rework_wip_threshold=1, rework_surge_components=BRANCHES)
    engine = engine_one(integrated_config=cfg, enable_dynamic_recovery=True, dynamic_recovery_config=recovery)
    engine._release_burst_until_s = 10000
    wagon = engine.wagons[0]
    assert not engine.has_class_rework(0, component)
    # Exercise the normal process entry and its scheduled inspection callback.
    bay = engine._wagon_facility(component, wagon)
    engine.facility_queues[component, bay] = deque([wagon])
    engine._start_process(component, bay)
    assert not engine.has_class_rework(0, component)
    callbacks = [row for row in engine.events if getattr(row[2], '__name__', '') == '_finish_rework_inspection'
                 and row[3][1] == component]
    assert len(callbacks) == 1
    finish, _, callback, args = callbacks[0]
    engine._advance_clock(finish)
    callback(*args)
    assert engine.has_class_rework(0, component)
    controller = engine._dynamic_recovery
    assert controller.component_surges == {component}
    assert controller.counts[f'{component}_rework_surge_activations'] == 1
    job = SimpleNamespace(id=900, wagon=0, component=component, phase='return')
    assert controller.transport_bonus(engine, job) >= recovery.rework_priority_s
    controller.on_delivery(engine, job)
    assert not controller.component_surges


def test_legacy_rework_defaults_and_tracker_three_visits():
    old = RepairProfile((1.,) * 6, .125, .125, 8100, 2)
    assert old.coupler_rework == old.brake_valve_rework == 0.
    cfg = IntegratedScheduleConfig(repair_class_mix='standard')
    w = WagonSpec(0, 0, 20, (30, 30, 30, 30), 20)
    assert expected_machine_work((w,), cfg, nested=False) == 160 + .125 * (300 + 420)
    for c in ('coupler', 'brake_valve'):
        assert rework_seconds(c) == 0
        assert not rework(RepairClass.HEAVY, 10021, 0, c)
        assert rework_seconds(c, enable_all_subline_rework=True) > 0
    assert DynamicRecoveryConfig().rework_surge_components == ('wheelset',)
    tracker = SublineTracker()
    assert tracker.record_ndt_rework('wheelset:0', 1)
    assert not tracker.record_ndt_rework('wheelset:0', 2)
    assert tracker.to_dict()['max_rework_visits_observed'] == 1
    tracker = SublineTracker(max_rework_visits=3)
    for i in range(1, 4):
        assert tracker.record_ndt_rework('wheelset:0', i)
        assert tracker.to_dict()['max_rework_visits_observed'] == i
    assert not tracker.record_ndt_rework('wheelset:0', 4)
    assert tracker.to_dict()['rework_events'] == tracker.to_dict()['rework_cap'] == 3
    restored = SublineTracker()
    restored.restore(tracker.snapshot())
    assert restored.to_dict() == tracker.to_dict()
    for cap in (0, -1, True, 1.5):
        with pytest.raises(ValueError):
            SublineTracker(max_rework_visits=cap)
    with pytest.raises(ValueError):
        IntegratedScheduleConfig(rework_probability_override={'coupler': 1.1})
    with pytest.raises(ValueError):
        SelectiveDynamicRecoveryController(DynamicRecoveryConfig(rework_surge_components=('unknown',)))


def test_core_m4_submits_versioned_evaluator_result(monkeypatch):
    import amr_sched.algorithms.core_sched_joint as module

    workload = Workload((WagonSpec(0, 0, 20, (30,) * 4, 20),
                         WagonSpec(1, 0, 20, (30,) * 4, 20)))
    engine = RFMarsEngine(workload=workload, config=RunConfig(seed=10021, horizon_s=7200, fleet_size=8),
                         enable_online_m4=True)
    engine._release_hold_queue = [engine.wagons[0], engine.wagons[1]]
    items = (RollingItem(0, 'disassembly', None, 10000., 1000.),
             RollingItem(1, 'disassembly', None, 0., 10.))
    controller = engine._core_sched_joint
    monkeypatch.setattr(controller, '_items', lambda writer, snapshot, deadline: (items, {0, 1}))
    proposals = []
    real_commit = module.validate_and_commit_joint_proposal

    def capture(writer, proposal, **kwargs):
        proposals.append(proposal)
        return real_commit(writer, proposal, **kwargs)

    monkeypatch.setattr(module, 'validate_and_commit_joint_proposal', capture)
    controller.replan(engine)
    assert len(proposals) == 1
    proposal = proposals[0]
    assert proposal.snapshot_epoch == engine.calendar.epoch
    assert proposal.snapshot_tick == engine.now
    assert proposal.execution_frontier_digest == execution_frontier_digest(engine)
    assert 0 <= proposal.compute_ms < controller.config.budget_ms
    assert not proposal.budget_exhausted
    assert engine._joint_guidance.release_order == (1, 0)
    assert engine._joint_proposal_counts['accepted_proposals'] == 1
    assert controller.audit()['objective_delta'] < 0


def test_override_only_inspection_and_unrevealed_outcome_invariance():
    cfg = IntegratedScheduleConfig(rework_probability_override={'coupler': 1.})
    engine = engine_one(integrated_config=cfg)
    assert engine._causal_rework
    assert rework_seconds('brake_valve', config=cfg) == 0
    wagon = engine.wagons[0]
    public_duration = engine._duration(wagon, 'coupler')
    engine._rework[0, 'coupler'] = False
    assert engine._duration(wagon, 'coupler') == public_duration
    engine._rework[0, 'coupler'] = True
    bay = engine._wagon_facility('coupler', wagon)
    engine.facility_queues['coupler', bay] = deque([wagon])
    engine._start_process('coupler', bay)
    assert not engine.has_class_rework(0, 'coupler')
    assert any(getattr(row[2], '__name__', '') == '_finish_rework_inspection' for row in engine.events)


def test_custody_frontier_drift_and_locked_execution_times():
    engine = engine_one()
    prior = execution_frontier_digest(engine)
    job = SimpleNamespace(id=0, agent=0, loading_started_s=0., picked_s=0., delivered_s=None)
    engine.jobs.append(job)
    engine.agents[0].job = job
    assert execution_frontier_digest(engine) != prior
    engine.agents[0].job = None
    job.agent = 1
    engine.agents[1].job = job
    assert execution_frontier_digest(engine) != prior
    operations = (ShopOperation('a', 10., ('u',)),
                  ShopOperation('locked', 5., ('v',), ('a',), locked=True))
    initial = {'a': ShopSlot(0., 10., 'u'), 'locked': ShopSlot(20., 25., 'v')}
    evaluator = IncrementalShopEvaluator(ShopInstance(operations), {'u': ['a'], 'v': ['locked']}, initial)
    assert evaluator.schedule()['locked'] == initial['locked']
    assert evaluator.schedule(evaluator.evaluate({})) == evaluator.schedule()
