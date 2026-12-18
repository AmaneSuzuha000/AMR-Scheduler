#!/usr/bin/env python3
"""Guarded Stage I D0 original graduation delivery benchmark.

Examples (output must be outside the checkout)::

    python -B tools/benchmark_stage_i_delivery.py --development-only --validate-only
    python -B tools/benchmark_stage_i_delivery.py --development-only --smoke --out-json <external>
    python -B tools/benchmark_stage_i_delivery.py --development-only --full-grid --out-json <external>

The 540-row full grid is deliberately explicit and is not run by tests or smoke.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

for _variable in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_variable] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.stage_i_delivery import (  # noqa: E402
    SCHEMA_VERSION,
    design_manifest,
    run_suite,
    source_manifest,
    source_provenance,
    validate_design,
)


def _external_output(path: Path) -> Path:
    resolved = path.expanduser().resolve(strict=False)
    root = ROOT.resolve()
    if resolved == root or root in resolved.parents:
        raise ValueError("--out-json must be outside the repository checkout")
    return resolved


def _write_json(path: Path, report: dict[str, Any]) -> None:
    destination = _external_output(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--development-only",
        action="store_true",
        required=True,
        help="required acknowledgement: new development tapes only; no holdout or actuation",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-only", action="store_true", help="validate all 270 tapes; run nothing")
    mode.add_argument("--smoke", action="store_true", help="three traffic levels x two real policies")
    mode.add_argument("--full-grid", action="store_true", help="explicit 540-row development grid")
    parser.add_argument("--out-json", type=Path, help="external JSON destination; never inside checkout")
    parser.add_argument(
        "--execution-telemetry",
        action="store_true",
        help="record observational commitment and executed-conflict intervals; schedules are unchanged",
    )
    args = parser.parse_args(argv)

    if args.validate_only:
        validation = validate_design()
        provenance = source_provenance()
        report = {
            "schema_version": SCHEMA_VERSION,
            "mode": "validate-only",
            "development_only": True,
            "design": design_manifest(execution_telemetry=args.execution_telemetry),
            "source_sha256": source_manifest(),
            "provenance": provenance,
            "git_commit": provenance["git_commit"],
            "tracked_dirty": provenance["tracked_dirty"],
            "tracked_dirty_paths": provenance["tracked_dirty_paths"],
            "validation": validation,
            "status": "PASS" if validation["valid"] else "FAIL",
            "actuation_enabled": False,
        }
    else:
        report = run_suite(
            smoke=args.smoke,
            development_only=args.development_only,
            full_grid=args.full_grid,
            execution_telemetry=args.execution_telemetry,
        )
    if args.out_json is not None:
        _write_json(args.out_json, report)
    print(
        json.dumps(
            {
                "schema_version": report["schema_version"],
                "mode": report["mode"],
                "status": report["status"],
                "expected_rows": report.get("validation", report).get("expected_rows")
                if args.validate_only
                else report["expected_rows"],
                "row_count": report.get("row_count", 0),
                "simulator_runs": report.get("validation", {}).get("simulator_runs", len(report.get("rows", []))),
                "out_json": str(args.out_json) if args.out_json is not None else None,
                **({"execution_telemetry_enabled": True} if args.execution_telemetry else {}),
            },
            ensure_ascii=False,
            allow_nan=False,
        )
    )
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
