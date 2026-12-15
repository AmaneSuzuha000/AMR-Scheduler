"""E5 acceptance for the unified HTTP and WebSocket boundaries."""

import asyncio
import socket
import threading
from contextlib import contextmanager
from hashlib import sha256
import json
from time import perf_counter

import pytest
import uvicorn
from fastapi.testclient import TestClient

from amr_sched.unified_runtime.models import DataSourceMode, ReceiptStage
from amr_sched.unified_runtime.spatiotemporal_planner import T0, T5, T6
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES
from web import server
from web.live_source import LivePose


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Use an in-process ASGI client and isolated run storage."""
    monkeypatch.setattr(server, 'RUNS', {})
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry', server.CustomMapRegistry(tmp_path / 'maps'))
    with TestClient(server.app) as api:
        yield api


def launch(client, **options):
    """Launch a run with a bounded deterministic workload."""
    response = client.post('/api/run', json={'layout': 'MAP01_v2', 'n_tasks': 1, 'max_steps': 4800, **options})
    assert response.status_code == 200, response.text
    return response.json()


def advance(run, seconds):
    """Drive the same commit hook as Uvicorn at a known logical boundary."""
    handle = server.RUNS[run['session_id']]
    server._advance_unified(handle, seconds)
    return server._publish(handle)


@pytest.mark.parametrize('fleet', [100, 128, 200])
def test_fleet_limit(client, fleet):
    """Fleet size reaches the guarded engine and its published carrier array."""
    run = launch(client, n_agvs=fleet, planner='DETA')
    frame = advance(run, 720)
    assert frame['n_agvs'] == len(frame['state']['rf_mars']['carriers']) == fleet
    assert {'conflicting_occupancy': 0, 'headway_violations': 0} == frame['kpis']['safety']
    status = client.get('/api/status', params={'session_id': run['session_id']}).json()
    assert status['algorithms'] == frame['algorithms']
    assert next(p for p in status['algorithms'] if p['layer'] == 'L3')['provider_id'] == 'DETA'


@pytest.mark.parametrize('body', [{'agvs': 100}, {'agvs': 100, 'n_agvs': 4}, {'n_agvs': 0}, {'n_agvs': 201}])
def test_strict_run_validation(client, body):
    """Rejected request bodies create no run or persistence artifact."""
    assert client.post('/api/run', json=body).status_code == 422
    assert not server.RUNS and not list(server.RUNS_DIR.iterdir())


@pytest.mark.parametrize('options', [
    {'planner': 'unknown'}, {'algorithms': {'L8': 'DETA'}},
    {'planner': 'DETA', 'algorithms': {'L3': 'unknown'}},
    {'algorithms': {'L2': 'AdaptiveServo_Dock'}},
    {'algorithms': {'L3': {'provider_id': 'DETA', 'version': 'unknown'}}},
])
def test_unknown_and_conflicting_providers(client, options):
    """Domain-invalid selections return a diagnostic 400 and create no run."""
    response = client.post('/api/run', json=options)
    assert response.status_code == 400, response.text
    assert response.json()['detail'] and not server.RUNS


def test_scenarios_and_config(client):
    """Discover layouts, their physical graph, and the registry's provider capabilities."""
    scenarios = {s['scenario_id']: s for s in client.get('/api/scenarios').json()['scenarios']}
    for name in ('wheelset_workshop_v2', 'MAP-02 v2', 'MAP01_v2', 'Workshop-F', 'railway01', 'railway02', 'railway03_slp'):
        graph = client.get('/api/map', params={'layout': name}).json()
        run = launch(client, layout=name)
        assert run['map'] == graph and graph['nodes'] and graph['edges']
        assert scenarios[name]['node_count'] == len(graph['nodes'])
        assert run['frame']['source_provenance']['traffic_scenario_id'] == name
        assert run['frame']['n_agvs'] == 4
        nodes = {node['id'] for node in graph['nodes']}
        stations = {s['id'] for s in run['frame']['stations']}
        assert stations <= nodes
    assert scenarios['MAP-02 v2']['bounds_m'] == [258, 72]
    config = client.get('/api/config').json()
    assert config['defaults']['n_agvs'] == 4 and config['limits']['n_agvs'] == {'minimum': 1, 'maximum': 200}
    assert config['shift_presets'] == [8, 16, 20, 24]
    assert {p['layer'] for p in config['providers']} == {'L2', 'L3', 'L4', 'L5'}
    run = launch(client, shift_hours=8, reservation_backend='python_fallback', algorithms={
        'L2': 'Headway-CBF', 'L2.docking': 'AdaptiveServo_Dock', 'L3': 'DETA', 'L4': 'Plan_RHO',
        'L5': 'Bottleneck-CAPEX',
    })
    pin = {'session_id': run['session_id'], 'state_revision': 0}
    selected = client.get('/api/config', params=pin).json()
    assert selected['shift_hours'] == 8 and selected['algorithms'] == run['frame']['algorithms']
    assert all(p['backend'] == 'python_fallback' and p['fallback_reason'] for p in selected['algorithms'])
    assert client.get('/api/scenarios', params=pin).json()['state_revision'] == 0


def test_projections_and_resume(client):
    """Pin every read and confirm receipt lineage, transport bars, and idempotent resume."""
    run = launch(client)
    session_id = run['session_id']
    params = {'session_id': session_id}
    assert client.post('/api/resume', params=params).status_code == 409
    assert client.post('/api/resume', json={'session_id': 'unknown'}).status_code == 404
    first = advance(run, 120)
    frame = advance(run, 2880)
    pin = dict(params, state_revision=frame['state_revision'])
    stale = dict(params, state_revision=first['state_revision'])
    for path in ('config', 'scenarios', 'status', 'gantt', 'bottleneck', 'custody'):
        assert client.get(f'/api/{path}', params=stale).status_code == 409
        response = client.get(f'/api/{path}', params=pin)
        assert response.status_code == 200, response.text
        assert response.json()['state_revision'] == frame['state_revision']
    gantt = client.get('/api/gantt', params=pin).json()['data']
    assert len(gantt['rf_mars_line_ids']) == 4
    assert gantt['whole_line_stage_ids'] == [stage['id'] for stage in FULL_STAGES]
    assert any(bar['domain'] == 'rf_mars' for bar in gantt['transport_bars'])
    assert any(bar['domain'] == 'whole_line' for bar in gantt['transport_bars'])
    kit = client.get('/api/custody', params=dict(pin, workpiece_id='WS-W0')).json()['data']
    assert len(kit['predecessors']['assembly']) == 4
    piece, = kit['custody']
    assert piece['assigned_unit']['serial_no'] == 'SN-W0-WS'
    assert piece['actual_unit']['serial_no'] == 'SN-W0-WS'
    chain = {r['id']: r for r in kit['receipts']}
    rf_out_delivery = next(
        r for r in chain.values()
        if r['job_id'] == 'rf-outbound-W0' and r['stage'] == ReceiptStage.DELIVERY_RECEIPT.value
    )
    stages = []
    cur = rf_out_delivery
    while cur is not None:
        stages.append(cur['stage'])
        cur = chain.get(cur['parent_id'])
    assert len(stages) == 7
    wl_delivery = next(
        r for r in chain.values()
        if r['job_id'] == 'WS-W0' and r['stage'] == ReceiptStage.DELIVERY_RECEIPT.value
    )
    assert wl_delivery['workpiece_id'] == 'WS-W0'
    capex = client.get('/api/bottleneck', params=pin).json()['data']
    assert 'assumptions' in capex and 'baseline' in capex
    assert server.RUNS[session_id].now_frame() == frame
    assert client.post('/api/pause', params={'run_id': session_id}).json()['state'] == 'paused'
    assert client.post('/api/resume', json=stale).status_code == 409
    first = client.post('/api/resume', json=pin)
    again = client.post('/api/resume', params=pin)
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    assert first.json()['state'] == 'running' and len(server.RUNS) == 1
    assert client.post('/api/stop', params={'run_id': session_id}).status_code == 200
    assert client.post('/api/resume', params=params).status_code == 409
    assert 'task_id' in client.get(f'/api/runs/{session_id}/export').text


def test_socket_sources_and_reconnect(client, monkeypatch):
    """One socket follows one session, with ordered catch-up and explicit snapshot reset."""
    live = launch(client)
    live_id = live['session_id']
    with client.websocket_connect(f'/ws?session_id={live_id}') as ws:
        initial = ws.receive_json()
        assert initial['type'] == 'snapshot' and initial['frame_seq'] == 0
        launch(client, layout='railway03_slp')
        first = advance(live, 600)
        update = ws.receive_json()
        assert update['session_id'] == live_id and update['frame_seq'] == first['frame_seq'] == 1
    second = advance(live, 600)
    third = advance(live, 600)
    with client.websocket_connect(f'/ws?session_id={live_id}&after_frame_seq=1') as ws:
        assert [ws.receive_json()['frame_seq'] for _ in range(2)] == [second['frame_seq'], third['frame_seq']]
    handle = server.RUNS[live_id]
    del handle.frames[:2]
    with client.websocket_connect(f'/ws?session_id={live_id}&cursor=0') as ws:
        reset = ws.receive_json()
        assert reset['type'] == 'snapshot' and reset['snapshot_reset'] and reset['frame_seq'] == third['frame_seq']

    replay = launch(client, mode='OFFLINE_REPLAY', replay_run_id=live_id)
    deferred = launch(client, mode='PHYSICAL_F3_DEFERRED')
    for run, mode in zip((live, replay, deferred), DataSourceMode):
        rid = run['session_id']
        with client.websocket_connect(f'/ws?session_id={rid}') as ws:
            frame = ws.receive_json()
            status = client.get('/api/status', params={'session_id': rid}).json()
            assert frame['data_source'] == frame['mode'] == status['data_source'] == mode.value
            assert frame['state_revision'] == status['state_revision']
            assert frame['algorithms'] == status['algorithms'] and not frame['actuation_enabled']
    assert replay['frame']['source_provenance']['recorded_session_id'] == live_id
    assert replay['frame']['sim_time_s'] == second['sim_time_s']
    pose = LivePose('measured-1', 12, 17, 0, 3, 0, False, 'odom')
    monkeypatch.setattr(server.LIVE, 'observation', lambda **kw: pose.observation('test-bridge', **kw))
    observed = advance(deferred, 1)
    assert observed['state']['observation']['evidence']['vehicle'] == 'measured-1'
    assert observed['input_freshness']['fresh'] and not observed['actuation_enabled']
    assert not observed['receipts'] and not observed['carriers']


@contextmanager
def loopback_server():
    """Run Uvicorn on an OS-assigned socket and verify that listener closes."""
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        ready = threading.Event()

        class Server(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets=sockets)
                ready.set()

        instance = Server(uvicorn.Config(server.app, log_level='error'))
        worker = threading.Thread(target=instance.run, kwargs={'sockets': [listener]})
        worker.start()
        try:
            assert ready.wait(15) and instance.started
            yield port
        finally:
            instance.should_exit = True
            worker.join(15)
            assert not worker.is_alive()
    with socket.socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex(('127.0.0.1', port)) != 0


def test_real_ws_driver_and_port_cleanup(client, monkeypatch):
    """Verify automatic progress over a real socket and wait for server shutdown."""
    import httpx
    import websockets

    monkeypatch.setattr(server, 'AUTO_DRIVE', True)
    monkeypatch.setenv('NO_PROXY', '127.0.0.1,localhost')

    async def check(port):
        async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}') as http:
            response = await http.post('/api/run', json={'layout': 'MAP01_v2', 'max_steps': 100, 'n_tasks': 1})
            response.raise_for_status()
            rid = response.json()['session_id']
            async with websockets.connect(f'ws://127.0.0.1:{port}/ws?session_id={rid}') as ws:
                import json

                while True:
                    frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                    if frame['lifecycle'] == 'finished':
                        break
                assert frame['sim_time_s'] == 100 and frame['data_source'] == 'SIMULATION_LIVE'
            status = (await http.get('/api/status', params={'session_id': rid})).json()
            assert status['state_revision'] == frame['state_revision']

    with loopback_server() as port:
        asyncio.run(check(port))


@pytest.mark.parametrize('payload', [
    {'layout': 'ring', 'n_agvs': 4, 'traffic_planner_mode': T5},
    {'layout': 'ring', 'n_agvs': 4, 'traffic_planner_mode': T6},
    {'layout': 'ring', 'n_agvs': 4, 'enable_traffic_production_feedback': True},
    {'layout': 'workshop', 'n_agvs': 4, 'traffic_planner_mode': 'T1_path_berth'},
])
def test_legacy_layouts_reject_t1_t5_and_feedback(client, payload):
    """Legacy 4-AGV runs reject T1-T6/feedback with 422 and report effective T0/False."""
    rejected = client.post('/api/run', json=payload)
    assert rejected.status_code == 422, rejected.text
    assert 'unified runtime layout' in rejected.json()['detail']
    assert not server.RUNS

    legacy = client.post('/api/run', json={'layout': 'ring', 'n_agvs': 4, 'n_tasks': 4, 'max_steps': 1000})
    assert legacy.status_code == 200, legacy.text
    status = client.get('/api/status', params={'session_id': legacy.json()['session_id']}).json()
    assert status['traffic_planner_mode'] == T0
    assert status['enable_traffic_production_feedback'] is False
    assert all(v is False for v in status['hj_effective_flags'].values())
    assert status['corridor_wait_heatmap'] == {'nodes': [], 'corridors': [], 'max_waiting_s': 0.0}
    assert status['sgm_memir'] is None


def test_railway_t5_feedback_enables_full_hj_preset_and_exposes_effective_flags(client):
    """Railway T5 with feedback activates all P5/T5 HJ-CoOpt switches and surfaces them in /api/status."""
    t5_run = launch(client, layout='railway03_slp', traffic_planner_mode=T5, enable_traffic_production_feedback=True)
    t5_status = client.get('/api/status', params={'session_id': t5_run['session_id']}).json()
    assert t5_status['traffic_planner_mode'] == T5
    assert t5_status['enable_traffic_production_feedback'] is True
    assert t5_status['hj_effective_flags'] == {
        'enable_traffic_production_feedback': True,
        'enable_regime_gated_feedback': False,
        'enable_kit_3h_wip_control': True,
        'enable_cvcr_preempt_gate': True,
        'enable_pdg_recovery': True,
        'enable_bottleneck_intervention': True,
    }
    assert t5_status['sgm_memir'] is None

    hj_only = launch(client, layout='railway03_slp', enable_hj_coopt=True, enable_traffic_production_feedback=False)
    hj_status = client.get('/api/status', params={'session_id': hj_only['session_id']}).json()
    assert hj_status['traffic_planner_mode'] == T0
    assert hj_status['enable_traffic_production_feedback'] is False
    assert hj_status['hj_effective_flags'] == {
        'enable_traffic_production_feedback': False,
        'enable_regime_gated_feedback': False,
        'enable_kit_3h_wip_control': False,
        'enable_cvcr_preempt_gate': False,
        'enable_pdg_recovery': False,
        'enable_bottleneck_intervention': False,
    }
    assert hj_status['sgm_memir'] is None


def test_railway_t6_sgm_memir_and_corridor_wait_heatmap(client):
    """T6_sgm_memir is exposed in /api/config, configures regime-gated HJ feedback, and emits heatmap/SGM-MEMIR telemetry."""
    config = client.get('/api/config').json()
    assert T6 in config['traffic_planner_modes']

    t6_open = launch(client, layout='railway03_slp', traffic_planner_mode=T6, enable_traffic_production_feedback=False)
    open_status = client.get('/api/status', params={'session_id': t6_open['session_id']}).json()
    assert open_status['traffic_planner_mode'] == T6
    assert open_status['enable_traffic_production_feedback'] is False
    assert isinstance(open_status['sgm_memir'], dict)
    assert open_status['sgm_memir']['flow_prior_nodes'] > 0

    t6_run = launch(
        client,
        layout='railway03_slp',
        n_agvs=32,
        n_tasks=8,
        traffic_planner_mode=T6,
        enable_traffic_production_feedback=True,
    )
    initial_status = client.get('/api/status', params={'session_id': t6_run['session_id']}).json()
    assert initial_status['traffic_planner_mode'] == T6
    assert initial_status['enable_traffic_production_feedback'] is True
    assert initial_status['hj_effective_flags'] == {
        'enable_traffic_production_feedback': True,
        'enable_regime_gated_feedback': True,
        'enable_kit_3h_wip_control': False,
        'enable_cvcr_preempt_gate': True,
        'enable_pdg_recovery': True,
        'enable_bottleneck_intervention': True,
    }
    assert isinstance(initial_status['sgm_memir'], dict)
    assert set(initial_status['corridor_wait_heatmap']) == {'nodes', 'corridors', 'max_waiting_s'}

    frame = advance(t6_run, 1200)
    status = client.get('/api/status', params={'session_id': t6_run['session_id']}).json()
    for payload in (frame, status):
        assert payload['traffic_planner_mode'] == T6
        assert isinstance(payload['sgm_memir'], dict)
        assert 'telemetry' in payload['sgm_memir']
        hm = payload['corridor_wait_heatmap']
        assert set(hm) == {'nodes', 'corridors', 'max_waiting_s'}
        assert isinstance(hm['max_waiting_s'], (int, float)) and hm['max_waiting_s'] > 0.0
        assert hm['nodes'] or hm['corridors']
        for node in hm['nodes']:
            assert {'id', 'waiting_s', 'intensity'} <= set(node)
            assert 0.0 <= node['intensity'] <= 1.0
        for edge in hm['corridors']:
            assert {'resource', 'src', 'dst', 'waiting_s', 'intensity'} <= set(edge)
            assert 0.0 <= edge['intensity'] <= 1.0


def test_heatmap_zero_wait_active_leases_report_zero_waiting(client):
    """Active calendar bookings without recorded wait shifts report waiting_s == 0.0 and active_leases > 0."""
    run = launch(client, layout='railway03_slp', n_agvs=16, n_tasks=4, traffic_planner_mode=T6)
    handle = server.RUNS[run['session_id']]
    eng = handle.session._engine
    assert eng is not None
    # Seed active leases on a real map node and corridor before any wait shifts occur
    now = float(eng.now)
    eng.calendar.bookings['node:dock_mainline'].append((now, now + 30.0, 'probe-node'))
    eng.calendar.bookings['lane:main_arterial__000:arterial_x8:main_arterial__tile_62'].append(
        (now, now + 30.0, 'probe-lane')
    )
    frame = advance(run, 10)
    assert not eng.event_time_accounting().get('selected_plan_incremental_shift_s')

    status = client.get('/api/status', params={'session_id': run['session_id']}).json()
    for payload in (frame, status):
        hm = payload['corridor_wait_heatmap']
        assert hm['max_waiting_s'] == 0.0
        assert hm['nodes'] and hm['corridors']
        assert all(item['waiting_s'] == 0.0 and item['intensity'] == 0.0 for item in hm['nodes'])
        assert all(item['waiting_s'] == 0.0 and item['intensity'] == 0.0 for item in hm['corridors'])
        assert any(item['id'] == 'dock_mainline' and item['active_leases'] >= 1 for item in hm['nodes'])
        assert any(
            item['src'] == 'arterial_x8' and item['dst'] == 'main_arterial__tile_62' and item['active_leases'] >= 1
            for item in hm['corridors']
        )


def test_replay_preserves_t6_mode_and_exact_hj_effective_flags(client):
    """OFFLINE_REPLAY preserves source T6_sgm_memir mode and exact per-flag hj_effective_flags."""
    live = launch(
        client,
        layout='railway03_slp',
        n_agvs=16,
        n_tasks=4,
        traffic_planner_mode=T6,
        enable_traffic_production_feedback=True,
    )
    advance(live, 600)
    expected_flags = {
        'enable_traffic_production_feedback': True,
        'enable_regime_gated_feedback': True,
        'enable_kit_3h_wip_control': False,
        'enable_cvcr_preempt_gate': True,
        'enable_pdg_recovery': True,
        'enable_bottleneck_intervention': True,
    }

    for replay_opts in (
        {'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id']},
        {'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id'], 'enable_traffic_production_feedback': True},
    ):
        resp = client.post('/api/run', json=replay_opts)
        assert resp.status_code == 200, resp.text
        replay = resp.json()
        r_status = client.get('/api/status', params={'session_id': replay['session_id']}).json()
        assert r_status['traffic_planner_mode'] == T6
        assert r_status['enable_traffic_production_feedback'] is True
        assert r_status['hj_effective_flags'] == expected_flags
        assert isinstance(r_status['sgm_memir'], dict)
        assert replay['frame']['traffic_planner_mode'] == T6


def test_replay_preserves_recorded_traffic_counters_sgm_memir_and_hj_flags(client, monkeypatch):
    """OFFLINE_REPLAY preserves live traffic_counters, sgm_memir, mode, and all 6 hj_effective_flags."""
    monkeypatch.setattr(server, '_persist', lambda h: None)
    live = launch(
        client,
        layout='railway03_slp',
        n_agvs=16,
        n_tasks=4,
        traffic_planner_mode=T6,
        enable_traffic_production_feedback=True,
    )
    handle = server.RUNS[live['session_id']]
    eng = handle.session._engine
    assert eng is not None
    handle.session.step_to(600)
    eng._traffic_counts['nonzero_dispatch_tolls'] = 7
    eng._traffic_counts['sgm_deadhead_guard_rejects'] = 4
    published = server._publish(handle)

    expected_flags = {
        'enable_traffic_production_feedback': True,
        'enable_regime_gated_feedback': True,
        'enable_kit_3h_wip_control': False,
        'enable_cvcr_preempt_gate': True,
        'enable_pdg_recovery': True,
        'enable_bottleneck_intervention': True,
    }
    assert published['traffic_planner_mode'] == T6
    assert published['hj_effective_flags'] == expected_flags
    assert published['traffic_counters']['nonzero_dispatch_tolls'] == 7
    assert published['traffic_counters']['sgm_deadhead_guard_rejects'] == 4
    assert isinstance(published['sgm_memir'], dict)

    resp = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id']})
    assert resp.status_code == 200, resp.text
    replay = resp.json()
    assert replay['frame']['traffic_planner_mode'] == T6
    assert replay['frame']['hj_effective_flags'] == expected_flags
    assert isinstance(replay['frame']['traffic_counters'], dict)

    replayed_frame = advance(replay, 600)
    r_status = client.get('/api/status', params={'session_id': replay['session_id']}).json()
    for payload in (replayed_frame, r_status):
        assert payload['traffic_counters'] == published['traffic_counters']
        assert payload['traffic_counters']['nonzero_dispatch_tolls'] == 7
        assert payload['traffic_counters']['sgm_deadhead_guard_rejects'] == 4
        assert payload['sgm_memir'] == published['sgm_memir']
        assert payload['traffic_planner_mode'] == T6
        assert payload['hj_effective_flags'] == expected_flags
    assert r_status['enable_traffic_production_feedback'] is True

    # Also verify immediate first-frame replay when the live handle retains only that published frame.
    del handle.frames[:1]
    imm_resp = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id']})
    assert imm_resp.status_code == 200, imm_resp.text
    immediate = imm_resp.json()
    imm_status = client.get('/api/status', params={'session_id': immediate['session_id']}).json()
    for payload in (immediate['frame'], imm_status):
        assert payload['traffic_counters'] == published['traffic_counters']
        assert payload['sgm_memir'] == published['sgm_memir']
        assert payload['traffic_planner_mode'] == T6
        assert payload['hj_effective_flags'] == expected_flags


def test_replay_missing_source_config_metadata_never_downgrades_to_t0(client, monkeypatch):
    """Missing source config metadata falls back to recorded frame/audit evidence rather than T0 defaults."""
    monkeypatch.setattr(server, '_persist', lambda h: None)
    live = launch(
        client,
        layout='railway03_slp',
        n_agvs=16,
        n_tasks=4,
        traffic_planner_mode=T6,
        enable_traffic_production_feedback=True,
    )
    advance(live, 600)
    handle = server.RUNS[live['session_id']]
    expected_flags = {
        'enable_traffic_production_feedback': True,
        'enable_regime_gated_feedback': True,
        'enable_kit_3h_wip_control': False,
        'enable_cvcr_preempt_gate': True,
        'enable_pdg_recovery': True,
        'enable_bottleneck_intervention': True,
    }
    for key in ('traffic_planner_mode', 'enable_traffic_production_feedback', 'enable_hj_coopt', 'hj_effective_flags'):
        handle.cfg.pop(key, None)

    resp = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id']})
    assert resp.status_code == 200, resp.text
    replay = resp.json()
    r_status = client.get('/api/status', params={'session_id': replay['session_id']}).json()
    assert replay['frame']['traffic_planner_mode'] == T6
    assert replay['frame']['hj_effective_flags'] == expected_flags
    assert isinstance(replay['frame']['sgm_memir'], dict)
    assert r_status['traffic_planner_mode'] == T6
    assert r_status['enable_traffic_production_feedback'] is True
    assert r_status['hj_effective_flags'] == expected_flags

    # Even if older persisted frames lack traffic_planner_mode/hj_effective_flags, sgm_memir_diagnostics preserves T6.
    for frame in handle.frames:
        frame.pop('traffic_planner_mode', None)
        frame.pop('hj_effective_flags', None)
    legacy_resp = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': live['session_id']})
    assert legacy_resp.status_code == 200, legacy_resp.text
    legacy_replay = legacy_resp.json()
    legacy_status = client.get('/api/status', params={'session_id': legacy_replay['session_id']}).json()
    assert legacy_replay['frame']['traffic_planner_mode'] == T6
    assert legacy_status['traffic_planner_mode'] == T6
    assert isinstance(legacy_status['sgm_memir'], dict)


def test_shift_takt_hud_uses_directional_tolls_and_resource_wait_labels():
    """ShiftTaktPanel reads sgm_nonzero_directional_tolls and i18n wait labels cover nodes and corridors."""
    panel = (server.ROOT / 'web' / 'frontend' / 'src' / 'components' / 'ShiftTaktPanel.tsx').read_text(encoding='utf-8')
    i18n = (server.ROOT / 'web' / 'frontend' / 'src' / 'lib' / 'i18n.ts').read_text(encoding='utf-8')
    assert 'sgmDiag?.telemetry?.sgm_nonzero_directional_tolls' in panel
    assert 'title="sgm_nonzero_directional_tolls"' in panel
    assert 'nonzero_dispatch_tolls' not in panel
    assert "sgmTollAdjustments: 'SGM Dir. Tolls'" in i18n
    assert "sgmTollAdjustments: 'SGM 方向拥堵费'" in i18n
    assert "sgmMaxCorridorWait: 'Peak Resource Wait'" in i18n
    assert "sgmMaxCorridorWait: '节点/通道峰值等待'" in i18n
    assert "heatmapMaxWait: '节点/通道峰值锁等待'" in i18n
    assert "heatmapMaxWait: 'Peak resource wait'" in i18n


def test_stop_drains_under_writer_lock(client):
    """/api/stop waits on h.writer so in-flight ticks drain before state becomes stopped."""
    import httpx

    unified = launch(client, layout='railway03_slp')
    legacy = client.post('/api/run', json={'layout': 'ring', 'n_agvs': 2, 'n_tasks': 4, 'max_steps': 1000}).json()

    async def verify_drain(run_id):
        h = server.RUNS[run_id]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://test') as http:
            async with h.writer:
                stop_task = asyncio.create_task(http.post('/api/stop', params={'run_id': run_id}))
                await asyncio.sleep(0.05)
                assert not stop_task.done()
                assert h.state == 'running'
            response = await asyncio.wait_for(stop_task, timeout=5)
            assert response.status_code == 200, response.text
            assert response.json()['state'] == 'stopped'
            assert h.state == 'stopped'

    asyncio.run(verify_drain(unified['session_id']))
    asyncio.run(verify_drain(legacy['session_id']))


def test_web_hil_bridge_has_sqlite_wal_and_env_override(tmp_path, monkeypatch):
    """Web HIL bridge is backed by SQLite WAL outside the repo and supports AMR_HIL_JOURNAL_PATH."""
    server._physical_hil.cache_clear()
    try:
        monkeypatch.delenv('AMR_HIL_JOURNAL_PATH', raising=False)
        bridge = server._physical_hil()
        assert bridge._wal is not None
        assert not bridge._wal.path.is_relative_to(server.ROOT)
        with bridge._wal.transaction() as db:
            assert db.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'

        custom_wal = tmp_path / 'custom_hil.sqlite3'
        monkeypatch.setenv('AMR_HIL_JOURNAL_PATH', str(custom_wal))
        server._physical_hil.cache_clear()
        custom_bridge = server._physical_hil()
        assert custom_bridge._wal is not None
        assert custom_bridge._wal.path == custom_wal.resolve()
        assert custom_wal.exists()
    finally:
        server._physical_hil.cache_clear()


def test_codesign_analysis_and_cached_capacity(client):
    response = client.get('/api/codesign/analyze')
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['fleet_size'] == 100 and result['scenario_id'] == 'railway03_slp'
    assert tuple(result['levels']) == server.CODESIGN_LEVELS
    rows = list(result['levels'].values())
    assert all(row['source'] == 'analytical' and row['validator_valid'] and not row['validator_errors'] for row in rows)
    assert all(row['safe_wait_nodes'] > 0 and isinstance(row['bridges'], list) for row in rows)
    ranks = [row['cycle_rank'] for row in rows]
    assert all(a < b for a, b in zip(ranks, ranks[1:]))
    cuts = [row['cut_capacity_ceiling_jobs_per_h'] for row in rows]
    # Dock separation leaves the shared parking access cut in place until L2.
    assert cuts[0] == pytest.approx(cuts[1])
    assert cuts[1] < cuts[2] < cuts[3]
    assert all(row['top_chokes'][0]['mu_jobs_per_hour'] == cut for row, cut in zip(rows, cuts))
    assert result['capex']['options'] and any(row['pareto_optimal'] for row in result['capex']['options'])
    if (server.V2100_EVIDENCE / 'w1_layout_codesign.json').is_file():
        w1 = result['empirical_w1']
        assert w1['source'] == result['capex']['source'] == 'empirical_w1'
        assert w1['saturated_fleet_size'] == 100 and len(w1['seeds']) == 5
        assert set(w1['levels']) == set(server.CODESIGN_LEVELS)
        throughput = [row['jobs_per_hour'] for row in w1['levels'].values()]
        assert all(a < b for a, b in zip(throughput, throughput[1:]))
        assert w1['levels']['L3_twin_arterial']['within_3h_from_arrival_ratio'] > 0.95
    start = perf_counter()
    warm = client.get('/api/codesign/analyze', params={'include_capex': False}).json()
    assert perf_counter() - start < 1
    assert warm['levels'] == result['levels'] and warm['capex'] is None
    assert client.get('/api/codesign/analyze', params={'fleet_size': 2}).json()['fleet_size'] == 10
    assert client.get('/api/codesign/analyze', params={'fleet_size': 400}).json()['fleet_size'] == 200


def test_what_if_opt_ins_and_disk_replay(client):
    baseline = launch(client, layout='railway03_slp')
    defaults = dict(layout_variant='L0_frozen', enable_online_crc_lns=False, enable_dynamic_recovery=False)
    for key, value in defaults.items():
        assert baseline['frame'][key] == baseline['frame']['kpis'][key] == value
    assert baseline['frame']['traffic_planner_mode'] == T0
    assert baseline['frame']['online_crc_lns_audit'] == baseline['frame']['dynamic_recovery_audit'] == {'enabled': False}
    assert client.post('/api/run', json={'layout_variant': 'unknown'}).status_code == 422
    assert client.post('/api/run', json={'layout': 'workshop', 'layout_variant': 'L3_twin_arterial'}).status_code == 400

    selected = dict(layout_variant='L3_twin_arterial', enable_online_crc_lns=True, enable_dynamic_recovery=True)
    run = launch(client, layout='railway03_slp', n_agvs=12, n_tasks=2, **selected)
    run_id = run['session_id']
    assert run['map']['layout_variant'] == selected['layout_variant']
    assert len(run['map']['nodes']) > len(baseline['map']['nodes'])
    params = {'layout': 'railway03_slp', 'layout_variant': selected['layout_variant']}
    assert client.get('/api/map', params=params).json() == run['map']
    assert client.get('/api/map/validate', params=params).json()['valid']
    assert client.get('/api/map', params={'layout': 'railway03_slp'}).json() == baseline['map']
    stepped = advance(run, 720)
    assert stepped['sim_time_s'] == 720 and stepped['traffic_planner_mode'] == T0
    status = client.get('/api/status', params={'session_id': run_id, 'state_revision': stepped['state_revision']}).json()
    for key, value in selected.items():
        assert stepped[key] == stepped['state'][key] == stepped['kpis'][key] == status[key] == value
    online, recovery = stepped['online_crc_lns_audit'], stepped['dynamic_recovery_audit']
    assert online['enabled'] and online['replans'] >= 0 and online['max_replan_ms'] >= 0
    assert recovery['enabled'] and all(recovery[field] >= 0 for field in
                                      ('selective_deferrals', 'healthy_bypasses', 'rework_surge_activations'))
    assert client.post('/api/stop', params={'run_id': run_id}).status_code == 200
    del server.RUNS[run_id]
    history = client.get(f'/api/runs/{run_id}').json()
    assert {key: history['config'][key] for key in selected} == selected
    assert history['frames'][-1]['online_crc_lns_audit'] == online
    assert history['frames'][-1]['dynamic_recovery_audit'] == recovery
    tape = client.get(f'/api/runs/{run_id}/replay').json()
    assert {key: tape['config'][key] for key in selected} == selected
    assert tape['frames'][-1]['online_crc_lns_audit'] == online

    replay_response = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': run_id, **defaults})
    assert replay_response.status_code == 200, replay_response.text
    replay = replay_response.json()
    assert replay['map'] == run['map']
    replayed = advance(replay, 1)
    assert replayed['source_provenance']['recorded_session_id'] == run_id
    assert replayed['source_provenance']['recorded_frame_seq'] == stepped['frame_seq']
    assert {key: replayed[key] for key in selected} == selected
    assert replayed['online_crc_lns_audit'] == online and replayed['dynamic_recovery_audit'] == recovery


def test_l3_audit_bundle_matches_the_live_and_replayed_map(client):
    params = {'layout': 'railway03_slp', 'layout_variant': 'L3_twin_arterial'}
    run = launch(client, n_agvs=12, n_tasks=2, seed=10021, **params)
    advance(run, 720)
    response = client.get('/api/map', params=params)
    assert response.status_code == 200
    graph = response.json()
    spec = server._what_if_spec(params['layout'], params['layout_variant']).to_dict()
    spec['asset_sha256'] = None
    canonical = lambda data: json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    spec_sha256 = sha256(canonical(spec)).hexdigest()
    graph_sha256 = sha256(canonical({key: graph[key] for key in ('nodes', 'edges')})).hexdigest()
    assert len(graph['nodes']) == graph['node_count'] == 285
    assert len(graph['edges']) == 509
    assert graph['asset_origin'] == 'CODESIGN_L3_TWIN_ARTERIAL'
    assert graph['asset_sha256'] == spec_sha256 and graph['graph_sha256'] == graph_sha256

    def check_bundle(run):
        assert run['map'] == graph
        response = client.get(f"/api/runs/{run['session_id']}/audit_bundle")
        assert response.status_code == 200
        bundle = response.json()
        assert bundle['map'] == graph
        provenance = bundle['scenario_provenance']
        assert provenance['node_count'] == provenance['six_graph_audit']['summary']['node_count'] == 285
        assert provenance['edge_count'] == provenance['six_graph_audit']['summary']['edge_count'] == 509
        for key in ('layout_variant', 'asset_origin', 'asset_sha256', 'graph_sha256'):
            assert provenance[key] == graph[key]
        assert provenance['six_graph_audit']['asset_sha256'] == spec_sha256

    check_bundle(run)
    assert client.post('/api/stop', params={'run_id': run['session_id']}).status_code == 200
    del server.RUNS[run['session_id']]
    replay = launch(client, mode='OFFLINE_REPLAY', replay_run_id=run['session_id'], **params)
    check_bundle(replay)


def test_hil_closed_loop_twin_api(client, monkeypatch):
    monkeypatch.setattr(server, '_latest_twin_audit', None)
    status = client.get('/api/physical/hil_status').json()
    assert status['status'] == 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
    assert status['actuation_enabled'] is False and status['latest_audit'] is None
    assert set(status['drills']) == {'nominal', 'comms_timeout', 'pose_drift', 'bridge_crash_restart'}
    if (server.V2100_EVIDENCE / 'w4_hil_closed_loop_audit.json').is_file():
        assert status['baseline']['validation_tier'] == status['status']
        assert status['baseline']['drill'] == 'nominal' and status['baseline']['pose_samples'] > 20
        assert [row['drill'] for row in status['baseline']['drills']] == status['drills']
    assert client.post('/api/physical/run_twin_demo', json={'worker_mode': 'invalid'}).status_code == 422
    for body, hold in (({}, None), ({'drill': 'pose_drift'}, 'EXECUTION_DRIFT')):
        response = client.post('/api/physical/run_twin_demo', json=body)
        assert response.status_code == 200, response.text
        audit = response.json()
        assert audit['status'] == status['status'] and audit['actuation_enabled'] is False
        assert audit['passed'] is True and audit['verdict'] == 'passed'
        assert audit['drill'] == body.get('drill', 'nominal') and audit['worker_mode'] == 'thread'
        assert audit['worker_pid'] == audit['bridge_pid']
        assert audit['transport'] == 'local_tcp_jsonlines'
        assert audit['pose_samples'] >= audit['vda_states_received'] == audit['nav2_feedback_received'] > 20
        assert 0 < audit['se2_residual_m'] <= .05
        assert 0 < audit['dock_alignment_m']['dock_mainline'] <= .15
        assert audit['fault_latches'] == ([hold] if hold else [])
        assert audit['leases_preserved'] is (True if hold else None)
        assert audit['wms_custody_status'] == ('IN_TRANSIT' if hold else 'RECEIVED')
        assert len(audit['wms_inventory_movements']) == (1 if hold else 2)
        assert client.get('/api/physical/hil_status').json()['latest_audit'] == audit


def test_replay_recovers_research_config_from_frame_provenance_and_rejects_conflicts(client, monkeypatch):
    monkeypatch.setattr(server, '_persist', lambda h: None)
    selected = dict(layout_variant='L3_twin_arterial', enable_online_crc_lns=True, enable_dynamic_recovery=True)
    live = launch(client, layout='railway03_slp', n_agvs=12, n_tasks=2, **selected)
    advance(live, 1)
    handle = server.RUNS[live['session_id']]
    for key in selected:
        handle.cfg.pop(key)
        for frame in handle.frames:
            frame.pop(key)
            assert frame['source_provenance'][key] == selected[key]
    request = dict(mode='OFFLINE_REPLAY', replay_run_id=live['session_id'])
    response = client.post('/api/run', json=request)
    assert response.status_code == 200, response.text
    replay = response.json()
    assert replay['map'] == live['map']
    for frame in (replay['frame'], advance(replay, 1)):
        assert {key: frame['source_provenance'][key] for key in selected} == selected
        assert {key: frame[key] for key in selected} == selected
    handle.frames[-1]['source_provenance']['enable_dynamic_recovery'] = False
    rejected = client.post('/api/run', json=request)
    assert rejected.status_code == 400 and 'Inconsistent recorded enable_dynamic_recovery' in rejected.text



def test_curated_map_catalog_and_custom_tiers(client):
    catalog = client.get('/api/scenarios/catalog').json()['scenarios']
    assert len(catalog) == len({row['canonical_id'] for row in catalog}) == 6
    assert {row['tier'] for row in catalog} == {
        'core_factory', 'diagnostic_benchmark',
    }
    assert {row['scenario_id'] for row in catalog if row['is_primary']} == {
        'railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2',
    }
    assert all(row['maturity'] in {f'MV{i}' for i in range(7)} and row['node_count'] and row['edge_count']
               for row in catalog)
    assert 'MAP-02 v2' not in {row['scenario_id'] for row in catalog}
    assert [row for row in catalog if row['scenario_id'] == 'railway03_slp'][0]['authored_parking_slots'] == 24
    assert 'MAP-02 v2' in {row['scenario_id'] for row in client.get('/api/scenarios').json()['scenarios']}
    for row in catalog:
        preview = client.get(f"/api/maps/{row['scenario_id']}/geometry").json()
        assert (len(preview['nodes']), len(preview['edges'])) == (row['node_count'], row['edge_count'])

    templates = client.get('/api/maps/templates').json()['templates']
    nav = templates['sample_navigation_bay']
    fleet = templates['sample_fleet_depot']
    for payload, level in [(nav, 'MV1'), (fleet, 'MV3')]:
        response = client.post('/api/maps/register', json=payload)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data['maturity'] == data['certification']['level'] == level
        assert data['unreachable_od_pairs'] == []
        assert bool(data['missing_for_fleet']) == (level == 'MV1')
    blocked = client.post('/api/maps/register', json={'payload': dict(nav, od_pairs=[['B', 'A']]),
                                                     'declared_tier': 'PRODUCTION_MAP'})
    assert blocked.status_code == 422
    diagnostic = blocked.json()['detail']
    assert diagnostic['maturity'] == 'MV1' and diagnostic['unreachable_od_pairs'] == [['B', 'A']]
    assert 'conflict_locks' in diagnostic['missing_for_fleet'] and 'bom' in diagnostic['missing_for_production']
    assert client.post('/api/maps/register', content='{"nodes":').status_code == 422
    custom = client.get('/api/maps/custom').json()['maps']
    assert {row['maturity'] for row in custom} == {'MV1', 'MV3'}
    extended = client.get('/api/scenarios/catalog').json()['scenarios']
    assert len(extended) == 8 and all(row['tier'] == 'custom_maps' for row in extended[-2:])
    assert client.delete('/api/maps/custom/sample-navigation-bay').json()['deleted']
    assert client.get('/api/maps/custom:sample-navigation-bay/geometry').status_code == 404


def test_online_capacity_and_ab_workbench(client):
    path = '/api/maps/railway03_slp'
    response = client.get(f'{path}/capacity', params={'fleet_size': 8, 'shift_hours': 16, 'wagons_per_job': .25})
    assert response.status_code == 200, response.text
    cap = response.json()
    assert cap['U1'] >= cap['U2'] > 0 and cap['binding_choke']
    daily = cap['daily_wagon_feasibility']
    assert daily['jobs_per_wagon'] == 4 and daily['q_max'] == int(cap['U2'] * 16 / 4)
    assert cap['bounds']['return_to_parking']['U2'] <= cap['bounds']['continuous_chaining']['U2']
    assert set(cap['applicability_contract']) == {'Facility', 'Traffic_Rules', 'Demand', 'Fleet', 'Policy'}
    response = client.post(f'{path}/capacity', json={'authority_level': 'A1_FIXED_TRAFFIC_ORG'})
    assert response.status_code == 200, response.text
    assert response.json()['applicability_contract']['Traffic_Rules']['a1_overlay']['certificate']
    template = client.get('/api/maps/templates').json()['templates']['sample_fleet_depot']
    registered = client.post('/api/maps/register', json=template).json()
    path = f"/api/maps/{registered['map_id']}"
    data = client.get(f'{path}/capacity', params={'fleet_size': 1, 'jobs_per_wagon': 2}).json()
    assert data['U1'] >= data['U2'] > 0 and data['bounds']['return_to_parking']['feasible']
    request = {'start_node': 'A', 'goal_node': 'B', 'congestion_seed': 2, 'background_load': .4}
    result = client.post(f'{path}/route_ab', json=request).json()
    assert result['actuation_enabled'] is False and result['hil_boundary'] == server.HIL_BOUNDARY
    assert result['geometry'] == client.get(f'{path}/geometry').json()
    assert result['background_reservations'] == client.post(f'{path}/route_ab', json=request).json()['background_reservations']
    assert [route['planner'] for route in result['results']] == ['T0_contiguous', 'T3_ea_cpsipp', 'T6_sgm_memir']
    for route in result['results']:
        assert route['feasible'] and route['route_nodes'][::len(route['route_nodes']) - 1] == ['A', 'B']
        assert route['distance_m'] > 0 and route['travel_time_s'] > 0 and route['wait_time_s'] >= 0
        assert route['lock_crossings'] > 0 and route['detour_ratio'] >= 1
    assert client.post(f'{path}/route_ab', json={**request, 'goal_node': 'missing'}).status_code == 422


@pytest.mark.parametrize(('authority', 'flags'), [
    ('A0_FIXED_STRICT', {'enable_smart_chaining': True, 'enable_fixed_layout_convoy': True}),
    ('A1_FIXED_TRAFFIC_ORG', {'enable_a1_traffic_org': True}),
])
def test_fixed_layout_session_evidence(client, authority, flags):
    body = {'layout': 'railway03_slp', 'n_agvs': 4, 'n_tasks': 1, 'authority_level': authority, **flags}
    response = client.post('/api/sessions', json=body)
    assert response.status_code == 200, response.text
    run = response.json()
    rid = run['session_id']
    audit = client.get(f'/api/sessions/{rid}/audit_bundle').json()
    replay = client.get(f'/api/runs/{rid}/replay').json()
    status = client.get('/api/status', params={'session_id': rid}).json()
    for payload in (run['frame'], audit, replay, replay['frames'][0], status):
        assert payload['authority_level'] == authority and payload['map_maturity'] == 'MV5'
        assert payload['hil_boundary'] == server.HIL_BOUNDARY and payload['actuation_enabled'] is False
        assert payload['fixed_layout_flags']['fixed_layout_contract'] is True
        assert all(payload['fixed_layout_flags'][name] is expected for name, expected in flags.items())
    invalid = client.post('/api/sessions', json={**body, 'authority_level': 'A0_FIXED_STRICT',
                                                 'enable_a1_traffic_org': True})
    assert invalid.status_code == 422 and 'requires A1' in invalid.json()['detail']


def test_custom_map_launch_and_disk_replay_after_deletion(client):
    templates = client.get('/api/maps/templates').json()['templates']
    nav, fleet = [client.post('/api/maps/register', json=t).json() for t in templates.values()]
    rejected = client.post('/api/sessions', json={'layout': nav['map_id'], 'model_preset': 'M2-Ext'})
    assert rejected.status_code == 422 and 'MV5' in rejected.json()['detail']
    launched = client.post('/api/sessions', json={'layout': fleet['map_id'], 'n_agvs': 1, 'n_tasks': 1})
    assert launched.status_code == 200, launched.text
    run = launched.json()
    rid = run['session_id']
    assert run['frame']['custom_map_sha256'] == fleet['custom_map_sha256']
    assert run['frame']['map_maturity'] == 'MV3' and run['frame']['session_scope'] == 'fleet_probe'
    urgent = client.post('/api/urgent', params={'run_id': rid}, json={'pickup': 'A', 'dropoff': 'B'})
    assert urgent.status_code == 200, urgent.text
    advance(run, 60)
    assert client.get(f'/api/sessions/{rid}/audit_bundle').json()['custom_map_sha256'] == fleet['custom_map_sha256']
    server._persist(server.RUNS.pop(rid))
    assert client.delete('/api/maps/custom/sample-fleet-depot').status_code == 200
    restored = client.post('/api/sessions', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': rid})
    assert restored.status_code == 200, restored.text
    assert restored.json()['frame']['custom_map_sha256'] == fleet['custom_map_sha256']
    assert restored.json()['map'] == run['map']


def test_compatible_custom_mv5_production_session(client):
    path = server.ROOT / 'scenes/benchmarks/v1/railway03/rf_mars_runtime_bundle.json'
    bundle = json.loads(path.read_text(encoding='utf-8'))
    bundle['scenario_id'] = 'registered railway production'
    result = client.post('/api/maps/register', json={'payload': bundle, 'declared_tier': 'PRODUCTION_MAP'})
    assert result.status_code == 200, result.text
    entry = result.json()
    assert entry['maturity'] == 'MV5' and 'M2-Ext' in entry['supported_modes']
    result = client.post('/api/sessions', json={'layout': entry['map_id'], 'model_preset': 'M2-Ext',
                                               'n_agvs': 4, 'n_tasks': 1})
    assert result.status_code == 200, result.text
    run = result.json()
    assert run['frame']['session_scope'] == 'custom_production'
    assert advance(run, 1800)['custom_map_sha256'] == entry['custom_map_sha256']


@pytest.mark.parametrize('variant', ('L1_dock_decoupled', 'L2_dual_staging', 'L3_twin_arterial'))
def test_m2_ext_launches_all_v2100_codesign_variants(client, variant):
    response = client.post('/api/sessions', json={'layout': 'railway03_slp', 'model_preset': 'M2-Ext',
                                                   'n_agvs': 20, 'layout_variant': variant})
    assert response.status_code == 200, response.text
    run = response.json()
    assert run['frame']['authority_level'] == 'A2_LAYOUT_CODESIGN' and run['frame']['map_maturity'] == 'MV5'
    assert run['map']['scenario_id'] == 'railway03_slp' and run['map']['layout_variant'] == variant


def test_builtin_mv2_m2_ext_session_rejected(client):
    response = client.post('/api/sessions', json={'layout': 'railway02', 'model_preset': 'M2-Ext', 'n_agvs': 2})
    assert response.status_code == 422
    detail = response.json()['detail']
    assert 'MV2' in detail and 'MV5' in detail and 'authored parking' in detail
