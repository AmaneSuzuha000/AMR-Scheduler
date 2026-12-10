"""Validate strict-A0 acceptance evidence and WP4 custody in temporary directories."""
from itertools import product
import json
from pathlib import Path
import sys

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
    files = ('results/MANIFEST.json', 'amr_sched/unified_runtime/rf_mars_engine.py',
             'experiments/v2120_scientific_breakthroughs/scoring_contract.py')
    for name in files:
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (blind.ROOT / name).read_text(encoding='utf-8')
        target.write_text(text, encoding='utf-8', newline=newline)
    (path / 'pyproject.toml').write_text('[project]\nversion = "2.12.0"\n', encoding='utf-8', newline=newline)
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


def test_v2120_sealed_blind_custody_and_report_reproducibility(monkeypatch):
    from experiments.v2120_scientific_breakthroughs import finalize_v2120 as fin
    from experiments.v2120_scientific_breakthroughs import wp4_blind_protocol as wp4p

    here = a0.HERE
    algo_sealed = blind.read_record(here / blind.ALGO_SPEC, 'algo_freeze_sha256')
    live_manifest = wp4p.algorithm_manifest()
    sealed_files = algo_sealed['algorithm_manifest']['files']
    live_files = live_manifest['files']
    # Require exact LF-canonical records outside the reviewed successor drift.
    non_native_sealed = {k: v for k, v in sealed_files.items() if Path(k).suffix.lower() not in wp4p.NATIVE_SUFFIXES}
    non_native_live = {k: v for k, v in live_files.items() if Path(k).suffix.lower() not in wp4p.NATIVE_SUFFIXES}
    v2150_audited_sources = {
        'amr_sched/algorithms/adaptive_servo_dock.py':
            'a1bf7378e1c09725b757beceaa20e4c48ecdb5063b79eeb9ef13182656a73ed2',
        'amr_sched/algorithms/core_sched_joint.py':
            'b1c8a8d50b5c149813ac4bc306c04d7d893059d4c048342090c1ecd191560902',
        'amr_sched/algorithms/deta.py':
            'af89ccf1d0d4660a2c31e4af836bcf6fdbb8b07949f4b44f2be44f9ad9c5702f',
        'amr_sched/algorithms/headway_cbf.py':
            'f4c84fd7d5545557a2badfcf65ce7381f515d936c4b9c3d328c21811b08e9879',
        'amr_sched/algorithms/online_crc_lns.py':
            '653adb076c585186e397a351e4bc991f4732662fb2bec1d6447921cda536feb4',
        'amr_sched/cvcr/transaction.py':
            '0ce03fe48f6b327840c3550e89c7c15f576146645356a10cdaf1f85a07a1296d',
        'amr_sched/live.py':
            '0f5acf5e906cc6c97c5f6d596d7bcac5c9827e13be4673953e898a002da1c213',
        'amr_sched/planners/rust_sipp_planner.py':
            '8dfdcb58037da4469010059a2cfbaa8479caf59831ee290d7f2e912c049c90e8',
        'amr_sched/planners/rust_spacetime_astar.py':
            '10fb15670bbfb26e5be419bfb1ea8ef8ce28478e06997bfc307e1b2d4011c80e',
        'amr_sched/platform/contracts.py':
            '29a8584f1f4428bbfe78583bb2eef1baa4a87bf03f3bfcc7caed353e11e730a7',
        'amr_sched/platform/registry.py':
            'ad36f55b892af86f457454ed02f7200edfc1ed9141df20d0bf6e4743d02f5d09',
        'amr_sched/rust_reservation.py':
            '0668dc05c8c6e61a179cdab7557043ec880845e960cc3fa071e10dde30eaddf8',
        'amr_sched/unified_runtime/_adaptive_traffic_native.py':
            '8af6e87ecf127e07b4ee749cbd2a5f755393da20240d6ac905cb7b594c7c3651',
        'amr_sched/unified_runtime/custody.py':
            '264fbf2eceb38a35eebcc2739f02856808515a6f920e43605b332ec850e8bb96',
        'amr_sched/unified_runtime/custom_map_registry.py':
            '2efb19db273c62734abc33923ddf80f05727d4ae9e5512879ef981b07b50088c',
        'amr_sched/unified_runtime/cvcr_bridge.py':
            'a3e66be9b8a1dee9d9caeff538f3ce2da3ce6bb51ac4118e7762cc027932c202',
        'amr_sched/unified_runtime/dynamic_recovery.py':
            '88d92d15eadb3c73180e36499bb1a7da381143faf714a24b622448dc4fcc6736',
        'amr_sched/unified_runtime/fixed_layout_capacity.py':
            '66241139c4a0fb7d76262e68abd0f74de7bc5fd8585a351077bbd5cc8c832511',
        'amr_sched/unified_runtime/hil_transport.py':
            '0b1d7c918ebc8ed061f071c5752ace513d7c8a52f242dd335f5b85fea6d6ea7d',
        'amr_sched/unified_runtime/ie_workbench.py':
            'a9da16fdfc77a5a7eb521bc75372dcb2570f61125fb6914758a7adbe5e986e3f',
        'amr_sched/unified_runtime/physical_closed_loop.py':
            'bcddef31dc7513f232cc180b671610ac2ff8ad53cee35e832a3f47e7abd91220',
        'amr_sched/unified_runtime/production_ceiling.py':
            '87bad5d12dea6b8f82ac98e96fdafc48b73b770b6c668191a669603cd3470313',
        'amr_sched/unified_runtime/rf_mars_engine.py':
            'f2eb961b86abe95f87e6b4b3e1f1991f5193beadbc0797760f63634a69e760a9',
        'amr_sched/unified_runtime/session.py':
            'e459b10d6415b7d48d1a9ee45b09546337b339ba28c644cd6a82e774d10e9c7c',
        'crates/Cargo.lock':
            'e1312c8684a5c2aa7f7584fa3f8023f89766ba48032a8d7b8986d0a550542b74',
        'crates/Cargo.toml':
            'c038df080a869901ab1ce69c03a7f9c91c3d19168f49f717549ea50e227b7843',
        'crates/adaptive_traffic_core/Cargo.toml':
            '7a8b941cfe188872ac1fe45a68fbceb23a69f1914cf3f6c5322fc6aaef6a8533',
        'crates/adaptive_traffic_core/src/ffi.rs':
            'c9eeca3ace9101878bd5025cc2179ba437323d43777e8ff3585a0aaedde5b45a',
        'crates/adaptive_traffic_core/src/phys_shield.rs':
            'dccea41e113e0add0b39ef260ecd635baed3ec92c59862975c1491728192a6a3',
        'crates/reservation_core/src/ffi.rs':
            'a7173296ed7160233b86d674435faf0b20aac04379c0c1d82d59b0cfa8b6f4b8',
        'crates/spacetime_planner/src/ffi.rs':
            'f1a8f99e9fc6297b04870025c1a421edb53c65fde2b89e61c580845afbd70935',
        'pyproject.toml':
            '0b51934fce479f3c1baf0e4d1730633f597130acdf6b917a2e4143d0a9982e52',
    }
    drift = {k: non_native_live.get(k) for k in non_native_sealed.keys() | non_native_live.keys()
             if non_native_sealed.get(k) != non_native_live.get(k)}
    assert drift == {path: dict(encoding='lf_canonical_utf8', sha256=sha)
                     for path, sha in v2150_audited_sources.items()}
    native_live = {k: v for k, v in live_files.items() if k not in non_native_live}
    if sys.platform == 'win32' and native_live:
        v2150_native_dlls = {
            'crates/target/release/adaptive_traffic_core.dll':
                dict(encoding='raw_bytes', sha256='93ee2da514c74faa325f012544ccfcc34153c24fa15f21633a061b23b9da554e'),
            'crates/target/release/reservation_core.dll':
                dict(encoding='raw_bytes', sha256='68cee3048bacbb3da7028e3fbef9305e68a99795716777f39adb39520dfa1f7f'),
            'crates/target/release/spacetime_planner.dll':
                dict(encoding='raw_bytes', sha256='51da650602a10842ce4993ba3958f8792ea3496c842af7ab27fef1e35bddaeef'),
        }
        assert native_live == v2150_native_dlls
    assert live_manifest['native_overrides'] == algo_sealed['algorithm_manifest']['native_overrides']

    # The historical finalizer can consume the checked seal after the live version advances.
    with monkeypatch.context() as patch:
        patch.setattr(fin, 'verify_algo_freeze', lambda _: algo_sealed)
        evidence = fin.load_evidence(here)
    assert (here / fin.REPORT).read_bytes() == fin.render(evidence).encode('utf-8')
    protocol = evidence['protocol']
    assert protocol['unseen_maps'] == ['unseen_asymmetric_spine', 'unseen_cross_junction_yard', 'unseen_twin_loop_depot']
    assert protocol['seeds'] == list(blind.BLIND_SEEDS)
    b = evidence['blind']
    assert b['run_count'] == 696 and b['paired_arm_count'] == 948
    assert b['bound_inversions'] == 0 and b['authority_bypasses'] == 0
    assert not any(b['safety_totals'].values())
    assert b['holm_tallies']['primary_tests'] == 9
    verdicts = {k: v['outcome'] for k, v in b['falsification_adjudication']['results'].items()}
    assert set(verdicts) == {blind.F1, blind.F2, blind.F3}
    assert verdicts[blind.F1] == 'SUPPORTED' and verdicts[blind.F2] == 'SUPPORTED'
    assert not (here / blind.CHECKPOINTS).exists()
