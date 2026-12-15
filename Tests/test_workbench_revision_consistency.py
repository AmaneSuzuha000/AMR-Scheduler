"""Revision-level consistency contracts across projections and web workbench APIs."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import (
    RevisionMismatch,
    UnifiedSession,
    project_capex_baseline,
    project_gantt,
    project_kitting,
    project_shift_takt,
)
from amr_sched.unified_runtime.models import plain
from web import server


def check(condition: bool, message: str) -> None:
    """Assertion helper that stays active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def test_all_projections_agree_at_pinned_revision():
    session = UnifiedSession.from_preset(
        'wb-cons', 'railway03_slp', preset='M2-Ext',
        config=RunConfig(fleet_size=24, horizon_s=1800), tick_s=600,
        frame_retention=2, enable_r3_runtime=True,
    )
    session.step_to(1200)
    frame = session.latest_frame
    revision = frame.state_revision
    projections = (
        project_gantt(frame, revision),
        project_kitting(frame, revision),
        project_shift_takt(frame, revision),
        project_capex_baseline(frame, revision),
    )
    for projection in projections:
        check(projection.state_revision == revision, f'{projection.kind} revision mismatch')
        check(projection.frame_seq == frame.frame_seq, f'{projection.kind} frame_seq mismatch')
        check(projection.sim_time_s == frame.sim_time_s, f'{projection.kind} sim_time_s mismatch')
    gantt, kitting, shift, capex = projections
    rf = frame.state['rf_mars']
    check(gantt.data['interval_s'] == (0, frame.sim_time_s), 'gantt interval differs from frame time')
    check(plain(kitting.data['custody']) == plain(frame.custody), 'kitting custody differs from frame')
    check(plain(kitting.data['receipts']) == [plain(r) for r in frame.receipts],
          'kitting receipts differ from frame')
    check(kitting.data['wagons'] == rf['wagons'], 'kitting wagons differ from committed RF-MARS state')
    check(shift.data['kpis'] == rf['shift'], 'shift KPIs differ from committed RF-MARS state')
    check(capex.data['stations'] == rf['stations'], 'capex stations differ from committed RF-MARS state')
    for project in (project_gantt, project_kitting, project_shift_takt, project_capex_baseline):
        with pytest.raises(RevisionMismatch):
            project(frame, revision - 1)


def test_web_api_workbench_endpoints_share_committed_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(server, 'RUNS', {})
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry',
                        server.CustomMapRegistry(tmp_path / 'maps'))
    with TestClient(server.app) as client:
        response = client.post('/api/run', json={
            'layout': 'railway03_slp', 'n_tasks': 1, 'max_steps': 4800,
        })
        check(response.status_code == 200, f'run creation failed: {response.text}')
        run = response.json()
        session_id = run['session_id']
        try:
            handle = server.RUNS[session_id]
            server._advance_unified(handle, 120)
            first = server._publish(handle)
            server._advance_unified(handle, 600)
            frame = server._publish(handle)
            revision = frame['state_revision']
            sim_time = frame['sim_time_s']
            pin = {'session_id': session_id, 'state_revision': revision}
            stale = {'session_id': session_id, 'state_revision': first['state_revision']}

            for path in ('/api/status', '/api/gantt', '/api/bottleneck', '/api/custody'):
                stale_resp = client.get(path, params=stale)
                check(stale_resp.status_code == 409, f'{path} did not reject stale revision: {stale_resp.status_code}')

            status_body = client.get('/api/status', params=pin).json()
            gantt_body = client.get('/api/gantt', params=pin).json()
            custody_body = client.get('/api/custody', params=pin).json()
            bottleneck_body = client.get('/api/bottleneck', params=pin).json()
            inventory_resp = client.get('/api/wms/inventory', params={'session_id': session_id})
            workorders_resp = client.get('/api/mes/workorders', params={'session_id': session_id})
            check(inventory_resp.status_code == 200 and workorders_resp.status_code == 200,
                  'MES/WMS endpoints did not return 200')
            inventory_body = inventory_resp.json()
            workorders_body = workorders_resp.json()

            for name, body in (
                ('status', status_body), ('gantt', gantt_body),
                ('custody', custody_body), ('bottleneck', bottleneck_body),
            ):
                check(body['session_id'] == session_id, f'{name} session_id mismatch')
                check(body['state_revision'] == revision, f'{name} state_revision mismatch')
                check(body['sim_time_s'] == sim_time, f'{name} sim_time_s mismatch')

            check(custody_body['data']['wagons'] == frame['state']['rf_mars']['wagons'],
                  'custody endpoint wagon list diverges from committed frame')
            core_fields = ('workpiece_id', 'kitting_mode', 'current_holder',
                           'holder_history', 'expected_serial', 'assigned_unit')
            api_custody = [{k: row[k] for k in core_fields} for row in custody_body['data']['custody']]
            frame_custody = [{k: row[k] for k in core_fields} for row in frame['custody']]
            check(api_custody == frame_custody,
                  'custody endpoint custody map diverges from committed frame')
            check(bottleneck_body['data']['stations'] == frame['state']['rf_mars']['stations'],
                  'bottleneck endpoint stations diverge from committed frame')
            check(gantt_body['data']['interval_s'] == [0, sim_time],
                  'gantt endpoint interval diverges from committed frame time')
            check(inventory_body['inventory'] == frame['state']['mes_wms']['inventory'],
                  'WMS inventory endpoint diverges from committed frame MES/WMS snapshot')
            check(workorders_body['workorders'] == frame['state']['mes_wms']['workorders'],
                  'MES workorders endpoint diverges from committed frame MES/WMS snapshot')
        finally:
            client.post('/api/stop', params={'session_id': session_id})
