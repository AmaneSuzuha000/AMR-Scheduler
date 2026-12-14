"""Deterministic, execution-constrained safe repair selection.

The selector deliberately keeps the learned part to an offline linear model.  Every
candidate still carries its immutable execution evidence and is checked before the
model is allowed to rank it.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from json import dumps
from math import comb, isfinite
from struct import pack
from time import perf_counter_ns
from typing import Callable, Iterable

import numpy as np

COST_DIMENSIONS = (
    "makespan", "sum_T", "sum_W", "deadhead", "peak_utilization",
    "reservation_count", "max_T", "blocked_vehicle_seconds",
)
_COST_COUNT = len(COST_DIMENSIONS)
_MODEL_SCHEMA = 1


@dataclass(frozen=True, slots=True)
class LearnedRepairConfig:
    learned_repair_enabled: bool = False
    repair_training_enabled: bool = False
    max_candidates: int = 32
    ridge: float = 1e-3

    def __post_init__(self) -> None:
        if self.max_candidates < 1 or not isfinite(self.ridge) or self.ridge <= 0:
            raise ValueError("max_candidates must be positive and ridge must be finite and positive")



def _canon_float(value: float) -> float:
    """Canonicalize signed zero (-0.0 -> +0.0) so value hashes match IEEE numeric equality."""
    v = float(value)
    return 0.0 if v == 0.0 else v


def _costs(values: Iterable[float], name: str) -> tuple[float, ...]:
    result = tuple(_canon_float(value) for value in values)
    if len(result) != _COST_COUNT:
        raise ValueError(f"{name} must contain exactly {_COST_COUNT} costs")
    if any(not isfinite(value) or value < 0 for value in result):
        raise ValueError(f"{name} must contain finite nonnegative costs")
    return result


@dataclass(frozen=True, slots=True)
class SafeRepair:
    key: bytes
    snapshot_hash: bytes
    proof_hash: bytes
    costs: tuple[float, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.key, bytes) or not isinstance(self.snapshot_hash, bytes):
            raise TypeError("key and snapshot_hash must be bytes")
        if not isinstance(self.proof_hash, bytes):
            raise TypeError("proof_hash must be bytes")
        object.__setattr__(self, "costs", _costs(self.costs, "costs"))


@dataclass(frozen=True, slots=True)
class RepairModel:
    schema: int
    weights: tuple[float, ...]
    sha256: str
    train_provenance_sha256: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "weights", tuple(float(value) for value in self.weights))


@dataclass(frozen=True, slots=True)
class RolloutPair:
    baseline_costs: tuple[float, ...]
    cand_a_costs: tuple[float, ...]
    cand_b_costs: tuple[float, ...]
    j_a: float
    j_b: float
    rollout_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("baseline_costs", "cand_a_costs", "cand_b_costs"):
            object.__setattr__(self, name, _costs(getattr(self, name), name))
        object.__setattr__(self, "j_a", _canon_float(self.j_a))
        object.__setattr__(self, "j_b", _canon_float(self.j_b))
        if not isfinite(self.j_a) or not isfinite(self.j_b):
            raise ValueError("rollout objectives must be finite")
        if self.rollout_id is not None and (not isinstance(self.rollout_id, str) or not self.rollout_id.strip()):
            raise ValueError("rollout_id must be a non-empty string when provided")


def extract_features(baseline_costs, candidate_costs) -> tuple[float, ...]:
    """Return the bounded, positive-rescaling-invariant projected improvement map."""
    baseline = _costs(baseline_costs, "baseline_costs")
    candidate = _costs(candidate_costs, "candidate_costs")
    values = []
    for before, after in zip(baseline, candidate):
        denominator = before + after
        value = 0.0 if denominator == 0.0 else (before - after) / denominator
        values.append(max(-1.0, min(1.0, value)))
    return tuple(values)


def extract_features_v2(baseline_costs, candidate_costs) -> tuple[float, ...]:
    """Six pre-decision relative costs and their 21 bounded quadratic terms.

    The six dimensions follow COST_DIMENSIONS order through reservation_count.
    Each coordinate is invariant to independent positive changes of cost units.
    """
    baseline = _costs(baseline_costs, "baseline_costs")
    candidate = _costs(candidate_costs, "candidate_costs")
    values = []
    for base, cand in zip(baseline[:6], candidate[:6]):
        scale = max(abs(base), abs(cand))
        b, c = (base / scale, cand / scale) if scale else (0.0, 0.0)
        denominator = b + c
        value = (b - c) / denominator if denominator else 0.0
        values.append(_canon_float(max(-1.0, min(1.0, value))))
    z = tuple(values)
    return z + tuple(z[i] * z[j] for i in range(6) for j in range(i, 6))


def fit_v2(pairs, ridge=1e-3):
    return fit(pairs, ridge, schema=2)


def select_v2(snapshot_hash, baseline_costs, candidates, model, *, expected_proof_fn=None):
    return select(snapshot_hash, baseline_costs, candidates, model, expected_proof_fn=expected_proof_fn)


def evaluate_survival_gates_v2(**kwargs):
    return evaluate_survival_gates(**dict(kwargs, schema=2))


def compute_model_sha256(schema: int, weights: Iterable[float]) -> str:
    """Seal legacy binary64 bytes or schema-2 sorted JSON with binary64 hex values."""
    values = tuple(float(value) for value in weights)
    if schema == 2:
        payload = dumps({"schema": 2, "weights": [_canon_float(v).hex() for v in values]},
                        sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return sha256(payload).hexdigest()
    canonical_schema = dumps({"schema": int(schema)}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload = canonical_schema + b"\x00" + b"".join(pack("<d", value) for value in values)
    return sha256(payload).hexdigest()


def verify_model(model: RepairModel) -> bool:
    if not isinstance(model, RepairModel) or model.schema not in (1, 2):
        return False
    if len(model.weights) != (27 if model.schema == 2 else _COST_COUNT) or any(not isfinite(value) for value in model.weights):
        return False
    if not isinstance(model.sha256, str) or len(model.sha256) != 64:
        return False
    return model.sha256 == compute_model_sha256(model.schema, model.weights)


def _pair_sort_key(pair: RolloutPair):
    return (pair.baseline_costs, pair.cand_a_costs, pair.cand_b_costs,
            float(pair.j_a), float(pair.j_b), pair.rollout_id or "")


def _pair_provenance_keys(pair: RolloutPair) -> tuple[str, ...]:
    """Return value- and provenance-based keys independent of Python object identity or signed zero."""
    keys: list[str] = []
    if pair.rollout_id is not None:
        keys.append(f"id:{pair.rollout_id}")
    side_a = (tuple(_canon_float(v) for v in pair.cand_a_costs), _canon_float(pair.j_a))
    side_b = (tuple(_canon_float(v) for v in pair.cand_b_costs), _canon_float(pair.j_b))
    first, second = (side_a, side_b) if side_a <= side_b else (side_b, side_a)
    base_canon = tuple(_canon_float(v) for v in pair.baseline_costs)
    payload = b"".join(
        pack("<d", _canon_float(v))
        for v in (*base_canon, *first[0], first[1], *second[0], second[1])
    )
    keys.append("val:" + sha256(payload).hexdigest())
    base_payload = b"".join(pack("<d", v) for v in base_canon)
    keys.append("base:" + sha256(base_payload).hexdigest())
    return tuple(keys)


def _dataset_provenance_sha256(pairs: Iterable[RolloutPair]) -> str:
    """Compute a deterministic digest of the ordered rollout dataset provenance."""
    ordered = sorted(tuple(pairs), key=_pair_sort_key)
    tokens = [",".join(_pair_provenance_keys(pair)) for pair in ordered]
    return sha256("\n".join(tokens).encode("utf-8")).hexdigest()


def fit(pairs: list[RolloutPair], ridge: float = 1e-3, *, schema: int = 1) -> RepairModel:
    """Fit the sealed offline pairwise ridge model in deterministic float64 arithmetic."""
    if not isfinite(float(ridge)) or ridge <= 0:
        raise ValueError("ridge must be finite and positive")
    if schema not in (1, 2):
        raise ValueError("unsupported model schema")
    feature_map = extract_features_v2 if schema == 2 else extract_features
    dimension = 27 if schema == 2 else _COST_COUNT
    ordered = sorted(tuple(pairs), key=_pair_sort_key)
    rows = []
    targets = []
    for pair in ordered:
        phi_a = np.asarray(feature_map(pair.baseline_costs, pair.cand_a_costs), dtype=np.float64)
        phi_b = np.asarray(feature_map(pair.baseline_costs, pair.cand_b_costs), dtype=np.float64)
        denominator = float(pair.j_a) + float(pair.j_b)
        target = 0.0 if denominator == 0.0 else (float(pair.j_b) - float(pair.j_a)) / denominator
        rows.append(phi_a - phi_b)
        targets.append(target)
    X = np.asarray(rows, dtype=np.float64).reshape((-1, dimension))
    y = np.asarray(targets, dtype=np.float64)
    gram = X.T @ X + float(ridge) * np.eye(dimension, dtype=np.float64)
    if schema == 2:
        factor = np.linalg.cholesky(gram)
        theta = np.linalg.solve(factor.T, np.linalg.solve(factor, X.T @ y))
    else:
        theta = np.linalg.solve(gram, X.T @ y) if rows else np.zeros(dimension, dtype=np.float64)
    weights = tuple(float(value) for value in theta)
    return RepairModel(
        schema,
        weights,
        compute_model_sha256(schema, weights),
        train_provenance_sha256=_dataset_provenance_sha256(ordered),
    )


def _proof_is_valid(expected_proof_fn: Callable | None, snapshot_hash: bytes, candidate: SafeRepair) -> bool:
    if expected_proof_fn is None:
        return True
    try:
        try:
            return bool(expected_proof_fn(candidate))
        except TypeError:
            return bool(expected_proof_fn(snapshot_hash, candidate))
    except Exception:
        return False


def _safe_candidates(snapshot_hash: bytes, candidates: tuple[SafeRepair, ...], expected_proof_fn):
    if len(candidates) > 32:
        raise ValueError("at most 32 repair candidates are permitted")
    return tuple(candidate for candidate in candidates
                 if candidate.snapshot_hash == snapshot_hash
                 and _proof_is_valid(expected_proof_fn, snapshot_hash, candidate))


def _greedy_key(baseline_costs, candidate: SafeRepair):
    phi = extract_features(baseline_costs, candidate.costs)
    return (sum(candidate.costs), -sum(phi), candidate.key)


def select(snapshot_hash: bytes, baseline_costs: tuple[float, ...], candidates: tuple[SafeRepair, ...],
           model: RepairModel, *, expected_proof_fn=None) -> bytes | None:
    """Select a proof-valid repair with lexicographic deterministic ties."""
    baseline = _costs(baseline_costs, "baseline_costs")
    safe = _safe_candidates(snapshot_hash, tuple(candidates), expected_proof_fn)
    if not safe:
        return None
    if not verify_model(model):
        return min(safe, key=lambda candidate: _greedy_key(baseline, candidate)).key
    feature_map = extract_features_v2 if model.schema == 2 else extract_features
    weights = np.asarray(model.weights, dtype=np.float64)
    ranked = []
    for candidate in safe:
        score = float(weights @ np.asarray(feature_map(baseline, candidate.costs), dtype=np.float64))
        ranked.append((score, candidate.key, candidate))
    return max(ranked, key=lambda row: (row[0], tuple(-byte for byte in row[1])))[2].key


class LearnedRepairSelector:
    """Small object wrapper for callers that keep a selector configuration."""

    def __init__(self, config: LearnedRepairConfig = LearnedRepairConfig()):
        self.config = config

    @staticmethod
    def extract_features(baseline_costs, candidate_costs):
        return extract_features(baseline_costs, candidate_costs)

    @staticmethod
    def fit(pairs, ridge=1e-3):
        return fit(pairs, ridge)

    @staticmethod
    def select(snapshot_hash, baseline_costs, candidates, model, *, expected_proof_fn=None):
        return select(snapshot_hash, baseline_costs, candidates, model, expected_proof_fn=expected_proof_fn)


def _sign_test_p_value(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0 or wins <= 0:
        return 1.0
    return sum(comb(n, k) for k in range(wins, n + 1)) / (2 ** n)


def evaluate_survival_gates(
    *, pairs: Iterable[RolloutPair] = (), train_pairs: Iterable[RolloutPair] | None = None,
    test_pairs: Iterable[RolloutPair] | None = None, candidates=(), snapshot_hash: bytes = b"snapshot",
    model: RepairModel | None = None, expected_proof_fn=None, latency_samples: int = 128,
    unsafe_commits: int = 0, stale_proof_rejections: int = 0, throughput_regression: bool = False,
    max_turnaround_regression: bool = False, baselines: dict | None = None, schema: int = 1,
) -> dict:
    """Evaluate G0--G4 from supplied paired evidence and return every measured gate."""
    all_pairs = tuple(pairs)
    train = tuple(train_pairs) if train_pairs is not None else all_pairs
    test = tuple(test_pairs) if test_pairs is not None else all_pairs
    trained = model or fit(list(train), schema=schema)
    digest_ok = verify_model(trained)
    train_keys = {key for pair in train for key in _pair_provenance_keys(pair)}
    test_keys = {key for pair in test for key in _pair_provenance_keys(pair)}
    disjoint = bool(train) and bool(test) and train_keys.isdisjoint(test_keys)
    expected_train_prov = _dataset_provenance_sha256(train)
    provenance_ok = (trained.train_provenance_sha256 is not None
                     and trained.train_provenance_sha256 == expected_train_prov)
    safe = tuple(candidates)
    timings = []
    for _ in range(max(1, int(latency_samples))):
        start = perf_counter_ns()
        select(snapshot_hash, tuple(_costs(test[0].baseline_costs, "baseline_costs")) if test else (0.0,) * 8,
               safe, trained, expected_proof_fn=expected_proof_fn)
        timings.append((perf_counter_ns() - start) / 1_000_000.0)
    ordered_times = sorted(timings)
    percentile = lambda q: ordered_times[min(len(ordered_times) - 1, int(q * len(ordered_times)))]
    wins = losses = ties = 0
    deltas = []
    selector_bound_decisions = 0
    for idx, pair in enumerate(test):
        cand_a = SafeRepair(b"a", snapshot_hash, f"eval-a-{idx}".encode(), pair.cand_a_costs)
        cand_b = SafeRepair(b"b", snapshot_hash, f"eval-b-{idx}".encode(), pair.cand_b_costs)
        chosen = select(snapshot_hash, pair.baseline_costs, (cand_a, cand_b), trained)
        selector_bound_decisions += 1
        if chosen == b"a":
            j_selected = float(pair.j_a)
            delta = j_selected - float(pair.j_b)
        elif chosen == b"b":
            # Selector chose the comparator B; zero phantom gain over comparator B.
            delta = 0.0
        else:
            # Selector failed to pick any admissible candidate; count as a loss.
            losses += 1
            continue
        deltas.append(delta)
        if delta < 0:
            wins += 1
        elif delta > 0:
            losses += 1
        else:
            ties += 1
    p_value = _sign_test_p_value(wins, losses)
    g3 = (selector_bound_decisions == len(test)) and (len(test) > 0) and (p_value < (0.05 / 6.0))
    g0 = disjoint and digest_ok and provenance_ok
    g1 = unsafe_commits == 0 and stale_proof_rejections == 0
    g2 = max(timings) < 1.0
    g4 = not throughput_regression and not max_turnaround_regression
    result = {
        "promoted": bool(g0 and g1 and g2 and g3 and g4),
        "G0": {"passed": g0, "disjoint_train_test": disjoint, "model_sha256": trained.sha256,
               "reproducible_model_digest": digest_ok,
               "model_train_provenance_ok": provenance_ok},
        "G1": {"passed": g1, "unsafe_commits": unsafe_commits,
               "stale_proof_rejections": stale_proof_rejections},
        "G2": {"passed": g2, "p50_ms": percentile(.50), "p99_ms": percentile(.99),
               "max_ms": max(timings)},
        "G3": {"passed": g3, "wins": wins, "ties": ties, "losses": losses,
               "sign_test_p": p_value, "alpha": 0.05 / 6.0,
               "mean_J_delta": sum(deltas) / len(deltas) if deltas else 0.0},
        "G4": {"passed": g4, "throughput_regression": throughput_regression,
               "max_turnaround_regression": max_turnaround_regression},
        "comparators": tuple(baselines or ("Greedy-Best-Proxy", "Round-Robin", "V5-Full-Counterfactual")),
    }
    return result


__all__ = [
    "COST_DIMENSIONS", "LearnedRepairConfig", "SafeRepair", "RepairModel", "RolloutPair",
    "LearnedRepairSelector", "compute_model_sha256", "verify_model", "extract_features", "fit",
    "select", "evaluate_survival_gates", "extract_features_v2", "fit_v2", "select_v2",
    "evaluate_survival_gates_v2",
]
