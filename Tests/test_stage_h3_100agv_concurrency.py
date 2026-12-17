"""H3 exact concurrency integral and Workshop-F-100v2 certification tests."""
from __future__ import annotations

import json
from pathlib import Path

from amr_sched.rf_mars.concurrency_telemetry import compute_continuous_concurrency_stats
from tools.benchmark_stage_h3_100agv_concurrency import (
    SCHEMA_VERSION,
    run_high_concurrency_stress,
)
from tools.benchmark_stage_h3_100agv_concurrency import (
    main as benchmark_main,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_continuous_sweep_line_integral_matches_exact_hand_calculation() -> None:
    # Agent 1 contributes only [0,8), despite overlapping input and clipping.
    # Agent 2 contributes [4,6): dwell N=0/1/2 is 2/6/2 seconds respectively.
    report = compute_continuous_concurrency_stats(
        {1: [(-2.0, 4.0), (2.0, 8.0), (8.0, 8.0)], 2: [(4.0, 6.0)]},
        window_start_s=0.0,
        window_end_s=10.0,
        thresholds=(1, 2, 20, 40),
    )
    require(report.total_agent_active_s == 10.0, "incorrect per-agent active integral")
    require(report.mean_active == 1.0, "incorrect continuous mean")
    require(report.peak_active == 2, "incorrect sweep peak")
    require(report.p50_active == 1, "incorrect time-weighted p50")
    require(report.p95_active == 2, "incorrect time-weighted p95")
    require(report.p99_active == 2, "incorrect time-weighted p99")
    require(report.fraction_at_least[1] == 0.8, "incorrect f_1")
    require(report.fraction_at_least[2] == 0.2, "incorrect f_2")
    require(report.f_20 == 0.0 and report.f_40 == 0.0, "unexpected high threshold dwell")
    require(report.distinct_agents_active == 2, "incorrect distinct carrier count")
    require(abs(report.total_agent_active_s - report.mean_active * 10.0) < 1e-6,
            "mean/integral identity failed")


def test_workshop_100v2_high_concurrency_stress_zero_faults_and_real_activity() -> None:
    result = run_high_concurrency_stress(seed=52001, horizon_s=1800)
    require(result["fleet_size"] == 100, "stress fleet is not 100 AGVs")
    require(result["moving_on_corridors"]["distinct_agents_active"] >= 40,
            "fewer than 40 carriers really entered corridors")
    require(result["moving_on_corridors"]["peak_active"] >= 10,
            "fewer than 10 simultaneous corridor movers")
    require(result["committed_active_tours"]["peak_active"] >= 40,
            "fewer than 40 simultaneous committed active tours")
    for key in ("overflow_berths", "collisions", "deadlocks", "exclusive_violations"):
        require(result[key] == 0, f"nonzero {key}: {result[key]}")
    require(result["global_checks"] == {"passed": 13, "total": 13, "all_pass": True, "failed": []},
            f"13/13 failure: {result['global_checks']}")


def test_benchmark_stage_h3_smoke_cli_runs_and_emits_valid_json(tmp_path: Path) -> None:
    destination = tmp_path / "h3.json"
    returncode = benchmark_main(["--smoke", "--workers", "4", "--out-json", str(destination)])
    require(returncode == 0, f"smoke CLI returned {returncode}")
    payload = json.loads(destination.read_text(encoding="utf-8"))
    require(payload["schema_version"] == SCHEMA_VERSION, "invalid schema version")
    require(payload["status"] == "PASS", f"smoke status failed: {payload['status']}")
    require({row["regime"] for row in payload["regimes"]} == {"H3-A", "H3-B", "H3-C"},
            "not all three regimes completed")
    require(len(payload["runs"]) == 4, "smoke must contain two H3-A arms and H3-B/C")
    for row in payload["runs"]:
        for key in ("collisions", "deadlocks", "overflow_berths", "exclusive_violations"):
            require(row[key] == 0, f"{row['regime']} nonzero {key}")
        require(row["charging"]["soc_floor_breaches"] == 0, "SoC floor breach")
        require(row["charging"]["energy_balance_consistent"], "energy conservation failed")
        require(row["global_checks"]["all_pass"], f"13/13 failed for {row['regime']}")
        moving = row["moving_on_corridors"]
        require(abs(moving["total_agent_active_s"]
                    - moving["mean_active"] * moving["duration_s"]) < 1e-6,
                "continuous integral identity failed")
    charging = next(row for row in payload["runs"] if row["regime"] == "H3-C")
    require(charging["charging"]["charger_trip_count"] >= 1, "no real charger trip")
    require(charging["charging"]["charger_count"] == 16, "not all 16 chargers configured")
