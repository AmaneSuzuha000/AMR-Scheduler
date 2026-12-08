"""Freeze WP4 algorithms, seal post-freeze map assignments, and run the paired blind panel."""
from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import re

from amr_sched.unified_runtime.custom_map_registry import inspect_custom_map
from amr_sched.unified_runtime.fixed_layout_capacity import ODDemand
from amr_sched.unified_runtime.map_maturity import BLIND_SAFETY_KEYS, dock_ids
from amr_sched.unified_runtime.scenario_loader import list_scenarios
from amr_sched.unified_runtime.topology_policy_selector import (
    A0, A1, B0, B4_FAIR, CHOKE_EXCLUSIONS, FALSIFICATION_TABLE,
    adjudicate_falsification_table, select_fixed_layout_policy,
)
from amr_sched.unified_runtime.traffic_org_a1 import OVERLAY, organize_traffic_v2
from experiments.v2110_fixed_layout_cross_topo.run_p2_p3_fleet_sizing_and_ablation import (
    disturbance_recipe, digest, dump, fleet_cap, scenario, verify_shock_exposure,
)
from .run_wp3_topology_selector_dev import (
    ALWAYS, B4_V211, FAIR, FLEETS, MAPS, SELECTOR, UNGATED, UNGATED_V2,
    _run as run_panel_case, declared_demand,
)
from .run_wp4_strict_a0_acceptance import HARDWARE, HERE, bound_inverted
from .wp4_blind_protocol import (
    BLIND_SEEDS, BLIND_SHOCKS, ROOT, SHOCK_SEEDS, _file_record, algorithm_manifest, blind_protocol_registration,
)
from .wp4_statistics import holm, paired_signed_rank
from . import scoring_contract as scoring

ALGO_SPEC = 'p_v2120_algo_freeze.spec'
PROTOCOL_SPEC = 'p_v2120_frozen_protocol.spec'
BLIND_FILE = 'p_v2120_scientific_blind.json'
SMOKE_FILE = 'p_v2120_scientific_blind_smoke.json'
CHECKPOINTS = '.wp4_blind_checkpoints'
H = scoring.PRIMARY_HORIZON_S
SHOCK_H = scoring.COMPATIBILITY_HORIZON_S
F1, F2, F3 = (rule.rule_id for rule in FALSIFICATION_TABLE)
METRICS = ('l2_kit_jph', 'raw_deliveries', 'reservation_wait_s', 'starvation_ratio')
MATCHED_A0 = 'matched_dispatch_A0'
MATCHED_B0 = 'matched_authority_B0'


def read_record(path, seal_key):
    record = json.loads(path.read_bytes())
    sealed = record.get(seal_key)
    if sealed != digest({key: value for key, value in record.items() if key != seal_key}):
        raise ValueError(f'{path.name}: {seal_key} mismatch')
    return record


def _seal(path, payload, key):
    record = json.loads(json.dumps({**payload, key: digest(payload)}, allow_nan=False))
    if path.exists():
        if read_record(path, key) != record:
            raise ValueError(f'{path.name} already contains a different seal')
    else:
        # Exclusive creation keeps a concurrent command from replacing a seal.
        with path.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
    return record


def _unseen_files(out_dir):
    directory = out_dir / 'unseen_maps'
    return sorted(p for p in directory.rglob('*') if p.is_file() or p.is_symlink())


def _live_manifest(root):
    root = Path(root)
    project = (root / 'pyproject.toml').read_text(encoding='utf-8')
    if re.search(r'^version\s*=\s*"2\.12\.0"\s*$', project, re.MULTILINE) is None:
        raise ValueError('WP4 freeze requires project version 2.12.0')
    return dict(schema='amr.v2120.wp4.algo_freeze.v1', project_version='2.12.0',
                unseen_map_files=0, text_hash_policy='lf_canonical_utf8', binary_hash_policy='raw_bytes',
                algorithm_manifest=algorithm_manifest(root), **HARDWARE)


def algo_freeze(out_dir, *, root=ROOT):
    if _unseen_files(out_dir):
        raise ValueError('Algorithm freeze requires zero files in unseen_maps')
    if (out_dir / PROTOCOL_SPEC).exists() or (out_dir / BLIND_FILE).exists():
        raise ValueError('Algorithm freeze precedes the blind seal and all blind outcomes')
    return _seal(out_dir / ALGO_SPEC, _live_manifest(root), 'algo_freeze_sha256')


def verify_algo_freeze(out_dir, *, root=ROOT):
    record = read_record(out_dir / ALGO_SPEC, 'algo_freeze_sha256')
    expected = _live_manifest(root)
    if record['algo_freeze_sha256'] != digest(expected):
        raise ValueError('Live algorithm manifest differs from p_v2120_algo_freeze.spec')
    if record != json.loads(json.dumps({**expected, 'algo_freeze_sha256': digest(expected)})):
        raise ValueError('Algorithm freeze record differs from the live manifest')
    return record


def _compile_unseen(path):
    payload = json.loads(path.read_bytes())
    inspection = inspect_custom_map(payload)
    if not inspection.accepted or inspection.maturity != 'MV3' or inspection.spec.scenario_id != path.stem:
        raise ValueError(f'{path.name}: expected an accepted MV3 map with matching scenario ID')
    spec = inspection.spec
    authored_docks = set(dock_ids(spec))
    od_pairs = payload.get('od_pairs', payload.get('required_od_pairs'))
    if not isinstance(od_pairs, list) or not od_pairs:
        raise ValueError(f'{path.name}: expected authored od_pairs')
    demands = []
    for pair in od_pairs:
        a, b, weight = (pair['source'], pair['target'], pair.get('weight', 1)) if isinstance(pair, dict) else (*pair, 1)
        if a == b or {a, b} - authored_docks or type(weight) is not int or weight <= 0:
            raise ValueError(f'{path.name}: each OD needs distinct authored docks and a positive integer weight')
        demands.append(ODDemand(a, b, weight, component='brake_valve'))
    if len({(d.source, d.target) for d in demands}) != len(demands):
        raise ValueError(f'{path.name}: repeated OD pairs')
    return spec, tuple(demands)


def _unseen(out_dir):
    paths = _unseen_files(out_dir)
    if len(paths) < 3:
        raise ValueError('Blind seal requires at least three accepted post-freeze unseen MV3 maps')
    excluded = set(list_scenarios()) | set(MAPS) | {'unseen_u_depot', 'unseen_comb_yard'}
    unseen = {}
    for path in paths:
        if path.parent != out_dir / 'unseen_maps' or path.suffix != '.json' or path.is_symlink() or path.stem in excluded:
            raise ValueError(f'{path.name}: expected a fresh, top-level, regular unseen-map JSON file')
        spec, demands = _compile_unseen(path)
        n = min(fleet_cap(spec), 20)
        if not n:
            raise ValueError(f'{path.name}: zero legal resident fleet')
        unseen[spec.scenario_id] = (spec, demands, n, _file_record(path))
    return unseen


def _map_description(spec, demands, n, file_record):
    recommendation = select_fixed_layout_policy(spec, od_demands=demands, fleet_size=n)
    if len(demands) > 1 and n and F3 not in recommendation.falsification_rule_ids:
        raise ValueError(f'{spec.scenario_id}: multi-OD fleet map missing F3 registration')
    return dict(fleet=n, authored_fleet_cap=fleet_cap(spec), source=file_record,
                asset_sha256=spec.asset_sha256, od_demands=[asdict(d) for d in demands],
                recommendation=asdict(recommendation), physical_feedback=spec.scenario_id == 'railway03_slp')


def _policy(authority, dispatch, mode=None, disabled=(), *, gates=True):
    return dict(authority=authority, dispatch_arm=dispatch, a1_mode=mode,
                expected_disabled=list(disabled), enforce_a1_v2_gates=gates)


def _arms(spec, demands, info):
    rec = info['recommendation']
    arms = {ALWAYS: _policy(A0, B0)}
    if not info['fleet']:
        return {**arms, SELECTOR: arms[ALWAYS]}
    authority, dispatch, mode = (rec[k] for k in ('authority_level', 'arm_id', 'a1_mode'))
    disabled = rec['features']['a1_v2_disabled_arcs']
    ungated = organize_traffic_v2(spec, od_demands=demands, fleet_size=info['fleet'], enforce_choke_and_stretch_gates=False)
    ungated_disabled = ungated.spec.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ())
    arms.update({UNGATED: _policy(A1, dispatch, 'v1'),
                 UNGATED_V2: _policy(A1, dispatch, 'v2', ungated_disabled, gates=False),
                 FAIR: _policy(A0, B4_FAIR), SELECTOR: _policy(authority, dispatch, mode, disabled)})
    rules = rec['falsification_rule_ids']
    if F1 in rules:
        arms[MATCHED_A0] = arms[FAIR if dispatch == B4_FAIR else ALWAYS]
    if F3 in rules or spec.scenario_id in ('Workshop-E', 'Workshop-B', 'railway03_slp') or info['source']:
        arms[B4_V211] = _policy(authority, B4_V211, mode, disabled)
    if F3 in rules:
        arms[MATCHED_B0] = _policy(authority, B0, mode, disabled)
    return arms


def _register_panel(info, sid, horizon, shock, seeds, policies):
    panels, assignments = [], {}
    for seed in seeds:
        aliases = {}
        for label, policy in policies.items():
            case = dict(scenario_id=sid, fleet=info['fleet'], seed=seed, horizon_s=horizon, shock=shock,
                        cell='saturated' if info['fleet'] else 'navigation', physical_feedback=info['physical_feedback'],
                        **{k: policy[k] for k in ('authority', 'a1_mode', 'dispatch_arm', 'enforce_a1_v2_gates')})
            # Gate variants with the same certified overlay execute the same
            # traffic policy. Both gate specifications remain in the panel.
            execution = {k: v for k, v in case.items() if k != 'enforce_a1_v2_gates'}
            run_id = digest(dict(case=execution, expected_disabled=policy['expected_disabled']))
            aliases[label] = run_id
            item = dict(id=run_id, case={**case, 'arm': case['dispatch_arm']}, expected_disabled=policy['expected_disabled'],
                        disturbance_sha256=digest([asdict(e) for e in disturbance_recipe(case)]))
            if run_id not in assignments or item['case']['enforce_a1_v2_gates']:
                assignments[run_id] = item
        panels.append(dict(scenario_id=sid, horizon_s=horizon, shock=shock, seed=seed, assignments=aliases))
    return panels, assignments


def _contrast_definitions(sid, horizon, shock, labels, rules):
    ordinary = [(arm, ALWAYS, None) for arm in labels if arm not in (ALWAYS, MATCHED_A0, MATCHED_B0)]
    falsification = []
    if F1 in rules:
        falsification.append((SELECTOR, MATCHED_A0, F1))
    if F2 in rules:
        falsification.extend((arm, SELECTOR, F2) for arm in (UNGATED, UNGATED_V2))
    if F3 in rules:
        falsification.extend((SELECTOR, ref, F3) for ref in (MATCHED_B0, B4_V211))
    for arm, ref, rule in (*ordinary, *falsification):
        yield dict(scenario_id=sid, horizon_s=horizon, shock=shock, arm=arm, reference=ref, falsification_rule=rule)


def _build_protocol(out_dir, frozen):
    unseen = _unseen(out_dir)
    sources = {}
    for sid in MAPS:
        spec, n = scenario(sid), FLEETS[sid]
        sources[sid] = (spec, declared_demand(spec, n), n, None)
    sources.update(unseen)
    maps = {sid: _map_description(*args) for sid, args in sources.items()}
    if not any(F1 in maps[sid]['recommendation']['falsification_rule_ids'] for sid in unseen):
        raise ValueError('Unseen maps must include an A1_v2-admitted F1 map')
    if not any(F2 in maps[sid]['recommendation']['falsification_rule_ids'] and
               maps[sid]['recommendation']['features']['choke_class'] in CHOKE_EXCLUSIONS and
               not maps[sid]['recommendation']['features']['a1_v2_admitted'] for sid in unseen):
        raise ValueError('Unseen maps must include a junction-lock or tree-group F2 map rejecting A1_v2')
    shock_maps = {'Workshop-E', 'railway03_slp', min(unseen)}
    panels, assignments, contrasts = [], {}, []
    stratum_policies = []
    for sid, info in maps.items():
        spec, demands, *_ = sources[sid]
        arms = _arms(spec, demands, info)
        strata = [(H, 'steady', BLIND_SEEDS, arms)]
        if sid in shock_maps:
            strata.extend((SHOCK_H, shock, SHOCK_SEEDS, {a: arms[a] for a in (ALWAYS, SELECTOR)}) for shock in BLIND_SHOCKS)
        for horizon, shock, seeds, policies in strata:
            block, unique = _register_panel(info, sid, horizon, shock, seeds, policies)
            panels.extend(block)
            assignments.update(unique)
            stratum_policies.append(dict(scenario_id=sid, horizon_s=horizon, shock=shock, policies=policies))
            if not info['fleet']:
                continue
            rules = info['recommendation']['falsification_rule_ids'] if shock == 'steady' else ()
            for base, metric in product(_contrast_definitions(sid, horizon, shock, policies, rules), METRICS):
                primary = (shock == 'steady' and base['arm'] == SELECTOR and base['reference'] == ALWAYS and
                           base['falsification_rule'] is None and metric == 'l2_kit_jph')
                contrasts.append(dict(**base, metric=metric, seeds=seeds, primary=primary))
    comparisons = [dict(id=digest(row), **row) for row in contrasts]
    return dict(schema='amr.v2120.wp4.frozen_protocol.v1', algo_freeze_sha256=frozen['algo_freeze_sha256'],
                **HARDWARE, workers=8, seeds=BLIND_SEEDS, shock_seeds=SHOCK_SEEDS, unseen_maps=sorted(unseen),
                map_registry=maps, stratum_policies=stratum_policies, paired_panels=panels,
                assignments=list(assignments.values()), contrasts=comparisons,
                primary_holm_contrast_ids=[row['id'] for row in comparisons if row['primary']],
                global_holm_contrast_ids=[row['id'] for row in comparisons], statistics=blind_protocol_registration())


def blind_seal(out_dir, *, root=ROOT):
    frozen = verify_algo_freeze(out_dir, root=root)
    return _seal(out_dir / PROTOCOL_SPEC, _build_protocol(out_dir, frozen), 'frozen_protocol_sha256')


def verify_protocol(out_dir, algo):
    sealed = read_record(out_dir / PROTOCOL_SPEC, 'frozen_protocol_sha256')
    if sealed['algo_freeze_sha256'] != algo['algo_freeze_sha256']:
        raise ValueError('Blind protocol refers to another algorithm seal')
    if sealed['frozen_protocol_sha256'] != digest(_build_protocol(out_dir, algo)):
        raise ValueError('Live unseen assets or assignments differ from the blind seal')
    return sealed


def _demand(row):
    return ODDemand(**{**row, **{k: tuple(row[k]) for k in ('source', 'target') if isinstance(row[k], list)}})


@lru_cache(maxsize=32)
def _worker_map(out_dir, sid, asset_digest):
    del asset_digest  # The cache is keyed by the sealed content digest.
    return _compile_unseen(out_dir / 'unseen_maps' / f'{sid}.json')[0]


def _execute(item, info, out_dir, protocol_hash):
    case = item['case']
    sid = case['scenario_id']
    if info['source']:
        path = out_dir / 'unseen_maps' / f'{sid}.json'
        if _file_record(path) != info['source']:
            raise ValueError(f'Unseen asset changed after sealing: {sid}')
        spec = _worker_map(out_dir, sid, info['source']['sha256'])
    else:
        spec = scenario(sid)
    evidence = run_panel_case(case, tuple(_demand(d) for d in info['od_demands']), item['expected_disabled'], spec=spec)
    verify_shock_exposure(evidence, case)
    row = dict(id=item['id'], frozen_protocol_sha256=protocol_hash, **evidence)
    row['row_sha256'] = digest(row)
    return row


def _validate_row(row, item, protocol_hash):
    if (row['id'] != item['id'] or row['case'] != item['case'] or
            row['frozen_protocol_sha256'] != protocol_hash or row['disturbance_sha256'] != item['disturbance_sha256'] or
            row['row_sha256'] != digest({k: v for k, v in row.items() if k != 'row_sha256'})):
        raise ValueError(f'WP4 blind row custody mismatch for {item["id"]}')
    if (set(row['safety']) != set(BLIND_SAFETY_KEYS) or any(type(v) is not int or v != 0 for v in row['safety'].values()) or
            row['authority_bypasses'] != 0 or bound_inverted(row['bounds'])):
        raise ValueError(f'WP4 blind safety or bound failure for {item["id"]}')
    case = item['case']
    if case['fleet']:
        if (row['saturation']['horizon_s'] != case['horizon_s'] or row['bounds'] is None or row['event_time_balance_ok'] is not True or
                row['parking_audit']['overflow_vehicles'] or row['parking_audit']['overflow_berths'] or
                (case['a1_mode'] == 'v2' and list(row['disabled_arcs']) != item['expected_disabled'])):
            raise ValueError(f'WP4 blind runtime evidence mismatch for {item["id"]}')
    elif row['saturation'] is not None or row['bounds'] is not None or row['navigation']['verified_steps'] <= 0:
        raise ValueError('Invalid navigation-only evidence')
    if case['physical_feedback'] and (row['cbf_evaluations'] <= 0 or not row['shield_sha256']):
        raise ValueError('Native planar CBF was not evaluated')
    verify_shock_exposure(row, case)


def _metrics(row):
    score = row['saturation']
    return dict(l2_kit_jph=score['l2_kit_jph'], raw_deliveries=score['total_unique_deliveries'],
                reservation_wait_s=row['reservation_wait_s'], starvation_ratio=score['starvation_ratio'],
                starved_od_ids=tuple(str(od) for od, delivered in score['delivered_by_od'].items() if not delivered))


def _analysis(frozen, rows):
    profiles = defaultdict(dict)
    for panel in frozen['paired_panels']:
        key = tuple(panel[k] for k in ('scenario_id', 'horizon_s', 'shock', 'seed'))
        live = {arm: rows[rid] for arm, rid in panel['assignments'].items()}
        for field in ('demand_sha256', 'disturbance_sha256'):
            if len({row[field] for row in live.values()}) != 1:
                raise ValueError(f'Unpaired {field} for {key}')
        profiles[key] = live
    tests, falsification = [], []
    for contrast in frozen['contrasts']:
        sid, horizon, shock, arm, ref, metric, rule = (contrast[k] for k in
            ('scenario_id', 'horizon_s', 'shock', 'arm', 'reference', 'metric', 'falsification_rule'))
        pairs = []
        for seed in contrast['seeds']:
            live = profiles[sid, horizon, shock, seed]
            pairs.append(dict(seed=seed, arm=_metrics(live[arm]), reference=_metrics(live[ref])))
        tests.append(dict(**contrast, **paired_signed_rank((p['seed'], p['arm'][metric], p['reference'][metric]) for p in pairs)))
        if rule and metric == METRICS[0]:
            actual_arm, actual_ref = (B4_FAIR, B0 if ref == MATCHED_B0 else ref) if rule == F3 else (arm, ref)
            falsification.append(dict(scenario_id=sid, horizon_s=horizon, arm=actual_arm, reference_arm=actual_ref, pairs=pairs))
    primary = [row for row in tests if row['primary']]
    holm(tests, 'global_holm_p')
    holm(primary, 'primary_holm_p')
    summaries = {sid: dict(falsification_rule_ids=info['recommendation']['falsification_rule_ids'],
                           a1_v2_admitted=info['recommendation']['features']['a1_v2_admitted'])
                 for sid, info in frozen['map_registry'].items()}
    adjudication = adjudicate_falsification_table(falsification, summaries,
                                                  paired_p_value=lambda pairs: paired_signed_rank(pairs)['exact_p'])
    return dict(contrasts=tests, holm_tallies=dict(global_tests=len(tests), primary_tests=len(primary),
                    global_significant=sum(t['global_holm_p'] <= .05 for t in tests),
                    primary_significant=sum(t['primary_holm_p'] <= .05 for t in primary)),
                falsification_adjudication=dict(map_summaries=summaries, paired_contrasts=falsification, results=adjudication))


def _artifact(frozen, rows, *, smoke=False):
    ordered = [rows[item['id']] for item in frozen['assignments']]
    return dict(schema='amr.v2120.wp4.scientific_blind.v1', smoke=smoke, **HARDWARE,
                algo_freeze_sha256=frozen.get('algo_freeze_sha256'), frozen_protocol_sha256=frozen['frozen_protocol_sha256'],
                seeds=frozen['seeds'], shock_seeds=frozen['shock_seeds'], runs=ordered, run_count=len(ordered),
                paired_arm_count=sum(len(p['assignments']) for p in frozen['paired_panels']),
                native_cbf_runs=sum(r['cbf_evaluations'] > 0 for r in ordered), cbf_evaluations=sum(r['cbf_evaluations'] for r in ordered),
                safety_totals={key: sum(row['safety'][key] for row in ordered) for key in BLIND_SAFETY_KEYS},
                bound_inversions=sum(bound_inverted(row['bounds']) for row in ordered),
                authority_bypasses=sum(row['authority_bypasses'] for row in ordered), **_analysis(frozen, rows))


def validate_blind(artifact, frozen):
    if artifact['smoke'] or artifact['content_sha256'] != digest({k: v for k, v in artifact.items() if k != 'content_sha256'}):
        raise ValueError('Scientific blind artifact is a smoke result or has an invalid digest')
    rows = {row['id']: row for row in artifact['runs']}
    if len(rows) != len(artifact['runs']) or set(rows) != {item['id'] for item in frozen['assignments']}:
        raise ValueError('Scientific blind artifact has missing or duplicate assignments')
    for item in frozen['assignments']:
        _validate_row(rows[item['id']], item, frozen['frozen_protocol_sha256'])
    if digest(_artifact(frozen, rows)) != artifact['content_sha256']:
        raise ValueError('Scientific blind artifact does not reproduce from its sealed assignments and rows')


def _run_panel(out_dir, frozen, *, smoke=False):
    output = out_dir / (SMOKE_FILE if smoke else BLIND_FILE)
    checkpoint = out_dir / (CHECKPOINTS + '_smoke' if smoke else CHECKPOINTS)
    phash = frozen['frozen_protocol_sha256']
    items = {item['id']: item for item in frozen['assignments']}
    if output.exists() and not smoke:
        artifact = read_record(output, 'content_sha256')
        validate_blind(artifact, frozen)
        _clear_checkpoint(checkpoint, items)
        return artifact
    rows = {}
    checkpoint.mkdir(exist_ok=True)
    for path in sorted(checkpoint.glob('*.json')):
        if path.stem not in items:
            raise ValueError(f'Unexpected checkpoint assignment {path.name}')
        row = read_record(path, 'row_sha256')
        _validate_row(row, items[path.stem], phash)
        rows[path.stem] = row
    with ProcessPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_execute, item, frozen['map_registry'][item['case']['scenario_id']], out_dir, phash): item
                   for rid, item in items.items() if rid not in rows}
        for future in as_completed(futures):
            item = futures[future]
            try:
                row = future.result()
                _validate_row(row, item, phash)
            except Exception as exc:
                raise RuntimeError(f'Blind assignment failed: {item["case"]}') from exc
            dump(checkpoint / f'{item["id"]}.json', row)
            rows[item['id']] = row
            if len(rows) % 10 == 0 or len(rows) == len(items):
                print(f'WP4 blind {len(rows)}/{len(items)} executions', flush=True)
    artifact = _artifact(frozen, rows, smoke=smoke)
    artifact['content_sha256'] = digest(artifact)
    dump(output, artifact)
    _clear_checkpoint(checkpoint, items)
    return artifact


def _clear_checkpoint(directory, items):
    if directory.exists():
        for rid in items:
            for suffix in ('.json', '.json.tmp'):
                (directory / f'{rid}{suffix}').unlink(missing_ok=True)
        directory.rmdir()


def _smoke_protocol():
    sid, n, horizon, seeds = 'Workshop-E', 5, 120, BLIND_SEEDS[:1]
    spec = scenario(sid)
    info = _map_description(spec, declared_demand(spec, n), n, None)
    policies = {ALWAYS: _policy(A0, B0), SELECTOR: _policy(A0, B4_FAIR), FAIR: _policy(A0, B4_FAIR)}
    panels, assignments = _register_panel(info, sid, horizon, 'steady', seeds, policies)
    contrast = dict(scenario_id=sid, horizon_s=horizon, shock='steady', arm=SELECTOR, reference=ALWAYS,
                    metric='l2_kit_jph', primary=True, falsification_rule=None, seeds=seeds)
    protocol = dict(seeds=seeds, shock_seeds=(), map_registry={sid: info}, paired_panels=panels,
                    assignments=list(assignments.values()), contrasts=[dict(id=digest(contrast), **contrast)])
    return {**protocol, 'frozen_protocol_sha256': digest(protocol)}


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for name in ('algo-freeze', 'blind-seal', 'run-blind', 'smoke'):
        action.add_argument(f'--{name}', action='store_true')
    parser.add_argument('--workers', type=int, choices=(8,), default=8)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    out_dir = (args.out_dir or HERE).resolve()
    if args.smoke and (args.out_dir is None or out_dir == HERE):
        parser.error('--smoke requires a separate --out-dir')
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.algo_freeze:
        result = algo_freeze(out_dir)
        print(f'{ALGO_SPEC} {result["algo_freeze_sha256"]}')
    elif args.blind_seal:
        result = blind_seal(out_dir)
        print(f'{PROTOCOL_SPEC} {result["frozen_protocol_sha256"]} ({len(result["assignments"])} executions)')
    elif args.smoke:
        result = _run_panel(out_dir, _smoke_protocol(), smoke=True)
        print(f'{SMOKE_FILE} {result["content_sha256"]}')
    else:
        frozen = verify_protocol(out_dir, verify_algo_freeze(out_dir))
        result = _run_panel(out_dir, frozen)
        print(f'{BLIND_FILE} {result["content_sha256"]}')


if __name__ == '__main__':
    main()
