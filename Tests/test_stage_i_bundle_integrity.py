"""Adversarial offline/trusted integrity checks for Stage-I work/delay bundles."""
from __future__ import annotations

import copy
import json

import pytest

import tools.benchmark_stage_i_work_delay as study
from Tests.test_stage_i_work_delay import _executor, require


def _bundle(monkeypatch, mode: str = "pilot", **controls):
    monkeypatch.setattr(study, "validate_case", lambda case: None)
    return study.run_study(
        mode, executor=_executor([], **controls), provenance={"test": "fixed"},
    )


def _replace_summary(report, raw, case) -> None:
    task = next(task for task in report["plan"] if task["row_id"] == case["study_row_id"])
    summary = study._summarize(case, task)
    report["rows"] = [summary if row["row_id"] == case["study_row_id"] else row
                      for row in report["rows"]]
    by_case = {row["study_row_id"]: row for row in raw["cases"]}
    by_summary = {row["row_id"]: row for row in report["rows"]}
    report["paired_comparisons"] = study._comparisons(report["plan"], by_case, by_summary)
    report["cluster_uncertainty"] = study._uncertainties(report["paired_comparisons"], report["mode"])


def test_coherent_second_epoch_513_cannot_falsify_top_level_accounting(monkeypatch) -> None:
    report, raw = _bundle(monkeypatch)
    row_id = study._row_id("DEV-peak-1", "uok_rh_k12", 1.0)
    case = next(case for case in raw["cases"] if case["study_row_id"] == row_id)
    second = copy.deepcopy(case["event"]["trace"]["decision_epochs"][0])
    second["epoch_id"] = 2
    second["score_terms"]["uok_evals_used"] = 513
    case["event"]["trace"]["decision_epochs"].append(second)
    _replace_summary(report, raw, case)
    row = next(row for row in report["rows"] if row["row_id"] == row_id)
    require(row["solver_work"]["uok_per_epoch_max_evals_used"] == 513, "Second-epoch work was not retained")
    require(row["evidence_valid"] is False and row["diagnostic_limitations"], "Over-budget row lost its diagnostic")
    require(report["accounting_invalid_row_count"] == 0, "Adversarial top-level accounting was not falsified")
    require(report["evidence_valid"] is True and report["status"] == "valid", "Adversarial status was not falsified")
    with pytest.raises(study.EvidenceError, match="accounting_invalid_row_count"):
        study.validate_bundle(report, raw)

    # Honest retention of the same invalid accounting is structurally acceptable,
    # but remains invalid evidence rather than being silently certified.
    report["accounting_invalid_row_count"] = 1
    report["evidence_valid"] = False
    report["status"] = "invalid"
    study.validate_bundle(report, raw)


@pytest.mark.parametrize("key,value", [
    ("worker_count", 2), ("planned_row_count", 9), ("executed_row_count", 7),
    ("valid_row_count", 7), ("invalid_row_count", 1),
    ("accounting_invalid_row_count", 1), ("open_row_count", 1),
    ("closed_row_count", 7), ("raw_case_count", 7),
])
def test_every_top_level_count_is_recomputed(monkeypatch, key: str, value: int) -> None:
    report, raw = _bundle(monkeypatch)
    report[key] = value
    with pytest.raises(study.EvidenceError, match="recomputed count"):
        study.validate_bundle(report, raw)


def test_raw_count_status_and_type_strict_evidence_flags(monkeypatch) -> None:
    report, raw = _bundle(monkeypatch)
    raw["raw_case_count"] = 7
    with pytest.raises(study.EvidenceError, match="raw case count"):
        study.validate_bundle(report, raw)
    report, raw = _bundle(monkeypatch)
    report["evidence_valid"] = 1
    with pytest.raises(study.EvidenceError, match="evidence status"):
        study.validate_bundle(report, raw)
    report["evidence_valid"] = True
    report["status"] = "valid_open"
    with pytest.raises(study.EvidenceError, match="evidence status"):
        study.validate_bundle(report, raw)


@pytest.mark.parametrize("location", ["report", "raw", "row"])
def test_actuation_flags_fail_closed(monkeypatch, location: str) -> None:
    report, raw = _bundle(monkeypatch)
    if location == "report":
        report["physical_actuation_enabled"] = True
    elif location == "raw":
        raw["physical_actuation_enabled"] = True
    else:
        raw["cases"][0]["row"]["effective_flags"]["physical_actuation_enabled"] = True
    with pytest.raises(study.EvidenceError, match="actuation|effective flags"):
        study.validate_bundle(report, raw)


def test_unknown_flags_and_typed_identities_and_config_fail_closed(monkeypatch) -> None:
    report, raw = _bundle(monkeypatch)
    raw["cases"][0]["row"]["effective_flags"]["unknown_flag"] = False
    with pytest.raises(study.EvidenceError, match="unknown"):
        study.validate_bundle(report, raw)

    report, raw = _bundle(monkeypatch)
    raw["cases"][0]["row"]["repeat"] = False
    with pytest.raises(study.EvidenceError, match="Raw repeat"):
        study.validate_bundle(report, raw)

    report, raw = _bundle(monkeypatch)
    config = next(row["uok_config"] for row in report["plan"] if row["uok_config"] is not None)
    config["max_evals"] = True
    with pytest.raises(study.EvidenceError, match="plan|binding"):
        study.validate_bundle(report, raw)

    report, raw = _bundle(monkeypatch)
    raw["mode"] = "full-grid"
    with pytest.raises(study.EvidenceError, match="plan|binding"):
        study.validate_bundle(report, raw)


@pytest.mark.parametrize("source", ["summary", "raw"])
@pytest.mark.parametrize("mutation", ["missing", "duplicate"])
def test_missing_and_duplicate_identities_fail_closed(monkeypatch, source: str, mutation: str) -> None:
    report, raw = _bundle(monkeypatch)
    rows = report["rows"] if source == "summary" else raw["cases"]
    if mutation == "missing":
        rows.pop()
    else:
        rows[1] = copy.deepcopy(rows[0])
    with pytest.raises(study.EvidenceError, match="missing|duplicate|identities"):
        study.validate_bundle(report, raw)


def test_retained_execution_failure_has_consistent_invalid_status(monkeypatch) -> None:
    report, raw = _bundle(
        monkeypatch, fail=("strong_decoupled", None, 0.0),
    )
    require(report["executed_row_count"] == 8 and report["invalid_row_count"] == 1,
            "Retained failure counts drifted")
    require(report["evidence_valid"] is False and report["status"] == "invalid",
            "Retained failure was certified")
    study.validate_bundle(report, raw)


@pytest.mark.parametrize("mode,expected_rows", [("pilot", 8), ("full-grid", 40)])
def test_json_roundtrip_both_modes(monkeypatch, mode: str, expected_rows: int) -> None:
    report, raw = _bundle(monkeypatch, mode)
    decoded = [json.loads(json.dumps(value, allow_nan=False)) for value in (report, raw)]
    require(len(decoded[0]["rows"]) == len(decoded[1]["cases"]) == expected_rows,
            "JSON round-trip cardinality drifted")
    study.validate_bundle(*decoded)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_values_fail_closed(monkeypatch, value: float) -> None:
    report, raw = _bundle(monkeypatch)
    report["rows"][0]["completion_coverage"] = value
    with pytest.raises(ValueError, match="Out of range"):
        study.validate_bundle(report, raw)


def test_alien_raw_runtime_hash_fails_offline_binding(monkeypatch) -> None:
    report, raw = _bundle(monkeypatch)
    raw["runtime_identity_sha256"] = "0" * 64
    with pytest.raises(study.EvidenceError, match="provenance/runtime binding"):
        study.validate_bundle(report, raw)


def test_external_runtime_identity_distinguishes_structural_and_trusted_checks(monkeypatch) -> None:
    monkeypatch.setattr(study, "validate_case", lambda case: None)
    provenance = study.study_provenance()
    report, raw = study.run_study(
        "pilot", executor=_executor([]), provenance=provenance,
    )
    trusted = copy.deepcopy(provenance["runtime"])
    study.validate_bundle(report, raw, expected_runtime_identity=trusted)

    alien = copy.deepcopy(report["provenance"]["runtime"])
    alien["python"]["version_text"] = "alien-runtime"
    behavior_keys = ("source", "scenario", "native", "python", "dependencies", "settings")
    alien["deterministic_behavior_sha256"] = study._fingerprint(
        {key: alien[key] for key in behavior_keys},
    )
    alien["identity_sha256"] = study._fingerprint(
        {key: value for key, value in alien.items() if key != "identity_sha256"},
    )
    report["provenance"]["runtime"] = alien
    raw["runtime_identity_sha256"] = study._fingerprint(report["provenance"])
    study.validate_bundle(report, raw)  # Structural consistency is not runtime authentication.
    with pytest.raises(study.EvidenceError, match="externally trusted"):
        study.validate_bundle(report, raw, expected_runtime_identity=trusted)
