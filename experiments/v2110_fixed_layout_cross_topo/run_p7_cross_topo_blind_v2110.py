"""Pre-registered, resumable fixed-layout cross-topology confirmation."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
import json
from math import isclose, isfinite
from importlib.metadata import version
from pathlib import Path
import platform
from statistics import mean
import sys
from time import perf_counter

from experiments.v2100_codesign_sota.run_w2_crc_lns_v3 import _wilcoxon
from experiments.v2100_codesign_sota.run_w3_blind_confirmation_v2100 import _native_paths, _panel_lock

from .run_p2_p3_fleet_sizing_and_ablation import (
    A0, A1, DEV_SEEDS, FACTORIAL, FLEETS, HERE, MAPS, REGIMES, SAFETY, SHOCKS, digest, dump,
    carry_feasible_references, expected_input_hashes, fleet_cap, make_case, run_case, scenario, verify_shock_exposure,
    verify_stratum_recovery_exposure,
)

ROOT = HERE.parents[1]
SPEC = 'p_v2110_frozen_protocol.spec'
ALGO_SPEC = 'p_v2110_algo_freeze.spec'
BLIND = 'p7_v2110_blind_confirmation.json'
SMOKE = 'p7_v2110_smoke.json'
SCHEMA = 'amr.v2110.p7.v1'
WORKERS = 16
BLIND_SEED_COUNT = 14
SATURATED_HORIZON_S = 3600
TEXT_SUFFIXES = frozenset({'.py', '.md', '.rs', '.toml', '.lock', '.json', '.csv', '.txt', '.yml', '.yaml', '.spec'})


def file_hash(path, policy='lf_canonical_utf8'):
    from hashlib import sha256

    data = path.read_bytes()
    if policy == 'lf_canonical_utf8':
        data = data.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n').encode('utf-8')
    elif policy != 'raw_bytes':
        raise ValueError(f'Unsupported hash policy {policy}')
    return sha256(data).hexdigest()


def execution_environment():
    import os
    from amr_sched.rust_reservation import is_rust_core_available

    return dict(python=platform.python_version(), implementation=platform.python_implementation(),
                platform=sys.platform, machine=platform.machine(), system_release=platform.release(),
                dependencies={key: version(key) for key in ('numpy', 'scipy')},
                reservation_backend='native' if is_rust_core_available() else 'python_fallback',
                thread_overrides={k: os.environ.get(k) for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')})


def source_hashes():
    paths = set((ROOT / 'amr_sched').rglob('*.py')) | set(HERE.glob('*.py'))
    paths.update((ROOT / 'tools/wheelset_scene').rglob('*.py'))
    for folder in ('v260_integrated_prod_logistics', 'v280_high_concurrency_traffic', 'v2100_codesign_sota'):
        paths.update((HERE.parent / folder).glob('*.py'))
    paths.update(path for path in (ROOT / 'scenes').rglob('*') if path.is_file())
    paths.update((ROOT / 'web').rglob('*.py'))
    paths.update((ROOT / 'results/MANIFEST.json', ROOT / 'pyproject.toml'))
    for pattern in ('*.rs', 'Cargo.toml', 'Cargo.lock'):
        paths.update(p for p in (ROOT / 'crates').rglob(pattern) if 'target' not in p.relative_to(ROOT / 'crates').parts)
    sources = {}
    for path in sorted(paths):
        policy = 'lf_canonical_utf8' if path.suffix.lower() in TEXT_SUFFIXES else 'raw_bytes'
        sources[path.relative_to(ROOT).as_posix()] = dict(policy=policy, sha256=file_hash(path, policy))
    native = _native_paths()
    if 'metric_shield' not in native:
        raise RuntimeError('Fixed-layout confirmation requires the native planar shield')
    binaries = {role: dict(name=path.name, sha256=file_hash(path, 'raw_bytes')) for role, path in native.items()}
    return sources, binaries


def _matrix(maps):
    """Return unique physical runs and their overlapping registered axes."""
    cells = defaultdict(set)
    novel = tuple(s for s in maps if s not in MAPS)
    for sid in (*MAPS[:5], *novel):
        regimes = ('saturated', 'R3_Cal', 'R5_Cal') if sid == 'railway03_slp' else ('saturated',)
        for cell, (authority, arm) in product(regimes, FACTORIAL):
            cells[sid, cell, 'steady', authority, arm].add('authority_factorial')
    for sid in ('railway03_slp', 'Workshop-E', *novel[:1]):
        for arm in ('B0', 'B1', 'B2', 'B3', 'B4'):
            cells[sid, 'saturated', 'steady', A0, arm].add('mechanisms')
        cell = 'R3_Cal' if sid == 'railway03_slp' else 'saturated'
        for arm, shock in product(('B0', 'B3', 'B4'), SHOCKS):
            cells[sid, cell, shock, A0, arm].add('dynamic')
    for sid, arms in (
        ('railway03_slp', ((A0, 'B0'), (A0, 'B2'), (A0, 'B3'), (A1, 'B3'))),
        ('railway01', ((A0, 'B0'), (A0, 'B2'), (A0, 'B3'), (A1, 'B3'))),
        ('railway02', ((A0, 'B0'),)),
    ):
        for authority, arm in arms:
            cell = 'navigation' if sid == 'railway02' else 'saturated'
            cells[sid, cell, 'steady', authority, arm].add('navigation_coverage' if cell == 'navigation' else 'railway_coverage')
    return cells


def _smoke_matrix():
    return {('railway03_slp', 'R3_Cal', SHOCKS[0], A0, 'B4'): {'dynamic'},
            ('railway03_slp', 'saturated', 'steady', A0, 'B0'): {'railway_coverage'},
            ('Workshop-E', 'saturated', SHOCKS[1], A0, 'B4'): {'dynamic'},
            ('railway02', 'navigation', 'steady', A0, 'B0'): {'navigation_coverage'},
            **{('Workshop-E', 'saturated', 'steady', a, b): {'authority_factorial'} for a, b in FACTORIAL}}


def _endpoint_names(cell):
    if cell in REGIMES:
        return ('production.completed', 'production.within_3h_rate', 'production.rework.completion_rate',
                'production.non_rework.completion_rate', 'production.rework.admission_wait_s',
                'production.non_rework.admission_wait_s')
    return ('completed_transports', 'reservation_wait_s') if cell == 'navigation' else (
        'bounds.l2', 'completed_transports', 'reservation_wait_s')


def _contrasts(matrix):
    strata = defaultdict(set)
    for sid, cell, shock, authority, arm in matrix:
        strata[sid, cell, shock].add((authority, arm))
    contrasts = []
    for (sid, cell, shock), arms in sorted(strata.items()):
        comparisons = []
        baseline = (A0, 'B0')
        if baseline in arms:
            for arm in sorted(arms - {baseline}):
                comparisons.append((f'{arm[0][:2]}_{arm[1]}-A0_B0', ((-1, *baseline), (1, *arm))))
        if {(A0, 'B3'), (A0, 'B4')} <= arms:
            comparisons.append(('A0_B4-A0_B3', ((-1, A0, 'B3'), (1, A0, 'B4'))))
        if set(FACTORIAL) <= arms:
            comparisons.extend((
                ('A1_B3-A1_B0', ((-1, A1, 'B0'), (1, A1, 'B3'))),
                ('A1_B3-A0_B3', ((-1, A0, 'B3'), (1, A1, 'B3'))),
                ('A1-A0_x_B3-B0', ((1, A0, 'B0'), (-1, A0, 'B3'), (-1, A1, 'B0'), (1, A1, 'B3'))),
            ))
        for (name, terms), metric in product(comparisons, _endpoint_names(cell)):
            contrasts.append(dict(scenario_id=sid, cell=cell, shock=shock, name=name,
                                  terms=[list(term) for term in terms], metric=metric,
                                  favorable='negative' if metric.endswith('_s') else 'positive',
                                  primary_confirmatory=name in {'A0_B3-A0_B0', 'A1_B3-A0_B3', 'A0_B4-A0_B3'}
                                  and metric in {'bounds.l2', 'production.within_3h_rate'}))
    return contrasts


def _unseen_files():
    return tuple(sorted(p for p in (HERE / 'unseen_maps').rglob('*') if p.is_file()))


def algorithm_manifest():
    sources, native = source_hashes()
    return dict(schema='amr.v2110.algorithm_freeze.v1', unseen_map_files=0,
                source_sha256=sources, native_binaries=native)


def algorithm_freeze(path):
    if _unseen_files():
        raise ValueError('Algorithm freeze requires zero files in unseen_maps')
    return build_seal(path, algorithm_manifest())


def protocol(*, smoke=False, workers=WORKERS, algo_path=None):
    if type(workers) is not int or workers < 1 or (not smoke and workers != WORKERS):
        raise ValueError('The full protocol registers 16 workers')
    algo_hash, unseen_assets = None, {}
    if not smoke:
        algo_hash = build_seal(algo_path or HERE / ALGO_SPEC, algorithm_manifest(), existing=True)
        paths = _unseen_files()
        if any(path.parent != HERE / 'unseen_maps' or path.suffix != '.json' for path in paths):
            raise ValueError('Unseen map assets must be top-level JSON files')
        if len(paths) < 2:
            raise ValueError('Blind seal requires at least two qualifying unseen MV3 maps')
        for path in paths:
            sid = path.stem
            if sid in MAPS:
                raise ValueError('Unseen scenario IDs must be distinct from built-in maps')
            scenario.cache_clear()
            if fleet_cap(scenario(sid)) < 1:
                raise ValueError(f'{sid}: no runnable authored fleet')
            unseen_assets[sid] = file_hash(path)
    unseen = tuple(unseen_assets)
    seeds = [DEV_SEEDS[0]] if smoke else list(range(11401, 11401 + BLIND_SEED_COUNT))
    matrix = _smoke_matrix() if smoke else _matrix((*MAPS, *unseen))
    comparisons = _contrasts(matrix)
    if not smoke and (len(comparisons) > 350 or 2 / 2 ** BLIND_SEED_COUNT >= .05 / len(comparisons)):
        raise ValueError('The registered global family exceeds the exact signed-rank design limit')
    assignments = []
    for (sid, cell, shock, a, b), axes in sorted(matrix.items()):
        n = FLEETS[sid] if sid in FLEETS else min(20, fleet_cap(scenario(sid)))
        horizon = (1800 if cell in REGIMES else 900) if smoke else (
            None if cell in REGIMES else SATURATED_HORIZON_S)
        for seed in seeds:
            case = make_case(sid, n, a, b, seed, cell, shock, horizon=horizon)
            assignments.append(dict(id=digest(case), case=case, axes=sorted(axes), **expected_input_hashes(case)))
    files, native = source_hashes()
    return dict(schema=SCHEMA, smoke=smoke, seeds=seeds, workers=workers, assignments=assignments,
                comparisons=comparisons, unseen_maps=list(unseen), unseen_asset_sha256=unseen_assets,
                 algorithm_freeze_sha256=algo_hash, execution_environment=execution_environment(), source_sha256=files,
                text_hash_policy='lf_canonical_utf8', binary_hash_policy='raw_bytes',
                native_binary_platform=f'{sys.platform}/{platform.machine()}', native_binaries=native,
                statistics=dict(test='exact two-sided signed rank with ties and zero omission',
                                alpha=.05, multiplicity={'global_family': 'Holm across all registered contrasts',
                                                          'primary_confirmatory': 'Holm within the registered primary subset'},
                                missing_pairs='report undefined strata and count them in Holm as p=1',
                                topology_unit='one per map; average eligible stratum contrasts within map',
                                production_contract='authored fleet envelope; R3_Cal/R5_Cal demand and work',
                                disturbance_contract='reveal at the live frontier, then drain committed tours'))


def build_seal(path, expected, *, existing=False):
    if path.exists():
        saved = json.loads(path.read_text(encoding='utf-8'))
        if saved != expected:
            raise ValueError('Protocol or execution dependencies differ from the seal')
    elif existing:
        raise FileNotFoundError(path)
    else:
        dump(path, expected)
    return file_hash(path)


def _at_metric(row, metric):
    for name in metric.split('.'):
        row = row[name]
    return row


def statistics(rows, frozen):
    index = {(c['scenario_id'], c['cell'], c['shock'], c['authority'], c['arm'], c['seed']): row
             for row in rows for c in (row['case'],)}
    tests = []
    for contrast in frozen['comparisons']:
        sid, cell, shock = (contrast[k] for k in ('scenario_id', 'cell', 'shock'))
        deltas, excluded = [], []
        for seed in frozen['seeds']:
            values = [(coef, _at_metric(index[sid, cell, shock, a, b, seed], contrast['metric']))
                      for coef, a, b in contrast['terms']]
            if any(v is None for _, v in values):
                excluded.append(seed)
            else:
                deltas.append(sum(k * v for k, v in values))
        statistic, p = _wilcoxon(deltas)
        tests.append(dict(**contrast, deltas=deltas, excluded_seeds=excluded, n_pairs=len(deltas),
                          mean_delta=mean(deltas) if deltas else None, statistic=statistic, p=p))
    for name, family in (('global_family', tests),
                         ('primary_confirmatory', [r for r in tests if r['primary_confirmatory']])):
        running = 0.
        for rank, test in enumerate(sorted(family, key=lambda row: row['p'])):
            running = max(running, min(1., (len(family) - rank) * test['p']))
            test[f'p_holm_{name}'] = running
    for test in tests:
        test.setdefault('p_holm_primary_confirmatory', None)
        test['p_holm'] = test['p_holm_global_family']
    topology = defaultdict(lambda: defaultdict(list))
    for test in tests:
        if test['mean_delta'] is not None:
            key = test['name'], test['metric'], test['shock'], test['favorable']
            topology[key][test['scenario_id']].append(test['mean_delta'])
    cross = []
    for (name, metric, shock, favorable), maps in sorted(topology.items()):
        by_map = {sid: mean(values) for sid, values in sorted(maps.items())}
        values = tuple(by_map.values())
        cross.append(dict(name=name, metric=metric, shock=shock, topology_units=len(values), per_map=by_map,
                          mean=mean(values), min=min(values), max=max(values),
                          win_count=sum(x > 0 if favorable == 'positive' else x < 0 for x in values)))
    bounds = defaultdict(list)
    reference_rows = [dict(row, bounds=dict(row['bounds']) if row['bounds'] is not None else None) for row in rows]
    carry_feasible_references(reference_rows)
    for row in reference_rows:
        c = row['case']
        if row['bounds'] is not None:
            bounds[c['scenario_id'], c['shock'], c['authority'], c['arm']].append(row['bounds'])
    return dict(paired=tests, cross_topology=cross, map_bounds=[dict(scenario_id=sid, shock=shock, authority=a, arm=b,
                     **{k: mean(r[k] for r in group) for k in ('u1', 'u2', 'l1', 'l2', 'gap_g')},
                     unreachable_od_pairs=[list(od) for od in sorted({tuple(od) for r in group
                                                                      for od in r['unreachable_od_pairs']})])
                     for (sid, shock, a, b), group in sorted(bounds.items())])


def _finite(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def _count(value):
    return type(value) is int and value >= 0


def _sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


BASE_ROW_KEYS = frozenset('case maturity elapsed_s safety event_time_balance_ok completed_transports jobs_per_hour '
                         'reservation_wait_s deadhead_s shield_sha256 cbf_evaluations eligible_planar_motion_steps '
                         'parking_audit smart_chaining_audit convoy_audit a1_audit dynamic_recovery_audit traffic_search_audit '
                         'disturbance_sha256 disturbances production bounds demand_sha256 assignment_id spec_sha256 '
                         'row_sha256'.split())


def validate_row(row, assignment, frozen, spec_hash):
    def require(ok, field):
        if not ok:
            raise ValueError(f'{assignment["id"]}: malformed or invalid {field}')

    case = assignment['case']
    navigation = case['cell'] == 'navigation'
    require(isinstance(row, dict) and set(row) == BASE_ROW_KEYS | ({'navigation'} if navigation else set()), 'row fields')
    require(row['case'] == case and row['assignment_id'] == assignment['id'] and row['spec_sha256'] == spec_hash, 'custody')
    require(row['row_sha256'] == digest({k: v for k, v in row.items() if k != 'row_sha256'}), 'row SHA-256')
    for k in ('demand_sha256', 'disturbance_sha256'):
        require(_sha(row[k]) and row[k] == assignment[k], k)
    require(isinstance(row['safety'], dict) and set(row['safety']) == set(SAFETY) and all(
        _count(v) and v == 0 for v in row['safety'].values()), 'safety')
    require(row['event_time_balance_ok'] is (None if navigation else True), 'event time balance')
    require(_count(row['completed_transports']) and all(_finite(row[k]) for k in (
        'elapsed_s', 'jobs_per_hour', 'reservation_wait_s')), 'metrics')
    require(isclose(row['jobs_per_hour'], 3600 * row['completed_transports'] / case['horizon_s'], abs_tol=1e-8),
            'throughput accounting')
    require(row['deadhead_s'] is None if navigation else _finite(row['deadhead_s']), 'deadhead')
    require(row['maturity'] == {'railway03_slp': 'MV5', 'railway01': 'MV3', 'railway02': 'MV2',
                                **dict.fromkeys(MAPS[1:5], 'MV4')}.get(case['scenario_id'], 'MV3'), 'maturity')
    parking = row['parking_audit']
    require(isinstance(parking, dict) and _count(parking.get('overflow_vehicles')) and parking['overflow_vehicles'] == 0
            and _count(parking.get('authored_berths')), 'authored parking')
    if navigation:
        require(parking['authored_berths'] == 0 and row['navigation'].get('authored_parking_gap')
                and row['navigation'].get('verified_steps', 0) > 0, 'MV2 parking gap and guarded execution')
    else:
        require(parking.get('requested_fleet') == case['fleet'] and parking.get('adequate_authored_only') is True,
                'authored fleet envelope')
    require(all(_count(row[k]) for k in ('cbf_evaluations', 'eligible_planar_motion_steps')), 'CBF counters')
    if case['physical_feedback']:
        require(row['shield_sha256'] == frozen['native_binaries']['metric_shield']['sha256'] and
                0 < row['eligible_planar_motion_steps'] <= row['cbf_evaluations'], 'native planar exposure')
    else:
        require(row['shield_sha256'] is None and row['cbf_evaluations'] == row['eligible_planar_motion_steps'] == 0,
                'CBF applicability')
    p, bounds = row['production'], row['bounds']
    if case['cell'] in REGIMES:
        require(bounds is None and isinstance(p, dict) and set(p) == {
            'offered', 'completed', 'within_3h_count', 'within_3h_rate', 'wms_conservation_ok', 'rework', 'non_rework'
        }, 'production fields')
        require(all(_count(p[k]) for k in ('offered', 'completed', 'within_3h_count')) and
                0 <= p['within_3h_count'] <= p['completed'] <= p['offered'] <= REGIMES[case['cell']].wagons and
                p['wms_conservation_ok'] is True and _finite(p['within_3h_rate']) and isclose(
                    p['within_3h_rate'], p['within_3h_count'] / p['offered'] if p['offered'] else 0), 'production totals')
        for k in ('rework', 'non_rework'):
            c = p[k]
            require(isinstance(c, dict) and set(c) == {'offered', 'completed', 'admitted', 'completion_rate', 'admission_wait_s'}
                    and all(_count(c[i]) for i in ('offered', 'admitted', 'completed')) and
                    c['completed'] <= c['admitted'] <= c['offered'], 'production cohorts')
            want = c['completed'] / c['offered'] if c['offered'] else None
            require(c['completion_rate'] == want and (_finite(c['admission_wait_s']) if c['admitted'] else
                                                      c['admission_wait_s'] is None), 'cohort endpoints')
        require(all(p['rework'][k] + p['non_rework'][k] == p[k] for k in ('offered', 'completed')), 'cohort accounting')
    elif navigation:
        require(p is bounds is None, 'navigation scope')
    else:
        require(p is None and isinstance(bounds, dict) and set(bounds) == {'u1', 'u2', 'l1', 'l2', 'gap_g', 'unreachable_od_pairs',
                'closed_transports_by_od', 'binding_choke'}, 'capacity fields')
        u1, u2, l1, l2, gap = (bounds[k] for k in ('u1', 'u2', 'l1', 'l2', 'gap_g'))
        counts = bounds['closed_transports_by_od']
        require(all(_finite(x) for x in (u1, u2, l1, l2, gap)) and u2 > 0 and u1 + 1e-9 >= u2
                and u2 + 1e-9 >= l1 == l2 and isinstance(bounds['unreachable_od_pairs'], list) and
                isclose(gap, (u2 - l2) / u2, abs_tol=1e-9) and isinstance(counts, list) and bool(counts) and
                all(_count(c) for c in counts) and sum(counts) <= row['completed_transports'] and
                isclose(l2, min(counts) * len(counts) * 3600 / case['horizon_s'], abs_tol=1e-9), 'capacity accounting')
    search = row['traffic_search_audit']
    require(isinstance(search, dict) and set(search) == {'propose_evaluations', 'sipp_evaluations'}
            and all(_count(n) for n in search.values()), 'traffic search telemetry')
    verify_shock_exposure(row, case)
    mechanism_keys = {'smart_chaining_audit': ('chains_accepted', 'parking_roundtrips_avoided', 'safe_dwell_holds'),
                      'convoy_audit': ('exclusive_violations', 'batches_formed', 'same_dir_follows',
                                       'downstream_drain_blocks', 'reverse_starvation_flips'),
                      'a1_audit': ('connectivity_ok', 'disabled_arc_count', 'phase_bridge_count', 'certificate'),
                      'dynamic_recovery_audit': ('enabled',)}
    for field, keys in mechanism_keys.items():
        require(isinstance(row[field], dict), field)
        if field == 'smart_chaining_audit' and case['arm'] in {'B1', 'B3', 'B4'}:
            require(all(_count(row[field].get(k)) for k in keys), field)
        elif field == 'convoy_audit' and case['arm'] in {'B2', 'B3', 'B4'}:
            require(all(_count(row[field].get(k)) for k in keys) and row[field]['exclusive_violations'] == 0, field)
        elif field == 'a1_audit' and case['authority'] == A1:
            require(all(k in row[field] for k in keys) and bool(row[field]['certificate']), field)
        elif field == 'dynamic_recovery_audit':
            require(row[field].get('enabled') is (case['arm'] == 'B4'), field)
            if case['arm'] == 'B4':
                require(all(_count(row[field].get(k)) for k in ('causal_cone_repairs', 'selective_deferrals',
                        'cvcr_preempt_accepts', 'pdg_escapes', 'commitment_violations', 'applied_decisions',
                        'shock_dispatch_deferrals')), field)
                audit = row[field]
                require(audit['applied_decisions'] >= audit['shock_dispatch_deferrals'], 'applied recovery decisions')


def _validated_rows(saved, frozen, spec_hash, *, complete):
    if (not isinstance(saved, dict) or saved.get('schema') != SCHEMA or saved.get('smoke') is not frozen['smoke'] or
            saved.get('spec_sha256') != spec_hash or not isinstance(saved.get('runs'), list)):
        raise ValueError('Confirmation header does not match the frozen protocol')
    expected = {a['id']: a for a in frozen['assignments']}
    if not expected or len(expected) != len(frozen['assignments']):
        raise ValueError('Empty or duplicate protocol assignments')
    rows, paired = {}, {}
    for row in saved['runs']:
        key = row.get('assignment_id') if isinstance(row, dict) else None
        if key not in expected or key in rows:
            raise ValueError('Unknown or duplicate run assignment')
        try:
            validate_row(row, expected[key], frozen, spec_hash)
        except (TypeError, KeyError, AttributeError, IndexError) as exc:
            raise ValueError(f'Malformed run {key}') from exc
        c = row['case']
        stratum = (c['scenario_id'], c['cell'], c['seed'])
        assignment = (row['demand_sha256'], row['production']['rework']['offered'] if row['production'] else None)
        if paired.setdefault(stratum, assignment) != assignment:
            raise ValueError(f'Unpaired workload or rework cohort in {stratum}')
        shock_key = (*stratum, c['shock'])
        if paired.setdefault(shock_key, row['disturbance_sha256']) != row['disturbance_sha256']:
            raise ValueError(f'Unpaired disturbance recipe in {stratum}')
        rows[key] = row
    completed = {}
    for receipt in saved['attempts']:
        key = receipt.get('assignment_id')
        if key not in expected or receipt.get('status') not in {'complete', 'failed'}:
            raise ValueError('Invalid attempt receipt')
        if receipt['status'] == 'complete':
            if key in completed or not _sha(receipt.get('row_sha256')):
                raise ValueError('Invalid completed attempt receipt')
            completed[key] = receipt['row_sha256']
        elif not receipt.get('error_type'):
            raise ValueError('Missing failure information in attempt receipt')
    if completed != {key: row['row_sha256'] for key, row in rows.items()}:
        raise ValueError('Attempt receipts disagree with saved results')
    if complete and (not rows or rows.keys() != expected.keys()):
        raise ValueError(f'Incomplete confirmation ({len(rows)}/{len(expected)} runs)')
    if complete and not frozen.get('smoke'):
        verify_stratum_recovery_exposure(list(rows.values()))
    return rows


def validate_confirmation(artifact, spec_path):
    frozen = json.loads(spec_path.read_text(encoding='utf-8'))
    if not isinstance(frozen, dict) or frozen.get('schema') != SCHEMA or frozen.get('smoke') is not False:
        raise ValueError('Expected a frozen blind protocol')
    if not isinstance(artifact, dict) or not artifact.get('runs'):
        raise ValueError('Incomplete confirmation (0 runs)')
    expected = protocol(workers=WORKERS, algo_path=spec_path.with_name(ALGO_SPEC))
    if frozen != expected:
        raise ValueError('Frozen protocol differs from the registered matrix or execution dependencies')
    spec_hash = file_hash(spec_path)
    rows = _validated_rows(artifact, frozen, spec_hash, complete=True)
    ordered = [rows[a['id']] for a in frozen['assignments']]
    if artifact.get('statistics') != statistics(ordered, frozen) or artifact.get('status') != 'complete':
        raise ValueError('Confirmation statistics differ from recomputed registered analyses')
    return frozen


def _initialize_worker(frozen):
    sources, native = source_hashes()
    if ((sources, native) != (frozen['source_sha256'], frozen['native_binaries'])
            or execution_environment() != frozen['execution_environment']):
        raise ValueError('Worker sources or native binary differ from the seal')


def _worker(assignment, spec_hash):
    row = run_case(assignment['case'])
    row.update(assignment_id=assignment['id'], spec_sha256=spec_hash)
    row['row_sha256'] = digest(row)
    return row


def run_panel(out_dir, *, smoke=False, resume=False, workers=WORKERS):
    started = perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (SMOKE if smoke else BLIND)
    spec = out_dir / ('p_v2110_smoke_protocol.spec' if smoke else SPEC)
    with _panel_lock(path):
        frozen = protocol(smoke=smoke, workers=workers, algo_path=out_dir / ALGO_SPEC)
        spec_hash = build_seal(spec, frozen, existing=not smoke)
        payload = dict(schema=SCHEMA, smoke=smoke, spec_sha256=spec_hash, status='partial', runs=[], attempts=[])
        if path.exists():
            if not resume:
                raise FileExistsError(f'{path.name} exists; use --resume')
            payload = json.loads(path.read_text(encoding='utf-8'))
        rows = _validated_rows(payload, frozen, spec_hash, complete=False)
        pending = [a for a in frozen['assignments'] if a['id'] not in rows]
        def checkpoint():
            payload.update(status='partial', runs=[rows[a['id']] for a in frozen['assignments'] if a['id'] in rows])
            payload.pop('statistics', None)
            dump(path, payload)

        failure = None
        checkpoint()
        with ProcessPoolExecutor(max_workers=workers, initializer=_initialize_worker, initargs=(frozen,)) as pool:
            tasks = {}
            try:
                for a in pending:
                    tasks[pool.submit(_worker, a, spec_hash)] = a
            except Exception as exc:
                failure = exc
                checkpoint()
            for task in as_completed(tasks):
                a = tasks[task]
                receipt = dict(assignment_id=a['id'], status='failed')
                try:
                    row = task.result()
                    receipt['row_sha256'] = row.get('row_sha256')
                    validate_row(row, a, frozen, spec_hash)
                    rows[a['id']] = row
                    receipt['status'] = 'complete'
                except Exception as exc:
                    receipt['error_type'] = type(exc).__name__
                    failure = failure or exc
                finally:
                    payload['attempts'].append(receipt)
                    checkpoint()
        if failure is not None:
            raise failure
        _validated_rows(payload, frozen, spec_hash, complete=True)
        if protocol(smoke=smoke, workers=workers, algo_path=out_dir / ALGO_SPEC) != frozen or file_hash(spec) != spec_hash:
            raise ValueError('Execution dependencies changed during confirmation')
        payload.update(status='complete', statistics=statistics(payload['runs'], frozen), elapsed_s=perf_counter() - started)
        dump(path, payload)
    return payload


def dev_timing_pilot():
    """Time one registered dev seed at full horizons; write no artifacts."""
    cells = _matrix(MAPS)
    cases = [make_case(sid, FLEETS[sid], authority, arm, DEV_SEEDS[0], cell, shock,
                       horizon=None if cell in REGIMES else SATURATED_HORIZON_S)
             for sid, cell, shock, authority, arm in sorted(cells)]
    started = perf_counter()
    with ProcessPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(run_case, cases))
    seconds = perf_counter() - started
    # Placeholder IDs determine matrix cardinality only. No novel scenario is
    # authored, loaded or evaluated by this stage.
    expanded = len(_matrix((*MAPS, '<unseen-1>', '<unseen-2>')))
    return dict(seed=DEV_SEEDS[0], workers=WORKERS, runs=len(rows), expanded_runs_per_seed=expanded,
                elapsed_s=seconds, registered_seeds=BLIND_SEED_COUNT,
                projected_blind_s=seconds * expanded / len(rows) * BLIND_SEED_COUNT)


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--stage', choices=('algo-freeze', 'freeze', 'blind-seal', 'blind', 'smoke', 'dev-timing'))
    mode.add_argument('--smoke', action='store_true')
    parser.add_argument('--out-dir', type=Path)
    parser.add_argument('--workers', type=int)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    if args.stage == 'dev-timing':
        if args.out_dir or args.resume or args.workers not in (None, WORKERS):
            parser.error('The dev-only timing pilot uses 16 workers and writes no artifacts')
        print(json.dumps(dev_timing_pilot()))
        return
    smoke = args.smoke or args.stage == 'smoke'
    if smoke and (args.out_dir is None or args.out_dir.resolve().is_relative_to(ROOT)):
        parser.error('Smoke requires an output directory outside the repository')
    output = args.out_dir or HERE
    workers = args.workers if args.workers is not None else (4 if smoke else WORKERS)
    if args.stage in {'algo-freeze', 'freeze', 'blind-seal'}:
        if args.resume:
            parser.error('--resume requires a run stage')
        output.mkdir(parents=True, exist_ok=True)
        path = output / SPEC
        with _panel_lock(output / BLIND):
            if args.stage == 'algo-freeze':
                print(algorithm_freeze(output / ALGO_SPEC))
            else:
                sealed = protocol(workers=workers, algo_path=output / ALGO_SPEC)
                print(build_seal(path, sealed))
    else:
        result = run_panel(output, smoke=smoke, resume=args.resume, workers=workers)
        print(f'{len(result["runs"])} runs in {result["elapsed_s"]:.2f} s')


if __name__ == '__main__':
    main()
