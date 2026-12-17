"""Smoke and statistical verification for the Stage H1/H2 unified benchmark."""

from __future__ import annotations

import json
import math
from pathlib import Path
from time import perf_counter

from tools.benchmark_stage_h1h2_dynamic_ttq import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    _bootstrap_ci95,
    _exact_sign_test_p,
    _holm_adjust,
    main,
    paired_stats,
)


def require(condition: bool, message: str) -> None:
    """An assertion that remains active under ``python -O``."""

    if not condition:
        raise AssertionError(message)


def test_paired_stats_and_holm_correction() -> None:
    deltas = (-4.0, -2.0, 0.0, 3.0)
    stats = paired_stats(deltas)
    require(stats["n_pairs"] == 4, "Pair count mismatch")
    require(stats["wins"] == 2 and stats["ties"] == 1 and stats["losses"] == 1, "W/T/L mismatch")
    require(stats["mean_diff"] == -0.75, "Paired mean mismatch")
    require(stats["median_diff"] == -1.0, "Paired median mismatch")
    require(stats["p_sign"] == 1.0, "Exact 2W/1L two-sided sign p-value must be one")
    require(_exact_sign_test_p(3, 0) == 0.25, "Exact 3W/0L sign p-value mismatch")
    require(_exact_sign_test_p(0, 0) == 1.0, "All-tie sign test must be one")

    first_ci = _bootstrap_ci95(deltas, seed=BOOTSTRAP_SEED, n_boot=BOOTSTRAP_RESAMPLES)
    second_ci = _bootstrap_ci95(deltas, seed=BOOTSTRAP_SEED, n_boot=BOOTSTRAP_RESAMPLES)
    require(first_ci == second_ci, "Seeded bootstrap CI is not deterministic")
    require(
        first_ci[0] == stats["bootstrap_ci95_low"] and first_ci[1] == stats["bootstrap_ci95_high"],
        "paired_stats did not use the preregistered bootstrap",
    )
    require(
        all(math.isfinite(value) for value in first_ci) and first_ci[0] <= first_ci[1],
        "Bootstrap CI is not finite and ordered",
    )

    p_values = {"c": 0.5, "a": 0.01, "b": 0.02, "d": 0.0}
    adjusted = _holm_adjust(p_values)
    require(set(adjusted) == set(p_values), "Holm correction changed the family")
    require(
        all(0.0 <= p_value <= 1.0 for p_value in adjusted.values()),
        "Holm p-value outside [0, 1]",
    )
    require(
        all(adjusted[key] + 1e-15 >= p_values[key] for key in p_values),
        "Holm adjustment reduced a raw p-value",
    )
    ordered_raw = sorted(p_values, key=p_values.get)
    ordered_adjusted = [adjusted[key] for key in ordered_raw]
    require(
        all(left <= right + 1e-15 for left, right in zip(ordered_adjusted, ordered_adjusted[1:])),
        "Holm adjusted p-values are not monotone in raw p-value order",
    )
    require(
        math.isclose(adjusted["a"], 0.03) and math.isclose(adjusted["b"], 0.04),
        "Holm step-down multipliers are incorrect",
    )


def test_benchmark_h1h2_smoke_all_suites(tmp_path: Path) -> None:
    output = tmp_path / "h1h2_smoke.json"
    started = perf_counter()
    result = main(["--suite", "all", "--smoke", "--workers", "1", "--out-json", str(output)])
    elapsed = perf_counter() - started
    require(result == 0, "Benchmark main returned nonzero")
    # Report wall time for contention diagnosis without a brittle timing gate.
    payload = json.loads(output.read_text(encoding="utf-8"))
    require(
        {"ablation", "holdout", "exec_adg"}.issubset(payload),
        "One or more benchmark suites are missing",
    )
    require(payload["schema_version"] == "stage-h1h2-dynamic-ttq/2", "Schema drift")
    require(payload["ablation"]["track"] == "J-MULTI", "Ablation track conflation")
    require(payload["holdout"]["track"] == "J-MULTI", "Holdout track conflation")
    require(payload["exec_adg"]["track"] == "EXEC-ADG", "EXEC track conflation")

    jmulti_rows = payload["ablation"]["rows"] + payload["holdout"]["rows"]
    required_holdout_arms = {
        "H7_m0_bnb_native",
        "H7_fixed_B_reference",
        "UOK_RH",
        "He2022_MA",
        "Ren2022_GPSO",
        "B_ms_alns",
        "B_ms_cpsat",
    }
    holdout_arms = {row["arm"] for row in payload["holdout"]["rows"]}
    require(required_holdout_arms.issubset(holdout_arms), "Required holdout arm missing")
    latency_fields = (
        "wall_s",
        "solve_ms_p50",
        "solve_ms_p95",
        "solve_ms_max",
        "decision_latency_mean_s",
        "decision_latency_max_s",
    )
    for row in jmulti_rows:
        require(row["track"] == "J-MULTI", "Non-J-MULTI row in J-MULTI suite")
        require(row["collisions"] == 0, f"J-MULTI collision: {row['arm']}")
        require(row["deadlocks"] == 0, f"J-MULTI deadlock: {row['arm']}")
        require(
            all(math.isfinite(row[field]) and row[field] >= 0.0 for field in latency_fields),
            f"Invalid J-MULTI latency: {row['arm']}",
        )
        require(
            {
                "formal_cycle_mean_s",
                "system_flow_mean_s",
                "external_queue_mean_s",
                "weighted_tardiness_s",
                "completed_cohort",
                "formal_3h_rate",
                "hard_constraint_pass",
                "uok_rh_commits",
                "uok_rh_gate_rejects",
                "stale_actions_rejected",
                "workload_sha256",
                "workload_tape_sha256",
                "right_censored_cohort",
                "decision_span_ms",
                "injection_metrics",
                "solver_basis",
                "solver_exception",
            }.issubset(row),
            "Honest-reporting J-MULTI field missing",
        )

    exec_rows = payload["exec_adg"]["rows"]
    require(
        {"fixed_adg", "greedy_switch", "rhc_sadg", "shc_sadg"}.issubset(
            {row["arm"] for row in exec_rows}
        ),
        "Required EXEC-ADG policy missing",
    )
    for row in exec_rows:
        require(row["track"] == "EXEC-ADG", "J-MULTI row leaked into EXEC-ADG")
        require(row["collisions"] == 0, f"EXEC collision: {row['arm']}")
        require(row["deadlocks"] == 0, f"EXEC deadlock: {row['arm']}")
        require(row["staged_head_violations"] == 0, f"Staged-head violation: {row['arm']}")
        require(row["acyclic_every_epoch"] is True, f"Cyclic EXEC epoch: {row['arm']}")

    provenance_text = json.dumps(payload["provenance"], sort_keys=True)
    for doi in (
        "10.20965/jaciii.2022.p0974",
        "10.1080/00207543.2021.1968526",
        "10.1109/TRO.2023.3344051",
    ):
        require(doi in provenance_text, f"Verified DOI missing: {doi}")

    for suite in ("ablation", "holdout", "exec_adg"):
        section = payload[suite]
        require(section["pairwise"], f"Missing paired comparisons in {suite}")
        require(section["regime_map"], f"Missing automatic regime map in {suite}")
        require(
            all(
                ("p_holm" in comparison)
                == (suite == "ablation" or comparison.get("comparison_role") == "PRIMARY")
                for comparison in section["pairwise"].values()
            ),
            f"Missing Holm correction in {suite}",
        )
    print(f"H1/H2 all-suite smoke: {elapsed:.3f} s; {payload['run_counts']}")
