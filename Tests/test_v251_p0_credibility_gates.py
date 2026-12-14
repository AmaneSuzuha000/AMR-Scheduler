"""Plan v14 P0 (v2.5.1) Credibility Gates: DETA attribution, BOM ledger, strict ASRS guard, M2 presets."""

from collections.abc import Mapping
from pathlib import Path

from fastapi.testclient import TestClient

from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import MODEL_PRESETS, UnifiedSession
from amr_sched.unified_runtime.order_release import build_release_workload
from amr_sched.unified_runtime.subline_tracker import SublineTracker
from amr_sched.unified_runtime.models import KittingMode
from web import server

ROOT = Path(__file__).resolve().parents[1]


def test_p0_1_deta_bg_asrs_decoupled_and_per_job_attribution():
    wl = build_release_workload(9751, policy='paced_window_1x', daily_wagons=20, days=1)
    s = UnifiedSession.from_preset(
        'gate-v251-deta', 'railway03_slp', preset='M2-Std',
        workload=wl, config=RunConfig(seed=9751, fleet_size=100, horizon_s=86400),
        tick_s=86400, frame_retention=1,
    )
    frame = s.run(86400)
    rf = frame.state['rf_mars']
    deta = rf['traffic_audit']['deta_audit']
    assert deta['unique_breach_job_count'] == 0
    assert deta['bound_violated_among_assumed'] == 0
    assert deta['max_production_wait_s'] < 360.0
    assert deta['premise_satisfied_jobs'] > 0
    assert isinstance(deta['wait_attribution_counts'], Mapping)
    assert frame.state['subline_kitting']['asrs_physical_coverage_ratio'] == 1.0
    assert rf['safety']['conflicting_occupancy'] == 0
    assert rf['liveness']['unresolved_internal_deadlocks'] == 0


def test_p0_2_expected_bom_transfer_ledger_and_omission_detection():
    for preset in ('M2-Std', 'M2-Ext'):
        wl = build_release_workload(9751, policy='batch_5x', daily_wagons=5, days=1)
        s = UnifiedSession.from_preset(
            f'gate-bom-{preset}', 'railway03_slp', preset=preset,
            workload=wl, config=RunConfig(seed=9751, fleet_size=60, horizon_s=28800),
            tick_s=28800, frame_retention=1,
        )
        frame = s.run(28800)
        sk = frame.state['subline_kitting']
        assert sk['expected_bom_cross_line_transfers'] == 40
        assert sk['unreleased_expected_cross_line_transfers'] == 0
        assert sk['completed_wagon_bom_coverage_ratio'] == 1.0
        assert sk['expected_bom_asrs_transfers'] >= 2
        assert sk['unreleased_expected_asrs_transfers'] == 0

    # Deliberately omit releasing one BOM leg: independent BOM ledger must flag the omission!
    tracker = SublineTracker(kitting_mode=KittingMode.HYBRID_KITTING)
    tracker.register_expected_wagon_bom('W99', 'nested_blocks', 0.0)
    tracker.record_wagon_disassembly('W99', 0.0)
    for sub in ('bogie', 'wheelset', 'coupler', 'brake_valve'):
        for phase in ('outbound', 'return'):
            if sub == 'brake_valve' and phase == 'return':
                continue
            tid = f'cross:W99:{sub}:{phase}'
            tracker.register_required_transfer(
                tid, sub, phase, f'{sub}-W99', 10.0, wagon_id='W99',
                expected_key=f'bom:W99:{sub}:{phase}',
            )
            tracker.record_verified_delivery(
                tid, sub, phase, f'{sub}-W99', f'rcp:{tid}', 'rf-agv-0', 50.0,
                expected_key=f'bom:W99:{sub}:{phase}',
            )
    tracker.record_wagon_assembly('W99', 100.0)
    d = tracker.to_dict()
    assert d['expected_bom_cross_line_transfers'] == 8
    assert d['unreleased_expected_cross_line_transfers'] == 1
    assert d['completed_wagon_coverage_ratio'] == 1.0  # only sees 7/7 released legs
    assert d['completed_wagon_bom_coverage_ratio'] == 7.0 / 8.0  # independent BOM detects 7/8!


def test_p0_3_strict_asrs_no_virtual_replenishment_fallback(monkeypatch):
    wl = build_release_workload(9751, policy='batch_5x', daily_wagons=5, days=1)
    low_inv = {'bearing': 1, 'seal': 1, 'brake_shoe': 1, 'consumable_pallet': 1}
    s = UnifiedSession.from_preset(
        'gate-strict-no-fallback', 'railway03_slp', preset='M2-Std',
        workload=wl, config=RunConfig(seed=9751, fleet_size=40, horizon_s=7200),
        tick_s=3600, initial_inventory=low_inv,
    )
    monkeypatch.setattr(s._engine, 'dispatch_asrs_job', lambda *args, **kwargs: None)
    frame = s.run(7200)
    mw = frame.state['mes_wms']
    summary = mw['summary']
    assert summary['stockout_hold_count'] > 0
    assert summary['active_stockout_holds'] > 0
    assert summary['replenishment_completed_count'] == 0
    assert summary['strict_replenishment_dispatch_failures'] >= 1
    assert summary['conservation_ok'] is True
    assert not any(tx['tx_type'] == 'REPLENISH' for tx in mw['transactions'])


def test_p0_4_model_presets_python_and_web_api(tmp_path, monkeypatch):
    assert set(MODEL_PRESETS.keys()) == {'M2-Lite', 'M2-Std', 'M2-Ext'}
    assert 'wheelset-1' not in (ROOT / 'web' / 'server.py').read_text(encoding='utf-8')

    s_ext = UnifiedSession.from_preset(
        'gate-preset-ext', 'railway03_slp', preset='M2-Ext',
        config=RunConfig(seed=9751, fleet_size=24, horizon_s=1800), tick_s=1800,
    )
    p_ext = s_ext.latest_frame.source_provenance
    assert p_ext['model_preset'] == 'M2-Ext'
    assert p_ext['process_topology_mode'] == 'nested_blocks'
    assert p_ext['wms_inventory_mode'] == 'strict_causal'
    assert p_ext['asrs_physical_dispatch'] is True

    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    server.RUNS.clear()
    with TestClient(server.app) as client:
        cfg = client.get('/api/config').json()
        assert [p['id'] for p in cfg['model_presets']] == ['M2-Std', 'M2-Ext']

        resp = client.post('/api/run', json={
            'layout': 'railway03_slp',
            'n_agvs': 24,
            'n_tasks': 2,
            'max_steps': 3600,
            'model_preset': 'M2-Std',
        })
        assert resp.status_code == 200, resp.text
        sid = resp.json()['session_id']
        prov = server.RUNS[sid].session.latest_frame.source_provenance
        assert prov['model_preset'] == 'M2-Std'
        assert prov['whole_line_timing_mode'] == 'realistic_g4'
        assert prov['wms_inventory_mode'] == 'strict_causal'
        assert prov['asrs_physical_dispatch'] is True
        assert prov['process_topology_mode'] == 'flat_4branch'
