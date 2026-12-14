"""Live wire, immutable evidence, subscriber isolation and frontend build gates."""

import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
from time import perf_counter

from fastapi.testclient import TestClient
import pytest

from amr_sched.unified_runtime import projections
from amr_sched.unified_runtime.models import plain
from amr_sched.unified_runtime.spatiotemporal_planner import T6
from web import server


ROOT = Path(__file__).resolve().parents[1]


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _railway_run(jobs):
    request = server.RunRequest(
        layout='railway03_slp', n_agvs=24, n_tasks=jobs, model_preset='M2-Ext',
        traffic_planner_mode=T6, max_steps=10000, speed=180,
    )
    handle = server._new_unified(request, 'r1_c2_wire_gate', '2026-01-01T00:00:00Z')
    server._publish(handle)
    handle.session.step_to(9000)
    server._publish(handle)
    return handle


@pytest.fixture(scope='module')
def railway_run():
    return _railway_run(4)


@pytest.mark.parametrize('jobs', (4, 8, 20))
def test_railway_live_wire_size_and_consumer_fields(railway_run, jobs):
    handle = railway_run if jobs == 4 else _railway_run(jobs)
    wire = handle.now_frame()
    before = encode(wire)
    committed_before = encode(handle.committed.to_dict())
    payload = server._ws_frame_payload(wire)
    full_bytes = len(before.encode('utf-8'))
    slim_bytes = len(encode(payload).encode('utf-8'))
    message = server._ws_message(handle, wire)
    snapshot = server._ws_message(handle, wire, 'snapshot')
    message_bytes = len(message.encode('utf-8'))
    snapshot_bytes = len(snapshot.encode('utf-8'))
    print(f'\nrailway03_slp t={wire["sim_time_s"]} N=24 M2-Ext T6 jobs={jobs} full_bytes={full_bytes} '
          f'slim_bytes={slim_bytes} ws_frame_bytes={message_bytes} snapshot_bytes={snapshot_bytes} '
          f'ratio={full_bytes / slim_bytes:.4f} ws_frame_ratio={full_bytes / message_bytes:.4f}')
    assert wire['sim_time_s'] == 9000 and wire['n_agvs'] == 24 and wire['n_tasks'] == jobs
    assert wire['sim_time_s'] > handle.frames[0]['sim_time_s']
    assert wire['frame_seq'] > handle.frames[0]['frame_seq']
    if jobs == 4:
        assert max(message_bytes, snapshot_bytes) < 55000
        assert full_bytes / max(message_bytes, snapshot_bytes) > 10
    assert json.loads(message) == dict(payload, type='frame', snapshot_reset=False, cursor=wire['frame_seq'])
    assert json.loads(snapshot) == dict(payload, type='snapshot', snapshot_reset=False, cursor=wire['frame_seq'])
    assert payload['ws_projection_version'] == 2
    for key, value in wire.items():
        if key not in ('state', 'kpis', 'receipts', 'custody', 'carriers', 'lines'):
            assert payload[key] is value
    assert 'receipts' not in payload
    assert payload['kpis'] == {key: value for key, value in wire['kpis'].items() if key != 'subline_kitting'}
    assert 'coupled_lineage' not in payload['state']
    source_subline = wire['state']['subline_kitting']
    assert payload['state']['subline_kitting'] == dict(source_subline, sublines={
        name: {key: value for key, value in counts.items() if key != 'g4_operations'}
        for name, counts in source_subline['sublines'].items()
    })
    mes = payload['state']['mes_wms']
    source_mes = wire['state']['mes_wms']
    for key in ('workorders', 'inventory'):
        assert mes[key] is source_mes[key]
    source_summary = source_mes['summary']
    for key in ('conservation_ok', 'stockout_hold_count', 'replenishment_completed_count',
                'workorder_count', 'sku_count'):
        assert mes['summary'][key] == source_summary[key]
    assert mes['summary']['transaction_count'] == source_summary.get('transaction_count', len(source_mes['transactions']))
    rf = payload['state']['rf_mars']
    source_rf = wire['state']['rf_mars']
    assert 'events' not in rf
    assert 'stations' not in rf and wire['stations'] == source_rf['stations']
    for key, value in source_rf.items():
        # ``bottleneck_forecast`` is a ~3 KB analytic projection: v3.1.0 serves it from the
        # revision-pinned ``/api/bottleneck`` endpoint instead of the slim live frame.
        if key not in ('events', 'wagons', 'lines', 'traffic_audit', 'stations', 'reservations',
                       'event_time_accounting', 'bottleneck_forecast'):
            assert rf[key] is value
    if jobs == 8:
        assert source_rf['active_concurrent_agvs'] > 0
        assert any(resource.startswith(('group:', 'conflict:')) for resource in source_rf['reservations'])
        assert all(any(resource.startswith(prefix) for resource in rf['reservations'])
                   for prefix in ('lane:', 'node:', 'follow_gate:'))
    for resource, entries in source_rf['reservations'].items():
        if resource.startswith(('lane:', 'node:', 'follow_gate:')):
            assert rf['reservations'].get(resource, []) == [entry for entry in entries if entry[1] >= 8940]
    whole_line = wire['state']['whole_line']
    assert payload['state']['whole_line'] == {
        'active': True,
        'completed_wagons': len(whole_line['completed']),
        'active_wagons': sum(job['state'] != 'complete' for job in whole_line['jobs'].values()),
    }
    source_accounting = source_rf['event_time_accounting']
    for key in ('peak_traveling_agvs', 'peak_busy_agvs', 'waiting_reservation_s', 'reservation_wait_share'):
        assert rf['event_time_accounting'][key] == source_accounting[key]
    waits = {}
    for shift in source_accounting['selected_plan_incremental_shift_s']:
        resource = shift['resource']
        waits[resource] = waits.get(resource, 0.0) + shift['seconds']
    assert rf['event_time_accounting']['selected_plan_incremental_shift_s'] == [
        {'resource': resource, 'seconds': seconds} for resource, seconds in waits.items()
    ]
    assert encode(wire) == before
    assert encode(handle.committed.to_dict()) == committed_before
    if jobs == 4:
        timings = {}
        for label, value in [('full', wire), ('slim', payload)]:
            started = perf_counter()
            for _ in range(40):
                encode(value)
            timings[label] = (perf_counter() - started) * 1000 / 40
        print(f'railway03_slp jobs=4 serialization_ms={timings}')


def test_live_reservations_keep_active_future_and_boundary(railway_run):
    wire = deepcopy(railway_run.now_frame())
    rf = wire['state']['rf_mars']
    # Include a long-running lease whose start precedes the history window.
    entries = [[0, 8939, 'expired'], [0, 8940, 'boundary'], [0, 9100, 'active'],
               [9200, 9300, 'future']]
    motion_resources = ('lane:test', 'node:start', 'follow_gate:main:lane:test')
    rf['reservations'] = dict.fromkeys((*motion_resources, 'group:test', 'conflict:test'), entries)
    # Retain distinct RF stations and KPIs when the other copies differ.
    rf['stations'].append({'id': 'rf-only', 'busy_until_s': 9100})
    wire['kpis']['subline_kitting'] = {'different': True}
    projected = server._ws_frame_payload(wire)
    projected_rf = projected['state']['rf_mars']
    assert projected_rf['reservations'] == dict.fromkeys(motion_resources, entries[1:])
    assert projected_rf['reservations']['lane:test'][0] is entries[1]
    assert projected_rf['stations'] is rf['stations']
    assert projected['kpis'] is wire['kpis']
    assert rf['reservations'] == dict.fromkeys((*motion_resources, 'group:test', 'conflict:test'), entries)
    rf['reservations'] = {'group:test': entries}
    # The motion model tests whether the reservation map is nonempty.
    assert server._ws_frame_payload(wire)['state']['rf_mars']['reservations'] == {'group:test': entries[1:]}
    # Replay and deferred observation continue carrying their original evidence.
    for mode in ('OFFLINE_REPLAY', 'PHYSICAL_F3_DEFERRED'):
        replay = dict(wire, data_source=mode)
        assert server._ws_frame_payload(replay) == replay


def test_committed_http_projections_and_exports_remain_complete(railway_run, tmp_path, monkeypatch):
    handle = railway_run
    monkeypatch.setattr(server, 'RUNS', {handle.run_id: handle})
    monkeypatch.setattr(server, 'RUNS_DIR', tmp_path)
    monkeypatch.setattr(server, 'AUTO_DRIVE', False)
    frame = handle.committed
    wire = handle.now_frame()
    expected_gantt = projections.project_gantt(frame, frame.state_revision).to_dict()
    with TestClient(server.app) as client:
        params = {'session_id': handle.run_id, 'state_revision': frame.state_revision,
                  'frame_seq': frame.frame_seq}
        with client.websocket_connect(f'/ws?session_id={handle.run_id}&after_frame_seq=0') as socket:
            assert socket.receive_text() == server._ws_message(handle, wire)
        with client.websocket_connect(f'/ws?session_id={handle.run_id}') as socket:
            assert socket.receive_text() == server._ws_message(handle, wire, 'snapshot')
        gantt = client.get('/api/gantt', params=params)
        assert gantt.status_code == 200
        assert gantt.json() == expected_gantt
        custody = client.get('/api/custody', params=params)
        assert custody.status_code == 200
        assert custody.json()['data']['receipts'] == [plain(receipt) for receipt in frame.receipts]
        assert len(custody.json()['data']['custody']) == len(frame.custody)
        assert frame.receipts and wire['state']['rf_mars']['events']
        full_response = client.get(f'/api/runs/{handle.run_id}')
        assert full_response.status_code == 200
        full_frame = full_response.json()['frames'][-1]
        assert full_frame['receipts'] == wire['receipts']
        assert full_frame['state'] == wire['state']
        assert full_frame['kpis'] == wire['kpis']
        assert custody.json()['data']['coupled_lineage'] == wire['state']['coupled_lineage']
        replay = client.get(f'/api/runs/{handle.run_id}/replay', params={'limit': 5000}).json()
        assert replay['frames'] == handle.tape
        replay_request = server.RunRequest(mode='OFFLINE_REPLAY', replay_run_id=handle.run_id,
                                           layout='railway03_slp', n_agvs=24, n_tasks=4)
        recorded = server._new_unified(replay_request, 'r1_c2_replay_gate', '2026-01-01T00:00:00Z')
        recorded.session.step_to(9000)
        replay_wire = server._publish(recorded)
        assert replay_wire['receipts'] == wire['receipts']
        assert replay_wire['state']['rf_mars']['events'] == wire['state']['rf_mars']['events']
        audit = client.get(f'/api/runs/{handle.run_id}/audit_bundle').json()
        assert audit['receipts'] == wire['receipts']
        assert audit['custody'] == wire['custody']
    assert frame is handle.committed


def test_corridor_heatmap_reuses_same_frontier(railway_run, monkeypatch):
    handle = railway_run
    rf = handle.now_frame()['state']['rf_mars']
    handle.heatmap_cache_key = None
    calls = []
    original = server._build_corridor_wait_heatmap

    def build(h, state):
        calls.append(state['sim_time_s'])
        return original(h, state)

    monkeypatch.setattr(server, '_build_corridor_wait_heatmap', build)
    first = server._corridor_wait_heatmap(handle, rf)
    assert server._corridor_wait_heatmap(handle, rf) is first
    assert server._corridor_wait_heatmap(handle, dict(rf)) is first
    assert len(calls) == 1
    server._corridor_wait_heatmap(handle, dict(rf, sim_time_s=9001))
    assert len(calls) == 2


def test_live_serialization_is_shared_by_subscribers(railway_run, monkeypatch):
    handle = railway_run
    wire = handle.now_frame()
    first = server._ws_message(handle, wire)

    def unexpected(*args, **kwargs):
        raise AssertionError('A subscriber serialized an already published frame')

    monkeypatch.setattr(server.json, 'dumps', unexpected)
    assert server._ws_message(handle, wire) is first
    assert server._ws_message(handle, wire) is first


def test_blocked_socket_does_not_block_publication(railway_run, monkeypatch):
    handle = railway_run
    monkeypatch.setattr(server, 'RUNS', {handle.run_id: handle})

    async def exercise():
        entered = asyncio.Event()
        release = asyncio.Event()

        class SlowSocket:
            headers = {}
            query_params = {}

            async def accept(self):
                pass

            async def send_text(self, text):
                entered.set()
                await release.wait()

            async def receive(self):
                await release.wait()
                return {'type': 'websocket.disconnect'}

        task = asyncio.create_task(server.ws_endpoint(SlowSocket(), session_id=handle.run_id))
        try:
            await asyncio.wait_for(entered.wait(), timeout=1)
            wire = handle.now_frame()
            assert server._ws_message(handle, wire)
            # The writer remains available while the socket's send is suspended.
            async with asyncio.timeout(0.1):
                async with handle.writer:
                    assert handle.committed.sim_time_s == 9000
        finally:
            release.set()
            await asyncio.wait_for(task, timeout=2)

    asyncio.run(exercise())


def test_frontend_typecheck_and_production_build():
    env = dict(os.environ, NO_PROXY='127.0.0.1,localhost')
    frontend = ROOT / 'web' / 'frontend'
    for command in (['npx', 'tsc', '--noEmit'], ['npm', 'run', 'build']):
        executable = shutil.which(command[0])
        assert executable, f'{command[0]} is required for the frontend build gate'
        completed = subprocess.run([executable, *command[1:]], cwd=frontend, env=env,
                                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, encoding='utf-8', timeout=120)
        assert completed.returncode == 0, completed.stdout


def test_live_100agv_canvas_paint_latency_and_cache_hits(tmp_path):
    """Verify headless Chromium 100-AGV Workshop-F canvas paint timing and static cache reuse."""
    from Tests.test_unified_console_ui import console_server, sync_playwright

    with console_server(tmp_path / 'perf_runs') as (url, _), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(base_url=url, viewport={'width': 1440, 'height': 900})
            errors = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            page.add_init_script("localStorage.setItem('rf_mars_lang', 'en')")
            page.goto('/')
            page.wait_for_function("() => document.querySelector('#maturity-badge')?.textContent?.trim() === 'MV5'")
            page.locator('#execution-strategy').select_option('standard')
            page.locator('#fLayout').select_option('Workshop-F')
            page.wait_for_function("() => document.querySelector('#fleet-map')?.dataset.scenario === 'Workshop-F'")
            page.locator('#n_agvs').fill('100')
            page.locator('#n_tasks').fill('12')
            page.locator('#speed').fill('60')
            with page.expect_response(lambda r: r.url.endswith('/api/sessions')) as launched:
                page.locator('#start').click()
            assert launched.value.ok, launched.value.text()
            page.wait_for_function("() => Number(document.querySelector('#fleet-map')?.dataset.vehicles) === 100")
            # Let initial layout settle, then measure steady-state playback window.
            page.wait_for_timeout(800)
            before = page.evaluate("() => window.__AMR_CANVAS_PERF__")
            page.wait_for_timeout(1800)
            after = page.evaluate("() => window.__AMR_CANVAS_PERF__")
            assert before and after, (before, after)
            steady_hits = int(after['staticCacheHits']) - int(before['staticCacheHits'])
            steady_misses = int(after['staticCacheMisses']) - int(before['staticCacheMisses'])
            assert steady_hits >= 10, after
            assert steady_misses == 0, after
            assert float(after['paintMs']['avg']) < 3.0, after
            assert float(after['paintMs']['p95']) < 5.0, after
            assert float(after['fps']) >= 20.0, after
            assert not errors, errors
        finally:
            browser.close()
