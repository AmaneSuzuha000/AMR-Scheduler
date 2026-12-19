"""Run Stage J+ physical replay/factor evidence without changing legacy runtime.

Examples (the destination must resolve outside this checkout)::

    python -B -m tools.stage_j.run_stage_j --suite smoke --policies uok_rh --out-dir X
    python -B -m tools.stage_j.run_stage_j --suite factors --policies strong h7 --dry-run --out-dir X
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter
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

from amr_sched.stage_j.evidence import (  # noqa: E402
    CASE_SCHEMA_VERSION,
    INDEX_SCHEMA_VERSION,
    build_case_evidence,
    canonical_json,
    ensure_external_out_dir,
    failure_case,
    sha256_json,
    write_case,
    write_index,
)
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.rf_mars_engine import capture_decision_trace  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from tools.benchmark_stage_i_100agv import (  # noqa: E402
    FULL_SETTINGS,
    SCENARIO_ID,
    SMOKE_SETTINGS,
    build_config,
    build_workload,
)

POLICY_ALIASES = {
    "strong": "strong_decoupled", "strong_decoupled": "strong_decoupled",
    "h7": "h7_m0_bnb", "h7_m0_bnb": "h7_m0_bnb",
    "uok_rh": "uok_rh",
}
POLICY_ORDER = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
LATENCY_MAPPING = {"zero": "zero", "measured": "measured_wall"}
TIMING_PROFILES = ("T1_industry_timing", "F1_default")
DEFAULT_SEED = 20261217
_RELATED_SOURCES = (
    "tools/stage_j/run_stage_j.py",
    "amr_sched/stage_j/evidence.py",
    "amr_sched/stage_j/clocks.py",
    "amr_sched/stage_j/decision_contract.py",
    "amr_sched/stage_j/term_registry.py",
    "amr_sched/unified_runtime/objective_contract.py",
    "amr_sched/unified_runtime/rf_mars_engine.py",
    "amr_sched/unified_runtime/physical_9part_runtime.py",
    "amr_sched/rf_mars/concurrency_telemetry.py",
    "amr_sched/algorithms/uok_rh.py",
    "tools/benchmark_stage_i_100agv.py",
)


class StageJError(ValueError):
    """Invalid plan or unavailable evidence capability."""


class LatencyUnsupported(RuntimeError):
    """The real engine did not activate the requested measured-wall mode."""


def _plain(value: Any) -> Any:
    return json.loads(canonical_json(value))


def normalize_policies(values: list[str] | tuple[str, ...] | None) -> tuple[list[str], dict[str, str]]:
    """Accept aliases, actual names, repeated options, and comma-separated values."""
    raw = list(values) if values else list(POLICY_ORDER)
    requested: list[str] = []
    for value in raw:
        requested.extend(part.strip() for part in value.split(",") if part.strip())
    if not requested:
        raise StageJError("--policies must contain at least one policy")
    unknown = sorted({name for name in requested if name not in POLICY_ALIASES})
    if unknown:
        raise StageJError(
            f"unsupported policies {unknown}; accepted aliases/names: {sorted(POLICY_ALIASES)}"
        )
    mapping = {name: POLICY_ALIASES[name] for name in requested}
    selected = {POLICY_ALIASES[name] for name in requested}
    policies = [policy for policy in POLICY_ORDER if policy in selected]
    return policies, mapping


def timing_profile(value: str) -> str:
    if value not in TIMING_PROFILES:
        raise argparse.ArgumentTypeError(
            f"unknown timing profile {value!r}; no T2 timing/calibration asset exists. "
            "Use T1_industry_timing or sensitivity-only F1_default."
        )
    return value


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("replay", "factors", "smoke"), default="smoke")
    parser.add_argument(
        "--policies", nargs="+", default=None,
        help="one or more of strong/strong_decoupled h7/h7_m0_bnb uok_rh; commas also accepted",
    )
    parser.add_argument("--r3-mode", choices=("off", "on"), default=None)
    parser.add_argument("--latency-mode", choices=("zero", "measured"), default=None)
    parser.add_argument("--timing-profile", type=timing_profile, default="T1_industry_timing")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--full", action="store_true", help="50 wagons/100 AGV/24h balanced cohort")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--dry-run", action="store_true", help="print and persist the expanded plan only")
    return parser


def expand_plan(
    *, suite: str, policies: list[str], r3_mode: str | None, latency_mode: str | None,
    timing: str, full: bool, seed: int,
) -> list[dict[str, Any]]:
    """Expand factors as the full Cartesian product, never a default-masked single cell."""
    if suite not in {"replay", "factors", "smoke"}:
        raise StageJError(f"unknown suite {suite!r}")
    if timing not in TIMING_PROFILES:
        raise StageJError("no T2 asset; timing must be T1_industry_timing or F1_default")
    if suite == "factors":
        if r3_mode is not None or latency_mode is not None:
            raise StageJError(
                "factors owns the R3/latency matrix; do not combine it with explicit "
                "--r3-mode or --latency-mode (remove both single-cell arguments)"
            )
        cells = [(r3, latency) for r3 in ("off", "on") for latency in ("zero", "measured")]
    else:
        cells = [(r3_mode or "off", latency_mode or "zero")]
    plans: list[dict[str, Any]] = []
    for policy in policies:
        for r3, latency in cells:
            case_id = f"{suite}__{policy}__r3-{r3}__latency-{latency}__{timing}"
            plans.append({
                "case_id": case_id, "suite": suite, "policy": policy,
                "policy_mapping": POLICY_ALIASES[policy], "r3_mode": r3,
                "latency_mode": latency, "runtime_latency_mode": LATENCY_MAPPING[latency],
                "timing_profile": timing, "timing_scope": (
                    "sensitivity_only_no_T2" if timing == "F1_default" else "T1_parametric_industry_timing"
                ),
                "full": bool(full), "seed": int(seed),
                "settings": dict(FULL_SETTINGS if full else SMOKE_SETTINGS),
                "scenario_id": SCENARIO_ID, "actuation_enabled": False,
            })
    return plans


def build_stage_config(plan: dict[str, Any]) -> Physical9PartConfig:
    """Reuse Stage I construction and replace only Stage J factor fields."""
    config = build_config(
        policy=plan["policy"], smoke=not plan["full"], r3=plan["r3_mode"] == "on",
        predictor=False, facility_assignment_mode="balanced", seed=plan["seed"],
    )
    return replace(
        config, decision_latency_mode=LATENCY_MAPPING[plan["latency_mode"]],
        timing_profile=plan["timing_profile"],
        production_order_mode="legacy", physical_asrs_replenishment=True,
        enable_finished_putaway=True, enable_wms_strict=True,
        facility_assignment_mode="balanced", record_concurrency=True,
    )


def _git(repo: Path, *args: str) -> str:
    for attempt in range(3):
        try:
            result = subprocess.run(
                ["git", *args], cwd=repo, check=True, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            return result.stdout.strip()
        except OSError as exc:
            if os.name != "nt" or exc.winerror != 6 or attempt == 2:
                raise
            time.sleep(0.02 * (attempt + 1))
    raise RuntimeError("unreachable")


def collect_provenance(
    plan: dict[str, Any], config: Physical9PartConfig, workload: Any, scenario: Any,
    requested_mapping: dict[str, str], *, repo_root: Path = ROOT,
) -> dict[str, Any]:
    """Collect relative-path source identities and actual runtime versions."""
    commit = _git(repo_root, "rev-parse", "HEAD")
    status = _git(repo_root, "-c", "core.quotepath=false", "status", "--porcelain=v1", "--untracked-files=all")
    source_hashes: dict[str, str | None] = {}
    for relative in _RELATED_SOURCES:
        path = repo_root / relative
        source_hashes[relative] = sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    scenario_sources: dict[str, str] = {}
    for relative in scenario.source_paths:
        path = repo_root / relative
        if path.is_file():
            scenario_sources[str(relative)] = sha256(path.read_bytes()).hexdigest()
    dependencies = {}
    for package in ("amr-scheduler", "numpy", "scipy", "jsonschema", "PyYAML"):
        try:
            dependencies[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            dependencies[package] = None
    return {
        "commit": commit, "workspace_dirty": bool(status),
        "workspace_status": status.splitlines() if status else [],
        "source_sha256": source_hashes,
        "scenario_input": {
            "scenario_id": scenario.scenario_id, "asset_sha256": scenario.asset_sha256,
            "source_paths": list(scenario.source_paths), "source_file_sha256": scenario_sources,
        },
        "workload_input_sha256": sha256_json(workload),
        "python": {"version": platform.python_version(), "implementation": platform.python_implementation()},
        "dependencies": dependencies, "seed": int(plan["seed"]),
        "requested_policy_mapping": dict(requested_mapping),
        "resolved_policy": plan["policy"], "latency_mapping": dict(LATENCY_MAPPING),
        "effective_config": _plain(asdict(config)),
        "historical_model_loaded": False, "t2_asset_used": False,
    }


def effective_config_record(
    plan: dict[str, Any], config: Physical9PartConfig, driver: _Physical9PartDriver,
) -> dict[str, Any]:
    engine = driver.engine
    if engine.decision_latency_mode != LATENCY_MAPPING[plan["latency_mode"]]:
        raise LatencyUnsupported(
            f"requested {plan['latency_mode']} -> {LATENCY_MAPPING[plan['latency_mode']]}, "
            f"but engine activated {engine.decision_latency_mode!r}; refusing zero fallback"
        )
    record = _plain(asdict(config))
    uok_actual = None
    if plan["policy"] == "uok_rh":
        uok_actual = _plain(engine._uok_rh_epoch_config(engine.unified_coord_mode, 0))
    record.update({
        "scenario_id": SCENARIO_ID, "suite": plan["suite"], "full": plan["full"],
        "requested_latency_mode": plan["latency_mode"],
        "actual_decision_latency_mode": engine.decision_latency_mode,
        "actual_unified_coord_mode": engine.unified_coord_mode,
        "actual_r3_attached": engine._r3 is not None,
        "actual_uok_rh_config": uok_actual,
        "bay_guidance": bool(uok_actual["enable_bay_guidance"]) if uok_actual else False,
        "legacy_production_order_mode": config.production_order_mode,
        "physical_bay_guidance_required": False,
        "actuation_enabled": False, "field_acceptance": False,
        "no_T2_claim": True,
    })
    return record


def execute_plan_case(
    plan: dict[str, Any], requested_mapping: dict[str, str], out_dir: Path,
) -> tuple[dict[str, Any], Path]:
    """Run one real physical case and always persist structured failure evidence."""
    config = build_stage_config(plan)
    settings = FULL_SETTINGS if plan["full"] else SMOKE_SETTINGS
    workload = build_workload(
        int(settings["wagons"]), float(settings["horizon_s"]),
        daily_paced=bool(settings["daily_paced"]),
    )
    scenario = load_scenario(SCENARIO_ID)
    provenance = collect_provenance(plan, config, workload, scenario, requested_mapping)
    started = perf_counter()
    try:
        driver = _Physical9PartDriver(scenario, workload, config)
        effective = effective_config_record(plan, config, driver)
        traces: list[Any] = []
        with capture_decision_trace(traces.append):
            report = driver.run()
        elapsed = perf_counter() - started
        case = build_case_evidence(
            case_id=plan["case_id"], report=report, driver=driver, config=config,
            effective_config=effective, workload=workload, provenance=provenance,
            decision_traces=traces, wall_elapsed_s=elapsed,
        )
    except Exception as exc:
        elapsed = perf_counter() - started
        status = "UNSUPPORTED" if isinstance(exc, LatencyUnsupported) else "FAILED"
        effective = _plain(asdict(config))
        effective.update({
            "requested_latency_mode": plan["latency_mode"],
            "required_runtime_latency_mode": LATENCY_MAPPING[plan["latency_mode"]],
            "actuation_enabled": False, "no_T2_claim": True,
        })
        case = failure_case(
            case_id=plan["case_id"], error=exc, config=effective, workload=workload,
            provenance=provenance, status=status, wall_elapsed_s=elapsed,
        )
    path = write_case(out_dir, case)
    return case, path


def _case_index_row(case: dict[str, Any], path: Path, out_dir: Path) -> dict[str, Any]:
    objective_v2 = case.get("objective_v2", {})
    return {
        "case_id": case["case_id"], "status": case["status"],
        "path": path.relative_to(out_dir).as_posix(),
        "deterministic_digest": case["deterministic_digest"],
        "wall_elapsed_s": case["wall_elapsed_s"],
        "evaluation_scope": objective_v2.get("evaluation_scope", "UNKNOWN"),
        "rank_status": objective_v2.get("rank_status", "UNAVAILABLE"),
        "fixed_denominator": objective_v2.get("fixed_denominator"),
        "N_A": (objective_v2.get("objective") or {}).get("N_A"),
        "N_F": (objective_v2.get("objective") or {}).get("N_F"),
        "windows": case.get("windows"),
    }


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        out_dir = ensure_external_out_dir(args.out_dir, ROOT)
        policies, mapping = normalize_policies(args.policies)
        plans = expand_plan(
            suite=args.suite, policies=policies, r3_mode=args.r3_mode,
            latency_mode=args.latency_mode, timing=args.timing_profile,
            full=args.full, seed=args.seed,
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        plan_document = {
            "schema_version": INDEX_SCHEMA_VERSION, "suite": args.suite,
            "development_only": True, "actuation_enabled": False,
            "policy_mapping": mapping, "latency_mapping": dict(LATENCY_MAPPING),
            "planned_case_count": len(plans), "plans": plans,
        }
        if args.dry_run:
            index = {**plan_document, "status": "DRY_RUN", "executed_case_count": 0, "cases": []}
            path = write_index(out_dir, index)
            print(json.dumps({"status": "DRY_RUN", "index": str(path), **plan_document}, ensure_ascii=False, indent=2))
            return 0
        rows: list[dict[str, Any]] = []
        for plan in plans:
            case, path = execute_plan_case(plan, mapping, out_dir)
            rows.append(_case_index_row(case, path, out_dir))
            print(json.dumps({
                "case_id": case["case_id"], "status": case["status"],
                "path": str(path), "deterministic_digest": case["deterministic_digest"],
                "evaluation_scope": case.get("objective_v2", {}).get("evaluation_scope", "UNKNOWN"),
            }, ensure_ascii=False), flush=True)
        failed = [row for row in rows if row["status"] in {"FAILED", "UNSUPPORTED", "AUDIT_FAILED", "BUSINESS_INCOMPLETE"}]
        index = {
            **plan_document, "status": "COMPLETED" if not failed else "FAILED",
            "executed_case_count": len(rows), "cases": rows,
        }
        write_index(out_dir, index)
        return 1 if failed else 0
    except (StageJError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(json.dumps({
            "schema_version": CASE_SCHEMA_VERSION, "status": "INVALID_PLAN",
            "error": f"{type(exc).__name__}: {exc}",
        }, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
