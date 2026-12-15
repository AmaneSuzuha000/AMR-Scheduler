"""Verify v2.13.0 decisions, guided console workflows, and blind custody."""

from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

from Tests.test_unified_console_ui import PlaywrightError, console_server, expect, sync_playwright
from Tests.test_unified_web_api import advance, client, launch  # noqa: F401
from amr_sched.unified_runtime import ie_workbench
from amr_sched.unified_runtime.authority import ThreeLayerFingerprint
from amr_sched.unified_runtime.ie_workbench import SCHEMA, analyze_ie_decision, canonical_sha256, render_ie_decision_markdown
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY
from amr_sched.unified_runtime.scenario_loader import load_scenario
from web import server


@pytest.mark.parametrize(('name', 'maturity', 'slots', 'cap', 'candidates'), [
    ('railway03_slp', 'MV5', 24, 24, [12, 19, 20, 24, 25]),
    ('railway01', 'MV3', 2, 2, [1, 2, 19]),
    ('railway02', 'MV2', 0, 0, [1, 24]),
    ('Workshop-F', 'MV5', 128, 128, [100, 116, 117]),
])
def test_ie_map_decisions(name, maturity, slots, cap, candidates):
    """Use immutable authored maps and retain the strict-A0 fleet limits."""
    spec = load_scenario(name)
    fingerprint = ThreeLayerFingerprint.from_scenario(spec)
    report = analyze_ie_decision(spec, fleet_candidates=candidates)
    assert report['schema'] == SCHEMA
    assert report['maturity']['level'] == maturity
    assert report['maturity']['authored_parking_slots'] == slots
    assert report['maturity']['authored_fleet_cap'] == cap
    assert report['maturity']['production_ready'] == (maturity == 'MV5')
    assert report['hardware_boundary'] == HIL_BOUNDARY and report['actuation_enabled'] is False
    assert report['legal_fleet_candidates'] == [n for n in candidates if n <= cap]
    assert report['attribution_scope'] == 'diagnostic' and len(report['bottlenecks']) == 5
    assert report['recommendation_scope'] == 'stationary_transport_upper_bound_screening'
    assert all(0 <= row['score'] <= 1 for row in report['bottlenecks'])
    assert report['primary_bottleneck'] == report['bottlenecks'][0]['id']
    assert report['capacity']['u1_jph'] >= report['capacity']['u2_jph'] >= 0
    assert ThreeLayerFingerprint.from_scenario(spec) == fingerprint
    if name == 'railway02':
        assert report['recommendations'][0]['code'] == 'SITE_PARKING_REQUIRED'
        assert report['ranked_configurations'] == [] and report['recommended_configuration'] is None
    if name == 'railway03_slp':
        assert report['recommended_configuration']['policy']['enable_core_sched_joint']
        assert any(row['id'] == 'fleet_oversaturation' and row['evidence']['exceeds_knee'] for row in report['bottlenecks'])
        assert report == analyze_ie_decision(name, fleet_candidates=reversed(candidates))
        markdown = render_ie_decision_markdown(report)
        assert report['content_sha256'] == canonical_sha256({k: v for k, v in report.items() if k != 'content_sha256'})
        assert markdown == render_ie_decision_markdown(json.loads(json.dumps(report)))
        selected_fleet = report['recommended_configuration']['fleet_size']
        assert (f'Recommended configuration rank **1** (N = {selected_fleet})\n\n'
                f"{report['screening_disclaimer']}") in markdown
        assert 'N in {19, 20, 24}' in report['screening_disclaimer']
        assert HIL_BOUNDARY in markdown and 'actuation_enabled=false' in markdown
    if name == 'Workshop-F':
        assert report['capacity']['u1_jph'] >= report['capacity']['u2_jph'] > 0
        assert sum(report['ranked_configurations'][0]['class_mix'].values()) == report['ranked_configurations'][0]['fleet_size']


def test_ie_routes_and_registered_map(client):
    """Preserve one response schema and identical export bytes for a registered upload."""
    payload = next(row for row in server.CustomMapRegistry.get_sample_templates().values() if row['declared_tier'] == 'FLEET_MAP')
    register = client.post('/api/maps/register', json={'payload': payload, 'declared_tier': 'FLEET_MAP'})
    assert register.status_code == 200, register.text
    options = {'scenario_id': register.json()['map_id'], 'target_wagons_per_day': 42, 'target_turnaround_min': 120.,
               'shift_hours': 16, 'fleet_candidates': [1, 2]}
    analyzed = client.post('/api/ie/analyze', json=options)
    assert analyzed.status_code == 200, analyzed.text
    report = analyzed.json()
    assert report['maturity']['level'] == 'MV3' and report['maturity']['authored_parking_slots'] == 1
    assert report['legal_fleet_candidates'] == [1]
    assert report['ranked_configurations'][0]['class_mix'] == {'standard': 1}
    for format_name in ('json', 'markdown'):
        exported = client.post('/api/ie/report', json={**options, 'format': format_name}).json()
        assert exported == dict(report=report, markdown=render_ie_decision_markdown(report), content_sha256=report['content_sha256'])
    assert client.post('/api/ie/analyze', json={'scenario_id': 'unknown'}).status_code == 404
    assert client.post('/api/ie/analyze', json={'scenario_id': 'custom:unknown'}).status_code == 404
    overflow = client.post('/api/ie/analyze', content='{"scenario_id":"railway02","target_turnaround_min":1e999}',
                           headers={'Content-Type': 'application/json'})
    assert overflow.status_code == 422
    for invalid in ({'target_wagons_per_day': 0}, {'target_turnaround_min': -1}, {'target_turnaround_min': True},
                    {'shift_hours': 12}, {'fleet_candidates': [False]}, {'fleet_candidates': [0]}):
        assert client.post('/api/ie/analyze', json=options | invalid).status_code == 422


def test_showcase_and_joint_telemetry(client):
    """Verify opt-in variants and the same live, saved and replayed telemetry."""
    manifest = client.get('/api/demos').json()
    demos = {row['id']: row for row in manifest['demos']}
    assert list(demos) == ['demo_onboarding_ab', 'demo_ie_sizing', 'demo_railway03_core_sched',
                           'demo_100agv_concurrency', 'demo_hil_recovery']
    assert {row['workbench'] for row in demos.values()} == {'workshop', 'engineering', 'production', 'fleet', 'analytics'}
    assert all(row['actuation_enabled'] is False and row['hardware_boundary'] == HIL_BOUNDARY for row in demos.values())
    assert demos['demo_100agv_concurrency']['preset']['n_agvs'] == 100
    body = dict(layout='railway03_slp', n_agvs=19, n_tasks=2, model_preset='M2-Ext', speed=0)
    for extra in ({}, {'enable_core_sched_joint': False}, {'enable_core_sched_joint': True},
                  {'enable_core_sched_joint': True, 'core_sched_variant': 'S3_M1_M2_M3_Kitting'}):
        run = launch(client, **body, **extra)
        sid = run['session_id']
        frame = advance(run, 60)
        assert frame['actuation_enabled'] is False and frame['hil_boundary'] == HIL_BOUNDARY
        audit = frame['core_sched_joint']
        assert bool(audit) == extra.get('enable_core_sched_joint', False)
        if audit:
            assert audit['variant'] == extra.get('core_sched_variant', 'S1_M1_Governor')
            assert audit['home_dispatch_deferrals'] >= 0 and 0 <= audit['wait_share'] <= 1
        status = client.get('/api/status', params={'session_id': sid}).json()
        assert status['core_sched_joint'] == audit
        frames = client.get(f'/api/runs/{sid}/replay').json()['frames']
        assert frames[-1]['core_sched_joint'] == audit and frames[-1]['actuation_enabled'] is False
        replay = client.post('/api/run', json={'mode': 'OFFLINE_REPLAY', 'replay_run_id': sid}).json()
        assert replay['frame']['core_sched_joint'] == run['frame']['core_sched_joint']
    assert client.post('/api/run', json=body | {'core_sched_variant': 'unknown'}).status_code == 422


@pytest.mark.parametrize('route', ['/api/run', '/api/sessions'])
@pytest.mark.parametrize(('options', 'error'), [
    (dict(layout='railway02', n_agvs=4), 'fleet sessions require MV3'),
    (dict(layout='railway03_slp', n_agvs=25, model_preset='M2-Ext'), '24 slots available'),
    (dict(layout='railway03_slp', n_agvs=19, model_preset='M2-Ext'), None),
    (dict(layout='railway03_slp', n_agvs=19, authority_level='A1_FIXED_TRAFFIC_ORG'), 'requires A0_FIXED_STRICT'),
    (dict(layout='railway03_slp', n_agvs=19, authority_level='A2_LAYOUT_CODESIGN'),
     'CoRe-Sched joint optimization requires strict A0 fixed-layout authority, not A2 co-design'),
])
def test_live_joint_requires_strict_a0_authored_fleet(client, route, options, error):
    response = client.post(route, json=dict(enable_core_sched_joint=True, speed=0, n_tasks=2, **options))
    assert response.status_code == (422 if error else 200), response.text
    if error:
        assert error in response.json()['detail']
    else:
        frame = response.json()['frame']
        assert frame['authority_level'] == 'A0_FIXED_STRICT'
        assert frame['core_sched_joint']['enabled']


@pytest.mark.parametrize('name', ['v2140_pareto_envelope.json', 'w1_codesign_summary.json', 'w4_hil_closed_loop_audit.json'])
def test_distilled_archive_custody_and_mutation_rejection(tmp_path, name):
    """Keep source evidence byte custody and reject a modified distilled artifact."""
    import shutil
    from tools.verify_benchmark_assets import verify_assets
    root = Path(__file__).resolve().parents[1]
    copied = tmp_path / 'benchmarks'
    shutil.copytree(root / 'scenes/benchmarks/v1', copied)
    verify_assets(benchmark_dir=copied)
    artifact = copied / 'evidence' / name
    artifact.write_bytes(artifact.read_bytes() + b' ')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        verify_assets(benchmark_dir=copied)


def test_distilled_production_evidence_and_live_screening():
    """Retain paired production outcomes and distinguish certified bounds from observations."""
    root = Path(__file__).resolve().parents[1]
    path = root / 'scenes/benchmarks/v1/evidence/v2140_pareto_envelope.json'
    evidence = json.loads(path.read_text(encoding='utf-8'))
    assert evidence['archive_tag'] == 'archive/v2.15.0-research-sealed'
    assert evidence['scenario_id'] == 'railway03_slp'
    for row in evidence['rows']:
        assert len(row['source_sha256']) == 64
        assert row['full_completion_seeds'] == row['seed_count']
        assert row['mean_completed_wagons'] == 50
        assert 0 < row['clopper_pearson_95_lb'] <= 1
        assert 0 <= row['mean_within_3h_rate'] <= 1
        assert sum(row['class_mix'].values()) == row['fleet_size']
    report = analyze_ie_decision('railway03_slp', fleet_candidates=(12, 19, 20, 24))
    assert report['actuation_enabled'] is False
    assert report['content_sha256'] == canonical_sha256({k: v for k, v in report.items() if k != 'content_sha256'})


@pytest.mark.parametrize('language', ['en', 'zh'])
def test_flagship_ui(tmp_path, monkeypatch, language):
    """Exercise all workbenches, demo presets, exports and G4 on live Uvicorn."""
    if sync_playwright is None:
        pytest.skip('Playwright is unavailable')
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry', server.CustomMapRegistry(tmp_path / 'maps'))
    monkeypatch.setattr(ie_workbench, 'ROOT', tmp_path)
    import shutil
    source = Path(__file__).resolve().parents[1] / 'scenes/benchmarks/v1/evidence'
    shutil.copytree(source, tmp_path / 'scenes/benchmarks/v1/evidence')
    with console_server(tmp_path / 'runs') as (url, _), sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
        except PlaywrightError:
            browser = playwright.chromium.launch(headless=True)
        with browser:
            page = browser.new_page(base_url=url, viewport={'width': 1550, 'height': 1010}, accept_downloads=True)
            page.add_init_script(f"localStorage.setItem('rf_mars_lang', '{language}')")
            console_errors, page_errors, http_errors, failures = [], [], [], []
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)
            page.on('pageerror', lambda error: page_errors.append(str(error)))
            page.on('response', lambda response: http_errors.append((response.status, response.url)) if response.status >= 400 else None)
            page.on('requestfailed', lambda request: failures.append((request.failure, request.url)))
            page.goto('/')
            expect(page.locator('html')).to_have_attribute('lang', 'en' if language == 'en' else 'zh-CN')
            workbenches = {'overview': '#fleet-map', 'workshop': '#map-onboarding', 'engineering': '#ie-workbench',
                           'production': '#execution-strategy', 'fleet': '[data-fleet-concurrency]', 'analytics': '#hil-loop'}
            for view, panel in workbenches.items():
                page.locator(f'[data-workbench-nav={view}]').click()
                expect(page.locator(f'main[data-workbench={view}] {panel}')).to_be_visible()
            page.locator('[data-workbench-nav=production]').click()
            expect(page.locator('#execution-strategy')).to_have_value('a0_core_sched')
            for demo, view in [('demo_onboarding_ab', 'workshop'), ('demo_ie_sizing', 'engineering'),
                               ('demo_railway03_core_sched', 'production'), ('demo_100agv_concurrency', 'fleet'),
                               ('demo_hil_recovery', 'analytics')]:
                page.locator(f'[data-demo={demo}]').click()
                expect(page.locator(f'main[data-workbench={view}] {workbenches[view]}')).to_be_visible()
                if view == 'workshop':
                    expect(page.locator('#ab-metrics')).to_contain_text('T6_sgm_memir')
                if view == 'engineering':
                    expect(page.locator('[data-ie-maturity]')).to_have_text('MV5')
                    assert page.locator('#ie-workbench meter').count() == 5
                    disclaimer = page.locator('[data-ie-screening-disclaimer]')
                    expect(disclaimer).to_be_visible()
                    expect(disclaimer.locator('strong')).to_have_text('Screening scope' if language == 'en' else '初筛适用范围')
                    expect(disclaimer).to_contain_text('screening candidates')
                    expect(disclaimer).to_contain_text('N=12 and B4_Fair + CoRe-Sched')
                    expect(disclaimer).to_contain_text('N in {19, 20, 24} with S1_M1_Governor layered on G2_StrongB0')
                    verified = page.locator('[data-ie-evidence-status=timed_simulation_verified]').first
                    screened = page.locator('[data-ie-evidence-status=screening_only]')
                    expect(verified).to_have_text('Timed Verified' if language == 'en' else '时序仿真已验证')
                    expect(screened).to_have_text(['Screening Only' if language == 'en' else '仅静态初筛'])
                    envelope = page.locator('[data-ie-verified-pareto]')
                    expect(envelope.get_by_role('heading')).to_have_text(
                        'Verified Timed Pareto Envelope' if language == 'en' else '已验证时序仿真 Pareto 曲线')
                    expect(envelope.locator('tbody tr').first.locator('th, td')).to_have_text(
                        ['12', '98.6%', '86.09%', '145.001', '-36.84%']
                    )
                    expect(envelope.locator('tbody tr')).to_have_count(4)
                if view == 'production':
                    expect(page.locator('#execution-strategy')).to_have_value('a0_core_sched')
                    page.locator('#execution-strategy').select_option('standard')
                    page.locator('#execution-strategy').select_option('a0_core_sched')
                    with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as call:
                        page.get_by_role('button', name='Start' if language == 'en' else '启动仿真', exact=True).click()
                    assert call.value.ok, call.value.text()
                    assert call.value.json()['frame']['core_sched_joint']['enabled']
                    assert call.value.request.post_data_json['model_preset'] == 'M2-Ext'
                    expect(page.locator('[data-core-deferrals]')).to_be_visible()
                    expect(page.locator('[data-core-wait]')).to_contain_text('%')
                    page.get_by_role('button', name='Pause' if language == 'en' else '暂停', exact=True).click()
                if view == 'fleet':
                    expect(page.locator('#fLayout')).to_have_value('Workshop-F')
                    expect(page.get_by_role('spinbutton', name='AGVs' if language == 'en' else 'AGV 数量', exact=True)).to_have_value('100')
                if view == 'analytics':
                    expect(page.locator('#hil-loop select').first).to_have_value('comms_timeout')
                    expect(page.locator('#hil-loop')).to_contain_text(HIL_BOUNDARY)
            page.locator('[data-workbench-nav=engineering]').click()
            analyze = 'Analyze' if language == 'en' else '分析'
            export = 'Download Markdown' if language == 'en' else '下载 Markdown'
            page.locator('#ie-scenario').select_option('railway02')
            page.get_by_role('button', name=analyze, exact=True).click()
            expect(page.locator('[data-ie-maturity]')).to_have_text('MV2')
            expect(page.locator('[data-ie-berths]')).to_have_text('0')
            expect(page.locator('[data-ie-empty]')).to_contain_text('SITE_PARKING_REQUIRED')
            expect(page.locator('[data-ie-verified-pareto]')).to_have_count(0)
            with page.expect_download() as saved, page.expect_response(lambda response: response.url.endswith('/api/ie/report')) as reply:
                page.get_by_role('button', name=export, exact=True).click()
            exported = reply.value.json()
            assert saved.value.path().read_bytes() == exported['markdown'].encode('utf-8')
            assert exported['report']['maturity']['level'] == 'MV2'
            assert not (console_errors or page_errors or http_errors or failures), (console_errors, page_errors, http_errors, failures)
            print(f'{language}: 6 workbenches, 5 demos, 2 IE scenarios, Markdown byte parity, G4 telemetry, '
                  f'{len(console_errors)} console errors, {len(page_errors)} page errors, {len(http_errors)} HTTP errors')
