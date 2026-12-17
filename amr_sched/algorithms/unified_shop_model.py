"""Shared multi-step causal shop optimization domain for Stage G convergence.

Freezes one immutable CausalShopSnapshot, DecisionVector, ScheduleDecoder, and
UnifiedShopModel contract shared identically by UOK, equal-domain ALNS,
equal-domain CP-SAT, and counterfactual alignment verification.

Mathematical invariants (Astra Stage G red-team contract):
  1. Causal transport partition: T = T_locked U T_decision U T_future.
     Future unreleased legs use frozen epoch-level causal recourse durations
     (no speculative individual future AGV assignments).
  2. Orthogonal proposal vs acceptance separation: BMF-FJ Hall scarcity prices
     guide initializer/proposal scoring P(a,j) ONLY and never contaminate the
     unified lexicographic schedule objective F_shop = (N_3h, E_3h, T_w, C_max, D).
  3. Turnaround compliance N_3h / E_3h uses immutable exogenous wagon release
     time S_w (never optimizer-controlled admission time).
  4. Strict causal WMS hold allocation conserves replenishment units FIFO
     (never double-allocating a single replenishment to multiple held wagons).
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType
from typing import Any

from amr_sched.algorithms.action_marginal_value import build_route_intervals
from amr_sched.algorithms.bmf_fj import _hall_prices
from amr_sched.algorithms.incremental_shop_eval import (
    IncrementalShopEvaluator,
    LexObjective,
    ShopInstance,
    ShopOperation,
    ShopTrial,
)
from amr_sched.cvcr.commitment import TIER_UNCOMMITTED
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.unified_runtime.integrated_model import PROFILES

DEFAULT_TURNAROUND_LIMIT_S: float = 10800.0
DEFAULT_DEFER_PENALTY_S: float = 180.0
DEFAULT_UNLINKED_HOLD_S: float = 600.0


@dataclass(frozen=True)
class CausalTransportLeg:
    """One released transport leg in T_locked (in-flight) or T_decision (pending)."""

    job_id: int
    wagon_id: int | None
    component: str
    phase: str
    origin: str
    destination: str
    released_s: float
    due_s: float
    locked: bool = False
    assigned_agent: int | None = None
    remaining_delivery_s: float = 0.0
    remaining_total_s: float = 0.0
    eligible_agents: tuple[int, ...] = ()
    empty_time_by_agent: Mapping[int, float] = field(default_factory=dict)
    loaded_time_by_agent: Mapping[int, float] = field(default_factory=dict)
    dock_time_by_agent: Mapping[int, float] = field(default_factory=dict)
    route_intervals_by_agent: Mapping[int, tuple[tuple[str, float, float], ...]] = field(default_factory=dict)
    sku: str = ''
    subline: str = ''
    quantity: int = 1
    # Explicit physical pending tiers prevent an adapter from weakening commitments.
    commitment_tier: str = TIER_UNCOMMITTED


@dataclass(frozen=True)
class CausalBayOp:
    """One remaining or currently executing bay/subline operation on an active wagon."""

    op_key: str
    wagon_id: int
    stage: str
    duration_s: float
    compatible_bays: tuple[str, ...]
    predecessors: tuple[str, ...] = ()
    release_s: float = 0.0
    locked: bool = False
    locked_bay: str | None = None
    current_bay: str | None = None
    is_future_recourse: bool = False
    # Exact released transport job parents for identity-preserving physical adapters.
    # None retains legacy aggregate inference; an explicit tuple is authoritative.
    transport_dependencies: tuple[int, ...] | None = None


@dataclass(frozen=True)
class CausalWagon:
    """Immutable causal metadata for an active (released, unfinished) wagon."""

    wagon_id: int
    exogenous_release_s: float
    due_s: float
    tardiness_weight: float = 1.0
    turnaround_limit_s: float = DEFAULT_TURNAROUND_LIMIT_S
    terminal_predecessors: tuple[str, ...] = ()


@dataclass(frozen=True)
class WmsHoldRequest:
    """One active causal WMS stockout hold on an active wagon stage."""

    wagon_id: int
    stage: str
    sku: str
    subline: str
    hold_since_s: float = 0.0
    quantity: int = 1


@dataclass(frozen=True)
class WmsHoldAllocation:
    """Deterministic FIFO binding from a held wagon stage to one ASRS replenishment."""

    wagon_id: int
    stage: str
    sku: str
    replenish_job_id: int | None
    fallback_delay_s: float = 0.0


@dataclass(frozen=True)
class CausalShopSnapshot:
    """Immutable causal state extracted at one decision epoch."""

    now_s: float
    wagons: tuple[CausalWagon, ...]
    bay_ops: tuple[CausalBayOp, ...]
    bay_frontier_s: Mapping[str, float]
    locked_transports: tuple[CausalTransportLeg, ...]
    decision_transports: tuple[CausalTransportLeg, ...]
    agent_available_s: Mapping[int, float]
    agent_classes: Mapping[int, Any]
    inter_job_empty_s: Mapping[tuple[int, int, int], float]
    future_recourse_s: Mapping[tuple[str, str], float]
    wms_allocations: tuple[WmsHoldAllocation, ...]
    hall_prices: Mapping[tuple[int, str], float]
    repair_cone_wagons: frozenset[int] = frozenset()
    repair_cone_jobs: frozenset[int] = frozenset()
    process_topology_mode: str = 'nested_blocks'
    calendar_busy_until: Mapping[str, float] = field(default_factory=dict)
    calendar_bookings: Mapping[str, tuple[tuple[float, float], ...]] = field(default_factory=dict)
    # None retains native reconstruction; an explicit physical tuple is authoritative.
    dispatchable_agents: tuple[int, ...] | None = None


@dataclass(frozen=True)
class DecisionVector:
    """Executable decisions on the T_decision frontier and uncommitted bay queues."""

    transport_assignments: Mapping[int, int]  # job_id -> agent_id (subset if fleet scarce)
    transport_order: tuple[int, ...]          # ordering of assigned job_ids
    bay_assignments: Mapping[str, str]        # op_key -> bay_unit
    bay_queues: Mapping[str, tuple[str, ...]] # bay_unit -> ordered op_keys


@dataclass(frozen=True)
class ShopEvaluation:
    """Result of evaluating one DecisionVector through UnifiedShopModel."""

    feasible: bool
    lex_objective: LexObjective
    turnaround_violations: int
    turnaround_excess: float
    tardiness: float
    total_flow: float
    makespan: float
    deadhead: float
    dirty_count: int
    trial: ShopTrial | None = None


def compute_hall_scarcity_prices(
    now_s: float,
    decision_transports: Sequence[CausalTransportLeg],
    agent_classes: Mapping[int, Any],
    agent_available_s: Mapping[int, float],
    *,
    projected_legs: Sequence[tuple[str, float]] = (),
) -> tuple[dict[tuple[int, str], float], float]:
    """Compute non-nested Hall diversion pressures via bmf_fj._hall_prices.

    Includes both queued decision_transports and strictly causal projected_legs
    from currently active (already released) wagons so scarce heavy carriers are
    protected before imminent bogie releases materialize.
    """
    demand: dict[str, float] = {comp: 0.0 for comp in BRANCHES}
    for leg in decision_transports:
        if leg.component in BRANCHES:
            demand[leg.component] += 1.0
    for component, ready_s in projected_legs:
        if component in BRANCHES:
            weight = 0.55 * max(0.25, 1.0 - max(0.0, float(ready_s) - now_s) / 900.0)
            demand[component] += weight
    fleet = {
        aid: (vclass, float(agent_available_s.get(aid, now_s)))
        for aid, vclass in agent_classes.items()
    }
    if not fleet:
        return {}, 0.0
    return _hall_prices(now_s, demand, fleet)


def route_visit_intervals(
    step_resources: Sequence[tuple[float, float, Sequence[str]]],
    now_s: float,
    *,
    origin_key: str,
    dest_key: str,
    total_duration_s: float,
    bay_hold_s: float = 15.0,
) -> tuple[tuple[str, float, float], ...]:
    """Build route reservations without filling gaps between separate visits."""
    spans: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for enter, leave, resources in step_resources:
        for key in resources:
            spans[key].append((float(enter) - now_s, float(leave) - now_s))
    dock_intervals = build_route_intervals(
        (), now_s,
        origin_key=origin_key, dest_key=dest_key,
        total_duration_s=total_duration_s, bay_hold_s=bay_hold_s,
    )
    for key, enter, leave in dock_intervals:
        spans[key].append((enter, leave))

    visits: list[tuple[str, float, float]] = []
    for key in sorted(spans):
        merged: list[tuple[float, float]] = []
        for enter, leave in sorted(spans[key]):
            if merged and enter <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], leave))
            else:
                merged.append((enter, leave))
        visits.extend((key, enter, leave) for enter, leave in merged)
    return tuple(visits)


def first_unblocked_departure(
    available: float,
    visits: Sequence[tuple[str, float, float]],
    bookings: Mapping[str, Sequence[tuple[float, float]]],
) -> float:
    """Return the exact earliest departure whose visits avoid every booking."""
    t = float(available)
    forbidden: list[tuple[float, float]] = []
    for key, a, b in visits:
        if b <= a:
            continue
        for s, e in bookings.get(key, ()):
            if e <= s:
                continue
            if e - a > available:
                forbidden.append((s - b, e - a))

    for lower, upper in sorted(forbidden):
        if lower >= t - 1e-9:
            break
        if lower < t - 1e-9 and upper > t + 1e-9:
            t = upper
    return t


def compute_deconstructed_proposal_cost(
    physical_s: float,
    hall_price: float = 0.0,
    traffic_s: float = 0.0,
    *,
    gamma_hall: float = 0.0,
    gamma_traffic: float = 0.0,
) -> float:
    """Proposal-only score P(a,j) = t_phys + gamma_h*h_hall + gamma_c*r_traffic.

    Strictly separated from F_shop acceptance to prevent double-counting.
    """
    if not (isfinite(physical_s) and isfinite(hall_price) and isfinite(traffic_s)):
        raise ValueError('Non-finite proposal cost term')
    if physical_s < 0.0 or hall_price < 0.0 or gamma_hall < 0.0 or gamma_traffic < 0.0:
        raise ValueError('Negative physical/scarcity term or weight')
    return float(physical_s) + float(gamma_hall) * float(hall_price) + float(gamma_traffic) * float(traffic_s)


def allocate_wms_holds(
    holds: Sequence[WmsHoldRequest],
    replenish_legs: Sequence[CausalTransportLeg],
    *,
    unlinked_hold_s: float = DEFAULT_UNLINKED_HOLD_S,
) -> tuple[WmsHoldAllocation, ...]:
    """Deterministically allocate available ASRS replenishment units FIFO to holds.

    Strict inventory conservation: each unit of a released/in-flight replenishment
    can unblock at most one held wagon-stage requirement. Unmatched holds remain
    unlinked (replenish_job_id=None) with conservative residual delay.
    """
    if not holds:
        return ()
    ordered_holds = sorted(
        holds, key=lambda h: (h.hold_since_s, h.wagon_id, h.stage, h.sku)
    )
    # Build deterministic FIFO supply pool keyed by (sku, subline) and fallback ('', subline).
    remaining_qty: dict[int, int] = {}
    ordered_supply = sorted(
        (leg for leg in replenish_legs if leg.phase in {'asrs_replenish', 'asrs_consumable'}),
        key=lambda leg: (0 if leg.locked else 1, leg.released_s, leg.job_id),
    )
    for leg in ordered_supply:
        remaining_qty[leg.job_id] = max(1, int(leg.quantity))

    allocations: list[WmsHoldAllocation] = []
    for hold in ordered_holds:
        matched_job: int | None = None
        need = max(1, int(hold.quantity))
        # First pass: exact (sku, subline) match; second pass: subline-level match when sku is generic.
        for require_sku in (True, False):
            for leg in ordered_supply:
                if remaining_qty.get(leg.job_id, 0) < need:
                    continue
                if hold.subline and leg.subline and leg.subline != hold.subline:
                    continue
                if require_sku:
                    if hold.sku and leg.sku and leg.sku != hold.sku:
                        continue
                    if hold.sku and not leg.sku:
                        continue
                matched_job = leg.job_id
                remaining_qty[leg.job_id] -= need
                break
            if matched_job is not None:
                break
        allocations.append(
            WmsHoldAllocation(
                wagon_id=hold.wagon_id,
                stage=hold.stage,
                sku=hold.sku,
                replenish_job_id=matched_job,
                fallback_delay_s=0.0 if matched_job is not None else float(unlinked_hold_s),
            )
        )
    return tuple(allocations)


class UnifiedShopModel:
    """Shared deterministic schedule decoder and incremental evaluator over CausalShopSnapshot.

    Translates one CausalShopSnapshot into a ShopInstance on IncrementalShopEvaluator
    with exact transport partitioning (T_locked U T_decision U T_future), bay slot
    queues, kitting join completion nodes, and FIFO WMS hold precedences.
    """

    def __init__(
        self,
        snapshot: CausalShopSnapshot,
        *,
        gamma_hall_init: float = 0.0,
        defer_penalty_s: float = DEFAULT_DEFER_PENALTY_S,
    ) -> None:
        self.snapshot = snapshot
        self.gamma_hall_init = float(gamma_hall_init)
        self.defer_penalty_s = float(defer_penalty_s)
        self._decision_by_id = {leg.job_id: leg for leg in snapshot.decision_transports}
        self._locked_by_id = {leg.job_id: leg for leg in snapshot.locked_transports}
        self._bay_op_by_key = {op.op_key: op for op in snapshot.bay_ops}
        self._wms_by_wagon_stage = {
            (alloc.wagon_id, alloc.stage): alloc for alloc in snapshot.wms_allocations
        }

        self.instance, self._initial_queues, self.initial_decision = self._build_instance()
        self.evaluator = IncrementalShopEvaluator(self.instance, self._initial_queues)
        # Apply initial corridor-contention release overrides so incumbent matches exact packing.
        init_rel = self._compute_corridor_release_overrides(self.initial_decision)
        if init_rel:
            t_init = self.evaluator.evaluate({}, release_overrides=init_rel)
            if t_init is not None:
                self.evaluator.commit(t_init)

    def _build_instance(self) -> tuple[ShopInstance, dict[str, list[str]], DecisionVector]:
        snap = self.snapshot
        now = float(snap.now_s)
        operations: list[ShopOperation] = []
        queues: dict[str, list[str]] = {}
        durations: dict[tuple[str, str], float] = {}
        deadhead: dict[tuple[str, str, str | None], float] = {}
        unit_available: dict[str, float] = {}

        # 1. Bay unit availability frontiers (currently occupied slots are immutable timing floors).
        all_bay_units: set[str] = set(snap.bay_frontier_s.keys())
        for op in snap.bay_ops:
            all_bay_units.update(op.compatible_bays)
        for unit in sorted(all_bay_units):
            unit_available[unit] = max(now, float(snap.bay_frontier_s.get(unit, now)))
            queues.setdefault(unit, [])

        # 2. Agent availability frontiers.
        all_agents = sorted(snap.agent_available_s.keys())
        for aid in all_agents:
            u = f'agv:{aid}'
            unit_available[u] = max(now, float(snap.agent_available_s[aid]))
            queues.setdefault(u, [])

        # 3. Locked in-flight transport legs (T_locked).
        locked_tr_keys: dict[int, str] = {}
        for leg in sorted(snap.locked_transports, key=lambda item: item.job_id):
            key = f'tr_locked:{leg.job_id}'
            locked_tr_keys[leg.job_id] = key
            unit = f'locked_tr:{leg.job_id}'
            unit_available[unit] = now
            operations.append(
                ShopOperation(
                    key=key,
                    duration=max(0.0, float(leg.remaining_delivery_s)),
                    units=(unit,),
                    predecessors=(),
                    release=now,
                    locked=True,
                )
            )
            queues[unit] = [key]

        # 4. Pending executable transport jobs (T_decision).
        # Every decision job can be assigned to any eligible AGV OR deferred to its
        # explicit deferral recourse unit (only used when fleet scarcity leaves a job unmatched).
        decision_tr_keys: dict[int, str] = {}
        for leg in sorted(snap.decision_transports, key=lambda item: item.job_id):
            key = f'tr:{leg.job_id}'
            decision_tr_keys[leg.job_id] = key
            defer_unit = f'defer_tr:{leg.job_id}'
            unit_available[defer_unit] = now
            queues.setdefault(defer_unit, [])
            eligible_units = [f'agv:{aid}' for aid in leg.eligible_agents if aid in snap.agent_available_s]
            units = tuple((*eligible_units, defer_unit))
            # Nominal loaded+dock duration fallback for defer unit: min eligible physical + defer penalty.
            phys_vals = [
                float(leg.empty_time_by_agent.get(aid, 0.0))
                + float(leg.loaded_time_by_agent.get(aid, 0.0))
                + 2.0 * float(leg.dock_time_by_agent.get(aid, 0.0))
                for aid in leg.eligible_agents
                if aid in snap.agent_available_s
            ]
            min_phys = min(phys_vals) if phys_vals else 60.0
            durations[(key, defer_unit)] = min_phys + self.defer_penalty_s
            for aid in leg.eligible_agents:
                if aid not in snap.agent_available_s:
                    continue
                u = f'agv:{aid}'
                loaded_s = max(0.0, float(leg.loaded_time_by_agent.get(aid, 0.0)))
                dock_s = max(0.0, float(leg.dock_time_by_agent.get(aid, 0.0)))
                empty_home_s = max(0.0, float(leg.empty_time_by_agent.get(aid, 0.0)))
                durations[(key, u)] = loaded_s + 2.0 * dock_s
                deadhead[(key, u, None)] = empty_home_s
            operations.append(
                ShopOperation(
                    key=key,
                    duration=min_phys,
                    units=units,
                    predecessors=(),
                    release=now,
                    locked=False,
                )
            )

        # Sequence-dependent inter-job empty deadhead on shared AGV units.
        for (aid, prev_jid, next_jid), empty_s in snap.inter_job_empty_s.items():
            if prev_jid in decision_tr_keys and next_jid in decision_tr_keys:
                u = f'agv:{aid}'
                next_leg = self._decision_by_id[next_jid]
                if aid in next_leg.eligible_agents and aid in snap.agent_available_s:
                    deadhead[(decision_tr_keys[next_jid], u, decision_tr_keys[prev_jid])] = max(0.0, float(empty_s))

        # Map transport job keys onto downstream bay operations they feed.
        tr_by_wagon_stage_phase: dict[tuple[int, str, str], str] = {}
        for leg in snap.locked_transports:
            if leg.wagon_id is not None:
                tr_by_wagon_stage_phase[(leg.wagon_id, leg.component, leg.phase)] = locked_tr_keys[leg.job_id]
        for leg in snap.decision_transports:
            if leg.wagon_id is not None:
                tr_by_wagon_stage_phase[(leg.wagon_id, leg.component, leg.phase)] = decision_tr_keys[leg.job_id]

        # 5. Bay operations and future causal recourse operations (T_future).
        known_op_keys = {op.op_key for op in snap.bay_ops}
        bay_op_map: dict[str, CausalBayOp] = {op.op_key: op for op in snap.bay_ops}
        for op in snap.bay_ops:
            preds = [p for p in op.predecessors if p in known_op_keys or p in locked_tr_keys.values() or p in decision_tr_keys.values()]
            # Attach active WMS hold replenishment predecessor if allocated.
            wms_alloc = self._wms_by_wagon_stage.get((op.wagon_id, op.stage))
            release_floor = max(now, float(op.release_s))
            if wms_alloc is not None:
                if wms_alloc.replenish_job_id is not None:
                    rkey = locked_tr_keys.get(wms_alloc.replenish_job_id) or decision_tr_keys.get(wms_alloc.replenish_job_id)
                    if rkey is not None and rkey not in preds:
                        preds.append(rkey)
                else:
                    release_floor = max(release_floor, now + float(wms_alloc.fallback_delay_s))

            # Explicit serial-aware dependencies are authoritative, including on future
            # recourse nodes. None alone selects the historical aggregate inference.
            if op.transport_dependencies is not None:
                for job_id in op.transport_dependencies:
                    tkey = locked_tr_keys.get(job_id) or decision_tr_keys.get(job_id)
                    if tkey is None:
                        raise ValueError(f'Unknown transport dependency {job_id} for {op.op_key}')
                    if tkey not in preds:
                        preds.append(tkey)
            elif not op.is_future_recourse:
                # Attach released transport predecessor feeding this bay operation if present.
                if op.stage == 'bogie_disassemble' or op.stage == 'bogie':
                    tkey = tr_by_wagon_stage_phase.get((op.wagon_id, 'bogie', 'outbound'))
                    if tkey and tkey not in preds:
                        preds.append(tkey)
                elif op.stage == 'wheelset':
                    tkey = (
                        tr_by_wagon_stage_phase.get((op.wagon_id, 'wheelset', 'nested_outbound'))
                        or tr_by_wagon_stage_phase.get((op.wagon_id, 'wheelset', 'outbound'))
                    )
                    if tkey and tkey not in preds:
                        preds.append(tkey)
                elif op.stage == 'bogie_reassemble':
                    tkey = tr_by_wagon_stage_phase.get((op.wagon_id, 'wheelset', 'nested_return'))
                    if tkey and tkey not in preds:
                        preds.append(tkey)
                elif op.stage in {'coupler', 'brake_valve'}:
                    tkey = tr_by_wagon_stage_phase.get((op.wagon_id, op.stage, 'outbound'))
                    if tkey and tkey not in preds:
                        preds.append(tkey)
                elif op.stage == 'assembly':
                    for comp in ('bogie', 'wheelset', 'coupler', 'brake_valve'):
                        tkey = tr_by_wagon_stage_phase.get((op.wagon_id, comp, 'return'))
                        if tkey and tkey not in preds:
                            preds.append(tkey)

            # Deduplicate predecessors while preserving deterministic order.
            dedup_preds = tuple(dict.fromkeys(preds))
            if op.is_future_recourse:
                u = f'recourse:{op.op_key}'
                unit_available[u] = now
                queues[u] = [op.op_key]
                units = (u,)
            else:
                units = op.compatible_bays
            operations.append(
                ShopOperation(
                    key=op.op_key,
                    duration=max(0.0, float(op.duration_s)),
                    units=units,
                    predecessors=dedup_preds,
                    release=release_floor,
                    locked=bool(op.locked),
                )
            )

        # 6. Terminal completion join nodes for every active wagon (immutable exogenous S_w!).
        for wagon in snap.wagons:
            ckey = f'completion:w:{wagon.wagon_id}'
            cunit = f'join:w:{wagon.wagon_id}'
            unit_available[cunit] = now
            queues[cunit] = [ckey]
            tpreds = [p for p in wagon.terminal_predecessors if p in bay_op_map or p in locked_tr_keys.values() or p in decision_tr_keys.values()]
            operations.append(
                ShopOperation(
                    key=ckey,
                    duration=0.0,
                    units=(cunit,),
                    predecessors=tuple(dict.fromkeys(tpreds)),
                    release=now,
                    due=float(wagon.due_s),
                    weight=max(0.0, float(wagon.tardiness_weight)),
                    locked=False,
                    release_origin=float(wagon.exogenous_release_s),
                    turnaround_limit_s=float(wagon.turnaround_limit_s),
                )
            )

        # 7. Construct greedy feasible initial queues:
        #    - Bay ops: locked ops first on locked_bay, then uncommitted ops ordered by
        #      causal critical-path slack (due_s - downstream_remaining_work_s, matching
        #      dual_critical_path!) so joint bay+transport search starts from the exact
        #      same strong bay baseline as H0 and can only improve upon it.
        bay_load = dict(unit_available)
        wagon_due = {w.wagon_id: w.due_s for w in snap.wagons}
        op_by_k = {o.key: o for o in operations}
        children_map: dict[str, list[str]] = defaultdict(list)
        for o in operations:
            for p in o.predecessors:
                children_map[p].append(o.key)
        rem_tail_cache: dict[str, float] = {}

        def _rem_tail(k: str) -> float:
            if k in rem_tail_cache:
                return rem_tail_cache[k]
            o = op_by_k.get(k)
            if o is None:
                return 0.0
            child_max = max((_rem_tail(c) for c in children_map.get(k, ())), default=0.0)
            val = float(o.duration) + child_max
            rem_tail_cache[k] = val
            return val

        bay_assignments: dict[str, str] = {}
        locked_bay_ops = [op for op in snap.bay_ops if not op.is_future_recourse and op.locked]
        free_bay_ops = [op for op in snap.bay_ops if not op.is_future_recourse and not op.locked]
        for op in sorted(locked_bay_ops, key=lambda o: (o.release_s, o.op_key)):
            unit = op.locked_bay if (op.locked_bay and op.locked_bay in op.compatible_bays) else op.compatible_bays[0]
            queues[unit].append(op.op_key)
            bay_load[unit] = max(bay_load.get(unit, now), op.release_s) + op.duration_s
            bay_assignments[op.op_key] = unit
        for op in sorted(
            free_bay_ops,
            key=lambda o: (
                wagon_due.get(o.wagon_id, float('inf')) - _rem_tail(o.op_key),
                wagon_due.get(o.wagon_id, float('inf')),
                o.wagon_id,
                o.op_key,
            ),
        ):
            if op.current_bay and op.current_bay in op.compatible_bays:
                unit = op.current_bay
            else:
                unit = min(op.compatible_bays, key=lambda u: (bay_load.get(u, now), u))
            queues[unit].append(op.op_key)
            bay_load[unit] = max(bay_load.get(unit, now), op.release_s) + op.duration_s
            bay_assignments[op.op_key] = unit

        #    - Decision transports: greedy deconstructed proposal P(a,j) = t_phys + gamma_hall * h_hall
        #      prioritizing stockout-unblocking ASRS replenishments and critical-path slack first!
        replenish_eff_due: dict[int, float] = {}
        for alloc in snap.wms_allocations:
            if alloc.replenish_job_id is not None:
                wd = wagon_due.get(alloc.wagon_id, float('inf'))
                # Stockout holds block an entire downstream subline: boost ahead of non-held legs.
                eff_d = wd - 3600.0
                prev_d = replenish_eff_due.get(alloc.replenish_job_id, float('inf'))
                if eff_d < prev_d:
                    replenish_eff_due[alloc.replenish_job_id] = eff_d

        def _leg_priority_key(leg: CausalTransportLeg) -> tuple[float, float, int]:
            if leg.job_id in replenish_eff_due:
                return (replenish_eff_due[leg.job_id], leg.released_s, leg.job_id)
            if leg.phase == 'asrs_replenish':
                return (now - 1800.0, leg.released_s, leg.job_id)
            tkey = decision_tr_keys[leg.job_id]
            wd = wagon_due.get(leg.wagon_id, leg.due_s) if leg.wagon_id is not None else leg.due_s
            slack = wd - _rem_tail(tkey)
            return (slack, leg.released_s, leg.job_id)

        agent_used: set[int] = set()
        tr_assign: dict[int, int] = {}
        tr_order: list[int] = []
        ordered_legs = sorted(snap.decision_transports, key=_leg_priority_key)
        for leg in ordered_legs:
            key = decision_tr_keys[leg.job_id]
            candidates = [aid for aid in leg.eligible_agents if aid in snap.agent_available_s]
            unused = [aid for aid in candidates if aid not in agent_used]
            pool = unused if unused else candidates
            if pool:
                best_aid = min(
                    pool,
                    key=lambda aid: (
                        compute_deconstructed_proposal_cost(
                            float(leg.empty_time_by_agent.get(aid, 0.0))
                            + float(leg.loaded_time_by_agent.get(aid, 0.0))
                            + 2.0 * float(leg.dock_time_by_agent.get(aid, 0.0)),
                            float(snap.hall_prices.get((aid, leg.component), 0.0)),
                            gamma_hall=self.gamma_hall_init,
                        ),
                        float(snap.agent_available_s.get(aid, now)),
                        aid,
                    ),
                )
                queues[f'agv:{best_aid}'].append(key)
                agent_used.add(best_aid)
                tr_assign[leg.job_id] = best_aid
                tr_order.append(leg.job_id)
            else:
                queues[f'defer_tr:{leg.job_id}'].append(key)

        referenced_units = {u for op in operations for u in op.units}
        unit_available = {u: v for u, v in unit_available.items() if u in referenced_units}
        queues = {u: q for u, q in queues.items() if u in referenced_units}

        instance = ShopInstance(
            operations=tuple(operations),
            weights=(1.0, 3.0, 0.1),
            deadhead=deadhead,
            durations=durations,
            unit_available=unit_available,
        )
        bay_queues = {
            u: tuple(queues[u]) for u in sorted(all_bay_units) if u in referenced_units
        }
        init_dec = DecisionVector(
            transport_assignments=MappingProxyType(tr_assign),
            transport_order=tuple(tr_order),
            bay_assignments=MappingProxyType(bay_assignments),
            bay_queues=MappingProxyType(bay_queues),
        )
        return instance, queues, init_dec

    def decision_to_queues(self, decision: DecisionVector) -> dict[str, tuple[str, ...]]:
        """Decode a DecisionVector into full IncrementalShopEvaluator resource queues."""
        queues: dict[str, list[str]] = {u: list(q) for u, q in self.evaluator.queues.items()}
        # Clear mutable bay units and AGV/defer units, then populate from DecisionVector.
        for u in decision.bay_queues:
            if u not in queues:
                raise ValueError(f'Unknown bay unit: {u}')
            queues[u] = list(decision.bay_queues[u])
        for aid in self.snapshot.agent_available_s:
            u = f'agv:{aid}'
            if u in queues:
                queues[u] = []
        for leg in self.snapshot.decision_transports:
            u = f'defer_tr:{leg.job_id}'
            if u in queues:
                queues[u] = []

        assigned_seen: set[int] = set()
        for jid in decision.transport_order:
            if jid not in decision.transport_assignments:
                continue
            aid = decision.transport_assignments[jid]
            if jid not in self._decision_by_id:
                raise ValueError(f'Unknown decision transport job_id: {jid}')
            leg = self._decision_by_id[jid]
            if aid not in leg.eligible_agents:
                raise ValueError(f'Ineligible agent {aid} for job {jid}')
            queues[f'agv:{aid}'].append(f'tr:{jid}')
            assigned_seen.add(jid)
        for jid, aid in sorted(decision.transport_assignments.items()):
            if jid in assigned_seen:
                continue
            leg = self._decision_by_id[jid]
            if aid not in leg.eligible_agents:
                raise ValueError(f'Ineligible agent {aid} for job {jid}')
            queues[f'agv:{aid}'].append(f'tr:{jid}')
            assigned_seen.add(jid)
        for leg in self.snapshot.decision_transports:
            if leg.job_id not in assigned_seen:
                queues[f'defer_tr:{leg.job_id}'].append(f'tr:{leg.job_id}')
        return {u: tuple(q) for u, q in queues.items()}

    def _compute_corridor_release_overrides(self, decision: DecisionVector) -> dict[str, float]:
        """Compute exact corridor/dock reservation departure delays for decision.transport_order.

        Packs route_intervals sequentially in transport_order against exact live
        calendar_bookings intervals (preserving free gaps instead of collapsing to
        max_end) so overlapping shared corridors and dock pads induce exact
        departure wait shifts on downstream T_decision nodes.
        """
        now = float(self.snapshot.now_s)
        resource_intervals: dict[str, list[tuple[float, float]]] = {}
        if self.snapshot.calendar_bookings:
            for rkey, ivs in self.snapshot.calendar_bookings.items():
                resource_intervals[rkey] = list(ivs)
        else:
            for rkey, end_t in self.snapshot.calendar_busy_until.items():
                if end_t > now:
                    resource_intervals[rkey] = [(now, float(end_t))]
        overrides: dict[str, float] = {}
        ordered_jids = list(decision.transport_order)
        seen = set(ordered_jids)
        for jid in sorted(decision.transport_assignments):
            if jid not in seen:
                ordered_jids.append(jid)
                seen.add(jid)
        for jid in ordered_jids:
            aid = decision.transport_assignments.get(jid)
            if aid is None:
                continue
            leg = self._decision_by_id.get(jid)
            if leg is None:
                continue
            ivs = leg.route_intervals_by_agent.get(aid)
            if not ivs:
                continue
            avail = max(now, float(self.snapshot.agent_available_s.get(aid, now)))
            delay = 0.0
            # Iteratively advance delay past any overlapping booked interval until conflict-free.
            for _ in range(32):
                bumped = False
                for res_key, rel_start, rel_end in ivs:
                    booked = resource_intervals.get(res_key)
                    if not booked:
                        continue
                    s_cand = avail + delay + rel_start
                    e_cand = avail + delay + rel_end
                    for bs, be in booked:
                        if s_cand < be - 1e-9 and e_cand > bs + 1e-9:
                            need = be - (avail + rel_start)
                            if need > delay + 1e-9:
                                delay = need
                                bumped = True
                if not bumped:
                    break
            else:
                delay = first_unblocked_departure(avail, ivs, resource_intervals) - avail
            depart = avail + delay
            for res_key, rel_start, rel_end in ivs:
                resource_intervals.setdefault(res_key, []).append((depart + rel_start, depart + rel_end))
            if delay > 1e-9:
                empty_s = max(0.0, float(leg.empty_time_by_agent.get(aid, 0.0)))
                overrides[f'tr:{jid}'] = depart + empty_s
        return overrides

    def evaluate_decision(self, decision: DecisionVector) -> ShopEvaluation:
        """Evaluate a DecisionVector incrementally via IncrementalShopEvaluator."""
        try:
            queues = self.decision_to_queues(decision)
            rel_ov = self._compute_corridor_release_overrides(decision)
            trial = self.evaluator.evaluate(queues, release_overrides=rel_ov)
        except ValueError:
            return ShopEvaluation(
                feasible=False,
                lex_objective=(10**9, float('inf'), float('inf'), float('inf'), float('inf'), float('inf')),
                turnaround_violations=10**9,
                turnaround_excess=float('inf'),
                tardiness=float('inf'),
                total_flow=float('inf'),
                makespan=float('inf'),
                deadhead=float('inf'),
                dirty_count=0,
                trial=None,
            )
        if trial is None:
            return ShopEvaluation(
                feasible=False,
                lex_objective=(10**9, float('inf'), float('inf'), float('inf'), float('inf'), float('inf')),
                turnaround_violations=10**9,
                turnaround_excess=float('inf'),
                tardiness=float('inf'),
                total_flow=float('inf'),
                makespan=float('inf'),
                deadhead=float('inf'),
                dirty_count=0,
                trial=None,
            )
        return ShopEvaluation(
            feasible=True,
            lex_objective=trial.lex_objective,
            turnaround_violations=trial.turnaround_violations,
            turnaround_excess=trial.turnaround_excess,
            tardiness=trial.tardiness,
            total_flow=trial.total_flow,
            makespan=trial.makespan,
            deadhead=trial.deadhead,
            dirty_count=trial.dirty_count,
            trial=trial,
        )

    def full_evaluate_reference(self, decision: DecisionVector) -> ShopEvaluation:
        """Independently evaluate a DecisionVector from scratch for parity auditing."""
        try:
            queues = self.decision_to_queues(decision)
            rel_ov = self._compute_corridor_release_overrides(decision)
            trial = self.evaluator.full_recompute_reference(queues, release_overrides=rel_ov)
        except ValueError:
            return ShopEvaluation(
                feasible=False,
                lex_objective=(10**9, float('inf'), float('inf'), float('inf'), float('inf'), float('inf')),
                turnaround_violations=10**9,
                turnaround_excess=float('inf'),
                tardiness=float('inf'),
                total_flow=float('inf'),
                makespan=float('inf'),
                deadhead=float('inf'),
                dirty_count=0,
                trial=None,
            )
        if trial is None:
            return ShopEvaluation(
                feasible=False,
                lex_objective=(10**9, float('inf'), float('inf'), float('inf'), float('inf'), float('inf')),
                turnaround_violations=10**9,
                turnaround_excess=float('inf'),
                tardiness=float('inf'),
                total_flow=float('inf'),
                makespan=float('inf'),
                deadhead=float('inf'),
                dirty_count=0,
                trial=None,
            )
        return ShopEvaluation(
            feasible=True,
            lex_objective=trial.lex_objective,
            turnaround_violations=trial.turnaround_violations,
            turnaround_excess=trial.turnaround_excess,
            tardiness=trial.tardiness,
            total_flow=trial.total_flow,
            makespan=trial.makespan,
            deadhead=trial.deadhead,
            dirty_count=trial.dirty_count,
            trial=trial,
        )

    def current_evaluation(self) -> ShopEvaluation:
        ev = self.evaluator
        return ShopEvaluation(
            feasible=True,
            lex_objective=ev.lex_objective,
            turnaround_violations=ev.turnaround_violations,
            turnaround_excess=ev.turnaround_excess,
            tardiness=ev.tardiness,
            total_flow=ev.total_flow,
            makespan=ev.makespan,
            deadhead=ev.deadhead,
            dirty_count=ev.dirty_count,
            trial=None,
        )


def _agent_remaining_times(agent: Any) -> tuple[float, float]:
    """Return (remaining_delivery_s, remaining_total_s) for an in-flight agent."""
    steps = getattr(agent, 'steps', ()) or ()
    idx = max(0, int(getattr(agent, 'index', -1)) + 1)
    if not steps or idx >= len(steps):
        return 0.0, 0.0
    total = 0.0
    delivery: float | None = None
    for step in steps[idx:]:
        total += float(step.seconds)
        if getattr(step, 'milestone', '') == 'delivered' and delivery is None:
            delivery = total
    return (total if delivery is None else delivery), total


def _cached_travel_s(
    engine: Any,
    cache: dict[tuple[str, str, str, str], float],
    vehicle: Any,
    src: str,
    dst: str,
    *,
    state: str = 'empty',
) -> float:
    if src == dst:
        return 0.0
    key = (vehicle.name, src, dst, state)
    val = cache.get(key)
    if val is not None:
        return val
    router = engine.router
    dist_fn = getattr(router, 'distance', None)
    if dist_fn is not None:
        d = dist_fn(vehicle, src, dst, state=state)
        if d is not None:
            val = float(d)
            cache[key] = val
            return val
    path = router.path(vehicle, src, dst)
    if not path:
        val = 0.0
    else:
        arc_time = getattr(router, 'arc_time', None)
        if arc_time is not None:
            val = float(sum(float(arc_time(vehicle, arc)) for arc in path))
        else:
            val = float(
                sum(
                    float(arc.length_m)
                    / max(0.1, min(float(vehicle.speed_mps), float(getattr(arc, 'speed_limit_mps', vehicle.speed_mps))))
                    for arc in path
                )
            )
    cache[key] = val
    return val


def extract_causal_shop_snapshot(
    engine: Any,
    *,
    turnaround_limit_s: float = DEFAULT_TURNAROUND_LIMIT_S,
    unlinked_hold_s: float = DEFAULT_UNLINKED_HOLD_S,
    dispatchable_agents: Sequence[Any] | None = None,
    decision_jobs: Sequence[Any] | None = None,
    blocked_job_ids: set[int] | frozenset[int] | None = None,
    preserve_route_visits: bool = False,
) -> CausalShopSnapshot:
    """Extract a strictly causal CausalShopSnapshot from a live RFMarsEngine.

    Strictly forbids reading future unannounced wagons (release_s > engine.now)
    or unrevealed rework flags. Scales cleanly from 5 to 200 AGVs using vehicle-class
    cached shortest-path estimates (no fleet-size model discontinuity).
    """
    now = float(engine.now)
    travel_cache: dict[tuple[str, str, str, str], float] = {}
    interval_cache: dict[tuple[str, str, str, str], tuple[tuple[str, float, float], ...]] = {}
    interval_builder = route_visit_intervals if preserve_route_visits else build_route_intervals
    nested = (getattr(engine, 'process_topology_mode', 'nested_blocks') == 'nested_blocks')

    # 1. Bay units & occupied slot frontiers.
    bay_frontier_s: dict[str, float] = {}
    stage_units: dict[str, tuple[str, ...]] = {}
    facilities = engine.topology.facilities
    bay_caps = getattr(engine, '_bay_capacities', {})
    aliases = getattr(engine, '_bogie_bay_aliases', {})
    announced = getattr(engine, '_announced_slot_ends', {})
    bay_outages = getattr(engine, '_bay_outages', set())

    stages_needed = (
        ('disassembly', 'bogie_disassemble', 'bogie_core', 'bogie_reassemble', 'wheelset', 'coupler', 'brake_valve', 'assembly')
        if nested else
        ('disassembly', 'bogie', 'wheelset', 'coupler', 'brake_valve', 'assembly')
    )
    for st in stages_needed:
        fac_key = aliases.get(st, st)
        docks = tuple(facilities.get(fac_key, ()))
        cap = max(1, int(bay_caps.get(st, bay_caps.get(fac_key, 1))))
        units: list[str] = []
        for dock in docks:
            if (st, dock) in bay_outages or (fac_key, dock) in bay_outages:
                continue
            for slot_idx in range(cap):
                u = f'bay:{st}:{dock}#s{slot_idx}'
                units.append(u)
                end_s = max(
                    float(announced.get((st, dock, slot_idx), now)),
                    float(announced.get((fac_key, dock, slot_idx), now)),
                )
                bay_frontier_s[u] = max(now, end_s)
        if not units:
            # Fallback if all bays are currently in outage: retain nominal dock so model stays well-formed.
            for dock in docks or (fac_key,):
                u = f'bay:{st}:{dock}#s0'
                units.append(u)
                bay_frontier_s[u] = now + 300.0
        stage_units[st] = tuple(units)

    # 2. Agents & in-flight locked transports (T_locked).
    agent_available_s: dict[int, float] = {}
    agent_classes: dict[int, Any] = {}
    locked_transports: list[CausalTransportLeg] = []
    asrs_meta_map = getattr(engine, '_asrs_job_meta', {})
    for agent in engine.agents:
        agent_classes[agent.id] = agent.vehicle
        if agent.job is not None:
            rem_del, rem_tot = _agent_remaining_times(agent)
            agent_available_s[agent.id] = now + rem_tot
            j = agent.job
            am = asrs_meta_map.get(j.id, {})
            locked_transports.append(
                CausalTransportLeg(
                    job_id=j.id,
                    wagon_id=j.wagon,
                    component=j.component,
                    phase=j.phase,
                    origin=j.origin,
                    destination=j.destination,
                    released_s=float(j.released_s),
                    due_s=float(j.due_s),
                    locked=True,
                    assigned_agent=agent.id,
                    remaining_delivery_s=rem_del,
                    remaining_total_s=rem_tot,
                    sku=str(am.get('sku', '')),
                    subline=str(am.get('subline', aliases.get(j.component, j.component))),
                    quantity=max(1, int(am.get('qty', 1))),
                )
            )
        else:
            agent_available_s[agent.id] = now

    # 3. Pending uncommitted transport jobs (T_decision).
    # Restrict eligible_agents to dispatchable idle agents when provided so the
    # optimizer only assigns physically available carriers on the executable frontier.
    cand_agents = list(dispatchable_agents) if dispatchable_agents is not None else [a for a in engine.agents if a.job is None]
    if not cand_agents:
        cand_agents = list(engine.agents)
    blocked_set = set(blocked_job_ids) if blocked_job_ids else set()
    if decision_jobs is not None:
        pending_iter = [j for j in decision_jobs if j.id not in blocked_set]
    else:
        pending_iter = [engine.pending[jid] for jid in sorted(engine.pending) if jid not in blocked_set]

    decision_transports: list[CausalTransportLeg] = []
    for j in pending_iter:
        jid = j.id
        tier = engine.commitment_guard.job_tier(engine, j)
        am = asrs_meta_map.get(jid, {})
        payload = PAYLOAD_UNITS.get(j.component, 1)
        eligible: list[int] = []
        empty_map: dict[int, float] = {}
        loaded_map: dict[int, float] = {}
        dock_map: dict[int, float] = {}
        intervals_map: dict[int, tuple[tuple[str, float, float], ...]] = {}
        for agent in cand_agents:
            if not agent.vehicle.permits(j.component, payload):
                continue
            eligible.append(agent.id)
            e_s = _cached_travel_s(engine, travel_cache, agent.vehicle, agent.home, j.origin, state='empty')
            l_s = _cached_travel_s(engine, travel_cache, agent.vehicle, j.origin, j.destination, state='loaded')
            empty_map[agent.id] = e_s
            loaded_map[agent.id] = l_s
            dock_map[agent.id] = float(agent.vehicle.dock_s)
            # Build exact corridor/dock reservation intervals using cached step resources.
            iv_key = (agent.vehicle.name, agent.home, j.origin, j.destination)
            ivs = interval_cache.get(iv_key)
            if ivs is None:
                phys_s = max(1.0, e_s + l_s + 2.0 * float(agent.vehicle.dock_s))
                steps = engine._route(agent, j) if hasattr(engine, '_route') else None
                if steps and hasattr(engine, '_unified_step_resources'):
                    step_res = engine._unified_step_resources(steps, now)
                    ivs = interval_builder(
                        step_res, now,
                        origin_key=f'orig:{j.origin}', dest_key=f'dest:{j.destination}',
                        total_duration_s=phys_s, bay_hold_s=15.0,
                    )
                else:
                    ivs = (
                        (f'orig:{j.origin}', max(0.0, e_s), max(0.0, e_s) + 15.0),
                        (f'dest:{j.destination}', max(0.0, phys_s - 15.0), phys_s),
                    )
                interval_cache[iv_key] = ivs
            intervals_map[agent.id] = ivs
        decision_transports.append(
            CausalTransportLeg(
                job_id=jid,
                wagon_id=j.wagon,
                component=j.component,
                phase=j.phase,
                origin=j.origin,
                destination=j.destination,
                released_s=float(j.released_s),
                due_s=float(j.due_s),
                locked=(tier != TIER_UNCOMMITTED),
                assigned_agent=None,
                eligible_agents=tuple(eligible),
                empty_time_by_agent=MappingProxyType(empty_map),
                loaded_time_by_agent=MappingProxyType(loaded_map),
                dock_time_by_agent=MappingProxyType(dock_map),
                route_intervals_by_agent=MappingProxyType(intervals_map),
                sku=str(am.get('sku', '')),
                subline=str(am.get('subline', aliases.get(j.component, j.component))),
                quantity=max(1, int(am.get('qty', 1))),
            )
        )

    # Inter-job sequence-dependent empty travel times between pairs of decision jobs.
    inter_job_empty_s: dict[tuple[int, int, int], float] = {}
    if len(decision_transports) >= 2:
        for leg_a in decision_transports:
            for leg_b in decision_transports:
                if leg_a.job_id == leg_b.job_id:
                    continue
                common = set(leg_a.eligible_agents).intersection(leg_b.eligible_agents)
                for aid in common:
                    v = agent_classes[aid]
                    inter_job_empty_s[(aid, leg_a.job_id, leg_b.job_id)] = _cached_travel_s(
                        engine, travel_cache, v, leg_a.destination, leg_b.origin, state='empty'
                    )

    # 4. Frozen epoch-level causal recourse duration p_hat for future unreleased legs (T_future).
    # Estimated purely from class-average physical transit + nominal dock + observed causal wait.
    recent_waits = getattr(engine, '_guard_waits_s', ())
    q_hat = min(180.0, sum(recent_waits[-16:]) / len(recent_waits[-16:])) if recent_waits else 15.0
    future_recourse_s: dict[tuple[str, str], float] = {}
    for comp in BRANCHES:
        payload = PAYLOAD_UNITS.get(comp, 1)
        capable = [v for v in {a.vehicle for a in engine.agents} if v.permits(comp, payload)]
        rep_v = min(capable, key=lambda v: v.name) if capable else engine.agents[0].vehicle
        main_dock = facilities['disassembly'][0]
        asm_dock = facilities['assembly'][0]
        comp_dock = facilities[comp][0]
        bogie_dock = facilities['bogie'][0]
        for phase, src, dst in (
            ('outbound', main_dock, comp_dock),
            ('return', comp_dock, asm_dock),
            ('nested_outbound', bogie_dock, comp_dock),
            ('nested_return', comp_dock, bogie_dock),
        ):
            l_s = _cached_travel_s(engine, travel_cache, rep_v, src, dst, state='loaded')
            e_hat = 0.5 * l_s
            future_recourse_s[(comp, phase)] = l_s + 2.0 * float(rep_v.dock_s) + e_hat + q_hat

    # 5. Strict causal WMS hold FIFO allocation.
    hold_reqs: list[WmsHoldRequest] = []
    for hold_key, (stage, _bay, wagon) in sorted(getattr(engine, '_material_held_wagons', {}).items()):
        if wagon.spec.release_s > now or wagon.completed_s is not None:
            continue
        sku = str(hold_key[-1]) if isinstance(hold_key, tuple) and hold_key else ''
        sub = aliases.get(stage, stage)
        hold_reqs.append(
            WmsHoldRequest(
                wagon_id=wagon.spec.id,
                stage=stage,
                sku=sku,
                subline=sub,
                hold_since_s=float(wagon.spec.release_s),
                quantity=1,
            )
        )
    wms_allocs = allocate_wms_holds(
        hold_reqs, (*locked_transports, *decision_transports), unlinked_hold_s=unlinked_hold_s
    )

    # 6. Active causal wagons (STRICTLY release_s <= now and completed_s is None!).
    active_tr_keys = {
        (leg.wagon_id, leg.component, leg.phase)
        for leg in (*locked_transports, *decision_transports)
        if leg.wagon_id is not None
    }
    bay_ops: list[CausalBayOp] = []
    wagons_out: list[CausalWagon] = []
    bogie_done_map = getattr(engine, '_bogie_phase_done', {})
    repair_classes = getattr(engine, '_repair_classes', {})
    class_enabled = bool(getattr(engine.integrated_config, 'class_enabled', False))

    for wid in sorted(engine.wagons):
        w = engine.wagons[wid]
        if float(w.spec.release_s) > now or w.completed_s is not None:
            continue
        due_s = float(engine._wagon_due(w))
        weight = (
            float(PROFILES[repair_classes[wid]].tardiness_weight)
            if class_enabled and wid in repair_classes else 1.0
        )

        # Disassembly stage (if not finished yet).
        disasm_key = f'op:w{wid}:disassembly'
        disasm_preds: tuple[str, ...] = ()
        if w.disassembly_end_s is None:
            dur = float(engine._duration(w, 'disassembly', nominal=True))
            if w.disassembly_start_s is not None:
                rem = max(0.0, float(w.disassembly_start_s) + dur - now)
                bay_ops.append(
                    CausalBayOp(
                        op_key=disasm_key, wagon_id=wid, stage='disassembly',
                        duration_s=rem, compatible_bays=stage_units['disassembly'],
                        predecessors=(), release_s=now, locked=True,
                        locked_bay=stage_units['disassembly'][0],
                    )
                )
            else:
                bay_ops.append(
                    CausalBayOp(
                        op_key=disasm_key, wagon_id=wid, stage='disassembly',
                        duration_s=dur, compatible_bays=stage_units['disassembly'],
                        predecessors=(), release_s=now, locked=False,
                    )
                )
            disasm_preds = (disasm_key,)

        # Branch sublines (nested_blocks vs flat_4branch).
        asm_preds: list[str] = []
        if w.assembly_start_s is None:
            if nested:
                # Bogie nested subline + wheelset child subline
                b_state = w.branches['bogie']
                ws_state = w.branches['wheelset']
                bdone = bogie_done_map.get(wid, ())
                if b_state.returned_s is None:
                    b_in_preds: list[str] = list(disasm_preds)
                    if b_state.outbound_arrival_s is None and (wid, 'bogie', 'outbound') not in active_tr_keys:
                        ft_key = f'fut:w{wid}:bogie_out'
                        bay_ops.append(
                            CausalBayOp(
                                op_key=ft_key, wagon_id=wid, stage='bogie_out',
                                duration_s=future_recourse_s[('bogie', 'outbound')],
                                compatible_bays=(f'recourse:{ft_key}',),
                                predecessors=tuple(b_in_preds), release_s=now, is_future_recourse=True,
                            )
                        )
                        b_in_preds = [ft_key]
                    # bogie_disassemble
                    td_preds = list(b_in_preds)
                    if b_state.service_end_s is None and 'teardown_done' not in bdone:
                        td_key = f'op:w{wid}:bogie_disassemble'
                        bay_ops.append(
                            CausalBayOp(
                                op_key=td_key, wagon_id=wid, stage='bogie_disassemble',
                                duration_s=float(engine._duration(w, 'bogie_disassemble', nominal=True)),
                                compatible_bays=stage_units['bogie_disassemble'],
                                predecessors=tuple(td_preds), release_s=now,
                            )
                        )
                        td_preds = [td_key]
                    # bogie_core & wheelset parallel branches
                    reasm_preds: list[str] = []
                    if b_state.service_end_s is None and 'core_done' not in bdone:
                        core_key = f'op:w{wid}:bogie_core'
                        bay_ops.append(
                            CausalBayOp(
                                op_key=core_key, wagon_id=wid, stage='bogie_core',
                                duration_s=float(engine._duration(w, 'bogie_core', nominal=True)),
                                compatible_bays=stage_units['bogie_core'],
                                predecessors=tuple(td_preds), release_s=now,
                            )
                        )
                        reasm_preds.append(core_key)
                    # wheelset child subline
                    if ws_state.returned_s is None:
                        ws_preds = list(td_preds)
                        if ws_state.outbound_arrival_s is None and (wid, 'wheelset', 'nested_outbound') not in active_tr_keys:
                            ft_ws_out = f'fut:w{wid}:ws_out'
                            bay_ops.append(
                                CausalBayOp(
                                    op_key=ft_ws_out, wagon_id=wid, stage='ws_out',
                                    duration_s=future_recourse_s[('wheelset', 'nested_outbound')],
                                    compatible_bays=(f'recourse:{ft_ws_out}',),
                                    predecessors=tuple(ws_preds), release_s=now, is_future_recourse=True,
                                )
                            )
                            ws_preds = [ft_ws_out]
                        if ws_state.service_end_s is None:
                            ws_key = f'op:w{wid}:wheelset'
                            ws_dur = float(engine._duration(w, 'wheelset', nominal=True))
                            if ws_state.service_start_s is not None:
                                ws_dur = max(0.0, float(ws_state.service_start_s) + ws_dur - now)
                            bay_ops.append(
                                CausalBayOp(
                                    op_key=ws_key, wagon_id=wid, stage='wheelset',
                                    duration_s=ws_dur, compatible_bays=stage_units['wheelset'],
                                    predecessors=tuple(ws_preds), release_s=now,
                                    locked=(ws_state.service_start_s is not None),
                                    locked_bay=stage_units['wheelset'][0] if ws_state.service_start_s is not None else None,
                                )
                            )
                            ws_preds = [ws_key]
                        if (wid, 'wheelset', 'nested_return') not in active_tr_keys:
                            ft_ws_back = f'fut:w{wid}:ws_back'
                            bay_ops.append(
                                CausalBayOp(
                                    op_key=ft_ws_back, wagon_id=wid, stage='ws_back',
                                    duration_s=future_recourse_s[('wheelset', 'nested_return')],
                                    compatible_bays=(f'recourse:{ft_ws_back}',),
                                    predecessors=tuple(ws_preds), release_s=now, is_future_recourse=True,
                                )
                            )
                            reasm_preds.append(ft_ws_back)
                        else:
                            reasm_preds.extend(ws_preds)
                    # bogie_reassemble
                    bogie_tail = list(reasm_preds)
                    if b_state.service_end_s is None:
                        ra_key = f'op:w{wid}:bogie_reassemble'
                        bay_ops.append(
                            CausalBayOp(
                                op_key=ra_key, wagon_id=wid, stage='bogie_reassemble',
                                duration_s=float(engine._duration(w, 'bogie_reassemble', nominal=True)),
                                compatible_bays=stage_units['bogie_reassemble'],
                                predecessors=tuple(reasm_preds), release_s=now,
                            )
                        )
                        bogie_tail = [ra_key]
                    if (wid, 'bogie', 'return') not in active_tr_keys:
                        ft_b_back = f'fut:w{wid}:bogie_back'
                        bay_ops.append(
                            CausalBayOp(
                                op_key=ft_b_back, wagon_id=wid, stage='bogie_back',
                                duration_s=future_recourse_s[('bogie', 'return')],
                                compatible_bays=(f'recourse:{ft_b_back}',),
                                predecessors=tuple(bogie_tail), release_s=now, is_future_recourse=True,
                            )
                        )
                        asm_preds.append(ft_b_back)
                    else:
                        asm_preds.extend(bogie_tail)
                # Coupler & brake_valve parallel branches
                flat_comps: tuple[str, ...] = ('coupler', 'brake_valve')
            else:
                flat_comps = ('bogie', 'wheelset', 'coupler', 'brake_valve')

            for comp in flat_comps:
                br = w.branches[comp]
                if br.returned_s is not None:
                    continue
                c_preds = list(disasm_preds)
                if br.outbound_arrival_s is None and (wid, comp, 'outbound') not in active_tr_keys:
                    ft_out = f'fut:w{wid}:{comp}_out'
                    bay_ops.append(
                        CausalBayOp(
                            op_key=ft_out, wagon_id=wid, stage=f'{comp}_out',
                            duration_s=future_recourse_s[(comp, 'outbound')],
                            compatible_bays=(f'recourse:{ft_out}',),
                            predecessors=tuple(c_preds), release_s=now, is_future_recourse=True,
                        )
                    )
                    c_preds = [ft_out]
                if br.service_end_s is None:
                    ck = f'op:w{wid}:{comp}'
                    cdur = float(engine._duration(w, comp, nominal=True))
                    if br.service_start_s is not None:
                        cdur = max(0.0, float(br.service_start_s) + cdur - now)
                    bay_ops.append(
                        CausalBayOp(
                            op_key=ck, wagon_id=wid, stage=comp,
                            duration_s=cdur, compatible_bays=stage_units[comp],
                            predecessors=tuple(c_preds), release_s=now,
                            locked=(br.service_start_s is not None),
                            locked_bay=stage_units[comp][0] if br.service_start_s is not None else None,
                        )
                    )
                    c_preds = [ck]
                if (wid, comp, 'return') not in active_tr_keys:
                    ft_back = f'fut:w{wid}:{comp}_back'
                    bay_ops.append(
                        CausalBayOp(
                            op_key=ft_back, wagon_id=wid, stage=f'{comp}_back',
                            duration_s=future_recourse_s[(comp, 'return')],
                            compatible_bays=(f'recourse:{ft_back}',),
                            predecessors=tuple(c_preds), release_s=now, is_future_recourse=True,
                        )
                    )
                    asm_preds.append(ft_back)
                else:
                    asm_preds.extend(c_preds)

        # Final assembly stage
        asm_key = f'op:w{wid}:assembly'
        asm_dur = float(engine._duration(w, 'assembly', nominal=True))
        if w.assembly_start_s is not None:
            asm_rem = max(0.0, float(w.assembly_start_s) + asm_dur - now)
            bay_ops.append(
                CausalBayOp(
                    op_key=asm_key, wagon_id=wid, stage='assembly',
                    duration_s=asm_rem, compatible_bays=stage_units['assembly'],
                    predecessors=(), release_s=now, locked=True,
                    locked_bay=stage_units['assembly'][0],
                )
            )
        else:
            bay_ops.append(
                CausalBayOp(
                    op_key=asm_key, wagon_id=wid, stage='assembly',
                    duration_s=asm_dur, compatible_bays=stage_units['assembly'],
                    predecessors=tuple(dict.fromkeys(asm_preds)), release_s=now, locked=False,
                )
            )
        wagons_out.append(
            CausalWagon(
                wagon_id=wid,
                exogenous_release_s=float(w.spec.release_s),
                due_s=due_s,
                tardiness_weight=weight,
                turnaround_limit_s=float(turnaround_limit_s),
                terminal_predecessors=(asm_key,),
            )
        )

    # Collect strictly causal imminent transport releases from currently active wagons
    # so Hall scarcity prices protect scarce heavy carriers before imminent bogie releases.
    projected_legs: list[tuple[str, float]] = []
    for wid in sorted(engine.wagons):
        w = engine.wagons[wid]
        if float(w.spec.release_s) > now or w.completed_s is not None:
            continue
        if w.disassembly_end_s is None and w.disassembly_start_s is not None:
            rem_d = max(0.0, float(w.disassembly_start_s) + float(engine._duration(w, 'disassembly', nominal=True)) - now)
            ready_t = now + rem_d
            for comp in (('bogie', 'coupler', 'brake_valve') if nested else BRANCHES):
                if w.branches[comp].outbound_arrival_s is None and (wid, comp, 'outbound') not in active_tr_keys:
                    projected_legs.append((comp, ready_t))
        for comp in BRANCHES:
            br = w.branches[comp]
            if br.returned_s is None and br.service_end_s is None and br.service_start_s is not None:
                rem_s = max(0.0, float(br.service_start_s) + float(engine._duration(w, comp, nominal=True)) - now)
                phase = 'nested_return' if (nested and comp == 'wheelset') else 'return'
                if (wid, comp, phase) not in active_tr_keys:
                    projected_legs.append((comp, now + rem_s))

    hall_prices, _ = compute_hall_scarcity_prices(
        now, decision_transports, agent_classes, agent_available_s, projected_legs=projected_legs
    )
    dyn_rec = getattr(engine, '_dynamic_recovery', None)
    cone_w = frozenset(dyn_rec.cone.wagons) if dyn_rec is not None else frozenset()
    cone_j = frozenset(dyn_rec.cone.critical_jobs) if dyn_rec is not None else frozenset()

    # Seed live causal calendar intervals from currently committed T_locked bookings.
    cal_busy: dict[str, float] = {}
    cal_bookings: dict[str, tuple[tuple[float, float], ...]] = {}
    cal = getattr(engine, 'calendar', None)
    if cal is not None and hasattr(cal, 'bookings'):
        for res_key, intervals in cal.bookings.items():
            live_ivs: list[tuple[float, float]] = []
            max_end = 0.0
            for iv in intervals:
                start_t = float(iv[0])
                end_t = float(iv[1])
                if end_t > now:
                    live_ivs.append((max(now, start_t), end_t))
                    if end_t > max_end:
                        max_end = end_t
            if live_ivs:
                live_ivs.sort()
                cal_bookings[str(res_key)] = tuple(live_ivs)
                cal_busy[str(res_key)] = max_end

    return CausalShopSnapshot(
        now_s=now,
        wagons=tuple(wagons_out),
        bay_ops=tuple(bay_ops),
        bay_frontier_s=MappingProxyType(bay_frontier_s),
        locked_transports=tuple(locked_transports),
        decision_transports=tuple(decision_transports),
        agent_available_s=MappingProxyType(agent_available_s),
        agent_classes=MappingProxyType(agent_classes),
        inter_job_empty_s=MappingProxyType(inter_job_empty_s),
        future_recourse_s=MappingProxyType(future_recourse_s),
        wms_allocations=wms_allocs,
        hall_prices=MappingProxyType(hall_prices),
        repair_cone_wagons=cone_w,
        repair_cone_jobs=cone_j,
        process_topology_mode='nested_blocks' if nested else 'flat_4branch',
        calendar_busy_until=MappingProxyType(cal_busy),
        calendar_bookings=MappingProxyType(cal_bookings),
    )
