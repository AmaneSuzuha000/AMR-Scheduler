"""Wave 3 CI gates, benchmark-asset custody, tools process hygiene, and SBOM/version custody.

Covers audit findings AUD-018 (CI gates), AUD-030 (benchmark verification fail-closed),
AUD-031 (tools subprocess / process-kill hygiene) and AUD-032 (SBOM + version accuracy).
"""
from __future__ import annotations

import json
import re
import shutil
import tomllib
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

from tools.verify_benchmark_assets import (
    _EXPECTED_MANIFEST_ENTRIES,
    _MANIFEST_NAME,
    verify_assets,
)

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = ROOT / 'scenes' / 'benchmarks' / 'v1'
HOST_PATH_RE = re.compile(r'(?i)\b[a-z]:[\\/]+(?=[^\s"\'])')
GZ_TOOLS = (
    'tools/live_bridge/gz_actuator_calib.py',
    'tools/live_bridge/gz_drive_route.py',
    'tools/live_bridge/gz_loop_rate.py',
    'tools/live_bridge/gz_odom_check.py',
    'tools/live_bridge/gz_pub_compare.py',
)


def _bench_copy(tmp_path: Path) -> Path:
    copied = tmp_path / 'v1'
    shutil.copytree(BENCHMARK_DIR, copied)
    return copied


# ----------------------------------------------------------------------------------
# CI workflow gates
# ----------------------------------------------------------------------------------

def test_ci_workflow_is_valid_yaml_with_least_privilege_permissions():
    parsed = yaml.safe_load((ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8'))
    assert isinstance(parsed, dict) and parsed.get('jobs')
    assert parsed.get('permissions') == {'contents': 'read'}
    assert set(parsed['jobs']) >= {'python', 'rust', 'frontend', 'lint-and-security', 'csharp'}


def test_ci_workflow_covers_every_required_gate():
    raw = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
    parsed = yaml.safe_load(raw)
    flat = '\n'.join(
        str(step.get('run', '')) + '\n' + str(step.get('name', ''))
        for job in parsed['jobs'].values() for step in job.get('steps', ())
    )
    # Rust: build + test + clippy(-D warnings) on the unified workspace.
    assert 'cargo build --release' in flat and 'cargo test --release' in flat
    assert 'cargo clippy --workspace --all-targets' in flat and '-D warnings' in flat
    # Frontend: npm ci + typecheck + build inside web/frontend.
    assert 'npm ci' in flat and re.search(r'npm run typecheck', flat) and re.search(r'npm run build', flat)
    assert parsed['jobs']['frontend']['defaults']['run']['working-directory'] == 'web/frontend'
    # Python lint & security: undefined-name gate, bandit, engineering lints.
    assert re.search(r'ruff check --select F821,F811,E9\s+amr_sched web tools', flat)
    assert re.search(r'bandit -ll -q -r amr_sched web', flat)
    assert 'Tests/test_repo_engineering_lints.py' in flat
    # Mandatory frozen-asset custody gate.
    assert 'python tools/verify_benchmark_assets.py --strict' in flat
    # Windows coverage keeps the existing tests and adds R3 occupancy + phase-2 suites.
    windows = [
        job for job in parsed['jobs'].values()
        if 'windows-latest' in str(job.get('runs-on')) or 'windows-latest' in str(job.get('strategy', {}))
    ]
    assert windows, 'no Windows job in CI'
    windows_run = '\n'.join(
        str(step.get('run', '')) for job in windows for step in job.get('steps', ())
    )
    for expected in ('Tests/test_r3_occupancy_contract.py', 'Tests/test_phase2_',
                     'Tests/rust_ffi/', 'Tests/test_repo_engineering_lints.py'):
        assert expected in windows_run, expected
    # C# RAWSimO.Live build & test job points at the csproj files that actually exist.
    assert 'RAWSimO.Live/RAWSimO.Live.csproj' in flat
    assert 'Tests/RAWSimO.Live.Tests/RAWSimO.Live.Tests.csproj' in flat
    assert (ROOT / 'RAWSimO.Live' / 'RAWSimO.Live.csproj').is_file()
    assert (ROOT / 'Tests' / 'RAWSimO.Live.Tests' / 'RAWSimO.Live.Tests.csproj').is_file()


# ----------------------------------------------------------------------------------
# Benchmark asset verification must fail closed for custom directories too
# ----------------------------------------------------------------------------------

def test_benchmark_verification_passes_on_canonical_pack_and_identical_copy(tmp_path):
    assert len(verify_assets(strict=True)) == len(_EXPECTED_MANIFEST_ENTRIES)
    assert len(verify_assets(strict=True, benchmark_dir=_bench_copy(tmp_path))) == len(_EXPECTED_MANIFEST_ENTRIES)


def test_benchmark_verification_fails_closed_on_empty_custom_directory(tmp_path):
    empty = tmp_path / 'empty'
    empty.mkdir()
    with pytest.raises(FileNotFoundError, match='manifest'):
        verify_assets(benchmark_dir=empty)


def test_benchmark_verification_fails_closed_on_missing_custom_file(tmp_path):
    copied = _bench_copy(tmp_path)
    (copied / 'railway02' / 'ros2_vda5050_nav_graph.json').unlink()
    with pytest.raises(FileNotFoundError, match='missing on disk'):
        verify_assets(benchmark_dir=copied)


def test_benchmark_verification_fails_closed_on_tampered_custom_file(tmp_path):
    copied = _bench_copy(tmp_path)
    victim = copied / 'railway03' / 'web_console_map.json'
    victim.write_text(victim.read_text(encoding='utf-8') + ' ', encoding='utf-8')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        verify_assets(benchmark_dir=copied)


def test_benchmark_verification_fails_closed_on_missing_or_tampered_evidence(tmp_path):
    copied = _bench_copy(tmp_path)
    (copied / 'evidence' / 'w1_codesign_summary.json').unlink()
    with pytest.raises(FileNotFoundError, match='evidence'):
        verify_assets(benchmark_dir=copied)

    copied = _bench_copy(tmp_path / 'second')
    victim = copied / 'evidence' / 'w4_hil_closed_loop_audit.json'
    victim.write_text(victim.read_text(encoding='utf-8') + ' ', encoding='utf-8')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        verify_assets(benchmark_dir=copied)


def test_benchmark_verification_fails_closed_on_orphan_and_unregistered_manifest(tmp_path):
    copied = _bench_copy(tmp_path)
    (copied / 'railway01' / 'rogue_orphan.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='orphan'):
        verify_assets(benchmark_dir=copied)
    (copied / 'railway01' / 'rogue_orphan.json').unlink()

    manifest = copied / _MANIFEST_NAME
    stray = copied / 'railway01' / 'extra_bundle.json'
    stray.write_text('{}', encoding='utf-8')
    manifest.write_text(
        manifest.read_text(encoding='utf-8') + f'{sha256(stray.read_bytes()).hexdigest()}  railway01/extra_bundle.json\n',
        encoding='utf-8',
    )
    with pytest.raises(ValueError, match='unregistered'):
        verify_assets(benchmark_dir=copied)


# ----------------------------------------------------------------------------------
# Tools process hygiene: no shell=True, no unbounded pattern kills
# ----------------------------------------------------------------------------------

def test_tools_tree_has_zero_shell_true_and_zero_pattern_kills():
    offenders = []
    for path in (ROOT / 'tools').rglob('*.py'):
        text = path.read_text(encoding='utf-8')
        rel = path.relative_to(ROOT).as_posix()
        if 'shell=True' in text:
            offenders.append(f'{rel}: shell=True')
        if 'pkill' in text:
            offenders.append(f'{rel}: pkill')
    assert offenders == [], offenders


@pytest.mark.parametrize('rel', GZ_TOOLS)
def test_gz_tools_use_argv_lists_and_pid_scoped_termination(rel):
    text = (ROOT / rel).read_text(encoding='utf-8')
    assert 'shell=False' in text
    assert 'shell=True' not in text and 'pkill' not in text
    if 'Popen' in text:
        assert '.terminate()' in text
    assert 'stdin=subprocess.DEVNULL' in text


def test_gz_drive_route_and_odom_check_do_not_build_shell_strings():
    for rel in ('tools/live_bridge/gz_drive_route.py', 'tools/live_bridge/gz_odom_check.py'):
        text = (ROOT / rel).read_text(encoding='utf-8')
        assert 'isinstance(argv, str)' in text, rel
        assert '> /dev/null' not in text and '>/dev/null' not in text, rel


def test_hil_demo_gate_requires_all_drills_and_no_actuation():
    from tools import run_hil_closed_loop_demo as demo

    assert demo.DEFAULT_AUDIT_PATH.parent != ROOT and ROOT not in demo.DEFAULT_AUDIT_PATH.parents
    source = Path(demo.__file__).read_text(encoding='utf-8')
    assert "all(result['passed'] for result in results) and not actuation_enabled" in source
    assert "actuation_enabled = any(result['actuation_enabled'] for result in results)" in source
    assert 'encoding="utf-8"' in source or "encoding='utf-8'" in source
    assert demo.main.__doc__ or demo.main  # importable, zero side effects


def test_hil_demo_single_drill_payload_keeps_gate_semantics(tmp_path):
    from tools import run_hil_closed_loop_demo as demo

    calls = []

    def fake_run(drill, subprocess_worker=False):
        calls.append(drill)
        return dict(validation_tier='HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT', transport='local_tcp_jsonlines',
                    actuation_enabled=False, passed=True, drill=drill, worker_pid=1, bridge_pid=2,
                    pose_samples=1, telemetry_hz=5.0, se2_residual_m=0.0, hold_reason=None,
                    wms_transactions=[], status='PASS')

    original = demo.run_closed_loop_hil_twin_demo
    demo.run_closed_loop_hil_twin_demo = fake_run
    try:
        out = tmp_path / 'audit.json'
        assert demo.main(['--drill', 'all', '--json-out', str(out)]) == 0
        payload = json.loads(out.read_text(encoding='utf-8'))
        assert calls == list(demo.DRILLS) and len(payload['drills']) == len(demo.DRILLS)
        assert payload['passed'] is True and payload['actuation_enabled'] is False

        def leaky_run(drill, subprocess_worker=False):
            row = fake_run(drill)
            row['actuation_enabled'] = drill == 'pose_drift'
            return row

        demo.run_closed_loop_hil_twin_demo = leaky_run
        out2 = tmp_path / 'audit2.json'
        assert demo.main(['--drill', 'all', '--json-out', str(out2)]) == 1
        payload2 = json.loads(out2.read_text(encoding='utf-8'))
        assert payload2['actuation_enabled'] is True and payload2['passed'] is False
    finally:
        demo.run_closed_loop_hil_twin_demo = original


# ----------------------------------------------------------------------------------
# SBOM, version, and security policy custody
# ----------------------------------------------------------------------------------

def test_cyclonedx_15_sbom_is_accurate_and_host_path_free():
    raw = (ROOT / 'docs' / 'THIRD_PARTY_SBOM.cdx.json').read_text(encoding='utf-8')
    sbom = json.loads(raw)
    assert sbom['bomFormat'] == 'CycloneDX' and sbom['specVersion'] == '1.5'
    assert sbom['metadata']['component']['version'] == '4.1.0'
    components = sbom['components']
    cargo = [c for c in components if c.get('purl', '').startswith('pkg:cargo/')]
    pypi = [c for c in components if c.get('purl', '').startswith('pkg:pypi/')]
    npm = [c for c in components if c.get('purl', '').startswith('pkg:npm/')]
    assert len(cargo) >= 10 and len(pypi) >= 8 and len(npm) >= 20
    names = {c['name'] for c in components}
    assert {'reservation_core', 'spacetime_planner', 'adaptive_traffic_core', 'serde'} <= names
    assert {'numpy', 'scipy', 'fastapi'} <= names and {'react', 'vite'} <= names
    # Rust dual licensing must be a real SPDX expression, never a placeholder id.
    workspace = [c for c in cargo if c['name'] in {'reservation_core', 'spacetime_planner', 'adaptive_traffic_core'}]
    for comp in workspace:
        assert comp['licenses'] == [{'expression': 'MIT OR Apache-2.0'}], comp['name']
    # Licences are either an SPDX expression or an id/name pair.
    for comp in components:
        for choice in comp.get('licenses', ()):
            assert ('expression' in choice) or ('license' in choice), comp['name']
    # Optional Windows hardware DLL custody entries keep their SHA-256 hashes.
    dlls = [c for c in components if any(p.get('name') == 'amr:relative_path' for p in c.get('properties', ()))]
    assert len(dlls) == 9
    for comp in dlls:
        assert len(comp['hashes'][0]['content']) == 64
    assert HOST_PATH_RE.search(raw) is None


def test_release_version_is_consistent_everywhere():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    assert project['version'] == '4.1.0'
    package = json.loads((ROOT / 'web' / 'frontend' / 'package.json').read_text(encoding='utf-8'))
    assert package['version'] == '4.1.0'
    security = (ROOT / 'SECURITY.md').read_text(encoding='utf-8')
    for row in ('`4.1.x`', '`4.0.x`', '`3.3.x`', '`3.2.x`', '`3.1.x`', '`3.0.x`'):
        assert row in security, row
    assert 'Supported' in security
