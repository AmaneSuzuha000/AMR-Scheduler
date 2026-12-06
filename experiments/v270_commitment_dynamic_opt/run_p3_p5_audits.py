"""Pre-blind qualification: shadow replay, cross-domain controls, and RC6."""
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from statistics import mean

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.cvcr.evaluator import ReservationSequenceDiff
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import UnifiedCVCREvaluator, executor_replay, export_native_snapshot
from amr_sched.unified_runtime.pdg_bridge import WaitGraph, build_wait_graph
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.session import UnifiedSession
from experiments.v260_integrated_prod_logistics.regimes import CALIBRATED_REGIME_SPECS
from experiments.v260_integrated_prod_logistics.runtime_study import dump
from .runtime_study import make_session

HERE = Path(__file__).parent


def staged_swap(seed, *, delay=360, with_session=False, qualify=False):
    cfg = RunConfig(seed=seed, fleet_size=1, horizon_s=2400)
    cls = UnifiedSession if with_session else RFMarsEngine
    args = ('shadow', 'railway03_slp') if with_session else ('railway03_slp',)
    live = cls(*args, workload=Workload(()), config=cfg, enable_commitment_preemption=True,
               **({'frame_retention': 1} if with_session else {}))
    e = live._engine if with_session else live
    origins = e.topology.facilities
    e._create_job('brake_valve', origins['disassembly'][0], origins['brake_valve'][0], 'urgent')
    old = e.jobs[-1]
    old.due_s = 2200
    a = e.agents[0]
    proposal = e._plan_assignment(a, old)
    depart, lock, claims = e.calendar.plan(proposal.steps, delay, str(old.id), start_node=a.home)
    e.calendar.commit(claims)
    e._install_assignment(a, old, replace(proposal, depart_s=depart, conflict=lock, claims=claims))
    e._create_job('brake_valve', origins['disassembly'][0], origins['brake_valve'][0], 'asrs_replenish')
    new = e.jobs[-1]
    new.due_s = 160
    if qualify:
        e._cvcr = UnifiedCVCREvaluator()
    return e, a, old, new, live


def shadow_qualification():
    evaluator = UnifiedCVCREvaluator()
    epochs = []
    for seed, regime in enumerate(CALIBRATED_REGIME_SPECS, 10021):
        session = make_session(seed, regime, 'HJ_CoOpt_v260')
        engine = session._engine
        times = [1500 + 500 * i for i in range(8)]
        for time in times:
            session.step_to(time)
            before = export_native_snapshot(engine).compute_digest()
            cache = ReservationSequenceDiff()
            limit = time + 180
            reference = executor_replay(engine, horizon=limit, cache=cache)
            assert reference is not None
            assert evaluator.predict(engine, horizon=limit, cache=cache, verify=True) == reference
            assert export_native_snapshot(engine).compute_digest() == before
            epochs.append(dict(seed=seed, kind='live_nested_and_dispatch', time_s=time, snapshot_sha256=before))
    for i in range(10):
        engine, a, old, new, session = staged_swap(10021 + i % 5, delay=360 + i, with_session=True)
        saved = engine.checkpoint()
        if i < 5:
            # Execute and revert an actual lease/owner transaction before replay.
            assert engine.try_preempt_unpicked(a, new)
            engine.restore(saved)
            kind = 'rollback_then_replay'
            edit = (a.id, new.id)
        else:
            engine._advance_to(360 + i)
            assert old.id in engine.tour_departures
            kind = 'depart_boundary_rejection'
            edit = (a.id, new.id)
        before = export_native_snapshot(engine).compute_digest()
        cache = ReservationSequenceDiff()
        direct = executor_replay(engine, edit, cache=cache)
        forecast = evaluator.predict(engine, edit, cache=cache, verify=True)
        assert direct == forecast and (direct is not None) == (i < 5)
        assert export_native_snapshot(engine).compute_digest() == before
        epochs.append(dict(seed=10021 + i % 5, kind=kind, time_s=engine.now, snapshot_sha256=before))
    # Compare one legal, beneficial swap and an opposite-direction control.
    engine, a, old, new, _ = staged_swap(10025, qualify=True)
    good = engine._cvcr.evaluate_preempt_swap(engine, a, old, new)
    assert good.accepted and good.net_gain > 0 and good.restricted_turnaround_delta_s <= 0, good
    new.due_s = 2200
    bad = engine._cvcr.evaluate_preempt_swap(engine, a, old, new)
    assert not bad.accepted
    assert len(epochs) == evaluator.checks == 50 and evaluator.mismatches == 0 and evaluator.cache_hits > 0
    return dict(**evaluator.telemetry(), epochs=epochs, beneficial_swap=dict(vars(good)), nonbeneficial_swap=dict(vars(bad)))


def rc6():
    s = UnifiedSession('rc6', 'railway03_slp', workload=Workload(()), config=RunConfig(seed=10021, fleet_size=5, horizon_s=3000),
                       initial_inventory={'brake_shoe': 0})
    mes, engine = s.mes_wms, s._engine
    first = s.record_mes_workorder(message_id='mes-1', expedite=False)
    duplicate = s.record_mes_workorder(message_id='mes-1', expedite=False)
    assert duplicate['idempotent_replay'] and duplicate['workorder_id'] == first['workorder_id']
    issue = s.record_wms_transaction('PICK', 'bearing', 1, message_id='pick-1')
    duplicate_pick = s.record_wms_transaction('PICK', 'bearing', 1, message_id='pick-1')
    assert duplicate_pick['idempotent_replay'] and duplicate_pick['tx_id'] == issue['tx_id']
    ok, req = mes.reserve_or_hold('brake_shoe', 1, subline='bogie', hold_key='hold-1')
    assert not ok
    rep = req['replenish_id']
    disp = lambda: engine.dispatch_asrs_job('asrs_replenish', 'brake_shoe', req['qty'], 'bogie',
                                         replenish_id=rep, message_id='dispatch-1')
    jid = disp()
    assert jid is not None and disp() == jid and len(engine.jobs) == 1
    pre = mes.list_inventory()
    meta = engine._asrs_job_meta[jid]
    s._on_rf_asrs_event('delivered', engine.jobs[jid], engine.agents[0], meta, 0)
    assert mes.list_inventory() == pre  # premature arrival is not a commit
    s.run(1800)
    job = engine.jobs[jid]
    assert job.delivered_s is not None
    pre = mes.list_transactions()
    s._on_rf_asrs_event('delivered', job, engine.agents[job.agent], meta, job.delivered_s)
    assert mes.list_transactions() == pre
    f = engine.topology.facilities
    command = dict(pickup=f['disassembly'][0], dropoff=f['brake_valve'][0], message_id='expedite-1')
    first, frame = s.inject_urgent(**command)
    snap = s.checkpoint()
    duplicate, again = s.inject_urgent(**command)
    assert duplicate['idempotent_replay'] and again is frame and duplicate['job_id'] == first['job_id']
    s.restore(snap)
    assert s.inject_urgent(**command)[0]['idempotent_replay']
    try:
        s.record_wms_transaction('PICK', 'bearing', 2, message_id='pick-1')
    except ValueError:
        pass
    else:
        raise AssertionError('conflicting replay accepted')
    txs = mes.list_transactions()
    conservation = mes.inventory_conservation_audit()['ok']
    assert conservation and sum(t['tx_type'] == 'REPLENISH' for t in txs) == 1
    return dict(mes_duplicate=duplicate_pick['idempotent_replay'], workorders=len(mes.list_workorders()),
                dispatch_same_id=jid, replenish_commits=sum(t['tx_type'] == 'REPLENISH' for t in txs),
                duplicate_stock_mutations=len(txs) - len(pre), receipt_required=True,
                expedite_replay_after_restore=True, payload_conflict_rejected=True, conservation_ok=conservation)


def negative_controls():
    # Timed replenishment and acyclic queues at actual live frontiers.
    s = UnifiedSession('pdg-negative', 'railway03_slp', workload=Workload(()),
                       config=RunConfig(seed=10022, fleet_size=5, horizon_s=1800), enable_pdg_liveness=True)
    e = s._engine
    s._engine.schedule_delayed(120, s._deliver_replenishment, 'timed', 'brake_shoe', 2, 'bogie')
    observations = []
    for t in (0, 30, 90, 120, 240):
        s.step_to(t)
        observations.append(e._pdg.review(e))
    e.inject_order(e.topology.facilities['brake_valve'][0])
    observations.append(e._pdg.review(e))
    graph = WaitGraph()
    a, b, c = 'OP:bogie_core', 'OP:wheelset', 'WMS:replenishment'
    graph.link(a, b)
    graph.link(b, a)
    graph.link(b, c)
    graph.exits.add(c)
    assert not graph.components()
    graph.exits.remove(c)
    assert graph.components() == [[a, b]]
    # Guarded transport-only cycle with a timed route exit is left to DETA.
    g = WaitGraph()
    g.link('AGV:0', 'LOCK:lane')
    g.link('LOCK:lane', 'AGV:0')
    g.exits.add('AGV:0')
    assert not g.components() and not any(observations)
    return dict(false_escapes=sum(observations), live_observations=len(observations),
                exit_free_nested_scc=[a, b], timed_exit_excluded=True, transport_timed_exit_excluded=True,
                deta_live_cycle_parity_verified=False)


def attribution(seed):
    e, a, old, new, _ = staged_swap(seed, delay=550 + seed % 400, qualify=True, with_session=True)
    # Place a causal stockout signature on the real guarded fixture leg.
    from amr_sched.rf_mars.kitting_dag import make_workload
    from amr_sched.rf_mars.simulator import WagonState
    wagon = WagonState(make_workload(seed, waves=1, wagons_per_wave=1).wagons[0])
    session = e._on_material_gate.__self__
    e._material_held_wagons['controlled-hold'] = ('bogie_core', 'controlled-bay', wagon)
    session.mes_wms._stockout_holds['controlled-hold'] = {'sku': 'brake_shoe'}
    e._asrs_job_meta[new.id] = {'kind': 'asrs_replenish', 'sku': 'brake_shoe'}
    e._advance_clock(200)
    nomination = e._pdg.nominate(e)
    assert nomination and nomination['job'] == new.id and nomination['lever'] == 'preempt_unpicked'
    graph = build_wait_graph(e)
    signature_match = all(key in graph.edges for key in nomination['signature'])
    del e._material_held_wagons['controlled-hold']
    del session.mes_wms._stockout_holds['controlled-hold']
    del e._asrs_job_meta[new.id]
    baseline = executor_replay(e)
    decision = e._cvcr.evaluate_preempt_swap(e, a, old, new)
    selected = executor_replay(e, (a.id, new.id)) if decision.accepted else baseline
    # A fixed queue-priority lever (same guards; cannot change an active reservation).
    saved = new.due_s
    new.due_s = 0
    priority = executor_replay(e)
    new.due_s = saved
    delivery = lambda outcome: outcome.jobs[new.id][3]
    return dict(seed=seed, nomination=nomination, signature_match=signature_match,
                direction_match=delivery(selected) < delivery(baseline), decision=dict(vars(decision)),
                target_delivery_s={'no_action': delivery(baseline), 'fixed_priority': delivery(priority),
                                   'pdg_nomination': delivery(selected)})


def main():
    qualification = shadow_qualification()
    dump(HERE / 'p3_cvcr_shadow_parity.json', dict(run_id='v270_mission_b', **qualification))
    print('P3: 50 shadow epochs, no mismatches', flush=True)
    controls, idempotency = negative_controls(), rc6()
    with ProcessPoolExecutor(max_workers=16) as pool:
        rows = list(pool.map(attribution, range(10041, 10061)))
    dump(HERE / 'p5_pdg_and_rc6_audit.json', dict(run_id='v270_mission_b', negative_controls=controls,
         rc6=idempotency, attribution_scope='controlled stockout graph and scarce-carrier fixture; target leg only',
         attribution=rows, signature_matches=sum(r['signature_match'] for r in rows),
         direction_matches=sum(r['direction_match'] for r in rows),
         mean_pdg_delivery_gain_s=mean(r['target_delivery_s']['no_action'] - r['target_delivery_s']['pdg_nomination'] for r in rows)))
    print('P5: controls, RC6 and 20 paired held-out fixtures', flush=True)


if __name__ == '__main__':
    main()
