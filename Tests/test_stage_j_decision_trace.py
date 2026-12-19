"""Opt-in RF-MARS decision traces on the real UOK/H7 dispatch path."""
from __future__ import annotations

import random

import pytest

from amr_sched.algorithms.uok_rh import UokRhConfig
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.rf_mars_engine import (
    _DECISION_TRACE_PLAN,
    _select_decision_trace,
    capture_decision_trace,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _driver(*, max_evals: int = 16) -> _Physical9PartDriver:
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    return _Physical9PartDriver(
        load_scenario('Workshop-F-100v2'), workload,
        Physical9PartConfig(
            timing_profile='F1_default', fleet_size=4, horizon_s=15000,
            physical_policy='uok_rh',
            uok_rh_config=UokRhConfig(
                deterministic_budget=True, max_evals=max_evals,
                enable_bay_guidance=False,
            ),
        ),
    )


def _actions(engine) -> tuple:
    return tuple(
        row for row in engine.event_log
        if len(row) > 1 and row[1] in {'assigned', 'picked', 'delivered'}
    )


def _selection_fields() -> dict:
    return {
        'decision_id': 'D', 'parent_decision_id': None, 'revision': 0,
        'source': 'test', 'selected': ((1, 2),), 'winner': ((1, 2),),
        'committed': False, 'realized': None, 'fallback': False,
        'reason': 'TEST', 'information_cutoff_s': 0.0,
    }


def test_trace_off_real_path_has_no_instance_field_or_plan_schema() -> None:
    driver = _driver()
    engine = driver.engine
    before_keys = set(vars(engine))
    engine._advance_to(20)
    require(not any('decision_trace' in key for key in vars(engine)), 'default engine acquired trace state')
    require(set(vars(engine)) == before_keys, 'default trace hook changed engine instance schema')
    require(_DECISION_TRACE_PLAN.get() is None, 'default path left pending trace context')
    require(engine._latency_plan is None, 'immediate test unexpectedly acquired a delayed plan')
    require('decision_trace' not in repr(vars(engine)), 'off engine state acquired trace payload')


def test_trace_on_records_h7_candidate_winner_and_real_apply_separately() -> None:
    driver = _driver()
    rows = []
    with capture_decision_trace(rows.append):
        driver.engine._advance_to(20)
    selected = [row for row in rows if row.phase == 'SELECTED']
    applied = [row for row in rows if row.phase == 'APPLIED']
    require(selected and applied, f'missing real-path traces: {rows}')
    require(all(not row.committed and row.realized is None for row in selected),
            'solver selection was mislabeled committed/realized')
    require(all(row.committed and row.realized is None for row in applied),
            'real assignment was not committed, or was fabricated as realized')
    require(selected[0].incumbent and selected[0].candidate and selected[0].winner,
            'H7/UOK/winner evidence missing')
    require(applied[0].metadata['committed_pairs'], 'actual committed pairs missing')
    require(driver.engine._uok_metrics['solves'] == 1, 'trace triggered an extra solve')


def test_fallback_trace_retains_incumbent_and_does_not_claim_candidate_commit() -> None:
    driver = _driver(max_evals=0)
    rows = []
    with capture_decision_trace(rows.append):
        driver.engine._advance_to(20)
    selected = next(row for row in rows if row.phase == 'SELECTED')
    require(selected.fallback and selected.selected == selected.incumbent == selected.winner,
            f'fallback did not return exact H7 incumbent: {selected}')
    require(not selected.committed and selected.realized is None, 'fallback selection overclaimed execution')
    applied = next(row for row in rows if row.phase == 'APPLIED')
    require(applied.fallback and applied.committed and applied.realized is None,
            'actual incumbent apply/fallback evidence drifted')


def test_failed_assignment_emits_no_success_or_realized_trace() -> None:
    driver = _driver()
    driver.engine._assign = lambda agent, job: False
    rows = []
    with capture_decision_trace(rows.append):
        driver.engine._advance_to(20)
    failures = [row for row in rows if row.phase == 'COMMIT_FAILED']
    require(failures and all(not row.committed and row.realized is None for row in failures),
            f'failed transaction trace: {rows}')
    require(not any(row.phase == 'APPLIED' for row in rows), 'failed assignment emitted success trace')
    require(failures[0].metadata['failed_pairs'], 'failed pair evidence missing')
    require(driver.engine.pending, 'failed test fixture unexpectedly emptied pending jobs')


def test_nested_capture_exception_cleanup_and_consecutive_isolation() -> None:
    outer, inner = [], []
    with capture_decision_trace(outer.append):
        _select_decision_trace(**_selection_fields())
        with pytest.raises(RuntimeError, match='injected'):
            with capture_decision_trace(inner.append):
                _select_decision_trace(**_selection_fields())
                raise RuntimeError('injected')
        _select_decision_trace(**_selection_fields())
    require(len(outer) == 2 and len(inner) == 1, 'nested sink restoration failed')
    require(_select_decision_trace(**_selection_fields()) is None, 'exception leaked active sink')

    first, second = [], []
    with capture_decision_trace(first.append):
        _driver().engine._advance_to(20)
    first_count = len(first)
    with capture_decision_trace(second.append):
        _driver().engine._advance_to(20)
    require(len(first) == first_count and second and first is not second,
            'consecutive runs shared trace state')


def test_trace_on_off_actions_checkpoint_and_rng_are_compatible() -> None:
    off = _driver()
    random.seed(7717)
    off.engine._advance_to(20)
    off_rng = random.getstate()

    on = _driver()
    rows = []
    random.seed(7717)
    with capture_decision_trace(rows.append):
        on.engine._advance_to(20)
    on_rng = random.getstate()

    require(_actions(off.engine) == _actions(on.engine), 'trace changed real dispatch actions')
    require(off.engine.research_kpis() == on.engine.research_kpis(), 'trace changed production KPIs')
    require(off.engine._uok_metrics == on.engine._uok_metrics, 'trace changed solver metrics')
    require(off_rng == on_rng, 'trace consumed the relevant random stream')
    require(rows, 'on control did not capture')


def _checkpoint_session(session_id: str) -> UnifiedSession:
    return UnifiedSession.from_preset(
        session_id, 'railway03_slp', preset='M2-Ext-Unified',
        workload=make_workload(
            17101, waves=1, wagons_per_wave=2, wave_period_s=1200, release_jitter_s=0,
        ),
        config=RunConfig(seed=17101, fleet_size=6, horizon_s=7200),
        tick_s=600, wall_clock=lambda: 0, frame_retention=1,
        deterministic_v400_budget=True, unified_coord_mode='uok_rh',
        uok_max_evals=12,
        uok_rh_config=UokRhConfig(deterministic_budget=True, max_evals=12),
    )


def test_native_checkpoint_schema_and_restore_remain_compatible_off_and_on() -> None:
    checkpoints = []
    for enabled in (False, True):
        session = _checkpoint_session(f'j1-checkpoint-{enabled}')
        rows = []
        if enabled:
            with capture_decision_trace(rows.append):
                session.step_to(1200)
        else:
            session.step_to(1200)
        checkpoint = session.checkpoint()
        require('decision_trace' not in repr(checkpoint.engine.model), 'checkpoint acquired trace-only state')
        checkpoints.append(checkpoint)
        session.run()
        expected = session._engine.research_kpis()
        session.restore(checkpoint)
        session.run()
        require(session._engine.research_kpis() == expected, f'checkpoint restore diverged: {enabled}')
        require(bool(rows) == enabled, 'trace enablement control failed')
    require(set(checkpoints[0].engine.model) == set(checkpoints[1].engine.model),
            'on/off checkpoint schema differs')


def test_capture_rejects_non_callable_sink() -> None:
    with pytest.raises(TypeError, match='callable'):
        with capture_decision_trace([]):
            pass
