"""Workshop-F-100v2 continuous-time concurrency and active-charging benchmark.

Regimes:
  H3-A: 54 wagons/day steady state, H7_m0_bnb versus B_seq_strong.
  H3-B: wagon bursts plus dense multi-branch BackgroundMove pulses.
  H3-C: the same high-concurrency transport stress with low-SoC charging.

No sampled A(t) statistic is used: every concurrency number is integrated from
committed half-open occupancy intervals.  Full mode runs three seeds per case;
smoke mode uses one seed and a 24 h, half-period H3-A scaling.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

for _variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_variable] = "1"

from amr_sched.rf_mars.concurrency_telemetry import (  # noqa: E402
    ConcurrencyObserver,
    audit_charging_energy_conservation,
    compute_continuous_concurrency_stats,
    extract_carrier_moving_intervals,
    extract_committed_active_tours,
)
from amr_sched.rf_mars.kitting_dag import BackgroundMove, make_workload  # noqa: E402
from amr_sched.rf_mars.schema import BRANCHES  # noqa: E402
from amr_sched.rf_mars.simulator import RunConfig  # noqa: E402
from amr_sched.rf_mars.workshop_v2_100agv import (  # noqa: E402
    SCENARIO_ID,
    workshop_100v2_charger_resources,
)
from amr_sched.unified_runtime.acceptance_window import audit_window  # noqa: E402
from amr_sched.unified_runtime.objective_contract import GlobalObjectiveEvaluator  # noqa: E402
from amr_sched.unified_runtime.r3_runtime import R3Config  # noqa: E402
from amr_sched.unified_runtime.scenario_loader import load_scenario  # noqa: E402
from amr_sched.unified_runtime.session import UnifiedSession  # noqa: E402

SCHEMA_VERSION = "stage-h3-100agv-concurrency/1"
FULL_SEEDS = (51001, 51002, 51003)
SMOKE_SEED = 51001


def _r3_config(spec: Any, *, low_soc: bool) -> R3Config:
    options: dict[str, Any] = {}
    if low_soc:
        options = {
            "initial_soc": 0.28,
            "charge_threshold_soc": 0.25,
            "spec": replace(R3Config().spec, reserve_soc=0.15),
        }
    return R3Config(
        enabled=True,
        book_charger_trips=True,
        enforce_battery_availability=True,
        charger_resources=workshop_100v2_charger_resources(spec),
        **options,
    )


def _stress_workload(seed: int, horizon_s: int, *, charge_cadence: bool = False):
    """Create simultaneous capability-diverse pulses across all four branches.

    ``charge_cadence=True`` spaces 50-move pulses every 1,800 s so low-SoC carriers
    genuinely complete missions, enter idle windows, and physically book trips to
    the 16 dedicated charging berths instead of staying perpetually saturated.
    """
    if charge_cadence:
        waves = max(2, horizon_s // 1800)
        workload = make_workload(
            seed,
            waves=waves,
            wagons_per_wave=3,
            wave_period_s=1800,
            release_jitter_s=20,
            disassembly_s=(180, 360, 240),
            branch_service_s=((300, 600, 420),) * 4,
            assembly_s=(180, 360, 240),
        )
        moves: list[BackgroundMove] = []
        for pulse in range(0, horizon_s, 1800):
            for index in range(50):
                moves.append(BackgroundMove(
                    len(moves),
                    pulse,
                    BRANCHES[(index + pulse // 1800) % len(BRANCHES)],
                    bool(index % 2),
                    (index + 3 * (pulse // 1800)) % 12,
                ))
        return replace(workload, background=tuple(moves))
    waves = max(2, horizon_s // 1200)
    workload = make_workload(
        seed,
        waves=waves,
        wagons_per_wave=6,
        wave_period_s=600,
        release_jitter_s=20,
        disassembly_s=(180, 360, 240),
        branch_service_s=((300, 600, 420),) * 4,
        assembly_s=(180, 360, 240),
    )
    moves = []
    for pulse in range(0, horizon_s, 1200):
        for index in range(100):
            moves.append(BackgroundMove(
                len(moves),
                pulse,
                BRANCHES[(index + pulse // 1200) % len(BRANCHES)],
                bool(index % 2),
                (index + 3 * (pulse // 1200)) % 12,
            ))
    return replace(workload, background=tuple(moves))


def _jobs(engine: Any) -> list[Any]:
    return list(engine.jobs.values()) if isinstance(engine.jobs, dict) else list(engine.jobs)


def _evaluation(engine: Any, session: UnifiedSession, horizon_s: int):
    snapshot = GlobalObjectiveEvaluator.capture_session(
        session, horizon_s=horizon_s, offer_cutoff_s=horizon_s,
    )
    return GlobalObjectiveEvaluator.evaluate(snapshot)


def _run_case(
    *, regime: str, seed: int, horizon_s: int, measure_start_s: float,
    arm: str = "H7_m0_bnb", stress: bool = False, low_soc: bool = False,
    waves: int | None = None, wave_period_s: int = 1600,
    traffic_planner_mode: str = "T0_contiguous",
    engine_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = load_scenario(SCENARIO_ID)
    workload = (_stress_workload(seed, horizon_s, charge_cadence=low_soc) if stress else make_workload(
        seed,
        waves=waves or max(1, horizon_s // wave_period_s),
        wagons_per_wave=1,
        wave_period_s=wave_period_s,
        release_jitter_s=min(120, wave_period_s // 4),
    ))
    extra: dict[str, Any] = {}
    if arm != "H7_m0_bnb":
        extra = {
            "station_priority_mode": "dual_critical_path",
            "supply_dispatch_mode": "sequential_decoupled",
            "unified_coord_mode": "off",
            "enable_fast_cvcr_tx": False,
        }
    if engine_overrides:
        extra.update(engine_overrides)
    if "r3_config" not in extra:
        extra["r3_config"] = _r3_config(spec, low_soc=low_soc)
    started = perf_counter()
    session = UnifiedSession.from_preset(
        f"h3-{regime}-{arm}-{seed}",
        SCENARIO_ID,
        preset="M2-Ext-Unified" if arm == "H7_m0_bnb" else "M2-Ext",
        workload=workload,
        config=RunConfig(
            seed=seed, fleet_size=100, horizon_s=horizon_s, record_trace=True,
        ),
        tick_s=300.0 if low_soc else float(min(horizon_s, 3600)),
        wall_clock=lambda: 0.0,
        frame_retention=1,
        fleet_model="non_nested_5class",
        fixed_layout_contract=True,
        physical_feedback=True,
        reservation_backend="native",
        causal_rework=True,
        enable_dynamic_recovery=True,
        enable_pdg_liveness=True,
        enable_r3_runtime=True,
        deterministic_v400_budget=True,
        traffic_planner_mode=traffic_planner_mode,
        **extra,
    )
    engine = session._engine
    observer = ConcurrencyObserver.attach(engine)
    parking = dict(engine._parking_audit)
    session.run()
    evaluation = _evaluation(engine, session, horizon_s)
    window = (float(measure_start_s), float(horizon_s))
    moving = extract_carrier_moving_intervals(
        engine, window_start_s=window[0], window_end_s=window[1],
    )
    tours = extract_committed_active_tours(
        engine, window_start_s=window[0], window_end_s=window[1],
    )
    moving_stats = compute_continuous_concurrency_stats(
        moving, window_start_s=window[0], window_end_s=window[1],
    )
    tour_stats = compute_continuous_concurrency_stats(
        tours, window_start_s=window[0], window_end_s=window[1],
    )
    acceptance = audit_window(
        engine.wagons.values(), _jobs(engine), window[0], window[1], horizon_s,
        {agent.id for agent in engine.agents},
    )
    charging = audit_charging_energy_conservation(session)
    failed_checks = [check.name for check in evaluation.feasibility.checks if check.status != "PASS"]
    checks_pass = len(evaluation.feasibility.checks) == 13 and not failed_checks
    deadlocks = len(engine.monitor.closed)
    zero_faults = not any((
        engine.collisions, engine.exclusive_violations, deadlocks,
        parking.get("overflow_berths", 0), parking.get("overflow_vehicles", 0),
        charging["soc_floor_breaches"], charging["charger_booking_failures"],
    ))
    status = "PASS" if checks_pass and zero_faults and charging["energy_balance_consistent"] else "FAIL"
    return {
        "regime": regime,
        "arm": arm,
        "seed": seed,
        "scenario_id": SCENARIO_ID,
        "fleet_size": len(engine.agents),
        "fleet_model": engine.fleet_model,
        "fixed_layout_contract": bool(engine._fixed_layout_contract),
        "horizon_s": horizon_s,
        "measurement_window_s": list(window),
        "wall_s": perf_counter() - started,
        "status": status,
        "constraint_status": evaluation.constraint_status,
        "global_checks": {
            "passed": 13 - len(failed_checks),
            "total": len(evaluation.feasibility.checks),
            "all_pass": checks_pass,
            "failed": failed_checks,
        },
        "collisions": int(engine.collisions),
        "exclusive_violations": int(engine.exclusive_violations),
        "deadlocks": int(deadlocks),
        "overflow_berths": int(parking.get("overflow_berths", 0)),
        "overflow_vehicles": int(parking.get("overflow_vehicles", 0)),
        "parking_audit": parking,
        "moving_on_corridors": moving_stats.as_dict(),
        "committed_active_tours": tour_stats.as_dict(),
        "peak_moving_on_corridors": moving_stats.peak_active,
        "mean_moving_on_corridors": moving_stats.mean_active,
        "p95_moving_on_corridors": moving_stats.p95_active,
        "peak_committed_active_tours": tour_stats.peak_active,
        "mean_committed_active_tours": tour_stats.mean_active,
        "f_20_moving": moving_stats.f_20,
        "f_40_moving": moving_stats.f_40,
        "f_20_tours": tour_stats.f_20,
        "f_40_tours": tour_stats.f_40,
        "distinct_corridor_movers": moving_stats.distinct_agents_active,
        "acceptance_window": acceptance,
        "completed_wagons_total": sum(w.completed_s is not None for w in engine.wagons.values()),
        "completed_wagons_in_window": sum(
            w.completed_s is not None and window[0] <= w.completed_s < window[1]
            for w in engine.wagons.values()
        ),
        "background_delivered": sum(
            job.phase == "background" and job.delivered_s is not None for job in _jobs(engine)
        ),
        "charging": charging,
        "objective": {
            "weighted_tardiness_s": evaluation.objective.weighted_tardiness_s,
            "order_exposure_seconds": evaluation.objective.order_exposure_seconds,
        },
        "telemetry_source": "committed occupancy_trace enter/exit events; no time sampling",
        "observer_attached": observer.engine is engine,
    }


def _run_case_task(task: dict[str, Any]) -> dict[str, Any]:
    return _run_case(**task)


def run_high_concurrency_stress(*, seed: int = 52001, horizon_s: int = 1800) -> dict[str, Any]:
    """Public fast stress entry point used by certification tests."""
    return _run_case(
        regime="H3-B", arm="B_seq_strong", seed=seed, horizon_s=horizon_s,
        measure_start_s=0.0, stress=True, traffic_planner_mode="T4_batched",
    )


def run_suite(*, smoke: bool, workers: int = 1) -> dict[str, Any]:
    """Run all three explicitly separated regimes and return a JSON-safe report."""
    tasks: list[dict[str, Any]] = []
    if smoke:
        # Compact 4h scaled H3-A smoke (preserving 54 wagons/day rate) + fast H3-B/H3-C stress.
        for arm in ("H7_m0_bnb", "B_seq_strong"):
            tasks.append(dict(
                regime="H3-A", arm=arm, seed=SMOKE_SEED, horizon_s=14400,
                measure_start_s=7200.0, waves=9, wave_period_s=1600,
            ))
        tasks.append(dict(
            regime="H3-B", arm="B_seq_strong", seed=52001, horizon_s=1800,
            measure_start_s=0.0, stress=True, traffic_planner_mode="T4_batched",
        ))
        tasks.append(dict(
            regime="H3-C", arm="B_seq_strong", seed=53001, horizon_s=3600,
            measure_start_s=0.0, stress=True, low_soc=True,
            traffic_planner_mode="T4_batched",
        ))
    else:
        for seed in FULL_SEEDS:
            for arm in ("H7_m0_bnb", "B_seq_strong"):
                tasks.append(dict(
                    regime="H3-A", arm=arm, seed=seed, horizon_s=172800,
                    measure_start_s=86400.0, waves=108, wave_period_s=1600,
                ))
        for seed in (52001, 52002, 52003):
            tasks.append(dict(
                regime="H3-B", arm="B_seq_strong", seed=seed, horizon_s=7200,
                measure_start_s=0.0, stress=True, traffic_planner_mode="T4_batched",
            ))
        for seed in (53001, 53002, 53003):
            tasks.append(dict(
                regime="H3-C", arm="B_seq_strong", seed=seed, horizon_s=7200,
                measure_start_s=0.0, stress=True, low_soc=True,
                traffic_planner_mode="T4_batched",
            ))

    max_workers = max(1, min(int(workers), len(tasks)))
    if max_workers > 1:
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            runs = list(pool.map(_run_case_task, tasks))
    else:
        runs = [_run_case_task(task) for task in tasks]

    regime_rows = []
    for regime in ("H3-A", "H3-B", "H3-C"):
        selected = [row for row in runs if row["regime"] == regime]
        regime_rows.append({
            "regime": regime,
            "runs": len(selected),
            "arms": sorted({row["arm"] for row in selected}),
            "seeds": sorted({row["seed"] for row in selected}),
            "status": "PASS" if all(row["status"] == "PASS" for row in selected) else "FAIL",
            "max_peak_moving_on_corridors": max(row["moving_on_corridors"]["peak_active"] for row in selected),
            "max_mean_moving_on_corridors": max(row["moving_on_corridors"]["mean_active"] for row in selected),
            "max_p95_moving_on_corridors": max(row["moving_on_corridors"]["p95_active"] for row in selected),
            "max_peak_committed_active_tours": max(row["committed_active_tours"]["peak_active"] for row in selected),
            "max_mean_committed_active_tours": max(row["committed_active_tours"]["mean_active"] for row in selected),
            "min_distinct_corridor_movers": min(
                row["moving_on_corridors"]["distinct_agents_active"] for row in selected
            ),
            "charger_trip_count": sum(row["charging"]["charger_trip_count"] for row in selected),
        })
    charging_trips = [row["charging"]["charger_trip_count"] for row in runs if row["regime"] == "H3-C"]
    minimum_charging_trips = 2 if smoke else 10
    activity_ok = all(
        row["moving_on_corridors"]["distinct_agents_active"] >= 40
        and row["moving_on_corridors"]["peak_active"] >= 10
        and row["committed_active_tours"]["peak_active"] >= 40
        for row in runs if row["regime"] in {"H3-B", "H3-C"}
    )
    targets_pass = activity_ok and all(count >= minimum_charging_trips for count in charging_trips)
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "smoke" if smoke else "full",
        "scenario_id": SCENARIO_ID,
        "scenario_asset": "scenes/rail_freight_workshop_v2_100agv.json",
        "fleet_size": 100,
        "fleet_model": "non_nested_5class",
        "fixed_layout_contract": True,
        "physical_berths": {"parking": 104, "dedicated_charging": 16, "total": 120},
        "sampling_approximation": False,
        "regimes": regime_rows,
        "targets": {
            "stress_distinct_corridor_movers_min": 40,
            "stress_peak_moving_on_corridors_min": 10,
            "stress_peak_committed_active_tours_min": 40,
            "charging_trips_per_run_min": minimum_charging_trips,
            "status": "PASS" if targets_pass else "FAIL",
        },
        "status": "PASS" if targets_pass and all(row["status"] == "PASS" for row in runs) else "FAIL",
        "runs": runs,
    }


def _require_clean_git() -> None:
    completed = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, check=False,
        capture_output=True, text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"git status failed: {completed.stderr.strip()}")
    if completed.stdout.strip():
        raise RuntimeError("--require-clean-git requires a clean worktree")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true", help="one-seed scaled verification suite")
    mode.add_argument("--full", action="store_true", help="full multi-seed 48 h H3-A suite")
    parser.add_argument("--out-json", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--require-clean-git", action="store_true")
    args = parser.parse_args(argv)
    if args.require_clean_git:
        _require_clean_git()
    report = run_suite(smoke=args.smoke, workers=args.workers)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    print(json.dumps({
        "schema_version": report["schema_version"],
        "mode": report["mode"],
        "status": report["status"],
        "targets": report["targets"],
        "regimes": report["regimes"],
        "out_json": str(args.out_json) if args.out_json is not None else None,
    }, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
