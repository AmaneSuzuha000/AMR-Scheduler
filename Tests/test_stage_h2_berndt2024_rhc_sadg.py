"""Verification for the clean-room Berndt et al. EXEC-ADG baseline."""
from __future__ import annotations

import random

from amr_sched.algorithms.berndt2024_rhc_sadg import (
    PlanStep,
    active_edges,
    build_corridor_intersection_mapf_scenario,
    compile_sadg,
    extract_finite_horizon_sadg,
    simulate_adg_execution,
    solve_rhc_sadg_milp,
    verify_acyclic,
)


def require(condition: bool, message: str) -> None:
    """An assertion that remains active under ``python -O``."""

    if not condition:
        raise AssertionError(message)


def _delayed_leader_witness():
    plans = {
        1: (
            PlanStep(1, 0, "a_start", 0.0, 1.0),
            PlanStep(1, 1, "a_upstream", 1.0, 2.0),
            PlanStep(1, 2, "shared", 2.0, 3.0),
            PlanStep(1, 3, "a_goal", 3.0, 4.0),
        ),
        2: (
            PlanStep(2, 0, "b_start", 0.0, 1.0),
            PlanStep(2, 1, "b_upstream", 1.0, 2.0),
            PlanStep(2, 2, "shared", 4.0, 5.0),
            PlanStep(2, 3, "b_goal", 5.0, 6.0),
        ),
    }
    return compile_sadg(plans)


def _require_clean_execution(result) -> None:
    require(result.collisions == 0, f"{result.policy}: spatial collisions")
    require(result.deadlocks == 0, f"{result.policy}: deadlock/incompletion")
    require(result.staged_head_violations == 0, f"{result.policy}: staged-head violation")
    require(result.acyclic_every_epoch, f"{result.policy}: cyclic execution epoch")


def test_compile_sadg_and_corridor_dependency_grouping() -> None:
    plans = build_corridor_intersection_mapf_scenario(6, seed=17)
    sadg = compile_sadg(plans)
    expected_intra = sum(len(sequence) - 1 for sequence in sadg.agent_vertices.values())
    require(len(sadg.intra_edges) == expected_intra, "Type-1 edge count mismatch")
    for agent_id, sequence in sadg.agent_vertices.items():
        for tail, head in zip(sequence, sequence[1:]):
            require((tail, head) in sadg.intra_edges, f"Missing Type-1 edge for agent {agent_id}")
    group_sizes = sorted(len(pair_ids) for pair_ids in sadg.dependency_groups.values())
    require(group_sizes == [1, 3, 3], f"Section V-D grouping mismatch: {group_sizes}")
    directions: set[int] = set()
    for pair_ids in sadg.dependency_groups.values():
        if len(pair_ids) != 3:
            continue
        pairs = [sadg.switchable_pairs[pair_id] for pair_id in pair_ids]
        first_agent = pairs[0].fwd[0][0]
        indexed = sorted(
            (
                next(endpoint for endpoint in pair.fwd if endpoint[0] == first_agent)[1],
                next(endpoint for endpoint in pair.fwd if endpoint[0] != first_agent)[1],
            )
            for pair in pairs
        )
        directions.add(indexed[1][1] - indexed[0][1])
    require(directions == {1, -1}, f"Missing same/opposite corridor group: {directions}")
    for pair in sadg.switchable_pairs:
        require(pair.rev == (pair.fwd[1], pair.fwd[0]), "Reverse is not symmetric release order")
        tail, head = pair.fwd
        require(tail[0] != head[0], "Type-2 edge connects one agent to itself")
        require(
            sadg.vertices[tail].resources.intersection(sadg.vertices[head].resources),
            "Type-2 edge has no exclusive resource",
        )
        require(sadg.vertices[tail].seq_idx > 0, "Initial tail was made switchable")
        require(sadg.vertices[head].seq_idx > 0, "Initial head was made switchable")

    initial_conflict = compile_sadg(
        {
            0: (
                PlanStep(0, 0, "occupied_start", 0.0, 1.0),
                PlanStep(0, 1, "a_goal", 1.0, 2.0),
            ),
            1: (
                PlanStep(1, 0, "b_start", 0.0, 1.0),
                PlanStep(1, 1, "occupied_start", 2.0, 3.0),
                PlanStep(1, 2, "b_goal", 3.0, 4.0),
            ),
        }
    )
    require(not initial_conflict.switchable_pairs, "Occupied initial vertex became switchable")
    require(
        initial_conflict.fixed_inter_edges == (((0, 0), (1, 1)),),
        "Initial-vertex conflict was not retained as fixed Type-2 edge",
    )


def test_algorithm3_finite_horizon_lemma2_acyclicity() -> None:
    sadg = compile_sadg(build_corridor_intersection_mapf_scenario(6, seed=23))
    all_staged = {vertex: "staged" for vertex in sadg.vertices}
    mid_execution = dict(all_staged)
    for agent_id, sequence in sadg.agent_vertices.items():
        mid_execution[sequence[0]] = "completed"
        if agent_id in (0, 3, 4):
            mid_execution[sequence[1]] = "in_progress"
    remaining = {
        vertex: 0.45 if status == "in_progress" else sadg.vertices[vertex].duration_est
        for vertex, status in mid_execution.items()
    }
    for statuses, durations in ((all_staged, None), (mid_execution, remaining)):
        for horizon in (0.25, 2.0, 6.0, 100.0):
            current = sadg.initial_switch_values
            subgraph = extract_finite_horizon_sadg(
                sadg,
                current,
                statuses,
                durations,
                horizon_s=horizon,
                now_s=1.0,
            )
            outside = set(sadg.vertices).difference(subgraph.vertex_ids)
            entering = [
                edge
                for edge in active_edges(sadg, current)
                if edge[0] in outside and edge[1] in subgraph.vertex_ids
            ]
            require(not entering, f"Lemma 2 incoming edge at horizon {horizon}: {entering}")
            for group_id in sadg.dependency_groups:
                expected_mutable = all(
                    endpoint in subgraph.vertex_ids
                    for pair_id in sadg.dependency_groups[group_id]
                    for edge in (
                        sadg.switchable_pairs[pair_id].fwd,
                        sadg.switchable_pairs[pair_id].rev,
                    )
                    for endpoint in edge
                )
                require(
                    (group_id in subgraph.b_rhc) == expected_mutable,
                    f"Incorrect b_rhc membership for group {group_id}",
                )
            flipped = dict(current)
            for group_id in subgraph.b_rhc:
                flipped[group_id] = 1 - flipped[group_id]
            require(verify_acyclic(sadg, flipped), "Valid horizon flips caused global cycle")
            entering_after_flip = [
                edge
                for edge in active_edges(sadg, flipped)
                if edge[0] in outside and edge[1] in subgraph.vertex_ids
            ]
            require(not entering_after_flip, "A switch introduced an outside incoming edge")


def test_corollary3_staged_head_safety_prevents_illegal_switch() -> None:
    sadg = _delayed_leader_witness()
    require(len(sadg.dependency_groups) == 1, "Witness should have one switch group")
    statuses = {vertex: "staged" for vertex in sadg.vertices}
    for vertex in ((1, 0), (1, 1), (2, 0), (2, 1)):
        statuses[vertex] = "completed"
    statuses[(1, 2)] = "in_progress"
    remaining = {vertex: sadg.vertices[vertex].duration_est for vertex in sadg.vertices}
    remaining[(1, 2)] = 12.0
    solution = solve_rhc_sadg_milp(
        sadg,
        {0: 0},
        statuses,
        remaining,
        time_limit_s=0.25,
    )
    require(solution.switch_values[0] == 0, "MILP switched into an in-progress head")
    require(verify_acyclic(sadg, solution.switch_values), "Fallback lost acyclicity")

    # The symmetric case: returning to forward order would target a completed
    # vertex and must likewise be forbidden, independent of objective appeal.
    statuses[(1, 2)] = "staged"
    statuses[(2, 2)] = "completed"
    remaining[(1, 2)] = 12.0
    solution_completed = solve_rhc_sadg_milp(
        sadg,
        {0: 1},
        statuses,
        remaining,
        time_limit_s=0.25,
    )
    require(solution_completed.switch_values[0] == 1, "MILP switched into a completed head")


def test_fig7_delay_reordering_witness_beats_fixed_adg() -> None:
    sadg = _delayed_leader_witness()
    delays = {(1, 1): 12.0}
    common = {
        "extra_delays_s": delays,
        "replan_period_s": 2.0,
        "horizon_s": 20.0,
        "time_limit_s": 0.1,
    }
    fixed = simulate_adg_execution(sadg, policy="fixed_adg", **common)
    shc = simulate_adg_execution(sadg, policy="shc_sadg", **common)
    rhc = simulate_adg_execution(sadg, policy="rhc_sadg", **common)
    for result in (fixed, shc, rhc):
        _require_clean_execution(result)
    for result in (shc, rhc):
        require(result.switches_committed >= 1, f"{result.policy}: failed to reorder leader")
        require(
            result.sum_completion_time < fixed.sum_completion_time - 1e-7,
            f"{result.policy}: sum completion did not improve",
        )
        require(result.makespan < fixed.makespan - 1e-7, f"{result.policy}: makespan did not improve")
    print(
        "FIG7 paired metrics:",
        {
            result.policy: (
                round(result.sum_completion_time, 6),
                round(result.makespan, 6),
                round(result.milp_solve_ms_p95, 3),
                result.switches_committed,
            )
            for result in (fixed, shc, rhc)
        },
    )


def test_12_agent_stochastic_delay_paired_comparison() -> None:
    sadg = compile_sadg(build_corridor_intersection_mapf_scenario(12, seed=41))
    rng = random.Random(3)
    delays = {
        sequence[1]: 1.25 + 2.75 * rng.random()
        for _, sequence in sorted(sadg.agent_vertices.items())
    }
    common = {
        "delay_multipliers": delays,
        "replan_period_s": 2.0,
        "horizon_s": 8.0,
        "time_limit_s": 0.05,
    }
    results = {
        policy: simulate_adg_execution(sadg, policy=policy, **common)
        for policy in ("fixed_adg", "greedy_switch", "rhc_sadg", "shc_sadg")
    }
    for result in results.values():
        _require_clean_execution(result)
    fixed_sum = results["fixed_adg"].sum_completion_time
    for policy in ("rhc_sadg", "shc_sadg"):
        require(
            results[policy].sum_completion_time <= fixed_sum + 1e-7,
            f"{policy}: paired sum completion regressed against fixed_adg",
        )
        require(
            results[policy].milp_solve_ms_p95 < 200.0,
            f"{policy}: p95 MILP latency {results[policy].milp_solve_ms_p95:.3f} ms",
        )
    print(
        "12-agent paired metrics:",
        {
            policy: (
                round(result.sum_completion_time, 6),
                round(result.makespan, 6),
                result.switches_committed,
                result.milp_solves,
                round(result.milp_solve_ms_p50, 3),
                round(result.milp_solve_ms_p95, 3),
            )
            for policy, result in results.items()
        },
    )
