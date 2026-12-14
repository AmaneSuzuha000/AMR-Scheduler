"""v3 product imports, MV5 certification, evidence custody and strategy contracts."""
import ast
from pathlib import Path
from hashlib import sha256
import json

import pytest

from Tests.test_unified_web_api import client  # noqa: F401
from amr_sched.unified_runtime.map_maturity import MapMaturityLevel, certify_map_maturity
from amr_sched.unified_runtime.scenario_loader import PRIMARY_SCENARIOS, load_scenario
from amr_sched.unified_runtime.six_graph_validator import validate_scenario
from tools.verify_benchmark_assets import _EVIDENCE_SHA256, verify_assets
from web import server
from web.server import RunRequest

ROOT = Path(__file__).resolve().parents[1]
STRATEGIES = ('standard', 'a0_core_sched', 'a0_convoy', 'a1_traffic_org', 'a2_codesign')


def test_product_has_no_archived_research_imports():
    for folder in ('amr_sched', 'web', 'tools'):
        for path in (ROOT / folder).rglob('*.py'):
            if 'node_modules' in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'))
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imports.append(node.module or '')
            assert not [name for name in imports if any(name == prefix or name.startswith(prefix + '.') for prefix in ('experiments', 'amr_sched.rl', 'amr_sched.baselines'))], path


@pytest.mark.parametrize('name', PRIMARY_SCENARIOS)
def test_core_map_certifies_mv5(name):
    scenario = load_scenario(name)
    assert validate_scenario(scenario).valid is True
    assert certify_map_maturity(scenario).level == MapMaturityLevel.MV5


@pytest.mark.parametrize('relative,expected', _EVIDENCE_SHA256.items())
def test_distilled_evidence_sha256(relative, expected):
    raw = (ROOT / 'scenes/benchmarks/v1' / relative).read_bytes().replace(b'\r\n', b'\n')
    assert sha256(raw).hexdigest() == expected
    assert isinstance(json.loads(raw), dict)
    assert len(verify_assets(strict=True)) == 9


@pytest.mark.parametrize('strategy', STRATEGIES)
@pytest.mark.parametrize('route', ['/api/run', '/api/sessions'])
def test_profiles_resolve_conflicting_inputs_and_echo_effective_config(client, strategy, route):
    body = dict(layout='railway03_slp', n_agvs=12, n_tasks=2, speed=0, max_steps=100,
                model_preset='M2-Std', execution_strategy=strategy,
                enable_core_sched_joint=True, enable_fixed_layout_convoy=True,
                enable_a1_traffic_org=True, enable_smart_chaining=True,
                authority_level='A2_LAYOUT_CODESIGN')
    response = client.post(route, json=body)
    assert response.status_code == 200, response.text
    run = response.json()
    cfg = run['effective_config']
    assert cfg == server.RUNS[run['session_id']].cfg['effective_config']
    assert cfg['execution_strategy'] == strategy
    assert cfg['enable_core_sched_joint'] == (strategy == 'a0_core_sched')
    flags = cfg['fixed_layout_flags']
    assert flags['enable_fixed_layout_convoy'] == (strategy == 'a0_convoy')
    assert flags['enable_a1_traffic_org'] == (strategy == 'a1_traffic_org')
    assert sum((cfg['enable_core_sched_joint'], flags['enable_fixed_layout_convoy'], flags['enable_a1_traffic_org'], cfg['authority_level'] == 'A2_LAYOUT_CODESIGN')) <= 1
    assert cfg['wms_inventory_mode'] == 'strict_causal'
    assert cfg['actuation_enabled'] is False and run['frame']['actuation_enabled'] is False


def test_explicit_legacy_flags_remain_supported():
    request = RunRequest(layout='railway03_slp', enable_core_sched_joint=True)
    assert request.execution_strategy is None
    assert request.enable_core_sched_joint is True


def test_invalid_profile_is_rejected(client):
    assert client.post('/api/run', json={'execution_strategy': 'unknown'}).status_code == 422
