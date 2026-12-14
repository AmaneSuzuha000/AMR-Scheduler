# -*- coding: utf-8 -*-
"""v4.1.0 W8 verification: v400 projection endpoint, WS coalescing, non-blocking driver, and static bundle."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web import server as srv

ROOT = Path(__file__).resolve().parent.parent


def _client():
    srv.AUTO_DRIVE = False
    return TestClient(srv.app)


def test_v400_projection_endpoint_and_m2_ext_v4_launch():
    client = _client()
    resp = client.post(
        '/api/sessions',
        json={
            'layout': 'railway03_slp',
            'model_preset': 'M2-Ext-V4',
            'enable_v400': True,
            'n_agvs': 12,
            'n_tasks': 6,
            'max_steps': 1800,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    run_id = body['run_id']
    assert body['frame']['actuation_enabled'] is False

    # Pause and step simulation forward so L1-L4 v400 counters populate
    pause_resp = client.post('/api/pause', params={'run_id': run_id})
    assert pause_resp.status_code == 200
    step_resp = client.post('/api/step', params={'session_id': run_id})
    assert step_resp.status_code == 200

    v400_resp = client.get(f'/api/runs/{run_id}/v400')
    assert v400_resp.status_code == 200, v400_resp.text
    data = v400_resp.json()
    assert data['enabled'] is True
    assert data['v400']['enabled'] is True
    assert data['v400']['flags']['shadow_prices'] is True
    assert data['v400']['flags']['coop_lns2_pbs'] is True
    assert data['v400']['flags']['active_wink_tpg'] is True

    # Stale state_revision must fail closed with 409
    stale = client.get(f'/api/runs/{run_id}/v400', params={'state_revision': 999999})
    assert stale.status_code == 409

    # Unknown run returns 404
    missing = client.get('/api/runs/does-not-exist/v400')
    assert missing.status_code == 404

    # WS wire frame stays strictly within 55,000 B budget and strips HTTP-only v400 blobs
    h = srv.RUNS[run_id]
    raw_msg = srv._ws_message(h, h.now_frame())
    assert len(raw_msg.encode('utf-8')) < 55_000
    parsed = json.loads(raw_msg)
    assert 'v400' not in parsed
    assert 'v400_projection' not in parsed


def test_legacy_run_rejects_v400_projection_with_409():
    client = _client()
    resp = client.post(
        '/api/run',
        json={
            'layout': 'ring',
            'n_agvs': 2,
            'n_tasks': 4,
            'max_steps': 500,
        },
    )
    assert resp.status_code == 200
    run_id = resp.json()['run_id']
    v400_resp = client.get(f'/api/runs/{run_id}/v400')
    assert v400_resp.status_code == 409


def test_ws_live_coalescing_and_threadpool_driver_guards():
    class _AliveTask:
        def done(self):
            return False

    class _DummyLive:
        state = 'running'
        task = _AliveTask()
        recording = ()

    class _DummyReplay:
        state = 'running'
        task = _AliveTask()
        recording = (object(),)

    assert srv._ws_coalesce_live(_DummyLive(), [{'frame_seq': 1}, {'frame_seq': 2}, {'frame_seq': 3}]) is True
    assert srv._ws_coalesce_live(_DummyLive(), [{'frame_seq': 1}]) is False
    assert srv._ws_coalesce_live(
        _DummyReplay(),
        [{'frame_seq': 1, 'data_source': 'OFFLINE_REPLAY'}, {'frame_seq': 2, 'data_source': 'OFFLINE_REPLAY'}],
    ) is False

    source = (ROOT / 'web' / 'server.py').read_text(encoding='utf-8')
    start = source.index('async def _driver(')
    end = source.index('def _advance_block(')
    driver_src = source[start:end]
    assert 'run_in_threadpool' in driver_src
    assert '_advance_block(h, budget)' in driver_src


def test_frontend_static_bundle_and_anti_ghosting_defaults_present():
    index_html = ROOT / 'web' / 'static' / 'index.html'
    assert index_html.exists()
    fleet_src = (ROOT / 'web' / 'frontend' / 'src' / 'components' / 'FleetCanvas.tsx').read_text(encoding='utf-8')
    assert 'useState(false)' in fleet_src and 'showTrails' in fleet_src
    assert 'toggle-trails' in fleet_src
    assert 'let nextPaintAt' not in fleet_src
    assert 'nextPaintAt =' not in fleet_src
