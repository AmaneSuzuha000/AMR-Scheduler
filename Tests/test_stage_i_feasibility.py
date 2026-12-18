"""Stage I1 oracle, identity and censoring-safe business acceptance checks."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.industrial_feasibility import (
    STAGE_KEYS,
    business_acceptance_view,
    release_feasibility_oracle,
    verify_released_demand,
)
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.physical_bom import BatchingContract, ExpectedDemandLedger
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.shift_takt import ShiftCalendar


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def _times(wheelset=1140, valve=600):
    return {
        "disassembly": 600,
        "bogie_disassemble": 300,
        "bogie_core": 600,
        "bogie_reassemble": 300,
        "wheelset": wheelset,
        "coupler": 600,
        "brake_valve": valve,
        "assembly": 600,
    }


def _oracle(times, hours, releases=50, **kwargs):
    release_values = [index * 1728 for index in range(releases)] if isinstance(releases, int) else releases
    return release_feasibility_oracle(
        times, release_values, calendar=ShiftCalendar.preset(hours), **kwargs
    )


@pytest.mark.parametrize(
    ("wheelset", "valve", "critical_path", "eligible", "bays"),
    (
        (1140, 600, 2940, (36, 44, 50), (13, 11, 10)),
        (1140, 2400, 3600, (36, 44, 50), (15, 12, 11)),
        # At 20 h the valve term is ceil(50*3300/72000) == 3, hence 13 total.
        (1140, 3300, 4500, (34, 43, 50), (15, 13, 11)),
        (2280, 600, 4080, (34, 43, 50), (17, 14, 13)),
    ),
)
def test_approved_50_release_oracle_matrix(wheelset, valve, critical_path, eligible, bays):
    for index, hours in enumerate((16, 20, 24)):
        result = _oracle(_times(wheelset, valve), hours)
        require(result["critical_path_s"] == critical_path, "nested critical path drift")
        require(result["individually_eligible_count"] == eligible[index], "eligible count drift")
        require(result["work_conserving_upper_count"] == eligible[index], "unlimited upper bound drift")
        require(result["total_dedicated_bays"] == bays[index], "dedicated bay lower bound drift")
        require(
            len(result["deadline_violating_release_ids"]) == 50 - eligible[index],
            "violating release identities do not reconcile",
        )
        json.dumps(result, allow_nan=False, sort_keys=True)


def test_keyed_shared_pool_and_work_conserving_capacity_bound() -> None:
    reversed_times = {stage: _times()[stage] for stage in reversed(STAGE_KEYS)}
    dedicated = _oracle(reversed_times, 16)
    pool_by_stage = {stage: stage for stage in reversed(STAGE_KEYS)}
    pool_by_stage["bogie_core"] = "shared-bogie"
    pool_by_stage["wheelset"] = "shared-bogie"
    shared = _oracle(reversed_times, 16, pool_by_stage=pool_by_stage)
    # 50 * (2*600 + 4*1140) / 57600 = 5 exactly.
    require(shared["minimum_bays_by_pool"]["shared-bogie"] == 5, "shared work was not combined")
    require(shared["total_dedicated_bays"] == 12, "shared pool did not reduce bay lower bound")
    require(shared["critical_path_s"] == dedicated["critical_path_s"] == 2940, "dict order changed routing")

    # Two identical, individually feasible releases need 12000 valve seconds on
    # one pool but have only 10800 open seconds before their common deadline.
    times = dict.fromkeys(STAGE_KEYS, 0)
    times["brake_valve"] = 6000
    bounded = _oracle(
        times, 24, releases=[0, 0],
        pool_capacities={stage: 1 for stage in STAGE_KEYS},
    )
    require(bounded["individually_eligible_count"] == 2, "fixture releases are not independently eligible")
    require(bounded["work_conserving_upper_count"] == 1, "energetic cut serialized two releases incorrectly")
    require(bounded["deadline_violating_release_ids"] == [], "resource cut fabricated deadline violations")


def test_cross_midnight_and_inclusive_deadline_match_actual_calendar() -> None:
    calendar = ShiftCalendar.preset(16)
    # Closed-shift release 78540 resumes at 86400.  Baseline CP 2940 ends at
    # 89340, exactly release + 10800.  One second earlier must miss.
    exact = release_feasibility_oracle(
        _times(), {"exact": 78540, "early": 78539}, calendar=calendar
    )
    rows = {row["release_id"]: row for row in exact["releases"]}
    require(rows["exact"]["individually_feasible"], "inclusive cross-midnight deadline was rejected")
    require(rows["exact"]["independent_finish_s"] == 89340, "cross-midnight finish drift")
    require(not rows["early"]["individually_feasible"], "deadline miss was accepted")
    require(
        rows["exact"]["independent_finish_s"] == calendar.add_work(78540, 2940),
        "independent clock differs from actual ShiftCalendar.add_work",
    )
    require(
        rows["early"]["independent_finish_s"] == calendar.add_work(78539, 2940),
        "independent boundary clock differs from actual calendar",
    )
    require(exact["deadline_violating_release_ids"] == ["early"], "wrong violating ID")

    closing = _oracle(_times(wheelset=9000), 16, releases=[46800])
    require(closing["releases"][0]["independent_finish_s"] == 57600, "closing-edge finish moved")
    require(closing["individually_eligible_count"] == 1, "closing-edge deadline was not inclusive")


def test_oracle_adversarial_inputs_and_exact_bay_boundary() -> None:
    for bad in (
        {key: value for key, value in _times().items() if key != "wheelset"},
        {**_times(), "unknown": 1},
        {**_times(), "wheelset": float("nan")},
        {**_times(), "wheelset": True},
        {**_times(), "wheelset": -1},
    ):
        with pytest.raises(ValueError):
            _oracle(bad, 24)
    with pytest.raises(ValueError):
        _oracle(_times(), 24, pool_by_stage={"wheelset": "pool"})
    with pytest.raises(ValueError):
        _oracle(_times(), 24, pool_capacities={"wheelset": 1})
    with pytest.raises(ValueError):
        _oracle(_times(), 24, releases=[float("inf")])
    with pytest.raises(ValueError):
        _oracle(_times(), 24, target_wagons=True)

    exact = _oracle(_times(wheelset=10800), 24, releases=2)
    require(exact["minimum_bays_by_pool"]["wheelset"] == 1, "exact bay ratio was rounded up")
    above = _oracle(_times(wheelset=10800.01), 24, releases=2)
    require(above["minimum_bays_by_pool"]["wheelset"] == 2, "work above bay capacity was rounded down")
    empty = _oracle(_times(), 24, releases=[])
    require(empty["work_conserving_upper_count"] == 0, "empty release cohort has nonzero bound")


def _released_fixture(contract: BatchingContract):
    ledger = ExpectedDemandLedger()
    legs = ledger.induct_wagon(0, 0.0, contract)
    jobs = []
    bindings = {}
    for index, leg in enumerate(legs):
        ledger.record_job_released(leg.leg_key, str(index), float(index + 1))
        jobs.append(SimpleNamespace(id=index, released_s=float(index + 1)))
        bindings[index] = leg
    return ledger, jobs, bindings


@pytest.mark.parametrize(
    ("contract", "expected"),
    (
        (BatchingContract.single_part(), 18),
        (BatchingContract.legal_carrier_batched(), 12),
    ),
)
def test_actual_released_demand_uses_nine_unique_units_and_ledger_identity(contract, expected):
    ledger, jobs, bindings = _released_fixture(contract)
    result = verify_released_demand(ledger, jobs, bindings)
    require(result["valid"] and result["counts_match"], "valid actual demand was rejected")
    require(result["unique_units_per_wagon"] == {"0": 9}, "BOM is not nine unique units")
    require(result["expected_legs_per_wagon"] == {"0": expected}, "wrong contract demand")
    require(result["matched_released_legs_count"] == expected, "actual jobs were not counted independently")
    require(ledger.reconcile()["released_legs_count"] == expected, "audit mutated observed demand")
    json.dumps(result, allow_nan=False)

    missing = verify_released_demand(ledger, jobs[:-1], bindings)
    require(not missing["valid"], "missing actual job passed demand audit")
    require(missing["matched_released_legs_count"] == expected - 1, "missing job was duplicated")
    duplicated = verify_released_demand(ledger, [*jobs, jobs[0]], bindings)
    require(not duplicated["valid"], "duplicate actual job passed demand audit")
    require(duplicated["duplicate_job_ids"] == ["0"], "duplicate identity was not reported")
    swapped_bindings = dict(bindings)
    swapped_bindings[0], swapped_bindings[1] = bindings[1], bindings[0]
    swapped = verify_released_demand(ledger, jobs, swapped_bindings)
    require(not swapped["valid"], "same-total swapped identities passed demand audit")
    require(swapped["identity_mismatches"] == ["0", "1"], "swapped job/leg pairs were not localized")


def test_business_views_separate_strict_historical_daily_wip_and_censoring() -> None:
    records = [
        {"wagon_id": "carry-done", "release_s": -100, "completed_s": 200},
        {"wagon_id": "carry-boundary", "release_s": -50, "completed_s": 1000},
        {"wagon_id": "on-time", "release_s": 0, "completed_s": 10800},
        {"wagon_id": "late", "release_s": 100, "completed_s": 11000},
        # Never admitted and held outside processing, but still cohort/WIP.
        {"wagon_id": "held", "release_s": 200, "completed_s": None,
         "disassembly_start_s": None},
        {"wagon_id": "at-end-release", "release_s": 1000, "completed_s": None},
    ]
    result = business_acceptance_view(
        records, window_start_s=0, window_end_s=1000, observed_through_s=12000,
        daily_target_wagons=1,
    )
    strict = result["strict_external_arrival_3h"]
    proxy = result["release_clock_proxy_3h"]
    require(proxy["counts"]["on_time"] == 1 and proxy["counts"]["late"] == 1, "3h proxy classes drift")
    require(proxy["counts"]["overdue_open"] == 1, "held overdue wagon escaped admission-independent audit")
    require(not strict["met"] and not strict["evaluable"], "missing external clock passed strict evaluation")
    require(result["historical_90pct_screen"]["rate"] == 1 / 3, "historical screening reused strict rate")
    require(not result["historical_90pct_screen"]["met"], "historical 90% screen passed")
    require(result["daily_completion"]["completed_wagons"] == 1, "daily completions were replaced by cohort")
    require(result["daily_completion"]["met"], "daily target did not use its own denominator")
    require(result["wip"] == {
        "window_start": 2, "window_end": 4, "backlog_drift": 2,
        "ending_incomplete_or_unknown": 4, "ending_unknown": 0,
        "ending_not_admitted": 4, "holds_outside_admission_included": True,
        "boundary_rule": "release_s < boundary and (completed_s is None or completed_s >= boundary)",
    }, "half-open WIP/backlog accounting drift")
    require(strict["clock_basis"] == "release_s_proxy_external_arrival_clock_missing", "proxy was hidden")
    require(not result["field_acceptance"], "model result became field acceptance")

    censored = business_acceptance_view(
        [{"wagon_id": "open", "release_s": 0, "completed_s": None}],
        window_start_s=0, window_end_s=1, observed_through_s=10800,
        daily_target_wagons=0,
    )
    require(censored["release_clock_proxy_3h"]["counts"]["right_censored"] == 1,
            "open wagon at inclusive deadline was not censored in the proxy")
    require(not censored["strict_external_arrival_3h"]["evaluable"],
            "missing external clock became strictly evaluable when censored")
    require(not censored["strict_external_arrival_3h"]["met"], "censored strict case passed")
    require(censored["historical_90pct_screen"]["rate"] is None, "censored historical rate was fabricated")
    require(not censored["historical_90pct_screen"]["met"], "censored historical case passed")
    unknown = business_acceptance_view(
        [{"wagon_id": "unknown", "release_s": 0}],
        window_start_s=0, window_end_s=1, observed_through_s=20000,
        daily_target_wagons=0,
    )
    require(unknown["release_clock_proxy_3h"]["counts"]["unknown"] == 1,
            "missing outcome became open in the proxy")
    require(not unknown["strict_external_arrival_3h"]["evaluable"],
            "missing external clock and outcome became strictly evaluable")
    require(not unknown["model_targets_met"], "unknown outcome passed model targets")
    json.dumps(result, allow_nan=False)


def test_real_tiny_h4_demand_and_business_adapters() -> None:
    config = Physical9PartConfig(
        batching_contract="legal_carrier_batched", process_topology_mode="flat_4branch",
        timing_profile="F1_default", fleet_size=4, horizon_s=15000,
    )
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload, config)
    report = driver.run()
    require(report.wagons_completed == 1, "tiny H4 wagon did not close")
    demand = verify_released_demand(driver.ledger, driver.engine.jobs, driver.job_legs)
    require(demand["valid"], "real H4 released jobs failed independent demand audit")
    require(demand["expected_legs_count"] == 12, "real H4 assumed-pairs demand is not 12")
    business = business_acceptance_view(
        report.wagon_records, window_start_s=0, window_end_s=15000,
        observed_through_s=15000, daily_target_wagons=1,
    )
    require(business["release_clock_proxy_3h"]["met"], "closed tiny H4 run missed its 3h proxy")
    require(
        business["strict_external_arrival_3h"]["evaluable"]
        and business["strict_external_arrival_3h"]["met"]
        and business["strict_external_arrival_3h"]["clock_basis"] == "external_arrival_s"
        and business["strict_external_arrival_3h"]["proxy_release_wagon_ids"] == [],
        "Wave 2 dual-clock arrival timestamps did not populate strict model-target evaluation",
    )
    require(
        not business["field_acceptance"]
        and not business["strict_external_arrival_3h"]["clock_basis"].endswith("field"),
        "simulation model targets became field acceptance",
    )
    require(business["historical_90pct_screen"]["met"], "closed tiny H4 run failed historical screen")
    require(business["daily_completion"]["met"], "closed tiny H4 run failed daily completion")
    require(business["wip"]["window_end"] == 0, "closed tiny H4 run left WIP")
    require(not business["field_acceptance"], "tiny simulation was labelled field acceptance")
