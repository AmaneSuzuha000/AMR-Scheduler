"""C1 opt-in physical solver ingress on the real serialized nine-part runtime."""
from __future__ import annotations

import json
from math import inf

import pytest

from amr_sched.algorithms.uok_rh import PrefixValidation, validate_prefix
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def workload() -> Workload:
    return Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))


def config(policy: str = "strong_decoupled") -> Physical9PartConfig:
    return Physical9PartConfig(
        timing_profile="F1_default", fleet_size=4, horizon_s=15000,
        physical_policy=policy,
    )


def driver(policy: str = "strong_decoupled") -> _Physical9PartDriver:
    return _Physical9PartDriver(load_scenario("Workshop-F-100v2"), workload(), config(policy))


def test_policy_contract_defaults_and_unsupported_modes() -> None:
    require(Physical9PartConfig().physical_policy == "off", "C1 must default off")
    native = driver("off")
    require(native.engine._physical_policy is None, "Default run attached a physical policy")
    require(native.engine.unified_coord_mode == "off", "Default coordination mode changed")
    with pytest.raises(ValueError, match="Unsupported physical_policy"):
        Physical9PartConfig(physical_policy="unknown")
    with pytest.raises(ValueError, match="single_part nested_blocks"):
        Physical9PartConfig(physical_policy="uok_rh", process_topology_mode="flat_4branch")
    with pytest.raises(ValueError, match="single_part nested_blocks"):
        Physical9PartConfig(physical_policy="h7_m0_bnb", batching_contract="legal_carrier_batched")


def test_frontier_intersection_and_adversarial_costs() -> None:
    # Freeze the actual five-job preselection tick without consuming its decisions.
    fresh = driver("h7_m0_bnb")
    captured: dict[str, object] = {}

    def no_dispatch(joint: bool) -> None:
        captured["joint"] = joint

    fresh.engine._dispatch_body = no_dispatch
    fresh.engine._advance_to(20)
    engine = fresh.engine
    jobs = sorted(engine.pending.values(), key=lambda job: job.id)
    agents = sorted((engine.agents[aid] for aid in engine.idle), key=lambda agent: agent.id)
    require(len(jobs) == 5 and len(agents) == 4, "Unexpected development frontier")
    bridge = fresh._physical_policy_bridge
    require(bridge is not None, "Opt-in bridge is absent")
    bridge.begin(engine, jobs)
    costs = {
        (agent.id, job.id): cost
        for agent in agents for job in jobs
        if (cost := engine._cost(agent, job, {})) is not None
    }
    require(len(costs) == 12, "Actual costs do not constrain the static candidate class")
    costs.pop((2, 4))
    routes = {(1, 2): ()}
    filtered = bridge.intersect(engine, jobs, agents, costs, {3}, routes)
    require((2, 4) not in filtered, "Missing actual cost edge survived")
    require(all(jid != 3 for _, jid in filtered), "Blocked job survived intersection")
    require((1, 2) not in filtered, "Unroutable edge survived intersection")
    require(all(aid in {0, 1, 2, 3} for aid, _ in filtered), "Non-frontier agent survived")
    snap = bridge.snapshot(engine)
    require(snap.dispatchable_agents == (0, 1, 2, 3), "Dispatchable frontier was not explicit")
    require(all(leg.job_id != 3 for leg in snap.decision_transports), "Blocked leg entered snapshot")
    for leg in snap.decision_transports:
        for aid in leg.eligible_agents:
            require((aid, leg.job_id) in filtered, "Snapshot invented an eligible edge")
            require(bool(leg.route_intervals_by_agent[aid]), "Actual route visits were lost")

    # An explicitly empty idle frontier must not fall back to all projected agents.
    bridge.begin(engine, jobs)
    empty = bridge.intersect(engine, jobs, (), costs, set(), {})
    require(not empty, "Empty idle set produced dispatch costs")
    empty_snap = bridge.snapshot(engine)
    require(empty_snap.dispatchable_agents == (), "Empty idle frontier was replaced")
    require(all(not leg.eligible_agents for leg in empty_snap.decision_transports),
            "Empty idle frontier acquired an all-agent fallback")

    bridge.begin(engine, jobs)
    bad_costs = dict(costs)
    bad_costs[0, 0] = inf
    with pytest.raises(ValueError, match="must be finite"):
        bridge.intersect(engine, jobs, agents, bad_costs, set(), {})


def test_real_h7_receives_physical_serial_inputs() -> None:
    native = driver("h7_m0_bnb")
    engine = native.engine
    import amr_sched.unified_runtime.rf_mars_engine as engine_module

    real_solver = engine_module.run_m0_bnb_repair
    calls: list[dict[str, object]] = []

    def observed_solver(reference_pairs, edge_map, job_meta, wagon_dags, *args, **kwargs):
        calls.append({
            "job_meta": job_meta, "wagon_dags": wagon_dags,
            "physical_job_ids": tuple(sorted(engine.pending)),
        })
        require(all(engine.pending[jid].wagon is None for jid in job_meta),
                "Physical transport acquired an aggregate wagon")
        return real_solver(reference_pairs, edge_map, job_meta, wagon_dags, *args, **kwargs)

    engine_module.run_m0_bnb_repair = observed_solver
    try:
        engine._advance_to(20)
    finally:
        engine_module.run_m0_bnb_repair = real_solver
    require(calls, "The real M0-BnB solver was not entered")
    meta = calls[0]["job_meta"]
    dags = calls[0]["wagon_dags"]
    require(set(meta) == {0, 1, 2, 3, 4}, "H7 did not receive all five physical jobs")
    require({row["wagon_id"] for row in meta.values()} == {0}, "Physical wagon identity was lost")
    require(sum(row["stage_key"] == "bogie_disassemble" for row in meta.values()) == 2,
            "Two bogie siblings were collapsed before delivery")
    require("wheelset" in dags[0].branch_rem_s and "coupler" in dags[0].branch_rem_s,
            "Physical branch residual work is missing")
    require(all("leg_key" in row and "part_ids" in row for row in meta.values()),
            "H7 metadata lost serial identities")
    first = native._physical_policy_bridge.to_dict()["first_decision"]
    require(first["score_terms"]["h7_evals_used"] >= 0, "H7 solve counters are absent")
    require(first["committed_pairs"], "H7 did not reach actual assignment")


def test_uok_uses_same_snapshot_and_executable_h7_incumbent() -> None:
    native = driver("uok_rh")
    engine = native.engine
    import amr_sched.algorithms.uok_rh as uok_module

    real_solver = uok_module.solve_uok_rh
    calls: list[dict[str, object]] = []

    def observed_solver(snapshot, incumbent, cfg):
        validation = validate_prefix(snapshot, incumbent)
        require(isinstance(validation, PrefixValidation) and validation.valid,
                f"Invalid physical H7 warm start: {validation.reason_code}")
        require(not cfg.enable_bay_guidance, "Unexecutable bay guidance entered UOK scoring")
        require(snapshot is native._physical_policy_bridge.state.snapshot,
                "UOK and H7 did not share the intersected snapshot")
        solution = real_solver(snapshot, incumbent, cfg)
        selected = validate_prefix(snapshot, solution.action)
        require(selected.valid, f"UOK returned an invalid prefix: {selected.reason_code}")
        calls.append({"incumbent": incumbent, "solution": solution, "snapshot": snapshot})
        return solution

    uok_module.solve_uok_rh = observed_solver
    try:
        engine._advance_to(20)
    finally:
        uok_module.solve_uok_rh = real_solver
    require(calls, "The real UOK-RH solver was not entered")
    call = calls[0]
    snap = call["snapshot"]
    require(snap.dispatchable_agents == (0, 1, 2, 3), "UOK frontier differs from actual idle agents")
    require(len(snap.decision_transports) == 5, "UOK lost physical transport candidates")
    require(not call["solution"].action.preferred_stations and not call["solution"].action.bay_ranks,
            "UOK returned unexecutable bay guidance")
    require(all(agent.job.wagon is None for agent in engine.agents if agent.job is not None),
            "UOK assigned an aggregate wagon identity")
    first = native._physical_policy_bridge.to_dict()["first_decision"]
    terms = first["score_terms"]
    require(terms["uok_h7_incumbent_pairs"] == terms["h7_repair_pairs"],
            "UOK did not consume the exact H7 executable incumbent")
    require(terms["uok_evals_used"] > 0 and terms["h7_evals_used"] > 0,
            "Solver entry counters are not genuine")


def test_failed_assignment_is_not_certified() -> None:
    native = driver()
    engine = native.engine
    real_assign = engine._assign

    def reject_job_two(agent, job, *args, **kwargs):
        if job.id == 2:
            return False
        return real_assign(agent, job, *args, **kwargs)

    engine._assign = reject_job_two
    engine._advance_to(20)
    first = native._physical_policy_bridge.to_dict()["first_decision"]
    proposed = {(row["agent_id"], row["job_id"]) for row in first["proposed_pairs"]}
    failed = {tuple(pair) for pair in first["failed_pairs"]}
    committed = {tuple(pair) for pair in first["committed_pairs"]}
    require(any(jid == 2 for _, jid in proposed), "Adversarial job was not proposed")
    require(any(jid == 2 for _, jid in failed), "Rejected assignment was not recorded")
    require(all(jid != 2 for _, jid in committed), "Rejected assignment was falsely committed")
    require(2 in engine.pending, "Rejected physical job silently disappeared")


def test_delayed_invalidation_is_explicit() -> None:
    native = driver("h7_m0_bnb")
    engine = native.engine
    engine.decision_latency_mode = "fixed_s"
    engine.decision_latency_s = 1.0
    engine._advance_to(20)
    plan = engine._latency_plan
    require(plan is not None and plan["status"] == "SCHEDULED", "Delayed plan was not scheduled")
    selected_job = plan["selected_jobs"][0]
    selected_job.due_s += 1.0
    engine._apply_delayed_dispatch_plan(plan)
    first = native._physical_policy_bridge.to_dict()["first_decision"]
    require(plan["status"] == "STALE", "Stale delayed plan was applied")
    require(first["delayed_invalidation"] == "STALE_EXECUTION_VALIDATION",
            "Delayed invalidation was not traced")
    require(not first["committed_pairs"], "Stale delayed plan acquired committed pairs")
    require(selected_job.id in engine.pending, "Stale delayed plan removed its pending job")


@pytest.mark.parametrize("policy", ["strong_decoupled", "h7_m0_bnb", "uok_rh"])
def test_tiny_physical_run_reaches_real_receipts(policy: str) -> None:
    report = run_9part_physical_simulation(
        "Workshop-F-100v2", workload(), config(policy),
    )
    trace = report.physical_policy_trace
    require(trace is not None, "Opt-in report has no policy trace")
    payload = json.dumps(report.to_dict(), sort_keys=True, allow_nan=False)
    require(payload, "Finite report JSON is empty")
    require(report.wagons_completed == 1 and report.verified_agv_legs_count == 18,
            "Tiny physical workload did not close all real receipts")
    require(not report.ownership_violations and not report.genealogy_violations,
            "Physical ownership or genealogy was violated")
    require(report.collisions == 0 and report.exclusive_violations == 0,
            "Final calendar or exclusivity validation failed")
    require(trace["selected_policy"] == policy and trace["effective_policy"] == policy,
            "Reported selected policy differs from execution")
    require(trace["fallback_reason"] is None, "Unexpected solver fallback")
    require(not trace["bay_guidance_enabled"], "Bay guidance was scored as executable")
    first = trace["first_decision"]
    require(first["now_s"] == 20 and first["eligible_edge_count"] >= 2,
            "No genuine competing first decision")
    require(first["committed_pairs"], "First decision did not reach execution")
    receipt_pairs = {(row["agent_id"], row["job_id"]) for row in trace["receipts"]}
    require(all(tuple(pair) in receipt_pairs for pair in first["committed_pairs"]),
            "Committed first decision lacks a physical receipt")
    counters = trace["counters"]
    require(counters["committed_pairs"] == 18, "Not all issued actions reached assignment")
    require(counters["pickup_receipts"] == 18 and counters["delivery_receipts"] == 18,
            "Pickup/delivery receipt counters are incomplete")
    require(len(trace["decision_epochs"]) + trace["decision_traces_omitted"]
            == counters["proposed_epochs"], "Bounded trace silently dropped an epoch")
    require(len(trace["receipts"]) + trace["receipt_traces_omitted"]
            == counters["pickup_receipts"] + counters["delivery_receipts"],
            "Bounded trace silently dropped a receipt")
    if policy == "strong_decoupled":
        require(first["engine_coord_mode"] == "off", "Decoupled mode used an invented solver")
        require(first["score_terms"]["decoupled_route_scorer"] == "BMFFJDispatcher",
                "Strong decoupled did not use its existing BMF-FJ implementation")
    elif policy == "h7_m0_bnb":
        require(counters["h7_solver_entries"] > 0, "H7 solver was not entered")
    else:
        require(counters["h7_solver_entries"] > 0 and counters["uok_solver_entries"] > 0,
                "UOK or its H7 warm start was not entered")
