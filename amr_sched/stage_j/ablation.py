"""Pure construction and detached telemetry helpers for the J5-dev ablation.

No result synthesis or cross-regime comparison is performed here.  Every arm is
an immutable ``dataclasses.replace`` of the complete physical reference config.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from math import fsum
from typing import Any

from amr_sched.algorithms.uok_rh import UokRhConfig, validate_calibrated_validation_config

REFERENCE_UOK_CONFIG = UokRhConfig(
    budget_ms=100.0,
    max_evals=256,
    deterministic_budget=True,
    n_search_scenarios=4,
    n_val_scenarios=4,
    use_crn=True,
    top_k_finalists=6,
    enable_hall_opportunity_price=True,
    enable_bay_guidance=False,
    enable_validation_gate=True,
    objective_variant="value",
    min_advantage_margin_s=5.0,
    lcb_z=1.0,
    latency_penalty_per_s=0.0,
    seed=20261217,
    epoch_index=0,
    calibrated_validation=False,
    validation_confidence=0.95,
)
MECHANISM_OVERRIDES: dict[str, dict[str, Any]] = {
    "no_hall_price": {"enable_hall_opportunity_price": False},
    "no_val_gate": {"enable_validation_gate": False},
    "lex_objective": {"objective_variant": "lex"},
    "lcb_z0": {"lcb_z": 0.0},
    "scen_1_1": {"n_search_scenarios": 1, "n_val_scenarios": 1},
    "no_crn": {"use_crn": False},
    "calibrated_val": {"calibrated_validation": True},
    "nominal_only": {
        "n_search_scenarios": 1, "n_val_scenarios": 0, "enable_validation_gate": False,
    },
}
ARM_NOTES = {
    "no_hall_price": "Disables rollout Hall price only; the greedy Hall candidate remains.",
    "no_val_gate": "Disables validation gate only; search LCB remains enabled.",
    "scen_1_1": "Nominal search plus one stochastic validation scenario (ID 1000).",
    "calibrated_val": "Antithetic two-block df=1 implementation; no empirical calibration claim.",
    "nominal_only": "True nominal-only search; pair against no_val_gate, not scen_1_1 alone.",
}


@dataclass(frozen=True, slots=True)
class AblationArm:
    case_id: str
    policy: str
    config: UokRhConfig | None
    family: str
    notes: tuple[str, ...] = ()

    def as_record(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id, "policy": self.policy,
            "uok_config": asdict(self.config) if self.config is not None else None,
            "family": self.family, "notes": list(self.notes),
        }


def _uok(case_id: str, family: str, **overrides: Any) -> AblationArm:
    config = replace(REFERENCE_UOK_CONFIG, **overrides)
    validate_calibrated_validation_config(config)
    notes = (ARM_NOTES[case_id],) if case_id in ARM_NOTES else ()
    return AblationArm(case_id, "uok_rh", config, family, notes)


def stress_ablation_arms() -> tuple[AblationArm, ...]:
    """Return exactly the 18 predeclared stress cells in deterministic order."""
    arms = [
        AblationArm("strong_decoupled", "strong_decoupled", None, "anchor"),
        AblationArm("h7_m0_bnb", "h7_m0_bnb", None, "anchor"),
        _uok("uok_ref", "reference"),
        *(_uok(name, "single_factor", **MECHANISM_OVERRIDES[name]) for name in MECHANISM_OVERRIDES),
        *(_uok(f"det_evals_{count}", "deterministic_work_frontier", max_evals=count)
          for count in (32, 64, 128)),
        *(_uok(f"wall_evals_{count}", "wall_clock_frontier", max_evals=count,
               deterministic_budget=False) for count in (32, 64, 128, 256)),
    ]
    if len(arms) != 18 or len({arm.case_id for arm in arms}) != 18:
        raise RuntimeError("stress ablation plan must contain exactly 18 unique arms")
    return tuple(arms)


def reference_epoch_matches(engine: Any, epoch: int) -> bool:
    """Check all 18 fields against the actual engine's epoch-specific override path."""
    actual = engine._uok_rh_epoch_config("uok_rh", epoch)
    expected = replace(REFERENCE_UOK_CONFIG, epoch_index=epoch)
    return actual == expected and len(asdict(actual)) == 18


def _quantiles(values: Sequence[float]) -> dict[str, float | None]:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return {"p50": None, "p95": None, "p99": None, "count": 0.0}

    def nearest(percentile: float) -> float:
        index = min(len(ordered) - 1, max(0, int(percentile * len(ordered) + 0.999999) - 1))
        return ordered[index]

    return {"p50": nearest(0.50), "p95": nearest(0.95), "p99": nearest(0.99),
            "count": float(len(ordered))}


def summarize_uok_telemetry(
    decision_traces: Sequence[Any], engine: Any, physical_trace: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate selection/commit records separately; never infer CI from truncation."""
    selected = 0
    applied = 0
    commit_failed = 0
    fallback = 0
    selected_pairs = 0
    committed_pairs = 0
    gate_reasons: Counter[str] = Counter()
    stop_reasons: Counter[str] = Counter()
    evals = 0
    truncation = 0
    for trace in decision_traces:
        phase = str(getattr(trace, "phase", ""))
        metadata = getattr(trace, "metadata", {})
        if phase == "SELECTED":
            selected += 1
            fallback += int(bool(getattr(trace, "fallback", False)))
            selected_pairs += len(getattr(trace, "selected", ()) or ())
            gate_reasons[str(getattr(trace, "reason", "UNKNOWN"))] += 1
            stop_reasons[str(metadata.get("stop_reason", "UNKNOWN"))] += 1
            evals += int(metadata.get("evals_used", 0))
        elif phase == "APPLIED":
            applied += 1
            committed_pairs += len(metadata.get("committed_pairs", ()))
        elif phase == "COMMIT_FAILED":
            commit_failed += 1
        truncation += int(metadata.get("trace_truncated", False))
    engine_metrics = dict(getattr(engine, "_uok_metrics", {}))
    solve_samples = list(getattr(engine, "_v400_latencies_ms", {}).get("exact_repair", ()))
    epochs = physical_trace.get("decision_epochs", []) if isinstance(physical_trace, Mapping) else []
    physical_truncation = sum(
        int(bool(row.get("truncated", False))) for row in epochs if isinstance(row, Mapping)
    )
    omitted_decisions = int(physical_trace.get("decision_traces_omitted", 0)) if isinstance(
        physical_trace, Mapping) else 0
    omitted_receipts = int(physical_trace.get("receipt_traces_omitted", 0)) if isinstance(
        physical_trace, Mapping) else 0
    latency_container = getattr(engine, "_v400_latencies_ms", {})
    latency_samples = latency_container.get("exact_repair", ())
    bounded = bool(getattr(latency_samples, "maxlen", None))
    return {
        "selected_decision_count": selected,
        "applied_decision_count": applied,
        "commit_failed_decision_count": commit_failed,
        "fallback_decision_count": fallback,
        "selected_pair_count": selected_pairs,
        "committed_pair_count": committed_pairs,
        "gate_reason_counts": dict(sorted(gate_reasons.items())),
        "stop_reason_counts": dict(sorted(stop_reasons.items())),
        "uok_evals_used_from_decision_traces": evals,
        "uok_evals_used_from_engine": engine_metrics.get("evals_used"),
        "candidates_screened": engine_metrics.get("uok_rh_candidates_screened"),
        "candidates_rolled_out": engine_metrics.get("uok_rh_candidates_rolled_out"),
        "solve_ms": _quantiles(solve_samples),
        "solve_ms_source": "engine._v400_latencies_ms.exact_repair; full UOK dispatch wall duration",
        "trace_truncation_count": truncation + physical_truncation + omitted_decisions,
        "physical_decision_traces_omitted": omitted_decisions,
        "physical_receipt_traces_omitted": omitted_receipts,
        "trace_complete": truncation + physical_truncation + omitted_decisions == 0,
        "solve_ms_coverage": (
            "BOUNDED_RETAINED_SAMPLES_NOT_COMPLETE"
            if bounded else "ALL_RETAINED_SAMPLES; COMPLETENESS_NOT_INDEPENDENTLY_CERTIFIED"
        ),
        "latency_sample_container": type(latency_samples).__name__,
        "ci_validity_inference": "NOT_INFERRED_FROM_AGGREGATE_OR_TRUNCATED_LOGS",
        "physical_epoch_count": len(epochs),
        "engine_last_gate_reason": engine_metrics.get("uok_rh_last_gate_reason"),
        "engine_last_stop_reason": engine_metrics.get("uok_rh_last_stop_reason"),
    }


def paired_completed_metrics(left: Mapping[str, Any], right: Mapping[str, Any]) -> dict[str, Any]:
    """Common-completed-ID neighbor-only differences, never counterfactual sums."""
    def completed(case: Mapping[str, Any]) -> dict[int, Mapping[str, Any]]:
        case = case.get("case", case)
        records = case.get("wagon_records")
        if records is None:
            legacy = case.get("objective_v1", {}).get("legacy_report", {})
            records = legacy.get("wagon_records", ())
        return {
            int(row["wagon_id"]): row for row in records
            if row.get("assembly_completed_s") is not None
        }

    lhs, rhs = completed(left), completed(right)
    common = sorted(set(lhs) & set(rhs))
    return {
        "common_completed_count": len(common),
        "left_only_completed_ids": sorted(set(lhs) - set(rhs)),
        "right_only_completed_ids": sorted(set(rhs) - set(lhs)),
        "process_s_right_minus_left": {
            str(wagon): float(rhs[wagon]["process_turnaround_s"])
            - float(lhs[wagon]["process_turnaround_s"])
            for wagon in common
        },
        "service_s_right_minus_left": {
            str(wagon): float(rhs[wagon]["service_turnaround_s"])
            - float(lhs[wagon]["service_turnaround_s"])
            for wagon in common
        },
        "mean_process_s_right_minus_left": (
            fsum(float(rhs[wagon]["process_turnaround_s"]) - float(lhs[wagon]["process_turnaround_s"])
                 for wagon in common) / len(common) if common else None
        ),
        "comparison_scope": "paired completed IDs only; neighbor-only; no summed counterfactual gains",
    }


__all__ = [
    "ARM_NOTES", "AblationArm", "MECHANISM_OVERRIDES", "REFERENCE_UOK_CONFIG",
    "paired_completed_metrics", "reference_epoch_matches", "stress_ablation_arms",
    "summarize_uok_telemetry",
]
