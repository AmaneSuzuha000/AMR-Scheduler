"""Plan v13 (v2.5.0) Model Canonicalization, Multi-Day Joint Feasibility, and Causal Gates."""

from hashlib import sha256
import json
from pathlib import Path
from Tests.sealed_archive import sealed_text, sealed_bytes
import re

from fastapi.testclient import TestClient

from amr_sched.rf_mars.kitting_dag import (
    TURNAROUND_TARGET_S,
    WagonSpec,
    WagonState,
    multiday_steady_state_kpis,
)
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.models import KittingMode
from amr_sched.unified_runtime.order_release import RELEASE_POLICIES, build_release_workload
from amr_sched.unified_runtime.subline_tracker import SublineTracker
from web import server

ROOT = Path(__file__).resolve().parents[1]


def test_p0_abstraction_spec_present_without_host_paths():
    for rel in ('docs/MODEL_ABSTRACTION_SPEC.md',):
        p = ROOT / rel
        assert p.exists(), f'Missing {rel}'
        text = p.read_text(encoding='utf-8')
        assert not re.search(r'[A-Za-z]:[/\\](?:Remote|Users)', text), f'Host path leaked in {rel}'
        assert len(text) > 500


def test_p1_coverage_denominator_zero_required_and_nested_blocks():
    tracker = SublineTracker(kitting_mode=KittingMode.HYBRID_KITTING)
    assert tracker.to_dict()['cross_line_coverage_ratio'] is None
    assert tracker.to_dict()['completed_wagon_coverage_ratio'] is None
    assert tracker.to_dict()['asrs_physical_coverage_ratio'] is None

    wl = build_release_workload(9751, policy='batch_2x', daily_wagons=2, days=1)
    s = UnifiedSession(
        'gate-v250-nested', 'railway03_slp', workload=wl,
        config=RunConfig(seed=9751, fleet_size=32, horizon_s=14400), tick_s=3600,
        conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
        fleet_model='non_nested_5class', algorithm_selections={'L4': 'BMF-FJ'},
        admission_control_mode='escrow_gated', dispatch_chaining=True,
        physical_feedback=True, kitting_mode=KittingMode.HYBRID_KITTING,
        whole_line_timing_mode='realistic_g4', process_topology_mode='nested_blocks',
        wms_inventory_mode='strict_causal', asrs_physical_dispatch=True,
    )
    frame = s.run(14400)
    sk = frame.state['subline_kitting']
    assert sk['completed_wagon_coverage_ratio'] == 1.0
    assert sk['asrs_physical_coverage_ratio'] == 1.0
    stages_seen = {iv[1] for iv in s._engine.process_intervals}
    assert {'bogie_disassemble', 'bogie_core', 'bogie_reassemble'} <= stages_seen
    assert sk['operation_interval_count'] >= 10


def test_p2_strict_causal_wms_holds_replenishes_conservation_and_determinism():
    wl = build_release_workload(9751, policy='batch_5x', daily_wagons=10, days=1)
    low_stock = {'bearing': 2, 'seal': 2, 'brake_shoe': 2, 'consumable_pallet': 1}
    kw = dict(
        conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
        fleet_model='non_nested_5class', algorithm_selections={'L4': 'BMF-FJ'},
        admission_control_mode='escrow_gated', dispatch_chaining=True,
        physical_feedback=True, kitting_mode=KittingMode.HYBRID_KITTING,
        whole_line_timing_mode='realistic_g4', wms_inventory_mode='strict_causal',
        asrs_physical_dispatch=True, initial_inventory=low_stock,
    )
    s1 = UnifiedSession('gate-v250-wms-1', 'railway03_slp', workload=wl, config=RunConfig(seed=9751, fleet_size=40, horizon_s=18000), tick_s=3600, **kw)
    s1.step(3600)
    cp = s1.checkpoint()
    f1 = s1.run(18000)

    s1.restore(cp)
    f2 = s1.run(18000)
    assert f1.state['mes_wms']['summary'] == f2.state['mes_wms']['summary']
    assert f1.state['subline_kitting'] == f2.state['subline_kitting']

    mw = f1.state['mes_wms']['summary']
    assert mw['stockout_hold_count'] > 0
    assert mw['replenishment_completed_count'] > 0
    assert mw['conservation_ok'] is True
    assert f1.state['subline_kitting']['asrs_physical_coverage_ratio'] == 1.0


def test_p3_order_release_multiday_kpis_and_conwip():
    assert set(RELEASE_POLICIES) >= {'batch_10x', 'batch_5x', 'batch_5x_dense', 'batch_2x', 'uniform_1x', 'paced_window_1x', 'edd_spt_sequence'}
    wl3 = build_release_workload(9751, policy='uniform_1x', daily_wagons=50, days=3)
    assert len(wl3.wagons) == 150

    synthetic = []
    for day in range(3):
        for slot in range(50):
            wid = day * 50 + slot
            rel = day * 86_400 + slot * 1728
            # Simulate cold start on D1 and steady 50/day <= 7500s on D2-D3
            tat = 8000 if day == 0 else 7200
            synthetic.append(WagonState(WagonSpec(wid, rel, 600, (1600, 1400, 1000, 700), 700), completed_s=rel + tat))
    mk = multiday_steady_state_kpis(synthetic, day_s=86_400, total_days=3, warmup_days=1, target_s=TURNAROUND_TARGET_S)
    assert mk['steady_state_cohort_le3h_rate'] == 1.0
    assert abs(mk['wip_drift_per_day']) <= 0.1

    wl_con = build_release_workload(9751, policy='batch_10x', daily_wagons=10, days=1)
    s_con = UnifiedSession(
        'gate-v250-conwip', 'railway03_slp', workload=wl_con,
        config=RunConfig(seed=9751, fleet_size=24, horizon_s=14400), tick_s=3600,
        conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
        fleet_model='non_nested_5class', algorithm_selections={'L4': 'BMF-FJ'},
        admission_control_mode='escrow_gated', dispatch_chaining=True,
        release_policy='conwip_gated', wip_cap=3,
    )
    f_con = s_con.run(14400)
    admitted = [ev[3] for ev in s_con._engine.event_log if ev[1] == 'release_admitted']
    assert admitted and max(admitted) <= 3
    assert f_con.state['rf_mars']['safety']['conflicting_occupancy'] == 0


def test_p4_l4_score_dispatch_and_f2_perturbed():
    wl = build_release_workload(9751, policy='uniform_1x', daily_wagons=4, days=1)
    audit_calls = {}
    for l4 in ('Plan_RHO', 'SG-LADP', 'CA-SG-LADP'):
        s = UnifiedSession(
            f'gate-l4-{l4}', 'railway03_slp', workload=wl,
            config=RunConfig(seed=9751, fleet_size=24, horizon_s=14400), tick_s=3600,
            conflict_lock_mode='boundary', bay_capacity_mode='g4_parallel_bays',
            fleet_model='non_nested_5class', algorithm_selections={'L4': l4},
            admission_control_mode='escrow_gated', dispatch_chaining=True,
            physical_feedback=True, f2_disturbance_profile='perturbed',
        )
        fr = s.run(14400)
        rf = fr.state['rf_mars']
        assert rf['safety']['conflicting_occupancy'] == 0
        assert rf['liveness']['unresolved_internal_deadlocks'] == 0
        assert rf['traffic_audit']['headway_cbf_audit']['native_infeasible_blocks'] == 0
        audit_calls[l4] = s._engine._rolling_policy.audit_summary()['calls']
        assert audit_calls[l4] > 0


def test_p5_web_api_plan13_options_and_v250_manifest(tmp_path, monkeypatch):
    assert 'wheelset-1' not in (ROOT / 'web' / 'server.py').read_text(encoding='utf-8')
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    server.RUNS.clear()
    with TestClient(server.app) as client:
        resp = client.post('/api/run', json={
            'layout': 'railway03_slp',
            'n_agvs': 24,
            'n_tasks': 2,
            'max_steps': 7200,
            'kitting_mode': 'HYBRID_KITTING',
            'bay_capacity_mode': 'g4_parallel_bays',
            'fleet_model': 'non_nested_5class',
            'dispatch_chaining': True,
            'admission_control_mode': 'escrow_gated',
            'whole_line_timing_mode': 'realistic_g4',
            'wms_inventory_mode': 'strict_causal',
            'asrs_physical_dispatch': True,
            'process_topology_mode': 'nested_blocks',
            'f2_disturbance_profile': 'perturbed',
            'release_policy': 'conwip_gated',
            'wip_cap': 4,
            'algorithms': {'L4': 'BMF-FJ'},
        })
        assert resp.status_code == 200, resp.text
        sid = resp.json()['session_id']
        prov = server.RUNS[sid].session.latest_frame.source_provenance
        assert prov['wms_inventory_mode'] == 'strict_causal'
        assert prov['process_topology_mode'] == 'nested_blocks'
        assert prov['asrs_physical_dispatch'] is True


def test_v250_sealed_closure_manifest():
    exp_dir = ROOT / 'experiments' / 'v250_joint_closure'
    manifest = sealed_text(exp_dir / 'manifest.sha256').strip().splitlines()
    assert len(manifest) == 4
    for line in manifest:
        digest, fname = line.split()
        raw = sealed_bytes(exp_dir / fname).replace(b'\r\n', b'\n')
        assert sha256(raw).hexdigest() == digest, f'Hash mismatch for {fname}'
    res = json.loads(sealed_text(exp_dir / 'v250_closure_results.json'))
    assert {'study1_summary', 'study2_summary', 'study3_summary', 'study4_summary'} <= set(res.keys())
    assert res['study3_summary']['S3_LowStock']['stockout_hold_count']['mean'] > 0
