"""Synthetic-only tests for Stage H W4 confirmation custody and paired analysis."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from tools.benchmark_stage_h1h2_dynamic_ttq import (
    BUDGET_GRID_MS,
    HARD_STRATA,
    HOLDOUT_MODES,
    ROOT,
    SCHEMA_VERSION,
    _confirmation_protocol,
    _execute_holdout_ledger,
    _holdout_analysis,
    _holdout_tasks,
    _holdout_tasks_from_plan,
    _latency_mode,
    _optional_decision_span,
    _primary_regimes,
    _task_identity,
    main,
)
from tools.stage_h_ttq_protocol import (
    ProtocolError,
    RunLedger,
    atomic_publish_json,
    canonical_sha256,
    host_environment,
    prepare_holdout_manifest,
    read_json_strict,
    verify_holdout_manifest,
)


def require(condition: bool, message: str) -> None:
    """An assertion that remains active under ``python -O``."""

    if not condition:
        raise AssertionError(message)


def synthetic_plan() -> dict[str, list[int]]:
    return {
        stratum: [900001 + 100 * stratum_index + offset for offset in range(5)]
        for stratum_index, stratum in enumerate(HARD_STRATA)
    }


def synthetic_environment() -> dict:
    return host_environment()


def synthetic_native_artifacts() -> dict:
    return {
        "reservation_core": {"path": "synthetic-reservation", "sha256": "a" * 64},
        "adaptive_traffic_core": {"path": "synthetic-shield", "sha256": "b" * 64},
        "solver_backends": {"ortools_version": "synthetic", "cp_sat": "AVAILABLE"},
    }


def intended_options(output: Path, ledger: Path) -> dict:
    return {
        "suite": "holdout",
        "mode": "full",
        "workers": 1,
        "seeds_per_stratum": 5,
        "exec_seeds_per_scale_severity": 10,
        "out_json": str(output),
        "ledger_json": str(ledger),
    }


def write_plan(path: Path, plan: dict | None = None) -> Path:
    path.write_text(json.dumps(synthetic_plan() if plan is None else plan), encoding="utf-8")
    return path


def prepare_synthetic_manifest(tmp_path: Path) -> tuple[dict, dict, Path, Path, dict, dict]:
    plan_path = write_plan(tmp_path / "plan.json")
    output = tmp_path / "result.json"
    ledger = tmp_path / "result.ledger.json"
    manifest_path = tmp_path / "manifest.json"
    plan = synthetic_plan()
    tasks = _holdout_tasks_from_plan(plan, deterministic_shuffle=True)
    protocol = _confirmation_protocol(tasks)
    options = intended_options(output, ledger)
    environment = synthetic_environment()
    custody = {"head": "a" * 40, "clean": True, "status": ""}
    manifest = prepare_holdout_manifest(
        seed_plan_path=plan_path,
        manifest_path=manifest_path,
        output_path=output,
        root=ROOT,
        strata=HARD_STRATA,
        hashed_sources=("tools/stage_h_ttq_protocol.py",),
        protocol=protocol,
        intended_options=options,
        native_artifacts=synthetic_native_artifacts(),
        custody=custody,
        environment=environment,
    )
    return (
        manifest,
        {"head": "a" * 40, "clean": True, "status": ""},
        plan_path,
        output,
        options,
        environment,
    )


def fake_row(task: dict, *, unsafe: bool = False) -> dict:
    pair = f"{task['stratum']}/{task['seed']}"
    candidate_offset = 0.0 if task["arm"] == "UOK_RH" else 1.0
    return {
        **task,
        "workload_tape_sha256": canonical_sha256({"tape": pair}),
        "workload_sha256": canonical_sha256({"workload": pair}),
        "hard_constraint_pass": not unsafe,
        "constraint_status": "PASS" if not unsafe else "FAIL",
        "constraint_violations": 0 if not unsafe else 1,
        "collisions": 0,
        "deadlocks": 0,
        "offer_window_s": 600,
        "evaluation_horizon_s": 1200,
        "offered_cohort": 10,
        "right_censored_cohort": 0,
        "completed_orders": 10,
        "weighted_tardiness_s": 100.0 + candidate_offset + (task["seed"] % 3),
        "order_exposure_seconds": 10.0,
        "residual_work_s": 2.0,
        "external_cost": 1.0,
    }


def two_pair_tasks() -> list[dict]:
    return [
        {
            "suite": "holdout",
            "stratum": HARD_STRATA[0],
            "seed": seed,
            "arm": arm,
            "protocol": protocol,
            "budget_ms": budget,
            "smoke": True,
        }
        for seed in (910001, 910002)
        for protocol in ("P1", "P2")
        for budget in BUDGET_GRID_MS[:2]
        for arm in HOLDOUT_MODES
    ]


def test_frozen_grid_family_and_h7_semantics() -> None:
    plan = synthetic_plan()
    tasks = _holdout_tasks_from_plan(plan, deterministic_shuffle=True)
    require(len(tasks) == 2000, "Full grid must contain exactly 2000 tasks")
    require(len({_task_identity(task) for task in tasks}) == 2000, "Task identities are not unique")
    require(len(_primary_regimes()) == 10, "Primary Holm family must have ten members")
    protocol = _confirmation_protocol(tasks)
    require(protocol["inference"]["family_size"] == 10, "Manifest family size drift")
    require(len(protocol["inference"]["family_members"]) == 10, "Manifest family members drift")
    require(BUDGET_GRID_MS == (0.5, 5.0, 20.0, 100.0, 500.0), "Budget grid drift")
    require(_latency_mode("H7_fixed_B_reference", "P1") == "fixed_s", "P1 fixed-B control drift")
    require(
        _latency_mode("H7_fixed_B_reference", "P2") == "fixed_s",
        "P2 fixed-B must remain a nominal reference distinct from native H7",
    )
    require(_latency_mode("H7_m0_bnb_native", "P2") == "measured_wall", "Native H7 drift")
    require(_latency_mode("H7_m0_bnb_native_zero", "P1") == "zero", "Native-zero H7 drift")
    smoke_tasks, smoke_plan = _holdout_tasks(5, True, HARD_STRATA[:1])
    require(len(smoke_tasks) == 40, "Smoke must use two budgets")
    require(
        all(seed < 61100 or seed >= 61600 for seeds in smoke_plan.values() for seed in seeds),
        "Legacy seed used",
    )
    missing = _optional_decision_span({}, 5.0)
    require(
        missing["status"] == "UNAVAILABLE" and missing["p50_ms"] is None,
        "Telemetry was synthesized",
    )


@pytest.mark.parametrize("legacy_seed", (13101, 61101, 61599, 71001, 71999, 82101, 83102))
def test_seed_plan_rejects_legacy_overlap(tmp_path: Path, legacy_seed: int) -> None:
    plan = synthetic_plan()
    plan[HARD_STRATA[0]][0] = legacy_seed
    path = write_plan(tmp_path / "plan.json", plan)
    output = tmp_path / "out.json"
    tasks = _holdout_tasks_from_plan(synthetic_plan(), deterministic_shuffle=True)
    with pytest.raises(ProtocolError, match="overlaps"):
        prepare_holdout_manifest(
            seed_plan_path=path,
            manifest_path=tmp_path / f"manifest-{legacy_seed}.json",
            output_path=output,
            root=ROOT,
            strata=HARD_STRATA,
            hashed_sources=("tools/stage_h_ttq_protocol.py",),
            protocol=_confirmation_protocol(tasks),
            intended_options=intended_options(output, tmp_path / "ledger.json"),
            native_artifacts=synthetic_native_artifacts(),
            custody={"head": "a" * 40, "clean": True},
            environment=synthetic_environment(),
        )


def test_seed_plan_rejects_alien_duplicate_and_cross_stratum_alias(tmp_path: Path) -> None:
    alien = synthetic_plan()
    alien["alien"] = alien.pop(HARD_STRATA[0])
    with pytest.raises(ProtocolError, match="exactly"):
        prepare_synthetic_manifest_with_plan(tmp_path, alien)
    duplicate = synthetic_plan()
    duplicate[HARD_STRATA[0]][1] = duplicate[HARD_STRATA[0]][0]
    with pytest.raises((ProtocolError, TypeError), match="duplicate"):
        prepare_synthetic_manifest_with_plan(tmp_path, duplicate)
    aliased = synthetic_plan()
    aliased[HARD_STRATA[1]][0] = aliased[HARD_STRATA[0]][0]
    with pytest.raises((ProtocolError, TypeError), match="aliased"):
        prepare_synthetic_manifest_with_plan(tmp_path, aliased)
    duplicate_json = tmp_path / "duplicate.json"
    duplicate_json.write_text('{"a": 1, "a": 2}', encoding="utf-8")
    with pytest.raises(ProtocolError, match="Duplicate JSON key"):
        read_json_strict(duplicate_json)


def prepare_synthetic_manifest_with_plan(tmp_path: Path, plan: dict) -> None:
    # Distinct names avoid accidentally testing overwrite behavior in this validation helper.
    name = canonical_sha256(plan)[:12]
    path = write_plan(tmp_path / f"plan-{name}.json", plan)
    output = tmp_path / f"out-{name}.json"
    tasks = _holdout_tasks_from_plan(synthetic_plan(), deterministic_shuffle=True)
    prepare_holdout_manifest(
        seed_plan_path=path,
        manifest_path=tmp_path / f"manifest-{name}.json",
        output_path=output,
        root=ROOT,
        strata=HARD_STRATA,
        hashed_sources=("tools/stage_h_ttq_protocol.py",),
        protocol=_confirmation_protocol(tasks),
        intended_options=intended_options(output, tmp_path / f"ledger-{name}.json"),
        native_artifacts=synthetic_native_artifacts(),
        custody={"head": "a" * 40, "clean": True},
        environment=synthetic_environment(),
    )


def test_full_execution_fails_closed_without_manifest(tmp_path: Path) -> None:
    for suite in ("holdout", "all"):
        output = tmp_path / f"{suite}.json"
        with pytest.raises(SystemExit):
            main(["--suite", suite, "--full", "--workers", "1", "--out-json", str(output)])
        require(not output.exists(), "Guard created an executable result")


@pytest.mark.parametrize("role", ("result", "manifest", "seed_plan", "below_ledger", "below_lock"))
def test_full_rejects_conflicting_paths_before_writing(tmp_path: Path, role: str, capsys) -> None:
    ledger = tmp_path / "run.ledger"
    lock = tmp_path / "run.ledger.lock"
    result = {
        "result": lock,
        "below_ledger": ledger / "result.json",
        "below_lock": lock / "result.json",
    }.get(role, tmp_path / "result.json")
    manifest = lock if role == "manifest" else tmp_path / "manifest.json"
    plan = lock if role == "seed_plan" else tmp_path / "plan.json"
    with pytest.raises(SystemExit):
        main([
            "--suite", "holdout", "--full", "--workers", "1", "--out-json", str(result),
            "--ledger-json", str(ledger), "--prepare-holdout", str(manifest), "--seed-plan", str(plan),
        ])
    require("must use distinct, non-nested file paths" in capsys.readouterr().err, "Expected a file-path diagnostic")
    require(not list(tmp_path.iterdir()), "Invalid path roles wrote to disk")


def test_manifest_only_tamper_and_expected_content(tmp_path: Path) -> None:
    manifest, custody, plan_path, output, options, environment = prepare_synthetic_manifest(
        tmp_path
    )
    manifest_path = tmp_path / "manifest.json"
    require(manifest["protocol"]["task_count"] == 2000, "Manifest task count drift")
    require(manifest["schema_version"].endswith("/2"), "Manifest schema drift")
    require(SCHEMA_VERSION.endswith("/2"), "Result schema drift")
    require(not output.exists(), "Prepare materialized a result")
    with pytest.raises(ProtocolError, match="refusing overwrite"):
        prepare_synthetic_manifest(tmp_path)
    verified = verify_holdout_manifest(
        seed_plan_path=plan_path,
        manifest_path=manifest_path,
        output_path=output,
        root=ROOT,
        strata=HARD_STRATA,
        hashed_sources=("tools/stage_h_ttq_protocol.py",),
        expected_protocol=manifest["protocol"],
        intended_options=options,
        native_artifacts=synthetic_native_artifacts(),
        quiet_host_confirmation=environment["host_fingerprint"],
        custody=custody,
        environment=environment,
    )
    require(verified["manifest_sha256"] == manifest["manifest_sha256"], "Verified digest mismatch")
    with pytest.raises(ProtocolError, match="arguments"):
        verify_holdout_manifest(
            seed_plan_path=plan_path,
            manifest_path=manifest_path,
            output_path=output,
            root=ROOT,
            strata=HARD_STRATA,
            hashed_sources=("tools/stage_h_ttq_protocol.py",),
            expected_protocol=manifest["protocol"],
            intended_options={**options, "workers": 2},
            native_artifacts=synthetic_native_artifacts(),
            quiet_host_confirmation=environment["host_fingerprint"],
            custody=custody,
            environment=environment,
        )
    changed = dict(manifest)
    changed["budget_note"] = "tampered"
    manifest_path.chmod(stat.S_IWRITE)
    manifest_path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ProtocolError, match="digest mismatch"):
        verify_holdout_manifest(
            seed_plan_path=plan_path,
            manifest_path=manifest_path,
            output_path=output,
            root=ROOT,
            strata=HARD_STRATA,
            hashed_sources=("tools/stage_h_ttq_protocol.py",),
            expected_protocol=manifest["protocol"],
            intended_options=options,
            native_artifacts=synthetic_native_artifacts(),
            quiet_host_confirmation=environment["host_fingerprint"],
            custody=custody,
            environment=environment,
        )


def test_checkpoint_resume_preserves_failures_and_locks(tmp_path: Path) -> None:
    tasks = two_pair_tasks()[:2]
    environment = {"host": "synthetic", "versions": {"python": "test"}}
    manifest_hash = "b" * 64
    ledger_path = tmp_path / "ledger.json"
    calls = {"first": 0, "resume": 0}

    def failing_worker(task: dict) -> dict:
        calls["first"] += 1
        if task["arm"] == next(iter(HOLDOUT_MODES)):
            return fake_row(task)
        raise RuntimeError("synthetic failure")

    with pytest.raises(ProtocolError, match="failures"):
        _execute_holdout_ledger(
            tasks,
            ledger_path=ledger_path,
            manifest_sha256=manifest_hash,
            environment=environment,
            resume=False,
            worker=failing_worker,
        )
    retained = read_json_strict(ledger_path)
    require(len(retained["records"]) == 2, "Failure/success checkpoints were not retained")

    def successful_worker(task: dict) -> dict:
        calls["resume"] += 1
        return fake_row(task)

    with pytest.raises(ProtocolError, match="failures"):
        _execute_holdout_ledger(
            tasks,
            ledger_path=ledger_path,
            manifest_sha256=manifest_hash,
            environment=environment,
            resume=True,
            worker=successful_worker,
        )
    require(calls["resume"] == 0, "Resume reran a durable failure or success")
    finished = read_json_strict(ledger_path)
    require(finished["complete"] is False, "Failed confirmation was marked complete")
    require(len(finished["segments"]) == 2, "Resume segment missing")
    statuses = [record["status"] for record in finished["records"].values()]
    require(statuses == ["success", "failure"], "Durable failure was selectively rerun")
    require(
        any(len(record["attempts"]) == 1 for record in finished["records"].values()),
        "Prior failure metadata was discarded",
    )

    locked_path = tmp_path / "locked.json"
    first = RunLedger(
        locked_path,
        manifest_sha256=manifest_hash,
        environment=environment,
        tasks=tasks,
        identity=_task_identity,
    )
    second = RunLedger(
        locked_path,
        manifest_sha256=manifest_hash,
        environment=environment,
        tasks=tasks,
        identity=_task_identity,
    )
    with first:
        with pytest.raises(ProtocolError, match="Another writer"):
            second.__enter__()


def test_identity_missing_duplicate_tape_alias_and_safety() -> None:
    tasks = two_pair_tasks()
    rows = [fake_row(task) for task in tasks]
    pairwise, regime_map = _holdout_analysis(rows, tasks)
    primary = [
        comparison for comparison in pairwise.values() if comparison["comparison_role"] == "PRIMARY"
    ]
    require(len(primary) == 4, "Smoke should exercise two budgets in both protocols")
    require(
        all(comparison["holm_family_size"] == 4 for comparison in primary), "Smoke family drift"
    )
    require(regime_map, "Regime map missing")
    with pytest.raises(ProtocolError, match="Missing or alien"):
        _holdout_analysis(rows[:-1], tasks)
    with pytest.raises(ProtocolError, match="Duplicate"):
        _holdout_analysis([*rows[:-1], rows[-2]], tasks)
    missing_tape = [dict(row) for row in rows]
    missing_tape[0]["workload_tape_sha256"] = None
    with pytest.raises(ProtocolError, match="Missing workload/tape"):
        _holdout_analysis(missing_tape, tasks)
    aliased = [dict(row) for row in rows]
    other_pair = next(row for row in aliased if row["seed"] == 910002)
    other_pair["workload_tape_sha256"] = aliased[0]["workload_tape_sha256"]
    other_pair["workload_sha256"] = aliased[0]["workload_sha256"]
    with pytest.raises(ProtocolError, match="Aliased|mismatched|aliased"):
        _holdout_analysis(aliased, tasks)

    unsafe_rows = [dict(row) for row in rows]
    candidate_id = _task_identity(
        next(
            task
            for task in tasks
            if task["arm"] == "UOK_RH"
            and task["protocol"] == "P1"
            and task["budget_ms"] == 0.5
            and task["seed"] == 910001
        )
    )
    candidate = next(row for row in unsafe_rows if _task_identity(row) == candidate_id)
    candidate["hard_constraint_pass"] = False
    candidate["constraint_status"] = "FAIL"
    candidate["constraint_violations"] = 1
    pairwise, _ = _holdout_analysis(unsafe_rows, tasks)
    comparison = pairwise["UOK_RH__vs__H7_fixed_B_reference__P1__0.5"]
    require(comparison["anchor_only_safe"] == 1, "Safety-first loss not recorded")
    require(comparison["losses"] == 1, "Unsafe candidate did not lose before quality")
    require(
        comparison["weighted_tardiness_conditional_both_safe"]["n_pairs"] == 1,
        "Unsafe pair leaked into conditional quality endpoint",
    )
    anchor_id = _task_identity(
        next(
            task
            for task in tasks
            if task["arm"] == "H7_fixed_B_reference"
            and task["protocol"] == "P1"
            and task["budget_ms"] == 0.5
            and task["seed"] == 910001
        )
    )
    anchor = next(row for row in unsafe_rows if _task_identity(row) == anchor_id)
    anchor["hard_constraint_pass"] = False
    anchor["constraint_status"] = "FAIL"
    anchor["constraint_violations"] = 1
    pairwise, _ = _holdout_analysis(unsafe_rows, tasks)
    comparison = pairwise["UOK_RH__vs__H7_fixed_B_reference__P1__0.5"]
    require(comparison["both_unsafe"] == 1, "Both-unsafe safety accounting missing")
    require(
        comparison["weighted_tardiness_conditional_both_safe"]["inferential_quality_claim"]
        is False,
        "Quality claim leaked",
    )


def test_ledger_rejects_environment_switch_and_tampered_identity(tmp_path: Path) -> None:
    tasks = two_pair_tasks()[:1]
    path = tmp_path / "ledger.json"
    ledger = RunLedger(
        path,
        manifest_sha256="c" * 64,
        environment={"host": "one"},
        tasks=tasks,
        identity=_task_identity,
    )
    with ledger:
        ledger.record_success(tasks[0], fake_row(tasks[0]))
    switched = RunLedger(
        path,
        manifest_sha256="c" * 64,
        environment={"host": "two"},
        tasks=tasks,
        identity=_task_identity,
    )
    switched.request_resume()
    with pytest.raises(ProtocolError, match="host_environment_sha256"):
        switched.__enter__()
    payload = read_json_strict(path)
    next(iter(payload["records"].values()))["task_sha256"] = "0" * 64
    path.write_text(json.dumps(payload), encoding="utf-8")
    tampered = RunLedger(
        path,
        manifest_sha256="c" * 64,
        environment={"host": "one"},
        tasks=tasks,
        identity=_task_identity,
    )
    tampered.request_resume()
    with pytest.raises(ProtocolError, match="identity/SHA"):
        tampered.__enter__()



def test_completed_ledger_finalization_resume_and_no_replace(tmp_path: Path) -> None:
    tasks = two_pair_tasks()[:2]
    ledger_path = tmp_path / "ledger.json"
    output = tmp_path / "result.json"
    environment = {"host": "synthetic"}
    _execute_holdout_ledger(
        tasks,
        ledger_path=ledger_path,
        manifest_sha256="d" * 64,
        environment=environment,
        resume=False,
        worker=fake_row,
    )
    require(read_json_strict(ledger_path)["complete"] is True, "Setup ledger incomplete")
    calls = {"count": 0}

    def forbidden_worker(task: dict) -> dict:
        calls["count"] += 1
        raise AssertionError("Finalization resumed a simulation")

    rows = _execute_holdout_ledger(
        tasks,
        ledger_path=ledger_path,
        manifest_sha256="d" * 64,
        environment=environment,
        resume=True,
        worker=forbidden_worker,
    )
    require(len(rows) == 2 and calls["count"] == 0, "Finalization was not simulation-free")
    atomic_publish_json(output, {"rows": rows})
    original = output.read_bytes()
    with pytest.raises(ProtocolError, match="refusing overwrite"):
        atomic_publish_json(output, {"rows": []})
    require(output.read_bytes() == original, "Finalized output was overwritten")

    inconsistent = read_json_strict(ledger_path)
    inconsistent["records"].pop(_task_identity(tasks[0]))
    ledger_path.write_text(json.dumps(inconsistent), encoding="utf-8")
    with pytest.raises(ProtocolError, match="Complete ledger must contain every successful task"):
        _execute_holdout_ledger(
            tasks,
            ledger_path=ledger_path,
            manifest_sha256="d" * 64,
            environment=environment,
            resume=True,
            worker=forbidden_worker,
        )
    require(calls["count"] == 0, "Inconsistent complete ledger triggered a simulation")


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("hard_constraint_pass", 1),
        ("collisions", True),
        ("deadlocks", 1.5),
        ("offered_cohort", -1),
        ("right_censored_cohort", None),
        ("completed_orders", 10.0),
        ("constraint_violations", -1),
        ("offer_window_s", 601),
        ("evaluation_horizon_s", float("nan")),
        ("weighted_tardiness_s", float("nan")),
    ),
)
def test_inference_rejects_malformed_schema_before_statistics(field: str, value: object) -> None:
    tasks = two_pair_tasks()
    rows = [fake_row(task) for task in tasks]
    rows[0][field] = value
    with pytest.raises(ProtocolError):
        _holdout_analysis(rows, tasks)


def test_inference_rejects_missing_censor_status_conservation_and_denominator() -> None:
    tasks = two_pair_tasks()
    rows = [fake_row(task) for task in tasks]
    rows[0].pop("right_censored_cohort")
    with pytest.raises(ProtocolError, match="right_censored_cohort"):
        _holdout_analysis(rows, tasks)
    for status, hard_pass, violations in (("PASS", False, 0), ("FAIL", False, 0), ("PASS", True, 1)):
        rows = [fake_row(task) for task in tasks]
        rows[0].update(
            constraint_status=status,
            hard_constraint_pass=hard_pass,
            constraint_violations=violations,
        )
        with pytest.raises(ProtocolError, match="inconsistent"):
            _holdout_analysis(rows, tasks)
    rows = [fake_row(task) for task in tasks]
    rows[0]["right_censored_cohort"] = 1
    with pytest.raises(ProtocolError, match="conservation"):
        _holdout_analysis(rows, tasks)
    rows = [fake_row(task) for task in tasks]
    rows[0].update(offered_cohort=11, completed_orders=11)
    with pytest.raises(ProtocolError, match="denominator"):
        _holdout_analysis(rows, tasks)


def test_repeated_workload_requires_distinct_tape_and_is_reported() -> None:
    tasks = two_pair_tasks()
    rows = [fake_row(task) for task in tasks]
    first_workload = rows[0]["workload_sha256"]
    for row in rows:
        if row["seed"] == 910002:
            row["workload_sha256"] = first_workload
    pairwise, _ = _holdout_analysis(rows, tasks)
    primary = next(row for row in pairwise.values() if row["comparison_role"] == "PRIMARY")
    require(
        primary["workload_alias_guard"]["status"]
        == "REPEATED_WORKLOAD_DISTINCT_CAUSAL_TAPES",
        "Workload-only alias was not distinguished from a causal-tape alias",
    )
    first_tape = rows[0]["workload_tape_sha256"]
    for row in rows:
        if row["seed"] == 910002:
            row["workload_tape_sha256"] = first_tape
    with pytest.raises(ProtocolError, match="aliased across independent"):
        _holdout_analysis(rows, tasks)
