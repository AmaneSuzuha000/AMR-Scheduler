"""Live replay payload, route rendering, and recording export regressions."""
import json
from pathlib import Path

from Tests.test_unified_web_api import client, advance, launch  # noqa: F401
from web import server

ROOT = Path(__file__).resolve().parents[1]


def _build_payload(client):
    response = client.post('/api/run', json=dict(layout='workshop', n_tasks=12, n_agvs=3, speed=0, max_steps=3600, seed=0))
    assert response.status_code == 200, response.text
    handle = server.RUNS[response.json()['run_id']]
    frames = []
    for _ in range(180):
        server._advance_block(handle, 1)
        frames.append(server._frame(handle))
    return handle, frames


def test_payload_has_path_field(client):
    handle, frames = _build_payload(client)
    agvs = [agv for frame in frames for agv in frame['agvs']]
    assert all(isinstance(agv['path'], list) for agv in agvs)
    assert any(agv['path'] for agv in agvs)
    nodes = set(handle.sim.network.nodes)
    assert all(node in nodes for agv in agvs for node in agv['path'])


def test_payload_meta_complete(client):
    handle, frames = _build_payload(client)
    assert handle.cfg['seed'] == 0
    assert handle.cfg['n_tasks'] == 12 and handle.cfg['n_agvs'] == 3
    assert handle.cfg['planner'] and handle.cfg['policy']
    assert all(set(('n_tasks', 'n_agvs', 'summary', 'counts', 'step')) <= frame.keys() for frame in frames)


def test_template_renders_path():
    canvas = (ROOT / 'web/frontend/src/components/FleetCanvas.tsx').read_text(encoding='utf-8')
    assert 'v.routeAhead.forEach' in canvas
    assert 'ctx.moveTo' in canvas and 'ctx.lineTo' in canvas
    assert 'showRoutes' in canvas


def test_template_supports_a_to_b(client):
    scenario = server._scenario('railway03_slp')
    nodes = [n['id'] for n in scenario.nodes]
    payload = dict(start_node=nodes[0], goal_node=nodes[-1])
    response = client.post('/api/maps/railway03_slp/route_ab', json=payload)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report['actuation_enabled'] is False
    assert report.get('results') or report.get('routes')


def test_data_injection_leaves_no_placeholder(client):
    run = launch(client)
    frame = advance(run, 120)
    handle = server.RUNS[run['session_id']]
    server._persist(handle)
    raw = client.get(f"/api/runs/{run['session_id']}/replay")
    assert raw.status_code == 200
    assert '__DATA__' not in raw.text
    tape = raw.json()
    assert tape
    replay = launch(client, mode='OFFLINE_REPLAY', replay_run_id=run['session_id'])
    assert replay['frame']['actuation_enabled'] is False
    assert replay['frame']['source_provenance']['recorded_session_id'] == run['session_id']
    replayed = advance(replay, 1)
    assert replayed['sim_time_s'] == frame['sim_time_s']
    assert replayed['carriers'] == json.loads(json.dumps(frame['carriers']))
