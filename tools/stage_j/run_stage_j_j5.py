"""Run J5-dev UOK-RH mechanism ablations in explicit standard/stress regimes."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import asdict
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Any

for _variable in (
    "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_variable] = "1"
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.stage_j.ablation import (  # noqa: E402
    REFERENCE_UOK_CONFIG,
    paired_completed_metrics,
    stress_ablation_arms,
)
from amr_sched.stage_j.evidence import atomic_write_json, sha256_json  # noqa: E402
from tools.stage_j.run_stage_j_j2 import (  # noqa: E402
    ROW_SCHEMA,
    SOURCE_FILES,
    STATUSES,
    custody_path,
    empty_row,
    execute_isolated,
    existing_row,
    external_out_dir,
    persist_plan,
    plan_document,
    prepare_specs,
    read_json,
    require,
    run_cell_worker,
    validate_case_id,
    validate_row_custody,
    validate_worker_plan,
    write_row,
)


def stress_releases() -> list[float]:
    return [900.0 * index for index in range(10)]


def j5_specs(smoke: bool) -> list[dict[str, Any]]:
    if smoke:
        return [{
            "case_id": "smoke__uok_ref__2wagons", "track": "J5", "policy": "uok_rh",
            "fleet_size": 20, "horizon_s": 30000.0, "tape": "SMOKE",
            "arrival_s": [0.0, 0.0], "uok_config": asdict(REFERENCE_UOK_CONFIG),
            "regime": "SMOKE_ONLY", "family": "reference",
        }]
    specs = []
    for arm in stress_ablation_arms():
        record = arm.as_record()
        specs.append({
            **record, "track": "J5", "fleet_size": 20, "horizon_s": 30000.0,
            "tape": "D", "arrival_s": stress_releases(), "regime": "STRESS_D",
            "counterfactual": "DEVELOPMENT_MECHANISM_ABLATION_NO_FIELD_CLAIM",
        })
    # Pilots are the two explicitly requested expensive/configured reference arms.
    order = {"uok_ref": 0, "calibrated_val": 1}
    specs.sort(key=lambda row: (order.get(row["case_id"], 2), row["case_id"]))
    for policy in ("uok_rh", "strong_decoupled", "h7_m0_bnb"):
        case_id = "S100__uok_ref" if policy == "uok_rh" else f"S100__{policy}"
        specs.append({
            "case_id": case_id, "track": "J5", "policy": policy,
            "fleet_size": 100, "horizon_s": 86400.0, "tape": "S",
            "arrival_s": [round(75600.0 * index / 49, 3) for index in range(50)],
            "uok_config": asdict(REFERENCE_UOK_CONFIG) if policy == "uok_rh" else None,
            "family": "standard_anchor", "regime": "STANDARD_S100",
            "comparison_restriction": "Never attribute S100 differences to stress tape D mechanisms.",
        })
    if len(specs) != 21:
        raise ValueError("J5 full plan requires 18 D cells plus three S100 anchors")
    return specs


def _load_case(out_dir: Path, case_id: str) -> dict[str, Any]:
    return read_json(custody_path(out_dir, "artifacts", f"{validate_case_id(case_id)}.json"))["case"]


def neighbor_pairs(rows: list[dict[str, Any]], out_dir: Path) -> list[dict[str, Any]]:
    by_id = {row["case_id"]: row for row in rows}
    pairs = [("h7_m0_bnb", "uok_ref")]
    pairs.extend(("uok_ref", name) for name in (
        "no_hall_price", "no_val_gate", "lex_objective", "lcb_z0", "scen_1_1", "no_crn",
        "calibrated_val",
    ))
    pairs.append(("no_val_gate", "nominal_only"))
    pairs.extend((left, right) for left, right in (
        ("uok_ref", "det_evals_32"), ("det_evals_32", "det_evals_64"),
        ("det_evals_64", "det_evals_128"),
        ("wall_evals_32", "wall_evals_64"), ("wall_evals_64", "wall_evals_128"),
        ("wall_evals_128", "wall_evals_256"),
    ))
    result = []
    for left, right in pairs:
        if left not in by_id or right not in by_id:
            continue
        if by_id[left]["status"] != "OK" or by_id[right]["status"] != "OK":
            result.append({"left": left, "right": right, "status": "UNAVAILABLE",
                           "reason": "both neighbor rows must be OK for paired completed-ID metrics"})
            continue
        result.append({
            "left": left, "right": right, "status": "OK",
            **paired_completed_metrics(_load_case(out_dir, left), _load_case(out_dir, right)),
        })
    return result


def try_j2_reuse(spec: dict[str, Any], j2_dir: Path | None) -> dict[str, Any] | None:
    if spec["case_id"] != "S100__h7_m0_bnb" or j2_dir is None:
        return None
    j2_dir = external_out_dir(j2_dir)
    require(j2_dir.is_dir(), "--j2-dir must be an existing external directory")
    source = custody_path(j2_dir, "rows", "h7__S__N100.json")
    if not source.is_file():
        return None
    row = read_json(source)
    if (row.get("config_sha256") != spec["config_sha256"]
            or row.get("instance_sha256") != spec["instance_sha256"]
            or row.get("status") != "OK"):
        return None
    plan_path = custody_path(j2_dir, "", "plan.json")
    require(plan_path.is_file(), "J2 reuse requires its source custody plan")
    plan = read_json(plan_path)
    digest = plan.pop("plan_sha256", None)
    require(isinstance(digest, str) and sha256_json(plan) == digest,
            "J2 reuse source plan hash mismatch")
    require(plan.get("schema") == "stage-j.wave2-plan.v1" and plan.get("track") == "J2",
            "J2 reuse source plan schema or track mismatch")
    source_hashes = plan.get("source_sha256")
    require(isinstance(source_hashes, dict) and set(source_hashes) == set(SOURCE_FILES)
            and all(isinstance(value, str) and len(value) == 64 for value in source_hashes.values()),
            "J2 reuse source plan requires all custody source hashes")
    cells = plan.get("cells")
    require(isinstance(cells, list) and plan.get("case_count") == len(cells),
            "J2 reuse source plan cell count mismatch")
    matches = [cell for cell in cells if isinstance(cell, dict)
               and cell.get("track") == "J2" and cell.get("case_id") == "h7__S__N100"]
    require(len(matches) == 1, "J2 reuse requires a unique source plan cell")
    source_spec = {**matches[0], "plan_sha256": digest}
    validate_row_custody(row, source_spec, j2_dir)
    source_artifact = custody_path(j2_dir, "artifacts", "h7__S__N100.json")
    reused = json.loads(json.dumps(row, allow_nan=False))
    reused.update({"track": "J5", "case_id": spec["case_id"], "plan_sha256": spec["plan_sha256"]})
    reused["reuse_of"] = {
        "track": "J2", "case_id": "h7__S__N100", "plan_sha256": digest,
        "source_dir": str(j2_dir), "row_sha256": sha256(source.read_bytes()).hexdigest(),
        "artifact_sha256": sha256(source_artifact.read_bytes()).hexdigest(),
        "source_plan_file_sha256": sha256(plan_path.read_bytes()).hexdigest(),
        "reuse_basis": "EXACT_CONFIG_AND_INSTANCE_HASHES_WITH_VALIDATED_PLAN_ROW_AND_ARTIFACT",
    }
    reused["artifact_sha256s"] = {f"{spec['case_id']}.json": reused["reuse_of"]["artifact_sha256"]}
    reused["reason_codes"] = sorted(set(row["reason_codes"]) | {"EXACT_HASH_J2_REUSE"})
    return reused


def materialize_reuse(row: dict[str, Any], spec: dict[str, Any], out_dir: Path) -> None:
    origin = row["reuse_of"]
    source = custody_path(Path(origin["source_dir"]), "artifacts", f"{origin['case_id']}.json")
    payload = source.read_bytes()
    require(sha256(payload).hexdigest() == origin["artifact_sha256"],
            "J2 source artifact changed during reuse")
    target = custody_path(out_dir, "artifacts", f"{spec['case_id']}.json")
    if target.exists():
        require(target.read_bytes() == payload, "existing reused artifact differs")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                temporary = stream.name
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)
    require(sha256(target.read_bytes()).hexdigest() == origin["artifact_sha256"],
            "copied J2 artifact hash mismatch")
    validate_row_custody(row, spec, out_dir)


def cell_cap_s(spec: dict[str, Any]) -> float:
    if spec.get("regime") == "STANDARD_S100" and spec["policy"] == "uok_rh":
        return 900.0
    return 600.0


def execute_plan(specs: list[dict[str, Any]], out_dir: Path, deadline_s: float,
                 j2_dir: Path | None) -> list[dict[str, Any]]:
    import time
    started_ns = time.perf_counter_ns()
    rows: list[dict[str, Any]] = []
    pilots: list[float] = []
    for index, spec in enumerate(specs):
        previous = existing_row(spec, out_dir)
        if previous is not None:
            rows.append(previous)
            continue
        remaining = deadline_s - (time.perf_counter_ns() - started_ns) / 1e9
        estimate = sum(pilots) / len(pilots) if pilots else 0.0
        if remaining <= 0 or (index >= 2 and pilots and estimate * (len(specs) - index) > remaining):
            rows.extend(existing_row(item, out_dir) or empty_row(item, "NOT_RUN_BUDGET", [
                "TOTAL_DEADLINE_EXHAUSTED" if remaining <= 0 else
                f"PILOT_EXTRAPOLATED_REMAINING_{estimate * (len(specs) - index):.3f}s_EXCEEDS_{remaining:.3f}s",
            ]) for item in specs[index:])
            break
        reused = try_j2_reuse(spec, j2_dir)
        row = reused if reused is not None else execute_isolated(
            spec, out_dir, timeout_s=min(cell_cap_s(spec), max(0.001, remaining)),
            runner="tools.stage_j.run_stage_j_j5",
        )
        if reused is not None:
            materialize_reuse(row, spec, out_dir)
        rows.append(write_result(out_dir, row))
        if index < 2 and row["elapsed_s"] is not None:
            pilots.append(float(row["elapsed_s"]))
    for row in rows:
        write_row(out_dir, row)
    return rows


def write_result(out_dir: Path, row: dict[str, Any]) -> dict[str, Any]:
    write_row(out_dir, row)
    return row


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--full", action="store_true")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--j2-dir", type=Path)
    parser.add_argument("--wave1-digests", type=Path,
                        help="optional external Wave 1 digest JSON for standard S100 comparisons")
    parser.add_argument("--deadline-s", type=float, default=2100.0)
    mode.add_argument("--worker-json", help=argparse.SUPPRESS)
    parser.add_argument("--worker-out-dir", type=Path, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = make_parser().parse_args(argv)
        out = external_out_dir(args.out_dir)
        require(isfinite(args.deadline_s) and args.deadline_s >= 0.0,
                "deadline must be finite nonnegative seconds")
        if args.worker_out_dir is not None:
            require(args.worker_json is not None and external_out_dir(args.worker_out_dir) == out,
                    "--worker-out-dir must match --out-dir for a worker")
        if args.worker_json is not None:
            spec = json.loads(args.worker_json)
            validate_worker_plan(spec, out, "J5")
            row = run_cell_worker(spec, out)
            return 0 if row["status"] == "OK" else 1
        j2_dir = external_out_dir(args.j2_dir) if args.j2_dir is not None else None
        if j2_dir is not None:
            if not j2_dir.is_dir() or ROOT == j2_dir or ROOT in j2_dir.parents:
                raise ValueError("--j2-dir must be an existing external directory")
        specs = prepare_specs(j5_specs(args.smoke))
        wave1 = None
        if args.wave1_digests is not None:
            digest_path = args.wave1_digests.resolve(strict=True)
            wave1 = {
                "input_sha256": sha256(digest_path.read_bytes()).hexdigest(),
                "values": json.loads(digest_path.read_text(encoding="utf-8")),
                "comparison_scope": "STANDARD_S100_ONLY",
            }
        plan = plan_document(
            "J5", specs, deadline_s=args.deadline_s,
            extra={"wave1_reference_digests": wave1},
        )
        for spec in specs:
            spec["plan_sha256"] = plan["plan_sha256"]
        persist_plan(out, plan)
        if args.dry_run:
            print(json.dumps({"status": "DRY_RUN", "plan": str(out / "plan.json")}))
            return 0
        rows = execute_plan(specs, out, args.deadline_s, j2_dir)
        comparisons = neighbor_pairs([row for row in rows if row.get("case_id") in {
            arm.case_id for arm in stress_ablation_arms()
        }], out) if args.full else []
        atomic_write_json(custody_path(out, "", "index.json"), {
            "schema": ROW_SCHEMA, "track": "J5", "plan_sha256": plan["plan_sha256"],
            "case_count": len(rows), "regimes": ["STANDARD_S100", "STRESS_D"],
            "standard_anchor_wave1_comparison": wave1,
            "cross_regime_attribution": False, "neighbor_pairs": comparisons,
            "status_counts": {status: sum(row["status"] == status for row in rows)
                              for status in sorted(STATUSES)},
        })
        print(json.dumps({"case_count": len(rows), "status_counts": {
            status: sum(row["status"] == status for row in rows) for status in sorted(STATUSES)
        }}))
        return 0 if all(row["status"] == "OK" for row in rows) else 1
    except SystemExit as exc:
        return int(exc.code)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"INVALID_PLAN: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
