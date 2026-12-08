"""Executable engineering lints replacing mechanically enforceable contributor and ADR prose.

Converts unstructured repository rules into deterministic CI checks:
- Rust C-ABI panic-isolation (`ffi_guard!` / `catch_unwind`) on every `pub extern "C" fn`
- Rust FFI constructor/destructor pairing (`*_create` <-> `*_destroy`)
- Release hygiene (no tracked `_scratch/`, `.agents/`, `.env`, `*.log`, or common secret tokens)
- Windows host-path leak guard across core Python, docs, and v2.12.0 artifacts
- Live command & path validity for `CONTRIBUTING.md`
- Irrevocable commitment-tier & hardware-boundary invariants
"""
from __future__ import annotations

from pathlib import Path
import re
import subprocess

from amr_sched.cvcr.commitment import TIER_EXECUTING_HARD, TIER_IRREVOCABLE, TIER_SOFT, TIER_UNCOMMITTED
from amr_sched.unified_runtime.commitment_guard import CommitmentGuard
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY

ROOT = Path(__file__).resolve().parents[1]
EXTERN_C_RE = re.compile(r'pub\s+(?:unsafe\s+)?extern\s+"C"\s+fn\s+(\w+)')
WINDOWS_HOST_PATH_RE = re.compile(r'(?i)\b[a-z]:[\\/]+(?:remote|users|home)[\\/]+')
SECRET_PATTERNS = (
    re.compile(r'AKIA[0-9A-Z]{16}'),
    re.compile(r'ghp_[A-Za-z0-9]{36}'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def _extract_rust_extern_c_bodies(source: str) -> list[tuple[str, str]]:
    """Extract `(fn_name, body_text)` pairs for every `pub extern "C" fn` via brace matching."""
    results: list[tuple[str, str]] = []
    for match in EXTERN_C_RE.finditer(source):
        name = match.group(1)
        brace_start = source.find('{', match.end())
        if brace_start == -1:
            results.append((name, ''))
            continue
        depth = 0
        end = brace_start
        for idx in range(brace_start, len(source)):
            ch = source[idx]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    end = idx + 1
                    break
        results.append((name, source[brace_start:end]))
    return results


def test_all_rust_extern_c_ffi_functions_are_panic_guarded():
    """Enforce CONTRIBUTING/ADR-001: every Rust C-ABI entry point must catch unwinds."""
    ffi_files = sorted(
        p for p in (ROOT / 'crates').rglob('*.rs')
        if 'target' not in p.parts
    )
    checked = 0
    unguarded: list[str] = []
    for path in ffi_files:
        text = path.read_text(encoding='utf-8')
        for fn_name, body in _extract_rust_extern_c_bodies(text):
            checked += 1
            if 'ffi_guard!' not in body and 'catch_unwind' not in body:
                unguarded.append(f'{path.relative_to(ROOT).as_posix()}::{fn_name}')
    assert checked >= 90, f'Expected >= 90 Rust C-ABI entry points, found {checked}'
    assert unguarded == [], f'Unguarded Rust extern "C" functions: {unguarded}'


def test_rust_ffi_constructors_have_matching_destructors():
    """Enforce ADR-001 pointer lifetime symmetry: every `*_create*` FFI constructor pairs with `*_destroy`."""
    for ffi_path in sorted((ROOT / 'crates').glob('*/src/ffi.rs')):
        names = {name for name, _ in _extract_rust_extern_c_bodies(ffi_path.read_text(encoding='utf-8'))}
        creates = [n for n in names if n.endswith('_create') or '_create_' in n]
        for create_fn in creates:
            prefix = create_fn.split('_create', 1)[0]
            destroy_fn = f'{prefix}_destroy'
            assert destroy_fn in names, f'{ffi_path.name}: {create_fn} missing paired {destroy_fn}'


def test_git_release_hygiene_and_no_tracked_secrets():
    """Enforce release hygiene: zero tracked scratch/agent/log/env paths or private key patterns."""
    tracked = subprocess.check_output(
        ['git', '-C', str(ROOT), 'ls-files'],
        text=True,
        encoding='utf-8',
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).splitlines()
    forbidden = [
        p for p in tracked
        if p.startswith(('_scratch/', '.agents/'))
        or p.endswith(('.log', '.env', '.pem', '.key'))
    ]
    assert forbidden == [], f'Forbidden tracked paths found: {forbidden}'

    scan_paths = [
        ROOT / p for p in tracked
        if p.endswith(('.py', '.rs', '.ts', '.tsx', '.md', '.toml', '.yml', '.yaml'))
        and p != 'Tests/test_repo_engineering_lints.py'
    ]
    secret_hits: list[str] = []
    for path in scan_paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8', errors='ignore')
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                secret_hits.append(f'{path.relative_to(ROOT).as_posix()}:{pattern.pattern}')
    assert secret_hits == [], f'Potential secret token matched: {secret_hits}'


def test_no_windows_host_paths_in_core_code_and_v2120_artifacts():
    """Enforce zero machine-local Windows host paths in core Python, docs, and v2.12.0 outputs."""
    targets = [
        *(ROOT / 'amr_sched').rglob('*.py'),
        *(ROOT / 'experiments/v2120_scientific_breakthroughs').glob('*.py'),
        *(ROOT / 'experiments/v2120_scientific_breakthroughs').glob('*.md'),
        *(ROOT / 'experiments/v2120_scientific_breakthroughs').glob('*.spec'),
        ROOT / 'CONTRIBUTING.md',
        ROOT / 'docs/RAILWAY01_02_MV5_GAP_SPEC.md',
    ]
    leaks = [
        p.relative_to(ROOT).as_posix()
        for p in targets
        if p.is_file() and WINDOWS_HOST_PATH_RE.search(p.read_text(encoding='utf-8', errors='ignore'))
    ]
    assert leaks == [], f'Windows host-path leak detected in: {leaks}'


def test_contributing_referenced_paths_exist():
    """Prevent command/path rot in CONTRIBUTING.md by verifying every cited repo path or glob matches."""
    text = (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')
    path_refs = re.findall(
        r'(?:^|[\s`"\'(])((?:Tests|tools|crates|amr_sched|docs|experiments)/[A-Za-z0-9_.*\-/]+)',
        text,
        re.MULTILINE,
    )
    missing = []
    for ref in sorted(set(path_refs)):
        clean = ref.rstrip('`.,;:\'")')
        if '*' in clean:
            if not list(ROOT.glob(clean)):
                missing.append(clean)
        elif not (ROOT / clean).exists():
            missing.append(clean)
    assert missing == [], f'Stale path(s) referenced in CONTRIBUTING.md: {missing}'


def test_irrevocable_commitment_and_hardware_boundary_contracts():
    """Enforce irrevocable commitment tiers and simulation-only hardware boundary markers."""
    assert TIER_EXECUTING_HARD != TIER_SOFT and TIER_IRREVOCABLE != TIER_UNCOMMITTED
    assert hasattr(CommitmentGuard, 'job_tier')
    assert HIL_BOUNDARY == 'HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT'
