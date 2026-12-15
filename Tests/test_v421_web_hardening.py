"""Wave 2 remediation Job B regressions: web backend hardening (v421).

Covers:
- CI-1: deleting ``app.state.custom_map_registry`` (Starlette ``State`` teardown)
  falls back to the module default registry instead of raising ``AttributeError``.
- Path traversal and export whitelist rejection for run endpoints (always 404,
  never 200 or 500), and partial run directories returning 404 rather than 500.
- CORS ordering: preflight ``OPTIONS`` passes the bearer-token gate and an
  unauthorized response from an allowed origin still carries
  ``Access-Control-Allow-Origin``.
- Defensive WebSocket frame projection for list-shaped ``whole_line['jobs']``
  and missing wire controls.
- WebSocket connection cap (1013 refusal) and active-connection accounting.
"""
from __future__ import annotations

import json

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from amr_sched.unified_runtime.models import DataSourceMode
from web import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv('AMR_API_TOKEN', raising=False)
    monkeypatch.delenv('AMR_VIEWER_TOKEN', raising=False)
    monkeypatch.setenv('AMR_RATE_LIMIT_RPS', '1000000')
    monkeypatch.setenv('AMR_RATE_LIMIT_BURST', '1000000')
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path / 'runs')
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    server.RUNS.clear()
    server._rate_state.clear()
    with TestClient(server.app) as value:
        yield value
    server.RUNS.clear()
    server._rate_state.clear()


def test_deleted_custom_map_registry_state_uses_default_registry(client):
    """CI-1: a torn-down app.state entry must not turn catalog reads into 500s."""
    assert server._custom_map_registry() is server.app.state.custom_map_registry
    del server.app.state.custom_map_registry
    try:
        assert not hasattr(server.app.state, 'custom_map_registry')
        assert server._custom_map_registry() is server._DEFAULT_CUSTOM_MAP_REGISTRY
        catalog = client.get('/api/scenarios/catalog')
        assert catalog.status_code == 200
        assert isinstance(catalog.json()['scenarios'], list)
        maps = client.get('/api/maps/custom')
        assert maps.status_code == 200
        assert isinstance(maps.json()['maps'], list)
    finally:
        server.app.state.custom_map_registry = server._DEFAULT_CUSTOM_MAP_REGISTRY


@pytest.mark.parametrize('run_id', [
    '..', '.', '../secret', 'a/b', 'a\\b', 'run..id', '', '.hidden', 'x' * 81,
])
def test_run_dir_rejects_unsafe_run_ids(run_id):
    with pytest.raises(HTTPException) as exc:
        server._run_dir(run_id)
    assert exc.value.status_code == 404


def test_traversal_and_arbitrary_export_return_404(client):
    for path in (
        '/api/runs/..',
        '/api/runs/%2e%2e',
        '/api/runs/a%5Cb',
        '/api/runs/any/export?kind=../../etc/passwd',
        '/api/runs/any/export?kind=arbitrary',
    ):
        response = client.get(path)
        assert response.status_code == 404, path
    with pytest.raises(HTTPException) as exc:
        server.get_run('../outside')
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        server.export_run('any', '../../etc/passwd')
    assert exc.value.status_code == 404


def test_partial_run_directory_is_404_not_500(client):
    partial = server.RUNS_DIR / 'partial-run'
    partial.mkdir(parents=True)
    (partial / 'config.json').write_text('{}', encoding='utf-8')
    assert client.get('/api/runs/partial-run').status_code == 404
    assert client.get('/api/runs/partial-run/replay').status_code == 404
    (partial / 'summary.json').write_text('{}', encoding='utf-8')
    (partial / 'frames.json').write_text('[]', encoding='utf-8')
    assert client.get('/api/runs/partial-run').status_code == 200
    (partial / 'tape.json').write_text('[]', encoding='utf-8')
    assert client.get('/api/runs/partial-run/replay').status_code == 200
    assert client.get('/api/runs/partial-run/export?kind=agvs').status_code == 404
    (partial / 'tasks.csv').write_text('task_id\n', encoding='utf-8')
    ok = client.get('/api/runs/partial-run/export?kind=tasks')
    assert ok.status_code == 200
    assert 'task_id' in ok.text
    assert client.get('/api/runs/partial-run/export?kind=../../etc/passwd').status_code == 404


def test_cors_middleware_wraps_control_security():
    names = [middleware.cls.__name__ for middleware in server.app.user_middleware]
    assert names[0] == 'CORSMiddleware'
    assert 'BaseHTTPMiddleware' in names[1:]


def test_cors_preflight_and_unauthorized_response_carry_cors_headers(client, monkeypatch):
    monkeypatch.setenv('AMR_API_TOKEN', 'operator-secret')
    monkeypatch.delenv('AMR_VIEWER_TOKEN', raising=False)
    server._rate_state.clear()
    origin = server._cors_origins[0] if server._cors_origins else 'http://localhost:5173'

    preflight = client.options('/api/scenarios', headers={
        'Origin': origin,
        'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization',
    })
    assert preflight.status_code == 200
    assert preflight.headers.get('access-control-allow-origin') == origin
    assert 'GET' in preflight.headers.get('access-control-allow-methods', '')

    # A bare OPTIONS (no preflight headers) also clears the bearer-token gate.
    bare = client.options('/api/scenarios')
    assert bare.status_code == 405

    unauthorized = client.get('/api/scenarios', headers={'Origin': origin})
    assert unauthorized.status_code == 401
    assert unauthorized.headers.get('access-control-allow-origin') == origin


def test_ws_frame_payload_tolerates_list_shaped_whole_line_jobs():
    live = DataSourceMode.SIMULATION_LIVE.value
    wire = {
        'data_source': live,
        'sim_time_s': 30.0,
        'frame_seq': 7,
        'state': {'whole_line': {
            'completed': ['w1', 'w2'],
            'jobs': [{'state': 'in_transit'}, {'state': 'complete'}, 'malformed'],
        }},
    }
    payload = server._ws_frame_payload(wire)
    assert payload['state']['whole_line'] == {
        'active': True, 'completed_wagons': 2, 'active_wagons': 1,
    }
    assert isinstance(wire['state']['whole_line']['jobs'], list)

    dict_wire = {
        'data_source': live,
        'sim_time_s': 30.0,
        'state': {'whole_line': {'completed': [],
                                 'jobs': {'a': {'state': 'queued'}, 'b': {'state': 'complete'}}}},
    }
    payload = server._ws_frame_payload(dict_wire)
    assert payload['state']['whole_line']['active_wagons'] == 1

    missing_jobs = {'data_source': live, 'state': {'whole_line': {'completed': []}}}
    payload = server._ws_frame_payload(missing_jobs)
    assert payload['state']['whole_line']['active_wagons'] == 0

    rf_wire = {
        'data_source': live,
        'state': {'rf_mars': {'reservations': {'lane:1': [['agv', 100.0]]}}},
    }
    payload = server._ws_frame_payload(rf_wire)
    assert payload['state']['rf_mars']['reservations'] == {'lane:1': [['agv', 100.0]]}


def test_ws_message_defaults_missing_wire_controls():
    class Handle:
        state = 'running'
        speed = 2.0
        summary = {'makespan_seconds': 1.5}
        ws_messages: dict = {}

    handle = Handle()
    wire = {'data_source': DataSourceMode.SIMULATION_LIVE.value, 'sim_time_s': 5.0,
            'frame_seq': 3, 'state': {}}
    text = server._ws_message(handle, wire, 'frame')
    data = json.loads(text)
    assert data['type'] == 'frame'
    assert data['cursor'] == 3
    assert data['snapshot_reset'] is False
    assert server._ws_message(handle, wire, 'frame') == text


def test_ws_connection_cap_refuses_with_1013(client, monkeypatch):
    baseline = server._active_ws_connections
    monkeypatch.setattr(server, 'MAX_WS_CONNECTIONS', baseline)
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect('/ws'):
            pass
    assert exc.value.code == 1013
    assert server._active_ws_connections == baseline

    monkeypatch.setattr(server, 'MAX_WS_CONNECTIONS', baseline + 1)
    with pytest.raises(WebSocketDisconnect) as bad_req:
        with client.websocket_connect('/ws?session_id=nonexistent-session') as ws:
            ws.receive_text()
    assert bad_req.value.code == 1008
    assert server._active_ws_connections == baseline

    with client.websocket_connect('/ws') as ws:
        ws.send_text('ping')
        assert ws.receive_json() == {'type': 'pong'}
    assert server._active_ws_connections == baseline
