"""Stage-I v2 checkpoint identity, tamper refusal, and stable resume tests."""
from __future__ import annotations

import copy
import json
from hashlib import sha256

import pytest

import tools.benchmark_h4_policy_matrix as cli
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _arguments(output) -> list[str]:
    return [
        "--suite", "d2", "--bound-tapes", "--development-only", "--pilot",
        "--out-json", str(output),
    ]


@pytest.fixture
def completed_run(tmp_path, monkeypatch, capsys):
    calls = {"executed": 0}

    def fake_run(mode, *, prior_cases=(), on_case=None, **kwargs):
        tasks = cli.d2_bound_plan(mode)
        cases = list(prior_cases)
        for task in tasks[len(cases):]:
            identity = {key: task[key] for key in (
                "case_id", "tape_id", "workload", "resource_label", "policy",
                "repeat", "row_id", "triple_id",
            )}
            row = {
                "development_only": True, **identity, "status": "valid",
                "evidence_valid": True, "failure_reason": None,
                "completion_status": "closed",
            }
            event = {
                "development_only": True, **identity, "status": "valid",
                "failure_reason": None,
            }
            cases.append({"row": row, "event": event})
            calls["executed"] += 1
            if on_case is not None:
                on_case(cases[-1])
        return {
            "development_only": True, "suite": "d2", "mode": mode,
            "status": "valid", "evidence_valid": True,
            "rows": [case["row"] for case in cases],
        }, {}

    monkeypatch.setattr(cli, "run_d2_bound", fake_run)
    monkeypatch.setattr(cli, "validate_case", lambda case: None)
    output = tmp_path / "pilot.json"
    argv = _arguments(output)
    require(cli.main(argv) == 0, "valid fake checkpoint creation failed")
    summary = json.loads(capsys.readouterr().out)
    require(calls["executed"] == 6 and summary["resumed_row_count"] == 0,
            "fixture did not persist exactly six rows")
    return output, argv, calls


def _resume(argv, capsys):
    code = cli.main([*argv, "--resume"])
    return code, json.loads(capsys.readouterr().out)


def test_identity_binds_actual_content_scenario_runtime_and_git() -> None:
    identity = cli._d2_runtime_identity()
    files = identity["source"]["files"]
    required = {
        "amr_sched/algorithms/deta.py",
        "amr_sched/algorithms/rolling_exact_repair.py",
        "amr_sched/algorithms/uok_rh.py",
        "amr_sched/algorithms/unified_opt_kernel.py",
        "amr_sched/unified_runtime/physical_9part_runtime.py",
        "amr_sched/unified_runtime/rf_mars_engine.py",
        "tools/benchmark_h4_policy_matrix.py",
    }
    require(required <= set(files), "actual algorithm/driver dependencies are not fingerprinted")
    deta = "amr_sched/algorithms/deta.py"
    require(files[deta] == sha256((cli.ROOT / deta).read_bytes()).hexdigest(),
            "source identity used Git metadata instead of actual uncommitted content")
    require(all(not name.startswith("Tests/") and "__pycache__" not in name for name in files),
            "unrelated tests/cache files entered the behavior bundle")
    scenario = load_scenario("Workshop-F-100v2").to_dict()
    require(identity["scenario"]["canonical_scenario_sha256"] == cli._fingerprint(scenario)
            and identity["scenario"]["canonical_runtime_bundle_sha256"]
            == cli._fingerprint(scenario["runtime_bundle"]),
            "loaded scenario/canonical runtime bundle digest is wrong")
    require(identity["settings"]["engine"]["physical_actuation_enabled"] is False
            and identity["settings"]["engine"]["worker_count"] == 1,
            "runtime settings lost their safety/single-worker binding")
    require(identity["dependencies"].get("numpy"), "effective NumPy dependency version is absent")
    native = identity["native"]
    if native["reservation_backend"] == "native":
        require(len(native["binaries"]["reservation_core"]["content_sha256"]) == 64,
                "effective native reservation binary is not hashed")
    git = identity["git"]
    require(len(git["commit"]) in {40, 64} and len(git["tree"]) in {40, 64}
            and git["local_changes_limited_to_behavior_inputs"],
            "full Git source identity/local-change disclosure is absent")
    serialized = json.dumps(identity, sort_keys=True)
    require(str(cli.ROOT) not in serialized and "AMR_RESERVATION_CORE_PATH" not in serialized,
            "host paths or environment secrets leaked into checkpoint identity")
    require(identity == cli._d2_runtime_identity(), "unchanged runtime identity is not deterministic")


def test_changed_inputs_fail_and_unchanged_resume_does_not_rerun(
    completed_run, monkeypatch, capsys,
) -> None:
    _, argv, calls = completed_run
    original_hash = cli._file_sha256

    def changed_hash(target):
        def wrapped(path):
            if path.name == target:
                return "0" * 64
            return original_hash(path)
        return wrapped

    original_scenario = cli.d2_scenario_identity
    original_native = cli._native_identity
    original_python = cli._python_identity
    original_dependencies = cli._dependency_versions
    original_settings = cli.d2_runtime_settings

    def changed_native():
        value = copy.deepcopy(original_native())
        if value["binaries"]:
            value["binaries"]["reservation_core"]["content_sha256"] = "0" * 64
        else:
            value["reservation_backend"] = "tampered"
        return value

    def changed_dict(original, key):
        def wrapped(*args):
            value = copy.deepcopy(original(*args))
            value[key] = "tampered"
            return value
        return wrapped

    attempts = (
        ("_file_sha256", changed_hash("physical_projection.py")),
        ("_file_sha256", changed_hash("deta.py")),
        ("d2_scenario_identity", changed_dict(original_scenario, "canonical_scenario_sha256")),
        ("_native_identity", changed_native),
        ("_python_identity", changed_dict(original_python, "version_text")),
        ("_dependency_versions", lambda files: {**original_dependencies(files), "numpy": "tampered"}),
        ("d2_runtime_settings", changed_dict(original_settings, "schema_version")),
    )
    originals = {name: getattr(cli, name) for name, _ in attempts}
    for name, replacement in attempts:
        monkeypatch.setattr(cli, name, replacement)
        code, failure = _resume(argv, capsys)
        require(code == 2 and not failure["evidence_valid"]
                and "runtime_identity differs" in failure["reason"],
                f"changed {name} was not refused fail-closed")
        monkeypatch.setattr(cli, name, originals[name])
    code, resumed = _resume(argv, capsys)
    require(code == 0 and resumed["evidence_valid"] and resumed["resumed_row_count"] == 6
            and calls["executed"] == 6, "unchanged resume reran or rejected its completed prefix")


def test_old_missing_checkpoint_and_identity_inputs_fail_closed(
    completed_run, tmp_path, capsys,
) -> None:
    output, argv, _ = completed_run
    missing = tmp_path / "missing.json"
    code, failure = _resume(_arguments(missing), capsys)
    require(code == 2 and "missing" in failure["reason"], "missing checkpoint was auto-created")
    checkpoint_path = output.with_name("pilot.checkpoint.json")
    original = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    for kind in ("old-schema", "missing-runtime", "missing-scenario"):
        checkpoint = copy.deepcopy(original)
        if kind == "old-schema":
            checkpoint["schema_version"] = "stage-i3-d2-bound-checkpoint/2"
        elif kind == "missing-runtime":
            checkpoint.pop("runtime_identity")
        else:
            checkpoint["runtime_identity"].pop("scenario")
        cli._atomic_json(checkpoint_path, checkpoint)
        code, failure = _resume(argv, capsys)
        require(code == 2 and not failure["evidence_valid"]
                and ("schema differs" in failure["reason"] or "differs" in failure["reason"]),
                f"{kind} checkpoint input was accepted")
    cli._atomic_json(checkpoint_path, original)


def test_corrupt_artifacts_and_unstable_paths_fail_closed(completed_run, capsys) -> None:
    output, argv, _ = completed_run
    row_dir = output.with_name("pilot.rows")
    checkpoint_path = output.with_name("pilot.checkpoint.json")
    tasks = cli.d2_bound_plan("pilot")
    row_path, event_path = cli._case_paths(row_dir, 0, tasks[0]["row_id"])
    row_bytes, event_bytes = row_path.read_bytes(), event_path.read_bytes()
    checkpoint_bytes = checkpoint_path.read_bytes()
    for path in (row_path, event_path):
        original = path.read_bytes()
        value = json.loads(original)
        value["tampered"] = True
        path.write_text(json.dumps(value), encoding="utf-8")
        code, failure = _resume(argv, capsys)
        require(code == 2 and "hash differs" in failure["reason"],
                f"corrupt {path.suffix} artifact was accepted")
        path.write_bytes(original)
    checkpoint = json.loads(checkpoint_bytes)
    first = checkpoint["records"][tasks[0]["row_id"]]
    first["row_file"] = str(row_path.resolve())
    cli._atomic_json(checkpoint_path, checkpoint)
    code, failure = _resume(argv, capsys)
    require(code == 2 and "task/file binding differs" in failure["reason"],
            "absolute/unstable row path was accepted")
    checkpoint_path.write_bytes(checkpoint_bytes)
    extra = row_dir / "unexpected.row.json"
    extra.write_text("{}", encoding="utf-8")
    code, failure = _resume(argv, capsys)
    require(code == 2 and "unexpected artifacts" in failure["reason"],
            "mixed-run artifact inventory was accepted")
    extra.unlink()
    row_path.unlink()
    code, failure = _resume(argv, capsys)
    require(code == 2 and "path is unstable" in failure["reason"],
            "missing row artifact was accepted")
    row_path.write_bytes(row_bytes)
    event_path.write_bytes(event_bytes)
    checkpoint_path.write_bytes(checkpoint_bytes)
