"""Recompute descriptive statistics from the four sealed Stage G result files."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import statistics
import tempfile
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from tools.stage_j.export_git_assets import ExportError, external_output_directory

SCHEMA_VERSION = "stage-j.legacy-results.v1"
REPORT_FILENAME = "recomputed_results.json"
INPUT_PATHS = {
    "G3": Path("results/g3_fresh_blind_holdout.csv"),
    "G5": Path("results/g5_pristine_blind_holdout.csv"),
    "G4": Path("results/g4_val72_repair_ablation.csv"),
    "G2": Path("docs/research/stage_g2_holdout_confirmatory.json"),
}
EXPECTED_ROWS = {"G3": 1440, "G5": 1440, "G4": 576, "G2": 450}
EXPECTED_GROUP_SIZES = {"G3": 120, "G5": 120, "G4": 72, "G2": 75}
EXPECTED_GROUP_COUNTS = {"G3": 12, "G5": 12, "G4": 8, "G2": 6}

# Direction refers to optimization preference, not to the sign of the values.
COST = "cost"
BENEFIT = "benefit"
NEUTRAL = "neutral"
COMMON_METRICS: dict[str, tuple[str, str]] = {
    "net_obj": (COST, "objective_units"),
    "total_obj": (COST, "objective_units"),
    "h1": (COST, "objective_units"),
    "cmax": (COST, "dataset_native_time_units"),
    "task_tardiness_cost": (COST, "objective_units"),
    "op_tardiness_cost": (COST, "objective_units"),
    "unfinished_task_penalty": (COST, "objective_units"),
    "unfinished_op_penalty": (COST, "objective_units"),
    "churn_cost": (COST, "objective_units"),
    "compute_cost": (COST, "objective_units"),
    "churn": (COST, "replan_or_change_count"),
    "task_comp": (BENEFIT, "completion_fraction"),
    "prod_comp": (BENEFIT, "completion_fraction"),
    "decision_count": (NEUTRAL, "decision_count"),
    "mean_decision_ms": (COST, "milliseconds"),
    "decision_ms_p95": (COST, "milliseconds"),
    "decision_ms_p99": (COST, "milliseconds"),
    "expired_windows": (COST, "window_count"),
    "transaction_rejections": (COST, "rejection_count"),
    "ticks": (COST, "simulation_ticks"),
    "replans": (COST, "replan_count"),
    "compute_ms": (COST, "milliseconds"),
    "wall_ms": (COST, "milliseconds"),
}
G2_METRICS: dict[str, tuple[str, str]] = {
    "wall_s": (COST, "seconds"),
    "completed_orders": (BENEFIT, "completed_order_count"),
    "weighted_tardiness_s": (COST, "seconds"),
    "order_exposure_seconds": (COST, "seconds"),
    "residual_work_s": (COST, "seconds"),
    "external_cost": (COST, "objective_units"),
    "repair_p99_ms": (COST, "milliseconds"),
    "dispatch_e2e_p99_ms": (COST, "milliseconds"),
    "turnaround.completed_cohort": (BENEFIT, "completed_order_count"),
    "turnaround.formal_cycle_mean_s": (COST, "seconds"),
    "turnaround.formal_cycle_max_s": (COST, "seconds"),
    "turnaround.formal_3h_compliant": (BENEFIT, "compliant_order_count"),
    "turnaround.system_flow_mean_s": (COST, "seconds"),
    "turnaround.system_flow_max_s": (COST, "seconds"),
    "turnaround.system_flow_3h_compliant": (BENEFIT, "compliant_order_count"),
    "turnaround.external_queue_mean_s": (COST, "seconds"),
}
REQUIRED_COLUMNS = {
    "G3": {
        "policy", "episode_key", "seed", "audit_passed", "net_obj", "churn", "churn_cost",
        "task_comp", "prod_comp", "decision_count", "mean_decision_ms",
    },
    "G5": {
        "policy", "episode_key", "seed", "audit_passed", "net_obj", "churn", "churn_cost",
        "task_comp", "prod_comp", "decision_count", "mean_decision_ms", "expired_windows",
        "transaction_rejections",
    },
    "G4": {
        "variant", "episode_key", "seed", "audit_passed", "net_obj", "total_obj", "churn",
        "churn_cost", "replans", "compute_ms", "wall_ms",
    },
}
G2_REQUIRED = {
    "stratum", "seed", "arm", "constraint_status", "wall_s", "completed_orders",
    "weighted_tardiness_s", "order_exposure_seconds", "residual_work_s", "external_cost",
    "repair_p99_ms", "dispatch_e2e_p99_ms", "turnaround",
}


class RecomputeError(RuntimeError):
    """An input schema or numeric invariant prevents truthful recomputation."""


def _reject_nonfinite(value: str) -> None:
    raise RecomputeError(f"non-finite JSON number in source: {value}")


def percentile(values: Sequence[float], probability: float) -> float:
    """Linearly interpolated empirical quantile at index ``(n - 1) * q``."""

    if not values:
        raise ValueError("percentile requires at least one value")
    if not 0.0 <= probability <= 1.0:
        raise ValueError("probability must be in [0, 1]")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def empirical_cvar(
    values: Sequence[float], direction: str = COST, tail_probability: float = 0.95
) -> float:
    """Mean of the worst empirical tail, including a fractional boundary observation.

    Each observation has weight ``1/n``.  Costs sort descending and benefits sort
    ascending, so this is the upper 5% cost tail or lower 5% benefit tail at 95%.
    """

    if not values:
        raise ValueError("CVaR requires at least one value")
    if direction not in {COST, BENEFIT}:
        raise ValueError("CVaR direction must be cost or benefit")
    if not 0.0 <= tail_probability < 1.0:
        raise ValueError("tail_probability must be in [0, 1)")
    if any(not math.isfinite(value) for value in values):
        raise ValueError("CVaR values must be finite")
    ordered = sorted(values, reverse=direction == COST)
    tail_mass = len(ordered) * (1.0 - tail_probability)
    nearest_integer = round(tail_mass)
    if math.isclose(tail_mass, nearest_integer, rel_tol=0.0, abs_tol=1e-12):
        tail_mass = float(nearest_integer)
    whole = int(math.floor(tail_mass))
    fraction = tail_mass - whole
    weighted_sum = math.fsum(ordered[:whole])
    if fraction:
        weighted_sum += ordered[whole] * fraction
    return weighted_sum / tail_mass


def empirical_cvar95(values: Sequence[float], direction: str = COST) -> float:
    return empirical_cvar(values, direction=direction, tail_probability=0.95)


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).strip()
        if not text:
            return None
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _field(row: Mapping[str, Any], dotted_path: str) -> Any:
    value: Any = row
    for part in dotted_path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return None
        value = value[part]
    return value


def summarize_metric(
    rows: Sequence[Mapping[str, Any]], field: str, direction: str, unit: str
) -> dict[str, Any]:
    values: list[float] = []
    invalid = 0
    for row in rows:
        value = _finite_number(_field(row, field))
        if value is None:
            invalid += 1
        else:
            values.append(value)
    result: dict[str, Any] = {
        "unit": unit,
        "direction": direction,
        "raw_denominator": len(rows),
        "valid_count": len(values),
        "missing_or_nonfinite_count": invalid,
        "failed_rows_excluded": 0,
        "imputation": "NONE",
    }
    if not values:
        result.update(
            status="UNAVAILABLE",
            reason="no finite numeric observations; no zero or penalty was imputed",
        )
        return result
    result.update(
        status="OK",
        mean=statistics.fmean(values),
        standard_deviation=statistics.pstdev(values),
        standard_deviation_definition="population_ddof_0",
        p50=percentile(values, 0.50),
        p90=percentile(values, 0.90),
        p95=percentile(values, 0.95),
        p99=percentile(values, 0.99),
        minimum=min(values),
        maximum=max(values),
    )
    if direction in {COST, BENEFIT}:
        result["cvar95"] = empirical_cvar95(values, direction)
        result["cvar95_definition"] = (
            "worst_5_percent_empirical_tail_mean_with_fractional_boundary_weight"
        )
    else:
        result["cvar95"] = "UNAVAILABLE"
        result["cvar95_reason"] = "optimization direction is neutral"
    return result


def _strict_bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip() in {"True", "False"}:
        return value.strip() == "True"
    raise RecomputeError(f"invalid {field} value: {value!r}")


def _pair_key_text(key: tuple[str, ...]) -> str:
    return "|".join(key)


def analyze_records(
    dataset: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    group_column: str,
    pair_fields: Sequence[str],
    metrics: Mapping[str, tuple[str, str]],
    failure: Callable[[Mapping[str, Any]], bool],
    expected_group_size: int | None = None,
) -> dict[str, Any]:
    """Analyze raw rows without dropping failures or repairing missing pair cells."""

    groups: dict[str, list[Mapping[str, Any]]] = {}
    keyed_cells: dict[tuple[str, tuple[str, ...]], int] = {}
    all_pairs: set[tuple[str, ...]] = set()
    failed_count = 0
    for row in rows:
        if group_column not in row or any(field not in row for field in pair_fields):
            raise RecomputeError(f"{dataset}: missing group or pairing field")
        group = str(row[group_column])
        pair = tuple(str(row[field]) for field in pair_fields)
        if not group or any(not item for item in pair):
            raise RecomputeError(f"{dataset}: empty group or pairing field")
        groups.setdefault(group, []).append(row)
        keyed_cells[(group, pair)] = keyed_cells.get((group, pair), 0) + 1
        all_pairs.add(pair)
        if failure(row):
            failed_count += 1

    duplicates = [
        {"group": group, "pair_key": _pair_key_text(pair), "count": count}
        for (group, pair), count in sorted(keyed_cells.items())
        if count > 1
    ]
    missing: list[dict[str, str]] = []
    for group in sorted(groups):
        observed = {pair for candidate_group, pair in keyed_cells if candidate_group == group}
        for pair in sorted(all_pairs - observed):
            missing.append({"group": group, "pair_key": _pair_key_text(pair)})

    group_results: dict[str, Any] = {}
    for group in sorted(groups):
        group_rows = groups[group]
        group_results[group] = {
            "raw_denominator": len(group_rows),
            "expected_raw_denominator": expected_group_size,
            "denominator_delta": (
                len(group_rows) - expected_group_size if expected_group_size is not None else None
            ),
            "failed_count": sum(1 for row in group_rows if failure(row)),
            "metrics": {
                field: summarize_metric(group_rows, field, direction, unit)
                for field, (direction, unit) in sorted(metrics.items())
            },
        }

    expected_rows = EXPECTED_ROWS.get(dataset)
    expected_group_count = EXPECTED_GROUP_COUNTS.get(dataset)
    return {
        "row_count": len(rows),
        "raw_denominator": len(rows),
        "expected_row_count": expected_rows,
        "row_count_delta": len(rows) - expected_rows if expected_rows is not None else None,
        "group_column": group_column,
        "groups": sorted(groups),
        "group_count": len(groups),
        "expected_group_count": expected_group_count,
        "group_count_delta": (
            len(groups) - expected_group_count if expected_group_count is not None else None
        ),
        "pairing_fields": list(pair_fields),
        "unique_pair_key_count": len(all_pairs),
        "unique_cell_count": len(keyed_cells),
        "duplicate_cell_count": sum(item["count"] - 1 for item in duplicates),
        "duplicate_cells": duplicates,
        "missing_pair_count": len(missing),
        "missing_pairs": missing,
        "failed_count": failed_count,
        "failure_policy": "failed rows remain in raw denominators; numeric values are never imputed",
        "metrics": {
            field: summarize_metric(rows, field, direction, unit)
            for field, (direction, unit) in sorted(metrics.items())
        },
        "by_group": group_results,
    }


def _churn_recompute(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    valid = 0
    invalid = 0
    mismatches: list[dict[str, Any]] = []
    churn_values: list[float] = []
    costs: list[float] = []
    for index, row in enumerate(rows):
        churn = _finite_number(row.get("churn"))
        cost = _finite_number(row.get("churn_cost"))
        if churn is None or cost is None:
            invalid += 1
            continue
        valid += 1
        churn_values.append(churn)
        costs.append(cost)
        expected = 15.0 * churn
        if not math.isclose(cost, expected, rel_tol=0.0, abs_tol=1e-9):
            mismatches.append(
                {"row_index": index, "actual": cost, "recomputed": expected, "delta": cost - expected}
            )
    if not valid:
        return {
            "status": "UNAVAILABLE",
            "reason": "no rows with finite churn and churn_cost",
            "raw_denominator": len(rows),
            "missing_or_nonfinite_count": invalid,
        }
    return {
        "status": "OK",
        "identity": "churn_cost = 15 * churn",
        "raw_denominator": len(rows),
        "valid_count": valid,
        "missing_or_nonfinite_count": invalid,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "total_churn": math.fsum(churn_values),
        "total_churn_cost": math.fsum(costs),
        "recomputed_total_churn_cost": math.fsum(15.0 * value for value in churn_values),
    }


def _unavailable_comparison(reason: str) -> dict[str, str]:
    return {"status": "UNAVAILABLE", "reason": reason}


def _actual_delta(actual: float | None, legacy: Any) -> dict[str, Any]:
    legacy_number = _finite_number(legacy)
    if actual is None or legacy_number is None:
        return {
            "status": "UNAVAILABLE",
            "actual": actual if actual is not None else "UNAVAILABLE",
            "legacy": legacy if legacy is not None else "UNAVAILABLE",
            "reason": "actual or legacy aggregate is not a finite number",
        }
    delta = actual - legacy_number
    return {
        "status": "OK",
        "actual": actual,
        "legacy": legacy_number,
        "delta_actual_minus_legacy": delta,
        "within_two_decimal_source_rounding": abs(delta) <= 0.0050000001,
    }


def _metric_mean(group_result: Mapping[str, Any], field: str) -> float | None:
    metric = group_result["metrics"].get(field, {})
    value = metric.get("mean")
    return value if isinstance(value, (int, float)) else None


def compare_g2_summary(g2: Mapping[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    legacy_summary = source.get("summary")
    if not isinstance(legacy_summary, Mapping):
        return _unavailable_comparison("source has no summary object")
    fields = {
        "n": ("raw_denominator", None),
        "pass_count": ("pass_count", None),
        "completed_mean": ("completed_orders", "mean"),
        "tardiness_mean_s": ("weighted_tardiness_s", "mean"),
        "exposure_mean_s": ("order_exposure_seconds", "mean"),
        "formal_cycle_mean_s": ("turnaround.formal_cycle_mean_s", "mean"),
        "system_flow_mean_s": ("turnaround.system_flow_mean_s", "mean"),
        "external_queue_mean_s": ("turnaround.external_queue_mean_s", "mean"),
        "wall_mean_s": ("wall_s", "mean"),
        "repair_p99_median_ms": ("repair_p99_ms", "p50"),
        "repair_p99_max_ms": ("repair_p99_ms", "maximum"),
    }
    comparisons: dict[str, Any] = {}
    for arm, legacy_arm in sorted(legacy_summary.items()):
        actual_arm = g2["by_group"].get(arm)
        if not isinstance(legacy_arm, Mapping) or actual_arm is None:
            comparisons[arm] = _unavailable_comparison("legacy or actual arm is missing")
            continue
        arm_comparison: dict[str, Any] = {}
        for legacy_field, (actual_field, statistic) in fields.items():
            if actual_field == "raw_denominator":
                actual = float(actual_arm["raw_denominator"])
            elif actual_field == "pass_count":
                actual = float(actual_arm["raw_denominator"] - actual_arm["failed_count"])
            else:
                metric = actual_arm["metrics"].get(actual_field, {})
                value = metric.get(statistic or "mean")
                actual = float(value) if isinstance(value, (int, float)) else None
            arm_comparison[legacy_field] = _actual_delta(actual, legacy_arm.get(legacy_field))
        comparisons[arm] = arm_comparison
    return {
        "status": "OK",
        "definition_difference": (
            "source summary stores two-decimal rounded aggregates; recomputation uses raw full "
            "precision and population quantiles with linear interpolation"
        ),
        "by_arm": comparisons,
    }


def _wtl(differences: Iterable[float]) -> str:
    values = list(differences)
    wins = sum(value < 0 for value in values)
    ties = sum(value == 0 for value in values)
    losses = sum(value > 0 for value in values)
    return f"{wins}W/{ties}T/{losses}L"


def compare_g2_pairwise(
    rows: Sequence[Mapping[str, Any]], source: Mapping[str, Any]
) -> dict[str, Any]:
    legacy_pairwise = source.get("pairwise")
    if not isinstance(legacy_pairwise, Mapping):
        return _unavailable_comparison("source has no pairwise object")
    indexed = {(str(row["stratum"]), str(row["seed"]), str(row["arm"])): row for row in rows}
    pairs = sorted({(str(row["stratum"]), str(row["seed"])) for row in rows})
    comparisons: dict[str, Any] = {}
    for baseline, candidates in sorted(legacy_pairwise.items()):
        if not isinstance(candidates, Mapping):
            continue
        comparisons[baseline] = {}
        for candidate, legacy in sorted(candidates.items()):
            if not isinstance(legacy, Mapping):
                continue
            candidate_comparison: dict[str, Any] = {}
            for field, legacy_delta, legacy_wtl in (
                ("weighted_tardiness_s", "tardiness_delta_mean_s", "overall_wtl"),
                ("order_exposure_seconds", "exposure_delta_mean_s", None),
            ):
                differences: list[float] = []
                for stratum, seed in pairs:
                    base_row = indexed.get((stratum, seed, str(baseline)))
                    candidate_row = indexed.get((stratum, seed, str(candidate)))
                    base = _finite_number(base_row.get(field)) if base_row else None
                    value = _finite_number(candidate_row.get(field)) if candidate_row else None
                    if base is not None and value is not None:
                        differences.append(value - base)
                comparison: dict[str, Any] = {
                    "paired_valid_count": len(differences),
                    "delta_mean": _actual_delta(
                        statistics.fmean(differences) if differences else None,
                        legacy.get(legacy_delta),
                    ),
                    "sign_test": "UNAVAILABLE",
                    "sign_test_reason": "not recomputed; legacy Holm/sign-test definitions are not inferred",
                }
                if legacy_wtl is not None:
                    actual_wtl = _wtl(differences)
                    comparison["wtl"] = {
                        "actual": actual_wtl,
                        "legacy": legacy.get(legacy_wtl),
                        "matches": actual_wtl == legacy.get(legacy_wtl),
                    }
                candidate_comparison[field] = comparison
            comparisons[baseline][candidate] = candidate_comparison
    return {
        "status": "OK",
        "direction": "candidate minus baseline; negative is better for cost metrics",
        "definition_difference": (
            "actual WTL uses only the named raw cost difference. The legacy manifest declares "
            "paired lexicographic GlobalObjectiveEvaluator ranks, so legacy WTL need not match."
        ),
        "by_pair": comparisons,
    }


def compare_g2_by_stratum(
    rows: Sequence[Mapping[str, Any]], source: Mapping[str, Any]
) -> dict[str, Any]:
    legacy = source.get("by_stratum")
    if not isinstance(legacy, Mapping):
        return _unavailable_comparison("source has no by_stratum object")
    mapping = {
        "completed_mean": "completed_orders",
        "tardiness_mean_s": "weighted_tardiness_s",
        "exposure_mean_s": "order_exposure_seconds",
    }
    output: dict[str, Any] = {}
    for stratum, arms in sorted(legacy.items()):
        output[stratum] = {}
        if not isinstance(arms, Mapping):
            continue
        for arm, old_stats in sorted(arms.items()):
            selected = [
                row for row in rows if str(row["stratum"]) == stratum and str(row["arm"]) == arm
            ]
            output[stratum][arm] = {}
            for old_field, field in mapping.items():
                values = [_finite_number(row.get(field)) for row in selected]
                finite = [value for value in values if value is not None]
                actual = statistics.fmean(finite) if finite else None
                old_value = old_stats.get(old_field) if isinstance(old_stats, Mapping) else None
                output[stratum][arm][old_field] = _actual_delta(actual, old_value)
    return {"status": "OK", "by_stratum": output}


def analyze_g2(source: Mapping[str, Any]) -> dict[str, Any]:
    rows = source.get("rows")
    if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
        raise RecomputeError("G2 rows must be a list of objects")
    if rows:
        missing_columns = sorted(G2_REQUIRED - set(rows[0]))
        if missing_columns:
            raise RecomputeError(f"G2 missing required row fields: {missing_columns}")
        for index, row in enumerate(rows):
            missing = sorted(G2_REQUIRED - set(row))
            if missing:
                raise RecomputeError(f"G2 row {index} missing required fields: {missing}")
    result = analyze_records(
        "G2",
        rows,
        group_column="arm",
        pair_fields=("stratum", "seed"),
        metrics=G2_METRICS,
        failure=lambda row: row["constraint_status"] != "PASS",
        expected_group_size=EXPECTED_GROUP_SIZES["G2"],
    )
    result["source_sections"] = {
        key: {
            "json_type": type(source.get(key)).__name__,
            "item_count": len(source[key]) if isinstance(source.get(key), (list, dict)) else None,
        }
        for key in ("manifest", "summary", "by_stratum", "pairwise", "rows")
    }
    manifest = source.get("manifest")
    declared = manifest.get("total_runs") if isinstance(manifest, Mapping) else None
    result["source_declared_total_runs"] = declared
    result["declared_total_runs_delta"] = (
        len(rows) - declared if isinstance(declared, int) and not isinstance(declared, bool) else None
    )
    result["legacy_aggregate_comparison"] = {
        "summary": compare_g2_summary(result, source),
        "by_stratum": compare_g2_by_stratum(rows, source),
        "pairwise": compare_g2_pairwise(rows, source),
    }
    result["churn_recompute"] = _unavailable_comparison("G2 has no churn or churn_cost fields")
    return result


def analyze_csv(dataset: str, text: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames is None:
        raise RecomputeError(f"{dataset}: CSV has no header")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise RecomputeError(f"{dataset}: duplicate CSV column names")
    missing_columns = sorted(REQUIRED_COLUMNS[dataset] - set(reader.fieldnames))
    if missing_columns:
        raise RecomputeError(f"{dataset}: missing required columns: {missing_columns}")
    rows = list(reader)
    for index, row in enumerate(rows):
        if None in row or any(value is None for value in row.values()):
            raise RecomputeError(f"{dataset}: row {index + 2} has too many or too few columns")
    group_column = "policy" if dataset in {"G3", "G5"} else "variant"
    selected_metrics = {
        field: spec for field, spec in COMMON_METRICS.items() if field in reader.fieldnames
    }
    result = analyze_records(
        dataset,
        rows,
        group_column=group_column,
        pair_fields=("episode_key",),
        metrics=selected_metrics,
        failure=lambda row: not _strict_bool(row["audit_passed"], "audit_passed"),
        expected_group_size=EXPECTED_GROUP_SIZES[dataset],
    )
    result["columns"] = list(reader.fieldnames)
    result["churn_recompute"] = _churn_recompute(rows)
    result["legacy_aggregate_comparison"] = _unavailable_comparison(
        "no independent legacy aggregate summary for this CSV was supplied among the four inputs"
    )
    return result


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def recompute(input_paths: Mapping[str, Path] | None = None) -> dict[str, Any]:
    paths = dict(INPUT_PATHS if input_paths is None else input_paths)
    if set(paths) != set(INPUT_PATHS):
        raise RecomputeError(f"input keys must be exactly {sorted(INPUT_PATHS)}")
    raw: dict[str, bytes] = {}
    for name, path in paths.items():
        try:
            raw[name] = path.read_bytes()
        except OSError as exc:
            raise RecomputeError(f"cannot read {name} input {path}: {exc}") from exc

    datasets: dict[str, Any] = {}
    for name in ("G3", "G5", "G4"):
        try:
            text = raw[name].decode("utf-8-sig")
        except UnicodeError as exc:
            raise RecomputeError(f"{name}: input is not UTF-8") from exc
        datasets[name] = analyze_csv(name, text)
    try:
        g2_source = json.loads(
            raw["G2"].decode("utf-8-sig"), parse_constant=_reject_nonfinite
        )
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RecomputeError(f"G2: invalid UTF-8 JSON: {exc}") from exc
    if not isinstance(g2_source, Mapping):
        raise RecomputeError("G2: top level must be an object")
    datasets["G2"] = analyze_g2(g2_source)

    return {
        "schema_version": SCHEMA_VERSION,
        "actuation_enabled": False,
        "definitions": {
            "raw_denominator": "all input rows, including failed rows",
            "valid_values": "finite numeric observations; failed numeric rows are not discarded",
            "missing_values": "never replaced by zero, penalty, or any other imputed value",
            "standard_deviation": "population standard deviation (ddof=0)",
            "percentiles": "linear interpolation at (n-1)*q",
            "cvar95": (
                "worst empirical 5% tail mean; descending costs or ascending benefits, with "
                "fractional weight for the boundary observation"
            ),
            "paired_cell": "G3/G5 policy+episode_key; G4 variant+episode_key; G2 arm+stratum+seed",
        },
        "inputs": {
            name: {
                "path": paths[name].as_posix(),
                "size_bytes": len(raw[name]),
                "sha256": _sha256(raw[name]),
            }
            for name in sorted(paths)
        },
        "datasets": datasets,
        "combined_G3_G5": {
            "raw_denominator": datasets["G3"]["raw_denominator"]
            + datasets["G5"]["raw_denominator"],
            "expected_raw_denominator": EXPECTED_ROWS["G3"] + EXPECTED_ROWS["G5"],
            "unique_cell_count": datasets["G3"]["unique_cell_count"]
            + datasets["G5"]["unique_cell_count"],
            "failed_count": datasets["G3"]["failed_count"] + datasets["G5"]["failed_count"],
            "note": "G3 and G5 are read and summarized separately; only denominators are summed here",
        },
    }


def write_report(report: Mapping[str, Any], out_dir_value: Path) -> Path:
    out_dir = external_output_directory(out_dir_value)
    encoded = (
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode("utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    destination = out_dir / REPORT_FILENAME
    fd, temporary_name = tempfile.mkstemp(prefix=f".{REPORT_FILENAME}.", dir=out_dir)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return destination


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = recompute()
        destination = write_report(report, args.out_dir)
    except (RecomputeError, ExportError, OSError, ValueError) as exc:
        parser.exit(2, f"recomputation failed: {exc}\n")
    summary = {
        "status": "OK",
        "report": os.fspath(destination),
        "rows": {name: report["datasets"][name]["raw_denominator"] for name in ("G2", "G3", "G4", "G5")},
        "combined_G3_G5_rows": report["combined_G3_G5"]["raw_denominator"],
        "failed_rows": {
            name: report["datasets"][name]["failed_count"] for name in ("G2", "G3", "G4", "G5")
        },
    }
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
