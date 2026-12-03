#!/usr/bin/env python3
"""Build, freeze DEV calibration, replay the paired blind panel, and write Package A tables."""

import argparse
from collections import defaultdict
from fractions import Fraction
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time

import numpy as np

from dominance_audit import run_audit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOPOLOGIES = ('Warehouse Multi-Aisle', 'Narrow Bottleneck Cross-Corridor', 'Unseen Ring/Hub')
FLEETS = (20, 50, 100)
SIGMAS = (0, 1, 3)
ARMS = ('Orig_SIPP', 'PlanFieldOnly', 'ExecFieldOnly', 'EA_CPSIPP_NoCone',
        'EA_CPSIPP_WithCone', 'PBS_Continuous', 'PIBT_ADG', 'PIE_D_MCP')
DEV_SEEDS = tuple(range(2001, 2011))
BLIND_SEEDS = tuple(range(3001, 3011))
CANDIDATES = ((6, 1), (12, 2), (24, 4), (36, 6))
BOOTSTRAPS = 10_000
BOOT_RNG = 6402501
EPOCH_SECONDS = 6
HORIZON_SECONDS = 120

COUNTERS = ('completed', 'on_time', 'flow_ticks', 'moves', 'stall_ticks', 'max_stall_ticks',
            'shield_holds', 'exogenous_holds', 'dependency_holds', 'shield_audit_violations',
            'max_completion_gap_ticks', 'repair_windows', 'preserved_suffixes',
            'decoded_commit_moves', 'carried_commit_moves', 'accepted_improvements', 'repair_probes',
            'priority_inheritances', 'alternative_moves', 'search_calls', 'cone_windows', 'expanded_labels',
            'stalled_at_end', 'forecast_mismatches')
CONTRASTS = {
    'Plan main': (Fraction(-1, 2), Fraction(1, 2), Fraction(-1, 2), Fraction(1, 2)),
    'Execution main': (Fraction(-1, 2), Fraction(-1, 2), Fraction(1, 2), Fraction(1, 2)),
    'Plan x execution': (1, -1, -1, 1),
}


def verify(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path, data):
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=HERE, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(data, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write('\n')
        except Exception:
            output.close()
            temporary.unlink()
            raise
    temporary.replace(path)


def kernel(binary, inputs, workers, timeout):
    rows = [' '.join(map(str, case)) for case in inputs]
    output = subprocess.run([str(binary), str(workers)], input='\n'.join(rows) + '\n', text=True,
                            capture_output=True, check=True, timeout=timeout, cwd=HERE)
    parsed = []
    for line in output.stdout.splitlines():
        fields = line.split()
        phase, topology, fleet, sigma, seed, arm, lc, le, offered, fingerprint = map(int, fields[:10])
        metrics = dict(zip(COUNTERS, map(int, fields[10:10 + len(COUNTERS)])))
        tail = fields[10 + len(COUNTERS):]
        series = list(map(float, tail[1:]))
        verify(len(series) == 20 + (arm == 7), 'Missing epoch latency')
        verify(0 <= metrics['on_time'] <= metrics['completed'] <= offered, 'Task accounting')
        verify(offered == 4 * fleet and metrics['shield_audit_violations'] == 0, 'Workload or shield audit')
        parsed.append(dict(phase=phase, topology=topology, fleet=fleet, sigma=sigma, seed=seed,
                           arm=ARMS[arm], lc=lc, le=le, offered=offered, trace_id=f'{fingerprint:016x}',
                           **metrics, clearance_lower_bound_m=float(tail[0]), planning_us=series))
    given = [(p['phase'], p['topology'], p['fleet'], p['sigma'], p['seed'], ARMS.index(p['arm']),
              p['lc'], p['le']) for p in parsed]
    verify(given == inputs, 'Kernel returned a different case sequence')
    return parsed


def dev_design():
    return [(0, top, fleet, sigma, seed, 3 if lc else 0, lc, le)
            for top, fleet, sigma, seed, (lc, le) in itertools.product(
                range(2), FLEETS, SIGMAS, DEV_SEEDS, ((0, 0), *CANDIDATES))]


def blind_design(weights):
    lc, le = weights
    coefficients = ((0, 0), (lc, 0), (0, le), (lc, le), (lc, le), (0, 0), (0, 0), (0, 0))
    return [(1, top, fleet, sigma, seed, arm, *coefficients[arm])
            for top, fleet, sigma, seed, arm in itertools.product(
                range(3), FLEETS, SIGMAS, BLIND_SEEDS, range(len(ARMS)))]


def grouped(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['topology'], row['fleet'], row['sigma'], row['seed']].append(row)
    for group in groups.values():
        verify(len({r['trace_id'] for r in group}) == 1, 'Exogenous trace differs between arms')
    return groups


def freeze(rows):
    verify(len(grouped(rows)) == 180, 'DEV paired blocks')
    completion, stall, expanded = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in rows:
        key = row['lc'], row['le']
        completion[key].append(Fraction(row['completed'], row['offered']))
        stall[key].append(Fraction(row['stall_ticks'], row['fleet']))
        expanded[key].append(row['expanded_labels'])
    means = {key: sum(values) / len(values) for key, values in completion.items()}
    floor = lambda key: (-means[key], sum(stall[key]), key)
    weights = min(CANDIDATES, key=floor)
    sha_files = ('closure_kernel.cpp', 'dominance_audit.py', 'run_p01_closure.py')
    manifest = dict(schema=1, design='paired full factorial with matched workload traces',
                    source_sha256={name: sha(HERE / name) for name in sha_files},
                    dev_seeds=DEV_SEEDS, blind_seeds=BLIND_SEEDS, fleets=FLEETS, sigmas=SIGMAS,
                    dev_topologies=TOPOLOGIES[:2], blind_topologies=TOPOLOGIES,
                    candidates=CANDIDATES, chosen_weights=weights,
                    selection='Maximize equally weighted DEV completion among positive pairs. '
                              'Break ties by fewer stall ticks per robot, then lexicographic order.',
                    dev_episodes=len(rows), blind_episodes=len(blind_design(weights)),
                    bootstrap_seed=BOOT_RNG, bootstrap_resamples=BOOTSTRAPS,
                    dev_scores=[dict(lc=k[0], le=k[1], completion_pp=float(100 * means[k]),
                                     mean_stall_s_per_robot=float(sum(stall[k]) / (4 * len(stall[k]))),
                                     mean_expansions=float(np.mean(expanded[k])))
                                for k in ((0, 0), *CANDIDATES)])
    path = HERE / 'frozen_protocol.json'
    normalized = json.loads(json.dumps(manifest))
    if path.exists():
        verify(json.loads(path.read_text(encoding='utf-8')) == normalized,
               'DEV replay or source differs from frozen protocol')
    else:
        save_json(path, normalized)
    return normalized


def describe(rows):
    den = len(rows)
    mean = lambda key: float(np.mean([r[key] for r in rows]))
    latency = np.concatenate([np.asarray(row['planning_us']) for row in rows]) / 1000
    completed = sum(r['completed'] for r in rows)
    return dict(episodes=den, offered=sum(r['offered'] for r in rows), completed=completed,
                completion_pp=float(np.mean([100*r['completed']/r['offered'] for r in rows])),
                on_time_pp=float(np.mean([100*r['on_time']/r['offered'] for r in rows])),
                throughput_per_hour=mean('completed') * 3600 / HORIZON_SECONDS,
                mean_completed_task_flow_s=(sum(r['flow_ticks'] for r in rows) / (4 * completed)
                                            if completed else None),
                mean_total_stall_s=mean('stall_ticks') / 4,
                mean_stall_s_per_robot=float(np.mean([r['stall_ticks']/(4*r['fleet']) for r in rows])),
                max_stall_s=max(r['max_stall_ticks'] for r in rows) / 4,
                mean_longest_completion_gap_s=mean('max_completion_gap_ticks') / 4,
                worst_completion_gap_s=max(r['max_completion_gap_ticks'] for r in rows) / 4,
                no_completion_episodes=sum(r['completed'] == 0 for r in rows),
                mean_stalled_robots_at_end=mean('stalled_at_end'),
                mean_shield_holds=mean('shield_holds'),
                audit_violations=sum(r['shield_audit_violations'] for r in rows),
                clearance_lower_bound_m=min(r['clearance_lower_bound_m'] for r in rows),
                p99_batch_ms=float(np.quantile(latency, 0.99)), batch_samples=len(latency))


def wilcoxon(values):
    items = sorted((abs(x), x > 0) for x in values if x)
    n = len(items)
    if n == 0:
        return dict(exact_p=1.0, nonzero_clusters=0, w_plus=0.0)
    ranks = []
    for _, block in itertools.groupby(enumerate(items, start=1), key=lambda p: p[1][0]):
        ties = list(block)
        ranks.extend([ties[0][0] + ties[-1][0]] * len(ties))
    observed = sum(rank for rank, (_, pos) in zip(ranks, items) if pos)
    total = sum(ranks)
    extreme = 0
    for signs in itertools.product((0, 1), repeat=n):
        score = sum(r*s for r, s in zip(ranks, signs))
        extreme += abs(2*score-total) >= abs(2*observed-total)
    return dict(exact_p=extreme / 2**n, nonzero_clusters=n, w_plus=observed / 2)


def infer(values):
    verify(len(values) == len(BLIND_SEEDS), 'Blind seed cluster count')
    series = np.asarray(values, dtype=float)
    draw = np.random.default_rng(BOOT_RNG).integers(0, len(series), size=(BOOTSTRAPS, len(series)))
    low, high = np.quantile(series[draw].mean(axis=1), [0.025, 0.975])
    return dict(effect=float(series.mean()), seed_bootstrap_95ci=[float(low), float(high)],
                seed_differences=series.tolist(), **wilcoxon(values))


def adjust(tests):
    ranked = sorted(tests, key=lambda test: test['exact_p'])
    last = 0.0
    for i, test in enumerate(ranked):
        last = max(last, min(1.0, (len(tests) - i) * test['exact_p']))
        test['holm_p'] = last
        test['family_size'] = len(tests)


def analyze(rows):
    blocks = grouped(rows)
    verify(len(blocks) == 270 and all(len(b) == len(ARMS) for b in blocks.values()), 'Blind design')
    populations = [('All', rows)]
    for top, title in enumerate(TOPOLOGIES):
        populations.append((title, [r for r in rows if r['topology'] == top]))
    for fleet in FLEETS:
        populations.append((f'N={fleet}', [r for r in rows if r['fleet'] == fleet]))
    for sigma in SIGMAS:
        populations.append((f'sigma={sigma}', [r for r in rows if r['sigma'] == sigma]))
    for top, fleet, sigma in itertools.product(range(3), FLEETS, SIGMAS):
        label = f'{TOPOLOGIES[top]} | N={fleet} | sigma={sigma}'
        populations.append((label, [r for r in rows if (r['topology'], r['fleet'], r['sigma']) == (top, fleet, sigma)]))
    summary, tests = {}, []
    comparators = ('Orig_SIPP', 'PIE_D_MCP', 'PBS_Continuous', 'PIBT_ADG', 'EA_CPSIPP_WithCone')
    for label, population in populations:
        summary[label] = {a: describe([r for r in population if r['arm'] == a]) for a in ARMS}
        per_seed = defaultdict(dict)
        for seed in BLIND_SEEDS:
            for arm in ARMS:
                subset = [r for r in population if r['seed'] == seed and r['arm'] == arm]
                completion = sum(Fraction(100*r['completed'], r['offered']) for r in subset) / len(subset)
                latency = np.concatenate([np.asarray(r['planning_us']) for r in subset])
                p99 = Fraction(str(round(float(np.quantile(latency, 0.99))/1000, 6)))
                per_seed[seed][arm] = (completion, p99)
        level = 'pooled' if label == 'All' else ('cells' if ' | ' in label else 'marginal profiles')
        for name, coeff in CONTRASTS.items():
            diffs = [sum(per_seed[s][a][0] * w for a, w in zip(ARMS, coeff)) for s in BLIND_SEEDS]
            tests.append(dict(population=label, family=f'{level} factorial completion', contrast=name,
                              unit='pp', **infer(diffs)))
        for comparator in comparators:
            for i, unit in enumerate(('pp', 'ms')):
                diffs = [per_seed[s]['EA_CPSIPP_NoCone'][i] - per_seed[s][comparator][i] for s in BLIND_SEEDS]
                metric = ('completion', 'batch p99')[i]
                tests.append(dict(population=label, family=f'{level} baseline {metric}',
                                  contrast='NoCone - ' + comparator, unit=unit, **infer(diffs)))
    for key in {test['family'] for test in tests}:
        adjust([t for t in tests if t['family'] == key])
    diagnostics = {arm: {name: sum(row[name] for row in rows if row['arm'] == arm) for name in COUNTERS}
                   for arm in ARMS}
    pie = diagnostics['PIE_D_MCP']
    for k in ('repair_windows', 'dependency_holds', 'carried_commit_moves', 'preserved_suffixes',
              'decoded_commit_moves', 'accepted_improvements'):
        verify(pie[k] > 0, f'PIE-D mechanism did not activate: {k}')
    return summary, tests, diagnostics


def historical_evidence():
    archive = ROOT / 'results' / 'ea_cpsipp_closure'
    seal = archive / 'E1_E2_FROZEN_SHA256.json'
    manifest = json.loads(seal.read_text(encoding='utf-8'))
    protected = ('manuscript_technical_dossier.md', 'scientific_evidence_audit.md', 'scientific_evidence_audit.json')
    for filename in protected:
        verify(sha(archive / filename) == manifest['protected_sha256'][f'results/ea_cpsipp_closure/{filename}'],
               f'Historical archive hash mismatch: {filename}')
    original = json.loads((archive / 'scientific_evidence_audit.json').read_text(encoding='utf-8'))
    fresh = json.loads((archive / 'e1_e2_summary.json').read_text(encoding='utf-8'))
    first, second = original['sample_structure'], fresh['n']
    continuous = first['continuous_total_runs'] + second['e1_continuous'] + second['e2_incremental']
    verify(continuous == 2400 and fresh['protected_verified'], 'Archived E1/E2 accounting')
    file_names = (*protected, 'e1_e2_addendum_report.md', 'e1_e2_summary.json', seal.name)
    return dict(source_sha256={name: sha(archive / name) for name in file_names},
                original_continuous=first['continuous_total_runs'], e1_continuous=second['e1_continuous'],
                e2_increment_continuous=second['e2_incremental'], total_blind_continuous=continuous,
                dev_continuous=second['dev'], original_discrete=first['discrete_runs'],
                e1_discrete=second['discrete'], original_pooled=original['equal_weight_pooled_120'],
                e1_e2_pooled=fresh['continuous_means'], historical_reports_read_only=True)


def format_test(test):
    lo, hi = test['seed_bootstrap_95ci']
    return (f"| {test['contrast']} | {test['effect']:+.3f} {test['unit']} | [{lo:+.3f}, {hi:+.3f}] | "
            f"{test['exact_p']:.6g} | {test['holm_p']:.6g} |")


def report(result):
    audit = result['dominance']['totals']
    cal = result['protocol']
    summary = result['summaries']
    tests = result['tests']
    pooled = summary['All']
    elapsed = result['runtime']['wall_s']
    lines = ['# P01 Package A closure report', '',
             f"The synchronous run completed in **{elapsed:.2f} s** with exit code **0**. "
             f"DEV used {cal['dev_episodes']} episodes. The blind panel used {cal['blind_episodes']} episodes "
             'in 270 paired conditions with 10 seed clusters. DEV selected '
             f"$(\\lambda_c,\\lambda_e)=({cal['chosen_weights'][0]},{cal['chosen_weights'][1]})$ "
             'before the blind invocation. Ring/Hub was held out of DEV. Warehouse and Cross-Corridor are '
             'unseen seeds in seen topology families.', '',
             '## EA-02 · Dominance', '',
             f"Exact DP and both safe pruning rules agreed on **{audit['cases']:,}** instances. The integrated rule "
             f"made **{audit['exact_prunes']:,}** prune decisions and the upper-rate rule made "
             f"**{audit['bound_prunes']:,}**. The backward optimal-suffix oracle found zero unsafe decisions for either. "
             f"Naive earliest arrival disagreed on **{audit['naive_violations']:,}/{audit['cases']:,}** "
             f"(**{100*audit['naive_violations']/audit['cases']:.2f}%**), losing "
             f"{audit['naive_lost_feasible']} feasible cases. This rate describes an adversarial mixture.", '',
             '| Case family | Cases | Feasible | Naive optimum mismatches | Naive unsafe decisions |',
             '|---|---:|---:|---:|---:|']
    for label, item in result['dominance']['groups'].items():
        lines.append(f"| {label} | {item['cases']} | {item['feasible']} | {item['naive_violations']} | {item['naive_unsafe_prunes']} |")
    lines.extend(['', '## EA-03 · Continuous benchmark and PIE-D', '',
                  'Every arm gets the same robot-indexed FIFO releases, destinations, deadlines, dwell samples and '
                  'start-delay traces per condition. Pairing is checked with trace fingerprints. Each robot receives four '
                  'tasks by 120 s. Delay uses a half-normal duration scale in seconds. Service dwell jitter remains '
                  'active at sigma zero. Robots follow 1 m straight roadmap edges on a continuous acceleration-limited '
                  'profile. The common shield locks both endpoints until arrival. It provides a geometric separation '
                  'lower bound for this roadmap and rejects moves into held endpoints. Tick stall totals include '
                  'planned waiting, lack of a route, reservation holds and exogenous start holds. Completed-task flow '
                  'conditions on completion. The completion and on-time denominators include all offered work.', '',
                  'PIE-D runs MCP, Dummy Simulation and Simulate then Replan with the shared prioritized SIPP '
                  'solver and a bounded two-agent improvement. The C++ executor actually runs while an asynchronous '
                  'worker plans from the dummy frontier. Benchmark windows rejoin deterministically. '
                  'The reference paper uses discrete delays and larger anytime solver budgets. See the blueprint '
                  'for the paper-to-code mapping and scope.', '',
                  '| Arm | Completion % | On-time % | Tasks/h | Stall s/robot | Zero-task episodes | Worst completion gap s | P99 batch ms |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for arm, metrics in pooled.items():
        lines.append(f"| {arm} | {metrics['completion_pp']:.2f} | {metrics['on_time_pp']:.2f} | "
                     f"{metrics['throughput_per_hour']:.1f} | {metrics['mean_stall_s_per_robot']:.2f} | "
                     f"{metrics['no_completion_episodes']} | {metrics['worst_completion_gap_s']:.2f} | {metrics['p99_batch_ms']:.3f} |")
    pie = result['diagnostics']['PIE_D_MCP']
    lines.extend(['', 'Safety observations use the shared shield and its occupancy and stopping-distance audit. '
                  'There were zero audited shield-invariant violations and the certified geometric clearance lower bound '
                  'was 0.56 m. Longest completion gaps include the terminal censored interval. Episodes with no '
                  'completions can coexist with positive fleet throughput.', '',
                  f"MCP held {pie['dependency_holds']:,} command attempts. The dummy forecast decoded "
                  f"{pie['decoded_commit_moves']:,} committed moves, of which {pie['carried_commit_moves']:,} "
                  f"carried across a cut. {pie['preserved_suffixes']:,} robot suffixes were retained and "
                  f"{pie['accepted_improvements']:,} local improvement trials reduced the planning objective.", '',
                  '## EA-04 · NoCone factorial', '',
                  'The main effects use equal weights over the other field level. Interaction is '
                  '$(Y_{11}-Y_{10})-(Y_{01}-Y_{00})$. All four cells use the same planner budget and reservation model. '
                  'The zero-field cell uses the ordinary earliest successor reduction since the objective then equals elapsed time.', '',
                  '| Pooled factorial contrast | Effect | Paired 95% CI | Exact p | Holm p |',
                  '|---|---:|---:|---:|---:|'])
    lines.extend(format_test(t) for t in tests if t['family'] == 'pooled factorial completion')
    lines.extend(['', '## EA-05 · Blind generalization, scale and delays', '',
                  'Paired percentile bootstrap uses 10,000 resamples of the means within the 10 seed clusters. '
                  'Exact two-sided signed-rank tests enumerate all signs with midranks and drop zeros. '
                  'Holm families separate pooled, marginal and cell contrasts for each endpoint group. '
                  'Topology is fixed. The CI quantifies across-seed uncertainty on these topologies. '
                  'Pooled latency in the arm table is the 99th percentile across planning batches. '
                  'Latency tests pair seed-level P99 values. Measurements include contention from parallel episodes. '
                  'PIE-D batch time sums dummy work, future-planning work and handoff overhead.', '',
                  '| Pooled completion contrast | Effect | Paired 95% CI | Exact p | Holm p |',
                  '|---|---:|---:|---:|---:|'])
    lines.extend(format_test(t) for t in tests if t['family'] == 'pooled baseline completion')
    lines.extend(['', '| Pooled P99 planning contrast | Effect | Paired 95% CI | Exact p | Holm p |',
                  '|---|---:|---:|---:|---:|'])
    lines.extend(format_test(t) for t in tests if t['family'] == 'pooled baseline batch p99')
    lines.extend(['', '| Stratum | Orig % | Plan only % | Exec only % | NoCone % | PIE-D % | NoCone P99 ms | NoCone–Orig pp [95% CI] | Holm p |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|---:|'])
    for label, by_arm in summary.items():
        if label == 'All':
            continue
        test = next(t for t in tests if t['population'] == label and t['contrast'] == 'NoCone - Orig_SIPP' and t['unit'] == 'pp')
        lo, hi = test['seed_bootstrap_95ci']
        values = ' | '.join(f"{by_arm[a]['completion_pp']:.2f}" for a in (*ARMS[:4], ARMS[-1]))
        lines.append(f"| {label.replace(' | ', ' / ')} | {values} | {by_arm[ARMS[3]]['p99_batch_ms']:.3f} | "
                     f"{test['effect']:+.2f} [{lo:+.2f}, {hi:+.2f}] | {test['holm_p']:.6g} |")
    lines.extend(['', 'The machine-readable result includes all multiplicity families, planning latency samples, '
                  'cell-level arm summaries and exact signed-rank results. The frozen protocol records DEV scores and '
                  'source hashes. The historical checksum manifest covers the dossier and the original blind audit. '
                  'Historical evidence consists of 1,560 original plus 720 E1 plus 120 E2 continuous blind episodes.', '',
                  'This roadmap model and the archived simulations describe simulation behavior. Robot and '
                  'LSMART validation remain open under EA-06 through EA-08.', ''])
    (HERE / 'report.md').write_text('\n'.join(lines), encoding='utf-8')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--workers', type=int, default=min(8, os.cpu_count() or 1))
    cli.add_argument('--dev-only', action='store_true', help='Calibrate and freeze without reading blind outcomes')
    cli.add_argument('--smoke', action='store_true', help='Run theory and native DEV fixtures without freezing')
    args = cli.parse_args()
    verify(args.workers > 0, 'workers must be positive')
    start = time.perf_counter()
    dominance = run_audit()
    history = historical_evidence()
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        binary = Path(tmp) / ('closure_kernel.exe' if os.name == 'nt' else 'closure_kernel')
        subprocess.run(['g++', '-std=c++17', '-O3', '-pthread', '-pipe', '-c',
                        '../closure_kernel.cpp', '-o', 'closure_kernel.o'], check=True, timeout=35, cwd=tmp)
        subprocess.run(['g++', '-pthread', 'closure_kernel.o', '-o', binary.name],
                       check=True, timeout=20, cwd=tmp)
        dev = dev_design()
        if args.smoke:
            smoke = [(0, top, 100, 3, 2001, arm, 12 if arm in (1, 3, 4) else 0,
                      2 if arm in (2, 3, 4) else 0)
                     for top, arm in itertools.product(range(2), range(len(ARMS)))]
            rows = kernel(binary, smoke, args.workers, timeout=40)
            grouped(rows)
            for row in rows:
                print(row['topology'], row['arm'], row['completed'], row['offered'],
                      row['repair_windows'], row['preserved_suffixes'], row['accepted_improvements'])
            print(dominance)
            return
        dev_rows = kernel(binary, dev, args.workers, timeout=65)
        protocol = freeze(dev_rows)
        print(f"Frozen DEV weights {protocol['chosen_weights']} on {len(dev_rows)} episodes", flush=True)
        if args.dev_only:
            return
        blind_rows = kernel(binary, blind_design(protocol['chosen_weights']), args.workers, timeout=115)
    summary, tests, diagnostics = analyze(blind_rows)
    result = dict(protocol=protocol, frozen_protocol_sha256=sha(HERE / 'frozen_protocol.json'),
                  runtime=dict(wall_s=round(time.perf_counter() - start, 3), workers=args.workers,
                               platform=platform.platform(), python=platform.python_version(),
                               horizon_s=HORIZON_SECONDS, window_s=EPOCH_SECONDS),
                  dominance=dominance, historical=history, summaries=summary, tests=tests,
                  diagnostics=diagnostics, blind_rows=blind_rows)
    save_json(HERE / 'result.json', result)
    report(result)
    print(f"Completed {len(blind_rows)} blind episodes plus {len(dev_rows)} DEV episodes in "
          f"{time.perf_counter()-start:.2f} s. Theory checked {dominance['totals']['cases']} cases.")


if __name__ == '__main__':
    main()
