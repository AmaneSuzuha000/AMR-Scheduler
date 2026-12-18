"""Stage-I v2 frozen development tapes, guarded CLI, resume, and real pilot."""
from __future__ import annotations

import copy
import json

import pytest

import tools.benchmark_h4_policy_matrix as cli
from amr_sched.unified_runtime.development_tapes import (
    DevelopmentTapeError,
    development_tapes,
    duplicate_normalized_digests,
    local_rng,
    normalized_tape_digest,
    validate_development_tape,
    validate_development_tape_set,
)
from amr_sched.unified_runtime.policy_matrix import (
    D2_PILOT_RESOURCE_LABEL,
    D2_PILOT_TAPE_ID,
    D2_RESOURCES,
    POLICIES,
    EvidenceError,
    build_d2_bound_design,
    build_d2_design,
    compare_cases,
    d2_bound_plan,
    run_d2_bound,
    validate_case,
    validate_d2_resource,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


@pytest.fixture(scope="module")
def real_pilot():
    return run_d2_bound("pilot")


def test_frozen_independent_streams_and_normalized_duplicates() -> None:
    tapes = development_tapes()
    validate_development_tape_set(tapes)
    require(len(tapes) == len({normalized_tape_digest(row) for row in tapes.values()}) == 15,
            "development tapes are not genuinely distinct causal inputs")
    for workload in ("nominal", "peak", "disruption"):
        rows = [row for row in tapes.values() if row["workload"] == workload]
        require(len(rows) == len({row["stream_seed"] for row in rows}) == 5,
                f"{workload} lacks five independent seed streams")
    first = tapes["DEV-nominal-1"]
    metadata = copy.deepcopy(first)
    metadata["tape_id"] = "metadata-only"
    metadata["stream_seed"] += 10000
    metadata["workload"] = "metadata-relabel"
    shifted = copy.deepcopy(first)
    shifted["tape_id"] = "absolute-shift"
    for wagon in shifted["wagons"]:
        for key in ("scheduled_arrival_s", "release_s", "external_arrival_s"):
            wagon[key] += 3600
    require(normalized_tape_digest(first) == normalized_tape_digest(metadata)
            == normalized_tape_digest(shifted), "normalization did not remove metadata/absolute origin")
    duplicates = duplicate_normalized_digests([first, metadata, shifted])
    require(len(duplicates) == 1, "metadata-only/absolute-shift duplicates were not rejected")
    tampered = copy.deepcopy(first)
    tampered["wagons"][0]["service_s"][0] += 1
    with pytest.raises(DevelopmentTapeError):
        validate_development_tape(tampered)
    left = local_rng(73101, 0, "bogie", 0, "causal_process_duration").randint(1, 100)
    right = local_rng(73101, 0, "bogie", 0, "causal_process_duration").randint(1, 100)
    other = local_rng(73101, 0, "wheelset", 0, "causal_process_duration").randint(1, 100)
    require(left == right and left != other, "local RNG is not stable and stage-separated")


def test_disruption_is_arrival_interruption_not_fault() -> None:
    for tape in development_tapes().values():
        events = tape["arrival_interruptions"]
        if tape["workload"] != "disruption":
            require(not events, "non-disruption tape acquired an interruption")
            continue
        require(len(events) == 1, "disruption lacks its authored arrival interruption")
        event = events[0]
        require(event["event_kind"] == "exogenous_arrival_interruption"
                and not event["vehicle_fault"] and not event["resource_fault"]
                and not event["delayed_fault_api_used"], "arrival interruption was mislabeled as a fault")
        delayed = [row for row in tape["wagons"] if row["arrival_delay_s"] > 0]
        require(delayed and all(row["release_s"] == event["end_s"] for row in delayed),
                "interrupted arrivals do not catch up at the exogenous interruption end")
        require(all(row["external_arrival_s"] == row["release_s"] for row in tape["wagons"]),
                "external arrival identity drifted")


def test_v2_plan_resources_and_legacy_v1_contract() -> None:
    report, events = build_d2_bound_design()
    require(report["planned_row_count"] == 90 and report["tape_id_count"] == 15
            and not report["actual_generation_executed"] and events["event_count"] == 0,
            "bound validation escaped design-only mode")
    tasks = d2_bound_plan("full-grid")
    for tape_id in development_tapes():
        uses = [row for row in tasks if row["tape_id"] == tape_id]
        require(len(uses) == 6 and {row["resource_label"] for row in uses} == set(D2_RESOURCES)
                and {row["policy"] for row in uses} == set(POLICIES)
                and all(row["input_tape"] == uses[0]["input_tape"] for row in uses),
                f"{tape_id} is not matched across resources and policies")
    for label, binding in D2_RESOURCES.items():
        validate_d2_resource(label, binding)
    with pytest.raises(EvidenceError, match="Unbound"):
        validate_d2_resource("not-a-resource", {})
    mismatched = copy.deepcopy(D2_RESOURCES["tight"])
    mismatched["fleet_size"] += 1
    with pytest.raises(EvidenceError):
        validate_d2_resource("tight", mismatched)
    legacy, legacy_events = build_d2_design()
    require(legacy["schema_version"] == "stage-i2-d2-design/1"
            and legacy["actual_generation_deferred"] and legacy_events["event_count"] == 0,
            "legacy v1 fixture/guards changed")


def test_small_real_pilot_replays_receipts_r3_and_comparable_domains(real_pilot) -> None:
    report, evidence = real_pilot
    require(report["evidence_valid"] and report["executed_row_count"] == 6
            and report["invalid_row_count"] == 0 and report["worker_count"] == 1,
            "small real pilot did not preserve six valid single-worker rows")
    require(len(report["replay_checks"]) == 3
            and all(row["matched"] and row["decision_hash_match"] and row["outcome_hash_match"]
                    for row in report["replay_checks"]), "an exact pilot repeat was not deterministic")
    require(evidence["event_count"] == len(evidence["cases"]) == 6,
            "raw pilot cases are incomplete")
    for case in evidence["cases"]:
        row = case["row"]
        validate_case(case)
        require(row["tape_id"] == D2_PILOT_TAPE_ID
                and row["resource_label"] == D2_PILOT_RESOURCE_LABEL
                and row["physical"]["verified_agv_legs_count"] == 108
                and row["trace_counts"]["receipts"] == 216
                and row["trace_counts"]["decision_traces_omitted"] == 0
                and row["trace_counts"]["receipt_traces_omitted"] == 0,
                f"{row['row_id']} lacks full bounded real telemetry")
        require(row["receipts"]["physical_valid"] and row["receipts"]["independent_bom_valid"]
                and row["raw_r3"]["accepted"] and row["raw_r3"]["trace_complete"]
                and row["raw_r3"]["raw_reserve_breach_count"] == 0,
                f"{row['row_id']} failed raw receipt/R3 checks")
        require(row["effective_flags"]["observation_horizon_s"] == 97200
                and row["effective_flags"]["arrival_window_s"] == 86400
                and not row["effective_flags"]["fault_injection_enabled"]
                and not row["effective_flags"]["physical_actuation_enabled"],
                "finite guarded horizon/safety flags drifted")
    cases = {(case["row"]["policy"], case["row"]["repeat"]): case for case in evidence["cases"]}
    for left, right in (("strong_decoupled", "h7_m0_bnb"),
                        ("strong_decoupled", "uok_rh"), ("h7_m0_bnb", "uok_rh")):
        comparison = compare_cases(cases[left, 0], cases[right, 0])
        require(comparison["evidence_valid"] and comparison["matched_exogenous"]
                and comparison["comparison_after_endogenous_divergence"] is False
                and comparison["causal_outcome_claim"] is False,
                "first comparable-domain comparison became a causal/endogenous claim")
        keys = ("epoch_id", "now_s", "input_sha256", "prepolicy_edge_sha256", "prepolicy_pairs")
        left_first = cases[left, 0]["event"]["trace"]["decision_epochs"][0]
        right_first = cases[right, 0]["event"]["trace"]["decision_epochs"][0]
        require(all(left_first[key] == right_first[key] for key in keys),
                "first actual pre-policy domains are not matched")
    json.dumps(report, allow_nan=False)


def _fake_invalid_run(mode, *, prior_cases=(), on_case=None, **kwargs):
    tasks = cli.d2_bound_plan(mode)
    cases = list(prior_cases)
    for task in tasks[len(cases):]:
        identity = {key: task[key] for key in (
            "case_id", "tape_id", "workload", "resource_label", "policy", "repeat", "row_id", "triple_id",
        )}
        reason = "test-retained invalid outcome"
        row = {"development_only": True, **identity, "status": "invalid",
               "evidence_valid": False, "failure_reason": reason, "completion_status": "invalid"}
        case = {"row": row, "event": {"development_only": True, **identity,
                                      "status": "invalid", "failure_reason": reason}}
        cases.append(case)
        if on_case is not None:
            on_case(case)
    report = {"development_only": True, "suite": "d2", "mode": mode,
              "status": "invalid", "evidence_valid": False, "rows": [case["row"] for case in cases]}
    return report, {}


def test_cli_v2_modes_unique_event_files_and_hash_validated_resume(
    tmp_path, monkeypatch, capsys,
) -> None:
    require(cli.main(["--suite", "d2", "--development-only", "--pilot"]) == 2,
            "legacy D2 accepted v2 execution without --bound-tapes")
    require("--bound-tapes" in capsys.readouterr().out, "missing v2 version guard reason")
    require(cli.main(["--suite", "d2", "--bound-tapes", "--development-only", "--pilot"]) == 2,
            "actual v2 mode omitted external output")
    require("--out-json" in capsys.readouterr().out, "missing external output guard")
    require(cli.main(["--suite", "d2", "--bound-tapes", "--development-only", "--validate-only"]) == 0,
            "v2 validate-only CLI failed")
    design = json.loads(capsys.readouterr().out)
    require(design["planned_row_count"] == 90 and design["tape_id_count"] == 15,
            "v2 CLI returned the wrong design")

    monkeypatch.setattr(cli, "run_d2_bound", _fake_invalid_run)
    output = tmp_path / "pilot.json"
    argv = ["--suite", "d2", "--bound-tapes", "--development-only", "--pilot",
            "--out-json", str(output)]
    require(cli.main(argv) == 2, "retained invalid fake rows were incorrectly certified")
    summary = json.loads(capsys.readouterr().out)
    require(summary["unique_event_file_per_row"] and len(summary["row_artifacts"]) == 6,
            "CLI did not record unique per-row artifacts")
    event_files = list((tmp_path / "pilot.rows").glob("*.event.json"))
    require(len(event_files) == 6 and len({row.name for row in event_files}) == 6,
            "per-row event files are not unique")
    require(cli.main([*argv, "--resume"]) == 2, "exact invalid-outcome resume failed")
    resumed = json.loads(capsys.readouterr().out)
    require(resumed["resumed_row_count"] == 6, "checkpoint did not resume its complete prefix")
    event_files[0].write_text("{}", encoding="utf-8")
    require(cli.main([*argv, "--resume"]) == 2, "tampered event artifact was accepted")
    require("hash differs" in capsys.readouterr().out, "tampering lacked an explicit hash failure")
    inside = cli.ROOT / "should-not-write.json"
    require(cli.main(["--suite", "d2", "--bound-tapes", "--development-only", "--full-grid",
                      "--out-json", str(inside)]) == 2,
            "full-grid output was allowed inside checkout")
    require("outside" in capsys.readouterr().out and not inside.exists(),
            "external-output guard did not fail closed")
