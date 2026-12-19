"""Self-contained J2 certificate and execution-contract tests."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from amr_sched.stage_j.capacity_bounds import (
    STAGE_WORK_S,
    STAGES,
    LoadedLegBound,
    build_driver_certificate,
    compute_capacity_bounds,
    critical_path_lower_bound,
    forced_disassembly_admissions,
    relaxed_loaded_leg_bound,
    validate_realized_run,
)
from amr_sched.unified_runtime.physical_9part_runtime import _Physical9PartDriver
from amr_sched.unified_runtime.physical_bom import BatchingContract, expected_legs_for_wagon
from amr_sched.unified_runtime.scenario_loader import load_scenario
from tools.stage_j import run_stage_j_j2 as runner
from tools.stage_j.run_stage_j_j2 import (
    base_physical_config,
    execute_with_budget,
    j2_specs,
    main,
    plan_document,
    prepare_specs,
    spec_config,
    workload_from_releases,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def zero_legs(wagon_id: int = 0, cost: int = 0) -> list[LoadedLegBound]:
    return [
        LoadedLegBound(
            leg.leg_key, "a", "b", ("A",), cost, {"A": cost},
            {"A": {"distance_s": cost, "distance_labels_s": {"a": 0, "b": cost}, "arcs": []}},
        )
        for leg in expected_legs_for_wagon(wagon_id, BatchingContract.single_part())
    ]


class _Arc:
    def __init__(self, source: str, target: str, cost: int):
        self.source = source
        self.target = target
        self.resource = target
        self.cost = cost


class _Topology:
    nodes = {"a", "b", "c"}
    outgoing = {"a": [_Arc("a", "b", 5), _Arc("a", "c", 1)],
                "b": [], "c": [_Arc("c", "b", 1)]}


class _Vehicle:
    name = "A"

    def permits(self, component, payload):
        return True

    def travel_s(self, arc):
        return arc.cost


def test_finite_k_l_and_complete_settled_graph_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    leg = expected_legs_for_wagon(0, BatchingContract.single_part())[0]
    reachable = relaxed_loaded_leg_bound(_Topology(), [_Vehicle()], leg, "a", "b")
    require(reachable.minimum_travel_s == 2
            and reachable.witnesses["A"]["distance_labels_s"] == {"a": 0, "b": 2, "c": 1},
            "Dijkstra exported tentative labels or chose a non-shortest path")

    def unreachable(topology, vehicle, origin, destination):
        return {"distance_s": None, "distance_labels_s": {}, "arcs": []}

    monkeypatch.setattr("amr_sched.stage_j.capacity_bounds.dijkstra_travel_witness", unreachable)
    bound = relaxed_loaded_leg_bound(_Topology(), [_Vehicle()], leg, "a", "b")
    require(bound.eligible_classes == () and bound.minimum_travel_s is None,
            "K_l retained an unreachable class")


def synthetic_certificate(arrivals=(0.0, 600.0)):
    legs = {index: zero_legs(index, 10) for index in range(len(arrivals))}
    capacities = dict.fromkeys(STAGES, 1)
    fleet = {"A": 1, "B": 1, "C": 1, "D": 1, "E": 1}
    return compute_capacity_bounds(
        [(index, arrival) for index, arrival in enumerate(arrivals)], legs, capacities, fleet, horizon_s=86400.0,
    )


def test_exact_zero_travel_path_and_forced_burst_recurrence() -> None:
    path = critical_path_lower_bound(zero_legs())
    require(path["P_min_s"] == 2940, f"zero-travel critical path is {path['P_min_s']}")
    require(path["prefix_s"] == path["tail_s"] == 600, "critical path prefix/tail drifted")
    admissions = forced_disassembly_admissions([(i, 0.0) for i in range(7)], 2)
    require([admissions[i] for i in range(7)] == [0, 0, 600000, 600000, 1200000, 1200000, 1800000],
            "burst FIFO recurrence differs from b_D predecessor + 600 s")
    ordered = forced_disassembly_admissions([(2, 1000.0), (0, 0.0), (1, 0.0)], 1)
    require([ordered[i] for i in range(3)] == [0, 600000, 1200000],
            "FIFO did not sort by (arrival,wagon_id)")
    integer_tape = [(0, 0), (1, 1), (2, 1), (3, 2)]
    require(forced_disassembly_admissions(integer_tape, 1)
            == {0: 0, 1: 600000, 2: 1200000, 3: 1800000},
            "integer arrival seconds were swapped with wagon IDs")
    fractional = synthetic_certificate((0.125, 0.125, 0.625))
    require(fractional["forced_disassembly_admission_ms"]
            == {0: 125, 1: 600125, 2: 1200125},
            "fractional arrival was scaled twice or recurrence order was lost")
    full = compute_capacity_bounds(
        [(index, float(index)) for index in range(50)],
        {index: zero_legs(index, 10) for index in range(50)},
        dict.fromkeys(STAGES, 1), dict.fromkeys("ABCDE", 1), horizon_s=86400.0,
    )
    expected = {}
    for index in range(50):
        expected[index] = max(index * 1000, expected.get(index - 1, -600000) + 600000)
    require(full["forced_disassembly_admission_ms"] == expected,
            "50-offer integer arrival recurrence differs from exact single-capacity FIFO")


def test_conditional_unrestricted_and_all_39_resource_cuts() -> None:
    certificate = synthetic_certificate((0.0,) * 4)
    conditional = certificate["conditional_fifo"]
    unrestricted = certificate["unrestricted_admission"]
    require(conditional["max_completed_ub"] == 4,
            "four 600-second jobs fit on one disassembly bay in 24 h")
    require(unrestricted["max_completed_ub"] >= conditional["max_completed_ub"],
            "unrestricted admission must not tighten the conditional certificate")
    require(conditional["completed"]["resource_cut_count"] == 39,
            "eight stages plus 31 nonempty fleet subsets are required")
    require(conditional["within_3h"]["max_ub"] == 2,
            "two 600-second forced admissions can fit within the 3 h process deadline")
    require(conditional["within_3h"]["binding_witness"]["sorted_costs_s"],
            "binding cut did not retain its sorted work witness")
    require(certificate["scope"]["actuation_enabled"] is False
            and certificate["scope"]["no_T2_claim"] is True, "certificate safety scope drifted")


def test_tight_cut_catches_infeasible_three_hour_deadline() -> None:
    # One physical bay admits at most two jobs in 3 h; unrestricted admission
    # still permits all three releases into the completion certificate.
    certificate = synthetic_certificate((0.0,) * 3)
    require(certificate["conditional_fifo"]["max_within_3h_ub"] == 2,
            "the first two 600-second forced admissions fit within 3 h")
    long_legs = {0: zero_legs(0, 6030)}
    for index, legs in enumerate(zero_legs(0)):
        long_legs[0][index] = replace(legs, minimum_travel_s=0, class_costs_s={"A": 0})
        if index == 0:
            long_legs[0][index] = replace(legs, minimum_travel_s=10050, class_costs_s={"A": 10050})
    impossible = compute_capacity_bounds(
        [(0, 0.0)], long_legs, dict.fromkeys(STAGES, 1),
        {"A": 1, "B": 1, "C": 1, "D": 1, "E": 1}, horizon_s=86400.0,
    )
    require(impossible["conditional_fifo"]["max_within_3h_ub"] == 0,
            "P_min>10800 must make 3 h completion infeasible")
    require(impossible["unrestricted_admission"]["max_completed_ub"] == 1
            and impossible["unrestricted_admission"]["max_within_3h_ub"] == 0,
            "unrestricted completion must retain P_min=12000 while 3 h excludes it")
    require(certificate["unrestricted_admission"]["max_completed_ub"] >= 2,
            "unrestricted completion bound was confused with conditional 3 h bound")
    with pytest.raises(ValueError, match="18 unique"):
        critical_path_lower_bound(zero_legs()[:17])


def test_stage_work_and_integer_millisecond_guards() -> None:
    require(STAGE_WORK_S == {
        "disassembly": 600, "bogie_disassemble": 600, "bogie_core": 1200,
        "bogie_reassemble": 600, "wheelset": 4560, "coupler": 1200,
        "brake_valve": 600, "assembly": 600,
    }, "stage energetic work content changed")
    with pytest.raises(ValueError, match="integer milliseconds"):
        forced_disassembly_admissions([(0, 0.0001)], 1)


def test_real_two_wagon_run_checks_admission_legs_process_and_ub() -> None:
    workload = workload_from_releases([0.0, 0.0])
    config = base_physical_config(policy="h7_m0_bnb", fleet_size=20, horizon_s=30000.0)
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload, config)
    report = driver.run()
    certificate = build_driver_certificate(driver, report)
    validation = certificate["realized_validation"]
    require(validation["valid"], f"real physical certificate failed: {validation}")
    require(validation["completed_loaded_legs_checked"] == 36, "not all real legs were checked")
    require(report.wagons_completed == 2, "physical smoke did not close both wagons")
    require(report.physical_receipts["valid"], "physical receipts are invalid")
    for row in report.wagon_records:
        expected = certificate["forced_disassembly_admission_ms"][row["wagon_id"]] / 1000.0
        require(abs(row["disassembly_start_s"] - expected) <= 1e-6,
                "actual disassembly admission differs from forced recurrence")
        require(row["process_turnaround_s"] >= certificate["critical_paths"][str(row["wagon_id"])]["P_min_s"],
                "real process duration contradicts P_min")


def test_observed_travel_or_process_below_bound_marks_invalid() -> None:
    workload = workload_from_releases([0.0, 0.0])
    config = base_physical_config(policy="h7_m0_bnb", fleet_size=20, horizon_s=30000.0)
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload, config)
    report = driver.run()
    certificate = build_driver_certificate(driver, report)
    job_id = next(iter(driver.job_legs))
    forged = [[0.0, "picked", job_id, 0], [0.0, "delivered", job_id, 0]]
    travel = validate_realized_run(driver, report, certificate, event_log=forged)
    require(not travel["valid"] and "OBSERVED_LOADED_TRAVEL_BELOW_T_L" in travel["reason_codes"],
            "a zero-duration completed loaded leg did not invalidate t_l")
    broken_records = []
    for row in report.wagon_records:
        changed = dict(row)
        changed["process_turnaround_s"] = 0.0
        broken_records.append(changed)
    broken = replace(report, wagon_records=tuple(broken_records))
    process = validate_realized_run(driver, broken, certificate)
    require(not process["valid"] and "OBSERVED_PROCESS_BELOW_P_MIN" in process["reason_codes"],
            "an observed process below P_min did not invalidate the certificate")



def test_dry_run_plan_immutable_unique_and_external_guard(tmp_path: Path) -> None:
    out = tmp_path / "j2-plan"
    require(main(["--dry-run", "--out-dir", str(out)]) == 0, "J2 dry run failed")
    first = (out / "plan.json").read_bytes()
    require(main(["--dry-run", "--out-dir", str(out)]) == 0, "second J2 dry run failed")
    require((out / "plan.json").read_bytes() == first, "dry-run plan is not immutable")
    plan = json.loads(first)
    require(plan["case_count"] == 12, "J2 matrix is not 12 cells")
    specs = prepare_specs(j2_specs(True))
    custody = plan_document("J2", specs, deadline_s=1800.0)
    for spec in specs:
        spec["plan_sha256"] = custody["plan_sha256"]
    require(all("plan_sha256" not in row for row in custody["cells"]),
            "execution spec mutation aliased the hashed plan")
    saved_hash = custody.pop("plan_sha256")
    from amr_sched.stage_j.evidence import sha256_json
    require(sha256_json(custody) == saved_hash, "plan digest does not cover its detached cells")
    require(len({(row["track"], row["case_id"]) for row in plan["cells"]}) == 12,
            "duplicate track/case_id")
    require(sorted(path.name for path in out.iterdir()) == ["plan.json"],
            "dry run wrote execution artifacts")
    require(main(["--dry-run", "--out-dir", str(Path(__file__).parents[1] / "forbidden")]) == 2,
            "repository output guard did not fail")


def test_missing_source_fails_plan_custody(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Path.read_bytes

    def missing_once(self):
        if self.name == "capacity_bounds.py":
            raise FileNotFoundError(self)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", missing_once)
    with pytest.raises(FileNotFoundError):
        plan_document("J2", prepare_specs(j2_specs(True)), deadline_s=1.0)


def test_budget_rows_and_cell_override_fields(tmp_path: Path) -> None:
    specs = prepare_specs(j2_specs(True))[:1]
    for spec in specs:
        spec["plan_sha256"] = "test-plan"
    rows = execute_with_budget(specs, tmp_path / "budget", 0.0, "unused.runner")
    require(rows[0]["status"] == "NOT_RUN_BUDGET" and rows[0]["metrics"] is None,
            "zero budget did not preserve an explicit unexecuted row")
    full = prepare_specs(j2_specs(False))
    require(len(full) == 12 and {row["case_id"] for row in full[:2]}
            == {"h7__S__N100", "h7__B__N100"}, "pilot set changed")
    slots = [row for row in full if "wheelset_slots" in row["case_id"]]
    require([spec_config(row).bay_capacities["wheelset"] for row in slots] == [2, 24],
            "logical wheelset slots were not explicit overrides")
    timer = next(row for row in full if row["case_id"].endswith("wms_true__asrs_off"))
    require(spec_config(timer).enable_wms_strict and not spec_config(timer).physical_asrs_replenishment,
            "strict timer replenishment cell drifted")
    bypass = next(row for row in full if row["case_id"].endswith("wms_false__asrs_off"))
    require(not spec_config(bypass).enable_wms_strict
            and not spec_config(bypass).physical_asrs_replenishment, "WMS bypass cell drifted")
    require(spec_config(full[0]).enable_finished_putaway
            and spec_config(full[0]).enable_combined_execution is False, "common switches drifted")


@pytest.mark.parametrize("args", [[], ["--dry-run"], ["--out-dir", "unused"],
                                  ["--smoke", "--full", "--out-dir", "unused"]])
def test_cli_requires_mode_and_output(args: list[str], capsys) -> None:
    require(main(args) == 2, "missing or conflicting CLI options did not fail closed")
    require("Traceback" not in capsys.readouterr().err, "invalid CLI leaked a traceback")


@pytest.mark.parametrize("deadline", ["nan", "inf", "-1"])
def test_cli_rejects_invalid_deadline(tmp_path: Path, deadline: str) -> None:
    out = tmp_path / "invalid-deadline"
    require(main(["--dry-run", "--out-dir", str(out), "--deadline-s", deadline]) == 2,
            "invalid deadline did not fail closed")
    require(not out.exists(), "invalid deadline created output")


@pytest.mark.parametrize("case_id", ["..", ".", "../escape", "x/y", "x\\y", "CON", "NUL.txt", "x.", ""])
def test_worker_case_ids_are_validated_before_writes(tmp_path: Path, case_id: str) -> None:
    spec = prepare_specs(j2_specs(True))[0]
    spec.update({"plan_sha256": "test-plan", "case_id": case_id})
    with pytest.raises(ValueError, match="case_id"):
        runner.run_cell_worker(spec, tmp_path / "guard")
    require(not (tmp_path / "guard").exists(), "invalid case ID produced files")


def test_worker_rejects_repo_output_and_changed_configuration(tmp_path: Path) -> None:
    spec = prepare_specs(j2_specs(True))[0]
    spec["plan_sha256"] = "test-plan"
    with pytest.raises(ValueError, match="outside the repository"):
        runner.run_cell_worker(spec, Path(__file__).parents[1])
    spec["arrival_s"][0] = 1.0
    with pytest.raises(ValueError, match="instance_sha256"):
        runner.run_cell_worker(spec, tmp_path / "changed-spec")


def test_path_guard_rejects_files_and_redirected_artifact_directories(tmp_path: Path) -> None:
    file_path = tmp_path / "file"
    file_path.write_text("occupied", encoding="utf-8")
    require(main(["--dry-run", "--out-dir", str(file_path)]) == 2, "output file was accepted")
    require(main(["--dry-run", "--out-dir", str(file_path / "child")]) == 2,
            "output beneath a regular file was accepted")
    out = tmp_path / "external"
    out.mkdir()
    try:
        (out / "artifacts").symlink_to(Path(__file__).parents[1], target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks require Windows developer mode or elevated privilege")
    with pytest.raises(ValueError, match="custody path"):
        runner.custody_path(out, "artifacts", "safe.json")


def test_nested_plan_inputs_are_detached_and_dry_run_cannot_replace_plan(tmp_path: Path) -> None:
    original = j2_specs(True)
    prepared = prepare_specs(original)
    original[0]["arrival_s"][0] = 99.0
    require(prepared[0]["arrival_s"][0] == 0.0, "prepared specs alias arrival tapes")
    extra = {"reference": {"values": [1]}}
    plan = plan_document("J2", prepared, deadline_s=1.0, extra=extra)
    extra["reference"]["values"].append(2)
    prepared[0]["arrival_s"][0] = 12.0
    digest = plan.pop("plan_sha256")
    require(runner.sha256_json(plan) == digest, "nested plan inputs mutated the plan hash")
    with pytest.raises(ValueError, match="overwrite custody"):
        plan_document("J2", prepared, deadline_s=1.0, extra={"cells": []})
    out = tmp_path / "immutable"
    require(main(["--dry-run", "--out-dir", str(out)]) == 0, "initial plan failed")
    path = out / "plan.json"
    path.write_text('{"foreign":true}', encoding="utf-8")
    before = path.read_bytes()
    require(main(["--dry-run", "--out-dir", str(out)]) == 2, "dry run replaced a foreign plan")
    require(path.read_bytes() == before, "conflicting plan bytes changed")


@pytest.mark.parametrize("horizon", [0.0, -1.0, float("nan"), float("inf"), 0.0001, True])
def test_capacity_rejects_invalid_horizon(horizon) -> None:
    with pytest.raises(ValueError, match="horizon"):
        forced_disassembly_admissions([(0, 0.0)], 1, horizon_s=horizon)


@pytest.mark.parametrize("value", [0, -1, True, 1.5])
def test_capacity_requires_positive_integer_stage_rates(value) -> None:
    capacities = dict.fromkeys(STAGES, 1)
    capacities["wheelset"] = value
    with pytest.raises(ValueError, match="positive integers"):
        compute_capacity_bounds([(0, 0.0)], {0: zero_legs()}, capacities, dict.fromkeys("ABCDE", 1))


def test_offers_outside_horizon_do_not_require_legs_or_break_fifo() -> None:
    offers = [(0, -1.0), (1, 0.0), (2, 100.0)]
    require(forced_disassembly_admissions(offers, 1, horizon_s=100.0) == {1: 0},
            "excluded offers shifted FIFO predecessor indexing")
    result = compute_capacity_bounds(offers, {1: zero_legs(1)}, dict.fromkeys(STAGES, 1),
                                     dict.fromkeys("ABCDE", 1), horizon_s=100.0)
    require(result["excluded_offer_ids"] == [0, 2] and set(result["wagon_legs"]) == {"1"},
            "out-of-window offers were treated as eligible work")
    config = base_physical_config(policy="h7_m0_bnb", fleet_size=20, horizon_s=30000.0)
    driver = _Physical9PartDriver(load_scenario("Workshop-F-100v2"),
                                  workload_from_releases([0.0, 30000.0]), config)
    require(build_driver_certificate(driver)["excluded_offer_ids"] == [1],
            "real driver certificate requires legs for an ineligible wagon")


@pytest.mark.parametrize("arrivals", [[float("nan")], [float("inf")], [True], [-1.0], [0.0001], []])
def test_workload_requires_exact_finite_arrival_tape(arrivals) -> None:
    with pytest.raises(ValueError):
        workload_from_releases(arrivals)


def test_non_ok_case_audit_invalidates_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = prepare_specs(j2_specs(True))[0]
    spec["plan_sha256"] = "test-plan"
    engine = SimpleNamespace(
        agents=[SimpleNamespace(vehicle=SimpleNamespace(name=str(i // 4))) for i in range(20)],
        decision_latency_mode="zero", unified_coord_mode="uok_rh", _r3=None,
    )
    monkeypatch.setattr(runner, "_Physical9PartDriver",
                        lambda scenario, workload, config: SimpleNamespace(
                            engine=engine, config=config, run=lambda: SimpleNamespace()))
    monkeypatch.setattr(runner, "build_driver_certificate", lambda *args: {
        "realized_validation": {"valid": True, "reason_codes": []}})
    monkeypatch.setattr(runner, "build_case_evidence", lambda **kwargs: {"status": "UNKNOWN"})
    monkeypatch.setattr(runner, "common_metrics", lambda *args: {})
    row = runner.run_cell_worker(spec, tmp_path / "audit")
    require(row["status"] == "INVALID" and "CASE_AUDIT_FAILED" in row["reason_codes"],
            "an unknown case audit was promoted to OK")


def test_resume_validates_schema_status_and_artifact_custody(tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    spec = prepare_specs(j2_specs(True))[0]
    spec["plan_sha256"] = "test-plan"
    case = {"case_id": spec["case_id"], "status": "COMPLETED",
            "audits": {"classification": {"audit_status": "PASS"}},
            "provenance": {"plan_sha256": "test-plan", "spec": spec}}
    case["deterministic_digest"] = runner.deterministic_digest(case)
    artifact = tmp_path / "artifacts" / f"{spec['case_id']}.json"
    runner.atomic_write_json(artifact, {"case": case, "certificate": {
        "realized_validation": {"valid": True}}})
    row = runner.empty_row(spec, "OK", [])
    row.update({"metrics": {}, "artifact_sha256s": {
        artifact.name: runner.sha256(artifact.read_bytes()).hexdigest()}})
    path = runner.write_row(tmp_path, row)
    monkeypatch.setattr(runner.subprocess, "run", lambda *args, **kwargs: pytest.fail("valid resume reran child"))
    require(runner.execute_isolated(spec, tmp_path) == row, "valid row did not resume")
    for field, bad in [("schema", "other"), ("status", "MADE_UP"), ("plan_sha256", "other")]:
        changed = {**row, field: bad}
        runner.atomic_write_json(path, changed)
        with pytest.raises(ValueError):
            runner.execute_isolated(spec, tmp_path)
    runner.atomic_write_json(path, row)
    artifact.write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="artifact"):
        runner.execute_isolated(spec, tmp_path)



def test_worker_requires_an_immutable_matching_plan(tmp_path: Path) -> None:
    specs = prepare_specs(j2_specs(True))
    spec = specs[0]
    spec["plan_sha256"] = "unbound"
    require(main(["--worker-json", json.dumps(spec), "--out-dir", str(tmp_path)]) == 2,
            "worker accepted an unbound specification")
    spec.pop("plan_sha256")
    plan = plan_document("J2", specs, deadline_s=1.0)
    runner.atomic_write_json(tmp_path / "plan.json", plan)
    spec["plan_sha256"] = plan["plan_sha256"]
    runner.validate_worker_plan(spec, tmp_path, "J2")
    with pytest.raises(ValueError, match="track"):
        runner.validate_worker_plan(spec, tmp_path, "J5")
    plan["seed"] += 1
    runner.atomic_write_json(tmp_path / "plan.json", plan)
    with pytest.raises(ValueError, match="plan hash"):
        runner.validate_worker_plan(spec, tmp_path, "J2")


@pytest.mark.parametrize("status", ["COMPLETED", "BUSINESS_INCOMPLETE"])
def test_known_business_status_requires_passing_case_audit(status: str) -> None:
    case = {"status": status, "audits": {"classification": {"audit_status": "PASS"}}}
    require(runner.case_audit_passed(case), "known audited business outcome was rejected")
    case["audits"]["classification"]["audit_status"] = "FAIL"
    require(not runner.case_audit_passed(case), "failed case audit was promoted to OK")



def test_common_metrics_maps_canonical_objective_rank(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "collect_closure_concurrency", lambda *args: {})
    legacy = {"asrs_replenishment_mode": "physical_asrs", "asrs_replenishment_dispatches": 0,
              "asrs_replenishment_deliveries": 0, "stage_busy_open_seconds": {},
              "stage_open_bay_seconds": {}, "physical_receipts": {"valid": True}}
    case = {
        "status": "COMPLETED", "deterministic_digest": "digest",
        "clocks": {"N_A": 1, "N_3": 1, "N_S": 1, "N_F": 1, "offered_orders": 1,
                   "mean_process_s": 1.0, "mean_service_s": 1.0, "mean_wait_s": 0.0,
                   "orders": [{"process_s": 1.0}]},
        "concurrency": {"closure": {}}, "objective_v1": {"legacy_report": legacy},
        "objective_v2": {"objective": {"C_ext": 0.0}, "rank": [99],
                         "rank_key": [-1, 0, 0.0], "rank_status": "AVAILABLE"},
        "audits": {"classification": {"audit_status": "PASS"}, "safety": {},
                   "legs": {"expected_count": 18, "released_count": 18, "verified_count": 18},
                   "wms": {"expected_consumables": {}, "deducted_consumables": {}}},
    }
    driver = SimpleNamespace(engine=None, config=SimpleNamespace(horizon_s=30000.0, fleet_size=20))
    metrics = runner.common_metrics(case, driver)
    require(metrics["objective_v2_rank"] == metrics["objective_v2_rank_key"] == [-1, 0, 0.0]
            and metrics["objective_v2_rank_status"] == "AVAILABLE",
            "objective rank alias read the legacy rank field")


@pytest.mark.parametrize("field", ["provenance", "audits"])
def test_malformed_case_custody_is_rejected(tmp_path: Path, field: str) -> None:
    spec = prepare_specs(j2_specs(True))[0]
    spec["plan_sha256"] = "test-plan"
    case = {"case_id": spec["case_id"], "status": "COMPLETED",
            "audits": {"classification": {"audit_status": "PASS"}},
            "provenance": {"plan_sha256": "test-plan", "spec": spec}, field: []}
    case["deterministic_digest"] = runner.deterministic_digest(case)
    artifact = tmp_path / "artifacts" / f"{spec['case_id']}.json"
    runner.atomic_write_json(artifact, {"case": case, "certificate": {
        "realized_validation": {"valid": True}}})
    row = runner.empty_row(spec, "OK", [])
    row.update({"metrics": {}, "artifact_sha256s": {
        artifact.name: runner.sha256(artifact.read_bytes()).hexdigest()}})
    runner.write_row(tmp_path, row)
    with pytest.raises(ValueError):
        runner.execute_isolated(spec, tmp_path)


@pytest.mark.parametrize("capacity", [2, 24])
def test_worker_serializes_mapping_backed_capacity_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capacity: int,
) -> None:
    spec = next(row for row in prepare_specs(j2_specs(False))
                if row["case_id"] == f"h7__B__N100__wheelset_slots_{capacity}")
    spec["plan_sha256"] = "mapping-backed-config-regression"
    constructed = []
    engine = SimpleNamespace(
        agents=[SimpleNamespace(vehicle=SimpleNamespace(name=str(index // 20)))
                for index in range(100)],
        decision_latency_mode="zero", unified_coord_mode="m0_bnb", _r3=None,
    )

    def driver(scenario, workload, config):
        constructed.append(config)
        return SimpleNamespace(engine=engine, config=config, run=lambda: SimpleNamespace())

    def evidence(**kwargs):
        case = {
            "case_id": kwargs["case_id"], "status": "COMPLETED",
            "audits": {"classification": {"audit_status": "PASS"}},
            "config": kwargs["effective_config"], "provenance": kwargs["provenance"],
        }
        case["deterministic_digest"] = runner.deterministic_digest(case)
        return case

    monkeypatch.setattr(runner, "_Physical9PartDriver", driver)
    monkeypatch.setattr(runner, "build_driver_certificate", lambda *args: {
        "realized_validation": {"valid": True, "reason_codes": []}})
    monkeypatch.setattr(runner, "build_case_evidence", evidence)
    monkeypatch.setattr(runner, "common_metrics", lambda *args: {})
    row = runner.run_cell_worker(spec, tmp_path)
    require(row["status"] == "OK", f"mapping-backed config serialization failed: {row}")
    artifact = runner.read_json(tmp_path / "artifacts" / f"{spec['case_id']}.json")
    require(artifact["case"]["config"]["bay_capacities"] == {"wheelset": capacity},
            "effective-config serialization lost the wheelset override")
    require(constructed[0].bay_capacities["wheelset"] == capacity,
            "serialization changed the physical config")
    with pytest.raises(TypeError):
        constructed[0].bay_capacities["wheelset"] = capacity + 1
