"""Semantic registry for UOK local scalar terms.

These terms remain local rollout diagnostics.  Registration does not make a
heuristic proxy an observed global cost or a calibrated shadow price.
"""
from __future__ import annotations

import warnings
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType


class TermRegistryWarning(UserWarning):
    """Non-fatal warning for potentially overlapping local proxies."""


@dataclass(frozen=True, slots=True)
class TermSpec:
    term_id: str
    target_component: str
    unit: str
    horizon: str
    event_scope: str
    observed_or_predicted: str
    overlap_group: str
    coefficient: float
    calibration_source: str
    clock_basis: str
    eligible_for_global_accounting: bool
    coefficient_source: str

    def __post_init__(self) -> None:
        for name in (
            'term_id', 'target_component', 'unit', 'horizon', 'event_scope',
            'observed_or_predicted', 'overlap_group', 'calibration_source',
            'clock_basis', 'coefficient_source',
        ):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise ValueError(f'{name} must be a nonempty string')
        if not isfinite(float(self.coefficient)) or self.coefficient < 0.0:
            raise ValueError('coefficient must be finite and nonnegative')
        if type(self.eligible_for_global_accounting) is not bool:
            raise ValueError('eligible_for_global_accounting must be bool')


def _term(
    term_id: str,
    target_component: str,
    unit: str,
    event_scope: str,
    overlap_group: str,
    coefficient: float,
    calibration_source: str,
    clock_basis: str,
    coefficient_source: str,
) -> TermSpec:
    return TermSpec(
        term_id=term_id,
        target_component=target_component,
        unit=unit,
        horizon='UOK rollout horizon_s; default 10800.0 s from snapshot.now_s',
        event_scope=event_scope,
        observed_or_predicted='PREDICTED_CAUSAL_ROLLOUT',
        overlap_group=overlap_group,
        coefficient=coefficient,
        calibration_source=calibration_source,
        clock_basis=clock_basis,
        eligible_for_global_accounting=False,
        coefficient_source=coefficient_source,
    )


TERM_SPECS: tuple[TermSpec, ...] = (
    _term(
        'tardiness', 'tardiness', 'weighted_seconds',
        'all snapshot wagons at predicted assembly completion',
        'order_completion_delay', 1.0,
        'algebraic UOK rollout definition; not an independent calibrated global loss',
        'predicted completion minus wagon.due_s; due-date clock',
        'rollout_prefix_action scalar: coefficient 1.0',
    ),
    _term(
        'integrated', 'integrated_tardiness', 'weighted_seconds',
        'all snapshot wagons; integrated only to rollout horizon_end',
        'order_completion_delay', 1.0 / 10800.0,
        'algebraic UOK rollout definition; default-horizon coefficient only',
        'min(predicted completion, horizon_end) versus max(now, due_s)',
        'rollout_prefix_action scalar: integrated / max(1.0, horizon_s)',
    ),
    _term(
        'e_3h', 'e_3h', 'seconds',
        'all snapshot wagons; paired local counter is RolloutOutcome.n_3h',
        'order_completion_delay', 1.0,
        'algebraic UOK rollout definition; n_3h/e_3h are not process-clock KPIs',
        'SERVICE: exogenous_release_s to predicted completion; n_3h uses the same SERVICE limit',
        'rollout_prefix_action scalar: coefficient 1.0',
    ),
    _term(
        'pre_tard', 'pre_tard_slack', 'dimensionless_weighted_proxy',
        'all snapshot wagons at predicted assembly completion',
        'order_completion_delay', 1.0,
        'fixed heuristic exposure transform; not an observed loss',
        'predicted completion and 600 s due-date slack transform',
        'rollout_prefix_action: weight * 10 * exposure**2; scalar coefficient 1.0',
    ),
    _term(
        'join_residual', 'join_residual', 'weighted_seconds',
        'all snapshot wagons beyond rollout horizon_end',
        'order_completion_delay', 1.0,
        'algebraic terminal residual proxy; overlaps other completion-delay terms',
        'predicted completion beyond rollout horizon_end',
        'rollout_prefix_action scalar: coefficient 1.0',
    ),
    _term(
        'corridor_delay', 'corridor_delay_sum', 'seconds',
        'assigned prefix plus deferred continuation transport legs',
        'transport_delay', 0.10,
        'local dispatch regularizer; not a separately observed global delay loss',
        'transport departure delay relative to max(now, leg.released_s)',
        'rollout_prefix_action argument delay_reg_w; default 0.10',
    ),
    _term(
        'self_cost', 'self_cost_sum', 'seconds_equivalent',
        'assigned prefix plus deferred continuation transport legs',
        'transport_delay', 0.05,
        'physical empty+loaded+2*dock travel-time proxy; not external_cost',
        'per-leg physical transport execution time',
        'rollout_prefix_action argument self_cost_reg_w; default 0.05',
    ),
    _term(
        'hall_opp_cost', 'hall_opp_cost', 'urgency_weighted_deficit_proxy',
        'worst temporal Hall cut over the action window; non-summing across cuts',
        'order_completion_delay', 120.0,
        'UNCALIBRATED_HEURISTIC_PROXY_NOT_A_SHADOW_PRICE',
        'temporal capacity deficit with urgency weights; no measured monetary/time shadow price',
        'rollout_prefix_action argument gamma_hall; default 120.0',
    ),
)

TERM_REGISTRY: Mapping[str, TermSpec] = MappingProxyType({spec.term_id: spec for spec in TERM_SPECS})
REQUIRED_TERM_IDS = frozenset(TERM_REGISTRY)


def _terms(registry: Mapping[str, TermSpec] | Iterable[TermSpec]) -> tuple[TermSpec, ...]:
    rows = tuple(registry.values() if isinstance(registry, Mapping) else registry)
    if any(not isinstance(row, TermSpec) for row in rows):
        raise TypeError('registry must contain TermSpec records')
    return rows


def audit_duplicate_accounting(
    registry: Mapping[str, TermSpec] | Iterable[TermSpec] = TERM_REGISTRY,
) -> tuple[str, ...]:
    """Return every global-accounting collision; local overlap alone is not fraud."""
    rows = _terms(registry)
    errors: list[str] = []
    by_group: dict[str, list[TermSpec]] = defaultdict(list)
    by_component: dict[str, list[TermSpec]] = defaultdict(list)
    for row in rows:
        if row.eligible_for_global_accounting:
            by_group[row.overlap_group].append(row)
            by_component[row.target_component].append(row)
    for group, terms in sorted(by_group.items()):
        if len(terms) > 1:
            errors.append(
                f'DUPLICATE_GLOBAL_LOSS group={group}: '
                + ','.join(sorted(row.term_id for row in terms))
            )
    for component, terms in sorted(by_component.items()):
        if len(terms) > 1:
            errors.append(
                f'DUPLICATE_GLOBAL_COMPONENT component={component}: '
                + ','.join(sorted(row.term_id for row in terms))
            )
    return tuple(errors)


def validate_term_registry(
    registry: Mapping[str, TermSpec] | Iterable[TermSpec] = TERM_REGISTRY,
) -> tuple[str, ...]:
    """Validate coverage and accounting; return and emit overlap warnings."""
    rows = _terms(registry)
    ids = [row.term_id for row in rows]
    duplicates = sorted({term_id for term_id in ids if ids.count(term_id) > 1})
    if duplicates:
        raise ValueError(f'duplicate term_id values: {duplicates}')
    missing = sorted(REQUIRED_TERM_IDS.difference(ids))
    if missing:
        raise ValueError(f'missing required UOK terms: {missing}')
    accounting_errors = audit_duplicate_accounting(rows)
    if accounting_errors:
        raise ValueError('; '.join(accounting_errors))
    messages: list[str] = []
    by_group: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        by_group[row.overlap_group].append(row.term_id)
    for group, term_ids in sorted(by_group.items()):
        if len(term_ids) > 1:
            message = (
                f'OVERLAPPING_LOCAL_PROXIES group={group}: '
                + ','.join(sorted(term_ids))
                + '; local scalar overlap is a warning, not permission for global accounting'
            )
            messages.append(message)
            warnings.warn(message, TermRegistryWarning, stacklevel=2)
    hall = next(row for row in rows if row.term_id == 'hall_opp_cost')
    if 'NOT_A_SHADOW_PRICE' not in hall.calibration_source or hall.eligible_for_global_accounting:
        raise ValueError('hall_opp_cost must remain an uncalibrated local heuristic proxy')
    return tuple(messages)


# A descriptive alias for callers that use accounting rather than billing language.
audit_duplicate_billing = audit_duplicate_accounting


__all__ = [
    'REQUIRED_TERM_IDS',
    'TERM_REGISTRY',
    'TERM_SPECS',
    'TermRegistryWarning',
    'TermSpec',
    'audit_duplicate_accounting',
    'audit_duplicate_billing',
    'validate_term_registry',
]
