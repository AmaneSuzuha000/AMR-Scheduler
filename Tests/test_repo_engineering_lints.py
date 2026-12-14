"""Executable engineering lints replacing mechanically enforceable contributor and ADR prose.

Converts unstructured repository rules into deterministic CI checks:
- Rust C-ABI panic-isolation (`ffi_guard!` / `catch_unwind`) on every `pub extern "C" fn`
  after stripping Rust line comments, nested block comments, and string literals
- Rust workspace & crate Cargo.toml release profile (`panic = "unwind"`, `overflow-checks = true`, `license`)
- Rust FFI constructor/destructor pairing (`*_create` <-> `*_destroy`)
- Release hygiene (no tracked `_scratch/`, `.agents/`, `.env`, `*.log`, native binaries, or secret tokens)
- Windows host-path & UNC leak guard across repository source, config, and docs
- Live command & path validity for `CONTRIBUTING.md`
- Irrevocable commitment-tier & hardware-boundary invariants
"""
from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

from amr_sched.cvcr.commitment import (
    TIER_EXECUTING_HARD,
    TIER_IRREVOCABLE,
    TIER_SOFT,
    TIER_UNCOMMITTED,
)
from amr_sched.unified_runtime.commitment_guard import CommitmentGuard
from amr_sched.unified_runtime.map_maturity import HIL_BOUNDARY

ROOT = Path(__file__).resolve().parents[1]
EXTERN_C_RE = re.compile(r'pub\s+(?:unsafe\s+)?extern\s+"C"\s+fn\s+(\w+)')
WINDOWS_HOST_PATH_RE = re.compile(
    r'(?i)(?:\b[a-z]:[\\/]+(?:remote|users|home)[\\/]+|\\\\[a-z0-9_.-]+\\[a-z0-9_.$-]+)'
)
SECRET_PATTERNS = (
    re.compile(r'AKIA[0-9A-Z]{16}'),
    re.compile(r'ghp_[A-Za-z0-9]{36}'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)
FROZEN_HISTORICAL_HOSTPATH_ALLOWLIST = frozenset({
    'Tests/test_repo_engineering_lints.py',
    'experiments/cpsa_scientific_attribution/run_task4_literature_sok.py',
})


def _strip_rust_comments_and_strings(source: str) -> str:
    """Strip Rust `//` comments, nested `/* ... */` comments, and string literals while keeping `extern "C"`."""
    out: list[str] = []
    n = len(source)
    i = 0
    while i < n:
        ch = source[i]
        # Line comment
        if ch == '/' and i + 1 < n and source[i + 1] == '/':
            i += 2
            while i < n and source[i] != '\n':
                i += 1
            out.append(' ')
            continue
        # Nested block comment
        if ch == '/' and i + 1 < n and source[i + 1] == '*':
            depth = 1
            i += 2
            while i < n and depth > 0:
                if source[i] == '/' and i + 1 < n and source[i + 1] == '*':
                    depth += 1
                    i += 2
                elif source[i] == '*' and i + 1 < n and source[i + 1] == '/':
                    depth -= 1
                    i += 2
                else:
                    if source[i] == '\n':
                        out.append('\n')
                    i += 1
            out.append(' ')
            continue
        # Preserve `extern "C"` ABI marker so EXTERN_C_RE still matches cleanly.
        if source.startswith('extern "C"', i):
            out.append('extern "C"')
            i += len('extern "C"')
            continue
        # Raw string literal: r"...", r#"..."#, br#"..."#
        if ch in ('r', 'b') and (i == 0 or not (source[i - 1].isalnum() or source[i - 1] == '_')):
            j = i + 1
            if ch == 'b' and j < n and source[j] == 'r':
                j += 1
            if ch == 'r' or (ch == 'b' and j > i + 1):
                hashes = 0
                while j < n and source[j] == '#':
                    hashes += 1
                    j += 1
                if j < n and source[j] == '"':
                    j += 1
                    closing = '"' + ('#' * hashes)
                    end = source.find(closing, j)
                    if end == -1:
                        break
                    out.append('""')
                    i = end + len(closing)
                    continue
        # Normal string literal
        if ch == '"':
            i += 1
            while i < n:
                if source[i] == '\\':
                    i += 2
                    continue
                if source[i] == '"':
                    i += 1
                    break
                i += 1
            out.append('""')
            continue
        # Escaped or single-char literal (avoids swallowing Rust lifetimes like `'a`)
        if ch == "'":
            if i + 3 < n and source[i + 1] == '\\' and source[i + 3] == "'":
                out.append("' '")
                i += 4
                continue
            if i + 2 < n and source[i + 1] not in ('\n', "'") and source[i + 2] == "'":
                out.append("' '")
                i += 3
                continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _extract_rust_extern_c_bodies(source: str) -> list[tuple[str, str]]:
    """Extract `(fn_name, body_text)` pairs for every `pub extern "C" fn` from comment/string-stripped code."""
    cleaned = _strip_rust_comments_and_strings(source)
    results: list[tuple[str, str]] = []
    for match in EXTERN_C_RE.finditer(cleaned):
        name = match.group(1)
        brace_start = cleaned.find('{', match.end())
        if brace_start == -1:
            results.append((name, ''))
            continue
        depth = 0
        end = brace_start
        for idx in range(brace_start, len(cleaned)):
            ch = cleaned[idx]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    end = idx + 1
                    break
        results.append((name, cleaned[brace_start:end]))
    return results


def test_all_rust_extern_c_ffi_functions_are_panic_guarded():
    """Enforce CONTRIBUTING/ADR-001: every Rust C-ABI entry point must catch unwinds (non-comment code)."""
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


def test_rust_cargo_manifests_enforce_release_unwind_overflow_and_license():
    """Enforce FM-02/FM-11/FM-16: unified workspace release unwind + overflow-checks + crate licenses."""
    ws_manifest = tomllib.loads((ROOT / 'crates' / 'Cargo.toml').read_text(encoding='utf-8'))
    members = set(ws_manifest.get('workspace', {}).get('members', ()))
    assert {'reservation_core', 'spacetime_planner', 'adaptive_traffic_core'} <= members
    release_prof = ws_manifest.get('profile', {}).get('release', {})
    assert release_prof.get('panic') == 'unwind', f'Expected panic="unwind", got {release_prof!r}'
    assert release_prof.get('overflow-checks') is True, f'Expected overflow-checks=true, got {release_prof!r}'

    for member in sorted(members):
        crate_toml = ROOT / 'crates' / member / 'Cargo.toml'
        assert crate_toml.is_file(), f'Missing crate manifest: {crate_toml}'
        parsed = tomllib.loads(crate_toml.read_text(encoding='utf-8'))
        pkg = parsed.get('package', {})
        assert isinstance(pkg.get('license'), str) and pkg['license'].strip(), (
            f'crates/{member}/Cargo.toml missing non-empty package.license'
        )
        crate_rel = parsed.get('profile', {}).get('release', {})
        assert crate_rel.get('panic') != 'abort', (
            f'crates/{member}/Cargo.toml overrides release panic=abort'
        )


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
    """Enforce release hygiene: zero tracked scratch/agent/log/env paths, native binaries, or secrets."""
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

    tracked_binaries = [
        p for p in tracked
        if p.lower().endswith(('.dll', '.so', '.dylib', '.exe'))
    ]
    assert tracked_binaries == [], f'Tracked native binaries forbidden in Git: {tracked_binaries}'

    scan_paths = [
        ROOT / p for p in tracked
        if p.endswith(('.py', '.rs', '.ts', '.tsx', '.json', '.sh', '.cpp', '.md', '.toml', '.yml', '.yaml'))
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
    """Enforce zero machine-local Windows/UNC host paths across tracked source, config, docs, and active artifacts."""
    tracked = subprocess.check_output(
        ['git', '-C', str(ROOT), 'ls-files'],
        text=True,
        encoding='utf-8',
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).splitlines()
    exts = ('.py', '.rs', '.ts', '.tsx', '.json', '.sh', '.cpp', '.md', '.yml', '.yaml')
    leaks: list[str] = []
    for rel in tracked:
        if not rel.endswith(exts) or rel in FROZEN_HISTORICAL_HOSTPATH_ALLOWLIST:
            continue
        path = ROOT / rel
        if path.is_file() and WINDOWS_HOST_PATH_RE.search(path.read_text(encoding='utf-8', errors='ignore')):
            leaks.append(rel)
    assert leaks == [], f'Windows/UNC host-path leak detected in: {leaks}'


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
