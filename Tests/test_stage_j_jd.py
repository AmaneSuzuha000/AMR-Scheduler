"""Synthetic deterministic Stage J+ J-D statistical gate tests."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import amr_sched.stage_j.complementarity as complementarity
import tools.stage_j.run_stage_j_jd as jd
from amr_sched.stage_j.complementarity import (
    EXPERT_ORDER,
    NATIVE_PARITY_KEYS,
    Instance,
    fit_selectors,
    predict_instance,
)
from amr_sched.stage_j.complementarity import (
    analyze as analyze_gate,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def instance(seed: int, topology: str, features: list[float], losses: list[float], *, fold: int | None = None,
             failures: list[float] | None = None, churn: list[float] | None = None) -> Instance:
    n = len(EXPERT_ORDER)
    values = np.array(losses + [1000.0] * (n - len(losses)), dtype=float)
    modes = {mode: values.copy() for mode in ("unified_change_budget", "unified_freeze_window")}
    mode_failures = {mode: np.zeros(n) for mode in modes}
    return Instance(seed, topology, np.array(features, dtype=float), values,
                    np.array(failures or [0.0] * n), np.array(churn or [0.0] * n), np.zeros(n),
                    modes, mode_failures, (seed - 91001) % 5 if fold is None else fold)


def row(seed: int, topology: str, expert: str, mode: str, loss: float, *, status: str = "OK",
        features: list[float] | None = None, failure: bool = False, churn: float = 0.0) -> dict:
    return {"seed": seed, "topology": topology, "expert": expert, "mode": mode, "status": status,
            "net_obj": loss + 1.0, "compute_cost": 1.0, "proposal_commit_wall_ms_total": 0.0,
            "construction_wall_ms": 0.0, "churn": churn, "terminated": not failure, "truncated": False,
            "task_comp": 1.0, "prod_comp": 1.0, "audit_passed": not failure,
            "initial_obs_features": dict(zip(("n_released_tasks", "n_visible_urgent", "mean_visible_due_slack", "mean_visible_free_flow_dist"), features or [seed - 91000, 0.0, 0.0, 0.0])),
            "scenario_sha": f"scenario:{seed}:{topology}", "initial_obs_sha256": f"obs:{seed}:{topology}",
            "native_wrapper_parity": dict.fromkeys(NATIVE_PARITY_KEYS, True) if mode == "native" else {},
            "checkpoint_provenance": [] if expert == "rule_v10" else [{"sha256": "a" * 64, "path": "model.npz"}],
            "pt_load_count": 0, "backend": "numpy", "use_rust": True, "control_stats": {"conservative_bound_violations": 0}}


def full_rows(loss_fn, *, timeout: bool = False, failure_fn=None) -> list[dict]:
    rows = []
    for mode in ("native", "unified_change_budget", "unified_freeze_window"):
        for seed in range(91001, 91021) if mode == "native" else range(91001, 91007):
            for topology in ("ring", "grid", "workshop"):
                for index, expert in enumerate(EXPERT_ORDER):
                    loss = float(loss_fn(seed, topology, index, mode))
                    failure = bool(failure_fn(seed, topology, index, mode)) if failure_fn else False
                    rows.append(row(seed, topology, expert, mode, loss, status="TIMEOUT" if timeout and seed == 91001 and index == 0 else "OK", failure=failure))
    return rows



TEST_INPUT_SHA256 = "b" * 64


def zero_timing(instances: list[Instance]) -> dict[tuple[str, int], dict[str, float]]:
    return {(i.topology, i.seed): {"knn_ms": 0.0, "topology_lookup_ms": 0.0} for i in instances}


def synthetic_timing_evidence(rows: list[dict], *, knn_ns: int = 0, topology_ns: int = 0) -> dict:
    instances, errors = complementarity.prepare_instances(rows)
    require(not errors and len(instances) == 60, "timing fixture requires complete synthetic rows")
    models = {fold: fit_selectors([i for i in instances if i.fold != fold]) for fold in range(5)}
    references = {(item["topology"], item["seed"]): item for item in rows
                  if item["expert"] == EXPERT_ORDER[0] and item["mode"] == "native"}
    records = []
    for item in instances:
        reference = references[(item.topology, item.seed)]
        model = models[item.fold]
        prediction = predict_instance(model, item)
        records.append({
            "seed": item.seed, "topology": item.topology, "fold": item.fold, "raw_tick": 0,
            "scenario_version": "v3", "scenario_sha": reference["scenario_sha"], "scenario_sha_matched": True,
            "initial_obs_sha256": reference["initial_obs_sha256"], "initial_obs_sha_matched": True,
            "observables": dict(zip(complementarity.FEATURE_NAMES, item.features.tolist())),
            "model_sha256": complementarity.selector_model_identity(model),
            "knn_prediction": prediction["knn5_within_topology"], "topology_prediction": prediction["topology_rule"],
            "knn_samples_ns": [knn_ns] * 31, "knn_median_ns": knn_ns,
            "topology_lookup_samples_ns": [topology_ns] * 31, "topology_lookup_median_ns": topology_ns,
        })
    evidence = {
        "schema_version": complementarity.TIMING_SCHEMA, "jc_input_sha256": TEST_INPUT_SHA256,
        "jc_rows_sha256": complementarity.rows_identity(rows),
        "implementation": complementarity.selector_implementation_identity(),
        "historical_source_commit": complementarity.TIMING_HISTORICAL_COMMIT,
        "original_manifest_sha256": "c" * 64,
        "clock": "time.perf_counter_ns", "sample_count": 31, "warmup_runs": 1,
        "knn_timing_scope": "raw_t0_observable_extraction_feature_vector_train_transform_and_knn_choice",
        "topology_timing_scope": "fitted_topology_rule_lookup_only", "actuation_enabled": False,
        "records": records,
    }
    evidence["evidence_sha256"] = complementarity.timing_evidence_identity(evidence)
    return evidence


def analyze(rows: list[dict], *, bootstrap_samples: int) -> dict:
    instances, errors = complementarity.prepare_instances(rows)
    evidence = synthetic_timing_evidence(rows) if not errors and len(instances) == 60 else None
    return analyze_gate(rows, bootstrap_samples=bootstrap_samples, timing_evidence=evidence,
                        jc_input_sha256=TEST_INPUT_SHA256)


def test_fold_isolation_train_scaling_constant_dimension_and_ties() -> None:
    train = [instance(91001 + i, "ring", [float(i), 5.0, 0.0, 0.0], [0.0 if i in {2, 3, 4, 5, 6} else 100.0, 1.0]) for i in range(16)]
    test = instance(91017, "ring", [4.1, 999.0, 0.0, 0.0], [1.0, 1.0], fold=4)
    model = fit_selectors(train)
    require(model["stds"]["ring"][1] == 0.0, "constant test setup was not retained as constant")
    # p0 is cheaper in the nearest five training instances; fifth-neighbor tie
    # inclusion must not select an expert using the held-out row.
    prediction = predict_instance(model, test)
    require(prediction["knn5_within_topology"] == 0, "nearest-neighbor selection leaked test labels")
    require(all(i.seed != test.seed for i in model["train"]), "test instance included in training")
    tied = [instance(91001 + i, "ring", [0.0, 0.0, 0.0, 0.0], [10.0, 0.0]) for i in range(7)]
    tied_model = fit_selectors(tied)
    tied_prediction = predict_instance(tied_model, instance(91017, "ring", [0.0, 0.0, 0.0, 0.0], [1.0, 1.0]))
    require(tied_prediction["knn5_within_topology"] == 1, "all ties at fifth neighbor were not included")


def test_all_zero_gain_stops_with_p_one() -> None:
    result = analyze(full_rows(lambda seed, topology, index, mode: 100.0), bootstrap_samples=20)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "zero gain passed")
    require(result["comparisons"]["prior_fixed"]["exploratory_wilcoxon_p"] == 1.0, "all-zero Wilcoxon p is not 1")
    require("ceiling_or_single_expert" in result["gate_reasons"], "single-expert reason absent")


def test_oracle_only_gain_does_not_train_on_winners() -> None:
    # Seed parity is unobservable: feature is constant within topology.
    rows = full_rows(lambda seed, topology, index, mode: 0.0 if index == (seed % 2 + 1) else 100.0)
    for item in rows:
        item["initial_obs_features"] = {"n_released_tasks": 0.0, "n_visible_urgent": 0.0, "mean_visible_due_slack": 0.0, "mean_visible_free_flow_dist": 0.0}
    result = analyze(rows, bootstrap_samples=20)
    require(result["G_PI"] > 0, "oracle diagnostic should be positive")
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "oracle-only signal passed")
    require("no_net_gain" in result["gate_reasons"], "oracle-only stop reason absent")


def test_topology_rule_sufficient_is_explicit() -> None:
    def loss(seed, topology, index, mode):
        if mode != "native":
            return 100.0
        preferred = {"ring": 1, "grid": 2, "workshop": 3}[topology] if (seed - 91001) % 2 == 0 else 4
        if index == 0:
            return 200.0
        return 0.0 if index == preferred else 100.0
    rows = full_rows(loss)
    for item in rows:
        item["initial_obs_features"] = {"n_released_tasks": float(item["seed"] - 91000), "n_visible_urgent": 0.0, "mean_visible_due_slack": 0.0, "mean_visible_free_flow_dist": 0.0}
    result = analyze(rows, bootstrap_samples=20)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "topology-only gain passed")
    require("topology_rule_sufficient" in result["gate_reasons"], f"topology comparator reason absent: {result['gate_reasons']}; {result['comparisons']}")


def test_harmful_p95_tail_blocks_positive_mean() -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0 if index == 0 else 90.0)
    # Positive mean gain from selecting expert 1 but severe tail degradation.
    for item in rows:
        if item["expert"] == EXPERT_ORDER[1] and item["seed"] in {91005, 91010, 91015, 91020} and item["topology"] == "ring":
            item["net_obj"] += 10000.0
    result = analyze(rows, bootstrap_samples=20)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "harmful tail passed")
    require("noninferiority_violation" in result["gate_reasons"], "P95 non-inferiority violation absent")


def test_incomplete_and_timeout_rows_stop() -> None:
    result = analyze(full_rows(lambda seed, topology, index, mode: 100.0, timeout=True), bootstrap_samples=5)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "timeout evidence passed")
    require("incomplete_evidence" in result["gate_reasons"], "incomplete evidence reason absent")


def test_incomplete_fold_stops_before_selector_fit() -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    rows = [item for item in rows if (item["seed"] - 91001) % 5 == 0]
    result = analyze(rows, bootstrap_samples=5)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "incomplete fold reached selector fitting")
    require("incomplete_evidence" in result["gate_reasons"], "incomplete fold reason absent")
    require(result["bootstrap_valid_draws"] == 0, "incomplete input reported bootstrap draws")


def test_invalid_provenance_and_zero_bootstrap_fail_closed() -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    rows[1]["pt_load_count"] = 1
    result = analyze(rows, bootstrap_samples=5)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "PT loading was accepted")
    require("provenance_or_guard_integrity" in result["gate_reasons"], "missing provenance gate reason")
    with np.testing.assert_raises(ValueError):
        analyze(full_rows(lambda seed, topology, index, mode: 100.0), bootstrap_samples=0)


def test_clean_signal_with_zero_ci_lower_bound_stops() -> None:
    # Two clean feature clusters within every topology: low feature -> expert 1,
    # high feature -> expert 2; neither prior_fixed, pooled_fixed, nor topology_rule
    # can match knn5_within_topology. Both controls reproduce the same gain.
    def loss(seed: int, topology: str, index: int, mode: str) -> float:
        del topology, mode
        low = seed <= 91010
        if index == 1:
            return 0.0 if low else 90.0
        if index == 2:
            return 90.0 if low else 0.0
        return 100.0

    rows = full_rows(loss)
    for item in rows:
        cluster_x = 0.0 if item["seed"] <= 91010 else 10.0
        item["initial_obs_features"] = {
            "n_released_tasks": cluster_x, "n_visible_urgent": 0.0,
            "mean_visible_due_slack": 0.0, "mean_visible_free_flow_dist": 0.0,
        }
    result = analyze(rows, bootstrap_samples=200)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "zero bootstrap CI lower bound passed strict gate")
    require("no_net_gain" in result["gate_reasons"], "strict zero-bound gate reason absent")
    require(result["comparisons"]["pooled_fixed"]["bootstrap_95_ci"][0] == 0.0, "fixture no longer exercises CI boundary")
    require(len(result["predictions"]) == 60, f"expected 60 (topology, seed) predictions, got {len(result['predictions'])}")
    require(sum(result["selected_expert_frequencies"].values()) == 60, f"frequencies did not count all 60 instances: {result['selected_expert_frequencies']}")
    require(len(result["selected_expert_frequencies"]) >= 2, "pass without two selected experts")
    require("controls" in result and len(result["controls"]) == 2, "frozen control evaluation absent")
    require(set(result["comparisons"]) == {"prior_fixed", "pooled_fixed", "topology_rule"}, "missing comparator")
    require(all(v["paired_net_mean_vs_p0"] >= 0 and v["additional_failures"] == 0 for v in result["controls"].values()), "pass with guard harm")


def test_empty_native_parity_and_topology_keyed_predictions_fail_closed() -> None:
    # Mode C regression #1: per-(topology, seed) predictions must NOT overwrite each other.
    def topo_loss(seed: int, topology: str, index: int, mode: str) -> float:
        del seed, mode
        target = {"ring": 1, "grid": 2, "workshop": 3}[topology]
        return 0.0 if index == target else 100.0

    topo_result = analyze(full_rows(topo_loss), bootstrap_samples=20)
    require(len(topo_result["predictions"]) == 60, f"predictions collapsed to {len(topo_result['predictions'])}")
    require(topo_result["selected_expert_frequencies"] == {
        EXPERT_ORDER[1]: 20, EXPERT_ORDER[2]: 20, EXPERT_ORDER[3]: 20,
    }, f"topology predictions overwrote each other: {topo_result['selected_expert_frequencies']}")

    # Mode C regression #2: missing/empty native_wrapper_parity must fail closed.
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    for item in rows:
        item.pop("native_wrapper_parity", None)
    parity_result = analyze(rows, bootstrap_samples=10)
    require(parity_result["decision"] == "STOP_AT_FIXED_OR_RULE", "empty parity passed")
    require("pairing_or_parity_integrity" in parity_result["gate_reasons"], f"missing parity failure reason: {parity_result['gate_reasons']}")
    require(parity_result["physical_safety_shield"] == "UNKNOWN" and parity_result["evaluation_scope"] == "SCOPED_DIAGNOSTIC",
            "missing required contract scope fields")

    # Selector reliability failure must block even with positive mean gain.
    rel_rows = full_rows(
        lambda seed, topology, index, mode: 0.0 if index == 1 else 100.0,
        failure_fn=lambda seed, topology, index, mode: index == 1 and seed == 91001 and topology == "ring" and mode == "native",
    )
    rel_result = analyze(rel_rows, bootstrap_samples=20)
    require(rel_result["decision"] == "STOP_AT_FIXED_OR_RULE", "selector failure passed")
    require("selector_reliability_failure" in rel_result["gate_reasons"], f"missing reliability failure reason: {rel_result['gate_reasons']}")



def test_bootstrap_shares_one_seed_draw_across_folds_and_topologies(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = full_rows(lambda seed, topology, index, mode: float(seed - 91000) if index == 0 else 0.0)
    instances, errors = complementarity.prepare_instances(rows)
    require(not errors, f"invalid test fixture: {errors}")
    first = np.array([2, 0] * 10, dtype=np.int64)
    second = np.array([0, 2] * 10, dtype=np.int64)
    draws = [first, second]
    calls: list[tuple[int, np.ndarray]] = []

    class Generator:
        def multinomial(self, n: int, pvals: np.ndarray) -> np.ndarray:
            calls.append((n, pvals.copy()))
            return draws[len(calls) - 1].copy()

    monkeypatch.setattr(complementarity.np.random, "Generator", lambda bit_generator: Generator())
    gains, _ = complementarity._bootstrap_statistics(instances, 2, timing=zero_timing(instances), warm_pool=False)
    require(len(calls) == 2, "bootstrap drew again inside an outer fold or topology")
    require(all(n == 20 and len(pvals) == 20 for n, pvals in calls), "bootstrap did not draw over all twenty seeds")
    expected = np.array([np.dot(draw, np.arange(1.0, 21.0)) / 20.0 for draw in draws])
    require(np.allclose(gains["prior_fixed"], expected), "held-fold scoring failed to reuse seed multiplicities")


def test_partial_native_cost_parity_fails_closed() -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    rows[0]["native_wrapper_parity"].pop("cost_net_obj")
    result = analyze(rows, bootstrap_samples=5)
    require("pairing_or_parity_integrity" in result["gate_reasons"], "partial native cost parity passed")



def test_bootstrap_rejects_whole_zero_training_mass_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    instances, errors = complementarity.prepare_instances(full_rows(lambda seed, topology, index, mode: 100.0))
    require(not errors, "invalid test fixture")
    draws = [np.array([20] + [0] * 19, dtype=np.int64), np.ones(20, dtype=np.int64)]
    attempts: list[int] = []

    class Generator:
        def multinomial(self, n: int, pvals: np.ndarray) -> np.ndarray:
            attempts.append(n)
            return draws[len(attempts) - 1].copy()

    monkeypatch.setattr(complementarity.np.random, "Generator", lambda bit_generator: Generator())
    gains, _ = complementarity._bootstrap_statistics(instances, 1, timing=zero_timing(instances), warm_pool=False)
    require(len(attempts) == 2 and len(gains["prior_fixed"]) == 1, "invalid draw was repaired within a fold")


def test_bootstrap_stops_at_attempt_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    instances, errors = complementarity.prepare_instances(full_rows(lambda seed, topology, index, mode: 100.0))
    require(not errors, "invalid test fixture")
    attempts: list[int] = []

    class Generator:
        def multinomial(self, n: int, pvals: np.ndarray) -> np.ndarray:
            attempts.append(n)
            return np.array([20] + [0] * 19, dtype=np.int64)

    monkeypatch.setattr(complementarity.np.random, "Generator", lambda bit_generator: Generator())
    monkeypatch.setattr(complementarity, "BOOTSTRAP_ATTEMPT_CAP", 3)
    with pytest.raises(ValueError, match="within 3 attempts"):
        complementarity._bootstrap_statistics(instances, 10_000, timing=zero_timing(instances), warm_pool=False)
    require(len(attempts) == 3, "bootstrap exceeded attempt cap")



def test_valid_positive_synthetic_with_measured_timing_evidence() -> None:
    def loss(seed: int, topology: str, index: int, mode: str) -> float:
        del topology, mode
        low = seed <= 91010
        if index == 1:
            return 0.0 if low else 10.0
        if index == 2:
            return 10.0 if low else 0.0
        if index == 3:
            return .1
        return 100.0

    rows = full_rows(loss)
    for item in rows:
        item["initial_obs_features"] = dict(zip(complementarity.FEATURE_NAMES,
                                                [0.0 if item["seed"] <= 91010 else 10.0, 0.0, 0.0, 0.0]))
    evidence = synthetic_timing_evidence(rows)
    result = analyze_gate(rows, bootstrap_samples=200, timing_evidence=evidence, jc_input_sha256=TEST_INPUT_SHA256)
    require(result["decision"] == "PASS_TO_JE", f"positive synthetic evidence failed: {result['gate_reasons']}")
    require(all(value["bootstrap_95_ci"][0] > 0.0 for value in result["comparisons"].values()),
            "positive fixture bypassed the strict lower-bound gate")


def test_missing_selector_timing_evidence_stops() -> None:
    result = analyze_gate(full_rows(lambda seed, topology, index, mode: 100.0), bootstrap_samples=5,
                          jc_input_sha256=TEST_INPUT_SHA256)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "missing timing evidence passed")
    require(result["gate_reasons"] == ["selector_timing_missing"], "missing timing reason absent")


@pytest.mark.parametrize("mutation", ["input", "rows", "source", "model", "scenario", "observable", "samples", "identity"])
def test_selector_timing_evidence_identity_fails_closed(mutation: str) -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    evidence = synthetic_timing_evidence(rows)
    record = evidence["records"][0]
    if mutation == "input":
        evidence["jc_input_sha256"] = "0" * 64
    elif mutation == "rows":
        evidence["jc_rows_sha256"] = "0" * 64
    elif mutation == "source":
        evidence["implementation"]["complementarity_sha256"] = "0" * 64
    elif mutation == "model":
        record["model_sha256"] = "0" * 64
    elif mutation == "scenario":
        record["scenario_sha"] = "changed"
    elif mutation == "observable":
        record["observables"][complementarity.FEATURE_NAMES[0]] += 1
    elif mutation == "samples":
        record["knn_samples_ns"].pop()
    else:
        evidence["evidence_sha256"] = "0" * 64
    if mutation != "identity":
        evidence["evidence_sha256"] = complementarity.timing_evidence_identity(evidence)
    result = analyze_gate(rows, bootstrap_samples=5, timing_evidence=evidence, jc_input_sha256=TEST_INPUT_SHA256)
    require(result["decision"] == "STOP_AT_FIXED_OR_RULE", "timing evidence mismatch passed")
    require(result["gate_reasons"] == ["selector_timing_integrity"], "timing evidence integrity reason absent")


def test_per_instance_knn_and_lookup_charges_are_shared_by_point_bootstrap_and_controls() -> None:
    rows = full_rows(lambda seed, topology, index, mode: 0.0 if index == 1 else 100.0)
    instances, errors = complementarity.prepare_instances(rows)
    require(not errors, "invalid test fixture")
    timing = {(i.topology, i.seed): {"knn_ms": float(i.seed - 91000), "topology_lookup_ms": .25}
              for i in instances}
    point = complementarity.evaluate_oof(instances, timing=timing)
    expected_point = np.array([100.0 - .05 * (seed - 91000) for seed in range(91001, 91021)])
    require(np.allclose(point["seed_mean_gain"]["prior_fixed"], expected_point), "point scoring lost per-instance timing")
    rng = np.random.Generator(np.random.PCG64(complementarity.BOOTSTRAP_SEED))
    draw = rng.multinomial(20, np.full(20, .05))
    gains, _ = complementarity._bootstrap_statistics(instances, 1, timing=timing, warm_pool=False)
    require(np.isclose(gains["prior_fixed"][0], np.dot(draw, expected_point) / 20.0),
            "shared bootstrap used different per-instance timing charges")
    expected_topology = np.mean([.05 * (.25 - (seed - 91000)) for seed in range(91001, 91021)])
    require(np.isclose(np.mean(point["seed_mean_gain"]["topology_rule"]), expected_topology),
            "topology rule did not pay lookup-only inference")
    evidence = synthetic_timing_evidence(rows)
    for record in evidence["records"]:
        record["knn_samples_ns"] = [int((record["seed"] - 91000) * 1e6)] * 31
        record["knn_median_ns"] = record["knn_samples_ns"][0]
        record["topology_lookup_samples_ns"] = [250_000] * 31
        record["topology_lookup_median_ns"] = 250_000
    evidence["evidence_sha256"] = complementarity.timing_evidence_identity(evidence)
    result = analyze_gate(rows, bootstrap_samples=1, timing_evidence=evidence, jc_input_sha256=TEST_INPUT_SHA256)
    expected_control = np.mean([100.0 - .05 * (seed - 91000) for seed in range(91001, 91007)])
    require(all(np.isclose(value["paired_net_mean_vs_p0"], expected_control) for value in result["controls"].values()),
            "controls used different selector timing charges")


def test_topology_construction_is_charged_once_and_fixed_comparators_have_no_inference_tax() -> None:
    item = instance(91001, "ring", [0.0] * 4, [100.0, 0.0])
    item.construction_ms[1] = 20.0
    timing = {"knn_ms": 3.0, "topology_lookup_ms": .25}
    require(complementarity._overhead(1, item, timing, selector="topology_rule") == .05 * 20.25,
            "topology rule construction was omitted or charged repeatedly")
    require(complementarity._overhead(1, item, timing, selector="pooled_fixed") == 0.0,
            "pooled fixed comparator received a selector tax")
    require(complementarity._overhead(0, item, timing, selector="prior_fixed") == 0.0,
            "p0 received a selector tax")


def test_jd_cli_has_no_scalar_selector_shortcut(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        jd.make_parser().parse_args(["--dry-run", "--input-dir", str(tmp_path), "--out-dir", str(tmp_path), "--selector-ms", "0"])


def test_jd_input_file_identity_uses_exact_bytes(tmp_path: Path) -> None:
    raw = json.dumps({"schema_version": "stage-j.wave2.v1", "status": "COMPLETE", "rows": []}, indent=2).encode("utf-8")
    (tmp_path / "jc_results.json").write_bytes(raw)
    _, digest = jd.load_jc_input(tmp_path)
    require(digest == hashlib.sha256(raw).hexdigest(), "J-C input identity ignored exact file bytes")


def test_isolated_t0_measurement_extracts_features_for_each_sample(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = full_rows(lambda seed, topology, index, mode: 100.0)
    instances, errors = complementarity.prepare_instances(rows)
    require(not errors, "invalid test fixture")
    references = {(item["topology"], item["seed"]): item for item in rows
                  if item["mode"] == "native" and item["expert"] == EXPERT_ORDER[0]}
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("stage_j_selector_timing_worker_test", root / "tools/stage_j/legacy_worker.py")
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    worker.MANIFEST = {"source_commit": complementarity.TIMING_HISTORICAL_COMMIT}
    worker._CONFIG = {"original_manifest_sha256": "c" * 64}
    calls: list[tuple[str, int]] = []

    class Env:
        scenario_version = "v3"
        sim = SimpleNamespace(_step_cursor=0)

        def reset(self, *, seed: int, options: dict) -> None:
            self.seed = seed
            self.topology = options["scenario_tuple"]["topology"]

        def step(self, action: int) -> None:
            raise AssertionError("t0 selector measurement stepped the simulator")

    def observable(env: Env) -> dict:
        calls.append((env.topology, env.seed))
        reference = references[(env.topology, env.seed)]
        return {**copy.deepcopy(reference["initial_obs_features"]), "initial_obs_sha256": reference["initial_obs_sha256"]}

    monkeypatch.setattr(worker, "_build_stage_j_scenario", lambda topology, seed: {"topology": topology, "seed": seed})
    monkeypatch.setattr(worker, "_make_control_env", lambda *args: ("rule_v10", None, Env(), 0.0))
    monkeypatch.setattr(worker, "_observable", observable)
    monkeypatch.setattr(worker, "_scenario_digest", lambda env: references[(env.topology, env.seed)]["scenario_sha"])
    evidence = worker._measure_selector_t0({
        "rows": rows, "jc_input_sha256": TEST_INPUT_SHA256, "jc_rows_sha256": complementarity.rows_identity(rows),
        "implementation": complementarity.selector_implementation_identity(),
    })
    require(len(evidence["records"]) == len(instances), "isolated timing omitted held-out instances")
    require(len(calls) == 60 * (1 + 1 + 31), "feature extraction was excluded from warmed samples")
    require(all(len(record["knn_samples_ns"]) == len(record["topology_lookup_samples_ns"]) == 31
                for record in evidence["records"]), "isolated timing sample count mismatch")
    validated = complementarity.validate_timing_evidence(instances, rows, evidence, jc_input_sha256=TEST_INPUT_SHA256)
    require(len(validated) == 60, "isolated timing evidence failed its own identity validation")
    monkeypatch.setattr(worker, "_scenario_digest", lambda env: "mismatched")
    with pytest.raises(worker.Unavailable, match="reconstruction SHA mismatch"):
        worker._measure_selector_t0({
            "rows": rows, "jc_input_sha256": TEST_INPUT_SHA256, "jc_rows_sha256": complementarity.rows_identity(rows),
            "implementation": complementarity.selector_implementation_identity(),
        })
