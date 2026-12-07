"""W3: Pre-registered 20-seed Dual-Track blind confirmation for v2.9.0 (seeds 10901..10920, 610 runs)."""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
from math import sqrt
from pathlib import Path
from shutil import rmtree
from statistics import mean, stdev
from time import perf_counter

import numpy as np
from scipy.stats import t

from amr_sched.algorithms.hj_coopt import HJCoOptConfig
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T3, T6
from experiments.v260_integrated_prod_logistics.regimes import GreedyRegistry, build_workload
from experiments.v260_integrated_prod_logistics.run_p6_dynamic_shocks import (
    SHOCK_REGIMES, install_shock, prepare_shock, recovery,
)
from experiments.v260_integrated_prod_logistics.run_p7_blind_confirmation import adjust_holm, signed_rank
from experiments.v280_high_concurrency_traffic.mission_b_runtime import (
    ACTIVATION, DYNAMIC, METRICS, REGIMES, SAFETY, cell_means, common_metrics, digest, dump,
    install_dynamic, paired_hashes, prepare_dynamic, run_cases, safe,
)
from experiments.v280_high_concurrency_traffic.saturated_traffic_benchmark import (
    CYCLIC, TREE, SaturatedEngine, metrics,
)

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
RUN_ID = 'v290_world_sota'
SPEC_NAME = 'p_v290_frozen_protocol.spec'
BLIND_NAME = 'w3_v290_blind_confirmation.json'

# Fresh blind confirmation seeds, disjoint from prior blind cohorts in 10101..10820
# and development seeds 10001..10025.
SEEDS = tuple(range(10901, 10921))
BASELINE = 'HJ_CoOpt_v260'
STEADY_ARMS = (BASELINE, 'T3_EACPSIPP', 'T6_SGM_MEMIR', 'T6_ClosedLoop')
SHOCK_ARMS = (BASELINE, 'T6_SGM_MEMIR', 'T6_ClosedLoop')
NATURAL_ARMS = (BASELINE, 'T6_SGM_MEMIR', 'T6_ClosedLoop')
SATURATED_ARMS = (T0, T3, T6)

ARM_MODE = {
    BASELINE: T0,
    'T3_EACPSIPP': T3,
    'T6_SGM_MEMIR': T6,
    'T6_ClosedLoop': T6,
    T0: T0,
    T3: T3,
    T6: T6,
}

RAIL = (
    'completion_ratio', 'wagon_completions', 'jobs_per_hour',
    'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
    'restricted_turnaround_from_arrival_s', 'deadhead_per_completed_wagon_s',
    'reservation_wait_share', 'mean_traveling', 'peak_traveling', 'eligible_job_max_wait_s',
)
SAT = (
    'jobs_per_hour', 'deadhead_per_completed_transport_s',
    'reservation_wait_share', 'mean_traveling', 'peak_traveling', 'eligible_job_max_wait_s',
)
LOWER = (
    'restricted_turnaround_from_arrival_s', 'deadhead_per_completed_wagon_s',
    'deadhead_per_completed_transport_s', 'reservation_wait_share', 'eligible_job_max_wait_s',
)
SUPERIORITY = (
    'wagon_completions', 'jobs_per_hour',
    'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
    'restricted_turnaround_from_arrival_s',
)
MAJOR = (
    'completion_ratio', *SUPERIORITY,
    'deadhead_per_completed_wagon_s', 'deadhead_per_completed_transport_s',
)
ALPHA, MARGIN, BOOTSTRAPS, RNG_SEED = 0.05, -0.03, 10000, 290090


def safe_v290(row: dict) -> bool:
    """Apply the inherited safety gates and require zero unapplied CBF interventions."""
    safety_row = dict(row, wagon_completions=row.get('completed_at_common_followup', row['wagon_completions']))
    return bool(safe(safety_row) and row.get('cbf_unapplied_interventions', 0) == 0)


def v290_source_hashes() -> dict[str, str]:
    """Hash all execution-critical runtime, scenario, Rust, and v2.9.0 experiment files."""
    patterns = (
        'amr_sched/**/*.py',
        'scenes/benchmarks/v1/**/*.json',
        'scenes/rail_freight_workshop_v1.json',
        'tools/wheelset_scene/*.py',
        'crates/adaptive_traffic_core/**/*.rs',
        'crates/adaptive_traffic_core/Cargo.*',
        'crates/reservation_core/**/*.rs',
        'crates/reservation_core/Cargo.*',
        'crates/spacetime_planner/**/*.rs',
        'crates/spacetime_planner/Cargo.*',
        'experiments/v260_integrated_prod_logistics/regimes.py',
        'experiments/v260_integrated_prod_logistics/run_p6_dynamic_shocks.py',
        'experiments/v260_integrated_prod_logistics/run_p7_blind_confirmation.py',
        'experiments/v280_high_concurrency_traffic/mission_b_runtime.py',
        'experiments/v280_high_concurrency_traffic/saturated_traffic_benchmark.py',
        'experiments/v290_world_sota/crc_lns_v290.py',
        'experiments/v290_world_sota/run_w2_crc_lns_v290.py',
        'experiments/v290_world_sota/run_w3_blind_confirmation_v290.py',
    )
    return {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        for p in sorted({p for glob in patterns for p in ROOT.glob(glob) if p.is_file()})
    }


def blind_cases(smoke: bool = False) -> list[dict]:
    rows = [
        dict(suite='A_steady', cell=regime, arm=arm, seed=seed)
        for regime, arm, seed in product(REGIMES, STEADY_ARMS, SEEDS)
    ]
    rows += [
        dict(suite='A_shocks', cell=shock, arm=arm, seed=seed)
        for shock, arm, seed in product(SHOCK_REGIMES, SHOCK_ARMS, SEEDS[:5])
    ]
    rows += [
        dict(suite='A_natural', cell=cell, arm=arm, seed=seed)
        for cell, arm, seed in product(DYNAMIC, NATURAL_ARMS, SEEDS[:5])
    ]
    rows += [
        dict(suite='B_saturated', cell=scenario, scenario=scenario, arm=arm, seed=seed)
        for scenario, arm, seed in product((TREE, CYCLIC), SATURATED_ARMS, SEEDS)
    ]
    if smoke:
        return [
            dict(r, seed=10021, horizon_s={'A_natural': 4500, 'A_shocks': 21660}.get(r['suite'], 1800))
            for r in rows
            if r['seed'] == SEEDS[0]
            and r['cell'] in ('R1', 'S3_HeavyReworkSurge', *DYNAMIC, TREE, CYCLIC)
            and r['arm'] in (BASELINE, 'T6_SGM_MEMIR', 'T6_ClosedLoop', T0, T6)
        ]
    return rows


def protocol() -> dict:
    cases = blind_cases()
    split = {
        suite: sum(c['suite'] == suite for c in cases)
        for suite in ('A_steady', 'A_shocks', 'A_natural', 'B_saturated')
    }
    return dict(
        run_id=RUN_ID,
        schema='amr.v290.blind.v1',
        source_sha256=v290_source_hashes(),
        normalized_source_hash='SHA-256 with CRLF normalized to LF',
        case_plan_sha256=digest(cases),
        assigned_runs=split,
        total_assigned_runs=len(cases),
        steady_arms={arm: ARM_MODE[arm] for arm in STEADY_ARMS},
        shock_arms=list(SHOCK_ARMS),
        dynamic_arms=list(NATURAL_ARMS),
        saturated_arms=list(SATURATED_ARMS),
        seeds=list(SEEDS),
        shock_and_natural_seeds=list(SEEDS[:5]),
        regimes=[asdict(r) for r in REGIMES.values()],
        dynamic_regimes=list(DYNAMIC),
        shocks=SHOCK_REGIMES,
        s3_common_followup_s=7200,
        saturated_fleet=100,
        saturated_horizon_s=7200,
        paired_by='seed within an exactly matched demand/cohort/shock trace',
        scoring='intention_to_treat_all_assigned_runs',
        endpoints=dict(railway=list(RAIL), saturated=list(SAT)),
        lower_is_better=list(LOWER),
        undefined_endpoint='Keep assigned runs and record undefined paired endpoints. An undefined major endpoint blocks promotion.',
        inference=dict(
            alpha=ALPHA,
            wilcoxon='Exact sign enumeration with zeros dropped and ties assigned midranks',
            holm='One global Holm-Bonferroni family across both tracks and directional completion NI tests',
            t_ci='Two-sided paired 95% Student t interval',
            bootstrap_draws=BOOTSTRAPS,
            bootstrap_rng_seed=RNG_SEED,
            bootstrap_ci='Paired percentile 95% bootstrap interval',
            confidence_gate='Adjusted p <= .05 and both paired intervals strictly on the required side',
        ),
        i5=dict(
            safety=(
                'Require exact panel coverage with each case observed once. Every assigned run of the arm and its '
                'baseline must pass all applicable safety gates, including the S3 common follow-up.'
            ),
            completion_noninferiority_margin=MARGIN,
            required_steady_regimes=5,
            harm_endpoints=list(MAJOR),
            superiority_endpoints=list(SUPERIORITY),
            conjunctive_dual_track_rule=(
                'Combined Dual-Track I5_ELIGIBLE requires Suite A I5_ELIGIBLE (5/5 NI, 0 adjusted harms, '
                'adjusted superiority) AND Suite B 0 adjusted harms across both tree and cyclic topologies '
                'AND confirmed Holm-adjusted superiority on cyclic railway01.'
            ),
            default_decision='HOLD / INCONCLUSIVE',
        ),
        workers=16,
    )


def freeze(path: Path, *, require_existing: bool = False) -> dict:
    payload = protocol()
    sealed = dict(payload, frozen_protocol_sha256=digest(payload))
    if path.exists():
        raw = path.read_bytes()
        if b'\r' in raw:
            raise ValueError('Frozen v2.9.0 blind protocol seal must use LF line endings')
        existing = json.loads(raw)
        if existing != sealed:
            raise ValueError('Frozen v2.9.0 blind protocol differs from live source')
        return existing
    elif require_existing:
        raise FileNotFoundError(
            f'Pre-registered frozen protocol seal not found at {path}; run `--stage freeze` before `--stage blind`.'
        )
    else:
        dump(path, sealed)
    return sealed


def _make_hj(arm: str) -> HJCoOptConfig:
    if arm == 'T6_ClosedLoop':
        return HJCoOptConfig(
            enable_traffic_production_feedback=True,
            enable_regime_gated_feedback=True,
            enable_kit_3h_wip_control=False,
            enable_cvcr_preempt_gate=True,
            enable_pdg_recovery=True,
            enable_bottleneck_intervention=True,
        )
    return HJCoOptConfig()


def run_production_v290(case: dict) -> dict:
    start = perf_counter()
    seed, cell, arm = case['seed'], case['cell'], case['arm']
    mode = ARM_MODE[arm]
    regime = REGIMES[case.get('regime', SHOCK_REGIMES.get(cell, cell))] if cell not in DYNAMIC else None
    settings, trace = {}, dict(kind='steady')
    followup = 7200 if cell == 'S3_HeavyReworkSurge' else 0
    if cell in DYNAMIC:
        regime, workload, settings, trace = prepare_dynamic(seed, cell)
    else:
        if cell in SHOCK_REGIMES:
            workload, settings, trace = prepare_shock(seed, regime, cell)
        else:
            workload = build_workload(seed, regime)
    horizon = case.get('horizon_s', regime.shift_hours * 3600)
    if 'horizon_s' in case:
        workload = Workload(tuple(w for w in workload.wagons if w.release_s < horizon), workload.background)

    fleet = regime.fleet
    if fleet and sum(fleet.values()) != regime.agvs:
        counts = {k: v * regime.agvs / sum(fleet.values()) for k, v in fleet.items()}
        fleet = {k: int(v) for k, v in counts.items()}
        for k in sorted(fleet, key=lambda k: (fleet[k] - counts[k], k))[:regime.agvs - sum(fleet.values())]:
            fleet[k] += 1

    session = UnifiedSession.from_preset(
        f'{cell}-{arm}-{seed}', 'railway03_slp', preset=regime.preset, workload=workload,
        config=RunConfig(seed=seed, fleet_size=regime.agvs, horizon_s=horizon + followup),
        tick_s=horizon + followup, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=GreedyRegistry(), dispatch_chaining=False,
        repair_class_mix=regime.class_mix, bay_capacities_override=regime.bays,
        fleet_mix_override=fleet, station_priority_mode='spt',
        hj_coopt=_make_hj(arm), traffic_planner_mode=mode,
        due_allowance_multiplier=regime.due_multiplier,
        traffic_audit=True, preserve_legacy_t0_timing=False, **settings,
    )
    engine = session._engine
    engine._observe_pdg = cell in DYNAMIC or cell in SHOCK_REGIMES
    if cell in DYNAMIC:
        install_dynamic(session, trace, True)
    if cell in SHOCK_REGIMES:
        install_shock(session, trace)
    frame = session.run(horizon)
    cohort = [
        dict(id=w.id, arrival_s=w.release_s, due_s=engine._wagon_due(engine.wagons[w.id]),
             repair_class=engine._repair_classes[w.id].value)
        for w in workload.wagons
    ]
    outcomes = [
        dict(id=w.spec.id, disassembly_start_s=w.disassembly_start_s, completion_s=w.completed_s)
        for w in engine.wagons.values()
    ]
    demand = [asdict(w) for w in workload.wagons]
    kpi = engine.research_kpis()
    row = common_metrics(metrics(engine), engine)
    finished = sum(w['completion_s'] is not None for w in outcomes)
    row.update(
        cell=cell, seed=seed, arm=arm, mode=mode, regime=regime.id, fleet=regime.agvs,
        horizon_s=horizon, followup_s=followup,
        demand_sha256=digest(demand), cohort_sha256=digest(cohort), shock_trace_sha256=digest(trace),
        wagon_completions=finished, completion_ratio=finished / len(cohort), offered_wagons=len(cohort),
        deadhead_per_completed_wagon_s=row['deadhead_s'] / finished if finished else None,
        max_bypass_count=None,
        **{k: kpi[k] for k in (
            'within_3h_from_disassembly_ratio', 'within_3h_from_arrival_ratio',
            'restricted_turnaround_from_arrival_s', 'mean_turnaround_from_disassembly_s',
        )},
    )
    if followup:
        frame = session.run(horizon + followup)
    row['completed_at_common_followup'] = sum(w.completed_s is not None for w in engine.wagons.values())
    if cell in SHOCK_REGIMES:
        row.update(recovery(engine, trace, horizon + followup))
    rf = frame.state['rf_mars']
    # Measure ALL safety, conservation, BOM, stranded-tour, and CBF invariants over the FULL run
    # (including any common follow-up window such as S3_HeavyReworkSurge's +7200s), while keeping
    # primary outcome endpoints above fixed at their pre-registered horizon.
    final_safety = common_metrics(metrics(engine), engine)
    row.update(
        collisions=max(engine.collisions, rf['safety']['conflicting_occupancy']),
        deadlocks=len(engine.monitor.deadlocks),
        livelocks=engine.monitor.livelock_episodes,
        headway_violations=engine.headway_violations,
        infeasible_blocks=final_safety['infeasible_blocks'] + rf['traffic_audit']['clearance_audit']['stalled_route_count'],
        g3_verifier_rejections=final_safety['g3_verifier_rejections'],
        stale_epoch_rejections=final_safety['stale_epoch_rejections'],
        event_time_balance_ok=final_safety['event_time_balance_ok'],
        hard_tier_preempt_violations=final_safety['hard_tier_preempt_violations'],
        cbf_violations=final_safety['cbf_violations'],
        stranded_tours=sum(
            a.job is not None and not any(ev[3] and ev[3][0] is a for ev in engine.events)
            for a in engine.agents
        ),
        cbf_unapplied_interventions=int(getattr(engine, '_cbf_unapplied_interventions', 0)),
        cbf_safe_retreats=int(getattr(engine, '_cbf_safe_retreats', 0)),
        physical_shield_evaluated=bool(engine.physical_feedback),
        sgm_memir_diagnostics=(
            engine._traffic_treatment.sgm_memir.diagnostics()
            if engine._traffic_treatment is not None and getattr(engine._traffic_treatment, 'sgm_memir', None) is not None
            else None
        ),
        strict_conservation_ok=frame.state['mes_wms']['summary']['conservation_ok'],
        completed_wagon_bom_coverage=frame.state['subline_kitting']['completed_wagon_bom_coverage_ratio'],
        wms_stockout_holds=len(session.mes_wms._stockout_holds),
        wall_s=perf_counter() - start,
    )
    return row


def run_saturated_v290(case: dict) -> dict:
    start = perf_counter()
    seed, scenario, mode = case['seed'], case['scenario'], case['arm']
    horizon = case.get('horizon_s', 7200)
    engine = SaturatedEngine(seed, 100, horizon, mode, native=True, scenario=scenario)
    engine._settle()
    engine._advance_to(horizon)
    raw = metrics(engine)
    assigned = sum(j.assigned_s is not None for j in engine.jobs)
    done = raw['completed_transports']
    active = sum(a.job is not None and a.job.delivered_s is None for a in engine.agents)
    conserved = len(engine.jobs) == len(engine.pending) + active + done and assigned == active + done
    row = common_metrics(raw, engine)
    row.update(
        cell=scenario, scenario=scenario, seed=seed, arm=mode, mode=mode,
        fleet=100, horizon_s=horizon, strict_conservation_ok=conserved,
        demand_sha256=digest(dict(scenario=scenario, seed=seed, fleet=100, horizon_s=horizon)),
        cohort_sha256=digest(dict(scenario=scenario, seed=seed)),
        shock_trace_sha256=digest(dict(kind='saturated')),
        livelocks=engine.monitor.livelock_episodes,
        cbf_violations=engine.headway_violations if engine.physical_feedback else 0,
        cbf_unapplied_interventions=int(getattr(engine, '_cbf_unapplied_interventions', 0)),
        cbf_safe_retreats=int(getattr(engine, '_cbf_safe_retreats', 0)),
        physical_shield_evaluated=bool(engine.physical_feedback),
        hard_tier_preempt_violations=engine.commitment_guard.audit.hard_tier_preempt_violations,
        stranded_tours=sum(
            a.job is not None and not any(ev[3] and ev[3][0] is a for ev in engine.events)
            for a in engine.agents
        ),
        completed_wagon_bom_coverage=None,  # Not applicable to wagon-free saturated traffic benchmark
        bom_gate_applicable=False,
        sgm_memir_diagnostics=(
            engine._traffic_treatment.sgm_memir.diagnostics()
            if engine._traffic_treatment is not None and getattr(engine._traffic_treatment, 'sgm_memir', None) is not None
            else None
        ),
        wall_s=perf_counter() - start,
    )
    return row


def worker(case: dict) -> dict:
    clean_case = {k: v for k, v in case.items() if k not in {'protocol_sha256', 'spec_path'}}
    if SEEDS[0] <= case['seed'] <= SEEDS[-1]:
        spec_path = Path(case.get('spec_path', HERE / SPEC_NAME))
        try:
            sealed = freeze(spec_path, require_existing=True)
            case_sha = digest(clean_case)
        except (FileNotFoundError, TypeError, ValueError) as exc:
            raise RuntimeError(f'Invalid frozen protocol seal or blind case data: {exc}') from exc
        expected_payload = protocol()
        expected_sha = digest(expected_payload)
        sealed_payload = {k: v for k, v in sealed.items() if k != 'frozen_protocol_sha256'}
        if sealed != dict(expected_payload, frozen_protocol_sha256=expected_sha) or digest(sealed_payload) != expected_sha:
            raise RuntimeError('Frozen protocol seal differs from the live canonical protocol')
        if case.get('protocol_sha256') != expected_sha:
            raise RuntimeError('Blind case protocol_sha256 differs from the live canonical protocol')
        canonical_case_hashes = {digest(c) for c in blind_cases(smoke=False)}
        if case_sha not in canonical_case_hashes:
            raise RuntimeError('Blind case is outside the canonical case plan')
    else:
        case_sha = digest(clean_case)
    row = run_saturated_v290(case) if case['suite'] == 'B_saturated' else run_production_v290(case)
    row['suite'] = case['suite']
    if case.get('protocol_sha256'):
        row['frozen_protocol_sha256'] = case['protocol_sha256']
    row['case_sha256'] = case_sha
    return row


def wilcoxon_pairs(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], dict] = {}
    for r in rows:
        groups.setdefault((r['suite'], r['cell']), {})[r['seed'], r['arm']] = r
    ps, results = {}, []
    rng = np.random.default_rng(RNG_SEED)
    draws = {n: rng.integers(0, n, size=(BOOTSTRAPS, n)) for n in (1, 5, 20)}
    for (suite, cell), group in sorted(groups.items()):
        baseline = T0 if suite == 'B_saturated' else BASELINE
        arms = sorted({a for _, a in group})
        seeds = sorted({s for s, _ in group})
        comparators = [(a, baseline) for a in arms if a != baseline]
        # Explicit v2.9.0 vs v2.8.0 head-to-head comparison on Suite B cyclic & Suite A steady
        if suite == 'B_saturated' and {T6, T3} <= set(arms):
            comparators.append((T6, T3))
        if suite == 'A_steady' and {'T6_SGM_MEMIR', 'T3_EACPSIPP'} <= set(arms):
            comparators.append(('T6_SGM_MEMIR', 'T3_EACPSIPP'))
        for (arm, control), key in product(comparators, SAT if suite == 'B_saturated' else RAIL):
            r = dict(
                suite=suite, cell=cell, arm=arm, comparator=control, endpoint=key, n_pairs=len(seeds),
                paired_deltas=None, raw_p=None, p_holm=None, t_ci95=None, bootstrap_ci95=None,
                superior=False, harm=False, noninferior=False, ni_p_holm=None,
            )
            i = len(results)
            results.append(r)
            left = [group[seed, arm][key] for seed in seeds]
            right = [group[seed, control][key] for seed in seeds]
            if any(x is None for x in (*left, *right)):
                continue
            deltas = np.round(np.subtract(left, right), 10)
            center = float(deltas.mean())
            n = len(seeds)
            hw = float(t.ppf(0.975, n - 1)) * stdev(deltas.tolist()) / sqrt(n) if n > 1 else 0.0
            boot = np.quantile(deltas[draws[n]].mean(axis=1), (0.025, 0.975)).tolist()
            raw = signed_rank(deltas, 'two-sided')
            ps[i, 'difference'] = raw
            r.update(
                paired_deltas=deltas.tolist(), mean_delta=center,
                arm_mean=mean(left), comparator_mean=mean(right),
                raw_p=raw, t_ci95=[center - hw, center + hw], bootstrap_ci95=boot,
            )
            if key == 'completion_ratio' and suite == 'A_steady' and control == BASELINE:
                ps[i, 'ni'] = signed_rank(np.round(deltas - MARGIN, 10), 'greater')
    adjusted = adjust_holm(ps)
    for i, row in enumerate(results):
        if row['raw_p'] is None:
            continue
        orient = -1 if row['endpoint'] in LOWER else 1
        low, high = zip(*(sorted(orient * v for v in row[k]) for k in ('t_ci95', 'bootstrap_ci95')))
        p = adjusted[i, 'difference']
        row.update(
            p_holm=p,
            superior=bool(p <= ALPHA and min(low) > 0),
            harm=bool(p <= ALPHA and max(high) < 0),
        )
        if (i, 'ni') in adjusted:
            p_ni = adjusted[i, 'ni']
            row.update(ni_p_holm=p_ni, noninferior=bool(p_ni <= ALPHA and min(low) > MARGIN))
    return results


def blind_summary(rows: list[dict], spec: dict, smoke: bool = False) -> dict:
    expected = blind_cases(smoke=smoke)
    expected_keys = {(c['suite'], c['cell'], c['arm'], c['seed']) for c in expected}
    observed_keys = [(r.get('suite'), r.get('cell'), r.get('arm'), r.get('seed')) for r in rows]
    unique_observed = set(observed_keys)
    panel_complete = len(rows) == len(expected) and len(unique_observed) == len(rows) and unique_observed == expected_keys
    # The pre-registered paired comparisons and Holm family require the complete panel.
    comparisons = wilcoxon_pairs(rows) if panel_complete else []
    promotion = {}
    for arm in [a for a in STEADY_ARMS if a != BASELINE]:
        mode = ARM_MODE[arm]
        arm_rows = [r for r in rows if r['arm'] in (arm, BASELINE, mode, T0)]
        diffs = [r for r in comparisons if (r['arm'], r['comparator']) == (arm, BASELINE)]
        ni = [r['cell'] for r in diffs if r['noninferior']]
        harm = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in MAJOR and r['harm']]
        superior = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in SUPERIORITY and r['superior']]
        missing = [f'{r["cell"]}/{r["endpoint"]}' for r in diffs if r['endpoint'] in MAJOR and r['raw_p'] is None]
        safety = bool(arm_rows and any(r['arm'] == arm for r in arm_rows) and all(map(safe_v290, arm_rows)))
        qualify = not smoke and panel_complete and safety and len(ni) == 5 and not harm and not missing and bool(superior)
        promotion[arm] = dict(
            decision='I5_ELIGIBLE' if qualify else 'HOLD / INCONCLUSIVE',
            safety=safety,
            completion_noninferior_regimes=ni,
            adjusted_harm=harm,
            adjusted_superiority=superior,
            undefined_major_endpoints=missing,
        )

    saturated_cards = {}
    for scenario in (TREE, CYCLIC):
        scenario_rows = [r for r in rows if r.get('suite') == 'B_saturated' and r.get('cell') == scenario]
        saturated_cards[scenario] = dict(
            assigned_runs=sum(c['suite'] == 'B_saturated' and c['cell'] == scenario for c in expected),
            observed_runs=len(scenario_rows),
            safe_runs=sum(map(safe_v290, scenario_rows)),
            physical_shield_evaluated_runs=sum(bool(r.get('physical_shield_evaluated')) for r in scenario_rows),
            decisions={
                mode: dict(
                    adjusted_superiority=[
                        r['endpoint'] for r in comparisons
                        if r['cell'] == scenario and r['arm'] == mode and r['comparator'] == T0 and r['superior']
                    ],
                    adjusted_harm=[
                        r['endpoint'] for r in comparisons
                        if r['cell'] == scenario and r['arm'] == mode and r['comparator'] == T0 and r['harm']
                    ],
                    undefined_major_endpoints=[
                        r['endpoint'] for r in comparisons
                        if r['cell'] == scenario and r['arm'] == mode and r['comparator'] == T0
                        and r['endpoint'] in MAJOR and r['raw_p'] is None
                    ],
                )
                for mode in SATURATED_ARMS[1:]
            },
        )

    suite_b_safe = all(
        card['safe_runs'] == card['assigned_runs'] and card['observed_runs'] == card['assigned_runs']
        for card in saturated_cards.values()
    )
    combined_promotion = {}
    for arm in [a for a in STEADY_ARMS if a != BASELINE]:
        mode = ARM_MODE[arm]
        suite_a = promotion[arm]
        tree_card = saturated_cards[TREE]['decisions'][mode]
        cyc_card = saturated_cards[CYCLIC]['decisions'][mode]
        suite_b_harms = [
            *(f'{TREE}/{ep}' for ep in tree_card['adjusted_harm']),
            *(f'{CYCLIC}/{ep}' for ep in cyc_card['adjusted_harm']),
        ]
        suite_b_missing = [
            *(f'{TREE}/{ep}' for ep in tree_card['undefined_major_endpoints']),
            *(f'{CYCLIC}/{ep}' for ep in cyc_card['undefined_major_endpoints']),
        ]
        suite_b_cyclic_sup = list(cyc_card['adjusted_superiority'])
        combined_ok = (
            not smoke
            and panel_complete
            and suite_a['decision'] == 'I5_ELIGIBLE'
            and suite_b_safe
            and not suite_b_harms
            and not suite_b_missing
            and bool(suite_b_cyclic_sup)
        )
        combined_promotion[arm] = dict(
            decision='I5_ELIGIBLE' if combined_ok else 'HOLD / INCONCLUSIVE',
            mapped_traffic_mode=mode,
            suite_A_decision=suite_a['decision'],
            suite_B_safe=suite_b_safe,
            suite_B_adjusted_harm=suite_b_harms,
            suite_B_undefined_major=suite_b_missing,
            suite_B_cyclic_superiority=suite_b_cyclic_sup,
        )

    activation = {
        cell: {
            arm: {key: sum(r[key] for r in rows if r['cell'] == cell and r['arm'] == arm) for key in ACTIVATION}
            for arm in NATURAL_ARMS
        }
        for cell in DYNAMIC
    }
    scorecards = dict(
        suite_A_railway=dict(promotion=promotion, natural_activation=activation),
        suite_B_saturated=saturated_cards,
        combined_promotion=combined_promotion,
    )
    return dict(
        run_id=RUN_ID,
        schema='amr.v290.w3_blind.v1',
        workers=16,
        smoke=smoke,
        runs=rows,
        cell_means=cell_means(rows, (*METRICS, 'completion_ratio')),
        frozen_protocol_sha256=spec['frozen_protocol_sha256'],
        case_plan_sha256=spec['case_plan_sha256'],
        panel_complete=panel_complete,
        missing_cases_count=len(expected_keys - unique_observed),
        duplicate_cases_count=len(observed_keys) - len(unique_observed),
        paired_hashes=paired_hashes(rows) if panel_complete else {},
        comparisons=comparisons,
        scorecards=scorecards,
        scoring=spec['scoring'],
        safety_failures=[(r['cell'], r['seed'], r['arm']) for r in rows if not safe_v290(r)],
    )


def main() -> None:
    ap = ArgumentParser(description=__doc__)
    ap.add_argument('--stage', choices=('freeze', 'blind'), default='blind')
    ap.add_argument('--smoke', action='store_true')
    ap.add_argument('--out-dir', type=Path, default=HERE)
    args = ap.parse_args()
    spec_path = args.out_dir / SPEC_NAME
    if args.stage == 'freeze':
        spec = freeze(spec_path, require_existing=False)
        print(spec['frozen_protocol_sha256'], flush=True)
        return
    spec = freeze(spec_path, require_existing=not args.smoke)
    custody = spec['frozen_protocol_sha256']
    assigned = [dict(c, protocol_sha256=custody, spec_path=str(spec_path)) for c in blind_cases(smoke=args.smoke)]
    ckpt = args.out_dir / ('.w3_smoke_checkpoints' if args.smoke else '.w3_checkpoints')
    rows = run_cases(worker, assigned, ckpt, custody)
    if spec != freeze(spec_path, require_existing=not args.smoke):
        raise ValueError('Protocol changed during W3 blind execution')
    data = blind_summary(rows, spec, smoke=args.smoke)
    if not args.smoke:
        dump(args.out_dir / BLIND_NAME, data)
    rmtree(ckpt)
    print(f'\n=== W3 BLIND CONFIRMATION COMPLETE ({len(rows)} runs, {len(data["safety_failures"])} safety failures) ===', flush=True)
    for arm, card in data['scorecards']['combined_promotion'].items():
        print(f'  {arm:15s}: COMBINED={card["decision"]} | SuiteA={card["suite_A_decision"]} | SuiteB_harms={card["suite_B_adjusted_harm"]} | Cyclic_sup={card["suite_B_cyclic_superiority"]}', flush=True)


if __name__ == '__main__':
    main()
