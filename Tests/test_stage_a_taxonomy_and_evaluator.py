"""Stage-A baseline taxonomy and canonical global objective evaluator gates."""

from __future__ import annotations

from dataclasses import fields

import pytest

from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.algorithm_registry import default_algorithm_registry
from amr_sched.unified_runtime.layer_taxonomy import (
    ALGORITHM_LAYERS,
    V4_FEATURE_LAYERS,
    V4_LAYER_TAXONOMY,
)
from amr_sched.unified_runtime.objective_contract import (
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
    OrderObservation,
    StaleSnapshotError,
    all_pass_checks,
)


def test_canonical_layer_taxonomy_and_provider_mapping():
    assert tuple(sorted(V4_LAYER_TAXONOMY)) == ('L1', 'L2', 'L3', 'L4', 'L5')
    assert set(V4_FEATURE_LAYERS) == {field.name for field in fields(V400Flags)}
    assert all(layer in V4_LAYER_TAXONOMY for layer in V4_FEATURE_LAYERS.values())
    assert all(layer in V4_LAYER_TAXONOMY for layer in ALGORITHM_LAYERS.values())
    assert V4_FEATURE_LAYERS == {
        'shadow_prices': 'L1', 'causal_conwip': 'L1',
        'causal_deta': 'L3', 'causal_charge_deferral': 'L3',
        'coop_lns2_pbs': 'L4', 'active_wink_tpg': 'L4',
        'corridor_evacuation': 'L4', 'learned_repair_selector': 'L2',
    }
    rows = {(row['provider_id'], row['version']): row
            for row in default_algorithm_registry().describe()}
    assert rows[('Headway-CBF', 'python-temporal-v1')]['layer'] == 'L2'
    assert rows[('Headway-CBF', 'python-temporal-v1')]['canonical_layer'] == 'L5'
    assert rows[('Headway-CBF', 'adaptive-traffic-c-abi-v1')]['canonical_layer'] == 'L5'
    assert rows[('AdaptiveServo_Dock', 'python-measured-v1')]['canonical_layer'] == 'L5'
    assert rows[('DETA', 'python-aging-v1')]['canonical_layer'] == 'L3'
    assert rows[('CA-SG-LADP', 'python-cvcr-rho-v1')]['canonical_layer'] == 'L4'
    assert rows[('BMF-FJ', 'python-non-nested-v1')]['canonical_layer'] == 'L3'
    assert rows[('Bottleneck-CAPEX', 'python-analytical-v1')]['canonical_layer'] == 'L1'
    assert all(row['canonical_layer_name'] == V4_LAYER_TAXONOMY[row['canonical_layer']]['label_en']
               for row in rows.values())


def _snapshot(*, revision=3, completed_s=150.0, extra_order_no=0):
    orders = [
        OrderObservation('A', 0.0, 100.0, completed_s, tardiness_weight=2.0, residual_work_s=0.0, admitted_s=100.0),
        OrderObservation('B', 50.0, 80.0, None, tardiness_weight=1.0, residual_work_s=30.0),
        OrderObservation(f'F{extra_order_no}', 1000.0, 1100.0, None, residual_work_s=999.0),
    ]
    if extra_order_no:
        orders.append(OrderObservation('D', 0.0, 400.0, 200.0, residual_work_s=0.0))
    return ObjectiveSnapshot(
        state_revision=revision,
        sim_time_s=500.0,
        evaluation_horizon_s=500.0,
        orders=tuple(orders),
        external_cost=7.0,
        external_cost_status='OBSERVED',
        source='synthetic',
        constraint_checks=all_pass_checks(),
    )


def test_global_objective_lexicographic_censoring_and_feasibility_priority():
    result = GlobalObjectiveEvaluator.evaluate(_snapshot(), expected_revision=3)
    assert result.feasible
    assert result.offered_orders == 2
    assert result.completed_order_ids == ('A',)
    assert result.unfinished_order_ids == ('B',)
    assert result.makespan_s == 150.0
    assert result.mean_turnaround_s == 150.0
    assert result.objective.completed_orders == 1
    assert result.objective.weighted_tardiness_s == 520.0
    assert result.objective.wip_order_seconds == 600.0
    assert result.objective.order_exposure_seconds == 600.0
    assert result.objective.shop_wip_order_seconds == 50.0
    assert result.objective.external_backlog_order_seconds == 550.0
    assert result.objective.external_backlog_orders == 1
    assert result.objective.residual_work_s == 30.0
    assert result.objective.external_cost == 7.0
    more_completed = GlobalObjectiveEvaluator.evaluate(_snapshot(extra_order_no=1))
    assert more_completed.objective.completed_orders == 2
    assert more_completed.better_than(result)
    later_completion = GlobalObjectiveEvaluator.evaluate(_snapshot(completed_s=180.0))
    assert result.better_than(later_completion)
    failed_checks = tuple(
        ConstraintCheck('motion_safety', 'FAIL', 'synthetic', 1)
        if check.name == 'motion_safety' else check
        for check in all_pass_checks()
    )
    infeasible = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(
        state_revision=3, sim_time_s=500.0, evaluation_horizon_s=500.0,
        orders=_snapshot().orders, constraint_checks=failed_checks,
    ))
    assert not infeasible.feasible
    assert infeasible.constraint_status == 'FAIL'
    assert not infeasible.better_than(result)
    assert result.better_than(infeasible)
    unknown_checks = tuple(
        ConstraintCheck('battery_reserve', 'UNKNOWN', 'not_wired', None)
        if check.name == 'battery_reserve' else check
        for check in all_pass_checks()
    )
    unknown = GlobalObjectiveEvaluator.evaluate(ObjectiveSnapshot(
        state_revision=3, sim_time_s=500.0, evaluation_horizon_s=500.0,
        orders=_snapshot().orders, constraint_checks=unknown_checks,
    ))
    assert unknown.constraint_status == 'UNKNOWN'
    assert not unknown.feasible
    assert result.better_than(unknown)
    assert unknown.better_than(infeasible)
    with pytest.raises(StaleSnapshotError):
        GlobalObjectiveEvaluator.evaluate(_snapshot(), expected_revision=4)


@pytest.mark.parametrize('kwargs', [
    {'safety_violations': -1},
    {'commitment_violations': True},
    {'sim_time_s': 400.0, 'evaluation_horizon_s': 500.0},
    {'offer_cutoff_s': 600.0},
    {'offer_cutoff_s': -1.0},
    {'external_cost': float('nan')},
    {'orders': (OrderObservation('A', 0.0, 10.0, None), OrderObservation('A', 1.0, 20.0, None))},
])
def test_global_objective_rejects_invalid_snapshot(kwargs):
    base = dict(state_revision=1, sim_time_s=500.0, evaluation_horizon_s=500.0)
    base.update(kwargs)
    with pytest.raises(ValueError):
        ObjectiveSnapshot(**base)


def test_offer_cutoff_censors_followup_arrivals_from_cohort():
    snapshot = ObjectiveSnapshot(
        state_revision=2, sim_time_s=12600.0, evaluation_horizon_s=12600.0,
        offer_cutoff_s=1800.0,
        orders=(
            OrderObservation('early', 0.0, 1000.0, 2000.0, admitted_s=0.0),
            OrderObservation('late', 5000.0, 6000.0, 7000.0, admitted_s=5000.0),
        ),
        constraint_checks=all_pass_checks(),
    )
    result = GlobalObjectiveEvaluator.evaluate(snapshot)
    assert result.offered_orders == 1
    assert result.completed_order_ids == ('early',)
    assert result.unfinished_order_ids == ()
    assert result.objective.wip_order_seconds == 2000.0
    assert result.diagnostics['offer_cutoff_s'] == 1800.0


def test_capture_session_matches_engine_and_does_not_mutate_state():
    workload = Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),))
    session = UnifiedSession.from_preset(
        'stage-a-eval', scenario='railway03_slp', preset='M2-Ext',
        workload=workload, config=RunConfig(fleet_size=24, horizon_s=6000, seed=0),
        tick_s=600, wall_clock=lambda: 0, frame_retention=2, enable_r3_runtime=True,
    )
    frame = session.run(6000)
    before_frame = frame.to_dict()
    engine = session._engine
    engine_now = engine.now
    calendar_epoch = engine.calendar.epoch
    snapshot = GlobalObjectiveEvaluator.capture_session(session)
    result = GlobalObjectiveEvaluator.evaluate(snapshot, expected_revision=frame.state_revision)
    assert session.latest_frame.to_dict() == before_frame
    assert engine.now == engine_now
    assert engine.calendar.epoch == calendar_epoch
    assert snapshot.state_revision == frame.state_revision
    assert snapshot.sim_time_s == frame.sim_time_s
    assert result.feasible
    assert result.offered_orders == 1
    wagon = engine.wagons[0]
    completed = wagon.completed_s is not None and wagon.completed_s <= snapshot.evaluation_horizon_s
    assert result.objective.completed_orders == int(completed)
    expected_wip = (float(wagon.completed_s) if completed else snapshot.evaluation_horizon_s)
    assert result.objective.wip_order_seconds == expected_wip
    if completed:
        assert result.objective.residual_work_s == 0.0
    else:
        assert result.objective.residual_work_s > 0.0
    with pytest.raises(StaleSnapshotError):
        GlobalObjectiveEvaluator.evaluate(snapshot, expected_revision=frame.state_revision + 1)
