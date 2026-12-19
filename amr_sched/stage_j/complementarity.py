"""Pure NumPy observable complementarity analysis and deterministic J-E gate."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

PRIOR_FIXED = "V18_EA_JOINT"
EXPERT_ORDER = (
    "V18_EA_JOINT", "V19_ADAPTIVE_RL", "V19_HETERO_RL", "V19_STAGED_RL",
    "V20_NAJS", "V20_1_NAJS", "IJCAI26_PGMPO", "ASC26_MA_TRANS",
    "FGCS26_REN_GNN", "rule_v10",
)
FEATURE_NAMES = ("n_released_tasks", "n_visible_urgent", "mean_visible_due_slack", "mean_visible_free_flow_dist")
COMPARATORS = ("prior_fixed", "pooled_fixed", "topology_rule")
BOOTSTRAP_SEED = 91777
PRODUCTION_BOOTSTRAP_SAMPLES = 10_000
BOOTSTRAP_ATTEMPT_CAP = 10_100
TIMING_SAMPLES = 31
TIMING_WARMUP_RUNS = 1
TIMING_SCHEMA = "stage-j.selector-timing.v1"
TIMING_HISTORICAL_COMMIT = "f1fc1660c863112f4913a009cf218807db59ff0e"
NATIVE_PARITY_KEYS = (
    "scenario_sha", "audit_passed", "audit_issues", "terminated", "truncated",
    "replans", "churn", "task_comp", "prod_comp", "cost_cmax", "cost_task_tardiness_cost",
    "cost_op_tardiness_cost", "cost_unfinished_task_penalty", "cost_unfinished_op_penalty",
    "cost_churn_cost", "cost_compute_cost", "cost_net_obj",
)


@dataclass(frozen=True, slots=True)
class Instance:
    seed: int
    topology: str
    features: np.ndarray
    losses: np.ndarray
    failures: np.ndarray
    churn: np.ndarray
    construction_ms: np.ndarray
    mode_losses: dict[str, np.ndarray]
    mode_failures: dict[str, np.ndarray]
    fold: int


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def prepare_instances(rows: Sequence[dict[str, Any]], *, require_complete: bool = True) -> tuple[list[Instance], list[str]]:
    errors: list[str] = []
    keys = {(int(r["seed"]), str(r["topology"]), str(r["expert"]), str(r["mode"])) for r in rows}
    expected = {(seed, topology, expert, mode) for mode in ("native", "unified_change_budget", "unified_freeze_window")
                for seed in (range(91001, 91021) if mode == "native" else range(91001, 91007))
                for topology in ("ring", "grid", "workshop") for expert in EXPERT_ORDER}
    if require_complete and (len(rows) != 960 or keys != expected):
        errors.append("incomplete_evidence")
    for row in rows:
        fallback = any(bool(row.get(name, False)) for name in ("fallback", "fallback_used", "python_fallback", "untrained", "allow_untrained"))
        control = row.get("control_stats", {})
        invalid_control = bool(control.get("conservative_bound_violations", 0)) or bool(row.get("pairing_error", False))
        provenance = row.get("checkpoint_provenance")
        missing_provenance = (row.get("status") == "OK" and row.get("expert") != "rule_v10"
                              and (not isinstance(provenance, list) or not provenance
                                   or row.get("pt_load_count", 0) != 0
                                   or row.get("backend") != "numpy" or row.get("use_rust") is not True
                                   or any(not isinstance(item, dict)
                                          or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", "")))
                                          or not str(item.get("path", "")).endswith(".npz")
                                          for item in provenance)))
        if require_complete and (fallback or invalid_control or missing_provenance):
            errors.append("provenance_or_guard_integrity")
    grouped: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((int(row["seed"]), str(row["topology"])), []).append(row)
    instances = []
    for (seed, topology), records in sorted(grouped.items()):
        by_key = {(r["expert"], r["mode"]): r for r in records}
        native = [by_key.get((e, "native")) for e in EXPERT_ORDER]
        if any(r is None or r.get("status") != "OK" for r in native):
            if require_complete:
                errors.append("incomplete_evidence")
            continue
        parity_ok = all(
            isinstance(r.get("native_wrapper_parity"), dict)
            and all(r["native_wrapper_parity"].get(key) is True for key in NATIVE_PARITY_KEYS)
            for r in native
        )
        if require_complete and (not all(str(r.get("scenario_sha", "")) for r in records)
                                 or not all(str(r.get("initial_obs_sha256", "")) for r in records)
                                 or len({r.get("scenario_sha") for r in records}) != 1
                                 or len({r.get("initial_obs_sha256") for r in records}) != 1
                                 or not parity_ok):
            errors.append("pairing_or_parity_integrity")
        first = native[0]
        features = np.array([float(first.get("initial_obs_features", {}).get(name, first.get(name, 0.0))) for name in FEATURE_NAMES])
        _require(bool(np.all(np.isfinite(features))), "non-finite observable features")
        losses, failures, churn, construction = [], [], [], []
        for row in native:
            losses.append(float(row["net_obj"]) - float(row["compute_cost"]) + .05 * float(row["proposal_commit_wall_ms_total"]))
            failures.append(float(bool(row.get("truncated", False)) or not bool(row.get("terminated", True))
                                  or float(row.get("task_comp", 1.0)) < 1.0 or float(row.get("prod_comp", 1.0)) < 1.0
                                  or not bool(row.get("audit_passed", True)) or row.get("status") != "OK"))
            churn.append(float(row["churn"]))
            construction.append(float(row["construction_wall_ms"]))
        mode_losses, mode_failures = {}, {}
        for mode in ("unified_change_budget", "unified_freeze_window"):
            selected = [by_key.get((e, mode)) for e in EXPERT_ORDER]
            if all(r is not None and r.get("status") == "OK" for r in selected):
                mode_losses[mode] = np.array([float(r["net_obj"]) - float(r["compute_cost"]) + .05 * float(r["proposal_commit_wall_ms_total"]) for r in selected])
                mode_failures[mode] = np.array([float(bool(r.get("truncated", False)) or not bool(r.get("terminated", True))
                                                       or float(r.get("task_comp", 1.0)) < 1.0 or float(r.get("prod_comp", 1.0)) < 1.0
                                                       or not bool(r.get("audit_passed", True)) or r.get("status") != "OK") for r in selected])
            elif require_complete and seed <= 91006:
                errors.append("incomplete_evidence")
        instances.append(Instance(seed, topology, features, np.array(losses), np.array(failures), np.array(churn),
                                  np.array(construction), mode_losses, mode_failures, (seed - 91001) % 5))
    return instances, sorted(set(errors))


def _argmin(values: np.ndarray) -> int:
    minimum = np.min(values)
    for index, value in enumerate(values):
        if value <= minimum + 1e-12:
            return index
    raise RuntimeError("unreachable argmin")


def fit_selectors(train: Sequence[Instance], *, warm_pool: bool = False) -> dict[str, Any]:
    _require(bool(train), "empty outer training fold")
    pooled = _argmin(np.stack([i.losses for i in train]).mean(axis=0))
    topology = {}
    for name in sorted({i.topology for i in train}):
        subset = [i for i in train if i.topology == name]
        charges = np.array([0.0 if e == PRIOR_FIXED else .05 * np.mean([i.construction_ms[j] for i in subset]) for j, e in enumerate(EXPERT_ORDER)])
        topology[name] = _argmin(np.stack([i.losses for i in subset]).mean(axis=0) + charges)
    means, stds = {}, {}
    for name in sorted({i.topology for i in train}):
        features = np.stack([i.features for i in train if i.topology == name])
        means[name], stds[name] = features.mean(axis=0), features.std(axis=0)
    return {"pooled_fixed": int(pooled), "topology_rule": topology, "means": means, "stds": stds,
            "train": list(train), "warm_pool": bool(warm_pool)}


def select_knn(model: dict[str, Any], topology: str, features: np.ndarray) -> int:
    """Apply the fitted train-only transform and multiplicity-aware nearest-five rule."""
    same = [i for i in model["train"] if i.topology == topology]
    std = model["stds"][topology]
    keep = std > 1e-12
    distances = np.sum(np.abs((np.stack([i.features for i in same])[:, keep] - features[keep]) / std[keep]), axis=1) if np.any(keep) else np.zeros(len(same))
    order = sorted(range(len(same)), key=lambda j: (float(distances[j]), same[j].seed))
    threshold = float(distances[order[min(4, len(order) - 1)]])
    nearest = [same[j] for j in order if float(distances[j]) <= threshold + 1e-12]
    mean_losses = np.stack([i.losses for i in nearest]).mean(axis=0)
    charges = np.array([0.0 if e == PRIOR_FIXED else .05 * float(np.mean([i.construction_ms[j] for i in nearest])) for j, e in enumerate(EXPERT_ORDER)])
    return _argmin(mean_losses + charges)


def lookup_topology(model: dict[str, Any], topology: str) -> int:
    return int(model["topology_rule"][topology])


def predict_instance(model: dict[str, Any], instance: Instance) -> dict[str, int]:
    return {"knn5_within_topology": select_knn(model, instance.topology, instance.features),
            "prior_fixed": 0, "pooled_fixed": model["pooled_fixed"],
            "topology_rule": lookup_topology(model, instance.topology)}


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def rows_identity(rows: Sequence[dict[str, Any]]) -> str:
    return canonical_sha256(list(rows))


def selector_implementation_identity() -> dict[str, str]:
    source = Path(__file__).resolve(strict=True)
    worker = source.parents[2] / "tools" / "stage_j" / "legacy_worker.py"
    return {"complementarity_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "legacy_worker_sha256": hashlib.sha256(worker.read_bytes()).hexdigest()}


def selector_model_identity(model: dict[str, Any]) -> str:
    # Warm-pool sensitivity changes scoring charges, while the frozen fitted
    # selectors and their inference paths stay identical.
    return canonical_sha256({
        "feature_names": list(FEATURE_NAMES), "expert_order": list(EXPERT_ORDER),
        "pooled_fixed": int(model["pooled_fixed"]), "topology_rule": model["topology_rule"],
        "means": {name: value.tolist() for name, value in model["means"].items()},
        "stds": {name: value.tolist() for name, value in model["stds"].items()},
        "train": [{"seed": i.seed, "topology": i.topology, "fold": i.fold,
                   "features": i.features.tolist(), "losses": i.losses.tolist(),
                   "construction_ms": i.construction_ms.tolist()} for i in model["train"]],
    })


def timing_evidence_identity(evidence: dict[str, Any]) -> str:
    return canonical_sha256({key: value for key, value in evidence.items() if key != "evidence_sha256"})


def _timing_median_ns(record: dict[str, Any], name: str) -> int:
    samples = record.get(f"{name}_samples_ns")
    _require(isinstance(samples, list) and len(samples) == TIMING_SAMPLES, f"missing {name} timing samples")
    _require(all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in samples),
             f"invalid {name} timing samples")
    median = sorted(samples)[TIMING_SAMPLES // 2]
    reported_median = record.get(f"{name}_median_ns")
    _require(isinstance(reported_median, int) and not isinstance(reported_median, bool) and reported_median == median,
             f"inconsistent {name} timing median")
    return median


def validate_timing_evidence(
    instances: Sequence[Instance], rows: Sequence[dict[str, Any]], evidence: dict[str, Any], *, jc_input_sha256: str,
) -> dict[tuple[str, int], dict[str, float]]:
    _require(isinstance(evidence, dict), "selector timing evidence must be an object")
    _require(bool(re.fullmatch(r"[0-9a-f]{64}", jc_input_sha256)), "missing J-C input file identity")
    _require(evidence.get("schema_version") == TIMING_SCHEMA, "invalid selector timing schema")
    _require(evidence.get("jc_input_sha256") == jc_input_sha256, "selector timing input identity mismatch")
    _require(evidence.get("jc_rows_sha256") == rows_identity(rows), "selector timing rows identity mismatch")
    _require(evidence.get("implementation") == selector_implementation_identity(), "selector timing source identity mismatch")
    _require(evidence.get("historical_source_commit") == TIMING_HISTORICAL_COMMIT,
             "selector timing historical source mismatch")
    _require(bool(re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("original_manifest_sha256", "")))),
             "selector timing original manifest identity missing")
    _require(evidence.get("clock") == "time.perf_counter_ns", "selector timing clock mismatch")
    _require(evidence.get("actuation_enabled") is False, "selector timing actuation state mismatch")
    _require(evidence.get("knn_timing_scope") == "raw_t0_observable_extraction_feature_vector_train_transform_and_knn_choice"
             and evidence.get("topology_timing_scope") == "fitted_topology_rule_lookup_only",
             "selector timing path scope mismatch")
    _require(evidence.get("sample_count") == TIMING_SAMPLES and evidence.get("warmup_runs") == TIMING_WARMUP_RUNS,
             "selector timing sampling contract mismatch")
    _require(evidence.get("evidence_sha256") == timing_evidence_identity(evidence), "selector timing evidence identity mismatch")
    records = evidence.get("records")
    _require(isinstance(records, list) and len(records) == len(instances), "incomplete selector timing evidence")
    by_key = {(str(record["topology"]), int(record["seed"])): record for record in records}
    expected_keys = {(i.topology, i.seed) for i in instances}
    _require(len(by_key) == len(records) and set(by_key) == expected_keys, "selector timing instance identity mismatch")
    native_rows = {(str(row["topology"]), int(row["seed"])): row for row in rows
                   if row.get("mode") == "native" and row.get("expert") == PRIOR_FIXED}
    models = {fold: fit_selectors([i for i in instances if i.fold != fold]) for fold in sorted({i.fold for i in instances})}
    result: dict[tuple[str, int], dict[str, float]] = {}
    for instance in instances:
        key = (instance.topology, instance.seed)
        record, source_row = by_key[key], native_rows[key]
        _require(record.get("fold") == instance.fold and record.get("raw_tick") == 0,
                 "selector timing reconstruction is not the held-out t0 instance")
        _require(record.get("scenario_version") == "v3" and record.get("scenario_sha") == source_row.get("scenario_sha"),
                 "selector timing scenario SHA mismatch")
        _require(record.get("initial_obs_sha256") == source_row.get("initial_obs_sha256"),
                 "selector timing observable SHA mismatch")
        observables = record.get("observables")
        _require(isinstance(observables, dict), "selector timing observables are missing")
        features = np.array([float(observables[name]) for name in FEATURE_NAMES])
        _require(bool(np.array_equal(features, instance.features)), "selector timing reconstructed feature mismatch")
        for name in ("visible_due_count", "free_flow_count"):
            if name in source_row:
                _require(observables.get(name) == source_row[name], "selector timing reconstructed observable count mismatch")
        model = models[instance.fold]
        _require(record.get("model_sha256") == selector_model_identity(model), "selector timing OOF model identity mismatch")
        prediction = predict_instance(model, instance)
        _require(record.get("knn_prediction") == prediction["knn5_within_topology"]
                 and record.get("topology_prediction") == prediction["topology_rule"], "selector timing prediction mismatch")
        _require(record.get("scenario_sha_matched") is True and record.get("initial_obs_sha_matched") is True,
                 "selector timing reconstruction match is unverified")
        result[key] = {"knn_ms": _timing_median_ns(record, "knn") / 1e6,
                       "topology_lookup_ms": _timing_median_ns(record, "topology_lookup") / 1e6}
    return result


def _overhead(expert: int, instance: Instance, timing: dict[str, float], *, selector: str,
              warm_pool: bool = False) -> float:
    if selector in {"prior_fixed", "pooled_fixed"}:
        return 0.0
    inference_ms = timing["topology_lookup_ms"] if selector == "topology_rule" else timing["knn_ms"]
    construction_ms = 0.0 if expert == 0 or warm_pool else float(instance.construction_ms[expert])
    return .05 * (inference_ms + construction_ms)


def _wilcoxon(values: np.ndarray) -> float:
    nonzero = values[np.abs(values) > 1e-12]
    if len(nonzero) == 0:
        return 1.0
    from scipy.stats import wilcoxon
    return float(wilcoxon(nonzero).pvalue)


def evaluate_oof(instances: Sequence[Instance], *, timing: dict[tuple[str, int], dict[str, float]],
                 warm_pool: bool = False) -> dict[str, Any]:
    models_by_fold = {
        fold: fit_selectors([j for j in instances if j.fold != fold], warm_pool=warm_pool)
        for fold in sorted({i.fold for i in instances})
    }
    predictions = {(i.topology, i.seed): predict_instance(models_by_fold[i.fold], i) for i in instances}
    seeds = sorted({i.seed for i in instances})
    gains = {}
    for comparator in COMPARATORS:
        gains[comparator] = np.array([np.mean([
            i.losses[predictions[(i.topology, i.seed)][comparator]]
            + _overhead(predictions[(i.topology, i.seed)][comparator], i, timing[(i.topology, i.seed)],
                        selector=comparator, warm_pool=warm_pool)
            - i.losses[predictions[(i.topology, i.seed)]["knn5_within_topology"]]
            - _overhead(predictions[(i.topology, i.seed)]["knn5_within_topology"], i, timing[(i.topology, i.seed)],
                        selector="knn5_within_topology", warm_pool=warm_pool)
            for i in instances if i.seed == seed]) for seed in seeds])
    g_pi = float(np.mean([i.losses[0] - np.min(i.losses) for i in instances]))
    g_obs = float(np.mean([
        i.losses[0] - i.losses[predictions[(i.topology, i.seed)]["knn5_within_topology"]]
        - _overhead(predictions[(i.topology, i.seed)]["knn5_within_topology"], i, timing[(i.topology, i.seed)],
                    selector="knn5_within_topology", warm_pool=warm_pool)
        for i in instances
    ]))
    _require(g_obs <= g_pi + 1e-9, "observable selector exceeds clairvoyant diagnostic")
    return {"predictions": predictions, "seed_mean_gain": gains, "G_PI": g_pi, "G_obs": g_obs,
            "selected_expert_frequencies": dict(Counter(EXPERT_ORDER[p["knn5_within_topology"]] for p in predictions.values()))}


def _select_index(values: np.ndarray) -> np.ndarray:
    """Vectorized p0-first, then frozen-expert-order minimum."""
    minimum = np.min(values, axis=-1, keepdims=True)
    return np.argmax(values <= minimum + 1e-12, axis=-1)


def _weighted_p95(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    order = np.argsort(values, axis=1, kind="stable")
    sorted_values = np.take_along_axis(values, order, axis=1)
    sorted_weights = np.take_along_axis(weights, order, axis=1)
    cumulative = np.cumsum(sorted_weights, axis=1)
    indices = np.argmax(cumulative >= .95 * cumulative[:, -1:], axis=1)
    return sorted_values[np.arange(len(values)), indices]


def _bootstrap_statistics(instances: list[Instance], bootstrap_samples: int, *,
                           timing: dict[tuple[str, int], dict[str, float]], warm_pool: bool) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Bootstrap seed clusters with one shared multiplicity vector per replicate.

    A replicate is drawn over all seeds once. Every OOF fold and topology consumes
    that same vector, using held-fold weights for scoring and the complementary
    weights for fitting. Draws leaving any outer fold without training mass are
    discarded as whole vectors, never repaired per fold.
    """
    count = max(0, int(bootstrap_samples))
    size = len(instances)
    _require(count > 0, "bootstrap_samples must be positive")
    rng = np.random.Generator(np.random.PCG64(BOOTSTRAP_SEED))
    seed_values = sorted({i.seed for i in instances})
    _require(len(seed_values) == 20, "bootstrap requires twenty seed clusters")
    seed_to_column = {seed: index for index, seed in enumerate(seed_values)}
    seed_axis = np.array([seed_to_column[i.seed] for i in instances], dtype=np.int64)
    fold_seeds = {f: sorted({i.seed for i in instances if i.fold == f}) for f in range(5)}
    _require(all(len(seeds) == 4 for seeds in fold_seeds.values()),
             "bootstrap requires four seeds per outer fold")
    fold_columns = {fold: np.array([seed_to_column[seed] for seed in seeds], dtype=np.int64)
                    for fold, seeds in fold_seeds.items()}
    valid_draws: list[np.ndarray] = []
    attempts = 0
    attempt_cap = BOOTSTRAP_ATTEMPT_CAP if count == PRODUCTION_BOOTSTRAP_SAMPLES else count + 100
    while len(valid_draws) < count and attempts < attempt_cap:
        attempts += 1
        draw = rng.multinomial(len(seed_values), np.full(len(seed_values), 1.0 / len(seed_values)))
        if any(int(draw[np.concatenate([fold_columns[other] for other in range(5) if other != fold])].sum()) == 0
               for fold in range(5)):
            continue
        valid_draws.append(draw)
    if len(valid_draws) != count:
        raise ValueError(f"bootstrap could not obtain {count} valid draws within {attempt_cap} attempts")
    seed_draws = np.stack(valid_draws, axis=0).astype(np.int64)
    predictions = {name: np.zeros((count, size), dtype=np.int64)
                   for name in (*COMPARATORS, "knn5_within_topology")}
    evaluation_counts = np.zeros((count, size), dtype=np.int64)
    for fold in range(5):
        train_positions = np.array([j for j, i in enumerate(instances) if i.fold != fold])
        test_positions = np.array([j for j, i in enumerate(instances) if i.fold == fold])
        counts = seed_draws[:, seed_axis]
        evaluation_counts[:, test_positions] = counts[:, test_positions]
        train_weights = counts[:, train_positions].astype(float)
        train_losses = np.stack([instances[j].losses for j in train_positions])
        pooled = np.einsum("bn,ne->be", train_weights, train_losses) / np.sum(train_weights, axis=1, keepdims=True)
        predictions["pooled_fixed"][:, test_positions] = np.repeat(
            _select_index(pooled)[:, None], len(test_positions), axis=1)
        for topology in sorted({instances[j].topology for j in test_positions}):
            local_train = np.array([j for j in train_positions if instances[j].topology == topology])
            local_test = np.array([j for j in test_positions if instances[j].topology == topology])
            weights = counts[:, local_train].astype(float)
            totals = np.sum(weights, axis=1, keepdims=True)
            losses = np.stack([instances[j].losses for j in local_train])
            construction = np.stack([instances[j].construction_ms for j in local_train])
            features = np.stack([instances[j].features for j in local_train])
            test_features = np.stack([instances[j].features for j in local_test])
            means = np.einsum("bn,nf->bf", weights, features) / totals
            centered = features[None, :, :] - means[:, None, :]
            stds = np.sqrt(np.maximum(0.0, np.einsum("bn,bnf->bf", weights, centered ** 2) / totals))
            distances = np.zeros((count, len(local_test), len(local_train)))
            for dimension in range(features.shape[1]):
                active = stds[:, dimension] > 1e-12
                denominator = np.where(active, stds[:, dimension], 1.0)[:, None, None]
                scaled = np.abs(test_features[None, :, None, dimension] - features[None, None, :, dimension])
                distances += np.where(active[:, None, None], scaled / denominator, 0.0)
            order = np.argsort(distances, axis=2, kind="stable")
            present = weights[:, None, :] > 0
            sorted_weights = np.take_along_axis(np.broadcast_to(weights[:, None, :], distances.shape), order, axis=2)
            sorted_distances = np.take_along_axis(distances, order, axis=2)
            cum_weights = np.cumsum(sorted_weights, axis=2)
            target_k = np.minimum(5.0, totals[:, None, :])
            neighbor_rank = np.argmax(cum_weights >= target_k - 1e-12, axis=2)
            threshold = np.take_along_axis(sorted_distances, neighbor_rank[:, :, None], axis=2)
            neighbor_weights = (present & (distances <= threshold + 1e-12)) * weights[:, None, :]
            neighbor_totals = np.sum(neighbor_weights, axis=2, keepdims=True)
            _require(bool(np.all(neighbor_totals > 0)), "empty bootstrap neighbor set")
            mean_losses = np.einsum("btn,ne->bte", neighbor_weights, losses) / neighbor_totals
            mean_construction = np.einsum("btn,ne->bte", neighbor_weights, construction) / neighbor_totals
            charges = .05 * mean_construction
            charges[:, :, 0] = 0.0
            predictions["knn5_within_topology"][:, local_test] = _select_index(mean_losses + charges)
            topology_losses = np.einsum("bn,ne->be", weights, losses) / totals
            topology_construction = np.einsum("bn,ne->be", weights, construction) / totals
            topology_charges = .05 * topology_construction
            topology_charges[:, 0] = 0.0
            predictions["topology_rule"][:, local_test] = np.repeat(
                _select_index(topology_losses + topology_charges)[:, None], len(local_test), axis=1)
    losses = np.stack([i.losses for i in instances])
    failures = np.stack([i.failures for i in instances])
    churn = np.stack([i.churn for i in instances])
    construction = np.stack([i.construction_ms for i in instances])
    selected = predictions["knn5_within_topology"]
    counts = evaluation_counts
    selected_loss = np.take_along_axis(losses[None, :, :], selected[:, :, None], axis=2)[:, :, 0]
    selected_construction = np.take_along_axis(construction[None, :, :], selected[:, :, None], axis=2)[:, :, 0]
    selector_ms = np.array([timing[(i.topology, i.seed)]["knn_ms"] for i in instances])
    topology_ms = np.array([timing[(i.topology, i.seed)]["topology_lookup_ms"] for i in instances])
    selected_h = np.where((selected == 0) | warm_pool, 0.0, .05 * selected_construction) + .05 * selector_ms[None, :]
    selected_failure = np.take_along_axis(failures[None, :, :], selected[:, :, None], axis=2)[:, :, 0]
    selected_churn = np.take_along_axis(churn[None, :, :], selected[:, :, None], axis=2)[:, :, 0]
    seed_groups = [np.flatnonzero(seed_axis == seed_to_column[seed]) for seed in seed_values]
    gains: dict[str, np.ndarray] = {}
    reliability: dict[str, np.ndarray] = {}
    for comparator in COMPARATORS:
        reference = predictions[comparator]
        reference_loss = np.take_along_axis(losses[None, :, :], reference[:, :, None], axis=2)[:, :, 0]
        reference_construction = np.take_along_axis(construction[None, :, :], reference[:, :, None], axis=2)[:, :, 0]
        if comparator in {"prior_fixed", "pooled_fixed"}:
            reference_h = np.zeros_like(reference_loss)
        else:
            reference_h = np.where((reference == 0) | warm_pool, 0.0, .05 * reference_construction) + .05 * topology_ms[None, :]
        delta = (reference_loss + reference_h - selected_loss - selected_h) * counts
        seed_totals = np.stack([np.sum(delta[:, positions], axis=1) for positions in seed_groups], axis=1)
        seed_counts = np.stack([np.sum(counts[:, positions], axis=1) for positions in seed_groups], axis=1)
        gains[comparator] = np.sum(seed_totals, axis=1) / np.sum(seed_counts, axis=1)
        reference_failure = np.take_along_axis(failures[None, :, :], reference[:, :, None], axis=2)[:, :, 0]
        reference_churn = np.take_along_axis(churn[None, :, :], reference[:, :, None], axis=2)[:, :, 0]
        reliability[comparator] = np.stack((
            np.sum((selected_failure - reference_failure) * counts, axis=1) / np.sum(counts, axis=1),
            np.sum((selected_churn - reference_churn) * counts, axis=1) / np.sum(counts, axis=1),
            _weighted_p95(selected_loss + selected_h, counts) - _weighted_p95(reference_loss + reference_h, counts),
        ), axis=1)
    return gains, reliability


def _timing_stop(instances: Sequence[Instance], reason: str, bootstrap_samples: int, error: str | None = None) -> dict[str, Any]:
    return {"schema_version": "stage-j.complementarity.v1", "decision": "STOP_AT_FIXED_OR_RULE",
            "complete": False, "instances": len(instances), "gate_reasons": [reason], "error": error,
            "bootstrap_samples": bootstrap_samples, "bootstrap_valid_draws": 0,
            "bootstrap_seed": BOOTSTRAP_SEED, "bootstrap_rng": "numpy.random.PCG64",
            "selector_timing_scope": "isolated_raw_t0_feature_extraction_transform_and_knn",
            "physical_safety_shield": "UNKNOWN", "evaluation_scope": "SCOPED_DIAGNOSTIC",
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False, "no_T2_claim": True}


def analyze(rows: Sequence[dict[str, Any]], *, bootstrap_samples: int = 10000, require_complete: bool = True,
            timing_evidence: dict[str, Any] | None = None, jc_input_sha256: str | None = None,
            warm_pool: bool = False) -> dict[str, Any]:
    if bootstrap_samples < 1:
        raise ValueError("bootstrap_samples must be positive")
    instances, errors = prepare_instances(rows, require_complete=require_complete)
    incomplete = bool(errors) or (require_complete and len(instances) != 60)
    if not instances or incomplete:
        reasons = sorted(set(errors + (["incomplete_evidence"] if len(instances) != 60 else [])))
        if not reasons:
            reasons = ["incomplete_evidence"]
        return {"schema_version": "stage-j.complementarity.v1", "decision": "STOP_AT_FIXED_OR_RULE",
                "gate_reasons": reasons, "complete": False, "instances": len(instances),
                "selector_timing_scope": "isolated_raw_t0_feature_extraction_transform_and_knn",
                "bootstrap_samples": int(bootstrap_samples), "bootstrap_seed": BOOTSTRAP_SEED,
                "bootstrap_rng": "numpy.random.PCG64", "bootstrap_valid_draws": 0,
                "bootstrap_draw_scope": "one_seed_vector_per_replicate_shared_across_oof_folds_and_topologies",
                "physical_safety_shield": "UNKNOWN", "evaluation_scope": "SCOPED_DIAGNOSTIC",
                "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False, "no_T2_claim": True}
    if timing_evidence is None or jc_input_sha256 is None:
        return _timing_stop(instances, "selector_timing_missing", bootstrap_samples)
    try:
        timing = validate_timing_evidence(instances, rows, timing_evidence, jc_input_sha256=jc_input_sha256)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        return _timing_stop(instances, "selector_timing_integrity", bootstrap_samples, str(exc))
    oof = evaluate_oof(instances, timing=timing, warm_pool=warm_pool)
    predictions = oof["predictions"]
    gains, reliability = _bootstrap_statistics(
        instances, bootstrap_samples, timing=timing, warm_pool=warm_pool)
    comparisons = {}
    for comparator in COMPARATORS:
        point = oof["seed_mean_gain"][comparator]
        samples, rel = np.array(gains[comparator]), np.array(reliability[comparator])
        comparisons[comparator] = {"mean_net_gain": float(np.mean(point)),
            "bootstrap_95_ci": [float(np.percentile(samples, 2.5)), float(np.percentile(samples, 97.5))] if len(samples) else [float(np.mean(point)), float(np.mean(point))],
            "exploratory_wilcoxon_p": _wilcoxon(point),
            "win_tie_loss": [int(np.sum(point > 1e-12)), int(np.sum(np.abs(point) <= 1e-12)), int(np.sum(point < -1e-12))],
            "noninferiority_upper95": {"failure_rate": float(np.percentile(rel[:, 0], 95)) if len(rel) else 0.0,
                                       "churn": float(np.percentile(rel[:, 1], 95)) if len(rel) else 0.0,
                                       "p95_loss": float(np.percentile(rel[:, 2], 95)) if len(rel) else 0.0}}
    reasons = list(errors)
    if len(instances) != 60 and require_complete:
        reasons.append("incomplete_evidence")
    if len({p["knn5_within_topology"] for p in predictions.values()}) < 2:
        reasons.append("ceiling_or_single_expert")
    if any(i.failures[predictions[(i.topology, i.seed)]["knn5_within_topology"]] > 0 for i in instances):
        reasons.append("selector_reliability_failure")
    beats_prior = comparisons["prior_fixed"]["bootstrap_95_ci"][0] > 0.0
    beats_pooled = comparisons["pooled_fixed"]["bootstrap_95_ci"][0] > 0.0
    beats_topology = comparisons["topology_rule"]["bootstrap_95_ci"][0] > 0.0
    if not beats_topology and (beats_prior or comparisons["prior_fixed"]["mean_net_gain"] > 0.0):
        reasons.append("topology_rule_sufficient")
    if not (beats_prior and beats_pooled and beats_topology):
        if "topology_rule_sufficient" not in reasons or not (beats_prior and beats_pooled):
            reasons.append("no_net_gain")
    if any(v > 0 for c in comparisons.values() for v in c["noninferiority_upper95"].values()):
        reasons.append("noninferiority_violation")
    controls = {}
    for mode in ("unified_change_budget", "unified_freeze_window"):
        control_instances = [i for i in instances if i.seed <= 91006]
        if control_instances and all(mode in i.mode_losses for i in control_instances):
            deltas, additional = [], []
            for i in control_instances:
                index = predictions[(i.topology, i.seed)]["knn5_within_topology"]
                deltas.append(float(i.mode_losses[mode][0] - i.mode_losses[mode][index]
                                    - _overhead(index, i, timing[(i.topology, i.seed)],
                                                selector="knn5_within_topology", warm_pool=warm_pool)))
                additional.append(float(i.mode_failures[mode][index] - i.mode_failures[mode][0]))
            controls[mode] = {"paired_net_mean_vs_p0": float(np.mean(deltas)), "additional_failures": float(np.sum(np.maximum(additional, 0)))}
            if controls[mode]["paired_net_mean_vs_p0"] < 0 or controls[mode]["additional_failures"] > 0:
                reasons.append("guard_harm")
        elif require_complete:
            reasons.append("incomplete_evidence")
    reasons = sorted(set(reasons))
    return {"schema_version": "stage-j.complementarity.v1", "decision": "PASS_TO_JE" if not reasons else "STOP_AT_FIXED_OR_RULE",
            "gate_reasons": reasons, "complete": not errors, "primary_mode": "native", "instances": len(instances),
            "bootstrap_samples": int(bootstrap_samples), "bootstrap_seed": BOOTSTRAP_SEED,
            "bootstrap_rng": "numpy.random.PCG64", "bootstrap_attempt_cap": BOOTSTRAP_ATTEMPT_CAP,
            "bootstrap_draw_scope": "one_seed_vector_per_replicate_shared_across_oof_folds_and_topologies",
            "bootstrap_valid_draws": int(len(gains[COMPARATORS[0]])),
            "jc_input_sha256": jc_input_sha256, "jc_rows_sha256": rows_identity(rows),
            "selector_timing_evidence_sha256": timing_evidence["evidence_sha256"],
            "selector_timing_scope": "isolated_raw_t0_feature_extraction_transform_and_knn",
            "selector_inference_ms_by_instance": {f"{topology}:{seed}": value["knn_ms"]
                                                  for (topology, seed), value in timing.items()},
            "topology_lookup_ms_by_instance": {f"{topology}:{seed}": value["topology_lookup_ms"]
                                               for (topology, seed), value in timing.items()},
            "prior_fixed": PRIOR_FIXED, "selector": "knn5_within_topology", "overhead_model": {
            "cold_nonresident_construction": not warm_pool, "warm_pool_sensitivity": warm_pool,
            "fixed_comparator_inference_ms": 0.0, "construction_charge_count": 1,
            "formula": "0.05*(per_instance_median_inference_ms + 1[selected != V18_EA_JOINT]*selected_construction_ms)",
            "topology_rule_inference": "independently measured fitted topology lookup only",
            "bootstrap_timing": "same held-out per-instance medians as point and control scoring"},
            "G_PI": oof["G_PI"], "G_obs": oof["G_obs"], "selected_expert_frequencies": oof["selected_expert_frequencies"],
            "comparisons": comparisons, "controls": controls,
            "predictions": {f"{topology}:{seed}": value for (topology, seed), value in predictions.items()},
            "wilcoxon_scope": "exploratory shared-fold OOF seed means; no iid-episode claim",
            "physical_safety_shield": "UNKNOWN", "evaluation_scope": "SCOPED_DIAGNOSTIC",
            "actuation_enabled": False, "field_acceptance": False, "formal_acceptance": False, "no_T2_claim": True}


__all__ = [
    "COMPARATORS", "EXPERT_ORDER", "FEATURE_NAMES", "NATIVE_PARITY_KEYS", "PRIOR_FIXED", "Instance",
    "TIMING_SCHEMA", "TIMING_SAMPLES", "TIMING_WARMUP_RUNS", "TIMING_HISTORICAL_COMMIT",
    "analyze", "canonical_sha256", "evaluate_oof", "fit_selectors", "lookup_topology", "predict_instance",
    "prepare_instances", "rows_identity", "select_knn", "selector_implementation_identity",
    "selector_model_identity", "timing_evidence_identity", "validate_timing_evidence",
]
