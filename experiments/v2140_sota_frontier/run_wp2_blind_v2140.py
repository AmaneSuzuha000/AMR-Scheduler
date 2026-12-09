"""Register and validate Track 1 confirmation with per-assignment blind custody."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from functools import lru_cache
from importlib.metadata import version
from itertools import product
import json
from pathlib import Path
from platform import python_version
from statistics import mean
import sys
from types import SimpleNamespace

if __package__ in {None, ''}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scipy.stats import beta

from amr_sched.algorithms.bmf_fj import non_nested_rf_fleet
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.production_ceiling import compute_production_ceiling_v2
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from experiments.v2120_scientific_breakthroughs.wp4_statistics import holm
from experiments.v2130_core_sched_ie.run_wp2_blind_v2130 import (
    CHECKPOINTS, ENDPOINTS, EXCLUDED_PARTS, EXECUTABLE_FILES, EXECUTABLE_PREFIXES, HARDWARE,
    NATIVES, NATIVE_OVERRIDES, RAILWAY, SAFETY, SHOCKS, STRONG, _audit_a0, _checkpoint, _comparison,
    _execution_lock, _file_record, _git_files, _live, _load_checkpoint, _nonnegative_count,
    _nonnegative_number, _observations, _placement, _read, _registered_shield_sha256,
    _seal, _workload_inputs, _write, digest, install_shock, scenario, score_production_run, DEADLINE_S,
)
from experiments.v2140_sota_frontier.run_wp2_dev_v2140 import CONFIG, GreedyRegistry, M1, PriorityRegistry, settings

VERSION = '2.14.0'
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FREEZE = 'p_v2140_algo_freeze.spec'
PROTOCOL = 'p_v2140_frozen_protocol.spec'
BLIND = 'p_v2140_blind_confirmation.json'
DEV = 'wp2_dev_ablation_v2140.json'
CANDIDATE, VARIANT = 'G5_CoRe_v2', 'V2_M1_M3b'
ARMS = (STRONG, M1, CANDIDATE)
STRATA = (('R1', 12), ('R1', 14), ('R1', 19), ('R1_Mix', 19), ('R3_Cal', 20), ('R5_Cal', 20))
BLIND_SEEDS, SMOKE_SEEDS = tuple(range(14101, 14121)), (21402,)
FAMILY_A = ('A: G5_CoRe_v2 vs G4_M1_v213 and G2_StrongB0 at the same N in six steady strata; '
            'completed_wagons, within_3h_from_arrival_rate, restricted_turnaround_from_arrival_s')
FAMILY_B = ('B: R1 G5_CoRe_v2 and G4_M1_v213 at N=12 and N=14 vs their own N=19; '
            'seed reliability for 50/50 completed_wagons and at least 95% within_3h_from_arrival_rate; fleet BOM cost')
# Illustrative relative purchase-cost units, parameterized by vehicle class.
UNIT_COSTS = dict.fromkeys(sorted({v.name for v in non_nested_rf_fleet(24)}), 1.)


def algorithm_manifest(root=ROOT):
    root = Path(root)
    project = (root / 'pyproject.toml').read_text(encoding='utf-8').split('[project]', 1)[1].split('\n[', 1)[0]
    if f'version = "{VERSION}"' not in project.splitlines():
        raise ValueError(f'Freeze requires project version {VERSION}')
    stage = HERE.relative_to(ROOT).as_posix() + '/'
    prefixes = (*EXECUTABLE_PREFIXES, stage, 'experiments/v2100_codesign_sota/',
                'experiments/v270_commitment_dynamic_opt/', 'experiments/v290_world_sota/')

    def included(name):
        path = Path(name)
        if EXCLUDED_PARTS.intersection(path.parts) or path.suffix.lower() in {'.dll', '.so', '.dylib'}:
            return False
        if name in EXECUTABLE_FILES or name == stage + DEV:
            return True
        if name.startswith(stage):
            return path.suffix == '.py' and path.parent.as_posix() == stage.rstrip('/')
        return name.startswith(prefixes) and (not name.startswith('experiments/') or path.suffix == '.py')

    paths = _git_files(root, '--cached') | _git_files(root, '--others', '--exclude-standard')
    files = {name: _file_record(root / name) for name in sorted(paths) if included(name) and (root / name).is_file()}
    files.update({name: _file_record(root / name) for name in NATIVES})
    import os
    overrides = {}
    for key, native in zip(NATIVE_OVERRIDES, NATIVES[1:]):
        if path := os.environ.get(key):
            overrides[key] = _file_record(Path(path))
            if overrides[key] != files[native]:
                raise ValueError(f'{key} differs from the sealed release DLL')
    payload = dict(schema='amr.v2140.wp2.algorithm_manifest.v1', version=VERSION, files=files,
                   native_overrides=overrides, versions={'python': python_version(), **{
                       name: version(name) for name in ('numpy', 'scipy', 'ortools', 'jsonschema')}}, **HARDWARE)
    return dict(payload, algorithm_sha256=digest(payload))


def _panel(smoke):
    if smoke:
        groups = [('primary', 'steady', (('R3_Cal', 20),), SMOKE_SEEDS)]
    else:
        groups = [('primary', 'steady', STRATA, BLIND_SEEDS),
                  ('parity', 'steady', (('R1', 24),), BLIND_SEEDS[:10]),
                  *(('shock', shock, (('R3_Cal', 20),), BLIND_SEEDS[:5]) for shock in SHOCKS)]
    return [dict(panel=panel, shock=shock, regime=regime, fleet=fleet, seed=seed, arm=arm)
            for panel, shock, strata, seeds in groups for (regime, fleet), seed, arm in product(strata, seeds, ARMS)]


def _protocol(freeze, smoke):
    assignments = _panel(smoke)
    payload = dict(schema='amr.v2140.wp2.frozen_protocol.v1', mode='SMOKE' if smoke else 'BLIND',
                   track=1, scenario=RAILWAY, authority='A0_FIXED_STRICT', preset='M2-Ext',
                   traffic_planner='T6_sgm_memir', native_planar_cbf=True, workers=8, version=VERSION,
                   algorithm_sha256=freeze['algorithm_sha256'], arms=list(ARMS), promoted_variant=VARIANT,
                   arm_controller_configs={arm: asdict(settings(arm if arm != CANDIDATE else VARIANT)['core_sched_config'])
                                           for arm in (M1, CANDIDATE)}, controller_defaults=asdict(CONFIG),
                   observation=dict(shift='regime shift', followup_s=DEADLINE_S, cohort='half-open exogenous arrivals'),
                   shock_recipe=dict(start_s=21600, duration_s=7200, bogie_bays_offline=1, fleet_attrition_fraction=.2,
                                     heavy_added_wagons=8, forced_wheelset_rework_probability=.9),
                   inference=dict(alpha=.05, primary_family={'A': FAMILY_A, 'B': FAMILY_B},
                                  family_a_production_claims=36, references=[M1, STRONG],
                                  endpoints=[dict(metric=m, favorable_direction=d, margin=ni) for m, d, ni in ENDPOINTS],
                                  sign_test='Exact one-sided paired sign on margin-adjusted differences, omitting ties',
                                  sensitivity='Exact two-sided paired Wilcoxon, with Holm over Family A',
                                  reliability='Exact one-sided 95% Clopper-Pearson bounds per arm, fleet, and criterion',
                                  fleet_unit_cost_assumptions=UNIT_COSTS, excluded_costs=['chargers', 'facilities']),
                   ceiling='Retrospective realized recipe, ceiling_v2', assignments=assignments,
                   assignment_count=len(assignments), **HARDWARE)
    return dict(payload, protocol_sha256=digest(payload))


def validate_development(path, freeze):
    dev = _read(path)
    key = (HERE / DEV).relative_to(ROOT).as_posix()
    expected = dict(scope='WP2-Dev', scenario=RAILWAY, authority='A0_FIXED_STRICT', preset='M2-Ext',
                    native_planar_cbf=True, traffic_planner='T6_sgm_memir', ceiling_v2_inversions=[],
                    conservation_failures=0, safety_totals=dict.fromkeys(SAFETY, 0), **HARDWARE)
    if (_file_record(path) != freeze['files'][key] or
            dev['content_sha256'] != digest({k: v for k, v in dev.items() if k != 'content_sha256'}) or
            any(dev.get(k) != v for k, v in expected.items()) or
            dev['promotion'].get('arm') != CANDIDATE or dev['promotion'].get('variant') != VARIANT):
        raise ValueError('Development custody or promotion validation failed')
    return dev


@lru_cache(maxsize=64)
def _ceiling(regime_id, n, seed, shock, smoke):
    regime, workload, overrides, _ = _workload_inputs(regime_id, n, seed, shock, smoke)
    kwargs = dict(shift_hours=regime.shift_hours, bay_capacities_override=regime.bays, fleet_size=n,
                  repair_class_mix=regime.class_mix, seed=seed, wagon_class_overrides=overrides.get('wagon_class_overrides'))
    ceiling = compute_production_ceiling_v2(scenario(RAILWAY), workload, **kwargs)
    if forced := overrides.get('forced_wheelset_rework'):
        realized = {wid: set(flags) for wid, flags in ceiling.realized_rework.items()}
        for wid in forced:
            realized[wid].add('wheelset')
        ceiling = compute_production_ceiling_v2(scenario(RAILWAY), workload, realized_rework=realized, **kwargs)
    return ceiling


def _run_assignment(case, smoke):
    if case not in _panel(smoke):
        raise ValueError('Assignment is outside the registered panel')
    rid, n, seed, shock, arm = (case[k] for k in ('regime', 'fleet', 'seed', 'shock', 'arm'))
    regime, workload, overrides, recipe = _workload_inputs(rid, n, seed, shock, smoke)
    window = regime.shift_hours * 3600
    followup = window + DEADLINE_S
    spec = scenario(RAILWAY)
    session = UnifiedSession.from_preset(
        'wp2-blind-v2140', spec, preset='M2-Ext', workload=workload,
        config=RunConfig(seed=seed, fleet_size=n, horizon_s=followup), tick_s=window, frame_retention=1,
        shift_calendar=ShiftCalendar.preset(regime.shift_hours),
        algorithm_registry=PriorityRegistry() if arm == CANDIDATE else GreedyRegistry(),
        repair_class_mix=regime.class_mix, station_priority_mode='spt', bay_capacities_override=regime.bays,
        due_allowance_multiplier=regime.due_multiplier, fleet_model='non_nested_5class', physical_feedback=True,
        reservation_backend='native', **settings(VARIANT if arm == CANDIDATE else arm), **overrides)
    engine = session._engine
    _audit_a0(spec, engine)
    shield = _live(engine, True)
    placement = _placement(engine, n)
    placement.update({key: engine._parking_audit[key] for key in ('authored_berths', 'overflow_berths', 'overflow_vehicles')})
    placement['placed_vehicles'] = sum(b['occupied_slots'] for b in placement['parking_berth_occupancy'].values())
    trace = dict(recipe)
    if trace:
        install_shock(session, trace)
    frame = session.run(window)
    conserved = frame.state['mes_wms']['summary']['conservation_ok']
    wait = engine.event_time_accounting()['reservation_wait_share']
    controller = engine._core_sched_joint
    joint = controller.audit() if controller else None
    if joint is not None:
        joint['replan_count'] = joint['replans']
    frame = session.run(followup)
    ceiling = _ceiling(rid, n, seed, shock, smoke)
    rework = set()
    for wid, flags in ceiling.realized_rework.items():
        observed = {c for c in ('bogie', 'wheelset') if engine._rework.get((wid, c), False)}
        if observed != set(flags):
            raise ValueError('Live recipe differs from certified recipe')
        if 'wheelset' in observed:
            rework.add(wid)
    score = score_production_run(engine.wagons, engine._exogenous_arrivals, engine._wagon_admitted_s, rework,
                                 window_end_s=window, observed_through_s=followup)
    return dict(case, **score, **placement, **_observations(engine, shield, trace), **HARDWARE,
                demand_sha256=digest([asdict(w) for w in workload.wagons]), shock_trace=trace,
                joint_at_shift=joint, replan_count=controller.audit()['replans'] if controller else 0,
                reservation_wait_share=wait, ceiling_v2=asdict(ceiling),
                strict_conservation_ok=conserved and frame.state['mes_wms']['summary']['conservation_ok'])


def _verify_row(case, row, smoke, shield):
    if any(row.get(key) != value for key, value in (case | HARDWARE).items()):
        raise ValueError('Evidence assignment or hardware boundary mismatch')
    regime, workload, _, recipe = _workload_inputs(case['regime'], case['fleet'], case['seed'], case['shock'], smoke)
    if row.get('demand_sha256') != digest([asdict(w) for w in workload.wagons]):
        raise ValueError('Registered demand SHA-256 mismatch')
    if row.get('shield_sha256') != shield:
        raise ValueError('Registered planar shield SHA-256 mismatch')
    parking = dict(overflow_berths=0, overflow_vehicles=0, authored_berths=24, placed_vehicles=case['fleet'])
    if any(type(row.get(k)) is not int or row[k] != exp for k, exp in parking.items()):
        raise ValueError('Invalid authored parking evidence')
    if row['fleet_class_counts'] != Counter(v.name for v in non_nested_rf_fleet(case['fleet'])):
        raise ValueError('Registered fleet BOM mismatch')
    joint = row['joint_at_shift']
    if (type(row.get('replan_count')) is not int or row['replan_count'] != 0 or
            (joint is None) != (case['arm'] == STRONG) or
            (joint is not None and (type(joint.get('replan_count')) is not int or
                                    joint['replan_count'] != 0 or joint.get('replans') != 0))):
        raise ValueError('Invalid M4 replan count')
    if (set(row['safety']) != set(SAFETY) or not all(type(v) is int and v == 0 for v in row['safety'].values())
            or row['event_time_balance_ok'] is not True or row['strict_conservation_ok'] is not True
            or not 0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations']):
        raise ValueError('Invalid safety or runtime evidence')
    if digest(row['shock_trace']) != row['disturbance_sha256'] or any(row['shock_trace'].get(k) != v for k, v in recipe.items()):
        raise ValueError('Shock recipe or hash mismatch')
    wait = row['reservation_wait_share']
    if not _nonnegative_number(wait) or wait > 1:
        raise ValueError('Invalid reservation wait share')
    ceiling = _ceiling(case['regime'], case['fleet'], case['seed'], case['shock'], smoke)
    if digest(asdict(ceiling)) != digest(row['ceiling_v2']):
        raise ValueError('Ceiling v2 certificate mismatch')
    wagons, arrivals, admissions, rework = {}, {}, {}, set()
    for outcome in row['wagon_outcomes']:
        wid = outcome['wagon_id']
        if not _nonnegative_count(wid) or wid in arrivals or type(outcome['rework']) is not bool:
            raise ValueError('Invalid wagon outcome identity')
        arrival, admitted, start, done = (outcome[k] for k in ('arrival_s', 'admitted_s', 'disassembly_start_s', 'completed_s'))
        if not _nonnegative_number(arrival) or any(at is not None and not _nonnegative_number(at)
                                                  for at in (admitted, start, done)):
            raise ValueError('Invalid wagon outcome milestone')
        arrivals[wid] = arrival
        if admitted is not None:
            admissions[wid] = admitted
        wagons[wid] = SimpleNamespace(disassembly_start_s=start, completed_s=done)
        if outcome['rework']:
            rework.add(wid)
    if arrivals != ceiling.exogenous_arrivals or rework != {wid for wid, flags in ceiling.realized_rework.items()
                                                           if 'wheelset' in flags}:
        raise ValueError('Outcome cohort or realized recipe disagrees with registered demand')
    window = regime.shift_hours * 3600
    scored = score_production_run(wagons, arrivals, admissions, rework, window_end_s=window,
                                 observed_through_s=window + DEADLINE_S)
    if digest(scored) != digest({key: row[key] for key in scored}):
        raise ValueError('Production endpoints disagree with wagon outcomes')
    if (row['completed_wagons'] > ceiling.max_completed_wagons_ub
            or row['within_3h_from_arrival_count'] > ceiling.max_within_3h_from_arrival_ub
            or any(w.completed_s is not None and w.completed_s + 1e-7 < ceiling.min_finish_s[wid]
                   for wid, w in wagons.items())):
        raise ValueError('Ceiling v2 inversion')


def _inference(rows):
    groups = {}
    for row in rows:
        key = (row['panel'], row['shock'], row['regime'], row['fleet'])
        groups.setdefault(key, {}).setdefault(row['arm'], {})[row['seed']] = row
    claims = []
    for (panel, shock, regime, fleet), by_arm in sorted(groups.items()):
        for ref in (M1, STRONG):
            paired = [(seed, by_arm[CANDIDATE][seed], row) for seed, row in sorted(by_arm[ref].items())]
            for metric, direction, margin in ENDPOINTS:
                claims.append(dict(panel=panel, shock=shock, regime=regime, fleet=fleet, candidate=CANDIDATE,
                                   reference=ref, metric=metric, favorable_direction=direction, margin=margin,
                                   primary=panel == 'primary', **_comparison(paired, metric, direction, margin)))
    primary = [claim for claim in claims if claim['primary']]
    holm(primary)
    holm([claim['wilcoxon'] for claim in primary])
    for claim in primary:
        claim['passed'] = claim['holm_p'] <= .05
    return claims


def reliability(successes, trials):
    return float(beta.ppf(.05, successes, trials - successes + 1)) if successes else 0.


def economic_pareto(rows, unit_costs=None):
    unit_costs = UNIT_COSTS if unit_costs is None else unit_costs
    if set(unit_costs) != set(UNIT_COSTS) or any(not _nonnegative_number(v) for v in unit_costs.values()):
        raise ValueError('Supply a finite nonnegative unit cost for each vehicle class')
    bom = {n: dict(sorted(Counter(v.name for v in non_nested_rf_fleet(n)).items())) for n in (12, 14, 19)}
    cost = {n: sum(qty * unit_costs[cls] for cls, qty in counts.items()) for n, counts in bom.items()}
    cohorts = []
    for arm, n in product((CANDIDATE, M1), bom):
        group = [r for r in rows if (r['panel'], r['regime'], r['fleet'], r['arm']) == ('primary', 'R1', n, arm)]
        criteria = {
            'completed_50_of_50': lambda r: r['eligible_wagons'] == r['completed_wagons'] == 50,
            'within_3h_at_least_95pct': lambda r: r['within_3h_from_arrival_rate'] >= .95,
        }
        results = {}
        for name, passes in (*criteria.items(), ('both', lambda r: all(test(r) for test in criteria.values()))):
            hits = sum(passes(r) for r in group)
            results[name] = dict(successes=hits, trials=len(group),
                                 cp_one_sided_95pct_lb=reliability(hits, len(group)) if group else None)
        cohorts.append(dict(arm=arm, fleet=n, reference_fleet=19, bom=bom[n], fleet_cost=cost[n],
                            fleet_cost_delta=cost[n] - cost[19], vehicle_count_change_pct=100 * (n / 19 - 1),
                            reliability=results, mean_completed_wagons=mean(r['completed_wagons'] for r in group) if group else None,
                            mean_within_3h_rate=mean(r['within_3h_from_arrival_rate'] for r in group) if group else None))
    for entry in cohorts:
        reference = next(r for r in cohorts if r['arm'] == entry['arm'] and r['fleet'] == 19)
        entry['reliability_lb_delta_vs_n19'] = {
            key: stat['cp_one_sided_95pct_lb'] - reference['reliability'][key]['cp_one_sided_95pct_lb']
            if stat['trials'] and reference['reliability'][key]['trials'] else None
            for key, stat in entry['reliability'].items()}

    evidence = [r for r in cohorts if r['reliability']['both']['trials']]

    def objectives(row):
        return (-row['fleet_cost'], row['mean_completed_wagons'], row['mean_within_3h_rate'],
                row['reliability']['both']['cp_one_sided_95pct_lb'])

    frontier = []
    for row in evidence:
        target = objectives(row)
        if not any(objectives(other) != target and all(a >= b for a, b in zip(objectives(other), target))
                   for other in evidence):
            frontier.append(dict(arm=row['arm'], fleet=row['fleet']))
    return dict(unit_cost_assumptions=unit_costs, cost_units='Illustrative relative vehicle purchase-cost units',
                excluded_costs=['chargers', 'facilities'], cohorts=cohorts, frontier=frontier)


def confirmation_artifact(protocol, rows):
    smoke = protocol['mode'] == 'SMOKE'
    if protocol != _protocol({'algorithm_sha256': protocol['algorithm_sha256']}, smoke):
        raise ValueError('Protocol differs from registered confirmation inputs')
    shield = _registered_shield_sha256()
    paired = {}
    for case, row in zip(protocol['assignments'], rows, strict=True):
        try:
            _verify_row(case, row, smoke, shield)
        except (KeyError, TypeError, OverflowError, ValueError) as exc:
            raise ValueError(f'Invalid production evidence for {case}: {exc}') from exc
        key = tuple(case[k] for k in ('panel', 'shock', 'regime', 'fleet', 'seed'))
        signature = digest([row[k] for k in ('demand_sha256', 'shock_trace', 'shield_sha256', 'ceiling_v2')])
        if paired.setdefault(key, signature) != signature:
            raise ValueError(f'Paired demand, shock, shield or ceiling mismatch for {key}')
    payload = dict(schema='amr.v2140.wp2.blind_confirmation.v1', version=VERSION, mode=protocol['mode'], track=1,
                   scenario=RAILWAY, algorithm_sha256=protocol['algorithm_sha256'], protocol_sha256=protocol['protocol_sha256'],
                   execution_count=len(rows), paired_cohort_count=len(paired), safety_totals=dict.fromkeys(SAFETY, 0),
                   bound_inversions=[], claims=_inference(rows), economic_pareto=economic_pareto(rows), runs=rows, **HARDWARE)
    return dict(payload, content_sha256=digest(payload))


def _verified_freeze(directory):
    freeze = _read(directory / FREEZE)
    if freeze != algorithm_manifest():
        raise ValueError('Algorithm inputs changed after freeze')
    return freeze


def _verified_protocol(directory, freeze, smoke):
    protocol = _read(directory / PROTOCOL)
    if protocol != _protocol(freeze, smoke):
        raise ValueError('Protocol differs from preregistration')
    return protocol


def _execute(directory, protocol, workers, smoke):
    checkpoints = directory / CHECKPOINTS
    with _execution_lock(checkpoints):
        cases = protocol['assignments']
        paths = [checkpoints / (digest(case) + '.json') for case in cases]
        rows = [None] * len(cases)
        missing = []
        for i, (case, path) in enumerate(zip(cases, paths, strict=True)):
            if path.exists():
                rows[i] = _load_checkpoint(path, protocol, case)
            else:
                missing.append(i)
        if missing:
            with ProcessPoolExecutor(max_workers=min(workers, len(missing))) as pool:
                jobs = {pool.submit(_run_assignment, cases[i], smoke): i for i in missing}
                shield = _registered_shield_sha256()
                for future in as_completed(jobs):
                    i = jobs[future]
                    rows[i] = future.result()
                    _verify_row(cases[i], rows[i], smoke, shield)
                    _write(paths[i], _checkpoint(protocol, cases[i], rows[i]))
                    print(f'{i + 1}/{len(cases)} {cases[i]}', flush=True)
        if protocol != _verified_protocol(directory, _verified_freeze(directory), smoke):
            raise ValueError('Protocol changed during execution')
        artifact = confirmation_artifact(protocol, rows)
        return _seal(directory / BLIND, json.loads(json.dumps(artifact)))


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ('--algo-freeze', '--blind-seal', '--run-blind', '--smoke'):
        group.add_argument(flag, action='store_true')
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    directory = args.out_dir.resolve() if args.out_dir else HERE
    if args.smoke and (args.out_dir is None or directory == ROOT or ROOT in directory.parents):
        parser.error('--smoke requires --out-dir outside the repository')
    if not args.smoke and directory != HERE:
        parser.error('Production custody stages use the release experiment directory')
    if args.algo_freeze or args.smoke:
        freeze = _seal(directory / FREEZE, algorithm_manifest())
    else:
        freeze = _verified_freeze(directory)
    if args.algo_freeze:
        print(freeze['algorithm_sha256'])
        return
    validate_development(HERE / DEV, freeze)
    if args.blind_seal or args.smoke:
        protocol = _seal(directory / PROTOCOL, _protocol(freeze, args.smoke))
    else:
        protocol = _verified_protocol(directory, freeze, False)
    if args.blind_seal:
        print(protocol['protocol_sha256'], protocol['assignment_count'])
        return
    artifact = _execute(directory, protocol, args.workers if not args.smoke else 2, args.smoke)
    print(artifact['content_sha256'], artifact['execution_count'])


if __name__ == '__main__':
    main()
