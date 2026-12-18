"""Post-Wave-1 verification that phantom B1 deferral is eliminated on combined rows."""
from __future__ import annotations

import json

import pytest

import tools.check_stage_i_combined as combined


def require(condition: bool, message: str) -> None:
    """Keep checks active under python -O."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def pilot():
    return combined.run_pilot()


def test_wave1_combined_pilot_closes_all_six_rows(pilot) -> None:
    require(pilot["status"] == "valid" and pilot["evidence_valid"] is True,
            "Combined pilot failed after Wave 1 fixes")
    require(
        pilot["planned_row_count"] == pilot["executed_row_count"]
        == pilot["valid_row_count"] == 6 and pilot["invalid_row_count"] == 0,
        "Six combined rows did not close cleanly",
    )
    require(not pilot["physical_actuation_enabled"] and not pilot["field_acceptance"]
            and pilot["policy_ranking"] is None, "Development pilot overclaimed scope")
    for row in pilot["rows"]:
        case = pilot["cases"][row["row_id"]]
        physical = case["physical_report"]
        require(row["wagons_completed"] == 2 and row["verified_agv_legs_count"] == 36,
                f"{row['row_id']}: incomplete 9-part lifecycle")
        require(row["production_operations"] == 30 and row["physical_receipts_valid"]
                and row["raw_energy_accepted"], f"{row['row_id']}: incomplete evidence")
        require(physical["collisions"] == 0 and physical["deadlocks"] == 0,
                f"{row['row_id']}: safety violation")
    json.dumps(pilot, sort_keys=True, allow_nan=False)


def test_uok_rh_dispatches_heavy_bogie_on_first_tick_after_hall_v2_fix(pilot) -> None:
    """Hall v2 removes the +1800s (2^4-1 subset) phantom penalty that previously
    forced UOK-RH to defer Heavy (0, 0) at the first contention tick."""
    for mode in ("coalesced_fifo", "shortest_eligible"):
        case = pilot["cases"][f"uok_rh/{mode}"]
        first = case["physical_report"]["physical_policy_trace"]["first_decision"]
        proposed = {(row["agent_id"], row["job_id"]) for row in first["proposed_pairs"]}
        committed = {tuple(pair) for pair in first["committed_pairs"]}
        require((0, 0) in proposed and (0, 0) in committed,
                f"{mode}: UOK-RH still deferred Heavy (0, 0): proposed={proposed}")
        require(committed == {(0, 0), (1, 2), (3, 3)},
                f"{mode}: unexpected first committed set {committed}")
