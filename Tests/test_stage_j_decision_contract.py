"""Stage J decision identity, fail-closed assessment, and transaction tests."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict

import pytest

from amr_sched.algorithms.uok_rh import (
    RolloutOutcome,
    UokRhConfig,
    export_uok_provenance,
)
from amr_sched.stage_j.clocks import ClockWindow, OrderClockInput
from amr_sched.stage_j.decision_contract import (
    CommitReceipt,
    DecisionAssessment,
    DecisionBoundary,
    DecisionBudget,
    DecisionContext,
    DecisionPolicy,
    DecisionProposal,
    OnlineCandidateEvaluatorAdapter,
    ProposalValidation,
    ProspectiveEvidence,
    SchedulingPolicy,
    assess_proposal,
    commit_proposal,
    validate_proposal,
)
from amr_sched.stage_j.term_registry import TERM_REGISTRY
from amr_sched.unified_runtime.objective_contract import (
    ConstraintCheck,
    ObjectiveSnapshot,
    OrderObservation,
    all_pass_checks,
    evaluate_objective_v2,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _context(revision: int = 0, decision_id: str = 'D0') -> DecisionContext:
    return DecisionContext(decision_id, None, revision, 100.0, 90.0, 'sha256:test', 'FULL')


def _budget() -> DecisionBudget:
    return DecisionBudget(25.0, 32, 4, 4, 17)


def _proposal(revision: int = 0, proposal_id: str = 'P0', decision_id: str = 'D0') -> DecisionProposal:
    return DecisionProposal(
        proposal_id, decision_id, revision, 'test-solver', ({'pair': (1, 2)},),
        {'local': 1.0}, {'clock': 'test'},
    )


def _snapshot(tardiness: float = 0.0, *, order_id: str = 'O0') -> ObjectiveSnapshot:
    completed = 100.0 + tardiness
    return ObjectiveSnapshot(
        0, 1000.0, 1000.0,
        orders=(OrderObservation(order_id, 0.0, 100.0, completed, shop_entry_s=0.0),),
        external_cost=1.0, external_cost_status='OBSERVED', source=f'test:{order_id}:{tardiness}',
        constraint_checks=all_pass_checks(),
    )


def _clocks(snapshot: ObjectiveSnapshot) -> tuple[OrderClockInput, ...]:
    return tuple(
        OrderClockInput(row.order_id, row.released_s, row.shop_entry_s, row.completed_s, row.completed_s + 5.0)
        for row in snapshot.orders
    )


def _evaluation(tardiness: float = 0.0, *, order_id: str = 'O0', checks=None):
    snapshot = _snapshot(tardiness, order_id=order_id)
    if checks is not None:
        snapshot = ObjectiveSnapshot(
            0, 1000.0, 1000.0, orders=snapshot.orders, external_cost=1.0,
            external_cost_status='OBSERVED', source=snapshot.source, constraint_checks=checks,
        )
    return evaluate_objective_v2(
        snapshot, _clocks(snapshot), window=ClockWindow(horizon_s=1000.0, putaway_observed=True),
    )


class _Validator:
    def __init__(self, result: ProposalValidation | None = None) -> None:
        self.result = result or ProposalValidation(True)
        self.calls = 0

    def validate(self, ctx, proposal, budget) -> ProposalValidation:
        del ctx, proposal, budget
        self.calls += 1
        return self.result


class _Evaluator:
    def __init__(self, incumbent=None, candidate=None, *, complete: bool = True) -> None:
        self.incumbent = _evaluation(10.0) if incumbent is None else incumbent
        self.candidate = _evaluation(0.0) if candidate is None else candidate
        self.complete = complete
        self.budgets = []

    def assess(self, ctx, proposal, budget) -> ProspectiveEvidence:
        del ctx, proposal
        self.budgets.append(budget)
        return ProspectiveEvidence(
            self.incumbent, self.candidate, budget, complete=self.complete,
            reason='' if self.complete else 'NO_REAL_PROJECTION',
        )


class _Committer:
    def __init__(self, mode: str = 'success', *, realized: bool = False) -> None:
        self.mode = mode
        self.realized = realized
        self.calls = 0

    def commit(self, ctx, proposal, assessment) -> CommitReceipt:
        del proposal, assessment
        self.calls += 1
        if self.mode == 'raise':
            raise RuntimeError('injected transaction failure')
        if self.mode == 'fail':
            return CommitReceipt(False, ctx.revision, 'INJECTED_FAILURE')
        return CommitReceipt(
            True, ctx.revision + 1, 'APPLIED', self.realized,
            {'event': 'verified'} if self.realized else {},
        )


def _boundary(*, validator=None, evaluator=None, committer=None) -> DecisionBoundary:
    return DecisionBoundary(
        validator=_Validator() if validator is None else validator,
        evaluator=_Evaluator() if evaluator is None else evaluator,
        committer=_Committer() if committer is None else committer,
    )


def test_context_detaches_observation_and_is_read_only() -> None:
    live = {'nested': {'rows': [1, 2]}}
    ctx = DecisionContext('D', None, 0, 2.0, 1.0, 'digest', 'FULL', live)
    live['nested']['rows'].append(3)
    require(ctx.observation['nested']['rows'] == (1, 2), 'live observation leaked into context')
    with pytest.raises(TypeError):
        ctx.observation['new'] = 1
    with pytest.raises(FrozenInstanceError):
        ctx.revision = 3
    with pytest.raises(FrozenInstanceError):
        _proposal().source = 'other'
    require(SchedulingPolicy is DecisionPolicy, 'SchedulingPolicy compatibility alias drifted')


def test_future_information_and_illegal_budget_fail_at_construction() -> None:
    with pytest.raises(ValueError, match='must not exceed'):
        DecisionContext('D', None, 0, 1.0, 2.0, 'digest', 'FULL')
    for values in (
        (-1.0, 1, 1, 0, 0), (float('nan'), 1, 1, 0, 0),
        (1.0, -1, 1, 0, 0), (1.0, 1, 0, 0, 0), (1.0, 1, 1, -1, 0),
        (1.0, True, 1, 0, 0), (1.0, 1, 1, 0, True),
    ):
        with pytest.raises(ValueError):
            DecisionBudget(*values)


def test_stale_revision_and_decision_identity_are_rejected() -> None:
    boundary = _boundary()
    stale = validate_proposal(_context(1), _proposal(0), _budget(), boundary)
    require(not stale.valid and stale.reason == 'STALE_REVISION', f'stale result: {stale}')
    mismatch = validate_proposal(_context(), _proposal(decision_id='OTHER'), _budget(), boundary)
    require(not mismatch.valid and mismatch.reason == 'DECISION_ID_MISMATCH', f'mismatch: {mismatch}')


def test_hard_constraint_rejection_skips_evaluation_and_commit() -> None:
    evaluator = _Evaluator()
    committer = _Committer()
    boundary = _boundary(
        validator=_Validator(ProposalValidation(False, 'CAPABILITY', 'FAIL')),
        evaluator=evaluator, committer=committer,
    )
    assessment = assess_proposal(_context(), _proposal(), _budget(), boundary)
    require(assessment.status == 'REJECTED' and not assessment.accepted, f'hard gate: {assessment}')
    outcome = commit_proposal(_context(), _proposal(), assessment, _budget(), boundary)
    require(outcome.status == 'REJECTED' and outcome.revision_after == 0, f'commit gate: {outcome}')
    require(not evaluator.budgets and committer.calls == 0 and not boundary.traces, 'rejection crossed adapter boundary')


def test_same_budget_v2_better_equal_fail_unknown_and_incomparable() -> None:
    accepted = _boundary().assess(_context(), _proposal(), _budget())
    require(accepted.accepted and accepted.comparison.outcome == 'BETTER', f'V2 better: {accepted}')

    equal = _boundary(evaluator=_Evaluator(candidate=_evaluation(10.0))).assess(
        _context(), _proposal(), _budget(),
    )
    require(equal.status == 'REJECTED' and equal.comparison.outcome == 'EQUAL', 'equal candidate accepted')

    failed_checks = tuple(
        ConstraintCheck(row.name, 'FAIL', 'test', 1) if row.name == 'capability' else row
        for row in all_pass_checks()
    )
    failed = _boundary(evaluator=_Evaluator(candidate=_evaluation(0.0, checks=failed_checks))).assess(
        _context(), _proposal(), _budget(),
    )
    require(failed.status == 'REJECTED' and failed.candidate.constraint_status == 'FAIL', 'FAIL was not rejected')

    unknown_checks = tuple(
        ConstraintCheck(row.name, 'UNKNOWN', 'missing') if row.name == 'inventory_ledger' else row
        for row in all_pass_checks()
    )
    unknown = _boundary(evaluator=_Evaluator(candidate=_evaluation(0.0, checks=unknown_checks))).assess(
        _context(), _proposal(), _budget(),
    )
    require(unknown.status == 'UNEVALUABLE' and not unknown.accepted, 'UNKNOWN entered acceptance')

    incomparable = _boundary(evaluator=_Evaluator(candidate=_evaluation(0.0, order_id='OTHER'))).assess(
        _context(), _proposal(), _budget(),
    )
    require(incomparable.status == 'UNEVALUABLE' and incomparable.comparison.outcome == 'INCOMPARABLE',
            'different cohorts were formally compared')


def test_missing_prospective_projection_is_unevaluable() -> None:
    assessment = _boundary(evaluator=_Evaluator(complete=False)).assess(_context(), _proposal(), _budget())
    require(assessment.status == 'UNEVALUABLE' and assessment.reason == 'NO_REAL_PROJECTION',
            f'missing evidence fabricated acceptance: {assessment}')


def test_success_duplicate_stale_and_unrealized_commit() -> None:
    committer = _Committer(realized=False)
    boundary = _boundary(committer=committer)
    ctx, proposal = _context(), _proposal()
    assessment = boundary.assess(ctx, proposal, _budget())
    outcome = boundary.commit(ctx, proposal, assessment, _budget())
    require(outcome.status == 'COMMITTED' and outcome.revision_after == 1, f'commit: {outcome}')
    require(outcome.realized_metrics == {} and boundary.traces[0].realized is None,
            'unexecuted assignment was marked realized')
    require(boundary.traces[0].committed and not boundary.traces[0].fallback, 'successful trace missing')
    duplicate = boundary.commit(ctx, proposal, assessment, _budget())
    require(duplicate.status == 'ALREADY_COMMITTED' and duplicate.revision_after == 1, 'duplicate commit accepted')
    stale = boundary.commit(ctx, _proposal(proposal_id='P1'), assessment, _budget())
    require(stale.status in {'ALREADY_COMMITTED', 'STALE'} and stale.revision_after == 1, 'stale commit changed revision')
    require(committer.calls == 1 and len(boundary.traces) == 1, 'failed/duplicate commit wrote success evidence')


def test_failed_transaction_and_exception_never_advance_or_trace() -> None:
    for mode in ('fail', 'raise'):
        committer = _Committer(mode)
        boundary = _boundary(committer=committer)
        ctx, proposal = _context(), _proposal()
        assessment = boundary.assess(ctx, proposal, _budget())
        outcome = boundary.commit(ctx, proposal, assessment, _budget())
        require(outcome.status == 'COMMIT_FAILED' and outcome.revision_after == 0, f'{mode}: {outcome}')
        require(boundary.revision == 0 and not boundary.traces, f'{mode}: failure wrote success trace')


def test_realized_metrics_require_explicit_verified_receipt() -> None:
    boundary = _boundary(committer=_Committer(realized=True))
    ctx, proposal = _context(), _proposal()
    outcome = boundary.commit(ctx, proposal, boundary.assess(ctx, proposal, _budget()), _budget())
    require(outcome.realized_metrics['event'] == 'verified', 'verified event metrics missing')
    require(boundary.traces[0].realized['event'] == 'verified', 'verified trace realization missing')


def test_online_candidate_evaluator_adapter_reuses_real_v1_and_v2() -> None:
    base = _snapshot(10.0)

    def rollout(snapshot, candidate, horizon):
        del candidate
        require(snapshot is base and horizon == 1000.0, 'online evaluator inputs drifted')
        return _snapshot(0.0)

    adapter = OnlineCandidateEvaluatorAdapter(
        rollout, base_snapshot=base, base_clocks=_clocks(base), clock_projector=_clocks,
        window=ClockWindow(horizon_s=1000.0, putaway_observed=True), horizon_s=1000.0,
        clock_ns=iter((0, 1_000_000)).__next__,
    )
    boundary = _boundary(evaluator=adapter)
    first = boundary.assess(_context(), _proposal(), _budget())
    require(first.accepted and first.comparison.outcome == 'BETTER', f'online V2 adapter: {first}')


def test_uok_provenance_all_terms_scalar_service_clock_and_default_config() -> None:
    cfg = UokRhConfig()
    before = asdict(cfg)
    outcome = RolloutOutcome(
        0, 504.8, 10.0, 10800.0, 1, 2.0, 3.0, 4.0, 5.0, 6.0,
        7.0, 8.0, 9.0, 10.0, {}, {}, {}, {}, {},
    )
    provenance = export_uok_provenance(outcome, cfg)
    require(set(provenance.terms) == set(TERM_REGISTRY) and len(provenance.terms) == 8, 'eight-term export incomplete')
    expected = 10.0 + 1.0 + 2.0 + 3.0 + 8.0 + 0.5 + 0.3 + 480.0
    require(provenance.reconstructed_scalar_cost == pytest.approx(expected), f'scalar decomposition: {provenance}')
    require(provenance.scalar_cost == pytest.approx(provenance.reconstructed_scalar_cost),
            'exported scalar does not match its eight terms')
    require(provenance.config == before and cfg.min_advantage_margin_s == 5.0, 'UOK defaults changed')
    require('SERVICE clock' in provenance.service_clock_note and 'not the official' in provenance.service_clock_note,
            'n_3h/e_3h clock basis is ambiguous')
    require('master_seed=20261217' in provenance.scenario_source and 'scenario_idx=0' in provenance.scenario_source,
            'scenario provenance missing')
    with pytest.raises(TypeError):
        provenance.config['seed'] = 9
    require(asdict(cfg) == before, 'read-only provenance export mutated config')


def test_assessment_constructor_rejects_inconsistent_acceptance() -> None:
    with pytest.raises(ValueError, match='accepted must agree'):
        DecisionAssessment('D', 'P', 0, 'REJECTED', True, 'invalid')


def test_commit_rejects_changed_or_missing_assessment_budget() -> None:
    committer = _Committer()
    boundary = _boundary(committer=committer)
    ctx, proposal = _context(), _proposal()
    assessed_budget = DecisionBudget(25.0, 32, 4, 4, 17)
    assessment = boundary.assess(ctx, proposal, assessed_budget)
    require(assessment.accepted and assessment.budget == assessed_budget, f'assessment budget missing: {assessment}')

    different_budget = DecisionBudget(900.0, 999, 8, 0, 999)
    mismatch = boundary.commit(ctx, proposal, assessment, different_budget)
    require(
        mismatch.status == 'REJECTED' and mismatch.reason == 'ASSESSMENT_BUDGET_MISMATCH'
        and mismatch.revision_after == 0 and committer.calls == 0 and not boundary.traces,
        f'changed-budget commit was allowed: {mismatch}',
    )

    unbound = DecisionAssessment(
        ctx.decision_id, proposal.proposal_id, ctx.revision, 'ACCEPTED', True, 'manual',
        assessment.comparison, assessment.incumbent, assessment.candidate, budget=None,
    )
    missing = boundary.commit(ctx, proposal, unbound, assessed_budget)
    require(
        missing.status == 'REJECTED' and missing.reason == 'ASSESSMENT_BUDGET_MISMATCH'
        and missing.revision_after == 0 and committer.calls == 0,
        f'unbudgeted assessment was committed: {missing}',
    )


def test_concurrent_duplicate_commits_execute_at_most_once() -> None:
    import threading
    import time

    barrier = threading.Barrier(2)

    class _SlowCommitter:
        def __init__(self) -> None:
            self.calls = 0

        def commit(self, ctx, proposal, assessment) -> CommitReceipt:
            del proposal, assessment
            self.calls += 1
            time.sleep(0.05)
            return CommitReceipt(True, ctx.revision + 1, 'APPLIED')

    committer = _SlowCommitter()
    boundary = _boundary(committer=committer)
    ctx, proposal, budget = _context(), _proposal(), _budget()
    assessment = boundary.assess(ctx, proposal, budget)
    outcomes: list = []

    def worker() -> None:
        barrier.wait()
        outcomes.append(boundary.commit(ctx, proposal, assessment, budget))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    statuses = sorted(row.status for row in outcomes)
    require(statuses == ['ALREADY_COMMITTED', 'COMMITTED'], f'concurrent duplicate statuses: {statuses}')
    require(committer.calls == 1 and boundary.revision == 1 and len(boundary.traces) == 1,
            f'concurrent commit ran twice: calls={committer.calls}, rev={boundary.revision}, traces={len(boundary.traces)}')
