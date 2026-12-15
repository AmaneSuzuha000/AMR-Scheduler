"""Stage C+D mathematical, adversarial, noninterference and runtime tests.

Uses an explicit ``check()`` helper so every invariant stays enforced under
both ``python -B`` and ``python -O -B``.
"""
from __future__ import annotations

from dataclasses import replace
from itertools import permutations
from math import isfinite
from random import Random

import pytest

from amr_sched.algorithms.unified_dual_coord import (
    DualPriceConfig,
    JointMatchEdge,
    UnifiedCoordConfig,
    compute_marginal_production_value,
    evaluate_batch_surrogate,
    score_bay_queue_wagon,
    solve_lexicographic_joint_match,
    traversal_congestion_toll,
    update_dual_prices,
    validate_and_commit_fast_tx,
)
from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.cvcr.commitment import TIER_EXECUTING_HARD
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import execution_frontier_digest
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from tools.benchmark_r2_m4_paired import RECIPES, exogenous_tape


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _mini_workload(seed: int = 11021, count: int = 4) -> Workload:
    base = make_workload(seed, waves=count, wagons_per_wave=1, wave_period_s=360, release_jitter_s=15)
    return Workload(base.wagons[:count])


def test_dual_pricing_dynamic_range_decay_and_exact_overlap():
    cfg = DualPriceConfig()
    # 1. Saturated committed lane (u=1, q=0) converges to (0.25/0.15)*0.30 = 0.50.
    field = None
    for step in range(80):
        field = update_dual_prices(
            field, {'lane:A': [(0.0, 30.0, 'occ')]}, {}, now_s=0.0, cfg=cfg,
        )
    check(field is not None and abs(field.prices[('lane:A', 0)] - 0.50) < 1e-3,
          f'expected stationary u=1,q=0 price ~0.50, got {field.prices.get(("lane:A", 0))}')

    # 2. Severe excess demand (u=1, q=100) approaches (0.25/0.15)*(0.30 + 0.70*100/101) ~= 1.655.
    field_q = None
    for _ in range(80):
        field_q = update_dual_prices(
            field_q, {'lane:A': [(0.0, 30.0, 'occ')]}, {('lane:A', 0): 3000.0}, now_s=0.0, cfg=cfg,
        )
    p_severe = field_q.prices[('lane:A', 0)]
    check(1.55 < p_severe < 1.70, f'expected severe-demand stationary price ~1.655, got {p_severe}')

    # 3. Exponential decay unwinds prices when congestion clears and prunes expired bins.
    decayed = field_q
    for _ in range(120):
        decayed = update_dual_prices(decayed, {}, {}, now_s=0.0, cfg=cfg)
    check(decayed.prices.get(('lane:A', 0), 0.0) < 1e-5, 'price failed to unwind under decay')
    pruned = update_dual_prices(field_q, {}, {}, now_s=30.0, cfg=cfg)
    check(('lane:A', 0) not in pruned.prices, 'expired bin (k=0 at now=30) was not pruned')

    # 4. Exact traversal overlap billing: 2 s transit pays 2 * price, NOT 30 * price.
    toll, clipped = traversal_congestion_toll(
        [(4.0, 6.0, ('lane:A',))], field_q, cap_s=45.0, bin_s=30,
    )
    check(not clipped and abs(toll - 2.0 * p_severe) < 1e-6,
          f'expected exact 2s overlap toll {2.0 * p_severe}, got {toll}')
    capped, was_clipped = traversal_congestion_toll(
        [(0.0, 30.0, ('lane:A',))], field_q, cap_s=10.0, bin_s=30,
    )
    check(was_clipped and abs(capped - 10.0) < 1e-9, 'toll cap failed')


def test_lexicographic_matcher_exact_optimality_aging_and_displacement_guard():
    cfg = UnifiedCoordConfig(d50_s=100.0, disp_total_ratio=1.0, disp_trip_ratio=0.50, aged_threshold_s=420.0)
    rng = Random(20261216)

    # Brute-force exactness check across 10 random bipartite instances with negative joint costs and aged jobs.
    for trial in range(10):
        n_agents = rng.randint(3, 4)
        n_jobs = rng.randint(4, 5)
        edges = []
        aged_flags = {j: (rng.random() < 0.35) for j in range(n_jobs)}
        job_ages = {j: (500.0 + 30.0 * rng.randint(0, 5) if aged_flags[j] else 60.0) for j in range(n_jobs)}
        for a in range(n_agents):
            for j in range(n_jobs):
                if rng.random() < 0.72:
                    edges.append(JointMatchEdge(
                        agent_id=a, job_id=j,
                        self_cost_s=round(rng.uniform(20.0, 120.0), 3),
                        empty_travel_s=round(rng.uniform(5.0, 20.0), 3),
                        congestion_toll_s=round(rng.uniform(0.0, 25.0), 3),
                        production_relief_s=round(rng.uniform(0.0, 95.0), 3),
                        job_age_s=job_ages[j],
                        job_released_s=1000.0 - job_ages[j],
                    ))
        if not edges:
            continue
        outcome = solve_lexicographic_joint_match(
            edges, cfg=UnifiedCoordConfig(d50_s=1000.0, disp_total_ratio=10.0, disp_trip_ratio=10.0),
            enable_pricing=True, enable_relief=True,
        )
        edge_map = {(e.agent_id, e.job_id): e for e in edges}
        agents = sorted({e.agent_id for e in edges})
        jobs = sorted({e.job_id for e in edges})

        # Enumerate all matchings on this tiny instance to find brute-force exact lexicographic optimum.
        best_key = None
        def dfs(idx, used_jobs, chosen):
            nonlocal best_key
            if idx == len(agents):
                k = len(chosen)
                aged_matched = sorted(
                    [edge_map[p].job_age_s for p in chosen if edge_map[p].job_age_s >= 420.0],
                    reverse=True,
                )
                jcost = sum(
                    edge_map[p].self_cost_s + edge_map[p].congestion_toll_s - edge_map[p].production_relief_s
                    for p in chosen
                )
                key = (-k, -len(aged_matched), tuple(-v for v in aged_matched), jcost)
                if best_key is None or key < best_key:
                    best_key = key
                return
            a = agents[idx]
            dfs(idx + 1, used_jobs, chosen)
            for j in jobs:
                if (a, j) in edge_map and j not in used_jobs:
                    used_jobs.add(j)
                    chosen.append((a, j))
                    dfs(idx + 1, used_jobs, chosen)
                    chosen.pop()
                    used_jobs.remove(j)

        dfs(0, set(), [])
        sol_pairs = list(outcome.selected.items())
        sol_aged = sorted(
            [edge_map[p].job_age_s for p in sol_pairs if edge_map[p].job_age_s >= 420.0],
            reverse=True,
        )
        sol_cost = sum(
            edge_map[p].self_cost_s + edge_map[p].congestion_toll_s - edge_map[p].production_relief_s
            for p in sol_pairs
        )
        check(outcome.cardinality == -best_key[0], f'trial {trial}: cardinality mismatch')
        check(len(sol_aged) == -best_key[1], f'trial {trial}: aged count mismatch')
        check(tuple(-v for v in sol_aged) == best_key[2], f'trial {trial}: oldest-aged priority mismatch')
        check(abs(sol_cost - best_key[3]) < 1e-6, f'trial {trial}: min joint cost mismatch {sol_cost} vs {best_key[3]}')
        check(outcome.selection_competition == (len(jobs) > outcome.cardinality), 'selection_competition flag wrong')

    # Explicit displacement guard fallback test: joint wants far agent (empty=95 vs 10; B_trip=50 -> fallback).
    disp_edges = (
        JointMatchEdge(0, 10, self_cost_s=40.0, empty_travel_s=10.0, congestion_toll_s=40.0, production_relief_s=0.0),
        JointMatchEdge(1, 10, self_cost_s=50.0, empty_travel_s=95.0, congestion_toll_s=0.0, production_relief_s=0.0),
    )
    guarded = solve_lexicographic_joint_match(disp_edges, cfg=cfg, enable_pricing=True, enable_relief=True)
    check(guarded.displacement_fallback is True, 'displacement guard failed to trigger fallback')
    check(guarded.selected == guarded.reference == {0: 10}, f'expected fallback to M0, got {guarded.selected}')

    # Exact integer SSP stress test: large cost range + aged mandatory jobs + near-tie floats
    # (guards against float64 Johnson-potential cancellation infinite loops).
    stress_edges = [
        JointMatchEdge(
            agent_id=a, job_id=j,
            self_cost_s=1e5 * (a == 0 and j == 0) + 0.1 * (a + 1) + 1e-6 * ((a * 7 + j * 13) % 5),
            empty_travel_s=5.0,
            congestion_toll_s=0.3333333 * ((a + j) % 3),
            production_relief_s=45.1234567 if j < 6 else 0.0,
            job_age_s=600.0 + j if j < 4 else 10.0,
            job_released_s=0.0,
        )
        for a in range(12) for j in range(14)
    ]
    stress_out = solve_lexicographic_joint_match(
        stress_edges, cfg=UnifiedCoordConfig(d50_s=1000.0, disp_total_ratio=10.0, disp_trip_ratio=10.0),
        enable_pricing=True, enable_relief=True,
    )
    check(stress_out.cardinality == 12 and stress_out.aged_matched == 4, 'stress SSP failed cardinality/aged invariant')
    check({0, 1, 2, 3}.issubset(stress_out.selected.values()), 'stress SSP missed mandatory aged jobs')


def test_surrogate_nondegeneracy_and_fast_tx_adversarial_rejections():
    # 1. Reordering contending jobs strictly changes F_t(P) (non-degenerate).
    job_meta = {
        1: {'shared_keys': ('dest:B1',), 'service_hold_s': 60.0, 'remaining_s': 100.0,
            'weight': 3.0, 'due_s': 150.0, 'min_self_cost_s': 30.0},
        2: {'shared_keys': ('dest:B1',), 'service_hold_s': 60.0, 'remaining_s': 100.0,
            'weight': 1.0, 'due_s': 5000.0, 'min_self_cost_s': 30.0},
    }
    sc = {(0, 1): 30.0, (1, 2): 30.0}
    f_bad_order = evaluate_batch_surrogate([(1, 2), (0, 1)], job_meta, sc, {}, now_s=100.0)
    f_good_order = evaluate_batch_surrogate([(0, 1), (1, 2)], job_meta, sc, {}, now_s=100.0)
    check(f_good_order < f_bad_order - 100.0,
          f'surrogate must strictly reward urgent job first: good={f_good_order}, bad={f_bad_order}')

    # 2. Common-cohort selection favors picking urgent tardy job over slack job.
    cohort = (1, 2)
    f_pick_slack = evaluate_batch_surrogate([(1, 2)], job_meta, sc, {}, now_s=100.0, cohort_jobs=cohort)
    f_pick_urgent = evaluate_batch_surrogate([(0, 1)], job_meta, sc, {}, now_s=100.0, cohort_jobs=cohort)
    check(f_pick_urgent < f_pick_slack - 100.0,
          f'common-cohort surrogate failed to reward urgent selection: urgent={f_pick_urgent}, slack={f_pick_slack}')

    # 3. Adversarial rejections & rollback integrity on a real live engine snapshot.
    session = UnifiedSession.from_preset(
        'stage-cd-tx', 'railway03_slp', preset='M2-Ext', workload=_mini_workload(11021, 3),
        config=RunConfig(seed=11021, fleet_size=19, horizon_s=3600), tick_s=600, frame_retention=1,
        enable_r3_runtime=True, physical_feedback=True, reservation_backend='native',
        station_priority_mode='dual_critical_path', unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True,
    )
    engine = session._engine
    # Run until at least one pending job or step cleanly to create live state.
    session.run(120)
    epoch = engine.calendar.epoch
    tick = engine.now
    digest = execution_frontier_digest(engine)
    stats_before_commits = int(engine._unified_tx_stats.get('tx_committed', 0))

    r_stale_e = validate_and_commit_fast_tx(
        engine, (), (), snapshot_epoch=epoch + 1, snapshot_tick=tick, frontier_digest=digest,
        job_meta={}, self_costs={}, tolls={},
    )
    check(not r_stale_e.accepted and r_stale_e.reason == 'stale_epoch', f'expected stale_epoch, got {r_stale_e}')

    r_stale_t = validate_and_commit_fast_tx(
        engine, (), (), snapshot_epoch=epoch, snapshot_tick=tick + 1.0, frontier_digest=digest,
        job_meta={}, self_costs={}, tolls={},
    )
    check(not r_stale_t.accepted and r_stale_t.reason == 'stale_tick', f'expected stale_tick, got {r_stale_t}')

    r_drift = validate_and_commit_fast_tx(
        engine, (), (), snapshot_epoch=epoch, snapshot_tick=tick, frontier_digest='wrong-digest',
        job_meta={}, self_costs={}, tolls={},
    )
    check(not r_drift.accepted and r_drift.reason == 'frontier_drift', f'expected frontier_drift, got {r_drift}')

    r_noop = validate_and_commit_fast_tx(
        engine, (), (), snapshot_epoch=epoch, snapshot_tick=tick, frontier_digest=digest,
        job_meta={}, self_costs={}, tolls={},
    )
    check(not r_noop.accepted and r_noop.reason == 'noop', f'expected noop, got {r_noop}')

    r_infeas = validate_and_commit_fast_tx(
        engine, (), ((9999, 9999),), snapshot_epoch=epoch, snapshot_tick=tick, frontier_digest=digest,
        job_meta={}, self_costs={}, tolls={},
    )
    check(not r_infeas.accepted and r_infeas.reason == 'infeasible_candidate',
          f'expected infeasible_candidate, got {r_infeas}')

    # Hard-tier violation test with a synthetic pending job locked as executing hard.
    if engine.jobs:
        locked_job = engine.jobs[0]
        was_pending = locked_job.id in engine.pending
        orig_tier = engine.commitment_guard.job_tier
        try:
            engine.pending[locked_job.id] = locked_job
            engine.commitment_guard.job_tier = lambda eng, j, *a, **kw: TIER_EXECUTING_HARD
            r_hard = validate_and_commit_fast_tx(
                engine, (), ((0, locked_job.id),), snapshot_epoch=epoch, snapshot_tick=tick,
                frontier_digest=execution_frontier_digest(engine), job_meta={}, self_costs={}, tolls={},
            )
            check(not r_hard.accepted and r_hard.reason == 'hard_tier_violation',
                  f'expected hard_tier_violation, got {r_hard}')
        finally:
            engine.commitment_guard.job_tier = orig_tier
            if not was_pending:
                engine.pending.pop(locked_job.id, None)

    check(int(engine._unified_tx_stats.get('tx_committed', 0)) == stats_before_commits,
          'rejected transactions must not increment tx_committed')
    check(engine.calendar.epoch == epoch, 'rejected transactions mutated calendar epoch')


def test_bay_scoring_identity_and_end_to_end_arms_and_noninterference():
    # Identical unpriced bay scoring contract.
    ctx = {'wagon_id': 3, 'due_s': 2000.0, 'tardiness_weight': 2.0, 'remaining_machine_path_s': 600.0,
           'due_date_slack_s': 400.0, 'on_critical_branch': True, 'last_missing_kitting_branch': False}
    s_unpriced_a = score_bay_queue_wagon(ctx, downstream_congestion_s=0.0, enable_pricing=False)
    s_unpriced_b = score_bay_queue_wagon(ctx, downstream_congestion_s=30.0, enable_pricing=False)
    s_priced = score_bay_queue_wagon(ctx, downstream_congestion_s=30.0, enable_pricing=True)
    check(s_unpriced_a == s_unpriced_b, 'enable_pricing=False must ignore downstream_congestion_s')
    check(s_priced[0] > s_unpriced_a[0], 'enable_pricing=True must penalize congested downstream')

    # End-to-end smoke across all converged arms on R1_19 short horizon.
    workload, overrides, _ = exogenous_tape('R1_19', 11021)
    common = dict(
        preset='M2-Ext', workload=workload,
        config=RunConfig(seed=11021, fleet_size=19, horizon_s=3600),
        tick_s=1800, frame_retention=1, shift_calendar=ShiftCalendar.preset(24),
        repair_class_mix='standard', due_allowance_multiplier=0.91,
        fleet_model='non_nested_5class', physical_feedback=True, reservation_backend='native',
        causal_rework=True, enable_dynamic_recovery=True, enable_pdg_liveness=True,
        enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
        v400_coupling='orthogonal', deterministic_v400_budget=True,
        **overrides,
    )
    arm_specs = {
        'B0_safety': dict(station_priority_mode='spt', supply_dispatch_mode='joint',
                          unified_coord_mode='off', enable_fast_cvcr_tx=False),
        'B_seq_strong': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='sequential_decoupled',
                             unified_coord_mode='off', enable_fast_cvcr_tx=False),
        'C_joint_no_price': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                                 unified_coord_mode='joint_no_price', enable_fast_cvcr_tx=True),
        'C_unified_no_tx': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                                unified_coord_mode='dual_priced', enable_fast_cvcr_tx=False),
        'C_unified': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                          unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True),
        'C_unified_plus_wink': dict(station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                                    unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True,
                                    v400_flags=V400Flags(active_wink_tpg=True)),
    }
    for name, opts in arm_specs.items():
        session = UnifiedSession.from_preset(f'smoke-{name}', 'railway03_slp', **common, **opts)
        session.run(1800)
        res = GlobalObjectiveEvaluator.evaluate(
            GlobalObjectiveEvaluator.capture_session(session, horizon_s=1800, offer_cutoff_s=1800)
        )
        check(res.constraint_status == 'PASS' and res.feasible,
              f'{name} failed hard constraints: {res.diagnostics["failed_constraints"]} / {res.diagnostics["unknown_constraints"]}')
        check(res.diagnostics['external_cost_status'] == 'OBSERVED',
              f'{name} expected OBSERVED external_cost_status')
        bd = res.diagnostics['external_cost_breakdown']
        check(isfinite(bd['deadhead_s']) and bd['energy_kwh'] is not None and bd['energy_kwh'] > 0.0,
              f'{name} invalid external_cost_breakdown: {bd}')
        tel = session.unified_coord_telemetry()
        check(tel['latencies']['dispatch_e2e']['count'] > 0, f'{name} missing dispatch_e2e telemetry')
        if opts['unified_coord_mode'] != 'off':
            check(tel['metrics']['match_calls'] > 0, f'{name} did not invoke unified matcher')
        if opts['unified_coord_mode'] == 'dual_priced':
            check(tel['metrics']['price_updates'] > 0, f'{name} did not update dual prices')

    # Future-information noninterference for C_unified: alter arrivals after T=900 s.
    w_a = _mini_workload(11021, 6)
    altered = tuple(
        replace(w, release_s=w.release_s + 240) if w.release_s > 900 else w
        for w in w_a.wagons
    )
    w_b = Workload(altered)
    traces = []
    for tag, wl in (('A', w_a), ('B', w_b)):
        s = UnifiedSession.from_preset(
            f'noninterf-{tag}', 'railway03_slp', preset='M2-Ext', workload=wl,
            config=RunConfig(seed=11021, fleet_size=19, horizon_s=3600), tick_s=900, frame_retention=1,
            enable_r3_runtime=True, physical_feedback=True, reservation_backend='native',
            station_priority_mode='dual_critical_path', unified_coord_mode='dual_priced', enable_fast_cvcr_tx=True,
        )
        s.run(900)
        e = s._engine
        traces.append(tuple(sorted((j.id, j.agent, e.tour_departures[j.id]) for j in e.jobs if j.id in e.tour_departures)))
    check(traces[0] == traces[1], f'C_unified future-information leakage detected: {traces[0]} != {traces[1]}')
