"""Exercise the unified console against Uvicorn in real headless Microsoft Edge."""

import asyncio
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener, urlopen

import pytest
import uvicorn

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
except ImportError:  # pragma: no cover - optional browser dependency on headless Linux CI
    PlaywrightError = RuntimeError
    expect = sync_playwright = None

from amr_sched.unified_runtime.models import AssignedUnit, ObservationEnvelope
from tools.wheelset_scene.whole_line_runtime import whole_line_places
from web import server


@contextmanager
def console_server(runs_dir):
    """Serve an isolated run directory and join the server before releasing its port."""
    original = server.RUNS, server.RUNS_DIR, server.AUTO_DRIVE
    server.RUNS, server.RUNS_DIR, server.AUTO_DRIVE = {}, runs_dir, True
    ready = threading.Event()

    class ConsoleServer(uvicorn.Server):
        async def startup(self, sockets=None):
            self.loop = asyncio.get_running_loop()
            await super().startup(sockets=sockets)
            ready.set()

    service = ConsoleServer(uvicorn.Config(server.app, log_level='warning', timeout_graceful_shutdown=5,
                                          proxy_headers=False, ws='websockets-sansio'))
    try:
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
            thread = threading.Thread(target=service.run, kwargs={'sockets': [listener]})
            thread.start()
            try:
                assert ready.wait(10) and service.started
                yield f'http://127.0.0.1:{port}', service
            finally:
                service.should_exit = True
                thread.join(12)
                assert not thread.is_alive(), 'Uvicorn did not terminate'
        with socket.socket() as probe:
            assert probe.connect_ex(('127.0.0.1', port)) != 0, f'Loopback port {port} is still listening'
    finally:
        server.RUNS, server.RUNS_DIR, server.AUTO_DRIVE = original


def _label_boxes(page, node_count):
    """Check real DOM rectangles, reversible fit, and nonempty Canvas paint."""
    result = page.locator('#fleet-map').evaluate('''map => {
      const labels = [...map.querySelectorAll('.map-label:not([hidden])')].map(label => label.getBoundingClientRect());
      const collisions = labels.flatMap((a, i) => labels.slice(i + 1).filter(b =>
        a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top));
      const canvas = map.querySelector('canvas');
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      return { count: labels.length, collisions: collisions.length, nodes: +map.dataset.nodes,
               uniform: +map.dataset.scaleX === +map.dataset.scaleY && +map.dataset.scaleX > 0,
               painted: pixels.some((pixel, index) => index % 4 === 3 && pixel > 0) };
    }''')
    assert result['nodes'] == node_count
    assert result['painted'] and result['uniform'] and result['count'] > 0
    assert result['collisions'] == 0


def _verify_ui(page, service, screenshots=None):
    """Drive G1–G10 and M1–M8 through browser inputs and committed wire evidence."""
    requests, bad_responses, sockets, console_errors, page_errors = [], [], [], [], []
    page.on('request', lambda request: requests.append((request.method, urlsplit(request.url))))
    page.on('response', lambda response: bad_responses.append((response.status, response.url)) if response.status >= 400 else None)
    messages = []

    def track_socket(ws):
        sockets.append(ws)
        ws.on('framereceived', lambda raw: messages.append(json.loads(raw)))

    page.on('websocket', track_socket)
    page.on('console', lambda message: console_errors.append((message.text, message.location)) if message.type == 'error' else None)
    page.on('pageerror', lambda error: page_errors.append(str(error)))

    def capture(filename, reopen_bar=None):
        if screenshots:
            if reopen_bar is not None:
                drawer.get_by_role('button', name='Close', exact=True).click()
                page.locator('#lang-toggle').click()
                expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
                reopen_bar.click()
                expect(page.locator('#kitting-dag li')).not_to_have_count(0)
                page.wait_for_timeout(120)
                page.screenshot(path=screenshots / filename, full_page=False, animations='disabled')
                page.locator('#custody').get_by_role('button', name='关闭', exact=True).click()
                page.locator('#lang-toggle').click()
                expect(page.locator('html')).to_have_attribute('lang', 'en')
                reopen_bar.click()
                expect(drawer).to_be_visible()
            else:
                page.locator('#lang-toggle').click()
                expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
                page.wait_for_timeout(120)
                page.screenshot(path=screenshots / filename, full_page=False, animations='disabled')
                page.locator('#lang-toggle').click()
                expect(page.locator('html')).to_have_attribute('lang', 'en')
                page.wait_for_timeout(80)

    def status(session_id):
        response = page.request.get('/api/status', params={'session_id': session_id})
        assert response.ok, response.text()
        return response.json()

    def start():
        with page.expect_response(lambda response: urlsplit(response.url).path in {'/api/run', '/api/sessions'} and response.request.method == 'POST') as call:
            page.get_by_role('button', name='Start', exact=True).click()
        assert call.value.ok, call.value.text()
        return call.value.json()

    def badge(mode):
        source = page.get_by_role('status', name=mode, exact=True)
        expect(source).to_have_text(mode)
        expect(page.locator('#connection')).to_have_text('Socket connected')

    def pause():
        page.get_by_role('button', name='Pause', exact=True).click()
        expect(page.get_by_role('button', name='Resume', exact=True)).to_be_enabled()

    page.goto('/')
    # Verify Chinese-first default industrial UI, then switch to English via live toggle for full G1–G10 assertions
    expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
    expect(page.get_by_role('button', name='启动仿真', exact=True)).to_be_visible()
    page.locator('#lang-toggle').click()
    expect(page.locator('html')).to_have_attribute('lang', 'en')
    expect(page.get_by_role('button', name='Start', exact=True)).to_be_visible()
    canvas = page.locator('#fleet-map')
    fleet = page.get_by_role('spinbutton', name='AGVs', exact=True)
    expect(fleet).to_have_attribute('max', '24')
    expect(fleet).to_have_attribute('min', '1')
    expect(page.locator('[max="12"]')).to_have_count(0)
    expect(canvas).to_have_attribute('data-nodes', '88')
    layout = page.get_by_label('Layout', exact=True)
    model_preset = page.get_by_label('Model Operational Preset', exact=True)
    scenarios = ['railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2']
    for scenario in scenarios:
        layout.select_option(scenario)
        expect(canvas).to_have_attribute('data-scenario', scenario)
        if scenario.startswith('railway'):
            expect(model_preset).to_have_value('M2-Std')
    layout.select_option('MAP01_v2')
    # Exercise the explicit SERIAL_MATCHED setting in this scenario.
    model_preset.select_option('M2-Std')
    expect(canvas).to_have_attribute('data-scenario', 'MAP01_v2')
    fleet.fill('201')
    page.get_by_role('button', name='Start', exact=True).click()
    assert fleet.evaluate('(input) => input.validity.rangeOverflow')
    assert not any(method == 'POST' and url.path == '/api/run' for method, url in requests)
    fleet.fill('128')
    page.get_by_label('L4 Rolling horizon', exact=True).select_option('CA-SG-LADP')
    expect(page.locator('#algorithms select')).to_have_count(1)
    page.locator('#execution-strategy').select_option('standard')
    page.get_by_label('Kitting', exact=True).select_option('SERIAL_MATCHED')
    page.get_by_label('Shift preset', exact=True).select_option('8')
    run = start()
    sid = run['session_id']
    assert run['frame']['n_agvs'] == 128
    badge('SIMULATION_LIVE')
    expect(canvas).to_have_attribute('data-vehicles', '128')
    expect(page.locator('#active-shift')).to_have_text('8h active shift')
    page.wait_for_function('() => +(document.querySelector("#cursor")?.textContent?.match(/Frame\\s+(\\d+)/)?.[1] ?? 0) > 0')
    pause()
    first = status(sid)
    assert len(server.RUNS) == 1
    assert first['sim_time_s'] > 0
    providers = {entry['provider_id']: entry for entry in first['algorithms']}
    for row in page.locator('.alg-row').all():
        selected = (row.locator('select').input_value() if row.locator('select').count() else row.get_by_role('status').inner_text())
        provider = providers[selected]
        expect(row.locator('strong')).to_have_text(selected)
        expect(row.locator('.backend')).to_contain_text(provider['backend'])
        expect(row.locator('.equiv-tier')).to_contain_text(provider['equivalence_tier'])
        expect(row.locator('.fallback')).to_have_text(provider['fallback_reason'] or 'Fallback reason: N/A')
    expect(page.locator('#reservation-backend')).to_contain_text(providers['rf_mars_guarded_reservations']['backend'])
    rolling = page.get_by_label('L4 Rolling horizon', exact=True)
    rolling.select_option('Plan_RHO')
    expect(page.locator('[data-role="L4"] strong')).to_have_text('CA-SG-LADP')
    rolling.select_option('CA-SG-LADP')
    page.get_by_role('button', name='Compare at current revision').click()
    expect(page.locator('#capex-result')).to_contain_text('Insufficient completed bay service or wagon tour observations')
    assert status(sid) == first
    expect(page.locator('#gantt-pin')).to_have_text(f"Revision {first['state_revision']}")
    bar_counts = Counter(page.locator('.bar').evaluate_all('(bars) => bars.map(b => [b.dataset.job,b.dataset.start,b.dataset.end].join())'))

    async def drop_connection():
        """Close the active ASGI transport to exercise real reconnect handling."""
        for connection in tuple(service.server_state.connections):
            if (getattr(connection, 'scope', None) or {}).get('type') == 'websocket':
                connection.transport.close()

    asyncio.run_coroutine_threadsafe(drop_connection(), service.loop).result(5)
    expect(page.locator('#connection')).to_have_text('Socket stale')
    badge('SIMULATION_LIVE')
    expect(page.locator('#gantt-pin')).to_have_text(f"Revision {first['state_revision']}")
    assert bar_counts == Counter(page.locator('.bar').evaluate_all('(bars) => bars.map(b => [b.dataset.job,b.dataset.start,b.dataset.end].join())'))
    assert parse_qs(urlsplit(sockets[-1].url).query) == {'session_id': [sid], 'after_frame_seq': [str(first['frame_seq'])]}
    assert len(server.RUNS) == 1 and status(sid) == first
    page.get_by_role('button', name='Resume', exact=True).click()
    expect(page.locator('#lifecycle')).to_have_text(f'running · {sid}')
    page.wait_for_function('(revision) => +document.querySelector("#cursor").textContent.split("Revision ")[1] > revision', arg=first['state_revision'])
    assert len(server.RUNS) == 1

    for button in ['Fit', 'Detail zoom']:
        page.get_by_role('button', name=button, exact=True).click()
        _label_boxes(page, 86)
    page.get_by_role('button', name='Fit', exact=True).click()
    hidden = canvas.locator('.node-hit[data-label-visible="false"]:not([hidden])').first
    node = hidden.get_attribute('data-node-id')
    hidden.click()
    expect(page.locator('#node-details')).to_contain_text(node)
    node_hit = canvas.locator(f'.node-hit[data-node-id="{node}"]')
    node_hit.focus()
    node_hit.press('Enter')
    expect(node_hit).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('[data-lane="rf-line"]')).to_have_count(4)
    expect(page.locator('[data-lane="whole-stage"]')).to_have_count(18)
    page.wait_for_function('() => +document.querySelector(".axis .track")?.dataset.end >= 37')
    if screenshots:
        page.wait_for_function('() => +document.querySelector(".axis .track")?.dataset.end >= 1200')
    done_storage = page.locator('[data-lane="whole-stage"]').last.locator('.bar[data-status="completed"]').first
    expect(done_storage).to_be_visible(timeout=60_000)
    coupled_job = done_storage.get_attribute('data-job')
    assert coupled_job and coupled_job.startswith('WS-W'), coupled_job
    page.wait_for_function(
        '(job) => document.querySelectorAll(`[data-lane="whole_line-transport"] .bar[data-job="${job}"][data-status="completed"]`).length >= 18',
        arg=coupled_job,
        timeout=60_000,
    )
    # The storage device bar completes at revision R, but DeliveryReceipt is only
    # committed when the storage-unload observation lands on a later keyframe.
    # Wait for the Gantt projection's clock to pass that transaction before
    # clicking, otherwise the revision-pinned drawer legitimately cannot show it.
    storage_end = float(done_storage.get_attribute('data-end'))
    page.wait_for_function(
        '(end) => +document.querySelector(".axis .track")?.dataset.end >= end + 12',
        arg=storage_end,
        timeout=60_000,
    )
    transport = page.locator(f'[data-lane="whole_line-transport"] .bar[data-job="{coupled_job}"][data-status="completed"]').first
    expect(transport).to_be_visible(timeout=60_000)
    axis_end = page.locator('.axis .track').get_attribute('data-end')
    assert 0 <= float(transport.get_attribute('data-start')) <= float(axis_end)
    wagon_num = coupled_job.removeprefix('WS-W')
    transport.click()
    drawer = page.get_by_role('dialog', name='Kitting & custody')
    expect(drawer).to_be_visible()
    expect(drawer.locator('#kitting-dag li')).not_to_have_count(0)
    expect(drawer.locator('#custody-pin')).to_contain_text('Carrier ')
    expect(drawer.locator('#custody-body')).to_contain_text('Holder history')
    expect(drawer.locator('#custody-body')).to_contain_text('SERIAL_MATCHED')
    expect(drawer.locator('#custody-body')).to_contain_text(f'Assigned serial · SN-W{wagon_num}-WS | Actual serial · SN-W{wagon_num}-WS')
    stages = ['TaskRelease', 'RouteRequest', 'Claim', 'MotionGrant', 'MotionReceipt', 'RouteReceipt', 'DeliveryReceipt']
    expect(drawer.locator('.receipts li[data-stage="DeliveryReceipt"]').first).to_be_visible(timeout=10_000)
    receipts = drawer.locator('.receipts li').evaluate_all('(rows) => rows.map(row => row.dataset)')
    by_id = {row['receipt']: row for row in receipts}
    receipt = next(row for row in receipts if row['stage'] == 'DeliveryReceipt')
    chain = []
    while receipt:
        chain.append(receipt['stage'])
        receipt = by_id[receipt['parent']] if receipt['parent'] else None
    assert chain == stages[::-1]
    drawer.get_by_role('link', name='Parent receipt · TaskRelease').first.click()
    expect(drawer.locator('#receipt-0')).to_be_focused()
    capture('e6_console_gantt_custody.png', reopen_bar=transport)
    drawer.get_by_role('button', name='Close', exact=True).click()

    pause()
    capture('e6_console_workshop_128agv.png')

    async def observe_wrong_serial():
        """Submit valid simulated dock evidence carrying an ineligible serial."""
        handle = server.RUNS[sid]
        async with handle.writer:
            session = handle.session
            now = session.latest_frame.sim_time_s
            job = 'wheelset-mismatch'
            places = whole_line_places()
            observation = dict(entity=job, xyz=places[0].target, velocity=(0, 0, 0), omega=0,
                               probe=0, probe_velocity=0, time_s=now)
            session.admit_whole_line(job, now, observation=observation, expected_serial='WS-001',
                                     assigned_unit=AssignedUnit(job, 'WS-001'))
            frame = session.step_to(now)
            server._publish(handle)
            command = next(item for item in frame.state['whole_line']['pending_commands'] if item['job_id'] == job)
            target = next(place.target for place in places if place.id == command['stage_id'])
            at = now + 0.5
            session.submit_observation(ObservationEnvelope(
                source_id='e6_simulated_serial_scan', seq=0, sim_time_s=at, job_id=job,
                state_revision=command['state_revision'], stage_id=command['stage_id'], carrier_id=command['carrier_id'],
                bay_id=command['bay_id'], command_id=command['id'], unit_id=job, serial_no='WS-002',
                evidence={**observation, 'xyz': target, 'time_s': at},
            ))
            committed = session.step_to(at)
            assert frame.receipts == committed.receipts
            assert frame.state['whole_line']['bay_reservations'] == committed.state['whole_line']['bay_reservations']
            before = next(piece for piece in frame.custody if piece['workpiece_id'] == job)
            after = next(piece for piece in committed.custody if piece['workpiece_id'] == job)
            assert before['current_holder'] == after['current_holder']
            assert after['rejected_serial'] == 'WS-002'
            return server._publish(handle)

    committed = asyncio.run_coroutine_threadsafe(observe_wrong_serial(), service.loop).result(10)
    expect(page.locator('#gantt-pin')).to_have_text(f"Revision {committed['state_revision']}")
    pending = page.locator('.bar[data-job="wheelset-mismatch"][data-status="active"]').first
    expect(pending).to_be_visible()
    pending.click()
    expect(drawer.locator('#custody-body')).to_contain_text('Serial mismatch · Rejected observation WS-002')
    expect(drawer.locator('#custody-body')).to_contain_text('Assigned serial · WS-001 | Actual serial · WS-001')
    expect(drawer.locator('#custody-pin')).to_contain_text('Bay ')
    expect(drawer.locator('[data-stage="MotionReceipt"]')).to_have_count(0)
    drawer.get_by_role('button', name='Close', exact=True).click()

    # Verify v2.2.1 Map Audit Drawer, unified live order/urgent/fault controls, and audit bundle export
    page.locator('#open-map-audit').click()
    expect(page.locator('#map-audit-drawer')).to_be_visible()
    expect(page.locator('#map-audit-verdict')).to_contain_text('VALID')
    page.locator('#map-audit-drawer').get_by_role('button', name='Close', exact=True).click()

    page.locator('#legacy-actions summary').click()
    page.get_by_role('button', name='Order at selected node').click()
    expect(page.locator('#control-error')).to_contain_text('Order accepted')
    page.get_by_role('button', name='Insert urgent transport').click()
    expect(page.locator('#control-error')).to_contain_text('Urgent transport accepted')
    page.locator('#legacy-actions summary').click()
    page.locator('#fault-panel summary').click()
    page.locator('#fault-serial').click()
    expect(page.locator('#control-error')).to_contain_text('Fault wrong_serial applied')
    expect(page.locator('#export-audit')).to_be_visible()

    expect(page.locator('[data-metric="working_hours"]')).not_to_have_text('N/A')
    expect(page.locator('[data-metric="takt_s_per_wagon"]')).not_to_have_text('N/A')
    for preset, scenario, count in [(16, 'wheelset_workshop_v2', 163), (20, 'railway03_slp', 88), (24, 'MAP01_v2', None)]:
        layout.select_option(scenario)
        fleet.fill('16')
        page.get_by_label('Kitting', exact=True).select_option('INTERCHANGEABLE_POOL')
        page.get_by_label('Shift preset', exact=True).select_option(str(preset))
        current = start()
        assert status(current['session_id'])['shift_hours'] == preset
        expect(page.locator('#active-shift')).to_have_text(f'{preset}h active shift')
        if count:
            if preset == 20 and not current['map']['source_paths']:
                count = 12  # Built-in railway03 spine and six dock spurs.
            expect(canvas).to_have_attribute('data-nodes', str(count))
            if preset == 16 or current['map']['source_paths']:
                assert int(canvas.get_attribute('data-obstacles')) > 0
            _label_boxes(page, count)
            page.get_by_role('button', name='Detail zoom', exact=True).click()
            _label_boxes(page, count)
            page.get_by_role('button', name='Fit', exact=True).click()
            if preset == 16 or current['map']['source_paths']:
                hidden_target = canvas.locator('.node-hit[data-label-visible="false"]:not([hidden])').first
                hidden_id = hidden_target.get_attribute('data-node-id')
                hidden_target.click()
                expect(page.locator('#node-details')).to_contain_text(hidden_id)
            _label_boxes(page, count)
        if preset == 16:
            expect(page.locator('#map-meta')).to_contain_text('258 × 72 m')
            capture('e6_console_map02_v2.png')

    page.get_by_role('spinbutton', name='Wagons / tasks').fill('64')
    page.get_by_role('spinbutton', name='Speed (sim s/s)').fill('50000')
    if page.locator('#advanced-run-options').get_attribute('open') is None:
        page.locator('#advanced-run-options summary').click()
    page.get_by_role('spinbutton', name='Horizon (s)').fill('1200')
    layout.select_option('MAP01_v2')
    # Use custom settings for the negative-slack and CAPEX fixtures.
    model_preset.select_option('M2-Std')
    risk = start()
    expect(page.locator('#lifecycle')).to_have_text(f"finished · {risk['session_id']}", timeout=45_000)
    expect(page.locator('#queue-slack')).to_contain_text('Negative queue slack')
    expect(page.locator('[data-metric="critical_path"]')).not_to_have_text('N/A')

    page.get_by_role('spinbutton', name='Wagons / tasks').fill('1')
    page.get_by_role('spinbutton', name='Horizon (s)').fill('4600')
    sized = start()
    sized_id = sized['session_id']
    expect(page.locator('#lifecycle')).to_have_text(f'finished · {sized_id}', timeout=45_000)
    before_capex = status(sized_id)
    for field, value in [('Added bays', '3'), ('Added AGVs', '2'), ('Cost per bay', '1200'), ('Cost per AGV', '500')]:
        page.get_by_role('spinbutton', name=field, exact=True).fill(value)
    with page.expect_response(lambda response: '/api/bottleneck?' in response.url) as comparison:
        page.get_by_role('button', name='Compare at current revision').click()
    assert comparison.value.ok, comparison.value.text()
    model = comparison.value.json()
    expect(page.locator('#capex-result')).to_have_attribute('data-revision', str(before_capex['state_revision']))
    expect(page.get_by_role('row').filter(has_text='Bay option (+3)')).to_contain_text('3600.00')
    expect(page.get_by_role('row').filter(has_text='Fleet option (+2)')).to_contain_text('1000.00')
    options = model['data']['comparison']
    assert options['bay_addition']['delta'] > options['fleet_only']['delta'] == 0
    assert options['bay_addition']['bottleneck'] != model['data']['baseline']['bottleneck']
    expect(page.get_by_role('row').filter(has_text='Baseline')).to_contain_text(f"{options['baseline_capacity']:.2f}")
    assert status(sized_id) == before_capex and before_capex['n_agvs'] == 16
    expect(page.locator('[data-metric="working_hours"]')).to_have_text('1.278')
    expect(page.locator('[data-metric="takt_s_per_wagon"]')).to_have_text('92.0')
    expect(page.locator('[data-metric="throughput_per_working_hour"]')).to_have_text('0.78')
    expect(page.locator('[data-lane="rf-line"] .bar[data-status="completed"]')).to_have_count(4)
    expect(page.locator('[data-lane="whole-stage"] .bar[data-status="completed"]').first).to_be_visible()

    page.get_by_role('button', name='Replay recording').click()
    badge('OFFLINE_REPLAY')
    expect(page.locator('#cursor')).to_contain_text('Replay cursor')
    with page.expect_response(lambda response: response.url.endswith('/api/run')) as deferred:
        page.get_by_role('button', name='F3 telemetry').click()
    deferred_id = deferred.value.json()['session_id']
    badge('PHYSICAL_F3_DEFERRED')
    expect(page.locator('#freshness')).to_contain_text('Actuation disabled')

    async def submit_deferred_pose():
        """Commit an explicitly stale, synthetic bridge observation without actuation."""
        handle = server.RUNS[deferred_id]
        async with handle.writer:
            frame = handle.session.latest_frame
            now = frame.sim_time_s
            handle.session.submit_observation(ObservationEnvelope(
                source_id='e6_bridge_fixture', seq=0, sim_time_s=now,
                state_revision=frame.state_revision, job_id='telemetry:test-carrier', stage_id='bridge_pose',
                evidence={'x': 60, 'y': 20, 'stale': True, 'channel': 'synthetic_fixture'},
            ))
            handle.session.step_to(now)
            server._publish(handle)

    asyncio.run_coroutine_threadsafe(submit_deferred_pose(), service.loop).result(10)
    expect(page.locator('#freshness')).to_contain_text('stale input')
    expect(canvas).to_have_attribute('data-vehicles', '1')
    assert status(deferred_id)['actuation_enabled'] is False
    expect(page.locator('[data-metric="utilization"]')).to_have_text('N/A')
    page.get_by_role('button', name='Return to simulation').click()
    badge('SIMULATION_LIVE')
    legacy_response = page.request.post('/api/run', data=dict(layout='workshop', n_agvs=6, n_tasks=8, max_steps=60000, speed=1))
    assert legacy_response.ok, legacy_response.text()
    legacy_id = legacy_response.json()['run_id']
    assert page.request.get('/api/map?layout=workshop').ok
    assert page.request.post(f'/api/pause?run_id={legacy_id}').ok
    order = page.request.post(f'/api/order?run_id={legacy_id}', data={'station': 'W_BODY'})
    assert order.ok, order.text()
    urgent = page.request.post(f'/api/urgent?run_id={legacy_id}', data={'pickup': 'IN', 'dropoff': 'W_BODY'})
    assert urgent.ok, urgent.text()
    assert page.request.post(f'/api/stop?run_id={legacy_id}').ok
    assert page.request.get(f'/api/runs/{legacy_id}/export?kind=tasks').ok
    assert not {url.path for method, url in requests if method == 'GET' and url.path in {'/api/live', '/api/runs'}}
    assert all(urlsplit(ws.url).path == '/ws' for ws in sockets)
    assert all(ws.is_closed() for ws in sockets[:-1])
    assert not sockets[-1].is_closed()
    assert all(url.hostname == '127.0.0.1' for _, url in requests)
    assert not console_errors and not page_errors, (console_errors, page_errors, bad_responses)


def exercise_console(runs_dir, screenshots=None):
    """Run the browser acceptance and optionally capture release screenshots."""
    original_proxy = os.environ.get('NO_PROXY')
    os.environ['NO_PROXY'] = '127.0.0.1,localhost'
    try:
        with console_server(runs_dir) as (url, service), sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(base_url=url, viewport={'width': 1560, 'height': 1120})
                if screenshots:
                    print(f'Capturing in Edge {browser.version} at {url}')
                _verify_ui(page, service, screenshots)
            finally:
                browser.close()
    finally:
        if original_proxy is None:
            del os.environ['NO_PROXY']
        else:
            os.environ['NO_PROXY'] = original_proxy


def test_unified_console_ui(tmp_path):
    """Verify UI behavior with artifacts isolated in pytest's temporary directory."""
    if sync_playwright is None:
        pytest.skip('playwright is not installed in this environment')
    try:
        exercise_console(tmp_path)
    except PlaywrightError as exc:
        msg = str(exc).lower()
        if 'executable' in msg or 'msedge' in msg or 'browser' in msg and 'install' in msg:
            pytest.skip(f'msedge Playwright channel unavailable: {exc}')
        raise



def exercise_v2100_workbench(runs_dir, screenshots=None):
    """Verify the new workbench views through a real loopback browser session."""
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with console_server(runs_dir) as (url, _), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(base_url=url, viewport={'width': 1560, 'height': 1120}, locale='en-US')
            console_errors, page_errors = [], []
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)
            page.on('pageerror', lambda error: page_errors.append(str(error)))
            page.add_init_script("localStorage.setItem('rf_mars_lang', 'en')")
            page.goto('/')

            def capture(name):
                if screenshots:
                    page.screenshot(path=screenshots / name, animations='disabled')

            expect(page.get_by_text('v4.1.0', exact=True)).to_be_visible()
            variant = page.locator('#execution-strategy')
            expect(variant).to_have_value('a0_core_sched')
            online = page.get_by_role('checkbox', name='Online Rolling CRC-LNS', exact=True)
            recovery = page.get_by_role('checkbox', name='Selective Dynamic Recovery', exact=True)
            expect(online).not_to_be_checked()
            expect(recovery).not_to_be_checked()
            page.get_by_role('button', name='Engineering Studio', exact=True).click()
            page.get_by_role('button', name='A2 · Co-Design Studio', exact=True).click()
            studio = page.locator('#codesign-studio')
            table = studio.get_by_role('table', name='Analytical structural bounds')
            expect(table.get_by_role('row')).to_have_count(5, timeout=20_000)
            expect(table.get_by_role('row').filter(has_text='L0_frozen')).to_contain_text('51.31')
            table.get_by_role('button', name='Twin arterials L3_twin_arterial').click()
            expect(studio.get_by_role('heading', name='Top structural chokes · Twin arterials')).to_be_visible()
            frontier = studio.get_by_role('table', name='CAPEX Pareto frontier')
            expect(frontier).to_be_visible()
            if (server.V2100_EVIDENCE / 'w1_layout_codesign.json').is_file():
                expect(studio.get_by_role('table', name='Verified W1 empirical results')).to_contain_text('157.50')
            capture('02_en_codesign_studio.png')
            studio.get_by_role('button', name='Apply in What-If Run').click()
            expect(page.get_by_label('Layout', exact=True)).to_have_value('railway03_slp')
            expect(variant).to_have_value('a2_codesign')
            online.check()
            recovery.check()
            page.get_by_role('spinbutton', name='Wagons / tasks').fill('2')
            with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as launch:
                page.get_by_role('button', name='Start', exact=True).click()
            assert launch.value.ok, launch.value.text()
            for key, value in dict(layout_variant='L3_twin_arterial', enable_online_crc_lns=True,
                                   enable_dynamic_recovery=True).items():
                assert launch.value.json()['frame'][key] == value
            expect(page.locator('#connection')).to_have_text('Socket connected')
            expect(page.locator('#research-run-audit')).to_contain_text('Max replan (ms)')
            expect(page.locator('#research-run-audit')).to_contain_text('Rework activations')
            page.get_by_role('button', name='Pause', exact=True).click()
            expect(page.locator('#lifecycle')).to_contain_text('paused')
            capture('01_en_overview.png')

            page.get_by_role('button', name='Analytics & Benchmarking', exact=True).click()
            hil = page.locator('#hil-loop')
            expect(hil).to_contain_text('HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT')
            expect(hil).to_contain_text('actuation_enabled = false')
            expect(hil.get_by_label('HIL drill', exact=True)).to_have_value('nominal')
            expect(hil.get_by_label('Twin worker', exact=True)).to_have_value('thread')
            with page.expect_response(lambda response: response.url.endswith('/run_twin_demo')) as demo:
                hil.get_by_role('button', name='Run Closed-Loop HIL Drill').click()
            assert demo.value.ok, demo.value.text()
            telemetry = demo.value.json()
            expect(hil.locator('#hil-verdict')).to_contain_text('Passed')
            expect(hil.get_by_role('definition').filter(has_text=str(telemetry['pose_samples']))).to_have_count(1)
            expect(hil).to_contain_text('WMS custody')
            capture('03_en_hil_panel.png')
            page.locator('#lang-toggle').click()
            expect(hil.get_by_role('button', name='运行 HIL 闭环演练')).to_be_visible()
            expect(hil.get_by_label('HIL 演练', exact=True)).to_be_visible()
            page.get_by_role('button', name='工业工程工作台', exact=True).click()
            page.get_by_role('button', name='A2 · 布局协同设计工作台', exact=True).click()
            expect(studio.get_by_role('table', name='解析结构上界')).to_be_visible(timeout=20_000)
            page.get_by_role('button', name='总览', exact=True).click()
            expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
            expect(page.locator('#execution-strategy')).to_have_value('a2_codesign')
            expect(page.locator('#research-run-audit')).to_contain_text('返修激活次数')
            capture('04_zh_overview.png')
            assert not console_errors and not page_errors, (console_errors, page_errors)
        finally:
            browser.close()
    return len(console_errors), len(page_errors)


def test_v2100_workbench(tmp_path):
    if sync_playwright is None:
        pytest.skip('playwright is not installed in this environment')
    try:
        exercise_v2100_workbench(tmp_path)
    except PlaywrightError as exc:
        if 'executable' in str(exc).lower() or 'msedge' in str(exc).lower():
            pytest.skip(f'msedge Playwright channel unavailable: {exc}')
        raise



@contextmanager
def onboarding_server(work_dir):
    """Run the built app in a separate Uvicorn process with isolated registry and history."""
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ, AMR_WEB_RUNS_DIR=str(work_dir / 'runs'), AMR_CUSTOM_MAPS_DIR=str(work_dir / 'maps'),
               NO_PROXY='127.0.0.1,localhost')
    windows = os.name == 'nt'
    process = subprocess.Popen(
        [sys.executable, '-B', '-m', 'uvicorn', 'web.server:app', '--host', '127.0.0.1', '--port', str(port),
         '--no-access-log', '--ws', 'websockets-sansio'], cwd=server.ROOT, env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0,
    )
    try:
        opener = build_opener(ProxyHandler({}))
        until = time.monotonic() + 45
        while time.monotonic() < until and process.poll() is None:
            try:
                with opener.open(f'{url}/', timeout=1.0):
                    break
            except OSError:
                time.sleep(.2)
        else:
            raise AssertionError(f'Uvicorn failed to start on {url} (return code {process.poll()})')
        yield url
    finally:
        if process.poll() is None:
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT if windows else signal.SIGTERM)
                process.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                process.terminate()
                process.wait(timeout=8)
        with socket.socket() as probe:
            assert probe.connect_ex(('127.0.0.1', port)) != 0


def exercise_v2110_onboarding(work_dir, screenshots=None):
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with onboarding_server(work_dir) as url, sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
        except PlaywrightError:
            browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(base_url=url, viewport={'width': 1600, 'height': 1080}, device_scale_factor=1.5)
            console_errors, page_errors, bad_responses, failed_requests = [], [], [], []
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)
            page.on('pageerror', lambda error: page_errors.append(str(error)))
            page.on('response', lambda response: bad_responses.append((response.status, response.url)) if response.status >= 400 else None)
            page.on('requestfailed', lambda request: failed_requests.append((request.failure, request.url)))
            page.add_init_script("localStorage.setItem('rf_mars_lang', 'en')")

            def capture(name):
                if screenshots:
                    page.screenshot(path=screenshots / name, animations='disabled')

            page.goto('/')
            expect(page.get_by_text('v4.1.0', exact=True)).to_be_visible()
            layout = page.locator('#fLayout')
            expect(layout.locator('optgroup')).to_have_count(1)
            expect(layout.locator('option')).to_have_count(4)
            expect(page.locator('#maturity-badge')).to_have_text('MV5')
            expect(page.locator('#authority-badge')).to_have_attribute('data-authority', 'A0_FIXED_STRICT')
            strategy = page.locator('#execution-strategy')
            strategy.select_option('a1_traffic_org')
            expect(strategy).to_have_value('a1_traffic_org')
            strategy.select_option('a0_convoy')
            expect(strategy).to_have_value('a0_convoy')
            strategy.select_option('standard')
            with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as launch:
                page.get_by_role('button', name='Start', exact=True).click()
            assert launch.value.ok, launch.value.text()
            expect(page.locator('#connection')).to_have_text('Socket connected')
            page.get_by_role('button', name='Pause', exact=True).click()
            expect(page.locator('#lifecycle')).to_contain_text('paused')
            capture('en_main_v2110.png')

            page.get_by_role('button', name='Workshop Studio', exact=True).click()
            panel = page.locator('#map-onboarding')
            expect(panel.locator('#ab-canvas [data-node]').first).to_be_visible()
            panel.get_by_role('button', name='Load Fleet Template (MV3)', exact=True).click()
            expect(panel.get_by_label('Target tier')).to_have_value('FLEET_MAP')
            expect(panel.get_by_label('Map JSON')).to_have_value(re.compile('sample_fleet_depot'))
            with page.expect_response(lambda response: response.url.endswith('/api/maps/register')) as registered:
                panel.get_by_role('button', name='Validate & Register').click()
            assert registered.value.ok, registered.value.text()
            expect(panel.locator('#map-registration-result')).to_contain_text('MV3')
            expect(panel.locator('#map-registration-result')).to_contain_text('Unreachable OD pairs')
            expect(panel.locator('#map-registration-result')).to_contain_text('Missing safety metadata')
            panel.get_by_role('button', name='Select', exact=True).click()
            expect(page.locator('#maturity-badge')).to_have_text('MV3')
            expect(panel.locator('#ab-canvas [data-node]')).to_have_count(5)
            panel.get_by_label('Jobs per wagon (q)', exact=True).fill('2')
            panel.get_by_label('Authority', exact=True).select_option('A1_FIXED_TRAFFIC_ORG')
            with page.expect_response(lambda response: response.url.endswith('/capacity')) as capacity:
                panel.get_by_role('button', name='Compute U1 / U2').click()
            assert capacity.value.ok, capacity.value.text()
            value = capacity.value.json()
            assert value['U1'] >= value['U2'] > 0 and value['daily_wagon_feasibility']['q_max'] > 0
            expect(panel.locator('#capacity-result [data-metric=U2]')).to_be_visible()
            canvas = panel.locator('#ab-canvas')
            canvas.get_by_role('button', name='A', exact=True).click()
            canvas.get_by_role('button', name='B', exact=True).click()
            expect(panel.get_by_label('Start A', exact=True)).to_have_value('A')
            expect(panel.get_by_label('Goal B', exact=True)).to_have_value('B')
            with page.expect_response(lambda response: response.url.endswith('/route_ab')) as compared:
                panel.get_by_role('button', name='Compare T0 / T3 / T6').click()
            assert compared.value.ok and compared.value.json()['actuation_enabled'] is False
            expect(canvas.locator('[data-planner]')).to_have_count(3)
            expect(panel.locator('#ab-metrics')).to_contain_text('T6_sgm_memir')
            expect(panel).to_contain_text('HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT')
            expect(panel).to_contain_text('actuation_enabled=false')
            capture('en_onboarding_ab.png')

            page.locator('#lang-toggle').click()
            expect(page.locator('html')).to_have_attribute('lang', 'zh-CN')
            expect(panel.get_by_role('heading', name='自定义地图导入')).to_be_visible()
            expect(panel.get_by_role('button', name='比较 T0 / T3 / T6')).to_be_visible()
            capture('zh_onboarding_ab.png')
            page.get_by_role('button', name='总览', exact=True).click()
            expect(page.get_by_role('button', name='启动仿真', exact=True)).to_be_visible()
            capture('zh_main_v2110.png')
            page.locator('#lang-toggle').click()
            expect(page.locator('html')).to_have_attribute('lang', 'en')
            assert not (console_errors or page_errors or bad_responses or failed_requests), (
                console_errors, page_errors, bad_responses, failed_requests)
            return dict(browser=browser.version, console_errors=len(console_errors), page_errors=len(page_errors),
                        http_errors=len(bad_responses), failed_requests=len(failed_requests))
        finally:
            browser.close()


def test_v2110_map_onboarding(tmp_path):
    if sync_playwright is None:
        pytest.skip('playwright is not installed in this environment')
    try:
        exercise_v2110_onboarding(tmp_path)
    except PlaywrightError as exc:
        if 'executable' in str(exc).lower() or 'browser' in str(exc).lower() and 'install' in str(exc).lower():
            pytest.skip(f'Chromium unavailable: {exc}')
        raise
