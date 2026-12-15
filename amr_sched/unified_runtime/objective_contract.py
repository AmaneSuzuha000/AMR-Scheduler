"""Canonical lexicographic global evaluator for production-logistics decisions.

The evaluator is deliberately side-effect free.  Solvers may emit a candidate
schedule or trajectory, but every arm is compared through the same immutable
``ObjectiveSnapshot`` contract: hard feasibility first, then a lexicographic
objective (completed orders, weighted tardiness, WIP order-seconds, residual
work, external cost).  Local solver objectives remain diagnostic costs and do
not replace this global evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import fsum, isfinite
from statistics import mean
from typing import Any


class StaleSnapshotError(ValueError):
    """Raised when an evaluation is requested against a different revision."""


@dataclass(frozen=True, slots=True)
class OrderObservation:
    """Immutable state of one offered order at the evaluation boundary."""

    order_id: int | str
    released_s: float
    due_s: float
    completed_s: float | None = None
    tardiness_weight: float = 1.0
    residual_work_s: float = 0.0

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


@dataclass(frozen=True, slots=True)
class ObjectiveSnapshot:
    """A revision-pinned, read-only snapshot consumed by the global evaluator."""

    state_revision: int
    sim_time_s: float
    evaluation_horizon_s: float
    orders: tuple[OrderObservation, ...] = ()
    offer_cutoff_s: float | None = None
    safety_violations: int = 0
    precedence_violations: int = 0
    commitment_violations: int = 0
    capability_violations: int = 0
    inventory_violations: int = 0
    external_cost: float = 0.0
    source: str = ''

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
        violation_fields = (self.safety_violations, self.precedence_violations,
                            self.commitment_violations, self.capability_violations,
                            self.inventory_violations)
        if any(type(value) is not int or value < 0 for value in violation_fields):
            raise ValueError('Violation counters must be nonnegative integers')
        if not isfinite(float(self.external_cost)):
            raise ValueError('external_cost must be finite')
        orders = tuple(self.orders)
        if any(not isinstance(order, OrderObservation) for order in orders):
            raise TypeError('orders must contain OrderObservation records')
        if len({order.order_id for order in orders}) != len(orders):
            raise ValueError('order_id values must be unique within an evaluation snapshot')
        object.__setattr__(self, 'orders', orders)
        object.__setattr__(self, 'source', str(self.source))


@dataclass(frozen=True, slots=True)
class FeasibilityReport:
    """Hard-constraint feasibility summary; violations always dominate objectives."""

    safety_violations: int = 0
    precedence_violations: int = 0
    commitment_violations: int = 0
    capability_violations: int = 0
    inventory_violations: int = 0

    @property
    def total_violations(self) -> int:
        return (self.safety_violations + self.precedence_violations + self.commitment_violations
                + self.capability_violations + self.inventory_violations)

    @property
    def feasible(self) -> bool:
        return self.total_violations == 0

    def as_record(self) -> dict[str, Any]:
        return {
            'feasible': self.feasible,
            'total_violations': self.total_violations,
            'safety_violations': self.safety_violations,
            'precedence_violations': self.precedence_violations,
            'commitment_violations': self.commitment_violations,
            'capability_violations': self.capability_violations,
            'inventory_violations': self.inventory_violations,
        }


@dataclass(frozen=True, slots=True)
class ObjectiveVector:
    """Lexicographic global objective for one evaluation window.

    Lower is better in ``rank_key``: completed orders are negated so that more
    completions rank first; remaining terms are minimized in the declared order.
    """

    completed_orders: int
    weighted_tardiness_s: float
    wip_order_seconds: float
    residual_work_s: float
    external_cost: float

    @property
    def rank_key(self) -> tuple[float, float, float, float, float]:
        return (-float(self.completed_orders), self.weighted_tardiness_s,
                self.wip_order_seconds, self.residual_work_s, self.external_cost)

    def better_than(self, other: 'ObjectiveVector') -> bool:
        return self.rank_key < other.rank_key

    def as_record(self) -> dict[str, float | int]:
        return {
            'completed_orders': self.completed_orders,
            'weighted_tardiness_s': self.weighted_tardiness_s,
            'wip_order_seconds': self.wip_order_seconds,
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

    @property
    def feasible(self) -> bool:
        return self.feasibility.feasible

    def better_than(self, other: 'EvaluationResult') -> bool:
        """Compare feasible results first, then lexicographic global objective."""
        if self.feasible != other.feasible:
            return self.feasible
        return self.objective.better_than(other.objective)

    def as_record(self) -> dict[str, Any]:
        return {
            'snapshot_revision': self.snapshot_revision,
            'sim_time_s': self.sim_time_s,
            'evaluation_horizon_s': self.evaluation_horizon_s,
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
    """Pure evaluator shared by all solver arms and experiment harnesses."""

    @staticmethod
    def evaluate(snapshot: ObjectiveSnapshot, *,
                 expected_revision: int | None = None) -> EvaluationResult:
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
        wip_terms: list[float] = []
        residual_terms: list[float] = []
        for order in offered:
            completed_by_horizon = (order.completed_s is not None
                                    and order.completed_s <= horizon)
            if completed_by_horizon:
                completed.append(order)
                end_s = float(order.completed_s)
                tardiness_terms.append(max(0.0, end_s - order.due_s) * order.tardiness_weight)
                wip_terms.append(max(0.0, end_s - order.released_s))
            else:
                unfinished.append(order)
                tardiness_terms.append(max(0.0, horizon - order.due_s) * order.tardiness_weight)
                wip_terms.append(max(0.0, horizon - order.released_s))
                residual_terms.append(order.residual_work_s)
        completed_ids = tuple(sorted((order.order_id for order in completed), key=str))
        unfinished_ids = tuple(sorted((order.order_id for order in unfinished), key=str))
        makespan = max((float(order.completed_s) for order in completed), default=None)
        turnaround = (mean(float(order.completed_s) - order.released_s for order in completed)
                      if completed else None)
        feasibility = FeasibilityReport(
            safety_violations=snapshot.safety_violations,
            precedence_violations=snapshot.precedence_violations,
            commitment_violations=snapshot.commitment_violations,
            capability_violations=snapshot.capability_violations,
            inventory_violations=snapshot.inventory_violations,
        )
        objective = ObjectiveVector(
            completed_orders=len(completed),
            weighted_tardiness_s=fsum(tardiness_terms),
            wip_order_seconds=fsum(wip_terms),
            residual_work_s=fsum(residual_terms),
            external_cost=float(snapshot.external_cost),
        )
        diagnostics = {
            'source': snapshot.source,
            'cohort_definition': 'offered orders with released_s < offer_cutoff_s',
            'offer_cutoff_s': cutoff,
            'unfinished_orders_censored_at_horizon': len(unfinished),
            'makespan_scope': 'latest completed order completion <= evaluation_horizon_s',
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
        )

    @staticmethod
    def capture_engine(engine, *, revision: int | None = None,
                       horizon_s: float | None = None,
                       offer_cutoff_s: float | None = None,
                       source: str = 'rf_mars_engine') -> ObjectiveSnapshot:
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
        joint = engine._core_sched_joint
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
            residual = 0.0
            if completed is None:
                if joint is not None:
                    residual = float(joint.remaining_lower_bound(engine, wagon))
                else:
                    residual = GlobalObjectiveEvaluator._nominal_remaining_work(engine, wagon)
            orders.append(OrderObservation(
                order_id=wid,
                released_s=released,
                due_s=float(engine._wagon_due(wagon)),
                completed_s=completed,
                tardiness_weight=weight,
                residual_work_s=residual,
            ))
        safety = (int(engine.collisions) + int(engine.headway_violations)
                  + int(engine.exclusive_violations))
        precedence = sum(int(wagon.precedence_violations()) for wagon in engine.wagons.values())
        commitment = int(engine.commitment_guard.audit.hard_tier_preempt_violations)
        capability = int(engine.capability_violations)
        return ObjectiveSnapshot(
            state_revision=revision,
            sim_time_s=now_s,
            evaluation_horizon_s=evaluation_horizon,
            orders=tuple(orders),
            offer_cutoff_s=offer_cutoff_s,
            safety_violations=safety,
            precedence_violations=precedence,
            commitment_violations=commitment,
            capability_violations=capability,
            inventory_violations=0,
            external_cost=0.0,
            source=source,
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
        )

    @staticmethod
    def _nominal_remaining_work(engine, wagon) -> float:
        """Nominal machine-work diagnostic used when no joint controller is attached."""
        work = fsum(float(value) for value in engine._remaining_machine_paths(wagon).values())
        if wagon.disassembly_end_s is None:
            work += float(engine._duration(wagon, 'disassembly', nominal=True))
        if wagon.completed_s is None:
            work += float(engine._duration(wagon, 'assembly', nominal=True))
        return max(0.0, work)
