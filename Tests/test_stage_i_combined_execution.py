"""Stage-I opt-in composition of existing physical and production policies."""
from __future__ import annotations

import copy
import inspect
import json
from dataclasses import asdict, replace

import pytest

import tools.check_stage_i_combined as combined
from amr_sched.algorithms.uok_rh import UokRhConfig
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.production_frontier import (
    ProductionOrderError,
    policy_orders,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def pilot():
    return combined.run_pilot()


def test_positional_config_preserves_old_api_and_legacy_guards() -> None:
    old_values = (
        "single_part", "nested_blocks", "F1_default", "strong_decoupled",
        24, True, False, None, None, None, 4, None, 15000, 20261217,
        "zero", 0.0, "legacy",
    )
    positional = Physical9PartConfig(*old_values)
    keywords = Physical9PartConfig(
        batching_contract=old_values[0], process_topology_mode=old_values[1],
        timing_profile=old_values[2], physical_policy=old_values[3],
        shift_hours=old_values[4], enable_wms_strict=old_values[5],
        enable_r3_charging=old_values[6], r3_config=old_values[7],
        uok_rh_config=old_values[8], bay_capacities=old_values[9],
        fleet_size=old_values[10], fleet_mix_override=old_values[11],
        horizon_s=old_values[12], seed=old_values[13],
        decision_latency_mode=old_values[14], decision_latency_s=old_values[15],
        production_order_mode=old_values[16],
    )
    require(positional == keywords, "Appending the composition flag changed positional config semantics")
    require(positional.enable_combined_execution is False, "Composition must default off")
    params = tuple(inspect.signature(Physical9PartConfig).parameters)
    require(
        "enable_combined_execution" in params and params[-1] == "enable_joint_repair",
        "Wave 4 layout/concurrency/repair flags are not appended after enable_combined_execution",
    )
    require(params[17] == "enable_combined_execution", "enable_combined_execution moved")
    defaults = Physical9PartConfig()
    require(
        defaults.fleet_model == "legacy_nested"
        and defaults.physical_asrs_replenishment is False
        and defaults.enable_finished_putaway is False
        and defaults.observe_bottleneck_predictor is False
        and defaults.facility_assignment_mode == "index_modulo"
        and defaults.record_concurrency is False
        and defaults.enable_joint_repair is False,
        "Wave 2/4 closure flags must default off or legacy",
    )
    require(Physical9PartConfig().production_order_mode == "legacy", "Legacy queue default changed")
    with pytest.raises(ValueError, match="cannot be combined"):
        Physical9PartConfig(
            physical_policy="strong_decoupled", production_order_mode="coalesced_fifo",
        )


def test_opt_in_rejects_incomplete_or_unsupported_combinations() -> None:
    for values in (
        {"physical_policy": "strong_decoupled"},
        {"production_order_mode": "shortest_eligible"},
    ):
        with pytest.raises(ValueError, match="Combined execution requires"):
            Physical9PartConfig(enable_combined_execution=True, **values)
    base = {
        "physical_policy": "strong_decoupled",
        "production_order_mode": "shortest_eligible",
        "enable_combined_execution": True,
    }
    for changes, message in (
        ({"decision_latency_mode": "fixed_s", "decision_latency_s": 1}, "zero decision latency"),
        ({"process_topology_mode": "flat_4branch"}, "single_part nested_blocks"),
        ({"batching_contract": "legal_carrier_batched"}, "single_part nested_blocks"),
        ({"enable_combined_execution": 1}, "must be bool"),
        ({"production_order_mode": "unknown"}, "Unknown production_order_mode"),
        ({"enable_joint_repair": 1}, "must be bool"),
    ):
        with pytest.raises(ValueError, match=message):
            Physical9PartConfig(**(base | changes))


def test_combined_uok_still_rejects_unexecutable_bay_guidance() -> None:
    config = replace(
        combined.combined_config("uok_rh", "coalesced_fifo"),
        uok_rh_config=UokRhConfig(deterministic_budget=True, enable_bay_guidance=True),
    )
    with pytest.raises(ValueError, match="cannot execute bay guidance"):
        _Physical9PartDriver(
            load_scenario(combined.FROZEN_EXOGENOUS_INPUT["scenario_id"]),
            combined.contention_workload(), config,
        )


def test_candidate_frontier_is_read_only_and_active_lease_is_validated() -> None:
    config = combined.combined_config("strong_decoupled", "shortest_eligible")
    driver = _Physical9PartDriver(
        load_scenario(combined.FROZEN_EXOGENOUS_INPUT["scenario_id"]),
        combined.contention_workload(), config,
    )
    driver.engine._advance_to(0)
    before = asdict(driver.wms.snapshot())
    frontier = driver.inspect_production_frontier()
    first = policy_orders(frontier, "shortest_eligible")
    second = policy_orders(frontier, "shortest_eligible")
    require(first == second, "Queue-rule candidate generation is not deterministic")
    require(asdict(driver.wms.snapshot()) == before, "Candidate inspection mutated WMS")
    with pytest.raises(ProductionOrderError, match="Unknown production order mode"):
        policy_orders(frontier, "unsupported")
    driver._review_and_pump()
    view = driver.physical_projection()
    active = next(row for row in view.operations if row.active)
    require(
        active.op_key == "W00001:disassembly:1"
        and active.locked_bay == active.current_bay == "bay:disassembly:shared#s0"
        and active.locked_bay in active.compatible_bays,
        "Combined active operation lost its stable physical slot",
    )
    corrupted = replace(
        view,
        operations=tuple(
            replace(row, locked_bay=None, current_bay=None) if row.op_key == active.op_key else row
            for row in view.operations
        ),
    )
    with pytest.raises(ValueError, match="active bay lease"):
        corrupted.to_dict()


def test_real_six_row_pilot_closes_receipts_energy_and_operations(pilot) -> None:
    require(pilot["status"] == "valid" and pilot["evidence_valid"] is True, "Combined pilot failed")
    require(
        pilot["planned_row_count"] == pilot["executed_row_count"]
        == pilot["valid_row_count"] == 6 and pilot["invalid_row_count"] == 0,
        "The three-policy by two-queue factorial is incomplete",
    )
    require(pilot["worker_count"] == 1 and len(pilot["cases"]) == 6, "Single-worker scope drifted")
    require(not pilot["physical_actuation_enabled"] and not pilot["field_acceptance"]
            and not pilot["joint_optimality_claim"] and pilot["policy_ranking"] is None,
            "The development control acquired an operational or optimality claim")
    require(len({row["exogenous_sha256"] for row in pilot["rows"]}) == 1,
            "The six runs did not reuse the frozen exogenous fixture")
    for row in pilot["rows"]:
        case = pilot["cases"][row["row_id"]]
        combined.validate_case(case)
        physical = case["physical_report"]
        require(row["wagons_completed"] == 2 and row["verified_agv_legs_count"] == 36,
                f"{row['row_id']} did not close the real multiwagon lifecycle")
        require(row["production_operations"] == 30 and row["physical_receipts_valid"]
                and row["raw_energy_accepted"], f"{row['row_id']} lacks closed evidence")
        require(case["projection_observation_count"] >= 50
                and case["receipt_ordered_review_count"] > 0,
                f"{row['row_id']} lacks throughout-run projection/receipt checks")
        require(physical["production_order_trace"]["decisions"][0]["choice"]
                ["transport_assignments_changed"] is False,
                "Production ordering acquired transport assignment authority")
        json.dumps(case, sort_keys=True, allow_nan=False)


def test_pairwise_control_separates_assignment_from_endogenous_ordering(pilot) -> None:
    comparisons = pilot["pairwise_comparisons"]
    require(len(comparisons) == 15 and all(row["evidence_valid"] for row in comparisons.values()),
            "A pairwise control failed closed")
    statuses = [row["status"] for row in comparisons.values()]
    require(statuses.count("valid_same_assignment") == 2
            and statuses.count("valid_assignment_divergence") == 4
            and statuses.count("valid_endogenous_order_divergence") == 3
            and statuses.count("valid_noncomparable") == 6,
            "The observed factorial comparison taxonomy changed")
    for row in comparisons.values():
        left = pilot["cases"][row["left_row_id"]]
        right = pilot["cases"][row["right_row_id"]]
        same_policy = left["policy"] == right["policy"]
        same_mode = left["production_order_mode"] == right["production_order_mode"]
        if same_mode:
            require(row["production_domain_equal"] and row["transport_domain_equal"],
                    "A same-queue policy comparison lost its legitimate pre-policy domain")
            require(row["true_assignment_divergence"]
                    == (row["status"] == "valid_assignment_divergence"),
                    "A same-queue assignment contrast was mislabeled")
            if row["true_assignment_divergence"]:
                require(row["first_assignment_divergence"] is not None,
                        "True assignment divergence lacks actual pair differences")
        elif same_policy:
            require(row["status"] == "valid_endogenous_order_divergence"
                    and row["production_domain_equal"] and not row["transport_domain_equal"]
                    and row["production_order_changed"]
                    and row["ordering_caused_endogenous_divergence"]
                    and not row["true_assignment_divergence"]
                    and row["first_assignment_divergence"] is None,
                    "Queue-induced endogenous divergence was confused with a true assignment effect")
        else:
            require(row["status"] == "valid_noncomparable"
                    and not row["true_assignment_divergence"],
                    "Changing both factors acquired a single-factor interpretation")


def test_comparison_and_raw_energy_tampering_fail_closed(pilot) -> None:
    left = pilot["cases"]["h7_m0_bnb/coalesced_fifo"]
    right = copy.deepcopy(pilot["cases"]["uok_rh/coalesced_fifo"])
    right["first_transport_domain"]["prepolicy_pairs"].pop()
    with pytest.raises(combined.EvidenceError, match="legitimate domain"):
        combined.compare_cases(left, right)
    corrupted = copy.deepcopy(right)
    raw = corrupted["physical_report"]["battery_summary"]["h4_energy_audit"]
    agent = next(iter(raw["per_agent"].values()))
    agent["minimum_raw_energy_kwh"] = agent["reserve_energy_kwh"] - 1.0
    with pytest.raises(combined.EvidenceError, match="crossed reserve"):
        combined.validate_case(corrupted)


def test_real_replay_is_deterministic() -> None:
    first = combined.execute_case("strong_decoupled", "coalesced_fifo")
    second = combined.execute_case("strong_decoupled", "coalesced_fifo")
    require(first == second, "Combined decisions, observations, energy, or receipts are not deterministic")
    comparison = combined.compare_cases(first, second)
    require(comparison["status"] == "valid_same_assignment"
            and not comparison["true_assignment_divergence"],
            "Exact replay acquired an assignment divergence")


def test_invalid_rows_are_preserved_and_block_certification() -> None:
    calls = []

    def fail(policy, mode):
        calls.append((policy, mode))
        raise RuntimeError("test-only row failure")

    report = combined.run_pilot(executor=fail)
    require(len(calls) == 6 and report["executed_row_count"] == 6
            and report["valid_row_count"] == 0 and report["invalid_row_count"] == 6
            and report["status"] == "invalid" and not report["evidence_valid"],
            "Invalid rows were dropped or falsely certified")
    require(all(row["status"] == "invalid" and "test-only row failure" in row["failure_reason"]
                for row in report["rows"]), "Invalid row reasons were not retained")
    require(len(report["pairwise_comparisons"]) == 15
            and all(not row["evidence_valid"] for row in report["pairwise_comparisons"].values()),
            "Missing rows did not block pairwise evidence")
    json.dumps(report, sort_keys=True, allow_nan=False)


def test_cli_requires_development_pilot_and_returns_finite_verdict(pilot, monkeypatch, capsys) -> None:
    require(combined.main([]) == 2, "CLI did not require explicit development/pilot flags")
    missing = json.loads(capsys.readouterr().out)
    require(not missing["evidence_valid"], "Missing CLI flags acquired valid evidence")
    monkeypatch.setattr(combined, "run_pilot", lambda: pilot)
    require(combined.main(["--development-only", "--pilot"]) == 0,
            "Valid six-row CLI control returned nonzero")
    payload = json.loads(capsys.readouterr().out)
    require(payload["evidence_valid"] and payload["executed_row_count"] == 6
            and len(payload["rows"]) == 6 and "cases" not in payload,
            "CLI summary is incomplete or unnecessarily embeds full cases")
    json.dumps(payload, allow_nan=False)
