"""Stage H1 shared decision-latency dispatch/apply contract tests.

All checks use require(), rather than assert, so they remain active under python -O.
These are small synthetic dispatch cases, not benchmark or holdout executions.
"""
from __future__ import annotations

import math

from amr_sched.algorithms.deta import RouteRequest
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _session(
    name: str,
    *,
    mode: str = 'm0_bnb',
    latency_mode: str = 'fixed_s',
    delay_s: float = 0.1,
    horizon_s: int = 100,
    fast_tx: bool = False,
    sequential: bool = False,
) -> UnifiedSession:
    return UnifiedSession.from_preset(
        name,
        'railway03_slp',
        preset='M2-Ext-Unified',
        workload=Workload(()),
        config=RunConfig(seed=17101, fleet_size=12, horizon_s=horizon_s),
        tick_s=horizon_s,
        frame_retention=1,
        wall_clock=lambda: 0,
        deterministic_v400_budget=True,
        unified_coord_mode=mode,
        decision_latency_mode=latency_mode,
        decision_latency_s=delay_s,
        enable_fast_cvcr_tx=fast_tx,
        admission_control_mode='escrow_gated' if sequential else 'legacy_fifo',
        supply_dispatch_mode='sequential_decoupled' if sequential else 'joint',
        reservation_backend='python_fallback',
    )


def _add_job(engine, phase: str = 'outbound'):
    component = 'brake_valve'
    origin = engine.topology.facilities['disassembly'][0]
    destination = engine.topology.facilities[component][0]
    engine._create_job(component, origin, destination, phase)
    return engine.jobs[-1]


def _eligible_pair(costs, job_id: int, excluded_agents=()) -> tuple[int, int]:
    aid = min(aid for aid, jid in costs if jid == job_id and aid not in excluded_agents)
    return aid, job_id


def _h7_single_choice(engine, *, with_tx: bool = False):
    def choose(escrow_jobs, agents, costs, blocked, routes):
        del agents, blocked, routes
        pair = _eligible_pair(costs, escrow_jobs[0].id)
        if with_tx:
            engine._pending_tx_batch = {
                'validated': True,
                'incumbent_pairs': (pair,),
                'proposed_pairs': (pair,),
            }
            engine._unified_tx_stats['proposal_validated'] = (
                engine._unified_tx_stats.get('proposal_validated', 0) + 1
            )
        return [RouteRequest(pair[1], pair[0])]

    return choose


def _assigned_events(engine):
    return tuple((event[2], event[3]) for event in engine.event_log if event[1] == 'assigned')


def _reservations(engine, job_id: int):
    """Return actual intervals and non-time fields, including follow footprints."""
    owner = str(job_id)
    rows = []
    for resource, entries in engine.calendar.bookings.items():
        for start, end, row_owner in entries:
            if row_owner == owner:
                rows.append(('exclusive', resource, start, end, (row_owner,)))
    for resource, entries in engine.calendar.follow_bookings.items():
        for row in entries:
            if len(row) >= 4 and row[3] == owner:
                start, end = row[:2]
                rows.append(('follow', resource, start, end, tuple(row[2:])))
    return tuple(sorted(rows, key=lambda row: (row[0], row[1], row[2], row[3], repr(row[4]))))


def _translate(rows, delta_s: float):
    return tuple(
        (kind, resource, start + delta_s, end + delta_s, tail)
        for kind, resource, start, end, tail in rows
    )


def _check_timing_telemetry(engine, expected_decisions: int) -> None:
    telemetry = engine.unified_coord_telemetry()
    span = telemetry['latency_metrics']['decision_span_ms']
    require(span['count'] == expected_decisions, f'Decision-span count mismatch: {span}')
    require(
        set(span) == {'count', 'total_ms', 'p50_ms', 'p95_ms', 'max_ms'},
        f'Decision-span units/fields mismatch: {span}',
    )
    require(
        0.0 <= span['p50_ms'] <= span['p95_ms'] <= span['max_ms'],
        f'Invalid decision-span quantiles: {span}',
    )
    require(span['total_ms'] >= span['max_ms'] >= 0.0, f'Invalid decision-span total: {span}')
    solver = telemetry['latencies']['decision_solver']
    require(solver['count'] == expected_decisions, f'Solver timing was not kept separate: {solver}')


def test_fixed_tiny_delay_matches_immediate_apply_transaction_and_asrs() -> None:
    immediate = _session('h1-parity-immediate', latency_mode='zero', fast_tx=True, sequential=True)
    delayed = _session('h1-parity-fixed', fast_tx=True, sequential=True)
    for session in (immediate, delayed):
        engine = session._engine
        _add_job(engine)
        _add_job(engine, 'asrs_replenish')
        engine._uok_preferred_stations = {(999, 'brake_valve'): 'unrelated-bay'}
        engine._uok_bay_ranks = {(999, 'brake_valve'): 7}
        engine._unified_coord_dispatch = _h7_single_choice(engine, with_tx=True)

    immediate.step_to(0)
    delayed.step_to(0)
    pending_plan = delayed._engine._latency_plan
    require(pending_plan is not None, 'Real fixed-delay decision was not scheduled')
    require(delayed._engine._pending_tx_batch is None, 'Transaction leaked into global wait slot')
    require(pending_plan['pending_tx'] is not None, 'Plan does not own its decision transaction')
    require(not delayed._engine.event_log, 'Delayed plan applied before PLAN_READY')

    delayed.step_to(0.1)
    first, second = immediate._engine, delayed._engine
    require(_assigned_events(first) == _assigned_events(second), 'Ordered ordinary/ASRS apply diverged')
    require(len(_assigned_events(first)) == 2, 'Expected ordinary and background ASRS assignments')
    require(first._unified_tx_stats == second._unified_tx_stats, 'Transaction outcome diverged')
    require(first._unified_tx_stats['assignment_committed'] == 1, 'Optimizer transaction not committed once')
    require(second._latency_metrics['plans_applied'] == 1, 'Delayed plan was not applied exactly once')
    require(second._pending_tx_batch is None, 'Transaction returned to global slot after apply')

    for immediate_job, delayed_job in zip(first.jobs, second.jobs):
        require(immediate_job.id == delayed_job.id, 'Job identity/order diverged')
        require(immediate_job.agent == delayed_job.agent, f'Carrier changed for job {immediate_job.id}')
        require(
            math.isclose(delayed_job.assigned_s - immediate_job.assigned_s, 0.1),
            f'Assignment was not time-translated for job {immediate_job.id}',
        )
        first_rows = _reservations(first, immediate_job.id)
        second_rows = _reservations(second, delayed_job.id)
        require(first_rows and len(first_rows) == len(second_rows), 'Reservation footprint/cardinality diverged')
        # Native route planning quantizes the 0.1 s ready time to the next integer
        # reservation boundary. Every interval for a job must share that one shift.
        shifts = {
            round(second_row[2] - first_row[2], 9)
            for first_row, second_row in zip(first_rows, second_rows)
        }
        require(len(shifts) == 1, f'Non-uniform reservation translation for job {immediate_job.id}: {shifts}')
        shift = shifts.pop()
        require(0.1 <= shift <= 1.0, f'Unexpected native reservation quantization: {shift}')
        require(_translate(first_rows, shift) == second_rows, f'Reservation intervals/footprints diverged: {shift}')
        first_agent = first.agents[immediate_job.agent]
        second_agent = second.agents[delayed_job.agent]
        require(first_agent.vehicle.footprint == second_agent.vehicle.footprint, 'Vehicle footprint diverged')

    sentinel = ({(999, 'brake_valve'): 'unrelated-bay'}, {(999, 'brake_valve'): 7})
    require(
        (second._uok_preferred_stations, second._uok_bay_ranks) == sentinel,
        'Delayed H7 cleared or overwrote unrelated guidance',
    )
    _check_timing_telemetry(first, 1)
    _check_timing_telemetry(second, 1)


def test_stale_rejects_before_guidance_finalizes_abort_and_ignores_duplicate() -> None:
    session = _session('h1-stale-guidance', mode='uok_joint', fast_tx=True)
    engine = session._engine
    job = _add_job(engine)
    old_stations = {(999, 'brake_valve'): 'old-bay'}
    old_ranks = {(999, 'brake_valve'): 3}
    new_stations = {(999, 'brake_valve'): 'new-bay'}
    new_ranks = {(999, 'brake_valve'): 9}
    engine._uok_preferred_stations = dict(old_stations)
    engine._uok_bay_ranks = dict(old_ranks)
    calls = 0

    def choose(escrow_jobs, agents, blocked, costs, routes):
        nonlocal calls
        del agents, blocked, routes
        calls += 1
        if calls > 1:
            return [], old_stations, old_ranks, 0.25
        pair = _eligible_pair(costs, job.id)
        engine._pending_tx_batch = {
            'validated': True,
            'incumbent_pairs': (pair,),
            'proposed_pairs': (pair,),
        }
        engine._unified_tx_stats['proposal_validated'] = 1
        return [RouteRequest(pair[1], pair[0])], new_stations, new_ranks, 0.25

    engine._stage_g_unified_dispatch = choose
    session.step_to(0)
    plan = engine._latency_plan
    require(plan is not None, 'Stale test did not schedule a plan')
    engine.calendar.epoch += 1  # Exact causal reservation revision drift, not an age epsilon.
    session.step_to(0.1)

    require(plan['status'] == 'STALE', f'Stale plan outcome missing: {plan["status"]}')
    require(engine._latency_metrics['plans_stale'] == 1, 'Stale plan was not counted')
    require(engine._latency_metrics['plans_applied'] == 0, 'Stale plan received apply credit')
    require(engine._latency_metrics['plans_noop'] == 1, 'Dirty/coalesced native replan did not settle')
    require(calls == 2, f'Expected stale replan, got {calls} solver calls')
    require(job.id in engine.pending and job.assigned_s is None, 'Stale request was assigned')
    require(engine._uok_preferred_stations == old_stations, 'Stale station guidance was written')
    require(engine._uok_bay_ranks == old_ranks, 'Stale bay-rank guidance was written')
    require(engine._unified_tx_stats.get('assignment_committed', 0) == 0, 'Stale transaction gained commit credit')
    require(engine._unified_tx_stats.get('tx_committed', 0) == 0, 'Stale transaction gained legacy commit credit')
    require(engine._unified_tx_stats['assignment_unattempted'] == 1, 'Stale abort was not explicitly finalized')
    require(engine._unified_tx_stats['batch_zero_committed'] == 1, 'Stale batch outcome was not recorded')

    before = dict(engine._unified_tx_stats)
    engine._apply_delayed_dispatch_plan(plan)
    require(engine._latency_metrics['duplicate_callbacks_rejected'] == 1, 'Duplicate callback was not rejected')
    require(engine._unified_tx_stats == before, 'Duplicate callback finalized/credited the transaction twice')
    require(engine._uok_preferred_stations == old_stations, 'Duplicate callback wrote stale guidance')


def test_coalesced_replan_uses_normal_settle_not_ready_recursion() -> None:
    session = _session('h1-coalesced-settle')
    engine = session._engine
    first = _add_job(engine)
    second = _add_job(engine)
    calls = 0

    def choose(escrow_jobs, agents, costs, blocked, routes):
        nonlocal calls
        del agents, blocked, routes
        calls += 1
        if calls > 1:
            return []
        pair = _eligible_pair(costs, first.id)
        return [RouteRequest(pair[1], pair[0])]

    engine._unified_coord_dispatch = choose
    original_ready = engine._apply_delayed_dispatch_plan
    original_dispatch = engine._dispatch
    in_ready = False
    recursive_dispatch = False

    def ready(plan):
        nonlocal in_ready
        in_ready = True
        try:
            original_ready(plan)
        finally:
            in_ready = False

    def dispatch():
        nonlocal recursive_dispatch
        recursive_dispatch = recursive_dispatch or in_ready
        original_dispatch()

    engine._apply_delayed_dispatch_plan = ready
    engine._dispatch = dispatch
    session.step_to(0)
    require(engine._latency_fsm_state == 'SOLVING', 'Plan did not enter SOLVING')
    engine._dispatch()  # A dirty/coalesced dispatch while the optimizer plan waits.
    require(engine._latency_replan_pending, 'Dirty dispatch was not coalesced')
    session.step_to(0.1)

    require(not recursive_dispatch, 'PLAN_READY recursively called _dispatch at the same timestamp')
    require(calls == 2, f'Coalesced replan did not run on normal settle: {calls}')
    require(engine._latency_metrics['replan_coalesced'] == 1, 'Coalescing count mismatch')
    require(first.assigned_s == 0.1 and second.id in engine.pending, 'Coalesced apply/replan state diverged')
    require(engine._latency_fsm_state == 'IDLE' and not engine._latency_replan_pending, 'FSM did not settle')


def test_real_guidance_only_decision_remains_delayable() -> None:
    session = _session('h1-guidance-only', mode='uok_joint')
    engine = session._engine
    job = _add_job(engine)
    stations = {(999, 'brake_valve'): 'guided-bay'}
    ranks = {(999, 'brake_valve'): 4}
    engine._stage_g_unified_dispatch = lambda *args: ([], stations, ranks, 0.5)

    session.step_to(0)
    require(engine._latency_metrics['plans_scheduled'] == 1, 'Guidance-only decision was suppressed as no-op')
    require(engine._uok_preferred_stations == {}, 'Guidance applied before PLAN_READY')
    session.step_to(0.1)
    require(engine._uok_preferred_stations == stations, 'Delayed guidance was not applied')
    require(engine._uok_bay_ranks == ranks, 'Delayed bay ranks were not applied')
    require(job.id in engine.pending and not _assigned_events(engine), 'Guidance-only decision fabricated a request')
    require(engine._latency_metrics['plans_applied'] == 1, 'Guidance-only plan did not complete')
    require(engine._latency_metrics['plans_noop'] == 0, 'Real guidance change was counted as no-op')


def test_bg_only_noop_uses_native_apply_without_plan_ready_loop() -> None:
    session = _session('h1-bg-noop', sequential=True)
    engine = session._engine
    job = _add_job(engine, 'asrs_replenish')
    session.step_to(0)

    require(job.assigned_s == 0 and job.id not in engine.pending, 'Background ASRS job waited for empty PLAN_READY')
    require(_assigned_events(engine) == ((job.id, job.agent),), 'Native ASRS fallback did not own apply')
    require(_reservations(engine, job.id), 'Native ASRS fallback created no actual reservations')
    require(engine._latency_metrics['plans_noop'] == 1, 'No-op outcome was not counted')
    require(engine._latency_metrics['plans_scheduled'] == 0, 'Empty optimizer decision queued PLAN_READY')
    require(engine._latency_plan is None and engine._latency_fsm_state == 'IDLE', 'No-op left latency FSM busy')


def test_horizon_ready_censors_real_plan_and_transaction_without_bleed() -> None:
    session = _session('h1-horizon-censor', delay_s=1.0, horizon_s=1, fast_tx=True)
    engine = session._engine
    job = _add_job(engine)
    engine._unified_coord_dispatch = _h7_single_choice(engine, with_tx=True)
    session.step_to(0)

    require(engine._latency_metrics['plans_horizon_censored'] == 1, 'Horizon-edge plan was not censored')
    require(engine._latency_metrics['plans_scheduled'] == 0, 'Horizon-edge plan was scheduled')
    require(engine._latency_metrics['plans_applied'] == 0, 'Horizon-edge plan applied immediately')
    require(engine._latency_plan is None and engine._latency_fsm_state == 'IDLE', 'Horizon censor left an active plan')
    require(job.id in engine.pending and job.assigned_s is None, 'Horizon-edge request bled into apply')
    require(engine._unified_tx_stats['assignment_unattempted'] == 1, 'Horizon transaction was not aborted')
    require(engine._unified_tx_stats.get('assignment_committed', 0) == 0, 'Horizon transaction gained commit credit')
    require(not any(event[1] == 'assigned' for event in engine.event_log), 'Horizon censor emitted an assignment')


def test_measured_wall_uses_common_decision_span_and_separate_solver_metric() -> None:
    session = _session('h1-measured-common-span', latency_mode='measured_wall')
    engine = session._engine
    _add_job(engine)
    engine._unified_coord_dispatch = _h7_single_choice(engine)
    session.step_to(0)

    require(engine._latency_metrics['plans_scheduled'] == 1, 'Measured decision did not schedule')
    require(len(engine._decision_span_samples_ms) == 1, 'Measured decision-span sample missing')
    expected_delay = engine._decision_span_samples_ms[0] / 1000.0
    require(
        math.isclose(engine._latency_metrics['total_latency_s'], expected_delay, rel_tol=0.0, abs_tol=1e-12),
        'measured_wall did not use common decision span',
    )
    ready_s = engine.events[0][0]
    require(math.isclose(ready_s, expected_delay, rel_tol=0.0, abs_tol=1e-12), 'PLAN_READY used a different span')
    session.step_to(ready_s)
    require(engine._latency_metrics['plans_applied'] == 1, 'Measured plan did not apply')
    _check_timing_telemetry(engine, 1)


def test_delayed_uok_rh_preserves_certified_prefix_order() -> None:
    session = _session('h1-delayed-uok-prefix', mode='uok_rh')
    engine = session._engine
    first = _add_job(engine)
    second = _add_job(engine)

    def choose(escrow_jobs, agents, blocked, costs, routes):
        del escrow_jobs, agents, blocked, routes
        first_pair = _eligible_pair(costs, first.id)
        second_pair = _eligible_pair(costs, second.id, {first_pair[0]})
        pairs = (second_pair, first_pair)  # Deliberately not job-id sorted.
        requests = [RouteRequest(jid, aid) for aid, jid in pairs]
        return requests, {}, {}, 0.5

    engine._stage_g_unified_dispatch = choose
    session.step_to(0)
    session.step_to(0.1)
    require(
        _assigned_events(engine) == ((second.id, engine.jobs[second.id].agent), (first.id, engine.jobs[first.id].agent)),
        f'Delayed UOK-RH prefix was reordered: {_assigned_events(engine)}',
    )
    require(first.assigned_s == second.assigned_s == 0.1, 'UOK-RH prefix did not use shared delayed apply')



def test_blocked_aged_head_grant_attempts_before_300s_fallback() -> None:
    session = _session('h1-aged-head-grant', sequential=True)
    engine = session._engine
    job = _add_job(engine)
    job.released_s = -180

    def choose(escrow_jobs, agents, costs, blocked, routes):
        del agents, routes
        require(escrow_jobs == [job], 'Aged-head fixture lost its selected job')
        blocked.add(job.id)
        audit = engine._dispatch_policy._audit
        audit['escrow_grants'] = audit.get('escrow_grants', 0) + 1
        pair = _eligible_pair(costs, job.id)
        return [RouteRequest(pair[1], pair[0])]

    engine._unified_coord_dispatch = choose
    session.step_to(0)
    plan = engine._latency_plan
    require(plan is not None, 'Aged-head grant did not schedule a delayed plan')
    require(plan['aged_head'] == job.id, 'Aged-head identity was erased before packaging')
    require(plan['escrow_granted_now'], 'Escrow grant was not observed')
    require(job.id in plan['blocked'], 'Fixture did not exercise the blocked-job branch')
    session.step_to(0.1)

    require(engine.now - job.released_s < 300, 'Fixture accidentally used the 300 s fallback')
    require(job.assigned_s == 0.1 and job.id not in engine.pending, 'Granted blocked job was not dispatched')
    require(_assigned_events(engine) == ((job.id, job.agent),), 'Grant produced no actual assignment attempt')
    require(engine._latency_metrics['plans_applied'] == 1, 'Granted plan did not apply')


def test_checkpoint_ready_replay_rebases_only_live_plan_and_commits_once() -> None:
    session = _session('h1-checkpoint-ready-replay', fast_tx=True)
    engine = session._engine
    job = _add_job(engine)
    engine._unified_coord_dispatch = _h7_single_choice(engine, with_tx=True)
    session.step_to(0)
    checkpoint = session.checkpoint()
    saved_plan = engine._latency_plan
    require(
        checkpoint.engine is not None and saved_plan['reservation_epoch'] == checkpoint.engine.reservation_epoch,
        'Checkpoint lost live calendar epoch',
    )

    session.step_to(0.1)
    first_events = _assigned_events(engine)
    first_reservations = _reservations(engine, job.id)
    first_tx = dict(engine._unified_tx_stats)
    epoch_after_first = engine.calendar.epoch
    require(first_events and first_reservations, 'First ready replay created no dispatch/reservations')

    session.restore(checkpoint)
    restored_plan = engine._latency_plan
    require(engine.calendar.epoch == epoch_after_first + 1, 'Calendar revision was not monotonic across restore')
    require(restored_plan['reservation_epoch'] == engine.calendar.epoch, 'Live plan was not rebased to restored epoch')
    callback_plans = [
        event[3][0] for event in engine.events
        if getattr(event[2], '__name__', '') == '_apply_delayed_dispatch_plan'
    ]
    require(len(callback_plans) == 1 and callback_plans[0] is restored_plan,
            'Restored callback and _latency_plan do not share one plan object')
    session.step_to(0.1)

    require(_assigned_events(engine) == first_events, 'Ordered ready-replay assignments diverged')
    require(_reservations(engine, job.id) == first_reservations, 'Ready-replay reservations diverged')
    require(engine._unified_tx_stats == first_tx, 'Ready-replay transaction outcome diverged')
    require(engine._unified_tx_stats['assignment_committed'] == 1, 'Transaction did not commit exactly once')
    require(engine._latency_metrics['plans_applied'] == 1, 'Restored ready plan did not apply exactly once')
    require(engine._latency_metrics['plans_stale'] == 0, 'Unchanged checkpoint replay was incorrectly stale')


def test_selected_expedite_mutation_is_stale_before_guidance_and_fresh_settle() -> None:
    session = _session('h1-expedite-value-stale', mode='uok_joint', fast_tx=True)
    engine = session._engine
    job = _add_job(engine)
    old_stations = {(999, 'brake_valve'): 'old-bay'}
    old_ranks = {(999, 'brake_valve'): 3}
    new_stations = {(999, 'brake_valve'): 'new-bay'}
    new_ranks = {(999, 'brake_valve'): 9}
    engine._uok_preferred_stations = dict(old_stations)
    engine._uok_bay_ranks = dict(old_ranks)
    calls = 0

    def choose(escrow_jobs, agents, blocked, costs, routes):
        nonlocal calls
        del escrow_jobs, agents, blocked, routes
        calls += 1
        if calls > 1:
            return [], old_stations, old_ranks, 0.25
        pair = _eligible_pair(costs, job.id)
        engine._pending_tx_batch = {
            'validated': True,
            'incumbent_pairs': (pair,),
            'proposed_pairs': (pair,),
        }
        engine._unified_tx_stats['proposal_validated'] = 1
        return [RouteRequest(pair[1], pair[0])], new_stations, new_ranks, 0.25

    engine._stage_g_unified_dispatch = choose
    session.step_to(0)
    plan = engine._latency_plan
    old_due = job.due_s
    engine.inject_urgent(existing_job_id=job.id, due_slack_s=1)
    require(job.due_s < old_due, 'Expedite fixture did not mutate the selected job in place')
    require(engine._latency_replan_pending, 'Expedite was not coalesced behind the pending plan')
    session.step_to(0.1)

    require(plan['status'] == 'STALE', 'In-place expedite did not invalidate the selected value signature')
    require(engine._latency_metrics['plans_stale'] == 1, 'Expedite stale plan was not counted')
    require(engine._latency_metrics['plans_noop'] == 1, 'Fresh post-stale settle did not complete')
    require(calls == 2 and engine._latency_fsm_state == 'IDLE', 'Fresh replan did not settle')
    require(job.id in engine.pending and job.assigned_s is None, 'Stale expedite decision was committed')
    require(engine._uok_preferred_stations == old_stations, 'Stale expedite wrote station guidance')
    require(engine._uok_bay_ranks == old_ranks, 'Stale expedite wrote bay-rank guidance')
    require(engine._unified_tx_stats.get('assignment_committed', 0) == 0, 'Stale expedite committed its transaction')
    require(engine._unified_tx_stats['assignment_unattempted'] == 1, 'Stale expedite transaction was not aborted')


def test_independent_pending_work_coalesces_without_staling_selected_plan() -> None:
    session = _session('h1-independent-coalesced-work')
    engine = session._engine
    selected = _add_job(engine)
    calls = 0

    def choose(escrow_jobs, agents, costs, blocked, routes):
        nonlocal calls
        del escrow_jobs, agents, blocked, routes
        calls += 1
        if calls > 1:
            return []
        pair = _eligible_pair(costs, selected.id)
        return [RouteRequest(pair[1], pair[0])]

    engine._unified_coord_dispatch = choose
    session.step_to(0)
    independent = _add_job(engine)
    engine._dispatch()
    require(engine._latency_replan_pending, 'Independent work was not coalesced')
    session.step_to(0.1)

    require(selected.assigned_s == 0.1, 'Independent work incorrectly stale-rejected the selected plan')
    require(independent.id in engine.pending, 'Independent pending work was unexpectedly selected')
    require(engine._latency_metrics['plans_stale'] == 0, 'Independent pending work was classified as stale')
    require(engine._latency_metrics['replan_coalesced'] == 1 and calls == 2, 'Independent replan did not settle')
