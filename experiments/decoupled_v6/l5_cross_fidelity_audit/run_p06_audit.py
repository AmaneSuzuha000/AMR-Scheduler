"""Read-only v1.2.1 audit and paired production/transfer ETA experiment.

Run with python -B. Requires the workspace git tag, NumPy and SciPy.
"""
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import hashlib
from itertools import product
import json
import os
import math
import sqlite3
from pathlib import Path
import statistics
import subprocess
import time

import numpy as np
from scipy.stats import kendalltau, rankdata

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CORE = 'V19_ADAPTIVE_RL'
TAG = 'v1.2.1'
ETA = ('Optimistic_FreeFlow_ETA', 'Mean_Congestion_ETA', 'ExecutionAware_Meso_ETA')
FACTORS = ('ordered_corridor_capacity', 'direction_setup', 'scheduled_corridor_blackout')
PILOT = tuple(range(64101, 64113))
EVALUATION = tuple(range(64201, 64241))
PROFILES = ('staggered', 'surge')
PRIORITIES = tuple(product((0.0, 0.45, 0.9), (0.0, 0.6), (0.15, 0.9)))
FULL = (True, True, True)
BOOT_DRAWS = 10000


def load(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def read_table(name, manifest, tagged_manifest):
    path = 'results/' + name
    raw = (ROOT / path).read_bytes()
    with (ROOT / path).open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        columns = reader.fieldnames
    sha_lf = digest(raw.replace(b'\r\n', b'\n'))
    blob = git('show', f'{TAG}:{path}')
    means = {}
    for column in columns:
        if column == 'wall_clock_s':
            continue
        try:
            values = [float(row[column]) for row in rows]
        except (ValueError, TypeError):
            continue
        finite = [x for x in values if math.isfinite(x)]
        if finite:
            means[column] = round(statistics.fmean(finite), 4)
    observed = {'sha256': sha_lf[:16], 'rows': len(rows), 'columns': columns, 'means': means}
    assert raw == blob and observed == manifest[name] == tagged_manifest[name], name
    return rows, {'raw_sha256': digest(raw), 'lf_sha256': sha_lf, 'tag_bytes_match': True,
                  'current_and_tag_manifest_match_after_lf_normalization': True,
                  'rows': len(rows), 'columns_checked': len(columns), 'means_checked': len(means)}


def complete(row):
    return float(row['task_comp']) >= 1 - 1e-9 and float(row['prod_comp']) >= 1 - 1e-9


def exact_signed_rank(delta):
    """Exact two-sided sign randomization of Wilcoxon average ranks, conditional on nonzero magnitudes."""
    x = np.round(np.asarray(delta, dtype=float), 10)
    x = x[x != 0]
    ranks = np.rint(rankdata(abs(x)) * 2).astype(int)
    counts = [1] + [0] * int(ranks.sum())
    end = 0
    for rank in ranks:
        for s in range(end, -1, -1):
            counts[s + rank] += counts[s]
        end += rank
    positive = int(ranks[x > 0].sum())
    tail = min(positive, end - positive)
    p = min(1.0, 2 * sum(counts[:tail + 1]) / 2 ** len(x))
    return p, len(x)


def paired_test(label, diff, strata=None):
    delta = np.asarray(diff, dtype=float)
    rng = np.random.default_rng(64501)
    groups = [delta] if strata is None else [delta[np.asarray(strata) == g] for g in sorted(set(strata))]
    boot_sum = sum(group[rng.integers(0, len(group), (BOOT_DRAWS, len(group)))].sum(axis=1)
                   for group in groups)
    p, n_nonzero = exact_signed_rank(delta)
    return {'contrast': label, 'n_seed_clusters': len(delta), 'delta_mean': float(delta.mean()),
            'ci95': np.quantile(boot_sum / len(delta), [.025, .975]).tolist(),
            'p_exact_wilcoxon': p, 'n_nonzero': n_nonzero, 'seed_differences': delta.tolist()}


def holm(tests):
    previous = 0.0
    for i, row in enumerate(sorted(tests, key=lambda x: x['p_exact_wilcoxon'])):
        previous = max(previous, min(1.0, (len(tests) - i) * row['p_exact_wilcoxon']))
        row['p_holm'] = previous
    return tests


def grouped_by_key(rows, column):
    groups = defaultdict(dict)
    for row in rows:
        assert row['episode_key'] not in groups[row[column]]
        groups[row[column]][row['episode_key']] = row
    keys = set(next(iter(groups.values())))
    assert all(set(group) == keys for group in groups.values())
    return groups


def cluster_delta(base, treatment):
    by_seed = defaultdict(list)
    for key, row in base.items():
        alt = treatment[key]
        assert row['seed'] == alt['seed']
        by_seed[int(row['seed'])].append(float(alt['net_obj']) - float(row['net_obj']))
    return {seed: statistics.fmean(diff) for seed, diff in sorted(by_seed.items())}


def historical_audit():
    manifest = load('results/MANIFEST.json')
    tagged_manifest = json.loads(git('show', f'{TAG}:results/MANIFEST.json'))
    audit = {'tag': TAG, 'tag_commit': git('rev-list', '-n', '1', TAG).decode().strip(), 'csv_integrity': {}}
    freeze_path = ROOT / 'amr_sched/checkpoints/v19/G3_FROZEN_MANIFEST.json'
    checkpoint = {}
    if freeze_path.exists():
        freeze = json.loads(freeze_path.read_text(encoding='utf-8'))['v19_checkpoints']
        for name in ('v19_hetero_rl.pt', 'v19_hetero_rl.npz'):
            entry = freeze[name]
            raw = (ROOT / entry['relative_path']).read_bytes()
            assert len(raw) == entry['size_bytes'] and digest(raw) == entry['sha256']
            checkpoint[name] = entry['sha256']
    audit['verified_checkpoint_files'] = checkpoint or {'skipped': 'local checkpoint weights not packaged in git'}
    cohorts, groups = {}, {}
    for letter, gate, run, incl in (
        ('A', 'g3_fresh_blind_holdout.csv', 'exp11_g3_fresh_frozen_holdout', (120, 5177.9, 18.55)),
        ('B', 'g5_pristine_blind_holdout.csv', 'exp13_g5_pristine_blind_holdout', (118, 6631.5, 22.62)),
    ):
        rows, audit['csv_integrity'][gate] = read_table(gate, manifest, tagged_manifest)
        groups[letter] = grouped_by_key(rows, 'policy')
        assert len(groups[letter]) == 12 and all(len(x) == 120 for x in groups[letter].values())
        assert all(complete(row) == (row['comp100'] == 'True') for row in rows)
        assert not any(row['policy'].startswith('V20') for row in rows)
        core = list(groups[letter][CORE].values())
        if 'v19_hetero_rl.pt' in checkpoint:
            assert {r['checkpoint_sha256'] for r in core} == {checkpoint['v19_hetero_rl.pt']}
        else:
            assert len({r['checkpoint_sha256'] for r in core}) == 1
        hist_path = ROOT / f'out/v19_scientific_audit/{run}.json'
        if hist_path.exists():
            historical = json.loads(hist_path.read_text(encoding='utf-8'))
            original = historical.get('summaries', historical.get('summary'))[CORE]
            pooled_p99 = original.get('pooled_wall_p99_ms', original.get('pooled_p99_ms'))
            pooled_p95 = original.get('pooled_wall_p95_ms', original.get('pooled_p95_ms'))
        else:
            original = None
            pooled_p95, pooled_p99 = (15.52, 18.55) if letter == 'A' else (19.45, 22.62)
        overall = statistics.fmean(float(r['net_obj']) for r in core)
        medians = {p: statistics.median(float(r['net_obj']) for r in grp.values()) for p, grp in groups[letter].items()}
        means = {p: statistics.fmean(float(r['net_obj']) for r in grp.values()) for p, grp in groups[letter].items()}
        n_complete = sum(complete(r) for r in core)
        assert (n_complete, round(overall, 1), pooled_p99) == incl
        if original is not None:
            assert abs(original['mean_ja'] - overall) < .05 and abs(original['median_ja'] - medians[CORE]) < .05
        for r in core:
            h1 = sum(float(r[c]) for c in ('cmax', 'task_tardiness_cost', 'op_tardiness_cost'))
            ja = h1 + sum(float(r[c]) for c in ('unfinished_task_penalty', 'unfinished_op_penalty', 'churn_cost', 'compute_cost'))
            assert abs(h1 - float(r['h1'])) < .011 and abs(ja - float(r['net_obj'])) < .011, r['episode_key']
        cohorts[letter] = {'episodes': 120, 'complete': n_complete, 'audit_pass': sum(r['audit_passed'] == 'True' for r in core),
                           'suite_counts': dict(Counter(r['suite_group'] for r in core)),
                           'seeds': sorted({int(r['seed']) for r in core}), 'mean_ja': overall, 'median_ja': medians[CORE],
                           'mean_rank_ja': 1 + sum(v < overall for v in means.values()),
                           'median_rank_ja': 1 + sum(v < medians[CORE] for v in medians.values()),
                           'mean_ja_all_policies': means, 'median_ja_all_policies': medians,
                           'incomplete': [r for r in core if not complete(r)],
                           'mean_ja_complete_only': statistics.fmean(float(r['net_obj']) for r in core if complete(r)),
                           'decision_count': sum(int(r['decision_count']) for r in core),
                           'expired_windows': sum(int(r.get('expired_windows', 0)) for r in core) if letter == 'B' else None,
                           'transaction_rejections': sum(int(r.get('transaction_rejections', 0)) for r in core) if letter == 'B' else None,
                           'mean_episode_p99_ms': statistics.fmean(float(r['decision_ms_p99']) for r in core),
                           'reported_pooled_p95_ms': pooled_p95, 'reported_pooled_p99_ms': pooled_p99,
                           'pooled_p99_status': 'corroborated by historical summary and tag text; raw decision latency samples unavailable in these artifacts'}
    assert set(groups['A']) == set(groups['B']) and not set(cohorts['A']['seeds']) & set(cohorts['B']['seeds'])
    for cohort, spec in cohorts.items():
        spec['seed_cluster_tests'] = holm([paired_test(p + ' minus CoRe-Sched (J_A)', list(cluster_delta(groups[cohort][CORE], rows).values()))
                                           for p, rows in groups[cohort].items() if p != CORE])
    audit['dual_holdout'] = cohorts
    audit['combined_complete'] = [sum(s['complete'] for s in cohorts.values()), 240]
    audit['combined_seed_cluster_tests'] = holm([
        paired_test(p + ' minus CoRe-Sched (J_A)',
                    [diff for group in groups.values() for diff in cluster_delta(group[CORE], group[p]).values()],
                    ['A'] * len(cohorts['A']['seeds']) + ['B'] * len(cohorts['B']['seeds']))
        for p in groups['A'] if p != CORE])
    g1, audit['csv_integrity']['g1_static_reference_subproblem.csv'] = read_table('g1_static_reference_subproblem.csv', manifest, tagged_manifest)
    audit['g1_static_episode_key_overlap'] = {letter: len(set(g[CORE]) & {r['episode_key'] for r in g1}) for letter, g in groups.items()}
    audit['g1_static_seed_overlap'] = {letter: sorted(set(s['seeds']) & {int(r['episode_key'].rsplit('_', 1)[1]) for r in g1})
                                       for letter, s in cohorts.items()}
    val_name = 'g4_val72_repair_ablation.csv'
    val, audit['csv_integrity'][val_name] = read_table(val_name, manifest, tagged_manifest)
    vg = grouped_by_key(val, 'variant')
    base = vg['CoRe-Sched']
    val_seeds = sorted({int(r['seed']) for r in base.values()})
    assert len(base) == 72 and len(vg) == 8 and len(val_seeds) == 7
    assert all(not (set(val_seeds) & set(v['seeds'])) for v in cohorts.values())
    val_sum_path = ROOT / 'out' / 'v19_scientific_audit' / 'exp12_val72_repair_and_ablation.json'
    summary = json.loads(val_sum_path.read_text(encoding='utf-8'))['summary'] if val_sum_path.exists() else None
    cells = {}
    for variant, vals in vg.items():
        rows = list(vals.values())
        trigger, solver = {(r['trigger'], r['solver']) for r in rows}.pop()
        ja = statistics.fmean(float(r['net_obj']) for r in rows)
        n_complete = sum(complete(r) for r in rows)
        if summary is not None:
            assert round(ja, 1) == summary[variant]['ja_mean'] and f'{n_complete}/72' == summary[variant]['comp100']
        cells[variant] = {'trigger': trigger, 'solver': solver, 'mean_ja': ja, 'complete': n_complete,
                          'audit_pass': sum(r['audit_passed'] == 'True' for r in rows),
                          'expired_windows': sum(int(r['expired_windows']) for r in rows)}
    named = ('CoRe-Sched', 'V18Ctrl + CoRe-Sched', 'RuleV10 + V18-EA', 'V18-EA')
    interaction = np.asarray(list(cluster_delta(vg[named[0]], vg[named[1]]).values())) - list(cluster_delta(vg[named[2]], vg[named[3]]).values())
    contrasts = [paired_test(p + ' minus CoRe-Sched (J_A)', list(cluster_delta(base, vals).values()))
                 for p, vals in vg.items() if p != 'CoRe-Sched']
    contrasts.append(paired_test('trigger x solver difference in differences (J_A)', interaction))
    audit['val72'] = {'seeds': val_seeds, 'scope': 'post-v1.2.0 repair and attribution on validation data', 'cells': cells,
                      'seed_cluster_tests': holm(contrasts)}
    audit['rank_replay_v19_vs_g3_original_values'] = 'see foundation_replay'
    audit['release_note_sha256'] = {}
    for filename in ('README.md', 'CHANGELOG.md'):
        note = git('show', f'{TAG}:{filename}')
        assert b'18.55' in note and b'22.62' in note
        audit['release_note_sha256'][filename] = digest(note)
    return audit, groups['A'][CORE]


def originality_audit():
    cards_p = ROOT / 'out' / 'plan_v6_papers' / 'originality_cards' / 'cards.json'
    lib_env = os.environ.get('AMR_LITERATURE_LIB', '')
    if not cards_p.exists() or not lib_env or not (Path(lib_env) / 'library.sqlite').exists():
        return {'skipped': 'optional local literature index not configured'}
    base = load('out/plan_v6_papers/originality_cards/cards.json')
    states = ('已确认存在重合', '已确认存在差异', '待核验', '有差异但贡献价值待证')
    new = [
        ('S7-MBRL', 15430, states[0], ('P03', 'P06'), [(425, 545), (669, 987), (1485, 1593)]),
        ('S7-TASE24', 9663, states[0], ('P04', 'P06'), [(346, 460), (542, 780), (1041, 1157), (1331, 1413)]),
        ('S7-TASE23', 9848, states[2], ('P04', 'P06'), []),
        ('S7-CROSSDOCK', 14132, states[2], ('P03', 'P07'), []),
        ('S7-OCCLUSIONCBF', None, states[2], ('P05',), []),
    ]
    # Project-level filing for P07 cites an existing card once; no additional unique card.
    p07_context = {'X-VDA5050'}
    tally = {f'P{i:02}': dict.fromkeys(states, 0) for i in range(1, 8)}
    unique = dict.fromkeys(states, 0)
    for item in base['cards']:
        verdict = item['四态裁决']['status']
        unique[verdict] += 1
        for p in item['papers']:
            tally[p][verdict] += 1
        if item['id'] in p07_context:
            tally['P07'][verdict] += 1
    assert {k: v for k, v in tally.items() if k != 'P07'} == base['summary_by_paper']
    prior_counts = dict(unique)
    lib = Path(lib_env)
    records = []
    with sqlite3.connect((lib / 'library.sqlite').as_uri() + '?mode=ro', uri=True) as db:
        for card, pid, verdict, papers, spans in new:
            item = {'id': card, 'library_id': pid, 'status': verdict, 'papers': papers, 'lines': spans}
            if pid is not None:
                title, doi, status, path = db.execute(
                    'SELECT title,doi,fulltext_status,text_path FROM papers WHERE id=?', (pid,)).fetchone()
                item.update(title=title, doi=doi, retrieval_status=status, text_path=path)
                if spans:
                    raw = (lib / path).read_bytes()
                    lines = raw.decode('utf-8-sig').split('\n')
                    assert all(1 <= a <= b <= len(lines) and any(s.strip() for s in lines[a-1:b]) for a, b in spans)
                    item['source_sha256'] = digest(raw)
                else:
                    assert path is None
            else:
                item['retrieval_status'] = 'no uniquely identified version for requested alias in local library'
            records.append(item)
            unique[verdict] += 1
            for p in papers:
                tally[p][verdict] += 1
    return {'counting_rule': 'one primary state per card; cross-listed papers reuse cards; P07 context cites X-VDA5050',
            's1_unique': prior_counts, 'combined_unique': unique, 'by_paper': tally, 'addenda': records}


def rho(x, y):
    ranks = rankdata(np.asarray([x, y]), axis=1)
    ranks -= ranks.mean(axis=1, keepdims=True)
    norms = np.linalg.norm(ranks, axis=1)
    return None if np.prod(norms) == 0 else float(np.clip(np.dot(*ranks) / np.prod(norms), -1, 1))


def pair_counts(x, y):
    concordant = discordant = tied = 0
    for i in range(len(x)):
        for j in range(i):
            sign = (x[i] - x[j]) * (y[i] - y[j])
            concordant += int(sign > 0)
            discordant += int(sign < 0)
            tied += int(sign == 0)
    return {'concordant': concordant, 'discordant': discordant, 'at_least_one_side_tied': tied}


def foundation_replay(g3_core):
    path = 'out/foundation_audit/foundation_compatibility_report'
    if not (ROOT / (path + '.json')).exists() or not (ROOT / (path + '.md')).exists():
        return {'skipped': 'raw foundation replay json kept in local audit archive; see results/foundation_audit/foundation_compatibility_report.md'}
    md = (ROOT / (path + '.md')).read_bytes()
    data = load(path + '.json')
    f = data['f3_f4']
    out = {}
    for suite, expected in f['cohort_a_rank_summary'].items():
        rows = [r for r in f['cohort_a_replay_rows'] if r['suite'] == suite]
        fields = ('disc_replay_tardiness_s', 'cont_replay_tardiness_s', 'disc_replay_makespan_s',
                  'cont_replay_makespan_s', 'disc_replay_comp', 'cont_replay_comp')
        mean = {p: {k: statistics.fmean(r[k] for r in rows if r['policy'] == p) for k in fields}
                for p in sorted({r['policy'] for r in rows})}
        d, c, dm, cm, dc, cc = [[x[k] for x in mean.values()] for k in fields]
        assert round(rho(d, c), 4) == expected['tardiness_spearman_rho']
        assert round(float(kendalltau(d, c).statistic), 4) == expected['tardiness_kendall_tau']
        per_episode = {}
        for key in sorted({r['episode_key'] for r in rows}):
            group = [r for r in rows if r['episode_key'] == key]
            td_d, td_c = ([r[k] for r in group] for k in fields[:2])
            per_episode[key] = {'tardiness_rho': rho(td_d, td_c), 'pairs': pair_counts(td_d, td_c)}
        legacy = [x for p, x in mean.items() if not p.startswith('V20')]
        legacy_d, legacy_c = [[x[k] for x in legacy] for k in fields[:2]]
        out[suite] = {'tardiness_rho': rho(d, c), 'tardiness_kendall_tau_b': float(kendalltau(d, c).statistic),
                      'tardiness_rho_excluding_v20': rho(legacy_d, legacy_c),
                      'tardiness_pair_counts': pair_counts(d, c), 'makespan_rho': rho(dm, cm),
                      'completion_rho': rho(dc, cc), 'discrete_makespan_vs_negative_continuous_completion_rho': rho(dm, [-v for v in cc]),
                      'policy_means': mean, 'per_episode': per_episode,
                      'continuous_incomplete_rows': sum(r['cont_replay_comp'] < r['total_tasks'] for r in rows),
                      'discrete_incomplete_rows': sum(r['disc_replay_comp'] < r['total_tasks'] for r in rows),
                      'continuous_collision_ticks': sum(r['cont_col_ticks'] for r in rows),
                      'geometry_edge_euclidean_ratios': sorted({r['edge_len_to_euc_mean'] for r in rows}),
                      'continuous_row_gate_event_range': [min(r['cont_row_gates'] for r in rows), max(r['cont_row_gates'] for r in rows)]}
    rows = [r for r in f['cohort_a_replay_rows'] if r['policy'] == CORE]
    identity = []
    for row in rows:
        original = g3_core[row['episode_key']]
        identity.append({'episode_key': row['episode_key'], 'g3_cmax': float(original['cmax']),
                         'foundation_export_cmax': row['track_b_orig_cmax'], 'g3_ja': float(original['net_obj']),
                         'foundation_export_ja': row['track_b_orig_net_obj']})
    return {'source_md': path + '.md', 'md_sha256': digest(md), 'suites': out, 'v19_core_original_join': identity,
            'scope': '7 policies including a later V20.1, two nominal episode keys per suite; descriptive only'}


@dataclass(frozen=True)
class Job:
    release: float
    due: float
    upstream: tuple
    downstream: tuple
    family: int
    travel_noise: float


@dataclass(frozen=True)
class Instance:
    jobs: tuple
    blackout: tuple
    actual_blackout: tuple
    turn: tuple


def instance(seed, profile):
    rng = np.random.default_rng(np.random.SeedSequence([seed, PROFILES.index(profile)]))
    spacing = 2.0 if profile == 'staggered' else .5
    jobs = []
    for j in range(15):
        upstream, downstream = (tuple(np.round(rng.uniform(1.0, 5.5, 2), 2)) for _ in range(2))
        release = round(j * spacing + float(rng.uniform(0, spacing)), 2)
        due = round(release + float(rng.uniform(12, 29)), 2)
        jobs.append(Job(release, due, upstream, downstream, int(rng.integers(2)), float(rng.uniform(.8, 1.25))))
    starts = rng.uniform(6, 20, 3)
    durations = rng.uniform(3, 10, 3)
    blackout = tuple((float(start), float(start + dur)) for start, dur in zip(starts, durations))
    drift = rng.uniform(-1.0, 2.5, 3)
    actual = tuple((a + shift, b + shift) for (a, b), shift in zip(blackout, drift))
    turn = (float(rng.uniform(2.0, 5.0)), float(rng.uniform(1.5, 3.8)), float(rng.uniform(.3, 1.8)))
    return Instance(tuple(jobs), blackout, actual, turn)


# The two direct passages and the crossover have separate unary calendars.
# A move occupies its corridor until delivery. The destination buffer is unbounded.
ROUTE_BASE = ((3.0, 4.4, 6.4), (4.5, 3.1, 6.1))


def job_order(inst, priority):
    deadline_weight, work_weight, release_weight = priority
    return sorted(range(len(inst.jobs)), key=lambda j: (
        release_weight * inst.jobs[j].release + deadline_weight * inst.jobs[j].due
        + work_weight * (min(inst.jobs[j].upstream) + min(inst.jobs[j].downstream)), j))


def state():
    return [0., 0.], [0., 0.], [0., 0., 0.], [-1, -1, -1]


def transfer(inst, job, u, v, r, ready, free, last, mode, mean, factors=FULL):
    direction = u ^ v ^ job.family
    nominal = ROUTE_BASE[u ^ v][r] + .55 * direction
    setup = 0.0
    if mode == 1:
        return ready, ready + nominal + mean[r], direction
    if mode == 0:
        return ready, ready + nominal, direction
    cap, turns, closures = factors
    duration = nominal * (job.travel_noise if mode == 3 else 1.)
    if turns and last >= 0 and last != direction:
        setup = inst.turn[r]
    start = max(ready, free) if cap else ready
    if closures:
        begin, end = (inst.actual_blackout if mode == 3 else inst.blackout)[r]
        if start < end and start + setup + duration > begin:
            start = end
    return start, start + setup + duration, direction


def evaluate_choice(inst, job, choice, resources, mode, mean, factors=FULL):
    u, v, route = choice
    up, down, free, last = resources
    ready = max(job.release, up[u]) + job.upstream[u]
    start, delivery, direction = transfer(inst, job, u, v, route, ready, free[route], last[route], mode, mean, factors)
    finish = max(down[v], delivery) + job.downstream[v]
    return ready, start, delivery, finish, direction


def commit(choice, times, resources):
    u, v, route = choice
    ready, _, delivery, finish, direction = times
    up, down, free, last = resources
    up[u] = ready
    down[v] = finish
    free[route] = delivery
    last[route] = direction


CHOICES = tuple(product(range(2), range(2), range(3)))


def make_plan(inst, priority, mode, mean):
    resources = state()
    plan = []
    for j in job_order(inst, priority):
        job = inst.jobs[j]
        best_key = (math.inf,)
        for choice in CHOICES:
            times = evaluate_choice(inst, job, choice, resources, mode, mean)
            ready, _, delivery, finish, _ = times
            key = (finish + .35 * max(0., finish - job.due) + .1 * delivery, ready, choice)
            if key < best_key:
                best_key, best_choice, best_times = key, choice, times
        commit(best_choice, best_times, resources)
        plan.append((j, *best_choice))
    return tuple(plan)


def replay(inst, plan, mode, mean=(), factors=FULL, details=False):
    resources = state()
    deliveries, finishes, tardiness, transit = [], [], [], []
    assert sorted(row[0] for row in plan) == list(range(len(inst.jobs)))
    for j, *choice in plan:
        job = inst.jobs[j]
        ready, start, delivery, finish, direction = times = evaluate_choice(inst, job, choice, resources, mode, mean, factors)
        assert job.release <= ready <= start <= delivery <= finish
        if mode == 3 and factors[0]:
            assert start >= resources[2][choice[2]]
        if mode == 3 and factors[2]:
            begin, end = inst.actual_blackout[choice[2]]
            assert delivery <= begin or start >= end
        commit(choice, times, resources)
        deliveries.append(delivery)
        finishes.append(finish)
        tardiness.append(max(0, finish - job.due))
        transit.append((choice[2], delivery - ready - ROUTE_BASE[choice[0] ^ choice[1]][choice[2]] - .55 * direction))
    metrics = {'transfer_makespan_s': max(deliveries), 'production_makespan_s': max(finishes),
               'tardiness_s': sum(tardiness), 'jobs_completed': len(finishes)}
    return (metrics, transit) if details else metrics


def pilot_means():
    delays = defaultdict(list)
    for seed, profile in product(PILOT, PROFILES):
        inst = instance(seed, profile)
        for priority in PRIORITIES:
            base = make_plan(inst, priority, 0, ())
            # Probe each corridor on a rotating quarter of the jobs in calibration only.
            plan = tuple((j, u, v, (j // 4 + seed) % 3 if (j + seed) % 4 == 0 else r)
                         for j, u, v, r in base)
            _, excess = replay(inst, plan, 3, details=True)
            for r, value in excess:
                delays[r].append(value)
    return tuple(max(0., statistics.fmean(delays[r])) for r in range(3)), [len(delays[r]) for r in range(3)]


def objective(row):
    return row['tardiness_s'] + .35 * row['production_makespan_s']


def ranks_against_library(pred, actual, field):
    return rho([row[field] for row in pred], [row[field] for row in actual])


def mechanism_decomposition(plans, inst, actual, free_pred):
    masks = tuple(product((False, True), repeat=len(FACTORS)))
    values = {}
    for factors in masks:
        outcomes = actual if factors == FULL else [replay(inst, plan, 3, factors=factors) for plan in plans]
        values[factors] = {'rho': ranks_against_library(free_pred, outcomes, 'tardiness_s'),
                           'tardiness_s': statistics.fmean(r['tardiness_s'] for r in outcomes),
                           'transfer_makespan_s': statistics.fmean(r['transfer_makespan_s'] for r in outcomes)}
    shapley = {}
    for i, name in enumerate(FACTORS):
        shapley[name] = {}
        for metric in values[FULL]:
            terms = []
            for mask, vals in values.items():
                if mask[i]:
                    continue
                on = mask[:i] + (True,) + mask[i+1:]
                n_before = sum(mask)
                a, b = vals[metric], values[on][metric]
                if a is not None and b is not None:
                    terms.append((b - a) / (3 * math.comb(2, n_before)))
            shapley[name][metric] = sum(terms) if len(terms) == 4 else None
    return {'factorial': {''.join(str(int(x)) for x in mask): v for mask, v in values.items()}, 'shapley': shapley}


def synthetic_audit():
    assert len(set(PILOT) & set(EVALUATION)) == 0
    mean, counts = pilot_means()
    records = []
    for seed, profile in product(EVALUATION, PROFILES):
        inst = instance(seed, profile)
        candidate_plans = [[make_plan(inst, p, mode, mean) for p in PRIORITIES] for mode in range(len(ETA))]
        library = sorted(set(plan for plans in candidate_plans for plan in plans))
        predictions = [[replay(inst, plan, mode, mean) for plan in library] for mode in range(len(ETA))]
        actual = [replay(inst, plan, 3) for plan in library]
        free = predictions[0]
        metrics = ('transfer_makespan_s', 'production_makespan_s', 'tardiness_s')
        rank = {eta: {k: ranks_against_library(pred, actual, k) for k in metrics} for eta, pred in zip(ETA, predictions)}
        selections = {}
        end = min(map(objective, actual))
        plan_ids = {plan: i for i, plan in enumerate(library)}
        for eta, plans, pred in zip(ETA, candidate_plans, predictions):
            own = sorted({plan_ids[p] for p in plans})
            ix = min(own, key=lambda i: (objective(pred[i]), i))
            common_ix = min(range(len(library)), key=lambda i: (objective(pred[i]), i))
            selections[eta] = {'plan_index': ix, 'candidate_indices': own, 'realized': actual[ix], 'predicted': pred[ix],
                               'common_library_selection_index': common_ix,
                               'common_library_selection_realized': actual[common_ix],
                               'route_counts': [sum(move[3] == route for move in library[ix]) for route in range(3)],
                               'common_fast_replay': free[ix], 'finite_library_regret': objective(actual[ix]) - end,
                               'degradation': {k: actual[ix][k] - free[ix][k] for k in metrics},
                               'prediction_error': {k: actual[ix][k] - pred[ix][k] for k in metrics}}
        records.append({'seed': seed, 'profile': profile, 'n_plans': len(library), 'library': library,
                        'predictions': dict(zip(ETA, predictions)), 'execution': actual, 'rank': rank, 'selected': selections,
                        'mechanisms': mechanism_decomposition(library, inst, actual, free)})
    tests = []
    outcomes = [('tardiness_rank_rho', 'rank', 'tardiness_s'), ('transfer_rank_rho', 'rank', 'transfer_makespan_s'),
                ('production_makespan_rank_rho', 'rank', 'production_makespan_s')]
    outcomes += [(f'{kind}_{key}', kind, key) for kind in ('degradation', 'realized')
                 for key in ('transfer_makespan_s', 'tardiness_s')]
    for reference in ETA[:2]:
        for label, section, key in outcomes:
            diff = defaultdict(list)
            for rec in records:
                if section == 'rank':
                    a, b = (rec['rank'][mode][key] for mode in (ETA[2], reference))
                else:
                    a, b = (rec['selected'][mode][section][key] for mode in (ETA[2], reference))
                if a is not None and b is not None:
                    diff[rec['seed']].append(a - b)
            assert diff
            test = paired_test(f'{ETA[2]} minus {reference}: {label}', [statistics.fmean(d) for d in diff.values()])
            test['paired_profile_cells'] = sum(map(len, diff.values()))
            test['omitted_profile_cells'] = len(records) - test['paired_profile_cells']
            test['reference'] = reference
            test['metric'] = label
            tests.append(test)
    mechanism_tests = []
    for factor, key in product(FACTORS, ('rho', 'tardiness_s', 'transfer_makespan_s')):
        values = defaultdict(list)
        for rec in records:
            value = rec['mechanisms']['shapley'][factor][key]
            if value is not None:
                values[rec['seed']].append(value)
        test = paired_test(f'{factor}: average marginal effect on {key}', [statistics.fmean(v) for v in values.values()])
        test['defined_profile_cells'] = sum(map(len, values.values()))
        mechanism_tests.append(test)
    return {'design': {'evaluation_seeds': EVALUATION, 'pilot_seeds': PILOT, 'profiles': PROFILES,
                       'priorities': PRIORITIES, 'jobs_per_instance': 15, 'eta_names': ETA,
                       'mean_route_increment_s': mean, 'pilot_transfer_counts': counts, 'facet_order': FACTORS,
                       'pilot_protocol': 'free-flow schedules with a rotating quarter-job corridor probe, separate calibration seeds',
                       'rank_scope': 'common deduplicated union of all rules and ETA-generated plans within seed/profile',
                       'execution_scope': 'frozen ready-to-delivery commitments; announced blackout jitters and per-trip duration noise are hidden',
                       'selection_scope': 'min predicted T + .35*Cmax within each interface own candidates',
                       'inference': 'equal profile contrasts within seed, 10000 paired seed resamples, exact conditional signed-rank with ties, Holm across 14 tests and a separate 9-test mechanism family'},
            'records': records, 'tests': holm(tests), 'mechanism_tests': holm(mechanism_tests)}


def checks():
    assert exact_signed_rank([1, 1, 2, 0]) == (.25, 3)
    assert exact_signed_rank([0, 0]) == (1., 0)
    assert exact_signed_rank([1, -1, 2, -2]) == (1., 4)
    assert rho([1, 1], [1, 2]) is None and math.isclose(rho([1, 2, 3], [3, 2, 1]), -1.)


def main():
    start = time.perf_counter()
    checks()
    history, g3_core = historical_audit()
    foundation = foundation_replay(g3_core)
    originality = originality_audit()
    synthetic = synthetic_audit()
    elapsed = time.perf_counter() - start
    assert elapsed < 180
    result = {'stage': 'V6_S7_P06_CORESCHED_AUDIT_AND_MASTER_DOSSIER',
              'historical_audit': history, 'foundation_replay': foundation, 'originality': originality, 'diagnostic': synthetic,
              'untimed_diagnostic_sha256': digest(json.dumps(synthetic, sort_keys=True, allow_nan=False).encode()),
              'runtime_s': round(elapsed, 3), 'runner_sha256': digest(Path(__file__).read_bytes())}
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    (HERE / 'result.json').write_text(text, encoding='utf-8')
    print(f"P06: CoRe-Sched {history['combined_complete'][0]}/240; {len(synthetic['records'])} paired instances; {elapsed:.2f} s")
    print('Untimed diagnostic SHA-256:', result['untimed_diagnostic_sha256'])


if __name__ == '__main__':
    main()
