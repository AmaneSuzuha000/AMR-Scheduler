"""Clean-room RHC-SADG/SHC-SADG planning and paired EXEC-ADG simulation.

The implementation is derived from Berndt et al., IEEE T-RO, DOI
10.1109/TRO.2023.3344051, Algorithms 1--3 and equations (1)--(5).  Vertices
in this module use *node occupancy* semantics: a vertex owns its resources on
the open interval ``(t_start, t_end)``.  Consequently, the reverse of
``(u, w)`` is the direct symmetric ordering ``(w, u)``.  This is equivalent
in ordering power to the paper's edge-transition shifted endpoints, while
making resource release and acquisition explicit.

No external implementation or AGPL-3.0 source is used here.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from itertools import combinations
from time import perf_counter
from types import MappingProxyType
from typing import Mapping, Sequence

from ortools.linear_solver import pywraplp

VertexId = tuple[int, int]
Edge = tuple[VertexId, VertexId]
_EPS = 1e-9

BERNDT2024_PROVENANCE: Mapping[str, str] = MappingProxyType(
    {
        "provider_id": "paper_derived_berndt2024_rhc_sadg",
        "doi": "10.1109/TRO.2023.3344051",
        "track": "EXEC-ADG",
        "equivalence_tier": "CLEAN_ROOM_PAPER_DERIVED",
        "license_note": (
            "100% clean-room implementation from IEEE T-RO equations/algorithms; "
            "zero AGPL-3.0 code"
        ),
    }
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True, slots=True)
class PlanStep:
    """One timed node-occupancy step on an agent's fixed MAPF path."""

    agent_id: int
    step_idx: int
    node: str
    t_start: float
    t_end: float
    resource_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.resource_keys:
            object.__setattr__(self, "resource_keys", (self.node,))
        _require(self.t_end >= self.t_start - _EPS, "PlanStep ends before it starts")
        _require(bool(self.node), "PlanStep node must be non-empty")
        _require(bool(self.resource_keys), "PlanStep needs at least one resource")


@dataclass(frozen=True, slots=True)
class SadgVertex:
    """One spatially exclusive action-dependency vertex ``v_i^k``."""

    vertex_id: VertexId
    agent_id: int
    seq_idx: int
    nodes: tuple[str, ...]
    resources: frozenset[str]
    t_start_est: float
    t_end_est: float
    duration_est: float


@dataclass(frozen=True, slots=True)
class SwitchablePair:
    """Forward/reverse resource-passing orders controlled by one group bit."""

    pair_id: int
    fwd: Edge
    rev: Edge
    group_id: int


@dataclass(frozen=True, slots=True)
class SwitchableActionDependencyGraph:
    """Immutable-topology SADG; switch vectors select its active SE-ADG."""

    vertices: Mapping[VertexId, SadgVertex]
    agent_vertices: Mapping[int, tuple[VertexId, ...]]
    intra_edges: tuple[Edge, ...]
    fixed_inter_edges: tuple[Edge, ...]
    switchable_pairs: tuple[SwitchablePair, ...]
    dependency_groups: Mapping[int, tuple[int, ...]]

    @property
    def pair_by_id(self) -> Mapping[int, SwitchablePair]:
        return MappingProxyType({pair.pair_id: pair for pair in self.switchable_pairs})

    @property
    def initial_switch_values(self) -> dict[int, int]:
        return {group_id: 0 for group_id in self.dependency_groups}


@dataclass(frozen=True, slots=True)
class FiniteHorizonSubgraph:
    """Algorithm-3 horizon partition and its recursive-feasibility data."""

    vertex_ids: frozenset[VertexId]
    edges: tuple[Edge, ...]
    switchable_group_ids: frozenset[int]
    frozen_switch_values: Mapping[int, int]
    estimated_start_s: Mapping[VertexId, float]
    estimated_completion_s: Mapping[VertexId, float]
    horizon_s: float
    now_s: float = 0.0

    @property
    def vertices(self) -> frozenset[VertexId]:
        return self.vertex_ids

    @property
    def b_rhc(self) -> frozenset[int]:
        return self.switchable_group_ids


@dataclass(frozen=True, slots=True)
class RhcSadgSolution:
    """MILP result, including a feasible incumbent fallback on every failure."""

    switch_values: Mapping[int, int]
    objective_value: float
    fallback_used: bool
    solver_status: str
    backend: str
    solve_ms: float
    estimated_start_s: Mapping[VertexId, float] = field(default_factory=dict)
    estimated_completion_s: Mapping[VertexId, float] = field(default_factory=dict)
    finite_horizon: FiniteHorizonSubgraph | None = None

    @property
    def b_star(self) -> Mapping[int, int]:
        return self.switch_values


@dataclass(frozen=True, slots=True)
class AdgExecutionResult:
    """Paired discrete-event execution metrics for one EXEC-ADG policy."""

    policy: str
    sum_completion_time: float
    makespan: float
    switches_committed: int
    milp_solves: int
    milp_solve_ms_p50: float
    milp_solve_ms_p95: float
    collisions: int
    deadlocks: int
    staged_head_violations: int
    acyclic_every_epoch: bool
    agent_completion_times: Mapping[int, float]
    final_switch_values: Mapping[int, int] = field(default_factory=dict)
    vertex_start_times: Mapping[VertexId, float] = field(default_factory=dict)
    vertex_end_times: Mapping[VertexId, float] = field(default_factory=dict)
    milp_backends: tuple[str, ...] = ()


def _normalise_switches(
    sadg: SwitchableActionDependencyGraph, switch_values: Mapping[int, int] | None
) -> dict[int, int]:
    supplied = switch_values or {}
    unknown = set(supplied).difference(sadg.dependency_groups)
    _require(not unknown, f"Unknown SADG dependency groups: {sorted(unknown)}")
    result = {group_id: int(supplied.get(group_id, 0)) for group_id in sadg.dependency_groups}
    _require(all(value in (0, 1) for value in result.values()), "Switch values must be binary")
    return result


def active_edges(
    sadg: SwitchableActionDependencyGraph, switch_values: Mapping[int, int] | None = None
) -> tuple[Edge, ...]:
    """Return all Type-1, fixed Type-2, and selected switchable edges."""

    values = _normalise_switches(sadg, switch_values)
    edges = list(sadg.intra_edges) + list(sadg.fixed_inter_edges)
    for pair in sadg.switchable_pairs:
        edges.append(pair.rev if values[pair.group_id] else pair.fwd)
    return tuple(edges)


def _topological_order(vertices: IterableVertices, edges: Sequence[Edge]) -> tuple[VertexId, ...]:
    vertex_set = set(vertices)
    successors: dict[VertexId, list[VertexId]] = {vertex: [] for vertex in vertex_set}
    indegree = dict.fromkeys(vertex_set, 0)
    for tail, head in edges:
        if tail not in vertex_set or head not in vertex_set:
            continue
        successors[tail].append(head)
        indegree[head] += 1
    ready = deque(sorted(vertex for vertex, degree in indegree.items() if degree == 0))
    order: list[VertexId] = []
    while ready:
        vertex = ready.popleft()
        order.append(vertex)
        for head in sorted(successors[vertex]):
            indegree[head] -= 1
            if indegree[head] == 0:
                ready.append(head)
    return tuple(order)


# A typing alias kept below the graph classes makes the public data structures
# easy to discover without importing typing-only names at runtime.
IterableVertices = Sequence[VertexId] | frozenset[VertexId] | set[VertexId]


def verify_acyclic(
    sadg: SwitchableActionDependencyGraph, switch_values: Mapping[int, int] | None = None
) -> bool:
    """Kahn topological-sort check on the complete active SE-ADG."""

    return len(_topological_order(tuple(sadg.vertices), active_edges(sadg, switch_values))) == len(
        sadg.vertices
    )


def _dependency_groups(
    pairs: Sequence[SwitchablePair], vertices: Mapping[VertexId, SadgVertex]
) -> dict[int, tuple[int, ...]]:
    """Find maximal Section V-D (+1,+1) and (+1,-1) dependency chains."""

    by_agent_pair: dict[tuple[int, int], list[SwitchablePair]] = {}
    for pair in pairs:
        endpoints = (pair.fwd[0], pair.fwd[1])
        agents = tuple(sorted((endpoints[0][0], endpoints[1][0])))
        by_agent_pair.setdefault(agents, []).append(pair)

    grouped: dict[int, tuple[int, ...]] = {}
    next_group = 0
    for (agent_a, agent_b), agent_pairs in sorted(by_agent_pair.items()):
        # Nominal direction is part of the key: independent crossing patterns
        # must not be merged merely because their sequence indices line up.
        by_orientation: dict[int, list[SwitchablePair]] = {}
        for pair in agent_pairs:
            source_agent = pair.fwd[0][0]
            by_orientation.setdefault(source_agent, []).append(pair)
        for source_agent, oriented in sorted(by_orientation.items()):
            indexed: dict[tuple[int, int], SwitchablePair] = {}
            for pair in oriented:
                vertices_in_pair = {pair.fwd[0], pair.fwd[1]}
                id_a = next(v for v in vertices_in_pair if v[0] == agent_a)
                id_b = next(v for v in vertices_in_pair if v[0] == agent_b)
                indexed[(vertices[id_a].seq_idx, vertices[id_b].seq_idx)] = pair
            consumed: set[int] = set()
            for key in sorted(indexed):
                pair = indexed[key]
                if pair.pair_id in consumed:
                    continue
                best_chain = [pair.pair_id]
                best_direction = 0
                for direction in (1, -1):
                    predecessor = (key[0] - 1, key[1] - direction)
                    if predecessor in indexed:
                        continue
                    chain = [pair.pair_id]
                    cursor = key
                    while True:
                        successor = (cursor[0] + 1, cursor[1] + direction)
                        next_pair = indexed.get(successor)
                        if next_pair is None:
                            break
                        chain.append(next_pair.pair_id)
                        cursor = successor
                    if len(chain) > len(best_chain):
                        best_chain = chain
                        best_direction = direction
                # If both directions are possible (only relevant to unusual
                # repeated-node plans), deterministically prefer same direction.
                if best_direction == 0:
                    best_chain = [pair.pair_id]
                for pair_id in best_chain:
                    consumed.add(pair_id)
                grouped[next_group] = tuple(best_chain)
                next_group += 1
    return grouped


def compile_sadg(
    plans: Mapping[int, Sequence[PlanStep]], *, min_separation_s: float = 0.0
) -> SwitchableActionDependencyGraph:
    """Compile fixed MAPF node occupations into an SADG (Algorithms 1--2).

    A forward edge ``(u, w)`` means that ``u`` releases every shared resource
    before ``w`` acquires it.  Its direct reverse ``(w, u)`` enforces the
    symmetric passing order.  A reverse is exposed only when both vertices are
    non-initial, preventing an agent's occupied start pose from being reordered.
    """

    _require(min_separation_s >= 0.0, "min_separation_s must be non-negative")
    vertices: dict[VertexId, SadgVertex] = {}
    agent_vertices: dict[int, tuple[VertexId, ...]] = {}
    intra_edges: list[Edge] = []
    for agent_id, steps in sorted(plans.items()):
        _require(bool(steps), f"Agent {agent_id} has an empty plan")
        sequence: list[VertexId] = []
        previous: VertexId | None = None
        for default_idx, step in enumerate(steps):
            _require(step.agent_id == agent_id, "PlanStep agent_id disagrees with mapping key")
            idx = step.step_idx if step.step_idx >= 0 else default_idx
            vertex_id = (agent_id, idx)
            _require(vertex_id not in vertices, f"Duplicate vertex id {vertex_id}")
            vertex = SadgVertex(
                vertex_id=vertex_id,
                agent_id=agent_id,
                seq_idx=idx,
                nodes=(step.node,),
                resources=frozenset(step.resource_keys or (step.node,)),
                t_start_est=float(step.t_start),
                t_end_est=float(step.t_end),
                duration_est=max(0.0, float(step.t_end - step.t_start)),
            )
            vertices[vertex_id] = vertex
            sequence.append(vertex_id)
            if previous is not None:
                intra_edges.append((previous, vertex_id))
            previous = vertex_id
        agent_vertices[agent_id] = tuple(sequence)

    # Grouping needs group ids, so first create pairs with a temporary group.
    temporary_pairs: list[SwitchablePair] = []
    fixed: set[Edge] = set()
    pair_id = 0
    for agent_i, agent_j in combinations(sorted(agent_vertices), 2):
        for id_i in agent_vertices[agent_i]:
            for id_j in agent_vertices[agent_j]:
                first = vertices[id_i]
                second = vertices[id_j]
                if not first.resources.intersection(second.resources):
                    continue
                first_before = first.t_end_est <= second.t_start_est + min_separation_s + _EPS
                second_before = second.t_end_est <= first.t_start_est + min_separation_s + _EPS
                _require(first_before or second_before, "Nominal MAPF resource intervals overlap")
                if first_before and second_before:
                    first_key = (first.t_start_est, first.agent_id, first.seq_idx)
                    second_key = (second.t_start_est, second.agent_id, second.seq_idx)
                    fwd = (id_i, id_j) if first_key <= second_key else (id_j, id_i)
                elif first_before:
                    fwd = (id_i, id_j)
                else:
                    fwd = (id_j, id_i)
                tail, head = fwd
                if vertices[tail].seq_idx > 0 and vertices[head].seq_idx > 0:
                    temporary_pairs.append(SwitchablePair(pair_id, fwd, (head, tail), -1))
                    pair_id += 1
                else:
                    fixed.add(fwd)

    raw_groups = _dependency_groups(temporary_pairs, vertices)
    pair_group: dict[int, int] = {}
    for group_id, group_pairs in raw_groups.items():
        for member in group_pairs:
            pair_group[member] = group_id
    pairs = tuple(
        SwitchablePair(pair.pair_id, pair.fwd, pair.rev, pair_group[pair.pair_id])
        for pair in temporary_pairs
    )
    return SwitchableActionDependencyGraph(
        vertices=MappingProxyType(vertices),
        agent_vertices=MappingProxyType(agent_vertices),
        intra_edges=tuple(intra_edges),
        fixed_inter_edges=tuple(sorted(fixed)),
        switchable_pairs=pairs,
        dependency_groups=MappingProxyType(raw_groups),
    )


def _normalise_statuses(
    sadg: SwitchableActionDependencyGraph, statuses: Mapping[VertexId, str]
) -> dict[VertexId, str]:
    valid = {"completed", "in_progress", "staged"}
    unknown = set(statuses).difference(sadg.vertices)
    _require(not unknown, "Statuses reference unknown vertices")
    result = {vertex: statuses.get(vertex, "staged") for vertex in sadg.vertices}
    _require(all(status in valid for status in result.values()), "Invalid SADG vertex status")
    return result


def _durations(
    sadg: SwitchableActionDependencyGraph,
    statuses: Mapping[VertexId, str],
    remaining_durations: Mapping[VertexId, float] | None,
) -> dict[VertexId, float]:
    supplied = remaining_durations or {}
    _require(not set(supplied).difference(sadg.vertices), "Durations reference unknown vertices")
    result: dict[VertexId, float] = {}
    for vertex_id, vertex in sadg.vertices.items():
        if statuses[vertex_id] == "completed":
            result[vertex_id] = 0.0
        else:
            result[vertex_id] = float(supplied.get(vertex_id, vertex.duration_est))
        _require(result[vertex_id] >= 0.0, "Remaining durations must be non-negative")
    return result


def _estimate_schedule(
    sadg: SwitchableActionDependencyGraph,
    switch_values: Mapping[int, int],
    statuses: Mapping[VertexId, str],
    remaining_durations: Mapping[VertexId, float] | None,
    *,
    vertex_ids: frozenset[VertexId] | None = None,
    eps_sep: float = 1e-3,
) -> tuple[dict[VertexId, float], dict[VertexId, float]]:
    """Earliest relative schedule under one active SE-ADG."""

    selected = frozenset(sadg.vertices) if vertex_ids is None else vertex_ids
    edges = active_edges(sadg, switch_values)
    order = _topological_order(tuple(selected), edges)
    if len(order) != len(selected):
        raise ValueError("Cannot schedule a cyclic active SE-ADG")
    durations = _durations(sadg, statuses, remaining_durations)
    intra = set(sadg.intra_edges)
    predecessors: dict[VertexId, list[tuple[VertexId, bool]]] = {v: [] for v in selected}
    for edge in edges:
        tail, head = edge
        if tail in selected and head in selected:
            predecessors[head].append((tail, edge not in intra))
    starts: dict[VertexId, float] = {}
    completions: dict[VertexId, float] = {}
    for vertex_id in order:
        status = statuses[vertex_id]
        if status == "completed":
            starts[vertex_id] = 0.0
            completions[vertex_id] = 0.0
            continue
        if status == "in_progress":
            starts[vertex_id] = 0.0
        else:
            starts[vertex_id] = max(
                (completions[tail] + (eps_sep if inter else 0.0)
                 for tail, inter in predecessors[vertex_id]),
                default=0.0,
            )
        completions[vertex_id] = starts[vertex_id] + durations[vertex_id]
    return starts, completions


def extract_finite_horizon_sadg(
    sadg: SwitchableActionDependencyGraph,
    current_b: Mapping[int, int],
    statuses: Mapping[VertexId, str],
    remaining_durations: Mapping[VertexId, float] | None = None,
    *,
    horizon_s: float,
    now_s: float = 0.0,
) -> FiniteHorizonSubgraph:
    """Extract a Lemma-2-safe finite horizon using Algorithm 3."""

    _require(horizon_s >= 0.0 and now_s >= 0.0, "Horizon and current time must be non-negative")
    values = _normalise_switches(sadg, current_b)
    status = _normalise_statuses(sadg, statuses)
    starts, completions = _estimate_schedule(sadg, values, status, remaining_durations)
    cutoff = now_s + horizon_s + _EPS
    selected = {
        vertex
        for vertex in sadg.vertices
        if status[vertex] != "completed"
        and (now_s + starts[vertex] <= cutoff or now_s + completions[vertex] <= cutoff)
    }
    edges = active_edges(sadg, values)
    # Lemma 2 closure: repeatedly absorb every active outside predecessor.
    changed = True
    while changed:
        changed = False
        for tail, head in edges:
            if head in selected and tail not in selected:
                selected.add(tail)
                changed = True
    touching_edges = tuple(edge for edge in edges if edge[0] in selected or edge[1] in selected)
    selected_frozen = frozenset(selected)
    mutable_groups: set[int] = set()
    for group_id, pair_ids in sadg.dependency_groups.items():
        all_inside = True
        for pair_id in pair_ids:
            pair = sadg.switchable_pairs[pair_id]
            if any(v not in selected_frozen for edge in (pair.fwd, pair.rev) for v in edge):
                all_inside = False
                break
        if all_inside:
            mutable_groups.add(group_id)
    frozen_values = {
        group_id: values[group_id]
        for group_id in sadg.dependency_groups
        if group_id not in mutable_groups
    }
    return FiniteHorizonSubgraph(
        vertex_ids=selected_frozen,
        edges=touching_edges,
        switchable_group_ids=frozenset(mutable_groups),
        frozen_switch_values=MappingProxyType(frozen_values),
        estimated_start_s=MappingProxyType(starts),
        estimated_completion_s=MappingProxyType(completions),
        horizon_s=float(horizon_s),
        now_s=float(now_s),
    )


def _new_solver() -> tuple[pywraplp.Solver, str] | tuple[None, str]:
    for name in ("HIGHS", "CBC", "SCIP"):
        solver = pywraplp.Solver.CreateSolver(name)
        if solver is not None:
            return solver, name
    return None, "UNAVAILABLE"


def _sum_objective(
    sadg: SwitchableActionDependencyGraph,
    completions: Mapping[VertexId, float],
    selected: frozenset[VertexId],
) -> float:
    total = 0.0
    for agent_id in sadg.agent_vertices:
        agent_selected = [v for v in sadg.agent_vertices[agent_id] if v in selected]
        if agent_selected:
            total += completions[max(agent_selected, key=lambda v: sadg.vertices[v].seq_idx)]
    return float(total)


def solve_rhc_sadg_milp(
    sadg: SwitchableActionDependencyGraph,
    current_b: Mapping[int, int],
    statuses: Mapping[VertexId, str],
    remaining_durations: Mapping[VertexId, float] | None = None,
    *,
    horizon_s: float | None = None,
    finite_horizon: FiniteHorizonSubgraph | None = None,
    now_s: float = 0.0,
    time_limit_s: float = 1.0,
    eps_sep: float = 1e-3,
) -> RhcSadgSolution:
    """Solve SHC equation (4), or RHC equation (5) when a horizon is given."""

    started_clock = perf_counter()
    _require(time_limit_s > 0.0, "time_limit_s must be positive")
    _require(eps_sep > 0.0, "eps_sep must be strictly positive")
    incumbent = _normalise_switches(sadg, current_b)
    status = _normalise_statuses(sadg, statuses)
    durations = _durations(sadg, status, remaining_durations)
    if finite_horizon is None and horizon_s is not None:
        finite_horizon = extract_finite_horizon_sadg(
            sadg,
            incumbent,
            status,
            durations,
            horizon_s=horizon_s,
            now_s=now_s,
        )
    selected = (
        frozenset(sadg.vertices) if finite_horizon is None else finite_horizon.vertex_ids
    )
    mutable = (
        frozenset(sadg.dependency_groups)
        if finite_horizon is None
        else finite_horizon.switchable_group_ids
    )
    incumbent_starts, incumbent_ends = _estimate_schedule(
        sadg, incumbent, status, durations, vertex_ids=selected, eps_sep=eps_sep
    )
    incumbent_objective = _sum_objective(sadg, incumbent_ends, selected)
    full_incumbent_ends = _estimate_schedule(sadg, incumbent, status, durations)[1]
    full_incumbent_objective = _sum_objective(
        sadg, full_incumbent_ends, frozenset(sadg.vertices)
    )

    def fallback(reason: str, backend: str) -> RhcSadgSolution:
        return RhcSadgSolution(
            switch_values=MappingProxyType(dict(incumbent)),
            objective_value=incumbent_objective,
            fallback_used=True,
            solver_status=reason,
            backend=backend,
            solve_ms=(perf_counter() - started_clock) * 1000.0,
            estimated_start_s=MappingProxyType(incumbent_starts),
            estimated_completion_s=MappingProxyType(incumbent_ends),
            finite_horizon=finite_horizon,
        )

    if not selected:
        return fallback("EMPTY_HORIZON", "NONE")
    solver, backend = _new_solver()
    if solver is None:
        return fallback("SOLVER_UNAVAILABLE", backend)
    solver.SetTimeLimit(max(1, int(round(time_limit_s * 1000.0))))
    solver.SuppressOutput()
    infinity = solver.infinity()
    ts = {v: solver.NumVar(0.0, infinity, f"ts_{v[0]}_{v[1]}") for v in sorted(selected)}
    tg = {v: solver.NumVar(0.0, infinity, f"tg_{v[0]}_{v[1]}") for v in sorted(selected)}
    for vertex in sorted(selected):
        if status[vertex] == "completed":
            ts[vertex].SetLb(0.0)
            ts[vertex].SetUb(0.0)
            tg[vertex].SetLb(0.0)
            tg[vertex].SetUb(0.0)
        else:
            solver.Add(tg[vertex] >= ts[vertex] + durations[vertex])
            if status[vertex] == "in_progress":
                ts[vertex].SetLb(0.0)
                ts[vertex].SetUb(0.0)
    for tail, head in sadg.intra_edges:
        if tail in selected and head in selected and status[head] == "staged":
            solver.Add(ts[head] >= tg[tail])
    for tail, head in sadg.fixed_inter_edges:
        if tail in selected and head in selected:
            solver.Add(ts[head] >= tg[tail] + eps_sep)

    big_m = sum(durations.values()) + len(selected) * (eps_sep + 1.0) + 100.0
    binaries: dict[int, pywraplp.Variable] = {}
    for group_id, pair_ids in sorted(sadg.dependency_groups.items()):
        variable = solver.BoolVar(f"b_{group_id}") if group_id in mutable else None
        if variable is not None:
            binaries[group_id] = variable
        # Corollary 3: every edge introduced by changing this bit must have a
        # staged head.  One non-staged head fixes the entire dependency group.
        flipped_value = 1 - incumbent[group_id]
        for pair_id in pair_ids:
            pair = sadg.switchable_pairs[pair_id]
            introduced = pair.rev if flipped_value else pair.fwd
            if status[introduced[1]] != "staged" and variable is not None:
                solver.Add(variable == incumbent[group_id])
        for pair_id in pair_ids:
            pair = sadg.switchable_pairs[pair_id]
            for edge_value, edge in ((0, pair.fwd), (1, pair.rev)):
                tail, head = edge
                if tail not in selected or head not in selected:
                    continue
                if variable is None:
                    if incumbent[group_id] == edge_value:
                        solver.Add(ts[head] >= tg[tail] + eps_sep)
                elif edge_value == 0:
                    solver.Add(ts[head] >= tg[tail] + eps_sep - big_m * variable)
                else:
                    solver.Add(ts[head] >= tg[tail] + eps_sep - big_m * (1 - variable))

    objective = solver.Objective()
    for agent_id, sequence in sadg.agent_vertices.items():
        present = [v for v in sequence if v in selected]
        if present:
            objective.SetCoefficient(tg[max(present, key=lambda v: sadg.vertices[v].seq_idx)], 1.0)
    objective.SetMinimization()
    raw_status = solver.Solve()
    solve_ms = (perf_counter() - started_clock) * 1000.0
    status_names = {
        pywraplp.Solver.OPTIMAL: "OPTIMAL",
        pywraplp.Solver.FEASIBLE: "FEASIBLE",
        pywraplp.Solver.INFEASIBLE: "INFEASIBLE",
        pywraplp.Solver.UNBOUNDED: "UNBOUNDED",
        pywraplp.Solver.ABNORMAL: "ABNORMAL",
        pywraplp.Solver.NOT_SOLVED: "NOT_SOLVED",
    }
    solver_status = status_names.get(raw_status, str(raw_status))
    if raw_status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return fallback(solver_status, backend)
    candidate = dict(incumbent)
    for group_id, variable in binaries.items():
        candidate[group_id] = int(variable.solution_value() >= 0.5)
    # Reject numerical or time-limited solutions that violate either safety
    # invariant.  This also makes incumbent fallback recursively feasible.
    for pair in sadg.switchable_pairs:
        if candidate[pair.group_id] == incumbent[pair.group_id]:
            continue
        introduced = pair.rev if candidate[pair.group_id] else pair.fwd
        if status[introduced[1]] != "staged":
            return fallback("STAGED_HEAD_REJECTED", backend)
    if not verify_acyclic(sadg, candidate):
        return fallback("CYCLIC_SOLUTION", backend)
    candidate_starts, candidate_ends = _estimate_schedule(
        sadg, candidate, status, durations, vertex_ids=selected, eps_sep=eps_sep
    )
    full_candidate_ends = _estimate_schedule(sadg, candidate, status, durations)[1]
    full_candidate_objective = _sum_objective(
        sadg, full_candidate_ends, frozenset(sadg.vertices)
    )
    if full_candidate_objective > full_incumbent_objective + 1e-7:
        return fallback("NON_IMPROVING_SOLUTION", backend)
    changed = any(candidate[group] != incumbent[group] for group in candidate)
    if changed and full_candidate_objective >= full_incumbent_objective - 1e-7:
        return fallback("NO_FULL_HORIZON_IMPROVEMENT", backend)
    if raw_status == pywraplp.Solver.FEASIBLE and full_candidate_objective >= (
        full_incumbent_objective - 1e-7
    ):
        return fallback("TIME_LIMIT_NO_IMPROVEMENT", backend)
    return RhcSadgSolution(
        switch_values=MappingProxyType(candidate),
        objective_value=float(objective.Value()),
        fallback_used=False,
        solver_status=solver_status,
        backend=backend,
        solve_ms=solve_ms,
        estimated_start_s=MappingProxyType(candidate_starts),
        estimated_completion_s=MappingProxyType(candidate_ends),
        finite_horizon=finite_horizon,
    )


def _new_edge_heads_are_staged(
    sadg: SwitchableActionDependencyGraph,
    old_b: Mapping[int, int],
    new_b: Mapping[int, int],
    statuses: Mapping[VertexId, str],
) -> tuple[bool, int]:
    violations = 0
    for pair in sadg.switchable_pairs:
        group = pair.group_id
        if old_b[group] == new_b[group]:
            continue
        introduced = pair.rev if new_b[group] else pair.fwd
        if statuses[introduced[1]] != "staged":
            violations += 1
    return violations == 0, violations


def _greedy_switch(
    sadg: SwitchableActionDependencyGraph,
    current_b: Mapping[int, int],
    statuses: Mapping[VertexId, str],
    remaining_durations: Mapping[VertexId, float],
) -> dict[int, int]:
    """Best safe single-group critical-path improvement for this epoch."""

    _, ends = _estimate_schedule(sadg, current_b, statuses, remaining_durations)
    best_objective = _sum_objective(sadg, ends, frozenset(sadg.vertices))
    best = dict(current_b)
    for group_id in sorted(sadg.dependency_groups):
        candidate = dict(current_b)
        candidate[group_id] = 1 - candidate[group_id]
        safe, _ = _new_edge_heads_are_staged(sadg, current_b, candidate, statuses)
        if not safe or not verify_acyclic(sadg, candidate):
            continue
        _, candidate_ends = _estimate_schedule(sadg, candidate, statuses, remaining_durations)
        objective = _sum_objective(sadg, candidate_ends, frozenset(sadg.vertices))
        if objective < best_objective - 1e-8:
            best_objective = objective
            best = candidate
    return best


def _percentile(values: Sequence[float], quantile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def simulate_adg_execution(
    sadg: SwitchableActionDependencyGraph,
    *,
    policy: str,
    delay_multipliers: Mapping[VertexId, float] | None = None,
    extra_delays_s: Mapping[VertexId, float] | None = None,
    initial_b: Mapping[int, int] | None = None,
    replan_period_s: float = 5.0,
    horizon_s: float = 30.0,
    time_limit_s: float = 0.1,
    max_time_s: float = 1e9,
) -> AdgExecutionResult:
    """Execute Definition 3 with fixed, greedy, SHC, or RHC reordering."""

    _require(policy in {"fixed_adg", "greedy_switch", "shc_sadg", "rhc_sadg"}, "Unknown policy")
    _require(replan_period_s > 0.0 and horizon_s > 0.0, "Period/horizon must be positive")
    _require(bool(sadg.vertices), "Cannot execute an empty SADG")
    multipliers = delay_multipliers or {}
    additives = extra_delays_s or {}
    _require(not set(multipliers).difference(sadg.vertices), "Unknown delay-multiplier vertex")
    _require(not set(additives).difference(sadg.vertices), "Unknown additive-delay vertex")
    _require(all(float(v) >= 0.0 for v in multipliers.values()), "Negative delay multiplier")
    _require(all(float(v) >= 0.0 for v in additives.values()), "Negative additive delay")
    current_b = _normalise_switches(sadg, initial_b)
    statuses = {vertex: "staged" for vertex in sadg.vertices}
    starts: dict[VertexId, float] = {}
    ends: dict[VertexId, float] = {}
    actual_durations: dict[VertexId, float] = {}
    now = 0.0
    next_period = replan_period_s
    replan_due = True
    switches = 0
    staged_violations = 0
    acyclic_every_epoch = True
    cycle_seen = False
    deadlocks = 0
    collision_pairs: set[tuple[VertexId, VertexId, str]] = set()
    solve_times: list[float] = []
    backends: list[str] = []
    iterations = 0

    def audit_collisions() -> None:
        started_vertices = sorted(starts)
        for index, first_id in enumerate(started_vertices):
            first = sadg.vertices[first_id]
            first_end = ends.get(first_id, now) if statuses[first_id] == "completed" else now
            for second_id in started_vertices[index + 1 :]:
                second = sadg.vertices[second_id]
                if first.agent_id == second.agent_id:
                    continue
                shared = first.resources.intersection(second.resources)
                if not shared:
                    continue
                second_end = (
                    ends.get(second_id, now) if statuses[second_id] == "completed" else now
                )
                if max(starts[first_id], starts[second_id]) < min(first_end, second_end) - _EPS:
                    ordered = tuple(sorted((first_id, second_id)))
                    for resource in shared:
                        collision_pairs.add((ordered[0], ordered[1], resource))

    while iterations <= max(1000, len(sadg.vertices) * 100):
        iterations += 1
        # Complete all vertices whose realized duration has elapsed.  Zero-time
        # vertices are handled on successive same-time iterations.
        completed_now = False
        for vertex in sorted(sadg.vertices):
            if statuses[vertex] == "in_progress" and ends[vertex] <= now + _EPS:
                statuses[vertex] = "completed"
                ends[vertex] = max(now, starts[vertex])
                completed_now = True
        if completed_now:
            audit_collisions()

        if replan_due or now + _EPS >= next_period:
            if not verify_acyclic(sadg, current_b):
                acyclic_every_epoch = False
                cycle_seen = True
            remaining = {
                vertex: (
                    max(0.0, ends[vertex] - now)
                    if statuses[vertex] == "in_progress"
                    else 0.0
                    if statuses[vertex] == "completed"
                    else sadg.vertices[vertex].duration_est
                )
                for vertex in sadg.vertices
            }
            candidate = dict(current_b)
            solution: RhcSadgSolution | None = None
            if policy == "greedy_switch":
                candidate = _greedy_switch(sadg, current_b, statuses, remaining)
            elif policy in {"shc_sadg", "rhc_sadg"}:
                solution = solve_rhc_sadg_milp(
                    sadg,
                    current_b,
                    statuses,
                    remaining,
                    horizon_s=horizon_s if policy == "rhc_sadg" else None,
                    now_s=now,
                    time_limit_s=time_limit_s,
                )
                candidate = dict(solution.switch_values)
                solve_times.append(solution.solve_ms)
                backends.append(solution.backend)
            safe, violations = _new_edge_heads_are_staged(
                sadg, current_b, candidate, statuses
            )
            staged_violations += violations
            if not safe or not verify_acyclic(sadg, candidate):
                candidate = dict(current_b)
                acyclic_every_epoch = acyclic_every_epoch and verify_acyclic(sadg, candidate)
            switches += sum(candidate[g] != current_b[g] for g in current_b)
            current_b = candidate
            replan_due = False
            while next_period <= now + _EPS:
                next_period += replan_period_s
            audit_collisions()

        # Definition 3: one active vertex per agent, and every incoming active
        # predecessor must be complete before a staged vertex can start.
        edges = active_edges(sadg, current_b)
        incoming: dict[VertexId, list[VertexId]] = {vertex: [] for vertex in sadg.vertices}
        for tail, head in edges:
            incoming[head].append(tail)
        started_delayed_vertex = False
        for agent_id, sequence in sorted(sadg.agent_vertices.items()):
            next_vertex = next((v for v in sequence if statuses[v] != "completed"), None)
            if next_vertex is None or statuses[next_vertex] != "staged":
                continue
            if any(statuses[pred] != "completed" for pred in incoming[next_vertex]):
                continue
            vertex = sadg.vertices[next_vertex]
            duration = (
                vertex.duration_est * float(multipliers.get(next_vertex, 1.0))
                + float(additives.get(next_vertex, 0.0))
            )
            statuses[next_vertex] = "in_progress"
            starts[next_vertex] = now
            ends[next_vertex] = now + duration
            actual_durations[next_vertex] = duration
            if abs(duration - vertex.duration_est) > _EPS:
                started_delayed_vertex = True
        audit_collisions()
        if started_delayed_vertex:
            replan_due = True

        if all(status == "completed" for status in statuses.values()):
            break
        if replan_due:
            continue
        future_completions = [
            end for vertex, end in ends.items() if statuses[vertex] == "in_progress"
        ]
        future_events = [time for time in future_completions + [next_period] if time >= now - _EPS]
        if not future_events:
            deadlocks += 1
            break
        next_time = min(future_events)
        if next_time > max_time_s + _EPS:
            deadlocks += 1
            break
        now = max(now, next_time)
    else:
        deadlocks += 1

    if not all(status == "completed" for status in statuses.values()):
        deadlocks = max(1, deadlocks)
    if cycle_seen:
        deadlocks = max(1, deadlocks)
    audit_collisions()
    agent_completion: dict[int, float] = {}
    for agent_id, sequence in sadg.agent_vertices.items():
        agent_completion[agent_id] = max((ends.get(v, now) for v in sequence), default=now)
    return AdgExecutionResult(
        policy=policy,
        sum_completion_time=float(sum(agent_completion.values())),
        makespan=float(max(agent_completion.values(), default=now)),
        switches_committed=switches,
        milp_solves=len(solve_times),
        milp_solve_ms_p50=_percentile(solve_times, 0.50),
        milp_solve_ms_p95=_percentile(solve_times, 0.95),
        collisions=len(collision_pairs),
        deadlocks=deadlocks,
        staged_head_violations=staged_violations,
        acyclic_every_epoch=acyclic_every_epoch,
        agent_completion_times=MappingProxyType(agent_completion),
        final_switch_values=MappingProxyType(dict(current_b)),
        vertex_start_times=MappingProxyType(dict(starts)),
        vertex_end_times=MappingProxyType(dict(ends)),
        milp_backends=tuple(backends),
    )


def build_corridor_intersection_mapf_scenario(
    n_agents: int, seed: int
) -> Mapping[int, tuple[PlanStep, ...]]:
    """Build deterministic nominally collision-free corridor/intersection plans.

    Each disjoint pair exercises one rotating pattern: a crossing, a
    same-direction three-node corridor, or an opposite-direction single-lane
    three-node corridor.  Resource names are pair-local, keeping paired EXEC-ADG
    benchmarks small enough for repeated online MILP solves.
    """

    _require(n_agents >= 0, "n_agents must be non-negative")
    # A local LCG avoids depending on global random state or Python hash seeds.
    state = (int(seed) ^ 0x9E3779B9) & 0xFFFFFFFF

    def duration() -> float:
        nonlocal state
        state = (1664525 * state + 1013904223) & 0xFFFFFFFF
        return 0.8 + 0.4 * (state / 0x100000000)

    def make_plan(agent: int, nodes: Sequence[str], offset: float) -> tuple[PlanStep, ...]:
        steps: list[PlanStep] = []
        clock = float(offset)
        for idx, node in enumerate(nodes):
            step_duration = duration()
            steps.append(PlanStep(agent, idx, node, clock, clock + step_duration))
            clock += step_duration
        return tuple(steps)

    plans: dict[int, tuple[PlanStep, ...]] = {}
    for pair_index in range(n_agents // 2):
        agent_a = 2 * pair_index
        agent_b = agent_a + 1
        prefix = f"p{pair_index}"
        pattern = pair_index % 3
        if pattern == 0:
            nodes_a = [f"{prefix}_a_start", f"{prefix}_a_pre", f"{prefix}_cross", f"{prefix}_a_goal"]
            nodes_b = [f"{prefix}_b_start", f"{prefix}_b_pre", f"{prefix}_cross", f"{prefix}_b_goal"]
        elif pattern == 1:
            corridor = [f"{prefix}_same_{idx}" for idx in range(3)]
            nodes_a = [f"{prefix}_a_start", f"{prefix}_a_pre", *corridor, f"{prefix}_a_goal"]
            nodes_b = [f"{prefix}_b_start", f"{prefix}_b_pre", *corridor, f"{prefix}_b_goal"]
        else:
            corridor = [f"{prefix}_opposite_{idx}" for idx in range(3)]
            nodes_a = [f"{prefix}_a_start", f"{prefix}_a_pre", *corridor, f"{prefix}_a_goal"]
            nodes_b = [
                f"{prefix}_b_start",
                f"{prefix}_b_pre",
                *reversed(corridor),
                f"{prefix}_b_goal",
            ]
        plan_a = make_plan(agent_a, nodes_a, 0.0)
        nominal_a_finish = plan_a[-1].t_end
        plan_b = make_plan(agent_b, nodes_b, nominal_a_finish + 2.0)
        plans[agent_a] = plan_a
        plans[agent_b] = plan_b
    if n_agents % 2:
        agent = n_agents - 1
        plans[agent] = make_plan(agent, [f"single_{agent}_{idx}" for idx in range(4)], 0.0)
    return MappingProxyType(plans)


__all__ = [
    "BERNDT2024_PROVENANCE",
    "AdgExecutionResult",
    "FiniteHorizonSubgraph",
    "PlanStep",
    "RhcSadgSolution",
    "SadgVertex",
    "SwitchableActionDependencyGraph",
    "SwitchablePair",
    "active_edges",
    "build_corridor_intersection_mapf_scenario",
    "compile_sadg",
    "extract_finite_horizon_sadg",
    "simulate_adg_execution",
    "solve_rhc_sadg_milp",
    "verify_acyclic",
]
