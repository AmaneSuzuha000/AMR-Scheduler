"""Canonical lexicographic global evaluator for production-logistics decisions.

The evaluator is deliberately side-effect free.  Solvers may emit a candidate
schedule or trajectory, but every arm is compared through the same immutable
``ObjectiveSnapshot`` contract: three-state hard-constraint evidence first, then
a lexicographic objective (completed orders, weighted tardiness, end-to-end
order exposure, residual work, external cost).  Local solver objectives remain
diagnostic costs and do not replace this global evaluation.

Stage B+ additions:
* ``ConstraintCheck`` / ``FeasibilityReport`` expose explicit PASS / FAIL /
  UNKNOWN states.  Missing evidence is UNKNOWN and never silently treated as
  PASS.
* ``OrderObservation`` separates exogenous release, shop admission and process
  entry so external backlog, shop WIP and end-to-end order flow time are
  reported separately.
* Residual work always uses one independent nominal-machine-path estimator; it
  no longer depends on whether a joint controller is attached to the arm.
* ``OnlineCandidateEvaluator`` defines the prospective candidate-assessment
  boundary separately from terminal offline snapshot scoring.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from math import fsum, isfinite
from statistics import mean
from time import perf_counter_ns
from types import MappingProxyType
from typing import Any, Literal

EXTERNAL_COST_WEIGHTS = MappingProxyType({'deadhead_s': 1.0, 'energy_kwh': 50.0, 'plan_churn': 10.0})


STATUS_PASS = 'PASS'
STATUS_FAIL = 'FAIL'
STATUS_UNKNOWN = 'UNKNOWN'
STATUS_NA = 'NA'
CONSTRAINT_STATUSES = (STATUS_PASS, STATUS_FAIL, STATUS_UNKNOWN, STATUS_NA)
_STATUS_PRIORITY = {STATUS_PASS: 0, STATUS_UNKNOWN: 1, STATUS_FAIL: 2}

# Required evidence categories for a certifiably feasible snapshot.  Individual
# snapshots may carry additional checks; omitted required categories resolve to
# UNKNOWN rather than PASS.
REQUIRED_CONSTRAINTS: tuple[str, ...] = (
    'motion_safety',
    'physical_safety_shield',
    'precedence',
    'commitment',
    'capability',
    'inventory_ledger',
    'custody_traceability',
    'material_causality',
    'replenishment_dispatch',
    'battery_reserve',
    'charging_capacity',
    'resource_capacity',
    'station_capacity',
)

RESIDUAL_WORK_ESTIMATOR = 'nominal_machine_path_lower_bound_v1_independent_of_controller'
FLOW_TIME_DEFINITION = 'end_to_end_order_exposure_from_exogenous_release_to_completion_or_horizon'
SHOP_WIP_DEFINITION = 'shop_wip_from_admission_or_process_entry_to_completion_or_horizon'
EXTERNAL_BACKLOG_DEFINITION = 'offered_orders_not_admitted_to_shop_by_horizon'


class StaleSnapshotError(ValueError):
    """Raised when an evaluation is requested against a different revision."""


@dataclass(frozen=True, slots=True)
class ConstraintCheck:
    """One hard-constraint category with explicit three-state evidence."""

    name: str
    status: str
    evidence_source: str
    violations: int | None = None
    detail: str = ''

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name:
            raise ValueError('constraint check name is required')
        if self.status not in CONSTRAINT_STATUSES:
            raise ValueError(f'constraint status must be one of {CONSTRAINT_STATUSES}')
        if not isinstance(self.evidence_source, str) or not self.evidence_source:
            raise ValueError('constraint evidence_source is required')
        if self.violations is not None and (
                type(self.violations) is not int or self.violations < 0):
            raise ValueError('constraint violations must be a nonnegative integer or None')
        if self.status == STATUS_FAIL and not (self.violations is not None and self.violations > 0):
            raise ValueError('FAIL constraint requires a positive violation count')
        if self.status in (STATUS_PASS, STATUS_NA) and self.violations not in (None, 0):
            raise ValueError(f'{self.status} constraint cannot carry positive violations')

    def as_record(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'status': self.status,
            'evidence_source': self.evidence_source,
            'violations': self.violations,
            'detail': self.detail,
        }


def all_pass_checks(evidence_source: str = 'synthetic-test') -> tuple[ConstraintCheck, ...]:
    """Convenience helper for tests and synthetic fixtures only."""
    return tuple(ConstraintCheck(name, STATUS_PASS, evidence_source, 0)
                 for name in REQUIRED_CONSTRAINTS)


@dataclass(frozen=True, slots=True)
class OrderObservation:
    """Immutable state of one offered order at the evaluation boundary."""

    order_id: int | str
    released_s: float
    due_s: float
    completed_s: float | None = None
    tardiness_weight: float = 1.0
    residual_work_s: float = 0.0
    admitted_s: float | None = None
    shop_entry_s: float | None = None

    def __post_init__(self):
        values = (self.released_s, self.due_s, self.tardiness_weight, self.residual_work_s)
        if any(not isfinite(float(value)) for value in values):
            raise ValueError('Order observation fields must be finite')
        if self.released_s < 0 or self.residual_work_s < 0 or self.tardiness_weight < 0:
            raise ValueError('Order observation times and weights must be nonnegative')
        if self.completed_s is not None:
            completed = float(self.completed_s)
            if not isfinite(completed) or completed < self.released_s:
                raise ValueError('completed_s must be finite and not precede released_s')
        for name, value in (('admitted_s', self.admitted_s), ('shop_entry_s', self.shop_entry_s)):
            if value is not None:
                if not isfinite(float(value)) or float(value) < self.released_s:
                    raise ValueError(f'{name} must be finite and not precede released_s')
        if (self.admitted_s is not None and self.shop_entry_s is not None
                and float(self.shop_entry_s) + 1e-9 < float(self.admitted_s)):
            raise ValueError('shop_entry_s must not precede admitted_s')


@dataclass(frozen=True, slots=True)
class ObjectiveSnapshot:
    """A revision-pinned, read-only snapshot consumed by the global evaluator."""

    state_revision: int
    sim_time_s: float
    evaluation_horizon_s: float
    orders: tuple[OrderObservation, ...] = ()
    offer_cutoff_s: float | None = None
    safety_violations: int | None = None
    precedence_violations: int | None = None
    commitment_violations: int | None = None
    capability_violations: int | None = None
    inventory_violations: int | None = None
    external_cost: float = 0.0
    external_cost_status: str = STATUS_UNKNOWN
    source: str = ''
    constraint_checks: tuple[ConstraintCheck, ...] = ()
    liveness: dict[str, Any] = field(default_factory=dict)
    external_cost_breakdown: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if type(self.state_revision) is not int or self.state_revision < 0:
            raise ValueError('state_revision must be a nonnegative integer')
        if (not isfinite(float(self.sim_time_s)) or not isfinite(float(self.evaluation_horizon_s))
                or self.sim_time_s < 0 or self.evaluation_horizon_s < 0
                or self.evaluation_horizon_s > self.sim_time_s):
            raise ValueError('evaluation_horizon_s must lie in [0, sim_time_s]')
        cutoff = self.evaluation_horizon_s if self.offer_cutoff_s is None else float(self.offer_cutoff_s)
        if not isfinite(cutoff) or cutoff < 0 or cutoff > self.evaluation_horizon_s:
            raise ValueError('offer_cutoff_s must lie in [0, evaluation_horizon_s]')
        if self.offer_cutoff_s is not None:
            object.__setattr__(self, 'offer_cutoff_s', cutoff)
        legacy_counters = {
            'motion_safety': self.safety_violations,
            'precedence': self.precedence_violations,
            'commitment': self.commitment_violations,
            'capability': self.capability_violations,
            'inventory_ledger': self.inventory_violations,
        }
        for name, value in legacy_counters.items():
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f'{name} legacy violation counter must be a nonnegative integer or None')
        if not isfinite(float(self.external_cost)):
            raise ValueError('external_cost must be finite')
        if self.external_cost_status not in ('UNKNOWN', 'OBSERVED'):
            raise ValueError('external_cost_status must be UNKNOWN or OBSERVED')
        orders = tuple(self.orders)
        if any(not isinstance(order, OrderObservation) for order in orders):
            raise TypeError('orders must contain OrderObservation records')
        if len({order.order_id for order in orders}) != len(orders):
            raise ValueError('order_id values must be unique within an evaluation snapshot')
        checks: dict[str, ConstraintCheck] = {}
        for check in tuple(self.constraint_checks):
            if not isinstance(check, ConstraintCheck):
                raise TypeError('constraint_checks must contain ConstraintCheck records')
            if check.name in checks:
                raise ValueError(f'duplicate constraint check {check.name!r}')
            checks[check.name] = check
        for name, value in legacy_counters.items():
            if value is None:
                continue
            derived = ConstraintCheck(
                name=name, status=STATUS_PASS if value == 0 else STATUS_FAIL,
                evidence_source='legacy_violation_counter', violations=value,
            )
            existing = checks.get(name)
            if existing is not None and existing.status != derived.status:
                raise ValueError(f'conflicting explicit check and legacy counter for {name}')
            checks[name] = derived
        ordered_names = [name for name in REQUIRED_CONSTRAINTS if name in checks]
        ordered_names.extend(sorted(name for name in checks if name not in REQUIRED_CONSTRAINTS))
        object.__setattr__(self, 'orders', orders)
        object.__setattr__(self, 'external_cost_breakdown', MappingProxyType(dict(self.external_cost_breakdown)))
        object.__setattr__(self, 'source', str(self.source))
        object.__setattr__(self, 'constraint_checks', tuple(checks[name] for name in ordered_names))

    def resolved_checks(self) -> tuple[ConstraintCheck, ...]:
        """Return explicit checks plus explicit UNKNOWN entries for missing required ones."""
        present = {check.name: check for check in self.constraint_checks}
        resolved = []
        for name in REQUIRED_CONSTRAINTS:
            resolved.append(present.get(name, ConstraintCheck(
                name=name, status=STATUS_UNKNOWN,
                evidence_source='not_captured', violations=None,
                detail='No evidence supplied for this required hard constraint.',
            )))
        resolved.extend(check for check in self.constraint_checks if check.name not in REQUIRED_CONSTRAINTS)
        return tuple(resolved)


@dataclass(frozen=True, slots=True)
class FeasibilityReport:
    """Four-state hard-constraint summary; only all-required-PASS is certifiably feasible."""

    checks: tuple[ConstraintCheck, ...] = ()

    def __post_init__(self):
        checks = tuple(self.checks)
        if any(not isinstance(check, ConstraintCheck) for check in checks):
            raise TypeError('checks must contain ConstraintCheck records')
        if len({check.name for check in checks}) != len(checks):
            raise ValueError('duplicate constraint checks')
        object.__setattr__(self, 'checks', checks)

    @property
    def by_name(self) -> dict[str, ConstraintCheck]:
        return {check.name: check for check in self.checks}

    @property
    def status(self) -> str:
        if not self.checks:
            return STATUS_UNKNOWN
        statuses = {check.status for check in self.checks}
        if STATUS_FAIL in statuses:
            return STATUS_FAIL
        if STATUS_UNKNOWN in statuses:
            return STATUS_UNKNOWN
        by_name = self.by_name
        if any(name not in by_name or by_name[name].status != STATUS_PASS for name in REQUIRED_CONSTRAINTS):
            return STATUS_UNKNOWN
        if not any(check.status == STATUS_PASS for check in self.checks):
            return STATUS_UNKNOWN
        return STATUS_PASS

    @property
    def feasible(self) -> bool:
        return self.status == STATUS_PASS

    @property
    def has_failures(self) -> bool:
        return any(check.status == STATUS_FAIL for check in self.checks)

    @property
    def has_unknowns(self) -> bool:
        by_name = self.by_name
        return (
            any(check.status == STATUS_UNKNOWN for check in self.checks)
            or any(name not in by_name or by_name[name].status == STATUS_NA for name in REQUIRED_CONSTRAINTS)
        )

    @property
    def total_violations(self) -> int:
        return sum(int(check.violations or 0) for check in self.checks if check.status == STATUS_FAIL)

    def _legacy_counter(self, name: str) -> int | None:
        check = self.by_name.get(name)
        return None if check is None else check.violations

    @property
    def safety_violations(self) -> int | None:
        return self._legacy_counter('motion_safety')

    @property
    def precedence_violations(self) -> int | None:
        return self._legacy_counter('precedence')

    @property
    def commitment_violations(self) -> int | None:
        return self._legacy_counter('commitment')

    @property
    def capability_violations(self) -> int | None:
        return self._legacy_counter('capability')

    @property
    def inventory_violations(self) -> int | None:
        return self._legacy_counter('inventory_ledger')

    def as_record(self) -> dict[str, Any]:
        return {
            'feasible': self.feasible,
            'status': self.status,
            'has_failures': self.has_failures,
            'has_unknowns': self.has_unknowns,
            'total_violations': self.total_violations,
            'safety_violations': self.safety_violations,
            'precedence_violations': self.precedence_violations,
            'commitment_violations': self.commitment_violations,
            'capability_violations': self.capability_violations,
            'inventory_violations': self.inventory_violations,
            'checks': [check.as_record() for check in self.checks],
        }


@dataclass(frozen=True, slots=True)
class ObjectiveVector:
    """Lexicographic global objective for one evaluation window.

    ``order_exposure_seconds`` is end-to-end order flow time from exogenous
    release to completion or horizon (the Stage-B ``wip_order_seconds`` value).
    Actual shop WIP and external backlog are reported separately and are not
    silently mixed into the rank key.
    """

    completed_orders: int
    weighted_tardiness_s: float
    order_exposure_seconds: float
    residual_work_s: float
    external_cost: float
    shop_wip_order_seconds: float = 0.0
    external_backlog_order_seconds: float = 0.0
    external_backlog_orders: int = 0

    @property
    def wip_order_seconds(self) -> float:
        """Legacy alias for end-to-end order exposure seconds."""
        return self.order_exposure_seconds

    @property
    def rank_key(self) -> tuple[float, float, float, float, float]:
        return (-float(self.completed_orders), self.weighted_tardiness_s,
                self.order_exposure_seconds, self.residual_work_s, self.external_cost)

    def better_than(self, other: 'ObjectiveVector') -> bool:
        return self.rank_key < other.rank_key

    def as_record(self) -> dict[str, float | int]:
        return {
            'completed_orders': self.completed_orders,
            'weighted_tardiness_s': self.weighted_tardiness_s,
            'order_exposure_seconds': self.order_exposure_seconds,
            'wip_order_seconds': self.wip_order_seconds,
            'shop_wip_order_seconds': self.shop_wip_order_seconds,
            'external_backlog_order_seconds': self.external_backlog_order_seconds,
            'external_backlog_orders': self.external_backlog_orders,
            'residual_work_s': self.residual_work_s,
            'external_cost': self.external_cost,
        }


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """Canonical feasibility, objective, and diagnostic record for one snapshot."""

    snapshot_revision: int
    sim_time_s: float
    evaluation_horizon_s: float
    feasibility: FeasibilityReport
    objective: ObjectiveVector
    offered_orders: int
    completed_order_ids: tuple[int | str, ...] = ()
    unfinished_order_ids: tuple[int | str, ...] = ()
    makespan_s: float | None = None
    mean_turnaround_s: float | None = None
    diagnostics: dict[str, Any] = field(default_factory=dict)
    evaluation_scope: str = 'offline_snapshot'

    @property
    def feasible(self) -> bool:
        return self.feasibility.feasible

    @property
    def constraint_status(self) -> str:
        return self.feasibility.status

    def better_than(self, other: 'EvaluationResult') -> bool:
        """Compare evidence status first, then lexicographic global objective."""
        own_status, other_status = self.feasibility.status, other.feasibility.status
        if own_status != other_status:
            return _STATUS_PRIORITY[own_status] < _STATUS_PRIORITY[other_status]
        if own_status != STATUS_PASS:
            own_v = self.feasibility.total_violations
            other_v = other.feasibility.total_violations
            if own_v != other_v:
                return own_v < other_v
        return self.objective.better_than(other.objective)

    def as_record(self) -> dict[str, Any]:
        return {
            'snapshot_revision': self.snapshot_revision,
            'sim_time_s': self.sim_time_s,
            'evaluation_horizon_s': self.evaluation_horizon_s,
            'evaluation_scope': self.evaluation_scope,
            'constraint_status': self.constraint_status,
            'feasibility': self.feasibility.as_record(),
            'objective': self.objective.as_record(),
            'objective_rank_key': list(self.objective.rank_key),
            'offered_orders': self.offered_orders,
            'completed_order_ids': list(self.completed_order_ids),
            'unfinished_order_ids': list(self.unfinished_order_ids),
            'makespan_s': self.makespan_s,
            'mean_turnaround_s': self.mean_turnaround_s,
            'diagnostics': dict(self.diagnostics),
        }


class GlobalObjectiveEvaluator:
    """Pure evaluator shared by all solver arms and offline experiment harnesses."""

    @staticmethod
    def evaluate(snapshot: ObjectiveSnapshot, *,
                 expected_revision: int | None = None,
                 evaluation_scope: str = 'offline_snapshot') -> EvaluationResult:
        """Evaluate one immutable snapshot without mutating runtime or session state."""
        if not isinstance(snapshot, ObjectiveSnapshot):
            raise TypeError('snapshot must be an ObjectiveSnapshot')
        if expected_revision is not None and snapshot.state_revision != expected_revision:
            raise StaleSnapshotError(
                f'stale objective snapshot revision {snapshot.state_revision}; '
                f'expected {expected_revision}'
            )
        horizon = float(snapshot.evaluation_horizon_s)
        cutoff = horizon if snapshot.offer_cutoff_s is None else float(snapshot.offer_cutoff_s)
        offered = tuple(order for order in snapshot.orders if order.released_s < cutoff)
        completed: list[OrderObservation] = []
        unfinished: list[OrderObservation] = []
        tardiness_terms: list[float] = []
        exposure_terms: list[float] = []
        shop_wip_terms: list[float] = []
        backlog_terms: list[float] = []
        residual_terms: list[float] = []
        backlog_orders = 0
        for order in offered:
            completed_by_horizon = (order.completed_s is not None
                                    and order.completed_s <= horizon)
            end_s = min(horizon, float(order.completed_s)) if order.completed_s is not None else horizon
            exposure_terms.append(max(0.0, end_s - order.released_s))
            admitted = order.admitted_s if order.admitted_s is not None else order.shop_entry_s
            if admitted is None or float(admitted) > horizon:
                backlog_orders += 1
                backlog_terms.append(max(0.0, horizon - order.released_s))
            else:
                admitted_s = float(admitted)
                backlog_terms.append(max(0.0, min(horizon, admitted_s) - order.released_s))
                shop_wip_terms.append(max(0.0, end_s - admitted_s))
            if completed_by_horizon:
                completed.append(order)
                end_completed = float(order.completed_s)
                tardiness_terms.append(max(0.0, end_completed - order.due_s) * order.tardiness_weight)
            else:
                unfinished.append(order)
                tardiness_terms.append(max(0.0, horizon - order.due_s) * order.tardiness_weight)
                residual_terms.append(order.residual_work_s)
        completed_ids = tuple(sorted((order.order_id for order in completed), key=str))
        unfinished_ids = tuple(sorted((order.order_id for order in unfinished), key=str))
        makespan = max((float(order.completed_s) for order in completed), default=None)
        turnaround = (mean(float(order.completed_s) - order.released_s for order in completed)
                      if completed else None)
        feasibility = FeasibilityReport(snapshot.resolved_checks())
        external_cost = (float(snapshot.external_cost)
                         if snapshot.external_cost_status == 'OBSERVED' else 0.0)
        objective = ObjectiveVector(
            completed_orders=len(completed),
            weighted_tardiness_s=fsum(tardiness_terms),
            order_exposure_seconds=fsum(exposure_terms),
            residual_work_s=fsum(residual_terms),
            external_cost=external_cost,
            shop_wip_order_seconds=fsum(shop_wip_terms),
            external_backlog_order_seconds=fsum(backlog_terms),
            external_backlog_orders=backlog_orders,
        )
        diagnostics = {
            'source': snapshot.source,
            'cohort_definition': 'offered orders with released_s < offer_cutoff_s',
            'offer_cutoff_s': cutoff,
            'offer_cutoff_rule': 'released_s < offer_cutoff_s',
            'liveness': dict(snapshot.liveness),
            'policy_sensitivity': {
                'completed_orders': len(completed),
                'weighted_tardy_orders': fsum(order.tardiness_weight for order in offered
                    if min(horizon, order.completed_s if order.completed_s is not None else horizon) > order.due_s),
                'weighted_tardiness_s': objective.weighted_tardiness_s,
            },
            'unfinished_orders_censored_at_horizon': len(unfinished),
            'makespan_scope': 'latest completed order completion <= evaluation_horizon_s',
            'residual_work_estimator': RESIDUAL_WORK_ESTIMATOR,
            'flow_time_definition': FLOW_TIME_DEFINITION,
            'shop_wip_definition': SHOP_WIP_DEFINITION,
            'external_backlog_definition': EXTERNAL_BACKLOG_DEFINITION,
            'external_cost_status': snapshot.external_cost_status,
            'external_cost_breakdown': dict(snapshot.external_cost_breakdown),
            'constraint_status': feasibility.status,
            'unknown_constraints': [check.name for check in feasibility.checks
                                    if check.status == STATUS_UNKNOWN],
            'failed_constraints': [check.name for check in feasibility.checks
                                   if check.status == STATUS_FAIL],
        }
        return EvaluationResult(
            snapshot_revision=snapshot.state_revision,
            sim_time_s=float(snapshot.sim_time_s),
            evaluation_horizon_s=horizon,
            feasibility=feasibility,
            objective=objective,
            offered_orders=len(offered),
            completed_order_ids=completed_ids,
            unfinished_order_ids=unfinished_ids,
            makespan_s=makespan,
            mean_turnaround_s=turnaround,
            diagnostics=diagnostics,
            evaluation_scope=evaluation_scope,
        )

    @staticmethod
    def capture_engine(engine, *, revision: int | None = None,
                       horizon_s: float | None = None,
                       offer_cutoff_s: float | None = None,
                       source: str = 'rf_mars_engine',
                       session=None) -> ObjectiveSnapshot:
        """Capture a detached snapshot from an RFMarsEngine frontier without stepping."""
        from .integrated_model import PROFILES

        now_s = float(engine.now)
        if not isfinite(now_s) or now_s < 0:
            raise ValueError('engine.now must be finite and nonnegative')
        evaluation_horizon = now_s if horizon_s is None else min(now_s, float(horizon_s))
        if not isfinite(evaluation_horizon) or evaluation_horizon < 0:
            raise ValueError('horizon_s must be finite and nonnegative')
        if offer_cutoff_s is not None:
            offer_cutoff_s = min(evaluation_horizon, float(offer_cutoff_s))
            if not isfinite(offer_cutoff_s) or offer_cutoff_s < 0:
                raise ValueError('offer_cutoff_s must be finite and nonnegative')
        if revision is None:
            revision = int(engine.calendar.epoch)
        if type(revision) is not int or revision < 0:
            raise ValueError('revision must be a nonnegative integer')
        class_enabled = bool(engine.integrated_config.class_enabled)
        orders: list[OrderObservation] = []
        for wagon in sorted(engine.wagons.values(), key=lambda item: item.spec.id):
            wid = wagon.spec.id
            released = float(engine._exogenous_arrivals[wid])
            if released > now_s:
                continue
            completed = None if wagon.completed_s is None else float(wagon.completed_s)
            weight = (float(PROFILES[engine._repair_classes[wid]].tardiness_weight)
                      if class_enabled else 1.0)
            if completed is None:
                residual = GlobalObjectiveEvaluator._nominal_remaining_work(engine, wagon)
            else:
                residual = 0.0
            admitted = engine._wagon_admitted_s.get(wid)
            shop_entry = wagon.disassembly_start_s
            orders.append(OrderObservation(
                order_id=wid,
                released_s=released,
                due_s=float(engine._wagon_due(wagon)),
                completed_s=completed,
                tardiness_weight=weight,
                residual_work_s=float(residual),
                admitted_s=None if admitted is None else float(admitted),
                shop_entry_s=None if shop_entry is None else float(shop_entry),
            ))
        checks = list(GlobalObjectiveEvaluator._engine_constraints(engine, now_s, session=session))
        if session is not None:
            checks.extend(GlobalObjectiveEvaluator._session_constraints(session, engine))
        waits = [max(0.0, (float(engine.tour_departures[job.id]) if job.id in engine.tour_departures else now_s)
                     - float(job.released_s)) for job in engine.jobs
                 if job.id in engine.tour_departures or job.id in engine.pending]
        threshold = float(engine.config.starvation_s)
        starved = sum(wait > threshold for wait in waits)
        r3 = engine._r3
        deadhead_s = float(engine._event_agv_s.get('moving_deadhead_s', 0.0))
        energy_kwh = float(r3.ledger.total_consumed_kwh()) if r3 is not None else None
        tx_stats = getattr(engine, '_unified_tx_stats', {}) or {}
        if 'batch_attempted' in tx_stats or 'proposal_validated' in tx_stats:
            tx_churn = int(tx_stats.get('execution_changed', 0))
        else:
            tx_churn = int(tx_stats.get('tx_committed', 0))
        plan_churn = int(getattr(engine, '_joint_proposal_counts', {}).get('accepted_proposals', 0)) + tx_churn
        if energy_kwh is None:
            external_cost = 0.0
            external_cost_status = 'UNKNOWN'
        else:
            external_cost = round(deadhead_s + 50.0 * energy_kwh + 10.0 * plan_churn, 6)
            external_cost_status = 'OBSERVED'
        external_cost_breakdown = {'deadhead_s': deadhead_s, 'energy_kwh': energy_kwh,
                                   'plan_churn': plan_churn, 'external_cost': external_cost,
                                   'external_cost_status': external_cost_status}
        return ObjectiveSnapshot(
            state_revision=revision,
            sim_time_s=now_s,
            evaluation_horizon_s=evaluation_horizon,
            orders=tuple(orders),
            offer_cutoff_s=offer_cutoff_s,
            external_cost=external_cost,
            external_cost_status=external_cost_status,
            external_cost_breakdown=external_cost_breakdown,
            source=source,
            constraint_checks=tuple(checks),
            liveness=dict(max_job_wait_s=max(waits, default=0.0), starvation_threshold_s=threshold,
                          starvation_count=starved, p_wait_exceeded=starved / len(waits) if waits else 0.0),
        )

    @staticmethod
    def capture_session(session, *, horizon_s: float | None = None,
                        offer_cutoff_s: float | None = None) -> ObjectiveSnapshot:
        """Capture the latest committed frame of a live UnifiedSession."""
        frame = session.latest_frame
        engine = session._engine
        if engine is None:
            raise ValueError('Objective evaluation requires a live simulation engine')
        evaluation_horizon = frame.sim_time_s if horizon_s is None else min(frame.sim_time_s, float(horizon_s))
        return GlobalObjectiveEvaluator.capture_engine(
            engine,
            revision=int(frame.state_revision),
            horizon_s=evaluation_horizon,
            offer_cutoff_s=offer_cutoff_s,
            source=f'unified_session:{frame.session_id}',
            session=session,
        )

    @staticmethod
    def _status_from_violations(violations: int) -> str:
        return STATUS_PASS if violations == 0 else STATUS_FAIL

    @staticmethod
    def _engine_constraints(engine, now_s: float, *, session=None) -> tuple[ConstraintCheck, ...]:
        motion_violations = (int(engine.collisions) + int(engine.headway_violations)
                             + int(engine.exclusive_violations))
        checks = [
            ConstraintCheck(
                'motion_safety',
                GlobalObjectiveEvaluator._status_from_violations(motion_violations),
                'rf_mars_engine: collisions+headway_violations+exclusive_violations',
                motion_violations,
                f'collisions={engine.collisions}, headway={engine.headway_violations}, '
                f'exclusive={engine.exclusive_violations}',
            ),
        ]
        shield_present = (bool(engine.physical_feedback)
                          and engine._headway.metric_shield is not None)
        if shield_present:
            checks.append(ConstraintCheck(
                'physical_safety_shield',
                GlobalObjectiveEvaluator._status_from_violations(motion_violations),
                'rf_mars_engine: physical_feedback + HeadwayCBF/MetricShield + motion counters',
                motion_violations,
                f'physical_feedback={engine.physical_feedback}, '
                f'metric_shield=present, cbf_evaluations={engine.cbf_evaluations}',
            ))
        else:
            checks.append(ConstraintCheck(
                'physical_safety_shield', STATUS_UNKNOWN,
                'rf_mars_engine: physical shield inactive or MetricShield unavailable',
                None, f'physical_feedback={engine.physical_feedback}',
            ))
        precedence_violations = sum(int(wagon.precedence_violations()) for wagon in engine.wagons.values())
        checks.append(ConstraintCheck(
            'precedence',
            GlobalObjectiveEvaluator._status_from_violations(precedence_violations),
            'rf_mars_engine: sum(wagon.precedence_violations)',
            precedence_violations,
        ))
        commitment_violations = int(engine.commitment_guard.audit.hard_tier_preempt_violations)
        checks.append(ConstraintCheck(
            'commitment',
            GlobalObjectiveEvaluator._status_from_violations(commitment_violations),
            'rf_mars_engine: commitment_guard.audit.hard_tier_preempt_violations',
            commitment_violations,
        ))
        capability_violations = int(engine.capability_violations)
        checks.append(ConstraintCheck(
            'capability',
            GlobalObjectiveEvaluator._status_from_violations(capability_violations),
            'rf_mars_engine: capability_violations',
            capability_violations,
        ))
        station_violations, station_count = GlobalObjectiveEvaluator._station_capacity_violations(
            engine, now_s, session=session,
        )
        if station_count == 0:
            checks.append(ConstraintCheck(
                'station_capacity', STATUS_UNKNOWN,
                'rf_mars_engine: no station capacity rows available', None,
            ))
        else:
            checks.append(ConstraintCheck(
                'station_capacity',
                GlobalObjectiveEvaluator._status_from_violations(station_violations),
                'rf_mars_engine: explicit active process intervals vs bay slot capacity',
                station_violations,
                f'stations_checked={station_count}',
            ))
        parking = engine._parking_audit
        capacity_violations = int(parking.get('duplicate_coordinates', 0)) + int(parking.get('overflow_vehicles', 0))
        checks.append(ConstraintCheck(
            'resource_capacity',
            GlobalObjectiveEvaluator._status_from_violations(capacity_violations),
            'rf_mars_engine: parking_capacity_audit overflow_vehicles+duplicate_coordinates',
            capacity_violations,
            f"authored_berths={parking.get('authored_berths')}, "
            f"requested_fleet={parking.get('requested_fleet')}, "
            f"overflow_vehicles={parking.get('overflow_vehicles')}",
        ))
        r3 = engine._r3
        battery_active = bool(r3 is not None and r3.config.enabled and r3.config.battery)
        if battery_active:
            battery = r3.battery_projection()
            reserve_violations = (len(battery['below_reserve']) + len(battery['depleted'])
                                  + int(battery['soc_floor_breaches']))
            checks.append(ConstraintCheck(
                'battery_reserve',
                GlobalObjectiveEvaluator._status_from_violations(reserve_violations),
                'r3_runtime.battery_projection: below_reserve+depleted+soc_floor_breaches',
                reserve_violations,
                f"below_reserve={len(battery['below_reserve'])}, depleted={len(battery['depleted'])}, "
                f"soc_floor_breaches={battery['soc_floor_breaches']}",
            ))
            charging_violations = int(battery['charger_booking_failures'])
            checks.append(ConstraintCheck(
                'charging_capacity',
                GlobalObjectiveEvaluator._status_from_violations(charging_violations),
                'r3_runtime.battery_projection.charger_booking_failures',
                charging_violations,
                f"charger_trip_count={battery['charger_trip_count']}, "
                f"hard_reserve_enforcements={battery['hard_reserve_enforcements']}",
            ))
        else:
            checks.append(ConstraintCheck(
                'battery_reserve', STATUS_UNKNOWN,
                'r3_runtime not attached or battery disabled', None,
            ))
            checks.append(ConstraintCheck(
                'charging_capacity', STATUS_UNKNOWN,
                'r3_runtime not attached or battery disabled', None,
            ))
        return tuple(checks)

    @staticmethod
    def _session_constraints(session, engine) -> tuple[ConstraintCheck, ...]:
        audit = session._mes_wms.inventory_conservation_audit()
        balance = audit['balance_violations']
        shortfalls = audit['unfulfilled_stockout_txs']
        ledger_violations = len(balance) + len(shortfalls)
        checks = [
            ConstraintCheck(
                'inventory_ledger',
                GlobalObjectiveEvaluator._status_from_violations(ledger_violations),
                'session.mes_wms.inventory_conservation_audit',
                ledger_violations,
                f"sku_checked={audit['sku_checked']}, "
                f"balance_violations={len(balance)}, unfulfilled_stockout_txs={len(shortfalls)}",
            ),
        ]
        from .custody import CustodyError, CustodyStore

        state = session._custody.checkpoint()
        replay = CustodyStore()
        violations = 0
        for wid, piece in state.workpieces.items():
            violations += int(wid != piece.workpiece_id or not piece.holder_history
                              or piece.holder_history[-1] != piece.current_holder)
        for holder, capacity in state.capacities.items():
            occupied = {wid for wid, piece in state.workpieces.items() if piece.current_holder == holder}
            reserved = set(state.reservations.get(holder, ()))
            violations += int(len(occupied | reserved) > capacity)
            violations += len(reserved - state.workpieces.keys())
            violations += len(reserved & occupied)
        # Replay the writer's lineage validator, including carrier and replan attempts.
        for receipt in state.receipts:
            violations += int(receipt.workpiece_id not in state.workpieces
                              and receipt.workpiece_id not in state.retired)
            try:
                replay._validate_lineage(receipt)
            except CustodyError:
                violations += 1
            if receipt.id in replay._receipts:
                violations += 1
                continue
            replay._receipts[receipt.id] = receipt
            replay._latest[receipt.job_id, receipt.workpiece_id] = receipt
        checks.append(ConstraintCheck(
            'custody_traceability', GlobalObjectiveEvaluator._status_from_violations(violations),
            'session.custody.checkpoint holder capacity + CustodyStore receipt lineage validation', violations,
            f'workpieces_checked={len(state.workpieces)}, receipts_checked={len(state.receipts)}',
        ))
        strict = session._wms_inventory_mode == 'strict_causal'
        if strict:
            checks.append(ConstraintCheck(
                'material_causality',
                GlobalObjectiveEvaluator._status_from_violations(ledger_violations),
                'session.wms_inventory_mode=strict_causal + MesWmsStore strict reservation gate',
                ledger_violations,
                f"active_stockout_holds={sum(1 for hold in session._mes_wms._stockout_holds.values() if hold.get('released_s') is None)}",
            ))
            if session._asrs_physical_dispatch:
                failures = int(session._strict_replenishment_dispatch_failures)
                checks.append(ConstraintCheck(
                    'replenishment_dispatch',
                    GlobalObjectiveEvaluator._status_from_violations(failures),
                    'session.mes_wms.strict_replenishment_dispatch_failures',
                    failures,
                ))
            else:
                checks.append(ConstraintCheck(
                    'replenishment_dispatch', STATUS_UNKNOWN,
                    'physical ASRS replenishment dispatch disabled (asrs_physical_dispatch=False)', None,
                ))
        else:
            checks.append(ConstraintCheck(
                'material_causality', STATUS_UNKNOWN,
                'legacy_accounting WMS mode does not enforce strict causal kitting', None,
            ))
            checks.append(ConstraintCheck(
                'replenishment_dispatch', STATUS_UNKNOWN,
                'legacy_accounting WMS mode does not exercise strict replenishment dispatch', None,
            ))
        return tuple(checks)

    @staticmethod
    def _station_capacity_violations(engine, now_s: float, *, session=None) -> tuple[int, int]:
        from amr_sched.rf_mars.schema import STAGES

        from .integrated_model import BOGIE_BLOCKS

        # Sweep every recorded process interval over [0, now_s] per (block, bay)
        # using each block's own bay slot pool capacity (e.g., bogie_disassemble,
        # bogie_core, bogie_reassemble each have separate slot pools).
        intervals_by_pool: dict[tuple[str, str], list[tuple[float, float, int]]] = defaultdict(list)
        for wid, stage, bay, start, end in engine.process_intervals:
            s = float(start)
            e = min(float(end), now_s)
            if s < e:
                intervals_by_pool[(stage, bay)].append((s, e, int(wid)))
        # Include live pipeline / coupled wheelset occupancy at now_s.
        active_now: dict[tuple[str, str], set[int]] = defaultdict(set)
        for (stage, bay), state in engine._pipelines.items():
            for item in state['positions']:
                if item is not None:
                    active_now[(stage, bay)].add(int(item['wagon'].spec.id))
        for wagon, facility, start_s in engine._coupled_wheelsets.values():
            if float(start_s) <= now_s:
                active_now[('wheelset', facility)].add(int(wagon.spec.id))

        violations = 0
        checked = 0
        for stage in STAGES:
            blocks = (BOGIE_BLOCKS if stage == 'bogie' and engine.process_topology_mode == 'nested_blocks'
                      else (stage,))
            for bay in engine.topology.facilities[stage]:
                for block in blocks:
                    if block == 'wheelset' and engine._couple_wheelset_line:
                        # Coupled wheelsets execute inside the multi-stage WholeLine
                        # subline rather than RF-MARS's uncoupled aggregate bay cap.
                        if session is not None and session._whole_line is not None:
                            places = session._whole_line.runtime.places
                            checked += len(places)
                            total_cap = sum(int(place.capacity) for place in places)
                            now_count = len(active_now.get(('wheelset', bay), ()))
                            if now_count > total_cap:
                                violations += now_count - total_cap
                            place_caps = {place.id: int(place.capacity) for place in places}
                            for wl_bay, occupant in session._whole_line.bay_occupants.items():
                                if occupant is not None:
                                    wl_cap = place_caps.get(wl_bay, 1)
                                    occ_count = len(occupant) if isinstance(occupant, (list, tuple, set, frozenset)) else 1
                                    if occ_count > wl_cap:
                                        violations += occ_count - wl_cap
                        continue
                    checked += 1
                    capacity = int(engine._bay_capacity_for(block, bay))
                    # Sweep-line peak occupancy over half-open [start, end) intervals
                    # (end events processed before start events at equal timestamps).
                    events: list[tuple[float, int]] = []
                    for s, e, _wid in intervals_by_pool.get((block, bay), ()):
                        events.append((s, 1))
                        events.append((e, -1))
                    events.sort(key=lambda pair: (pair[0], pair[1]))
                    current = 0
                    peak = 0
                    for _t, delta in events:
                        current += delta
                        if current > peak:
                            peak = current
                    now_count = len(active_now.get((block, bay), ()))
                    peak = max(peak, now_count)
                    if peak > capacity:
                        violations += peak - capacity
        return violations, checked

    @staticmethod
    def _nominal_remaining_work(engine, wagon) -> float:
        """Controller-independent nominal machine-work estimator used by every arm."""
        work = fsum(float(value) for value in engine._remaining_machine_paths(wagon).values())
        if wagon.disassembly_end_s is None:
            work += float(engine._duration(wagon, 'disassembly', nominal=True))
        if wagon.completed_s is None:
            work += float(engine._duration(wagon, 'assembly', nominal=True))
        return max(0.0, work)


# ---------------------------------------------------------------------------
# Prospective online candidate evaluation boundary (P0-4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CandidateProposal:
    """A prospective decision candidate pinned to a base state revision."""

    candidate_id: str
    base_revision: int
    description: str = ''
    payload: Any = None

    def __post_init__(self):
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise ValueError('candidate_id is required')
        if type(self.base_revision) is not int or self.base_revision < 0:
            raise ValueError('base_revision must be a nonnegative integer')


@dataclass(frozen=True, slots=True)
class ProspectiveCandidateAssessment:
    """Short-horizon candidate score; never a terminal offline leaderboard result."""

    candidate_id: str
    base_revision: int
    decision_time_s: float
    horizon_s: float
    method: Literal['rollout', 'proxy']
    budget_ms: float
    elapsed_ms: float
    budget_exhausted: bool
    predicted: EvaluationResult
    proxy_only: bool = False
    notes: tuple[str, ...] = ()

    def as_record(self) -> dict[str, Any]:
        return {
            'candidate_id': self.candidate_id,
            'base_revision': self.base_revision,
            'decision_time_s': self.decision_time_s,
            'horizon_s': self.horizon_s,
            'method': self.method,
            'budget_ms': self.budget_ms,
            'elapsed_ms': self.elapsed_ms,
            'budget_exhausted': self.budget_exhausted,
            'proxy_only': self.proxy_only,
            'notes': list(self.notes),
            'predicted': self.predicted.as_record(),
        }


class OnlineCandidateEvaluator:
    """Evaluate candidate modifications at a decision frontier with limited lookahead.

    ``rollout`` receives ``(base_snapshot, candidate, horizon_s)`` and must return
    a detached predicted ``ObjectiveSnapshot``; it must not mutate the live
    session.  The returned assessments carry ``evaluation_scope='prospective_online'``
    and are separated from terminal offline evaluations of the full window.
    """

    def __init__(self, rollout: Callable[[ObjectiveSnapshot, CandidateProposal, float], ObjectiveSnapshot],
                 *, method: Literal['rollout', 'proxy'] = 'rollout'):
        if method not in ('rollout', 'proxy'):
            raise ValueError("method must be 'rollout' or 'proxy'")
        self._rollout = rollout
        self._method = method

    def score_candidate(self, base_snapshot: ObjectiveSnapshot, candidate: CandidateProposal,
                        *, horizon_s: float, budget_ms: float = 50.0,
                        clock_ns: Callable[[], int] = perf_counter_ns) -> ProspectiveCandidateAssessment:
        if not isinstance(base_snapshot, ObjectiveSnapshot):
            raise TypeError('base_snapshot must be an ObjectiveSnapshot')
        if not isinstance(candidate, CandidateProposal):
            raise TypeError('candidate must be a CandidateProposal')
        if candidate.base_revision != base_snapshot.state_revision:
            raise StaleSnapshotError(
                f'candidate revision {candidate.base_revision} does not match snapshot '
                f'revision {base_snapshot.state_revision}'
            )
        if not isfinite(float(horizon_s)) or horizon_s < 0:
            raise ValueError('horizon_s must be finite and nonnegative')
        if not isfinite(float(budget_ms)) or budget_ms < 0:
            raise ValueError('budget_ms must be finite and nonnegative')
        started = clock_ns()
        predicted_snapshot = self._rollout(base_snapshot, candidate, float(horizon_s))
        if not isinstance(predicted_snapshot, ObjectiveSnapshot):
            raise TypeError('rollout must return an ObjectiveSnapshot')
        elapsed_ms = max(0.0, (clock_ns() - started) / 1_000_000.0)
        predicted = GlobalObjectiveEvaluator.evaluate(
            predicted_snapshot, evaluation_scope='prospective_online',
        )
        return ProspectiveCandidateAssessment(
            candidate_id=candidate.candidate_id,
            base_revision=base_snapshot.state_revision,
            decision_time_s=float(base_snapshot.sim_time_s),
            horizon_s=float(horizon_s),
            method=self._method,
            budget_ms=float(budget_ms),
            elapsed_ms=elapsed_ms,
            budget_exhausted=elapsed_ms > float(budget_ms),
            predicted=predicted,
            proxy_only=self._method == 'proxy',
            notes=(
                'prospective online candidate assessment; not a terminal offline result',
                'unfinished orders censored at the candidate horizon',
            ),
        )

    def rank_candidates(self, base_snapshot: ObjectiveSnapshot,
                        candidates: tuple[CandidateProposal, ...], *,
                        horizon_s: float, budget_ms: float = 50.0,
                        clock_ns: Callable[[], int] = perf_counter_ns
                        ) -> tuple[ProspectiveCandidateAssessment, ...]:
        assessments = [self.score_candidate(
            base_snapshot, candidate, horizon_s=horizon_s, budget_ms=budget_ms, clock_ns=clock_ns,
        ) for candidate in candidates]
        return tuple(sorted(assessments, key=lambda row: (
            _STATUS_PRIORITY[row.predicted.feasibility.status],
            row.predicted.feasibility.total_violations,
            row.predicted.objective.rank_key,
            row.candidate_id,
        )))

# Stage J+ V2 definitions are appended below without changing V1.

from amr_sched.stage_j.clocks import (  # noqa: E402 - intentional V2 append
    CLOCK_DEFINITION,
    ClockSummary,
    ClockWindow,
    OrderClockInput,
    summarize_order_clocks,
)

V2_RANK_AVAILABLE = 'AVAILABLE'
V2_RANK_UNAVAILABLE = 'UNAVAILABLE'
V2_SCOPE_FULL = 'FULL'
V2_SCOPE_SCOPED_DIAGNOSTIC = 'SCOPED_DIAGNOSTIC'
V2_GRANULARITY = 'EXOGENOUS_ORDER'
_R3_UNKNOWN_CONSTRAINTS = frozenset({'battery_reserve', 'charging_capacity'})


@dataclass(frozen=True, slots=True)
class ObjectiveVectorV2:
    """Seven order-level dimensions; unknown terminal/cost values stay None."""

    N_A: int
    N_3: int
    N_F: int | None
    T_w: float
    E: float
    W_res: float
    C_ext: float | None

    def __post_init__(self) -> None:
        for name in ('N_A', 'N_3'):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f'{name} must be a nonnegative integer')
        if self.N_F is not None and (type(self.N_F) is not int or self.N_F < 0):
            raise ValueError('N_F must be a nonnegative integer or None')
        for name in ('T_w', 'E', 'W_res'):
            value = float(getattr(self, name))
            if not isfinite(value) or value < 0.0:
                raise ValueError(f'{name} must be finite and nonnegative')
        if self.C_ext is not None and (
                not isfinite(float(self.C_ext)) or self.C_ext < 0.0):
            raise ValueError('C_ext must be finite and nonnegative or None')

    @property
    def rank_key(self) -> tuple[float, ...] | None:
        if self.N_F is None or self.C_ext is None:
            return None
        return (
            -float(self.N_A), -float(self.N_3), -float(self.N_F),
            float(self.T_w), float(self.E), float(self.W_res), float(self.C_ext),
        )

    @property
    def diagnostic_rank_key(self) -> tuple[float, ...] | None:
        """Six raw dimensions with external cost explicitly excluded."""
        if self.N_F is None:
            return None
        return (
            -float(self.N_A), -float(self.N_3), -float(self.N_F),
            float(self.T_w), float(self.E), float(self.W_res),
        )

    def as_record(self) -> dict[str, float | int | None]:
        return {
            'N_A': self.N_A, 'N_3': self.N_3, 'N_F': self.N_F,
            'T_w': self.T_w, 'E': self.E, 'W_res': self.W_res, 'C_ext': self.C_ext,
        }


@dataclass(frozen=True, slots=True)
class ObjectiveEvaluationV2:
    """Fail-closed V2 evidence, rank availability, and comparison provenance."""

    objective: ObjectiveVectorV2
    clock_summary: ClockSummary
    v1_result: EvaluationResult
    constraint_status: str
    evaluation_scope: str
    rank_status: str
    rank_key: tuple[float, ...] | None
    diagnostic_rank_key: tuple[float, ...] | None
    ineligibility_reasons: tuple[str, ...]
    order_ids: tuple[int | str, ...]
    fixed_denominator: int
    horizon_s: float
    process_limit_s: float
    clock_definition: str
    granularity: str
    external_cost_status: str
    constraint_signature: tuple[tuple[str, str], ...]
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.constraint_status not in CONSTRAINT_STATUSES:
            raise ValueError('invalid V2 constraint_status')
        if self.evaluation_scope not in (V2_SCOPE_FULL, V2_SCOPE_SCOPED_DIAGNOSTIC):
            raise ValueError('invalid V2 evaluation_scope')
        if self.rank_status not in (V2_RANK_AVAILABLE, V2_RANK_UNAVAILABLE):
            raise ValueError('invalid V2 rank_status')
        if (self.rank_status == V2_RANK_AVAILABLE) != (self.rank_key is not None):
            raise ValueError('rank_status and rank_key availability disagree')
        if self.clock_definition != CLOCK_DEFINITION or self.granularity != V2_GRANULARITY:
            raise ValueError('unsupported V2 clock or granularity')

    @property
    def vector(self) -> ObjectiveVectorV2:
        return self.objective

    @property
    def feasibility(self) -> FeasibilityReport:
        return self.v1_result.feasibility

    @property
    def feasible(self) -> bool:
        return self.constraint_status == STATUS_PASS

    @property
    def eligible_for_acceptance(self) -> bool:
        return (
            self.evaluation_scope == V2_SCOPE_FULL
            and self.constraint_status == STATUS_PASS
            and self.rank_status == V2_RANK_AVAILABLE
            and not self.ineligibility_reasons
        )

    def as_record(self) -> dict[str, Any]:
        return {
            'objective': self.objective.as_record(),
            'clock_summary': self.clock_summary.as_record(),
            'constraint_status': self.constraint_status,
            'evaluation_scope': self.evaluation_scope,
            'rank_status': self.rank_status,
            'rank_key': None if self.rank_key is None else list(self.rank_key),
            'diagnostic_rank_key': (
                None if self.diagnostic_rank_key is None else list(self.diagnostic_rank_key)
            ),
            'ineligibility_reasons': list(self.ineligibility_reasons),
            'eligible_for_acceptance': self.eligible_for_acceptance,
            'order_ids': list(self.order_ids),
            'fixed_denominator': self.fixed_denominator,
            'horizon_s': self.horizon_s,
            'process_limit_s': self.process_limit_s,
            'clock_definition': self.clock_definition,
            'granularity': self.granularity,
            'external_cost_status': self.external_cost_status,
            'constraint_signature': [list(row) for row in self.constraint_signature],
            'diagnostics': dict(self.diagnostics),
            'v1_result': self.v1_result.as_record(),
        }


@dataclass(frozen=True, slots=True)
class ObjectiveComparisonV2:
    outcome: Literal['BETTER', 'EQUAL', 'WORSE', 'INCOMPARABLE']
    reasons: tuple[str, ...] = ()
    rank_kind: str = 'FULL'

    @property
    def status(self) -> str:
        return self.outcome

    @property
    def result(self) -> str:
        return self.outcome

    @property
    def reason(self) -> str:
        return '; '.join(self.reasons)

    def as_record(self) -> dict[str, Any]:
        return {
            'outcome': self.outcome, 'reasons': list(self.reasons), 'rank_kind': self.rank_kind,
        }


def _same_optional_float(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return float(left) == float(right)


def _v2_source_reasons(
    snapshot: ObjectiveSnapshot,
    orders: tuple[OrderClockInput, ...],
    window: ClockWindow,
    summary: ClockSummary,
    canonical_v1: EvaluationResult,
) -> tuple[str, ...]:
    reasons: list[str] = []
    if window.horizon_s != snapshot.evaluation_horizon_s:
        reasons.append('HORIZON_MISMATCH')
    snapshot_by_id = {order.order_id: order for order in snapshot.orders}
    clock_by_id = {order.order_id: order for order in orders}
    if set(snapshot_by_id) != set(clock_by_id):
        reasons.append('ORDER_SET_MISMATCH')
    for order_id in sorted(set(snapshot_by_id) & set(clock_by_id), key=str):
        source = snapshot_by_id[order_id]
        clock = clock_by_id[order_id]
        if float(source.released_s) != clock.external_arrival_s:
            reasons.append(f'ARRIVAL_SOURCE_MISMATCH:{order_id}')
        if not _same_optional_float(source.completed_s, clock.assembly_completed_s):
            reasons.append(f'ASSEMBLY_SOURCE_MISMATCH:{order_id}')
        if not _same_optional_float(source.shop_entry_s, clock.disassembly_start_s):
            reasons.append(f'DISASSEMBLY_SOURCE_MISMATCH:{order_id}')
    offered_ids = {
        order.order_id for order in snapshot.orders
        if order.released_s < (snapshot.offer_cutoff_s
                               if snapshot.offer_cutoff_s is not None else window.horizon_s)
    }
    clock_ids = {row.order_id for row in summary.orders if row.arrived}
    if offered_ids != clock_ids or canonical_v1.offered_orders != summary.offered_orders:
        reasons.append('FIXED_DENOMINATOR_MISMATCH')
    completed_ids = {row.order_id for row in summary.orders if row.assembled}
    if set(canonical_v1.completed_order_ids) != completed_ids:
        reasons.append('COMPLETION_MAPPING_MISMATCH')
    if canonical_v1.objective.completed_orders != summary.N_A:
        reasons.append('V1_COMPLETION_COUNT_MISMATCH')
    if canonical_v1.diagnostics.get('source') != snapshot.source:
        reasons.append('V1_SOURCE_MISMATCH')
    return tuple(dict.fromkeys(reasons))


def evaluate_objective_v2(
    snapshot: ObjectiveSnapshot,
    orders: tuple[OrderClockInput, ...],
    *,
    window: ClockWindow = ClockWindow(),
    v1_result: EvaluationResult | None = None,
    expected_revision: int | None = None,
    evaluation_scope: str = V2_SCOPE_FULL,
) -> ObjectiveEvaluationV2:
    """Evaluate V2 while proving that V1's four tail dimensions share its cohort.

    Structural clock/window errors raise ValueError.  Provenance mismatches instead
    produce rank_status=UNAVAILABLE so a candidate can never fail open.
    """
    if not isinstance(snapshot, ObjectiveSnapshot):
        raise TypeError('snapshot must be an ObjectiveSnapshot')
    if not isinstance(window, ClockWindow):
        raise TypeError('window must be a ClockWindow')
    if evaluation_scope not in (V2_SCOPE_FULL, V2_SCOPE_SCOPED_DIAGNOSTIC):
        raise ValueError('evaluation_scope must be FULL or SCOPED_DIAGNOSTIC')
    summary = summarize_order_clocks(orders, window)
    canonical_v1 = GlobalObjectiveEvaluator.evaluate(snapshot, expected_revision=expected_revision)
    reasons = list(_v2_source_reasons(snapshot, tuple(orders), window, summary, canonical_v1))
    if v1_result is not None:
        if not isinstance(v1_result, EvaluationResult):
            raise TypeError('v1_result must be an EvaluationResult or None')
        same_v1 = (
            v1_result.snapshot_revision == canonical_v1.snapshot_revision
            and v1_result.sim_time_s == canonical_v1.sim_time_s
            and v1_result.evaluation_horizon_s == canonical_v1.evaluation_horizon_s
            and v1_result.objective == canonical_v1.objective
            and v1_result.offered_orders == canonical_v1.offered_orders
            and v1_result.completed_order_ids == canonical_v1.completed_order_ids
            and v1_result.unfinished_order_ids == canonical_v1.unfinished_order_ids
            and v1_result.feasibility.as_record() == canonical_v1.feasibility.as_record()
            and v1_result.diagnostics.get('source') == snapshot.source
        )
        if not same_v1:
            reasons.append('V1_RESULT_SOURCE_MISMATCH')
    checks = canonical_v1.feasibility.checks
    by_name = canonical_v1.feasibility.by_name
    unknown_required = tuple(
        name for name in REQUIRED_CONSTRAINTS
        if name not in by_name or by_name[name].status in (STATUS_UNKNOWN, STATUS_NA)
    )
    failed = tuple(check.name for check in checks if check.status == STATUS_FAIL)
    if failed:
        reasons.extend(f'CONSTRAINT_FAIL:{name}' for name in failed)
    if canonical_v1.constraint_status == STATUS_UNKNOWN:
        reasons.append('REQUIRED_OR_OPTIONAL_CONSTRAINT_UNKNOWN')
    reasons.extend(f'REQUIRED_CONSTRAINT_UNAVAILABLE:{name}' for name in unknown_required)
    for check in checks:
        if check.status == STATUS_NA and (
                not isinstance(check.detail, str) or not check.detail.strip()):
            reasons.append(f'NA_BASIS_MISSING:{check.name}')
    if not window.putaway_observed:
        reasons.append('PUTAWAY_UNOBSERVED')
    if snapshot.external_cost_status != 'OBSERVED':
        reasons.append('EXTERNAL_COST_UNKNOWN')
    if evaluation_scope != V2_SCOPE_FULL:
        reasons.append('NON_FULL_EVALUATION_SCOPE')

    no_r3 = (
        snapshot.external_cost_status == 'UNKNOWN'
        and all(by_name.get(name) is not None and by_name[name].status == STATUS_UNKNOWN
                for name in _R3_UNKNOWN_CONSTRAINTS)
    )
    other_unknown = tuple(
        name for name in unknown_required if name not in _R3_UNKNOWN_CONSTRAINTS
    )
    if (no_r3 or canonical_v1.constraint_status == STATUS_UNKNOWN
            or snapshot.external_cost_status == 'UNKNOWN'):
        evaluation_scope = V2_SCOPE_SCOPED_DIAGNOSTIC
    objective = ObjectiveVectorV2(
        N_A=summary.N_A,
        N_3=summary.N_3,
        N_F=summary.N_F,
        T_w=canonical_v1.objective.weighted_tardiness_s,
        E=canonical_v1.objective.order_exposure_seconds,
        W_res=canonical_v1.objective.residual_work_s,
        C_ext=(canonical_v1.objective.external_cost
               if snapshot.external_cost_status == 'OBSERVED' else None),
    )
    reasons = list(dict.fromkeys(reasons))
    full_key = objective.rank_key if not reasons else None
    diagnostic_key = None
    non_r3_checks_clean = all(
        check.name in _R3_UNKNOWN_CONSTRAINTS
        or check.status == STATUS_PASS
        or (check.status == STATUS_NA and isinstance(check.detail, str)
            and bool(check.detail.strip()))
        for check in checks
    )
    source_clean = not any(reason.startswith((
        'HORIZON_', 'ORDER_SET_', 'ARRIVAL_', 'ASSEMBLY_', 'DISASSEMBLY_',
        'FIXED_DENOMINATOR_', 'COMPLETION_', 'V1_',
    )) for reason in reasons)
    if (
        snapshot.external_cost_status == 'UNKNOWN'
        and not failed and not other_unknown and non_r3_checks_clean
        and source_clean and window.putaway_observed
        and not any(reason.startswith('NA_BASIS_MISSING:') for reason in reasons)
    ):
        diagnostic_key = objective.diagnostic_rank_key
    offered_ids = tuple(sorted(
        (row.order_id for row in summary.orders if row.arrived), key=str,
    ))
    diagnostics = {
        'rank_definition': '(-N_A,-N_3,-N_F,T_w,E,W_res,C_ext)',
        'diagnostic_rank_definition': '(-N_A,-N_3,-N_F,T_w,E,W_res); C_ext excluded',
        'diagnostic_exclusions': ['C_ext'] if diagnostic_key is not None else [],
        'no_r3_scoped_diagnostic': no_r3,
        'unknown_required_constraints': list(unknown_required),
        'source_mapping_valid': source_clean,
        'v1_semantics_reused': ['T_w', 'E', 'W_res', 'C_ext'],
        'comparison_tolerance': 'exact raw lexicographic values; no UOK margin',
    }
    return ObjectiveEvaluationV2(
        objective=objective,
        clock_summary=summary,
        v1_result=canonical_v1,
        constraint_status=canonical_v1.constraint_status,
        evaluation_scope=evaluation_scope,
        rank_status=V2_RANK_AVAILABLE if full_key is not None else V2_RANK_UNAVAILABLE,
        rank_key=full_key,
        diagnostic_rank_key=diagnostic_key,
        ineligibility_reasons=tuple(reasons),
        order_ids=offered_ids,
        fixed_denominator=summary.offered_orders,
        horizon_s=window.horizon_s,
        process_limit_s=window.process_limit_s,
        clock_definition=CLOCK_DEFINITION,
        granularity=V2_GRANULARITY,
        external_cost_status=snapshot.external_cost_status,
        constraint_signature=tuple(sorted((check.name, check.status) for check in checks)),
        diagnostics=diagnostics,
    )


def compare_objectives_v2(
    left: ObjectiveEvaluationV2,
    right: ObjectiveEvaluationV2,
    *,
    diagnostic: bool = False,
) -> ObjectiveComparisonV2:
    """Compare raw lexicographic keys only under identical provenance and state."""
    if not isinstance(left, ObjectiveEvaluationV2) or not isinstance(right, ObjectiveEvaluationV2):
        raise TypeError('left and right must be ObjectiveEvaluationV2 records')
    reasons: list[str] = []
    if left.order_ids != right.order_ids or left.fixed_denominator != right.fixed_denominator:
        reasons.append('ORDER_SET_OR_DENOMINATOR_MISMATCH')
    if left.horizon_s != right.horizon_s:
        reasons.append('HORIZON_MISMATCH')
    if (left.process_limit_s != right.process_limit_s
            or left.clock_definition != right.clock_definition
            or left.clock_summary.putaway_observed != right.clock_summary.putaway_observed):
        reasons.append('CLOCK_DEFINITION_MISMATCH')
    if left.granularity != right.granularity:
        reasons.append('GRANULARITY_MISMATCH')
    if left.evaluation_scope != right.evaluation_scope:
        reasons.append('EVALUATION_SCOPE_MISMATCH')
    if (left.constraint_status != right.constraint_status
            or left.constraint_signature != right.constraint_signature):
        reasons.append('CONSTRAINT_STATE_MISMATCH')
    if left.external_cost_status != right.external_cost_status:
        reasons.append('EXTERNAL_COST_STATE_MISMATCH')
    kind = 'DIAGNOSTIC_EXCLUDING_C_EXT' if diagnostic else 'FULL'
    left_key = left.diagnostic_rank_key if diagnostic else left.rank_key
    right_key = right.diagnostic_rank_key if diagnostic else right.rank_key
    if left_key is None:
        reasons.append('LEFT_RANK_UNAVAILABLE')
    if right_key is None:
        reasons.append('RIGHT_RANK_UNAVAILABLE')
    if reasons:
        return ObjectiveComparisonV2('INCOMPARABLE', tuple(dict.fromkeys(reasons)), kind)
    if left_key < right_key:
        return ObjectiveComparisonV2('BETTER', rank_kind=kind)
    if left_key > right_key:
        return ObjectiveComparisonV2('WORSE', rank_kind=kind)
    return ObjectiveComparisonV2('EQUAL', rank_kind=kind)
