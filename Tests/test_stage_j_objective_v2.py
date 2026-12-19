"""Stage J V2 rank, provenance, scope, and fail-closed comparisons."""
from __future__ import annotations

import json

from amr_sched.stage_j.clocks import ClockWindow, OrderClockInput
from amr_sched.unified_runtime.objective_contract import (
    REQUIRED_CONSTRAINTS,
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    ObjectiveEvaluationV2,
    ObjectiveSnapshot,
    OrderObservation,
    all_pass_checks,
    compare_objectives_v2,
    evaluate_objective_v2,
)

HORIZON = 20000.0
WINDOW = ClockWindow(horizon_s=HORIZON, putaway_observed=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def evaluate_specs(
    specs: tuple[tuple[float | None, float | None, float], ...],
    *,
    checks: tuple[ConstraintCheck, ...] | None = None,
    cost_status: str = 'OBSERVED',
    putaway_observed: bool = True,
    horizon: float = HORIZON,
    scope: str = 'FULL',
) -> ObjectiveEvaluationV2:
    orders = tuple(
        OrderObservation(
            f'O{index}', 0.0, spec[2], spec[0], residual_work_s=25.0 if spec[0] is None else 0.0,
            shop_entry_s=0.0,
        )
        for index, spec in enumerate(specs)
    )
    snapshot = ObjectiveSnapshot(
        state_revision=3, sim_time_s=horizon, evaluation_horizon_s=horizon,
        orders=orders, external_cost=7.0, external_cost_status=cost_status,
        source='stage-j-test', constraint_checks=all_pass_checks() if checks is None else checks,
    )
    clocks = tuple(
        OrderClockInput(order.order_id, order.released_s, order.shop_entry_s,
                        order.completed_s, spec[1])
        for order, spec in zip(orders, specs, strict=True)
    )
    return evaluate_objective_v2(
        snapshot, clocks,
        window=ClockWindow(horizon_s=horizon, putaway_observed=putaway_observed), evaluation_scope=scope,
    )


def test_full_rank_and_v1_tail_reuse_and_json() -> None:
    result = evaluate_specs(((100.0, 200.0, 90.0), (None, None, 50.0)))
    require(result.rank_status == 'AVAILABLE' and result.eligible_for_acceptance,
            f'full evidence did not rank: {result.ineligibility_reasons}')
    require(result.rank_key == (-1.0, -1.0, -1.0, 19960.0, 20100.0, 25.0, 7.0),
            f'unexpected V2 key: {result.rank_key}')
    require(result.objective.T_w == result.v1_result.objective.weighted_tardiness_s,
            'T_w was not reused from V1')
    require(result.objective.E == result.v1_result.objective.order_exposure_seconds,
            'E was not reused from V1')
    require(result.objective.W_res == result.v1_result.objective.residual_work_s,
            'W_res was not reused from V1')
    require(len(REQUIRED_CONSTRAINTS) == 13 and result.v1_result.constraint_status == 'PASS',
            'V1 required-constraint behavior regressed')
    require(json.loads(json.dumps(result.as_record()))['rank_key'] == list(result.rank_key),
            'V2 result is not JSON safe')


def test_lexicographic_priority_completion_then_3h_then_putaway() -> None:
    more_complete = evaluate_specs(((10801.0, 10810.0, 1.0), (10801.0, 10810.0, 1.0),
                                    (None, None, 1.0)))
    fewer_complete_but_3h = evaluate_specs(((100.0, 110.0, 1.0), (None, None, 1.0),
                                            (None, None, 1.0)))
    require(compare_objectives_v2(more_complete, fewer_complete_but_3h).outcome == 'BETTER',
            'N_A must dominate N_3 and later dimensions')

    two_process = evaluate_specs(((100.0, 110.0, 1.0), (200.0, 210.0, 1.0), (None, None, 1.0)))
    one_process = evaluate_specs(((100.0, 110.0, 1.0), (10801.0, 10810.0, 1.0), (None, None, 1.0)))
    require(compare_objectives_v2(two_process, one_process).outcome == 'BETTER',
            'N_3 must dominate N_F and tardiness')

    two_putaway = evaluate_specs(((100.0, 110.0, 1.0), (200.0, 210.0, 1.0), (None, None, 1.0)))
    one_putaway = evaluate_specs(((100.0, 110.0, 1.0), (200.0, None, 1.0), (None, None, 1.0)))
    require(compare_objectives_v2(two_putaway, one_putaway).outcome == 'BETTER',
            'N_F must be the third lexicographic dimension')


def test_raw_numeric_comparison_has_no_five_second_uok_margin() -> None:
    left = evaluate_specs(((100.0, 110.0, 90.0),))
    right = evaluate_specs(((100.0, 110.0, 91.0),))
    require(left.objective.T_w == 10.0 and right.objective.T_w == 9.0, 'fixture tardiness wrong')
    require(compare_objectives_v2(left, right).outcome == 'WORSE',
            'one-second raw difference was incorrectly treated as a tie')
    require(compare_objectives_v2(right, left).outcome == 'BETTER', 'reverse comparison wrong')
    require(compare_objectives_v2(left, left).outcome == 'EQUAL', 'identical key must be EQUAL')


def test_unknown_fail_and_na_never_enter_formal_acceptance() -> None:
    unknown_checks = tuple(
        ConstraintCheck('precedence', 'UNKNOWN', 'missing-evidence')
        if row.name == 'precedence' else row for row in all_pass_checks()
    )
    unknown = evaluate_specs(((100.0, 110.0, 100.0),), checks=unknown_checks)
    require(unknown.constraint_status == 'UNKNOWN' and unknown.rank_key is None,
            'required UNKNOWN entered formal rank')
    require(unknown.diagnostic_rank_key is None, 'non-R3 UNKNOWN produced diagnostic rank')

    failed_checks = tuple(
        ConstraintCheck('precedence', 'FAIL', 'test', 1) if row.name == 'precedence' else row
        for row in all_pass_checks()
    )
    failed = evaluate_specs(((100.0, 110.0, 100.0),), checks=failed_checks)
    require(failed.constraint_status == 'FAIL' and failed.rank_key is None, 'FAIL was accepted')

    optional_na = all_pass_checks() + (ConstraintCheck('site_plc', 'NA', 'fixture', detail='no PLC'),)
    na_ok = evaluate_specs(((100.0, 110.0, 100.0),), checks=optional_na)
    require(na_ok.rank_key is not None, 'justified optional NA should not block full rank')
    optional_na_no_basis = all_pass_checks() + (ConstraintCheck('site_plc', 'NA', 'fixture'),)
    na_bad = evaluate_specs(((100.0, 110.0, 100.0),), checks=optional_na_no_basis)
    require(na_bad.rank_key is None and any('NA_BASIS_MISSING' in row for row in na_bad.ineligibility_reasons),
            'NA without basis did not fail closed')
    required_na = tuple(
        ConstraintCheck(row.name, 'NA', 'fixture', detail='not applicable')
        if row.name == 'inventory_ledger' else row for row in all_pass_checks()
    )
    require(evaluate_specs(((100.0, 110.0, 100.0),), checks=required_na).rank_key is None,
            'required NA entered formal rank')


def test_no_r3_scope_six_dimensional_diagnostic_and_putaway_gate() -> None:
    no_r3_checks = tuple(
        ConstraintCheck(row.name, 'UNKNOWN', 'no-r3')
        if row.name in {'battery_reserve', 'charging_capacity'} else row
        for row in all_pass_checks()
    )
    result = evaluate_specs(((100.0, 110.0, 100.0),), checks=no_r3_checks, cost_status='UNKNOWN')
    require(result.evaluation_scope == 'SCOPED_DIAGNOSTIC' and result.rank_key is None,
            'no-r3 was incorrectly FULL')
    require(result.diagnostic_rank_key is not None and len(result.diagnostic_rank_key) == 6,
            'no-r3 six-dimensional diagnostic missing')
    require(result.diagnostics['diagnostic_exclusions'] == ['C_ext'], 'cost exclusion not explicit')
    same = evaluate_specs(((100.0, 110.0, 100.0),), checks=no_r3_checks, cost_status='UNKNOWN')
    require(compare_objectives_v2(result, same, diagnostic=True).outcome == 'EQUAL',
            'diagnostic keys with same provenance should compare')
    unobserved = evaluate_specs(((100.0, 110.0, 100.0),), checks=no_r3_checks,
                                cost_status='UNKNOWN', putaway_observed=False)
    require(unobserved.rank_key is None and unobserved.diagnostic_rank_key is None,
            'unobserved putaway produced a rank')
    require(unobserved.objective.N_F is None, 'unobserved N_F was converted to zero')
    external_only = evaluate_specs(((100.0, 110.0, 100.0),), cost_status='UNKNOWN')
    require(external_only.constraint_status == 'PASS'
            and external_only.evaluation_scope == 'SCOPED_DIAGNOSTIC'
            and external_only.rank_key is None and external_only.diagnostic_rank_key is not None,
            'external-cost-only missing evidence did not produce scoped six-dimensional diagnostic')


def test_incomparable_provenance_and_source_mapping_fail_closed() -> None:
    left = evaluate_specs(((100.0, 110.0, 100.0),))
    different_cohort = evaluate_specs(((100.0, 110.0, 100.0), (200.0, 210.0, 100.0)))
    comparison = compare_objectives_v2(left, different_cohort)
    require(comparison.outcome == 'INCOMPARABLE'
            and 'ORDER_SET_OR_DENOMINATOR_MISMATCH' in comparison.reasons,
            'different order cohorts compared')
    different_window = evaluate_specs(((100.0, 110.0, 100.0),), horizon=21000.0)
    require(compare_objectives_v2(left, different_window).outcome == 'INCOMPARABLE',
            'different horizons compared')

    snapshot = ObjectiveSnapshot(
        1, HORIZON, HORIZON,
        orders=(OrderObservation('A', 0.0, 100.0, 100.0, shop_entry_s=0.0),),
        external_cost=1.0, external_cost_status='OBSERVED', source='correct',
        constraint_checks=all_pass_checks(),
    )
    mismatched_clock = OrderClockInput('A', 0.0, 0.0, 101.0, 110.0)
    mismatch = evaluate_objective_v2(snapshot, (mismatched_clock,), window=WINDOW)
    require(mismatch.rank_key is None
            and any('ASSEMBLY_SOURCE_MISMATCH' in row for row in mismatch.ineligibility_reasons),
            'source mapping mismatch failed open')
    unrelated = ObjectiveSnapshot(
        2, HORIZON, HORIZON,
        orders=(OrderObservation('B', 0.0, 100.0, 100.0, shop_entry_s=0.0),),
        external_cost=99.0, external_cost_status='OBSERVED', source='other',
        constraint_checks=all_pass_checks(),
    )
    wrong_v1 = GlobalObjectiveEvaluator.evaluate(unrelated)
    good_clock = OrderClockInput('A', 0.0, 0.0, 100.0, 110.0)
    wrong_source = evaluate_objective_v2(snapshot, (good_clock,), window=WINDOW, v1_result=wrong_v1)
    require(wrong_source.rank_key is None and 'V1_RESULT_SOURCE_MISMATCH' in wrong_source.ineligibility_reasons,
            'foreign V1 result was accepted')
