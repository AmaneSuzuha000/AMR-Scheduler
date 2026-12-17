"""Stage H1/H2 dynamic latency-aware TTQ and paired EXEC-ADG benchmark.

The two decision-authority tracks are deliberately independent.  J-MULTI rows
are produced only by ``UnifiedSession`` and EXEC-ADG rows only by the clean-room
Berndt et al. fixed-path execution simulator.  No objective, pairing, ranking,
or Holm family crosses that boundary.

Suites
------
A (``ablation``): development A0/A1/A4/A6/A7/A8/Full UOK-RH ladder.
B (``holdout``): sealed frontier on an externally reviewed seed plan under
P1 (fixed B/1000 s) and P2 (measured wall latency).
C (``exec_adg``): paired fixed-path execution on historical development seed IDs.
Pooled cross-scale output is descriptive, never fresh confirmation.

The special H7 references retain their preregistered meanings in both protocol
blocks: ``H7_m0_bnb_native`` always measures wall latency,
``H7_m0_bnb_native_zero`` is the zero-latency reference, and
``H7_fixed_B_reference`` always uses fixed B/1000 s: nominal-delay matched
in P1 for the optimizing arms, a fixed-budget sensitivity reference only in P2.
Other optimizing J-MULTI arms switch between fixed and measured latency according to P1/P2.  The decoupled
baseline has no unified solver and therefore has zero decision latency.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import distribution
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import mean, median
from time import perf_counter
from typing import Any, Sequence

# This must precede numpy/scipy/OR-Tools imports in both parent and workers.
for _var in (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
):
    os.environ[_var] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.algorithms.berndt2024_rhc_sadg import (  # noqa: E402
    build_corridor_intersection_mapf_scenario,
    compile_sadg,
    simulate_adg_execution,
)
from amr_sched.rf_mars.kitting_dag import Workload  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402
from amr_sched.unified_runtime.shift_takt import ShiftCalendar  # noqa: E402
from tools.benchmark_stage_e_confirmatory import STRATA_SPECS, materialize_tape  # noqa: E402
from tools.stage_h_ttq_protocol import (  # noqa: E402
    ProtocolError,
    RunLedger,
    atomic_publish_json,
    canonical_sha256,
    host_environment,
    ledger_lock_path,
    prepare_holdout_manifest,
    read_json_strict,
    require_external_path,
    validate_native_artifacts,
    validate_seed_plan,
    verify_holdout_manifest,
)

SCHEMA_VERSION = "stage-h1h2-dynamic-ttq/2"
BOOTSTRAP_SEED = 20261217
BOOTSTRAP_RESAMPLES = 2000
TIE_EPS = 1e-9
BUDGET_GRID_MS = (0.5, 5.0, 20.0, 100.0, 500.0)
HARD_STRATA = (
    "R1_19",
    "R5_Cal_20_Tight",
    "S3_HeavyReworkSurge_Tight",
    "S4_TightStock_Supply",
)
EXEC_POLICIES = ("fixed_adg", "greedy_switch", "rhc_sadg", "shc_sadg")
EXEC_SCALES = (6, 12, 20)
EXEC_SEVERITIES = ("moderate", "severe")

ABLATION_ARMS = {
    "H7_m0_bnb": {"ablation_id": "A0", "mode": "m0_bnb"},
    "uok_rh_det": {"ablation_id": "A1", "mode": "uok_rh_det"},
    "uok_rh_no_hall": {"ablation_id": "A4", "mode": "uok_rh_no_hall"},
    "uok_rh_no_val": {"ablation_id": "A6", "mode": "uok_rh_no_val"},
    "uok_rh_no_crn": {"ablation_id": "A7", "mode": "uok_rh_no_crn"},
    "uok_rh_lex": {"ablation_id": "A8", "mode": "uok_rh_lex"},
    "uok_rh": {"ablation_id": "Full UOK-RH", "mode": "uok_rh"},
}

HOLDOUT_MODES = {
    "B_seq_strong": "off",
    "H7_m0_bnb_native": "m0_bnb",
    "H7_m0_bnb_native_zero": "m0_bnb",
    "H7_fixed_B_reference": "m0_bnb",
    "UOK_RH": "uok_rh",
    "UOK_G2": "uok_joint",
    "B_ms_alns": "multistep_alns",
    "B_ms_cpsat": "multistep_cpsat",
    "He2022_MA": "he2022_ma",
    "Ren2022_GPSO": "ren2022_gpso",
}

HASHED_SOURCES = (
    "amr_sched/algorithms/uok_rh.py",
    "amr_sched/algorithms/external_jmulti_baselines.py",
    "amr_sched/algorithms/berndt2024_rhc_sadg.py",
    "amr_sched/algorithms/unified_opt_kernel.py",
    "amr_sched/algorithms/unified_shop_model.py",
    "amr_sched/unified_runtime/rf_mars_engine.py",
    "amr_sched/unified_runtime/session.py",
    "amr_sched/unified_runtime/objective_contract.py",
    "amr_sched/unified_runtime/presets.py",
    "amr_sched/unified_runtime/shift_takt.py",
    "amr_sched/rf_mars/kitting_dag.py",
    "amr_sched/rf_mars/simulator.py",
    "tools/benchmark_stage_e_confirmatory.py",
    "tools/benchmark_stage_h1h2_dynamic_ttq.py",
    "tools/stage_h_ttq_protocol.py",
)

PROVENANCE = {
    "J-MULTI": {
        "track": "J-MULTI",
        "decision_authority": "joint production-transport scheduling",
        "external_baselines": {
            "He2022_MA": {
                "doi": "10.20965/jaciii.2022.p0974",
                "equivalence_tier": "FAITHFUL_PAPER_DERIVED",
            },
            "Ren2022_GPSO": {
                "doi": "10.1080/00207543.2021.1968526",
                "equivalence_tier": "FAITHFUL_PAPER_DERIVED",
            },
        },
    },
    "EXEC-ADG": {
        "track": "EXEC-ADG",
        "decision_authority": "fixed-path multi-agent execution reordering",
        "external_baselines": {
            "Berndt2024_RHC_SADG": {
                "doi": "10.1109/TRO.2023.3344051",
                "equivalence_tier": "CLEAN_ROOM_PAPER_DERIVED",
            }
        },
    },
}


def _git_info() -> tuple[str, bool]:
    """Return repository identity without hiding git failures."""

    try:
        head = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "-C", str(ROOT), "status", "--porcelain"],
                check=False,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        return head or "unknown", dirty
    except OSError:
        return "unknown", True


def _source_hashes() -> dict[str, str]:
    return {rel: sha256((ROOT / rel).read_bytes()).hexdigest() for rel in HASHED_SOURCES}


def _native_artifact_pins() -> dict[str, Any]:
    """Resolve and exercise the exact native backends selected by the runtime loaders."""

    from ortools.linear_solver import _pywraplp, pywraplp
    from ortools.sat.python import cp_model

    from amr_sched import rust_reservation
    from amr_sched.algorithms import headway_cbf

    try:
        selected = rust_reservation._find_library()
        if selected is None or not rust_reservation.is_rust_core_available():
            raise ProtocolError("Native reservation_core is required; no fallback is permitted")
        reservation_path = Path(selected).expanduser().resolve(strict=True)
        loaded_path = Path(rust_reservation._LIB_PATH).expanduser().resolve(strict=True)
        if loaded_path != reservation_path:
            raise ProtocolError("Reservation override changed after native loader selection")
        reservation = rust_reservation.RustReservationTable.fast()
        del reservation

        adaptive_path = Path(headway_cbf.DLL).expanduser().resolve(strict=True)
        with headway_cbf.MetricShield(path=adaptive_path) as shield:
            if shield.library_path != adaptive_path or shield.filter_heavy is None:
                raise ProtocolError("Adaptive native shield/heavy ABI is unavailable")

        solver_path = Path(_pywraplp.__file__).resolve(strict=True)
        milp_backends = [
            name for name in ("HIGHS", "CBC", "SCIP") if pywraplp.Solver.CreateSolver(name)
        ]
        if not milp_backends:
            raise ProtocolError("No OR-Tools MILP backend is usable")
        cp_model.CpSolver()
        solver_distribution = distribution("ortools")
        solver_native_hashes = {}
        sat_native_found = False
        for entry in solver_distribution.files or ():
            relative = entry.as_posix()
            in_sat = relative.startswith("ortools/sat/python/")
            bundled_lib = any(part.endswith(".libs") for part in entry.parts[:-1])
            native = entry.suffix.lower() in {".dll", ".pyd", ".so", ".dylib"} or ".so." in entry.name
            if native and (in_sat or bundled_lib):
                artifact_path = entry.locate().resolve(strict=True)
                solver_native_hashes[relative] = sha256(artifact_path.read_bytes()).hexdigest()
                sat_native_found |= in_sat
        if not sat_native_found:
            raise ProtocolError("Cannot establish provenance for the OR-Tools CP-SAT extension")
        artifacts = {
            "reservation_core": {
                "path": str(reservation_path),
                "sha256": sha256(reservation_path.read_bytes()).hexdigest(),
            },
            "adaptive_traffic_core": {
                "path": str(adaptive_path),
                "sha256": sha256(adaptive_path.read_bytes()).hexdigest(),
            },
            "solver_backends": {
                "ortools_version": solver_distribution.version,
                "cp_sat": "AVAILABLE",
                "wheel_native_sha256": solver_native_hashes,
                "milp_available": milp_backends,
                "linear_solver_native": {
                    "path": str(solver_path),
                    "sha256": sha256(solver_path.read_bytes()).hexdigest(),
                },
            },
        }
    except ProtocolError:
        raise
    except (OSError, AttributeError, RuntimeError, TypeError) as exc:
        raise ProtocolError(f"Required native backend resolution failed: {exc}") from exc
    return validate_native_artifacts(artifacts)


def _exact_sign_test_p(wins: int, losses: int) -> float:
    """Exact two-sided binomial(0.5) sign test, excluding ties."""

    n = int(wins) + int(losses)
    if n == 0:
        return 1.0
    k = min(int(wins), int(losses))
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2**n)
    return min(1.0, 2.0 * tail)


def _bootstrap_ci95(
    deltas: Sequence[float], *, seed: int = BOOTSTRAP_SEED, n_boot: int = BOOTSTRAP_RESAMPLES
) -> tuple[float, float]:
    """Deterministic percentile bootstrap CI for the mean paired difference."""

    if not deltas:
        return 0.0, 0.0
    if n_boot <= 0:
        raise ValueError("n_boot must be positive")
    values = [float(value) for value in deltas]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Bootstrap deltas must be finite")
    rng = Random(seed)
    n = len(values)
    boot_means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    low_index = max(0, min(n_boot - 1, int(0.025 * n_boot)))
    high_index = max(0, min(n_boot - 1, int(0.975 * n_boot)))
    return boot_means[low_index], boot_means[high_index]


def _holm_adjust(p_map: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni step-down correction with deterministic tie ordering."""

    items = sorted(p_map.items(), key=lambda item: (item[1], item[0]))
    adjusted: dict[str, float] = {}
    running_max = 0.0
    m = len(items)
    for index, (key, p_value) in enumerate(items):
        p = float(p_value)
        if not math.isfinite(p) or not 0.0 <= p <= 1.0:
            raise ValueError(f"Invalid p-value for {key}: {p_value}")
        running_max = max(running_max, min(1.0, p * (m - index)))
        adjusted[key] = running_max
    return adjusted


def paired_stats(deltas: Sequence[float]) -> dict[str, float | int]:
    """Paired lower-is-better statistics; a negative delta is a candidate win."""

    values = [float(value) for value in deltas]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Paired differences must be finite")
    wins = sum(value < -TIE_EPS for value in values)
    losses = sum(value > TIE_EPS for value in values)
    ties = len(values) - wins - losses
    low, high = _bootstrap_ci95(values)
    return {
        "n_pairs": len(values),
        "mean_diff": mean(values) if values else 0.0,
        "median_diff": median(values) if values else 0.0,
        "bootstrap_ci95_low": low,
        "bootstrap_ci95_high": high,
        "wins": wins,
        "ties": ties,
        "losses": losses,
        "p_sign": _exact_sign_test_p(wins, losses),
    }


# Descriptive aliases make the statistical helpers convenient for external use.
bootstrap_ci95 = _bootstrap_ci95
exact_sign_test_p = _exact_sign_test_p
holm_bonferroni = _holm_adjust


def _seed_blocks(base: int, count: int) -> dict[str, list[int]]:
    return {
        stratum: list(range(base + 100 * index, base + 100 * index + count))
        for index, stratum in enumerate(HARD_STRATA)
    }


def _latency_mode(arm: str, protocol: str) -> str:
    if arm in {"B_seq_strong", "H7_m0_bnb_native_zero"}:
        return "zero"
    if arm in {"H7_m0_bnb_native"}:
        return "measured_wall"
    if arm == "H7_fixed_B_reference":
        return "fixed_s"
    return "fixed_s" if protocol == "P1" else "measured_wall"


def _three_turnaround_metrics(engine: Any, offer_cutoff_s: float) -> dict[str, Any]:
    finished = [
        wagon
        for wagon in engine.wagons.values()
        if wagon.completed_s is not None and wagon.spec.release_s < offer_cutoff_s
    ]
    formal = [
        float(wagon.completed_s - wagon.disassembly_start_s)
        for wagon in finished
        if wagon.disassembly_start_s is not None
    ]
    flow = [float(wagon.completed_s - wagon.spec.release_s) for wagon in finished]
    external_queue = [
        float(wagon.disassembly_start_s - wagon.spec.release_s)
        for wagon in finished
        if wagon.disassembly_start_s is not None
    ]
    return {
        "completed_cohort": len(finished),
        "formal_cycle_mean_s": mean(formal) if formal else None,
        "system_flow_mean_s": mean(flow) if flow else None,
        "external_queue_mean_s": mean(external_queue) if external_queue else None,
        "formal_3h_compliant": sum(value <= 10800.0 for value in formal),
        "formal_3h_rate": (
            sum(value <= 10800.0 for value in formal) / len(formal) if formal else None
        ),
    }


def _optional_decision_span(latency: dict[str, Any], budget_ms: float) -> dict[str, Any]:
    """Expose decision-span telemetry only when the runtime actually provides it."""

    observed = latency.get("decision_span_ms")
    fields = ("count", "p50_ms", "p95_ms", "max_ms")
    if not isinstance(observed, dict) or any(field not in observed for field in fields):
        return {
            "status": "UNAVAILABLE",
            **{field: None for field in fields},
            "over_budget_count": None,
            "max_overrun_ms": None,
        }
    values = {field: float(observed[field]) for field in fields}
    if not all(math.isfinite(value) and value >= 0.0 for value in values.values()):
        raise RuntimeError("Invalid decision_span_ms telemetry")
    return {
        "status": "AVAILABLE",
        **values,
        "count": int(values["count"]),
        "over_budget_count": observed.get("over_budget_count"),
        "max_overrun_ms": observed.get("max_overrun_ms"),
        "budget_ms": budget_ms,
        "overrun_note": "Separate from injected delay; no hard deadline is assumed",
    }


def _run_jmulti(task: dict[str, Any]) -> dict[str, Any]:
    suite = str(task["suite"])
    stratum = str(task["stratum"])
    seed = int(task["seed"])
    arm = str(task["arm"])
    smoke = bool(task["smoke"])
    spec = STRATA_SPECS[stratum]
    window_s = 600 if smoke else min(spec["hours"] * 3600, 7200)
    followup_s = 1200 if smoke else 18000
    workload, overrides, tape = materialize_tape(stratum, seed, window_s=window_s)
    if smoke:
        # The same materialized causal tape, truncated only for the fast smoke.
        workload = Workload(tuple(workload.wagons[:2]))
    workload_identity = {
        "wagons": [asdict(wagon) for wagon in workload.wagons],
        "background": [asdict(move) for move in workload.background],
    }
    workload_sha256 = canonical_sha256(workload_identity)
    # Hash causal content, not the seed/stratum labels used to generate it.
    actual_ids = {wagon.id for wagon in workload.wagons}
    tape_sha256 = canonical_sha256({
        **workload_identity,
        "repair_classes": {str(wid): tape["repair_classes"][str(wid)] for wid in sorted(actual_ids)},
        "rework": {key: value for key, value in tape["rework"].items()
                   if int(key.split(":", 1)[0]) in actual_ids},
    })
    budget_ms = float(task.get("budget_ms", 20.0))
    protocol = str(task.get("protocol", "DEV_ZERO"))
    mode = ABLATION_ARMS[arm]["mode"] if suite == "ablation" else HOLDOUT_MODES[arm]
    latency_mode = "zero" if suite == "ablation" else _latency_mode(arm, protocol)
    session_kwargs: dict[str, Any] = {
        "station_priority_mode": "dual_critical_path",
        "unified_coord_mode": mode,
        "uok_budget_ms": budget_ms,
        "uok_max_evals": 4 if smoke else 128,
        "decision_latency_mode": latency_mode,
        "decision_latency_s": budget_ms / 1000.0 if latency_mode == "fixed_s" else 0.0,
        # Wall-budget frontier runs must honor B; dev ablations use deterministic
        # evaluation budgets to isolate the structural ablation itself.
        "deterministic_v400_budget": suite == "ablation",
    }
    if arm == "B_seq_strong":
        session_kwargs.update(
            supply_dispatch_mode="sequential_decoupled",
            enable_fast_cvcr_tx=False,
        )
    budget_control = "deterministic_eval_cap" if suite == "ablation" else "wall_clock_ms"
    if arm in {"He2022_MA", "Ren2022_GPSO"} and budget_ms <= 0.5:
        # The paper-derived offspring operators can themselves consume the whole
        # tiny budget between their deadline check and candidate evaluation.
        # A mandatory warm-start-only cap is the safe, honest 0.5 ms frontier
        # point; all larger external-baseline budgets remain wall-controlled.
        session_kwargs["deterministic_v400_budget"] = True
        session_kwargs["uok_max_evals"] = 1
        budget_control = "warm_start_only_tiny_budget_guard"
    started = perf_counter()
    session = UnifiedSession.from_preset(
        f"h1h2-{suite}-{stratum}-{seed}-{protocol}-{budget_ms}-{arm}",
        "railway03_slp",
        preset="M2-Ext-Unified",
        workload=workload,
        config=RunConfig(
            seed=seed,
            fleet_size=6 if smoke else int(spec["fleet"]),
            horizon_s=followup_s,
        ),
        tick_s=window_s,
        frame_retention=1,
        shift_calendar=ShiftCalendar.preset(spec["hours"]),
        repair_class_mix=spec["mix"],
        bay_capacities_override=spec["bays"],
        due_allowance_multiplier=spec["due"],
        fleet_model="non_nested_5class",
        physical_feedback=True,
        reservation_backend="native",
        causal_rework=True,
        enable_dynamic_recovery=True,
        enable_pdg_liveness=True,
        enable_r3_runtime=True,
        wms_inventory_mode="strict_causal",
        asrs_physical_dispatch=True,
        initial_inventory=spec["initial_inventory"],
        safety_stock=spec["safety_stock"],
        reorder_qty=spec["reorder_qty"],
        v400_coupling="orthogonal",
        **overrides,
        **session_kwargs,
    )
    session.step_to(followup_s)
    wall_s = perf_counter() - started
    engine = session._engine
    snapshot = GlobalObjectiveEvaluator.capture_session(
        session, horizon_s=followup_s, offer_cutoff_s=window_s
    )
    evaluation = GlobalObjectiveEvaluator.evaluate(snapshot)
    telemetry = engine.unified_coord_telemetry()
    solve = telemetry["latencies"]["exact_repair"]
    selection_time = telemetry["latencies"].get("decision_solver")
    latency = telemetry["latency_metrics"]
    uok = telemetry["uok_metrics"]
    turns = _three_turnaround_metrics(engine, window_s)
    planned_offers = sum(wagon.release_s < window_s for wagon in workload.wagons)
    if planned_offers != evaluation.offered_orders:
        raise ProtocolError(f"Evaluated offer cohort differs from the input tape for {suite}/{arm}/{seed}")
    decision_span = _optional_decision_span(latency, budget_ms)
    scheduled = int(latency["plans_scheduled"])
    latency_mean = float(latency["total_latency_s"]) / scheduled if scheduled else 0.0
    finite_latencies = (
        wall_s,
        float(solve["p50_ms"]),
        float(solve["p95_ms"]),
        float(solve["max_ms"]),
        latency_mean,
        float(latency["max_latency_s"]),
    )
    if not all(math.isfinite(value) and value >= 0.0 for value in finite_latencies):
        raise RuntimeError(f"Non-finite/negative latency in {suite}/{arm}/{seed}")
    row = {
        "track": "J-MULTI",
        "suite": suite,
        "smoke": smoke,
        "stratum": stratum,
        "seed": seed,
        "arm": arm,
        "resolved_mode": engine.unified_coord_mode,
        "protocol": protocol,
        "budget_ms": budget_ms,
        "budget_control": budget_control,
        "budget_is_hard_deadline": False,
        "workload_sha256": workload_sha256,
        "workload_tape_sha256": tape_sha256,
        "offer_window_s": window_s,
        "evaluation_horizon_s": followup_s,
        "offered_cohort": planned_offers,
        "right_censored_cohort": len(evaluation.unfinished_order_ids),
        "censor_rule": "release_s < offer_window_s; incomplete at evaluation_horizon_s is right-censored",
        "uok_max_evals": int(session_kwargs["uok_max_evals"]),
        "decision_latency_mode": latency_mode,
        "decision_latency_s": float(engine.decision_latency_s),
        "decision_latency_mean_s": latency_mean,
        "decision_latency_max_s": float(latency["max_latency_s"]),
        "plans_scheduled": scheduled,
        "plans_applied": int(latency["plans_applied"]),
        "wall_s": wall_s,
        "solve_ms_p50": float(solve["p50_ms"]),
        "solve_ms_p95": float(solve["p95_ms"]),
        "solve_ms_max": float(solve["max_ms"]),
        "solve_count": int(solve["count"]),
        "solve_basis": "Stage-G exact_repair telemetry; not an H7 decision-span endpoint",
        "decision_span_ms": decision_span,
        "selection_time_ms": selection_time,
        "injection_metrics": {
            "mode": latency_mode,
            "plans_scheduled": scheduled,
            "plans_applied": int(latency["plans_applied"]),
            "plans_stale": latency.get("plans_stale"),
            "plans_noop": latency.get("plans_noop"),
            "plans_horizon_censored": latency.get("plans_horizon_censored"),
            "mean_s": latency_mean,
            "max_s": float(latency["max_latency_s"]),
        },
        "solver_basis": {
            "budget_semantics": "advisory wall/evaluation budget, not a hard deadline",
            "evals_used": int(uok.get("evals_used", 0)),
            "cpsat_optimal": int(uok.get("cpsat_optimal", 0)),
            "cpsat_timeouts": int(uok.get("cpsat_timeouts", 0)),
            "last_stop_reason": uok.get("uok_rh_last_stop_reason") or None,
            "last_gate_reason": uok.get("uok_rh_last_gate_reason") or None,
        },
        "solver_exception": {
            "status": "AVAILABLE" if "last_exception" in uok else "UNAVAILABLE",
            "detail": uok.get("last_exception"),
        },
        "uok_rh_commits": int(uok["uok_rh_commits"]),
        "uok_rh_gate_rejects": int(uok["uok_rh_gate_rejects"]),
        "stale_actions_rejected": int(latency["stale_actions_rejected"]),
        "collisions": int(engine.collisions),
        "deadlocks": len(engine.monitor.deadlocks),
        "deadlocks_at_horizon": len(engine.monitor.closed),
        "constraint_status": evaluation.constraint_status,
        "hard_constraint_pass": evaluation.constraint_status == "PASS",
        "constraint_violations": int(evaluation.feasibility.total_violations),
        "completed_orders": int(evaluation.objective.completed_orders),
        "weighted_tardiness_s": float(evaluation.objective.weighted_tardiness_s),
        "order_exposure_seconds": float(evaluation.objective.order_exposure_seconds),
        "residual_work_s": float(evaluation.objective.residual_work_s),
        "external_cost": float(evaluation.objective.external_cost),
        "turnaround": turns,
        **turns,
    }
    if suite == "ablation":
        row["ablation_id"] = ABLATION_ARMS[arm]["ablation_id"]
    return row


def _run_exec_replicate(task: dict[str, Any]) -> list[dict[str, Any]]:
    scale = int(task["scale"])
    severity = str(task["severity"])
    seed = int(task["seed"])
    smoke = bool(task["smoke"])
    plans = build_corridor_intersection_mapf_scenario(scale, seed)
    sadg = compile_sadg(plans)
    rng = Random(f"stage-h1h2/exec-adg/{scale}/{severity}/{seed}")
    low, high = (1.10, 1.60) if severity == "moderate" else (1.75, 3.50)
    delays = {
        sequence[1]: low + (high - low) * rng.random()
        for _agent_id, sequence in sorted(sadg.agent_vertices.items())
    }
    tape_digest = sha256(
        json.dumps(
            {f"{vertex[0]}:{vertex[1]}": value for vertex, value in sorted(delays.items())},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    rows = []
    for policy in EXEC_POLICIES:
        started = perf_counter()
        result = simulate_adg_execution(
            sadg,
            policy=policy,
            delay_multipliers=delays,
            replan_period_s=2.0,
            horizon_s=8.0,
            time_limit_s=0.02 if smoke else 0.05,
        )
        wall_s = perf_counter() - started
        p50 = float(result.milp_solve_ms_p50)
        p95 = float(result.milp_solve_ms_p95)
        if not all(math.isfinite(value) and value >= 0.0 for value in (wall_s, p50, p95)):
            raise RuntimeError(f"Non-finite EXEC-ADG latency: {scale}/{severity}/{seed}/{policy}")
        rows.append(
            {
                "track": "EXEC-ADG",
                "suite": "exec_adg",
                "scale": scale,
                "severity": severity,
                "seed": seed,
                "arm": policy,
                "delay_tape_sha256": tape_digest,
                "sum_completion_time": float(result.sum_completion_time),
                "makespan": float(result.makespan),
                "switches_committed": int(result.switches_committed),
                "milp_solves": int(result.milp_solves),
                "solve_ms_p50": p50,
                "solve_ms_p95": p95,
                # AdgExecutionResult exposes p50/p95 but not the sample maximum.
                "solve_ms_max": None,
                "solve_ms_max_status": "NOT_EXPOSED_BY_ADG_API",
                "wall_s": wall_s,
                "collisions": int(result.collisions),
                "deadlocks": int(result.deadlocks),
                "staged_head_violations": int(result.staged_head_violations),
                "acyclic_every_epoch": bool(result.acyclic_every_epoch),
                "milp_backends": sorted(set(result.milp_backends)),
            }
        )
    return rows


def _run_tasks(function: Any, tasks: list[dict[str, Any]], workers: int) -> list[Any]:
    if workers == 1:
        return [function(task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(function, tasks))


def _mean_or_none(rows: Sequence[dict[str, Any]], key: str) -> float | None:
    values = [float(row[key]) for row in rows if row.get(key) is not None]
    return mean(values) if values else None


def _summary_by_group(rows: Sequence[dict[str, Any]], group_keys: Sequence[str]) -> dict[str, Any]:
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[tuple(row[key] for key in group_keys)].append(row)
    metrics = (
        "weighted_tardiness_s",
        "completed_cohort",
        "formal_cycle_mean_s",
        "system_flow_mean_s",
        "external_queue_mean_s",
        "formal_3h_rate",
        "solve_ms_p50",
        "solve_ms_p95",
        "solve_ms_max",
        "decision_latency_mean_s",
        "sum_completion_time",
        "makespan",
        "wall_s",
    )
    summary = {}
    for key, group in sorted(groups.items(), key=lambda item: tuple(map(str, item[0]))):
        label = "|".join(str(value) for value in key)
        record: dict[str, Any] = dict(zip(group_keys, key))
        record["n"] = len(group)
        for metric in metrics:
            if any(metric in row for row in group):
                record[f"{metric}_mean" if not metric.endswith("_mean_s") else metric] = (
                    _mean_or_none(group, metric)
                )
        record["collisions"] = sum(int(row["collisions"]) for row in group)
        record["deadlocks"] = sum(int(row["deadlocks"]) for row in group)
        if "hard_constraint_pass" in group[0]:
            record["hard_constraint_pass_count"] = sum(
                bool(row["hard_constraint_pass"]) for row in group
            )
        if "staged_head_violations" in group[0]:
            record["staged_head_violations"] = sum(
                int(row["staged_head_violations"]) for row in group
            )
            record["acyclic_every_epoch"] = all(bool(row["acyclic_every_epoch"]) for row in group)
        summary[label] = record
    return summary


def _jmulti_rank_key(row: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """Stage G2's GlobalObjectiveEvaluator lexicographic rank."""

    return (
        -float(row["completed_orders"]),
        float(row["weighted_tardiness_s"]),
        float(row["order_exposure_seconds"]),
        float(row["residual_work_s"]),
        float(row["external_cost"]),
    )


def _paired_comparisons(
    rows: Sequence[dict[str, Any]],
    *,
    suite: str,
    track: str,
    anchors: Sequence[str],
    replicate_keys: Sequence[str],
    regime_keys: Sequence[str],
    endpoint: str,
    lexicographic_jmulti: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Compare within one track and apply one Holm family to the whole suite."""

    arms = list(dict.fromkeys(str(row["arm"]) for row in rows))
    indexed = {tuple(row[key] for key in (*replicate_keys, "arm")): row for row in rows}
    replicates = sorted(
        {tuple(row[key] for key in replicate_keys) for row in rows},
        key=lambda key: tuple(map(str, key)),
    )
    raw: dict[str, dict[str, Any]] = {}
    p_values: dict[str, float] = {}
    paired_records: dict[str, list[tuple[dict[str, Any], dict[str, Any], float, int]]] = {}
    for anchor in anchors:
        for candidate in arms:
            if candidate == anchor:
                continue
            comparison_id = f"{candidate}__vs__{anchor}"
            pairs = []
            deltas = []
            for replicate in replicates:
                candidate_row = indexed.get((*replicate, candidate))
                anchor_row = indexed.get((*replicate, anchor))
                if candidate_row is None or anchor_row is None:
                    continue
                delta = float(candidate_row[endpoint]) - float(anchor_row[endpoint])
                if lexicographic_jmulti:
                    candidate_rank = _jmulti_rank_key(candidate_row)
                    anchor_rank = _jmulti_rank_key(anchor_row)
                    outcome = (
                        -1
                        if candidate_rank < anchor_rank
                        else (1 if candidate_rank > anchor_rank else 0)
                    )
                else:
                    outcome = -1 if delta < -TIE_EPS else (1 if delta > TIE_EPS else 0)
                pairs.append((candidate_row, anchor_row, delta, outcome))
                deltas.append(delta)
            stats = paired_stats(deltas)
            if lexicographic_jmulti:
                wins = sum(pair[3] < 0 for pair in pairs)
                losses = sum(pair[3] > 0 for pair in pairs)
                stats.update(
                    wins=wins,
                    ties=len(pairs) - wins - losses,
                    losses=losses,
                    p_sign=_exact_sign_test_p(wins, losses),
                )
            raw[comparison_id] = {
                "track": track,
                "suite": suite,
                "candidate": candidate,
                "anchor": anchor,
                "endpoint": endpoint,
                "direction": "negative_mean_diff_favors_candidate",
                "sign_test_rank": (
                    "GlobalObjectiveEvaluator_lexicographic" if lexicographic_jmulti else endpoint
                ),
                **stats,
            }
            p_values[comparison_id] = float(stats["p_sign"])
            paired_records[comparison_id] = pairs
    adjusted = _holm_adjust(p_values)
    for comparison_id, p_holm in adjusted.items():
        raw[comparison_id]["p_holm"] = p_holm
        raw[comparison_id]["holm_family"] = suite
        raw[comparison_id]["holm_family_size"] = len(adjusted)

    regime_map = []
    for comparison_id, pairs in paired_records.items():
        groups: dict[tuple[Any, ...], list[tuple[float, int]]] = defaultdict(list)
        for candidate_row, _anchor_row, delta, pair_outcome in pairs:
            groups[tuple(candidate_row[key] for key in regime_keys)].append((delta, pair_outcome))
        for regime, group in sorted(groups.items(), key=lambda item: tuple(map(str, item[0]))):
            deltas = [value for value, _outcome in group]
            wins = sum(pair_outcome < 0 for _value, pair_outcome in group)
            losses = sum(pair_outcome > 0 for _value, pair_outcome in group)
            ties = len(group) - wins - losses
            outcome = (
                "tie" if wins == losses else ("candidate_wins" if wins > losses else "anchor_wins")
            )
            regime_map.append(
                {
                    "comparison_id": comparison_id,
                    "candidate": raw[comparison_id]["candidate"],
                    "anchor": raw[comparison_id]["anchor"],
                    **dict(zip(regime_keys, regime)),
                    "n_pairs": len(group),
                    "mean_diff": mean(deltas),
                    "wins": wins,
                    "ties": ties,
                    "losses": losses,
                    "outcome": outcome,
                }
            )
    return raw, regime_map


def _task_identity(task: dict[str, Any]) -> str:
    return (
        f"holdout/{task['stratum']}/{task['seed']}/{task['protocol']}/"
        f"{float(task['budget_ms']):g}/{task['arm']}"
    )


def _primary_regimes(budgets: Sequence[float] = BUDGET_GRID_MS) -> list[tuple[str, float, str]]:
    """The frozen ten-member family: one anchor within each protocol/budget regime."""

    return [
        (
            protocol,
            float(budget),
            "H7_fixed_B_reference" if protocol == "P1" else "H7_m0_bnb_native",
        )
        for protocol in ("P1", "P2")
        for budget in budgets
    ]


def _stratified_bootstrap_ci95(
    pairs: Sequence[tuple[str, float]],
    *,
    seed: int = BOOTSTRAP_SEED,
    n_boot: int = BOOTSTRAP_RESAMPLES,
) -> tuple[float, float] | tuple[None, None]:
    """Resample paired seeds within stratum, preserving each stratum's size."""

    if not pairs:
        return None, None
    groups: dict[str, list[float]] = defaultdict(list)
    for stratum, value in pairs:
        groups[stratum].append(float(value))
    if any(not math.isfinite(value) for _stratum, value in pairs):
        raise ValueError("Stratified bootstrap deltas must be finite")
    rng = Random(seed)
    total = len(pairs)
    boot_means = []
    for _ in range(n_boot):
        sampled = []
        for stratum in sorted(groups):
            values = groups[stratum]
            sampled.extend(values[rng.randrange(len(values))] for _ in values)
        boot_means.append(sum(sampled) / total)
    boot_means.sort()
    return boot_means[int(0.025 * n_boot)], boot_means[int(0.975 * n_boot)]


def _required_count(row: dict[str, Any], key: str) -> int:
    value = row.get(key)
    if type(value) is not int or value < 0:
        raise ProtocolError(f"{key} must be a present nonnegative integer")
    return value


def _validate_holdout_row(row: dict[str, Any], task: dict[str, Any]) -> dict[str, int]:
    counts = {
        key: _required_count(row, key)
        for key in (
            "collisions",
            "deadlocks",
            "constraint_violations",
            "offered_cohort",
            "right_censored_cohort",
            "completed_orders",
        )
    }
    hard_pass = row.get("hard_constraint_pass")
    status = row.get("constraint_status")
    if type(hard_pass) is not bool or status not in {"PASS", "FAIL", "UNKNOWN", "NA"}:
        raise ProtocolError("Invalid hard-pass flag or constraint status")
    if hard_pass != (status == "PASS"):
        raise ProtocolError("Hard-pass flag and constraint status are inconsistent")
    violations = counts["constraint_violations"]
    if (status == "FAIL" and violations < 1) or (status != "FAIL" and violations != 0):
        raise ProtocolError("Constraint status and violation count are inconsistent")
    if counts["completed_orders"] + counts["right_censored_cohort"] != counts["offered_cohort"]:
        raise ProtocolError("Offered cohort conservation failed")

    smoke = bool(task["smoke"])
    spec = STRATA_SPECS[str(task["stratum"])]
    expected_windows = {
        "offer_window_s": 600 if smoke else min(spec["hours"] * 3600, 7200),
        "evaluation_horizon_s": 1200 if smoke else 18000,
    }
    for key, expected in expected_windows.items():
        value = row.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or float(value) != float(expected)
        ):
            raise ProtocolError(f"Frozen {key} is missing or differs for {task['stratum']}")
    for key in (
        "weighted_tardiness_s",
        "order_exposure_seconds",
        "residual_work_s",
        "external_cost",
    ):
        value = row.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ProtocolError(f"{key} must be finite and nonnegative")
    return counts


def _row_is_safe(row: dict[str, Any]) -> bool:
    return (
        row["hard_constraint_pass"]
        and row["collisions"] == 0
        and row["deadlocks"] == 0
    )


def _holdout_analysis(
    rows: Sequence[dict[str, Any]], expected_tasks: Sequence[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validate complete identities/tapes, then run the preregistered paired analysis."""

    expected_ids = [_task_identity(task) for task in expected_tasks]
    observed_ids = [_task_identity(row) for row in rows]
    if len(set(expected_ids)) != len(expected_ids) or len(set(observed_ids)) != len(observed_ids):
        raise ProtocolError("Duplicate holdout task identity")
    if set(observed_ids) != set(expected_ids) or len(rows) != len(expected_tasks):
        raise ProtocolError("Missing or alien holdout identities; summary is forbidden")
    indexed = {_task_identity(row): row for row in rows}
    expected_by_id = {_task_identity(task): task for task in expected_tasks}
    pair_tapes: dict[tuple[str, int], tuple[str, str]] = {}
    pair_offered: dict[tuple[str, int], int] = {}
    for row in rows:
        pair = (str(row["stratum"]), int(row["seed"]))
        counts = _validate_holdout_row(row, expected_by_id[_task_identity(row)])
        digests = (row.get("workload_tape_sha256"), row.get("workload_sha256"))
        if any(
            not isinstance(value, str)
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in digests
        ):
            raise ProtocolError("Missing workload/tape identity digest")
        if pair in pair_tapes and pair_tapes[pair] != digests:
            raise ProtocolError("Aliased or mismatched tape within a paired seed")
        if pair in pair_offered and pair_offered[pair] != counts["offered_cohort"]:
            raise ProtocolError("Paired arms do not share the offered denominator")
        pair_tapes[pair] = digests
        pair_offered[pair] = counts["offered_cohort"]

    tape_owners: dict[str, tuple[str, int]] = {}
    workload_pairs: dict[str, set[tuple[str, int]]] = defaultdict(set)
    for pair, (tape_digest, workload_digest) in pair_tapes.items():
        if tape_digest in tape_owners and tape_owners[tape_digest] != pair:
            raise ProtocolError("Tape digest is aliased across independent seed pairs")
        tape_owners[tape_digest] = pair
        workload_pairs[workload_digest].add(pair)
    repeated_workloads = [
        {
            "workload_sha256": digest,
            "seed_pairs": [
                {"stratum": stratum, "seed": seed} for stratum, seed in sorted(pairs)
            ],
            "distinct_causal_tapes": len({pair_tapes[pair][0] for pair in pairs}),
        }
        for digest, pairs in sorted(workload_pairs.items())
        if len(pairs) > 1
    ]

    smoke = any(bool(task.get("smoke")) for task in expected_tasks)
    budgets = sorted({float(task["budget_ms"]) for task in expected_tasks})
    regimes = _primary_regimes(budgets)
    raw: dict[str, dict[str, Any]] = {}
    p_values: dict[str, float] = {}
    pair_details: dict[str, list[dict[str, Any]]] = {}
    for protocol, budget, anchor in regimes:
        for candidate in HOLDOUT_MODES:
            if candidate == anchor:
                continue
            comparison_id = f"{candidate}__vs__{anchor}__{protocol}__{budget:g}"
            primary = candidate == "UOK_RH"
            details: list[dict[str, Any]] = []
            for task in expected_tasks:
                if (
                    task["arm"] != candidate
                    or task["protocol"] != protocol
                    or float(task["budget_ms"]) != budget
                ):
                    continue
                base = dict(task, arm=anchor)
                candidate_row = indexed[_task_identity(task)]
                anchor_row = indexed[_task_identity(base)]
                candidate_safe = _row_is_safe(candidate_row)
                anchor_safe = _row_is_safe(anchor_row)
                if candidate_safe != anchor_safe:
                    outcome = -1 if candidate_safe else 1
                    rank = "safety"
                elif not candidate_safe:
                    outcome = 0
                    rank = "both_unsafe_tie"
                else:
                    candidate_rank = _jmulti_rank_key(candidate_row)
                    anchor_rank = _jmulti_rank_key(anchor_row)
                    outcome = (
                        -1
                        if candidate_rank < anchor_rank
                        else (1 if candidate_rank > anchor_rank else 0)
                    )
                    rank = "GlobalObjectiveEvaluator_lexicographic"
                both_safe = candidate_safe and anchor_safe
                details.append(
                    {
                        "stratum": task["stratum"],
                        "seed": int(task["seed"]),
                        "candidate_safe": candidate_safe,
                        "anchor_safe": anchor_safe,
                        "both_safe": both_safe,
                        "rank": rank,
                        "outcome": outcome,
                        "weighted_tardiness_delta_s": (
                            float(candidate_row["weighted_tardiness_s"])
                            - float(anchor_row["weighted_tardiness_s"])
                            if both_safe
                            else None
                        ),
                    }
                )
            expected_pairs = len({(task["stratum"], task["seed"]) for task in expected_tasks})
            if len(details) != expected_pairs:
                raise ProtocolError("Incomplete independent (stratum, seed) pair unit")
            wins = sum(detail["outcome"] < 0 for detail in details)
            losses = sum(detail["outcome"] > 0 for detail in details)
            quality_pairs = [
                (detail["stratum"], detail["weighted_tardiness_delta_s"])
                for detail in details
                if detail["both_safe"]
            ]
            low, high = _stratified_bootstrap_ci95(quality_pairs)
            quality_deltas = [value for _stratum, value in quality_pairs]
            record: dict[str, Any] = {
                "track": "J-MULTI",
                "suite": "holdout",
                "candidate": candidate,
                "anchor": anchor,
                "protocol": protocol,
                "budget_ms": budget,
                "comparison_role": "PRIMARY" if primary else "DESCRIPTIVE",
                "independent_pair_unit": "(stratum, seed) within protocol/budget regime",
                "n_pairs": len(details),
                "wins": wins,
                "ties": len(details) - wins - losses,
                "losses": losses,
                "candidate_only_safe": sum(
                    d["candidate_safe"] and not d["anchor_safe"] for d in details
                ),
                "anchor_only_safe": sum(
                    d["anchor_safe"] and not d["candidate_safe"] for d in details
                ),
                "both_unsafe": sum(
                    not d["candidate_safe"] and not d["anchor_safe"] for d in details
                ),
                "both_safe": sum(d["both_safe"] for d in details),
                "sign_test_rank": "safety-first, then GlobalObjectiveEvaluator lexicographic",
                "weighted_tardiness_conditional_both_safe": {
                    "condition": "both arms safe; unsafe pairs excluded from quality endpoint",
                    "n_pairs": len(quality_deltas),
                    "mean_diff_s": mean(quality_deltas) if quality_deltas else None,
                    "median_diff_s": median(quality_deltas) if quality_deltas else None,
                    "stratified_bootstrap_ci95_low_s": low,
                    "stratified_bootstrap_ci95_high_s": high,
                    "inferential_quality_claim": False,
                },
                "inference_status": "DEVELOPMENT_SMOKE"
                if smoke
                else ("CONFIRMATORY" if primary else "DESCRIPTIVE"),
            }
            if repeated_workloads:
                record["workload_alias_guard"] = {
                    "status": "REPEATED_WORKLOAD_DISTINCT_CAUSAL_TAPES",
                    "aliases": repeated_workloads,
                    "independence_claim": (
                        "Distinct causal-tape seed pairs only; workload content is repeated"
                    ),
                }
            if primary:
                record["p_sign"] = _exact_sign_test_p(wins, losses)
                p_values[comparison_id] = record["p_sign"]
            raw[comparison_id] = record
            pair_details[comparison_id] = details
    adjusted = _holm_adjust(p_values)
    for comparison_id, p_holm in adjusted.items():
        raw[comparison_id]["p_holm"] = p_holm
        raw[comparison_id]["holm_family"] = "H_W4_PRIMARY_10"
        raw[comparison_id]["holm_family_size"] = len(adjusted)
    regime_map = []
    for comparison_id, details in pair_details.items():
        for stratum in HARD_STRATA:
            selected = [detail for detail in details if detail["stratum"] == stratum]
            if not selected:
                continue
            wins = sum(detail["outcome"] < 0 for detail in selected)
            losses = sum(detail["outcome"] > 0 for detail in selected)
            regime_map.append(
                {
                    "comparison_id": comparison_id,
                    "stratum": stratum,
                    "n_pairs": len(selected),
                    "wins": wins,
                    "ties": len(selected) - wins - losses,
                    "losses": losses,
                    "both_safe": sum(detail["both_safe"] for detail in selected),
                    "both_unsafe": sum(
                        not detail["candidate_safe"] and not detail["anchor_safe"]
                        for detail in selected
                    ),
                    "inference": "DESCRIPTIVE_REGIME_MAP",
                }
            )
    return raw, regime_map


def _ablation_tasks(seed_count: int, smoke: bool, strata: Sequence[str]) -> tuple[list[dict], dict]:
    full_plan = _seed_blocks(13101, seed_count)
    selected = list(strata)
    seed_plan = {stratum: full_plan[stratum][: 1 if smoke else seed_count] for stratum in selected}
    tasks = [
        {"suite": "ablation", "stratum": stratum, "seed": seed, "arm": arm, "smoke": smoke}
        for stratum in selected
        for seed in seed_plan[stratum]
        for arm in ABLATION_ARMS
    ]
    return tasks, seed_plan


def _holdout_tasks(seed_count: int, smoke: bool, strata: Sequence[str]) -> tuple[list[dict], dict]:
    if not smoke:
        raise ProtocolError("Full holdout tasks require an explicit reviewed seed plan")
    full_plan = _seed_blocks(82101, seed_count)
    selected = list(strata)
    seed_plan = {stratum: full_plan[stratum][: 1 if smoke else seed_count] for stratum in selected}
    budgets = BUDGET_GRID_MS[:2] if smoke else BUDGET_GRID_MS
    tasks = [
        {
            "suite": "holdout",
            "stratum": stratum,
            "seed": seed,
            "arm": arm,
            "protocol": protocol,
            "budget_ms": budget,
            "smoke": smoke,
        }
        for stratum in selected
        for seed in seed_plan[stratum]
        for protocol in ("P1", "P2")
        for budget in budgets
        for arm in HOLDOUT_MODES
    ]
    return tasks, seed_plan


def _holdout_tasks_from_plan(
    seed_plan: dict[str, list[int]], *, smoke: bool = False, deterministic_shuffle: bool = False
) -> list[dict[str, Any]]:
    budgets = BUDGET_GRID_MS[:2] if smoke else BUDGET_GRID_MS
    tasks = [
        {
            "suite": "holdout",
            "stratum": stratum,
            "seed": seed,
            "arm": arm,
            "protocol": protocol,
            "budget_ms": budget,
            "smoke": smoke,
        }
        for stratum in HARD_STRATA
        for seed in seed_plan[stratum]
        for protocol in ("P1", "P2")
        for budget in budgets
        for arm in HOLDOUT_MODES
    ]
    if deterministic_shuffle:
        Random("stage-h1h2-dynamic-ttq/2/confirmation-order").shuffle(tasks)
    return tasks


def _confirmation_protocol(tasks: Sequence[dict[str, Any]]) -> dict[str, Any]:
    cohort_windows = {
        stratum: {
            "offer_window_s": min(STRATA_SPECS[stratum]["hours"] * 3600, 7200),
            "evaluation_horizon_s": 18000,
            "censor_rule": "release before offer cutoff; incomplete at horizon is right-censored",
        }
        for stratum in HARD_STRATA
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "strata": list(HARD_STRATA),
        "arms": list(HOLDOUT_MODES),
        "budget_grid_ms": list(BUDGET_GRID_MS),
        "budget_semantics": "solver basis/stop/exception telemetry; advisory budget, never a hard deadline",
        "protocols": {
            "P1": "nominal injected d=B/1000 for like arms and H7_fixed_B_reference",
            "P2": "measured policy performance; fixed-B H7 is a nominal sensitivity reference only",
            "native_controls": ["H7_m0_bnb_native", "H7_m0_bnb_native_zero"],
        },
        "task_count": len(tasks),
        "execution_order": [_task_identity(task) for task in tasks],
        "execution_order_sha256": canonical_sha256([_task_identity(task) for task in tasks]),
        "execution_shuffle": "Random(stage-h1h2-dynamic-ttq/2/confirmation-order), single worker",
        "cohort_windows": cohort_windows,
        "inference": {
            "family_id": "H_W4_PRIMARY_10",
            "family_members": [
                f"UOK_RH__vs__{anchor}__{protocol}__{budget:g}"
                for protocol, budget, anchor in _primary_regimes()
            ],
            "family_size": 10,
            "test": "two-sided exact sign test with Holm step-down",
            "pair_unit": "(stratum, seed) within each protocol/budget regime",
            "rank": "Safety-first (no collision, no deadlock episode, objective hard checks PASS); then lexicographic",
            "quality_endpoint": "weighted_tardiness_s, conditional on both-safe, stratified paired bootstrap CI",
            "secondary_comparisons": "descriptive only",
            "no_midrun_family_edits": True,
        },
    }


def _execute_holdout_ledger(
    tasks: list[dict[str, Any]],
    *,
    ledger_path: Path,
    manifest_sha256: str,
    environment: dict[str, Any],
    resume: bool,
    worker: Any = _run_jmulti,
) -> list[dict[str, Any]]:
    """Execute fake or real workers with atomic checkpoints and retained failures."""

    ledger = RunLedger(
        ledger_path,
        manifest_sha256=manifest_sha256,
        environment=environment,
        tasks=tasks,
        identity=_task_identity,
    )
    if resume:
        ledger.request_resume()
    with ledger:
        for task in ledger.pending_tasks():
            try:
                row = worker(task)
            except Exception as exc:  # checkpoint every failure and finish the precommitted order
                ledger.record_failure(task, exc)
            else:
                ledger.record_success(task, row)
        return ledger.finish()


def _exec_tasks(seed_count: int, smoke: bool) -> tuple[list[dict], dict]:
    scales = EXEC_SCALES[:1] if smoke else EXEC_SCALES
    severities = EXEC_SEVERITIES[:1] if smoke else EXEC_SEVERITIES
    count = 2 if smoke else seed_count
    base_seed = 83101 if smoke else 71001
    seed_plan = {
        f"{scale}/{severity}": list(range(base_seed, base_seed + count))
        for scale in scales
        for severity in severities
    }
    tasks = [
        {"scale": scale, "severity": severity, "seed": seed, "smoke": smoke}
        for scale in scales
        for severity in severities
        for seed in range(base_seed, base_seed + count)
    ]
    return tasks, seed_plan


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite", choices=("all", "ablation", "holdout", "exec_adg"), default="all"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="Fast two-budget development smoke")
    mode.add_argument("--full", action="store_true", help="Full suite; holdout is manifest-gated")
    parser.add_argument("--seeds-per-stratum", type=int, default=None)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--out-json", type=Path, required=True, help="New external scratch output")
    parser.add_argument("--require-clean-git", action="store_true")
    parser.add_argument(
        "--seed-plan", type=Path, help="Reviewed JSON: exactly five IDs per named stratum"
    )
    parser.add_argument(
        "--prepare-holdout", type=Path, help="Write exclusive manifest and exit before simulation"
    )
    parser.add_argument(
        "--holdout-manifest", type=Path, help="Prepared manifest required for a full holdout"
    )
    parser.add_argument("--confirm-quiet-host", default="", help="Preregistered host fingerprint")
    parser.add_argument(
        "--ledger-json", type=Path, help="External checkpoint ledger (default: OUTPUT.ledger.json)"
    )
    parser.add_argument(
        "--resume", action="store_true", help="Explicit same-manifest/host resume; retain failures"
    )
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.seeds_per_stratum is not None and args.seeds_per_stratum < 1:
        parser.error("--seeds-per-stratum must be positive")
    if args.full and args.suite == "all":
        parser.error("Run each full suite separately; only --suite holdout is sealed and resumable")
    sealed_holdout = args.full and args.suite == "holdout"
    if sealed_holdout and args.workers != 1:
        parser.error("All sealed execution (including P2) is strictly --workers 1")
    if not sealed_holdout and (
        args.resume or args.confirm_quiet_host or any(value is not None for value in (
            args.seed_plan, args.prepare_holdout, args.holdout_manifest, args.ledger_json,
        ))
    ):
        parser.error("Only a full holdout may use confirmation seeds, manifests, a ledger or --resume")
    if sealed_holdout and (
        args.seed_plan is None or args.holdout_manifest is None and args.prepare_holdout is None
    ):
        parser.error("A full holdout requires --seed-plan and an explicit prepared --holdout-manifest")
    if sealed_holdout and args.prepare_holdout is None and not args.confirm_quiet_host:
        parser.error("Full holdout execution requires explicit --confirm-quiet-host HOST_FINGERPRINT")
    if sealed_holdout and args.seeds_per_stratum not in {None, 5}:
        parser.error("The frozen holdout grid requires exactly five seeds per stratum")

    try:
        output_path = require_external_path(args.out_json, ROOT, label="Output path")
    except ProtocolError as exc:
        parser.error(str(exc))
    if output_path.exists():
        parser.error(f"Refusing to overwrite an existing result: {output_path}")
    selected = ("ablation", "holdout", "exec_adg") if args.suite == "all" else (args.suite,)
    smoke = bool(args.smoke)
    count = args.seeds_per_stratum if args.seeds_per_stratum is not None else 5
    exec_count = args.seeds_per_stratum if args.seeds_per_stratum is not None else 10
    ledger_path = args.ledger_json or output_path.with_name(output_path.name + ".ledger.json")
    if sealed_holdout:
        ledger_path = require_external_path(ledger_path, ROOT, label="Ledger path")
        lock_path = require_external_path(ledger_lock_path(ledger_path), ROOT, label="Ledger lock")
        if args.prepare_holdout is not None and args.holdout_manifest is not None:
            parser.error("Choose either --prepare-holdout or --holdout-manifest")
        path_roles = {
            "result": output_path,
            "ledger": ledger_path,
            "ledger lock": lock_path,
            "seed plan": args.seed_plan.expanduser().resolve(),
            "manifest": (args.prepare_holdout or args.holdout_manifest).expanduser().resolve(),
        }
        for (left_role, left), (right_role, right) in combinations(path_roles.items(), 2):
            if left == right or left in right.parents or right in left.parents:
                parser.error(f"{left_role} and {right_role} must use distinct, non-nested file paths")
        for role, path in path_roles.items():
            if any(parent.exists() and not parent.is_dir() for parent in path.parents):
                parser.error(f"A parent of the {role} path is not a directory: {path}")

    manifest: dict[str, Any] | None = None
    full_seed_plan: dict[str, list[int]] | None = None
    full_holdout_tasks: list[dict[str, Any]] | None = None
    environment: dict[str, Any] | None = None
    intended_options = {
        "suite": args.suite,
        "mode": "full",
        "workers": 1,
        "seeds_per_stratum": 5,
        "exec_seeds_per_scale_severity": exec_count,
        "out_json": str(output_path),
        "ledger_json": str(ledger_path),
    }
    native_artifacts = _native_artifact_pins()
    if sealed_holdout:
        if args.seed_plan is None:
            parser.error("--seed-plan is required")
        full_seed_plan = validate_seed_plan(read_json_strict(args.seed_plan), HARD_STRATA)
        full_holdout_tasks = _holdout_tasks_from_plan(full_seed_plan, deterministic_shuffle=True)
        if len(full_holdout_tasks) != 2000:
            raise ProtocolError("Frozen full grid must contain exactly 2000 holdout tasks")
        protocol = _confirmation_protocol(full_holdout_tasks)
        if args.prepare_holdout is not None:
            manifest = prepare_holdout_manifest(
                seed_plan_path=args.seed_plan,
                manifest_path=args.prepare_holdout,
                output_path=output_path,
                root=ROOT,
                strata=HARD_STRATA,
                hashed_sources=HASHED_SOURCES,
                protocol=protocol,
                intended_options=intended_options,
                native_artifacts=native_artifacts,
            )
            print(
                "[H1H2 PREREGISTERED] "
                + json.dumps(
                    {"tasks": 2000, "manifest_sha256": manifest["manifest_sha256"]}, sort_keys=True
                )
            )
            return 0
        environment = host_environment()
        manifest = verify_holdout_manifest(
            seed_plan_path=args.seed_plan,
            manifest_path=args.holdout_manifest,
            output_path=output_path,
            root=ROOT,
            strata=HARD_STRATA,
            hashed_sources=HASHED_SOURCES,
            expected_protocol=protocol,
            intended_options=intended_options,
            native_artifacts=native_artifacts,
            quiet_host_confirmation=args.confirm_quiet_host,
            environment=environment,
        )

    git_head, git_dirty = _git_info()
    if args.require_clean_git and git_dirty:
        raise SystemExit("ERROR: --require-clean-git failed: working tree is dirty")
    hashes_before = _source_hashes()
    started = perf_counter()
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "git_head": git_head,
        "git_dirty": git_dirty,
        "source_sha256": hashes_before,
        "native_artifacts": native_artifacts,
        "provenance": PROVENANCE,
        "mode": "smoke" if smoke else "full",
        "preregistration": {
            "bootstrap_seed": BOOTSTRAP_SEED,
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "tie_epsilon": TIE_EPS,
            "track_separation": "No paired comparison or Holm family crosses J-MULTI and EXEC-ADG",
            "budget_grid_ms": list(BUDGET_GRID_MS[:2] if smoke else BUDGET_GRID_MS),
            "protocols": {
                "P1": "fixed_s decision latency d=B/1000 for frontier arms and H7_fixed_B_reference",
                "P2": "measured_wall quality/compute/state dynamics; no realized-delay matching claim",
                "H7_references": "native=measured_wall; native_zero=zero; fixed_B=fixed_s in both, nominal only in P2",
                "budget_deadline": "advisory solver basis only; record stop/exception, not a hard deadline",
                "tiny_external_budget_guard": (
                    "He2022_MA/Ren2022_GPSO at B=0.5 use one mandatory warm-start "
                    "evaluation; larger B values use wall-clock budgets"
                ),
            },
            "primary_inference": {
                "family_id": "H_W4_PRIMARY_10",
                "family_size": 4 if smoke else 10,
                "members": "UOK_RH vs fixed-B in P1 and native in P2, separately per budget",
                "secondary": "descriptive W/T/L and safety accounting only",
            },
        },
    }
    if manifest is not None:
        payload["confirmation_manifest_sha256"] = manifest["manifest_sha256"]
        payload["host_environment"] = environment

    if "ablation" in selected:
        tasks, seed_plan = _ablation_tasks(count, smoke, HARD_STRATA[:1] if smoke else HARD_STRATA)
        rows = _run_tasks(_run_jmulti, tasks, 1 if smoke else args.workers)
        pairwise, regime_map = _paired_comparisons(
            rows,
            suite="ablation",
            track="J-MULTI",
            anchors=("H7_m0_bnb",),
            replicate_keys=("stratum", "seed"),
            regime_keys=("stratum",),
            endpoint="weighted_tardiness_s",
            lexicographic_jmulti=True,
        )
        payload["ablation"] = {
            "track": "J-MULTI",
            "suite": "A",
            "seed_plan": seed_plan,
            "seed_status": "DEVELOPMENT_ABLATION",
            "arms": ABLATION_ARMS,
            "primary_endpoint": "weighted_tardiness_s",
            "rows": rows,
            "summary": _summary_by_group(rows, ("arm",)),
            "pairwise": pairwise,
            "regime_map": regime_map,
        }

    if "holdout" in selected:
        if smoke:
            tasks, seed_plan = _holdout_tasks(count, True, HARD_STRATA[:1])
            rows = _run_tasks(_run_jmulti, tasks, 1)
            seed_status = "DEVELOPMENT_SMOKE_NOT_CONFIRMATION"
        else:
            if (
                full_holdout_tasks is None
                or full_seed_plan is None
                or manifest is None
                or environment is None
            ):
                raise ProtocolError("Internal manifest/task custody invariant failed")
            tasks = full_holdout_tasks
            seed_plan = full_seed_plan
            rows = _execute_holdout_ledger(
                tasks,
                ledger_path=ledger_path,
                manifest_sha256=manifest["manifest_sha256"],
                environment=environment,
                resume=args.resume,
            )
            seed_status = "EXTERNALLY_REVIEWED_PREREGISTERED_SEED_PLAN"
        pairwise, regime_map = _holdout_analysis(rows, tasks)
        payload["holdout"] = {
            "track": "J-MULTI",
            "suite": "B",
            "seed_plan": seed_plan,
            "seed_status": seed_status,
            "arms": list(HOLDOUT_MODES),
            "task_count": len(tasks),
            "primary_endpoint": "safety-first lexicographic; conditional weighted_tardiness_s interval",
            "rows": rows,
            "summary": _summary_by_group(rows, ("arm", "protocol", "budget_ms")),
            "pairwise": pairwise,
            "regime_map": regime_map,
        }

    if "exec_adg" in selected:
        tasks, seed_plan = _exec_tasks(exec_count, smoke)
        nested = _run_tasks(_run_exec_replicate, tasks, 1 if smoke else args.workers)
        rows = [row for replicate in nested for row in replicate]
        pairwise, regime_map = _paired_comparisons(
            rows,
            suite="exec_adg",
            track="EXEC-ADG",
            anchors=("fixed_adg",),
            replicate_keys=("scale", "severity", "seed"),
            regime_keys=("scale", "severity"),
            endpoint="sum_completion_time",
        )
        for comparison in pairwise.values():
            comparison.pop("p_sign", None)
            comparison.pop("p_holm", None)
            comparison.pop("holm_family", None)
            comparison.pop("holm_family_size", None)
            comparison["inference_status"] = "DESCRIPTIVE_POOLED_REPEATED_SEED_IDS_ACROSS_SCALES"
        payload["exec_adg"] = {
            "track": "EXEC-ADG",
            "suite": "C",
            "seed_plan": seed_plan,
            "seed_status": "DEVELOPMENT_SMOKE" if smoke else "DEVELOPMENT_W3_SEED_REPLAY_NOT_FRESH",
            "inference_limitation": "Repeated seed IDs across scales are pooled descriptively, not independent confirmation",
            "arms": list(EXEC_POLICIES),
            "primary_endpoint": "sum_completion_time",
            "rows": rows,
            "summary": _summary_by_group(rows, ("arm", "scale", "severity")),
            "pairwise": pairwise,
            "regime_map": regime_map,
        }

    hashes_after = _source_hashes()
    if hashes_before != hashes_after:
        raise RuntimeError("Source files mutated during Stage H1/H2 benchmark execution")
    if _native_artifact_pins() != native_artifacts:
        raise ProtocolError("Native artifact or solver backend changed during execution")
    if manifest is not None and _git_info() != (manifest["git_head"], False):
        raise ProtocolError("Confirmation requires the same clean HEAD through publication")
    payload["wall_s"] = perf_counter() - started
    payload["run_counts"] = {suite: len(payload[suite]["rows"]) for suite in selected}
    atomic_publish_json(output_path, payload)
    observed = {
        suite: {
            "runs": len(payload[suite]["rows"]),
            "collisions": sum(row["collisions"] for row in payload[suite]["rows"]),
            "deadlocks": sum(row["deadlocks"] for row in payload[suite]["rows"]),
        }
        for suite in selected
    }
    print("[H1H2 SUMMARY] " + json.dumps(observed, sort_keys=True))
    print(f"[H1H2 OUTPUT] {output_path} ({payload['wall_s']:.3f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
