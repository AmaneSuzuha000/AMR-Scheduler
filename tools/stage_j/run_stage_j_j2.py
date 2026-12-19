"""J2 capacity certificates and process-isolated high-concurrency diagnostics.

``--dry-run`` writes only an immutable custody plan.  Full execution retains one
canonical row for every planned cell, including timeout and budget exhaustion.
No T2 observations, field acceptance, or physical actuation are claimed.
"""
from __future__ import annotations

import argparse
import copy
import ctypes
import importlib.metadata
import json
import os
import platform
import re
from math import isfinite

if os.name != "nt":
    import resource
import subprocess
import sys
import time
from dataclasses import asdict, replace
from hashlib import sha256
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

from amr_sched.rf_mars.kitting_dag import Workload  # noqa: E402
from amr_sched.stage_j.capacity_bounds import build_driver_certificate  # noqa: E402
from amr_sched.stage_j.evidence import (  # noqa: E402
    atomic_write_json,
    build_case_evidence,
    canonical_json,
    collect_closure_concurrency,
    deterministic_digest,
    ensure_external_out_dir,
    sha256_json,
)
from amr_sched.unified_runtime.physical_9part_runtime import (  # noqa: E402
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.rf_mars_engine import capture_decision_trace  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from tools.benchmark_stage_i_100agv import build_config, build_workload  # noqa: E402

ROW_SCHEMA = "stage-j.wave2.v1"
SCENARIO_ID = "Workshop-F-100v2"
SEED = 20261217
STATUSES = frozenset({"OK", "INVALID", "UNAVAILABLE", "TIMEOUT", "NOT_RUN_BUDGET"})
SOURCE_FILES = (
    "amr_sched/stage_j/capacity_bounds.py", "amr_sched/stage_j/ablation.py",
    "amr_sched/stage_j/clocks.py", "amr_sched/stage_j/evidence.py",
    "amr_sched/stage_j/term_registry.py", "amr_sched/stage_j/decision_contract.py",
    "amr_sched/unified_runtime/physical_9part_runtime.py",
    "amr_sched/unified_runtime/rf_mars_engine.py", "amr_sched/rf_mars/traffic.py",
    "amr_sched/algorithms/uok_rh.py", "tools/benchmark_stage_i_100agv.py",
    "tools/stage_j/run_stage_j_j2.py", "tools/stage_j/run_stage_j_j5.py",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_case_id(case_id: Any) -> str:
    require(isinstance(case_id, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", case_id)),
            "case_id must contain only portable filename characters and start with a letter or digit")
    require(not case_id.endswith("."), "case_id must not end with a period")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    require(case_id.split(".")[0].upper() not in reserved, "case_id uses a reserved Windows filename")
    return case_id


def external_out_dir(path: Any) -> Path:
    require(path is not None and bool(str(path).strip()), "--out-dir is required")
    return ensure_external_out_dir(path, ROOT)


def custody_path(out_dir: Path, folder: str, filename: str) -> Path:
    """Resolve every evidence path before reading or writing through junctions."""
    out = external_out_dir(out_dir)
    require(Path(filename).name == filename and filename not in {".", ".."},
            "custody filename must be a single portable path component")
    path = (out / folder / filename).resolve(strict=False)
    require(out in path.parents and path != ROOT and ROOT not in path.parents,
            "custody path must remain inside its external output directory")
    return path


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), f"custody JSON must be an object: {path}")
    canonical_json(value)
    return value


def standard_releases() -> tuple[float, ...]:
    return tuple(round(75600.0 * index / 49, 3) for index in range(50))


def burst_releases() -> tuple[float, ...]:
    return tuple(15120.0 * (index // 10) for index in range(50))


def workload_from_releases(releases: list[float] | tuple[float, ...]) -> Workload:
    """Use Stage I's real builder, replacing only the explicitly pinned arrivals."""
    require(isinstance(releases, (list, tuple)) and len(releases) > 0,
            "arrival tape must contain at least one release")
    require(all(isinstance(value, (int, float)) and not isinstance(value, bool)
                and isfinite(value) and value >= 0.0 for value in releases),
            "arrivals must be finite nonnegative seconds")
    require(all(abs(value * 1000.0 - round(value * 1000.0)) <= 1e-6 for value in releases),
            "arrivals must be exact to integer milliseconds")
    if len(releases) == 50:
        base = build_workload(50, 86400.0, daily_paced=True)
    else:
        base = build_workload(len(releases), 30000.0, daily_paced=False)
    require(len(base.wagons) == len(releases), "arrival tape length does not match Stage I workload")
    require(all(0.0 <= float(value) for value in releases), "negative arrival is not allowed")
    return Workload(tuple(
        replace(wagon, release_s=float(release))
        for wagon, release in zip(base.wagons, releases, strict=True)
    ))


def base_physical_config(
    *, policy: str, fleet_size: int, horizon_s: float, uok_config: Any = None,
    wheelset_capacity: int | None = None, enable_wms_strict: bool = True,
    physical_asrs_replenishment: bool = True,
) -> Physical9PartConfig:
    """Construct via Stage I and enumerate every Wave 2-A override explicitly."""
    config = build_config(
        policy=policy, smoke=fleet_size == 20 and horizon_s == 30000.0, r3=False,
        predictor=False, facility_assignment_mode="balanced", seed=SEED,
        fleet_model="non_nested_5class",
    )
    return replace(
        config,
        batching_contract="single_part",
        process_topology_mode="nested_blocks",
        timing_profile="T1_industry_timing",
        shift_hours=24,
        enable_wms_strict=enable_wms_strict,
        enable_r3_charging=False,
        r3_config=None,
        uok_rh_config=uok_config,
        bay_capacities=None if wheelset_capacity is None else {"wheelset": wheelset_capacity},
        fleet_size=fleet_size,
        fleet_mix_override=None,
        horizon_s=horizon_s,
        seed=SEED,
        decision_latency_mode="zero",
        decision_latency_s=0.0,
        production_order_mode="legacy",
        enable_combined_execution=False,
        fleet_model="non_nested_5class",
        physical_asrs_replenishment=physical_asrs_replenishment,
        enable_finished_putaway=True,
        observe_bottleneck_predictor=False,
        facility_assignment_mode="balanced",
        record_concurrency=True,
        enable_joint_repair=False,
    )


def j2_specs(smoke: bool) -> list[dict[str, Any]]:
    if smoke:
        return [{
            "case_id": "smoke__h7__S__N20__2wagons", "track": "J2", "policy": "h7_m0_bnb",
            "fleet_size": 20, "horizon_s": 30000.0, "tape": "S", "arrival_s": [0.0, 0.0],
            "counterfactual": "SMOKE_ONLY",
        }]
    cells = []
    for tape in ("S", "B"):
        for fleet in (20, 40, 60, 100):
            cells.append({
                "case_id": f"h7__{tape}__N{fleet}", "track": "J2", "policy": "h7_m0_bnb",
                "fleet_size": fleet, "horizon_s": 86400.0, "tape": tape,
                "arrival_s": list(standard_releases() if tape == "S" else burst_releases()),
                "counterfactual": "FLEET_AND_INDUCED_PARKING_RESCALING",
            })
    for capacity in (2, 24):
        cells.append({
            "case_id": f"h7__B__N100__wheelset_slots_{capacity}", "track": "J2",
            "policy": "h7_m0_bnb", "fleet_size": 100, "horizon_s": 86400.0, "tape": "B",
            "arrival_s": list(burst_releases()), "wheelset_capacity": capacity,
            "counterfactual": "LOGICAL_WHEELSET_SLOT_ONLY_NO_NEW_DOCKS",
        })
    for strict in (True, False):
        cells.append({
            "case_id": f"h7__S__N100__wms_{str(strict).lower()}__asrs_off", "track": "J2",
            "policy": "h7_m0_bnb", "fleet_size": 100, "horizon_s": 86400.0, "tape": "S",
            "arrival_s": list(standard_releases()), "enable_wms_strict": strict,
            "physical_asrs_replenishment": False,
            "counterfactual": "TIMER_60S_REPLENISHMENT" if strict else "BYPASS_STRICT_WMS_TIMER_REPLENISHMENT",
        })
    pilots = {"h7__S__N100", "h7__B__N100"}
    cells.sort(key=lambda row: (row["case_id"] not in pilots, row["case_id"]))
    require(len(cells) == 12, "J2 full matrix must contain 12 cells")
    return cells


def spec_config(spec: dict[str, Any]) -> Physical9PartConfig:
    uok_config = spec.get("uok_config")
    if isinstance(uok_config, dict):
        from amr_sched.algorithms.uok_rh import UokRhConfig
        uok_config = UokRhConfig(**uok_config)
    return base_physical_config(
        policy=spec["policy"], fleet_size=spec["fleet_size"], horizon_s=spec["horizon_s"],
        uok_config=uok_config,
        wheelset_capacity=spec.get("wheelset_capacity"),
        enable_wms_strict=spec.get("enable_wms_strict", True),
        physical_asrs_replenishment=spec.get("physical_asrs_replenishment", True),
    )


def prepare_specs(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prepared = []
    for original in specs:
        require(isinstance(original, dict), "each cell specification must be an object")
        spec = copy.deepcopy(original)
        validate_case_id(spec.get("case_id"))
        require(spec.get("track") in {"J2", "J5"}, "cell track must be J2 or J5")
        require(all(key in spec for key in ("arrival_s", "horizon_s", "policy", "fleet_size")),
                "cell specification is missing required configuration fields")
        require(isinstance(spec["horizon_s"], (int, float))
                and not isinstance(spec["horizon_s"], bool) and isfinite(spec["horizon_s"])
                and spec["horizon_s"] > 0.0,
                "cell horizon must be finite positive seconds")
        workload_from_releases(spec["arrival_s"])
        spec["config_sha256"] = sha256_json(spec_config(spec))
        spec["instance_sha256"] = sha256_json({
            "scenario_id": SCENARIO_ID, "arrivals": spec["arrival_s"], "seed": SEED,
            "fleet_size": spec["fleet_size"], "fleet_model": "non_nested_5class",
            "background_moves": False,
        })
        prepared.append(spec)
    require(len({row["case_id"].casefold() for row in prepared}) == len(prepared),
            "planned case IDs must be unique on case-insensitive filesystems")
    return prepared


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, check=True, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return result.stdout.strip()


def plan_document(
    track: str, specs: list[dict[str, Any]], *, deadline_s: float,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    require(isinstance(deadline_s, (int, float)) and not isinstance(deadline_s, bool)
            and isfinite(deadline_s) and deadline_s >= 0.0,
            "deadline must be finite nonnegative seconds")
    dirty = _git("-c", "core.quotepath=false", "status", "--porcelain=v1", "--untracked-files=all")
    source_hashes = {
        relative: sha256((ROOT / relative).read_bytes()).hexdigest()
        for relative in SOURCE_FILES if (ROOT / relative).is_file()
    }
    missing = sorted(set(SOURCE_FILES) - set(source_hashes))
    require(not missing, f"required custody source files are missing: {missing}")
    native = {}
    for name in ("adaptive_traffic_core", "reservation_core", "spacetime_planner"):
        candidates = list((ROOT / "crates").glob(f"target/release/{name}.*"))
        native[name] = {
            str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest()
            for path in candidates if path.suffix in {".dll", ".so", ".pyd"}
        } or None
    packages = {}
    for name in ("amr-scheduler", "numpy", "scipy", "pytest"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    scenario = load_scenario(SCENARIO_ID)
    document = {
        "schema": "stage-j.wave2-plan.v1", "track": track,
        "head_commit": _git("rev-parse", "HEAD"), "workspace_dirty": bool(dirty),
        "workspace_status": dirty.splitlines(), "source_sha256": source_hashes,
        "native_extension_sha256": native,
        "scenario": {"id": SCENARIO_ID, "asset_sha256": scenario.asset_sha256,
                     "source_paths": list(scenario.source_paths)},
        "python": sys.version, "implementation": platform.python_implementation(),
        "os": platform.platform(), "cpu": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER"),
        "logical_cpu_count": os.cpu_count(), "packages": packages,
        "numerical_threads": {name: os.environ[name] for name in (
            "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
        )},
        "seed": SEED, "deadline_s": deadline_s,
        "per_cell_cap_s": {
            "J2_H7": 600.0, "J5_STRESS_D": 600.0,
            "J5_STANDARD_H7": 600.0, "J5_STANDARD_UOK": 900.0,
        },
        "case_count": len(specs), "cells": copy.deepcopy(specs),
        "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
        "no_T2_claim": True, "physical_safety_shield": "UNKNOWN",
        "evaluation_scope": "SCOPED_DIAGNOSTIC", "development_only": True,
    }
    if extra is not None:
        require(not (set(extra) & set(document)), "plan extras must not overwrite custody fields")
        document.update(copy.deepcopy(extra))
    document["plan_sha256"] = sha256_json(document)
    return document


def peak_rss_bytes() -> int:
    if os.name == "nt":
        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                *[(name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                )],
            ]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        get_info = psapi.GetProcessMemoryInfo
        get_info.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        get_info.restype = ctypes.c_int
        ok = get_info(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb)
        if not ok:
            raise OSError("K32GetProcessMemoryInfo failed")
        return int(counters.PeakWorkingSetSize)
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return int(usage.ru_maxrss) * (1 if sys.platform == "darwin" else 1024)


def empty_row(spec: dict[str, Any], status: str, reasons: list[str]) -> dict[str, Any]:
    require(status in STATUSES, f"unknown row status {status}")
    return {
        "schema": ROW_SCHEMA, "track": spec["track"], "case_id": spec["case_id"],
        "plan_sha256": spec["plan_sha256"], "config_sha256": spec["config_sha256"],
        "instance_sha256": spec["instance_sha256"], "status": status,
        "reason_codes": sorted(set(reasons)), "elapsed_s": None, "peak_rss_bytes": None,
        "metrics": None, "artifact_sha256s": {},
        "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
        "no_T2_claim": True, "physical_safety_shield": "UNKNOWN",
        "evaluation_scope": "SCOPED_DIAGNOSTIC",
    }


def validate_execution_spec(spec: dict[str, Any]) -> None:
    require(isinstance(spec, dict), "worker specification must be an object")
    expected = prepare_specs([spec])[0]
    for key in ("config_sha256", "instance_sha256"):
        require(spec.get(key) == expected[key], f"cell custody mismatch: {key}")
    require(isinstance(spec.get("plan_sha256"), str) and bool(spec["plan_sha256"]),
            "cell requires its plan digest")


def case_audit_passed(case: dict[str, Any]) -> bool:
    audits = case.get("audits")
    if not isinstance(audits, dict):
        return False
    classification = audits.get("classification")
    return (case.get("status") in {"COMPLETED", "BUSINESS_INCOMPLETE"}
            and isinstance(classification, dict) and classification.get("audit_status") == "PASS")


def validate_worker_plan(spec: dict[str, Any], out_dir: Path, track: str) -> None:
    validate_execution_spec(spec)
    path = custody_path(out_dir, "", "plan.json")
    require(path.is_file(), "worker requires an existing custody plan")
    plan = read_json(path)
    digest = plan.pop("plan_sha256", None)
    require(digest == spec["plan_sha256"] and sha256_json(plan) == digest,
            "worker plan hash mismatch")
    require(plan.get("schema") == "stage-j.wave2-plan.v1"
            and plan.get("track") == track == spec["track"], "worker plan track mismatch")
    cell = {key: value for key, value in spec.items() if key != "plan_sha256"}
    cells = plan.get("cells")
    require(isinstance(cells, list) and cells.count(cell) == 1,
            "worker cell must match exactly one planned specification")
    sources = {relative: sha256((ROOT / relative).read_bytes()).hexdigest()
               for relative in SOURCE_FILES}
    require(plan.get("source_sha256") == sources, "worker custody source hashes changed")


def validate_row_custody(row: dict[str, Any], spec: dict[str, Any], out_dir: Path) -> None:
    require(row.get("schema") == ROW_SCHEMA, "row schema mismatch")
    for key in ("track", "case_id", "plan_sha256", "config_sha256", "instance_sha256"):
        require(row.get(key) == spec.get(key), f"row custody mismatch: {key}")
    require(row.get("status") in STATUSES, "row has an unknown status")
    require(isinstance(row.get("reason_codes"), list)
            and all(isinstance(reason, str) for reason in row["reason_codes"]),
            "row reason_codes must be a string list")
    artifacts = row.get("artifact_sha256s")
    require(isinstance(artifacts, dict), "row artifact hashes are required")
    require(row["status"] != "OK" or bool(artifacts), "OK row requires its canonical artifact")
    if not artifacts:
        return
    name = f"{validate_case_id(spec['case_id'])}.json"
    require(set(artifacts) == {name}, "row requires exactly its canonical artifact hash")
    artifact = custody_path(out_dir, "artifacts", name)
    require(artifact.is_file() and sha256(artifact.read_bytes()).hexdigest() == artifacts[name],
            "row artifact is missing or hash-mismatched")
    detail = read_json(artifact)
    case = detail.get("case")
    require(isinstance(case, dict), "artifact requires case evidence")
    origin = row.get("reuse_of", row)
    require(isinstance(origin, dict), "reuse provenance must be an object")
    require(case.get("case_id") == origin.get("case_id"), "artifact case identity mismatch")
    provenance = case.get("provenance")
    require(isinstance(provenance, dict), "artifact provenance must be an object")
    require(provenance.get("plan_sha256") == origin.get("plan_sha256"),
            "artifact plan custody mismatch")
    case_spec = provenance.get("spec")
    require(isinstance(case_spec, dict), "artifact requires its original cell specification")
    for key in ("track", "case_id", "plan_sha256"):
        require(case_spec.get(key) == origin.get(key), f"artifact source custody mismatch: {key}")
    for key in ("config_sha256", "instance_sha256"):
        require(case_spec.get(key) == spec.get(key), f"artifact cell custody mismatch: {key}")
    validate_execution_spec(case_spec)
    require(case.get("deterministic_digest") == deterministic_digest(case),
            "artifact deterministic digest mismatch")
    if row["status"] == "OK":
        require(case_audit_passed(case), "OK row requires a passing case audit")
        certificate = detail.get("certificate")
        require(isinstance(certificate, dict), "artifact certificate must be an object")
        validation = certificate.get("realized_validation")
        require(isinstance(validation, dict) and validation.get("valid") is True,
                "OK row requires a valid realized certificate")
        require(isinstance(row.get("metrics"), dict), "OK row requires metrics")


def existing_row(spec: dict[str, Any], out_dir: Path) -> dict[str, Any] | None:
    validate_execution_spec(spec)
    path = custody_path(out_dir, "rows", f"{spec['case_id']}.json")
    if not path.exists():
        return None
    row = read_json(path)
    validate_row_custody(row, spec, out_dir)
    return row


def write_row(out_dir: Path, row: dict[str, Any]) -> Path:
    canonical_json(row)
    case_id = validate_case_id(row.get("case_id"))
    path = custody_path(out_dir, "rows", f"{case_id}.json")
    if path.exists():
        existing = read_json(path)
        if existing != row:
            raise ValueError(f"refusing to overwrite or silently retry an existing outcome: {path}")
        return path
    atomic_write_json(path, row)
    return path


def persist_plan(out_dir: Path, plan: dict[str, Any]) -> None:
    path = custody_path(out_dir, "", "plan.json")
    if path.exists():
        require(read_json(path) == plan, "existing plan differs; choose a fresh output directory")
    else:
        atomic_write_json(path, plan)


def common_metrics(case: dict[str, Any], driver: Any) -> dict[str, Any]:
    clocks = case["clocks"]
    closure = case["concurrency"]["closure"]
    horizon = collect_closure_concurrency(driver.engine, driver.config.horizon_s)
    objective = case["objective_v2"]
    return {
        "case_status": case["status"],
        "case_audit_status": case["audits"]["classification"]["audit_status"],
        "N_A": clocks["N_A"], "N_3": clocks["N_3"], "N_S": clocks["N_S"], "N_F": clocks["N_F"],
        "offers": clocks["offered_orders"], "N_A_minus_N_3": clocks["N_A"] - clocks["N_3"],
        "offers_minus_N_A": clocks["offered_orders"] - clocks["N_A"],
        "P_mean_s": clocks["mean_process_s"], "P_max_s": max(
            (row["process_s"] for row in clocks["orders"] if row["process_s"] is not None), default=None,
        ),
        "P_max_slack_s": (
            10800.0 - max(row["process_s"] for row in clocks["orders"] if row["process_s"] is not None)
            if any(row["process_s"] is not None for row in clocks["orders"]) else None
        ),
        "S_mean_s": clocks["mean_service_s"], "W_mean_s": clocks["mean_wait_s"],
        "objective_v2": objective.get("objective"),
        "objective_v2_rank": objective.get("rank_key"),
        "objective_v2_rank_key": objective.get("rank_key"),
        "objective_v2_rank_status": objective.get("rank_status"),
        "C_ext": (objective.get("objective") or {}).get("C_ext"),
        "expected_legs": case["audits"]["legs"]["expected_count"],
        "released_legs": case["audits"]["legs"]["released_count"],
        "verified_legs": case["audits"]["legs"]["verified_count"],
        "wms_expected": case["audits"]["wms"]["expected_consumables"],
        "wms_deducted": case["audits"]["wms"]["deducted_consumables"],
        "asrs": {
            "mode": case["objective_v1"]["legacy_report"]["asrs_replenishment_mode"],
            "dispatches": case["objective_v1"]["legacy_report"]["asrs_replenishment_dispatches"],
            "deliveries": case["objective_v1"]["legacy_report"]["asrs_replenishment_deliveries"],
        },
        "stage_busy_open_seconds": case["objective_v1"]["legacy_report"]["stage_busy_open_seconds"],
        "stage_open_bay_seconds": case["objective_v1"]["legacy_report"]["stage_open_bay_seconds"],
        "safety": case["audits"]["safety"],
        "physical_receipts_valid": case["objective_v1"]["legacy_report"]["physical_receipts"]["valid"],
        "closure_concurrency": closure,
        "horizon_concurrency": horizon,
        "under_40_active_note": (
            "N<40 makes 40 distinct active carriers structurally impossible"
            if driver.config.fleet_size < 40 else None
        ),
        "deterministic_digest": case["deterministic_digest"],
    }


def run_cell_worker(spec: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Executed in a fresh interpreter; all observations are persisted outside ROOT."""
    validate_execution_spec(spec)
    out_dir = external_out_dir(out_dir)
    previous = existing_row(spec, out_dir)
    if previous is not None:
        return previous
    started_ns = time.perf_counter_ns()
    artifact = custody_path(out_dir, "artifacts", f"{spec['case_id']}.json")
    try:
        config = spec_config(spec)
        require(sha256_json(config) == spec["config_sha256"], "configuration construction is unstable")
        require(config.decision_latency_mode == "zero" and not config.enable_r3_charging,
                "J2/J5 require zero latency and R3 off")
        workload = workload_from_releases(spec["arrival_s"])
        driver = _Physical9PartDriver(load_scenario(SCENARIO_ID), workload, config)
        counts = {name: sum(agent.vehicle.name == name for agent in driver.engine.agents)
                  for name in sorted({agent.vehicle.name for agent in driver.engine.agents})}
        require(len(counts) == 5 and all(count == config.fleet_size // 5 for count in counts.values()),
                f"actual fleet is not five equal classes: {counts}")
        require(driver.engine.decision_latency_mode == "zero", "engine did not activate zero latency")
        traces: list[Any] = []
        with capture_decision_trace(traces.append):
            report = driver.run()
        certificate = build_driver_certificate(driver, report)
        effective = json.loads(canonical_json(config))
        effective.update({
            "actual_decision_latency_mode": driver.engine.decision_latency_mode,
            "actual_unified_coord_mode": driver.engine.unified_coord_mode,
            "actual_r3_attached": driver.engine._r3 is not None,
            "actual_uok_rh_config": (
                asdict(driver.engine._uok_rh_epoch_config("uok_rh", 0))
                if config.physical_policy == "uok_rh" else None
            ),
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False,
            "no_T2_claim": True, "physical_safety_shield": "UNKNOWN",
            "evaluation_scope": "SCOPED_DIAGNOSTIC",
        })
        elapsed = (time.perf_counter_ns() - started_ns) / 1e9
        case = build_case_evidence(
            case_id=spec["case_id"], report=report, driver=driver, config=config,
            effective_config=effective, workload=workload,
            provenance={"plan_sha256": spec["plan_sha256"], "spec": spec, "t2_asset_used": False},
            decision_traces=traces, wall_elapsed_s=elapsed,
        )
        metrics = common_metrics(case, driver)
        reasons = list(certificate["realized_validation"]["reason_codes"])
        if not case_audit_passed(case):
            reasons.append("CASE_AUDIT_FAILED")
        if certificate["realized_validation"].get("valid") is not True:
            reasons.append("REALIZED_CERTIFICATE_INVALID")
        status = "INVALID" if reasons else "OK"
        detail = {
            "case": case, "certificate": certificate, "counterfactual": spec.get("counterfactual"),
            "uok_config": spec.get("uok_config"),
        }
        if spec["track"] == "J5":
            from amr_sched.stage_j.ablation import summarize_uok_telemetry
            metrics["uok_telemetry"] = summarize_uok_telemetry(
                traces, driver.engine, report.physical_policy_trace,
            )
        atomic_write_json(artifact, detail)
        row = empty_row(spec, status, reasons)
        row.update({
            "elapsed_s": elapsed, "peak_rss_bytes": peak_rss_bytes(), "metrics": metrics,
            "artifact_sha256s": {artifact.name: sha256(artifact.read_bytes()).hexdigest()},
        })
    except Exception as exc:  # retain a strict structured failed cell, never a fabricated result
        elapsed = (time.perf_counter_ns() - started_ns) / 1e9
        row = empty_row(spec, "INVALID", [f"{type(exc).__name__}: {exc}"])
        row.update({"elapsed_s": elapsed, "peak_rss_bytes": peak_rss_bytes()})
    write_row(out_dir, row)
    return row


def execute_isolated(spec: dict[str, Any], out_dir: Path, *, timeout_s: float = 140.0,
                     runner: str = "tools.stage_j.run_stage_j_j2") -> dict[str, Any]:
    """Run exactly one physical cell in a fresh child with DEVNULL stdin."""
    out_dir = external_out_dir(out_dir)
    previous = existing_row(spec, out_dir)
    if previous is not None:
        return previous
    path = custody_path(out_dir, "rows", f"{spec['case_id']}.json")
    request = json.dumps(spec, ensure_ascii=False, sort_keys=True, allow_nan=False)
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    started_ns = time.perf_counter_ns()
    try:
        completed = subprocess.run(
            [sys.executable, "-B", "-m", runner, "--worker-json", request,
             "--out-dir", str(out_dir)],
            cwd=ROOT, env=environment, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout_s, check=False,
        )
    except subprocess.TimeoutExpired:
        row = empty_row(spec, "TIMEOUT", [f"CELL_WALL_CAP_EXCEEDED_{timeout_s:g}s"])
        row["elapsed_s"] = (time.perf_counter_ns() - started_ns) / 1e9
        return write_row_result(out_dir, row)
    if not path.exists():
        row = empty_row(spec, "UNAVAILABLE" if completed.returncode else "INVALID",
                        [f"CHILD_EXIT_{completed.returncode}", completed.stderr[-2000:]])
        row["elapsed_s"] = (time.perf_counter_ns() - started_ns) / 1e9
        return write_row_result(out_dir, row)
    row = read_json(path)
    validate_row_custody(row, spec, out_dir)
    require(completed.returncode == 0 or (completed.returncode == 1 and row["status"] != "OK"),
            f"child wrote a row but exited {completed.returncode}: {completed.stderr[-2000:]}")
    return row


def write_row_result(out_dir: Path, row: dict[str, Any]) -> dict[str, Any]:
    write_row(out_dir, row)
    return row


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--full", action="store_true")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--deadline-s", type=float, default=1800.0)
    mode.add_argument("--worker-json", help=argparse.SUPPRESS)
    parser.add_argument("--worker-out-dir", type=Path, help=argparse.SUPPRESS)
    return parser


def execute_with_budget(specs: list[dict[str, Any]], out_dir: Path, deadline_s: float,
                        runner: str) -> list[dict[str, Any]]:
    started_ns = time.perf_counter_ns()
    rows: list[dict[str, Any]] = []
    pilot_costs: list[float] = []
    for index, spec in enumerate(specs):
        previous = existing_row(spec, out_dir)
        if previous is not None:
            rows.append(previous)
            continue
        remaining = deadline_s - (time.perf_counter_ns() - started_ns) / 1e9
        estimate = sum(pilot_costs) / len(pilot_costs) if pilot_costs else 0.0
        if index >= 2 and pilot_costs and estimate * (len(specs) - index) > remaining:
            rows.extend(existing_row(item, out_dir) or empty_row(item, "NOT_RUN_BUDGET", [
                f"PILOT_EXTRAPOLATED_REMAINING_{estimate * (len(specs) - index):.3f}s_EXCEEDS_{remaining:.3f}s",
            ]) for item in specs[index:])
            break
        if remaining <= 0.0:
            rows.extend(existing_row(item, out_dir) or empty_row(item, "NOT_RUN_BUDGET", ["TOTAL_DEADLINE_EXHAUSTED"])
                        for item in specs[index:])
            break
        row = execute_isolated(spec, out_dir, timeout_s=min(600.0, max(0.001, remaining)), runner=runner)
        rows.append(row)
        if index < 2 and row["elapsed_s"] is not None:
            pilot_costs.append(float(row["elapsed_s"]))
    for row in rows:
        write_row(out_dir, row)
    return rows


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
            validate_worker_plan(spec, out, "J2")
            row = run_cell_worker(spec, out)
            return 0 if row["status"] == "OK" else 1
        specs = prepare_specs(j2_specs(args.smoke))
        plan = plan_document("J2", specs, deadline_s=args.deadline_s)
        for spec in specs:
            spec["plan_sha256"] = plan["plan_sha256"]
        # Specs do not participate in their own plan hash; the immutable cell list is
        # reconstructed by prepare_specs and bound by the plan digest above.
        persist_plan(out, plan)
        if args.dry_run:
            print(json.dumps({"status": "DRY_RUN", "plan": str(out / "plan.json")}))
            return 0
        rows = execute_with_budget(specs, out, args.deadline_s, "tools.stage_j.run_stage_j_j2")
        atomic_write_json(custody_path(out, "", "index.json"), {
            "schema": ROW_SCHEMA, "track": "J2", "plan_sha256": plan["plan_sha256"],
            "case_count": len(rows), "neighbor_pairs": neighbor_pair_metrics(rows, out),
            "status_counts": {status: sum(row["status"] == status for row in rows)
                              for status in sorted(STATUSES)},
        })
        print(json.dumps({"case_count": len(rows), "status_counts": {
            status: sum(row["status"] == status for row in rows) for status in sorted(STATUSES)
        }}))
        return 0 if all(row["status"] == "OK" for row in rows) else 1
    except SystemExit as exc:
        return int(exc.code)
    except (ValueError, OSError, TypeError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"INVALID_PLAN: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


def neighbor_pair_metrics(rows: list[dict[str, Any]], out_dir: Path) -> list[dict[str, Any]]:
    """Summarize predeclared neighbors only; never sum cross-cell gains."""
    from amr_sched.stage_j.ablation import paired_completed_metrics
    by_id = {row["case_id"]: row for row in rows}
    pairs = [(f"h7__{tape}__N{left}", f"h7__{tape}__N{right}")
             for tape in ("S", "B") for left, right in ((20, 40), (40, 60), (60, 100))]
    pairs.extend([
        ("h7__B__N100", "h7__B__N100__wheelset_slots_2"),
        ("h7__B__N100__wheelset_slots_2", "h7__B__N100__wheelset_slots_24"),
        ("h7__S__N100", "h7__S__N100__wms_true__asrs_off"),
        ("h7__S__N100__wms_true__asrs_off", "h7__S__N100__wms_false__asrs_off"),
    ])
    result = []
    for left, right in pairs:
        if left not in by_id or right not in by_id:
            continue
        if by_id[left]["status"] != "OK" or by_id[right]["status"] != "OK":
            result.append({"left": left, "right": right, "status": "UNAVAILABLE"})
            continue
        def case(case_id: str) -> dict[str, Any]:
            path = custody_path(out_dir, "artifacts", f"{validate_case_id(case_id)}.json")
            return json.loads(path.read_text(encoding="utf-8"))["case"]
        result.append({"left": left, "right": right, "status": "OK",
                       **paired_completed_metrics(case(left), case(right))})
    return result


if __name__ == "__main__":
    raise SystemExit(main())
