"""Stage E+ confirmatory closure and CAMV-RH counterexample, causality, and lifecycle tests.

Uses an explicit ``check()`` helper so every invariant stays enforced under
both ``python -B`` and ``python -O -B``.
"""
from __future__ import annotations

from dataclasses import replace

from amr_sched.algorithms.action_marginal_value import (
    ActionMarginalConfig,
    WagonResidualDag,
    build_route_intervals,
    causal_urgency,
    compute_action_marginal_loss,
    compute_kitting_complementarity,
    evaluate_dag_batch_objective,
    evaluate_wagon_dag_completion,
)
from amr_sched.algorithms.rolling_exact_repair import (
    _advance_prefix,
    _optimistic_lower_bound,
    run_camv_bounded_repair,
    run_cpsat_rh_competitor,
    run_ils_rh_competitor,
    run_m0_bnb_repair,
)
from amr_sched.algorithms.unified_dual_coord import (
    JointMatchEdge,
    UnifiedCoordConfig,
    finalize_fast_tx_execution,
    solve_lexicographic_joint_match,
    validate_and_commit_fast_tx,
)
from amr_sched.rf_mars.kitting_dag import Workload, make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.cvcr_bridge import execution_frontier_digest
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator
from amr_sched.unified_runtime.presets import PRESET_ORDER, describe_presets, resolve_preset
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from tools.benchmark_stage_e_confirmatory import (
    STRATA_SPECS,
    arm_options,
    materialize_tape,
    run_pair,
)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_counterexample_1_action_speed_differential_at_fixed_job_set():
    """Minimal counterexample 1: fixed job set where job-only rho_j cancels out,
    while CAMV action-dependent marginal loss assigns the faster carrier to the
    critical tardy heavy wagon instead of saving 10 s of travel on a slack wagon."""
    now_s = 1000.0
    dag_crit = WagonResidualDag(
        wagon_id=1, due_s=1150.0, tardiness_weight=3.0, nested_blocks=False,
        final_assembly_rem_s=100.0,
        branch_rem_s={'bogie': 50.0, 'wheelset': 0.0, 'coupler': 0.0, 'brake': 0.0},
        branch_returned=frozenset({'wheelset', 'coupler', 'brake'}),
        branch_ready_s={}, ref_urgency=causal_urgency(-50.0),
    )
    dag_slack = WagonResidualDag(
        wagon_id=2, due_s=4000.0, tardiness_weight=1.0, nested_blocks=False,
        final_assembly_rem_s=100.0,
        branch_rem_s={'bogie': 50.0, 'wheelset': 400.0, 'coupler': 0.0, 'brake': 0.0},
        branch_returned=frozenset({'coupler', 'brake'}),
        branch_ready_s={}, ref_urgency=causal_urgency(2500.0),
    )

    # Carrier 0 is fast on j1 (60s) and fast on j2 (40s).
    # Carrier 1 is slow on j1 (120s) and slow on j2 (110s).
    # Pure self-cost prefers (0->j2, 1->j1) = 160s over (0->j1, 1->j2) = 170s,
    # delaying critical w=3 wagon 1 by +60s (+180s weighted tardiness!).
    sc = {(0, 1): 60.0, (0, 2): 40.0, (1, 1): 120.0, (1, 2): 110.0}
    min_sc = {1: 60.0, 2: 40.0}
    am_cfg = ActionMarginalConfig()

    edges = []
    for (aid, jid), cost in sc.items():
        dag = dag_crit if jid == 1 else dag_slack
        act_loss, _ = compute_action_marginal_loss(
            dag, stage_key='bogie', physical_delivery_s=cost,
            min_physical_delivery_s=min_sc[jid], now_s=now_s, cfg=am_cfg,
        )
        edges.append(JointMatchEdge(
            agent_id=aid, job_id=jid, self_cost_s=cost, empty_travel_s=cost * 0.4,
            production_relief_s=85.0 if jid == 1 else 5.0, action_loss_s=act_loss,
        ))

    ucfg = UnifiedCoordConfig()
    job_only = solve_lexicographic_joint_match(edges, cfg=ucfg, enable_pricing=False, enable_relief=True, enable_action_loss=False)
    camv = solve_lexicographic_joint_match(edges, cfg=ucfg, enable_pricing=False, enable_relief=True, enable_action_loss=True)

    check(job_only.selected == {0: 2, 1: 1}, f'expected job-only cancellation to pick {{0:2, 1:1}}, got {job_only.selected}')
    check(camv.selected == {0: 1, 1: 2}, f'expected CAMV to protect critical wagon {{0:1, 1:2}}, got {camv.selected}')
    check(camv.action_changed_assignment is True, 'CAMV must flag action_changed_assignment on same job set')

    # Verify strict production DAG objective improvement.
    jmeta = {
        1: {'kind': 'production', 'wagon_id': 1, 'stage_key': 'bogie', 'min_self_cost_s': 60.0, 'job_age_s': 0.0, 'slack_s': -50.0},
        2: {'kind': 'production', 'wagon_id': 2, 'stage_key': 'bogie', 'min_self_cost_s': 40.0, 'job_age_s': 0.0, 'slack_s': 2500.0},
    }
    dags = {1: dag_crit, 2: dag_slack}
    f_job = evaluate_dag_batch_objective(
        [(0, 2), (1, 1)], job_meta=jmeta, wagon_dags=dags, self_costs=sc,
        pair_intervals={}, universe_jobs=(1, 2), now_s=now_s, cfg=am_cfg,
    )
    f_camv = evaluate_dag_batch_objective(
        [(0, 1), (1, 2)], job_meta=jmeta, wagon_dags=dags, self_costs=sc,
        pair_intervals={}, universe_jobs=(1, 2), now_s=now_s, cfg=am_cfg,
    )
    check(f_camv < f_job - 100.0, f'expected CAMV to beat job-only by >100s, got {f_camv} vs {f_job}')


def test_counterexample_2_nonadditive_kitting_complementarity_and_nested_dag():
    """Minimal counterexample 2: nested bogie_core + wheelset parallel kitting pair
    has strictly positive non-additive synergy Gamma_o > 0, and CAMV-RH kitting-pair
    closure swap replaces a low-value distractor job to close the kitting pair."""
    now_s = 1000.0
    dag_kit = WagonResidualDag(
        wagon_id=1, due_s=1200.0, tardiness_weight=3.0, nested_blocks=True,
        final_assembly_rem_s=80.0,
        branch_rem_s={
            'bogie_disassemble': 0.0, 'bogie_core': 60.0, 'wheelset': 60.0,
            'bogie_reassemble': 50.0, 'coupler': 0.0, 'brake': 0.0,
        },
        branch_returned=frozenset({'coupler', 'brake'}),
        branch_ready_s={}, ref_urgency=causal_urgency(-50.0),
    )
    # Verify exact nested DAG recursion: core and wheelset run in parallel before reassemble.
    c_both = evaluate_wagon_dag_completion(dag_kit, {'bogie_core': 1030.0, 'wheelset': 1030.0}, now_s)
    check(abs(c_both - (1030.0 + 60.0 + 50.0 + 80.0)) < 1e-6, f'nested DAG completion wrong: {c_both}')
    gamma = compute_kitting_complementarity(
        dag_kit,
        delivery_a={'bogie_core': 1030.0},
        delivery_b={'wheelset': 1030.0},
        baseline_deliveries={'bogie_core': 1260.0, 'wheelset': 1260.0},
        now_s=now_s,
    )
    check(gamma > 200.0, f'expected strong positive non-additive kitting synergy, got {gamma}')

    # Selection competition: 2 carriers, 3 jobs (j1=w1.bogie_core, j2=w1.wheelset, j3=w2.coupler slack).
    dag_slack = WagonResidualDag(
        wagon_id=2, due_s=5000.0, tardiness_weight=1.0, nested_blocks=True,
        final_assembly_rem_s=80.0,
        branch_rem_s={'bogie_disassemble': 0.0, 'bogie_core': 0.0, 'wheelset': 0.0,
                      'bogie_reassemble': 0.0, 'coupler': 40.0, 'brake': 0.0},
        branch_returned=frozenset({'bogie', 'wheelset', 'brake'}),
        branch_ready_s={}, ref_urgency=causal_urgency(3500.0),
    )
    edges = {
        (0, 1): JointMatchEdge(0, 1, self_cost_s=30.0, empty_travel_s=10.0),
        (0, 2): JointMatchEdge(0, 2, self_cost_s=35.0, empty_travel_s=12.0),
        (0, 3): JointMatchEdge(0, 3, self_cost_s=25.0, empty_travel_s=8.0),
        (1, 1): JointMatchEdge(1, 1, self_cost_s=35.0, empty_travel_s=12.0),
        (1, 2): JointMatchEdge(1, 2, self_cost_s=30.0, empty_travel_s=10.0),
        (1, 3): JointMatchEdge(1, 3, self_cost_s=25.0, empty_travel_s=8.0),
    }
    sc = {k: e.self_cost_s for k, e in edges.items()}
    jmeta = {
        1: {'kind': 'production', 'wagon_id': 1, 'stage_key': 'bogie_core', 'min_self_cost_s': 30.0, 'job_age_s': 10.0, 'slack_s': -50.0},
        2: {'kind': 'production', 'wagon_id': 1, 'stage_key': 'wheelset', 'min_self_cost_s': 30.0, 'job_age_s': 10.0, 'slack_s': -50.0},
        3: {'kind': 'production', 'wagon_id': 2, 'stage_key': 'coupler', 'min_self_cost_s': 25.0, 'job_age_s': 10.0, 'slack_s': 3500.0},
    }
    incumbent = ((0, 1), (1, 3))  # misses wheelset partner j2!
    rep = run_camv_bounded_repair(
        incumbent, incumbent, edges, jmeta, {1: dag_kit, 2: dag_slack}, sc, {},
        universe_jobs=(1, 2, 3), mandatory_jobs=frozenset(), now_s=now_s,
        selection_competition=True,
    )
    check(rep.triggered and rep.improved, f'expected CAMV-RH kitting repair improvement, got {rep}')
    check({j for _, j in rep.pairs} == {1, 2}, f'expected kitting pair {{1, 2}}, got {rep.pairs}')
    check(rep.kitting_swaps >= 1, f'expected kitting_swaps >= 1, got {rep.kitting_swaps}')


def test_counterexample_3_corridor_contention_exact_sequencing_and_competitors():
    """Minimal counterexample 3: 3 contending jobs sharing a narrow corridor where
    a long-corridor-hold high-rho job goes first under naive -rho_j ordering, while
    CAMV-RH B&B, B_ils_rh, and B_cpsat_rh all find the strictly better sequence
    (short high-weight tardy jobs first!)."""
    now_s = 500.0
    # Job 1: huge corridor hold (120s), weight=1, tardy.
    # Jobs 2 & 3: short corridor hold (20s each), weight=3, tardy.
    dags = {
        1: WagonResidualDag(1, due_s=520.0, tardiness_weight=1.0, nested_blocks=False,
                            final_assembly_rem_s=50.0, branch_rem_s={'bogie': 20.0},
                            branch_returned=frozenset({'wheelset', 'coupler', 'brake'}),
                            branch_ready_s={}, ref_urgency=0.8),
        2: WagonResidualDag(2, due_s=520.0, tardiness_weight=3.0, nested_blocks=False,
                            final_assembly_rem_s=50.0, branch_rem_s={'bogie': 20.0},
                            branch_returned=frozenset({'wheelset', 'coupler', 'brake'}),
                            branch_ready_s={}, ref_urgency=0.8),
        3: WagonResidualDag(3, due_s=520.0, tardiness_weight=3.0, nested_blocks=False,
                            final_assembly_rem_s=50.0, branch_rem_s={'bogie': 20.0},
                            branch_returned=frozenset({'wheelset', 'coupler', 'brake'}),
                            branch_ready_s={}, ref_urgency=0.8),
    }
    edges = {
        (0, 1): JointMatchEdge(0, 1, self_cost_s=130.0, empty_travel_s=10.0),
        (1, 2): JointMatchEdge(1, 2, self_cost_s=30.0, empty_travel_s=10.0),
        (2, 3): JointMatchEdge(2, 3, self_cost_s=30.0, empty_travel_s=10.0),
    }
    sc = {k: e.self_cost_s for k, e in edges.items()}
    intervals = {
        (0, 1): (('lane:bottleneck', 5.0, 125.0),),
        (1, 2): (('lane:bottleneck', 5.0, 25.0),),
        (2, 3): (('lane:bottleneck', 5.0, 25.0),),
    }
    jmeta = {
        1: {'kind': 'production', 'wagon_id': 1, 'stage_key': 'bogie', 'min_self_cost_s': 130.0, 'job_age_s': 10.0, 'slack_s': -100.0},
        2: {'kind': 'production', 'wagon_id': 2, 'stage_key': 'bogie', 'min_self_cost_s': 30.0, 'job_age_s': 10.0, 'slack_s': -100.0},
        3: {'kind': 'production', 'wagon_id': 3, 'stage_key': 'bogie', 'min_self_cost_s': 30.0, 'job_age_s': 10.0, 'slack_s': -100.0},
    }
    bad_incumbent = ((0, 1), (1, 2), (2, 3))

    camv = run_camv_bounded_repair(
        bad_incumbent, bad_incumbent, edges, jmeta, dags, sc, intervals,
        universe_jobs=(1, 2, 3), mandatory_jobs=frozenset(), now_s=now_s,
    )
    ils = run_ils_rh_competitor(
        bad_incumbent, bad_incumbent, edges, jmeta, dags, sc, intervals,
        universe_jobs=(1, 2, 3), mandatory_jobs=frozenset(), now_s=now_s,
    )
    cpsat = run_cpsat_rh_competitor(
        bad_incumbent, bad_incumbent, edges, jmeta, dags, sc, intervals,
        universe_jobs=(1, 2, 3), mandatory_jobs=frozenset(), now_s=now_s, time_limit_s=0.1,
    )

    for label, res in (('camv', camv), ('ils', ils), ('cpsat', cpsat)):
        check(res.improved and res.pairs[-1] == (0, 1),
              f'{label} failed to place long low-weight job 1 last: {res}')
        check(res.f_after < res.f_before - 400.0,
              f'{label} gain too small: before={res.f_before} after={res.f_after}')
    check(camv.optimality_proven is True and camv.incumbent_gap == 0.0,
          f'CAMV B&B should prove exact optimality on 3-job instance: {camv}')
    check(abs(camv.f_after - cpsat.f_after) < 1e-6,
          f'CAMV B&B ({camv.f_after}) and CP-SAT ({cpsat.f_after}) must match exact optimum')


def test_disjoint_tardiness_slack_and_route_intervals():
    """Verify Astra #2 disjoint tardiness/slack increments and Astra #7 route intervals."""
    now_s = 1000.0
    # Already tardy at tau_star: D == delta_c and E == 0 (no slack double-counting!).
    dag_tardy = WagonResidualDag(
        wagon_id=7, due_s=1050.0, tardiness_weight=2.0, nested_blocks=False,
        final_assembly_rem_s=50.0, branch_rem_s={'bogie': 50.0},
        branch_returned=frozenset({'wheelset', 'coupler', 'brake'}),
        branch_ready_s={}, ref_urgency=0.95,
    )
    cfg = ActionMarginalConfig(act_max_s=500.0)
    loss, capped = compute_action_marginal_loss(
        dag_tardy, stage_key='bogie', physical_delivery_s=40.0, min_physical_delivery_s=20.0,
        now_s=now_s, last_missing_kitting=True, dest_starving=False, cfg=cfg,
    )
    # Pure tardiness delta = 20s * w=2 * beta_tard=0.60 = 24.0; E=0 so neither beta_slack nor beta_kit adds!
    check(not capped and abs(loss - 24.0) < 1e-6, f'expected disjoint tardy loss 24.0, got {loss}')

    ivs = build_route_intervals(
        [(1005.0, 1020.0, ('lane:A', 'conflict:X')), (1025.0, 1040.0, ('lane:A',))],
        now_s=1000.0, origin_key='orig:O1', dest_key='dest:D1', total_duration_s=50.0, bay_hold_s=10.0,
    )
    by_k = {k: (e, l) for k, e, l in ivs}
    check(by_k['lane:A'] == (5.0, 40.0), f'expected merged interval (5, 40), got {by_k}')
    check(by_k['orig:O1'] == (0.0, 10.0) and by_k['dest:D1'] == (40.0, 50.0), f'bay intervals wrong: {by_k}')


def test_cvcr_v2_execution_tracked_lifecycle_and_failed_assign():
    """Verify P0-2 / Astra #8: proposal_validated != assignment_committed when _assign fails
    or returns None without mutating engine.pending, and exact request denominator conservation."""
    class _DummyEngine:
        def __init__(self):
            self._unified_tx_stats = {}

    eng = _DummyEngine()
    # Case A: full commit with intended change.
    finalize_fast_tx_execution(
        eng, validated=True,
        incumbent_pairs=((0, 1), (1, 2)),
        proposed_pairs=((1, 2), (0, 1)),
        committed_pairs=((1, 2), (0, 1)),
        failed_pairs=(),
        unattempted_pairs=(),
    )
    # Case B: partial commit where 1 request fails after validation.
    finalize_fast_tx_execution(
        eng, validated=True,
        incumbent_pairs=((0, 3), (1, 4)),
        proposed_pairs=((1, 4), (0, 3)),
        committed_pairs=((1, 4),),
        failed_pairs=((0, 3),),
        unattempted_pairs=(),
    )
    # Case C: zero commit (all requests fail after validation — must NOT increment tx_committed!).
    finalize_fast_tx_execution(
        eng, validated=True,
        incumbent_pairs=((0, 5),),
        proposed_pairs=((1, 5),),
        committed_pairs=(),
        failed_pairs=((1, 5),),
        unattempted_pairs=(),
    )
    st = eng._unified_tx_stats
    check(st['batch_attempted'] == 3, f'expected 3 batch_attempted, got {st}')
    check(st['batch_fully_committed'] == 1 and st['batch_partial_commit'] == 1 and st['batch_zero_committed'] == 1,
          f'batch outcome buckets wrong: {st}')
    check(st['tx_committed'] == 2, f'zero-commit batch must not increment tx_committed: {st}')
    check(st['assignment_attempted'] == st['assignment_committed'] + st['assignment_failed_after_validation'] == 5,
          f'request denominator conservation violated: {st}')
    check(st['assignment_committed'] == 3 and st['assignment_failed_after_validation'] == 2,
          f'request counts wrong: {st}')
    check(st['execution_changed'] == 2, f'expected 2 execution_changed batches, got {st}')
    check(st['execution_changed_by_failure'] >= 1, f'expected failure-induced drift tracked: {st}')


def test_s3_active_window_shock_and_preset_and_noninterference():
    """Verify P0-1 (all 8 S3 shock wagons arrive in [0.50*W, 0.75*W) and enter evaluated cohort),
    P1-5 (M2-Ext-Unified preset resolves & runs), and CAMV_RH future-information noninterference."""
    # 1. Preset check (legacy PRESET_ORDER untouched; M2-Ext-Unified activates unified core).
    check(tuple(PRESET_ORDER) == ('M2-Std', 'M2-Ext', 'M2-Lite'), f'PRESET_ORDER altered: {PRESET_ORDER}')
    cfg_u = resolve_preset('M2-Ext-Unified')
    check(
        cfg_u['unified_coord_mode'] == 'm0_bnb'
        and cfg_u['enable_fast_cvcr_tx'] is True
        and cfg_u['enable_dynamic_recovery'] is True
        and cfg_u['enable_pdg_liveness'] is True
        and cfg_u['causal_rework'] is True
        and cfg_u['reservation_backend'] == 'native',
        f'M2-Ext-Unified options wrong: {cfg_u}',
    )
    desc_ids = {row['id'] for row in describe_presets(include_variants=True)}
    check('M2-Ext-Unified' in desc_ids, 'M2-Ext-Unified missing from describe_presets(include_variants=True)')

    # 2. Pre-registered primary endpoints present for all 5 strata.
    for sname, spec in STRATA_SPECS.items():
        check(spec['primary_endpoint'] in {'weighted_tardiness_s', 'order_exposure_seconds'},
              f'missing/invalid primary_endpoint for {sname}')

    # 3. S3 active-window shock check via materialize_tape + run_pair.
    wl, ov, tape = materialize_tape('S3_HeavyReworkSurge_Tight', 13401, window_s=3600)
    shocks = tape['timed_shocks']
    check(len(shocks) == 1 and len(set(shocks[0]['wagon_ids'])) == 8, f'expected 8 unique shock wagons, got {shocks}')
    check(shocks[0]['start_s'] == 1800 and shocks[0]['end_s'] == 2700, f'shock window wrong: {shocks}')
    shock_set = set(shocks[0]['wagon_ids'])
    shock_releases = [w.release_s for w in wl.wagons if w.id in shock_set]
    check(len(shock_releases) == 8 and all(1800 <= t < 2700 for t in shock_releases),
          f'shock releases out of active window: {shock_releases}')

    pair_out = run_pair(('S3_HeavyReworkSurge_Tight', 13401, ('B_seq_strong', 'C_order_only', 'CAMV_RH'), 3600, 3600))
    check(pair_out['paired_tape_equal'] is True, 'paired_tape_equal failed')
    check(pair_out['shock_active_verified'] is True, 'shock_active_verified failed')
    for arm in ('B_seq_strong', 'C_order_only', 'CAMV_RH'):
        row = pair_out['rows'][arm]
        check(row['result']['constraint_status'] == 'PASS', f'{arm} constraint_status != PASS')
        check(row['shock_audit']['shock_wagons_offered'] == 8, f'{arm} shock_wagons_offered != 8')
        if arm != 'B_seq_strong':
            tx = row['unified_telemetry']['tx_stats']
            att = int(tx.get('assignment_attempted', 0))
            com = int(tx.get('assignment_committed', 0))
            fail = int(tx.get('assignment_failed_after_validation', 0))
            check(att == com + fail, f'{arm} request denominator mismatch: {tx}')

    # 4. Future-Information Noninterference for CAMV_RH (mutating wagons released after T=900
    # must leave all decisions at t <= 900 bit-for-bit identical!).
    base = make_workload(13101, waves=8, wagons_per_wave=1, wave_period_s=240, release_jitter_s=10)
    mut_wagons = tuple(
        replace(w, service_s=tuple(int(x * 1.5) for x in w.service_s)) if w.release_s > 900 else w
        for w in base.wagons
    )
    snaps = []
    for tag, wload in (('orig', base), ('mut', Workload(mut_wagons))):
        sess = UnifiedSession.from_preset(
            f'noninterf-{tag}', 'railway03_slp', preset='M2-Ext', workload=wload,
            config=RunConfig(seed=13101, fleet_size=19, horizon_s=1800), tick_s=900, frame_retention=1,
            station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
            unified_coord_mode='camv_rh', enable_fast_cvcr_tx=True,
            physical_feedback=True, reservation_backend='native', causal_rework=True,
            enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
        )
        sess.run(900)
        snaps.append((
            execution_frontier_digest(sess._engine),
            sess._engine.calendar.epoch,
            [(j.id, j.agent, j.assigned_s, j.delivered_s) for j in sess._engine.jobs if j.released_s <= 900],
        ))
    check(snaps[0] == snaps[1], f'CAMV_RH violated future-information noninterference: {snaps[0]} != {snaps[1]}')

    # 5. Smoke M2-Ext-Unified preset directly via UnifiedSession.from_preset (without explicit mode arg).
    sess_u = UnifiedSession.from_preset(
        'preset-unified-smoke', 'railway03_slp', preset='M2-Ext-Unified', workload=Workload(base.wagons[:3]),
        config=RunConfig(seed=13101, fleet_size=19, horizon_s=1800), tick_s=900, frame_retention=1,
    )
    check(sess_u._engine.unified_coord_mode == 'm0_bnb' and sess_u._engine.enable_fast_cvcr_tx is True,
          'from_preset(M2-Ext-Unified) failed to activate unified coord mode')
    sess_u.run(900)
    res_u = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(sess_u, horizon_s=900, offer_cutoff_s=900))
    check(res_u.feasibility.status == 'PASS', f'M2-Ext-Unified smoke failed feasibility: {res_u.feasibility.status}')


def test_external_competitors_smoke_and_feasibility():
    """Verify B_ils_rh, B_cpsat_rh, M0_BnB, M0_BnB_swap, CAMV_action, and C_match_only run cleanly with 100% PASS."""
    out = run_pair(('R1_19', 13101, ('B_ils_rh', 'B_cpsat_rh', 'M0_BnB', 'M0_BnB_swap', 'CAMV_action', 'C_match_only'), 2400, 2400))
    for arm in ('B_ils_rh', 'B_cpsat_rh', 'M0_BnB', 'M0_BnB_swap', 'CAMV_action', 'C_match_only'):
        row = out['rows'][arm]
        check(row['result']['constraint_status'] == 'PASS', f'{arm} failed feasibility: {row["result"]}')
        check(row['result']['diagnostics']['external_cost_status'] == 'OBSERVED', f'{arm} external_cost not OBSERVED')
        check(arm_options(arm)['enable_fast_cvcr_tx'] is True, f'{arm} must have fast CVCR enabled')


def test_eval_budget_precharge_lb_admissibility_and_deterministic_cpsat():
    """Verify Astra P0-1/P0-2/P0-3: strict pre-charged EvalBudget at {0,1,2,63,64,255,256},
    exact LB admissibility against brute-force enumeration, honest sequencing vs joint
    optimality flags, and deterministic CP-SAT repeatability."""
    from itertools import permutations

    now_s = 500.0
    cfg = ActionMarginalConfig()
    dags = {
        i: WagonResidualDag(
            i, due_s=520.0 + 30.0 * i, tardiness_weight=float(1 + (i % 3)), nested_blocks=False,
            final_assembly_rem_s=40.0, branch_rem_s={'bogie': 25.0 + 5.0 * i},
            branch_returned=frozenset({'wheelset', 'coupler', 'brake_valve'}),
            branch_ready_s={}, ref_urgency=0.75,
        )
        for i in range(1, 5)
    }
    edges = {
        (a, j): JointMatchEdge(a, j, self_cost_s=30.0 + 15.0 * ((a + j) % 3), empty_travel_s=10.0 + 5.0 * ((a + j) % 2))
        for a in range(4) for j in range(1, 5)
    }
    sc = {k: e.self_cost_s for k, e in edges.items()}
    intervals = {
        (a, j): (('lane:main', 5.0, 25.0 + 15.0 * (j % 3)),)
        for a, j in edges
    }
    jmeta = {
        j: {'kind': 'production', 'wagon_id': j, 'stage_key': 'bogie',
            'min_self_cost_s': 30.0, 'job_age_s': 10.0, 'slack_s': -50.0}
        for j in range(1, 5)
    }
    inc = ((0, 1), (1, 2), (2, 3), (3, 4))

    # 1. Exhaustive LB admissibility check across all 1- and 2-element prefixes.
    for prefix_len in (1, 2):
        for pref in permutations(inc, prefix_len):
            rem = tuple(p for p in inc if p not in pref)
            r_map = {}
            d_map = {}
            reg = 0.0
            for p in pref:
                r_map, tau, rc = _advance_prefix(r_map, p, sc, intervals, now_s, cfg)
                d_map[p[1]] = tau
                reg += rc
            lb = _optimistic_lower_bound(
                pref, r_map, d_map, reg, rem, (),
                job_meta=jmeta, wagon_dags=dags, self_costs=sc, pair_intervals=intervals,
                universe_jobs=(1, 2, 3, 4), now_s=now_s, eff_defer=180.0, cfg=cfg,
            )
            best_completion = min(
                evaluate_dag_batch_objective(
                    pref + tail, job_meta=jmeta, wagon_dags=dags, self_costs=sc,
                    pair_intervals=intervals, universe_jobs=(1, 2, 3, 4),
                    now_s=now_s, defer_s=180.0, cfg=cfg,
                )
                for tail in permutations(rem)
            )
            check(lb <= best_completion + 1e-9,
                  f'LB inadmissibility on prefix {pref}: lb={lb} > exact_min={best_completion}')

    # 2. Adversarial budget sweep {0, 1, 2, 63, 64, 255, 256} across M0_BnB, CAMV_RH, B_ils_rh.
    for b in (0, 1, 2, 63, 64, 255, 256):
        r_m0 = run_m0_bnb_repair(
            inc, edges, jmeta, dags, sc, intervals, (1, 2, 3, 4), frozenset(), now_s,
            allow_kitting_swaps=False, max_evals=b, force_trigger=True,
        )
        r_camv = run_camv_bounded_repair(
            inc, inc, edges, jmeta, dags, sc, intervals, (1, 2, 3, 4), frozenset(), now_s,
            max_evals=b, force_trigger=True,
        )
        r_ils = run_ils_rh_competitor(
            inc, inc, edges, jmeta, dags, sc, intervals, (1, 2, 3, 4), frozenset(), now_s,
            max_evals=b, force_trigger=True,
        )
        for tag, res in (('m0_bnb', r_m0), ('camv_rh', r_camv), ('ils_rh', r_ils)):
            check(res.evals_used <= b, f'{tag} exceeded budget {b}: used={res.evals_used}')
            check(res.evals_used == res.n_objective + res.n_lower_bound,
                  f'{tag} eval accounting mismatch: {res}')
            check(res.f_after <= res.f_before + 1e-9, f'{tag} worsened objective at budget {b}: {res}')
            check(res.joint_optimality_proven is False, f'{tag} must never overclaim joint_optimality_proven')
            if b == 0:
                check(res.pairs == inc and res.budget_exhausted is True, f'{tag} budget=0 must return incumbent')
            if b == 256 and tag == 'm0_bnb':
                check(res.sequencing_optimality_proven is True and res.improved is True,
                      f'M0_BnB at budget=256 should prove exact sequencing optimum: {res}')

    # 3. Deterministic CP-SAT repeatability check.
    cp1 = run_cpsat_rh_competitor(
        inc, inc, edges, jmeta, dags, sc, intervals, (1, 2, 3, 4), frozenset(), now_s,
        deterministic_budget=True, deterministic_limit=0.02, force_trigger=True,
    )
    cp2 = run_cpsat_rh_competitor(
        inc, inc, edges, jmeta, dags, sc, intervals, (1, 2, 3, 4), frozenset(), now_s,
        deterministic_budget=True, deterministic_limit=0.02, force_trigger=True,
    )
    check(cp1.pairs == cp2.pairs and cp1.f_after == cp2.f_after and cp1.nodes_expanded == cp2.nodes_expanded,
          f'deterministic CP-SAT diverged across identical runs: {cp1} vs {cp2}')


def test_all_new_modes_future_information_noninterference():
    """Verify strict future-information noninterference across B_ils_rh, M0_BnB, M0_BnB_swap,
    CAMV_RH, and deterministic B_cpsat_rh."""
    base = make_workload(13101, waves=8, wagons_per_wave=1, wave_period_s=240, release_jitter_s=10)
    mut_wagons = tuple(
        replace(w, service_s=tuple(int(x * 1.5) for x in w.service_s)) if w.release_s > 900 else w
        for w in base.wagons
    )
    for mode in ('m0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh', 'camv_rh'):
        snaps = []
        for tag, wload in (('orig', base), ('mut', Workload(mut_wagons))):
            sess = UnifiedSession.from_preset(
                f'noninterf-{mode}-{tag}', 'railway03_slp', preset='M2-Ext', workload=wload,
                config=RunConfig(seed=13101, fleet_size=19, horizon_s=1800), tick_s=900, frame_retention=1,
                station_priority_mode='dual_critical_path', supply_dispatch_mode='joint',
                unified_coord_mode=mode, enable_fast_cvcr_tx=True,
                deterministic_v400_budget=True,
                physical_feedback=True, reservation_backend='native', causal_rework=True,
                enable_r3_runtime=True, wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
            )
            sess.run(900)
            snaps.append((
                execution_frontier_digest(sess._engine),
                sess._engine.calendar.epoch,
                [(j.id, j.agent, j.assigned_s, j.delivered_s) for j in sess._engine.jobs if j.released_s <= 900],
            ))
        check(snaps[0] == snaps[1], f'{mode} violated future-information noninterference: {snaps[0]} != {snaps[1]}')
