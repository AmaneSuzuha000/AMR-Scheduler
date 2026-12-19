"""Fail-closed, revision-pinned Stage J decision boundaries.

The production UOK acceptor is deliberately not wired to this module.  The
boundary here is an opt-in adapter around existing action validation,
prospective evaluation, and transaction commit implementations.  A proposal is
never evidence of execution: selection, commit, and realized event evidence are
separate records.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from math import isfinite
from threading import Lock
from time import perf_counter_ns
from types import MappingProxyType
from typing import Any, Protocol

from amr_sched.stage_j.clocks import ClockWindow, OrderClockInput
from amr_sched.unified_runtime.objective_contract import (
    STATUS_PASS,
    CandidateProposal,
    ObjectiveComparisonV2,
    ObjectiveEvaluationV2,
    ObjectiveSnapshot,
    OnlineCandidateEvaluator,
    compare_objectives_v2,
    evaluate_objective_v2,
)

ASSESSMENT_ACCEPTED = 'ACCEPTED'
ASSESSMENT_REJECTED = 'REJECTED'
ASSESSMENT_UNEVALUABLE = 'UNEVALUABLE'


def _readonly(value: Any) -> Any:
    """Detach containers and expose read-only copies instead of live solver state."""
    if isinstance(value, Mapping):
        return MappingProxyType({_readonly(key): _readonly(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_readonly(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_readonly(item) for item in value)
    if value is None or isinstance(value, (str, bytes, bool, int, float)):
        return value
    # Typed actions/evaluations may be immutable application objects.  Detach
    # them rather than retaining a potentially live engine-owned instance.
    return deepcopy(value)


def _identifier(name: str, value: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not isinstance(value, str) or not value:
        raise ValueError(f'{name} must be a nonempty string' + (' or None' if optional else ''))


def _revision(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f'{name} must be a nonnegative integer')


def _time(name: str, value: float) -> float:
    result = float(value)
    if not isfinite(result) or result < 0.0:
        raise ValueError(f'{name} must be finite and nonnegative')
    return result


@dataclass(frozen=True, slots=True)
class DecisionContext:
    decision_id: str
    parent_decision_id: str | None
    revision: int
    now_s: float
    information_cutoff_s: float
    snapshot_digest: str
    scope: str
    observation: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _identifier('decision_id', self.decision_id)
        _identifier('parent_decision_id', self.parent_decision_id, optional=True)
        _revision('revision', self.revision)
        now = _time('now_s', self.now_s)
        cutoff = _time('information_cutoff_s', self.information_cutoff_s)
        if cutoff > now:
            raise ValueError('information_cutoff_s must not exceed now_s')
        _identifier('snapshot_digest', self.snapshot_digest)
        _identifier('scope', self.scope)
        if not isinstance(self.observation, Mapping):
            raise TypeError('observation must be a mapping')
        object.__setattr__(self, 'now_s', now)
        object.__setattr__(self, 'information_cutoff_s', cutoff)
        object.__setattr__(self, 'observation', _readonly(self.observation))


@dataclass(frozen=True, slots=True)
class DecisionBudget:
    budget_ms: float
    max_evals: int
    search_scenarios: int
    validation_scenarios: int
    seed: int

    def __post_init__(self) -> None:
        budget = float(self.budget_ms)
        if not isfinite(budget) or budget < 0.0:
            raise ValueError('budget_ms must be finite and nonnegative')
        for name, value, minimum in (
            ('max_evals', self.max_evals, 0),
            ('search_scenarios', self.search_scenarios, 1),
            ('validation_scenarios', self.validation_scenarios, 0),
        ):
            if type(value) is not int or value < minimum:
                raise ValueError(f'{name} must be an integer >= {minimum}')
        if type(self.seed) is not int:
            raise ValueError('seed must be an integer')
        object.__setattr__(self, 'budget_ms', budget)


@dataclass(frozen=True, slots=True)
class DecisionProposal:
    proposal_id: str
    decision_id: str
    revision: int
    source: str
    actions: tuple[Any, ...]
    local_terms: Mapping[str, Any] = field(default_factory=dict)
    provenance: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ('proposal_id', 'decision_id', 'source'):
            _identifier(name, getattr(self, name))
        _revision('revision', self.revision)
        if not isinstance(self.actions, Sequence) or isinstance(self.actions, (str, bytes)):
            raise TypeError('actions must be a sequence')
        if not isinstance(self.local_terms, Mapping) or not isinstance(self.provenance, Mapping):
            raise TypeError('local_terms and provenance must be mappings')
        object.__setattr__(self, 'actions', tuple(_readonly(action) for action in self.actions))
        object.__setattr__(self, 'local_terms', _readonly(self.local_terms))
        object.__setattr__(self, 'provenance', _readonly(self.provenance))


@dataclass(frozen=True, slots=True)
class DecisionTrace:
    decision_id: str
    parent_decision_id: str | None
    revision: int
    source: str
    selected: Any
    winner: Any
    committed: bool
    realized: Mapping[str, Any] | None
    fallback: bool
    reason: str
    information_cutoff_s: float
    proposal_id: str | None = None
    phase: str = 'SELECTED'
    incumbent: Any = None
    candidate: Any = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _identifier('decision_id', self.decision_id)
        _identifier('parent_decision_id', self.parent_decision_id, optional=True)
        _identifier('proposal_id', self.proposal_id, optional=True)
        _identifier('source', self.source)
        _identifier('phase', self.phase)
        _revision('revision', self.revision)
        cutoff = _time('information_cutoff_s', self.information_cutoff_s)
        if type(self.committed) is not bool or type(self.fallback) is not bool:
            raise ValueError('committed and fallback must be bool')
        if self.realized is not None and not isinstance(self.realized, Mapping):
            raise TypeError('realized must be a mapping or None')
        if not isinstance(self.metadata, Mapping):
            raise TypeError('metadata must be a mapping')
        object.__setattr__(self, 'information_cutoff_s', cutoff)
        for name in ('selected', 'winner', 'incumbent', 'candidate'):
            object.__setattr__(self, name, _readonly(getattr(self, name)))
        object.__setattr__(self, 'realized', None if self.realized is None else _readonly(self.realized))
        object.__setattr__(self, 'metadata', _readonly(self.metadata))


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    decision_id: str
    proposal_id: str
    status: str
    revision_before: int
    revision_after: int
    realized_metrics: Mapping[str, Any] = field(default_factory=dict)
    reason: str = ''

    def __post_init__(self) -> None:
        _identifier('decision_id', self.decision_id)
        _identifier('proposal_id', self.proposal_id)
        _identifier('status', self.status)
        _revision('revision_before', self.revision_before)
        _revision('revision_after', self.revision_after)
        if self.revision_after < self.revision_before:
            raise ValueError('revision_after must not precede revision_before')
        if not isinstance(self.realized_metrics, Mapping):
            raise TypeError('realized_metrics must be a mapping')
        object.__setattr__(self, 'realized_metrics', _readonly(self.realized_metrics))


class DecisionPolicy(Protocol):
    """Solver-facing policy; observations and proposals cross read-only boundaries."""

    def observe(self, ctx: DecisionContext) -> Mapping[str, Any]: ...

    def propose(self, obs: Mapping[str, Any], budget: DecisionBudget) -> Sequence[DecisionProposal]: ...

    def feedback(self, outcome: DecisionOutcome) -> None: ...


SchedulingPolicy = DecisionPolicy


@dataclass(frozen=True, slots=True)
class ProposalValidation:
    valid: bool
    reason: str = 'OK'
    constraint_status: str = STATUS_PASS

    def __post_init__(self) -> None:
        if type(self.valid) is not bool:
            raise ValueError('valid must be bool')
        _identifier('reason', self.reason)
        _identifier('constraint_status', self.constraint_status)


@dataclass(frozen=True, slots=True)
class ProspectiveEvidence:
    """Same-budget V2 evidence for an incumbent and one proposed candidate."""

    incumbent: ObjectiveEvaluationV2 | None
    candidate: ObjectiveEvaluationV2 | None
    budget: DecisionBudget
    incumbent_budget: DecisionBudget | None = None
    complete: bool = True
    budget_exhausted: bool = False
    method: str = 'rollout'
    reason: str = ''

    def __post_init__(self) -> None:
        if self.incumbent_budget is None:
            object.__setattr__(self, 'incumbent_budget', self.budget)
        if type(self.complete) is not bool or type(self.budget_exhausted) is not bool:
            raise ValueError('complete and budget_exhausted must be bool')


@dataclass(frozen=True, slots=True)
class DecisionAssessment:
    decision_id: str
    proposal_id: str
    revision: int
    status: str
    accepted: bool
    reason: str
    comparison: ObjectiveComparisonV2 | None = None
    incumbent: ObjectiveEvaluationV2 | None = None
    candidate: ObjectiveEvaluationV2 | None = None
    budget: DecisionBudget | None = None

    def __post_init__(self) -> None:
        _identifier('decision_id', self.decision_id)
        _identifier('proposal_id', self.proposal_id)
        _revision('revision', self.revision)
        if self.status not in {ASSESSMENT_ACCEPTED, ASSESSMENT_REJECTED, ASSESSMENT_UNEVALUABLE}:
            raise ValueError('invalid decision assessment status')
        if self.accepted != (self.status == ASSESSMENT_ACCEPTED):
            raise ValueError('accepted must agree with assessment status')
        if self.budget is not None and not isinstance(self.budget, DecisionBudget):
            raise TypeError('budget must be a DecisionBudget or None')


@dataclass(frozen=True, slots=True)
class CommitReceipt:
    success: bool
    revision_after: int
    reason: str = ''
    realized: bool = False
    realized_metrics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if type(self.success) is not bool or type(self.realized) is not bool:
            raise ValueError('success and realized must be bool')
        _revision('revision_after', self.revision_after)
        if not isinstance(self.realized_metrics, Mapping):
            raise TypeError('realized_metrics must be a mapping')
        object.__setattr__(self, 'realized_metrics', _readonly(self.realized_metrics))


class ProposalValidator(Protocol):
    def validate(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> ProposalValidation: ...


class ProspectiveAssessmentAdapter(Protocol):
    def assess(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> ProspectiveEvidence: ...


class TransactionCommitAdapter(Protocol):
    def commit(
        self, ctx: DecisionContext, proposal: DecisionProposal, assessment: DecisionAssessment,
    ) -> CommitReceipt: ...


class PrefixActionValidator:
    """Explicit adapter for the existing UOK ``validate_prefix`` safety gate."""

    def __init__(self, snapshot: Any) -> None:
        self._snapshot = snapshot

    def validate(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> ProposalValidation:
        del ctx, budget
        from amr_sched.algorithms.uok_rh import PrefixAction, validate_prefix

        if len(proposal.actions) != 1 or not isinstance(proposal.actions[0], PrefixAction):
            return ProposalValidation(False, 'ONE_PREFIX_ACTION_REQUIRED', 'FAIL')
        result = validate_prefix(self._snapshot, proposal.actions[0])
        return ProposalValidation(
            result.valid, result.reason_code, STATUS_PASS if result.valid else 'FAIL',
        )


class OnlineCandidateEvaluatorAdapter:
    """Reuse ``OnlineCandidateEvaluator`` and add its missing V2/clock boundary.

    ``rollout`` and ``clock_projector`` must return detached prospective data.
    No prediction is synthesized when either projection is absent or incomplete.
    """

    def __init__(
        self,
        rollout: Callable[[ObjectiveSnapshot, CandidateProposal, float], ObjectiveSnapshot],
        *,
        base_snapshot: ObjectiveSnapshot,
        base_clocks: tuple[OrderClockInput, ...],
        clock_projector: Callable[[ObjectiveSnapshot], tuple[OrderClockInput, ...]],
        window: ClockWindow,
        horizon_s: float,
        method: str = 'rollout',
        clock_ns: Callable[[], int] = perf_counter_ns,
    ) -> None:
        self._rollout = rollout
        self._base_snapshot = base_snapshot
        self._base_clocks = tuple(base_clocks)
        self._clock_projector = clock_projector
        self._window = window
        self._horizon_s = float(horizon_s)
        self._method = method
        self._clock_ns = clock_ns

    def assess(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> ProspectiveEvidence:
        predicted: list[ObjectiveSnapshot] = []

        def tracked_rollout(
            snapshot: ObjectiveSnapshot, candidate: CandidateProposal, horizon_s: float,
        ) -> ObjectiveSnapshot:
            result = self._rollout(snapshot, candidate, horizon_s)
            predicted.append(result)
            return result

        evaluator = OnlineCandidateEvaluator(tracked_rollout, method=self._method)
        try:
            raw = evaluator.score_candidate(
                self._base_snapshot,
                CandidateProposal(proposal.proposal_id, proposal.revision, payload=proposal.actions),
                horizon_s=self._horizon_s,
                budget_ms=budget.budget_ms,
                clock_ns=self._clock_ns,
            )
        except (TypeError, ValueError) as exc:
            return ProspectiveEvidence(
                None, None, budget, complete=False, reason=f'PROSPECTIVE_PROJECTION_INVALID:{exc}',
            )
        if raw.budget_exhausted or raw.proxy_only or len(predicted) != 1:
            return ProspectiveEvidence(
                None, None, budget, complete=False, budget_exhausted=raw.budget_exhausted,
                method=raw.method, reason='PROSPECTIVE_EVIDENCE_INCOMPLETE',
            )
        try:
            candidate_clocks = tuple(self._clock_projector(predicted[0]))
            incumbent = evaluate_objective_v2(
                self._base_snapshot, self._base_clocks, window=self._window,
                expected_revision=ctx.revision,
            )
            candidate = evaluate_objective_v2(
                predicted[0], candidate_clocks, window=self._window,
                v1_result=raw.predicted, expected_revision=ctx.revision,
            )
        except (TypeError, ValueError) as exc:
            return ProspectiveEvidence(
                None, None, budget, method=raw.method, complete=False,
                reason=f'PROSPECTIVE_V2_PROJECTION_INCOMPLETE:{exc}',
            )
        return ProspectiveEvidence(
            incumbent, candidate, budget, method=raw.method,
        )


class DecisionBoundary:
    """Stateful revision/duplicate guard around stateless validation and assessment."""

    def __init__(
        self,
        *,
        validator: ProposalValidator,
        evaluator: ProspectiveAssessmentAdapter,
        committer: TransactionCommitAdapter,
        revision: int = 0,
    ) -> None:
        _revision('revision', revision)
        self._validator = validator
        self._evaluator = evaluator
        self._committer = committer
        self._revision = revision
        self._committed_proposals: set[str] = set()
        self._committed_decisions: set[str] = set()
        self._traces: list[DecisionTrace] = []
        self._commit_lock = Lock()

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def traces(self) -> tuple[DecisionTrace, ...]:
        return tuple(self._traces)

    def validate(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> ProposalValidation:
        if proposal.decision_id != ctx.decision_id:
            return ProposalValidation(False, 'DECISION_ID_MISMATCH', 'FAIL')
        if proposal.revision != ctx.revision or ctx.revision != self._revision:
            return ProposalValidation(False, 'STALE_REVISION', 'UNKNOWN')
        result = self._validator.validate(ctx, proposal, budget)
        if not isinstance(result, ProposalValidation):
            raise TypeError('validator must return ProposalValidation')
        if not result.valid:
            return result
        if result.constraint_status != STATUS_PASS:
            return ProposalValidation(False, 'HARD_CONSTRAINT_NOT_PASS', result.constraint_status)
        return result

    def assess(
        self, ctx: DecisionContext, proposal: DecisionProposal, budget: DecisionBudget,
    ) -> DecisionAssessment:
        validation = self.validate(ctx, proposal, budget)
        if not validation.valid:
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_REJECTED, False, validation.reason, budget=budget,
            )
        evidence = self._evaluator.assess(ctx, proposal, budget)
        if not isinstance(evidence, ProspectiveEvidence):
            raise TypeError('evaluator must return ProspectiveEvidence')
        if (
            not evidence.complete or evidence.budget_exhausted
            or evidence.incumbent is None or evidence.candidate is None
            or evidence.method != 'rollout'
        ):
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_UNEVALUABLE, False,
                evidence.reason or 'REAL_PROSPECTIVE_EVIDENCE_UNAVAILABLE',
                budget=budget,
            )
        if evidence.budget != evidence.incumbent_budget or evidence.budget != budget:
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_UNEVALUABLE, False, 'INCUMBENT_CANDIDATE_BUDGET_MISMATCH',
                incumbent=evidence.incumbent, candidate=evidence.candidate,
                budget=budget,
            )
        if not evidence.incumbent.eligible_for_acceptance:
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_UNEVALUABLE, False, 'INCUMBENT_V2_EVIDENCE_INELIGIBLE',
                incumbent=evidence.incumbent, candidate=evidence.candidate,
                budget=budget,
            )
        if evidence.candidate.constraint_status == 'FAIL':
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_REJECTED, False, 'CANDIDATE_HARD_CONSTRAINT_NOT_PASS',
                incumbent=evidence.incumbent, candidate=evidence.candidate,
                budget=budget,
            )
        if not evidence.candidate.eligible_for_acceptance:
            return DecisionAssessment(
                ctx.decision_id, proposal.proposal_id, proposal.revision,
                ASSESSMENT_UNEVALUABLE, False, 'CANDIDATE_V2_EVIDENCE_INCOMPLETE',
                incumbent=evidence.incumbent, candidate=evidence.candidate,
                budget=budget,
            )
        comparison = compare_objectives_v2(evidence.candidate, evidence.incumbent)
        if comparison.outcome == 'INCOMPARABLE':
            status, reason = ASSESSMENT_UNEVALUABLE, 'V2_INCOMPARABLE:' + comparison.reason
        elif comparison.outcome == 'BETTER':
            status, reason = ASSESSMENT_ACCEPTED, 'V2_BETTER'
        else:
            status, reason = ASSESSMENT_REJECTED, f'V2_{comparison.outcome}'
        return DecisionAssessment(
            ctx.decision_id, proposal.proposal_id, proposal.revision, status,
            status == ASSESSMENT_ACCEPTED, reason, comparison,
            evidence.incumbent, evidence.candidate, budget=budget,
        )

    def _rejected_commit(
        self, ctx: DecisionContext, proposal: DecisionProposal, status: str, reason: str,
    ) -> DecisionOutcome:
        return DecisionOutcome(
            ctx.decision_id, proposal.proposal_id, status,
            self._revision, self._revision, reason=reason,
        )

    def commit(
        self,
        ctx: DecisionContext,
        proposal: DecisionProposal,
        assessment: DecisionAssessment,
        budget: DecisionBudget,
    ) -> DecisionOutcome:
        with self._commit_lock:
            if proposal.proposal_id in self._committed_proposals or ctx.decision_id in self._committed_decisions:
                return self._rejected_commit(ctx, proposal, 'ALREADY_COMMITTED', 'DUPLICATE_COMMIT')
            # Recheck the live revision and every adapter-enforced safety gate at the
            # commit cut; a previously accepted assessment is not a commit permit.
            validation = self.validate(ctx, proposal, budget)
            if not validation.valid:
                status = 'STALE' if validation.reason == 'STALE_REVISION' else 'REJECTED'
                return self._rejected_commit(ctx, proposal, status, validation.reason)
            if assessment.budget is None or assessment.budget != budget:
                return self._rejected_commit(ctx, proposal, 'REJECTED', 'ASSESSMENT_BUDGET_MISMATCH')
            if (
                not assessment.accepted or assessment.decision_id != ctx.decision_id
                or assessment.proposal_id != proposal.proposal_id
                or assessment.revision != self._revision
                or assessment.candidate is None
                or not assessment.candidate.eligible_for_acceptance
            ):
                return self._rejected_commit(ctx, proposal, 'REJECTED', 'ASSESSMENT_NOT_COMMITTABLE')
            before = self._revision
            try:
                receipt = self._committer.commit(ctx, proposal, assessment)
            except Exception as exc:
                return self._rejected_commit(
                    ctx, proposal, 'COMMIT_FAILED', f'{type(exc).__name__}:{exc}',
                )
            if not isinstance(receipt, CommitReceipt):
                raise TypeError('committer must return CommitReceipt')
            if not receipt.success:
                return self._rejected_commit(ctx, proposal, 'COMMIT_FAILED', receipt.reason or 'COMMIT_FAILED')
            if receipt.revision_after != before + 1:
                raise RuntimeError('successful commit receipt must advance revision by exactly one')
            self._revision = receipt.revision_after
            self._committed_proposals.add(proposal.proposal_id)
            self._committed_decisions.add(ctx.decision_id)
            realized = dict(receipt.realized_metrics) if receipt.realized else {}
            outcome = DecisionOutcome(
                ctx.decision_id, proposal.proposal_id, 'COMMITTED', before, self._revision,
                realized, receipt.reason or 'COMMITTED',
            )
            self._traces.append(DecisionTrace(
                ctx.decision_id, ctx.parent_decision_id, before, proposal.source,
                proposal.actions, proposal.proposal_id, True,
                dict(receipt.realized_metrics) if receipt.realized else None,
                False, outcome.reason, ctx.information_cutoff_s,
                proposal_id=proposal.proposal_id, phase='COMMITTED',
            ))
            return outcome


def validate_proposal(
    ctx: DecisionContext,
    proposal: DecisionProposal,
    budget: DecisionBudget,
    boundary: DecisionBoundary,
) -> ProposalValidation:
    return boundary.validate(ctx, proposal, budget)


def assess_proposal(
    ctx: DecisionContext,
    proposal: DecisionProposal,
    budget: DecisionBudget,
    boundary: DecisionBoundary,
) -> DecisionAssessment:
    return boundary.assess(ctx, proposal, budget)


def commit_proposal(
    ctx: DecisionContext,
    proposal: DecisionProposal,
    assessment: DecisionAssessment,
    budget: DecisionBudget,
    boundary: DecisionBoundary,
) -> DecisionOutcome:
    return boundary.commit(ctx, proposal, assessment, budget)


__all__ = [
    'ASSESSMENT_ACCEPTED',
    'ASSESSMENT_REJECTED',
    'ASSESSMENT_UNEVALUABLE',
    'CommitReceipt',
    'DecisionAssessment',
    'DecisionBoundary',
    'DecisionBudget',
    'DecisionContext',
    'DecisionOutcome',
    'DecisionPolicy',
    'DecisionProposal',
    'DecisionTrace',
    'OnlineCandidateEvaluatorAdapter',
    'PrefixActionValidator',
    'ProposalValidation',
    'ProspectiveAssessmentAdapter',
    'ProspectiveEvidence',
    'SchedulingPolicy',
    'TransactionCommitAdapter',
    'assess_proposal',
    'commit_proposal',
    'validate_proposal',
]
