"""Stage G1c verification suite for UOK, Equal-Domain Multi-Step ALNS/CP-SAT,
and Single-Flight Decision-Latency FSM.

Runs cleanly under both `python -B` and `python -O -B`.
"""
from __future__ import annotations

from dataclasses import replace

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES
from amr_sched.algorithms.unified_opt_kernel import (
    UnifiedKernelConfig,
    solve_multistep_alns,
    solve_multistep_cpsat,
    solve_uok,
)
from amr_sched.algorithms.unified_shop_model import (
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    CausalWagon,
    UnifiedShopModel,
)
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _tiny_multistep_snapshot() -> CausalShopSnapshot:
    heavy = NON_NESTED_CLASSES[2]
    ws_agv = NON_NESTED_CLASSES[1]
    leg0 = CausalTransportLeg(
        job_id=10, wagon_id=0, component='bogie', phase='outbound',
        origin='d0', destination='b0', released_s=0.0, due_s=400.0,
        eligible_agents=(0,), empty_time_by_agent={0: 20.0},
        loaded_time_by_agent={0: 40.0}, dock_time_by_agent={0: 15.0},
    )
    leg1 = CausalTransportLeg(
        job_id=11, wagon_id=1, component='wheelset', phase='outbound',
        origin='d0', destination='w0', released_s=0.0, due_s=280.0,
        eligible_agents=(0, 1), empty_time_by_agent={0: 10.0, 1: 25.0},
        loaded_time_by_agent={0: 35.0, 1: 30.0}, dock_time_by_agent={0: 15.0, 1: 12.0},
    )
    # Intentionally seed an urgent wagon (w1, due=280) behind a less urgent wagon (w0, due=400) on a shared bay!
    return CausalShopSnapshot(
        now_s=0.0,
        wagons=(
            CausalWagon(0, 0.0, 450.0, 1.0, 10800.0, ('op:w0:shared',)),
            CausalWagon(1, 0.0, 260.0, 3.0, 10800.0, ('op:w1:shared',)),
        ),
        bay_ops=(
            CausalBayOp('op:w0:shared', 0, 'bogie', 180.0, ('bay:shared:0',), predecessors=('tr:10',)),
            CausalBayOp('op:w1:shared', 1, 'wheelset', 120.0, ('bay:shared:0',), predecessors=('tr:11',)),
        ),
        bay_frontier_s={'bay:shared:0': 0.0},
        locked_transports=(),
        decision_transports=(leg0, leg1),
        agent_available_s={0: 0.0, 1: 0.0},
        agent_classes={0: heavy, 1: ws_agv},
        inter_job_empty_s={(0, 10, 11): 30.0, (0, 11, 10): 30.0},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
    )


def test_equal_domain_solvers_improve_and_match_cpsat_optimal():
    """UOK, B_multistep_alns, and B_multistep_cpsat all operate on the same UnifiedShopModel."""
    snap = _tiny_multistep_snapshot()
    model = UnifiedShopModel(snap)
    init_lex = model.current_evaluation().lex_objective

    cfg = UnifiedKernelConfig(budget_ms=500.0, max_evals=256, deterministic_budget=True, seed=42)
    sol_uok = solve_uok(model, cfg)
    sol_alns = solve_multistep_alns(model, cfg)
    sol_cp = solve_multistep_cpsat(model, UnifiedKernelConfig(budget_ms=2000.0, deterministic_budget=True, cpsat_deterministic_limit=2.0, seed=42))

    _check(sol_uok.evaluation.feasible and sol_alns.evaluation.feasible and sol_cp.evaluation.feasible,
           'All three equal-domain solvers must return feasible solutions')
    _check(sol_cp.status == 'OPTIMAL', f'Expected CP-SAT OPTIMAL on tiny instance, got {sol_cp.status}')
    # Verify independent reference parity on every solver output!
    for sol in (sol_uok, sol_alns, sol_cp):
        ref = model.full_evaluate_reference(sol.decision)
        _check(ref.feasible and ref.lex_objective == sol.evaluation.lex_objective,
               f'{sol.solver}: full reference parity mismatch {ref.lex_objective} != {sol.evaluation.lex_objective}')
        _check(sol.evaluation.lex_objective <= init_lex, f'{sol.solver} worsened initial solution')
    # On this tiny 2-wagon problem, all three should reach the exact optimal tardiness!
    _check(sol_uok.evaluation.tardiness <= sol_cp.evaluation.tardiness + 1e-6,
           f'UOK tardiness {sol_uok.evaluation.tardiness} > CP-SAT {sol_cp.evaluation.tardiness}')
    _check(sol_alns.evaluation.tardiness <= sol_cp.evaluation.tardiness + 1e-6,
           f'ALNS tardiness {sol_alns.evaluation.tardiness} > CP-SAT {sol_cp.evaluation.tardiness}')


def test_all_stage_g_runtime_modes_pass_constraints_and_causality():
    """All Stage G modes run cleanly end-to-end with PASS constraints and strict causal noninterference."""
    spec = load_scenario('railway03_slp')
    wl_a = make_workload(13101, waves=6, wagons_per_wave=1, wave_period_s=1200, release_jitter_s=0)
    wl_b = replace(
        wl_a,
        wagons=tuple(
            replace(w, disassembly_s=w.disassembly_s + 240, assembly_s=w.assembly_s + 180)
            if w.release_s >= 4800 else w
            for w in wl_a.wagons
        ),
    )

    for mode in ('uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat'):
        sess_a = UnifiedSession.from_preset(
            f'g1c-{mode}-a', spec, preset='M2-Ext-Unified', workload=wl_a,
            config=RunConfig(seed=13101, fleet_size=20, horizon_s=12000),
            enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
            deterministic_v400_budget=True, unified_coord_mode=mode,
            uok_budget_ms=40.0, uok_max_evals=64,
        )
        sess_a.step_to(12000)
        snap_ev = GlobalObjectiveEvaluator.capture_session(sess_a, horizon_s=12000)
        ev_a = GlobalObjectiveEvaluator.evaluate(snap_ev)
        _check(ev_a.constraint_status == 'PASS', f'{mode} failed hard constraints: {ev_a.feasibility}')
        tel = sess_a._engine.unified_coord_telemetry()
        _check(tel['uok_metrics']['solves'] > 0, f'{mode} did not record any solves')

    # Strict causal future-information noninterference across active multi-step solvers at t=3600s (< 4800s).
    for mode in ('uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat'):
        s1 = UnifiedSession.from_preset(
            f'g1c-ni-{mode}-1', spec, preset='M2-Ext-Unified', workload=wl_a,
            config=RunConfig(seed=13101, fleet_size=20, horizon_s=12000),
            enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
            deterministic_v400_budget=True, unified_coord_mode=mode,
            uok_budget_ms=40.0, uok_max_evals=48,
        )
        s2 = UnifiedSession.from_preset(
            f'g1c-ni-{mode}-2', spec, preset='M2-Ext-Unified', workload=wl_b,
            config=RunConfig(seed=13101, fleet_size=20, horizon_s=12000),
            enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
            deterministic_v400_budget=True, unified_coord_mode=mode,
            uok_budget_ms=40.0, uok_max_evals=48,
        )
        s1.step_to(3600)
        s2.step_to(3600)
        log1 = [e for e in s1._engine.event_log if e[0] <= 3600]
        log2 = [e for e in s2._engine.event_log if e[0] <= 3600]
        _check(log1 == log2, f'Future-information noninterference failed for {mode}!')


def test_single_flight_decision_latency_fsm():
    """Verify IDLE -> SOLVING -> VALIDATING -> APPLYING -> IDLE single-flight latency behavior."""
    spec = load_scenario('railway03_slp')
    wl = make_workload(13101, waves=6, wagons_per_wave=1, wave_period_s=1200, release_jitter_s=0)
    sess = UnifiedSession.from_preset(
        'g1c-latency-fsm', spec, preset='M2-Ext-Unified', workload=wl,
        config=RunConfig(seed=13101, fleet_size=20, horizon_s=12000),
        enable_dynamic_recovery=True, enable_pdg_liveness=True, causal_rework=True,
        deterministic_v400_budget=True, unified_coord_mode='uok_joint',
        uok_budget_ms=40.0, uok_max_evals=64,
        decision_latency_mode='fixed_s', decision_latency_s=2.0,
    )
    sess.step_to(12000)
    eng = sess._engine
    tel = eng.unified_coord_telemetry()
    lm = tel['latency_metrics']
    snap_ev = GlobalObjectiveEvaluator.capture_session(sess, horizon_s=12000)
    ev = GlobalObjectiveEvaluator.evaluate(snap_ev)
    _check(ev.constraint_status == 'PASS', f'Delayed latency run failed hard constraints: {ev.feasibility}')
    _check(eng._latency_fsm_state == 'IDLE', f'FSM did not return to IDLE: {eng._latency_fsm_state}')
    _check(eng._latency_plan is None, 'A PLAN_READY callback remained in flight after the horizon')
    _check(lm['plans_applied'] > 0 and lm['plans_stale'] > 0,
           f'Fixture must exercise both applied and stale decisions: {lm}')
    _check(lm['plans_scheduled'] == lm['plans_applied'] + lm['plans_stale'],
           f'Not every scheduled decision reached exactly one terminal outcome: {lm}')
    _check(lm['full_plans_stale'] == lm['plans_stale'] and lm['duplicate_callbacks_rejected'] == 0,
           f'Stale or duplicate callback accounting mismatch: {lm}')
    _check(ev.objective.completed_orders > 0, 'Stale rejection stalled production')
    _check(lm['max_latency_s'] == 2.0, f'Unexpected max_latency_s: {lm}')
