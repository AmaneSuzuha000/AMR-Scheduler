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
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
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


D2_CHECKPOINT_SCHEMA = "stage-i3-d2-bound-checkpoint/2"
D2_SOURCE_PATHS = (
    "amr_sched/unified_runtime/development_tapes.py",
    "amr_sched/unified_runtime/policy_matrix.py",
    "amr_sched/unified_runtime/physical_9part_runtime.py",
    "amr_sched/unified_runtime/physical_policy.py",
    "amr_sched/unified_runtime/physical_projection.py",
    "amr_sched/unified_runtime/physical_receipts.py",
    "amr_sched/unified_runtime/delivery_kpis.py",
    "amr_sched/unified_runtime/r3_runtime.py",
    "amr_sched/unified_runtime/rf_mars_engine.py",
    "tools/benchmark_h4_policy_matrix.py",
)


def _fingerprint(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode("utf-8")).hexdigest()


def _source_hashes() -> dict[str, str]:
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in D2_SOURCE_PATHS}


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
    cases, artifacts = [], []
    for index, task in enumerate(tasks[:len(records)]):
        row_id = task["row_id"]
        record = records[row_id]
        row_path, event_path = _case_paths(row_dir, index, row_id)
        _require(record.get("task_sha256") == _fingerprint(task)
                 and record.get("row_file") == row_path.name
                 and record.get("event_file") == event_path.name,
                 f"Bound D2 checkpoint task/file binding differs for {row_id}")
        row = json.loads(row_path.read_text(encoding="utf-8"))
        event_case = json.loads(event_path.read_text(encoding="utf-8"))
        _require(_fingerprint(row) == record.get("row_sha256")
                 and _fingerprint(event_case) == record.get("event_sha256"),
                 f"Bound D2 resumed artifact hash differs for {row_id}")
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
    return checkpoint, cases, artifacts


def _run_bound_cli(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    mode = "pilot" if args.pilot else "full-grid"
    output = _external_output(args.out_json)
    checkpoint_path = output.with_name(output.stem + ".checkpoint.json")
    row_dir = output.with_name(output.stem + ".rows")
    tasks = d2_bound_plan(mode)
    plan_sha256 = _fingerprint(tasks)
    source_sha256 = _source_hashes()
    config_sha256 = _fingerprint({
        "mode": mode, "plan_sha256": plan_sha256,
        "decision_trace_limit": args.decision_trace_limit,
        "receipt_trace_limit": args.receipt_trace_limit,
        "worker_count": 1, "physical_actuation_enabled": False,
    })
    identity = {
        "mode": mode, "source_sha256": source_sha256,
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
    _require(_source_hashes() == source_sha256, "Bound D2 source changed during execution")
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
    except (EvidenceError, ValueError, RuntimeError, OSError) as exc:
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
