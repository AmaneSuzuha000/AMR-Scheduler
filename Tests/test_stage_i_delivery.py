"""Scoped Stage I D0 delivery tape, identity, KPI and real-simulator checks."""

from __future__ import annotations

import json
from copy import deepcopy

from amr_sched.stage_i_delivery import (
    ASSIGNMENT_UTILIZATION_REASON,
    ATTRIBUTED_CONFLICT_REASON,
    DEVELOPMENT_SEEDS,
    EXPECTED_FULL_PAIRS,
    EXPECTED_FULL_ROWS,
    POLICY_IDS,
    SMOKE_TASKS,
    TRAFFIC_LEVELS,
    AuditedAllocator,
    build_work_tape,
    run_case,
    run_pair,
    validate_pair_rows,
    validate_row_identities,
)
from tools.benchmark_stage_i_delivery import main


def require(condition: bool, message: str) -> None:
    """Keep checks active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def expect_value_error(action, message: str) -> None:
    try:
        action()
    except ValueError:
        return
    raise AssertionError(message)


def test_validate_only_freezes_540_row_grid_without_running(tmp_path) -> None:
    destination = tmp_path / "stage_i_validation.json"
    result = main(["--development-only", "--validate-only", "--out-json", str(destination)])
    require(result == 0, "validate-only rejected the frozen development design")
    payload = json.loads(destination.read_text(encoding="utf-8"))
    design = payload["design"]
    validation = payload["validation"]
    require(payload["status"] == "PASS" and validation["valid"], "design validation failed")
    require(validation["expected_rows"] == EXPECTED_FULL_ROWS == 540, "full row count drift")
    require(validation["expected_pairs"] == EXPECTED_FULL_PAIRS == 270, "full pair count drift")
    require(validation["tapes_validated"] == 270, "not every exogenous tape was validated")
    require(validation["simulator_runs"] == 0 and "rows" not in payload, "validation executed cases")
    require(design["task_scales"] == [20, 50, 100], "task grid drift")
    require(design["fleet_scales"] == [2, 4, 6], "fleet grid drift")
    require(design["rows_per_cell"] == 20, "each cell must have 10 seeds x 2 policies")
    require(tuple(design["development_seeds"]) == DEVELOPMENT_SEEDS, "development seed freeze drift")
    require(len(set(DEVELOPMENT_SEEDS)) == 10, "development seeds are not independent identities")
    require(tuple(row["policy_id"] for row in design["policies"]) == POLICY_IDS, "policy freeze drift")
    require(not payload["actuation_enabled"], "validation enabled actuation")


def test_tapes_are_deterministic_paired_and_observably_compress_traffic() -> None:
    first = build_work_tape(20, 4, "high", DEVELOPMENT_SEEDS[0])
    repeated = build_work_tape(20, 4, "high", DEVELOPMENT_SEEDS[0])
    other_seed = build_work_tape(20, 4, "high", DEVELOPMENT_SEEDS[1])
    require(first.payload() == repeated.payload(), "work tape is not deterministic")
    require(first.sha256 == repeated.sha256, "tape SHA-256 is not deterministic")
    require(first.sha256 != other_seed.sha256, "different exogenous seeds produced an identity alias")
    levels = [build_work_tape(20, 4, level, DEVELOPMENT_SEEDS[0]) for level in TRAFFIC_LEVELS]
    require(
        len({tape.od_and_deadline_signature() for tape in levels}) == 1,
        "traffic changed OD pairs or independent task deadline leads",
    )
    require(len({tape.release_signature() for tape in levels}) == 3, "traffic input is not observable")
    require(len({tape.sha256 for tape in levels}) == 3, "traffic tape hashes alias")
    require(
        all(task.due_step >= task.release_step for task in first.tasks),
        "task deadline precedes its own release",
    )
    net_a, tasks_a, fleet_a = first.materialize()
    net_b, tasks_b, fleet_b = repeated.materialize()
    require(net_a is not net_b and tasks_a[0] is not tasks_b[0], "arms share mutable task/network state")
    require(fleet_a[0] is not fleet_b[0], "arms share mutable physical fleet state")
    require(
        [(task.pickup, task.dropoff, task.release_step, task.due_step) for task in tasks_a]
        == [(task.pickup, task.dropoff, task.release_step, task.due_step) for task in tasks_b],
        "fresh arm materialization changed task inputs",
    )


def test_audited_allocator_rejects_adverse_invalid_pairs() -> None:
    tape = build_work_tape(SMOKE_TASKS, 2, "high", DEVELOPMENT_SEEDS[0])
    network, tasks, fleet = tape.materialize()
    current = max(task.release_step for task in tasks)

    class DuplicateDelegate:
        name = "adverse-duplicate"

        @staticmethod
        def allocate(net, idle, pending, step, speed, cache):
            return [(idle[0], pending[0]), (idle[0], pending[0])]

    audited = AuditedAllocator(DuplicateDelegate(), "adverse")
    expect_value_error(
        lambda: audited.allocate(network, fleet, tasks, current, 1.0, {}),
        "duplicate AGV/task identities in one native decision were accepted",
    )
    require(audited.calls == 1 and audited.proposed_pairs == 0, "invalid pairs entered decision telemetry")

    class StaleDelegate:
        name = "adverse-stale"

        @staticmethod
        def allocate(net, idle, pending, step, speed, cache):
            return [(idle[0], tasks[0])]

    _, other_tasks, _ = build_work_tape(SMOKE_TASKS, 2, "low", DEVELOPMENT_SEEDS[1]).materialize()
    stale = AuditedAllocator(StaleDelegate(), "adverse")
    expect_value_error(
        lambda: stale.allocate(network, fleet, other_tasks, current, 1.0, {}),
        "stale task object identity was accepted",
    )


def test_real_smoke_runs_both_policies_and_preserves_telemetry_boundaries(tmp_path) -> None:
    destination = tmp_path / "stage_i_smoke.json"
    result = main(["--development-only", "--smoke", "--out-json", str(destination)])
    require(result == 0, "real two-policy smoke returned nonzero")
    payload = json.loads(destination.read_text(encoding="utf-8"))
    rows = payload["rows"]
    require(payload["status"] == "PASS" and payload["row_count"] == 6, "smoke grid/status drift")
    require({row["policy_id"] for row in rows} == set(POLICY_IDS), "a frozen policy did not really run")
    require({row["traffic"] for row in rows} == set(TRAFFIC_LEVELS), "smoke omitted a traffic mode")
    require(payload["invalid_or_incomplete_rows"] == 0, "smoke retained an invalid/incomplete outcome")
    for row in rows:
        require(row["status"] == "COMPLETE" and row["valid"], f"invalid smoke row: {row['row_id']}")
        require(row["tasks_completed"] == SMOKE_TASKS, "smoke did not execute every foreground task")
        require(row["genuine_policy_call"] and row["policy_call_count"] > 0, "native policy was bypassed")
        require(row["policy_nonempty_call_count"] > 0, "native policy made no nonempty decision")
        require(row["makespan_seconds"] > 0 and row["punctuality_rate"] is not None, "closed KPIs missing")
        require(row["observed_agv_busy_utilization"] is not None, "supported busy KPI was discarded")
        require(row["aggregate_conflict_wait_count"] is not None, "supported conflict KPI was discarded")
        require(row["fleet_assignment_utilization"] is None, "busy steps were relabeled assignment intervals")
        require(
            row["fleet_assignment_utilization_reason"] == ASSIGNMENT_UTILIZATION_REASON,
            "assignment telemetry limitation was not explicit",
        )
        require(row["attributed_conflict_count"] is None, "aggregate waits were relabeled attributed events")
        require(
            row["attributed_conflict_reason"] == ATTRIBUTED_CONFLICT_REASON,
            "conflict attribution limitation was not explicit",
        )
        require(not row["actuation_enabled"] and not row["execution"]["external_execution"], "unsafe mode")
    json.dumps(payload, allow_nan=False)


def test_real_pair_determinism_and_incomplete_outcome_retention() -> None:
    first = run_pair(SMOKE_TASKS, 2, "high", DEVELOPMENT_SEEDS[0])
    second = run_pair(SMOKE_TASKS, 2, "high", DEVELOPMENT_SEEDS[0])
    require(first["valid"] and second["valid"], "real pair audit failed")
    require(first == second, "real paired execution is not deterministic")
    rows = first["rows"]
    require(rows[0]["work_tape_sha256"] == rows[1]["work_tape_sha256"], "arms used different tapes")
    require(rows[0]["fleet_tape_sha256"] == rows[1]["fleet_tape_sha256"], "arms used different fleets")
    require(rows[0]["execution_sha256"] == rows[1]["execution_sha256"], "execution rules differ by arm")
    require(
        rows[0]["policy_decision_sha256"] != rows[1]["policy_decision_sha256"],
        "policy decision audit did not distinguish the frozen policies",
    )

    tape = build_work_tape(SMOKE_TASKS, 2, "high", DEVELOPMENT_SEEDS[0])
    incomplete = run_case(tape, POLICY_IDS[0], max_steps=20)
    require(incomplete["status"] == "INCOMPLETE" and not incomplete["valid"], "censoring was hidden")
    require(incomplete["tasks_total"] == SMOKE_TASKS, "incomplete tasks were dropped")
    require(incomplete["makespan_seconds"] is None and incomplete["makespan_reason"], "censored makespan")
    require(incomplete["punctuality_rate"] is None and incomplete["punctuality_reason"], "censored punctuality")
    json.dumps(incomplete, allow_nan=False)


def test_pair_and_stochastic_identity_guards_reject_tampering() -> None:
    pair = run_pair(SMOKE_TASKS, 2, "medium", DEVELOPMENT_SEEDS[0])
    mismatched = deepcopy(pair["rows"])
    mismatched[1]["work_tape_sha256"] = "0" * 64
    audit = validate_pair_rows(mismatched)
    require(not audit["valid"], "mismatched paired work tapes passed")
    require("paired field differs: work_tape_sha256" in audit["reasons"], "mismatch was not localized")

    duplicate = deepcopy(pair["rows"][0])
    duplicate["row_id"] = "duplicate-row"
    reasons = validate_row_identities([*pair["rows"], duplicate])
    require(
        any("duplicate stochastic identity within cell/policy" in reason for reason in reasons),
        "duplicate exogenous identity within a cell passed",
    )
