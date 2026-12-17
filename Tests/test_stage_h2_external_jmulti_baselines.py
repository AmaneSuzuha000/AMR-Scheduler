"""Stage H2 equal-domain external J-MULTI literature baseline gates.

All checks use ``require`` so the suite remains effective under ``python -O``.
"""
from __future__ import annotations

from collections.abc import Callable

from amr_sched.algorithms.external_jmulti_baselines import (
    EXTERNAL_JMULTI_BASELINES,
    solve_he2022_ma,
    solve_ren2022_gpso,
)
from amr_sched.algorithms.unified_opt_kernel import KernelSolution, UnifiedKernelConfig
from amr_sched.algorithms.unified_shop_model import (
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    CausalWagon,
    DecisionVector,
    UnifiedShopModel,
    extract_causal_shop_snapshot,
)
from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.session import UnifiedSession


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _leg(
    job_id: int,
    wagon_id: int,
    due_s: float,
    *,
    eligible: tuple[int, ...] = (0, 1),
    empty: dict[int, float] | None = None,
    loaded: dict[int, float] | None = None,
    dock: dict[int, float] | None = None,
) -> CausalTransportLeg:
    empty = empty or {aid: 10.0 for aid in eligible}
    loaded = loaded or {aid: 20.0 for aid in eligible}
    dock = dock or {aid: 5.0 for aid in eligible}
    return CausalTransportLeg(
        job_id=job_id,
        wagon_id=wagon_id,
        component='wheelset',
        phase='outbound',
        origin=f'depot:{wagon_id}',
        destination=f'ws:{wagon_id}',
        released_s=0.0,
        due_s=due_s,
        eligible_agents=eligible,
        empty_time_by_agent=empty,
        loaded_time_by_agent=loaded,
        dock_time_by_agent=dock,
    )


def _suboptimal_snapshot(*, with_locks: bool = False) -> CausalShopSnapshot:
    # Greedy dispatch takes AGV 0 for the non-urgent leg first, forcing the urgent
    # leg onto slow AGV 1. current_bay also deliberately stacks both bay operations.
    legs = (
        _leg(10, 0, 2000.0, empty={0: 10.0, 1: 11.0}),
        _leg(11, 1, 300.0, empty={0: 12.0, 1: 200.0}),
    )
    locked_legs: tuple[CausalTransportLeg, ...] = ()
    locked_ops: tuple[CausalBayOp, ...] = ()
    if with_locks:
        locked_legs = (CausalTransportLeg(
            job_id=90,
            wagon_id=None,
            component='brake_valve',
            phase='outbound',
            origin='locked-origin',
            destination='locked-destination',
            released_s=0.0,
            due_s=900.0,
            locked=True,
            assigned_agent=0,
            remaining_delivery_s=35.0,
            remaining_total_s=50.0,
            eligible_agents=(0,),
            empty_time_by_agent={0: 0.0},
            loaded_time_by_agent={0: 35.0},
            dock_time_by_agent={0: 0.0},
        ),)
        locked_ops = (CausalBayOp(
            'op:w0:locked', 0, 'locked_stage', 40.0,
            ('bay:wheelset:0', 'bay:wheelset:1'),
            release_s=0.0, locked=True, locked_bay='bay:wheelset:0',
        ),)
    free_ops = (
        CausalBayOp(
            'op:w0:wheelset', 0, 'wheelset', 160.0,
            ('bay:wheelset:0', 'bay:wheelset:1'), predecessors=('tr:10',),
            current_bay='bay:wheelset:0',
        ),
        CausalBayOp(
            'op:w1:wheelset', 1, 'wheelset', 140.0,
            ('bay:wheelset:0', 'bay:wheelset:1'), predecessors=('tr:11',),
            current_bay='bay:wheelset:0',
        ),
    )
    return CausalShopSnapshot(
        now_s=0.0,
        wagons=(
            CausalWagon(0, 0.0, 2000.0, 1.0, 10800.0, ('op:w0:wheelset',)),
            CausalWagon(1, 0.0, 300.0, 4.0, 10800.0, ('op:w1:wheelset',)),
        ),
        bay_ops=locked_ops + free_ops,
        bay_frontier_s={'bay:wheelset:0': 0.0, 'bay:wheelset:1': 0.0},
        locked_transports=locked_legs,
        decision_transports=legs,
        agent_available_s={0: 0.0, 1: 0.0},
        agent_classes={0: object(), 1: object()},
        inter_job_empty_s={
            (0, 10, 11): 20.0, (0, 11, 10): 20.0,
            (1, 10, 11): 20.0, (1, 11, 10): 20.0,
        },
        future_recourse_s={},
        wms_allocations=(),
        hall_prices={},
    )


def _require_valid_decision(snapshot: CausalShopSnapshot, decision: DecisionVector) -> None:
    op_by_key = {op.op_key: op for op in snapshot.bay_ops}
    queued = [key for queue in decision.bay_queues.values() for key in queue]
    require(len(queued) == len(set(queued)), f'Duplicate bay operation in {queued}')
    require(set(queued) == set(op_by_key), f'Bay operation mismatch: {queued}')
    for key, op in op_by_key.items():
        if op.is_future_recourse:
            require(any(key in queue for queue in decision.bay_queues.values()), f'Lost future recourse {key}')
            continue
        unit = decision.bay_assignments.get(key)
        require(unit in op.compatible_bays, f'Ineligible bay {unit} for {key}')
        require(key in decision.bay_queues.get(unit, ()), f'{key} absent from assigned {unit}')
        if op.locked:
            expected = op.locked_bay if op.locked_bay in op.compatible_bays else op.compatible_bays[0]
            require(unit == expected, f'Locked bay changed for {key}: {unit} != {expected}')
            require(decision.bay_queues[expected][0] == key, f'Locked prefix changed for {key}')

    assignments = decision.transport_assignments
    order = decision.transport_order
    require(len(order) == len(set(order)), f'Duplicate transport job in order {order}')
    require(set(order) == set(assignments), f'Transport order/assignment mismatch: {order}, {assignments}')
    require(
        len(assignments.values()) == len(set(assignments.values())),
        f'Duplicate carrier assignment: {assignments}',
    )
    leg_by_id = {leg.job_id: leg for leg in snapshot.decision_transports}
    for jid, aid in assignments.items():
        require(jid in leg_by_id, f'Unknown or locked transport {jid} entered DecisionVector')
        require(aid in leg_by_id[jid].eligible_agents, f'Ineligible carrier {aid} for job {jid}')
        require(aid in snapshot.agent_available_s, f'Unavailable carrier {aid} for job {jid}')
    for leg in snapshot.locked_transports:
        require(leg.job_id not in assignments, f'Locked transport {leg.job_id} was modified')


def _check_common(model: UnifiedShopModel, solution: KernelSolution, solver: str) -> None:
    require(solution.solver == solver, f'Wrong solver tag: {solution.solver}')
    require(solution.evaluation.feasible, f'{solver} returned infeasible evaluation')
    _require_valid_decision(model.snapshot, solution.decision)
    reference = model.full_evaluate_reference(solution.decision)
    require(reference.feasible, f'{solver} reference evaluation is infeasible')
    require(
        reference.lex_objective == solution.evaluation.lex_objective,
        f'{solver} reference mismatch: {reference.lex_objective} != {solution.evaluation.lex_objective}',
    )
    trace = solution.anytime_trace
    require(bool(trace), f'{solver} omitted anytime trace')
    for index in range(1, len(trace)):
        require(trace[index][0] >= trace[index - 1][0], f'{solver} trace time is not monotonic')
        require(
            trace[index][1] <= trace[index - 1][1],
            f'{solver} trace objective worsened: {trace[index - 1:index + 1]}',
        )


def test_metadata_and_equal_domain_contract() -> None:
    expected = {
        'paper_derived_he2022_ma': '10.20965/jaciii.2022.p0974',
        'paper_derived_ren2022_gpso': '10.1080/00207543.2021.1968526',
    }
    require(set(EXTERNAL_JMULTI_BASELINES) == set(expected), 'Baseline metadata keys mismatch')
    for name, doi in expected.items():
        metadata = EXTERNAL_JMULTI_BASELINES[name]
        require(metadata['doi'] == doi, f'{name} DOI mismatch')
        require(metadata['track'] == 'J-MULTI', f'{name} track mismatch')
        require(
            metadata['equivalence_tier'] == 'FAITHFUL_PAPER_DERIVED',
            f'{name} equivalence tier mismatch',
        )
        require(bool(metadata['citation']), f'{name} citation is empty')
        require(bool(metadata['paper_defaults']), f'{name} paper defaults are empty')
        require(bool(metadata['equal_domain_adaptation_notes']), f'{name} adaptation notes are empty')


def _improvement_witness(
    solver: Callable[..., KernelSolution], name: str,
) -> None:
    model = UnifiedShopModel(_suboptimal_snapshot())
    initial = model.full_evaluate_reference(model.initial_decision)
    cfg = UnifiedKernelConfig(
        budget_ms=1000.0, max_evals=256, deterministic_budget=True, seed=7301,
    )
    solution = solver(model, cfg)
    _check_common(model, solution, name)
    require(solution.improved, f'{name} did not set improved')
    require(
        solution.evaluation.lex_objective < initial.lex_objective,
        f'{name} failed strict improvement: {initial.lex_objective} -> {solution.evaluation.lex_objective}',
    )
    print(
        f'{name} synthetic lex {initial.lex_objective} -> {solution.evaluation.lex_objective}; '
        f'evals={solution.evals_used}; total_ms={solution.total_ms:.3f}'
    )


def test_he2022_ma_improves_suboptimal_fjsp_agv_instance() -> None:
    _improvement_witness(solve_he2022_ma, 'paper_derived_he2022_ma')


def test_ren2022_gpso_improves_suboptimal_fjsp_agv_instance() -> None:
    _improvement_witness(solve_ren2022_gpso, 'paper_derived_ren2022_gpso')


def test_commitment_locks_and_eligibility_strictly_preserved() -> None:
    cfg = UnifiedKernelConfig(max_evals=128, deterministic_budget=True, seed=991)
    for solver, name, kwargs in (
        (solve_he2022_ma, 'paper_derived_he2022_ma', {'crossover_prob': 1.0, 'mutation_prob': 1.0}),
        (solve_ren2022_gpso, 'paper_derived_ren2022_gpso', {
            'pbest_crossover_prob': 1.0, 'gbest_crossover_prob': 1.0, 'mutation_prob': 1.0,
        }),
    ):
        model = UnifiedShopModel(_suboptimal_snapshot(with_locks=True))
        original_evaluate = model.evaluate_decision

        def checked_evaluate(decision: DecisionVector, *, _original=original_evaluate) -> object:
            _require_valid_decision(model.snapshot, decision)
            return _original(decision)

        model.evaluate_decision = checked_evaluate  # type: ignore[method-assign]
        solution = solver(model, cfg, **kwargs)
        _check_common(model, solution, name)
        require(solution.decision.bay_assignments['op:w0:locked'] == 'bay:wheelset:0', 'Locked bay moved')
        require(90 not in solution.decision.transport_assignments, 'Locked transport entered decision')


def test_deterministic_budget_repeatability_and_max_evals() -> None:
    cfg = UnifiedKernelConfig(
        budget_ms=0.0, max_evals=64, deterministic_budget=True, seed=20260317,
    )
    for solver in (solve_he2022_ma, solve_ren2022_gpso):
        model = UnifiedShopModel(_suboptimal_snapshot(with_locks=True))
        first = solver(model, cfg)
        second = solver(model, cfg)
        require(first.decision == second.decision, f'{solver.__name__} decision is not repeatable')
        require(
            first.evaluation.lex_objective == second.evaluation.lex_objective,
            f'{solver.__name__} objective is not repeatable',
        )
        require(first.evals_used == second.evals_used, f'{solver.__name__} eval count is not repeatable')
        require(first.improved == second.improved, f'{solver.__name__} improved flag is not repeatable')
        require(first.evals_used <= 64 and second.evals_used <= 64, f'{solver.__name__} exceeded max_evals')


def test_live_railway03_slp_snapshot_smoke_and_budget() -> None:
    spec = load_scenario('railway03_slp')
    workload = make_workload(
        13101, waves=1, wagons_per_wave=3, wave_period_s=1200, release_jitter_s=0,
    )
    session = UnifiedSession.from_preset(
        'stage-h2-external-jmulti-live', spec, preset='M2-Ext-Unified', workload=workload,
        config=RunConfig(seed=13101, fleet_size=4, horizon_s=6000),
        deterministic_v400_budget=True,
    )
    session.step_to(900)
    snapshot = extract_causal_shop_snapshot(session._engine, preserve_route_visits=True)
    model = UnifiedShopModel(snapshot)
    cfg = UnifiedKernelConfig(budget_ms=50.0, max_evals=96, seed=8128)
    for solver in (solve_he2022_ma, solve_ren2022_gpso):
        solution = solver(model, cfg)
        _check_common(model, solution, solution.solver)
        require(solution.evals_used <= 96, f'{solution.solver} exceeded live max_evals')
        require(solution.total_ms < 250.0, f'{solution.solver} live latency {solution.total_ms:.3f} ms')
        print(
            f'{solution.solver} live jobs={len(snapshot.decision_transports)} '
            f'evals={solution.evals_used}; total_ms={solution.total_ms:.3f}; '
            f'lex={solution.initial_evaluation.lex_objective} -> {solution.evaluation.lex_objective}'
        )
