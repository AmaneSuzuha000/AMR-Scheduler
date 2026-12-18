"""Stage I calibrated UOK validation-block contracts; no simulator reranking."""
from __future__ import annotations

from dataclasses import replace
from math import isclose

import pytest

import amr_sched.algorithms.uok_rh as uok_rh
from amr_sched.algorithms.unified_shop_model import (
    CausalShopSnapshot,
    CausalTransportLeg,
)
from amr_sched.algorithms.uok_rh import (
    EntityKeyedCRN,
    PrefixAction,
    UokRhConfig,
    _mean_se,
    _student_t_quantile,
    solve_uok_rh,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class _Vehicle:
    components = frozenset({'brake_valve'})


class _FixedCRN(EntityKeyedCRN):
    def __init__(self, **kwargs) -> None:
        super().__init__(17, **kwargs)
        self.calls: list[tuple[int, str, str, int, str]] = []

    def uniform(
        self,
        scenario_idx: int,
        entity_key: str,
        op_id: str,
        occurrence_idx: int = 0,
        rv_kind: str = 'dur',
    ) -> float:
        self.calls.append((scenario_idx, entity_key, op_id, occurrence_idx, rv_kind))
        return 0.25


def _case() -> tuple[CausalShopSnapshot, PrefixAction, PrefixAction]:
    leg = CausalTransportLeg(
        job_id=1,
        wagon_id=1,
        component='brake_valve',
        phase='outbound',
        origin='origin',
        destination='destination',
        released_s=0.0,
        due_s=1000.0,
        eligible_agents=(1, 2),
        empty_time_by_agent={1: 0.0, 2: 0.0},
        loaded_time_by_agent={1: 20.0, 2: 10.0},
        dock_time_by_agent={1: 0.0, 2: 0.0},
        route_intervals_by_agent={},
    )
    snap = CausalShopSnapshot(
        now_s=0.0,
        wagons=(),
        bay_ops=(),
        bay_frontier_s={},
        locked_transports=(),
        decision_transports=(leg,),
        agent_available_s={1: 0.0, 2: 0.0},
        agent_classes={1: _Vehicle(), 2: _Vehicle()},
        inter_job_empty_s={},
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
        calendar_bookings={},
    )
    return snap, PrefixAction(((1, 1),)), PrefixAction(((2, 1),))


def _config(**changes) -> UokRhConfig:
    values = dict(
        deterministic_budget=True,
        n_search_scenarios=1,
        n_val_scenarios=4,
        max_evals=32,
        top_k_finalists=2,
        min_advantage_margin_s=0.0,
        calibrated_validation=True,
        seed=1701,
        epoch_index=3,
    )
    values.update(changes)
    return UokRhConfig(**values)


def test_seeded_legacy_keys_and_complete_antithetic_sources() -> None:
    legacy = EntityKeyedCRN(7727)
    require(legacy.uniform(7, 'wagon:1', 'op:a') == 0.9629945361133985,
            'Legacy duration key changed')
    require(legacy.uniform(7, 'wagon:1', 'op:a', rv_kind='rework') == 0.8167241175303972,
            'Legacy rework key changed')
    require(legacy.duration_multiplier(1, 'wagon:1', 'op:a') == 0.9755088508138604,
            'Legacy duration draw changed')
    namespaced = EntityKeyedCRN(7727, key_namespace='uok-rh-calibrated-validation-v1')
    require(namespaced.uniform(7, 'wagon:1', 'op:a') == 0.23721338995010005,
            'Validation namespace did not domain-separate the key')

    paired = _FixedCRN(antithetic_rework=True, key_namespace='calibrated')
    paired.duration_multiplier(1, 'wagon:1', 'op:a')
    paired.duration_multiplier(2, 'wagon:1', 'op:a')
    require([row[0] for row in paired.calls] == [0, 0],
            'Plus/minus durations did not share a pair key')
    paired.calls.clear()
    plus = paired.rework_triggered(1, 1, 'wheelset', 0.5)
    minus = paired.rework_triggered(2, 1, 'wheelset', 0.5)
    require(plus and not minus, 'Rework plus/minus draws were not antithetic')
    require([row[0] for row in paired.calls] == [0, 0]
            and {row[-1] for row in paired.calls} == {'rework'},
            'Rework did not use its own paired key family')

    unpaired = _FixedCRN()
    require(unpaired.rework_triggered(1, 1, 'wheelset', 0.5)
            and unpaired.rework_triggered(2, 1, 'wheelset', 0.5),
            'Default rework behavior was not preserved')
    require([row[0] for row in unpaired.calls] == [1, 2],
            'Default rework scenario keys changed')


def test_student_t_reference_and_block_mean_se() -> None:
    require(isclose(_student_t_quantile(0.975, 1), 12.706204736174658, abs_tol=1e-12),
            'Cauchy/one-df t quantile drifted')
    require(isclose(_student_t_quantile(0.975, 2), 4.302652729749275, abs_tol=1e-12),
            'Two-df t quantile drifted')
    mean, se = _mean_se((1.0, 3.0))
    require(mean == 2.0 and se == 1.0, 'Independent block mean/SE formula is incorrect')
    require(isclose(mean - _student_t_quantile(0.975, 1) * se,
                    -10.706204736174658, abs_tol=1e-12),
            'Analytic two-block confidence bound is incorrect')


def test_complete_calibrated_blocks_accept_deterministic_improvement() -> None:
    snap, incumbent, challenger = _case()
    solution = solve_uok_rh(snap, incumbent, _config())
    require(solution.improved and solution.action == challenger,
            f'Complete positive blocks were rejected: {solution}')
    require(solution.evals_used == 11 and solution.val_evals_used == 8,
            f'Unexpected total/validation evaluations: {solution}')
    require(solution.val_n_blocks == 2 and solution.val_block_means == (0.5, 0.5),
            f'Validation did not average plus/minus pairs into blocks: {solution}')
    require(solution.val_advantage == 0.5 and solution.val_se == 0.0
            and solution.val_lcb == 0.5 and solution.val_ci_valid,
            f'Analytic zero-variance CI mismatch: {solution}')
    require(solution.val_stop_reason == 'COMPLETED'
            and solution.val_inference == 'STUDENT_T_CI',
            f'Validation diagnostics are incomplete: {solution}')


def test_odd_insufficient_and_incomplete_validation_fail_closed() -> None:
    snap, incumbent, _ = _case()
    for count, gate, stop in (
        (3, 'VALIDATION_ODD', 'ODD_SCENARIO_COUNT'),
        (2, 'VALIDATION_INSUFFICIENT', 'INSUFFICIENT_BLOCKS'),
    ):
        solution = solve_uok_rh(snap, incumbent, _config(n_val_scenarios=count))
        require(not solution.improved and solution.action == incumbent,
                f'{gate} leaked a challenger')
        require(solution.gate_reason == gate and solution.val_stop_reason == stop,
                f'{gate} diagnostics mismatch: {solution}')
        require(solution.evals_used == 3 and solution.val_evals_used == 0
                and solution.val_n_blocks == 0 and not solution.val_ci_valid,
                f'{gate} consumed invalid inference samples: {solution}')

    partial = solve_uok_rh(snap, incumbent, _config(max_evals=9))
    require(not partial.improved and partial.action == incumbent,
            'An incomplete second block leaked a challenger')
    require(partial.gate_reason == 'VALIDATION_INCOMPLETE'
            and partial.stop_reason == partial.val_stop_reason == 'MAX_EVALS',
            f'Incomplete stop reasons mismatch: {partial}')
    require(partial.evals_used == 7 and partial.val_evals_used == 4
            and partial.val_n_blocks == 1 and partial.val_block_means == (0.5,),
            f'Partial block accounting mismatch: {partial}')
    require(not partial.val_ci_valid and partial.val_lcb == 0.0,
            'Partial validation acquired a formal CI')

    no_block = solve_uok_rh(snap, incumbent, _config(max_evals=5))
    require(no_block.evals_used == 3 and no_block.val_evals_used == 0
            and no_block.val_n_blocks == 0 and not no_block.improved,
            f'Insufficient budget started a block: {no_block}')


def test_validation_cannot_leak_into_search_or_rerank_challenger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snap, incumbent, challenger = _case()
    cfg = _config(n_search_scenarios=3, use_crn=False)
    control = solve_uok_rh(snap, incumbent, cfg)
    calls: list[tuple[int, int, str, int, PrefixAction]] = []
    real_rollout = uok_rh.rollout_prefix_action

    def recording_rollout(snapshot, action, *, crn, scenario_idx, **kwargs):
        calls.append((scenario_idx, crn.master_seed, crn.key_namespace, id(crn), action))
        return real_rollout(snapshot, action, crn=crn, scenario_idx=scenario_idx, **kwargs)

    monkeypatch.setattr(uok_rh, 'rollout_prefix_action', recording_rollout)
    observed = solve_uok_rh(snap, incumbent, cfg)
    require(observed.action == control.action == challenger
            and observed.search_advantage == control.search_advantage,
            'Validation sampling changed search score or ordering')
    validation = [row for row in calls if row[2] == 'uok-rh-calibrated-validation-v1']
    require(len(validation) == 8 and {row[0] for row in validation} == {1, 2, 3, 4},
            f'Unexpected validation stream: {validation}')
    require(all(row[0] == 0 or row[2] == '' for row in calls if row not in validation),
            'Search rollout acquired the validation namespace')
    for scenario in (1, 2, 3, 4):
        block = [row for row in validation if row[0] == scenario]
        require([row[4] for row in block] == [incumbent, challenger],
                f'Validation did not freeze matched incumbent/challenger keys: {block}')
        require(len({row[3] for row in block}) == 1,
                f'Incumbent and challenger used different CRN objects: {block}')
    require(all(row[1] != cfg.seed + 1000003 * cfg.epoch_index for row in validation),
            'Validation and common-search master seeds were not separated')


def test_legacy_validation_stream_and_diagnostics_remain_exact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snap, incumbent, challenger = _case()
    scenarios: list[int] = []
    real_rollout = uok_rh.rollout_prefix_action

    def recording_rollout(snapshot, action, *, crn, scenario_idx, **kwargs):
        if crn.key_namespace == '':
            scenarios.append(scenario_idx)
        return real_rollout(snapshot, action, crn=crn, scenario_idx=scenario_idx, **kwargs)

    monkeypatch.setattr(uok_rh, 'rollout_prefix_action', recording_rollout)
    solution = solve_uok_rh(snap, incumbent, _config(calibrated_validation=False))
    require(solution.improved and solution.action == challenger
            and solution.gate_reason == 'ACCEPTED',
            'Legacy deterministic validation result changed')
    require(scenarios[-8:] == [1000, 1000, 1001, 1001, 1002, 1002, 1003, 1003],
            f'Legacy validation scenarios changed: {scenarios}')
    require(solution.val_advantage == solution.val_lcb == 0.5
            and solution.val_n_blocks == solution.val_evals_used == 0
            and solution.val_stop_reason == solution.val_inference == 'NOT_RUN'
            and not solution.val_ci_valid,
            'Legacy heuristic validation acquired calibrated diagnostics')


def test_calibrated_flag_without_validation_remains_heuristic() -> None:
    snap, incumbent, challenger = _case()
    for cfg in (
        _config(enable_validation_gate=False),
        _config(n_val_scenarios=0),
    ):
        solution = solve_uok_rh(snap, incumbent, cfg)
        require(solution.improved and solution.action == challenger,
                'Search-only heuristic fallback stopped working')
        require(solution.val_n_blocks == 0 and solution.val_evals_used == 0
                and solution.val_stop_reason == solution.val_inference == 'NOT_RUN'
                and not solution.val_ci_valid,
                f'Heuristic gate acquired formal-inference diagnostics: {solution}')


def test_validation_confidence_is_explicitly_guarded() -> None:
    for confidence in (0.0, 1.0, float('nan'), float('inf')):
        with pytest.raises(ValueError, match='validation_confidence'):
            _config(validation_confidence=confidence)
    require(not replace(_config(), calibrated_validation=False).calibrated_validation,
            'Legacy opt-out replacement failed')
    require(not UokRhConfig().calibrated_validation,
            'Calibrated validation must remain opt-in')
