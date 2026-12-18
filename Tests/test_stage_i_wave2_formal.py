"""Wave 2 formal-mandate closure tests for the serialized nine-part runtime."""

from __future__ import annotations

import json
from math import isclose

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def test_wave2_config_validation_and_defaults() -> None:
    defaults = Physical9PartConfig()
    require(defaults.fleet_model == "legacy_nested", "fleet_model default changed")
    require(defaults.physical_asrs_replenishment is False, "physical ASRS must default off")
    require(defaults.enable_finished_putaway is False, "finished putaway must default off")
    require(defaults.observe_bottleneck_predictor is False, "predictor observation must default off")
    with pytest.raises(ValueError, match="Unknown fleet_model"):
        Physical9PartConfig(fleet_model="unknown")
    with pytest.raises(ValueError, match="non_nested_5class fleet requires"):
        Physical9PartConfig(fleet_model="non_nested_5class", fleet_size=1)
    with pytest.raises(ValueError, match="must be bool"):
        Physical9PartConfig(physical_asrs_replenishment=1)
    with pytest.raises(ValueError, match="must be bool"):
        Physical9PartConfig(enable_finished_putaway=1)
    with pytest.raises(ValueError, match="must be bool"):
        Physical9PartConfig(observe_bottleneck_predictor=1)


def test_wave2_physical_closure_non_nested_5class() -> None:
    spec = load_scenario("Workshop-F-100v2")
    workload = Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
        WagonSpec(1, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))
    config = Physical9PartConfig(
        fleet_size=10,
        horizon_s=20000.0,
        fleet_model="non_nested_5class",
        physical_asrs_replenishment=True,
        enable_finished_putaway=True,
        observe_bottleneck_predictor=True,
        bay_capacities={"disassembly": 1},
    )
    driver = _Physical9PartDriver(spec, workload, config)
    driver.wms = MesWmsStore(
        driver.scenario,
        initial_inventory={"bearing": 0, "seal": 0, "brake_shoe": 0},
    )
    report = driver.run()

    require(report.fleet_model == "non_nested_5class", "fleet_model was not preserved")
    require(
        report.wagons_inducted == 2 and report.wagons_eligible == 2
        and report.wagons_completed == 2 and report.wagons_incomplete == 0,
        "closed-loop nine-part lifecycle did not finish",
    )
    require(
        report.collisions == 0 and report.exclusive_violations == 0
        and report.deadlocks == 0,
        "physical closure introduced collision, exclusive violation, or deadlock",
    )
    require(
        report.expected_legs_count == 36 and report.verified_agv_legs_count == 36
        and report.agv_required_coverage_pct == 100.0,
        "BOM leg verification is incomplete",
    )
    require(
        report.ownership_violations == () and report.genealogy_violations == ()
        and report.unmatched_parts == (),
        "BOM ownership/genealogy conservation was violated",
    )
    require(
        report.wms_expected_consumables == report.wms_deducted_consumables
        == {"bearing": 8, "seal": 8, "brake_shoe": 8} and report.wms_stockout_holds > 0,
        "strict WMS conservation or stockout hold accounting broke",
    )

    require(report.asrs_replenishment_mode == "physical_asrs", "ASRS mode label is wrong")
    require(
        report.asrs_replenishment_dispatches >= 3
        and report.asrs_replenishment_deliveries == report.asrs_replenishment_dispatches
        and report.asrs_dispatch_failures == 0,
        "physical ASRS replenishment did not dispatch and deliver cleanly",
    )
    require(
        report.asrs_physical_trips == report.asrs_replenishment_deliveries + 2,
        "physical trip count must sum replenishment deliveries and finished putaways",
    )

    require(report.putaway_all_completed is True, "finished putaway did not close")
    require(len(report.putaway_receipts) == 2, "missing per-wagon putaway receipts")
    for receipt in report.putaway_receipts:
        require(
            receipt["completed"] is True and receipt["putaway_job_id"] is not None
            and receipt["putaway_start_s"] == receipt["assembly_completed_s"]
            and receipt["putaway_receipt_s"] >= receipt["assembly_completed_s"],
            f"malformed putaway receipt: {receipt}",
        )
    putaway_txs = [
        row for row in driver.wms.list_transactions() if row["tx_type"] == "PUTAWAY"
    ]
    require(
        len(putaway_txs) == 2
        and all(row["sku"] == "wagon_overhauled" for row in putaway_txs),
        "finished putaway was not reconciled into strict WMS transactions",
    )

    by_id = {int(row["wagon_id"]): row for row in report.wagon_records}
    for row in by_id.values():
        require(
            row["external_arrival_s"] == row["release_s"] == 0.0,
            "external arrival timestamp drifted from release_s",
        )
        require(
            row["completed_s"] == row["assembly_completed_s"]
            and row["turnaround_s"] == row["service_turnaround_s"],
            "service vs process clock alias mismatch",
        )
        require(
            isclose(
                row["service_turnaround_s"],
                row["process_turnaround_s"] + row["admission_wait_s"],
                abs_tol=1e-9,
            ),
            "service clock must equal process clock plus admission wait",
        )
        require(
            row["within_3h"] == row["within_3h_service"]
            and row["within_3h_process"] == (row["process_turnaround_s"] <= 10800.0),
            "3h classification flags do not match their clock definitions",
        )
    require(
        by_id[1]["admission_wait_s"] >= 600.0
        and by_id[1]["disassembly_start_s"] == 600.0
        and by_id[1]["process_turnaround_s"] < by_id[1]["service_turnaround_s"],
        "disassembly admission wait was not separated from process turnaround",
    )
    require(
        report.process_wagons_within_3h
        == sum(bool(row["within_3h_process"]) for row in by_id.values())
        and isclose(report.process_within_3h_rate, report.process_wagons_within_3h / 2),
        "aggregate process-clock KPI disagrees with per-wagon records",
    )
    require(
        report.max_admission_wait_s is not None and report.max_admission_wait_s >= 600.0,
        "admission wait summary missing",
    )

    summary = report.bottleneck_predictor_summary
    require(summary is not None and summary["observation_count"] > 0, "predictor was not observed")
    forecast = summary["final_forecast"]
    require(
        forecast["observed_at_s"] >= report.observed_end_s
        and forecast["confidence"] > 0.5
        and forecast["overall_risk"] in {"low", "elevated", "high", "critical"}
        and isinstance(forecast["reason_codes"], list),
        f"invalid causal bottleneck forecast: {forecast}",
    )
    subline = report.subline_reconciliation
    require(
        subline["verified_asrs_physical_deliveries"]
        == subline["required_asrs_physical_transfers"] == 5
        and subline["asrs_physical_coverage_ratio"] == 1.0,
        "subline tracker did not verify all physical ASRS transfers",
    )

    serialized = json.dumps(report.to_dict(), allow_nan=False)
    require(
        "process_wagons_within_3h" in serialized
        and "putaway_all_completed" in serialized
        and "asrs_replenishment_mode" in serialized
        and "bottleneck_predictor_summary" in serialized,
        "Wave 2 report fields are missing from canonical JSON",
    )


def test_wave2_defaults_keep_timer_mode_and_predictor_off() -> None:
    spec = load_scenario("Workshop-F-100v2")
    workload = Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))
    driver = _Physical9PartDriver(
        spec,
        workload,
        Physical9PartConfig(fleet_size=10, horizon_s=100.0),
    )
    report = driver.run()
    require(report.fleet_model == "legacy_nested", "default fleet_model changed")
    require(report.asrs_replenishment_mode == "timer_60s", "default ASRS mode changed")
    require(report.asrs_physical_trips == 0, "default timer mode must not count physical ASRS trips")
    require(report.putaway_receipts == (), "default putaway must stay off")
    require(report.putaway_all_completed is False, "default putaway completion flag changed")
    require(report.bottleneck_predictor_summary is None, "default predictor observation must stay off")
