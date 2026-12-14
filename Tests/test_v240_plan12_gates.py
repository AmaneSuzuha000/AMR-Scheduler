"""Plan v12 (v2.4.0) Charter Alignment, Subline ASRS, and MES/WMS Regression Gates."""

from hashlib import sha256
import json
from pathlib import Path
from Tests.sealed_archive import sealed_text, sealed_bytes
import re

from fastapi.testclient import TestClient

from amr_sched.algorithms.bmf_fj import NON_NESTED_CLASSES, is_capability_matrix_nested
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.algorithm_registry import default_algorithm_registry
from amr_sched.unified_runtime.models import KittingMode
from web import server

ROOT = Path(__file__).resolve().parents[1]


def test_p0_erratum_and_b7_assets_preserved():
    matrix = sealed_text(ROOT / 'experiments/v221_demonstrator_audit/REQUIREMENTS_ACCEPTANCE_MATRIX.md')
    assert '40/50' in matrix and '10_800' in matrix


def test_p1b_decomposition_and_bmf_fj_non_nested():
    registry = default_algorithm_registry()
    l4_ids = {p['provider_id'] for p in registry.describe() if p['layer'] == 'L4'}
    assert 'BMF-FJ' in l4_ids
    assert is_capability_matrix_nested(NON_NESTED_CLASSES) is False

    wl = make_workload(9751, waves=10, wagons_per_wave=5, wave_period_s=7200)
    assert len(wl.wagons) == 50

    s_bound = UnifiedSession(
        'gate-p1b-bound', 'railway03_slp',
        workload=make_workload(9751, waves=1, wagons_per_wave=2, wave_period_s=7200),
        config=RunConfig(seed=9751, fleet_size=24, horizon_s=12000),
        tick_s=3000, conflict_lock_mode='boundary', dispatch_chaining=True,
        bay_capacity_mode='g4_parallel_bays', fleet_model='non_nested_5class',
        algorithm_selections={'L4': 'BMF-FJ'}, admission_control_mode='escrow_gated',
    )
    frame = s_bound.run(12000)
    rf = frame.state['rf_mars']
    assert rf['safety']['conflicting_occupancy'] == 0
    assert rf['liveness']['unresolved_internal_deadlocks'] == 0
    assert rf['traffic_audit']['ca_sg_ladp_audit']['non_nested_verified'] is True


def test_p3_four_sublines_asrs_hybrid_kitting_and_realistic_g4():
    wl = make_workload(9751, waves=1, wagons_per_wave=4, wave_period_s=3600)
    runs = {}
    for km in (KittingMode.SERIAL_MATCHED, KittingMode.HYBRID_KITTING, KittingMode.INTERCHANGEABLE_POOL):
        s = UnifiedSession(
            f'gate-p3-{km.value}', 'railway03_slp',
            workload=wl,
            config=RunConfig(seed=9751, fleet_size=32, horizon_s=14400),
            tick_s=3600, conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
            fleet_model='non_nested_5class', algorithm_selections={'L4': 'BMF-FJ'},
            whole_line_timing_mode='realistic_g4', kitting_mode=km,
        )
        runs[km] = s.run(14400)

    hy = runs[KittingMode.HYBRID_KITTING].state['subline_kitting']
    assert tuple(hy['covered_sublines']) == ('bogie', 'wheelset', 'coupler', 'brake_valve')
    assert hy['cross_line_manual_transfers'] == 0
    assert hy['cross_line_agv_ratio'] == 1.0
    assert hy['asrs_transactions'] > 0
    assert hy['consumable_transfers'] > 0
    assert hy['empty_fixture_returns'] > 0
    assert hy['max_rework_visits_observed'] <= 1
    assert tuple(hy['serial_matched_sublines']) == ('bogie', 'wheelset')
    assert tuple(hy['pooled_sublines']) == ('coupler', 'brake_valve')
    assert hy['pool_substitutions'] > 0

    custody_ids = {c['workpiece_id'] for c in runs[KittingMode.HYBRID_KITTING].custody}
    assert {'BG-W0', 'WS-W0', 'CP-W0', 'BV-W0'} <= custody_ids

    serial_holds = runs[KittingMode.SERIAL_MATCHED].state['subline_kitting']['serial_hold_events']
    pool_holds = runs[KittingMode.INTERCHANGEABLE_POOL].state['subline_kitting']['serial_hold_events']
    assert serial_holds >= hy['serial_hold_events'] >= pool_holds == 0


def test_p5_mes_wms_rest_crud_and_audit_bundle_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    server.RUNS.clear()
    with TestClient(server.app) as client:
        cfg = client.get('/api/config').json()
        assert 'HYBRID_KITTING' in cfg['kitting_modes']
        assert any(p['provider_id'] == 'BMF-FJ' and p['layer'] == 'L4' for p in cfg['providers'])

        r_run = client.post('/api/run', json={
            'layout': 'railway03_slp',
            'n_agvs': 24,
            'n_tasks': 3,
            'max_steps': 7200,
            'kitting_mode': 'HYBRID_KITTING',
            'bay_capacity_mode': 'g4_parallel_bays',
            'fleet_model': 'non_nested_5class',
            'dispatch_chaining': True,
            'admission_control_mode': 'escrow_gated',
            'whole_line_timing_mode': 'realistic_g4',
            'algorithms': {'L4': 'BMF-FJ'},
        })
        assert r_run.status_code == 200, r_run.text
        sid = r_run.json()['session_id']
        handle = server.RUNS[sid]
        server._advance_unified(handle, 1800)
        server._publish(handle)

        wos = client.get('/api/mes/workorders', params={'session_id': sid})
        assert wos.status_code == 200
        assert len(wos.json()['workorders']) >= 1

        exp = client.post('/api/mes/workorders', params={'session_id': sid}, json={
            'workorder_id': 'WO-0000', 'priority': 'expedited', 'expedite': True, 'notes': 'KPI5 quick shift',
        })
        assert exp.status_code == 200 and exp.json()['workorder']['expedited'] is True

        inv = client.get('/api/wms/inventory', params={'session_id': sid})
        assert inv.status_code == 200 and inv.json()['sku_count'] >= 22

        rep = client.post('/api/wms/transactions', params={'session_id': sid}, json={
            'tx_type': 'REPLENISH', 'sku': 'bearing', 'qty': 10, 'note': 'unit test replenish',
        })
        assert rep.status_code == 200 and rep.json()['transaction']['tx_type'] == 'REPLENISH'

        bad = client.post('/api/wms/transactions', params={'session_id': sid}, json={
            'tx_type': 'PICK', 'sku': 'nonexistent_sku_xyz', 'qty': 1,
        })
        assert bad.status_code == 400

        bundle = client.get(f'/api/runs/{sid}/audit_bundle')
        assert bundle.status_code == 200
        doc = bundle.json()
        assert 'subline_kitting' in doc and 'mes_wms' in doc
        claimed = doc.pop('bundle_sha256')
        computed = sha256(json.dumps(doc, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()
        assert claimed == computed


def test_kpi5_formal_sop_doc_complete():
    sop_path = ROOT / 'docs' / 'RAILWAY_SMART_OVERHAUL_AGV_SOP.md'
    assert sop_path.exists()
    text = sop_path.read_text(encoding='utf-8')
    for token in ('bogie', 'wheelset', 'coupler', 'brake_valve', 'asrs_warehouse', 'HYBRID_KITTING', 'BMF-FJ', '10,800', '50', 'PHYSICAL_F3_DEFERRED'):
        assert token in text
    assert not re.search(r'[A-Za-z]:[/\\](?:Remote|Users)', text)
