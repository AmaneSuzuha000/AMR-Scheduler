"""Stage-I all-nine C3 eligibility and second-layout audit regressions."""
from __future__ import annotations

import copy
import json

import pytest

import tools.check_stage_i_kitting as c3


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def physical():
    return c3.run_physical_controls()


@pytest.fixture(scope="module")
def second_layout():
    return c3.run_second_layout_controls()


def test_positive_uses_actual_nine_parent_terminal_state(physical) -> None:
    terminal = physical["terminal_parent_contrast"]
    require(terminal["status"] == "triggered", "Original positive did not remain triggered")
    arm = terminal["arms"]["short"]
    pre = arm["preaction"]
    require(pre["epoch_id"] == 32 and pre["now_s"] == 28103.0,
            "Original positive frontier changed")
    facts = pre["terminal_facts"]["wagons"]
    require(len(facts["0"]["outstanding_assembly_leg_keys"]) == 1
            and len(facts["1"]["outstanding_assembly_leg_keys"]) == 4,
            "Positive no longer has one of nine on W0 and multiple on W1")
    w1_all = set(facts["1"]["all_assembly_predecessor_leg_keys"])
    w1_delivered = {
        row["leg_key"] for row in pre["terminal_facts"]["prior_delivered_receipts"]
        if row["wagon_id"] == 1 and row["leg_key"] in w1_all
    }
    require(len(w1_delivered) == 5
            and w1_all - w1_delivered == set(facts["1"]["outstanding_assembly_leg_keys"]),
            "Five delivered W1 parents were confused with its four outstanding parents")
    require(arm["target"]["short"]["leg_key"] == "W00001/B1:return"
            and arm["target"]["long"]["leg_key"] == "W00000/B2:return"
            and arm["target"]["short"]["assembly_outstanding_count"] == 4
            and arm["target"]["long"]["assembly_outstanding_count"] == 1
            and not arm["target"]["short"]["assembly_terminal_last"]
            and arm["target"]["long"]["assembly_terminal_last"],
            "All-nine eligibility did not preserve the forced targets")
    for wagon in facts.values():
        require(len(wagon["terminal_parent_leg_keys"]) == 5
                and len(wagon["all_assembly_predecessor_leg_keys"]) == 9
                and wagon["operation_remaining_leg_keys"]
                == wagon["outstanding_assembly_leg_keys"],
                "Direct diagnostics or assembly remaining-leg cross-check drifted")


def test_group_negative_and_simple_rule_provenance_remain_honest(physical) -> None:
    negative = physical["group_level_negative_control"]["arms"]["short"]
    require(negative["preaction"]["now_s"] == 9579.0
            and negative["target"]["long"]["assembly_outstanding_count"] == 9
            and not negative["target"]["long"]["assembly_terminal_last"],
            "Preserved group negative became an all-nine positive")
    arm = physical["terminal_parent_contrast"]["arms"]["short"]
    observed = arm["preaction"]["simple_rule_observations"]
    require(tuple(observed["rules"]) == (
        "edd", "slack", "nearest", "last_missing", "legal_next_vehicle_continuation",
    ), "A requested simple rule is absent")
    matches = {name: row["matches_forced_arm"] for name, row in observed["rules"].items()}
    require(matches == {
        "edd": None, "slack": "long", "nearest": None,
        "last_missing": "long", "legal_next_vehicle_continuation": None,
    }, "Simple-rule choices versus forced arms changed")
    continuation = observed["rules"]["legal_next_vehicle_continuation"]
    require(continuation["continuation_pair"][1] in observed["known_job_ids"]
            and not continuation["dispatched_by_rule"]
            and continuation["natural_h7_or_uok_choice"] is None
            and not observed["rule_rollout_executed"] and observed["policy_ranking"] is None,
            "Continuation used unknown work or acquired natural-policy/ranking meaning")
    require("not a natural H7/UOK" in arm["arm_choice_provenance"],
            "Forced-arm provenance is not explicit")


def _nested_receipt(case):
    frozen = {row["leg_key"]: row for row in case["preaction"]["terminal_facts"]["frozen_bom"]}
    return next(row for row in case["preaction"]["terminal_facts"]["prior_delivered_receipts"]
                if frozen[row["leg_key"]]["phase"] == "nested_return")


@pytest.mark.parametrize("kind", (
    "future_nested", "partial_nested", "partial_readiness", "allnine_target",
    "carrier_mismatch", "rule_tamper",
))
def test_tampered_nested_eligibility_carrier_and_rule_evidence_is_rejected(physical, kind) -> None:
    case = copy.deepcopy(physical["terminal_parent_contrast"]["arms"]["short"])
    pre = case["preaction"]
    if kind == "future_nested":
        _nested_receipt(case)["time_s"] = pre["now_s"] + 1.0
    elif kind == "partial_nested":
        receipt = _nested_receipt(case)
        pre["terminal_facts"]["prior_delivered_receipts"].remove(receipt)
        pre["terminal_facts"]["projected_deliveries"] = [
            row for row in pre["terminal_facts"]["projected_deliveries"]
            if row["job_id"] != receipt["job_id"]
        ]
    elif kind == "partial_readiness":
        wagons = pre["terminal_facts"]["wagons"]
        wagon = next(row for row in wagons.values()
                     if len(row["outstanding_assembly_leg_keys"])
                     > len(row["outstanding_terminal_leg_keys"]))
        before = list(wagon["outstanding_assembly_leg_keys"])
        direct = list(wagon["outstanding_terminal_leg_keys"])
        nested = set(before) - set(direct)
        require(nested and len(before) > len(direct), "Readiness tamper has no nested evidence to remove")
        wagon["outstanding_assembly_leg_keys"] = list(direct)
        wagon["operation_remaining_leg_keys"] = list(direct)
        require(wagon["outstanding_assembly_leg_keys"] != before
                and wagon["operation_remaining_leg_keys"] != before
                and not nested.intersection(wagon["outstanding_assembly_leg_keys"]),
                "Readiness tamper did not change both fields and remove nested evidence")
    elif kind == "allnine_target":
        case["target"]["long"]["assembly_outstanding_count"] = 2
        case["target"]["long"]["assembly_terminal_last"] = False
    elif kind == "carrier_mismatch":
        case["target"]["short"]["agent_id"] = 1
    else:
        pre["simple_rule_observations"]["rules"]["edd"]["selected_pair"] = [0, -1]
    with pytest.raises(c3.EvidenceError):
        c3.validate_physical_arm(case)


def test_second_layout_is_untuned_closed_untriggered_and_audit_only(second_layout) -> None:
    terminal = second_layout["terminal_parent_contrast"]
    require(terminal["status"] == "valid_untriggered" and not terminal["triggered"],
            "Second layout unexpectedly required a forced arm")
    c3.validate_untriggered_arm(terminal)
    require(second_layout["map"] == "Workshop-F"
            and second_layout["fixture_identity"]["same_two_wagon_workload"]
            and not second_layout["fixture_identity"]["retuned"]
            and second_layout["fixture_identity"]["sweeps"] == 0
            and not second_layout["fixture_identity"]["fake_releases"]
            and not second_layout["fixture_identity"]["capacity_overrides_added"],
            "Second layout changed the fixture or acquired tuning")
    scope = second_layout["r3_audit"]
    require(scope["mode"] == "audit_only" and not scope["charging_enabled"]
            and not scope["runtime_charger_resources"] and scope["charge_record_count"] == 0
            and scope["charger_trip_count"] == 0 and not scope["synthetic_chargers_used"]
            and scope["layout_comparability"] == "noncomparable_no_authored_charging",
            "Second layout silently acquired chargers or charger equivalence")
    require(second_layout["simple_rule_observations"]["status"] == "unavailable_valid_untriggered"
            and second_layout["simple_rule_observations"]["rules"] is None,
            "Rules were evaluated without a new trigger/prestate")
    json.dumps(second_layout, sort_keys=True, allow_nan=False)


def test_second_layout_rejects_synthetic_charger_or_closure_tampering(second_layout) -> None:
    case = copy.deepcopy(second_layout["terminal_parent_contrast"])
    case["r3_audit"]["runtime_charger_resources"] = ["synthetic"]
    with pytest.raises(c3.EvidenceError):
        c3.validate_untriggered_arm(case)
    case = copy.deepcopy(second_layout["terminal_parent_contrast"])
    case["physical_closure"]["receipt_count"] = 71
    with pytest.raises(c3.EvidenceError):
        c3.validate_untriggered_arm(case)


def test_second_layout_cli_guard_and_finite_json(monkeypatch, capsys) -> None:
    require(c3.main(["--controls", "second-layout"]) == 2,
            "Second-layout CLI omitted its development guard")
    require(not json.loads(capsys.readouterr().out)["evidence_valid"],
            "Unguarded second-layout CLI returned valid evidence")
    marker = {"schema_version": c3.SCHEMA_VERSION, "evidence_valid": True,
              "controls": "second-layout"}
    monkeypatch.setattr(c3, "run_controls", lambda controls: marker)
    require(c3.main(["--controls", "second-layout", "--development-only"]) == 0,
            "Guarded second-layout CLI failed")
    require(json.loads(capsys.readouterr().out) == marker,
            "Second-layout CLI changed its JSON report")
