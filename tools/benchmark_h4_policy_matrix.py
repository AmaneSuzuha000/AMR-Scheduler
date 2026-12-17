"""Run the Stage-I smoke12 evidence suite or validate the deferred D2 design.

Examples (development model only, never physical actuation)::

    python -B tools/benchmark_h4_policy_matrix.py --suite smoke12 --development-only --verify-replay
    python -B tools/benchmark_h4_policy_matrix.py --suite d2 --development-only --validate-only

``--out-json result.json`` writes row summaries to that path and raw event
 evidence to the separate sibling ``result.events.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.unified_runtime.policy_matrix import (  # noqa: E402
    DECISION_TRACE_LIMIT,
    RECEIPT_TRACE_LIMIT,
    EvidenceError,
    build_d2_design,
    run_smoke12,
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True, choices=("smoke12", "d2"))
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--verify-replay", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--out-json", type=Path)
    parser.add_argument("--decision-trace-limit", type=int, default=DECISION_TRACE_LIMIT)
    parser.add_argument("--receipt-trace-limit", type=int, default=RECEIPT_TRACE_LIMIT)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        _require(args.development_only, "--development-only is mandatory")
        if args.suite == "smoke12":
            _require(args.verify_replay, "smoke12 requires --verify-replay")
            _require(not args.validate_only, "smoke12 does not accept --validate-only")
            _require(1 <= args.decision_trace_limit <= 128,
                     "--decision-trace-limit must be in [1, 128]")
            _require(2 <= args.receipt_trace_limit <= 256,
                     "--receipt-trace-limit must be in [2, 256]")
            report, events = run_smoke12(
                decision_trace_limit=args.decision_trace_limit,
                receipt_trace_limit=args.receipt_trace_limit,
            )
        else:
            _require(args.validate_only,
                     "D2 actual generation is deferred; --validate-only is mandatory")
            _require(not args.verify_replay, "D2 design-only mode does not execute replay")
            report, events = build_d2_design()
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
