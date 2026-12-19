"""J5 reference identity, arm construction, telemetry and real smoke tests."""
from __future__ import annotations

import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from amr_sched.algorithms.uok_rh import validate_calibrated_validation_config
from amr_sched.stage_j.ablation import (
    MECHANISM_OVERRIDES,
    REFERENCE_UOK_CONFIG,
    paired_completed_metrics,
    reference_epoch_matches,
    stress_ablation_arms,
)
from amr_sched.stage_j.evidence import deterministic_digest, sha256_json
from amr_sched.unified_runtime.physical_9part_runtime import _Physical9PartDriver
from amr_sched.unified_runtime.scenario_loader import load_scenario
from tools.stage_j.run_stage_j_j2 import (
    base_physical_config,
    plan_document,
    prepare_specs,
    run_cell_worker,
    workload_from_releases,
)
from tools.stage_j.run_stage_j_j5 import j5_specs, main, try_j2_reuse


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_reference_config_matches_real_epoch_zero_and_one() -> None:
    config = base_physical_config(
        policy="uok_rh", fleet_size=20, horizon_s=30000.0, uok_config=REFERENCE_UOK_CONFIG,
    )
    driver = _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"), workload_from_releases([0.0, 0.0]), config,
    )
    for epoch in (0, 1):
        require(reference_epoch_matches(driver.engine, epoch),
                f"reference config differs from actual engine epoch {epoch}")
        actual = driver.engine._uok_rh_epoch_config("uok_rh", epoch)
        require(asdict(actual) == asdict(replace(REFERENCE_UOK_CONFIG, epoch_index=epoch)),
                "one or more of all 18 fields was not forwarded")
    require(len(asdict(REFERENCE_UOK_CONFIG)) == 18, "UOK config no longer has 18 fields")


def test_exact_18_arms_and_distinct_mechanism_controls() -> None:
    arms = stress_ablation_arms()
    require(len(arms) == 18 and len({arm.case_id for arm in arms}) == 18,
            "stress matrix is not exactly 18 unique cells")
    by_id = {arm.case_id: arm for arm in arms}
    reference = by_id["uok_ref"].config
    require(reference == REFERENCE_UOK_CONFIG, "reference arm is not the complete reference")
    for name, overrides in MECHANISM_OVERRIDES.items():
        require(by_id[name].config == replace(REFERENCE_UOK_CONFIG, **overrides),
                f"{name} was not built by replace(REFERENCE_UOK_CONFIG)")
    nominal = by_id["nominal_only"].config
    scen = by_id["scen_1_1"].config
    no_gate = by_id["no_val_gate"].config
    require(nominal != scen != no_gate and nominal != no_gate,
            "nominal/scenario/gate controls collapsed")
    require((nominal.n_search_scenarios, nominal.n_val_scenarios, nominal.enable_validation_gate)
            == (1, 0, False), "nominal-only search still performs validation")
    require((scen.n_search_scenarios, scen.n_val_scenarios, scen.enable_validation_gate)
            == (1, 1, True), "scen_1_1 scenario semantics drifted")
    validate_calibrated_validation_config(by_id["calibrated_val"].config)
    require([arm.config.max_evals for arm in arms if arm.family == "deterministic_work_frontier"]
            == [32, 64, 128], "deterministic work frontier changed")
    wall = [arm for arm in arms if arm.family == "wall_clock_frontier"]
    require([arm.config.max_evals for arm in wall] == [32, 64, 128, 256]
            and all(not arm.config.deterministic_budget for arm in wall),
            "wall frontier is not four soft-deadline arms")


def test_real_uok_smoke_telemetry_and_deterministic_digest(tmp_path: Path) -> None:
    specs = prepare_specs(j5_specs(True))
    spec = specs[0]
    spec["plan_sha256"] = "test-plan"
    first = run_cell_worker(spec, tmp_path / "first")
    second = run_cell_worker(spec, tmp_path / "second")
    require(first["status"] == second["status"] == "OK", f"real UOK smoke failed: {first}")
    require(first["metrics"]["objective_v2_rank"] == first["metrics"]["objective_v2_rank_key"]
            and first["metrics"]["objective_v2_rank_status"] is not None,
            "objective V2 rank fields were read from the wrong keys")
    telemetry = first["metrics"]["uok_telemetry"]
    require(telemetry["selected_decision_count"] > 0, "capture_decision_trace captured no UOK selection")
    require(telemetry["applied_decision_count"]
            + telemetry["commit_failed_decision_count"] == telemetry["selected_decision_count"],
            "selected and applied/failed decisions were conflated")
    require(telemetry["uok_evals_used_from_engine"] > 0, "engine UOK eval telemetry is empty")
    require(telemetry["solve_ms"]["count"] > 0, "UOK solve wall samples are absent")
    require(telemetry["physical_epoch_count"] > 0, "physical decision epochs are absent")
    require(telemetry["trace_complete"]
            == (telemetry["trace_truncation_count"] == 0)
            and telemetry["solve_ms_coverage"],
            "trace omission/sample coverage is not explicit")
    first_case = json.loads((tmp_path / "first/artifacts" / f"{spec['case_id']}.json").read_text())["case"]
    second_case = json.loads((tmp_path / "second/artifacts" / f"{spec['case_id']}.json").read_text())["case"]
    require(first_case["deterministic_digest"] == second_case["deterministic_digest"]
            == deterministic_digest(first_case) == deterministic_digest(second_case),
            "real deterministic UOK semantic digests differ")


def test_dry_run_external_guard_and_exact_hash_j2_reuse(tmp_path: Path) -> None:
    out = tmp_path / "j5-dry"
    require(main(["--dry-run", "--out-dir", str(out)]) == 0, "J5 dry run failed")
    plan = json.loads((out / "plan.json").read_text())
    require(plan["case_count"] == 21, "full plan is not 18 stress + 3 standard cells")
    require(sum(row["regime"] == "STRESS_D" for row in plan["cells"]) == 18,
            "stress regime count changed")
    require(sorted(path.name for path in out.iterdir()) == ["plan.json"],
            "dry run wrote more than plan.json")
    digest_path = tmp_path / "wave1-digests.json"
    digest_path.write_text('{"uok_rh":{"N_A":50}}', encoding="utf-8")
    custody_out = tmp_path / "j5-digest-custody"
    require(main(["--dry-run", "--out-dir", str(custody_out),
                  "--wave1-digests", str(digest_path)]) == 0, "digest dry run failed")
    custody = plan_document("J5", prepare_specs(j5_specs(False)), deadline_s=2100.0,
                            extra={"wave1_reference_digests": {"input_sha256": "pinned"}})
    pinned_hash = custody.pop("plan_sha256")
    require(sha256_json(custody) == pinned_hash,
            "optional Wave 1 digest was added outside plan custody")
    require(custody["wave1_reference_digests"] == {"input_sha256": "pinned"},
            "Wave 1 digest content changed")
    require(main(["--dry-run", "--out-dir", str(Path(__file__).parents[1] / "forbidden")]) == 2,
            "repository output guard did not fail")

    spec = next(row for row in prepare_specs(j5_specs(False)) if row["case_id"] == "S100__h7_m0_bnb")
    spec["plan_sha256"] = "j5-plan"
    j2 = tmp_path / "j2"
    source_spec, source = write_j2_source(j2)
    reused = try_j2_reuse(spec, j2)
    require(reused is not None and reused["reuse_of"]["plan_sha256"] == source_spec["plan_sha256"]
            and "EXACT_HASH_J2_REUSE" in reused["reason_codes"],
            "matching J2 row was not reused with explicit custody")
    source["instance_sha256"] = "different"
    (j2 / "rows/h7__S__N100.json").write_text(json.dumps(source), encoding="utf-8")
    require(try_j2_reuse(spec, j2) is None, "hash-mismatched J2 result was reused")
    source["instance_sha256"] = spec["instance_sha256"]
    (j2 / "artifacts/h7__S__N100.json").write_text("tampered", encoding="utf-8")
    (j2 / "rows/h7__S__N100.json").write_text(json.dumps(source), encoding="utf-8")
    try:
        try_j2_reuse(spec, j2)
    except ValueError as exc:
        require("artifact" in str(exc), "wrong artifact custody error")
    else:
        raise AssertionError("tampered artifact was reused without hash verification")


def test_neighbor_pair_common_completed_ids_only() -> None:
    left = {"wagon_records": [
        {"wagon_id": 0, "assembly_completed_s": 10.0, "process_turnaround_s": 10.0,
         "service_turnaround_s": 12.0},
        {"wagon_id": 1, "assembly_completed_s": 20.0, "process_turnaround_s": 20.0,
         "service_turnaround_s": 22.0},
    ]}
    right = {"wagon_records": [
        {"wagon_id": 1, "assembly_completed_s": 18.0, "process_turnaround_s": 18.0,
         "service_turnaround_s": 20.0},
        {"wagon_id": 2, "assembly_completed_s": 7.0, "process_turnaround_s": 7.0,
         "service_turnaround_s": 9.0},
    ]}
    pair = paired_completed_metrics(left, right)
    require(pair["common_completed_count"] == 1 and pair["left_only_completed_ids"] == [0]
            and pair["right_only_completed_ids"] == [2], "paired ID set is wrong")
    require(pair["process_s_right_minus_left"] == {"1": -2.0},
            "paired neighbor delta used non-common wagons")
    wrapped = {
        "objective_v1": {"legacy_report": {"wagon_records": left["wagon_records"]}},
    }
    actual = paired_completed_metrics(wrapped, wrapped)
    require(actual["common_completed_count"] == 2,
            "actual objective_v1.legacy_report schema silently lost completed IDs")



def write_j2_source(out: Path):
    from tools.stage_j import run_stage_j_j2 as runner
    spec = next(row for row in prepare_specs(runner.j2_specs(False)) if row["case_id"] == "h7__S__N100")
    plan = plan_document("J2", [spec], deadline_s=1.0)
    runner.atomic_write_json(out / "plan.json", plan)
    spec["plan_sha256"] = plan["plan_sha256"]
    case = {"case_id": spec["case_id"], "status": "COMPLETED", "wagon_records": [],
            "audits": {"classification": {"audit_status": "PASS"}},
            "provenance": {"plan_sha256": spec["plan_sha256"], "spec": spec}}
    case["deterministic_digest"] = deterministic_digest(case)
    artifact = out / "artifacts" / "h7__S__N100.json"
    runner.atomic_write_json(artifact, {"case": case, "certificate": {
        "realized_validation": {"valid": True}}})
    row = runner.empty_row(spec, "OK", [])
    row.update({"metrics": {}, "artifact_sha256s": {
        artifact.name: runner.sha256(artifact.read_bytes()).hexdigest()}})
    runner.write_row(out, row)
    return spec, row


@pytest.mark.parametrize("args", [[], ["--dry-run"], ["--out-dir", "unused"],
                                  ["--smoke", "--full", "--out-dir", "unused"]])
def test_j5_cli_requires_mode_and_output(args: list[str], capsys) -> None:
    require(main(args) == 2, "J5 accepted missing or conflicting CLI options")
    require("Traceback" not in capsys.readouterr().err, "J5 CLI leaked a traceback")


def test_j5_reuse_copies_artifact_and_preserves_explicit_provenance(tmp_path: Path) -> None:
    from tools.stage_j.run_stage_j_j5 import _load_case, execute_plan
    source_dir = tmp_path / "j2"
    source_spec, source_row = write_j2_source(source_dir)
    spec = next(row for row in prepare_specs(j5_specs(False)) if row["case_id"] == "S100__h7_m0_bnb")
    spec["plan_sha256"] = "j5-plan"
    target = tmp_path / "j5"
    rows = execute_plan([spec], target, 20.0, source_dir)
    row = rows[0]
    require(row["reuse_of"]["plan_sha256"] == source_spec["plan_sha256"]
            and row["reuse_of"]["row_sha256"]
            and row["reuse_of"]["source_plan_file_sha256"], "source provenance is incomplete")
    require(row["artifact_sha256s"] == {f"{spec['case_id']}.json":
            source_row["artifact_sha256s"]["h7__S__N100.json"]}, "copied artifact custody changed")
    require(_load_case(target, spec["case_id"])["case_id"] == "h7__S__N100",
            "copied artifact lost source case identity")
    (source_dir / "artifacts/h7__S__N100.json").unlink()
    require(execute_plan([spec], target, 0.0, source_dir) == rows,
            "validated local reuse depended on an unavailable source artifact")


def test_j5_reuse_rejects_unbound_or_changed_source_plan(tmp_path: Path) -> None:
    from tools.stage_j import run_stage_j_j2 as runner
    source_dir = tmp_path / "j2"
    write_j2_source(source_dir)
    spec = next(row for row in prepare_specs(j5_specs(False)) if row["case_id"] == "S100__h7_m0_bnb")
    spec["plan_sha256"] = "j5-plan"
    plan_path = source_dir / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["seed"] += 1
    runner.atomic_write_json(plan_path, plan)
    with pytest.raises(ValueError, match="plan hash"):
        try_j2_reuse(spec, source_dir)
    plan_path.unlink()
    with pytest.raises(ValueError, match="source custody plan"):
        try_j2_reuse(spec, source_dir)


def test_mixed_wrapped_neighbor_cases_keep_common_completed_ids() -> None:
    case = {"wagon_records": [{"wagon_id": 1, "assembly_completed_s": 20.0,
                               "process_turnaround_s": 20.0, "service_turnaround_s": 21.0}]}
    pair = paired_completed_metrics({"case": case}, case)
    require(pair["common_completed_count"] == 1 and pair["process_s_right_minus_left"] == {"1": 0.0},
            "mixed wrapped and unwrapped cases lost completed IDs")


@pytest.mark.parametrize("physical_mode", [True, False])
@pytest.mark.parametrize("h7_pairs", [(), ((0, 101),)])
def test_uok_h7_deferrals_follow_the_selected_snapshot_frontier(
    monkeypatch: pytest.MonkeyPatch, physical_mode: bool, h7_pairs,
) -> None:
    from collections import Counter
    from types import SimpleNamespace

    from amr_sched.algorithms.uok_rh import UokRhSolution, validate_prefix
    from amr_sched.unified_runtime.rf_mars_engine import _DECISION_TRACE_PLAN, RFMarsEngine

    production = SimpleNamespace(job_id=101, phase="outbound", eligible_agents=(0,), locked=False)
    auxiliary = SimpleNamespace(job_id=202, phase="asrs_fixture_return", eligible_agents=(0,), locked=False)
    snapshot = SimpleNamespace(
        now_s=1200.0, agent_available_s={0: 0.0}, dispatchable_agents=(0,),
        decision_transports=(production, auxiliary) if physical_mode else (production,),
    )
    physical_notes = []
    snapshot_requests = []
    seen_incumbents = []
    expected_deferred = ({101, 202} if physical_mode else {101}) - {jid for _, jid in h7_pairs}

    def extract_snapshot(engine, **kwargs):
        snapshot_requests.append(kwargs)
        return snapshot

    def solve(snapshot_arg, incumbent, config):
        require(snapshot_arg is snapshot, "solver received a different snapshot")
        require(incumbent.ordered_pairs == h7_pairs, "bridge changed the H7 ordered prefix")
        require(incumbent.deferred_jobs == frozenset(expected_deferred),
                "incumbent deferrals came from a different job universe")
        require(validate_prefix(snapshot_arg, incumbent).valid,
                "the real prefix validator rejected the explicit deferrals")
        seen_incumbents.append(incumbent)
        return UokRhSolution(
            action=incumbent, improved=False, incumbent_cost=0.0, chosen_cost=0.0,
            search_advantage=0.0, val_advantage=0.0, val_lcb=0.0, evals_used=0,
            candidates_screened=0, candidates_rolled_out=0, solve_ms=0.0,
            stop_reason="NO_DECISIONS", gate_reason="NO_SEARCH_IMPROVEMENT",
        )

    physical = SimpleNamespace(
        snapshot=lambda engine: snapshot,
        note_uok=lambda *args, **kwargs: physical_notes.append((args, kwargs)),
    ) if physical_mode else None
    engine = SimpleNamespace(
        unified_coord_mode="uok_rh", _physical_policy=physical, now=1200.0, _forecasting=False,
        _uok_metrics=Counter(), _v400_latencies_ms={"exact_repair": []},
        _uok_preferred_stations={}, _uok_bay_ranks={},
        _h7_m0_bnb_incumbent=lambda *args: [
            SimpleNamespace(carrier_id=aid, job_id=jid) for aid, jid in h7_pairs
        ],
        _uok_rh_epoch_config=lambda mode, epoch: replace(REFERENCE_UOK_CONFIG, epoch_index=epoch),
    )
    agents = [SimpleNamespace(id=0, vehicle=SimpleNamespace(permits=lambda *args: True))]
    jobs = [SimpleNamespace(id=101, component="wheelset", payload=1),
            SimpleNamespace(id=999, component="wheelset", payload=1)]
    monkeypatch.setattr("amr_sched.algorithms.uok_rh.solve_uok_rh", solve)
    monkeypatch.setattr("amr_sched.algorithms.unified_shop_model.extract_causal_shop_snapshot",
                        extract_snapshot)
    trace_token = _DECISION_TRACE_PLAN.set(None)
    try:
        requests, stations, ranks, elapsed_ms = RFMarsEngine._uok_rh_dispatch(
            engine, jobs, agents, {(0, 101): 1.0, (0, 202): 2.0}, {999}, {},
        )
    finally:
        _DECISION_TRACE_PLAN.reset(trace_token)
    require(tuple((request.carrier_id, request.job_id) for request in requests) == h7_pairs,
            "explicit deferrals introduced an assignment")
    require(len(seen_incumbents) == 1 and stations == ranks == {} and elapsed_ms >= 0.0,
            "bridge failed to return the original selected prefix")
    require(len(physical_notes) == int(physical_mode), "physical telemetry path changed")
    if physical_mode:
        require(not snapshot_requests, "physical mode used the nonphysical snapshot builder")
    else:
        require(len(snapshot_requests) == 1
                and [job.id for job in snapshot_requests[0]["decision_jobs"]] == [101]
                and snapshot_requests[0]["blocked_job_ids"] == {999}
                and snapshot_requests[0]["preserve_route_visits"] is True,
                "nonphysical frontier construction changed")
