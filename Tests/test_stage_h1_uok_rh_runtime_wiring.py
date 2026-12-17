"""Stage H1/H2 runtime wiring verification for UOK-RH, ablations, J-MULTI baselines, and delay-matched H7.

Uses explicit require() checks so every invariant remains active under `python -O`.
"""
from __future__ import annotations

import pytest

from amr_sched.algorithms.uok_rh import PrefixAction, UokRhConfig, UokRhSolution
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.rf_mars_engine import T4_BATCHED


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _make_session(
    session_id: str,
    *,
    mode: str | None = None,
    seed: int = 17101,
    horizon_s: int = 7200,
    fleet_size: int = 6,
    uok_budget_ms: float = 40.0,
    uok_max_evals: int = 24,
    uok_rh_config=None,
    decision_latency_mode: str = 'zero',
    decision_latency_s: float = 0.0,
    wagons_per_wave: int = 2,
    extra_kwargs: dict | None = None,
) -> UnifiedSession:
    workload = make_workload(
        seed,
        waves=1,
        wagons_per_wave=wagons_per_wave,
        wave_period_s=1200,
        release_jitter_s=0,
    )
    kwargs = dict(
        preset='M2-Ext-Unified',
        workload=workload,
        config=RunConfig(seed=seed, fleet_size=fleet_size, horizon_s=horizon_s),
        tick_s=600,
        wall_clock=lambda: 0,
        frame_retention=1,
        deterministic_v400_budget=True,
        uok_budget_ms=uok_budget_ms,
        uok_max_evals=uok_max_evals,
        uok_rh_config=uok_rh_config,
        decision_latency_mode=decision_latency_mode,
        decision_latency_s=decision_latency_s,
    )
    if mode is not None:
        kwargs['unified_coord_mode'] = mode
    if extra_kwargs:
        kwargs.update(extra_kwargs)
    return UnifiedSession.from_preset(session_id, 'railway03_slp', **kwargs)


def test_default_m2_ext_unified_backward_compatible() -> None:
    first = _make_session('h1-default-1', mode=None)
    second = _make_session('h1-default-2', mode=None)
    require(first._engine.unified_coord_mode == 'm0_bnb', 'M2-Ext-Unified default mode drifted from m0_bnb')
    first.run()
    second.run()
    e1, e2 = first._engine, second._engine
    require(e1.collisions == 0 and len(e1.monitor.closed) == 0, 'Default M2-Ext-Unified had safety/liveness fault')
    require(
        e1.research_kpis() == e2.research_kpis(),
        'Default M2-Ext-Unified is not repeatable across identical deterministic runs',
    )


def test_uok_rh_all_ablations_and_external_jmulti_modes_run_end_to_end() -> None:
    modes = (
        'uok_rh',
        'uok_rh_det',
        'uok_rh_no_hall',
        'uok_rh_no_val',
        'uok_rh_no_crn',
        'uok_rh_lex',
        'he2022_ma',
        'ren2022_gpso',
    )
    for mode in modes:
        session = _make_session(f'h1-mode-{mode}', mode=mode, uok_max_evals=16)
        eng = session._engine
        if mode.startswith('uok_rh'):
            cfg = eng._uok_rh_epoch_config(mode, 3)
            require(cfg.epoch_index == 3, f'{mode}: epoch_index mismatch')
            if mode == 'uok_rh_det':
                require(cfg.n_search_scenarios == 1 and cfg.n_val_scenarios == 0 and not cfg.enable_validation_gate,
                        'uok_rh_det preset mismatch')
            elif mode == 'uok_rh_no_hall':
                require(not cfg.enable_hall_opportunity_price, 'uok_rh_no_hall preset mismatch')
            elif mode == 'uok_rh_no_val':
                require(not cfg.enable_validation_gate and cfg.n_val_scenarios == 0, 'uok_rh_no_val preset mismatch')
            elif mode == 'uok_rh_no_crn':
                require(not cfg.use_crn, 'uok_rh_no_crn preset mismatch')
            elif mode == 'uok_rh_lex':
                require(cfg.objective_variant == 'lex', 'uok_rh_lex preset mismatch')
        session.run()
        require(eng.collisions == 0, f'{mode}: collisions={eng.collisions}')
        require(len(eng.monitor.closed) == 0, f'{mode}: deadlocks={eng.monitor.closed}')
        require(eng._uok_metrics['solves'] > 0, f'{mode}: expected solves > 0')
        telemetry = session.unified_coord_telemetry()
        require(telemetry['mode'] == mode, f'{mode}: telemetry mode mismatch')
        if mode.startswith('uok_rh'):
            require(
                eng._uok_metrics['uok_rh_commits'] + eng._uok_metrics['uok_rh_gate_rejects'] == eng._uok_metrics['solves'],
                f'{mode}: commit+reject accounting mismatch',
            )


def test_uok_rh_fast_exit_0p5ms_matches_h7_m0_bnb() -> None:
    h7 = _make_session('h1-h7-base', mode='m0_bnb')
    fast_uok = _make_session(
        'h1-uok-fast-exit',
        mode='uok_rh',
        uok_rh_config={'budget_ms': 0.5, 'deterministic_budget': False, 'epoch_index': 99},
    )
    h7.run()
    fast_uok.run()
    require(fast_uok._engine._uok_metrics['solves'] > 0, 'Fast-exit UOK-RH recorded zero solves')
    require(fast_uok._engine._uok_metrics['uok_rh_commits'] == 0, 'Fast-exit UOK-RH should never override H7')
    require(
        fast_uok._engine._uok_metrics['uok_rh_last_stop_reason'] == 'FAST_EXIT',
        f"Unexpected fast-exit stop reason: {fast_uok._engine._uok_metrics['uok_rh_last_stop_reason']}",
    )
    require(
        fast_uok._engine.research_kpis() == h7._engine.research_kpis(),
        'Fast-exit 0.5ms UOK-RH diverged from H7_m0_bnb under zero latency',
    )


def test_uok_rh_exact_prefix_order_projection_invariance(monkeypatch: pytest.MonkeyPatch) -> None:
    import amr_sched.algorithms.uok_rh as uok_rh_mod

    session = _make_session(
        'h1-proj-order',
        mode='uok_rh',
        wagons_per_wave=3,
        fleet_size=8,
        extra_kwargs={'traffic_planner_mode': T4_BATCHED},
    )
    eng = session._engine

    def forbid_rebatch(*_args, **_kwargs):
        raise AssertionError('Post-hoc _direction_batches must not re-sort uok_rh PrefixAction.ordered_pairs')

    monkeypatch.setattr(eng, '_direction_batches', forbid_rebatch)

    chosen_order: list[tuple[int, int]] = []
    observed_order: list[tuple[int, int]] = []

    def fake_solve(snap, incumbent: PrefixAction, cfg: UokRhConfig) -> UokRhSolution:
        del snap, cfg
        if len(incumbent.ordered_pairs) >= 2 and not chosen_order:
            reversed_pairs = tuple(reversed(incumbent.ordered_pairs))
            chosen_order.extend(reversed_pairs)
            action = PrefixAction(
                reversed_pairs,
                incumbent.preferred_stations,
                incumbent.bay_ranks,
                incumbent.deferred_jobs,
            )
            return UokRhSolution(
                action=action, improved=True, incumbent_cost=100.0, chosen_cost=90.0,
                search_advantage=10.0, val_advantage=10.0, val_lcb=8.0, evals_used=2,
                candidates_screened=1, candidates_rolled_out=1, solve_ms=0.1,
                stop_reason='PROJECTION_WITNESS', gate_reason='ACCEPTED',
            )
        return UokRhSolution(
            action=incumbent, improved=False, incumbent_cost=100.0, chosen_cost=100.0,
            search_advantage=0.0, val_advantage=0.0, val_lcb=0.0, evals_used=1,
            candidates_screened=0, candidates_rolled_out=0, solve_ms=0.1,
            stop_reason='COMPLETED', gate_reason='NO_CANDIDATES',
        )

    orig_assign = eng._assign

    def recording_assign(agent, job):
        if chosen_order and len(observed_order) < len(chosen_order):
            observed_order.append((agent.id, job.id))
        return orig_assign(agent, job)

    monkeypatch.setattr(uok_rh_mod, 'solve_uok_rh', fake_solve)
    monkeypatch.setattr(eng, '_assign', recording_assign)

    session.step_to(1200)
    require(len(chosen_order) >= 2, f'Expected a multi-pair dispatch frontier, got {chosen_order}')
    require(
        observed_order == chosen_order,
        f'Execution order {observed_order} diverged from PrefixAction.ordered_pairs {chosen_order}',
    )


def test_delay_matched_h7_and_uok_rh_latency_fsm() -> None:
    for mode in ('m0_bnb', 'uok_rh'):
        for lat_mode, lat_s in (('fixed_s', 0.1), ('measured_wall', 0.0)):
            session = _make_session(
                f'h1-lat-{mode}-{lat_mode}',
                mode=mode,
                uok_max_evals=12,
                decision_latency_mode=lat_mode,
                decision_latency_s=lat_s,
            )
            session.run()
            eng = session._engine
            require(eng.collisions == 0, f'{mode}/{lat_mode}: collisions={eng.collisions}')
            require(len(eng.monitor.closed) == 0, f'{mode}/{lat_mode}: deadlocks')
            require(eng._latency_fsm_state == 'IDLE', f'{mode}/{lat_mode}: FSM stuck in {eng._latency_fsm_state}')
            require(eng._latency_metrics['plans_scheduled'] > 0, f'{mode}/{lat_mode}: zero delayed plans scheduled')
            require(eng._latency_metrics['plans_applied'] > 0, f'{mode}/{lat_mode}: zero delayed plans applied')
            require(eng._latency_metrics['total_latency_s'] > 0.0, f'{mode}/{lat_mode}: zero total latency recorded')


def test_checkpoint_restore_with_uok_rh() -> None:
    session = _make_session('h1-ckpt-uok-rh', mode='uok_rh', uok_max_evals=12)
    session.step_to(1200)
    ckpt = session.checkpoint()
    session.run()
    kpis_first = session._engine.research_kpis()
    solves_first = session._engine._uok_metrics['solves']
    session.restore(ckpt)
    session.run()
    kpis_second = session._engine.research_kpis()
    solves_second = session._engine._uok_metrics['solves']
    require(kpis_first == kpis_second, 'Checkpoint/restore diverged under deterministic UOK-RH')
    require(solves_first == solves_second and solves_first > 0, 'UOK-RH solve count diverged after restore')
