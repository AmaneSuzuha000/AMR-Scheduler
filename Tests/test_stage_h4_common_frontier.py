"""C1 shared physical frontier and executed cross-policy receipt evidence."""
from __future__ import annotations

import json
from math import isfinite

import pytest

from amr_sched.algorithms.bmf_fj import BMFFJDispatcher
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.r3_runtime import R3Config
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine
from amr_sched.unified_runtime.scenario_loader import load_scenario

_POLICIES = ("strong_decoupled", "h7_m0_bnb", "uok_rh")
_EXPECTED_FIRST_PAIRS = [
    [0, 0], [0, 1], [0, 2], [0, 3], [0, 4], [1, 2],
    [1, 3], [1, 4], [2, 4], [3, 2], [3, 3], [3, 4],
]


def require(condition: bool, message: str) -> None:
    """Keep runtime validation active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def _config(policy: str, *, r3: bool = False) -> Physical9PartConfig:
    return Physical9PartConfig(
        timing_profile="F1_default",
        fleet_size=4,
        horizon_s=15000,
        physical_policy=policy,
        enable_r3_charging=r3,
        r3_config=R3Config(enabled=True, h4_energy_audit=True) if r3 else None,
    )


def _driver(policy: str, *, r3: bool = False) -> _Physical9PartDriver:
    workload = Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),))
    return _Physical9PartDriver(
        load_scenario("Workshop-F-100v2"), workload, _config(policy, r3=r3),
    )


def _pairs(rows) -> set[tuple[int, int]]:
    return {(int(row[0]), int(row[1])) for row in rows}


@pytest.fixture(scope="module")
def physical_cases():
    """Execute three small real drivers with complete bounded policy/R3 traces."""
    cases = {}
    for policy in _POLICIES:
        native = _driver(policy, r3=True)
        bridge = native._physical_policy_bridge
        require(bridge is not None, f"{policy} did not attach its real bridge")
        bridge.decision_trace_limit = 128
        bridge.receipt_trace_limit = 256
        native.engine._advance_to(20)
        first = bridge.to_dict()["first_decision"]
        projection = bridge.state.view.to_dict()
        require(first is not None and first["now_s"] == 20.0, f"{policy} missed the first real tick")
        report = native.run()
        cases[policy] = {
            "driver": native,
            "first": first,
            "projection": projection,
            "report": report,
            "trace": report.physical_policy_trace,
        }
    return cases


def test_identical_preselection_state_and_route_feasible_frontier(physical_cases) -> None:
    views = [case["projection"] for case in physical_cases.values()]
    require(all(view == views[0] for view in views[1:]), "policy changed the true physical projection")
    require(len(views[0]["transports"]) == 5, "the two bogies/two couplers/valve are not all visible")
    require(
        [row["vehicle_class"] for row in views[0]["agents"]] == ["Heavy", "Medium", "Light", "Medium"],
        "the shared exogenous nested fleet changed",
    )

    fingerprints = set()
    eligible_fingerprints = set()
    for policy, case in physical_cases.items():
        first = case["first"]
        require(first["selected_policy"] == policy, "selected policy identity drifted")
        require(case["trace"]["effective_policy"] == policy, "effective policy identity drifted")
        require(first["prepolicy_pairs"] == _EXPECTED_FIRST_PAIRS, f"{policy} has a different feasible set")
        require(first["prepolicy_edge_count"] == 12, f"{policy} does not expose all 12 feasible edges")
        static_pairs = sorted(
            [edge["agent_id"], leg["job_id"]]
            for leg in case["projection"]["transports"]
            for edge in leg["eligible_edges"]
        )
        require(static_pairs == first["prepolicy_pairs"], f"{policy} masked its pre-policy edge delta")
        require(first["prepolicy_edge_sha256"] == first["eligible_edge_sha256"], "fingerprint alias drifted")
        fingerprints.add(first["input_sha256"])
        eligible_fingerprints.add(first["prepolicy_edge_sha256"])
    require(len(fingerprints) == len(eligible_fingerprints) == 1, "shared input/edge fingerprints differ")

    strong = physical_cases["strong_decoupled"]["first"]
    require(strong["engine_coord_mode"] == "off", "strong baseline acquired an invented coordination solver")
    require(strong["score_terms"]["decoupled_route_scorer"] == "BMFFJDispatcher", "historical scorer changed")
    require(strong["score_terms"]["decoupled_dispatcher"] == "DETA", "historical assignment policy changed")
    require(strong["policy_scored_edge_count"] == 12, "strong scorer did not receive the shared frontier")
    require(not strong["policy_score_pruned_pairs"], "the real strong scorer unexpectedly pruned an edge")
    require(
        set(strong["score_terms"]["decoupled_edge_scores"]) == {
            f"{aid}:{jid}" for aid, jid in _EXPECTED_FIRST_PAIRS
        },
        "strong score evidence does not cover every pre-policy edge",
    )
    require(
        all(isfinite(value) for value in strong["score_terms"]["decoupled_edge_scores"].values()),
        "strong produced a non-finite edge score",
    )
    for policy in ("h7_m0_bnb", "uok_rh"):
        first = physical_cases[policy]["first"]
        terms = first["score_terms"]
        require(first["policy_scored_edge_count"] == 12, f"{policy} lost its actual route score ledger")
        require(not first["policy_score_pruned_pairs"], f"{policy} route scorer pruned an edge")
        require(terms["policy_route_scorer"] == "RollingHorizon", f"{policy} route scorer identity changed")
        require(len(terms["policy_edge_scores"]) == 12, f"{policy} does not expose every edge score")
        require(all(isfinite(value) for value in terms["policy_edge_scores"].values()), "non-finite route score")
    for case in physical_cases.values():
        first = case["first"]
        require(first["solver_internal_pruned_pairs"] is None, "solver rejection ledger was fabricated")
        require(first["solver_internal_pruning_unavailable_reason"], "missing solver ledger lacks a reason")


def test_executed_first_divergence_and_complete_receipts(physical_cases) -> None:
    proposed_by_policy = {}
    for policy, case in physical_cases.items():
        report = case["report"]
        trace = case["trace"]
        first = case["first"]
        engine = case["driver"].engine
        require(report.wagons_completed == 1 and report.verified_agv_legs_count == 18, "real case did not close")
        require(not report.ownership_violations and not report.genealogy_violations, "genealogy/ownership failed")
        require(report.collisions == report.exclusive_violations == report.deadlocks == 0, "safety audit failed")
        require(report.battery_acceptance["accepted"] is True, report.battery_acceptance["reason"])
        audit = report.battery_summary["h4_energy_audit"]
        require(audit["trace_complete"] is True and audit["raw_reserve_breach_count"] == 0, "raw R3 audit failed")
        require(audit["trace_sha256"], "complete raw R3 trace has no fingerprint")
        require(trace["decision_traces_omitted"] == trace["receipt_traces_omitted"] == 0, "raw trace was truncated")
        require(len(trace["decision_epochs"]) == trace["counters"]["proposed_epochs"], "decision event was dropped")
        require(len(trace["receipts"]) == 36, "picked/delivered raw trace is incomplete")
        require(trace["counters"]["committed_pairs"] == 18, "not every transport was issued")
        require(trace["counters"]["pickup_receipts"] == 18, "pickup counter is incomplete")
        require(trace["counters"]["delivery_receipts"] == 18, "delivery counter is incomplete")

        proposed_rows = {(row["agent_id"], row["job_id"]): row for row in first["proposed_pairs"]}
        committed = _pairs(first["committed_pairs"])
        proposed_by_policy[policy] = tuple(sorted(proposed_rows))
        require(committed and committed <= set(proposed_rows), "issued pair was not actually proposed")
        assigned_at_first_tick = {
            (row[3], row[2]) for row in engine.event_log if row[0] == 20.0 and row[1] == "assigned"
        }
        require(committed == assigned_at_first_tick, "issued trace differs from actual assigned events")
        receipts = {(row["agent_id"], row["job_id"], row["milestone"]): row for row in trace["receipts"]}
        assigned = {(row[3], row[2]): row[0] for row in engine.event_log if row[1] == "assigned"}
        for pair in sorted(committed):
            picked = receipts.get((*pair, "picked"))
            delivered = receipts.get((*pair, "delivered"))
            require(picked is not None and delivered is not None, f"issued pair {pair} lacks a real receipt")
            proposed = proposed_rows[pair]
            for receipt in (picked, delivered):
                require(receipt["leg_key"] == proposed["leg_key"], "receipt lost its exact leg identity")
                require(receipt["part_ids"] == proposed["part_ids"], "receipt lost its physical serial")
                require(receipt["wagon_id"] == proposed["wagon_id"] == 0, "receipt lost its wagon identity")
            require(assigned[pair] <= picked["time_s"] <= delivered["time_s"], "receipt order is not causal")
        route_scores = first["score_terms"]["policy_edge_scores"]
        require(all(f"{aid}:{jid}" in route_scores for aid, jid in committed), "issued pair lacks its route score")
        if policy == "strong_decoupled":
            scores = first["score_terms"]["decoupled_edge_scores"]
            require(all(f"{aid}:{jid}" in scores for aid, jid in committed), "issued strong pair lacks its score")
        elif policy == "h7_m0_bnb":
            require(first["score_terms"]["h7_evals_used"] > 0, "H7 solve evidence is absent")
            require(first["score_terms"]["h7_repair_pairs"] == first["tie_keys"], "H7 ranking evidence drifted")
        else:
            terms = first["score_terms"]
            require(terms["uok_improved"] is True and terms["uok_search_advantage"] > 0, "UOK score delta is absent")
            require(terms["uok_h7_incumbent_pairs"] == terms["h7_repair_pairs"], "UOK warm start drifted")
        json.dumps(report.to_dict(), sort_keys=True, allow_nan=False)

    require(len(set(proposed_by_policy.values())) > 1, "all first proposals were identical/inconclusive")
    h7_only = set(proposed_by_policy["h7_m0_bnb"]) - set(proposed_by_policy["uok_rh"])
    require(h7_only == {(2, 4)}, "the observed first executable prefix delta changed")
    require((2, 4) in _pairs(physical_cases["h7_m0_bnb"]["first"]["committed_pairs"]), "H7 delta was not issued")
    require((2, 4) not in _pairs(physical_cases["uok_rh"]["first"]["committed_pairs"]), "UOK delta was not executed")


def test_off_observation_and_agent_guard_use_the_same_frontier(physical_cases) -> None:
    off = _driver("off")
    off.engine._dispatch_body = lambda joint: None
    off.engine._advance_to(20)
    require(off.engine._physical_policy is None and off.engine.unified_coord_mode == "off", "off parity changed")
    require(off.physical_projection().to_dict() == physical_cases["h7_m0_bnb"]["projection"], "off view differs")

    guarded = []
    for policy in _POLICIES:
        native = _driver(policy)
        native.engine._fleet_unavailable.add(2)
        native.engine._advance_to(20)
        first = native._physical_policy_bridge.to_dict()["first_decision"]
        require(all(aid != 2 for aid, _ in first["prepolicy_pairs"]), f"{policy} bypassed the agent guard")
        agent = next(
            row for row in native._physical_policy_bridge.state.view.agents if row.agent_id == 2
        )
        require(not agent.dispatchable and agent.unavailable_reason, "battery/unavailable guard lacks a reason")
        guarded.append((first["input_sha256"], first["prepolicy_edge_sha256"], first["prepolicy_pairs"]))
    require(all(row == guarded[0] for row in guarded[1:]), "agent guard produced policy-specific frontiers")


def test_scorer_omission_is_separate_from_prepolicy_edges(monkeypatch) -> None:
    native = _driver("strong_decoupled")
    real_score = BMFFJDispatcher.score_dispatch

    def omit_one_edge(self, *args, **kwargs):
        scores = real_score(self, *args, **kwargs)
        scores.pop((0, 0))
        return scores

    monkeypatch.setattr(BMFFJDispatcher, "score_dispatch", omit_one_edge)
    native.engine._advance_to(20)
    first = native._physical_policy_bridge.to_dict()["first_decision"]
    require(first["prepolicy_edge_count"] == 12, "scorer omission erased the physical edge")
    require(first["policy_scored_edge_count"] == 11, "scorer omission was not counted")
    require(first["policy_score_pruned_pairs"] == [[0, 0]], "scorer omission lacks exact pair evidence")
    require((0, 0) in _pairs(first["prepolicy_pairs"]), "pre-policy pair was relabeled")
    require(0 in native.engine.pending, "unscored pending job silently disappeared")


def test_nonphysical_bmf_fleet_default_is_preserved() -> None:
    scenario = load_scenario("Workshop-F-100v2")
    run_config = RunConfig(fleet_size=4, horizon_s=100)

    def engine(**kwargs):
        return RFMarsEngine(
            scenario, Workload(()), run_config,
            rolling_policy=BMFFJDispatcher(), process_topology_mode="nested_blocks", **kwargs,
        )

    historical = engine()
    require(
        [agent.vehicle.name for agent in historical.agents]
        == ["Universal_Heavy_AGV", "Light_Flat_AGV", "Frame_AGV", "Wheelset_AGV"],
        "historical non-physical BMF fleet selection changed",
    )
    shared = engine(rolling_policy_fleet_override=False)
    require(
        [agent.vehicle.name for agent in shared.agents] == ["Heavy", "Medium", "Light", "Medium"],
        "explicit shared-fleet override did not retain the nested fleet",
    )
    with pytest.raises(ValueError, match="rolling_policy_fleet_override must be bool"):
        engine(rolling_policy_fleet_override=1)


def test_scorer_cannot_invent_a_frontier_pair(monkeypatch) -> None:
    native = _driver("strong_decoupled")
    real_score = BMFFJDispatcher.score_dispatch

    def inject_edge(self, *args, **kwargs):
        scores = real_score(self, *args, **kwargs)
        scores[99, 99] = 0
        return scores

    monkeypatch.setattr(BMFFJDispatcher, "score_dispatch", inject_edge)
    with pytest.raises(RuntimeError, match="invented non-frontier pairs"):
        native.engine._advance_to(20)
