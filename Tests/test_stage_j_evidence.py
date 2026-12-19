"""Pure Stage J evidence edge cases and strict external persistence."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from amr_sched.stage_j.evidence import (
    REQUIRED_CASE_FIELDS,
    build_audits,
    build_objective_evidence,
    canonical_json,
    clock_window_facts,
    collect_closure_concurrency,
    concurrency_from_intervals,
    deterministic_digest,
    ensure_external_out_dir,
    failure_case,
    write_case,
)
from amr_sched.unified_runtime.objective_contract import (
    REQUIRED_CONSTRAINTS,
    ConstraintCheck,
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
)
from amr_sched.unified_runtime.physical_bom import generate_wagon_bom_9part
from tools.stage_j.run_stage_j import ROOT


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _wagon(wagon_id: int, assembly: float | None, putaway: float | None) -> dict:
    return {
        "wagon_id": wagon_id, "external_arrival_s": 0.0,
        "disassembly_start_s": 100.0 if assembly is not None else None,
        "assembly_completed_s": assembly, "putaway_receipt_s": putaway,
    }


def test_closure_counterexample_82777_to_83084_and_censoring() -> None:
    facts = clock_window_facts(
        [_wagon(0, 82777.0, 83084.0)], horizon_s=86400.0, putaway_observed=True,
    )
    require(facts["closure_end_s"] == 83084.0,
            "closure reused the 82777 assembly endpoint instead of the 83084 receipt")
    require(facts["summary"].N_A == facts["summary"].N_F == 1, "closed order clocks are incomplete")
    open_facts = clock_window_facts(
        [_wagon(0, 82777.0, None)], horizon_s=86400.0, putaway_observed=True,
    )
    require(open_facts["closure_end_s"] == 86400.0, "open cohort did not use horizon closure")
    require(open_facts["summary"].N_F == 0 and open_facts["summary"].offered_orders == 1,
            "open order was dropped instead of right-censored")
    unobserved = clock_window_facts(
        [_wagon(0, 82777.0, 83084.0)], horizon_s=86400.0, putaway_observed=False,
    )
    require(unobserved["closure_end_s"] == 86400.0 and unobserved["summary"].N_F is None,
            "unobserved putaway was treated as a completed receipt")
    empty = clock_window_facts([], horizon_s=86400.0, putaway_observed=True)
    require(empty["closure_end_s"] == 0.0 and empty["summary"].fixed_denominator == 0,
            "empty cohort closure/denominator invalid")


def test_small_fixed_denominator_is_not_hard_coded() -> None:
    facts = clock_window_facts(
        [_wagon(0, 100.0, 120.0), _wagon(1, None, None), _wagon(2, 200.0, 240.0)],
        horizon_s=1000.0, putaway_observed=True,
    )
    summary = facts["summary"]
    require(summary.fixed_denominator == 3 and summary.N_A == 2 and summary.N_F == 2,
            "small cohort counts do not use actual offered orders")
    require(summary.completion_rate_fixed == pytest.approx(2 / 3), "fixed completion denominator drifted")
    require(facts["closure_end_s"] == 1000.0, "one unfinished order must keep the cohort open")


def test_closure_concurrency_clipping_and_82777_counterexample() -> None:
    intervals = {1: [(82700.0, 83084.0)]}
    legacy = concurrency_from_intervals(intervals, {}, closure_end_s=82777.0)
    closure = concurrency_from_intervals(intervals, {}, closure_end_s=83084.0)
    require(legacy["moving_on_corridors"]["total_agent_active_s"] == 77.0,
            "legacy-window clipping was not exact")
    require(closure["moving_on_corridors"]["total_agent_active_s"] == 384.0,
            "closure discarded post-assembly movement")
    require(closure["moving_on_corridors"]["duration_s"] == 83084.0,
            "closure stats did not use the full [0, closure) window")
    require(closure["moving_on_corridors"]["peak_active"] == 1, "single carrier peak invalid")


def test_half_open_same_timestamp_and_duplicate_carrier_intervals() -> None:
    moving = {
        1: [(0.0, 10.0), (0.0, 10.0), (5.0, 15.0)],
        2: [(15.0, 20.0)],
    }
    result = concurrency_from_intervals(moving, {}, closure_end_s=20.0)
    stats = result["moving_on_corridors"]
    require(stats["peak_active"] == 1, "same-time exit/entry caused a phantom peak")
    require(stats["distinct_agents_active"] == 2, "distinct carrier count invalid")
    require(stats["total_agent_active_s"] == 20.0,
            "duplicate/overlapping intervals for one carrier were not unioned")
    require(stats["mean_active"] == pytest.approx(1.0), "time-weighted mean invalid")


def test_missing_engine_trace_returns_unknown_not_legacy_success() -> None:
    engine = SimpleNamespace(
        occupancy_trace=None, now=100.0, config=SimpleNamespace(horizon_s=100.0),
        agents=(), jobs=(), tour_returns={},
    )
    result = collect_closure_concurrency(engine, 50.0)
    require(result["status"] == "UNKNOWN" and "occupancy_trace" in result["reason"],
            "missing trace did not fail closed")
    require(result["moving_on_corridors"] is None and result["committed_active_tours"] is None,
            "missing trace fabricated concurrency values")


def _minimal_case() -> dict:
    return {
        "schema_version": "stage-j.case.v1", "case_id": "digest-case", "status": "COMPLETED",
        "config": {"decision_latency_mode": "measured_wall"},
        "workload": {"wagons": []}, "objective_v1": {}, "objective_v2": {},
        "clocks": {}, "windows": {}, "concurrency": {}, "audits": {},
        "decision_trace": [], "term_registry": {}, "warnings": [],
        "scheduling_actions": [[1.0, "assigned", 10, 2]], "wall_elapsed_s": 1.25,
    }


def test_digest_excludes_wall_time_but_is_sensitive_to_actual_actions() -> None:
    case = _minimal_case()
    first = deterministic_digest(case)
    case["wall_elapsed_s"] = 999999.0
    case["deterministic_digest"] = "not-an-input"
    require(deterministic_digest(case) == first, "wall/digest field contaminated deterministic digest")
    case["objective_v1"] = {"physical_policy_trace": {"decision_span_s": 0.123}}
    require(deterministic_digest(case) == first, "raw solver performance contaminated deterministic digest")
    case["scheduling_actions"][0][3] = 3
    require(deterministic_digest(case) != first, "changed carrier assignment did not change digest")
    case["scheduling_actions"][0][3] = 2
    case["scheduling_actions"][0][0] = 2.0
    require(deterministic_digest(case) != first, "changed measured action time did not change digest")


def test_strict_json_rejects_nan_infinity_and_unsupported_values() -> None:
    for value in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(ValueError, match="Out of range|not finite|allow_nan"):
            canonical_json({"bad": value})
    with pytest.raises(TypeError, match="unsupported evidence value"):
        canonical_json({"path": Path("machine-specific")})
    require(canonical_json({"b": 1, "a": [True, None]}) == '{"a":[true,null],"b":1}',
            "canonical JSON is not stable/sorted")


def test_failed_case_is_retained_with_required_structured_diagnostics(tmp_path: Path) -> None:
    error = RuntimeError("injected physical failure")
    case = failure_case(
        case_id="failed-case", error=error, config={"seed": 1},
        workload={"wagons": []}, provenance={"commit": "abc"}, status="FAILED",
    )
    missing = [key for key in REQUIRED_CASE_FIELDS if key not in case]
    require(not missing, f"failed case lost required fields: {missing}")
    require(case["objective_v2"]["status"] == "UNKNOWN" and case["failure"]["type"] == "RuntimeError",
            "failed case diagnostics are not structured/UNKNOWN")
    path = write_case(tmp_path, case)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    require(loaded["status"] == "FAILED" and "injected" in loaded["failure"]["message"],
            "failed case was not persisted")
    require(len(loaded["deterministic_digest"]) == 64, "failed case digest missing")


def test_output_escape_and_different_case_overwrite_protection(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside"):
        ensure_external_out_dir(ROOT / "out", ROOT)
    out = ensure_external_out_dir(tmp_path / "external", ROOT)
    first = failure_case(
        case_id="same-case", error=RuntimeError("one"), config={}, workload={"wagons": []},
        provenance={},
    )
    write_case(out, first)
    second = dict(first, case_id="different-case")
    # A different ID gets a different safe filename; malformed existing content at
    # the original destination is rejected rather than silently replacing it.
    original = out / "cases" / "same-case.json"
    original.write_text(json.dumps({"case_id": "different-case"}), encoding="utf-8")
    with pytest.raises(ValueError, match="different case"):
        write_case(out, first)
    require(second["case_id"] == "different-case", "test fixture did not retain distinct identity")


def test_audit_derives_one_order_bom_and_marks_missing_wms_unknown() -> None:
    wagon_id = 0
    part_ids = [part.instance_id for part in generate_wagon_bom_9part(wagon_id)]
    report = SimpleNamespace(
        wagon_records=({"wagon_id": 0, "part_ids": part_ids},),
        physical_receipts={"per_wagon": {}, "discrepancies": []},
        released_legs_count=0, wagons_incomplete=1,
        ownership_violations=(), genealogy_violations=(), unmatched_parts=(),
        wms_expected_consumables={"bearing": 4}, wms_deducted_consumables={"bearing": 0},
        wms_stockout_holds=1, putaway_receipts=(), collisions=0,
        exclusive_violations=0, deadlocks=0,
    )
    engine = SimpleNamespace(event_log=(), headway_violations=0)
    config = SimpleNamespace(process_topology_mode="nested_blocks", enable_finished_putaway=True)
    audits = build_audits(report, engine, config, wms=None, job_legs={})
    require(audits["legs"]["expected_count"] == 18 and audits["legs"]["missing_count"] == 18,
            "one-order audit did not derive 18 legs from the actual BOM")
    require(audits["legs"]["status"] == "UNKNOWN", "missing leg evidence was not UNKNOWN")
    require(audits["wms"]["status"] == "UNKNOWN", "missing WMS conservation became PASS")
    require(audits["classification"]["industrial_feasibility"] == "UNKNOWN",
            "missing evidence became complete industrial feasibility")


_MAPPED_AUDIT_CONSTRAINTS = (
    "inventory_ledger", "custody_traceability", "material_causality", "replenishment_dispatch",
)


def _passing_audits() -> dict:
    return {
        "wms": {
            "status": "PASS", "expected_consumables": {"bearing": 4},
            "deducted_consumables": {"bearing": 4},
            "conservation": {
                "ok": True, "balance_violations": [], "unfulfilled_stockout_txs": [],
            },
        },
        "bom": {
            "status": "PASS", "missing_part_ids": [], "extra_part_ids": [],
            "duplicate_part_ids": [], "custody_violations": [],
        },
        "legs": {
            "status": "PASS", "missing_leg_keys": [], "missing_count": 0,
            "duplicate_delivery_count": 0, "discrepancy_count": 0, "discrepancies": [],
        },
    }


def _asrs_report(dispatches: int = 3, deliveries: int = 3, failures: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        wagon_records=(), putaway_receipts=(), putaway_all_completed=True,
        asrs_replenishment_mode="physical_asrs",
        asrs_replenishment_dispatches=dispatches,
        asrs_replenishment_deliveries=deliveries,
        asrs_dispatch_failures=failures,
        to_dict=lambda: {"synthetic_report": True},
    )


def _synthetic_objective(
    monkeypatch: pytest.MonkeyPatch, audits: dict | None, *,
    report: SimpleNamespace | None = None, r3: bool = False,
    motion_violations: int = 0, preserved_checks: tuple[ConstraintCheck, ...] = (),
) -> tuple[dict, dict]:
    checks = []
    for name in REQUIRED_CONSTRAINTS:
        if name in _MAPPED_AUDIT_CONSTRAINTS:
            continue
        unknown = name == "physical_safety_shield" or (not r3 and name in {
            "battery_reserve", "charging_capacity",
        })
        violations = motion_violations if name == "motion_safety" else 0
        failed = violations > 0
        checks.append(ConstraintCheck(
            name=name,
            status="FAIL" if failed else "UNKNOWN" if unknown else "PASS",
            evidence_source=f"engine:{name}",
            violations=None if unknown else violations,
            detail="MetricShield unavailable" if name == "physical_safety_shield" else "engine observation",
        ))
    snapshot = ObjectiveSnapshot(
        state_revision=0, sim_time_s=100.0, evaluation_horizon_s=100.0,
        source="synthetic-stage-j", constraint_checks=tuple(checks) + preserved_checks,
    )
    monkeypatch.setattr(
        GlobalObjectiveEvaluator, "capture_engine",
        staticmethod(lambda *args, **kwargs: snapshot),
    )
    return build_objective_evidence(
        report or _asrs_report(), object(), horizon_s=100.0,
        putaway_observed=True, audits=audits,
    )


def _v1_checks(objective_v1: dict) -> dict[str, dict]:
    return {row["name"]: row for row in objective_v1["feasibility"]["checks"]}


@pytest.mark.parametrize(
    ("r3", "expected_unknown"),
    [
        (False, ["physical_safety_shield", "battery_reserve", "charging_capacity"]),
        (True, ["physical_safety_shield"]),
    ],
)
def test_physical_audits_fill_identical_v1_v2_constraint_signatures(
    monkeypatch: pytest.MonkeyPatch, r3: bool, expected_unknown: list[str],
) -> None:
    objective_v1, objective_v2 = _synthetic_objective(monkeypatch, _passing_audits(), r3=r3)
    checks = _v1_checks(objective_v1)
    signature = dict(objective_v2["constraint_signature"])
    require(signature == {name: row["status"] for name, row in checks.items()},
            "V1/V2 were not evaluated from the same mapped snapshot")
    for name in _MAPPED_AUDIT_CONSTRAINTS:
        row = checks[name]
        require(row["status"] == "PASS" and row["violations"] == 0,
                f"passing physical audits did not map {name} to PASS: {row}")
        require(row["evidence_source"] and row["detail"], f"{name} lost its evidence provenance")
    require(objective_v2["diagnostics"]["unknown_required_constraints"] == expected_unknown,
            "physical/R3 unknown constraint set drifted")
    require(checks["physical_safety_shield"]["status"] == "UNKNOWN",
            "missing MetricShield was promoted to PASS")
    require(objective_v2["evaluation_scope"] == "SCOPED_DIAGNOSTIC"
            and objective_v2["rank_status"] == "UNAVAILABLE"
            and objective_v2["eligible_for_acceptance"] is False,
            "scoped physical evidence was promoted to acceptance")


def test_wms_failure_maps_inventory_ledger_to_positive_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audits = _passing_audits()
    audits["wms"].update({
        "status": "FAIL", "deducted_consumables": {"bearing": 2},
        "conservation": {
            "ok": False, "balance_violations": [{"sku": "bearing"}],
            "unfulfilled_stockout_txs": [],
        },
    })
    objective_v1, _ = _synthetic_objective(monkeypatch, audits)
    row = _v1_checks(objective_v1)["inventory_ledger"]
    require(row["status"] == "FAIL" and type(row["violations"]) is int and row["violations"] > 0,
            f"WMS conservation/consumption failure was not a positive FAIL: {row}")
    require("inventory_conservation_audit" in row["evidence_source"] and "mismatched_skus" in row["detail"],
            "inventory failure lost its concrete evidence detail")


@pytest.mark.parametrize("failed_category", ["bom", "legs"])
def test_bom_or_leg_failure_maps_custody_and_material_to_fail(
    monkeypatch: pytest.MonkeyPatch, failed_category: str,
) -> None:
    audits = _passing_audits()
    if failed_category == "bom":
        audits["bom"].update({"status": "FAIL", "missing_part_ids": ["part-1"]})
    else:
        audits["legs"].update({
            "status": "FAIL", "missing_leg_keys": ["leg-1", "leg-2"], "missing_count": 2,
        })
    objective_v1, _ = _synthetic_objective(monkeypatch, audits)
    checks = _v1_checks(objective_v1)
    for name in ("custody_traceability", "material_causality"):
        require(checks[name]["status"] == "FAIL" and checks[name]["violations"] > 0,
                f"{failed_category} FAIL did not propagate to {name}: {checks[name]}")


@pytest.mark.parametrize(
    ("dispatches", "deliveries", "failures", "expected_violations"),
    [(3, 3, 2, 2), (3, 1, 0, 2), (3, 1, 2, 4)],
)
def test_asrs_failure_or_undelivered_dispatch_maps_to_fail(
    monkeypatch: pytest.MonkeyPatch, dispatches: int, deliveries: int,
    failures: int, expected_violations: int,
) -> None:
    report = _asrs_report(dispatches, deliveries, failures)
    objective_v1, _ = _synthetic_objective(monkeypatch, _passing_audits(), report=report)
    row = _v1_checks(objective_v1)["replenishment_dispatch"]
    require(row["status"] == "FAIL" and row["violations"] == expected_violations,
            f"ASRS failures plus undelivered count were not retained: {row}")
    require(
        f"dispatches={dispatches}" in row["detail"]
        and f"deliveries={deliveries}" in row["detail"]
        and f"failures={failures}" in row["detail"] and "mode='physical_asrs'" in row["detail"],
        "ASRS mode/counters are missing from evidence detail",
    )


@pytest.mark.parametrize("wms_status", [None, "UNKNOWN", "BUSINESS_INCOMPLETE"])
def test_missing_or_incomplete_wms_never_maps_to_pass(
    monkeypatch: pytest.MonkeyPatch, wms_status: str | None,
) -> None:
    audits = _passing_audits()
    if wms_status is None:
        audits.pop("wms")
    else:
        audits["wms"]["status"] = wms_status
    objective_v1, _ = _synthetic_objective(monkeypatch, audits)
    checks = _v1_checks(objective_v1)
    require(checks["inventory_ledger"]["status"] == "UNKNOWN",
            "missing/incomplete WMS became an inventory PASS")
    require(checks["replenishment_dispatch"]["status"] == "UNKNOWN",
            "missing/incomplete WMS became a replenishment PASS")


def test_engine_fail_and_physical_shield_unknown_are_never_overwritten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine_inventory_failure = ConstraintCheck(
        "inventory_ledger", "FAIL", "engine:authoritative-inventory", 7, "engine FAIL must survive",
    )
    objective_v1, _ = _synthetic_objective(
        monkeypatch, _passing_audits(), motion_violations=2,
        preserved_checks=(engine_inventory_failure,),
    )
    checks = _v1_checks(objective_v1)
    require(checks["motion_safety"]["status"] == "FAIL" and checks["motion_safety"]["violations"] == 2,
            "physical audit mapping overwrote an engine motion FAIL")
    require(checks["inventory_ledger"]["status"] == "FAIL"
            and checks["inventory_ledger"]["violations"] == 7
            and checks["inventory_ledger"]["evidence_source"] == "engine:authoritative-inventory",
            "passing WMS audits overwrote an explicit engine inventory FAIL")
    require(checks["physical_safety_shield"]["status"] == "UNKNOWN"
            and checks["physical_safety_shield"]["evidence_source"] == "engine:physical_safety_shield",
            "physical shield lost fail-closed engine evidence")


def test_optional_audits_preserve_backward_compatible_not_captured_behavior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    objective_v1, _ = _synthetic_objective(monkeypatch, None)
    checks = _v1_checks(objective_v1)
    for name in _MAPPED_AUDIT_CONSTRAINTS:
        require(checks[name]["status"] == "UNKNOWN"
                and checks[name]["evidence_source"] == "not_captured",
                f"omitting optional audits changed legacy behavior for {name}")


def test_putaway_audit_separates_horizon_truncation_from_missing_receipt() -> None:
    part_ids = [part.instance_id for part in generate_wagon_bom_9part(0)]
    base = dict(
        wagon_records=({"wagon_id": 0, "part_ids": part_ids},),
        physical_receipts={"per_wagon": {}, "discrepancies": []},
        released_legs_count=18, wagons_incomplete=0,
        ownership_violations=(), genealogy_violations=(), unmatched_parts=(),
        wms_expected_consumables={"bearing": 4}, wms_deducted_consumables={"bearing": 4},
        wms_stockout_holds=0, collisions=0, exclusive_violations=0, deadlocks=0,
    )
    engine = SimpleNamespace(event_log=(), headway_violations=0)
    config = SimpleNamespace(process_topology_mode="nested_blocks", enable_finished_putaway=True)
    truncated = build_audits(
        SimpleNamespace(**base, putaway_receipts=({"wagon_id": 0, "completed": False},)),
        engine, config, wms=None, job_legs={},
    )
    require(truncated["putaway"]["status"] == "BUSINESS_INCOMPLETE"
            and truncated["putaway"]["missing_receipt_wagon_ids"] == []
            and truncated["putaway"]["missing_wagon_ids"] == [0],
            f"horizon-truncated putaway receipt was misclassified: {truncated['putaway']}")
    missing = build_audits(
        SimpleNamespace(**base, putaway_receipts=()),
        engine, config, wms=None, job_legs={},
    )
    require(missing["putaway"]["status"] == "FAIL"
            and missing["putaway"]["missing_receipt_wagon_ids"] == [0],
            f"missing putaway receipt on assembled wagon did not FAIL: {missing['putaway']}")
