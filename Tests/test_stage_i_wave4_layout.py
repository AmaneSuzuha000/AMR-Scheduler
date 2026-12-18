"""Wave 4 layout-balance and continuous concurrency closure tests."""

from __future__ import annotations

import json
from math import isfinite

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def _ordered_bays():
    return tuple(
        f"dock_{row}_disassembly_{idx}"
        for row in range(4)
        for idx in range(3)
    )


def test_ordered_bays_interleaves_dock_rows_and_preserves_other_layouts() -> None:
    bays = _ordered_bays()
    ordered = _Physical9PartDriver._ordered_bays(bays, "balanced")
    expected = tuple(
        f"dock_{row}_disassembly_{idx}"
        for idx in range(3)
        for row in range(4)
    )
    require(ordered == expected, f"balanced dock order wrong: {ordered}")
    require(_Physical9PartDriver._ordered_bays(bays, "index_modulo") == bays,
            "index_modulo changed dock ordering")
    other = ("z_bay", "a_bay", "m_bay")
    require(_Physical9PartDriver._ordered_bays(other, "balanced") == other,
            "non-dock layout was reordered")
    asrs = ("dock_asrs_0",)
    require(_Physical9PartDriver._ordered_bays(asrs, "balanced") == asrs,
            "single non-row dock changed")


def test_balanced_assignment_spreads_first_four_wagons_across_docks() -> None:
    scenario = load_scenario("Workshop-F-100v2")
    workload = Workload(tuple(
        WagonSpec(index, 0.0, 600, (1600, 1350, 1050, 750), 720)
        for index in range(4)
    ))
    balanced = _Physical9PartDriver(
        scenario, workload,
        Physical9PartConfig(fleet_size=10, facility_assignment_mode="balanced"),
    )
    legacy = _Physical9PartDriver(
        scenario, workload,
        Physical9PartConfig(fleet_size=10),
    )
    balanced_rows = [
        balanced._facilities_for(workload.wagons[index], index)["disassembly"].split("_")[1]
        for index in range(4)
    ]
    legacy_rows = [
        legacy._facilities_for(workload.wagons[index], index)["disassembly"].split("_")[1]
        for index in range(4)
    ]
    require(balanced_rows == ["0", "1", "2", "3"],
            f"balanced assignment did not spread across docks: {balanced_rows}")
    require(legacy_rows == ["0", "0", "0", "1"],
            f"legacy index_modulo assignment changed: {legacy_rows}")
    again = _Physical9PartDriver(
        scenario, workload,
        Physical9PartConfig(fleet_size=10, facility_assignment_mode="balanced"),
    )
    require(
        [again._facilities_for(workload.wagons[index], index) for index in range(4)]
        == [balanced._facilities_for(workload.wagons[index], index) for index in range(4)],
        "balanced assignment is not deterministic",
    )


def test_wave4_config_validates_new_switches() -> None:
    defaults = Physical9PartConfig()
    require(defaults.facility_assignment_mode == "index_modulo", "default layout mode changed")
    require(defaults.record_concurrency is False, "default concurrency recording changed")
    with pytest.raises(ValueError, match="Unknown facility_assignment_mode"):
        Physical9PartConfig(facility_assignment_mode="unknown")
    with pytest.raises(ValueError, match="must be bool"):
        Physical9PartConfig(record_concurrency=1)


def test_record_concurrency_produces_finite_channel_and_tour_summary() -> None:
    scenario = load_scenario("Workshop-F-100v2")
    workload = Workload((
        WagonSpec(0, 0.0, 600, (1600, 1350, 1050, 750), 720),
        WagonSpec(1, 0.0, 600, (1600, 1350, 1050, 750), 720),
    ))
    config = Physical9PartConfig(
        fleet_size=10,
        horizon_s=4000.0,
        fleet_model="non_nested_5class",
        facility_assignment_mode="balanced",
        record_concurrency=True,
    )
    driver = _Physical9PartDriver(scenario, workload, config)
    report = driver.run()
    summary = report.concurrency_summary
    require(summary is not None, "record_concurrency did not emit a summary")
    require(summary["window_s"] == [0.0, report.observed_end_s],
            "concurrency window drifted from observed end")
    require(summary["thresholds"] == [20, 40, 60, 80, 100],
            "concurrency thresholds changed")
    for channel in ("moving_on_corridors", "committed_active_tours"):
        stats = summary[channel]
        require(stats["peak_active"] >= 1 and stats["distinct_agents_active"] >= 1,
                f"{channel} lacked real activity")
        require(stats["total_agent_active_s"] > 0.0, f"{channel} active integral is zero")
        require(set(stats["active_at_least_s"]) == {"20", "40", "60", "80", "100"},
                f"{channel} threshold durations missing")
        require(all(isfinite(float(value)) for value in stats["active_at_least_s"].values()),
                f"{channel} threshold durations are non-finite")
        require(abs(stats["total_agent_active_s"]
                    - stats["mean_active"] * stats["duration_s"]) < 1e-6,
                f"{channel} integral identity failed")
    payload = report.to_dict()
    require("concurrency_summary" in payload, "concurrency summary missing from report JSON")
    json.dumps(payload, sort_keys=True, allow_nan=False)
    legacy = _Physical9PartDriver(
        scenario, workload,
        Physical9PartConfig(fleet_size=10, horizon_s=1000.0),
    )
    require(legacy._concurrency_observer is None, "concurrency observer attached by default")
    require(legacy.run().concurrency_summary is None, "default concurrency summary is not None")
