"""Stage J+ J-C paired suite with exact, fail-closed churn-control modes.

Only the isolated child executes historical code.  This module's imports are
therefore restricted to Stage J adapters and the Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import time
from pathlib import Path
from typing import Any

from amr_sched.stage_j.expert_pool import (
    DEFAULT_ASSET_ROOT,
    DEFAULT_MANIFEST,
    FROZEN_EXPERT_ORDER,
    atomic_write_json,
    ensure_external_out_dir,
    repo_head,
    stage_isolated_launcher,
)

ROOT = Path(__file__).resolve().parents[2]
PRIMARY_SEEDS = tuple(range(91001, 91021))
PILOT_SEEDS = (91991, 91992, 91993)
TOPOLOGIES = ("ring", "grid", "workshop")
MODES = ("native", "unified_change_budget", "unified_freeze_window")
SEALED_FILES = (
    "results/g3_fresh_blind_holdout.csv", "results/g5_pristine_blind_holdout.csv",
    "results/g4_val72_repair_ablation.csv", "docs/research/stage_g2_holdout_confirmatory.json",
)
for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[name] = "1"


def planned_rows(seeds: tuple[int, ...] = PRIMARY_SEEDS, *, control_seed_count: int = 6) -> list[dict[str, Any]]:
    rows = []
    control_seeds = tuple(seeds[:control_seed_count])
    for mode in MODES:
        selected = seeds if mode == "native" else control_seeds
        for seed, topology, expert in ((s, t, e) for s in selected for t in TOPOLOGIES for e in FROZEN_EXPERT_ORDER):
            rows.append({"schema_version": "stage-j.wave2.v1", "seed": seed, "topology": topology, "expert": expert, "mode": mode,
                         "row_id": f"{seed}:{topology}:{expert}:{mode}", "actuation_enabled": False})
    return rows


def _integers(value: Any) -> set[int]:
    if isinstance(value, bool):
        return set()
    if isinstance(value, int):
        return {value}
    if isinstance(value, str):
        return {int(x) for x in re.findall(r"(?<![A-Za-z0-9])\d{4,6}(?![A-Za-z0-9])", value)}
    if isinstance(value, dict):
        result = set()
        for item in value.values():
            result.update(_integers(item))
        return result
    if isinstance(value, list):
        result = set()
        for item in value:
            result.update(_integers(item))
        return result
    return set()


def sealed_seeds(root: Path = ROOT) -> set[int]:
    values = set()
    for relative in SEALED_FILES:
        path = root / relative
        if path.suffix == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    for key, value in row.items():
                        if "seed" in key.lower() or "episode" in key.lower():
                            values.update(_integers(value))
        else:
            values.update(_integers(json.loads(path.read_text(encoding="utf-8"))))
    return values


def assert_seed_disjoint(planned: list[int], *, root: Path = ROOT, sealed: set[int] | None = None) -> None:
    used = sealed_seeds(root) if sealed is None else sealed
    collision = set(planned) & used
    if collision:
        raise ValueError(f"planned seeds intersect sealed raw/derived seeds: {sorted(collision)}")


def dispatch_plan(rows: list[dict[str, Any]], *, batch_size: int = 5, seed: int = 91701) -> list[list[dict[str, Any]]]:
    if batch_size < 1 or batch_size > 5:
        raise ValueError("single-expert batch size must be in 1..5")
    order = list(range(len(rows)))
    random.Random(seed).shuffle(order)
    groups: dict[str, list[dict[str, Any]]] = {}
    for index in order:
        groups.setdefault(rows[index]["expert"], []).append(rows[index])
    expert_batches = {
        expert: [items[start:start + batch_size] for start in range(0, len(items), batch_size)]
        for expert, items in groups.items()
    }
    batches = []
    for round_index in range(max((len(items) for items in expert_batches.values()), default=0)):
        for expert in FROZEN_EXPERT_ORDER:
            expert_rounds = expert_batches.get(expert, [])
            if round_index >= len(expert_rounds):
                continue
            batch = expert_rounds[round_index]
            if len({row["expert"] for row in batch}) != 1:
                raise RuntimeError("mixed-expert batch is forbidden")
            batches.append(batch)
    return batches


def _base_document(rows: list[dict[str, Any]], status: str) -> dict[str, Any]:
    return {"schema_version": "stage-j.wave2.v1", "status": status, "development_only": True,
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
            "no_T2_claim": True, "physical_safety_shield": "UNKNOWN", "evaluation_scope": "SCOPED_DIAGNOSTIC",
            "expert_order": list(FROZEN_EXPERT_ORDER), "planned_row_count": len(rows),
            "rows": rows, "wall_clock": "time.perf_counter_ns", "batch_rss": "OS peak process working set"}


def _missing_rows(rows: list[dict[str, Any]], status: str, error: Any = None) -> list[dict[str, Any]]:
    return [{**row, "status": status, "error": error} for row in rows]


def execute_rows(rows: list[dict[str, Any]], out_dir: Path, *, timeout_s: float = 20.0,
                 deadline_s: float = 2280.0, batch_size: int = 5,
                 asset_root: Path = DEFAULT_ASSET_ROOT, manifest: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    started = time.perf_counter_ns()
    launcher = stage_isolated_launcher(out_dir / "launcher", ROOT / "tools/stage_j/legacy_worker.py", repo_head(ROOT),
                                       timeout_s=timeout_s, max_output_bytes=256 * 1024 * 1024,
                                       original_asset_root=asset_root, original_manifest_path=manifest)
    result_rows: list[dict[str, Any]] = []
    batches = []
    for batch in dispatch_plan(rows, batch_size=batch_size):
        elapsed = (time.perf_counter_ns() - started) / 1e9
        if elapsed >= deadline_s:
            result_rows.extend(_missing_rows(batch, "DEADLINE"))
            continue
        response = launcher.run("run_batch", {"instances": batch})
        batches.append({"experts": [batch[0]["expert"]], "instance_count": len(batch), "status": response.status,
                        "batch_peak_rss_bytes": (response.payload or {}).get("batch_peak_rss_bytes")})
        if response.status != "OK":
            status = "TIMEOUT" if response.error and response.error.get("type") == "worker_timeout" else "UNAVAILABLE" if response.status == "UNAVAILABLE" else "ERROR"
            result_rows.extend(_missing_rows(batch, status, response.error))
            continue
        returned_rows = response.payload.get("rows") if isinstance(response.payload, dict) else None
        if not isinstance(returned_rows, list):
            result_rows.extend(_missing_rows(batch, "ERROR", {"type": "invalid_worker_response", "message": "rows must be a list"}))
            continue
        expected_keys = [(row["seed"], row["topology"], row["expert"], row["mode"]) for row in batch]
        actual_keys = [(row.get("seed"), row.get("topology"), row.get("expert"), row.get("mode"))
                       for row in returned_rows if isinstance(row, dict)]
        invalid_metadata = any(
            row.get("status") not in {"OK", "ERROR", "UNAVAILABLE", "TIMEOUT", "DEADLINE"}
            or row.get("actuation_enabled", False) is not False
            or row.get("schema_version", "stage-j.wave2.v1") != "stage-j.wave2.v1"
            for row in returned_rows if isinstance(row, dict)
        )
        if len(returned_rows) != len(actual_keys) or len(set(actual_keys)) != len(actual_keys) \
                or len(actual_keys) != len(expected_keys) or set(actual_keys) != set(expected_keys) or invalid_metadata:
            result_rows.extend(_missing_rows(batch, "ERROR", {"type": "invalid_worker_response", "message": "duplicate, missing, or unexpected row keys"}))
            continue
        returned = {key: row for key, row in zip(actual_keys, returned_rows)}
        for row in batch:
            key = (row["seed"], row["topology"], row["expert"], row["mode"])
            merged = {**row, **returned[key]}
            merged.update({"schema_version": row["schema_version"], "row_id": row["row_id"], "actuation_enabled": False})
            result_rows.append(merged)
    by_instance: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for row in result_rows:
        by_instance.setdefault((row["seed"], row["topology"]), []).append(row)
    pairing_errors = []
    for key, items in by_instance.items():
        good = [r for r in items if r["status"] == "OK"]
        if len({r.get("scenario_sha") for r in good}) > 1:
            pairing_errors.append({"key": key, "reason": "SCENARIO_SHA_MISMATCH"})
        if len({r.get("initial_obs_sha256") for r in good}) > 1:
            pairing_errors.append({"key": key, "reason": "INITIAL_OBS_SHA_MISMATCH"})
    complete = bool(result_rows) and len(result_rows) == len(rows) and not pairing_errors and all(r["status"] == "OK" for r in result_rows)
    return {**_base_document(result_rows, "COMPLETE" if complete else "INCOMPLETE"),
            "pairing_errors": pairing_errors, "batches": batches, "wall_elapsed_s": (time.perf_counter_ns() - started) / 1e9}


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--smoke", action="store_true")
    group.add_argument("--full", action="store_true")
    parser.add_argument("--deadline-s", type=float, default=2280.0)
    parser.add_argument("--batch-timeout-s", type=float, default=20.0)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, default=DEFAULT_ASSET_ROOT)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        out = ensure_external_out_dir(args.out_dir, ROOT)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "INVALID_OUTPUT_PATH", "error": str(exc)}, ensure_ascii=False))
        return 2

    assert_seed_disjoint(list(PRIMARY_SEEDS + PILOT_SEEDS))
    rows = planned_rows((91991,) if args.smoke else PRIMARY_SEEDS)
    if args.smoke:
        rows = [r for r in rows if r["expert"] in {"rule_v10", "IJCAI26_PGMPO"}]
    if args.dry_run:
        document = _base_document(rows, "DRY_RUN")
        atomic_write_json(out / "jc_plan.json", document)
        print(json.dumps({"status": "DRY_RUN", "planned_rows": len(rows)}, ensure_ascii=False))
        return 0
    if args.full:
        pilot_plan = planned_rows(PILOT_SEEDS, control_seed_count=1)
        pilot = execute_rows(pilot_plan, out, timeout_s=args.batch_timeout_s,
                             deadline_s=min(args.deadline_s * .25, args.deadline_s), batch_size=5,
                             asset_root=args.asset_root, manifest=args.manifest)
        atomic_write_json(out / "jc_pilot.json", pilot)
        elapsed = float(pilot["wall_elapsed_s"])
        remaining = args.deadline_s - elapsed
        projected = elapsed * len(rows) / max(1, len(pilot["rows"]))
        if pilot["status"] != "COMPLETE" or 1.2 * projected > remaining:
            atomic_write_json(out / "jc_results.json", {**_base_document([], "PILOT_DEADLINE_GUARD"), "pilot": pilot,
                                                         "projected_remaining_s": projected, "remaining_budget_s": remaining})
            return 2
        effective_deadline = max(1.0, remaining)
    else:
        effective_deadline = args.deadline_s
    result = execute_rows(rows, out, timeout_s=args.batch_timeout_s, deadline_s=effective_deadline,
                          asset_root=args.asset_root, manifest=args.manifest)
    atomic_write_json(out / "jc_results.json", result)
    print(json.dumps({"status": result["status"], "rows": len(result["rows"]), "wall_elapsed_s": result["wall_elapsed_s"]}, ensure_ascii=False))
    return 0 if result["status"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
