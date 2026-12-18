"""Opt-in C1 transport ingress for the serialized physical nine-part driver.

The bridge observes the driver-owned C0 projection, intersects it with the actual
RF-MARS dispatch frontier, and records only decisions which reach that frontier.
It never releases production, mutates a job's aggregate wagon identity, or applies
bay guidance to the driver's FIFO queues.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from hashlib import sha256
from math import isfinite
from typing import Any, Literal

from amr_sched.algorithms.action_marginal_value import WagonResidualDag, causal_urgency
from amr_sched.algorithms.unified_shop_model import (
    CausalShopSnapshot,
    CausalTransportLeg,
    route_visit_intervals,
)

from .physical_projection import PhysicalLegProjection, PhysicalShopProjection
from .sgm_memir_traffic import empty_and_loaded_lane_seconds

PhysicalPolicyName = Literal["strong_decoupled", "h7_m0_bnb", "uok_rh"]
SUPPORTED_PHYSICAL_POLICIES = frozenset(("strong_decoupled", "h7_m0_bnb", "uok_rh"))
_AUXILIARY_PHASES = frozenset(("asrs_replenish", "asrs_fixture_return", "asrs_consumable"))
_TRACE_SCHEMA = "c1-physical-policy-v1"


def _is_auxiliary_job(engine: Any, job: Any) -> bool:
    return (
        getattr(job, "phase", None) in _AUXILIARY_PHASES
        or int(job.id) in getattr(engine, "_asrs_job_meta", {})
    )


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be finite")
    result = float(value)
    if not isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("utf-8")).hexdigest()


def physical_decision_timing_contract() -> dict[str, Any]:
    """Describe the virtual-delay boundary; no host sleep or actuation is involved."""
    return {
        "included": [
            "current-tick physical projection and production-input construction",
            "eligible-cost/route preselection and physical frontier intersection",
            "policy scoring, solver/matcher execution, and proposal validation/packaging",
        ],
        "excluded": [
            "PLAN_READY stale validation, assignment ordering, route reservation and dispatch apply",
            "transport/dock/process durations, receipts, reporting, JSON I/O and ambient OS scheduling",
        ],
        "clock": "measured or fixed compute span is added to the virtual decision tick; never slept in host time",
        "ready_event": "exact floating-point decision_tick_s + injected_latency_s; no observation-tick rounding",
        "apply": "assignment/apply timestamps are the exact PLAN_READY virtual time; native reservations retain legacy ceil-second quantization",
        "measured_wall": "perf_counter_ns diagnostic span only; noisy, host-dependent and not an ambient-latency claim",
        "overhead": "timing callbacks and apply/validation work are excluded from injected latency",
        "cutoff": "ready_s >= the exact physical horizon is censored; every proposal is committed, failed or unattempted",
        "lookahead": "scoring uses only the decision-tick projection; delayed apply revalidates identity and execution frontier",
        "physical_actuation_enabled": False,
    }


def _pair(pair: tuple[int, int]) -> list[int]:
    return [int(pair[0]), int(pair[1])]


def _stage_for_leg(leg: PhysicalLegProjection) -> str:
    if leg.phase == "outbound":
        return "bogie_disassemble" if leg.component == "bogie" else leg.component
    if leg.phase == "nested_outbound":
        return "wheelset"
    if leg.phase == "nested_return":
        return "bogie_reassemble"
    return "assembly" if leg.component == "bogie" else leg.component


def _operation_stage_for_leg(leg: PhysicalLegProjection) -> str:
    stage = _stage_for_leg(leg)
    return "assembly" if leg.phase == "return" else stage


@dataclass(slots=True)
class PhysicalDecisionState:
    """One engine epoch; mutable only while that epoch is being packaged."""

    epoch_id: int
    view: PhysicalShopProjection
    snapshot: CausalShopSnapshot
    job_contexts: dict[int, dict[str, Any]]
    job_meta: dict[int, dict[str, Any]]
    wagon_dags: dict[int, WagonResidualDag]
    costs: dict[tuple[int, int], float] = field(default_factory=dict)
    eligible: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)
    input_sha256: str = ""
    eligible_sha256: str | None = None
    intersected: bool = False
    score_terms: dict[str, Any] = field(default_factory=dict)
    tie_keys: list[Any] = field(default_factory=list)


class PhysicalPolicyBridge:
    """Concrete shared ingress and bounded trace owned by one physical driver."""

    def __init__(
        self,
        policy: PhysicalPolicyName,
        projection_provider,
        *,
        decision_trace_limit: int = 24,
        receipt_trace_limit: int = 48,
    ) -> None:
        if policy not in SUPPORTED_PHYSICAL_POLICIES:
            raise ValueError(f"Unsupported physical_policy {policy!r}")
        if type(decision_trace_limit) is not int or not 1 <= decision_trace_limit <= 128:
            raise ValueError("decision_trace_limit must be in [1, 128]")
        if type(receipt_trace_limit) is not int or not 2 <= receipt_trace_limit <= 256:
            raise ValueError("receipt_trace_limit must be in [2, 256]")
        self.policy = policy
        self._projection_provider = projection_provider
        self.decision_trace_limit = decision_trace_limit
        self.receipt_trace_limit = receipt_trace_limit
        self.state: PhysicalDecisionState | None = None
        self._next_epoch = 0
        self._epochs: list[dict[str, Any]] = []
        self._epoch_by_id: dict[int, dict[str, Any]] = {}
        self._first_decision: dict[str, Any] | None = None
        self._receipts: list[dict[str, Any]] = []
        self._counters: Counter[str] = Counter()
        self._dropped_decision_traces = 0
        self._dropped_receipt_traces = 0

    def begin(self, engine: Any, jobs: Sequence[Any]) -> PhysicalDecisionState:
        """Project once before scoring at an actual engine tick."""
        view = self._projection_provider()
        if not isinstance(view, PhysicalShopProjection):
            raise TypeError("physical projection provider returned the wrong type")
        if view.now_s != float(engine.now):
            raise RuntimeError("Physical projection tick differs from engine tick")
        snapshot = view.to_causal_shop_snapshot()
        job_contexts, job_meta, wagon_dags = self._production_inputs(view, snapshot)
        known = {leg.job_id: leg for leg in (*view.transports, *view.nominal_legs)}
        for job in jobs:
            if job.id in known and job.id in job_contexts:
                continue
            if _is_auxiliary_job(engine, job):
                continue
            raise ValueError(f"Physical job {job.id} has no projected leg identity")
        self._next_epoch += 1
        self.state = PhysicalDecisionState(
            self._next_epoch, view, snapshot, job_contexts, job_meta, wagon_dags,
            input_sha256=_digest(view.to_dict()),
        )
        self._counters["projection_epochs"] += 1
        return self.state

    def _current(self, engine: Any) -> PhysicalDecisionState:
        state = self.state
        if state is None or state.view.now_s != float(engine.now):
            raise RuntimeError("Physical policy has no projection for the current engine tick")
        return state

    def job_context(self, engine: Any, job: Any) -> dict[str, Any]:
        state = self._current(engine)
        context = state.job_contexts.get(job.id)
        if context is None:
            if _is_auxiliary_job(engine, job):
                return {
                    "due_s": float(job.due_s),
                    "component": job.component,
                    "phase": job.phase,
                    "wagon": job.wagon,
                    "wagon_id": job.wagon,
                    "is_auxiliary_supply": True,
                }
            raise ValueError(f"Physical job {job.id} is absent from the current projection")
        return dict(context)

    def intersect(
        self,
        engine: Any,
        escrow_jobs: Sequence[Any],
        agents: Sequence[Any],
        costs: Mapping[tuple[int, int], float],
        blocked: set[int] | frozenset[int],
        routes: dict[tuple[int, int], Any],
    ) -> dict[tuple[int, int], float]:
        """Intersect C0 static edges with costs, blocked IDs, agents, and real routes."""
        state = self._current(engine)
        if state.intersected:
            return dict(state.costs)
        now = float(engine.now)
        allowed_agents = {int(agent.id) for agent in agents}
        allowed_jobs = {int(job.id) for job in escrow_jobs if job.id not in blocked}
        static = {
            (edge.agent_id, leg.job_id): (leg, edge)
            for leg in state.view.transports if leg.status == "decision"
            for edge in leg.eligible_edges
        }
        selected_costs: dict[tuple[int, int], float] = {}
        eligible: dict[tuple[int, int], dict[str, Any]] = {}
        replacements = {}
        aux_jobs: dict[int, Any] = {}
        for (aid, jid), raw_cost in sorted(costs.items()):
            if aid not in allowed_agents or jid not in allowed_jobs:
                continue
            static_row = static.get((aid, jid))
            if static_row is None:
                job = engine.pending.get(jid)
                if (
                    job is not None
                    and _is_auxiliary_job(engine, job)
                    and engine.agents[aid].job is None
                ):
                    agent = engine.agents[aid]
                    steps = routes.get((aid, jid))
                    if steps is None:
                        steps = engine._route(agent, job)
                        routes[(aid, jid)] = steps
                    if not steps:
                        self._counters["edges_rejected_route"] += 1
                        continue
                    cost = _finite(raw_cost, f"dispatch cost {(aid, jid)}")
                    empty_s, loaded_s = empty_and_loaded_lane_seconds(steps)
                    empty_s = _finite(empty_s, "aux route empty duration")
                    loaded_s = _finite(loaded_s, "aux route loaded duration")
                    dock_s = _finite(agent.vehicle.dock_s, "vehicle dock duration")
                    physical_s = max(1.0, empty_s + loaded_s + 2.0 * dock_s)
                    intervals = route_visit_intervals(
                        engine._unified_step_resources(steps, now), now,
                        origin_key=f"orig:{job.origin}", dest_key=f"dest:{job.destination}",
                        total_duration_s=physical_s,
                    )
                    selected_costs[(aid, jid)] = cost
                    eligible[(aid, jid)] = {
                        "agent_id": aid, "job_id": jid, "leg_key": f"aux:{jid}",
                        "wagon_id": None if job.wagon is None else int(job.wagon),
                        "part_ids": [], "cost_s": cost, "empty_s": empty_s,
                        "loaded_s": loaded_s, "dock_s": dock_s,
                        "route_intervals": [list(row) for row in intervals],
                        "is_auxiliary_supply": True,
                    }
                    replacements[(aid, jid)] = (empty_s, loaded_s, dock_s, intervals)
                    aux_jobs[jid] = job
                    continue
                self._counters["edges_rejected_static_intersection"] += 1
                continue
            leg, edge = static_row
            agent = engine.agents[aid]
            job = engine.pending.get(jid)
            if job is None or agent.job is not None:
                self._counters["edges_rejected_live_frontier"] += 1
                continue
            steps = routes.get((aid, jid))
            if steps is None:
                steps = engine._route(agent, job)
                routes[(aid, jid)] = steps
            if not steps:
                self._counters["edges_rejected_route"] += 1
                continue
            cost = _finite(raw_cost, f"dispatch cost {(aid, jid)}")
            empty_s, loaded_s = empty_and_loaded_lane_seconds(steps)
            empty_s = _finite(empty_s, "route empty duration")
            loaded_s = _finite(loaded_s, "route loaded duration")
            dock_s = _finite(agent.vehicle.dock_s, "vehicle dock duration")
            physical_s = max(1.0, empty_s + loaded_s + 2.0 * dock_s)
            intervals = route_visit_intervals(
                engine._unified_step_resources(steps, now), now,
                origin_key=f"orig:{job.origin}", dest_key=f"dest:{job.destination}",
                total_duration_s=physical_s,
            )
            selected_costs[(aid, jid)] = cost
            eligible[(aid, jid)] = {
                "agent_id": aid, "job_id": jid, "leg_key": leg.leg_key,
                "wagon_id": leg.wagon_id, "part_ids": list(leg.part_ids),
                "cost_s": cost, "empty_s": empty_s, "loaded_s": loaded_s,
                "dock_s": dock_s, "route_intervals": [list(row) for row in intervals],
            }
            replacements[(aid, jid)] = (empty_s, loaded_s, dock_s, intervals)

        decision = []
        for leg in state.snapshot.decision_transports:
            if leg.job_id not in allowed_jobs:
                continue
            aids = tuple(
                aid for aid in leg.eligible_agents if (aid, leg.job_id) in eligible
            )
            decision.append(replace(
                leg,
                eligible_agents=aids,
                empty_time_by_agent={aid: replacements[aid, leg.job_id][0] for aid in aids},
                loaded_time_by_agent={aid: replacements[aid, leg.job_id][1] for aid in aids},
                dock_time_by_agent={aid: replacements[aid, leg.job_id][2] for aid in aids},
                route_intervals_by_agent={aid: replacements[aid, leg.job_id][3] for aid in aids},
            ))
        aux_legs = []
        for jid in sorted(aux_jobs):
            job = aux_jobs[jid]
            aids = tuple(sorted(
                aid for (aid, other_jid) in eligible if other_jid == jid
            ))
            if not aids:
                continue
            meta_asrs = getattr(engine, "_asrs_job_meta", {}).get(jid, {})
            aux_legs.append(CausalTransportLeg(
                job_id=int(jid),
                wagon_id=None if job.wagon is None else int(job.wagon),
                component=str(job.component),
                phase=str(job.phase or meta_asrs.get("kind") or "asrs_replenish"),
                origin=str(job.origin),
                destination=str(job.destination),
                released_s=float(job.released_s),
                due_s=float(job.due_s),
                locked=False,
                assigned_agent=None,
                remaining_delivery_s=0.0,
                remaining_total_s=0.0,
                eligible_agents=aids,
                empty_time_by_agent={aid: replacements[aid, jid][0] for aid in aids},
                loaded_time_by_agent={aid: replacements[aid, jid][1] for aid in aids},
                dock_time_by_agent={aid: replacements[aid, jid][2] for aid in aids},
                route_intervals_by_agent={aid: replacements[aid, jid][3] for aid in aids},
                sku=str(meta_asrs.get("sku", "")),
                subline=str(meta_asrs.get("target_subline", job.destination)),
                quantity=int(meta_asrs.get("qty", 1)),
            ))
        surviving = set(eligible)
        inter_job = {
            key: value for key, value in state.snapshot.inter_job_empty_s.items()
            if (key[0], key[1]) in surviving and (key[0], key[2]) in surviving
        }
        state.snapshot = replace(
            state.snapshot,
            decision_transports=tuple(sorted(
                (*decision, *aux_legs), key=lambda leg: leg.job_id
            )),
            inter_job_empty_s=inter_job,
            dispatchable_agents=tuple(sorted(allowed_agents)),
        )
        state.costs = selected_costs
        state.eligible = eligible
        state.eligible_sha256 = _digest([eligible[key] for key in sorted(eligible)])
        state.intersected = True
        self._counters["eligible_edges"] += len(eligible)
        return dict(selected_costs)

    def note_policy_scores(
        self, engine: Any, scores: Mapping[tuple[int, int], float]
    ) -> None:
        """Retain the actual post-frontier route scores before any solver/matcher pruning."""
        state = self._current(engine)
        if not state.intersected:
            raise RuntimeError("Physical scoring preceded frontier intersection")
        unknown = set(scores) - set(state.eligible)
        if unknown:
            raise RuntimeError(f"Physical scorer invented non-frontier pairs: {sorted(unknown)!r}")
        normalized = {
            pair: _finite(scores[pair], "physical policy edge score")
            for pair in sorted(scores)
        }
        pruned = sorted(set(state.eligible) - set(normalized))
        state.score_terms.update({
            "policy_route_scorer": type(engine._rolling_policy).__name__,
            "policy_edge_scores": {
                f"{aid}:{jid}": value for (aid, jid), value in normalized.items()
            },
            "policy_score_sha256": _digest([
                [_pair(pair), normalized[pair]] for pair in sorted(normalized)
            ]),
            "policy_score_pruned_pairs": [_pair(pair) for pair in pruned],
        })
        self._counters["policy_scored_edges"] += len(normalized)
        self._counters["policy_score_pruned_edges"] += len(pruned)

    def snapshot(self, engine: Any) -> CausalShopSnapshot:
        state = self._current(engine)
        if not state.intersected:
            raise RuntimeError("Physical snapshot requested before frontier intersection")
        return state.snapshot

    def note_h7(
        self, engine: Any, repair: Any, reference: Sequence[tuple[int, int]],
        job_relief: Mapping[int, float],
    ) -> None:
        state = self._current(engine)
        state.score_terms.update({
            "h7_production_relief": {
                str(job_id): _finite(value, "H7 production relief")
                for job_id, value in sorted(job_relief.items())
            },
            "h7_bay_state": {
                str(job_id): {
                    "dest_starving": state.job_meta[job_id]["dest_starving"],
                    "origin_pressure": state.job_meta[job_id]["origin_pressure"],
                    "destination_active": state.job_meta[job_id]["destination_active"],
                    "destination_queued": state.job_meta[job_id]["destination_queued"],
                }
                for job_id in sorted(state.job_meta)
            },
            "h7_reference_pairs": [_pair(pair) for pair in reference],
            "h7_repair_pairs": [_pair(pair) for pair in repair.pairs],
            "h7_f_before": _finite(repair.f_before, "H7 f_before"),
            "h7_f_after": _finite(repair.f_after, "H7 f_after"),
            "h7_triggered": bool(repair.triggered),
            "h7_improved": bool(repair.improved),
            "h7_evals_used": int(repair.evals_used),
            "h7_sequencing_optimality_proven_for_surrogate": bool(
                repair.sequencing_optimality_proven
            ),
        })
        state.tie_keys = [_pair(pair) for pair in repair.pairs]
        self._counters["h7_solver_entries"] += 1

    def note_uok(
        self, engine: Any, solution: Any, h7_pairs: Sequence[tuple[int, int]],
        *, config: Any | None = None,
    ) -> None:
        state = self._current(engine)
        state.score_terms.update({
            "uok_h7_incumbent_pairs": [_pair(pair) for pair in h7_pairs],
            "uok_incumbent_cost": _finite(solution.incumbent_cost, "UOK incumbent cost"),
            "uok_chosen_cost": _finite(solution.chosen_cost, "UOK chosen cost"),
            "uok_search_advantage": _finite(solution.search_advantage, "UOK search advantage"),
            "uok_validation_advantage": _finite(solution.val_advantage, "UOK validation advantage"),
            "uok_validation_lcb": _finite(solution.val_lcb, "UOK validation LCB"),
            "uok_improved": bool(solution.improved),
            "uok_evals_used": int(solution.evals_used),
            "uok_stop_reason": str(solution.stop_reason),
            "uok_gate_reason": str(solution.gate_reason),
        })
        if config is not None and config.calibrated_validation:
            scenario_scores = []
            for scenario, incumbent_cost, challenger_cost in solution.val_scenario_scores:
                base = _finite(incumbent_cost, "validation incumbent score")
                challenger = _finite(challenger_cost, "validation challenger score")
                scenario_scores.append({
                    "scenario": int(scenario),
                    "incumbent_cost": base,
                    "challenger_cost": challenger,
                    "advantage": base - challenger,
                })
            state.score_terms.update({
                "uok_calibrated_validation": True,
                "uok_candidates_screened": int(solution.candidates_screened),
                "uok_candidates_rolled_out": int(solution.candidates_rolled_out),
                "uok_validation_confidence": float(config.validation_confidence),
                "uok_validation_scenario_count": int(config.n_val_scenarios),
                "uok_validation_max_evals": int(config.max_evals),
                "uok_validation_budget_ms": float(config.budget_ms),
                "uok_validation_deterministic_budget": bool(config.deterministic_budget),
                "uok_validation_evals_available": int(solution.val_evals_available),
                "uok_validation_planned_blocks": int(solution.val_planned_blocks),
                "uok_validation_n_blocks": int(solution.val_n_blocks),
                "uok_validation_evals_used": int(solution.val_evals_used),
                "uok_validation_se": _finite(solution.val_se, "validation standard error"),
                "uok_validation_stop_reason": str(solution.val_stop_reason),
                "uok_validation_inference": str(solution.val_inference),
                "uok_validation_ci_valid": bool(solution.val_ci_valid),
                "uok_validation_block_means": [
                    _finite(value, "validation block mean")
                    for value in solution.val_block_means
                ],
                "uok_validation_scenario_scores": scenario_scores,
            })
        state.tie_keys = [_pair(pair) for pair in solution.action.ordered_pairs]
        self._counters["uok_solver_entries"] += 1

    def record_proposed(
        self, engine: Any, requests: Sequence[Any], scores: Mapping[tuple[int, int], float] | None = None,
    ) -> int:
        state = self._current(engine)
        if not state.intersected:
            raise RuntimeError("Physical proposal preceded frontier intersection")
        pairs = [(int(request.carrier_id), int(request.job_id)) for request in requests]
        if len({aid for aid, _ in pairs}) != len(pairs) or len({jid for _, jid in pairs}) != len(pairs):
            raise RuntimeError("Physical proposal contains duplicate agents or jobs")
        rows = []
        for pair in pairs:
            edge = state.eligible.get(pair)
            if edge is None:
                raise RuntimeError(f"Policy proposed non-eligible physical pair {pair}")
            rows.append({
                "agent_id": pair[0], "job_id": pair[1], "leg_key": edge["leg_key"],
                "wagon_id": edge["wagon_id"], "part_ids": list(edge["part_ids"]),
                "dispatch_cost_s": edge["cost_s"],
            })
        route_scores = state.score_terms.get("policy_edge_scores")
        if route_scores is None and scores is not None:
            self.note_policy_scores(engine, scores)
            route_scores = state.score_terms["policy_edge_scores"]
        score_pruned_pairs = state.score_terms.get("policy_score_pruned_pairs")
        scored_edge_count = len(route_scores) if route_scores is not None else None
        score_pruning_unavailable_reason = (
            None if route_scores is not None
            else "the selected policy did not invoke an edge scorer at this epoch"
        )
        solver_internal_pruning_unavailable_reason = (
            "DETA proposals and outcomes are traced, but it has no complete pair-level rejection ledger"
            if self.policy == "strong_decoupled" else
            "H7/UOK expose solver entries, reference/incumbent pairs, gates and counters, "
            "not a complete pair-level internal rejection ledger"
        )
        if self.policy == "strong_decoupled":
            state.score_terms.setdefault("decoupled_dispatcher", type(engine._dispatch_policy).__name__)
            state.score_terms.setdefault("decoupled_route_scorer", type(engine._rolling_policy).__name__)
            if scores is None or route_scores is None:
                raise RuntimeError("Decoupled proposal omitted its actual score terms")
            unknown = set(scores) - set(state.eligible)
            if unknown:
                raise RuntimeError(f"Decoupled scores contain non-frontier pairs: {sorted(unknown)!r}")
            for pair in sorted(scores):
                value = _finite(scores[pair], "decoupled edge score")
                key = f"{pair[0]}:{pair[1]}"
                if route_scores.get(key) != value:
                    raise RuntimeError(f"Decoupled proposal score differs from its traced edge score: {pair}")
            state.score_terms["decoupled_edge_scores"] = dict(route_scores)
            state.score_terms["decoupled_score_sha256"] = state.score_terms["policy_score_sha256"]
            state.tie_keys = [_pair(pair) for pair in pairs]
        solver_entry = {
            "strong_decoupled": (
                f"DETA/{type(engine._rolling_policy).__name__} existing strong decoupled dispatch"
            ),
            "h7_m0_bnb": "run_m0_bnb_repair",
            "uok_rh": "solve_uok_rh",
        }[self.policy]
        solver_not_entered_reason = None
        if self.policy == "h7_m0_bnb" and "h7_repair_pairs" not in state.score_terms:
            solver_entry = None
            solver_not_entered_reason = "no unblocked feasible job frontier reached M0-BnB"
        event = {
            "epoch_id": state.epoch_id,
            "now_s": state.view.now_s,
            "selected_policy": self.policy,
            "engine_coord_mode": engine.unified_coord_mode,
            "decision_scope": "transport_only",
            "solver_entry": solver_entry,
            "solver_not_entered_reason": solver_not_entered_reason,
            "input_sha256": state.input_sha256,
            "eligible_edge_sha256": state.eligible_sha256,
            "eligible_edge_count": len(state.eligible),
            "prepolicy_edge_sha256": state.eligible_sha256,
            "prepolicy_edge_count": len(state.eligible),
            "prepolicy_pairs": [_pair(pair) for pair in sorted(state.eligible)],
            "policy_scored_edge_count": scored_edge_count,
            "policy_score_pruned_pairs": score_pruned_pairs,
            "policy_score_pruned_pairs_unavailable_reason": score_pruning_unavailable_reason,
            "policy_scored_edge_count_unavailable_reason": score_pruning_unavailable_reason,
            "solver_internal_pruned_pairs": None,
            "solver_internal_pruning_unavailable_reason": solver_internal_pruning_unavailable_reason,
            "score_terms": state.score_terms,
            "tie_keys": state.tie_keys,
            "proposed_pairs": rows,
            "committed_pairs": [],
            "failed_pairs": [],
            "unattempted_pairs": [],
            "delayed_invalidation": None,
            "bay_guidance_applied": False,
        }
        self._counters["proposed_epochs"] += 1
        self._counters["proposed_pairs"] += len(rows)
        if len(self._epochs) >= self.decision_trace_limit:
            removed = self._epochs.pop(0)
            self._epoch_by_id.pop(removed["epoch_id"], None)
            self._dropped_decision_traces += 1
        self._epochs.append(event)
        self._epoch_by_id[state.epoch_id] = event
        if self._first_decision is None and rows:
            self._first_decision = event
        return state.epoch_id

    def record_decision_timing(
        self,
        epoch_id: int,
        *,
        mode: str,
        decision_span_s: float,
        requested_delay_s: float,
        ready_s: float | None,
        status: str,
    ) -> None:
        """Attach nonzero-mode timing to its immutable proposal epoch."""
        event = self._epoch_by_id.get(epoch_id)
        if event is None:
            raise RuntimeError(f"Physical timing references unknown epoch {epoch_id}")
        if "timing" in event:
            raise RuntimeError(f"Physical epoch {epoch_id} was timed twice")
        event["timing"] = {
            "mode": str(mode),
            "decision_tick_s": event["now_s"],
            "measured_decision_span_s": _finite(decision_span_s, "decision span"),
            "requested_delay_s": _finite(requested_delay_s, "requested decision delay"),
            "injected_latency_s": (
                _finite(requested_delay_s, "requested decision delay") if status == "SCHEDULED" else 0.0
            ),
            "ready_s": ready_s,
            "apply_s": None,
            "invalidated_s": None,
            "status": str(status),
        }

    def record_apply_time(self, epoch_id: int, applied_s: float) -> None:
        event = self._epoch_by_id.get(epoch_id)
        if event is not None and "timing" in event:
            event["timing"]["apply_s"] = _finite(applied_s, "physical apply time")

    def record_applied(
        self,
        epoch_id: int,
        *,
        committed: Sequence[tuple[int, int]],
        failed: Sequence[tuple[int, int]],
        unattempted: Sequence[tuple[int, int]],
    ) -> None:
        event = self._epoch_by_id.get(epoch_id)
        if event is not None and event["delayed_invalidation"] is not None:
            raise RuntimeError(f"Invalidated physical epoch {epoch_id} cannot apply")
        self._counters["committed_pairs"] += len(committed)
        self._counters["failed_pairs"] += len(failed)
        self._counters["unattempted_pairs"] += len(unattempted)
        if event is not None:
            event["committed_pairs"] = [_pair(pair) for pair in committed]
            event["failed_pairs"] = [_pair(pair) for pair in failed]
            event["unattempted_pairs"] = [_pair(pair) for pair in unattempted]
            if "timing" in event:
                event["timing"]["status"] = "APPLIED"

    def record_invalidation(
        self, epoch_id: int, reason: str, *, invalidated_s: float | None = None,
    ) -> None:
        event = self._epoch_by_id.get(epoch_id)
        if event is not None and (
            event["delayed_invalidation"] is not None or event["committed_pairs"] or event["failed_pairs"]
        ):
            raise RuntimeError(f"Physical epoch {epoch_id} already has a terminal execution outcome")
        self._counters["delayed_invalidations"] += 1
        if event is not None:
            unattempted = [
                (row["agent_id"], row["job_id"]) for row in event["proposed_pairs"]
            ]
            event["unattempted_pairs"] = [_pair(pair) for pair in unattempted]
            self._counters["unattempted_pairs"] += len(unattempted)
            event["delayed_invalidation"] = str(reason)
            if "timing" in event:
                event["timing"]["status"] = str(reason)
                event["timing"]["invalidated_s"] = _finite(invalidated_s, "invalidation time")

    def record_receipt(self, milestone: str, job_id: int, agent_id: int, time_s: float, leg: Any) -> None:
        if milestone not in {"picked", "delivered"}:
            raise ValueError("Unknown physical receipt milestone")
        counter = "pickup_receipts" if milestone == "picked" else "delivery_receipts"
        self._counters[counter] += 1
        row = {
            "milestone": milestone, "time_s": _finite(time_s, "receipt time"),
            "job_id": int(job_id), "agent_id": int(agent_id), "leg_key": leg.leg_key,
            "wagon_id": int(leg.wagon_id), "part_ids": list(leg.part_ids),
        }
        if len(self._receipts) >= self.receipt_trace_limit:
            self._receipts.pop(0)
            self._dropped_receipt_traces += 1
        self._receipts.append(row)

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": _TRACE_SCHEMA,
            "enabled": True,
            "selected_policy": self.policy,
            "effective_policy": self.policy,
            "decision_scope": "transport_only",
            "bay_guidance_enabled": False,
            "bay_guidance_suppressed_reason": (
                "the physical driver owns FIFO production; solver bay guidance cannot execute"
            ),
            "fallback_reason": None,
            "decision_trace_limit": self.decision_trace_limit,
            "receipt_trace_limit": self.receipt_trace_limit,
            "decision_traces_omitted": self._dropped_decision_traces,
            "receipt_traces_omitted": self._dropped_receipt_traces,
            "counters": dict(sorted(self._counters.items())),
            "first_decision": self._first_decision,
            "first_decision_unavailable_reason": (
                None if self._first_decision is not None
                else "no non-empty proposal reached dispatch"
            ),
            "decision_epochs": self._epochs,
            "receipts": self._receipts,
            "limitations": [
                "Only single_part nested_blocks transport ingress is supported.",
                "H7 scores its existing stage-collapsed WagonResidualDag surrogate built from serial-joined physical critical paths; surrogate optimality is not physical joint optimality.",
                "UOK-RH uses the full physical serial DAG and an executable H7 incumbent; unreleased legs remain nominal recourse.",
                "Bay choices are neither searched nor scored as executable actions because production FIFO is fixed.",
            ],
        }
        if any("timing" in epoch for epoch in self._epochs):
            result["decision_timing_contract"] = physical_decision_timing_contract()
        return json.loads(json.dumps(result, sort_keys=True, allow_nan=False))

    def _production_inputs(self, view: PhysicalShopProjection, snapshot: CausalShopSnapshot):
        """Build H7 inputs without looking up aggregate engine wagons or callbacks."""
        operations = {op.op_key: op for op in snapshot.bay_ops}
        known_transports = {
            *(f"tr:{leg.job_id}" for leg in snapshot.decision_transports),
            *(f"tr_locked:{leg.job_id}" for leg in snapshot.locked_transports),
        }
        predecessors: dict[str, tuple[str, ...]] = {}
        children: dict[str, list[str]] = {key: [] for key in (*operations, *known_transports)}
        for key, op in operations.items():
            transport_preds = []
            for job_id in op.transport_dependencies or ():
                for prefix in ("tr", "tr_locked"):
                    candidate = f"{prefix}:{job_id}"
                    if candidate in known_transports:
                        transport_preds.append(candidate)
            predecessors[key] = tuple(dict.fromkeys((*op.predecessors, *transport_preds)))
            for parent in predecessors[key]:
                children.setdefault(parent, []).append(key)

        tails: dict[str, float] = {}
        active: set[str] = set()

        def tail(key: str) -> float:
            if key in tails:
                return tails[key]
            if key in active:
                raise ValueError(f"Cycle in physical critical-path DAG at {key}")
            active.add(key)
            own = float(operations[key].duration_s) if key in operations else 0.0
            value = own + max((tail(child) for child in children.get(key, ())), default=0.0)
            active.remove(key)
            tails[key] = value
            return value

        for key in children:
            tail(key)
        critical_by_wagon = {
            wagon.wagon_id: max(
                (tails[key] for key, op in operations.items() if op.wagon_id == wagon.wagon_id
                 and not any(parent in operations and operations[parent].wagon_id == wagon.wagon_id
                             for parent in predecessors[key])),
                default=0.0,
            )
            for wagon in snapshot.wagons
        }
        all_legs = (*view.transports, *view.nominal_legs)
        job_contexts: dict[int, dict[str, Any]] = {}
        job_meta: dict[int, dict[str, Any]] = {}
        wagon_dags: dict[int, WagonResidualDag] = {}

        for wagon in view.wagons:
            wid = wagon.wagon_id
            wagon_legs = tuple(leg for leg in all_legs if leg.wagon_id == wid)
            siblings = {}
            for leg in wagon_legs:
                if leg.phase not in {"return", "nested_return"}:
                    continue
                delivered = next((row.delivered_s for row in view.deliveries if row.leg_key == leg.leg_key), None)
                related = [
                    op for op in view.operations if op.wagon_id == wid
                    and (leg.part_ids and set(leg.part_ids) & set(op.part_ids))
                ]
                siblings[leg.leg_key] = {
                    "service_start_s": view.now_s if any(op.active for op in related) else None,
                    "returned_s": delivered,
                    "estimated_return_s": max(
                        (op.calendar_floor_finish_s + leg.nominal_duration_s for op in related),
                        default=view.now_s + leg.nominal_duration_s,
                    ) if delivered is None else delivered,
                }
            branch_rem: dict[str, float] = {}
            branch_ready: dict[str, float] = {}
            for op in view.operations:
                if op.wagon_id != wid or op.stage in {"disassembly", "assembly"}:
                    continue
                previous = branch_rem.get(op.stage, 0.0)
                branch_rem[op.stage] = max(previous, float(op.remaining_work_s))
                frontier = min(
                    (view.bay_frontier_s.get(unit, view.now_s) for unit in op.compatible_bays),
                    default=view.now_s,
                )
                branch_ready[op.stage] = max(
                    branch_ready.get(op.stage, view.now_s), float(op.release_floor_s), float(frontier),
                )
            assembly = next(
                (op for op in view.operations if op.op_key == wagon.terminal_operation_key), None,
            )
            if assembly is None:
                raise ValueError(f"Physical wagon {wid} has no terminal assembly projection")
            returned = set()
            for component in ("bogie", "coupler", "brake_valve"):
                returns = [
                    leg for leg in wagon_legs if leg.component == component
                    and leg.phase in {"return", "nested_return"}
                ]
                stage_ops = [
                    op for op in view.operations if op.wagon_id == wid
                    and (op.stage == component or component == "bogie" and op.stage.startswith("bogie_")
                         or component == "bogie" and op.stage == "wheelset")
                ]
                if returns and not stage_ops and all(
                    any(row.leg_key == leg.leg_key for row in view.deliveries) for leg in returns
                ):
                    returned.add(component)
            critical = critical_by_wagon.get(wid, 0.0)
            wagon_dags[wid] = WagonResidualDag(
                wagon_id=wid,
                due_s=float(wagon.due_s),
                tardiness_weight=1.0,
                nested_blocks=True,
                final_assembly_rem_s=float(assembly.remaining_work_s),
                branch_rem_s=branch_rem,
                branch_returned=frozenset(returned),
                branch_ready_s=branch_ready,
                ref_urgency=causal_urgency(float(wagon.due_s) - view.now_s - critical),
            )
            for leg in view.transports:
                if leg.wagon_id != wid or leg.job_id is None:
                    continue
                job_id = leg.job_id
                stage = _stage_for_leg(leg)
                remaining = max((tail(child) for child in children.get(f"tr:{job_id}", ())), default=0.0)
                slack = float(wagon.due_s) - view.now_s - remaining
                destination_stage = _operation_stage_for_leg(leg)
                destination_ops = [
                    op for op in view.operations
                    if op.stage == destination_stage and op.facility == leg.destination
                ]
                active_count = sum(op.active for op in destination_ops)
                queued_count = sum(op.queued for op in destination_ops)
                capacity = int(view.bay_capacities.get(destination_stage, 1))
                dest_starving = queued_count == 0 and active_count < capacity
                if leg.phase == "outbound":
                    origin_stage = "disassembly"
                elif leg.phase == "nested_outbound":
                    origin_stage = "bogie_disassemble"
                elif leg.phase == "nested_return":
                    origin_stage = "wheelset"
                else:
                    origin_stage = "bogie_reassemble" if leg.component == "bogie" else leg.component
                origin_ops = [
                    op for op in view.operations
                    if op.stage == origin_stage and op.facility == leg.origin
                ]
                origin_pressure = min(1.0, (
                    sum(op.active for op in origin_ops) + sum(op.queued for op in origin_ops)
                ) / max(1, int(view.bay_capacities.get(origin_stage, 1))))
                last_kit = bool(leg.last_kit)
                job_contexts[job_id] = {
                    "component": leg.component, "phase": leg.phase, "wagon": wid,
                    "wagon_id": wid, "leg_key": leg.leg_key, "part_ids": tuple(leg.part_ids),
                    "released_s": leg.released_s, "due_s": leg.due_s,
                    "wagon_release_s": wagon.exogenous_release_s,
                    "sibling_branches": siblings,
                    "remaining_machine_path_s": remaining,
                    "downstream_bottleneck_slack_s": slack,
                    "downstream_queue_work_s": sum(
                        op.remaining_work_s for op in destination_ops if op.queued
                    ),
                    "tardiness_weight": 1.0,
                }
                job_meta[job_id] = {
                    "kind": "production", "is_asrs_replenish": False,
                    "wagon_id": wid, "stage_key": stage,
                    "leg_key": leg.leg_key, "part_ids": tuple(leg.part_ids),
                    "shared_keys": (f"dest:{leg.destination}", f"orig:{leg.origin}"),
                    "service_hold_s": 20.0, "remaining_s": remaining,
                    "weight": 1.0, "held_urgency": 0.0, "due_s": float(wagon.due_s),
                    "slack_s": slack, "job_age_s": max(0.0, view.now_s - float(leg.released_s)),
                    "critical": bool(remaining >= critical - 1e-6 or last_kit),
                    "last_kit": last_kit, "dest_starving": dest_starving,
                    "origin_pressure": origin_pressure,
                    "destination_active": active_count,
                    "destination_queued": queued_count,
                    "min_self_cost_s": 0.0,
                }
        return job_contexts, job_meta, wagon_dags


__all__ = (
    "PhysicalPolicyBridge",
    "PhysicalPolicyName",
    "SUPPORTED_PHYSICAL_POLICIES",
    "physical_decision_timing_contract",
)
