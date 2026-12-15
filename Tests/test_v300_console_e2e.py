"""Live v3 release matrix across maps, profiles, languages and viewport sizes."""
from io import BytesIO

from PIL import Image
import pytest

from Tests.test_unified_console_ui import console_server, expect, sync_playwright
from web import server

MAPS = ('railway03_slp', 'Workshop-F', 'MAP01_v2', 'wheelset_workshop_v2')
PROFILES = ('standard', 'a0_core_sched', 'a0_convoy', 'a1_traffic_org', 'a2_codesign')
WORKBENCHES = {
    'overview': '#fleet-map', 'workshop': '#map-onboarding', 'engineering': '#ie-workbench',
    'production': '#run-controls', 'fleet': '[data-fleet-concurrency]', 'analytics': '#hil-loop',
}


@pytest.mark.parametrize('language', ('zh', 'en'))
@pytest.mark.parametrize('viewport', ((1440, 900), (1280, 720)))
def test_v300_live_release_matrix(tmp_path, monkeypatch, language, viewport):
    """Launch 20 profiles and visit all six workbenches with zero browser/HTTP errors."""
    monkeypatch.setitem(server.app.state._state, 'custom_map_registry', server.CustomMapRegistry(tmp_path / 'maps'))
    with console_server(tmp_path / 'runs') as (url, _), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(base_url=url, viewport={'width': viewport[0], 'height': viewport[1]})
            errors = []
            page.on('console', lambda message: errors.append(('console', message.text)) if message.type == 'error' else None)
            page.on('pageerror', lambda error: errors.append(('page', str(error))))
            page.on('response', lambda response: errors.append(('http', response.status, response.url)) if response.status >= 400 else None)
            page.add_init_script(f"localStorage.setItem('rf_mars_lang', '{language}')")
            page.goto('/')
            expect(page.locator('#fLayout')).to_have_value('railway03_slp')
            expect(page.locator('#execution-strategy')).to_have_value('a0_core_sched')
            expect(page.locator('#shift-hours')).to_have_value('24')
            expect(page.locator('#n_agvs')).to_have_value('19')
            expect(page.locator('#n_tasks')).to_have_value('20')
            expect(page.locator('#advanced-run-options')).not_to_have_attribute('open', '')
            expect(page.locator('#fLayout option')).to_have_count(4)
            expect(page.locator('#algorithms select')).to_have_count(1)
            expect(page.locator('#traffic-planner-mode option')).to_have_count(3)

            # Capture the live default view after committed AGV movement.
            if language == 'zh' and viewport == (1440, 900):
                with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as launched:
                    page.locator('#start').click()
                assert launched.value.ok, launched.value.text()
                run = launched.value.json()
                handle = server.RUNS[run['session_id']]
                initial = handle.session.latest_frame.carriers
                page.wait_for_function("() => Number(document.querySelector('#fleet-map')?.dataset.vehicles) === 19")
                for _ in range(60):
                    page.wait_for_timeout(100)
                    if handle.session.latest_frame.carriers != initial and handle.session.latest_frame.sim_time_s >= 90:
                        break
                assert handle.session.latest_frame.carriers != initial
                assert handle.state == 'running'
                page.locator('#run-controls').evaluate('(element) => element.parentElement.scrollTop = 0')
                page.wait_for_timeout(200)
                raw = page.screenshot(animations='disabled')
                with Image.open(BytesIO(raw)) as image:
                    hero = image.convert('RGB').quantize(colors=128, method=Image.Quantize.MEDIANCUT)
                    hero.save(tmp_path / 'console_hero.png', optimize=True)
                page.locator('#pause').click()
                expect(page.locator('#lifecycle')).to_contain_text('paused')
                before = handle.session.latest_frame.sim_time_s
                with page.expect_response(lambda response: '/api/step?' in response.url) as stepped:
                    page.locator('#step').click()
                assert stepped.value.ok, stepped.value.text()
                assert handle.session.latest_frame.sim_time_s == before + 1
                assert handle.state == 'paused'

            completed = 0
            for map_id in MAPS:
                for strategy in PROFILES:
                    page.locator('[data-workbench-nav="overview"]').click()
                    page.locator('#execution-strategy').select_option(strategy)
                    if strategy != 'a2_codesign':
                        page.locator('#fLayout').select_option(map_id)
                    expected_map = 'railway03_slp' if strategy == 'a2_codesign' else map_id
                    expect(page.locator('#fLayout')).to_have_value(expected_map)
                    page.locator('#n_agvs').fill('2')
                    page.locator('#n_tasks').fill('2')
                    page.locator('#speed').fill('0')
                    with page.expect_response(lambda response: response.url.endswith('/api/sessions')) as launched:
                        page.locator('#start').click()
                    assert launched.value.ok, launched.value.text()
                    run = launched.value.json()
                    assert run['effective_config']['execution_strategy'] == strategy
                    assert run['effective_config']['layout'] == expected_map
                    assert run['frame']['actuation_enabled'] is False
                    expect(page.locator('#fleet-map')).to_have_attribute('data-scenario', expected_map)
                    expect(page.locator('#connection')).to_have_attribute('data-connection', 'connected')
                    for workbench, panel in WORKBENCHES.items():
                        page.locator(f'[data-workbench-nav="{workbench}"]').click()
                        expect(page.locator(panel)).to_be_visible()
                    completed += 1
            assert completed == 20
            assert not errors, errors
        finally:
            browser.close()
