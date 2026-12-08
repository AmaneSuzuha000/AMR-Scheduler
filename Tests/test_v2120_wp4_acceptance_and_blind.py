"""Validate strict-A0 acceptance evidence and WP4 custody in temporary directories."""
from itertools import product
import json
from pathlib import Path

import pytest

from amr_sched.unified_runtime.map_maturity import BLIND_SAFETY_KEYS, certify_map_maturity
from experiments.v2120_scientific_breakthroughs import railway_mv5_gap as gap
from experiments.v2120_scientific_breakthroughs import run_wp4_scientific_blind_v2120 as blind
from experiments.v2120_scientific_breakthroughs import run_wp4_strict_a0_acceptance as a0
from experiments.v2120_scientific_breakthroughs.wp4_statistics import paired_signed_rank
from Tests.test_v2120_wp3_topology_selector import _motif


def _artifact(name):
    a = blind.read_record(a0.HERE / name, 'content_sha256')
    assert set(a['safety_totals']) == set(BLIND_SAFETY_KEYS)
    assert all(v == 0 for v in a['safety_totals'].values())
    assert a['bound_inversions'] == 0
    assert all(a[key] == value for key, value in a0.HARDWARE.items())
    return a


def test_production_artifact():
    a = _artifact(a0.PRODUCTION_FILE)
    rows = a['runs']
    assert len(rows) == 290
    assert a['content_sha256'] == a0.digest(a0.production_artifact(rows))
    confirmation = [r for r in rows if (c := r['case'])['regime'] == 'R1' and c['fleet'] == 19 and c['arm'] == a0.STRONG]
    assert tuple(r['case']['seed'] for r in confirmation) == a0.PRODUCTION_SEEDS
    assert all(r['eligible_wagons'] == 50 and r['repair_class_counts'] == {'STANDARD': 50} for r in confirmation)
    assert all(r['case']['authority'] == a0.A0 and r['case']['preset'] == 'M2-Ext' and r['case']['physical_feedback']
               and r['cbf_evaluations'] > 0 and r['strict_conservation_ok'] and not any(r['safety'].values()) for r in rows)
    assert len(a['paired_contrasts']) == 84
    assert {(r['regime'], r['fleet'], arm) for r in a['system_comparison'] for arm in r['arms']} == {
        (*stratum, arm) for stratum, arm in product(a0.STRATA, a0.GROUPS)}
    assert all(r['repair_class_probabilities'] == [.30, .45, .25] and r['eligible_wagons'] == 50
               for r in rows if r['case']['regime'] == 'R1_Mix')
    assert all(sum(p['occupied_slots'] for p in r['parking_berth_occupancy'].values()) == r['case']['fleet'] for r in rows)


def test_concurrency_artifact():
    a = _artifact(a0.CONCURRENCY_FILE)
    rows, probe = a['native_runs'], a['software_scale_probe']
    assert len(rows) == 30
    assert a['content_sha256'] == a0.digest(a0.concurrency_artifact(rows, probe))
    assert {(c['scenario_id'], c['seed'], c['arm']) for r in rows if (c := r['case'])} == set(product(
        a0.NATIVE_CAPS, a0.NATIVE_SEEDS, (a0.B0, a0.B4_FAIR)))
    for r in rows:
        assert r['case']['fleet'] == 100 and r['case']['horizon_s'] == 3600
        assert r['authored_fleet_cap'] == a0.NATIVE_CAPS[r['case']['scenario_id']]
        assert r['overflow_berths'] == 0 and r['reservation_backend'] == 'native'
        assert r['software_scale_100_ok'] and r['legal_map_capacity_ok'] and r['sustained_legal_operation_ok']
        assert r['total_unique_deliveries'] > 0 and r['mean_traveling_agvs'] > 0
        assert not any(r['safety'].values()) and not a0.bound_inverted(r['bounds'])
    assert probe['case']['fleet'] == 200 and probe['case']['horizon_s'] == 1800
    assert probe['scope'] == a0.SYNTHETIC and probe['authored_fleet_cap'] == 220 and probe['software_scale_200_ok']
    assert 0 < probe['planner_p50_ms'] <= probe['planner_p95_ms'] and probe['deliveries_per_wall_second'] > 0


def test_railway_gap_document_reproduces_live_certification():
    assert gap.DOC.read_bytes() == gap.render().encode('utf-8')
    assert [(certify_map_maturity(gap.scenario(sid)).level.name, gap.fleet_cap(gap.scenario(sid))) for sid in gap.MAPS] == [
        ('MV3', 2), ('MV2', 0), ('MV5', 24)]


def _checkout(path, newline):
    files = ('pyproject.toml', 'results/MANIFEST.json', 'amr_sched/unified_runtime/rf_mars_engine.py',
             'experiments/v2120_scientific_breakthroughs/scoring_contract.py')
    for name in files:
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (blind.ROOT / name).read_text(encoding='utf-8')
        target.write_text(text, encoding='utf-8', newline=newline)
    native = path / 'crates/target/release/fixture.dll'
    native.parent.mkdir(parents=True)
    native.write_bytes(b'native\r\n')
    return path


def test_freeze_empty_boundary_and_live_manifest_custody(tmp_path):
    lf, crlf = _checkout(tmp_path / 'lf', '\n'), _checkout(tmp_path / 'crlf', '\r\n')
    out = tmp_path / 'out'
    directory = out / 'unseen_maps'
    directory.mkdir(parents=True)
    marker = directory / 'unexpected.txt'
    marker.write_text('post-freeze only', encoding='utf-8')
    with pytest.raises(ValueError, match='zero files'):
        blind.algo_freeze(out, root=lf)
    assert not (out / blind.ALGO_SPEC).exists()
    marker.unlink()
    sealed = blind.algo_freeze(out, root=lf)
    assert sealed['unseen_map_files'] == 0 and sealed['project_version'] == '2.12.0'
    assert blind.verify_algo_freeze(out, root=crlf) == sealed
    with pytest.raises(ValueError, match='three accepted'):
        blind.blind_seal(out, root=lf)
    path = lf / 'experiments/v2120_scientific_breakthroughs/scoring_contract.py'
    with path.open('a', encoding='utf-8') as stream:
        stream.write('# edited after freeze\n')
    with pytest.raises(ValueError, match='Live algorithm manifest differs'):
        blind.blind_seal(out, root=lf)
    assert not (out / blind.PROTOCOL_SPEC).exists()


def _fixture_map(sid, shape):
    if shape == 'loop':
        spec = _motif()
        nodes = [dict(n) for n in spec.nodes]
        edges = [dict(e, two_way=False) for e in spec.edges]
        parking, locks, od = {'p': 2}, [dict(id='p_lock', node_id='p')], [['a', 'b'], ['b', 'a']]
    else:
        points = {'z': (25, 25), 'a': (15, 25), 'b': (35, 25), 'c': (25, 15), 'd': (25, 35), 'p': (15, 15)}
        if shape == 'long':
            points['b'] = (45, 25)
        nodes = [dict(id=n, x=x, y=y, kind='dock' if n in 'abcd' else 'parking' if n == 'p' else 'junction')
                 for n, (x, y) in points.items()]
        edges = [dict(id=a + b, source=a, target=b, physical_path_id=a + b, width_m=3, speed_mps=1,
                      traffic_rule='EXCLUSIVE', two_way=True) for a, b in ('az', 'bz', 'cz', 'dz', 'pa')]
        parking, locks, od = {'p': 4}, [dict(id='junction', node_id='z')], [['a', 'b'], ['b', 'c'], ['c', 'd'], ['d', 'a']]
    return dict(scenario_id=sid, nodes=nodes, edges=edges, parking_nodes=parking, conflict_locks=locks,
                od_pairs=od, vehicle_profiles=[dict(id='standard', radius_m=.4, speed_mps=1.)])


def test_valid_post_freeze_seal_and_deduplication(tmp_path):
    checkout = _checkout(tmp_path / 'checkout', '\n')
    blind.algo_freeze(tmp_path, root=checkout)
    assets = tmp_path / 'unseen_maps'
    assets.mkdir()
    for sid, shape in (('fixture-loop', 'loop'), ('fixture-star', 'star'), ('fixture-long', 'long')):
        (assets / f'{sid}.json').write_text(json.dumps(_fixture_map(sid, shape)), encoding='utf-8')
    protocol = blind.blind_seal(tmp_path, root=checkout)
    assert protocol['seeds'] == list(blind.BLIND_SEEDS)
    assert 500 <= len(protocol['assignments']) <= 710
    assert len({r['id'] for r in protocol['assignments']}) == len(protocol['assignments'])
    assert sum(len(p['assignments']) for p in protocol['paired_panels']) > len(protocol['assignments'])
    assert len(protocol['primary_holm_contrast_ids']) == 9
    assert protocol['map_registry']['fixture-loop']['recommendation']['features']['a1_v2_admitted']
    assert blind.F2 in protocol['map_registry']['fixture-star']['recommendation']['falsification_rule_ids']
    assert {r['falsification_rule'] for r in protocol['contrasts']} >= {blind.F1, blind.F2, blind.F3}
    assert blind.read_record(tmp_path / blind.PROTOCOL_SPEC, 'frozen_protocol_sha256') == protocol


def test_smoke_checkpoints_and_paired_inference(tmp_path):
    blind.main(['--smoke', '--out-dir', str(tmp_path), '--workers', '8'])
    a = blind.read_record(tmp_path / blind.SMOKE_FILE, 'content_sha256')
    assert a['smoke'] and a['seeds'] == [12401] and a['run_count'] == 2 and a['paired_arm_count'] == 3
    assert a['bound_inversions'] == 0 and not any(a['safety_totals'].values())
    assert not (tmp_path / (blind.CHECKPOINTS + '_smoke')).exists()
    assert not (tmp_path / blind.ALGO_SPEC).exists() and not (tmp_path / blind.PROTOCOL_SPEC).exists()
    assert paired_signed_rank([(1, 1, 0), (2, 1, 0), (3, 0, 0)])['exact_p'] == .5


def test_v2120_sealed_blind_custody_and_report_reproducibility():
    from experiments.v2120_scientific_breakthroughs import finalize_v2120 as fin
    from experiments.v2120_scientific_breakthroughs import wp4_blind_protocol as wp4p

    here = a0.HERE
    algo_sealed = blind.read_record(here / blind.ALGO_SPEC, 'algo_freeze_sha256')
    live_manifest = wp4p.algorithm_manifest()
    sealed_files = algo_sealed['algorithm_manifest']['files']
    live_files = live_manifest['files']
    # Every tracked source/manifest file must match the Stage-1 freeze byte-for-byte (LF-canonical).
    non_native_sealed = {k: v for k, v in sealed_files.items() if Path(k).suffix.lower() not in wp4p.NATIVE_SUFFIXES}
    non_native_live = {k: v for k, v in live_files.items() if Path(k).suffix.lower() not in wp4p.NATIVE_SUFFIXES}
    assert non_native_sealed == non_native_live
    # When local release native libraries are present, verify full Stage-1 + Stage-2 custody.
    native_present = all((wp4p.ROOT / k).is_file() for k in sealed_files if Path(k).suffix.lower() in wp4p.NATIVE_SUFFIXES)
    if native_present:
        assert blind.verify_algo_freeze(here) == algo_sealed
        protocol = blind.verify_protocol(here, algo_sealed)
        evidence = fin.load_evidence(here)
        assert (here / fin.REPORT).read_text(encoding='utf-8') == fin.render(evidence)
    else:
        protocol = blind.verify_protocol(here, algo_sealed)
    assert protocol['unseen_maps'] == ['unseen_asymmetric_spine', 'unseen_cross_junction_yard', 'unseen_twin_loop_depot']
    assert protocol['seeds'] == list(blind.BLIND_SEEDS)
    b = blind.read_record(here / blind.BLIND_FILE, 'content_sha256')
    blind.validate_blind(b, protocol)
    assert b['run_count'] == 696 and b['paired_arm_count'] == 948
    assert b['bound_inversions'] == 0 and b['authority_bypasses'] == 0
    assert not any(b['safety_totals'].values())
    assert b['holm_tallies']['primary_tests'] == 9
    verdicts = {k: v['outcome'] for k, v in b['falsification_adjudication']['results'].items()}
    assert set(verdicts) == {blind.F1, blind.F2, blind.F3}
    assert verdicts[blind.F1] == 'SUPPORTED' and verdicts[blind.F2] == 'SUPPORTED'
    assert not (here / blind.CHECKPOINTS).exists()
