"""Stage B+ gates: orthogonal V400 configuration, evaluator closure and online boundary."""
from __future__ import annotations

import json

import pytest

from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.objective_contract import (
    RESIDUAL_WORK_ESTIMATOR,
    CandidateProposal,
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
    OnlineCandidateEvaluator,
    OrderObservation,
    StaleSnapshotError,
    all_pass_checks,
)


def _workload():
    return Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),))


def _raw_session(session_id='stage-bplus', **options):
    return UnifiedSession(
        session_id, 'railway03_slp', workload=_workload(),
        config=RunConfig(fleet_size=24, horizon_s=1200),
        tick_s=600, wall_clock=lambda: 0, frame_retention=1, **options,
    )


def test_orthogonal_default_does_not_couple_optional_mechanisms():
    session = _raw_session(v400_flags=V400Flags(shadow_prices=True))
    engine = session._engine
    assert session.v400_projection()['enabled'] is True
    assert engine.traffic_planner_mode == 'T0_contiguous'
    assert engine._core_sched_joint is None
    assert engine._corridor_evacuation is False
    assert engine.r3 is None
    assert engine.physical_feedback is False
    config = session.v400_config_projection()
    assert config['coupling_mode'] == 'orthogonal'
    assert config['requested_config']['v400_flags']['shadow_prices'] is True
    assert config['effective_config']['v400_flags'] == {
        **V400Flags(shadow_prices=True).as_record(),
    }
    assert config['effective_config']['enable_core_sched_joint'] is False
    assert config['effective_config']['traffic_planner_mode'] == 'T0_contiguous'
    assert config['effective_config']['enable_r3_runtime'] is False
    assert config['warnings']
    assert json.loads(json.dumps(config)) == config


def test_orthogonal_dependency_closure_auto_enables_only_prerequisites():
    session = _raw_session(v400_flags=V400Flags(causal_conwip=True, causal_charge_deferral=True))
    engine = session._engine
    # causal_conwip and causal_charge_deferral need the ControlState updated by shadow_prices;
    # charge deferral also needs the R3 callback. T6/core-sched/corridor stay off.
    assert engine.v400_flags == V400Flags(shadow_prices=True, causal_conwip=True,
                                          causal_charge_deferral=True)
    assert engine.traffic_planner_mode == 'T0_contiguous'
    assert engine._core_sched_joint is None
    assert engine._corridor_evacuation is False
    assert engine.r3 is not None
    assert engine.physical_feedback is False
    config = session.v400_config_projection()
    deps = {(row['source'], row['target']): row for row in config['dependencies']}
    assert deps[('flag:causal_conwip', 'flag:shadow_prices')]['auto_enabled'] is True
    assert ('flag:causal_charge_deferral', 'flag:shadow_prices') in deps
    assert deps[('flag:causal_charge_deferral', 'enable_r3_runtime')]['auto_enabled'] is True


def test_corridor_flag_maps_to_engine_switch_and_is_not_always_on():
    off = _raw_session('corr-off')
    on = _raw_session('corr-on', v400_flags=V400Flags(corridor_evacuation=True))
    assert off._engine._corridor_evacuation is False
    assert on._engine._corridor_evacuation is True
    assert on._engine.traffic_planner_mode == 'T0_contiguous'
    assert on._engine._core_sched_joint is None
    assert on._engine.r3 is None
    deps = on.v400_config_projection()['dependencies']
    assert any(row['source'] == 'flag:corridor_evacuation'
               and row['target'] == 'enable_corridor_evacuation' for row in deps)


def test_single_mechanism_fair_arms_differ_only_in_configured_mechanism():
    common = dict(physical_feedback=True, enable_r3_runtime=True, reservation_backend='native')
    baseline = _raw_session('arm-base', **common)
    price = _raw_session('arm-price', v400_flags=V400Flags(shadow_prices=True, causal_deta=True),
                         **common)
    joint = _raw_session('arm-joint', enable_core_sched_joint=True,
                         core_sched_config=CoReSchedJointConfig(enable_online_m4=True),
                         **common)
    temporal = _raw_session('arm-time', v400_flags=V400Flags(
        coop_lns2_pbs=True, active_wink_tpg=True, corridor_evacuation=True), **common)

    # Shared safety/infrastructure baseline is identical in all arms.
    for session in (baseline, price, joint, temporal):
        engine = session._engine
        assert engine.physical_feedback is True
        assert engine.r3 is not None
        assert engine.enforce_clearance is True

    assert baseline._engine.v400_flags is None
    assert baseline._engine._core_sched_joint is None
    assert baseline._engine._corridor_evacuation is False
    assert price._engine.v400_flags == V400Flags(shadow_prices=True, causal_deta=True)
    assert price._engine.traffic_planner_mode == 'T0_contiguous'
    assert price._engine._core_sched_joint is None
    assert price._engine._corridor_evacuation is False
    assert joint._engine._core_sched_joint is not None
    assert joint._engine.v400_flags is None
    assert joint._engine.traffic_planner_mode == 'T0_contiguous'
    assert temporal._engine.v400_flags == V400Flags(
        coop_lns2_pbs=True, active_wink_tpg=True, corridor_evacuation=True)
    assert temporal._engine._corridor_evacuation is True
    assert temporal._engine._core_sched_joint is None
    assert temporal._engine.traffic_planner_mode == 'T0_contiguous'


def test_price_arm_activates_only_v400_metrics_on_a_short_run():
    common = dict(physical_feedback=True, enable_r3_runtime=True, reservation_backend='native')
    session = _raw_session('arm-price-run',
                           v400_flags=V400Flags(shadow_prices=True, causal_deta=True), **common)
    session.run(600)
    metrics = session._engine.snapshot()['v400_metrics']
    assert metrics['shadow_price_updates'] > 0
    assert metrics['externality_matches'] > 0
    assert metrics['lns2_pbs_triggered'] == 0
    assert metrics['wink_tpg_coordinated'] == 0
    assert metrics['charge_deferrals'] == 0
    assert session._engine._core_sched_joint is None
    assert session._engine.traffic_planner_mode == 'T0_contiguous'


def test_legacy_coupling_is_explicit_and_preserved_for_old_preset():
    from amr_sched.unified_runtime.presets import resolve_preset

    assert resolve_preset('M2-Ext-V4')['v400_coupling'] == 'legacy_coupled'
    legacy = _raw_session('legacy', v400_coupling='legacy_coupled',
                          v400_flags=V400Flags(shadow_prices=True))
    assert legacy._engine.traffic_planner_mode == 'T6_sgm_memir'
    assert legacy._engine._core_sched_joint is not None
    assert legacy._engine._corridor_evacuation is True
    assert legacy._engine.r3 is not None
    assert legacy._engine.physical_feedback is True
    assert all(row['kind'] == 'legacy_coupling'
               for row in legacy.v400_config_projection()['dependencies'])


def test_unknown_constraint_is_never_feasible_and_fail_dominates_unknown():
    base = dict(state_revision=1, sim_time_s=100.0, evaluation_horizon_s=100.0,
                orders=(OrderObservation('A', 0.0, 50.0, 40.0, admitted_s=0.0),))
    no_evidence = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(**base))
    assert no_evidence.constraint_status == 'UNKNOWN'
    assert not no_evidence.feasible
    assert no_evidence.feasibility.has_unknowns
    assert no_evidence.diagnostics['unknown_constraints']

    pass_checks = all_pass_checks()
    unknown_checks = tuple(
        ConstraintCheck('battery_reserve', 'UNKNOWN', 'not_wired', None)
        if check.name == 'battery_reserve' else check for check in pass_checks
    )
    fail_checks = tuple(
        ConstraintCheck('precedence', 'FAIL', 'test', 2)
        if check.name == 'precedence' else check for check in pass_checks
    )
    unknown = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(**base, constraint_checks=unknown_checks))
    failure = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(**base, constraint_checks=fail_checks))
    passed = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(**base, constraint_checks=pass_checks))
    assert unknown.constraint_status == 'UNKNOWN' and not unknown.feasible
    assert failure.constraint_status == 'FAIL' and not failure.feasible
    assert passed.feasible and passed.constraint_status == 'PASS'
    assert passed.better_than(unknown)
    assert unknown.better_than(failure)


def test_flow_time_shop_wip_and_external_backlog_are_separate():
    snapshot = ObjectiveSnapshot(
        state_revision=4, sim_time_s=300.0, evaluation_horizon_s=300.0,
        orders=(
            OrderObservation('A', 0.0, 100.0, 250.0, admitted_s=100.0, shop_entry_s=120.0),
            OrderObservation('B', 50.0, 80.0, None, admitted_s=None, residual_work_s=40.0),
            OrderObservation('late', 500.0, 600.0, None),
        ),
        constraint_checks=all_pass_checks(),
    )
    result = GlobalObjectiveEvaluator.evaluate(snapshot)
    assert result.offered_orders == 2
    assert result.objective.completed_orders == 1
    assert result.objective.order_exposure_seconds == 250.0 + 250.0
    assert result.objective.wip_order_seconds == result.objective.order_exposure_seconds
    assert result.objective.shop_wip_order_seconds == 150.0
    assert result.objective.external_backlog_order_seconds == 100.0 + 250.0
    assert result.objective.external_backlog_orders == 1
    assert result.objective.residual_work_s == 40.0
    assert result.diagnostics['flow_time_definition'].startswith('end_to_end')
    assert result.diagnostics['shop_wip_definition'].startswith('shop_wip')


def test_capture_session_evidence_requires_r3_for_battery_constraints():
    no_r3 = UnifiedSession.from_preset(
        'no-r3', 'railway03_slp', preset='M2-Ext', workload=_workload(),
        config=RunConfig(fleet_size=24, horizon_s=1000), tick_s=600,
        wall_clock=lambda: 0, frame_retention=1,
    )
    unknown = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(no_r3))
    assert unknown.constraint_status == 'UNKNOWN' and not unknown.feasible
    checks = unknown.feasibility.by_name
    assert checks['battery_reserve'].status == 'UNKNOWN'
    assert checks['charging_capacity'].status == 'UNKNOWN'
    assert checks['inventory_ledger'].status == 'PASS'
    assert checks['material_causality'].status == 'PASS'
    with_r3 = UnifiedSession.from_preset(
        'with-r3', 'railway03_slp', preset='M2-Ext', workload=_workload(),
        config=RunConfig(fleet_size=24, horizon_s=1000), tick_s=600,
        wall_clock=lambda: 0, frame_retention=1, enable_r3_runtime=True,
    )
    passed = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(with_r3))
    assert passed.constraint_status == 'PASS' and passed.feasible
    assert all(check.evidence_source for check in passed.feasibility.checks)
    assert unknown.diagnostics['external_cost_status'] == 'UNKNOWN'
    assert passed.diagnostics['external_cost_status'] == 'OBSERVED'
    assert passed.diagnostics['external_cost_breakdown']['energy_kwh'] is not None
    assert passed.diagnostics['residual_work_estimator'] == RESIDUAL_WORK_ESTIMATOR


def test_residual_work_uses_controller_independent_estimator():
    session = _raw_session('residual-joint', enable_core_sched_joint=True,
                           core_sched_config=CoReSchedJointConfig(enable_online_m4=True))
    snapshot = GlobalObjectiveEvaluator.capture_session(session)
    engine = session._engine
    expected = {w.spec.id: GlobalObjectiveEvaluator._nominal_remaining_work(engine, w)
                for w in engine.wagons.values()
                if w.completed_s is None}
    actual = {order.order_id: order.residual_work_s for order in snapshot.orders}
    assert actual == expected
    result = GlobalObjectiveEvaluator.evaluate(snapshot)
    assert result.diagnostics['residual_work_estimator'] == RESIDUAL_WORK_ESTIMATOR
    assert engine._core_sched_joint is not None


def test_online_candidate_evaluator_is_separate_from_offline_final_evaluation():
    base = ObjectiveSnapshot(
        state_revision=7, sim_time_s=1000.0, evaluation_horizon_s=1000.0,
        orders=(OrderObservation('A', 0.0, 900.0, admitted_s=0.0),),
        constraint_checks=all_pass_checks(),
    )
    def rollout(snapshot, candidate, horizon_s):
        if candidate.candidate_id == 'finish':
            return ObjectiveSnapshot(
                state_revision=snapshot.state_revision, sim_time_s=snapshot.sim_time_s + horizon_s,
                evaluation_horizon_s=snapshot.sim_time_s + horizon_s,
                orders=(OrderObservation('A', 0.0, 900.0, 1200.0, admitted_s=0.0),),
                constraint_checks=all_pass_checks(),
            )
        return ObjectiveSnapshot(
            state_revision=snapshot.state_revision, sim_time_s=snapshot.sim_time_s + horizon_s,
            evaluation_horizon_s=snapshot.sim_time_s + horizon_s,
            orders=(OrderObservation('A', 0.0, 900.0, None, admitted_s=0.0, residual_work_s=100.0),),
            constraint_checks=all_pass_checks(),
        )

    evaluator = OnlineCandidateEvaluator(rollout)
    candidates = (CandidateProposal('wait', 7), CandidateProposal('finish', 7))
    ranked = evaluator.rank_candidates(base, candidates, horizon_s=600.0, budget_ms=50.0)
    assert [row.candidate_id for row in ranked] == ['finish', 'wait']
    assert all(row.predicted.evaluation_scope == 'prospective_online' for row in ranked)
    assert ranked[0].predicted.objective.completed_orders == 1
    with pytest.raises(StaleSnapshotError):
        evaluator.score_candidate(base, CandidateProposal('old', 6), horizon_s=600.0)

    ticks = iter((0, 60_000_000, 120_000_000, 180_000_000))
    slow = OnlineCandidateEvaluator(rollout)
    assessment = slow.score_candidate(
        base, CandidateProposal('finish', 7), horizon_s=600.0, budget_ms=50.0,
        clock_ns=lambda: next(ticks),
    )
    assert assessment.budget_exhausted is True
    assert assessment.elapsed_ms == 60.0
    offline = GlobalObjectiveEvaluator.evaluate(base)
    assert offline.evaluation_scope == 'offline_snapshot'
