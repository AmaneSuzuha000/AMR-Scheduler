"""Execute the seven-step W3 gate. Run with python -B run_w3_gate.py."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from itertools import combinations, product
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter

os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parents[2]))
sys.path.insert(0, str(OUT))

import numpy as np
import scipy
from scipy.stats import rankdata

from bounds import bogie_service_bound
from dispatch import (ABLATIONS, BASELINES, CRITICAL, DFL, EDGE_NAMES, GAMMA, GLOBAL_NAMES,
                      MAIN, MESO, NEAREST, NO_CAP, NO_KIT, NO_LOOK, NO_MESO, OR, ORACLE, PIPE_WINDOW,
                      RL, DispatchSim, workload_for)
from learning import (ROLLOUT_S, TD_SECONDS, TD_STEPS, CounterfactualCollector, TDCollector,
                      fit_counterfactual, fit_td)
from amr_sched.rf_mars.kitting_dag import DAY_S
from amr_sched.rf_mars.schema import EVIDENCE_LEVEL, FROZEN_MAP01, FROZEN_MAP02
from amr_sched.rf_mars.simulator import RunConfig, relaxed_wagon_oracle
from amr_sched.rf_mars.topologies import build_topology

DEV = ('Workshop-A', 'Workshop-C')
OOD = ('Workshop-D', 'Workshop-E', 'MAP01_v2')
DEV_SEEDS = tuple(range(2001, 2011))
OOD_SEEDS = tuple(range(3001, 3011))
FLEET = 12
METRICS = ('on_time_pp', 'mean_kitting_wait_min', 'daily_wagons', 'heavy_misallocation_pp')
MEDIATORS = ('heavy_substitutions', 'heavy_bad_seconds', 'bogie_queue_wall_min', 'starved_jobs')
HIGHER = {'on_time_pp', 'daily_wagons'}
ABLATION_PAIRS = ((OR, NO_CAP), (OR, NO_KIT), (MESO, NO_MESO), (ORACLE, NO_LOOK))
PRIMARY = ((RL, OR), (RL, DFL), (DFL, OR))
BOOTSTRAPS = 10_000


@dataclass(frozen=True)
class Case:
    split: str
    topology: str
    seed: int
    arm: str
    collect: str = ''
    model: tuple = ()
    round: int = 0

    def __post_init__(self):
        if self.split == 'dev':
            assert self.topology in DEV and self.seed in DEV_SEEDS
        elif self.split == 'ood':
            assert self.topology in OOD and self.seed in OOD_SEEDS and not self.collect
            assert self.arm not in (DFL, RL) or self.model
        else:
            raise ValueError(self.split)


def digest(self):
    return sha256(json.dumps(self, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def frozen_sources():
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in (FROZEN_MAP01, FROZEN_MAP02)}


def code_sources():
    scripts = tuple(sorted(OUT.glob('*.py')))
    benchmark = tuple(sorted((OUT.parents[2] / 'amr_sched' / 'rf_mars').glob('*.py')))
    return {str(p.relative_to(OUT.parents[2])).replace('\\', '/'): sha256(p.read_bytes()).hexdigest()
            for p in (*scripts, *benchmark)}


def cases(split, arms, collect='', models=None, round_index=0):
    maps, seeds = (DEV, DEV_SEEDS) if split == 'dev' else (OOD, OOD_SEEDS)
    return [Case(split, topo, seed, arm, collect, tuple((models or {}).get(arm, ())), round_index)
            for topo, seed, arm in product(maps, seeds, arms)]


def execute(case):
    if case.collect:
        assert case.split == 'dev'
    topology = build_topology(case.topology)
    workload = workload_for(case.seed)
    config = RunConfig(fleet_size=FLEET, seed=case.seed, policy='guarded')
    if case.collect == 'dfl':
        collector = CounterfactualCollector(case.seed + 73000)
    elif case.collect == 'td':
        collector = TDCollector()
    else:
        collector = None
    explore = np.random.default_rng(case.seed * 100 + 7 * case.round + DEV.index(case.topology)) if case.collect == 'td' else None
    sim = DispatchSim(topology, workload, config, case.arm, case.model, collector, explore)
    r = sim.run()
    assert all(n == 0 for n in r['safety'].values()), (case, r['safety'])
    assert r['traffic']['reservation_closure_conflicts'] >= 0
    k, m = r['system_kpis'], r['metrics']
    assert k['little_law']['exact_residual'] == '0', case
    assert k['deadline_eligible'] == 72 and m['active'] > 0 and k['kitting_wait_observations'] > 0, case
    assert m.get('substitution_with_queued_bogie', 0) <= m.get('substitution', 0) <= m['active'], case
    if case.collect == 'dfl':
        return {'topology': case.topology, 'seed': case.seed, 'samples': collector.rows,
                'trace_sha256': r['trace_sha256']}
    if case.collect == 'td':
        return {**collector.finish(sim), 'trace_sha256': r['trace_sha256'],
                'seed': case.seed, 'topology': case.topology}
    upper = relaxed_wagon_oracle(topology, workload, config) if case.arm == ORACLE else None
    if upper:
        upper.update(bogie_service_bound(topology, workload, config, upper['per_wagon_lower_bound_s']))
        assert k['within_3h_wagons'] <= upper['within_3h_bogie_service_upper_bound'] <= upper['within_3h_upper_bound'], case
        assert k['daily_wagon_throughput'] <= upper['completion_upper_bound'], case
    latency = {kind: {'n': len(xs), 'p95': float(np.percentile(xs, 95)), 'samples': xs}
               for kind, xs in r['latency'].items()}
    traffic = {key: r['traffic'][key] for key in ('reservation_delays', 'reservation_alternates',
               'max_queue_wait_s', 'transports_released', 'transports_assigned', 'transports_delivered',
               'delivered_by_phase', 'obstacle_crossings_admitted', 'reservation_closure_conflicts')}
    metrics = dict(on_time_pp=100 * k['within_3h_rate'], mean_kitting_wait_min=k['mean_kitting_wait_s'] / 60,
                   daily_wagons=k['daily_wagon_throughput'],
                   heavy_misallocation_pp=100 * m.get('substitution_with_queued_bogie', 0) / m['active'],
                   heavy_substitutions=m.get('heavy_substitutions', 0),
                   heavy_bad_seconds=m.get('substitution_with_queued_bogie', 0),
                   bogie_queue_wall_min=m.get('bogie_queue_wall_s', 0) / 60,
                   starved_jobs=r['liveness']['dispatch_starved_jobs'])
    return {**asdict(case), 'model': bool(case.model), 'workload_sha256': digest(asdict(workload)),
            'trace_sha256': r['trace_sha256'], 'metrics': metrics, 'heavy': m, 'safety': r['safety'],
            'liveness': r['liveness'], 'traffic': traffic, 'latency': latency,
            'system': {key: k[key] for key in ('arrived_wagons', 'completed_wagons', 'deadline_eligible',
                       'within_3h_wagons', 'unfinished_wagons', 'daily_target_met', 'kitting_wait_observations',
                       'mean_completed_turnaround_s', 'little_law')},
            'controllability': r['controllability'], 'oracle_pipeline': r['oracle_pipeline'],
            'relaxed_bound': {k: v for k, v in upper.items() if k != 'per_wagon_lower_bound_s'} if upper else None}


def exact_signed_rank(differences):
    # All sign flips of observed midranks, conditional on the observed absolute differences.
    d = np.round(differences, 10)
    d = d[d != 0]
    n = len(d)
    if n == 0:
        return 1.0, 0.0, 0
    ranks = rankdata(np.abs(d), method='average')
    signed = 2 * ranks.astype(float)
    totals = np.array([0.0])
    for rank in signed:
        totals = np.r_[totals + rank, totals - rank]
    observed = float(np.dot(np.sign(d), signed))
    w = float(min(ranks[d > 0].sum(), ranks[d < 0].sum()))
    return float(np.mean(np.abs(totals) >= abs(observed))), w, n


def paired(a, b, draws):
    v = np.asarray(a) - np.asarray(b)
    p, w, n = exact_signed_rank(v)
    rounded = np.round(v, 10)
    return {'mean': float(v.mean()), 'ci95': np.percentile(v[draws].mean(axis=1), (2.5, 97.5)).tolist(),
            'p_exact_wilcoxon': p, 'wilcoxon_w': w, 'n_nonzero': n, 'per_seed_delta': v.tolist(),
            'n_positive': int(np.sum(rounded > 0)), 'n_negative': int(np.sum(rounded < 0)),
            'n_equal': int(np.sum(rounded == 0))}


def holm(family):
    prior = 0.
    for i, item in enumerate(sorted(family, key=lambda x: x['p_exact_wilcoxon'])):
        prior = max(prior, min(1., (len(family) - i) * item['p_exact_wilcoxon']))
        item['p_holm'] = prior


def name(a, b):
    return f'{a} - {b}'


def analysis(rows, split):
    maps, seeds = (DEV, DEV_SEEDS) if split == 'dev' else (OOD, OOD_SEEDS)
    members = tuple(dict.fromkeys(r['arm'] for r in rows))
    index = {(r['topology'], r['seed'], r['arm']): r for r in rows}
    draws = np.random.default_rng(913040).integers(0, len(seeds), (BOOTSTRAPS, len(seeds)))
    comparisons, summaries, heads, bounds, bounds_summary = {}, {}, {}, {}, {}
    for scope in ('pooled', *maps):
        topologies = maps if scope == 'pooled' else (scope,)
        def runs(arm, seed):
            return [index[t, seed, arm] for t in topologies]
        for seed in seeds:
            for t in topologies:
                assert len({index[t, seed, arm]['workload_sha256'] for arm in members}) == 1
        values = {arm: {key: [float(np.mean([r['metrics'][key] for r in runs(arm, seed)])) for seed in seeds]
                          for key in (*METRICS, *MEDIATORS)} for arm in members}
        summaries[scope] = {}
        for arm in members:
            selected = [r for seed in seeds for r in runs(arm, seed)]
            liveness = ('deadlock_cycles', 'livelock_episodes', 'starvation_episodes', 'dispatch_starved_jobs',
                        'dispatch_pending_at_horizon', 'transports_incomplete')
            counts = ('cap_changes_same_state', 'kit_changes_same_state', 'either_changes_same_state',
                      'learned_changes_same_state', 'actionable_epochs', 'contested_epochs',
                      'substitution_available_epochs', 'heavy_substitution_with_bogie_choice_epochs', 'elective_idle_epochs',
                      'learned_added_heavy_substitutions_same_state', 'learned_removed_heavy_substitutions_same_state',
                      'learned_added_heavy_bogies_same_state', 'learned_removed_heavy_bogies_same_state')
            boot = {k: {'mean': float(np.mean(v)), 'ci95': np.percentile(np.asarray(v)[draws].mean(axis=1),
                    (2.5, 97.5)).tolist()} for k, v in values[arm].items()}
            summaries[scope][arm] = {**boot, 'runs': len(selected),
                'within_3h_wagons': sum(r['system']['within_3h_wagons'] for r in selected),
                'deadline_eligible': sum(r['system']['deadline_eligible'] for r in selected),
                'finished': sum(r['system']['completed_wagons'] for r in selected),
                'unfinished': sum(r['system']['unfinished_wagons'] for r in selected),
                'daily_target_runs': sum(r['system']['daily_target_met'] for r in selected),
                'kitting_observations': sum(r['system']['kitting_wait_observations'] for r in selected),
                'heavy_active_s': sum(r['heavy']['active'] for r in selected),
                'heavy_assignments': sum(r['heavy'].get('heavy_assignments', 0) for r in selected),
                'heavy_conflicting_assignments': sum(r['heavy'].get('heavy_substitution_with_queued_bogie', 0) for r in selected),
                'safety': {k: sum(r['safety'][k] for r in selected) for k in selected[0]['safety']},
                'liveness': {k: sum(r['liveness'][k] for r in selected) for k in liveness},
                'controllability': {k: sum(r['controllability'].get(k, 0) for r in selected) for k in counts},
                'p95_ms': {'wall_ms': float(np.percentile([x for r in selected for x in r['latency']['wall_ms']['samples']], 95))}}
        primary = [pair for pair in PRIMARY if set(pair) <= set(members)]
        ablations = [pair for pair in ABLATION_PAIRS if set(pair) <= set(members)]
        main_pairs = [pair for pair in combinations([arm for arm in MAIN if arm in members], 2)
                      if not any(set(pair) == set(p) for p in primary)]
        comparisons[scope] = {}
        for family, pairs, metrics in (('primary_all_kpis', primary, METRICS), ('secondary_by_kpi', main_pairs, METRICS),
                                       ('mechanism_by_kpi', ablations, (*METRICS, *MEDIATORS))):
            block = {name(a, b): {m: paired(values[a][m], values[b][m], draws) for m in metrics} for a, b in pairs}
            if family == 'primary_all_kpis':
                holm([s for group in block.values() for s in group.values()])
            else:
                for m in metrics:
                    holm([group[m] for group in block.values()])
            comparisons[scope][family] = block
        heads[scope] = {}
        bounds[scope] = {}
        theoretical = {'on_time_pp': [], 'daily_wagons': []}
        for seed in seeds:
            ref = [r['relaxed_bound'] for r in runs(ORACLE, seed)]
            for t, bound in zip(topologies, ref):
                assert all(index[t, seed, arm]['system']['within_3h_wagons'] <= bound['within_3h_bogie_service_upper_bound']
                           and index[t, seed, arm]['system']['completed_wagons'] <= bound['completion_upper_bound']
                           for arm in members)
            theoretical['on_time_pp'].append(float(np.mean([
                100 * b['within_3h_bogie_service_upper_bound'] / b['deadline_eligible'] for b in ref])))
            theoretical['daily_wagons'].append(float(np.mean([b['completion_upper_bound'] for b in ref])))
        for metric in ('mean_kitting_wait_min', 'heavy_misallocation_pp'):
            theoretical[metric] = [0.] * len(seeds)
        bounds_summary[scope] = {m: {'mean': float(np.mean(a)), 'per_seed': a} for m, a in theoretical.items()}
        for baseline in (CRITICAL, MESO):
            heads[scope][baseline] = {m: paired(values[ORACLE][m], values[baseline][m], draws) for m in METRICS}
            bounds[scope][baseline] = {m: paired(theoretical[m], values[baseline][m], draws) for m in METRICS}
    return {'summary': summaries, 'comparisons': comparisons, 'lookahead_minus_baseline': heads,
            'relaxation_or_floor_minus_baseline': bounds, 'relaxation_or_floor': bounds_summary,
            'seeds_in_order': list(seeds)}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(path)


def persist_rows(rows):
    for row in rows:
        for entry in row['latency'].values():
            entry.pop('samples')
    return rows


def smoke(pool):
    # Single short audit path, restricted to one declared development seed.
    examples = [Case('dev', DEV[0], DEV_SEEDS[0], arm) for arm in (*BASELINES, OR, ORACLE)]
    print([(r['arm'], r['metrics']['on_time_pp']) for r in pool.map(execute, examples)], flush=True)
    dfl = execute(Case('dev', DEV[0], DEV_SEEDS[0], OR, 'dfl'))
    td = execute(Case('dev', DEV[0], DEV_SEEDS[0], RL, 'td', (0.,) * (len(EDGE_NAMES) + len(GLOBAL_NAMES))))
    assert len(dfl['samples']) and len(td['features'])
    print('DEV smoke', len(dfl['samples']), len(td['features']), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument('--smoke', action='store_true', help='DEV-only integration check, without producing final outputs')
    args = parser.parse_args()
    start = perf_counter()
    source_before, code_before = frozen_sources(), code_sources()
    phase_log = []
    def mark(phase, **data):
        phase_log.append({'phase': phase, 'time_utc': timestamp(), **data})
        print(f'{perf_counter() - start:.1f}s {phase}', flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if args.smoke:
            smoke(pool)
            return
        mark('step_1_dev_protocol_started')
        dev_before = list(pool.map(execute, cases('dev', BASELINES), chunksize=1))
        mark('step_2_dev_baselines_complete', runs=len(dev_before))
        dev_before.extend(pool.map(execute, cases('dev', (ORACLE,)), chunksize=1))
        dev_headroom = analysis(dev_before, 'dev')
        checkpoint = OUT / 'gate_checkpoint.json'
        pretrain = {'phase': 'step_3_complete_before_any_training', 'time_utc': timestamp(),
                    'headroom': dev_headroom['lookahead_minus_baseline'],
                    'bounds': dev_headroom['relaxation_or_floor_minus_baseline'],
                    'trace_hashes': [r['trace_sha256'] for r in dev_before]}
        write_json(checkpoint, pretrain)
        mark('step_3_dev_headroom_committed', sha256=digest(pretrain), runs=len(dev_before))
        dev_or = list(pool.map(execute, cases('dev', (OR, NO_CAP, NO_KIT)), chunksize=1))
        dev_audit = analysis([*dev_before, *dev_or], 'dev')
        mark('step_4_dev_controllability_complete', digest=digest(dev_audit['summary']), runs=len(dev_or))
        counterfactual_rows = list(pool.map(execute, cases('dev', (OR,), 'dfl'), chunksize=1))
        dfl, dfl_info = fit_counterfactual(counterfactual_rows)
        mark('step_5_dfl_dev_fit', samples=dfl_info['n'])
        rl, td_info = np.zeros(len(GLOBAL_NAMES) + len(EDGE_NAMES)), []
        for round_index in (1, 2):
            episodes = list(pool.map(execute, cases('dev', (RL,), 'td', {RL: rl}, round_index), chunksize=1))
            rl, details = fit_td(episodes, rl)
            td_info.append({**details, 'round': round_index, 'dev_trajectory_hashes': [
                {'topology': e['topology'], 'seed': e['seed'], 'sha256': e['trace_sha256']} for e in episodes]})
            mark(f'step_5_td_round_{round_index}', transitions=details['transitions'])
        models = {DFL: dfl.tolist(), RL: rl.tolist()}
        write_json(checkpoint, {'phase': 'frozen_before_ood', 'time_utc': timestamp(), 'phases': phase_log,
                               'pretrain_headroom_checkpoint': pretrain, 'models': models, 'code_sha256': code_before,
                               'dev_topologies': DEV, 'dev_seeds': DEV_SEEDS, 'ood_topologies': OOD,
                               'ood_seeds': OOD_SEEDS})
        checkpoint_sha = sha256(checkpoint.read_bytes()).hexdigest()
        mark('step_6_models_and_protocol_frozen', sha256=checkpoint_sha)
        frozen_models = json.loads(checkpoint.read_text(encoding='utf-8'))['models']
        assert frozen_models == models and code_sources() == code_before
        dev_frozen = list(pool.map(execute, cases('dev', (DFL, RL), models=frozen_models), chunksize=1))
        mark('step_6_frozen_policies_dev_evaluated', runs=len(dev_frozen))
        mark('step_7_ood_started')
        ood = []
        for topo in OOD:
            block = [case for case in cases('ood', (*MAIN, *ABLATIONS), models=frozen_models) if case.topology == topo]
            ood.extend(pool.map(execute, block, chunksize=1))
            mark('step_7_ood_block_complete', topology=topo, runs=len(block))
    assert sha256(checkpoint.read_bytes()).hexdigest() == checkpoint_sha
    assert frozen_sources() == source_before and code_sources() == code_before
    assert len(ood) == 360
    dev = [*dev_before, *dev_or, *dev_frozen]
    control = {(r['topology'], r['seed']): r['trace_sha256'] for r in ood if r['arm'] == OR}
    assert all(r['trace_sha256'] == control[r['topology'], r['seed']] for r in ood if r['arm'] == NO_LOOK)
    dev_full = analysis(dev, 'dev')
    ood_analysis = analysis(ood, 'ood')
    mark('step_7_stats_and_integrity_complete', runs=len(ood))
    result = {'stage': 'W3_L4_HETERO_SCARCITY_AND_KITTING_GATE', 'evidence': EVIDENCE_LEVEL,
              'dev': {'topologies': DEV, 'seeds': DEV_SEEDS}, 'ood': {'topologies': OOD, 'seeds': OOD_SEEDS},
              'protocol': {'fleet': FLEET, 'fleet_by_class': {'Heavy': 3, 'Medium': 6, 'Light': 3},
                           'horizon_s': DAY_S, 'lookahead_s': PIPE_WINDOW, 'bootstraps': BOOTSTRAPS,
                           'bootstrap_seed': 913040, 'guarded': True, 'metrics': METRICS,
                           'main_arms': MAIN, 'ablation_pairs': ABLATION_PAIRS, 'primary_pairs': PRIMARY},
              'environment': {'python': platform.python_version(), 'os': platform.platform(),
                              'numpy': np.__version__, 'scipy': scipy.__version__, 'workers': args.workers,
                              'logical_cpus': os.cpu_count()},
              'source_sha256': source_before, 'code_sha256': code_before, 'phases': phase_log,
              'frozen_model_sha256': digest(models), 'freeze_checkpoint_sha256': checkpoint_sha,
              'learning': {'edge_features': EDGE_NAMES, 'global_features': GLOBAL_NAMES, 'models': models,
                           'dfl': dfl_info, 'dfl_dev_rollouts': counterfactual_rows,
                           'td': {'gamma': GAMMA, 'steps': TD_STEPS, 'discount_s': TD_SECONDS, 'rounds': td_info}},
              'step_3_dev_pretrain': dev_headroom, 'step_4_dev_pretrain': dev_audit,
              'dev_analysis': dev_full, 'ood_analysis': ood_analysis,
              'dev_runs': persist_rows(dev), 'ood_runs': persist_rows(ood)}
    from reporting import report
    markdown = report(result)
    result_path, report_path = OUT / 'result.json', OUT / 'report.md'
    write_json(result_path, result)
    report_path.write_text(markdown, encoding='utf-8')
    verified = json.loads(result_path.read_text(encoding='utf-8'))
    assert verified['frozen_model_sha256'] == digest(verified['learning']['models'])
    assert len(verified['ood_runs']) == 360 and len(verified['dev_runs']) == 200
    assert report_path.read_text(encoding='utf-8') == markdown
    mark('result.json and report.md written and verified')


if __name__ == '__main__':
    main()
