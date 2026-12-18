"""External-arrival acceptance must fail closed without weakening proxy KPIs."""

from __future__ import annotations

import json

import pytest

from amr_sched.unified_runtime.industrial_feasibility import business_acceptance_view


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def view(records, *, end: float = 1000, through: float = 20000, target: int = 0):
    return business_acceptance_view(
        records,
        window_start_s=0,
        window_end_s=end,
        observed_through_s=through,
        daily_target_wagons=target,
    )


def test_all_on_time_release_proxy_cannot_pass_strict_or_model_targets() -> None:
    result = view([
        {"wagon_id": "a", "release_s": 0, "completed_s": 10800},
        {"wagon_id": "b", "release_s": 100, "completed_s": 10900},
    ])
    proxy = result["release_clock_proxy_3h"]
    strict = result["strict_external_arrival_3h"]
    require(proxy["met"] and proxy["evaluable"], "valid release-clock proxy was rejected")
    require(proxy["on_time_fraction"] == 1.0, "inclusive proxy deadline drifted")
    require(result["historical_90pct_screen"]["met"], "historical screen lost independence")
    require(not strict["met"] and not strict["evaluable"], "proxy passed strict evaluation")
    require(strict["proxy_release_wagon_ids"] == ["a", "b"], "missing clocks were hidden")
    require(not result["model_targets_met"], "proxy passed combined model targets")
    json.dumps(result, allow_nan=False)


def test_mixed_clock_and_unadmitted_missing_record_fail_closed() -> None:
    result = view([
        {
            "wagon_id": "external", "external_arrival_s": 0,
            "release_s": 4000, "completed_s": 10800,
        },
        {
            "wagon_id": "held-missing", "release_s": 100,
            "completed_s": 10900, "disassembly_start_s": None,
        },
    ])
    strict = result["strict_external_arrival_3h"]
    proxy = result["release_clock_proxy_3h"]
    require(strict["external_arrival_cohort_count"] == 1, "external cohort used admission")
    require(strict["counts"]["on_time"] == 1, "observed external outcome was discarded")
    require(strict["proxy_release_wagon_ids"] == ["held-missing"], "mixed provenance was hidden")
    require(not strict["met"] and not strict["evaluable"], "mixed provenance passed strict")
    require(proxy["met"] and proxy["release_cohort_count"] == 1, "separate proxy drifted")
    require(not result["model_targets_met"], "unadmitted missing clock passed model targets")


@pytest.mark.parametrize("with_external", (False, True))
def test_right_censoring_never_passes_regardless_of_clock_coverage(with_external: bool) -> None:
    record = {"wagon_id": "open", "release_s": 0, "completed_s": None}
    if with_external:
        record["external_arrival_s"] = 0
    result = view([record], end=1, through=10800)
    strict = result["strict_external_arrival_3h"]
    require(strict["counts"]["right_censored"] == int(with_external), "strict censoring drifted")
    require(not strict["met"] and not strict["evaluable"], "right-censored strict case passed")
    require(not result["model_targets_met"], "right-censored model targets passed")
    proxy = result["release_clock_proxy_3h"]
    require(proxy["counts"]["right_censored"] == 1 and not proxy["met"], "proxy censoring drifted")


def test_external_clock_controls_cohort_deadline_and_half_open_wip() -> None:
    result = view([
        {
            "wagon_id": "carry", "external_arrival_s": -100,
            "release_s": 100, "completed_s": 200,
        },
        {
            "wagon_id": "deadline", "external_arrival_s": 0,
            "release_s": 5000, "completed_s": 10800,
            "disassembly_start_s": None,
        },
        {
            "wagon_id": "late", "external_arrival_s": 1,
            "release_s": 5001, "completed_s": 10802,
            "disassembly_start_s": None,
        },
        {
            "wagon_id": "at-end", "external_arrival_s": 1000,
            "release_s": 5000, "completed_s": 10800,
        },
    ])
    strict = result["strict_external_arrival_3h"]
    require(strict["external_arrival_cohort_count"] == 2, "strict cohort used delayed release")
    require(strict["counts"]["on_time"] == 1, "inclusive external deadline was rejected")
    require(strict["counts"]["late"] == 1, "release proxy masked an external-clock miss")
    require(strict["evaluable"] and not strict["met"], "resolved strict cohort drifted")
    require(result["release_clock_proxy_3h"]["release_cohort_count"] == 1,
            "proxy cohort stopped using release_s")
    require(result["daily_completion"]["completed_wagons"] == 1, "carry completion was lost")
    require(result["wip"] == {
        "window_start": 1,
        "window_end": 2,
        "backlog_drift": 1,
        "ending_incomplete_or_unknown": 2,
        "ending_unknown": 0,
        "ending_not_admitted": 2,
        "holds_outside_admission_included": True,
        "boundary_rule": (
            "external_arrival_s < boundary and "
            "(completed_s is None or completed_s >= boundary)"
        ),
    }, "external-arrival WIP conservation or half-open boundary drifted")


def test_complete_external_evidence_can_pass_independently_of_proxy() -> None:
    result = view([
        {
            "wagon_id": "closed", "external_arrival_s": 0,
            "release_s": 4000, "completed_s": 10800,
        },
    ], through=11000)
    require(result["strict_external_arrival_3h"]["met"], "complete on-time external evidence failed")
    require(result["strict_external_arrival_3h"]["evaluable"], "complete evidence was unevaluable")
    require(result["release_clock_proxy_3h"]["release_cohort_count"] == 0,
            "delayed admission leaked into the proxy cohort")
    require(not result["release_clock_proxy_3h"]["met"], "empty proxy cohort fabricated success")
    require(result["daily_completion"]["met"] and result["model_targets_met"],
            "independent daily target blocked valid model targets")
