"""Run the Stage-I smoke12 evidence suite or validate the deferred D2 design.

Examples (development model only, never physical actuation)::

    python -B tools/benchmark_h4_policy_matrix.py --suite smoke12 --development-only --verify-replay
    python -B tools/benchmark_h4_policy_matrix.py --suite d2 --development-only --validate-only
    python -B tools/benchmark_h4_policy_matrix.py --suite d2 --bound-tapes --development-only --validate-only
    python -B tools/benchmark_h4_policy_matrix.py --suite d2 --bound-tapes --development-only --pilot --out-json /external/pilot.json

``--out-json result.json`` writes row summaries to that path and raw event
 evidence to the separate sibling ``result.events.json``.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import platform
import subprocess
import sys
from functools import lru_cache
from hashlib import sha256
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    D2_DECISION_TRACE_LIMIT,
    D2_RECEIPT_TRACE_LIMIT,
    DECISION_TRACE_LIMIT,
    RECEIPT_TRACE_LIMIT,
    EvidenceError,
    build_d2_bound_design,
    build_d2_design,
    d2_bound_plan,
    d2_runtime_settings,
    d2_scenario_identity,
    run_d2_bound,
    run_smoke12,
    validate_case,
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _event_path(path: Path) -> Path:
    suffix = path.suffix or ".json"
    return path.with_name(f"{path.stem}.events{suffix}")


def write_outputs(
    path: Path,
    report: dict[str, Any],
    events: dict[str, Any],
) -> dict[str, Any]:
    """Write finite UTF-8 JSON and keep raw events out of the summary document."""
    event_path = _event_path(path)
    _require(event_path != path, "Summary and event evidence paths must differ")
    _require(path.parent.is_dir(), f"Output directory does not exist: {path.parent}")
    output = dict(report)
    output["event_evidence_file"] = event_path.name
    output["event_evidence_separate"] = True
    # Serialize before writing either file so non-finite evidence cannot leave a
    # apparently complete summary beside a missing event document.
    summary_text = _json_text(output)
    event_text = _json_text(events)
    path.write_text(summary_text, encoding="utf-8")
    event_path.write_text(event_text, encoding="utf-8")
    return output


D2_CHECKPOINT_SCHEMA = "stage-i3-d2-bound-checkpoint/3"
D2_RESUME_IDENTITY_SCHEMA = "stage-i3-d2-resume-identity/1"
D2_SOURCE_ROOTS = (
    "amr_sched.unified_runtime.policy_matrix",
    "tools.benchmark_h4_policy_matrix",
)


def _fingerprint(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode("utf-8")).hexdigest()


def _source_hashes() -> dict[str, str]:
    return _behavior_source_manifest()["files"]


def _file_sha256(path: Path) -> str:
    _require(path.is_file(), "A D2 identity input is missing or is not a regular file")
    return sha256(path.read_bytes()).hexdigest()


def _module_file(module: str) -> Path | None:
    base = ROOT.joinpath(*module.split("."))
    source = base.with_suffix(".py")
    if source.is_file():
        return source
    initializer = base / "__init__.py"
    return initializer if initializer.is_file() else None


def _module_imports(path: Path, module: str) -> set[str]:
    """Resolve static and function-local imports without importing optional algorithms."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.name)
    package = module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            keep = len(package) - node.level + 1
            _require(keep >= 0, "D2 source import escapes its package")
            parts = package[:keep]
        else:
            parts = []
        if node.module:
            parts.extend(node.module.split("."))
        base = ".".join(parts)
        if base:
            found.add(base)
        for alias in node.names:
            if alias.name != "*":
                found.add(".".join((*parts, alias.name)) if parts else alias.name)
    return found


@lru_cache(maxsize=4096)
def _cached_module_imports(module: str, name: str, content_sha256: str) -> frozenset[str]:
    # The digest is part of the key even though parsing needs only the current file.
    del content_sha256
    return frozenset(_module_imports(ROOT / name, module))


def _source_imports(module: str, path: Path) -> frozenset[str]:
    name = path.relative_to(ROOT).as_posix()
    return _cached_module_imports(module, name, _file_sha256(path))


def _dependency_closure() -> set[str]:
    pending = list(D2_SOURCE_ROOTS)
    modules: dict[str, Path] = {}
    while pending:
        module = pending.pop()
        if module in modules or not module.startswith(("amr_sched", "tools")):
            continue
        path = _module_file(module)
        if path is None:
            # ``from package import attribute`` also yields package.attribute.
            continue
        modules[module] = path
        # Package exports are initialization inputs, not D2 dependency roots.
        if path.name == "__init__.py" and module not in D2_SOURCE_ROOTS:
            continue
        pending.extend(sorted(_source_imports(module, path) - modules.keys(), reverse=True))
    files = {path.relative_to(ROOT).as_posix() for path in modules.values()}
    for name in tuple(files):
        parts = PurePosixPath(name).parts
        for index in range(1, len(parts)):
            initializer = PurePosixPath(*parts[:index], "__init__.py").as_posix()
            if (ROOT / initializer).is_file():
                files.add(initializer)
    return files


@lru_cache(maxsize=1)
def _package_distributions() -> dict[str, list[str]]:
    return metadata.packages_distributions()


def _dependency_versions(files: set[str]) -> dict[str, str]:
    roots = set()
    for name in sorted(files):
        module = name.removesuffix(".py").replace("/", ".")
        for imported in _source_imports(module, ROOT / name):
            root = imported.split(".")[0]
            if root and root not in sys.stdlib_module_names and root not in {"amr_sched", "tools", "__future__"}:
                roots.add(root)
    # Static closure includes explicitly optional integrations; only loaded
    # third-party modules are effective dependencies of this D2 interpreter.
    roots = {root for root in roots if any(
        name == root or name.startswith(root + ".") for name in sys.modules
    )}
    distributions = _package_distributions()
    versions = {}
    for root in sorted(roots):
        names = distributions.get(root, [root])
        for name in sorted(names):
            try:
                versions[name] = metadata.version(name)
            except metadata.PackageNotFoundError as exc:
                raise EvidenceError(f"D2 dependency version is unavailable for {name}") from exc
    return versions


def _behavior_source_manifest() -> dict[str, Any]:
    files = _dependency_closure()
    hashes = {name: _file_sha256(ROOT / name) for name in sorted(files)}
    return {
        "schema_version": "stage-i3-d2-source-manifest/1",
        "roots": list(D2_SOURCE_ROOTS),
        "files": hashes,
        "source_bundle_sha256": _fingerprint(hashes),
    }


def _native_identity() -> dict[str, Any]:
    from amr_sched import rust_reservation

    loaded = rust_reservation._LIB is not None
    result: dict[str, Any] = {
        "reservation_backend": "native" if loaded else "python_fallback",
        "binaries": {},
    }
    if loaded:
        _require(isinstance(rust_reservation._LIB_PATH, str) and rust_reservation._LIB_PATH,
                 "Loaded D2 reservation backend has no effective binary")
        binary = Path(rust_reservation._LIB_PATH)
        result["binaries"]["reservation_core"] = {
            "content_sha256": _file_sha256(binary),
            "size_bytes": binary.stat().st_size,
        }
    return result


def _python_identity() -> dict[str, Any]:
    return {
        "implementation": sys.implementation.name,
        "version": list(sys.implementation.version),
        "version_text": sys.version,
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "byteorder": sys.byteorder,
        "optimize": sys.flags.optimize,
        "utf8_mode": sys.flags.utf8_mode,
    }


def _git_output(*arguments: str) -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(ROOT), *arguments], check=False,
            capture_output=True, text=True, encoding="utf-8", timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EvidenceError(f"Cannot obtain D2 Git identity: {arguments[0]}") from exc
    _require(completed.returncode == 0, f"Cannot obtain D2 Git identity: {arguments[0]}")
    return completed.stdout


def _git_identity(paths: set[str]) -> dict[str, Any]:
    commit = _git_output("rev-parse", "HEAD^{commit}").strip()
    tree = _git_output("rev-parse", "HEAD^{tree}").strip()
    _require(len(commit) in {40, 64} and len(tree) in {40, 64}
             and all(char in "0123456789abcdef" for char in commit + tree),
             "D2 Git commit/tree identity is malformed")
    arguments = sorted(paths)
    tracked = set(_git_output("ls-files", "-z", "--", *arguments).split("\0"))
    tracked.discard("")
    raw = _git_output(
        "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *arguments,
    ).split("\0")
    changes = []
    index = 0
    while index < len(raw):
        entry = raw[index]
        index += 1
        if not entry:
            continue
        _require(len(entry) > 3, "D2 Git status entry is malformed")
        status, name = entry[:2], entry[3:]
        changes.append({"path": name, "status": status})
        if "R" in status or "C" in status:
            index += 1
    _require(set(tracked) <= set(arguments)
             and all(row["path"] in arguments for row in changes),
             "D2 Git tracked-source disclosure is inconsistent")
    return {
        "commit": commit,
        "tree": tree,
        "tracked_source_count": len(tracked),
        "untracked_source_paths": sorted(set(arguments) - tracked),
        "local_changes": changes,
        "local_changes_limited_to_behavior_inputs": True,
    }


def _d2_runtime_identity() -> dict[str, Any]:
    source = _behavior_source_manifest()
    behavior = {
        "source": source,
        "scenario": d2_scenario_identity(),
        "native": _native_identity(),
        "python": _python_identity(),
        "dependencies": _dependency_versions(set(source["files"])),
        "settings": d2_runtime_settings(),
    }
    result = {
        "schema_version": D2_RESUME_IDENTITY_SCHEMA,
        **behavior,
        "deterministic_behavior_sha256": _fingerprint(behavior),
        "git": _git_identity(set(source["files"])),
    }
    result["identity_sha256"] = _fingerprint(result)
    return result


def _atomic_json(path: Path, value: Any) -> None:
    text = _json_text(value)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _external_output(path: Path) -> Path:
    resolved = path.resolve()
    _require(resolved.parent.is_dir(), f"Output directory does not exist: {resolved.parent}")
    try:
        resolved.relative_to(ROOT.resolve())
    except ValueError:
        return resolved
    raise EvidenceError("Bound D2 actual outputs must be outside the checkout")


def _case_paths(row_dir: Path, index: int, row_id: str) -> tuple[Path, Path]:
    stem = f"{index:03d}-" + row_id.replace("/", "__")
    return row_dir / f"{stem}.row.json", row_dir / f"{stem}.event.json"


def _load_resumed_cases(
    checkpoint_path: Path, row_dir: Path, tasks: list[dict[str, Any]],
    expected_identity: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    _require(not checkpoint_path.is_symlink() and not row_dir.is_symlink() and row_dir.is_dir(),
             "Bound D2 resume paths must be a stable checkpoint and row directory")
    checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    _require(isinstance(checkpoint, dict)
             and checkpoint.get("schema_version") == D2_CHECKPOINT_SCHEMA,
             "Bound D2 checkpoint schema differs")
    for key, value in expected_identity.items():
        _require(checkpoint.get(key) == value, f"Bound D2 checkpoint {key} differs")
    records = checkpoint.get("records")
    _require(isinstance(records, dict) and len(records) <= len(tasks),
             "Bound D2 checkpoint records are invalid")
    expected_ids = [task["row_id"] for task in tasks]
    _require(set(records) == set(expected_ids[:len(records)]),
             "Bound D2 resume must be an unmodified completed prefix")
    _require(type(checkpoint.get("complete")) is bool,
             "Bound D2 checkpoint completion marker is invalid")
    cases, artifacts = [], []
    expected_files = set()
    for index, task in enumerate(tasks[:len(records)]):
        row_id = task["row_id"]
        record = records[row_id]
        _require(isinstance(record, dict) and record.get("row_id") == row_id,
                 f"Bound D2 checkpoint record identity differs for {row_id}")
        row_path, event_path = _case_paths(row_dir, index, row_id)
        expected_files.update((row_path.name, event_path.name))
        _require(record.get("task_sha256") == _fingerprint(task)
                 and record.get("row_file") == row_path.name
                 and record.get("event_file") == event_path.name,
                 f"Bound D2 checkpoint task/file binding differs for {row_id}")
        _require(not row_path.is_symlink() and not event_path.is_symlink()
                 and row_path.is_file() and event_path.is_file()
                 and row_path.resolve().parent == row_dir.resolve()
                 and event_path.resolve().parent == row_dir.resolve(),
                 f"Bound D2 resumed artifact path is unstable for {row_id}")
        row = json.loads(row_path.read_text(encoding="utf-8"))
        event_case = json.loads(event_path.read_text(encoding="utf-8"))
        _require(_fingerprint(row) == record.get("row_sha256")
                 and _fingerprint(event_case) == record.get("event_sha256"),
                 f"Bound D2 resumed artifact hash differs for {row_id}")
        _require(isinstance(row, dict) and isinstance(event_case, dict)
                 and isinstance(event_case.get("event"), dict),
                 f"Bound D2 resumed artifact JSON is malformed for {row_id}")
        _require(row.get("row_id") == row_id
                 and record.get("status") == row.get("status")
                 and record.get("completion_status") == row.get("completion_status"),
                 f"Bound D2 resumed row/record identity differs for {row_id}")
        case = {"row": row, **event_case}
        _require(case["event"].get("row_id") == row_id,
                 f"Bound D2 resumed event identity differs for {row_id}")
        if row.get("status") == "valid":
            validate_case(case)
        else:
            _require(row.get("status") == "invalid" and row.get("evidence_valid") is False
                     and bool(row.get("failure_reason")),
                     f"Bound D2 resumed failure is incomplete for {row_id}")
        cases.append(case)
        artifacts.append(record)
    actual_files = {entry.name for entry in row_dir.iterdir()}
    _require(actual_files == expected_files,
             "Bound D2 row directory contains missing or unexpected artifacts")
    return checkpoint, cases, artifacts


def _run_bound_cli(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    mode = "pilot" if args.pilot else "full-grid"
    output = _external_output(args.out_json)
    checkpoint_path = output.with_name(output.stem + ".checkpoint.json")
    row_dir = output.with_name(output.stem + ".rows")
    tasks = d2_bound_plan(mode)
    plan_sha256 = _fingerprint(tasks)
    runtime_identity = _d2_runtime_identity()
    config_sha256 = _fingerprint({
        "mode": mode, "plan_sha256": plan_sha256,
        "decision_trace_limit": args.decision_trace_limit,
        "receipt_trace_limit": args.receipt_trace_limit,
        "worker_count": 1, "physical_actuation_enabled": False,
    })
    identity = {
        "mode": mode, "runtime_identity": runtime_identity,
        "plan_sha256": plan_sha256, "config_sha256": config_sha256,
    }
    if args.resume:
        _require(checkpoint_path.is_file(), "Cannot resume a missing bound D2 checkpoint")
        checkpoint, prior, artifacts = _load_resumed_cases(
            checkpoint_path, row_dir, tasks, identity,
        )
    else:
        _require(not checkpoint_path.exists() and not output.exists() and not row_dir.exists(),
                 "Bound D2 output exists; use --resume with its exact checkpoint")
        row_dir.mkdir()
        checkpoint = {**identity, "schema_version": D2_CHECKPOINT_SCHEMA,
                      "records": {}, "complete": False}
        prior, artifacts = [], []
        _atomic_json(checkpoint_path, checkpoint)

    def persist(case: dict[str, Any]) -> None:
        index = len(checkpoint["records"])
        row_id = case["row"]["row_id"]
        _require(index < len(tasks) and tasks[index]["row_id"] == row_id,
                 "Bound D2 execution order differs from its checkpoint plan")
        row_path, event_path = _case_paths(row_dir, index, row_id)
        event_case = {key: case[key] for key in ("event", "decision_payload", "outcome_payload")
                      if key in case}
        record = {
            "row_id": row_id, "task_sha256": _fingerprint(tasks[index]),
            "row_file": row_path.name, "event_file": event_path.name,
            "row_sha256": _fingerprint(case["row"]),
            "event_sha256": _fingerprint(event_case),
            "status": case["row"]["status"],
            "completion_status": case["row"]["completion_status"],
        }
        _atomic_json(row_path, case["row"])
        _atomic_json(event_path, event_case)
        checkpoint["records"][row_id] = record
        artifacts.append(record)
        _atomic_json(checkpoint_path, checkpoint)

    report, _ = run_d2_bound(
        mode, decision_trace_limit=args.decision_trace_limit,
        receipt_trace_limit=args.receipt_trace_limit,
        prior_cases=prior, on_case=persist,
    )
    _require(_d2_runtime_identity() == runtime_identity,
             "Bound D2 runtime/source/scenario/environment changed during execution")
    report.update({
        **identity, "resumed_row_count": len(prior),
        "checkpoint_file": checkpoint_path.name,
        "row_event_directory": row_dir.name,
        "row_artifacts": artifacts,
        "event_evidence_separate": True,
        "unique_event_file_per_row": True,
    })
    _atomic_json(output, report)
    checkpoint["complete"] = True
    checkpoint["summary_sha256"] = _fingerprint(report)
    _atomic_json(checkpoint_path, checkpoint)
    return report, 0 if report["evidence_valid"] else 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True, choices=("smoke12", "d2"))
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--verify-replay", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--bound-tapes", action="store_true", help="Opt into version-2 frozen development tapes")
    parser.add_argument("--pilot", action="store_true", help="One predeclared scarce triple and exact repeats")
    parser.add_argument("--full-grid", action="store_true", help="90 development rows; never implied by validation")
    parser.add_argument("--resume", action="store_true", help="Resume the exact external checkpoint prefix")
    parser.add_argument("--out-json", type=Path)
    parser.add_argument("--decision-trace-limit", type=int)
    parser.add_argument("--receipt-trace-limit", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        _require(args.development_only, "--development-only is mandatory")
        if args.suite == "smoke12":
            _require(not args.bound_tapes and not args.pilot and not args.full_grid and not args.resume,
                     "smoke12 does not accept bound-tape v2 options")
            _require(args.verify_replay, "smoke12 requires --verify-replay")
            _require(not args.validate_only, "smoke12 does not accept --validate-only")
            decision_limit = DECISION_TRACE_LIMIT if args.decision_trace_limit is None else args.decision_trace_limit
            receipt_limit = RECEIPT_TRACE_LIMIT if args.receipt_trace_limit is None else args.receipt_trace_limit
            _require(1 <= decision_limit <= 128, "--decision-trace-limit must be in [1, 128]")
            _require(2 <= receipt_limit <= 256, "--receipt-trace-limit must be in [2, 256]")
            report, events = run_smoke12(
                decision_trace_limit=decision_limit, receipt_trace_limit=receipt_limit,
            )
        elif not args.bound_tapes:
            _require(not args.pilot and not args.full_grid and not args.resume,
                     "Legacy D2 requires the explicit --bound-tapes version flag for v2 options")
            _require(args.validate_only,
                     "D2 actual generation is deferred; --validate-only is mandatory")
            _require(not args.verify_replay, "D2 design-only mode does not execute replay")
            report, events = build_d2_design()
        else:
            _require(not args.verify_replay, "D2 bound-tape mode does not accept --verify-replay")
            _require(sum((args.validate_only, args.pilot, args.full_grid)) == 1,
                     "Bound D2 requires exactly one of --validate-only, --pilot, --full-grid")
            decision_limit = D2_DECISION_TRACE_LIMIT if args.decision_trace_limit is None else args.decision_trace_limit
            receipt_limit = D2_RECEIPT_TRACE_LIMIT if args.receipt_trace_limit is None else args.receipt_trace_limit
            _require(1 <= decision_limit <= 4096, "Bound decision trace limit must be in [1, 4096]")
            _require(2 <= receipt_limit <= 4096, "Bound receipt trace limit must be in [2, 4096]")
            args.decision_trace_limit, args.receipt_trace_limit = decision_limit, receipt_limit
            if args.validate_only:
                _require(not args.resume, "Validate-only does not accept --resume")
                report, events = build_d2_bound_design()
            else:
                _require(args.out_json is not None, "Bound D2 actual modes require external --out-json")
                output, return_code = _run_bound_cli(args)
                print(_json_text(output), end="")
                return return_code
        output = write_outputs(args.out_json, report, events) if args.out_json else report
        print(_json_text(output), end="")
        return 0 if report["evidence_valid"] else 2
    except (EvidenceError, ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
        print(_json_text({
            "schema_version": "stage-i2-policy-matrix-cli/1",
            "development_only": True,
            "suite": args.suite,
            "status": "invalid",
            "evidence_valid": False,
            "reason": str(exc),
            "field_acceptance": False,
        }), end="")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
