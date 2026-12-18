"""Fast Wave 4 benchmark-tool validation tests (no long full runs)."""

from __future__ import annotations

import json

import pytest

import tools.benchmark_stage_i_100agv as hundred_agv
import tools.benchmark_stage_i_d2_subset as d2_subset
import tools.benchmark_stage_i_joint_repair as joint_repair


def require(condition: bool, message: str) -> None:
    """Keep checks active under optimized Python."""
    if not condition:
        raise AssertionError(message)


def test_100agv_workload_pacing_and_validator_rejects_tamper(tmp_path) -> None:
    smoke = hundred_agv.build_workload(2, 30000.0, daily_paced=False)
    require([w.release_s for w in smoke.wagons] == [0.0, 0.0], "smoke workload was paced")
    full = hundred_agv.build_workload(50, 86400.0, daily_paced=True)
    releases = [w.release_s for w in full.wagons]
    require(
        len(releases) == 50 and releases[0] == 0.0 and abs(releases[-1] - 75600.0) < 1e-6
        and all(b > a for a, b in zip(releases, releases[1:])),
        "full workload does not pace 50 releases across horizon minus 3h",
    )
    row, events, _ = hundred_agv.execute_case(
        policy="strong_decoupled", smoke=True, r3=False, predictor=False,
    )
    hundred_agv.validate_case(row)
    require(events["event_log_sha256"] == row["event_log_sha256"], "event hash mismatch")
    corrupt = dict(row)
    corrupt["collisions"] = 1
    with pytest.raises(hundred_agv.EvidenceError):
        hundred_agv.validate_case(corrupt)
    missing = dict(row)
    missing.pop("concurrency_summary")
    with pytest.raises(hundred_agv.EvidenceError, match="missing required fields"):
        hundred_agv.validate_case(missing)
    with pytest.raises(hundred_agv.EvidenceError, match="outside the repository"):
        hundred_agv._external_output(hundred_agv.ROOT / "out.json")
    require(
        hundred_agv._external_output(tmp_path / "out.json").is_absolute(),
        "external output path was not resolved",
    )


def test_joint_repair_micro_cli_and_tamper(tmp_path, capsys) -> None:
    out_path = tmp_path / "joint_micro.json"
    require(
        joint_repair.main(["--suite", "micro", "--out-json", str(out_path)]) == 2,
        "missing --development-only was not rejected",
    )
    capsys.readouterr()
    require(
        joint_repair.main([
            "--suite", "micro", "--development-only", "--verify-replay",
            "--out-json", str(out_path),
        ]) == 0,
        "micro CLI failed",
    )
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    joint_repair.validate_report(payload)
    require(
        payload["evidence_valid"] is True and payload["case_count"] == 6
        and payload["replay_checks"][0]["matched"] is True,
        "micro report incomplete",
    )
    corrupt = json.loads(json.dumps(payload))
    corrupt["cases"][0]["passed"] = False
    with pytest.raises(joint_repair.EvidenceError):
        joint_repair.validate_report(corrupt)
    corrupt_digest = json.loads(json.dumps(payload))
    corrupt_digest["cases"][0]["passed"] = False
    corrupt_digest["evidence_valid"] = False
    with pytest.raises(joint_repair.EvidenceError):
        joint_repair.validate_report(corrupt_digest)
    with pytest.raises(joint_repair.EvidenceError, match="outside the repository"):
        joint_repair._external_output(joint_repair.ROOT / "micro.json")


def test_d2_subset_tool_guards_and_cell_validation(tmp_path) -> None:
    with pytest.raises(d2_subset.EvidenceError, match="outside the repository"):
        d2_subset._external_output(d2_subset.ROOT / "d2.json")
    require(
        d2_subset._external_output(tmp_path / "d2.json").is_absolute(),
        "D2 external path was not resolved",
    )
    cell = {
        "row_id": "tight/DEV-nominal-1/strong_decoupled/repeat-0",
        "policy": "strong_decoupled",
        "evidence_valid": True,
        "field_acceptance": False,
        "physical": {
            "wagons_completed": 4,
            "wagons_eligible": 4,
            "expected_legs_count": 72,
            "verified_agv_legs_count": 72,
            "agv_required_coverage_pct": 100.0,
            "collisions": 0,
            "exclusive_violations": 0,
            "deadlocks": 0,
            "wms_expected_consumables": {"bearing": 8},
            "wms_deducted_consumables": {"bearing": 8},
        },
        "receipts": {"physical_valid": True, "independent_bom_valid": True},
    }
    d2_subset._validate_cell(cell)
    bad = json.loads(json.dumps(cell))
    bad["physical"]["deadlocks"] = 1
    with pytest.raises(d2_subset.EvidenceError, match="safety counter"):
        d2_subset._validate_cell(bad)
    bad_arm = json.loads(json.dumps(cell))
    bad_arm["field_acceptance"] = True
    with pytest.raises(d2_subset.EvidenceError, match="field acceptance"):
        d2_subset._validate_cell(bad_arm)


def test_auxiliary_job_meta_without_wagon_is_skipped_in_batch_objective() -> None:
    from amr_sched.algorithms.action_marginal_value import (
        evaluate_dag_batch_objective,
        is_auxiliary_job_meta,
    )
    from amr_sched.algorithms.rolling_exact_repair import (
        is_auxiliary_job_meta as repair_is_auxiliary_job_meta,
    )

    fixtures = (
        {"kind": "asrs_replenish", "is_asrs_replenish": True, "wagon_id": None},
        {"kind": "asrs_fixture_return", "is_asrs_replenish": False, "wagon_id": None},
        {"kind": "asrs_consumable", "is_asrs_replenish": False, "wagon_id": None},
    )
    for meta in fixtures:
        require(is_auxiliary_job_meta(meta), f"aux meta not recognized: {meta}")
        require(repair_is_auxiliary_job_meta(meta), f"repair aux meta not recognized: {meta}")
    objective = evaluate_dag_batch_objective(
        ordered_pairs=(),
        job_meta={
            7: {
                "kind": "asrs_fixture_return",
                "is_asrs_replenish": False,
                "wagon_id": None,
                "stage_key": "asrs_fixture_return",
                "weight": 0.5,
                "held_urgency": 0.0,
                "min_self_cost_s": 20.0,
            },
        },
        wagon_dags={},
        self_costs={},
        pair_intervals={},
        universe_jobs=[7],
        now_s=0.0,
        defer_s=0.0,
    )
    require(objective == 0.0, f"auxiliary job distorted batch objective: {objective}")
