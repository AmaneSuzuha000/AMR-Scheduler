"""Incremental RF-MARS production and drainable, guarded fleet execution."""

from bisect import bisect_left, insort
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from heapq import heappop, heappush
from inspect import Parameter, signature
from math import atan2, ceil, cos, dist, floor, isfinite, sin
from time import perf_counter, perf_counter_ns
from typing import TYPE_CHECKING, Any, Literal

from amr_sched.algorithms.adaptive_servo_dock import AdaptiveServoDock
from amr_sched.algorithms.bmf_fj import BMFFJDispatcher, non_nested_rf_fleet, tour_end_times
from amr_sched.algorithms.ca_sg_ladp import RollingHorizon, TourProposal
from amr_sched.algorithms.deta import DETA, RouteRequest
from amr_sched.algorithms import coop_lns2_pbs, wink_tpg
from amr_sched.algorithms.v400_control import (
    CalendarSnapshot,
    ControlState,
    DispatchEdge,
    Forecast,
    ResourceLease,
    V400Flags,
    conwip_admit,
    constrained_externality_match,
    should_defer_discretionary_charge,
    update_shadow_prices,
)
from amr_sched.algorithms.fixed_layout_dispatch import FixedLayoutDispatch
from amr_sched.algorithms.headway_cbf import (
    Circle,
    HeadwayCBF,
    MetricShield,
    ResourceState,
    ShieldConfig,
)
from amr_sched.algorithms.hj_coopt import HJCoOpt, HJCoOptConfig
from amr_sched.algorithms.online_crc_lns import (
    OnlineCRCLNSConfig,
    OnlineCRCLNSCoordinator,
    RollingItem,
    StationChoice,
)
from amr_sched.cvcr.snapshot import TaskSnapshot
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rf_mars.hetero_fleet import CLASSES, PAYLOAD_UNITS, VehicleClass
from amr_sched.rf_mars.kitting_dag import (
    KITTING_PREDECESSORS,
    TURNAROUND_TARGET_S,
    Workload,
    calendar_kpis,
    make_workload,
)
from amr_sched.rf_mars.schema import (
    BRANCHES,
    STAGES,
    Arc,
    Capacity,
    Node,
    Topology,
    Zone,
    node_resource,
)
from amr_sched.rf_mars.simulator import RunConfig, Simulator, _Agent
from amr_sched.rf_mars.topologies import SCENARIOS, build_topology
from amr_sched.rf_mars.traffic import Closure, RoadRouter, Step
from amr_sched.rust_reservation import RustReservationTable, is_rust_core_available

from .authority import AuthorityGuard, OptimizationAuthority
from .clock import ClockCheckpoint, VirtualClock
from .commitment_guard import TIER_SOFT, TIER_UNCOMMITTED, CommitmentGuard, CommitmentPolicyConfig
from .convoy_coordinator import ConvoyCoordinator
from .cvcr_bridge import UnifiedCVCREvaluator, UnifiedJointProposal, execution_frontier_digest
from .sgm_memir_traffic import empty_and_loaded_lane_seconds
from amr_sched.algorithms.unified_dual_coord import (
    DualPriceField,
    JointMatchEdge,
    UnifiedCoordConfig,
    compute_marginal_production_value,
    finalize_fast_tx_execution,
    score_bay_queue_wagon,
    solve_lexicographic_joint_match,
    traversal_congestion_toll,
    update_dual_prices,
    validate_and_commit_fast_tx,
)
from amr_sched.algorithms.action_marginal_value import (
    ActionMarginalConfig,
    WagonResidualDag,
    build_route_intervals,
    causal_urgency,
    compute_action_marginal_saving,
    evaluate_dag_batch_objective,
)
from amr_sched.algorithms.rolling_exact_repair import (
    run_camv_bounded_repair,
    run_cpsat_rh_competitor,
    run_ils_rh_competitor,
    run_m0_bnb_repair,
)
from .dynamic_recovery import DynamicRecoveryConfig, SelectiveDynamicRecoveryController
from .fixed_layout_disturbances import withhold_dispatch
from .integrated_model import (
    BOGIE_BLOCKS,
    BOGIE_FRACTIONS,
    NESTED_WORK_S,
    PROFILES,
    IntegratedScheduleConfig,
    expected_machine_work,
    rework,
    rework_probability,
    rework_seconds,
    stage_multiplier,
)
from .map_maturity import (
    authored_parking_slots,
    capacity_slots,
    dock_ids,
    edge_eligible,
    edge_speed,
)
from .models import AlgorithmProvenance, freeze
from .r3_runtime import R3Config, R3Runtime
from .scenario_loader import _RAILWAY03_DOCKS, ScenarioSpec, load_scenario
from .shift_takt import BayQueue, ShiftCalendar, critical_path, wagon_slack
from .spatiotemporal_planner import (
    MODES,
    PRICED_DISPATCH,
    PRICED_ROUTING,
    T0,
    T4_BATCHED,
    T6,
    WAIT,
    StaleTrajectory,
    TrafficTreatment,
    TrajectoryRejected,
    follow_capacity_conflict,
    split_legs,
    verify_guarded_trajectory,
)
from .subline_tracker import subline_kitting_policy
from .traffic_org_a1 import OVERLAY, allowed_edges, arc_id, organize_traffic, organize_traffic_v2


_DECISION_TRACE_SINK = ContextVar('stage_j_decision_trace_sink', default=None)
_DECISION_TRACE_PLAN = ContextVar('stage_j_decision_trace_plan', default=None)


@contextmanager
def capture_decision_trace(sink):
    """Capture immutable decision records in this context; default is fully off.

    ``sink`` is normally ``list.append``.  ContextVar tokens provide nested
    restoration and exception cleanup without adding engine instance state.
    """
    if sink is not None and not callable(sink):
        raise TypeError('decision trace sink must be callable or None')
    token = _DECISION_TRACE_SINK.set(sink)
    try:
        yield sink
    finally:
        _DECISION_TRACE_SINK.reset(token)


def _select_decision_trace(**fields):
    """Emit selection evidence and return pure values for a later real apply."""
    sink = _DECISION_TRACE_SINK.get()
    if sink is None:
        return None
    from amr_sched.stage_j.decision_contract import DecisionTrace

    trace = DecisionTrace(**fields)
    sink(trace)
    # Only primitive/detached containers enter a trace-enabled delayed plan.
    return {
        'decision_id': trace.decision_id,
        'parent_decision_id': trace.parent_decision_id,
        'revision': trace.revision,
        'source': trace.source,
        'selected': trace.selected,
        'winner': trace.winner,
        'fallback': trace.fallback,
        'reason': trace.reason,
        'information_cutoff_s': trace.information_cutoff_s,
        'proposal_id': trace.proposal_id,
        'incumbent': trace.incumbent,
        'candidate': trace.candidate,
    }


def _commit_decision_trace(plan, attempted_pairs, pending):
    """Emit commit evidence only after the authoritative assignment loop."""
    payload = plan.get('decision_trace')
    sink = _DECISION_TRACE_SINK.get()
    if payload is None or sink is None:
        return
    from amr_sched.stage_j.decision_contract import DecisionTrace

    planned = {(request.carrier_id, request.job_id) for request in plan['requests']}
    attempted = set(attempted_pairs)
    committed_pairs = tuple(sorted(
        pair for pair in attempted if pair[1] not in pending
    ))
    failed_pairs = tuple(sorted(attempted - set(committed_pairs)))
    unattempted_pairs = tuple(sorted(planned - attempted))
    committed = bool(committed_pairs) and not failed_pairs and not unattempted_pairs
    metadata = {
        'committed_pairs': committed_pairs,
        'failed_pairs': failed_pairs,
        'unattempted_pairs': unattempted_pairs,
    }
    commit_payload = dict(payload)
    commit_payload.update(
        committed=committed,
        realized=None,
        phase='APPLIED' if committed else 'COMMIT_FAILED',
        reason='APPLIED' if committed else 'ASSIGNMENT_NOT_COMMITTED',
        metadata=metadata,
    )
    sink(DecisionTrace(**commit_payload))


@dataclass(frozen=True)
class _Claim:
    """A half-open lease on one exclusive resource in a guarded tour."""

    resource: str
    start: int
    end: int
    owner: str


class _GuardedCalendar:
    """Book complete tours from a reserved home berth to the same berth.

    Supports both exclusive locks (``G3.exclusive_lock``) and directional
    headway-following corridors (``G3.headway_following``) with FIFO headway
    separation, opposing-direction exclusion, and no-overtaking guarantees.
    """

    def __init__(self, closures, locks, table_type, follow_meta=None, follow_directions=None):
        self.locks = locks
        self.follow_meta = dict(follow_meta or {})
        self.follow_directions = dict(follow_directions or {})
        self.table_type = table_type
        self.table = table_type()
        self.epoch = 0
        self.audit_exclusive = False
        self.exclusive_violations = 0
        self.bookings = defaultdict(list)
        self.follow_bookings = defaultdict(list)
        self.closures = defaultdict(list)
        # R2 P0.4: keys whose obstruction closure is temporarily waived for a
        # controlled reverse evacuation tail.  Always empty during normal
        # dispatch, so ordinary planning keeps every closure untouched.
        self.closure_exempt: frozenset[str] = frozenset()
        for closure in closures:
            self.closures[closure.resource].append((closure.start_s, closure.end_s))
        self._steps_id_map: dict = {}
        self._steps_val_map: dict = {}
        self._steps_prep_cache: dict = {}
        self._resources_cache: dict = {}
        self._plan_cache: dict = {}
        self._range_cache: dict = {}
        self._can_depart_cache: dict = {}
        self._plan_cache_sig: tuple | None = None
        self._pruned_cutoff: int = -1

    def _steps_token(self, steps) -> int:
        sid = id(steps)
        hit = self._steps_id_map.get(sid)
        if hit is not None and hit[0] is steps:
            return hit[1]
        try:
            hash_key = steps
            tok = self._steps_val_map.get(hash_key)
        except TypeError:
            hash_key = tuple(
                (
                    getattr(s, 'resource', None),
                    getattr(s, 'seconds', None),
                    getattr(s, 'milestone', None),
                )
                for s in steps
            )
            tok = self._steps_val_map.get(hash_key)
        if tok is None:
            if len(self._steps_val_map) >= 8192:
                self._steps_val_map.clear()
                self._steps_id_map.clear()
                self._steps_prep_cache.clear()
                self._plan_cache.clear()
                self._range_cache.clear()
                self._can_depart_cache.clear()
            tok = len(self._steps_val_map)
            self._steps_val_map[hash_key] = tok
        if len(self._steps_id_map) >= 8192:
            self._steps_id_map.clear()
        self._steps_id_map[sid] = (steps, tok)
        return tok

    def _invalidate_plan_cache(self):
        self._plan_cache.clear()
        self._range_cache.clear()
        self._can_depart_cache.clear()
        self._plan_cache_sig = None
        self._pruned_cutoff = -1

    def _prepare_steps(self, steps, start_node, footprint, steps_tok=None):
        if steps_tok is None:
            steps_tok = self._steps_token(steps)
        key = (steps_tok, start_node, footprint)
        cached = self._steps_prep_cache.get(key)
        if cached is not None:
            return cached
        offset = 0
        needs = []
        follow_needs = []
        current_node = start_node
        legs = {}
        leg = 1
        bad_resource = None
        for idx, step in enumerate(steps):
            next_node = (
                steps[idx + 1].resource.removeprefix('node:')
                if idx + 1 < len(steps) and steps[idx + 1].resource.startswith('node:')
                else None
            )
            if step.seconds:
                legs[offset] = leg
                end = offset + step.seconds
                meta = self.follow_meta.get(step.resource)
                if meta is not None:
                    if meta['capacity'] < 1 or footprint > meta.get('max_units', 3 * meta['capacity']):
                        bad_resource = step.resource
                        break
                    direction = self.follow_directions.get((step.resource, current_node, next_node), 1)
                    follow_needs.append((step.resource, meta, direction, offset, end))
                    gate_key = f"follow_gate:{meta['group_id']}:{step.resource}"
                    needs.append((gate_key, offset, offset + meta['headway_s'], offset + meta['headway_s'], False))
                    for k, gap in self.locks.get(step.resource, ()):
                        if k.startswith('conflict:'):
                            needs.append((k, offset, end, end + gap, True))
                else:
                    for key_r, gap in self.resources(step.resource):
                        needs.append((key_r, offset, end, end + gap, True))
                offset = end
            if step.resource.startswith('node:'):
                current_node = step.resource.removeprefix('node:')
            elif next_node is not None:
                current_node = next_node
            if getattr(step, "milestone", None) in ("picked", "delivered"):
                leg += 1
        if bad_resource is not None:
            prepared = (bad_resource, (), (), {}, ())
        else:
            sorted_needs = tuple(sorted(needs))
            prepared = (None, tuple(needs), tuple(follow_needs), legs, sorted_needs)
        if len(self._steps_prep_cache) >= 4096:
            self._steps_prep_cache.clear()
        self._steps_prep_cache[key] = prepared
        return prepared

    def resources(self, resource):
        """Return the segment or holding resource and its shared safety locks."""
        cached = self._resources_cache.get(resource)
        if cached is not None:
            return cached
        meta = self.follow_meta.get(resource)
        if meta is not None:
            # Directional conflict locks remain exclusive via self.locks, while the lane itself uses follow_meta.
            conflict_only = tuple((k, g) for k, g in self.locks.get(resource, ()) if k.startswith('conflict:'))
            result = ((resource, meta['headway_s']), *conflict_only)
        else:
            default = 1 if resource.startswith('lane:') else 0
            result = ((resource, default), *self.locks.get(resource, ()))
        self._resources_cache[resource] = result
        return result

    def _next_conflict(self, resource, start, end):
        """Find the first blocking lease using disjoint, sorted canonical ranges."""
        entries = self.bookings.get(resource, ())
        i = bisect_left(entries, (start,))
        if i and entries[i - 1][1] > start:
            return entries[i - 1][1]
        if i < len(entries) and entries[i][0] < end:
            return entries[i][1]

    def _next_follow_conflict(self, meta, lane_resource, direction, start, end, footprint=3, *,
                              preserve_legacy_fifo=False, corridor_entries=None, lane_entries=None):
        """Return the next possible start after a reversal, FIFO, or capacity conflict."""
        headway = meta['headway_s']
        corr = self.follow_bookings.get(f"corridor:{meta['group_id']}", ()) if corridor_entries is None else corridor_entries
        for s2, e2, d2, *_ in corr:
            if s2 >= end + 1:
                break
            if d2 != direction and start < e2 + 1:
                return e2 + 1
        entries = self.follow_bookings.get(lane_resource, ()) if lane_entries is None else lane_entries
        for s2, e2, d2, _, h2, *_ in entries:
            if d2 != direction:
                if s2 < end + 1 and start < e2 + 1:
                    return e2 + 1
                continue
            sep = headway if headway >= h2 else h2
            entry_conflict = abs(start - s2) < sep
            exit_conflict = end < e2 + sep if s2 <= start else e2 < end + sep
            if entry_conflict or exit_conflict:
                if preserve_legacy_fifo and entry_conflict:
                    return max(start + 1, s2 + sep)
                if preserve_legacy_fifo and start < s2:
                    # T0 historically delayed this candidate until the preceding
                    # exit cleared. Every proposed start still passes all G3 checks.
                    return e2 + sep
                return max(start + 1, s2 + sep, e2 + sep - (end - start))
        return follow_capacity_conflict(entries, start, end, footprint,
                                        meta['capacity'], meta.get('max_units', 3 * meta['capacity']))

    def _sync_plan_cache(self):
        closures_dict = self.closures
        closures_count = sum(len(v) for v in closures_dict.values()) if closures_dict else 0
        sig = (self.epoch, closures_count, self.closure_exempt)
        if self._plan_cache_sig != sig:
            self._plan_cache.clear()
            self._range_cache.clear()
            self._can_depart_cache.clear()
            self._plan_cache_sig = sig
            self._pruned_cutoff = -1
        return closures_dict, closures_count

    def can_depart_at(self, steps, t, *, start_node=None, footprint=3, preserve_legacy_fifo=False) -> bool:
        """Fast exact equivalence to ``plan(steps, t, ..., latest_departure=t)[0] == t``."""
        if not isinstance(steps, (tuple, list)):
            steps = tuple(steps)
        depart_in = ceil(t)
        closures_dict, closures_count = self._sync_plan_cache()
        steps_tok = self._steps_token(steps)
        use_cache = depart_in >= self._pruned_cutoff
        if use_cache:
            ckey = (steps_tok, depart_in, start_node, footprint, preserve_legacy_fifo)
            cached = self._can_depart_cache.get(ckey)
            if cached is not None:
                return cached
        bad_resource, needs, follow_needs, _, _ = self._prepare_steps(steps, start_node, footprint, steps_tok)
        if bad_resource is not None:
            return False
        bookings = self.bookings
        exempt = self.closure_exempt
        has_closures = bool(closures_count)
        ok = True
        for res, offset, end, padded, _ in needs:
            start = depart_in + offset
            if has_closures and res not in exempt:
                cl = closures_dict.get(res)
                if cl:
                    d_end = depart_in + end
                    for a, b in cl:
                        if a < d_end and start < b:
                            ok = False
                            break
                    if not ok:
                        break
            entries = bookings.get(res)
            if entries:
                i = bisect_left(entries, (start,))
                if (i and entries[i - 1][1] > start) or (i < len(entries) and entries[i][0] < depart_in + padded):
                    ok = False
                    break
        if ok and follow_needs:
            follow_bookings = self.follow_bookings
            for lane_res, meta, direction, offset, end in follow_needs:
                start = depart_in + offset
                seg_end = depart_in + end
                corridor = f"corridor:{meta['group_id']}"
                if has_closures:
                    if lane_res not in exempt:
                        cl_lane = closures_dict.get(lane_res)
                        if cl_lane:
                            for a, b in cl_lane:
                                if a < seg_end and start < b:
                                    ok = False
                                    break
                            if not ok:
                                break
                    if corridor not in exempt:
                        cl_corr = closures_dict.get(corridor)
                        if cl_corr:
                            for a, b in cl_corr:
                                if a < seg_end and start < b:
                                    ok = False
                                    break
                            if not ok:
                                break
                fb_corr = follow_bookings.get(corridor, ())
                fb_lane = follow_bookings.get(lane_res, ())
                if (fb_corr or fb_lane) and self._next_follow_conflict(
                    meta, lane_res, direction, start, seg_end, footprint,
                    preserve_legacy_fifo=preserve_legacy_fifo,
                    corridor_entries=fb_corr, lane_entries=fb_lane,
                ) is not None:
                    ok = False
                    break
        if use_cache:
            if len(self._can_depart_cache) >= 16384:
                self._can_depart_cache.clear()
            self._can_depart_cache[ckey] = ok
        return ok

    @staticmethod
    def _build_claim_templates(sorted_needs, follow_needs, depart, footprint):
        claims_tpl = []
        for key_r, a, _, b, _ in sorted_needs:
            if claims_tpl and claims_tpl[-1][0] == key_r and depart + a <= claims_tpl[-1][2]:
                prev_r, prev_s, prev_e = claims_tpl[-1]
                claims_tpl[-1] = (prev_r, prev_s, max(prev_e, depart + b))
            else:
                claims_tpl.append((key_r, depart + a, depart + b))
        follow_tpl = tuple(
            (lane_res, meta['group_id'], direction, meta['headway_s'], depart + a, depart + b, footprint)
            for lane_res, meta, direction, a, b in follow_needs
        )
        return tuple(claims_tpl), follow_tpl

    def plan(self, steps, ready, owner, *, start_node=None, audit=None, latest_departure=None, footprint=3,
             preserve_legacy_fifo=False, build_claims=True, audit_first_only=False, delivery_audit=None):
        """Find a contiguous tour with a vacant exit at each timed step."""
        if not isinstance(steps, (tuple, list)):
            steps = tuple(steps)
        depart_in = ceil(ready)
        if latest_departure is not None and depart_in > latest_departure:
            return depart_in, None, None
        steps_tok = self._steps_token(steps)
        bad_resource, needs, follow_needs, legs, sorted_needs = self._prepare_steps(steps, start_node, footprint, steps_tok)
        if bad_resource is not None:
            return depart_in, bad_resource, None

        closures_dict, closures_count = self._sync_plan_cache()
        # Delivery causal rows sit outside the legacy audit/cache contract.
        use_cache = depart_in >= self._pruned_cutoff and delivery_audit is None
        want_audit = audit is not None
        cache_key = (steps_tok, depart_in, start_node, latest_departure, footprint, preserve_legacy_fifo, want_audit and not audit_first_only)
        if use_cache:
            hit = self._plan_cache.get(cache_key)
            if hit is not None:
                c_depart, c_conflict, c_feasible, c_claims_tpl, c_follow_tpl, c_audit, c_owner, c_bundle, c_first_a0 = hit
                if want_audit:
                    if audit_first_only:
                        if c_first_a0 is not None:
                            audit.append((c_first_a0[0], c_first_a0[1], c_depart - depart_in, c_first_a0[2]))
                    elif c_audit:
                        audit.extend(c_audit)
                if not c_feasible:
                    return c_depart, c_conflict, None
                if not build_claims:
                    return c_depart, c_conflict, True
                if c_bundle is not None and c_owner == owner:
                    return c_depart, c_conflict, c_bundle
                if c_claims_tpl is None:
                    c_claims_tpl, c_follow_tpl = self._build_claim_templates(sorted_needs, follow_needs, c_depart, footprint)
                bundle = (
                    tuple(_Claim(res, s, e, owner) for res, s, e in c_claims_tpl),
                    tuple((lr, gid, d, h, s, e, owner, fp) for lr, gid, d, h, s, e, fp in c_follow_tpl),
                )
                self._plan_cache[cache_key] = (
                    c_depart, c_conflict, True, c_claims_tpl, c_follow_tpl, c_audit, owner, bundle, c_first_a0
                )
                return c_depart, c_conflict, bundle
            if not want_audit or audit_first_only:
                rkey = (steps_tok, start_node, footprint, preserve_legacy_fifo)
                rlist = self._range_cache.get(rkey)
                if rlist is not None:
                    for r_idx, rhit in enumerate(rlist):
                        r_d0, r_upper, r_depart, r_conflict, r_claims_tpl, r_follow_tpl, r_owner, r_bundle, r_a0 = rhit
                        if r_d0 <= depart_in <= r_upper and (latest_departure is None or r_depart <= latest_departure):
                            if want_audit and r_a0 is not None:
                                audit.append((r_a0[0], r_a0[1], r_depart - depart_in, r_a0[2]))
                            if not build_claims:
                                return r_depart, r_conflict, True
                            if r_bundle is not None and r_owner == owner:
                                return r_depart, r_conflict, r_bundle
                            if r_claims_tpl is None:
                                r_claims_tpl, r_follow_tpl = self._build_claim_templates(sorted_needs, follow_needs, r_depart, footprint)
                            bundle = (
                                tuple(_Claim(res, s, e, owner) for res, s, e in r_claims_tpl),
                                tuple((lr, gid, d, h, s, e, owner, fp) for lr, gid, d, h, s, e, fp in r_follow_tpl),
                            )
                            rlist[r_idx] = (r_d0, r_upper, r_depart, r_conflict, r_claims_tpl, r_follow_tpl, owner, bundle, r_a0)
                            return r_depart, r_conflict, bundle

        depart = depart_in
        first_conflict = None
        first_audit0 = None
        safe_upper = None
        audit_local = [] if (want_audit and not audit_first_only) else None
        bookings = self.bookings
        follow_bookings = self.follow_bookings
        exempt = self.closure_exempt
        has_closures = bool(closures_count)

        # Build compact active-only conflict check list (hoisting bookings/closures lookups once)
        items = []
        for res, offset, end, padded, _ in needs:
            entries = bookings.get(res)
            cl = closures_dict.get(res) if (has_closures and res not in exempt) else None
            if entries or cl:
                items.append([True, res, offset, end, padded, entries or (), cl or (), 0])
        for lane_res, meta, direction, offset, end in follow_needs:
            corridor = f"corridor:{meta['group_id']}"
            cl_lane = closures_dict.get(lane_res) if (has_closures and lane_res not in exempt) else None
            cl_corr = closures_dict.get(corridor) if (has_closures and corridor not in exempt) else None
            fb_lane = follow_bookings.get(lane_res, ())
            fb_corr = follow_bookings.get(corridor, ())
            if fb_lane or fb_corr or cl_lane or cl_corr:
                items.append([False, lane_res, meta, direction, offset, end, corridor, cl_lane, cl_corr, fb_lane, fb_corr])

        n_items = len(items)
        if n_items:
            idx = 0
            clean = 0
            while clean < n_items:
                item = items[idx]
                if item[0]:
                    _, resource, offset, end, padded, entries, cl, pos = item
                    n_e = len(entries)
                    while True:
                        start = depart + offset
                        blocked_until = None
                        closure_block = False
                        cl_early_ub = None
                        if cl:
                            d_end = depart + end
                            for a, b in cl:
                                if a < d_end and start < b:
                                    blocked_until = b
                                    closure_block = True
                                    break
                                if b > start:
                                    ub_c = a - end
                                    if cl_early_ub is None or ub_c < cl_early_ub:
                                        cl_early_ub = ub_c
                        if blocked_until is None and n_e:
                            while pos < n_e and entries[pos][1] <= start:
                                pos += 1
                            if pos < n_e and entries[pos][0] < depart + padded:
                                blocked_until = entries[pos][1]
                        if blocked_until is None:
                            item[7] = pos
                            if first_conflict is None:
                                if cl_early_ub is not None and (safe_upper is None or cl_early_ub < safe_upper):
                                    safe_upper = cl_early_ub
                                if pos < n_e:
                                    ub_e = entries[pos][0] - padded
                                    if safe_upper is None or ub_e < safe_upper:
                                        safe_upper = ub_e
                            break
                        new_depart = max(depart + 1, blocked_until - offset)
                        if delivery_audit is not None:
                            delivery_audit.append((depart - depart_in, new_depart - depart_in, resource,
                                                   'closure' if closure_block else 'reservation'))
                        if first_conflict is None:
                            if cl_early_ub is not None and (safe_upper is None or cl_early_ub < safe_upper):
                                safe_upper = cl_early_ub
                            ub_j = new_depart - 1
                            if safe_upper is None or ub_j < safe_upper:
                                safe_upper = ub_j
                            first_audit0 = (resource, legs[offset], 'exclusive_or_closure')
                        first_conflict = first_conflict or resource
                        if audit_local is not None:
                            audit_local.append((resource, legs[offset], new_depart - depart, 'exclusive_or_closure'))
                        depart = new_depart
                        if latest_departure is not None and depart > latest_departure:
                            audit_t = tuple(audit_local or ())
                            if use_cache:
                                if len(self._plan_cache) >= 8192:
                                    self._plan_cache.clear()
                                self._plan_cache[cache_key] = (depart, first_conflict, False, None, None, audit_t, None, None, first_audit0)
                            if want_audit:
                                if audit_first_only:
                                    if first_audit0 is not None:
                                        audit.append((first_audit0[0], first_audit0[1], depart - depart_in, first_audit0[2]))
                                elif audit_local:
                                    audit.extend(audit_local)
                            return depart, first_conflict, None
                        clean = 0
                else:
                    _, lane_res, meta, direction, offset, end, corridor, cl_lane, cl_corr, fb_lane, fb_corr = item
                    while True:
                        start = depart + offset
                        seg_end = depart + end
                        closure_key = None
                        blocked_until = None
                        if cl_lane:
                            for a, b in cl_lane:
                                if a < seg_end and start < b:
                                    closure_key, blocked_until = lane_res, b
                                    break
                        if blocked_until is None and cl_corr:
                            for a, b in cl_corr:
                                if a < seg_end and start < b:
                                    closure_key, blocked_until = corridor, b
                                    break
                        if blocked_until is None:
                            blocked_until = self._next_follow_conflict(
                                meta, lane_res, direction, start, seg_end, footprint,
                                preserve_legacy_fifo=preserve_legacy_fifo,
                                corridor_entries=fb_corr, lane_entries=fb_lane,
                            )
                        if blocked_until is None:
                            if first_conflict is None:
                                safe_upper = depart_in
                            break
                        new_depart = max(depart + 1, blocked_until - offset)
                        if delivery_audit is not None:
                            delivery_audit.append((depart - depart_in, new_depart - depart_in,
                                                   closure_key or lane_res,
                                                   'closure' if closure_key is not None else 'reservation'))
                        cause = None
                        if first_conflict is None or audit_local is not None:
                            cause = ('opposing_corridor' if any(d != direction and a < seg_end + 1 and start < b + 1
                                for a, b, d, _ in fb_corr) else 'follow_fifo_or_closure')
                        if first_conflict is None:
                            opp_hit = False
                            if closure_key is None and fb_corr:
                                for s2, e2, d2, *_ in fb_corr:
                                    if s2 >= seg_end + 1:
                                        break
                                    if d2 != direction and start < e2 + 1:
                                        opp_hit = (blocked_until == e2 + 1)
                                        break
                            ub_f = (new_depart - 1) if opp_hit else depart_in
                            if safe_upper is None or ub_f < safe_upper:
                                safe_upper = ub_f
                            first_audit0 = (closure_key or lane_res, legs[offset], cause)
                        first_conflict = first_conflict or closure_key or lane_res
                        if audit_local is not None:
                            audit_local.append((closure_key or lane_res, legs[offset], new_depart - depart, cause))
                        depart = new_depart
                        if latest_departure is not None and depart > latest_departure:
                            audit_t = tuple(audit_local or ())
                            if use_cache:
                                if len(self._plan_cache) >= 8192:
                                    self._plan_cache.clear()
                                self._plan_cache[cache_key] = (depart, first_conflict, False, None, None, audit_t, None, None, first_audit0)
                            if want_audit:
                                if audit_first_only:
                                    if first_audit0 is not None:
                                        audit.append((first_audit0[0], first_audit0[1], depart - depart_in, first_audit0[2]))
                                elif audit_local:
                                    audit.extend(audit_local)
                            return depart, first_conflict, None
                        clean = 0
                clean += 1
                idx = (idx + 1) % n_items

        audit_t = tuple(audit_local or ())
        if want_audit:
            if audit_first_only:
                if first_audit0 is not None:
                    audit.append((first_audit0[0], first_audit0[1], depart - depart_in, first_audit0[2]))
            elif audit_local:
                audit.extend(audit_local)

        def _store_range(c_tpl, f_tpl, c_owner, c_bundle):
            if first_conflict is not None and depart > depart_in and safe_upper is not None and safe_upper > depart_in:
                if len(self._range_cache) >= 4096:
                    self._range_cache.clear()
                rkey = (steps_tok, start_node, footprint, preserve_legacy_fifo)
                rlist = self._range_cache.get(rkey)
                entry = (depart_in, safe_upper, depart, first_conflict, c_tpl, f_tpl, c_owner, c_bundle, first_audit0)
                if rlist is None:
                    self._range_cache[rkey] = [entry]
                else:
                    if len(rlist) >= 4:
                        rlist.pop(0)
                    rlist.append(entry)

        if not build_claims:
            if use_cache:
                if len(self._plan_cache) >= 8192:
                    self._plan_cache.clear()
                self._plan_cache[cache_key] = (depart, first_conflict, True, None, None, audit_t, None, None, first_audit0)
                if not want_audit or audit_first_only:
                    _store_range(None, None, None, None)
            return depart, first_conflict, True

        claims_tpl_t, follow_tpl_t = self._build_claim_templates(sorted_needs, follow_needs, depart, footprint)
        bundle = (
            tuple(_Claim(res, s, e, owner) for res, s, e in claims_tpl_t),
            tuple((lr, gid, d, h, s, e, owner, fp) for lr, gid, d, h, s, e, fp in follow_tpl_t),
        )
        if use_cache:
            if len(self._plan_cache) >= 8192:
                self._plan_cache.clear()
            self._plan_cache[cache_key] = (depart, first_conflict, True, claims_tpl_t, follow_tpl_t, audit_t, owner, bundle, first_audit0)
            if not want_audit or audit_first_only:
                _store_range(claims_tpl_t, follow_tpl_t, owner, bundle)
        return depart, first_conflict, bundle

    def commit(self, claim_bundle):
        """Publish all leases together after checking them against existing tours."""
        if isinstance(claim_bundle, tuple) and len(claim_bundle) == 2 and (
            not claim_bundle[0] or isinstance(claim_bundle[0][0], _Claim)
        ) and not (claim_bundle[1] and isinstance(claim_bundle[1][0], _Claim)):
            claims, follow_claims = claim_bundle
        else:
            claims, follow_claims = claim_bundle, ()
        for claim in claims:
            if not self.table.is_node_free(claim.resource, Interval(claim.start, claim.end), 1):
                raise RuntimeError('Guarded tour changed before reservation commit')
        try:
            for claim in claims:
                self.table.reserve_node(claim.resource, Interval(claim.start, claim.end), claim.owner)
        except Exception:
            if claims:
                self.table.release_all(claims[0].owner)
            raise
        for claim in claims:
            entries = self.bookings[claim.resource]
            row = claim.start, claim.end, claim.owner
            insort(entries, row)
            if self.audit_exclusive:
                i = bisect_left(entries, row)
                conflicts = sum(owner != claim.owner and start < claim.end and claim.start < end
                                for start, end, owner in entries[max(0, i - 1):i + 2])
                self.exclusive_violations += conflicts
                if conflicts:
                    raise AssertionError(f'Overlapping exclusive lease: {claim.resource}')
        for lane_res, group_id, direction, headway_s, start, end, owner, *units in follow_claims:
            footprint = units[0] if units else 3
            insort(self.follow_bookings[lane_res], (start, end, direction, owner, headway_s, footprint))
            insort(self.follow_bookings[f'corridor:{group_id}'], (start, end, direction, owner))
        self.epoch += 1

    def release_tail(self, owner: str, after_s: int):
        """Trim an owner's future leases and save the original claims for rollback."""
        saved_bookings, kept_bookings = {}, {}
        for resource, entries in self.bookings.items():
            owned = [entry for entry in entries if entry[2] == owner]
            if owned:
                saved_bookings[resource] = owned
                kept_bookings[resource] = [
                    (start, min(end, after_s), owner) for start, end, _ in owned if start < after_s
                ]
        saved_follow, kept_follow = {}, {}
        for resource, entries in self.follow_bookings.items():
            owned = [entry for entry in entries if entry[3] == owner]
            if owned:
                saved_follow[resource] = owned
                kept_follow[resource] = [entry for entry in owned if entry[1] <= after_s]
        saved = saved_bookings, saved_follow
        if not saved_bookings and not saved_follow:
            return saved
        try:
            self.restore_tail(owner, (kept_bookings, kept_follow), purge_empty=True)
        except Exception:
            self.restore_tail(owner, saved, purge_empty=True)
            raise
        return saved

    def release_future(self, owner, after_s, *, trim_node=None):
        saved = ({r: [x for x in entries if x[2] == owner] for r, entries in self.bookings.items()},
                 {r: [x for x in entries if x[3] == owner] for r, entries in self.follow_bookings.items()})
        saved = tuple({r: entries for r, entries in layer.items() if entries} for layer in saved)
        retained = tuple({r: [x if r != trim_node else (x[0], min(x[1], after_s), x[2])
                              for x in entries if x[0] < after_s] for r, entries in layer.items()}
                         for layer in saved)
        self.restore_tail(owner, retained, purge_empty=True)
        return saved

    def release_owner(self, owner: str):
        """Idempotently revoke all nonnegative-time leases; return a rollback token."""
        return self.release_tail(owner, 0)

    def restore_tail(self, owner: str, saved_state, *, purge_empty: bool = False):
        """Atomically purge owner across ALL calendar resources and reinstate saved_state.

        Preserves v2.7.0 idempotent empty-token rollback semantics by default (`purge_empty=False`);
        transactional callers that may have committed replacement leases pass `purge_empty=True`.
        """
        bookings, follow_bookings = saved_state
        if not bookings and not follow_bookings and not purge_empty:
            return
        self.epoch += 1
        self.table.release_all(owner)
        for resource in list(self.bookings):
            others = [entry for entry in self.bookings[resource] if entry[2] != owner]
            if others:
                self.bookings[resource] = others
            else:
                del self.bookings[resource]
        for resource in list(self.follow_bookings):
            others = [entry for entry in self.follow_bookings[resource] if entry[3] != owner]
            if others:
                self.follow_bookings[resource] = others
            else:
                del self.follow_bookings[resource]
        for resource, entries in bookings.items():
            for start, end, _ in entries:
                self.table.reserve_node(resource, Interval(start, end), owner)
            if entries:
                self.bookings[resource] = sorted(self.bookings.get(resource, []) + list(entries))
        for resource, entries in follow_bookings.items():
            if entries:
                self.follow_bookings[resource] = sorted(self.follow_bookings.get(resource, []) + list(entries))

    def prune(self, now):
        """Remove only expired claims, including elapsed headway padding."""
        removed = False
        headway_mismatch = False
        for resource, entries in self.bookings.items():
            if entries:
                kept = [entry for entry in entries if entry[1] > now]
                if len(kept) != len(entries):
                    self.bookings[resource] = kept
                    removed = True
        for key, entries in self.follow_bookings.items():
            if entries:
                is_corr = key.startswith('corridor:')
                meta_h = 1 if is_corr else self.follow_meta.get(key, {}).get('headway_s', 1)
                kept = [entry for entry in entries
                        if entry[1] + (1 if is_corr else max(entry[4], 1)) > now]
                if len(kept) != len(entries):
                    if not is_corr and any(entry[4] < meta_h for entry in entries if entry[1] + max(entry[4], 1) <= now):
                        headway_mismatch = True
                    self.follow_bookings[key] = kept
                    removed = True
        self.table.purge_before(floor(now))
        if headway_mismatch:
            self._invalidate_plan_cache()
        elif removed:
            # Expired bookings (end <= now) cannot affect any query with ready >= now,
            # so preserve cached results for monotonic live dispatch while guarding
            # against any hypothetical backward-in-time query.
            cutoff = ceil(now)
            if cutoff > self._pruned_cutoff:
                self._pruned_cutoff = cutoff

    def restore(self, bookings, follow_bookings=None):
        """Rebuild the selected backend from the same canonical lease records."""
        self.epoch += 1
        self._invalidate_plan_cache()
        self.table = self.table_type()
        self.bookings = defaultdict(list, {key: list(values) for key, values in bookings.items()})
        self.follow_bookings = defaultdict(list, {key: list(values) for key, values in (follow_bookings or {}).items()})
        for key, entries in self.bookings.items():
            for a, b, owner in entries:
                self.table.reserve_node(key, Interval(a, b), owner)


def _clearance_units(edge: dict[str, Any], enforce_clearance: bool) -> int:
    """Map B7 compatible_classes onto discrete footprint limits when clearance is enforced."""
    comp = edge.get('compatible_classes')
    if not enforce_clearance or not comp:
        return 3
    comp_set = set(comp)
    if comp_set & {'Heavy_Bogie_AGV', 'Universal_Heavy_AGV', 'Frame_AGV'}:
        return 3
    if comp_set & {'Heavy_Wheelset_AGV', 'Medium_Coupler_AGV', 'Wheelset_AGV', 'Flex_Medium_AGV'}:
        return 2
    return 1


def _scenario_topology(
    scenario: ScenarioSpec, fleet_size: int, *, traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
    conflict_lock_mode: str = 'boundary', parking_berth_count: int | None = None,
    physical_feedback: bool = False, fixed_layout_contract: bool = False,
):
    """Adapt scenario graphs and B7 G3 traffic / parking / clearance contracts to RF-MARS."""
    if conflict_lock_mode not in {'boundary', 'legacy_union'}:
        raise ValueError('conflict_lock_mode must be boundary or legacy_union')
    nodes = {r['id']: Node(r['id'], r['x'], r['y'], 'traffic', 'junction', Capacity(1, 3))
             for r in scenario.nodes}
    if fixed_layout_contract:
        for row in scenario.nodes:
            slots = capacity_slots(row, 1)
            cap = row.get('capacity', {})
            units = cap.get('units', 3 * slots) if hasattr(cap, 'get') else 3 * slots
            nodes[row['id']] = replace(nodes[row['id']], kind=row.get('kind', row.get('type', 'junction')),
                                       capacity=Capacity(slots, units))
    wheelset_docks = ('D_TEARDOWN_1', 'D_INSPECTION_0', 'D_PREP_IN', 'D_PRESS_IN', 'D_FINISHING_0', 'D_STORAGE')
    facilities = {
        'railway01': ('D_DISASSEMBLY', 'D_BOGIE', 'D_WHEELSET', 'D_COUPLER', 'D_BRAKE', 'D_ASSEMBLY'),
        **dict.fromkeys(('railway02', 'wheelset_workshop_v2', 'MAP-02 v2'), wheelset_docks),
    }
    fallback_stops = (*_RAILWAY03_DOCKS[:5], _RAILWAY03_DOCKS[0])
    if scenario.scenario_id in {'ring', 'grid', 'hub'}:
        endpoints = tuple(sorted(nodes)[:len(STAGES)])
    else:
        endpoints = facilities.get(scenario.scenario_id, fallback_stops)
        if not set(endpoints).issubset(nodes):
            endpoints = fallback_stops
    if len(endpoints) != len(STAGES):
        raise ValueError(f'{scenario.scenario_id} does not expose the required RF-MARS facilities')
    stops = dict(zip(STAGES, endpoints))
    bundle_g4 = scenario.runtime_bundle.get('G4', {})
    stops.update({stage: dock for stage, dock in bundle_g4.get('stage_docks', {}).items()
                  if stage in STAGES and isinstance(dock, str) and dock in nodes})
    facilities_map = {stage: (dock,) for stage, dock in stops.items()}
    raw_stage_map = scenario.runtime_bundle.get('stage_map', {}) if scenario.asset_origin == 'CUSTOM_UPLOAD' else {}
    bay_groups = raw_stage_map or bundle_g4.get('stage_bay_groups', {})
    if not bay_groups:
        bay_groups = {row.get('id'): row.get('bay_ids', ()) for row in bundle_g4.get('stations', ())
                      if row.get('id') in STAGES and row.get('bay_ids')}
    if not bay_groups:
        bay_groups = bundle_g4.get('stage_docks', {})
    for stage, values in bay_groups.items():
        if stage in STAGES:
            bays = (values,) if isinstance(values, str) else tuple(values)
            if bays and all(bay in nodes for bay in bays):
                facilities_map[stage] = bays
                stops[stage] = bays[0]
    if fixed_layout_contract and not set(stops.values()).issubset(nodes):
        endpoints = dock_ids(scenario) or tuple(sorted(nodes))
        stops = {stage: endpoints[i % len(endpoints)] for i, stage in enumerate(STAGES)}
    if not set(stops.values()).issubset(nodes):
        raise ValueError(f'{scenario.scenario_id} does not expose the six RF-MARS facilities')

    groups = scenario.runtime_bundle.get('G3', {})
    follow_paths: dict[str, dict[str, Any]] = {}
    if traffic_mode == 'FOLLOW':
        for group in groups.get('headway_following', ()):
            for path_id in group.get('physical_path_ids', ()):
                follow_paths[path_id] = {
                    'group_id': group['id'],
                    'headway_s': max(1, ceil(float(group.get('headway_s', 3.0)))),
                }

    decomposed_access_locks: set[str] = set()
    if not fixed_layout_contract and traffic_mode == 'FOLLOW' and conflict_lock_mode == 'boundary':
        for group in groups.get('exclusive_lock', ()):
            gid = str(group.get('id', ''))
            pids = tuple(group.get('physical_path_ids', ()))
            if gid.endswith('_access_lock') and len(pids) >= 6:
                decomposed_access_locks.add(gid)
                for path_id in pids:
                    if '_row_' in path_id and path_id not in follow_paths:
                        row_prefix = path_id.split('__', 1)[0]
                        follow_paths[path_id] = {
                            'group_id': f'corridor_{row_prefix}',
                            'headway_s': max(3, ceil(float(group.get('headway_s', 3.0) or 3.0))),
                        }

    arcs, paths = [], defaultdict(set)
    resource_endpoints: dict[str, tuple[str, str]] = {}
    adj: dict[str, set[str]] = defaultdict(set)
    follow_meta: dict[str, dict[str, Any]] = {}
    follow_directions: dict[tuple[str, str, str], int] = {}
    corridor_lengths: dict[str, float] = defaultdict(float)
    restricted_edges = 0
    explicit_directions = {}
    for edge in scenario.edges:
        if 'forward' not in edge:
            continue
        physical_id = edge.get('physical_path_id', edge['id'])
        endpoints = tuple(sorted((edge['source'], edge['target'])))
        edge_key = (physical_id, endpoints, edge['source'], edge['target'])
        value = bool(edge['forward'])
        if edge_key in explicit_directions and explicit_directions[edge_key] != value:
            raise ValueError(f'Conflicting forward metadata for {edge_key}')
        explicit_directions[edge_key] = value
    for edge in scenario.edges:
        source, target = edge['source'], edge['target']
        pair = sorted((source, target))
        physical = edge.get('physical_path_id', edge['id'])
        resource = edge.get('resource') if fixed_layout_contract else None
        resource = resource or f'lane:{physical}:{pair[0]}:{pair[1]}'
        resource_endpoints[resource] = source, target
        adj[source].add(target)
        adj[target].add(source)
        length = edge.get('length_m', edge.get('s1_m', 0) - edge.get('s0_m', 0)) if fixed_layout_contract else edge.get('s1_m', 0) - edge.get('s0_m', 0)
        if length <= 0:
            a, b = nodes[source], nodes[target]
            length = max(0.1, dist((a.x, a.y), (b.x, b.y)))
        finfo = follow_paths.get(physical)
        cap_slots = 4 if finfo is not None else 1
        if fixed_layout_contract:
            cap_slots = capacity_slots(edge, cap_slots)
        max_units = edge.get('max_vehicle_units', _clearance_units(edge, enforce_clearance)) if fixed_layout_contract else _clearance_units(edge, enforce_clearance)
        restricted_edges += int(max_units < 3)
        speed = edge_speed(edge) if fixed_layout_contract else edge.get('v_max_mps', 1)
        arcs.append(Arc(source, target, resource, length, speed,
                        Capacity(cap_slots, 3 * cap_slots), max_vehicle_units=max_units))
        paths[physical].add(resource)
        if finfo is not None:
            if 'forward' in edge:
                direction = 1 if bool(edge['forward']) else -1
            else:
                direction = 1 if source < target else -1
            corridor_lengths[finfo['group_id']] += length
            follow_meta[resource] = {
                'group_id': finfo['group_id'],
                'headway_s': finfo['headway_s'],
                'capacity': min(cap_slots, max(2, int(max(12.0, length) // 3.0) + 1)),
                'max_units': arcs[-1].capacity.units,
            }
            follow_directions[(resource, source, target)] = direction
        if edge['two_way']:
            arcs.append(replace(arcs[-1], source=target, target=source))
            if finfo is not None:
                follow_directions[(resource, target, source)] = -direction

    locks = defaultdict(dict)
    exclusive_groups = list(groups.get('exclusive_lock', ()))
    if traffic_mode != 'FOLLOW':
        exclusive_groups.extend(groups.get('headway_following', ()))
    for group in exclusive_groups:
        locks[group['id']].update({resource: (0 if group in groups.get('headway_following', ()) else max(0, ceil(float(group['headway_s']))))
                                  for path in group['physical_path_ids'] for resource in paths[path]})
    if traffic_mode == 'FOLLOW':
        for group in groups.get('headway_following', ()):
            locks.setdefault(group['id'], {resource: max(1, ceil(float(group['headway_s'])))
                                           for path in group['physical_path_ids'] for resource in paths[path]})
    by_lane = defaultdict(list)
    for group_id, resources in locks.items():
        is_follow_only = traffic_mode == 'FOLLOW' and any(
            g['id'] == group_id for g in groups.get('headway_following', ())
        )
        if not is_follow_only and group_id not in decomposed_access_locks:
            for resource, gap in resources.items():
                by_lane[resource].append((f'group:{group_id}', gap))
    for first, second in groups.get('conflict_pairs', ()):
        key = f'conflict:{first}:{second}'
        resources = locks[first].keys() | locks[second].keys()
        if conflict_lock_mode == 'boundary':
            first_nodes = {node for resource in locks[first] for node in resource_endpoints[resource]}
            second_nodes = {node for resource in locks[second] for node in resource_endpoints[resource]}
            boundary_nodes = first_nodes & second_nodes
            if not boundary_nodes and first_nodes and second_nodes:
                across = {(node, neighbor) for node in first_nodes for neighbor in adj[node] & second_nodes}
                junctions = (
                    set().union(*(adj[node] for node in first_nodes))
                    & set().union(*(adj[node] for node in second_nodes))
                )
                boundary_nodes = {node for pair in across for node in pair} | junctions
            if boundary_nodes:
                resources = {
                    resource for resource in resources
                    if any(node in boundary_nodes for node in resource_endpoints[resource])
                }
        for resource in resources:
            by_lane[resource].append((key, 0))

    # Build distinct-coordinate staging berths anchored to G1 parking bays first, then overflow apron.
    obstacles = scenario.runtime_bundle.get('G1', {}).get('obstacles', ())

    def _in_obstacle(x: float, y: float) -> bool:
        return any(
            ob['bounds']['x_min_m'] < x < ob['bounds']['x_max_m']
            and ob['bounds']['y_min_m'] < y < ob['bounds']['y_max_m']
            for ob in obstacles
        )

    used_xy = {(round(n.x, 3), round(n.y, 3)) for n in nodes.values()}
    # The parked envelope must clear the entire through lane, including its endpoints.
    # Match the planar CBF radii and hard gap, with lattice rounding margin.
    parking_clearance_m = 0.50 + 0.40 + 0.52 + 0.08
    through_segments = set()
    if physical_feedback:
        for arc in arcs:
            a, b = nodes[arc.source], nodes[arc.target]
            dx, dy = b.x - a.x, b.y - a.y
            through_segments.add((a.x, a.y, dx, dy, dx * dx + dy * dy))
    parked_positions = []

    def point_segment_distance(x, y, segment):
        ax, ay, dx, dy, length_sq = segment
        t = min(1., max(0., ((x - ax) * dx + (y - ay) * dy) / length_sq)) if length_sq else 0.
        return dist((x, y), (ax + t * dx, ay + t * dy))

    def physically_clear(x, y):
        return (all(point_segment_distance(x, y, segment) >= parking_clearance_m for segment in through_segments)
                and all(dist((x, y), other) >= parking_clearance_m for other in parked_positions))

    def clear_parking_position(x, y):
        if not physical_feedback:
            return x, y
        if physically_clear(x, y):
            return x, y
        width, height = scenario.bounds_m
        for radius in range(1, 41):
            shell = ((i, j) for i in range(-radius, radius + 1) for j in range(-radius, radius + 1)
                     if max(abs(i), abs(j)) == radius)
            for i, j in sorted(shell, key=lambda pair: (pair[0] ** 2 + pair[1] ** 2, pair)):
                cx, cy = round(x + .5 * i, 3), round(y + .5 * j, 3)
                if (1.5 <= cx <= width - 1.5 and 1.5 <= cy <= height - 1.5
                        and not _in_obstacle(cx, cy) and physically_clear(cx, cy)):
                    return cx, cy
        raise ValueError(f'No clear parking position near {(x, y)}')

    park_anchors = sorted(
        nid for nid in nodes
        if ('parking_charging_approach_' in nid or 'staging_buffers_approach_' in nid
            or nid.endswith('_PARK') or 'park' in nid.lower())
        and nid not in stops.values()
    )
    if not park_anchors:
        park_anchors = sorted(stops.values())

    authored_bays = [
        b for b in scenario.bays
        if any(tok in str(b.get('id', '')).lower() for tok in ('stag', 'park', 'charg', 'standby'))
    ]
    bound_homes = {b.get('node_id') for b in authored_bays if b.get('node_id') in nodes and
                   any(r['id'] == b.get('node_id') and r.get('kind', r.get('type')) in
                       {'parking', 'staging', 'standby'} for r in scenario.nodes)}
    berth_specs: list[tuple[str, float, float, str, int]] = []
    for idx, bay in enumerate(authored_bays):
        if bay.get('node_id') in bound_homes:
            continue
        b = bay['bounds']
        cx = round(0.5 * (float(b['x_min_m']) + float(b['x_max_m'])), 3)
        cy = round(0.5 * (float(b['y_min_m']) + float(b['y_max_m'])), 3)
        if fixed_layout_contract and ((cx, cy) in used_xy or _in_obstacle(cx, cy)
                                      or (physical_feedback and not physically_clear(cx, cy))):
            continue
        while (cx, cy) in used_xy:
            cy = round(cy + 0.5, 3)
        cx, cy = clear_parking_position(cx, cy)
        if physical_feedback:
            parked_positions.append((cx, cy))
        anchor = min(park_anchors, key=lambda nid: dist((nodes[nid].x, nodes[nid].y), (cx, cy)))
        berth_specs.append((f'rf-mars-parking-{idx}', cx, cy, anchor, idx == 0))
        used_xy.add((cx, cy))

    authored_homes = [r['id'] for r in scenario.nodes if (fixed_layout_contract or r['id'] in bound_homes) and
                      r.get('kind', r.get('type')) in {'parking', 'staging', 'standby'} and capacity_slots(r)]
    authored_slots = len(berth_specs) + sum(nodes[n].capacity.slots for n in authored_homes)
    if fixed_layout_contract and fleet_size > authored_slots:
        raise ValueError(f'{scenario.scenario_id}: fleet {fleet_size} exceeds {authored_slots} usable authored slots')
    overflow_vehicles = 0 if fixed_layout_contract else max(0, fleet_size - authored_slots)
    overflow_berths = 0
    per_overflow_slots = 1
    if overflow_vehicles > 0:
        overflow_berths = min(overflow_vehicles, max(8, (overflow_vehicles + 3) // 4))
        if parking_berth_count is not None:
            if not len(authored_bays) < parking_berth_count <= len(authored_bays) + 100:
                raise ValueError('Requested parking design requires authored plus overflow berths')
            overflow_berths = parking_berth_count - len(authored_bays)
        per_overflow_slots = max(1, ceil(overflow_vehicles / overflow_berths))
        width_m = float(scenario.bounds_m[0] or 180.0)
        for k in range(overflow_berths):
            anchor = park_anchors[k % len(park_anchors)]
            base = nodes[anchor]
            col, row = divmod(k, 8)
            cx = round(min(max(2.0, base.x + (col + 1) * 4.2), max(4.0, width_m - 2.0)), 3)
            cy = round(max(2.0, base.y + (row - 3.5) * 4.2), 3)
            while (cx, cy) in used_xy or _in_obstacle(cx, cy):
                cy = round(cy + 2.1, 3)
                if cy > (scenario.bounds_m[1] or 110.0) - 1.5:
                    cy = 2.0
                    cx = round(cx + 2.1, 3)
            cx, cy = clear_parking_position(cx, cy)
            if physical_feedback:
                parked_positions.append((cx, cy))
            berth_specs.append((f'rf-mars-parking-overflow-{k}', cx, cy, anchor, False))
            used_xy.add((cx, cy))
            overflow_vehicles = max(0, overflow_vehicles)

    # Distribute total capacity across authored + overflow berths so fleet fits without coordinate duplication.
    authored_cap = 1 if overflow_berths > 0 or len(berth_specs) >= fleet_size else max(1, ceil(fleet_size / max(1, len(berth_specs))))
    if authored_bays and overflow_berths == 0 and len(authored_bays) < fleet_size:
        authored_cap = ceil(fleet_size / len(authored_bays))
    homes = list(authored_homes)
    for home, cx, cy, anchor, _ in berth_specs:
        is_overflow = 'overflow' in home
        cap = 1 if fixed_layout_contract else (4 if parking_berth_count is not None else (per_overflow_slots if is_overflow else authored_cap))
        nodes[home] = Node(home, cx, cy, 'traffic', 'staging', Capacity(cap, 3 * cap))
        lane = f'lane:{home}'
        spur_len = max(1.0, dist((nodes[anchor].x, nodes[anchor].y), (cx, cy)))
        arc = Arc(anchor, home, lane, spur_len, 1.0, Capacity(cap, 3 * cap))
        arcs.extend((arc, replace(arc, source=home, target=anchor)))
        homes.append(home)

    if physical_feedback and any(n.startswith(('codesign_', 'apron_')) for n in nodes):
        # Reserve the approach and exit together at added junctions and decoupled docks.
        # The radius includes the CBF hard clearance and its two-second prediction envelope.
        segments = {}
        for arc in arcs:
            a, b = nodes[arc.source], nodes[arc.target]
            dx, dy = b.x - a.x, b.y - a.y
            segments[arc.resource] = (a.x, a.y, dx, dy, dx * dx + dy * dy)
        for node in nodes.values():
            if node.kind == 'staging' or not node.id.startswith(('codesign_', 'apron_', 'D_', 'parking_charging_access_')):
                continue
            nearby = [lane for lane, segment in segments.items()
                      if point_segment_distance(node.x, node.y, segment) <= 3.6]
            lock = f'conflict:physical_approach:{node.id}'
            by_lane[f'node:{node.id}'].append((lock, 1))
            for lane in nearby:
                by_lane[lane].append((lock, 1))

    authored_count = len(berth_specs) - overflow_berths + sum(nodes[n].capacity.slots for n in authored_homes)
    staging_coords = [(nodes[h].x, nodes[h].y) for h in homes]
    parking_audit = dict(
        authored_berths=authored_count,
        overflow_berths=overflow_berths,
        allocated_berths=len(homes),
        requested_fleet=fleet_size,
        overflow_vehicles=max(0, fleet_size - authored_count),
        adequate_authored_only=fleet_size <= authored_count,
        duplicate_coordinates=len(staging_coords) - len(set(staging_coords)),
    )
    clearance_audit = dict(
        enforce_clearance=enforce_clearance,
        restricted_edges=restricted_edges,
        total_edges=len(scenario.edges), decomposed_access_locks=tuple(sorted(decomposed_access_locks)),
    )
    if fixed_layout_contract:
        enabled = {(e['source'], e['target']) for e in allowed_edges(scenario)}
        enabled.update((e['target'], e['source']) for e in allowed_edges(scenario) if e.get('two_way'))
        arcs = [a for a in arcs if (a.source, a.target) in enabled or a.resource.startswith('lane:rf-mars-parking-')]
        parking_audit.update(authored_berths=authored_slots, overflow_vehicles=0, adequate_authored_only=True)
    topology = Topology(scenario.scenario_id, (Zone('traffic', 'Traffic', 'traffic', ()),),
                        nodes, tuple(arcs), facilities_map, tuple(homes))
    return topology, {key: tuple(sorted(values)) for key, values in by_lane.items()}, follow_meta, follow_directions, parking_audit, clearance_audit


@dataclass(frozen=True)
class EngineCheckpoint:
    """In-process snapshot of the event frontier, mutable model and reservations."""

    clock: ClockCheckpoint
    model: dict[str, Any]
    bookings: dict
    owner: object
    follow_bookings: dict = None
    policy_audits: dict = None
    r3_state: Any = None
    carrier_obstructions: dict | None = None
    calendar_closures: dict | None = None
    traffic_treatment: Any = None
    v400_state: ControlState | None = None
    v400_last_control_tick: int = -1
    v400_metrics: dict[str, int] | None = None
    reservation_epoch: int | None = None


if TYPE_CHECKING:
    from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig


PIN_GROUP = {
    'disassembly': 'disassembly', 'assembly': 'assembly', 'bogie': 'bogie',
    'bogie_disassemble': 'bogie', 'bogie_core': 'bogie', 'bogie_reassemble': 'bogie',
    'wheelset': 'wheelset', 'coupler': 'coupler', 'brake_valve': 'brake_valve',
}


class RFMarsEngine(Simulator):
    """Run the existing four-branch RF-MARS model on a virtual clock."""

    def __init__(self, topology: str | Topology | ScenarioSpec = 'MAP01_v2',
                 workload: Workload | None = None, config: RunConfig = RunConfig(), *,
                 clock: VirtualClock | None = None, shift_calendar: ShiftCalendar | None = None,
                 reservation_backend: str = 'auto', headway=None, dispatch_policy=None, rolling_policy=None,
                 rolling_policy_fleet_override: bool = True,
                 traffic_mode: str = 'FOLLOW', enforce_clearance: bool = True,
                 conflict_lock_mode: str = 'boundary', bay_capacity_mode: str = 'b7_single_dock',
                 fleet_model: str = 'legacy_nested', dispatch_chaining: bool = False,
                 admission_control_mode: str = 'legacy_fifo', physical_feedback: bool = False, dock_policy=None,
                 supply_dispatch_mode: str = 'joint',
                 kitting_mode: str = 'INTERCHANGEABLE_POOL',
                 process_topology_mode: str = 'flat_4branch',
                 wms_inventory_mode: str = 'legacy_accounting',
                 asrs_physical_dispatch: bool = False,
                 f2_disturbance_profile: str = 'nominal',
                 release_policy: str = 'static',
                 wip_cap: int = 6,
                 couple_wheelset_line: bool = False, on_wheelset_disassembled=None, on_wheelset_outbound_delivered=None,
                 on_wheelset_transport_event=None, on_subline_event=None,
                 on_material_gate=None, on_asrs_event=None,
                 integrated_config: IntegratedScheduleConfig | None = None,
                 coupled_wheelset_work_s: float | None = None, hj_coopt: HJCoOptConfig | None = None,
                 due_allowance_multiplier: float | None = None, corridor_capacity_factor: int = 1,
                 corridor_lock_padding_factor: float = 1.0, parking_design_fleet_size: int | None = None,
                 wagon_due_overrides=None, wagon_class_overrides=None, forced_wheelset_rework=(), causal_rework=False,
                 enable_commitment_preemption: bool = False, parking_berth_count: int | None = None,
                 home_berth_placement: str = 'distributed_balanced',
                 commitment_policy: CommitmentPolicyConfig | None = None, has_pickup_receipt=None,
                 enable_pdg_liveness: bool = False, traffic_planner_mode: str = 'T0_contiguous',
                 traffic_audit: bool = False, traffic_native: bool = True, preserve_legacy_t0_timing: bool = True,
                 enable_online_crc_lns: bool = False, online_crc_lns_config: OnlineCRCLNSConfig | None = None,
                 enable_dynamic_recovery: bool = False, dynamic_recovery_config: DynamicRecoveryConfig | None = None,
                 authority_level: str | None = None, enable_smart_chaining: bool = False,
                 enable_fixed_layout_convoy: bool = False, enable_a1_traffic_org: bool = False,
                 fixed_layout_contract: bool = False, on_material_admission=None, authority_baseline=None,
                 enable_mix_guarded_chaining: bool = False, a1_mode: str = 'v1',
                 od_demands=None, enforce_a1_v2_gates: bool = True,
                 enable_core_sched_joint: bool = False, core_sched_config: "CoReSchedJointConfig | None" = None,
                 enable_online_m4: bool = False, enable_corridor_evacuation: bool = False,
                 v400_flags: V400Flags | None = None, deterministic_v400_budget: bool = False,
                                                     stage_pipeline_specs: Mapping[str, Mapping[str, Any]] | None = None,
                  unified_coord_mode: Literal[
                      'off', 'order_only', 'match_only', 'joint_no_price', 'dual_priced',
                      'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh',
                      'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
                      'multistep_alns', 'multistep_cpsat',
                      'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
                      'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
                  ] = 'off',
                  enable_fast_cvcr_tx: bool = False,
                  unified_coord_config: UnifiedCoordConfig | None = None,
                  uok_budget_ms: float = 100.0,
                  uok_max_evals: int = 256,
                  uok_gamma_hall: float = 150.0,
                  uok_rh_config: Any = None,
                  decision_latency_mode: Literal['zero', 'fixed_s', 'measured_wall'] = 'zero',
                  decision_latency_s: float = 0.0):
        """Resolve one guarded topology, shift calendar and reservation backend."""
        _valid_coord_modes = {
            'off', 'order_only', 'match_only', 'joint_no_price', 'dual_priced',
            'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh',
            'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
            'multistep_alns', 'multistep_cpsat',
            'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
            'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
        }
        if unified_coord_mode not in _valid_coord_modes:
            raise ValueError(f'unified_coord_mode must be one of {sorted(_valid_coord_modes)}')
        if decision_latency_mode not in {'zero', 'fixed_s', 'measured_wall'}:
            raise ValueError(f'Invalid decision_latency_mode: {decision_latency_mode!r}')
        if decision_latency_s < 0.0:
            raise ValueError('decision_latency_s must be nonnegative')
        self.unified_coord_mode = unified_coord_mode
        # Set only by the serialized physical driver's opt-in C1 bridge.
        self._physical_policy = None
        self._is_stage_g_mode = unified_coord_mode in {
            'uok_phys', 'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone',
            'multistep_alns', 'multistep_cpsat',
            'uok_rh', 'uok_rh_det', 'uok_rh_no_hall', 'uok_rh_no_val',
            'uok_rh_no_crn', 'uok_rh_lex', 'he2022_ma', 'ren2022_gpso',
        }
        self.enable_fast_cvcr_tx = bool(enable_fast_cvcr_tx)
        self._unified_coord_cfg = unified_coord_config if unified_coord_config is not None else UnifiedCoordConfig()
        self._uok_budget_ms = float(uok_budget_ms)
        self._uok_max_evals = int(uok_max_evals)
        self._uok_gamma_hall = float(uok_gamma_hall)
        if uok_rh_config is not None:
            from amr_sched.algorithms.uok_rh import UokRhConfig
            if not isinstance(uok_rh_config, (UokRhConfig, Mapping)):
                raise TypeError('uok_rh_config must be None, UokRhConfig, or a mapping of overrides')
        self._uok_rh_config_override = (
            dict(uok_rh_config) if isinstance(uok_rh_config, Mapping) else uok_rh_config
        )
        self.decision_latency_mode = decision_latency_mode
        self.decision_latency_s = float(decision_latency_s)
        self._latency_fsm_state: str = 'IDLE'
        self._latency_replan_pending: bool = False
        self._latency_plan_generation = 0
        self._latency_plan: dict[str, Any] | None = None
        self._decision_span_samples_ms: list[float] = []
        self._uok_preferred_stations: dict[tuple[int, str], str] = {}
        self._uok_bay_ranks: dict[tuple[int, str], int] = {}
        self._latency_metrics: dict[str, Any] = {
            'plans_scheduled': 0, 'plans_applied': 0, 'stale_actions_rejected': 0,
            'full_plans_stale': 0, 'replan_coalesced': 0, 'total_latency_s': 0.0, 'max_latency_s': 0.0,
            'plans_stale': 0, 'plans_noop': 0, 'plans_horizon_censored': 0,
            'duplicate_callbacks_rejected': 0,
            'decision_span_ms': {
                'count': 0, 'total_ms': 0.0, 'p50_ms': 0.0, 'p95_ms': 0.0, 'max_ms': 0.0,
            },
        }
        self._uok_metrics: dict[str, Any] = {
            'solves': 0, 'improved': 0, 'bay_moves_accepted': 0,
            'transport_moves_accepted': 0, 'evals_used': 0, 'cpsat_optimal': 0, 'cpsat_timeouts': 0,
            'uok_rh_commits': 0, 'uok_rh_gate_rejects': 0,
            'uok_rh_candidates_screened': 0, 'uok_rh_candidates_rolled_out': 0,
            'uok_rh_last_gate_reason': '', 'uok_rh_last_stop_reason': '',
        }
        self._action_marginal_cfg = ActionMarginalConfig()
        self._dual_price_field: DualPriceField | None = None
        self._unified_last_price_tick: int = -1
        self._unified_tx_stats: dict[str, Any] = {}
        self._pending_tx_batch: dict[str, Any] | None = None
        self._unified_coord_metrics: dict[str, int] = {
            'price_updates': 0, 'match_calls': 0, 'selection_competition_epochs': 0,
            'assignment_changed_epochs': 0, 'action_changed_assignment_epochs': 0,
            'action_cap_hit_edges': 0, 'displacement_guard_fallbacks': 0,
            'toll_clipped_edges': 0, 'price_clipped_bins_total': 0,
            'repair_triggered_epochs': 0, 'repair_improved_epochs': 0,
            'repair_optimality_proven_epochs': 0, 'repair_budget_exhausted_epochs': 0,
            'repair_kitting_swaps': 0, 'repair_carrier_swaps': 0,
            'repair_evals_used': 0, 'repair_n_objective': 0,
            'repair_n_lower_bound': 0, 'repair_n_swap_attempts': 0,
        }
        self._deterministic_v400_budget = deterministic_v400_budget
        self._v400_latencies_ms = {
            'externality': [], 'lns2_pbs': [], 'wink_tpg': [], 'dual_price': [],
            'unified_match': [], 'unified_tx': [], 'camv_eval': [], 'exact_repair': [],
            'dispatch_e2e': [], 'decision_solver': [],
        }
        self.v400_flags = v400_flags
        self._v400_enabled = bool(v400_flags is not None and v400_flags.any_enabled)
        self._v400_state = ControlState() if self._v400_enabled else None
        self._v400_forecast = None
        self._v400_last_control_tick = -1
        self._v400_last_release_by_bay = {}
        self._v400_metrics = {
            'shadow_price_updates': 0,
            'conwip_throttled': 0,
            'charge_deferrals': 0,
            'externality_matches': 0,
            'lns2_pbs_triggered': 0,
            'lns2_pbs_committed': 0,
            'lns2_pbs_rejected': 0,
            'wink_tpg_coordinated': 0,
            'wink_tpg_cycle_fallbacks': 0,
            'learned_shadow_evals': 0,
            'learned_shadow_agreements': 0,
            'learned_promoted_selections': 0,
        } if self._v400_enabled else {}
        self._v400_learned_model = None
        self._v400_learned_promoted = False
        if self._v400_enabled:
            self._m4_telemetry_counts = Counter()
            self._m4_eval_latencies_ms = []
        if enable_online_m4:
            from amr_sched.algorithms.core_sched_joint import CoReSchedJointConfig
            enable_core_sched_joint = True
            core_sched_config = replace(core_sched_config or CoReSchedJointConfig(), enable_online_m4=True)
        if a1_mode not in ('v1', 'v2'):
            raise ValueError('Unknown A1 traffic organization mode')
        authority = AuthorityGuard.require_traffic_organization(authority_level, enable_a1_traffic_org or a1_mode == 'v2')
        enable_a1_traffic_org = enable_a1_traffic_org or a1_mode == 'v2'
        self._mix_guarded_chaining = (enable_mix_guarded_chaining
                                      or bool(hj_coopt and hj_coopt.enable_mix_guarded_chaining))
        if self._mix_guarded_chaining:
            if authority not in (None, OptimizationAuthority.A0_FIXED_STRICT):
                raise PermissionError('Mix-guarded chaining requires A0_FIXED_STRICT')
            enable_smart_chaining = True
        if enable_core_sched_joint and authority not in (None, OptimizationAuthority.A0_FIXED_STRICT):
            raise PermissionError('CoRe-Sched joint optimization requires A0_FIXED_STRICT')
        fixed_layout_contract = bool(fixed_layout_contract or enable_smart_chaining or enable_fixed_layout_convoy
                                     or enable_a1_traffic_org or enable_core_sched_joint
                                     or authority == OptimizationAuthority.A0_FIXED_STRICT)
        self.authority_level = (OptimizationAuthority.A0_FIXED_STRICT
                                if authority is None and fixed_layout_contract else authority)
        if fixed_layout_contract and (not enforce_clearance or corridor_capacity_factor != 1 or
                                      corridor_lock_padding_factor != 1 or parking_berth_count is not None or
                                      parking_design_fleet_size is not None):
            raise PermissionError('Fixed-layout dispatch requires authored capacities, clearance and parking')
        if config.policy != 'guarded':
            raise ValueError('The unified engine requires guarded execution')
        if reservation_backend not in {'auto', 'native', 'python_fallback'}:
            raise ValueError('Unknown reservation backend')
        if traffic_mode not in {'FOLLOW', 'PATH_LOCK'}:
            raise ValueError('traffic_mode must be FOLLOW or PATH_LOCK')
        if conflict_lock_mode not in {'boundary', 'legacy_union'}:
            raise ValueError('conflict_lock_mode must be boundary or legacy_union')
        if bay_capacity_mode not in {'b7_single_dock', 'g4_parallel_bays'}:
            raise ValueError('bay_capacity_mode must be b7_single_dock or g4_parallel_bays')
        if fleet_model not in {'legacy_nested', 'non_nested_5class'}:
            raise ValueError('fleet_model must be legacy_nested or non_nested_5class')
        if type(rolling_policy_fleet_override) is not bool:
            raise ValueError('rolling_policy_fleet_override must be bool')
        if admission_control_mode not in {'legacy_fifo', 'escrow_gated'}:
            raise ValueError('admission_control_mode must be legacy_fifo or escrow_gated')
        if supply_dispatch_mode not in {'joint', 'sequential_decoupled'}:
            raise ValueError('supply_dispatch_mode must be joint or sequential_decoupled')
        if process_topology_mode not in {'flat_4branch', 'nested_blocks'}:
            raise ValueError('process_topology_mode must be flat_4branch or nested_blocks')
        if wms_inventory_mode not in {'legacy_accounting', 'strict_causal'}:
            raise ValueError('wms_inventory_mode must be legacy_accounting or strict_causal')
        if f2_disturbance_profile not in {'nominal', 'perturbed'}:
            raise ValueError('f2_disturbance_profile must be nominal or perturbed')
        if release_policy not in {'static', 'conwip_gated', 'rho_release'}:
            raise ValueError('release_policy must be static, conwip_gated, or rho_release')
        native = reservation_backend != 'python_fallback' and is_rust_core_available()
        if reservation_backend == 'native' and not native:
            raise RuntimeError('Rust reservation core is unavailable')
        self.backend = 'native' if native else 'python_fallback'
        self.fallback_reason = (None if native else 'forced by configuration' if reservation_backend ==
                                'python_fallback' else 'Rust reservation core is unavailable')
        if traffic_planner_mode not in MODES:
            raise ValueError('Unknown traffic planner mode')
        if traffic_planner_mode != T0 and (not enforce_clearance or corridor_capacity_factor != 1
                                           or corridor_lock_padding_factor != 1):
            raise ValueError('Opt-in traffic planners require unchanged G3 constraints')
        self.traffic_mode = traffic_mode
        self.traffic_planner_mode = traffic_planner_mode
        self._preserve_legacy_t0_timing = preserve_legacy_t0_timing and traffic_planner_mode == T0
        self._traffic_audit = traffic_audit or traffic_planner_mode != T0
        self._traffic_counts = Counter()
        self._traffic_search_funnel = []
        self._traffic_latency_ns = []
        self._traffic_shifts = ()
        self._traffic_waiting = {}
        self._traffic_attribution = Counter()
        self._traffic_incremental = Counter()
        self._traffic_primary_attribution = Counter()
        self._traffic_observations = deque(maxlen=32)
        self._berth_pending = {}
        self._corridor_evacuation = bool(enable_corridor_evacuation
                                         or (hj_coopt and getattr(hj_coopt, 'enable_corridor_evacuation', False)))
        self._evacuation_returns: dict[int, Any] = {}
        # Per-carrier set of sealed resources the carrier is allowed to re-enter on a
        # marked reverse-evacuation step (R2 P0.4).  Empty for every ordinary tour.
        self._evacuation_exempt: dict[int, frozenset[str]] = {}
        self._frozen_carrier_steps: dict[int, Any] = {}
        self._meso = None
        self._traffic_etas = {}
        self._material_priority_jobs = set()
        self._traffic_feedback = bool(hj_coopt and hj_coopt.enable_traffic_production_feedback)
        self._online_crc_lns = OnlineCRCLNSCoordinator(online_crc_lns_config) if enable_online_crc_lns else None
        self._dynamic_recovery = (SelectiveDynamicRecoveryController(dynamic_recovery_config)
                                  if enable_dynamic_recovery else None)
        self._on_material_admission = on_material_admission
        self._core_sched_joint = None
        self._joint_guidance = UnifiedJointProposal(0, 0, (), (), (), (), frozenset())
        self._joint_proposal_counts = Counter()
        self._joint_station_entered = {}
        if enable_core_sched_joint:
            from amr_sched.algorithms.core_sched_joint import CoReSchedJointController
            self._core_sched_joint = CoReSchedJointController(core_sched_config)
        self._causal_rework = (causal_rework or fixed_layout_contract or enable_online_crc_lns
                               or enable_dynamic_recovery or enable_core_sched_joint)
        self._rework_revealed = set()
        self._forecast_unrevealed_rework = frozenset()
        self._online_station_assignments = {}
        if (traffic_planner_mode in (*PRICED_ROUTING, *PRICED_DISPATCH) or self._traffic_feedback or enable_online_crc_lns
                or (hj_coopt and hj_coopt.enable_kitting_balanced_dispatch)):
            from .meso_traffic_bridge import MesoTrafficBridge
            self._meso = MesoTrafficBridge()
        self.enforce_clearance = enforce_clearance
        self.conflict_lock_mode = conflict_lock_mode
        self.bay_capacity_mode = bay_capacity_mode
        self.fleet_model = fleet_model
        self.dispatch_chaining = bool(dispatch_chaining or enable_smart_chaining)
        self._chained_dispatches = 0
        self._chained_start_nodes: dict[int, str] = {}
        self.admission_control_mode = admission_control_mode
        self.supply_dispatch_mode = supply_dispatch_mode
        self.job_granted_s: dict[int, float] = {}
        self._admission_deferred = 0
        self._escrow_retry_at: set[int] = set()
        self.physical_feedback = bool(physical_feedback)
        self.process_topology_mode = process_topology_mode
        self.wms_inventory_mode = wms_inventory_mode
        self.asrs_physical_dispatch = bool(asrs_physical_dispatch)
        self.f2_disturbance_profile = f2_disturbance_profile
        self.release_policy = release_policy
        self.wip_cap = max(1, int(wip_cap))
        self._release_hold_queue = []
        self._last_wagon_offer_s = self._release_burst_until_s = -float('inf')
        self._wagon_admitted_s: dict[int, float] = {}
        self._bogie_phase_done: dict[int, set[str]] = {}
        self._nested_wheelset_returned: set[int] = set()
        self._material_held_wagons: dict[str, tuple[str, str, Any]] = {}
        self._asrs_dispatch_acks = {}
        self._expedite_acks = {}
        self._asrs_job_meta: dict[int, dict[str, Any]] = {}
        self._op_start_s: dict[tuple[int, str], float] = {}
        self.eligible_planar_motion_steps = 0
        self.cbf_evaluations = 0
        self.cbf_recheck_evaluations = 0
        self._cbf_added_delay_s = 0
        self._cbf_safe_stops = 0
        self._cbf_speed_interventions = 0
        self._cbf_unapplied_interventions = 0
        self._cbf_safe_retreats = 0
        self._announced_events = set()
        self._physical_hazards: list[tuple[float, float, Circle]] = []
        self._servo_dock_calls = 0
        self._servo_dock_steps = 0
        self._servo_dock_cache = {}
        self._path_steps_cache = {}
        self._tour_steps_cache = {}
        self._probe_cache = {}
        self._probe_epoch = -1
        self._lane_started_s = {}
        self._fixed_layout_lane_use = {}
        self._couple_wheelset_line = couple_wheelset_line
        self.kitting_mode = str(getattr(kitting_mode, 'value', kitting_mode))
        self._on_wheelset_disassembled = on_wheelset_disassembled
        self._on_wheelset_outbound_delivered = on_wheelset_outbound_delivered
        self._on_wheelset_transport_event = on_wheelset_transport_event
        self._on_subline_event = on_subline_event
        self._on_material_gate = on_material_gate
        self._on_asrs_event = on_asrs_event
        locks: dict[str, tuple] = {}
        follow_meta: dict[str, dict[str, Any]] = {}
        follow_directions: dict[tuple[str, str, str], int] = {}
        self._parking_audit = dict(
            authored_berths=0, overflow_berths=0, allocated_berths=0, requested_fleet=config.fleet_size,
            overflow_vehicles=0, adequate_authored_only=True, duplicate_coordinates=0,
        )
        self._clearance_audit = dict(enforce_clearance=enforce_clearance, restricted_edges=0, total_edges=0)
        if home_berth_placement not in {'clustered_legacy', 'distributed_balanced'}:
            raise ValueError('Unknown home berth placement')
        self.home_berth_placement = home_berth_placement
        self._scenario_bounds_m = (180.0, 110.0)
        if isinstance(topology, str):
            topology = load_scenario(topology)
        bundle = getattr(topology, 'runtime_bundle', {})
        stage_port_pairs = dict(bundle.get('stage_port_pairs', {}))
        self.stage_pipeline_specs = deepcopy(dict(
            bundle.get('G4', {}).get('stage_pipeline_specs', {})
            if stage_pipeline_specs is None else stage_pipeline_specs))
        for stage, spec in self.stage_pipeline_specs.items():
            positions = int(spec['positions'])
            if positions < 1 or float(spec.get('entry_headway_s', 0)) < 0:
                raise ValueError('Pipeline positions and entry headway must be nonnegative with at least one position')
            service_s = spec.get('position_service_s')
            weights = spec.get('position_weights')
            values = service_s if service_s is not None else (weights if weights is not None else (1,) * positions)
            if len(values) != positions or any(not isfinite(float(d)) or float(d) < 0 for d in values):
                raise ValueError('Pipeline service times or weights must match its positions and be finite and nonnegative')
        self._pipelines = {}
        self._station_pins: dict[tuple[int, str], str] = {}
        self._station_eta_cache = {}
        AuthorityGuard.verify_runtime(self.authority_level, topology, fixed=fixed_layout_contract,
                                      track_a=enable_smart_chaining or enable_fixed_layout_convoy or enable_a1_traffic_org,
                                      baseline=authority_baseline)
        if enable_a1_traffic_org and not isinstance(topology, ScenarioSpec):
            raise TypeError('A1 requires an authored ScenarioSpec')
        if a1_mode == 'v2':
            self._traffic_organization = organize_traffic_v2(
                topology, od_demands=od_demands, fleet_size=config.fleet_size,
                enforce_choke_and_stretch_gates=enforce_a1_v2_gates)
        else:
            self._traffic_organization = organize_traffic(topology) if enable_a1_traffic_org else None
        if self._traffic_organization:
            topology = self._traffic_organization.spec
        self._fixed_layout_contract = fixed_layout_contract
        self._fixed_layout_spec = topology if fixed_layout_contract and isinstance(topology, ScenarioSpec) else None
        safe_nodes = ()
        self._custom_vehicle = None
        authored_arc_spec = self._fixed_layout_spec
        self._authored_asrs_dock = None
        if isinstance(topology, ScenarioSpec):
            self._authored_asrs_dock = topology.runtime_bundle.get('G4', {}).get('stage_docks', {}).get('asrs')
            if topology.runtime_bundle.get('G4', {}).get('stage_docks'):
                authored_arc_spec = topology
            safe_nodes = tuple(n['id'] for n in topology.nodes if n.get('is_safe_wait', n.get('safe_wait',
                n.get('kind') in {'staging', 'wait_area'})) and n.get('kind', n.get('type')) in {
                    'staging', 'wait_area', 'safe_wait', 'parking', 'standby'} and
                len({e['target'] if e['source'] == n['id'] else e['source'] for e in topology.edges
                     if n['id'] in (e['source'], e['target'])}) == 1)
            self._scenario_bounds_m = tuple(float(v) for v in topology.bounds_m) if all(topology.bounds_m) else (180.0, 110.0)
            if fixed_layout_contract and topology.asset_origin == 'CUSTOM_UPLOAD' and not workload.wagons:
                from .custom_map_registry import _ab_graph
                disabled = set(topology.runtime_bundle.get(OVERLAY, {}).get('disabled_arcs', ()))
                # The MV3 probe deliberately uses a single declared profile, with
                # authored route restrictions enforced by the map adapter.
                router, cid, vehicle, arc_edges, _, _, all_arcs, locks, follow_meta, follow_directions = _ab_graph(
                    topology, 'standard', None, set() if a1_mode == 'v2' else disabled)
                if a1_mode == 'v2':
                    # The custom A/B adapter also accepts physical path IDs as
                    # obstructions. A1 restricts only the certified arc IDs.
                    all_arcs = tuple(a for a in all_arcs if arc_id(
                        arc_edges[a.source, a.target, a.resource]) not in disabled)
                raw = topology
                net = router.topology
                homes = net.staging
                if config.fleet_size > sum(net.nodes[n].capacity.slots for n in homes):
                    raise ValueError('Custom fleet exceeds authored parking capacity')
                arcs = tuple(a for a in all_arcs if a in net.arcs or a.target in homes and
                             any(reverse.source == a.target and reverse.target == a.source and
                                 reverse.resource == a.resource for reverse in net.arcs))
                nodes = {n: replace(row, zone='traffic') for n, row in net.nodes.items()}
                authored_docks = tuple(n for n in dock_ids(raw) if n not in homes)
                endpoints = authored_docks or tuple(sorted(set(nodes) - set(homes)))
                facilities = {stage: tuple(net.facilities.get(stage, (endpoints[i % len(endpoints)],)))
                              for i, stage in enumerate(STAGES)}
                topology = Topology(raw.scenario_id, (Zone('traffic', 'Traffic', 'traffic', ()),),
                                    nodes, arcs, facilities, homes)
                self._custom_vehicle = VehicleClass(cid, vehicle.speed, vehicle.acceleration or .3, 1, 1, 15,
                                                    frozenset({'brake_valve'}))
                self._parking_audit.update(authored_berths=sum(nodes[n].capacity.slots for n in homes),
                                           allocated_berths=len(homes))
                safe_nodes = tuple(n for n in nodes if n not in homes and nodes[n].kind == 'safe_haven' and
                                   len({a.target for a in arcs if a.source == n}) == 1)
            elif (topology.scenario_id in SCENARIOS or topology.scenario_id == 'workshop') and not (
                    (physical_feedback or fixed_layout_contract) and topology.runtime_bundle.get('G4', {}).get('stage_docks')):
                name = 'MAP01_v2' if topology.scenario_id == 'workshop' else topology.scenario_id
                graph = build_topology(name)
                authored_slots = sum(graph.nodes[n].capacity.slots for n in graph.staging)
                if fixed_layout_contract and min(authored_slots, authored_parking_slots(topology)) < config.fleet_size:
                    raise ValueError(f'{name}: fleet exceeds authored parking capacity')
                if self._traffic_organization:
                    enabled = {(e['source'], e['target']) for e in allowed_edges(topology)}
                    arcs = tuple(a for a in graph.arcs if (a.source, a.target) in enabled)
                    model = graph.blockages
                    if model:
                        resources = {a.resource for a in arcs}
                        lanes = tuple(lane for lane in model.resources if lane in resources)
                        model = replace(model, resources=lanes) if lanes else None
                    graph = replace(graph, arcs=arcs, blockages=model)
                if authored_slots < config.fleet_size:
                    graph = build_topology(name, staging_slots=ceil(config.fleet_size / len(graph.staging)))
                self._parking_audit = dict(
                    authored_berths=len(graph.staging), overflow_berths=0, allocated_berths=len(graph.staging),
                    requested_fleet=config.fleet_size, overflow_vehicles=max(0, config.fleet_size - authored_slots),
                    adequate_authored_only=config.fleet_size <= authored_slots, duplicate_coordinates=0,
                )
                topology = graph
            else:
                topology, locks, follow_meta, follow_directions, self._parking_audit, self._clearance_audit = _scenario_topology(
                    topology, max(config.fleet_size, parking_design_fleet_size or 0, 100 if parking_berth_count else 0),
                    traffic_mode=traffic_mode, enforce_clearance=enforce_clearance,
                    conflict_lock_mode=conflict_lock_mode, parking_berth_count=parking_berth_count,
                    physical_feedback=physical_feedback, fixed_layout_contract=fixed_layout_contract,
                )
        self.authority_scope = self.authority_level.value if self.authority_level is not None else 'LEGACY_FOLLOW_PROJECTION'
        # Keep non-FOLLOW opposing arcs mutually exclusive; FOLLOW groups already enforce opposing mutex in follow_bookings.
        directions = defaultdict(set)
        for arc in topology.arcs:
            directions[arc.source, arc.target].add(arc.resource)
        for (source, target), forward in sorted(directions.items()):
            reverse = directions.get((target, source))
            if source < target and reverse and forward != reverse:
                for lane in sorted(forward | reverse):
                    if lane not in follow_meta:
                        locks[lane] = (*locks.get(lane, ()), (f'opposing:{source}:{target}', 1))
        self._arc_endpoints = {(arc.resource, arc.source): arc.target for arc in topology.arcs}
        self._arc_sources = {(arc.resource, arc.target): arc.source for arc in topology.arcs}
        if type(corridor_capacity_factor) is not int or corridor_capacity_factor < 1:
            raise ValueError('corridor_capacity_factor must be a positive integer')
        if corridor_capacity_factor != 1:
            follow_meta = {key: {**meta, 'capacity': meta['capacity'] * corridor_capacity_factor,
                                 'max_units': meta['max_units'] * corridor_capacity_factor}
                           for key, meta in follow_meta.items()}
            topology = replace(topology, arcs=tuple(
                replace(arc, capacity=Capacity(arc.capacity.slots * corridor_capacity_factor,
                                               arc.capacity.units * corridor_capacity_factor))
                if arc.resource in follow_meta else arc for arc in topology.arcs))
        if not 0 <= corridor_lock_padding_factor <= 1:
            raise ValueError('corridor_lock_padding_factor must be in [0, 1]')
        if corridor_lock_padding_factor != 1:
            locks = {lane: tuple((key, ceil(gap * corridor_lock_padding_factor) if key.startswith(('conflict:', 'group:'))
                                    else gap) for key, gap in groups)
                     for lane, groups in locks.items()}
        physical_edges = {tuple(sorted((a.source, a.target))) for a in topology.arcs}
        # Registered shop graphs are connected, including their parking spurs.
        self._traffic_has_cycles = len(physical_edges) >= len(topology.nodes)
        self._follow_meta = follow_meta
        self._follow_directions = follow_directions
        self._headway_corridor_count = len({m['group_id'] for m in follow_meta.values()})
        self._exclusive_lock_count = len({k for entries in locks.values() for k, _ in entries if k.startswith('group:')})
        self.clock = clock or VirtualClock()
        if self.clock.now_s != 0:
            raise ValueError('Engine clock must start at zero')
        self.shift_calendar = shift_calendar or ShiftCalendar.preset(24)
        workload = workload if workload is not None else make_workload(config.seed)
        self._exogenous_arrivals = {w.id: w.release_s for w in workload.wagons}
        workload = replace(workload, wagons=tuple(replace(w, release_s=self.shift_calendar.next_open(w.release_s))
                                                  for w in workload.wagons))
        self.integrated_config = integrated_config or IntegratedScheduleConfig()
        self._causal_rework = (self._causal_rework or self.integrated_config.enable_all_subline_rework
                               or self.integrated_config.rework_probability_override is not None)
        self._repair_classes = {w.id: self.integrated_config.repair_class(config.seed, w.id)
                                for w in workload.wagons}
        self._repair_classes.update(wagon_class_overrides or {})
        self._wagon_due_overrides = dict(wagon_due_overrides or {})
        self._coupled_wheelset_work_s = coupled_wheelset_work_s
        self.machine_work_scale = 1.0
        self.expected_flat_machine_work_s = None
        self.expected_machine_work_s = None
        self._rework = {}
        if self.integrated_config.class_enabled:
            short = config.horizon_s < 7200
            self._rework = {(w.id, c): rework(self._repair_classes[w.id], config.seed, w.id, c, config=self.integrated_config)
                            for w in workload.wagons for c in BRANCHES
                            if c in NESTED_WORK_S or self.integrated_config.enable_all_subline_rework
                            or c in (self.integrated_config.rework_probability_override or {})}
            self._rework.update({(wagon_id, 'wheelset'): True for wagon_id in forced_wheelset_rework})
            fixed = {(w.id, c): self._legacy_serial_hold_s(w.id, c, config.seed, short)
                     for w in workload.wagons for c in BRANCHES if c not in NESTED_WORK_S
                     and not self.integrated_config.enable_all_subline_rework
                     and c not in (self.integrated_config.rework_probability_override or {})}
            work_args = dict(short=short, coupled_wheelset_s=coupled_wheelset_work_s, fixed_branch_work=fixed)
            self.expected_flat_machine_work_s = expected_machine_work(
                workload.wagons, self.integrated_config, nested=False, **work_args)
            raw = expected_machine_work(workload.wagons, self.integrated_config,
                                        nested=process_topology_mode == 'nested_blocks', **work_args)
            if raw and self.integrated_config.work_budget_matched:
                self.machine_work_scale = self.expected_flat_machine_work_s / raw
            self.expected_machine_work_s = raw * self.machine_work_scale
        self._headway = (HeadwayCBF(metric_shield=MetricShield() if self.physical_feedback else None)
                         if headway is None else headway)
        self._planar_headway = self._headway
        self._supports_planar_cbf = self._accepts_planar_state(self._headway)
        self._dock_policy = AdaptiveServoDock() if dock_policy is None else dock_policy
        self._dispatch_policy = DETA() if dispatch_policy is None else dispatch_policy
        self._rolling_policy = RollingHorizon() if rolling_policy is None else rolling_policy
        self._rolling_policy_fleet_override = rolling_policy_fleet_override
        self._checkpoint_owner = object()
        self._active_resources = {}
        self._follow_active = defaultdict(list)
        self._entry_history = {}
        self.headway_violations = 0
        self._cvcr = (UnifiedCVCREvaluator(lookahead_s=1200 if self._traffic_feedback or enable_dynamic_recovery else None)
                      if enable_dynamic_recovery or (hj_coopt and hj_coopt.enable_cvcr_preempt_gate) else None)
        self._forecasting = False
        self._v270_review_s = -1
        self._observe_pdg = False
        self.commitment_guard = CommitmentGuard(commitment_policy or CommitmentPolicyConfig(
            enable_commitment_preemption or self._cvcr is not None))
        from .pdg_bridge import UnifiedPDG
        self._pdg = UnifiedPDG(recover=enable_pdg_liveness or enable_dynamic_recovery
                               or bool(hj_coopt and hj_coopt.enable_pdg_recovery),
                               escape_memory=self._dynamic_recovery.memory if enable_dynamic_recovery else None)
        self._event_agv_s = Counter(dict.fromkeys(('moving_loaded_s', 'moving_deadhead_s', 'docking_loading_s',
                                                  'waiting_reservation_s', 'idle_s'), 0.))
        self._event_peaks = [0, 0]
        self._unassigned_queue_s = 0.
        self._expired_lock_s = Counter()
        self._carrier_ids = set(range(config.fleet_size))
        # Opt-in delivery telemetry is inert unless enabled by its adapter.
        self._delivery_kpi_recorder = None
        self._assignment_blocker = {}
        self._has_pickup_receipt = has_pickup_receipt
        self._custody_pickup_receipts = set()
        self._departure_generation = defaultdict(int)
        self.tour_departures = {}
        self.tour_returns = {}
        self._guard_waits_s = []
        self._follow_corridor_entries = 0
        self._peak_follow_concurrency = 0
        self._job_deferrals = {}
        self._coupled_wheelsets = {}
        if due_allowance_multiplier is not None and (
                not isfinite(due_allowance_multiplier) or due_allowance_multiplier <= 0):
            raise ValueError('due_allowance_multiplier must be positive and finite')
        self.due_allowance_multiplier = due_allowance_multiplier
        self.hj_coopt = HJCoOpt(hj_coopt) if hj_coopt is not None else None
        if (self.hj_coopt is not None and self.hj_coopt.config.enable_release_pacing
                if fixed_layout_contract else self.hj_coopt is not None or enable_dynamic_recovery):
            self.release_policy = 'conwip_gated'
        if hj_coopt is not None:
            self.dispatch_chaining = hj_coopt.enable_chain_agv_dispatch or enable_smart_chaining
        if self._core_sched_joint and self._core_sched_joint.config.enable_deadline_pacer:
            self.release_policy = 'conwip_gated'
        self._hj_retry_at = None
        self._fleet_unavailable = set()
        self._r3: R3Runtime | None = None
        self._carrier_obstructions: dict[int, dict[str, Any]] = {}
        self._pending_vehicle_delays = []
        self._lane_travel_s = [0., 0.]
        self._first_conflict_wait_s = defaultdict(float)
        self._bay_outages = {}
        self._bg_asrs_deferred_count = 0
        self._bay_capacities = {
            'disassembly': 2, 'assembly': 2, 'bogie': 3, 'wheelset': 2, 'coupler': 2, 'brake_valve': 2,
            'bogie_disassemble': 3, 'bogie_core': 3, 'bogie_reassemble': 3,
        } if bay_capacity_mode == 'g4_parallel_bays' else {}
        overrides = self.integrated_config.bay_capacities_override or {}
        if 'bogie' in overrides:
            self._bay_capacities.update(dict.fromkeys(BOGIE_BLOCKS, overrides['bogie']))
        self._bay_capacities.update(overrides)
        self._busy_bay_slots: set[tuple[str, str, int]] = set()
        self._announced_slot_ends: dict[tuple[str, str, int], float] = {}
        self.process_intervals = []
        self.event_log = []
        self._event_sequence = 0
        if fixed_layout_contract and topology.blockages is not None:
            topology = replace(topology, blockages=None)
        super().__init__(topology, workload, config)
        self._configure_stage_out_ports(stage_port_pairs)
        if authored_arc_spec is not None:
            self._install_authored_arc_permissions(authored_arc_spec)
        self._bogie_bay_aliases = {
            'bogie_disassemble': 'bogie',
            'bogie_core': 'bogie',
            'bogie_reassemble': 'bogie',
        }
        self._planning_classes = (
            tuple(dict.fromkeys(agent.vehicle for agent in self.agents))
            if (self.integrated_config.fleet_mix_override is not None or self.fleet_model == 'non_nested_5class'
                or isinstance(self._rolling_policy, BMFFJDispatcher)) else CLASSES
        )
        self._traffic_arc_index = {(a.source, a.target, a.resource): a for a in self.topology.arcs}
        self._traffic_treatment = TrafficTreatment(self.router, traffic_planner_mode, traffic_native) if traffic_planner_mode != T0 else None
        self.calendar = _GuardedCalendar(
            self.closures, locks, RustReservationTable if native else ReservationTable,
            follow_meta=follow_meta, follow_directions=follow_directions,
        )
        self._smart_dispatch = FixedLayoutDispatch(n for n in safe_nodes if n in topology.nodes) if enable_smart_chaining else None
        bridges = self._fixed_layout_spec.runtime_bundle.get(OVERLAY, {}).get('phase_bridges', ()) if self._traffic_organization else ()
        phase_lanes = {a.resource for a in topology.arcs if tuple(sorted((a.source, a.target))) in bridges}
        self._convoy = (ConvoyCoordinator(topology, self.calendar, phase_lanes=phase_lanes,
                                          batch=enable_fixed_layout_convoy)
                        if enable_fixed_layout_convoy or phase_lanes else None)
        self.calendar.audit_exclusive = fixed_layout_contract
        from .bottleneck_predictor import CausalBottleneckPredictor
        self._bottleneck_predictor = CausalBottleneckPredictor()
        self._refresh_bottleneck_predictor()

    def _refresh_bottleneck_predictor(self):
        """Sample station work and committed reservations at the current writer frontier."""
        predictor = getattr(self, '_bottleneck_predictor', None)
        if predictor is not None and not self._forecasting:
            predictor.update_from_engine(self)

    def _v400_control_tick(self):
        now_int = int(self.now)
        if not self._v400_enabled or self._forecasting:
            return
        if self._v400_last_control_tick >= 0 and now_int - self._v400_last_control_tick < 30:
            return
        self._v400_last_control_tick = now_int
        flags = self.v400_flags
        window_start = 30 * (now_int // 30)
        window_end = window_start + 1800
        leases = []
        capacities = {}
        for resource, entries in self.calendar.bookings.items():
            if not entries:
                continue
            idx = bisect_left(entries, (window_start,))
            if idx > 0 and entries[idx - 1][1] > window_start:
                idx -= 1
            if idx >= len(entries) or entries[idx][0] >= window_end:
                continue
            rkey = str(resource)
            capacities[rkey] = 1.0
            for j in range(idx, len(entries)):
                start, end, owner = entries[j]
                if start >= window_end:
                    break
                if end > window_start:
                    leases.append(ResourceLease(rkey, float(start), float(end), owner=repr(owner)))
        prediction = self._bottleneck_predictor.predict()
        horizons = []
        for rows in (prediction.horizon_900s, prediction.horizon_1800s):
            pressure = {resource: 0.0 for resource in capacities}
            for row in rows:
                resource = str(row['resource'])
                if row['kind'] == 'station':
                    resource = resource.split(':', 1)[1]
                pressure[resource] = float(row['risk'])
            if not pressure:
                pressure['runtime'] = 0.0
            horizons.append(pressure)
        self._v400_forecast = forecast = Forecast(now_int, *horizons)
        if flags.shadow_prices:
            self._v400_state = update_shadow_prices(
                self._v400_state, CalendarSnapshot(tuple(leases), capacities), forecast,
                now_s=now_int,
            )
            self._v400_metrics['shadow_price_updates'] += 1

    def v400_may_defer_charging(self, agent_id, soc, reserve_soc, threshold_soc=None):
        if not self._v400_enabled or not self.v400_flags.causal_charge_deferral:
            return False
        if threshold_soc is None:
            threshold_soc = reserve_soc
        state = self._v400_state
        agent = next((a for a in self.agents if a.id == agent_id), None)
        eligible = [job for job in self.pending.values()
                    if agent is not None and agent.vehicle.permits(job.component, job.payload)
                    and job.destination in state.saturated_bays]
        bay = min((job.destination for job in eligible), default='')
        free_count = sum(a.id in self.idle and a.vehicle == agent.vehicle for a in self.agents) if agent else 0
        defer, self._v400_state = should_defer_discretionary_charge(
            str(agent_id), bay, int(self.now), state, free_compatible_count=free_count,
            soc_now=soc, worst_case_soc_need=threshold_soc, hard_reserve_soc=reserve_soc,
            mandatory=soc < threshold_soc,
        )
        if defer:
            self._v400_metrics['charge_deferrals'] += 1
        return defer

    def v400_projection(self):
        if not self._v400_enabled:
            return {'enabled': False}
        prices = sorted(({'resource': key[0], 'bin_start': key[1], 'price': value}
                         for key, value in self._v400_state.prices.items()),
                        key=lambda row: (-row['price'], row['resource'], row['bin_start']))
        return {'enabled': True, 'revision': int(self._v400_state.epoch),
                'flags': self.v400_flags.as_record(), 'metrics': dict(self._v400_metrics),
                'top_shadow_prices': prices[:8]}

    def _unified_step_resources(self, steps, start_s: float):
        """Expand route steps into (start, end, shared_resource_keys) tuples."""
        cursor = float(start_s)
        expanded = []
        for step in steps:
            dur = float(step.seconds)
            end = cursor + dur
            if dur > 0.0:
                res = tuple(
                    r for r, _ in self.calendar.resources(step.resource)
                    if r.startswith(('lane:', 'conflict:', 'group:', 'opposing:', 'follow_gate:'))
                )
                if res:
                    expanded.append((cursor, end, res))
            cursor = end
        return expanded

    def _unified_price_tick(self):
        """Update damped dual congestion prices on 30 s absolute bins using bookings + causal excess demand."""
        if self.unified_coord_mode != 'dual_priced' or self._forecasting:
            return
        cfg = self._unified_coord_cfg.price_cfg
        now_int = int(self.now)
        if self._unified_last_price_tick >= 0 and now_int - self._unified_last_price_tick < cfg.bin_s:
            return
        self._unified_last_price_tick = now_int
        started_ns = perf_counter_ns()
        try:
            bin_s = cfg.bin_s
            first_bin = bin_s * (now_int // bin_s)
            excess_demand_s: dict[tuple[str, int], float] = {}
            # Count each ready, waiting/blocked unreserved pending job ONCE in its earliest eligible bin.
            for job in self.pending.values():
                if job.released_s > self.now or (self.now - job.released_s) < float(bin_s):
                    continue
                rep = next(
                    (a for a in self.agents if a.id not in self._fleet_unavailable
                     and a.vehicle.permits(job.component, job.payload)),
                    None,
                )
                if rep is None:
                    continue
                steps = self._route(rep, job)
                if not steps:
                    continue
                cursor = float(self.now)
                for step in steps:
                    dur = float(step.seconds)
                    if dur <= 0.0:
                        continue
                    end = cursor + dur
                    # Attribute unreserved waiting demand to earliest eligible bin along the route.
                    if cursor < first_bin + cfg.horizon_s:
                        k = bin_s * (int(cursor) // bin_s)
                        overlap = max(0.0, min(end, k + bin_s) - max(cursor, k))
                        if overlap > 0.0:
                            for r, _ in self.calendar.resources(step.resource):
                                if r.startswith(('lane:', 'conflict:', 'group:', 'opposing:', 'follow_gate:')):
                                    key = (r, k)
                                    excess_demand_s[key] = excess_demand_s.get(key, 0.0) + overlap
                    cursor = end
            self._dual_price_field = update_dual_prices(
                self._dual_price_field, self.calendar.bookings, excess_demand_s, now_s=self.now, cfg=cfg,
            )
            self._unified_coord_metrics['price_updates'] += 1
            self._unified_coord_metrics['price_clipped_bins_total'] += int(
                self._dual_price_field.metrics.get('clipped_bins', 0.0)
            )
        finally:
            self._v400_latencies_ms['dual_price'].append((perf_counter_ns() - started_ns) / 1_000_000.0)

    def _unified_downstream_bay_congestion(self, stage: str) -> float:
        """Query current active dual congestion score for outbound/bay corridor resources of ``stage``."""
        field = self._dual_price_field
        if field is None or not field.prices:
            return 0.0
        cfg = self._unified_coord_cfg
        bin_s = cfg.price_cfg.bin_s
        k = bin_s * (int(self.now) // bin_s)
        canonical = self._bogie_bay_aliases.get(stage, stage)
        bays = self.topology.facilities.get(canonical, ())
        if not bays:
            return 0.0
        # Average active price over lane/conflict bookings currently overlapping this bin touching stage bays.
        total = 0.0
        count = 0
        for (res, bk), price in field.prices.items():
            if bk == k and price > 0.0 and any(bay in res for bay in bays):
                total += price * bin_s
                count += 1
        if count == 0:
            return 0.0
        return min(cfg.e_max_s, total / count)

    def _build_wagon_residual_dag(self, wagon) -> WagonResidualDag:
        """Build strictly causal residual DAG snapshot for ``wagon`` (zero latent rework/future leak)."""
        wid = wagon.spec.id
        nested = self.process_topology_mode == 'nested_blocks'
        returned = frozenset(c for c, b in wagon.branches.items() if b.returned_s is not None)
        branch_rem: dict[str, float] = {}
        branch_ready: dict[str, float] = {}
        if nested:
            bogie_br = wagon.branches['bogie']
            if bogie_br.returned_s is None and bogie_br.service_end_s is None:
                done = self._bogie_phase_done.get(wid, ())
                branch_rem['bogie_disassemble'] = (
                    self._duration(wagon, 'bogie_disassemble') if 'teardown_done' not in done else 0.0
                )
                branch_rem['bogie_core'] = (
                    self._duration(wagon, 'bogie_core') if 'core_done' not in done else 0.0
                )
                branch_rem['bogie_reassemble'] = self._duration(wagon, 'bogie_reassemble')
            else:
                branch_rem['bogie_disassemble'] = 0.0
                branch_rem['bogie_core'] = 0.0
                branch_rem['bogie_reassemble'] = 0.0
            for c in BRANCHES:
                if c == 'bogie':
                    continue
                br = wagon.branches[c]
                branch_rem[c] = self._duration(wagon, c) if (br.returned_s is None and br.service_end_s is None) else 0.0
        else:
            for c in BRANCHES:
                br = wagon.branches[c]
                branch_rem[c] = self._duration(wagon, c) if (br.returned_s is None and br.service_end_s is None) else 0.0
        for c, br in wagon.branches.items():
            if br.returned_s is None and br.service_end_s is not None:
                branch_ready[c] = max(float(self.now), float(br.service_end_s))
        final_rem = self._duration(wagon, 'assembly') if wagon.completed_s is None else 0.0
        due_s = float(self._wagon_due(wagon))
        weight = (
            float(PROFILES[self._repair_classes[wid]].tardiness_weight)
            if self.integrated_config.class_enabled else 1.0
        )
        rem_total, queued_s, _ = self._downstream_context(wagon, 'disassembly')
        ref_slack = due_s - float(self.now) - rem_total - queued_s
        return WagonResidualDag(
            wagon_id=wid,
            due_s=due_s,
            tardiness_weight=weight,
            nested_blocks=nested,
            final_assembly_rem_s=final_rem,
            branch_rem_s=branch_rem,
            branch_returned=returned,
            branch_ready_s=branch_ready,
            ref_urgency=causal_urgency(ref_slack, self._action_marginal_cfg.slack_scale_s),
        )

    def _unified_coord_dispatch(self, escrow_jobs, agents, costs, blocked, routes):
        """Stage C/D/E+ unified lexicographic joint matching, optional CAMV/ILS/CP-SAT repair,
        and execution-tracked commitment-aware candidate validation gate."""
        cfg = self._unified_coord_cfg
        am_cfg = self._action_marginal_cfg
        mode = self.unified_coord_mode
        enable_pricing = (mode == 'dual_priced')
        use_dag_mode = mode in {'camv_action', 'camv_rh', 'm0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh'}
        use_action_loss = mode in {'camv_action', 'camv_rh'}
        self._pending_tx_batch = None
        if enable_pricing and self._dual_price_field is None:
            self._unified_price_tick()
        price_field = self._dual_price_field if enable_pricing else None

        # Deduplicate ASRS replenishment urgency per (sku, subline) stockout deficit.
        deficit_urgency: dict[tuple[str, str], tuple[float, float]] = {}
        for hold_key, (stage, bay, wagon) in self._material_held_wagons.items():
            wid = wagon.spec.id
            rem, queued, _ = self._downstream_context(wagon, stage)
            slack = self._wagon_due(wagon) - self.now - rem - queued
            w = float(PROFILES[self._repair_classes[wid]].tardiness_weight) if self.integrated_config.class_enabled else 1.0
            u = compute_marginal_production_value(
                {'due_date_slack_s': slack, 'tardiness_weight': w, 'on_critical_branch': True}, cfg=cfg,
            ) / max(1e-9, cfg.r_max_s)
            sub = self._bogie_bay_aliases.get(stage, stage)
            sku = str(hold_key[-1]) if isinstance(hold_key, tuple) and hold_key else ''
            for dkey in ((sku, sub), ('', sub)):
                prev = deficit_urgency.get(dkey)
                if prev is None or (u, w) > prev:
                    deficit_urgency[dkey] = (u, w)

        claimed_deficits: set[tuple[str, str]] = set()
        job_relief: dict[int, float] = {}
        tx_job_meta: dict[int, dict[str, Any]] = {}
        wagon_dags: dict[int, WagonResidualDag] = {}
        physical_state = self._physical_policy._current(self) if self._physical_policy is not None else None
        escrow_by_id = {job.id: job for job in escrow_jobs if job.id not in blocked}
        if not escrow_by_id:
            return []

        camv_started_ns = perf_counter_ns() if use_dag_mode else 0

        for jid in sorted(escrow_by_id):
            job = escrow_by_id[jid]
            origin_stage = self._bogie_bay_aliases.get(job.component, job.component)
            origin_q = len(self.facility_queues.get((job.component, job.origin), ()))
            origin_cap = max(1, int(self._bay_capacities.get(origin_stage, 1)))
            origin_pressure = min(1.0, origin_q / float(origin_cap))
            dest_stage = self._bogie_bay_aliases.get(job.component, job.component)
            dest_q = len(self.facility_queues.get((job.component, job.destination), ()))
            dest_busy = sum(1 for (st, bay) in self.facility_busy if bay == job.destination)
            dest_cap = max(1, int(self._bay_capacities.get(dest_stage, 1)))
            dest_starving = (dest_q == 0 and dest_busy < dest_cap)
            job_age = max(0.0, float(self.now - job.released_s))

            if physical_state is not None:
                meta = physical_state.job_meta.get(jid)
                if meta is not None:
                    tx_job_meta[jid] = dict(meta)
                    wagon_dags[meta['wagon_id']] = physical_state.wagon_dags[meta['wagon_id']]
                    relief = compute_marginal_production_value({
                        'due_date_slack_s': meta['slack_s'],
                        'tardiness_weight': meta['weight'],
                        'on_critical_branch': meta['critical'],
                        'last_missing_kitting_branch': meta['last_kit'],
                        'dest_starving': meta['dest_starving'],
                        'origin_pressure': meta['origin_pressure'],
                    }, cfg=cfg)
                    job_relief[jid] = relief
                    continue
                meta_asrs = getattr(self, '_asrs_job_meta', {}).get(jid, {})
                if job.phase in {
                    'asrs_replenish', 'asrs_fixture_return', 'asrs_consumable',
                } or meta_asrs:
                    is_replenish = job.phase == 'asrs_replenish'
                    sku = str(meta_asrs.get('sku', job.component))
                    sub = str(meta_asrs.get('target_subline', dest_stage))
                    if is_replenish:
                        dkey = (sku, sub) if (sku, sub) in deficit_urgency else ('', sub)
                        if dkey in deficit_urgency and dkey not in claimed_deficits:
                            urg, held_w = deficit_urgency[dkey]
                            claimed_deficits.add(dkey)
                        else:
                            urg = 0.25 if dest_starving else 0.0
                            held_w = 1.5
                    else:
                        urg, held_w = 0.0, 0.5
                    ctx = {
                        'is_asrs_replenish': is_replenish,
                        'blocked_wagon_urgency': urg,
                        'dest_starving': dest_starving,
                    }
                    relief = compute_marginal_production_value(ctx, cfg=cfg)
                    tx_job_meta[jid] = {
                        'kind': 'asrs_replenish' if is_replenish else str(job.phase),
                        'is_asrs_replenish': is_replenish,
                        'wagon_id': None,
                        'stage_key': dest_stage,
                        'shared_keys': (f'dest:{job.destination}', f'orig:{job.origin}'),
                        'service_hold_s': 20.0,
                        'remaining_s': 0.0,
                        'weight': (3.0 if urg > 0.5 else held_w) if is_replenish else held_w,
                        'held_urgency': urg,
                        'due_s': float(job.due_s),
                        'slack_s': float(job.due_s) - float(self.now),
                        'job_age_s': job_age,
                        'critical': bool(is_replenish and (urg > 0.35 or dest_starving)),
                        'last_kit': False,
                        'dest_starving': dest_starving,
                        'min_self_cost_s': float('inf'),
                    }
                    job_relief[jid] = relief
                    continue
                raise ValueError(f'Physical H7 job {jid} has no production metadata')

            if job.phase == 'asrs_replenish':
                meta_asrs = getattr(self, '_asrs_job_meta', {}).get(jid, {})
                sku = str(meta_asrs.get('sku', job.component))
                sub = str(meta_asrs.get('subline', dest_stage))
                dkey = (sku, sub) if (sku, sub) in deficit_urgency else ('', sub)
                if dkey in deficit_urgency and dkey not in claimed_deficits:
                    urg, held_w = deficit_urgency[dkey]
                    claimed_deficits.add(dkey)
                else:
                    urg = 0.25 if dest_starving else 0.0
                    held_w = 1.5
                ctx = {'is_asrs_replenish': True, 'blocked_wagon_urgency': urg, 'dest_starving': dest_starving}
                relief = compute_marginal_production_value(ctx, cfg=cfg)
                tx_job_meta[jid] = {
                    'kind': 'asrs_replenish',
                    'is_asrs_replenish': True,
                    'wagon_id': None,
                    'stage_key': dest_stage,
                    'shared_keys': (f'dest:{job.destination}', f'orig:{job.origin}'),
                    'service_hold_s': 20.0,
                    'remaining_s': 0.0,
                    'weight': 3.0 if urg > 0.5 else held_w,
                    'held_urgency': urg,
                    'due_s': float(job.due_s),
                    'slack_s': float(job.due_s) - float(self.now),
                    'job_age_s': job_age,
                    'critical': bool(urg > 0.35 or dest_starving),
                    'last_kit': False,
                    'dest_starving': dest_starving,
                    'min_self_cost_s': float('inf'),
                }
            else:
                jctx = self._job_context(job)
                wagon = self.wagons.get(job.wagon)
                if wagon is not None:
                    paths = self._remaining_machine_paths(wagon)
                    max_p = max(paths.values(), default=0.0)
                    on_crit = (max_p > 0.0 and paths.get(dest_stage, 0.0) >= max_p - 1e-6)
                    unreturned = sum(1 for b in wagon.branches.values() if b.returned_s is None)
                    last_kit = (unreturned == 1 and job.phase in {'return', 'nested_return'})
                    if use_dag_mode and wagon.spec.id not in wagon_dags:
                        wagon_dags[wagon.spec.id] = self._build_wagon_residual_dag(wagon)
                else:
                    on_crit, last_kit = False, False
                slack_s = float(jctx.get('downstream_bottleneck_slack_s', float(job.due_s) - self.now))
                ctx = {
                    'due_date_slack_s': slack_s,
                    'tardiness_weight': float(jctx.get('tardiness_weight', 1.0)),
                    'on_critical_branch': on_crit,
                    'last_missing_kitting_branch': last_kit,
                    'origin_pressure': origin_pressure,
                    'dest_starving': dest_starving,
                }
                relief = compute_marginal_production_value(ctx, cfg=cfg)
                tx_job_meta[jid] = {
                    'kind': 'production',
                    'is_asrs_replenish': False,
                    'wagon_id': int(wagon.spec.id) if wagon is not None else None,
                    'stage_key': str(job.component),
                    'shared_keys': (f'dest:{job.destination}', f'orig:{job.origin}'),
                    'service_hold_s': 20.0,
                    'remaining_s': float(jctx.get('remaining_machine_path_s', 0.0)),
                    'weight': float(jctx.get('tardiness_weight', 1.0)),
                    'held_urgency': 0.0,
                    'due_s': float(self._wagon_due(wagon) if wagon is not None else job.due_s),
                    'slack_s': slack_s,
                    'job_age_s': job_age,
                    'critical': bool(on_crit or last_kit),
                    'last_kit': last_kit,
                    'dest_starving': dest_starving,
                    'min_self_cost_s': float('inf'),
                }
            job_relief[jid] = relief

        raw_pairs: list[tuple[int, int, float, float, float, float, Any]] = []
        pair_self_costs: dict[tuple[int, int], float] = {}
        pair_phys_costs: dict[tuple[int, int], float] = {}
        pair_tolls: dict[tuple[int, int], float] = {}
        pair_intervals: dict[tuple[int, int], tuple[tuple[str, float, float], ...]] = {}
        min_phys_by_job: dict[int, float] = {}
        max_phys_by_job: dict[int, float] = {}
        agent_ids = {agent.id for agent in agents}
        clipped_edges = 0

        for (aid, jid), sc in sorted(costs.items()):
            if aid not in agent_ids or jid not in escrow_by_id:
                continue
            job = escrow_by_id[jid]
            agent = self.agents[aid]
            steps = routes.get((aid, jid))
            if steps is None:
                steps = self._route(agent, job)
                routes[(aid, jid)] = steps
            if not steps:
                continue
            empty_s, loaded_s = empty_and_loaded_lane_seconds(steps)
            phys_s = max(1.0, float(empty_s + loaded_s) + 2.0 * float(agent.vehicle.dock_s))
            step_res = self._unified_step_resources(steps, self.now)
            # Attach route's shared corridor/conflict keys so CVCR surrogate sees true corridor contention.
            if step_res:
                corridor_keys = set(tx_job_meta[jid]['shared_keys'])
                for _, _, rtuple in step_res:
                    corridor_keys.update(rtuple)
                tx_job_meta[jid]['shared_keys'] = tuple(sorted(corridor_keys))
            if use_dag_mode:
                pair_intervals[(aid, jid)] = build_route_intervals(
                    step_res, float(self.now),
                    origin_key=f'orig:{job.origin}', dest_key=f'dest:{job.destination}',
                    total_duration_s=phys_s, bay_hold_s=15.0,
                )
            if enable_pricing and price_field is not None:
                toll_s, clipped = traversal_congestion_toll(
                    step_res, price_field, cap_s=cfg.e_max_s, bin_s=cfg.price_cfg.bin_s,
                )
                if clipped:
                    clipped_edges += 1
            else:
                toll_s = 0.0
            sc_f = float(sc)
            pair_self_costs[(aid, jid)] = sc_f
            pair_phys_costs[(aid, jid)] = phys_s
            pair_tolls[(aid, jid)] = toll_s
            if sc_f < tx_job_meta[jid]['min_self_cost_s']:
                tx_job_meta[jid]['min_self_cost_s'] = sc_f
            if phys_s < min_phys_by_job.get(jid, float('inf')):
                min_phys_by_job[jid] = phys_s
            if phys_s > max_phys_by_job.get(jid, 0.0):
                max_phys_by_job[jid] = phys_s
            raw_pairs.append((aid, jid, sc_f, float(empty_s), toll_s, phys_s, job))

        if not raw_pairs:
            return []

        edges: list[JointMatchEdge] = []
        action_cap_hits = 0
        for aid, jid, sc_f, empty_s, toll_s, phys_s, job in raw_pairs:
            act_save = 0.0
            if use_action_loss:
                meta = tx_job_meta[jid]
                wid = meta['wagon_id']
                dag = wagon_dags.get(wid) if wid is not None else None
                act_save, capped = compute_action_marginal_saving(
                    dag,
                    stage_key=str(meta['stage_key']),
                    physical_delivery_s=phys_s,
                    ref_slow_delivery_s=max_phys_by_job[jid],
                    now_s=float(self.now),
                    last_missing_kitting=bool(meta['last_kit']),
                    dest_starving=bool(meta['dest_starving']),
                    is_asrs_replenish=bool(meta['is_asrs_replenish']),
                    held_weight=float(meta['weight']),
                    held_urgency=float(meta['held_urgency']),
                    cfg=am_cfg,
                )
                if capped:
                    action_cap_hits += 1
            edges.append(JointMatchEdge(
                agent_id=aid,
                job_id=jid,
                self_cost_s=sc_f,
                empty_travel_s=empty_s,
                congestion_toll_s=toll_s,
                production_relief_s=job_relief[jid],
                job_age_s=max(0.0, float(self.now - job.released_s)),
                job_released_s=float(job.released_s),
                action_saving_s=act_save,
            ))

        if use_dag_mode:
            self._v400_latencies_ms['camv_eval'].append((perf_counter_ns() - camv_started_ns) / 1e6)

        enable_relief_match = mode in {'match_only', 'joint_no_price', 'dual_priced', 'camv_action', 'camv_rh'}
        outcome = solve_lexicographic_joint_match(
            edges,
            cfg=cfg,
            enable_pricing=enable_pricing,
            enable_relief=enable_relief_match,
            enable_action_loss=use_action_loss,
        )
        self._unified_coord_metrics['match_calls'] += 1
        self._unified_coord_metrics['selection_competition_epochs'] += int(outcome.selection_competition)
        self._unified_coord_metrics['assignment_changed_epochs'] += int(outcome.assignment_changed)
        self._unified_coord_metrics['action_changed_assignment_epochs'] += int(outcome.action_changed_assignment)
        self._unified_coord_metrics['action_cap_hit_edges'] += action_cap_hits
        self._unified_coord_metrics['displacement_guard_fallbacks'] += int(outcome.displacement_fallback)
        self._unified_coord_metrics['toll_clipped_edges'] += clipped_edges
        self._v400_latencies_ms['unified_match'].append(outcome.solve_ms)

        reference_pairs = sorted(
            outcome.reference.items(),
            key=lambda p: (
                0 if (self.now - escrow_by_id[p[1]].released_s) >= cfg.aged_threshold_s else 1,
                float(escrow_by_id[p[1]].due_s),
                pair_self_costs[p], p[0], p[1],
            ),
        )
        if mode == 'order_only':
            # Isolate reservation ordering only: reference M0 matching + -rho_j ordering.
            candidate_pairs = sorted(
                outcome.reference.items(),
                key=lambda p: (
                    0 if (self.now - escrow_by_id[p[1]].released_s) >= cfg.aged_threshold_s else 1,
                    -job_relief[p[1]],
                    pair_self_costs[p], p[0], p[1],
                ),
            )
        elif mode == 'match_only':
            # Isolate joint matching only: outcome.selected + default due_s ordering.
            candidate_pairs = sorted(
                outcome.selected.items(),
                key=lambda p: (
                    0 if (self.now - escrow_by_id[p[1]].released_s) >= cfg.aged_threshold_s else 1,
                    float(escrow_by_id[p[1]].due_s),
                    pair_self_costs[p], p[0], p[1],
                ),
            )
        elif mode in {'m0_bnb', 'm0_bnb_swap', 'ils_rh', 'cpsat_rh'}:
            candidate_pairs = list(reference_pairs)
        else:
            candidate_pairs = sorted(
                outcome.selected.items(),
                key=lambda p: (
                    0 if (self.now - escrow_by_id[p[1]].released_s) >= cfg.aged_threshold_s else 1,
                    -job_relief[p[1]],
                    pair_self_costs[p] + pair_tolls[p],
                    p[0], p[1],
                ),
            )

        surrogate_fn = None
        if use_dag_mode:
            # Freeze decision universe U_t and defer_s ONCE per epoch for BOTH local repair and CVCR gate (Astra #4 & #5).
            universe_jobs = tuple(sorted({e.job_id for e in edges}))
            max_univ_phys = max((pair_phys_costs[p] for p in pair_phys_costs), default=0.0)
            eff_defer = max(am_cfg.defer_penalty_s, max_univ_phys)
            for jid in universe_jobs:
                tx_job_meta[jid]['min_self_cost_s'] = min_phys_by_job.get(jid, 0.0)
            edge_map = {(e.agent_id, e.job_id): e for e in edges}

            if mode == 'camv_rh':
                rep = run_camv_bounded_repair(
                    candidate_pairs, reference_pairs, edge_map, tx_job_meta, wagon_dags,
                    pair_phys_costs, pair_intervals, universe_jobs, outcome.mandatory_jobs,
                    float(self.now), aged_threshold_s=cfg.aged_threshold_s,
                    disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
                    max_seq_k=8, max_evals=cfg.repair_eval_budget, defer_s=eff_defer, cfg=am_cfg,
                    selection_competition=outcome.selection_competition,
                )
            elif mode in {'m0_bnb', 'm0_bnb_swap'}:
                rep = run_m0_bnb_repair(
                    reference_pairs, edge_map, tx_job_meta, wagon_dags,
                    pair_phys_costs, pair_intervals, universe_jobs, outcome.mandatory_jobs,
                    float(self.now), allow_kitting_swaps=(mode == 'm0_bnb_swap'),
                    disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
                    max_seq_k=8, max_evals=cfg.repair_eval_budget, defer_s=eff_defer, cfg=am_cfg,
                    selection_competition=outcome.selection_competition,
                )
            elif mode == 'ils_rh':
                rep = run_ils_rh_competitor(
                    candidate_pairs, reference_pairs, edge_map, tx_job_meta, wagon_dags,
                    pair_phys_costs, pair_intervals, universe_jobs, outcome.mandatory_jobs,
                    float(self.now), aged_threshold_s=cfg.aged_threshold_s,
                    disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
                    max_evals=cfg.repair_eval_budget, defer_s=eff_defer, cfg=am_cfg,
                    selection_competition=outcome.selection_competition,
                )
            elif mode == 'cpsat_rh':
                rep = run_cpsat_rh_competitor(
                    candidate_pairs, reference_pairs, edge_map, tx_job_meta, wagon_dags,
                    pair_phys_costs, pair_intervals, universe_jobs, outcome.mandatory_jobs,
                    float(self.now), aged_threshold_s=cfg.aged_threshold_s,
                    disp_total_s=cfg.disp_total_s, disp_trip_s=cfg.disp_trip_s,
                    time_limit_s=cfg.cpsat_time_limit_s,
                    deterministic_budget=self._deterministic_v400_budget,
                    deterministic_limit=cfg.cpsat_deterministic_limit,
                    max_seq_k=8, defer_s=eff_defer, cfg=am_cfg,
                    selection_competition=outcome.selection_competition,
                )
            else:
                rep = None

            if rep is not None:
                if physical_state is not None:
                    self._physical_policy.note_h7(self, rep, reference_pairs, job_relief)
                candidate_pairs = list(rep.pairs)
                self._unified_coord_metrics['repair_triggered_epochs'] += int(rep.triggered)
                self._unified_coord_metrics['repair_improved_epochs'] += int(rep.triggered and rep.improved)
                self._unified_coord_metrics['repair_optimality_proven_epochs'] += int(rep.triggered and rep.sequencing_optimality_proven)
                self._unified_coord_metrics['repair_budget_exhausted_epochs'] += int(rep.triggered and rep.budget_exhausted)
                self._unified_coord_metrics['repair_kitting_swaps'] += int(rep.kitting_swaps)
                self._unified_coord_metrics['repair_carrier_swaps'] += int(rep.carrier_swaps)
                self._unified_coord_metrics['repair_evals_used'] += int(rep.evals_used)
                self._unified_coord_metrics['repair_n_objective'] += int(rep.n_objective)
                self._unified_coord_metrics['repair_n_lower_bound'] += int(rep.n_lower_bound)
                self._unified_coord_metrics['repair_n_swap_attempts'] += int(rep.n_swap_attempts)
                if rep.triggered:
                    self._v400_latencies_ms['exact_repair'].append(rep.solve_ms)

            def _dag_surrogate(seq):
                return evaluate_dag_batch_objective(
                    seq, job_meta=tx_job_meta, wagon_dags=wagon_dags,
                    self_costs=pair_phys_costs, pair_intervals=pair_intervals,
                    universe_jobs=universe_jobs, now_s=float(self.now),
                    defer_s=eff_defer, cfg=am_cfg,
                )

            surrogate_fn = _dag_surrogate

        if self.enable_fast_cvcr_tx:
            receipt = validate_and_commit_fast_tx(
                self,
                reference_pairs,
                candidate_pairs,
                snapshot_epoch=self.calendar.epoch,
                snapshot_tick=self.now,
                frontier_digest=execution_frontier_digest(self),
                job_meta=tx_job_meta,
                self_costs=pair_self_costs,
                tolls=pair_tolls,
                enable_pricing=enable_pricing,
                epsilon=cfg.tx_epsilon_s,
                surrogate_fn=surrogate_fn,
                defer_commit_tracking=True,
            )
            chosen_pairs = candidate_pairs if receipt.accepted else reference_pairs
            if receipt.accepted:
                self._pending_tx_batch = {
                    'validated': True,
                    'incumbent_pairs': tuple(reference_pairs),
                    'proposed_pairs': tuple(candidate_pairs),
                }
            tx_lats = self._unified_tx_stats.get('tx_latencies_ms')
            if tx_lats:
                self._v400_latencies_ms['unified_tx'].append(tx_lats[-1])
        else:
            chosen_pairs = candidate_pairs

        return [RouteRequest(jid, aid) for aid, jid in chosen_pairs]

    def unified_coord_telemetry(self) -> dict[str, Any]:
        """Return detached Stage C/D/E+ pricing, matching, repair, fast-tx and latency diagnostics."""
        def _q(values):
            if not values:
                return {'count': 0, 'total_ms': 0.0, 'p50_ms': 0.0, 'p95_ms': 0.0, 'p99_ms': 0.0, 'max_ms': 0.0}
            ordered = sorted(values)
            n = len(ordered)
            return {
                'count': n,
                'total_ms': round(sum(ordered), 4),
                'p50_ms': round(ordered[max(0, ceil(n * 0.50) - 1)], 4),
                'p95_ms': round(ordered[max(0, ceil(n * 0.95) - 1)], 4),
                'p99_ms': round(ordered[max(0, ceil(n * 0.99) - 1)], 4),
                'max_ms': round(ordered[-1], 4),
            }

        tx_counts = {k: int(v) for k, v in self._unified_tx_stats.items() if k != 'tx_latencies_ms'}
        latency_metrics = dict(self._latency_metrics)
        # Keep the established decision-span schema while sorting only on read.
        latency_metrics['decision_span_ms'] = {
            key: value for key, value in _q(self._decision_span_samples_ms).items() if key != 'p99_ms'
        }
        return {
            'mode': self.unified_coord_mode,
            'enable_fast_cvcr_tx': self.enable_fast_cvcr_tx,
            'pricing_metrics': dict(self._dual_price_field.metrics) if self._dual_price_field is not None else {},
            'metrics': dict(self._unified_coord_metrics),
            'uok_metrics': dict(self._uok_metrics),
            'latency_metrics': latency_metrics,
            'tx_stats': tx_counts,
            'latencies': {
                name: _q(self._v400_latencies_ms.get(name, ()))
                for name in ('dual_price', 'unified_match', 'unified_tx', 'camv_eval', 'exact_repair', 'decision_solver', 'dispatch_e2e', 'wink_tpg')
            },
        }

    def attach_physical_policy(self, bridge: Any) -> None:
        """Attach the driver's concrete C1 ingress; default engines remain untouched."""
        from .physical_policy import SUPPORTED_PHYSICAL_POLICIES, PhysicalPolicyBridge
        if not isinstance(bridge, PhysicalPolicyBridge) or bridge.policy not in SUPPORTED_PHYSICAL_POLICIES:
            raise TypeError('bridge must be a supported PhysicalPolicyBridge')
        if self._physical_policy is not None:
            raise RuntimeError('A physical policy bridge is already attached')
        if self.process_topology_mode != 'nested_blocks':
            raise ValueError('Physical C1 supports only nested_blocks')
        expected_mode = {
            'strong_decoupled': 'off', 'h7_m0_bnb': 'm0_bnb', 'uok_rh': 'uok_rh',
        }[bridge.policy]
        if self.unified_coord_mode != expected_mode:
            raise ValueError(f'Physical {bridge.policy} requires unified_coord_mode={expected_mode}')
        if bridge.policy == 'uok_rh':
            uok_cfg = self._uok_rh_epoch_config(self.unified_coord_mode, 0)
            from amr_sched.algorithms.uok_rh import validate_calibrated_validation_config
            validate_calibrated_validation_config(uok_cfg)
            if uok_cfg.enable_bay_guidance:
                raise ValueError('Physical UOK-RH cannot execute bay guidance; disable it explicitly')
        self._physical_policy = bridge

    def _uok_rh_epoch_config(self, mode: str, epoch_index: int):
        """Build a fresh immutable Stage H configuration without mutating caller overrides."""
        from amr_sched.algorithms.uok_rh import UokRhConfig

        no_validation = mode in {'uok_rh_det', 'uok_rh_no_val'}
        base = UokRhConfig(
            budget_ms=self._uok_budget_ms,
            max_evals=self._uok_max_evals,
            deterministic_budget=bool(self._deterministic_v400_budget),
            n_search_scenarios=1 if mode == 'uok_rh_det' else 4,
            n_val_scenarios=0 if no_validation else 4,
            use_crn=mode != 'uok_rh_no_crn',
            enable_hall_opportunity_price=mode != 'uok_rh_no_hall',
            enable_bay_guidance=True,
            enable_validation_gate=not no_validation,
            objective_variant='lex' if mode == 'uok_rh_lex' else 'value',
            min_advantage_margin_s=5.0,
            lcb_z=1.0,
            seed=int(self.config.seed),
            epoch_index=int(epoch_index),
        )
        override = self._uok_rh_config_override
        if override is None:
            return base
        if isinstance(override, UokRhConfig):
            return replace(override, epoch_index=int(epoch_index))
        merged = dict(override)
        merged['epoch_index'] = int(epoch_index)
        return replace(base, **merged)

    def _h7_m0_bnb_incumbent(self, escrow_jobs, agents, costs, blocked, routes):
        """Evaluate H7 on the live frontier while rolling back all coordination telemetry."""
        saved_mode = self.unified_coord_mode
        saved_coord_metrics = dict(self._unified_coord_metrics)
        saved_pending_tx = self._pending_tx_batch
        saved_tx_stats = deepcopy(self._unified_tx_stats)
        latency_names = ('exact_repair', 'camv_eval', 'unified_match', 'unified_tx')
        saved_latencies = {
            name: list(self._v400_latencies_ms[name]) for name in latency_names
        }
        try:
            self.unified_coord_mode = 'm0_bnb'
            return self._unified_coord_dispatch(escrow_jobs, agents, costs, blocked, routes)
        finally:
            self.unified_coord_mode = saved_mode
            self._unified_coord_metrics.clear()
            self._unified_coord_metrics.update(saved_coord_metrics)
            self._pending_tx_batch = saved_pending_tx
            self._unified_tx_stats.clear()
            self._unified_tx_stats.update(saved_tx_stats)
            for name, values in saved_latencies.items():
                self._v400_latencies_ms[name][:] = values

    def _uok_rh_dispatch(self, escrow_jobs, agents, costs, blocked, routes):
        """Warm-start projection-consistent UOK-RH from the exact executable H7 prefix."""
        from amr_sched.algorithms.uok_rh import PrefixAction, solve_uok_rh
        from amr_sched.algorithms.unified_shop_model import extract_causal_shop_snapshot

        started_ns = perf_counter_ns()
        _DECISION_TRACE_PLAN.set(None)
        mode = self.unified_coord_mode
        unblocked_escrow = [job for job in escrow_jobs if job.id not in blocked]
        h7_reqs = self._h7_m0_bnb_incumbent(escrow_jobs, agents, costs, blocked, routes)
        h7_pairs = tuple((request.carrier_id, request.job_id) for request in h7_reqs)

        valid_agents = {agent.id: agent for agent in agents}
        valid_jobs = {job.id: job for job in unblocked_escrow}
        used_agents: set[int] = set()
        used_jobs: set[int] = set()
        for aid, jid in h7_pairs:
            agent = valid_agents.get(aid)
            job = valid_jobs.get(jid)
            if (agent is None or job is None or aid in used_agents or jid in used_jobs
                    or not agent.vehicle.permits(job.component, job.payload)):
                raise RuntimeError(f'H7 returned an invalid incumbent pair: {(aid, jid)!r}')
            used_agents.add(aid)
            used_jobs.add(jid)

        physical = self._physical_policy
        if physical is None:
            snap = extract_causal_shop_snapshot(
                self,
                dispatchable_agents=agents,
                decision_jobs=unblocked_escrow,
                blocked_job_ids=blocked,
                preserve_route_visits=True,
            )
        else:
            snap = physical.snapshot(self)
            self._uok_metrics['physical_projection_inputs'] = (
                self._uok_metrics.get('physical_projection_inputs', 0) + 1
            )
        if physical is not None:
            preferred_stations, bay_ranks = {}, {}
        else:
            preferred_stations = dict(self._uok_preferred_stations)
            bay_ranks = dict(self._uok_bay_ranks)
        h7_incumbent = PrefixAction(
            ordered_pairs=h7_pairs,
            preferred_stations=preferred_stations,
            bay_ranks=bay_ranks,
            deferred_jobs=frozenset(
                leg.job_id for leg in snap.decision_transports if leg.job_id not in used_jobs
            ) if physical is not None else frozenset(
                job.id for job in unblocked_escrow if job.id not in used_jobs
            ),
        )
        if physical is not None:
            from amr_sched.algorithms.uok_rh import PrefixValidation, validate_prefix
            validation = validate_prefix(snap, h7_incumbent)
            if not isinstance(validation, PrefixValidation) or not validation.valid:
                raise RuntimeError(f'Physical H7 incumbent is not executable: {validation.reason_code}')
        epoch_index = int(self._uok_metrics['solves'])
        cfg = self._uok_rh_epoch_config(mode, epoch_index)
        if physical is not None:
            from amr_sched.algorithms.uok_rh import validate_calibrated_validation_config
            validate_calibrated_validation_config(cfg)
        if physical is not None and cfg.enable_bay_guidance:
            raise RuntimeError('Physical UOK-RH requires enable_bay_guidance=False')
        sol = solve_uok_rh(snap, h7_incumbent, cfg)
        if physical is not None:
            from amr_sched.algorithms.uok_rh import PrefixValidation, validate_prefix
            validation = validate_prefix(snap, sol.action)
            if not isinstance(validation, PrefixValidation) or not validation.valid:
                raise RuntimeError(f'Physical UOK-RH returned an infeasible prefix: {validation.reason_code}')
            physical.note_uok(self, sol, h7_pairs, config=cfg)

        self._uok_metrics['solves'] += 1
        self._uok_metrics['improved'] += int(sol.improved)
        self._uok_metrics['evals_used'] += int(sol.evals_used)
        self._uok_metrics['uok_rh_commits'] += int(sol.improved)
        self._uok_metrics['uok_rh_gate_rejects'] += int(not sol.improved)
        self._uok_metrics['uok_rh_candidates_screened'] += int(sol.candidates_screened)
        self._uok_metrics['uok_rh_candidates_rolled_out'] += int(sol.candidates_rolled_out)
        self._uok_metrics['uok_rh_last_gate_reason'] = sol.gate_reason
        self._uok_metrics['uok_rh_last_stop_reason'] = sol.stop_reason
        total_ms = (perf_counter_ns() - started_ns) / 1_000_000.0
        if not self._forecasting:
            self._v400_latencies_ms['exact_repair'].append(total_ms)
        decision_id = f'uok-rh:{epoch_index}'
        _DECISION_TRACE_PLAN.set(_select_decision_trace(
            decision_id=decision_id,
            parent_decision_id=None,
            revision=epoch_index,
            source=mode,
            selected=sol.action.ordered_pairs,
            winner=sol.action.ordered_pairs if sol.improved else h7_pairs,
            committed=False,
            realized=None,
            fallback=not sol.improved,
            reason=sol.gate_reason,
            information_cutoff_s=float(self.now),
            proposal_id=f'{decision_id}:proposal',
            phase='SELECTED',
            incumbent=h7_pairs,
            candidate=sol.action.ordered_pairs,
            metadata={
                'stop_reason': sol.stop_reason,
                'evals_used': sol.evals_used,
                'search_advantage': sol.search_advantage,
                'val_advantage': sol.val_advantage,
                'val_lcb': sol.val_lcb,
            },
        ))

        requests = [RouteRequest(jid, aid) for aid, jid in sol.action.ordered_pairs]
        if cfg.enable_bay_guidance:
            pref_stations = dict(sol.action.preferred_stations)
            bay_ranks = dict(sol.action.bay_ranks)
        else:
            pref_stations, bay_ranks = {}, {}
        return requests, pref_stations, bay_ranks, total_ms

    def _stage_g_unified_dispatch(self, escrow_jobs, agents, blocked, costs=None, routes=None):
        """Run Stage G unified multi-step optimization (UOK / ALNS / CP-SAT) on CausalShopSnapshot."""
        from amr_sched.algorithms.unified_shop_model import (
            UnifiedShopModel,
            extract_causal_shop_snapshot,
        )
        from amr_sched.algorithms.unified_opt_kernel import (
            UnifiedKernelConfig,
            extract_engine_guidance,
            solve_multistep_alns,
            solve_multistep_cpsat,
            solve_uok,
        )
        t0 = perf_counter_ns()
        mode = self.unified_coord_mode
        if mode.startswith('uok_rh'):
            if costs is None:
                estimates = {}
                costs = {
                    (agent.id, job.id): cost
                    for agent in agents for job in escrow_jobs
                    if (cost := self._cost(agent, job, estimates)) is not None
                }
            return self._uok_rh_dispatch(
                escrow_jobs, agents, costs, blocked, {} if routes is None else routes,
            )
        unblocked_escrow = [j for j in escrow_jobs if j.id not in blocked]
        if not unblocked_escrow:
            # Skip redundant empty-frontier re-solves between real dispatch epochs (refresh bay guidance at most every 60s).
            last_empty = getattr(self, '_last_stage_g_empty_solve_s', -1e9)
            if (self.now - last_empty < 60.0) or mode not in {'uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat', 'he2022_ma', 'ren2022_gpso'}:
                return [], dict(self._uok_preferred_stations), dict(self._uok_bay_ranks), 0.0
            self._last_stage_g_empty_solve_s = float(self.now)
        snap = extract_causal_shop_snapshot(
            self,
            dispatchable_agents=agents,
            decision_jobs=unblocked_escrow,
            blocked_job_ids=blocked,
        )
        gamma_h = self._uok_gamma_hall if mode in {'uok_hall', 'uok_transport', 'uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat', 'he2022_ma', 'ren2022_gpso'} else 0.0
        model = UnifiedShopModel(snap, gamma_hall_init=gamma_h)

        if mode in {'uok_phys', 'uok_hall'}:
            dec = model.initial_decision
            dec_slots = model.evaluator.slots
            sol_improved = False
            evals_used = 1
            bay_acc = 0
            tr_acc = 0
            status = 'FEASIBLE'
            total_ms = (perf_counter_ns() - t0) / 1_000_000.0
        else:
            kcfg = UnifiedKernelConfig(
                budget_ms=self._uok_budget_ms,
                max_evals=self._uok_max_evals,
                deterministic_budget=bool(self._deterministic_v400_budget),
                enable_bay_moves=(mode in {'uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat', 'he2022_ma', 'ren2022_gpso'}),
                enable_transport_moves=True,
                enable_repair_cone_bias=(mode == 'uok_cone'),
                gamma_hall_init=gamma_h,
                accept_margin_s=60.0,
                cpsat_deterministic_limit=float(self._unified_coord_cfg.cpsat_deterministic_limit),
                seed=int(self.config.seed),
            )
            if mode == 'he2022_ma':
                from amr_sched.algorithms.external_jmulti_baselines import solve_he2022_ma
                sol = solve_he2022_ma(model, kcfg)
            elif mode == 'ren2022_gpso':
                from amr_sched.algorithms.external_jmulti_baselines import solve_ren2022_gpso
                sol = solve_ren2022_gpso(model, kcfg)
            elif mode == 'multistep_alns':
                sol = solve_multistep_alns(model, kcfg)
            elif mode == 'multistep_cpsat':
                sol = solve_multistep_cpsat(model, kcfg)
            else:
                sol = solve_uok(model, kcfg)
            dec = sol.decision
            dec_slots = (
                model.evaluator.schedule(sol.evaluation.trial)
                if sol.evaluation.trial is not None else model.evaluator.slots
            )
            sol_improved = sol.improved
            evals_used = sol.evals_used
            bay_acc = sol.bay_moves_accepted
            tr_acc = sol.transport_moves_accepted
            status = sol.status
            total_ms = (perf_counter_ns() - t0) / 1_000_000.0

        self._uok_metrics['solves'] += 1
        self._uok_metrics['improved'] += int(sol_improved)
        self._uok_metrics['bay_moves_accepted'] += int(bay_acc)
        self._uok_metrics['transport_moves_accepted'] += int(tr_acc)
        self._uok_metrics['evals_used'] += int(evals_used)
        if status == 'OPTIMAL':
            self._uok_metrics['cpsat_optimal'] += 1
        elif status == 'TIMEOUT':
            self._uok_metrics['cpsat_timeouts'] += 1
        if not self._forecasting:
            self._v400_latencies_ms['exact_repair'].append(total_ms)

        bay_enabled = mode in {'uok_joint', 'uok_cone', 'multistep_alns', 'multistep_cpsat', 'he2022_ma', 'ren2022_gpso'}
        pairs, pref_stations, bay_ranks = extract_engine_guidance(
            dec, slots=dec_slots, include_bay_guidance=bay_enabled
        )
        valid_agents = {a.id for a in agents}
        valid_jobs = {j.id for j in escrow_jobs if j.id not in blocked}
        used_a: set[int] = set()
        used_j: set[int] = set()
        requests = []
        for aid, jid in pairs:
            if aid in valid_agents and jid in valid_jobs and aid not in used_a and jid not in used_j:
                requests.append(RouteRequest(jid, aid))
                used_a.add(aid)
                used_j.add(jid)
        return requests, pref_stations, bay_ranks, total_ms

    def _record_decision_span(self, started_ns, solver_ms):
        """Measure cost/eligibility/route preparation + selection + packaging only.

        The timestamp is taken before request ordering, guidance/assignment apply,
        native ASRS fallback, and simulated waiting. Solver time remains a separate
        metric; measured_wall uses this common span for both H7 and Stage G.
        """
        elapsed_ms = max(0.0, (perf_counter_ns() - started_ns) / 1_000_000.0)
        if not self._forecasting:
            self._decision_span_samples_ms.append(elapsed_ms)
            self._v400_latencies_ms['decision_solver'].append(max(0.0, float(solver_ms)))
        return elapsed_ms / 1000.0

    @staticmethod
    def _plan_tx_unattempted(plan):
        pending_tx = plan.get('pending_tx')
        return tuple(pending_tx.get('proposed_pairs', ())) if pending_tx is not None else ()

    def _finalize_dispatch_plan_tx(self, plan, *, committed=(), failed=(), unattempted=()):
        """Consume the transaction owned by this exact plan at most once."""
        pending_tx = plan.get('pending_tx')
        if pending_tx is None:
            return
        plan['pending_tx'] = None
        finalize_fast_tx_execution(
            self,
            validated=bool(pending_tx.get('validated')),
            incumbent_pairs=pending_tx['incumbent_pairs'],
            proposed_pairs=pending_tx['proposed_pairs'],
            committed_pairs=committed,
            failed_pairs=failed,
            unattempted_pairs=unattempted,
        )

    def _selected_dispatch_value_signature(self, request):
        """Values whose in-place mutation invalidates this selected decision pair."""
        job = self.pending[request.job_id]
        agent = self.agents[request.carrier_id]
        return (
            job.id, job.origin, job.destination, job.due_s, job.released_s,
            job.payload, job.phase,
            agent.id, agent.home,
            agent.id in self.idle,
            agent.id not in self._fleet_unavailable,
            agent.id not in self._joint_guidance.paused_carriers,
        )

    def _delayed_dispatch_plan_is_live(self, plan):
        """Conservative whole-decision validation before any delayed guide write.

        Reservation epoch and the causal execution-frontier digest are the snapshot
        revision, not an age/epsilon heuristic. Every selected pending object and
        dispatchable carrier must still be identical and eligible; _assign remains
        the authoritative route, admission, dependency and reservation guard.
        """
        if (self.calendar.epoch != plan['reservation_epoch']
                or execution_frontier_digest(self) != plan['frontier_digest']):
            return False
        requests = plan['requests']
        selected_jobs = plan['selected_jobs']
        selected_values = plan['selected_values']
        if len(requests) != len(selected_jobs) or len(requests) != len(selected_values):
            return False
        pairs = tuple((request.carrier_id, request.job_id) for request in requests)
        if len({aid for aid, _ in pairs}) != len(pairs) or len({jid for _, jid in pairs}) != len(pairs):
            return False
        dispatchable = {agent.id: agent for agent in self._dispatchable_idle()}
        costs = plan['costs']
        for request, selected_job, selected_value in zip(requests, selected_jobs, selected_values):
            aid, jid = request.carrier_id, request.job_id
            job = self.pending.get(jid)
            agent = dispatchable.get(aid)
            if (selected_job is None or job is not selected_job or agent is None
                    or agent.job is not None or (aid, jid) not in costs
                    or job.released_s > self.now
                    or self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED
                    or not agent.vehicle.permits(job.component, job.payload)):
                return False
            if self._selected_dispatch_value_signature(request) != selected_value:
                return False
        return True

    def _apply_delayed_dispatch_plan(self, plan):
        """PLAN_READY callback; stale/duplicate events never mutate guidance."""
        if (self._latency_plan is not plan
                or plan.get('generation') != self._latency_plan_generation
                or plan.get('status') != 'SCHEDULED'):
            self._latency_metrics['duplicate_callbacks_rejected'] += 1
            return
        self._latency_plan = None
        plan['status'] = 'VALIDATING'
        self._latency_fsm_state = 'VALIDATING'
        if not self._delayed_dispatch_plan_is_live(plan):
            plan['status'] = 'STALE'
            rejected = len(plan['requests'])
            self._latency_metrics['stale_actions_rejected'] += rejected
            if self._physical_policy is not None and plan.get('physical_epoch_id') is not None:
                self._physical_policy.record_invalidation(
                    plan['physical_epoch_id'], 'STALE_EXECUTION_VALIDATION', invalidated_s=float(self.now),
                )
            self._latency_metrics['full_plans_stale'] += 1
            self._latency_metrics['plans_stale'] += 1
            unattempted = self._plan_tx_unattempted(plan)
            self._finalize_dispatch_plan_tx(plan, unattempted=unattempted)
            self._latency_fsm_state = 'IDLE'
            self._latency_replan_pending = False
            # Current authoritative dispatch/ASRS runs on the normal dirty settle.
            self.dirty = True
            return
        plan['status'] = 'APPLYING'
        self._latency_fsm_state = 'APPLYING'
        try:
            self._apply_selected_dispatch_plan(plan)
        except Exception:
            plan['status'] = 'CONSUMED'
            self._latency_fsm_state = 'IDLE'
            self._latency_replan_pending = False
            self.dirty = True
            raise
        plan['status'] = 'CONSUMED'
        self._latency_metrics['plans_applied'] += 1
        self._latency_fsm_state = 'IDLE'
        if self._latency_replan_pending:
            self._latency_replan_pending = False
            self.dirty = True

    def _settle(self):
        super()._settle()
        self._refresh_bottleneck_predictor()
        self._v400_control_tick()
        self._unified_price_tick()

    def _install_authored_arc_permissions(self, spec):
        keys = {'compatible_classes', 'empty_compatible_classes', 'loaded_compatible_classes', 'load_states'}
        rows = defaultdict(list)
        for edge in allowed_edges(spec):
            if not keys.intersection(edge):
                continue
            ends = edge['source'], edge['target']
            rows[ends].append(edge)
            if edge.get('two_way') and not edge.get('one_way'):
                rows[ends[::-1]].append(edge)
        if not rows:
            return
        profiles = {c['id']: c for c in spec.runtime_bundle.get('G2', {}).get('vehicle_classes', ())}
        clearance = spec.runtime_bundle.get('G1', {}).get('clearance_each_side_m', 0)
        # Explicit RF-MARS carrier bindings for the canonical formal adapters.
        bindings = {'Light_Flat_AGV': 'Light_Valve_Consumable_AGV', 'Light': 'Light_Valve_Consumable_AGV'}
        if (spec.scenario_id == 'railway03_slp' or spec.runtime_bundle.get('G4', {}).get('stage_docks')
                or (spec.asset_origin == 'CUSTOM_UPLOAD' and not self._custom_vehicle)):
            bindings.update(Frame_AGV='Heavy_Bogie_AGV', Universal_Heavy_AGV='Heavy_Bogie_AGV',
                            Wheelset_AGV='Heavy_Wheelset_AGV', Flex_Medium_AGV='Medium_Coupler_AGV',
                            Heavy='Heavy_Bogie_AGV', Medium='Heavy_Wheelset_AGV')
        if self._custom_vehicle is not None:
            bindings = {}
        permissions = {}
        for arc in self.topology.arcs:
            matching = [e for e in rows.get((arc.source, arc.target), ()) if arc.resource == e.get('resource') or
                        arc.resource.startswith(f"lane:{e.get('physical_path_id', e['id'])}:") or
                        spec.asset_origin == 'CUSTOM_UPLOAD']
            if not matching:
                continue
            for vehicle in {a.vehicle for a in self.agents} | set(CLASSES):
                cid = bindings.get(vehicle.name, vehicle.name)
                profile = dict(profiles.get(cid, {}), id=cid, footprint=vehicle.footprint)
                for state in ('empty', 'loaded'):
                    permissions[vehicle, arc, state] = all(edge_eligible(e, profile, state, side_clearance=clearance)
                                                           for e in matching)
        self.router = RoadRouter(self.topology, arc_filter=lambda vehicle, arc, state:
                                 permissions.get((vehicle, arc, state), False) if arc in restricted else True)
        restricted = {arc for _, arc, _ in permissions}

    def _place(self, classes):
        if self.home_berth_placement == 'distributed_balanced':
            return super()._place(classes)
        # Pack into the established parking hub before spilling into nearby berths.
        homes = self.topology.staging
        hub = self.topology.nodes[homes[0]]
        ordered = sorted(homes, key=lambda h: (dist((hub.x, hub.y), (self.topology.nodes[h].x,
                                                                    self.topology.nodes[h].y)), h))
        agents = [None] * len(classes)
        for i, vehicle in sorted(enumerate(classes), key=lambda row: (-row[1].footprint, row[0])):
            for home in ordered:
                resource = node_resource(home)
                if self._has_room(resource, i, vehicle.footprint):
                    agents[i] = _Agent(i, vehicle, home, resource)
                    self._enter(agents[i], resource)
                    break
            if agents[i] is None:
                raise ValueError('Clustered berth design does not fit the fleet')
        return agents

    def _configure_stage_out_ports(self, stage_port_pairs):
        """Resolve process-stage outbound ports against the active topology."""
        nodes = set(self.topology.nodes)
        self._stage_out_ports: dict[tuple[str, str], str] = {}
        stages = set(STAGES)
        for stage, pairs in (stage_port_pairs or {}).items():
            stages.add(stage)
            if isinstance(pairs, Mapping) or (len(pairs) == 2 and isinstance(pairs[0], str)):
                pairs = (pairs,)
            for pair in pairs:
                if isinstance(pair, Mapping):
                    in_bay, out_bay = pair.get('in'), pair.get('out')
                else:
                    in_bay, out_bay = pair
                if in_bay in nodes and out_bay in nodes and in_bay != out_bay:
                    self._stage_out_ports[(stage, in_bay)] = out_bay
        for in_bay in nodes:
            if '_IN' not in in_bay:
                continue
            out_bay = in_bay.replace('_IN', '_OUT', 1)
            if out_bay not in nodes or out_bay == in_bay:
                continue
            for stage in stages:
                self._stage_out_ports.setdefault((stage, in_bay), out_bay)

    def _stage_out_port(self, stage, in_bay):
        """Return a stage's outbound port, preserving single-port maps."""
        direct = self._stage_out_ports.get((stage, in_bay))
        if direct is not None:
            return direct
        aliases = {
            'bogie_disassemble': 'bogie',
            'bogie_reassemble': 'bogie',
            'wheelset_disassemble': 'wheelset',
            'wheelset_reassemble': 'wheelset',
        }
        direct = self._stage_out_ports.get((aliases.get(stage, stage), in_bay))
        if direct is not None:
            return direct
        return in_bay

    def _fleet_mix(self, size):
        if self._custom_vehicle is not None:
            return (self._custom_vehicle,) * size
        override = self.integrated_config.fleet(size)
        if override is not None:
            return override
        if self.fleet_model == 'non_nested_5class' or (
            self._rolling_policy_fleet_override and isinstance(self._rolling_policy, BMFFJDispatcher)
        ):
            return non_nested_rf_fleet(size)
        return super()._fleet_mix(size)

    @property
    def provenance(self):
        """Identify the backend that actually checked the reservations."""
        return AlgorithmProvenance(
            'L2', 'rf_mars_guarded_reservations', '1', self.backend,
            self.fallback_reason, seed=self.config.seed,
            equivalence_tier=('NATIVE_RESEARCH_KERNEL' if self.backend == 'native' else 'FAITHFUL_ADAPTED_POLICY'),
            theorem_applicable=True,
            theorem_scope_note='Exact conflict-free spatiotemporal reservation calendar over active G3 resource graph.',
        )

    @property
    def next_event_s(self):
        """Return the next production or transport event timestamp."""
        return self.events[0][0] if self.events else None

    def step(self, dt_s):
        """Advance by a logical duration and return the current state."""
        if not isfinite(dt_s) or dt_s <= 0:
            raise ValueError('Tick duration must be finite and positive')
        return self.step_to(self.clock.now_s + dt_s)

    def step_to(self, target_s):
        """Process all model events through the target in stable order."""
        self._advance_to(target_s)
        return self.snapshot()

    def _advance_to(self, target_s):
        self.clock.validate_target(target_s)
        if target_s > self.config.horizon_s:
            raise ValueError('Target exceeds the engine horizon')
        while True:
            while self.events and self.events[0][0] <= target_s:
                now = self.events[0][0]
                self._advance_clock(now)
                self._settle()
            self._advance_clock(target_s)
            if not self.dirty:
                break
            self._settle()

    def _prune_calendar(self):
        for resource, entries in self.calendar.bookings.items():
            if resource.startswith(('conflict:', 'group:', 'opposing:', 'follow_gate:')):
                for start, end, owner in entries:
                    if end <= self.now:
                        self._expired_lock_s[resource, owner] += end - start
        self.calendar.prune(self.now)

    def event_time_accounting(self):
        """Half-open event intervals; idle includes parked unavailable carriers."""
        holds = self._expired_lock_s.copy()
        for resource, entries in self.calendar.bookings.items():
            if resource.startswith(('conflict:', 'group:', 'opposing:', 'follow_gate:')):
                for start, end, owner in entries:
                    if start < self.now:
                        holds[resource, owner] += min(end, self.now) - start
        total = len(self.agents) * self.now
        loaded = self._event_agv_s['moving_loaded_s']
        moving = loaded + self._event_agv_s['moving_deadhead_s']
        busy = total - self._event_agv_s['idle_s']
        traffic = self._traffic_accounting() if self._traffic_audit else {}
        return dict(self._event_agv_s, fleet_seconds=total, observed_through_s=self.now,
                    reservation_wait_share=self._event_agv_s['waiting_reservation_s'] / busy if busy else 0.,
                    peak_traveling_agvs=self._event_peaks[0], peak_busy_agvs=self._event_peaks[1],
                    ready_unassigned_queue_time_s=self._unassigned_queue_s,
                    effective_transport_ratio=loaded / total if total else 0.,
                    loaded_share_of_movement=loaded / moving if moving else 0.,
                    top_lock_waits=[dict(resource=key, owner=owner, held_s=seconds)
                                    for (key, owner), seconds in holds.most_common(10)],
                    primary_plan_first_conflict_wait_s=dict(self._first_conflict_wait_s),
                    **traffic)

    def _traffic_accounting(self):
        def rows(counter):
            return [dict(resource=r, leg=leg, reason=cause, seconds=seconds)
                    for (r, leg, cause), seconds in sorted(counter.items()) if seconds]
        first = self._traffic_attribution.copy()
        increments = self._traffic_incremental.copy()
        zero = self._traffic_counts['zero_conflict_wait_s']
        for aid, shifts in self._traffic_waiting.items():
            agent = self.agents[aid]
            if agent.index < 0 and agent.job is not None:
                zero += self._attribute_departure(agent.waiting_since, self.now, shifts, first, increments)
        return dict(selected_plan_first_conflict_wait_s=rows(first),
                    selected_plan_incremental_shift_s=rows(increments),
                    primary_plan_first_conflict_attribution_s=rows(self._traffic_primary_attribution),
                    zero_conflict_wait_s=zero,
                    intermediate_reserved_wait_s=self._traffic_counts['intermediate_reserved_wait_s'])

    @staticmethod
    def _attribute_departure(start, end, shifts, first, increments):
        cursor = ceil(start)
        effective = max(0., end - cursor)
        if not shifts:
            return end - start
        resource, leg, _, cause = shifts[0]
        first[resource, leg, cause] += effective
        for resource, leg, seconds, cause in shifts:
            if cursor >= end:
                break
            increments[resource, leg, cause] += min(seconds, end - cursor)
            cursor += seconds
        return end - start - effective

    def _advance_clock(self, target_s):
        elapsed = target_s - self.now
        if elapsed and self._delivery_kpi_recorder is not None:
            self._delivery_kpi_recorder.observe_clock(self, self.now, target_s)
        if elapsed:
            counts = Counter(idle_s=len(self.idle))
            for aid in self._carrier_ids - self.idle:
                agent = self.agents[aid]
                job = agent.job
                if agent.index < 0:
                    mode = 'waiting_reservation_s'
                elif self.traffic_planner_mode != T0 and agent.steps[agent.index].milestone == WAIT:
                    mode = 'waiting_reservation_s'
                    self._traffic_counts['intermediate_reserved_wait_s'] += elapsed
                elif agent.resource.startswith('lane:'):
                    mode = 'moving_loaded_s' if job.picked_s is not None and job.delivered_s is None else 'moving_deadhead_s'
                else:
                    mode = 'docking_loading_s'
                counts[mode] += 1
            if self._core_sched_joint is not None:
                self._core_sched_joint.account(self.now, target_s, waiting=counts['waiting_reservation_s'],
                                               busy=len(self.agents) - counts['idle_s'])
            for mode, count in counts.items():
                self._event_agv_s[mode] += elapsed * count
            self._event_peaks[0] = max(self._event_peaks[0], self.moving)
            self._event_peaks[1] = max(self._event_peaks[1], len(self.agents) - len(self.idle))
            self._unassigned_queue_s += elapsed * len(self.pending)
        self.lane_agv_seconds += self.moving * elapsed
        self.wagon_seconds += self.active_wagons * elapsed
        self.now = target_s
        self.clock.advance_to(target_s)
        if elapsed > 0 and self._r3 is not None:
            self._r3.advance(self, elapsed)

    # ------------------------------------------------------------------ R3 激活层

    @property
    def r3(self) -> R3Runtime | None:
        """Return the attached R3 activation layer, or ``None`` when the feature is off."""
        return self._r3

    def attach_r3_runtime(self, config: R3Config | None = None) -> R3Runtime:
        """Attach the flag-gated R3 activation layer and register the current fleet.

        The layer is inert unless ``config.enabled`` is true; attaching it never changes
        ``snapshot()`` and never mutates engine state before the first clock advance.
        """
        if self._r3 is not None:
            return self._r3
        runtime = R3Runtime(config or R3Config(enabled=True))
        runtime.ensure(self)
        self._r3 = runtime
        return runtime

    def r3_projection(self) -> dict:
        """Return the revision-pinned R3 projection; empty record when the layer is off."""
        if self._r3 is None:
            return {'enabled': False, 'config': R3Config().as_record()}
        return self._r3.projection(self)

    def run(self, until_s=None):
        """Advance through the same event path used by step and return the committed view."""
        return self.step_to(self.config.horizon_s if until_s is None else until_s)

    def checkpoint(self):
        """Capture model callbacks, policy audits, R3 state, and canonical lease data."""
        state = {key: value for key, value in vars(self).items() if key not in self._shared_state()}
        audits = {}
        for name in ('_headway', '_dock_policy', '_dispatch_policy', '_rolling_policy'):
            policy = getattr(self, name, None)
            if hasattr(policy, '_audit'):
                audits[name] = deepcopy(policy._audit)
        metric_shield = getattr(self._headway, 'metric_shield', None)
        if hasattr(metric_shield, '_audit'):
            audits['_metric_shield'] = deepcopy(metric_shield._audit)
        memo = self._checkpoint_memo()
        memo.update({id(self.workload): self.workload, id(self._planning_classes): self._planning_classes, id(self.stage_pipeline_specs): self.stage_pipeline_specs, id(self.integrated_config): self.integrated_config, id(self.wagon_index): dict(self.wagon_index), id(self._station_eta_cache): dict(self._station_eta_cache), id(self._exogenous_arrivals): dict(self._exogenous_arrivals), id(self.router): self.router, id(self.topology): self.topology,
                     id(self.calendar): self.calendar,
                     id(self.event_log): list(self.event_log),
                     id(self.process_intervals): list(self.process_intervals),
                     id(self._guard_waits_s): list(self._guard_waits_s),
                     id(self._traffic_latency_ns): list(self._traffic_latency_ns)})
        model = deepcopy(state, memo)
        r3_state = deepcopy(self._r3, memo) if self._r3 is not None else None
        treatment = self._traffic_treatment.checkpoint() if self._traffic_treatment is not None else None
        return EngineCheckpoint(
            self.clock.checkpoint(), model,
            {k: list(v) for k, v in self.calendar.bookings.items()}, self._checkpoint_owner,
            {k: list(v) for k, v in self.calendar.follow_bookings.items()}, audits, r3_state,
            deepcopy(self._carrier_obstructions, memo),
            {k: list(v) for k, v in self.calendar.closures.items()}, treatment,
            self._v400_state, self._v400_last_control_tick,
            dict(self._v400_metrics),
            self.calendar.epoch,
        )

    def restore(self, checkpoint):
        """Restore the model and every authoritative mutable subsystem atomically."""
        if checkpoint.owner is not self._checkpoint_owner:
            raise ValueError('Checkpoint belongs to a different engine')
        saved_plan = checkpoint.model.get('_latency_plan')
        rebase_live_plan = (
            isinstance(saved_plan, dict)
            and saved_plan.get('status') == 'SCHEDULED'
            and saved_plan.get('reservation_epoch') == checkpoint.reservation_epoch
            and checkpoint.reservation_epoch is not None
        )
        self.calendar.restore(checkpoint.bookings, checkpoint.follow_bookings)
        memo = self._checkpoint_memo(checkpoint.model['events'])
        memo.update({id(self.router): self.router, id(self.topology): self.topology,
                     id(self.calendar): self.calendar})
        for immutable_list_key in ('event_log', 'process_intervals', '_guard_waits_s', '_traffic_latency_ns'):
            if immutable_list_key in checkpoint.model:
                lst = checkpoint.model[immutable_list_key]
                memo[id(lst)] = list(lst)
        model = deepcopy(checkpoint.model, memo)
        r3 = deepcopy(checkpoint.r3_state, memo) if checkpoint.r3_state is not None else None
        if self._v400_enabled:
            for key in set(vars(self)) - self._shared_state() - set(model):
                delattr(self, key)
        vars(self).update(model)
        if rebase_live_plan and self._latency_plan is not None:
            self._latency_plan['reservation_epoch'] = self.calendar.epoch
        if checkpoint.v400_state is not None:
            self._v400_state = checkpoint.v400_state
            self._v400_last_control_tick = checkpoint.v400_last_control_tick
            self._v400_metrics = dict(checkpoint.v400_metrics or {})
        if r3 is None:
            self._r3 = None
        elif self._r3 is None:
            self._r3 = r3
        else:
            vars(self._r3).clear()
            vars(self._r3).update(vars(r3))
        if checkpoint.traffic_treatment is None:
            self._traffic_treatment = None
        elif self._traffic_treatment is not None:
            self._traffic_treatment.restore(checkpoint.traffic_treatment)
        if checkpoint.carrier_obstructions is not None:
            self._carrier_obstructions.clear()
            self._carrier_obstructions.update(deepcopy(checkpoint.carrier_obstructions))
        if checkpoint.calendar_closures is not None:
            self.calendar.closures.clear()
            self.calendar.closures.update({k: list(v) for k, v in checkpoint.calendar_closures.items()})
        unavailable = set(getattr(self, '_fleet_unavailable', ()))
        unavailable.update(self._carrier_obstructions)
        if self._r3 is not None:
            unavailable.update(self._r3._battery_blocked)
        unavailable.update(getattr(self, '_frozen_carrier_steps', ()))
        self._fleet_unavailable = unavailable
        self._servo_dock_cache.clear()
        self._probe_cache.clear()
        self._probe_epoch = -1
        if checkpoint.policy_audits:
            for name, saved in checkpoint.policy_audits.items():
                policy = (getattr(self._headway, 'metric_shield', None) if name == '_metric_shield'
                          else getattr(self, name, None))
                if hasattr(policy, '_audit'):
                    policy._audit.clear()
                    policy._audit.update(deepcopy(saved))
        self.clock.restore(checkpoint.clock)

    def _checkpoint_memo(self, events=None):
        # Bound session callbacks must remain attached to the single session writer.
        memo = {id(self): self}
        for _, _, callback, _ in self.events if events is None else events:
            owner = getattr(callback, '__self__', None)
            if owner is not None:
                memo[id(owner)] = owner
        return memo

    @staticmethod
    def _shared_state():
        return {
            'topology', 'router', 'clock', 'calendar', 'sequence', '_checkpoint_owner',
            '_headway', '_planar_headway', '_dock_policy', '_dispatch_policy', '_rolling_policy', '_arc_endpoints', '_arc_sources', '_follow_meta',
            '_follow_directions', '_has_pickup_receipt', '_on_wheelset_disassembled', '_on_wheelset_outbound_delivered',
            '_on_material_admission',
            '_on_wheelset_transport_event', '_on_subline_event', '_on_material_gate', '_on_asrs_event',
            '_servo_dock_cache', '_path_steps_cache', '_tour_steps_cache', '_probe_cache', '_probe_epoch', '_bogie_bay_aliases',
            '_traffic_arc_index', '_traffic_treatment', '_fixed_layout_spec', '_traffic_organization',
            '_carrier_obstructions', '_r3', '_v400_state', '_v400_forecast', 'v400_flags', '_v400_learned_model',
        }

    def _at(self, time, callback, *args, announced=False):
        if announced:
            self._announced_events.add(self._event_sequence)
        heappush(self.events, (time, self._event_sequence, callback, args))
        self._event_sequence += 1

    def _bay_capacity_for(self, stage, bay=None) -> int:
        canonical = PIN_GROUP.get(stage, stage)
        spec = self.stage_pipeline_specs.get(stage)
        if spec is not None:
            return int(spec['positions'])
        overrides = self.integrated_config.bay_capacities_override or {}
        if stage in overrides or canonical in overrides:
            return int(overrides.get(stage, overrides.get(canonical)))
        if len(self.topology.facilities.get(canonical, ())) == 1:
            return self._bay_capacities.get(stage, 1)
        return 1

    def _commit_station_pin(self, stage: str, wagon, *, origin_bay: str | None = None,
                            preferred_bay: str | None = None) -> str:
        canonical = PIN_GROUP.get(stage, stage)
        facilities = self.topology.facilities[canonical]
        if len(facilities) == 1:
            return facilities[0]
        key = wagon.spec.id, canonical
        if key in self._station_pins:
            return self._station_pins[key]
        if preferred_bay in facilities and (stage, preferred_bay) not in self._bay_outages:
            best = preferred_bay
        else:
            in_flight = Counter()
            jobs = list(self.pending.values()) + [a.job for a in self.agents if a.job is not None]
            seen = set()
            for job in jobs:
                if (job.id in seen or job.wagon is None or job.delivered_s is not None
                        or job.phase not in {'outbound', 'nested_outbound'}
                        or PIN_GROUP.get(job.component, job.component) != canonical):
                    continue
                seen.add(job.id)
                in_flight[job.destination] += self._duration(self.wagons[job.wagon], stage)
            remaining = Counter()
            for (st, bay, _), end in self._announced_slot_ends.items():
                if PIN_GROUP.get(st, st) == canonical and end > self.now:
                    remaining[bay] += end - self.now
            queued_work = {bay: sum(self._duration(w, stage) for w in self.facility_queues.get((stage, bay), ()))
                           for bay in facilities}
            available = {b for b in facilities if (stage, b) not in self._bay_outages} or set(facilities)
            scores = []
            for idx, bay in enumerate(facilities):
                if bay not in available:
                    continue
                queued = queued_work[bay]
                total = queued + in_flight[bay] + remaining[bay]
                eta = 0.0
                if origin_bay is not None:
                    cache_key = canonical, origin_bay, bay
                    if cache_key not in self._station_eta_cache:
                        self._station_eta_cache[cache_key] = min(
                            (d for v in self._planning_classes if v.permits(canonical, PAYLOAD_UNITS.get(canonical, 1))
                             and (d := self.router.distance(v, origin_bay, bay, state='loaded')) is not None),
                            default=float('inf'))
                    eta = self._station_eta_cache[cache_key]
                load = total / max(1, self._bay_capacity_for(stage, bay))
                scores.append((self.now + max(eta, load), total, eta, idx, bay))
            best = min(scores)[-1]
        self._station_pins[key] = best
        self._online_station_assignments[key] = best
        return best

    def _healthy_facility(self, stage, canonical, wagon):
        """Deterministically pick a declared bay that is not currently outaged."""
        facilities = self.topology.facilities.get(canonical, ())
        healthy = [bay for bay in facilities
                   if (stage, bay) not in self._bay_outages
                   and (canonical, bay) not in self._bay_outages]
        if not healthy:
            return None
        preferred = self._facility(canonical, self.wagon_index[wagon.spec.id])
        return preferred if preferred in healthy else healthy[0]

    def _wagon_facility(self, stage, wagon):
        canonical = PIN_GROUP.get(stage, stage)
        key = wagon.spec.id, canonical
        committed = self._station_pins.get(key)
        selected = committed if committed is not None else self._online_station_assignments.get(key)
        if selected is None and self._core_sched_joint:
            selected = dict(self._joint_guidance.preferred_stations).get(key)
        if selected is not None and committed is None and (
                (stage, selected) in self._bay_outages
                or (canonical, selected) in self._bay_outages):
            healthy = self._healthy_facility(stage, canonical, wagon)
            if healthy is not None:
                return healthy
        if selected is not None:
            return selected
        default = self._facility(canonical, self.wagon_index[wagon.spec.id])
        if ((stage, default) in self._bay_outages
                or (canonical, default) in self._bay_outages):
            healthy = self._healthy_facility(stage, canonical, wagon)
            if healthy is not None:
                return healthy
        return default

    @property
    def online_crc_lns_audit(self):
        return self._online_crc_lns.audit() if self._online_crc_lns else {'enabled': False}

    @property
    def dynamic_recovery_audit(self):
        return self._dynamic_recovery.audit(self) if self._dynamic_recovery else {'enabled': False}

    def _online_snapshot(self, *, deadline_s=float('inf')):
        limit = self._online_crc_lns.config.max_items
        now = self.now
        def check_deadline():
            if perf_counter() >= deadline_s:
                raise TimeoutError('Online CRC-LNS snapshot deadline reached')

        check_deadline()
        if self._meso is not None:
            self._meso.update(self.calendar, now)
        loads = Counter()
        for (stage, bay), queue in self.facility_queues.items():
            for wagon in queue:
                check_deadline()
                loads[stage, bay] += self._duration(wagon, stage)
        for _, stage, bay, _, end in self.process_intervals:
            check_deadline()
            if end > now:
                loads[stage, bay] += end - now
        for stage, bay in self._bay_outages:
            check_deadline()
            loads[stage, bay] += max(0., self._bay_outages[stage, bay] - now)
        observed_etas = {}
        for (_, _, origin, destination, component), eta in self._traffic_etas.items():
            check_deadline()
            key = origin, destination, component
            observed_etas[key] = min(observed_etas.get(key, eta), eta)
        available_classes = {}
        for agent in self.agents:
            check_deadline()
            if agent.id not in self._fleet_unavailable:
                available_classes[agent.vehicle] = None

        def dispatch_order(job):
            check_deadline()
            return job.due_s, job.released_s, job.id

        jobs = sorted(self.pending.values(), key=dispatch_order)
        for job in jobs[:limit]:
            check_deadline()
            if self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED:
                continue
            wagon = self.wagons.get(job.wagon)
            remaining, _, paths = (self._downstream_context(wagon, job.component, check_deadline=check_deadline)
                                   if wagon else (0, 0, {}))
            due = min(job.due_s, self._exogenous_arrivals[job.wagon] + 10800) if wagon else job.due_s
            stage = ('bogie_disassemble' if job.component == 'bogie' and self.process_topology_mode == 'nested_blocks'
                     else job.component)
            outbound = job.phase in {'outbound', 'nested_outbound'}
            compatible = next((v for v in available_classes if v.permits(job.component, job.payload)), None)
            if compatible is None:
                continue
            bays = (self.topology.facilities.get(job.component, ()) if outbound else (job.destination,))
            choices = []
            for bay in sorted(bays, key=lambda bay: (bay != job.destination, bay))[:4]:
                check_deadline()
                path = self.router.path(compatible, job.origin, bay)
                if path is None:
                    continue
                free_eta, price = 0, 0
                for arc in path:
                    check_deadline()
                    free_eta += self.router.arc_time(compatible, arc)
                    if self._meso is not None:
                        price += self._meso.toll(self.calendar, arc.resource, now)
                observed = observed_etas.get((job.origin, bay, job.component), free_eta)
                eta = max(free_eta, observed) + min(240., 20. * price)
                choices.append(StationChoice(bay, eta, loads[stage, bay] / max(1, self._bay_capacity_for(stage, bay))))
            if choices:
                critical = paths.get(job.component, 0.) >= max(paths.values(), default=0.)
                duration = self._duration(wagon, stage) if outbound and wagon else 0.
                yield RollingItem(job.wagon, stage, job.id, due - now - max(0., remaining - duration),
                                  choices[0].live_eta_s, duration, tuple(choices) if outbound else (),
                                  2. if critical and wagon else 1.)
        for (stage, _), queue in self.facility_queues.items():
            for wagon in queue:
                check_deadline()
                if self.commitment_guard.operation_tier(self, wagon.spec.id, stage) == TIER_UNCOMMITTED:
                    remaining, _, _ = self._downstream_context(wagon, stage, check_deadline=check_deadline)
                    due = min(self._wagon_due(wagon), self._exogenous_arrivals[wagon.spec.id] + 10800)
                    yield RollingItem(wagon.spec.id, stage, None, due - now - remaining, 0.)
        for wagon in self._release_hold_queue:
            check_deadline()
            remaining, _, _ = self._downstream_context(wagon, 'disassembly', check_deadline=check_deadline)
            due = min(self._wagon_due(wagon), self._exogenous_arrivals[wagon.spec.id] + 10800)
            yield RollingItem(wagon.spec.id, 'disassembly', None, due - now - remaining, 0.)

    def _has_dispatch_shock(self):
        return bool(self._bay_outages or self._fleet_unavailable or self._material_held_wagons
                    or any(self.active_closures.values()) or any(job.phase == 'urgent' for job in self.pending.values()))

    def _has_aged_release_queue(self):
        return len(self._release_hold_queue) >= 2 and any(
            self.now - self._exogenous_arrivals[wagon.spec.id] >= 900 for wagon in self._release_hold_queue)

    def _has_release_pressure(self):
        return self.now < self._release_burst_until_s or self._has_aged_release_queue()

    def _review_online_crc(self):
        if self._online_crc_lns is not None and not self._forecasting:
            policy = self._online_crc_lns
            if (self._has_release_pressure() or self._has_dispatch_shock()
                    or (self._dynamic_recovery is not None and self._dynamic_recovery.recovering)):
                policy.replan(
                    self.now, self._online_snapshot, queue_size=len(self.pending),
                    deterministic_budget=self._deterministic_v400_budget,
                )
            else:
                policy.clear_guidance()

    def _hint_transport_destination(self, wagon, component, phase, destination):
        policy = self._online_crc_lns
        canonical = PIN_GROUP.get(component, component)
        stage = ('bogie_disassemble' if component == 'bogie' and self.process_topology_mode == 'nested_blocks'
                 else component)
        if wagon is not None and (wagon.spec.id, canonical) in self._station_pins:
            pinned = self._station_pins[wagon.spec.id, canonical]
            if ((stage, pinned) not in self._bay_outages
                    and (canonical, pinned) not in self._bay_outages):
                return pinned
            healthy = self._healthy_facility(stage, canonical, wagon)
            return healthy if healthy is not None else pinned
        if policy is None or wagon is None or phase not in {'outbound', 'nested_outbound'}:
            return destination
        station = policy.preferred_station_map.get((wagon.spec.id, stage))
        facilities = self.topology.facilities.get(PIN_GROUP.get(stage, stage), ())
        if station and station in facilities and (stage, station) not in self._bay_outages:
            return station
        return destination

    def _asrs_dock(self) -> str:
        if self._authored_asrs_dock in self.topology.nodes:
            return self._authored_asrs_dock
        if 'dock_asrs_warehouse' in self.topology.nodes:
            return 'dock_asrs_warehouse'
        return self.topology.facilities['disassembly'][0]

    def _enqueue_process(self, wagon, stage, *, facility: str | None = None):
        if self._core_sched_joint is not None:
            self._joint_station_entered[wagon.spec.id, stage] = self.now
        if stage == 'disassembly':
            if self._core_sched_joint and self._core_sched_joint.config.enable_deadline_pacer:
                self._core_sched_joint.observe_arrival(self.now)
            if self.release_policy == 'static':
                self._wagon_admitted_s[wagon.spec.id] = float(self.now)
                self._queue_at_facility(wagon, stage, facility=facility)
                return
            if self._online_crc_lns is not None or self._dynamic_recovery is not None:
                if self.now - self._last_wagon_offer_s <= 120:
                    self._release_burst_until_s = self._last_wagon_offer_s + 2400
                self._last_wagon_offer_s = self.now
            self._release_hold_queue.append(wagon)
            if self._online_crc_lns is not None:
                self._review_online_crc()
            self._admit_from_release_queue()
            return
        self._queue_at_facility(wagon, stage, facility=facility)

    def _queue_at_facility(self, wagon, stage, *, facility=None):
        if facility is None:
            facility = self._commit_station_pin(stage, wagon, preferred_bay=(
                self._wagon_facility(stage, wagon) if not self.physical_feedback else None))
        if stage == 'disassembly':
            self.active_wagons += 1
        self.facility_queues[stage, facility].append(wagon)
        self._start_process(stage, facility)

    def _retry_hj_release(self):
        self._hj_retry_at = None
        self._admit_from_release_queue()

    def _admit_from_release_queue(self):
        while self._release_hold_queue:
            if self._core_sched_joint and self._core_sched_joint.config.enable_deadline_pacer:
                self._core_sched_joint.replan(self)
                idx = self._core_sched_joint.admission(self)
                if idx is None:
                    retry = min(self.config.horizon_s, self.now + self._core_sched_joint.config.replan_interval_s)
                    if self._hj_retry_at is None and retry > self.now:
                        self._hj_retry_at = retry
                        self._at(retry, self._retry_hj_release)
                    return
                wagon = self._release_hold_queue.pop(idx)
            elif self.hj_coopt is not None:
                idx = self.hj_coopt.admission(self)
                if idx is None:
                    retry = self.now + self.hj_coopt.config.review_s
                    if self._hj_retry_at is None and retry <= self.config.horizon_s:
                        self._hj_retry_at = retry
                        self._at(retry, self._retry_hj_release)
                    return
                wagon = self._release_hold_queue.pop(idx)
            elif self.active_wagons >= self.wip_cap:
                return
            else:
                recovery = self._dynamic_recovery
                eligible = (i for i, w in enumerate(self._release_hold_queue)
                            if recovery is None or not recovery.blocked(self, w))
                if self.release_policy == 'rho_release':
                    def release_order(i):
                        w = self._release_hold_queue[i]
                        return w.spec.release_s, sum(w.spec.service_s), w.spec.id

                    idx = min(eligible, key=release_order, default=None)
                else:
                    idx = next(eligible, None)
                if idx is None:
                    retry = self.now + recovery.config.review_s
                    if self._hj_retry_at is None and retry <= self.config.horizon_s:
                        self._hj_retry_at = retry
                        self._at(retry, self._retry_hj_release)
                    return
                wagon = self._release_hold_queue.pop(idx)
            if self._dynamic_recovery is not None:
                self._dynamic_recovery.on_admission(self, wagon)
            self._wagon_admitted_s[wagon.spec.id] = float(self.now)
            self.event_log.append((self.now, 'release_admitted', wagon.spec.id, self.active_wagons + 1))
            if self._core_sched_joint is not None:
                self._joint_station_entered[wagon.spec.id, 'disassembly'] = self.now
            self._queue_at_facility(wagon, 'disassembly')

    def dispatch_asrs_job(
        self,
        kind: str,
        sku: str,
        qty: int,
        target_subline: str,
        *,
        wagon_id: int | None = None,
        hold_keys: tuple[str, ...] = (),
        replenish_id: str | None = None,
        due_slack_s: int | None = None,
        message_id: str | None = None,
    ) -> int | None:
        """Create a real road-network transport job for ASRS consumable/replenishment/fixture movement."""
        signature = (kind, sku, qty, target_subline, wagon_id, tuple(hold_keys), replenish_id, due_slack_s)
        if message_id is not None:
            self._validate_message_id(message_id)
            key = self._asrs_dispatch_acks.get(message_id)
            if key is not None:
                if key[0] != signature:
                    raise ValueError('message_id reused with a different dispatch')
                return key[1]
        asrs_node = self._asrs_dock()
        sub_nodes = self.topology.facilities.get(target_subline) or self.topology.facilities['disassembly']
        sub_node = sub_nodes[0] if wagon_id is None else sub_nodes[self.wagon_index.get(wagon_id, 0) % len(sub_nodes)]
        if kind == 'asrs_fixture_return':
            origin, destination = sub_node, asrs_node
        else:
            origin, destination = asrs_node, sub_node
        if origin == destination:
            return None
        comp = 'coupler'
        if not any(a.vehicle.permits(comp, PAYLOAD_UNITS[comp]) and self.router.path(a.vehicle, origin, destination) is not None
                   for a in self.agents):
            comp = 'brake_valve'
            if not any(a.vehicle.permits(comp, PAYLOAD_UNITS[comp]) and self.router.path(a.vehicle, origin, destination) is not None
                       for a in self.agents):
                return None
        before = len(self.jobs)
        self._create_job(comp, origin, destination, kind)
        job = self.jobs[before]
        effective_slack = (1800 if kind == 'asrs_replenish' else 12600) if due_slack_s is None else int(due_slack_s)
        job.due_s = int(self.now) + effective_slack
        meta = {
            'kind': kind,
            'sku': sku,
            'qty': qty,
            'target_subline': target_subline,
            'wagon_id': wagon_id,
            'hold_keys': tuple(hold_keys),
            'replenish_id': replenish_id,
            'origin': origin,
            'destination': destination,
        }
        self._asrs_job_meta[job.id] = meta
        if self._on_asrs_event is not None:
            self._on_asrs_event('released', job, None, meta, self.now)
        if message_id is not None:
            self._asrs_dispatch_acks[message_id] = signature, job.id
        return job.id

    def schedule_delayed(self, delay_s: float, callback, *args) -> None:
        """Schedule an internal callback on the engine clock after delay_s >= 0."""
        self._at(min(float(self.config.horizon_s), float(self.now) + max(0.0, float(delay_s))), callback, *args)

    def release_material_hold(self, hold_key: str) -> bool:
        """Resume a suspended station operation once replenishment stock is physically available."""
        held = self._material_held_wagons.pop(hold_key, None)
        if held is None:
            return False
        if self.hj_coopt is not None:
            self.hj_coopt.on_regime_recovery(self)
        stage, facility, wagon = held
        self.facility_queues[(stage, facility)].appendleft(wagon)
        self.event_log.append((self.now, 'material_hold_released', wagon.spec.id, stage, facility))
        self.dirty = True
        self._start_process(stage, facility)
        return True

    def _begin_process(self, wagon, stage, facility):
        self._op_start_s[(wagon.spec.id, stage)] = self.now
        inspection = self._causal_rework and self.integrated_config.class_enabled and (
            stage in {'bogie', 'wheelset', 'bogie_disassemble'}
            or (stage in {'coupler', 'brake_valve'} and (self.integrated_config.enable_all_subline_rework
                or stage in (self.integrated_config.rework_probability_override or {}))))
        if stage == 'disassembly':
            wagon.disassembly_start_s = self.now
        elif stage == 'assembly':
            wagon.start_assembly(self.now)
        elif stage == 'bogie_disassemble':
            wagon.branches['bogie'].service_start_s = self.now
            if self._on_subline_event is not None and not inspection:
                self._on_subline_event(
                    'branch_started', wagon, 'bogie', facility,
                    self._serial_hold_or_rework_s(wagon, 'bogie'), self.now,
                )
        elif stage in BRANCHES:
            wagon.branches[stage].service_start_s = self.now
            if self._on_subline_event is not None and not inspection:
                self._on_subline_event(
                    'branch_started', wagon, stage, facility,
                    self._serial_hold_or_rework_s(wagon, stage), self.now,
                )
        return inspection

    def _pipeline_service(self, wagon, stage, index):
        spec = self.stage_pipeline_specs[stage]
        service_s = spec.get('position_service_s')
        if service_s is not None:
            return float(service_s[index])
        weights = spec.get('position_weights')
        if weights is None:
            weights = (1,) * int(spec['positions'])
        total = sum(weights)
        return self._duration(wagon, stage) * weights[index] / total if total else 0.0

    def _schedule_pipeline_position(self, stage, facility, index, item):
        state = self._pipelines[stage, facility]
        state['generation'] += 1
        item['generation'] = state['generation']
        item['waiting_transfer'] = False
        finish = self.shift_calendar.add_work(self.now, self._pipeline_service(item['wagon'], stage, index))
        item['finish_s'] = finish
        self._announced_slot_ends[stage, facility, index] = finish
        self._at(finish, self._finish_pipeline_position, stage, facility, index, item['generation'])

    def _start_pipeline(self, stage, facility):
        spec = self.stage_pipeline_specs[stage]
        state = self._pipelines.setdefault((stage, facility), {
            'positions': [None] * int(spec['positions']), 'last_entry_s': None, 'generation': 0,
        })
        queue = self.facility_queues[stage, facility]
        if state['positions'][0] is not None or not queue:
            return
        ready = self.shift_calendar.next_open(self.now)
        if state['last_entry_s'] is not None:
            ready = max(ready, self.shift_calendar.add_work(state['last_entry_s'], float(spec.get('entry_headway_s', 0))))
        ready = self.shift_calendar.next_open(ready)
        if ready > self.now:
            self._at(ready, self._start_process, stage, facility)
            return
        while queue:
            wagon = self._select_station_wagon(queue, stage)
            if self._on_material_gate is not None and stage in {'bogie', 'bogie_core', 'wheelset'}:
                if not self._on_material_gate(wagon, stage, facility, self.now):
                    self._material_held_wagons[f'{stage}:W{wagon.spec.id}'] = (stage, facility, wagon)
                    self.event_log.append((self.now, 'material_stockout_hold', wagon.spec.id, stage, facility))
                    continue
            item = {'wagon': wagon, 'entry_s': self.now}
            state['positions'][0] = item
            state['last_entry_s'] = self.now
            self._begin_process(wagon, stage, facility)
            self.event_log.append((self.now, 'process_start', wagon.spec.id, stage, facility))
            self._schedule_pipeline_position(stage, facility, 0, item)
            if stage == 'assembly' and self._on_subline_event is not None:
                self._on_subline_event('assembly_started', wagon, stage, facility, None, self.now)
            return

    def _cascade_pipeline(self, stage, facility):
        positions = self._pipelines[stage, facility]['positions']
        for index in range(len(positions) - 2, -1, -1):
            item = positions[index]
            if item is not None and item['waiting_transfer'] and positions[index + 1] is None:
                positions[index], positions[index + 1] = None, item
                self._announced_slot_ends.pop((stage, facility, index), None)
                self._schedule_pipeline_position(stage, facility, index + 1, item)
        self._start_process(stage, facility)

    def _finish_pipeline_position(self, stage, facility, index, generation):
        positions = self._pipelines[stage, facility]['positions']
        item = positions[index]
        if item is None or item['generation'] != generation:
            return
        item['waiting_transfer'] = True
        self._announced_slot_ends.pop((stage, facility, index), None)
        if index < len(positions) - 1:
            self._cascade_pipeline(stage, facility)
            return
        positions[index] = None
        wagon = item['wagon']
        self.process_intervals.append((wagon.spec.id, stage, facility, item['entry_s'], self.now))
        self._cascade_pipeline(stage, facility)
        self._end_process(wagon, stage, facility, -1)

    def extend_pipeline_rework(self, stage, facility, position_idx, extra_work_s):
        if not isfinite(extra_work_s) or extra_work_s < 0:
            raise ValueError('Rework duration must be finite and nonnegative')
        state = self._pipelines.get((stage, facility))
        if state is None:
            raise ValueError(f'Unknown pipeline {(stage, facility)!r}')
        positions = state['positions']
        if not isinstance(position_idx, int) or isinstance(position_idx, bool) or not (0 <= position_idx < len(positions)):
            raise ValueError(f'Pipeline position index out of range: {position_idx!r}')
        item = positions[position_idx]
        if item is None:
            raise ValueError('Pipeline position is empty')
        state['generation'] += 1
        item['generation'] = state['generation']
        item['waiting_transfer'] = False
        finish = self.shift_calendar.add_work(max(self.now, item['finish_s']), extra_work_s)
        item['finish_s'] = finish
        self._announced_slot_ends[stage, facility, position_idx] = finish
        self._at(finish, self._finish_pipeline_position, stage, facility, position_idx, item['generation'])

    def _start_process(self, stage, facility):
        key = stage, facility
        if key in self._bay_outages:
            return
        if int(self.stage_pipeline_specs.get(stage, {}).get('positions', 1)) > 1:
            self._start_pipeline(stage, facility)
            return
        cap = self._bay_capacity_for(stage, facility)
        queue = self.facility_queues[key]
        for slot_idx in range(cap):
            while queue:
                slot = stage, facility, slot_idx
                if slot in self._busy_bay_slots:
                    break
                now = self.shift_calendar.next_open(self.now)
                if now > self.now:
                    self._at(now, self._start_process, stage, facility)
                    return
                wagon = self._select_station_wagon(queue, stage)
                if self._on_material_gate is not None and stage in {'bogie', 'bogie_core', 'wheelset'}:
                    if not self._on_material_gate(wagon, stage, facility, self.now):
                        hold_key = f'{stage}:W{wagon.spec.id}'
                        self._material_held_wagons[hold_key] = (stage, facility, wagon)
                        self.event_log.append((self.now, 'material_stockout_hold', wagon.spec.id, stage, facility))
                        continue
                self._busy_bay_slots.add(slot)
                if all((stage, facility, i) in self._busy_bay_slots for i in range(cap)):
                    self.facility_busy.add(key)
                inspection = self._begin_process(wagon, stage, facility)
                work = self._duration(wagon, stage, nominal=inspection)
                finish = self.shift_calendar.add_work(self.now, work)
                nominal_work = work if inspection else self._duration(wagon, stage, nominal=True)
                self._announced_slot_ends[slot] = (
                    finish if nominal_work == work else self.shift_calendar.add_work(self.now, nominal_work)
                )
                self.process_intervals.append((wagon.spec.id, stage, facility, self.now, finish))
                self.event_log.append((self.now, 'process_start', wagon.spec.id, stage, facility))
                callback = self._finish_rework_inspection if inspection else self._end_process
                self._at(finish, callback, wagon, stage, facility, slot_idx)
                if stage == 'assembly' and self._on_subline_event is not None:
                    self._on_subline_event('assembly_started', wagon, 'assembly', facility, None, self.now)
                break

    def _finish_rework_inspection(self, wagon, stage, facility, slot_idx):
        component = self._bogie_bay_aliases.get(stage, stage)
        self.reveal_rework(wagon.spec.id, component)
        hold = self._serial_hold_or_rework_s(wagon, component)
        if self._on_subline_event is not None:
            self._on_subline_event('branch_started', wagon, component, facility, hold, self.now)
        extra = self._duration(wagon, stage) - self._duration(wagon, stage, nominal=True)
        if extra > 0:
            finish = self.shift_calendar.add_work(self.now, extra)
            self._announced_slot_ends[stage, facility, slot_idx] = finish
            for index in range(len(self.process_intervals) - 1, -1, -1):
                wid, op, bay, start, _ = self.process_intervals[index]
                if (wid, op, bay) == (wagon.spec.id, stage, facility):
                    self.process_intervals[index] = (wid, op, bay, start, finish)
                    break
            self._at(finish, self._end_process, wagon, stage, facility, slot_idx)
        else:
            self._end_process(wagon, stage, facility, slot_idx)

    def _end_process(self, wagon, stage, facility, slot_idx=0):
        self.event_log.append((self.now, 'process_end', wagon.spec.id, stage, facility))
        key = stage, facility
        slot = stage, facility, slot_idx
        self._busy_bay_slots.discard(slot)
        self._announced_slot_ends.pop(slot, None)
        if key not in self._bay_outages:
            self.facility_busy.discard(key)
        self._start_process(stage, facility)
        start_s = self._op_start_s.pop((wagon.spec.id, stage), self.now)
        if stage == 'disassembly':
            self._commit_station_pin('assembly', wagon)
            wagon.disassembly_end_s = self.now
            branches = ('bogie', 'coupler', 'brake_valve') if self.process_topology_mode == 'nested_blocks' else BRANCHES
            for component in branches:
                self._create_job(component, self._stage_out_port('disassembly', facility),
                                 self._commit_station_pin(component, wagon, origin_bay=self._stage_out_port('disassembly', facility),
                                                        preferred_bay=self._wagon_facility(component, wagon) if not self.physical_feedback else None), 'outbound', wagon)
            if self._couple_wheelset_line and self.process_topology_mode != 'nested_blocks' and self._on_wheelset_disassembled is not None:
                self._on_wheelset_disassembled(wagon, facility, self.now)
            if self._on_subline_event is not None:
                self._on_subline_event('disassembled', wagon, 'disassembly', facility, None, self.now)
        elif stage == 'assembly':
            wagon.completed_s = self.now
            for pin_table in (self._station_pins, self._online_station_assignments):
                for pin_key in [k for k in pin_table if k[0] == wagon.spec.id]:
                    pin_table.pop(pin_key, None)
            self.active_wagons -= 1
            if self._on_subline_event is not None:
                self._on_subline_event('assembled', wagon, 'assembly', facility, None, self.now)
            if self.release_policy != 'static':
                self._admit_from_release_queue()
        elif stage == 'bogie_disassemble':
            if self._on_subline_event is not None:
                self._on_subline_event('op_completed', wagon, 'bogie', facility, ('bogie_disassemble', start_s, self.now), self.now)
            self._bogie_phase_done.setdefault(wagon.spec.id, set()).add('teardown_done')
            self._enqueue_process(wagon, 'bogie_core')
            if self._couple_wheelset_line and self._on_wheelset_disassembled is not None:
                self._on_wheelset_disassembled(wagon, facility, self.now)
            self._create_job('wheelset', self._stage_out_port('bogie', facility),
                            self._commit_station_pin('wheelset', wagon, origin_bay=self._stage_out_port('bogie', facility)), 'nested_outbound', wagon)
        elif stage == 'bogie_core':
            if self._on_subline_event is not None:
                self._on_subline_event('op_completed', wagon, 'bogie', facility, ('bogie_core', start_s, self.now), self.now)
            done = self._bogie_phase_done.setdefault(wagon.spec.id, set())
            done.add('core_done')
            if 'wheelset_returned' in done:
                self._enqueue_process(wagon, 'bogie_reassemble')
        elif stage == 'bogie_reassemble':
            if self._on_subline_event is not None:
                self._on_subline_event('op_completed', wagon, 'bogie', facility, ('bogie_reassemble', start_s, self.now), self.now)
            wagon.branches['bogie'].service_end_s = self.now
            self._create_job('bogie', self._stage_out_port('bogie', facility),
                            self._commit_station_pin('assembly', wagon), 'return', wagon)
            if self._on_subline_event is not None:
                self._on_subline_event('branch_completed', wagon, 'bogie', facility, None, self.now)
        else:
            wagon.branches[stage].service_end_s = self.now
            if self._on_subline_event is not None:
                op_name = f'{stage}_overhaul' if stage in {'coupler', 'brake_valve'} else stage
                self._on_subline_event('op_completed', wagon, stage, facility, (op_name, start_s, self.now), self.now)
            if stage == 'wheelset' and self.process_topology_mode == 'nested_blocks':
                self._create_job('wheelset', self._stage_out_port(stage, facility), self._commit_station_pin('bogie', wagon), 'nested_return', wagon)
            else:
                self._create_job(stage, self._stage_out_port(stage, facility), self._commit_station_pin('assembly', wagon), 'return', wagon)
            if self._on_subline_event is not None and (stage != 'wheelset' or not self._couple_wheelset_line):
                self._on_subline_event('branch_completed', wagon, stage, facility, None, self.now)
    def complete_coupled_wheelset(self, wagon_id: int, now_s: float, *, source_in_bay=None):
        """Close WholeLine wheelset execution on RF-MARS and release the return transport leg."""
        record = self._coupled_wheelsets.get(wagon_id)
        if record is None:
            return None
        wagon, facility, start_s = record
        if self.process_topology_mode == 'nested_blocks':
            target_bay = self._commit_station_pin('bogie', wagon)
            phase = 'nested_return'
        else:
            target_bay = self._commit_station_pin('assembly', wagon)
            phase = 'return'
        origin_bay = source_in_bay or facility
        origin_port = self._stage_out_port('wheelset', origin_bay)
        before = len(self.jobs)
        self._create_job('wheelset', origin_port, target_bay, phase, wagon)
        self._coupled_wheelsets.pop(wagon_id, None)
        self.process_intervals.append((wagon.spec.id, 'wheelset', facility, start_s, now_s))
        self.event_log.append((now_s, 'process_end', wagon.spec.id, 'wheelset', facility))
        wagon.branches['wheelset'].service_end_s = now_s
        if self._on_subline_event is not None:
            self._on_subline_event('op_completed', wagon, 'wheelset', facility, ('whole_line_18stage', start_s, now_s), now_s)
            self._on_subline_event('branch_completed', wagon, 'wheelset', facility, None, now_s)
        self.dirty = True
        return self.jobs[before] if len(self.jobs) > before else None

    def inject_order(self, station: str, *, due_slack_s: int = 600, urgent: bool = False) -> dict[str, Any]:
        """Inject a station delivery order into the live RF-MARS engine."""
        if station not in self.topology.nodes:
            raise ValueError(f'Unknown station node: {station!r}')
        disassembly = self.topology.facilities['disassembly'][0]
        assembly = self.topology.facilities['assembly'][0]
        component = 'brake_valve'
        clicked_role = 'dropoff'
        if station == disassembly:
            pickup = station
            dropoff = self.topology.facilities['brake_valve'][0]
            clicked_role = 'pickup'
        else:
            for branch in BRANCHES:
                if station in self.topology.facilities[branch]:
                    component = branch
                    break
            pickup = disassembly if station != assembly else self.topology.facilities['brake_valve'][0]
            dropoff = station
            if not any(self.router.path(a.vehicle, pickup, dropoff) is not None and a.vehicle.permits(component, PAYLOAD_UNITS[component])
                       for a in self.agents):
                component = 'brake_valve'
                if not any(self.router.path(a.vehicle, pickup, dropoff) is not None for a in self.agents):
                    pickup = assembly if pickup != assembly else disassembly
        before = len(self.jobs)
        self._create_job(component, pickup, dropoff, 'outbound' if not urgent else 'urgent')
        job = self.jobs[before]
        if urgent:
            job.released_s = max(0, int(self.now) - 180)
        job.due_s = int(self.now) + int(due_slack_s)
        self.dirty = True
        self._settle()
        return {
            'task_id': f'U{job.id:04d}' if urgent else f'O{job.id:04d}',
            'job_id': job.id,
            'pickup': pickup,
            'dropoff': dropoff,
            'clicked': station,
            'clicked_role': clicked_role,
            'component': component,
            'step': self.now,
            'due_step': job.due_s,
            'network_nodes': len(self.topology.nodes),
        }

    @staticmethod
    def _validate_message_id(message_id):
        if not isinstance(message_id, str) or not message_id.strip() or len(message_id) > 200:
            raise ValueError('message_id must be a nonempty string of at most 200 characters')

    def inject_urgent(self, pickup: str | None = None, dropoff: str | None = None, *,
                      due_slack_s: int = 300, component: str = 'brake_valve',
                      existing_job_id: int | None = None, wagon_id: int | None = None,
                      allow_preempt_unpicked: bool | None = None, message_id: str | None = None) -> dict[str, Any]:
        """Insert an urgent leg or tighten a live leg without duplicating material."""
        signature = (pickup, dropoff, due_slack_s, component, existing_job_id, wagon_id, allow_preempt_unpicked)
        if message_id is not None:
            self._validate_message_id(message_id)
            key = self._expedite_acks.get(message_id)
            if key is not None:
                if key[0] != signature:
                    raise ValueError('message_id reused with a different expedite')
                return dict(key[1], idempotent_replay=True)
        if component not in PAYLOAD_UNITS or due_slack_s <= 0:
            raise ValueError('A valid component and positive due slack are required')
        expedited = existing_job_id is not None or wagon_id is not None
        if expedited:
            candidates = [j for j in self.jobs
                          if (j.id == existing_job_id if existing_job_id is not None else j.component == component)
                          and (wagon_id is None or j.wagon == wagon_id)
                          and (pickup is None or j.origin == pickup) and (dropoff is None or j.destination == dropoff)
                          and self.commitment_guard.job_tier(self, j) in {TIER_UNCOMMITTED, TIER_SOFT}]
            if not candidates:
                raise ValueError('No matching pending or pre-departure transport')
            job = min(candidates, key=lambda j: (j.due_s, j.id))
            job.due_s = min(job.due_s, int(self.now) + due_slack_s)
        else:
            if pickup not in self.topology.nodes or dropoff not in self.topology.nodes:
                raise ValueError(f'Unknown pickup or dropoff node: {pickup!r} -> {dropoff!r}')
            self._create_job(component, pickup, dropoff, 'urgent')
            job = self.jobs[-1]
            job.released_s = max(0, int(self.now) - 180)
            job.due_s = int(self.now) + due_slack_s
        preempted = False
        if (self.commitment_guard.config.enable_preempt_unpicked and allow_preempt_unpicked is not False
                and job.id in self.pending and not self._has_compatible_idle(job)):
            candidates = sorted((a for a in self.agents if a.job is not None
                                 and self.commitment_guard.job_tier(self, a.job, a) == TIER_SOFT
                                 and a.vehicle.permits(job.component, job.payload)),
                                key=lambda a: (-a.job.due_s, a.id))
            preempted = any(self.try_preempt_unpicked(a, job)
                            for a in self._traffic_recovery_order(candidates, job))
        self.dirty = True
        self._settle()
        result = dict(task_id=f'U{job.id:04d}', job_id=job.id, pickup=job.origin, dropoff=job.destination,
                    component=job.component, wagon_id=job.wagon, expedited=expedited,
                    preempted_unpicked=preempted, step=self.now, due_step=job.due_s)
        if message_id is not None:
            result.update(message_id=message_id, idempotent_replay=False)
            self._expedite_acks[message_id] = signature, result.copy()
        return result

    def _traffic_recovery_order(self, candidates, job):
        if not self._traffic_feedback:
            return candidates
        self._meso.update(self.calendar, self.now)
        cache = {}
        ranked = sorted(candidates, key=lambda a: (self.hj_coopt.recovery_score(self, a, job, cache),
                                                    -a.job.due_s, a.id))
        return ranked[:1]

    def _has_compatible_idle(self, job):
        estimates = {}
        return any(self._tour_duration(self.agents[i], job, estimates) is not None
                   for i in self.idle - self._fleet_unavailable)

    def try_preempt_unpicked(self, agent, new_job, *, reason='urgent') -> bool:
        """Single-writer transaction. No custody/WMS hooks run before departure."""
        old = agent.job
        guard = self.commitment_guard
        if not guard.permits(self, agent, old, new_job):
            return False
        if not self._forecasting and (self._cvcr is not None or reason == 'pdg'):
            if self._cvcr is None:
                return False
            decision = self._cvcr.evaluate_preempt_swap(self, agent, old, new_job)
            if not decision.accepted or (self._dynamic_recovery is not None
                                         and decision.net_gain < self._dynamic_recovery.config.min_gain_s):
                return False
        pre_commit_tier = guard.job_tier(self, old, agent)
        if pre_commit_tier != TIER_SOFT:
            guard.audit.hard_tier_preempt_violations += 1
            return False
        owner, replacement = str(old.id), str(new_job.id)
        calendar = self.calendar
        keys, follow_keys = set(calendar.bookings), set(calendar.follow_bookings)
        epoch = calendar.epoch
        saved_bookings = {k: list(v) for k, v in calendar.bookings.items()}
        saved_follow_bookings = {k: list(v) for k, v in calendar.follow_bookings.items()}
        old_fields, new_fields, agent_fields = vars(old).copy(), vars(new_job).copy(), vars(agent).copy()
        pending, grants = self.pending.copy(), self.job_granted_s.copy()
        events, sequence = self.events.copy(), self._event_sequence
        had_generation = agent.id in self._departure_generation
        generation = self._departure_generation.get(agent.id, 0)
        start_nodes = self._chained_start_nodes.copy()
        blockers = self._assignment_blocker.copy()
        berth_pending = self._berth_pending.copy()
        traffic_waiting = self._traffic_waiting.copy()
        traffic_counts = self._traffic_counts.copy()
        traffic_shifts = self._traffic_shifts
        primary_attribution = self._traffic_primary_attribution.copy()
        traffic_latency = len(self._traffic_latency_ns)
        traffic_funnel = len(self._traffic_search_funnel)
        meso = deepcopy(self._meso)
        traffic_etas = self._traffic_etas.copy()
        sipp = self._traffic_treatment.sipp if self._traffic_treatment else None
        sipp_before = sipp.telemetry.copy() if sipp else None
        counters = (self.max_dispatch_wait, self.guard_delayed, self.route_alternates_selected,
                    self._servo_dock_calls, self._servo_dock_steps)
        waits, log = len(self._guard_waits_s), len(self.event_log)
        conflict_wait = self._first_conflict_wait_s.copy()
        provider_audit = getattr(self._rolling_policy, '_audit', None)
        audit_before = deepcopy(provider_audit)
        saved = None
        delivery = self._delivery_kpi_recorder
        delivery_checkpoint = delivery.checkpoint() if delivery is not None else None
        try:
            saved = calendar.release_owner(owner)
            self.idle.add(agent.id)
            if self._assign(agent, new_job) is False:
                raise StaleTrajectory('replacement changed before commit')
            old.assigned_s = old.agent = None
            self.job_granted_s.pop(old.id, None)
            self.pending[old.id] = old
            self.event_log.append((self.now, 'preempted_unpicked', old.id, new_job.id, agent.id))
            self.event_log.append((self.now, 'preemption_reason', new_job.id, reason))
        except Exception as exc:
            if delivery is not None:
                delivery.restore(delivery_checkpoint)
            calendar.restore(saved_bookings, saved_follow_bookings)
            guard.audit.preempt_rollback_reason = f'{type(exc).__name__}: {exc}'
            self._probe_cache.clear()
            self._probe_epoch = -1
            vars(old).update(old_fields)
            vars(new_job).update(new_fields)
            vars(agent).update(agent_fields)
            self.idle.discard(agent.id)
            self.pending, self.job_granted_s = pending, grants
            self.events, self._event_sequence = events, sequence
            if had_generation:
                self._departure_generation[agent.id] = generation
            else:
                self._departure_generation.pop(agent.id, None)
            self._chained_start_nodes = start_nodes
            self._assignment_blocker = blockers
            self._berth_pending = berth_pending
            self._traffic_waiting, self._traffic_counts = traffic_waiting, traffic_counts
            self._traffic_shifts, self._traffic_primary_attribution = traffic_shifts, primary_attribution
            del self._traffic_latency_ns[traffic_latency:]
            del self._traffic_search_funnel[traffic_funnel:]
            self._meso = meso
            self._traffic_etas = traffic_etas
            if sipp:
                sipp.telemetry = sipp_before
            (self.max_dispatch_wait, self.guard_delayed, self.route_alternates_selected,
             self._servo_dock_calls, self._servo_dock_steps) = counters
            del self._guard_waits_s[waits:]
            del self.event_log[log:]
            self._first_conflict_wait_s = conflict_wait
            if isinstance(provider_audit, dict):
                provider_audit.clear()
                provider_audit.update(audit_before)
            guard.audit.preempt_rollbacks += 1
            return False
        guard.audit.hard_tier_preempt_violations += int(pre_commit_tier != TIER_SOFT)
        guard.accepted(self.now, agent, old, new_job)
        return True

    def _end_bay_outage(self, stage: str, facility: str) -> None:
        key = (stage, facility)
        if self._bay_outages.get(key) != self.now:
            return
        del self._bay_outages[key]
        if self.hj_coopt is not None:
            self.hj_coopt.on_regime_recovery(self)
        cap = self._bay_capacity_for(stage, facility)
        if not any((stage, facility, i) in self._busy_bay_slots for i in range(cap)):
            self.facility_busy.discard(key)
        self._start_process(stage, facility)
        self.dirty = True
        self.event_log.append((self.now, 'bay_restored', stage, facility))

    def _begin_bay_outage(self, stage, bay, end):
        key = stage, bay
        end = max(self._bay_outages.get(key, self.now), end)
        if self._bay_outages.get(key) != end:
            self._bay_outages[key] = end
            self._at(end, self._end_bay_outage, stage, bay)
        self.facility_busy.add(key)
        self.event_log.append((self.now, 'fault_bay_outage', stage, bay, end))
        canonical = PIN_GROUP.get(stage, stage)
        started = {(wid, PIN_GROUP.get(op, op))
                   for wid, op, facility, _start, _end in self.process_intervals if facility == bay}
        started.update((wid, PIN_GROUP.get(op, op)) for wid, op in self._op_start_s)
        for table in (self._station_pins, self._online_station_assignments):
            for pin_key in [k for k, v in table.items()
                            if v == bay and k[1] == canonical and (k[0], k[1]) not in started]:
                table.pop(pin_key, None)
        return {'kind': 'bay_outage', 'stage': stage, 'bay': bay, 'start_s': self.now, 'end_s': end}

    def _reveal_fixed_layout_disturbance(self, event):
        from .fixed_layout_disturbances import reveal_fixed_layout_disturbance
        return reveal_fixed_layout_disturbance(self, event)

    def _lane_closure_drain_s(self, resource):
        resources = {resource}
        meta = self.calendar.follow_meta.get(resource)
        if meta is not None:
            resources.add(f"corridor:{meta['group_id']}")
        resources.update(key for key, _ in self.calendar.locks.get(resource, ())
                         if key.startswith(('group:', 'opposing:')))
        return ceil(max((entry[1] for key in resources
                         for bookings in (self.calendar.bookings, self.calendar.follow_bookings)
                         for entry in bookings.get(key, ()) if entry[1] > self.now), default=self.now))

    def _lane_closure_window(self, resource, earliest, duration):
        """Find an opening between published traversals of this lane."""
        entries = sorted((*self.calendar.bookings.get(resource, ()),
                          *self.calendar.follow_bookings.get(resource, ())))
        start = earliest
        for entry in entries:
            left, right = entry[:2]
            if start + duration <= left:
                break
            if start < right:
                start = ceil(right)
        return start

    def inject_fault(self, kind: str, *, target: str | None = None, duration_s: float = 300.0,
                     earliest_s: int | None = None, latest_s: int | None = None) -> dict[str, Any]:
        """Inject a dynamic lane closure or bay outage into the live RF-MARS engine."""
        dur = max(1, ceil(float(duration_s)))
        if kind == 'lane_closure':
            lanes = sorted(r for r in self.topology.resources if r.startswith('lane:') and ':home' not in r and 'rf-mars-parking' not in r)
            res = target if target and target in self.topology.resources else (lanes[0] if lanes else sorted(self.topology.resources)[0])
            if target and target.startswith('corridor:') and any(
                    target == f"corridor:{meta['group_id']}" for meta in self._follow_meta.values()):
                res = target
            start = (self._lane_closure_window(res, earliest_s, dur) if latest_s is not None
                     else self._lane_closure_drain_s(res))
            if latest_s is not None and start > latest_s:
                raise ValueError(f'Committed traffic cannot drain on {res} before {latest_s}')
            end = min(int(self.config.horizon_s), start + dur)
            closure = Closure(res, start, max(start + 1, end), 'corridor_blockage')
            self.closures = (*self.closures, closure)
            self.calendar.closures[res].append((closure.start_s, closure.end_s))
            self.calendar.epoch += 1
            self._at(closure.start_s, self._closure, closure, 1, announced=True)
            self._at(closure.end_s, self._closure, closure, -1, announced=True)
            self.event_log.append((self.now, 'fault_lane_closure', res, closure.start_s, closure.end_s))
            return {'kind': kind, 'resource': res, 'start_s': closure.start_s, 'end_s': closure.end_s}
        if kind == 'bay_outage':
            stage = 'bogie'
            bay = target or self.topology.facilities[stage][0]
            for st_name, bays in self.topology.facilities.items():
                if bay in bays:
                    stage = st_name
                    break
            return self._begin_bay_outage(stage, bay, min(float(self.config.horizon_s), self.now + dur))
        raise ValueError(f'Unsupported engine fault kind: {kind!r}')

    def inject_physical_hazard(self, x: float, y: float, *, vx: float = 0.0, vy: float = 0.0,
                               radius: float = 0.4, start_s: float | None = None, duration_s: float = 10.0):
        """Register a transient planar obstacle for physical CBF shield verification."""
        start = float(self.now if start_s is None else start_s)
        end = start + max(0.5, float(duration_s))
        self._physical_hazards.append((start, end, Circle(float(x), float(y), float(vx), float(vy), float(radius))))
        return {'x': float(x), 'y': float(y), 'vx': float(vx), 'vy': float(vy), 'radius': float(radius),
                'start_s': start, 'end_s': end}

    def _step_conflict_end(self, step: Step, cur_node: str, start_s: int, footprint: int) -> int | None:
        """Return earliest retry time > start_s if step conflicts at start_s under fixed-G3, else None."""
        end_s = start_s + step.seconds
        if step.seconds == 0:
            return None
        # A marked reverse-evacuation step is inside the very corridor that
        # ``immobilize_carrier`` just sealed for it; ``calendar.closure_exempt``
        # carries exactly those keys for the duration of the evacuation sweep.
        exempt = (getattr(self.calendar, 'closure_exempt', frozenset())
                  if getattr(step, 'evacuation_reverse', False) else frozenset())
        meta = self.calendar.follow_meta.get(step.resource)
        if meta is not None and step.resource.startswith('lane:'):
            next_node = self._arc_endpoints.get((step.resource, cur_node))
            direction = (getattr(step, 'direction', 0)
                         or self.calendar.follow_directions.get((step.resource, cur_node, next_node), 1))
            corridor = f"corridor:{meta['group_id']}"
            gate = f"follow_gate:{meta['group_id']}:{step.resource}"
            gate_end = start_s + meta['headway_s']
            for key in (step.resource, corridor):
                if key in exempt:
                    continue
                for a, b in self.calendar.closures.get(key, ()):
                    if a < end_s and start_s < b:
                        return max(start_s + 1, int(b))
            for a, b in self.calendar.closures.get(gate, ()):
                if a < gate_end and start_s < b:
                    return max(start_s + 1, int(b))
            gate_blocked = self.calendar._next_conflict(gate, start_s, gate_end)
            if gate_blocked is not None:
                return max(start_s + 1, int(gate_blocked))
            blocked = self.calendar._next_follow_conflict(
                meta, step.resource, direction, start_s, end_s, footprint,
                preserve_legacy_fifo=self._preserve_legacy_t0_timing,
            )
            if blocked is not None:
                return max(start_s + 1, int(blocked))
            # Check exclusive conflict locks on this follow lane (matching verify_guarded_trajectory).
            for res, gap in self.calendar.locks.get(step.resource, ()):
                if not res.startswith('conflict:'):
                    continue
                for a, b in (self.calendar.closures.get(res, ()) if res not in exempt else ()):
                    if a < end_s and start_s < b:
                        return max(start_s + 1, int(b))
                c_blocked = self.calendar._next_conflict(res, start_s, end_s + gap)
                if c_blocked is not None:
                    return max(start_s + 1, int(c_blocked))
            return None
        for res, gap in self.calendar.resources(step.resource):
            for a, b in (self.calendar.closures.get(res, ()) if res not in exempt else ()):
                if a < end_s and start_s < b:
                    return max(start_s + 1, int(b))
            blocked = self.calendar._next_conflict(res, start_s, end_s + gap)
            if blocked is not None:
                return max(start_s + 1, int(blocked))
        return None

    def _node_max_hold_end(self, node_res: str, start_s: int, *, unlimited: bool = False) -> int:
        """Return latest end time t_end >= start_s where holding on node_res is conflict-free."""
        limit = int(self.config.horizon_s) + 7200
        if unlimited:
            return limit
        max_end = limit
        for res, gap in self.calendar.resources(node_res):
            for a, b in self.calendar.closures.get(res, ()):
                if b > start_s:
                    if a <= start_s:
                        return start_s
                    max_end = min(max_end, int(a))
            for a, b, _ in self.calendar.bookings.get(res, ()):
                if b > start_s:
                    if a <= start_s:
                        return start_s
                    max_end = min(max_end, int(a) - gap)
        return max(start_s, max_end)

    def _node_next_free_after(self, node_res: str, blocked_at: int) -> int:
        """Return earliest time > blocked_at where node_res becomes free after the booking/closure ending a safe interval."""
        next_t = blocked_at + 1
        limit = int(self.config.horizon_s) + 7200
        while next_t < limit:
            bumped = next_t
            for res, gap in self.calendar.resources(node_res):
                for a, b in self.calendar.closures.get(res, ()):
                    if a <= bumped < b:
                        bumped = max(bumped, int(b))
                for a, b, _ in self.calendar.bookings.get(res, ()):
                    if a - gap <= bumped < b:
                        bumped = max(bumped, int(b))
            if bumped == next_t:
                return next_t
            next_t = bumped
        return limit

    def _plan_sipp_tail(self, owner: str, src_id: str, rem_steps: tuple, now_i: int, footprint: int,
                        *, min_hold_s: int = 0, home_start: bool = False, allow_initial_cbf_stop: bool = False,
                        reverse_hold: bool = False, max_expansions: int = 16_000):
        """G3-compliant multi-interval A* 1D-SIPP search along rem_steps (enforces follow_gate, safe_wait, MAX_DOCK_HOLD_S)."""
        from .spatiotemporal_planner import MAX_DOCK_HOLD_S, safe_wait

        n = len(rem_steps)
        if n == 0:
            return None
        limit = int(self.config.horizon_s) + 7200
        # Precompute node before each step and exact admissible A* suffix duration heuristic
        nodes_before = [src_id]
        cur = src_id
        for s in rem_steps:
            if s.resource.startswith('node:'):
                cur = s.resource.removeprefix('node:')
            elif s.resource.startswith('lane:'):
                cur = self._arc_endpoints.get((s.resource, cur), cur)
            nodes_before.append(cur)
        suffix = [0] * (n + 1)
        for k in range(n - 1, -1, -1):
            suffix[k] = suffix[k + 1] + rem_steps[k].seconds

        # A* priority queue over (f = t + suffix[idx], -idx, t, step_idx, wait_tuple_of_(idx, wait_s))
        heap = [(now_i + suffix[0], 0, now_i, 0, ())]
        best_seen: dict[tuple[int, int], int] = {}
        expansions = 0
        while heap and expansions < max_expansions:
            _, _, t, idx, waits = heappop(heap)
            if idx == n:
                # Reconstruct steps and exact fixed-G3 claims (including follow_gate)
                wait_map = dict(waits)
                built: list[Step] = []
                claims_raw: list[tuple[str, int, int]] = []
                follow_claims = []
                cur_t = now_i
                for k, s in enumerate(rem_steps):
                    w = wait_map.get(k, 0)
                    if w > 0:
                        w_node = f'node:{nodes_before[k]}'
                        if not (k == 0 and home_start):
                            built.append(Step(w_node, w, WAIT))
                            for res, gap in self.calendar.resources(w_node):
                                claims_raw.append((res, cur_t, cur_t + w + gap))
                        cur_t += w
                    built.append(s)
                    if s.seconds > 0:
                        meta = self.calendar.follow_meta.get(s.resource)
                        if meta is not None and s.resource.startswith('lane:'):
                            nxt = self._arc_endpoints.get((s.resource, nodes_before[k]))
                            direction = self.calendar.follow_directions.get((s.resource, nodes_before[k], nxt), 1)
                            h = meta['headway_s']
                            follow_claims.append((s.resource, meta['group_id'], direction, h,
                                                  cur_t, cur_t + s.seconds, owner, footprint))
                            claims_raw.append((f"follow_gate:{meta['group_id']}:{s.resource}", cur_t, cur_t + h))
                            for res, gap in self.calendar.locks.get(s.resource, ()):
                                if res.startswith('conflict:'):
                                    claims_raw.append((res, cur_t, cur_t + s.seconds + gap))
                        else:
                            for res, gap in self.calendar.resources(s.resource):
                                claims_raw.append((res, cur_t, cur_t + s.seconds + gap))
                    cur_t += s.seconds
                merged = []
                for res, a, b in sorted(claims_raw):
                    if merged and merged[-1].resource == res and a <= merged[-1].end:
                        merged[-1] = replace(merged[-1], end=max(merged[-1].end, b))
                    else:
                        merged.append(_Claim(res, a, b, owner))
                return wait_map.get(0, 0), tuple(built), (tuple(merged), tuple(follow_claims))

            expansions += 1
            step = rem_steps[idx]
            node_here = nodes_before[idx]
            if step.seconds == 0:
                key = (idx + 1, t)
                if key not in best_seen:
                    best_seen[key] = t
                    heappush(heap, (t + suffix[idx + 1], -(idx + 1), t, idx + 1, waits))
                continue

            if step.resource.startswith('node:'):
                if self._step_conflict_end(step, node_here, t, footprint) is None:
                    nt = t + step.seconds
                    next_max = self._node_max_hold_end(f'node:{nodes_before[idx + 1]}', nt, unlimited=False) if idx + 1 < n else nt
                    key = (idx + 1, next_max)
                    if nt < best_seen.get(key, 10**12):
                        best_seen[key] = nt
                        heappush(heap, (nt + suffix[idx + 1], -(idx + 1), nt, idx + 1, waits))
                continue

            # Lane step: enforce fixed-G3 hold rules (safe_wait & MAX_DOCK_HOLD_S, except home_start / initial CBF stop).
            hold_node_res = f'node:{node_here}'
            unlimited = (idx == 0 and home_start)
            can_hold = (unlimited or safe_wait(self.topology, node_here)
                        or (idx == 0 and allow_initial_cbf_stop)
                        or (reverse_hold and idx <= 2))
            if not can_hold:
                max_end = t
            else:
                cal_max = self._node_max_hold_end(hold_node_res, t, unlimited=unlimited)
                max_end = cal_max if unlimited else min(cal_max, t + MAX_DOCK_HOLD_S)
            t_dep = t + (min_hold_s if idx == 0 else 0)
            if t_dep > max_end:
                continue
            dest_node_res = f'node:{nodes_before[idx + 1]}'
            dest_is_safe = (idx + 1 < n and safe_wait(self.topology, nodes_before[idx + 1]))
            # On safe_wait station/dock nodes, also sample staggered departures within [t, max_end]
            # so downstream non-safe-wait road corridors can be cleared legally from a safe dock hold.
            emitted_any = False
            while t_dep <= max_end:
                conf = self._step_conflict_end(step, node_here, t_dep, footprint)
                if conf is not None:
                    t_dep = conf
                    continue
                arr_t = t_dep + step.seconds
                if idx + 1 < n and rem_steps[idx + 1].seconds > 0 and rem_steps[idx + 1].resource.startswith('node:'):
                    nconf = self._step_conflict_end(rem_steps[idx + 1], nodes_before[idx + 1], arr_t, footprint)
                    if nconf is not None:
                        t_dep = max(t_dep + 1, nconf - step.seconds)
                        continue
                dest_max_end = self._node_max_hold_end(dest_node_res, arr_t, unlimited=False) if idx + 1 < n else limit
                w = t_dep - t
                new_waits = (*waits, (idx, w)) if w > 0 else waits
                # If the destination is NOT a safe_wait node, exact arrival time matters (cannot wait there).
                key = (idx + 1, dest_max_end) if dest_is_safe else (idx + 1, arr_t)
                if arr_t < best_seen.get(key, 10**12):
                    best_seen[key] = arr_t
                    heappush(heap, (arr_t + suffix[idx + 1], -(idx + 1), arr_t, idx + 1, new_waits))
                    emitted_any = True
                if not can_hold:
                    break
                if dest_is_safe and dest_max_end >= limit:
                    break
                if dest_is_safe:
                    next_free = self._node_next_free_after(dest_node_res, dest_max_end)
                    t_dep = max(t_dep + 1, next_free - step.seconds)
                else:
                    # On safe_wait origin feeding a non-safe-wait road chain, probe staggered dock departures
                    step_inc = 5 if (t_dep - t) < 30 else 10
                    if unlimited and emitted_any and t_dep - t >= 120:
                        break
                    t_dep = t_dep + step_inc
        return None

    def _verify_and_commit_cbf_tail(self, agent, src_id, now_i, wait0, built, bundle, *,
                                    home_start: bool, allow_initial_cbf_stop: bool, new_home: str | None = None,
                                    evacuation_reverse: bool = False, evacuation_lanes=(),
                                    evacuation_corridors=()):
        """Run the common fixed-G3 trajectory verifier before committing any CBF rebooked tail."""
        from .spatiotemporal_planner import verify_guarded_trajectory

        owner = str(agent.job.id)
        depart_s = now_i + wait0 if home_start else now_i
        verify_guarded_trajectory(
            self.calendar, self.topology, built, depart=depart_s, ready=now_i, owner=owner,
            start_node=src_id, vehicle=agent.vehicle, planned_epoch=self.calendar.epoch,
            initial_load_state='loaded' if agent.job.picked_s is not None and agent.job.delivered_s is None else 'empty',
            claims=bundle, router=self.router, arc_index=self._traffic_arc_index,
            expected_dock_s=self._approved_dock_s(agent, agent.job),
            allow_partial_tail=True, allow_initial_cbf_stop=allow_initial_cbf_stop,
            evacuation_reverse=evacuation_reverse, evacuation_lanes=evacuation_lanes,
            evacuation_corridors=evacuation_corridors,
        )
        self.calendar.commit(bundle)
        if new_home is not None and new_home != agent.home:
            self._berth_pending[agent.id] = new_home
        agent.steps = (*agent.steps[:agent.index + 1], *built)
        if wait0 == 0:
            return True, built[0], 0
        if home_start:
            self._enter(agent, agent.resource)
            self._at(now_i + wait0, self._guarded_next, agent)
            return False, None, wait0
        wait_step = built[0]
        for res, _ in self.calendar.resources(wait_step.resource):
            self._active_resources.setdefault(res, set()).add(agent.id)
        agent.visited.discard(wait_step.resource)
        super()._begin_step(agent, wait_step)
        return False, None, wait0

    @staticmethod
    def _split_partial_legs(steps: tuple) -> tuple[tuple, ...]:
        """Split any 1-, 2-, or 3-leg tour tail into sequential legs at milestone boundaries."""
        legs, cur = [], []
        for s in steps:
            cur.append(s)
            if s.milestone in {'picked', 'delivered', 'home'}:
                legs.append(tuple(cur))
                cur = []
        if cur:
            legs.append(tuple(cur))
        return tuple(legs)

    def _plan_leg_dp_tail(self, agent, src_id: str, clean_steps: tuple, now_i: int, *,
                          min_hold_s: int = 0, home_start: bool = False, allow_stop: bool = False):
        """Exact fixed-G3 leg-by-leg DP over legal safe_wait dock/origin holds (<= MAX_DOCK_HOLD_S)."""
        from .spatiotemporal_planner import (
            MAX_DOCK_HOLD_S,
            TrajectoryRejected,
            safe_wait,
            verify_guarded_trajectory,
        )

        legs = self._split_partial_legs(clean_steps)
        if not legs:
            return None
        owner = str(agent.job.id)
        footprint = agent.vehicle.footprint
        # Precompute starting node of each leg
        leg_starts = [src_id]
        cur = src_id
        for leg in legs[:-1]:
            for s in leg:
                if s.resource.startswith('node:'):
                    cur = s.resource.removeprefix('node:')
                elif s.resource.startswith('lane:'):
                    cur = self._arc_endpoints.get((s.resource, cur), cur)
            leg_starts.append(cur)
        leg_durs = [sum(s.seconds for s in leg) for leg in legs]
        n_legs = len(legs)

        def _combine(chosen):
            """Assemble steps + merged claims from [(wait_s, depart_s, leg_steps, leg_claims), ...]."""
            built: list[Step] = []
            raw: list[tuple[str, int, int]] = []
            follows = []
            for li, (w_s, dep_s, leg_steps, (n_cl, f_cl)) in enumerate(chosen):
                if w_s > 0 and not (li == 0 and home_start):
                    w_res = f'node:{leg_starts[li]}'
                    built.append(Step(w_res, w_s, WAIT))
                    w_start = dep_s - w_s
                    for res, gap in self.calendar.resources(w_res):
                        raw.append((res, w_start, dep_s + gap))
                built.extend(leg_steps)
                for c in n_cl:
                    raw.append((c.resource, c.start, c.end))
                follows.extend(f_cl)
            merged = []
            for res, a, b in sorted(raw):
                if merged and merged[-1].resource == res and a <= merged[-1].end:
                    merged[-1] = replace(merged[-1], end=max(merged[-1].end, b))
                else:
                    merged.append(_Claim(res, a, b, owner))
            follows.sort()
            return chosen[0][0], tuple(built), (tuple(merged), tuple(follows))

        budget = [400]

        def _dfs(li: int, arr_t: int, acc: list):
            if li == n_legs:
                wait0, built, bundle = _combine(acc)
                depart_s = now_i + wait0 if home_start else now_i
                try:
                    verify_guarded_trajectory(
                        self.calendar, self.topology, built, depart=depart_s, ready=now_i, owner=owner,
                        start_node=src_id, vehicle=agent.vehicle, planned_epoch=self.calendar.epoch,
                        initial_load_state='loaded' if agent.job.picked_s is not None and agent.job.delivered_s is None else 'empty',
                        claims=bundle, router=self.router, arc_index=self._traffic_arc_index,
                        expected_dock_s=self._approved_dock_s(agent, agent.job),
                        allow_partial_tail=True, allow_initial_cbf_stop=allow_stop,
                    )
                    return wait0, built, bundle
                except TrajectoryRejected:
                    return None
            if budget[0] <= 0:
                return None
            l_src = leg_starts[li]
            unlimited = (li == 0 and home_start)
            can_hold = unlimited or safe_wait(self.topology, l_src) or (li == 0 and allow_stop)
            min_w = min_hold_s if li == 0 else 0
            if not can_hold:
                max_end = arr_t
            else:
                cal_max = self._node_max_hold_end(f'node:{l_src}', arr_t, unlimited=unlimited)
                max_end = cal_max if unlimited else min(cal_max, arr_t + MAX_DOCK_HOLD_S)
            t_try = arr_t + min_w
            tried = 0
            max_tries = 32 if not unlimited else 64
            while t_try <= max_end and budget[0] > 0 and tried < max_tries:
                budget[0] -= 1
                tried += 1
                dep, _, cl = self._plan_contiguous(
                    legs[li], t_try, owner, start_node=l_src, footprint=footprint, latest_departure=max_end,
                )
                if cl is None or dep < t_try or dep > max_end:
                    break
                w_s = dep - arr_t
                acc.append((w_s, dep, legs[li], cl))
                found = _dfs(li + 1, dep + leg_durs[li], acc)
                if found is not None:
                    return found
                acc.pop()
                if not can_hold:
                    break
                t_try = dep + 1
            return None

        return _dfs(0, now_i, [])

    def _cbf_rebook_tail(self, agent, src_id, rem_steps, *, min_hold_s: int = 0):
        """Transactionally re-book remaining tour steps under fixed-G3 after a CBF speed reduction or safe stop."""
        from .spatiotemporal_planner import (
            MAX_DOCK_HOLD_S,
            TrajectoryRejected,
            safe_wait,
        )

        owner = str(agent.job.id)
        now_i = int(self.now)
        # Strip stale prior WAIT steps so G3-verified rebooking computes exact fresh waits.
        clean_steps = tuple(s for s in rem_steps if s.milestone != WAIT)
        saved = self.calendar.release_tail(owner, now_i)
        footprint = agent.vehicle.footprint
        home_start = agent.index < 0
        allow_stop = min_hold_s > 0
        try:
            # Path 1: G3-verified contiguous tail (respecting safe_wait and MAX_DOCK_HOLD_S).
            can_hold_src = home_start or safe_wait(self.topology, src_id) or allow_stop
            cal_max = self._node_max_hold_end(f'node:{src_id}', now_i, unlimited=home_start) if can_hold_src else now_i
            max_end_src = cal_max if home_start else min(cal_max, now_i + MAX_DOCK_HOLD_S)
            earliest_dep = now_i + min_hold_s
            if earliest_dep <= max_end_src:
                depart, _, claims = self._plan_contiguous(
                    clean_steps, earliest_dep, owner, start_node=src_id, footprint=footprint,
                    latest_departure=max_end_src,
                )
                if claims is not None and earliest_dep <= depart <= max_end_src:
                    wait0 = depart - now_i
                    if wait0 == 0 or home_start:
                        built = clean_steps
                        bundle = claims
                    else:
                        wait_step = Step(f'node:{src_id}', wait0, WAIT)
                        node_claims, follow_claims = claims
                        raw = [(c.resource, c.start, c.end) for c in node_claims]
                        for res, gap in self.calendar.resources(wait_step.resource):
                            raw.append((res, now_i, now_i + wait0 + gap))
                        merged = []
                        for res, a, b in sorted(raw):
                            if merged and merged[-1].resource == res and a <= merged[-1].end:
                                merged[-1] = replace(merged[-1], end=max(merged[-1].end, b))
                            else:
                                merged.append(_Claim(res, a, b, owner))
                        built = (wait_step, *clean_steps)
                        bundle = (tuple(merged), follow_claims)
                    try:
                        return self._verify_and_commit_cbf_tail(
                            agent, src_id, now_i, wait0, built, bundle,
                            home_start=home_start, allow_initial_cbf_stop=allow_stop,
                        )
                    except TrajectoryRejected:
                        pass

            # Path 1B: Exact fixed-G3 leg-by-leg DP over legal safe_wait dock holds (<= MAX_DOCK_HOLD_S).
            leg_dp = self._plan_leg_dp_tail(
                agent, src_id, clean_steps, now_i,
                min_hold_s=min_hold_s, home_start=home_start, allow_stop=allow_stop,
            )
            if leg_dp is not None:
                wait0, built, bundle = leg_dp
                try:
                    return self._verify_and_commit_cbf_tail(
                        agent, src_id, now_i, wait0, built, bundle,
                        home_start=home_start, allow_initial_cbf_stop=allow_stop,
                    )
                except TrajectoryRejected:
                    pass

            # Path 2: G3-verified multi-interval A* 1D-SIPP along clean_steps.
            plan = self._plan_sipp_tail(
                owner, src_id, clean_steps, now_i, footprint,
                min_hold_s=min_hold_s, home_start=home_start, allow_initial_cbf_stop=allow_stop,
            )
            if plan is not None:
                wait0, built, bundle = plan
                try:
                    return self._verify_and_commit_cbf_tail(
                        agent, src_id, now_i, wait0, built, bundle,
                        home_start=home_start, allow_initial_cbf_stop=allow_stop,
                    )
                except TrajectoryRejected:
                    pass

            # Path 3: Alternative capacity-safe free staging berth across ALL rows (still honoring step[0] timing).
            legs = self._split_partial_legs(clean_steps)
            if legs and legs[-1][-1].milestone == 'home':
                prefix = tuple(s for leg in legs[:-1] for s in leg)
                ret_src = src_id
                for s in prefix:
                    if s.resource.startswith('node:'):
                        ret_src = s.resource.removeprefix('node:')
                    elif s.resource.startswith('lane:'):
                        ret_src = self._arc_endpoints.get((s.resource, ret_src), ret_src)
                occupied = defaultdict(list)
                for a in self.agents:
                    occupied[a.home].append(a.vehicle.footprint)
                    if a.id in self._berth_pending:
                        occupied[self._berth_pending[a.id]].append(a.vehicle.footprint)
                free_berths = []
                for cand_home in self.topology.staging:
                    if cand_home == agent.home:
                        continue
                    units = occupied.get(cand_home, ())
                    if not self.topology.nodes[cand_home].capacity.fits(len(units) + 1, sum(units) + footprint):
                        continue
                    dist = self.router.distance(agent.vehicle, ret_src, cand_home)
                    if dist is not None:
                        free_berths.append((dist, cand_home))
                free_berths.sort()
                for _, alt_home in free_berths[:32]:
                    ret_arcs = self.router.path(agent.vehicle, ret_src, alt_home)
                    if not ret_arcs:
                        continue
                    ret_steps = []
                    for a_i, arc in enumerate(ret_arcs):
                        ret_steps.append(Step(arc.resource, self.router.arc_time(agent.vehicle, arc)))
                        if a_i + 1 < len(ret_arcs):
                            ret_steps.append(Step(f'node:{arc.target}', 1))
                        else:
                            ret_steps.append(Step(f'node:{alt_home}', 0, 'home'))
                    alt_clean = (*prefix, *ret_steps)
                    # Try fast contiguous first, then full G3 1D-SIPP
                    if earliest_dep <= max_end_src:
                        dep_a, _, cl_a = self._plan_contiguous(
                            alt_clean, earliest_dep, owner, start_node=src_id, footprint=footprint,
                            latest_departure=max_end_src,
                        )
                        if cl_a is not None and earliest_dep <= dep_a <= max_end_src:
                            w0 = dep_a - now_i
                            if w0 == 0 or home_start:
                                b_a, bd_a = alt_clean, cl_a
                            else:
                                ws = Step(f'node:{src_id}', w0, WAIT)
                                nc, fc = cl_a
                                raw = [(c.resource, c.start, c.end) for c in nc]
                                for res, gap in self.calendar.resources(ws.resource):
                                    raw.append((res, now_i, now_i + w0 + gap))
                                mrg = []
                                for res, a_t, b_t in sorted(raw):
                                    if mrg and mrg[-1].resource == res and a_t <= mrg[-1].end:
                                        mrg[-1] = replace(mrg[-1], end=max(mrg[-1].end, b_t))
                                    else:
                                        mrg.append(_Claim(res, a_t, b_t, owner))
                                b_a, bd_a = (ws, *alt_clean), (tuple(mrg), fc)
                            try:
                                return self._verify_and_commit_cbf_tail(
                                    agent, src_id, now_i, w0, b_a, bd_a,
                                    home_start=home_start, allow_initial_cbf_stop=allow_stop, new_home=alt_home,
                                )
                            except TrajectoryRejected:
                                pass
                    alt_plan = self._plan_sipp_tail(
                        owner, src_id, alt_clean, now_i, footprint,
                        min_hold_s=min_hold_s, home_start=home_start, allow_initial_cbf_stop=allow_stop,
                    )
                    if alt_plan is not None:
                        wait0, built, bundle = alt_plan
                        try:
                            return self._verify_and_commit_cbf_tail(
                                agent, src_id, now_i, wait0, built, bundle,
                                home_start=home_start, allow_initial_cbf_stop=allow_stop, new_home=alt_home,
                            )
                        except TrajectoryRejected:
                            continue

            # Path 4: Pre-pickup safe retreat back to agent.home (away from hazard lane, 100% G3-verified,
            # never entering the blocked/slowed lane without honoring MetricShield).
            if allow_stop and agent.job.picked_s is None and src_id != agent.home:
                retreat_arcs = self.router.path(agent.vehicle, src_id, agent.home)
                if retreat_arcs and retreat_arcs[0].resource != clean_steps[0].resource:
                    ret_steps = []
                    for a_i, arc in enumerate(retreat_arcs):
                        ret_steps.append(Step(arc.resource, self.router.arc_time(agent.vehicle, arc)))
                        if a_i + 1 < len(retreat_arcs):
                            ret_steps.append(Step(f'node:{arc.target}', 1))
                        else:
                            ret_steps.append(Step(f'node:{agent.home}', 0, 'home'))
                    ret_tuple = tuple(ret_steps)
                    retreat = self._plan_sipp_tail(
                        owner, src_id, ret_tuple, now_i, footprint, min_hold_s=min_hold_s,
                        allow_initial_cbf_stop=True,
                    )
                    if retreat is not None:
                        delay, steps, claims = retreat
                        try:
                            out = self._verify_and_commit_cbf_tail(
                                agent, src_id, now_i, delay, steps, claims,
                                home_start=False, allow_initial_cbf_stop=True,
                            )
                            self._berth_pending.pop(agent.id, None)
                            agent.visited.clear()
                            agent.repeated = False
                            if not hasattr(self, '_cbf_retreating_jobs'):
                                self._cbf_retreating_jobs = {}
                            self._cbf_retreating_jobs[agent.id] = agent.job
                            self._cbf_safe_retreats = getattr(self, '_cbf_safe_retreats', 0) + 1
                            self.event_log.append((self.now, 'CBFSafeRetreat', agent.job.id, agent.id, src_id))
                            return out
                        except TrajectoryRejected:
                            pass

            self.calendar.restore_tail(owner, saved, purge_empty=True)
            raise RuntimeError(f'No G3-safe CBF hold window at {agent.resource} t={now_i}')
        except Exception:
            self.calendar.restore_tail(owner, saved, purge_empty=True)
            raise

    def schedule_fleet_outage(self, start_s, end_s, carrier_ids, *, physical_block=False):
        """Drain committed tours and withhold new assignments until recovery."""
        ids = frozenset(carrier_ids)
        if not self.now <= start_s < end_s <= self.config.horizon_s or not ids <= set(range(len(self.agents))):
            raise ValueError('Invalid fleet outage')
        self._at(start_s, self._set_fleet_outage, ids, True)
        self._at(end_s, self._set_fleet_outage, ids, False, start_s)
        if physical_block:
            self._at(start_s, self._physical_outage_obstruction, ids, True, start_s)
            self._at(end_s, self._physical_outage_obstruction, ids, False, start_s)

    def _physical_outage_obstruction(self, ids, active, started_s):
        for cid in sorted(ids):
            token = f'sched-{started_s}-{cid}'
            if active:
                self.immobilize_carrier(cid, reason='scheduled_physical_outage', clearance_token=token)
            elif cid in self._carrier_obstructions:
                self.clear_carrier_obstruction(cid, clearance_token=token)

    def immobilize_carrier(self, carrier_id: int, *, reason='breakdown', clearance_token=None):
        if not 0 <= carrier_id < len(self.agents):
            raise ValueError('Invalid carrier id')
        if carrier_id in self._carrier_obstructions:
            return self._carrier_obstructions[carrier_id]
        agent = self.agents[carrier_id]
        res = agent.resource
        safe = False
        if res.startswith('node:'):
            node_id = res.split(':', 1)[1]
            safe = node_id in self.topology.staging or getattr(self.topology.nodes.get(node_id), 'safe_wait', False)
        blocked = []
        if not safe:
            blocked.append(res)
            blocked.extend(k for k, _ in self.calendar.resources(res))
            if res in self.calendar.follow_meta:
                group = self.calendar.follow_meta[res]['group_id']
                blocked.append(f'corridor:{group}')
                blocked.extend(k for k, meta in self.calendar.follow_meta.items() if meta['group_id'] == group)
            blocked_resources = tuple(sorted(set(blocked)))
        else:
            blocked_resources = ()
        token = clearance_token or f'clr-{carrier_id}-{int(ceil(self.now))}-{len(self.event_log)}'
        self._fleet_unavailable.add(carrier_id)
        if agent.job is not None and agent.index < 0:
            self._departure_generation[agent.id] += 1
        if self._corridor_evacuation and agent.index >= 0 and agent.steps:
            # R2 P0.4: freeze the faulted carrier at its actual occupied pose.  The
            # pending superclass step callback becomes inert (``_finish_step`` guard)
            # instead of driving the broken carrier into the freshly sealed corridor.
            self._frozen_carrier_steps[carrier_id] = agent.steps[agent.index]
        start_s = int(ceil(self.now))
        end_s = int(ceil(self.config.horizon_s))
        rolled_back_peers = []
        if blocked_resources:
            if end_s <= start_s:
                end_s = start_s + 1
            for resource in blocked_resources:
                closure = Closure(resource, start_s, end_s, 'carrier_obstruction')
                self.closures = (*self.closures, closure)
                self.calendar.closures[resource].append((start_s, end_s))
                self.active_closures[resource] += 1
            blocked_set = set(blocked_resources)
            for other in self.agents:
                if other.id == carrier_id or other.job is None or other.index >= 0 or other.job.picked_s is not None:
                    continue
                touches = any(
                    step.resource in blocked_set
                    or any(res_k in blocked_set for res_k, _ in self.calendar.resources(step.resource))
                    for step in other.steps
                )
                if touches:
                    old_job = other.job
                    self.calendar.release_tail(str(old_job.id), int(self.now))
                    self._departure_generation[other.id] += 1
                    self._berth_pending.pop(other.id, None)
                    self._assignment_blocker.pop(other.id, None)
                    self._traffic_waiting.pop(other.id, None)
                    old_job.agent = None
                    self.pending[old_job.id] = old_job
                    other.job = None
                    other.steps = ()
                    other.index = -1
                    self.idle.add(other.id)
                    rolled_back_peers.append((other.id, old_job.id))
            self.calendar.epoch += 1
        evacuation = None
        if self._corridor_evacuation and blocked_resources:
            from .corridor_evacuation import plan_corridor_evacuation
            evacuation = plan_corridor_evacuation(self, carrier_id, blocked_resources)
        record = dict(carrier_id=carrier_id, resource=res, blocked_resources=blocked_resources,
                      interval=(start_s, end_s) if blocked_resources else None, reason=reason,
                      clearance_token=token, rolled_back_peers=tuple(rolled_back_peers),
                      evacuation=None if evacuation is None else evacuation.record())
        self._carrier_obstructions[carrier_id] = record
        self.event_log.append((self.now, 'carrier_obstruction', carrier_id, res, blocked_resources, reason))
        self.dirty = True
        return record

    def clear_carrier_obstruction(self, carrier_id: int, *, clearance_token: str) -> bool:
        import hmac
        if carrier_id not in self._carrier_obstructions:
            raise KeyError(f'No active obstruction for carrier {carrier_id}')
        record = self._carrier_obstructions[carrier_id]
        if not hmac.compare_digest(str(clearance_token), str(record['clearance_token'])):
            raise ValueError('Invalid physical clearance token')
        interval = record['interval']
        if interval:
            start_s, end_s = interval
            for resource in record['blocked_resources']:
                rows = self.calendar.closures[resource]
                try:
                    rows.remove(interval)
                except ValueError:
                    pass
                for i, closure in enumerate(self.closures):
                    if closure.resource == resource and (closure.start_s, closure.end_s) == interval:
                        self.closures = (*self.closures[:i], *self.closures[i+1:])
                        break
                self.active_closures[resource] = max(0, self.active_closures[resource]-1)
            self.calendar.epoch += 1
        if carrier_id not in self._frozen_carrier_steps:
            self._fleet_unavailable.discard(carrier_id)
        self._evacuation_exempt.pop(carrier_id, None)
        del self._carrier_obstructions[carrier_id]
        self.event_log.append((self.now, 'carrier_obstruction_cleared', carrier_id))
        self.dirty = True
        return True

    def _set_fleet_outage(self, ids, unavailable, started_s=None):
        if unavailable:
            self._fleet_unavailable.update(ids)
        else:
            self._fleet_unavailable.difference_update(ids)
        self.event_log.append((self.now, 'fleet_outage' if unavailable else 'fleet_recovered', tuple(sorted(ids))))
        self.dirty = True

    def _review_v270_dispatch(self):
        if self.now < self._v270_review_s + 180 and self._v270_review_s >= 0:
            return
        self._v270_review_s = self.now
        if self._pdg.recover or self._observe_pdg:
            self._pdg.review(self)
        if self._cvcr is None:
            return
        # A bounded review on actual time-critical replenishment/return legs.
        for job in sorted(self.pending.values(), key=lambda j: (j.due_s, j.id)):
            if (job.phase not in {'asrs_replenish', 'nested_return'} or self.now - job.released_s < 180
                    or job.due_s - self.now > 900 or self._has_compatible_idle(job)):
                continue
            for agent in self.agents:
                if (agent.job is not None and agent.vehicle.permits(job.component, job.payload)
                        and self.commitment_guard.job_tier(self, agent.job, agent) == TIER_SOFT
                        and agent.job.due_s - job.due_s >= 120):
                    self.try_preempt_unpicked(agent, job, reason='critical_return')
                    return

    def _dispatch(self):
        joint = self._core_sched_joint
        if joint is not None:
            joint.observe_load(self)
            joint.govern(self)
            joint.replan(self)
            self._apply_joint_station_preferences()
        if self._online_crc_lns is not None:
            self._review_online_crc()
            for job in self.pending.values():
                if (self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED
                        or (self._couple_wheelset_line and job.component == 'wheelset')):
                    continue
                destination = self._hint_transport_destination(self.wagons.get(job.wagon), job.component,
                                                               job.phase, job.destination)
                if ((job.wagon, PIN_GROUP.get(job.component, job.component)) not in self._station_pins
                        and destination != job.destination and (job.component, destination) not in self.facility_busy):
                    job.destination = destination
                    self._online_crc_lns.counts['decisions_applied'] += 1
        if self._dynamic_recovery is not None and not self._forecasting:
            self._dynamic_recovery.review(self)
        if not self._forecasting and (self._cvcr is not None or self._pdg.recover or self._observe_pdg):
            self._review_v270_dispatch()
        self.dirty = False
        if self._smart_dispatch and self.pending and not self._forecasting:
            for aid, (node, _) in sorted(self._smart_dispatch.dwells.items()):
                self._try_guarded_chain(self.agents[aid], node, from_dwell=True)
        if self._convoy:
            self._convoy.forget(self.pending)
        if not self.idle or not self.pending:
            return
        self._dispatch_active(joint)

    def _dispatch_active(self, joint):
        _e2e_started_ns = perf_counter_ns()
        try:
            self._dispatch_body(joint)
        finally:
            if not self._forecasting:
                self._v400_latencies_ms['dispatch_e2e'].append((perf_counter_ns() - _e2e_started_ns) / 1_000_000.0)

    def _dispatch_body(self, joint):
        self.dispatch_events += 1
        jobs = sorted(self.pending.values(), key=lambda job: (job.released_s, job.due_s, job.id))
        if self.unified_coord_mode == 'dual_priced':
            self._unified_price_tick()
        if self._v400_enabled:
            self._v400_control_tick()
            if self.v400_flags.causal_conwip:
                admitted = []
                for job in jobs:
                    protected = (self.now - job.released_s >= 120 or job.phase not in {'outbound', 'nested_outbound'}
                                 or self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED)
                    if conwip_admit(job.destination, self.now, self._v400_state,
                                    self._v400_last_release_by_bay, protected=protected):
                        admitted.append(job)
                    else:
                        self._v400_metrics['conwip_throttled'] += 1
                        self._schedule_dispatch_retry(self._v400_last_release_by_bay[job.destination] + 60)
                jobs = admitted
                if not jobs:
                    return
        agents = self._dispatchable_idle()
        if not agents:
            return
        physical_timed = self._physical_policy is not None and self.decision_latency_mode != 'zero'
        if ((self._is_stage_g_mode or physical_timed
                 or (self.unified_coord_mode != 'off' and self.decision_latency_mode != 'zero'))
                and self._latency_fsm_state == 'SOLVING'):
            self._latency_replan_pending = True
            self._latency_metrics['replan_coalesced'] += 1
            return
        # Physical nonzero modes include projection/preselection, scoring, solving and
        # proposal packaging. Legacy unified engines retain their established boundary;
        # physical zero mode remains on the original immediate, untimed path.
        # The span ends before apply ordering, assignment or simulated waiting.
        decision_started_ns = (perf_counter_ns() if self.unified_coord_mode != 'off' or physical_timed else None)
        if self._physical_policy is not None:
            self._physical_policy.begin(self, jobs)
        estimates = {}
        # On fixed production use the same DETA EDD ranks in all arms;
        # HJ feedback still prices carrier choices within that queue.
        balanced = self.hj_coopt is not None and self.hj_coopt.config.enable_kitting_balanced_dispatch
        hj_match = self.hj_coopt is not None and not (balanced or (self._fixed_layout_contract and self.wagons))
        estimate = self._tour_duration if hj_match else self._cost
        costs = {(agent.id, job.id): cost for agent in agents for job in jobs
                 if (cost := estimate(agent, job, estimates)) is not None}
        if hj_match or balanced:
            costs = self.hj_coopt.dispatch_costs(self, agents, jobs, costs)
            if self._fixed_layout_contract and not balanced:
                costs = {(aid, jid): val - 0.25 * max(0.0, self.now - self.pending[jid].released_s)
                         for (aid, jid), val in costs.items()}
        prefer_costs = self.hj_coopt is None and hasattr(self._rolling_policy, 'score_dispatch')
        routes = {}
        if prefer_costs:
            fleet = {agent.id: (agent.vehicle, self.now) for agent in agents}
            delivery_times = {}
            projected_legs = {}
            for agent in agents:
                for job in jobs:
                    key = agent.id, job.id
                    if key not in costs:
                        continue
                    steps = self._route(agent, job)
                    routes[key] = steps
                    if steps is not None:
                        delivery, home = tour_end_times(TourProposal(steps, self.now, None, ()))
                        delivery_times[key] = delivery
                        projected_legs[key] = (delivery, home)
            job_context = {job.id: self._job_context(job) for job in jobs}

            def preferred_scores():
                """Invoke the unchanged scorer only after the shared physical boundary."""
                frontier_jobs = jobs
                frontier_delivery_times = delivery_times
                if self._physical_policy is not None:
                    frontier_pairs = set(costs)
                    frontier_jobs = [
                        job for job in jobs
                        if any(job_id == job.id for _, job_id in frontier_pairs)
                    ]
                    frontier_delivery_times = {
                        pair: value for pair, value in delivery_times.items()
                        if pair in frontier_pairs
                    }
                try:
                    return self._rolling_policy.score_dispatch(
                        self.now, frontier_jobs, fleet, frontier_delivery_times, projected_legs=projected_legs,
                        job_context=job_context, fleet_classes=self._planning_classes,
                        calendar_context={
                            'bookings': self.calendar.bookings,
                            'follow_bookings': self.calendar.follow_bookings,
                            'corridors': tuple(self._follow_meta.keys()),
                        },
                    )
                except TypeError as exc:
                    if 'calendar_context' not in str(exc) and 'fleet_classes' not in str(exc):
                        raise
                    try:
                        return self._rolling_policy.score_dispatch(
                            self.now, frontier_jobs, fleet, frontier_delivery_times, projected_legs=projected_legs,
                            job_context=job_context, fleet_classes=self._planning_classes,
                        )
                    except TypeError as exc2:
                        if "unexpected keyword argument 'fleet_classes'" not in str(exc2):
                            raise
                        return self._rolling_policy.score_dispatch(
                            self.now, frontier_jobs, fleet, frontier_delivery_times, projected_legs=projected_legs,
                            job_context=job_context,
                        )

            if self._physical_policy is None:
                costs = preferred_scores()

        if self._smart_dispatch is not None:
            empty_scores = {}
            for aid, jid in costs:
                costs[aid, jid] += self._smart_dispatch.dispatch_penalty(
                    self, self.agents[aid], self.pending[jid], empty_scores)
            # Fresh wagon EDD and aged FIFO are DETA's assignment ranks.
            prefer_costs = balanced or not any(job.wagon is not None for job in jobs)

        if self._convoy is not None and (self._follow_meta or self._convoy.waiters):
            waves = {}
            for aid, jid in costs:
                agent, job = self.agents[aid], self.pending[jid]
                key = agent.vehicle, agent.home, job.origin, job.destination
                if key not in waves:
                    waves[key] = self._convoy.gate(routes.get((aid, jid)) or self._route(agent, job), agent.home)
                costs[aid, jid] += self._convoy.preference(waves[key], self.calendar, self.now,
                                                          agent.vehicle.footprint, self.occupants, aid)

        unpriced_costs = None
        gated_fb_active = (
            self._traffic_feedback
            and (
                not self.hj_coopt.config.enable_regime_gated_feedback
                or self.hj_coopt.is_severe_regime(self)
            )
        )
        if self.traffic_planner_mode in PRICED_DISPATCH or gated_fb_active or balanced:
            self._meso.update(self.calendar, self.now)
            unpriced_costs = costs.copy()
            penalties = {}
            for aid, jid in costs:
                a, j = self.agents[aid], self.pending[jid]
                toll = self._dispatch_slot_toll(a, j, penalties)
                if gated_fb_active or balanced:
                    toll += self.hj_coopt.traffic_match_cost(self, a, j, penalties)
                if balanced:
                    toll = max(-30., min(30., toll))
                elif self._fixed_layout_contract and self.wagons:
                    toll = max(-10., min(10., toll))
                costs[aid, jid] += toll
                if gated_fb_active and jid in self._material_priority_jobs:
                    costs[aid, jid] -= 180.

        recovery_costs = None
        if self._online_crc_lns is not None or self._dynamic_recovery is not None:
            online_bonuses, recovery_bonuses = {}, {}
            for job in jobs:
                if self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED:
                    continue
                if self._online_crc_lns is not None:
                    bonus = self._online_crc_lns.transport_urgency_bonus.get(job.id, 0.)
                    if bonus:
                        online_bonuses[job.id] = bonus
                if self._dynamic_recovery is not None:
                    bonus = self._dynamic_recovery.transport_bonus(self, job)
                    if bonus:
                        recovery_bonuses[job.id] = bonus
            if online_bonuses or recovery_bonuses:
                before = min(costs, key=costs.get, default=None)
                if recovery_bonuses and not self._forecasting and any(jid in recovery_bonuses for _, jid in costs):
                    recovery_costs = {(aid, jid): score - online_bonuses.get(jid, 0.)
                                      for (aid, jid), score in costs.items()}
                    recovery_prefer_costs = prefer_costs or bool(online_bonuses and not (self._fixed_layout_contract and self.wagons))
                    if online_bonuses and self.hj_coopt is None and isinstance(self._dispatch_policy, DETA):
                        recovery_costs = self._deta_integer_scores(recovery_costs)
                for aid, jid in costs:
                    costs[aid, jid] -= online_bonuses.get(jid, 0.) + recovery_bonuses.get(jid, 0.)
                if self.hj_coopt is None and isinstance(self._dispatch_policy, DETA):
                    costs = self._deta_integer_scores(costs)
                if self._online_crc_lns is not None:
                    self._online_crc_lns.counts['priority_reorders'] += int(before != min(costs, key=costs.get, default=None))
                if not (self._fixed_layout_contract and self.wagons):
                    prefer_costs = True

        if (self._smart_dispatch or self._convoy) and costs and not hj_match:
            if isinstance(self._dispatch_policy, DETA):
                offset = min(0., min(costs.values()))
                costs = {key: round(value - offset) for key, value in costs.items()}
                if unpriced_costs is not None:
                    unpriced_costs = {key: round(value - offset) for key, value in unpriced_costs.items()}

        if joint is not None and joint.config.enable_residual_scarcity_v2:
            scarcity_blocks = joint.scarcity_blocks(self, jobs, agents, costs)
            for scores in (costs, recovery_costs, unpriced_costs):
                if scores is not None:
                    for pair in scarcity_blocks:
                        scores.pop(pair, None)
            for jid in sorted({jid for _, jid in scarcity_blocks}):
                self._schedule_dispatch_retry(joint.noncritical_bypass_s(self, self.pending[jid]))
        joint_priorities = joint.transport_priorities(self, jobs, agents, costs) if joint is not None else {}
        branch_priority = joint_priorities if joint is not None and (
            joint.config.enable_branch_dispatch_v2 or joint.config.enable_m4_independent_deta_priority) else None
        if self._v400_enabled and self.v400_flags.causal_deta:
            branch_priority = {
                job.id: (self._v400_aging_tier(job),
                         joint_priorities.get(job.id, ()), job.released_s, job.due_s, job.id)
                for job in jobs
            }
        matching_options = {'job_priority': branch_priority} if branch_priority else {}
        if branch_priority and self._core_sched_joint is not None and isinstance(self._dispatch_policy, DETA):
            matching_options['aging_floor_s'] = (120.0 if self._v400_enabled and self.v400_flags.causal_deta
                                                  else self._core_sched_joint.config.max_bypass_age_s)
        if joint_priorities:
            jobs.sort(key=lambda job: joint_priorities[job.id])
        escrow_gated = self.admission_control_mode == 'escrow_gated'
        sequential_supply = self.supply_dispatch_mode == 'sequential_decoupled'
        supply_phases = ({'asrs_replenish', 'asrs_consumable', 'asrs_fixture_return'}
                         if sequential_supply else {'asrs_consumable', 'asrs_fixture_return'})
        if escrow_gated:
            escrow_jobs = [j for j in jobs if j.phase not in supply_phases]
            bg_asrs_jobs = [j for j in jobs if j.phase in supply_phases]
            probes = escrow_jobs[:len(agents) + 4] + bg_asrs_jobs[:len(bg_asrs_jobs)]
            wait_limit = 120
        else:
            if sequential_supply:
                escrow_jobs = [j for j in jobs if j.phase not in supply_phases]
                bg_asrs_jobs = [j for j in jobs if j.phase in supply_phases]
                probes = escrow_jobs[:len(agents) + 4] + bg_asrs_jobs[:len(bg_asrs_jobs)]
            else:
                escrow_jobs = jobs
                bg_asrs_jobs = ()
                head_job = next((job for job in jobs if self.now - job.released_s >= 120), None)
                probes = (head_job,) if head_job is not None else ()
            wait_limit = 60
        blocked, unpriced_blocked = set(), set()
        cal_epoch = self.calendar.epoch
        if self._probe_epoch != cal_epoch:
            self._probe_cache.clear()
            self._probe_epoch = cal_epoch
        def blocked_probes(scores, result):
            enforce_age_escape = (not escrow_gated) or (self._physical_policy is not None) or (self.unified_coord_mode != 'off')
            for job in probes:
                if enforce_age_escape and (self.now - job.released_s >= 300):
                    continue
                eligible_agents = sorted(
                    (agent for agent in agents if (agent.id, job.id) in scores),
                    key=lambda agent: (scores[agent.id, job.id], agent.id),
                )
                if not eligible_agents:
                    if escrow_gated:
                        result.add(job.id)
                    continue
                has_unblocked = False
                for candidate in eligible_agents:
                    key = candidate.id, job.id
                    steps = routes[key] if key in routes else self._route(candidate, job)
                    if steps is None:
                        continue
                    pkey = (candidate.id, job.id, steps)
                    depart = self._probe_cache.get(pkey, -1)
                    if depart < ceil(self.now):
                        depart = self._plan_contiguous(steps, self.now, str(job.id), start_node=candidate.home,
                                                    footprint=candidate.vehicle.footprint, build_claims=False)[0]
                        self._probe_cache[pkey] = depart
                    if depart <= self.now + wait_limit:
                        has_unblocked = True
                        break
                if not has_unblocked:
                    result.add(job.id)

        def match(scores, excluded, rank_by_cost, *, preview=False):
            if hj_match:
                return self.hj_coopt.match(escrow_jobs, agents, scores,
                    {j.id for j in escrow_jobs if j.id in excluded and self.now - j.released_s < 300})
            if not preview:
                return self._propose_dispatch(escrow_jobs, agents, scores, excluded, rank_by_cost, bg_asrs_jobs,
                                              **matching_options)
            # DETA updates its audit and deferrals during matching.
            policy, deferrals = self._dispatch_policy, self._job_deferrals
            try:
                self._dispatch_policy, self._job_deferrals = deepcopy(policy), deferrals.copy()
                return self._propose_dispatch(escrow_jobs, agents, scores, excluded, rank_by_cost, bg_asrs_jobs,
                                              **matching_options)
            finally:
                self._dispatch_policy, self._job_deferrals = policy, deferrals

        blocked_probes(costs, blocked)
        if self._physical_policy is not None:
            costs = self._physical_policy.intersect(
                self, jobs, agents, costs, blocked, routes,
            )
        if self._physical_policy is not None and prefer_costs:
            # Score only edges which survived the common physical/reservation frontier.
            scored = preferred_scores()
            self._physical_policy.note_policy_scores(self, scored)
            unknown = set(scored) - set(costs)
            if unknown:
                raise RuntimeError(f'Physical scorer invented non-frontier pairs: {sorted(unknown)!r}')
            costs = {pair: scored[pair] for pair in costs if pair in scored}

        recovery_pairs = None
        if recovery_costs is not None:
            recovery_blocked = set()
            blocked_probes(recovery_costs, recovery_blocked)
            recovery_pairs = {(r.carrier_id, r.job_id) for r in
                              match(recovery_costs, recovery_blocked, recovery_prefer_costs, preview=True)}
        if unpriced_costs is not None and unpriced_costs != costs:
            blocked_probes(unpriced_costs, unpriced_blocked)
            unpriced = match(unpriced_costs, unpriced_blocked, prefer_costs, preview=True)
            unpriced_pairs = {(r.carrier_id, r.job_id) for r in unpriced}
        else:
            unpriced_pairs = None

        escrow_granted_now = False
        aged_head = None

        if escrow_gated:
            wait_s = getattr(self._dispatch_policy, 'waiting_s', 120)
            prev_grants = self._dispatch_policy._audit.get('escrow_grants', 0) if hasattr(self._dispatch_policy, '_audit') else 0
            aged_head = (next((j.id for j in escrow_jobs if branch_priority[j.id][0] == 0), None) if branch_priority
                         else next((j.id for j in escrow_jobs if self.now - j.released_s >= wait_s), None))
        if self.unified_coord_mode != 'off':
            guidance = None
            if self._is_stage_g_mode:
                requests, pref_stations, bay_ranks, solve_ms = self._stage_g_unified_dispatch(
                    escrow_jobs, agents, blocked, costs, routes,
                )
                guidance = dict(pref_stations), dict(bay_ranks)
            else:
                solve_started_ns = perf_counter_ns()
                requests = self._unified_coord_dispatch(escrow_jobs, agents, costs, blocked, routes)
                solve_ms = (perf_counter_ns() - solve_started_ns) / 1_000_000.0
        else:
            solve_started_ns = perf_counter_ns() if physical_timed else None
            guidance = None
            requests = match(costs, blocked, prefer_costs)
            solve_ms = (
                (perf_counter_ns() - solve_started_ns) / 1_000_000.0
                if solve_started_ns is not None else 0.0
            )
            if self._v400_enabled and self.v400_flags.causal_deta:
                requests = self._v400_externality_requests(requests, costs, routes)
        if escrow_gated:
            escrow_granted_now = (
                self._dispatch_policy._audit.get('escrow_grants', 0) > prev_grants
                if hasattr(self._dispatch_policy, '_audit') else False
            )

        physical_epoch_id = None
        if self._physical_policy is not None:
            physical_epoch_id = self._physical_policy.record_proposed(
                self, requests, costs if self._physical_policy.policy == 'strong_decoupled' else None,
            )

        # Freeze ids and all post-selection decision context. In particular the
        # decision transaction leaves the global slot before any PLAN_READY wait.
        requests = tuple(requests)
        plan = {
            'requests': requests,
            'selected_jobs': tuple(self.pending.get(request.job_id) for request in requests),
            'selected_values': tuple(self._selected_dispatch_value_signature(request) for request in requests),
            'guidance': guidance,
            'joint_priorities': dict(joint_priorities),
            'preserve_uok_rh_prefix': self.unified_coord_mode.startswith('uok_rh'),
            'escrow_gated': escrow_gated,
            'escrow_granted_now': escrow_granted_now,
            'aged_head': aged_head,
            'costs': costs,
            'blocked': frozenset(blocked),
            'bg_asrs_jobs': tuple(bg_asrs_jobs),
            'hj_match': hj_match,
            'recovery_pairs': None if recovery_pairs is None else frozenset(recovery_pairs),
            'unpriced_pairs': None if unpriced_pairs is None else frozenset(unpriced_pairs),
            'pending_tx': self._pending_tx_batch,
            'reservation_epoch': self.calendar.epoch,
            'frontier_digest': execution_frontier_digest(self) if decision_started_ns is not None else '',
            'generation': 0,
            'status': 'IMMEDIATE',
        }
        trace_plan = _DECISION_TRACE_PLAN.get()
        _DECISION_TRACE_PLAN.set(None)
        if trace_plan is not None:
            plan['decision_trace'] = trace_plan
        if physical_epoch_id is not None:
            plan['physical_epoch_id'] = physical_epoch_id
        self._pending_tx_batch = None
        decision_span_s = (
            self._record_decision_span(decision_started_ns, solve_ms)
            if decision_started_ns is not None else 0.0
        )
        guidance_changed = guidance is not None and (
            guidance[0] != self._uok_preferred_stations or guidance[1] != self._uok_bay_ranks
        )
        noop = not requests and not guidance_changed
        if noop and decision_started_ns is not None:
            self._latency_metrics['plans_noop'] += 1
        delay_s = (
            0.0 if self.decision_latency_mode == 'zero' or decision_started_ns is None
            else (self.decision_latency_s if self.decision_latency_mode == 'fixed_s' else decision_span_s)
        )
        ready_s = self.now + delay_s if delay_s > 1e-9 and not noop else None
        cutoff_s = getattr(self, '_physical_decision_cutoff_s', self.config.horizon_s)
        timing_status = (
            'NOOP' if noop else 'IMMEDIATE' if ready_s is None
            else 'HORIZON_CENSORED' if ready_s >= cutoff_s else 'SCHEDULED'
        )
        if physical_timed and physical_epoch_id is not None:
            self._physical_policy.record_decision_timing(
                physical_epoch_id, mode=self.decision_latency_mode,
                decision_span_s=decision_span_s, requested_delay_s=delay_s,
                ready_s=ready_s, status=timing_status,
            )
        if ready_s is not None:
            if ready_s >= cutoff_s:
                # Never bleed a real plan into an immediate apply at/past horizon.
                plan['status'] = 'HORIZON_CENSORED'
                self._latency_metrics['plans_horizon_censored'] += 1
                if physical_epoch_id is not None:
                    self._physical_policy.record_invalidation(
                        physical_epoch_id, 'DECISION_HORIZON_CENSORED', invalidated_s=float(self.now),
                    )
                unattempted = self._plan_tx_unattempted(plan)
                self._finalize_dispatch_plan_tx(plan, unattempted=unattempted)
                return
            self._latency_plan_generation += 1
            plan['generation'] = self._latency_plan_generation
            plan['status'] = 'SCHEDULED'
            self._latency_plan = plan
            self._latency_fsm_state = 'SOLVING'
            self._latency_metrics['plans_scheduled'] += 1
            self._latency_metrics['total_latency_s'] += delay_s
            self._latency_metrics['max_latency_s'] = max(self._latency_metrics['max_latency_s'], delay_s)
            self._at(ready_s, self._apply_delayed_dispatch_plan, plan)
            return
        self._apply_selected_dispatch_plan(plan)

    def _apply_selected_dispatch_plan(self, plan):
        """Authoritative post-selection continuation shared by zero and delayed apply."""
        requests = list(plan['requests'])
        physical_epoch_id = plan.get('physical_epoch_id')
        guidance = plan['guidance']
        if guidance is not None:
            self._uok_preferred_stations = dict(guidance[0])
            self._uok_bay_ranks = dict(guidance[1])
            self._apply_joint_station_preferences()
        preserve_uok_rh_prefix = plan['preserve_uok_rh_prefix']
        joint_priorities = plan['joint_priorities']
        if joint_priorities and not preserve_uok_rh_prefix:
            requests = sorted(requests, key=lambda request: joint_priorities[request.job_id])
        escrow_gated = plan['escrow_gated']
        escrow_granted_now = plan['escrow_granted_now']
        aged_head = plan['aged_head']
        if self.traffic_planner_mode == T4_BATCHED and not preserve_uok_rh_prefix:
            requests = self._direction_batches(requests, lambda r: self.pending[r.job_id],
                lambda r: self._loaded_direction(self.agents[r.carrier_id], self.pending[r.job_id]))
        if self._convoy is not None and not preserve_uok_rh_prefix:
            requests = self.order_fixed_layout_requests(requests)
        if (self._v400_enabled and requests and not preserve_uok_rh_prefix
                and (self.v400_flags.coop_lns2_pbs
                or self.v400_flags.active_wink_tpg or self.v400_flags.learned_repair_selector)):
            requests = self._v400_order_dispatch(requests, plan['costs'])
        costs = plan['costs']
        recovery_pairs = plan['recovery_pairs']
        unpriced_pairs = plan['unpriced_pairs']
        blocked = set(plan['blocked'])
        held = plan['hj_match'] and bool(blocked)
        if requests:
            self._prune_calendar()
        has_pending_tx = plan.get('pending_tx') is not None
        tx_committed_pairs: list[tuple[int, int]] = []
        tx_failed_pairs: list[tuple[int, int]] = []
        tx_unattempted_pairs: list[tuple[int, int]] = []
        physical_committed_pairs: list[tuple[int, int]] = []
        physical_failed_pairs: list[tuple[int, int]] = []
        trace_attempted_pairs: set[tuple[int, int]] = set()
        for request in requests:
            job = self.pending[request.job_id]
            if escrow_gated and request.job_id in blocked:
                if not ((escrow_granted_now and request.job_id == aged_head) or (self.now - job.released_s >= 300)):
                    held = True
                    if has_pending_tx:
                        tx_unattempted_pairs.append((request.carrier_id, request.job_id))
                    continue
            if plan.get('decision_trace') is not None:
                trace_attempted_pairs.add((request.carrier_id, request.job_id))
            assign_res = self._assign(self.agents[request.carrier_id], job)
            assigned_ok = (assign_res is not False) and (request.job_id not in self.pending)
            if self._physical_policy is not None:
                (physical_committed_pairs if assigned_ok else physical_failed_pairs).append(
                    (request.carrier_id, job.id),
                )
            if not assigned_ok:
                blocked.add(request.job_id)
                if has_pending_tx:
                    tx_failed_pairs.append((request.carrier_id, request.job_id))
            else:
                if has_pending_tx:
                    tx_committed_pairs.append((request.carrier_id, request.job_id))
                self._job_deferrals.pop(request.job_id, None)
                if self._v400_enabled:
                    self._v400_last_release_by_bay[job.destination] = self.now
                if recovery_pairs is not None and (request.carrier_id, job.id) not in recovery_pairs:
                    self._dynamic_recovery.counts['applied_dispatch_repairs'] += 1
                if unpriced_pairs is not None:
                    self._traffic_counts['dispatch_pair_flips'] += int((request.carrier_id, job.id) not in unpriced_pairs)
        if self._physical_policy is not None and physical_epoch_id is not None:
            self._physical_policy.record_apply_time(physical_epoch_id, float(self.now))
            proposed = {(request.carrier_id, request.job_id) for request in requests}
            unattempted = sorted(
                proposed - set(physical_committed_pairs) - set(physical_failed_pairs)
            )
            self._physical_policy.record_applied(
                physical_epoch_id, committed=physical_committed_pairs,
                failed=physical_failed_pairs, unattempted=unattempted,
            )
        self._finalize_dispatch_plan_tx(
            plan,
            committed=tx_committed_pairs,
            failed=tx_failed_pairs,
            unattempted=tx_unattempted_pairs,
        )
        _commit_decision_trace(plan, trace_attempted_pairs, self.pending)
        bg_asrs_jobs = plan['bg_asrs_jobs']
        if bg_asrs_jobs and self.idle:
            rem_agents = self._dispatchable_idle()
            for planned_bg_job in sorted(
                bg_asrs_jobs,
                key=lambda j: (0 if self.now - j.released_s >= 1800 else 1, j.released_s, j.due_s, j.id),
            ):
                bg_job = self.pending.get(planned_bg_job.id)
                if bg_job is not planned_bg_job or not rem_agents:
                    continue
                if bg_job.id in blocked and (self.now - bg_job.released_s < 1800):
                    self._bg_asrs_deferred_count += 1
                    held = True
                    continue
                best = min(
                    (a for a in rem_agents if (a.id, bg_job.id) in costs),
                    key=lambda a: (costs[a.id, bg_job.id], a.id),
                    default=None,
                )
                if best is None:
                    self._bg_asrs_deferred_count += 1
                    held = True
                    continue
                if self._assign(best, bg_job) is False:
                    blocked.add(bg_job.id)
                else:
                    rem_agents = [a for a in rem_agents if a.id != best.id]
                    self._job_deferrals.pop(bg_job.id, None)
        if escrow_gated and (held or blocked or (not requests and self.pending and self.idle)):
            self._admission_deferred += 1
            retry_t = min(self.config.horizon_s, ceil(self.now) + 30)
            if retry_t > self.now and retry_t not in self._escrow_retry_at:
                self._escrow_retry_at.add(retry_t)
                self._at(retry_t, self._retry_escrow_dispatch)
        elif self._physical_policy is not None and blocked and self.pending and self.idle:
            retry_t = min(self.config.horizon_s, ceil(self.now) + 30)
            if retry_t > self.now and retry_t not in self._escrow_retry_at:
                self._escrow_retry_at.add(retry_t)
                self._at(retry_t, self._retry_escrow_dispatch)

    def _v400_aging_tier(self, job):
        age = self.now - job.released_s
        if age >= 420.0:
            return 0
        return 1 if age >= 120.0 else 2

    def _v400_externality_requests(self, requests, costs, routes):
        """Reassign DETA's admitted jobs while preserving cardinality and aging quotas."""
        baseline = {r.carrier_id: r.job_id for r in requests}
        if not baseline:
            return requests
        selected_jobs = set(baseline.values())
        candidate_pairs = [(aid, jid) for (aid, jid) in costs if jid in selected_jobs]
        if len(selected_jobs) == 1 and len(candidate_pairs) <= 1:
            self._v400_metrics['externality_matches'] += 1
            return requests
        started_ns = perf_counter_ns()
        try:
            edges = []
            prices = self._v400_state.prices
            priced_resources = {key[0] for key in prices} if prices else None
            for (aid, jid), cost in sorted(costs.items()):
                if jid not in selected_jobs:
                    continue
                job = self.pending[jid]
                steps = routes.get((aid, jid))
                if steps is None:
                    steps = self._route(self.agents[aid], job)
                if not steps:
                    continue
                if priced_resources:
                    durations = {}
                    cursor = float(self.now)
                    for step in steps:
                        end = cursor + step.seconds
                        for resource, _ in self.calendar.resources(step.resource):
                            if resource not in priced_resources:
                                continue
                            for start in range(30 * (int(cursor) // 30), int(end) + 1, 30):
                                key = (resource, start)
                                if key in prices:
                                    durations[key] = durations.get(key, 0.0) + max(0.0, min(end, start + 30) - max(cursor, start))
                        cursor = end
                else:
                    durations = {}
                edges.append(DispatchEdge(aid, jid, float(cost), durations,
                                          frozenset({job.origin}), self._v400_aging_tier(job)))
            result = constrained_externality_match(
                edges, self._v400_state, self._v400_forecast, baseline_match=baseline,
            )
            admissible = {(edge.agent_id, edge.job_id) for edge in edges}
            if (len(result) != len(baseline) or set(result.values()) != selected_jobs
                    or len(set(result.values())) != len(result)
                    or any(pair not in admissible for pair in result.items())):
                return requests
            self._v400_metrics['externality_matches'] += 1
            by_job = {jid: aid for aid, jid in result.items()}
            return [RouteRequest(r.job_id, by_job[r.job_id]) for r in requests]
        except Exception:
            return requests
        finally:
            self._v400_latencies_ms['externality'].append((perf_counter_ns() - started_ns) / 1_000_000.0)

    def _v400_repair_dispatch(self, requests):
        """Validate an immutable PBS patch before adopting its batch priority order."""
        if len(requests) < 2:
            return requests
        cfg = coop_lns2_pbs.RepairConfig(max_agents=8, max_nodes=64, budget_ns=8_000_000,
                                          deterministic_budget=self._deterministic_v400_budget)
        triggered = False
        try:
            specs = {}
            by_agent = {}
            for request in requests[:cfg.max_agents]:
                agent, job = self.agents[request.carrier_id], self.pending[request.job_id]
                steps = self._route(agent, job)
                if not steps:
                    continue
                depart = self._plan_contiguous(steps, self.now, str(job.id), start_node=agent.home,
                                               footprint=agent.vehicle.footprint, build_claims=False)[0]
                aid = str(agent.id)
                cursor = float(depart)
                trajectory = []
                for step in steps:
                    if step.seconds:
                        trajectory.append(ResourceLease(step.resource, cursor, cursor + step.seconds, owner=aid))
                    cursor += step.seconds
                duration = float(sum(step.seconds for step in steps))
                specs[aid] = coop_lns2_pbs.AgentRouteSpec(
                    aid, tuple(trajectory), delay_s=max(0.0, depart - self.now),
                    route_len=duration, free_flow_len=duration, ready_s=float(self.now),
                    due_s=float(job.due_s), protected=self._v400_aging_tier(job) == 0,
                )
                by_agent[aid] = request
            if not any(coop_lns2_pbs.should_trigger_repair(
                    a.delay_s, a.route_len, a.free_flow_len, cfg) for a in specs.values()):
                return requests
            triggered = True
            started_ns = perf_counter_ns()
            self._v400_metrics['lns2_pbs_triggered'] += 1
            frozen_list = []
            now_t = self.now
            for resource, entries in sorted(self.calendar.bookings.items()):
                if not entries:
                    continue
                idx = bisect_left(entries, (now_t,))
                if idx > 0 and entries[idx - 1][1] > now_t:
                    idx -= 1
                for j in range(idx, len(entries)):
                    start, end, owner = entries[j]
                    if end > now_t:
                        frozen_list.append(ResourceLease(resource, float(start), float(end),
                                                         owner=f'committed:{owner}', irrevocable=True))
            frozen = tuple(frozen_list)
            snapshot = coop_lns2_pbs.FleetSnapshot(
                snapshot_version=self.calendar.epoch, agents=specs,
                frozen_reservations=frozen, now_s=float(self.now),
            )
            repair = getattr(coop_lns2_pbs, 'repair_fleet', coop_lns2_pbs.repair)
            patch = repair(snapshot, cfg)
            if patch is None or patch.expected_version != self.calendar.epoch:
                raise ValueError('stale or unavailable repair')
            _, updated = coop_lns2_pbs.apply_plan_patch_cas(self.calendar.epoch, snapshot, patch)
            if updated is snapshot:
                raise ValueError('invalid repair')
            graph = wink_tpg.WinkTPG()
            for aid in sorted(by_agent):
                graph.add_task(wink_tpg.TpgTask(aid, 0, priority=requests.index(by_agent[aid])))
            for high, low in sorted(patch.priority_dag):
                graph.add_edge(high, low)
            order = graph.topological_order()
            # Only priority changes cross this boundary. _assign replans every route
            # against the current calendar and verifies its complete guarded claims.
            if patch.expected_version != self.calendar.epoch:
                raise ValueError('calendar changed during validation')
            result = [by_agent[aid] for aid in order]
            result.extend(r for r in requests if str(r.carrier_id) not in by_agent)
            if result == requests:
                raise ValueError('repair has no dispatch priority change')
            self._v400_metrics['lns2_pbs_committed'] += 1
            return result
        except Exception:
            if triggered:
                self._v400_metrics['lns2_pbs_rejected'] += 1
            return requests
        finally:
            if triggered:
                self._v400_latencies_ms['lns2_pbs'].append((perf_counter_ns() - started_ns) / 1_000_000.0)

    def configure_v400_learned_selector(self, model, *, promoted=False):
        """Attach a sealed offline selector model and its externally evaluated promotion."""
        from amr_sched.algorithms.learned_repair_selector import verify_model

        if not verify_model(model):
            raise ValueError('A verified repair model is required')
        self._v400_learned_model = model
        self._v400_learned_promoted = bool(promoted)

    def _v400_order_dispatch(self, requests, costs):
        requests = list(requests)
        if self.v400_flags.coop_lns2_pbs:
            requests = self._v400_repair_dispatch(requests)
        graph = wink_tpg.WinkTPG()
        task_requests = {}
        previous = {}
        added_edges = set()
        try:
            for index, request in enumerate(requests):
                job = self.pending[request.job_id]
                task_id = f'{job.id}:{request.carrier_id}'
                graph.add_task(wink_tpg.TpgTask(task_id, max(0, ceil(costs.get(
                    (request.carrier_id, request.job_id), 0.0))), priority=index))
                task_requests[task_id] = request
                steps = self._route(self.agents[request.carrier_id], job) or ()
                resources = {resource for step in steps for resource, _ in self.calendar.resources(step.resource)
                             if resource.startswith(('lane:', 'conflict:', 'group:', 'opposing:', 'follow_gate:'))}
                resources.add(f'stage:{job.component}:{job.destination}')
                for resource in sorted(resources):
                    before = previous.get(resource)
                    if before is not None and (before, task_id) not in added_edges:
                        graph.add_edge(before, task_id)
                        added_edges.add((before, task_id))
                    previous[resource] = task_id
            baseline_order = graph.topological_order()
            order = baseline_order
            if self.v400_flags.active_wink_tpg:
                wink_started_ns = perf_counter_ns()
                try:
                    telemetry = wink_tpg.ExecutionSnapshot(
                        snapshot_version=self.calendar.epoch,
                        events={task: wink_tpg.ExecutionEvent(task, str(request.carrier_id), earliest_s=float(self.now))
                                for task, request in task_requests.items()},
                    )
                    coordinate = getattr(graph, 'coordinate', None)
                    if coordinate is None:
                        patch = wink_tpg.coordinate(graph, telemetry, perf_counter_ns() + 8_000_000, now_s=self.now,
                                                    deterministic_budget=self._deterministic_v400_budget)
                    else:
                        patch = coordinate(telemetry, perf_counter_ns() + 8_000_000, now_s=self.now,
                                           deterministic_budget=self._deterministic_v400_budget)
                    if patch is None or patch.expected_version != self.calendar.epoch:
                        raise ValueError('unavailable coordination')
                    coordinated_order = tuple(sorted(task_requests, key=lambda task: (
                        patch.propagated_times[task], baseline_order.index(task))))
                    if not graph.install(coordinated_order):
                        raise ValueError('invalid coordinated order')
                    order = coordinated_order
                    self._v400_metrics['wink_tpg_coordinated'] += 1
                finally:
                    self._v400_latencies_ms['wink_tpg'].append((perf_counter_ns() - wink_started_ns) / 1_000_000.0)
            if self.v400_flags.learned_repair_selector:
                from hashlib import sha256
                from amr_sched.algorithms.learned_repair_selector import SafeRepair, select

                digest = sha256(repr((self.calendar.epoch, tuple(task_requests))).encode()).digest()
                orders = {b'baseline': baseline_order}
                alternative = tuple(reversed(baseline_order))
                if graph.install(alternative):
                    orders[b'alternative'] = alternative
                candidates = []
                for key, candidate in orders.items():
                    scores = [max(0.0, float(costs[task_requests[t].carrier_id, task_requests[t].job_id]))
                              for t in candidate]
                    values = (max(scores, default=0.0), sum(scores),
                              sum((len(scores) - i) * score for i, score in enumerate(scores)),
                              0.0, 0.0, float(len(scores)), max(scores, default=0.0), 0.0)
                    candidates.append(SafeRepair(key, digest, digest, values))
                baseline_costs = next(c.costs for c in candidates if c.key == b'baseline')
                choice = select(digest, baseline_costs, tuple(candidates), self._v400_learned_model,
                                expected_proof_fn=lambda c: c.proof_hash == digest)
                self._v400_metrics['learned_shadow_evals'] += 1
                self._v400_metrics['learned_shadow_agreements'] += int(choice == b'baseline')
                if self._v400_learned_promoted and choice in orders:
                    order = orders[choice]
                    self._v400_metrics['learned_promoted_selections'] += 1
            return [task_requests[task] for task in order]
        except Exception:
            if self.v400_flags.active_wink_tpg:
                self._v400_metrics['wink_tpg_cycle_fallbacks'] += 1
            return requests

    def _dispatchable_idle(self):
        return [self.agents[i] for i in sorted(self.idle - self._fleet_unavailable - self._joint_guidance.paused_carriers)]

    def _apply_joint_station_preferences(self):
        choices = dict(self._joint_guidance.preferred_stations)
        if self._uok_preferred_stations:
            choices.update(self._uok_preferred_stations)
        if not choices:
            return
        for job in self.pending.values():
            if (job.phase not in {'outbound', 'nested_outbound'} or
                    self.commitment_guard.job_tier(self, job) != TIER_UNCOMMITTED):
                continue
            stage = ('bogie_disassemble' if job.component == 'bogie' and self.process_topology_mode == 'nested_blocks'
                     else job.component)
            bay = choices.get((job.wagon, stage))
            if bay and (stage, bay) not in self._bay_outages:
                if (job.wagon, PIN_GROUP.get(job.component, job.component)) not in self._station_pins:
                    job.destination = bay

    def order_fixed_layout_requests(self, requests):
        annotated = []
        for request in requests:
            agent, job = self.agents[request.carrier_id], self.pending[request.job_id]
            gate = self._convoy.gate(self._route(agent, job), agent.home)
            self._convoy.observe(gate, job.id, self.calendar, self.now)
            annotated.append((request, gate))
        return self._convoy.order(annotated, self.now)

    def _dispatch_slot_toll(self, agent, job, cache):
        key = self.calendar.epoch, agent.vehicle, agent.home, job.origin, job.destination
        if key not in cache:
            # Dispatch prices use the legal ingress opening and the nominal
            # downstream route. The writer still verifies the full tour.
            price = 0.
            if self._meso.prices:
                steps = self._route(agent, job)
                if steps:
                    last = (self._meso._last_priced_bucket + 1) * self._meso.parameters.bucket_width - 1
                    depart, _, claims = self.calendar.plan(steps[:2], self.now, str(job.id), start_node=agent.home,
                                                          footprint=agent.vehicle.footprint, latest_departure=last)
                    if claims is not None:
                        price = self._meso.tour_penalty(self.calendar, steps, depart)
            cache[key] = price
        toll = cache[key]
        self._traffic_counts['nonzero_dispatch_tolls'] += int(toll > 0)
        return toll

    def _loaded_direction(self, agent, job):
        path = self.router.path(agent.vehicle, job.origin, job.destination)
        groups = Counter()
        for arc in path or ():
            meta = self._follow_meta.get(arc.resource)
            if meta:
                direction = self._follow_directions.get((arc.resource, arc.source, arc.target), 1)
                groups[meta['group_id'], direction] += self.router.arc_time(agent.vehicle, arc)
        return max(groups, key=groups.get, default=None)

    def _direction_batches(self, items, job_for, direction_for):
        """Group fresh loaded directions within four adjacent dispatch positions."""
        if not items:
            return items
        from itertools import groupby
        age_limit = getattr(self._dispatch_policy, 'waiting_s', 120)
        width = 1 + getattr(self._dispatch_policy, 'max_head_deferrals', 3)
        ordered = []
        for aged, group in groupby(items, key=lambda item: self.now - job_for(item).released_s >= age_limit):
            group = list(group)
            if aged:
                ordered.extend(group)
                continue
            for offset in range(0, len(group), width):
                batch = group[offset:offset + width]
                directions = {}
                for item in batch:
                    direction = direction_for(item)
                    directions.setdefault(direction, []).append(item)
                reordered = [item for members in directions.values() for item in members]
                self._traffic_counts['direction_batch_reordered_positions'] += sum(a is not b for a, b in zip(batch, reordered))
                ordered.extend(reordered)
        return ordered

    @staticmethod
    def _deta_integer_scores(costs):
        # DETA's integer assignment matrix reserves positive scores for unassigned jobs.
        offset = min(0., min(costs.values(), default=0.))
        return {pair: round(1000 * (score - offset)) for pair, score in costs.items()}

    def _propose_dispatch(self, escrow_jobs, agents, costs, blocked, prefer_costs, bg_asrs_jobs, **options):
        try:
            return self._dispatch_policy.propose(
                self.now, escrow_jobs, agents, costs, blocked_jobs=blocked, deferrals=self._job_deferrals,
                prefer_costs=prefer_costs, background_jobs=bg_asrs_jobs,
                material_held_keys=tuple(self._material_held_wagons.keys()), **options,
            )
        except TypeError:
            try:
                return self._dispatch_policy.propose(
                    self.now, escrow_jobs, agents, costs, blocked_jobs=blocked, deferrals=self._job_deferrals,
                    prefer_costs=prefer_costs,
                )
            except TypeError:
                try:
                    return self._dispatch_policy.propose(
                        self.now, escrow_jobs, agents, costs, blocked_jobs=blocked, deferrals=self._job_deferrals,
                    )
                except TypeError:
                    return self._dispatch_policy.propose(self.now, escrow_jobs, agents, costs)

    def _schedule_dispatch_retry(self, time):
        retry = min(self.config.horizon_s, ceil(time))
        if retry > self.now and retry not in self._escrow_retry_at:
            self._escrow_retry_at.add(retry)
            self._at(retry, self._retry_escrow_dispatch)

    def _retry_escrow_dispatch(self):
        self._escrow_retry_at.discard(self.now)
        self.dirty = True

    def _wagon_due(self, wagon):
        window = (PROFILES[self._repair_classes[wagon.spec.id]].due_window_s
                  if self.integrated_config.class_enabled else TURNAROUND_TARGET_S)
        allowance = self.due_allowance_multiplier
        nominal_due = (wagon.spec.release_s + window if allowance is None else
                       self._exogenous_arrivals[wagon.spec.id] + allowance * window)
        return self._wagon_due_overrides.get(wagon.spec.id, nominal_due)

    def _remaining_machine_paths(self, wagon):
        paths = {c: (self._duration(wagon, c) if b.service_end_s is None else 0.)
                 for c, b in wagon.branches.items() if b.returned_s is None}
        if self.process_topology_mode == 'nested_blocks' and 'bogie' in paths:
            wheelset = paths.pop('wheelset', 0.)
            if wagon.branches['bogie'].service_end_s is None:
                done = self._bogie_phase_done.get(wagon.spec.id, ())
                teardown = (self._duration(wagon, 'bogie_disassemble')
                            if 'teardown_done' not in done else 0.)
                core = self._duration(wagon, 'bogie_core') if 'core_done' not in done else 0.
                paths['bogie'] = teardown + max(core, wheelset) + self._duration(wagon, 'bogie_reassemble')
        return paths

    def _downstream_context(self, wagon, stage, *, check_deadline=None):
        paths = self._remaining_machine_paths(wagon)
        branch = self._bogie_bay_aliases.get(stage, stage)
        relevant = set(paths) if stage == 'disassembly' else {branch} & set(BRANCHES)
        if self.process_topology_mode == 'nested_blocks' and 'bogie' in paths and (
                stage == 'disassembly' or branch in {'bogie', 'wheelset'}):
            relevant.discard('bogie')
            relevant.update((*BOGIE_BLOCKS, 'wheelset'))
        queues = []
        for downstream in {*relevant, 'assembly'}:
            if downstream == stage:
                continue
            queue = self.facility_queues.get((downstream, self._wagon_facility(downstream, wagon)), ())
            bay_count = self._bay_capacities.get(downstream, 1)
            load = 0
            for queued in queue:
                if check_deadline is not None:
                    check_deadline()
                if queued is not wagon:
                    load += self._duration(queued, downstream)
            queues.append(load / bay_count)
        remaining = max(paths.values(), default=0.) + self._duration(wagon, 'assembly')
        if wagon.disassembly_end_s is None:
            remaining += self._duration(wagon, 'disassembly')
        return remaining, max(queues, default=0.), paths

    def _station_priority(self, wagon, stage):
        mode = self.integrated_config.station_priority_mode
        due, duration = self._wagon_due(wagon), self._duration(wagon, stage)
        if self.hj_coopt is not None:
            return self.hj_coopt.station_priority(self, wagon, stage, duration)
        if mode == 'edd':
            return due, duration, wagon.spec.id
        if mode == 'spt':
            return duration, due, wagon.spec.id
        remaining, queued, paths = self._downstream_context(wagon, stage)
        if mode == 'cr':
            return (due - self.now) / max(1., remaining), due, wagon.spec.id
        slack = due - self.now - remaining - queued
        if mode == 'dual_critical_path':
            weight = (PROFILES[self._repair_classes[wagon.spec.id]].tardiness_weight
                      if self.integrated_config.class_enabled else 1.0)
            canonical = self._bogie_bay_aliases.get(stage, stage)
            max_p = max(paths.values(), default=0.0)
            on_crit = (max_p > 0.0 and paths.get(canonical, 0.0) >= max_p - 1e-6)
            last_kit = (sum(1 for b in wagon.branches.values() if b.returned_s is None) == 1)
            use_price = (self.unified_coord_mode == 'dual_priced')
            cong_s = self._unified_downstream_bay_congestion(stage) if use_price else 0.0
            return score_bay_queue_wagon(
                {
                    'wagon_id': wagon.spec.id,
                    'due_s': due,
                    'tardiness_weight': weight,
                    'remaining_machine_path_s': remaining,
                    'due_date_slack_s': slack,
                    'on_critical_branch': on_crit,
                    'last_missing_kitting_branch': last_kit,
                },
                downstream_congestion_s=cong_s,
                enable_pricing=use_price,
                cfg=self._unified_coord_cfg,
            )
        if mode == 'coupled_lookahead':
            weight = PROFILES[self._repair_classes[wagon.spec.id]].tardiness_weight
            join = max(paths.values(), default=0.)
            slack -= .35 * weight * join + .25 * duration
        return slack, due, wagon.spec.id

    def _select_station_wagon(self, queue, stage):
        if len(queue) > 1 and self._uok_bay_ranks:
            def _uok_key(i):
                w = queue[i]
                rank = (self._uok_bay_ranks.get((w.spec.id, stage), 10**6)
                        if self.commitment_guard.operation_tier(self, w.spec.id, stage) == TIER_UNCOMMITTED
                        else 10**6)
                return (rank, self._station_priority(w, stage))
            idx = min(range(len(queue)), key=_uok_key)
            wagon = queue[idx]
            del queue[idx]
            return wagon
        if (len(queue) > 1 and self._core_sched_joint is not None and
                (self._core_sched_joint.config.enable_kitting_critical_chain
                  or self._core_sched_joint.config.enable_slack_station_v2 or self._joint_guidance.station_sequence)):
            index = self._core_sched_joint.station_priority(self, queue, stage)
            wagon = queue[index]
            del queue[index]
            return wagon
        if len(queue) == 1 or (self.hj_coopt is None and self.integrated_config.station_priority_mode == 'fifo'
                              and self._online_crc_lns is None and self._dynamic_recovery is None):
            return queue.popleft()
        indices = range(len(queue))
        baseline = min(indices, key=lambda i: self._station_priority(queue[i], stage))
        index = baseline
        if self._online_crc_lns is not None or self._dynamic_recovery is not None:
            def priority(i):
                wagon = queue[i]
                score, *ties = self._station_priority(wagon, stage)
                if self.commitment_guard.operation_tier(self, wagon.spec.id, stage) == TIER_UNCOMMITTED:
                    if self._online_crc_lns is not None:
                        score -= self._online_crc_lns.wagon_priority_boost.get(wagon.spec.id, 0.)
                    if self._dynamic_recovery is not None:
                        score -= self._dynamic_recovery.station_bonus(self, wagon, stage)
                return score, *ties

            index = min(indices, key=priority)
            if index != baseline and self._online_crc_lns is not None:
                self._online_crc_lns.counts['priority_reorders'] += 1
                self._online_crc_lns.counts['decisions_applied'] += 1
        wagon = queue[index]
        del queue[index]
        return wagon

    def _job_context(self, job):
        if self._physical_policy is not None:
            return self._physical_policy.job_context(self, job)
        wagon = self.wagons.get(job.wagon)
        context = {
            'component': job.component,
            'phase': job.phase,
            'wagon': job.wagon,
            'released_s': job.released_s,
            'due_s': job.due_s,
            'wagon_release_s': wagon.spec.release_s if wagon is not None else job.released_s,
            'sibling_branches': (
                {name: {'service_start_s': branch.service_start_s, 'returned_s': branch.returned_s}
                 for name, branch in wagon.branches.items()}
                if wagon is not None else None
            ),
        }
        if wagon is not None:
            remaining, queued, paths = self._downstream_context(wagon, job.component)
            nested = self.process_topology_mode == 'nested_blocks'
            profile = PROFILES[self._repair_classes[wagon.spec.id]]
            context.update(
                repair_class=self._repair_classes[wagon.spec.id].value,
                tardiness_weight=profile.tardiness_weight if self.integrated_config.class_enabled else 1,
                due_date_slack_s=self._wagon_due(wagon) - self.now - remaining,
                downstream_bottleneck_slack_s=self._wagon_due(wagon) - self.now - remaining - queued,
                downstream_queue_work_s=queued, remaining_machine_path_s=remaining,
                nested_parent_child_criticality=(dict(parent='bogie', child='wheelset',
                    pending_child=wagon.spec.id not in self._nested_wheelset_returned,
                    bogie_path_s=paths.get('bogie', 0.),
                    other_branch_path_s=max((v for k, v in paths.items() if k != 'bogie'), default=0.))
                    if nested else None),
            )
        return context

    def minimum_dock_service_s(self, vehicle):
        """Lower bound of the effective service adapter for every job and seed."""
        return 4 if self.physical_feedback else vehicle.dock_s

    def _approved_dock_s(self, agent, job, *, record=False):
        dock_s = agent.vehicle.dock_s
        if not self.physical_feedback:
            return dock_s
        offset_m = max(0.25, 0.05 * dock_s)
        if self.f2_disturbance_profile == 'perturbed':
            jitter = ((agent.id * 17 + job.id * 13 + self.config.seed) % 7) * 0.04
            offset_m = 0.30 + jitter
        key = dock_s, round(offset_m, 3)
        if key not in self._servo_dock_cache:
            trace = self._dock_policy.simulate_approach(
                start_xyz=(0.0, 0.0, 0.0), target_xyz=(offset_m, 0.0, 0.0), dt_s=0.1,
            )
            self._servo_dock_cache[key] = max(self.minimum_dock_service_s(agent.vehicle), ceil(len(trace) * 0.1) + 2), len(trace)
        duration, approach_steps = self._servo_dock_cache[key]
        if record:
            self._servo_dock_calls += 1
            self._servo_dock_steps += approach_steps
        return duration

    def _route(self, agent, job, banned=None, *, start_node=None, home=None):
        stops = (start_node or agent.home, job.origin, job.destination, home or agent.home)
        if not self.physical_feedback:
            tkey = (agent.vehicle.name, stops, banned)
            cached_tour = self._tour_steps_cache.get(tkey)
            if cached_tour is not None:
                return cached_tour or None
        steps = []
        for phase, (source, target) in enumerate(zip(stops, stops[1:])):
            state = 'loaded' if phase == 1 else 'empty'
            leg_key = (agent.vehicle.name, source, target, banned, state if self.router.arc_filter else None)
            leg_steps = self._path_steps_cache.get(leg_key)
            if leg_steps is None:
                path = self.router.path(agent.vehicle, source, target, banned, state=state)
                if path is None:
                    self._path_steps_cache[leg_key] = ()
                    if not self.physical_feedback:
                        self._tour_steps_cache[tkey] = ()
                    return None
                built = []
                for arc in path:
                    built.append(Step(arc.resource, self.router.arc_time(agent.vehicle, arc)))
                    if arc.target != target:
                        built.append(Step(node_resource(arc.target), 1))
                leg_steps = tuple(built)
                self._path_steps_cache[leg_key] = leg_steps
            elif not leg_steps and source != target:
                if not self.physical_feedback:
                    self._tour_steps_cache[tkey] = ()
                return None
            steps.extend(leg_steps)
            if phase < 2:
                milestone = ('picked', 'delivered')[phase]
                dock_s = self._approved_dock_s(agent, job, record=True)
                steps.append(Step(node_resource(target), dock_s, milestone))
            else:
                steps.append(Step(node_resource(target), 0, 'home'))
        res = tuple(steps)
        if not self.physical_feedback:
            self._tour_steps_cache[tkey] = res
        return res

    def _plan_contiguous(self, steps, ready, owner, **options):
        if self._preserve_legacy_t0_timing:
            options['preserve_legacy_fifo'] = True
        return self.calendar.plan(steps, ready, owner, **options)

    def _plan_assignment(self, agent, job):
        steps = self._route(agent, job)
        if not steps:
            raise ValueError('No feasible guarded tour')
        owner = str(job.id)
        primary_audit = [] if self._traffic_audit else None
        delivery = self._delivery_kpi_recorder
        primary_delivery_audit = [] if delivery is not None else None
        depart, conflict, claims = self._plan_contiguous(steps, self.now, owner, start_node=agent.home, footprint=agent.vehicle.footprint,
            **({"audit": primary_audit, "audit_first_only": True} if primary_audit is not None else {}),
            **({"delivery_audit": primary_delivery_audit} if primary_delivery_audit is not None else {}))
        if primary_audit:
            resource, leg, _, cause = primary_audit[0]
            self._traffic_primary_attribution[resource, leg, cause] += depart - self.now
        if conflict:
            self._first_conflict_wait_s[conflict.split(':', 1)[0]] += depart - self.now
        primary = TourProposal(tuple(steps), depart, conflict, claims)
        alternate = None
        alternate_audit = None
        best_delivery_audit = None
        recovery_bans = ()
        if self._dynamic_recovery is not None and job.id in self._dynamic_recovery.cone.critical_jobs:
            closed = self._dynamic_recovery.cone.closed_resources
            recovery_bans = tuple(dict.fromkeys(step.resource for step in steps if step.resource.startswith('lane:')
                                                and (step.resource in closed or any(
                  key in closed for key, _ in self.calendar.resources(step.resource)))))[:4]
        if depart > self.now and self.config.route_alternatives and conflict:
            if conflict.startswith('lane:'):
                candidate_bans = (conflict,)
            elif conflict.startswith(('conflict:', 'group:')):
                candidate_bans = tuple(dict.fromkeys(
                    step.resource for step in steps
                    if step.resource.startswith('lane:')
                    and any(key == conflict for key, _ in self.calendar.resources(step.resource))
                ))
            else:
                candidate_bans = ()
            best_key = None
            for ban in dict.fromkeys((*candidate_bans, *recovery_bans)):
                alternative = self._route(agent, job, banned=ban)
                if not alternative or alternative == steps:
                    continue
                shifts = [] if self._traffic_audit else None
                alternate_delivery_audit = [] if delivery is not None else None
                other, other_conflict, alternative_claims = self._plan_contiguous(
                    alternative, self.now, owner, start_node=agent.home, footprint=agent.vehicle.footprint,
                    **({"audit": shifts} if shifts is not None else {}),
                    **({"delivery_audit": alternate_delivery_audit} if alternate_delivery_audit is not None else {}),
                )
                key = (other + sum(step.seconds for step in alternative), other)
                if best_key is None or key < best_key:
                    best_key = key
                    alternate = TourProposal(tuple(alternative), other, other_conflict, alternative_claims)
                    alternate_audit = shifts
                    best_delivery_audit = alternate_delivery_audit
        task = TaskSnapshot(owner, job.origin, job.destination, job.released_s, job.due_s, 'pending',
                            pickup_step=job.picked_s, complete_step=job.delivered_s)
        siblings = None
        wagon_rel = job.released_s
        if job.wagon is not None and job.wagon in self.wagons:
            wstate = self.wagons[job.wagon]
            wagon_rel = wstate.spec.release_s
            siblings = {
                b: {'service_start_s': br.service_start_s, 'returned_s': br.returned_s}
                for b, br in wstate.branches.items()
            }
        context = {
            **(self._job_context(job) if self.integrated_config.class_enabled else {}),
            'bookings': self.calendar.bookings,
            'follow_bookings': self.calendar.follow_bookings,
            'corridors': self._follow_meta.keys(),
            'vehicle_footprint': agent.vehicle.footprint,
            'heavy_demand': any(j.component == 'bogie' for j in self.pending.values()),
            'component': job.component,
            'phase': job.phase,
            'wagon': job.wagon,
            'released_s': job.released_s,
            'due_s': job.due_s,
            'wagon_release_s': wagon_rel,
            'sibling_branches': siblings,
            'bg_backlog': sum(1 for j in self.pending.values() if j.wagon is None and j.component == job.component),
            'reverse_queue': sum(1 for j in self.pending.values() if j.component == job.component and j.phase != job.phase),
            'horizon_s': self.config.horizon_s,
        }
        try:
            selected = self._rolling_policy.propose(primary, alternate, task=task, now_s=self.now, context=context)
        except TypeError:
            selected = self._rolling_policy.propose(primary, alternate, task=task, now_s=self.now)
        if recovery_bans and alternate is not None and claims is not None and alternate.claims is not None:
            primary_delivery = tour_end_times(primary)[0]
            alternative_delivery = tour_end_times(alternate)[0]
            if alternative_delivery < primary_delivery:
                selected = alternate
        if selected is not primary and (alternate is None or selected is not alternate):
            raise ValueError('Rolling policy proposed an uncertified tour')
        self.route_alternates_selected += int(selected != primary)
        if self._traffic_audit:
            self._traffic_shifts = tuple((primary_audit if selected is primary else alternate_audit) or ())
        if delivery is not None:
            delivery.remember_plan(selected, self.now,
                                   primary_delivery_audit if selected is primary else best_delivery_audit)
        return selected

    def _commit_trajectory(self, agent, job, selected, epoch, *, start_node=None):
        try:
            if self.calendar.epoch != epoch:
                raise StaleTrajectory('calendar epoch changed')
            berth = selected.steps[-1].resource.removeprefix('node:')
            if berth != agent.home and berth != self._berth_pending.get(agent.id):
                # Off-calendar parked carriers can occupy a berth indefinitely.
                # Check both old and already promised homes at the commit cut.
                if self._smart_dispatch and any(berth == pocket for pocket, _ in (
                        *self._smart_dispatch.dwells.values(), *self._smart_dispatch.approaches.values())):
                    raise TrajectoryRejected('return berth has a reserved dwell')
                if berth not in self.topology.staging:
                    raise TrajectoryRejected('return berth is not authored staging')
                units = [a.vehicle.footprint for a in self.agents
                         if berth in (a.home, self._berth_pending.get(a.id))]
                if not self.topology.nodes[berth].capacity.fits(len(units) + 1, sum(units) + agent.vehicle.footprint):
                    raise TrajectoryRejected('return berth has no remaining footprint capacity')
            verify_guarded_trajectory(self.calendar, self.topology, selected.steps,
                                      depart=selected.depart_s, ready=self.now, owner=str(job.id),
                                      start_node=start_node or agent.home, vehicle=agent.vehicle,
                                      planned_epoch=epoch, claims=selected.claims, router=self.router,
                                      arc_index=self._traffic_arc_index,
                                      transfer_nodes=(job.origin, job.destination, berth),
                                      expected_dock_s=self._approved_dock_s(agent, job))
        except TrajectoryRejected as exc:
            self._traffic_counts['g3_verifier_rejections'] += 1
            self._traffic_counts['stale_epoch_rejections'] += int(isinstance(exc, StaleTrajectory))
            raise
        if self._meso:
            self._meso.update(self.calendar, self.now)
        self.calendar.commit(selected.claims)
        if self._traffic_audit:
            self._traffic_counts['verified_commits'] += 1
            if self._meso:
                self._traffic_counts['positive_actual_departure_toll_commits'] += int(
                    self._meso.tour_penalty(self.calendar, selected.steps, selected.depart_s) > 0)
                self._traffic_counts['positive_first_step_toll_commits'] += int(
                    self._meso.toll(self.calendar, selected.steps[0].resource, selected.depart_s) > 0)

    def _dispatch_withheld(self, agent, job):
        if self._pending_vehicle_delays and withhold_dispatch(self, agent, job):
            return True
        return self._dynamic_recovery is not None and self._dynamic_recovery.defer_fixed_layout_dispatch(self, job)

    def _joint_home_dispatch_allowed(self, agent, job, depart=None):
        joint = self._core_sched_joint
        if joint is None or joint.allows_home_dispatch(self, agent, depart=depart, job=job):
            return True
        if joint.config.enable_two_tier_trunk_v2 and joint._ample_noncritical(self, job):
            retry = joint.noncritical_bypass_s(self, job)
            if depart is not None and depart > self.now + joint.config.noncritical_departure_wait_s:
                retry = min(retry, depart - joint.config.noncritical_departure_wait_s)
            self._schedule_dispatch_retry(retry)
        return False

    def _assign(self, agent, job):
        if agent.id in self._fleet_unavailable or agent.id in self._joint_guidance.paused_carriers:
            return False
        joint = self._core_sched_joint
        if joint and not self._joint_home_dispatch_allowed(agent, job):
            return False
        epoch = self.calendar.epoch
        started = perf_counter_ns() if self._traffic_audit else None
        incumbent = selected = unpriced = self._plan_assignment(agent, job)
        shifts = self._traffic_shifts
        eligible = False
        if self._convoy and not self._convoy_admit(agent, job, incumbent, agent.home):
            return False
        sipp = self._traffic_treatment.sipp if self._traffic_treatment else None
        search_before = sipp.telemetry.copy() if sipp else Counter()
        if self._traffic_treatment is not None:
            self._traffic_counts['propose_evaluations'] += 1
            selected, proposed_shifts, unpriced, eligible = self._traffic_treatment.propose(
                self, agent, job, incumbent, epoch, _Claim)
            if self._fixed_layout_contract and self.traffic_planner_mode == T6 and selected is not incumbent:
                delivery, home = tour_end_times(selected)
                old_delivery, old_home = tour_end_times(incumbent)
                # Directional tolls are tie-breakers, not permission to slow
                # a live fixed-layout delivery or extend its committed tour.
                if (delivery > old_delivery or home > old_home or (self.wagons and
                        (selected.steps[-1] != incumbent.steps[-1]
                         or any(step.milestone == WAIT for step in selected.steps)))):
                    selected = incumbent
        if joint and not self._joint_home_dispatch_allowed(agent, job, selected.depart_s):
            return False
        if self._convoy and selected is not incumbent and not self._convoy_admit(agent, job, selected, agent.home):
            return False
        if self._dispatch_withheld(agent, job):
            return False
        try:
            self._commit_trajectory(agent, job, selected, epoch)
        except StaleTrajectory:
            return False
        except TrajectoryRejected:
            if selected is incumbent:
                raise
            if (joint and joint.config.enable_two_tier_trunk_v2
                    and not self._joint_home_dispatch_allowed(agent, job, incumbent.depart_s)):
                return False
            if self._convoy and not self._convoy_admit(agent, job, incumbent, agent.home):
                return False
            self._commit_trajectory(agent, job, incumbent, epoch)
            selected = incumbent
        if selected is not incumbent:
            shifts = proposed_shifts
        if started is not None:
            self._traffic_latency_ns.append(perf_counter_ns() - started)
        if self._convoy is not None:
            gate = self._convoy.gate(selected.steps, agent.home)
            self._convoy.committed(gate, selected, self.calendar, now=self.now, source=agent.home, jid=job.id)
        self._install_assignment(agent, job, selected, shifts)
        if self._convoy:
            self._convoy.forget(self.pending)
        if self._traffic_audit:
            self._record_traffic_winner(agent, job, incumbent, selected, unpriced, sipp, search_before, eligible)
        if not self.commitment_guard.config.enable_preempt_unpicked:
            self._notify_assignment(agent, job)

    def _record_traffic_winner(self, agent, job, incumbent, selected, unpriced, sipp, before, eligible):
        counts = self._traffic_counts
        changed = selected is not incumbent
        counts['changed_tours'] += int(changed)
        berth = selected.steps[-1].resource != incumbent.steps[-1].resource
        spatial = retimed = False
        if changed:
            def lanes(proposal):
                legs = split_legs(proposal.steps)
                return tuple(tuple(s.resource for s in leg if s.resource.startswith('lane:'))
                             for leg in (legs[:2] if berth else legs))

            spatial = lanes(selected) != lanes(incumbent)
            retimed = (selected.depart_s != incumbent.depart_s or
                       [s for s in selected.steps if s.milestone == WAIT] !=
                       [s for s in incumbent.steps if s.milestone == WAIT])
        counts['distinct_spatial_reroutes'] += int(spatial)
        counts['retiming_changes'] += int(retimed)
        counts['berth_changes'] += int(berth)
        if self.traffic_planner_mode in PRICED_ROUTING:
            counts['routing_price_flips'] += int((selected.steps, selected.depart_s) != (unpriced.steps, unpriced.depart_s))
        if sipp:
            delta = sipp.telemetry - before
            counts['sipp_evaluations'] += delta['native_calls'] + delta['python_calls']
            row = dict(job_id=job.id, carrier_id=agent.id, sipp_eligible=int(eligible),
                       native_unavailable=delta['native_unavailable'], native_no_candidate=delta['native_no_candidate'],
                       native_rejected=delta['native_rejected'], python_expansion_cuts=delta['python_expansion_cuts'],
                       leg_failure_counts={f'leg{i}': delta[f'leg{i}'] for i in range(3)},
                       distinct_spatial_reroutes=int(spatial), retiming_wins=int(retimed), berth_change_wins=int(berth),
                       final_committed_winners=int(changed))
            self._traffic_search_funnel.append(row)

    def _bind_return_berth(self, agent, steps):
        berth = steps[-1].resource.removeprefix('node:')
        if berth == agent.home:
            self._berth_pending.pop(agent.id, None)
        else:
            self._berth_pending[agent.id] = berth

    def _install_assignment(self, agent, job, selected, shifts=(), *, start_node=None):
        """Bind the verified tour, its return berth and its wait to the same assignment."""
        depart, steps = selected.depart_s, selected.steps
        if start_node is None:
            self.idle.remove(agent.id)
            self._chained_start_nodes.pop(agent.id, None)
            self._assignment_blocker[agent.id] = selected.conflict
            if self._traffic_audit:
                self._traffic_waiting[agent.id] = shifts
        else:
            self._chained_start_nodes[agent.id] = start_node
            self._assignment_blocker.pop(agent.id, None)
            self._traffic_waiting.pop(agent.id, None)
        self._bind_return_berth(agent, steps)
        del self.pending[job.id]
        self.max_dispatch_wait = max(self.max_dispatch_wait, self.now - job.released_s)
        job.assigned_s, job.agent = self.now, agent.id
        self.job_granted_s[job.id] = float(self.now)
        agent.job, agent.steps, agent.index = job, steps, -1
        agent.waiting_since, agent.visited, agent.repeated = self.now, set(), False
        if self._delivery_kpi_recorder is not None:
            self._delivery_kpi_recorder.assignment(agent, selected, self.now)
        if self._traffic_feedback:
            key = agent.vehicle, agent.home, job.origin, job.destination, job.component
            # Use the committed plan; exclude the empty return leg from delivery ETA.
            eta = max(0., depart - self.now)
            for step in agent.steps:
                eta += step.seconds
                if step.milestone == 'delivered':
                    break
            if len(self._traffic_etas) >= 4096:
                self._traffic_etas.pop(next(iter(self._traffic_etas)))
            self._traffic_etas[key] = eta
        if start_node is not None:
            self.tour_departures[job.id] = self.now
            return
        self.guard_delayed += int(depart > self.now)
        self._guard_waits_s.append(float(max(0.0, depart - self.now)))
        self._departure_generation[agent.id] += 1
        self._at(depart, self._depart, agent, job.id, self._departure_generation[agent.id])
        self.event_log.append((self.now, 'assigned', job.id, agent.id))

    def _notify_assignment(self, agent, job):
        if self._online_crc_lns is not None and job.id in self._online_crc_lns.transport_urgency_bonus:
            self._online_crc_lns.counts['decisions_applied'] += 1
        if self._dynamic_recovery is not None:
            self._dynamic_recovery.on_assignment(self, job)
        if job.phase.startswith('asrs_') and self._on_asrs_event is not None:
            self._on_asrs_event('assigned', job, agent, self._asrs_job_meta.get(job.id, {}), self.now)
        if (self._couple_wheelset_line and job.component == 'wheelset' and job.wagon is not None
                and self._on_wheelset_transport_event is not None):
            self._on_wheelset_transport_event('assigned', job, agent, self.now)
        if job.wagon is not None and self._on_subline_event is not None:
            self._on_subline_event('transport_assigned', job, agent, None, None, self.now)

    def _depart(self, agent, job_id, gen):
        if agent.job is None or agent.job.id != job_id or self._departure_generation[agent.id] != gen:
            return
        blocker = self._assignment_blocker.pop(agent.id, None)
        shifts = self._traffic_waiting.pop(agent.id, ())
        if self._traffic_audit and self.now > agent.waiting_since:
            self._traffic_counts['zero_conflict_wait_s'] += self._attribute_departure(
                agent.waiting_since, self.now, shifts, self._traffic_attribution, self._traffic_incremental)
            delay = self.now - agent.waiting_since
            self._traffic_observations.append((self.now, agent.home, delay))
            if self._meso:
                self._meso.observe(self.now, blocker, delay)
            if (self._traffic_treatment is not None
                    and getattr(self._traffic_treatment, 'sgm_memir', None) is not None
                    and blocker):
                self._traffic_treatment.sgm_memir.observe_delay(self.now, blocker, delay)
        if self._delivery_kpi_recorder is not None:
            self._delivery_kpi_recorder.departure(agent.id, self.now)
        self.tour_departures[job_id] = self.now
        if self.commitment_guard.config.enable_preempt_unpicked:
            self._notify_assignment(agent, agent.job)
        self.event_log.append((self.now, 'departure', agent.job.id, agent.id))
        self._guarded_next(agent)

    def _lane_source_node(self, agent):
        if agent.index > 0:
            return agent.steps[agent.index - 1].resource.removeprefix('node:')
        return getattr(self, '_chained_start_nodes', {}).get(agent.id, agent.home)

    def _closure_admission_exempt(self, agent, step) -> bool:
        """True only for a marked step on a resource sealed for *this* carrier's own
        controlled reverse evacuation (R2 P0.4).  Ordinary traffic never returns True."""
        if not getattr(step, 'evacuation_reverse', False):
            return False
        return step.resource in self._evacuation_exempt.get(agent.id, frozenset())

    def _begin_step(self, agent, step):
        if step.milestone == 'home':
            berth = step.resource.removeprefix('node:')
            if berth != self._berth_pending.get(agent.id, agent.home):
                raise RuntimeError(f'return berth mismatch for carrier {agent.id}: {berth!r}')
            agent.home = berth
            self._bind_return_berth(agent, agent.steps)
            self._chained_start_nodes.pop(agent.id, None)
            retreat_job = getattr(self, '_cbf_retreating_jobs', {}).pop(agent.id, None)
            if retreat_job is not None:
                # Same carrier, same job, fresh G3-verified departure from home berth (preserves custody lineage 100%).
                self.calendar.release_tail(str(retreat_job.id), int(self.now))
                epoch = self.calendar.epoch
                incumbent = selected = self._plan_assignment(agent, retreat_job)
                if self._traffic_treatment is not None:
                    selected, *_ = self._traffic_treatment.propose(self, agent, retreat_job, incumbent, epoch, _Claim)
                try:
                    self._commit_trajectory(agent, retreat_job, selected, epoch)
                except TrajectoryRejected:
                    self._commit_trajectory(agent, retreat_job, incumbent, epoch)
                    selected = incumbent
                self._bind_return_berth(agent, selected.steps)
                agent.steps, agent.index = selected.steps, -1
                agent.waiting_since, agent.visited, agent.repeated = self.now, set(), False
                self._enter(agent, f'node:{agent.home}')
                self._departure_generation[agent.id] += 1
                self._at(selected.depart_s, self._depart, agent, retreat_job.id, self._departure_generation[agent.id])
                self.event_log.append((self.now, 'cbf_retreat_replanned', retreat_job.id, agent.id, selected.depart_s))
                return
            evacuated_job = self._evacuation_returns.pop(agent.id, None)
            self._evacuation_exempt.pop(agent.id, None)
            if evacuated_job is not None:
                # R2 P0.4: an evacuated carrier parks at its refuge berth and the job returns to the pool
                # with its custody lineage intact (mirrors the CBF safe-retreat bookkeeping).
                self.calendar.release_tail(str(evacuated_job.id), int(self.now))
                evacuated_job.agent = None
                self.pending[evacuated_job.id] = evacuated_job
                self.tour_returns[evacuated_job.id] = self.now
                self.event_log.append((self.now, 'corridor_evacuation_returned', evacuated_job.id, agent.id, berth))
                self.dirty = True
            else:
                self.tour_returns[agent.job.id] = self.now
                self.event_log.append((self.now, 'home', agent.job.id, agent.id))
        elif step.seconds:
            states = []
            src_id = agent.resource.removeprefix('node:')
            reverse_step = bool(getattr(step, 'evacuation_reverse', False))
            tgt_id = self._arc_endpoints.get((step.resource, src_id))
            for resource, gap in self.calendar.resources(step.resource):
                cleared, last = self._entry_history.get(resource, (None, None))
                meta = self._follow_meta.get(resource)
                if meta is not None:
                    fentries = self._follow_active.get(resource, ())
                    dir_val = self._follow_directions.get((resource, src_id, tgt_id), 1)
                    active_dirs = frozenset(d for _, d, _ in fentries)
                    last_entry = max((t_in for _, _, t_in in fentries), default=None)
                    opposing_active = any(d != dir_val for _, d, _ in fentries)
                    leased = any(
                        start <= self.now and self.now + step.seconds <= end and owner == str(agent.job.id)
                        for start, end, d, owner, *_ in self.calendar.follow_bookings.get(resource, ())
                        if d == dir_val
                    )
                    states.append(ResourceState(
                        resource, occupant=(f'opp:{resource}' if opposing_active else None),
                        cleared_at_s=cleared, last_owner=last, headway_s=gap,
                        reserved=((leased or reverse_step) and (reverse_step or not (
                                  self.active_closures[step.resource]
                                  or self.active_closures[f"corridor:{meta['group_id']}"]))),
                        allow_following=True, direction=dir_val, active_directions=active_dirs,
                        last_entry_s=last_entry,
                    ))
                else:
                    occ = self._active_resources.get(resource)
                    occ_id = next(iter(occ)) if occ else None
                    leased = any(start <= self.now and self.now + step.seconds + gap <= end and owner == str(agent.job.id)
                                 for start, end, owner in self.calendar.bookings[resource])
                    states.append(ResourceState(resource, occ_id, cleared, last,
                                                gap, ((leased or reverse_step) and (reverse_step or not (
                                                    self.active_closures[step.resource]
                                                    or self.active_closures[resource])))))
            planar_state = None
            road_motion = step.resource.startswith('lane:') and not step.resource.startswith('lane:rf-mars-parking')
            shield = getattr(self._headway, 'metric_shield', None)
            if self.physical_feedback and road_motion:
                self.eligible_planar_motion_steps += 1
                if not isinstance(shield, MetricShield) or src_id not in self.topology.nodes or tgt_id not in self.topology.nodes:
                    raise RuntimeError('Physical road motion requires a planar shield and valid geometry')
            if road_motion and shield is not None:
                if src_id in self.topology.nodes and tgt_id in self.topology.nodes:
                    src_n, tgt_n = self.topology.nodes[src_id], self.topology.nodes[tgt_id]
                    yaw = atan2(tgt_n.y - src_n.y, tgt_n.x - src_n.x)
                    lane_len = self._traffic_arc_index[src_id, tgt_id, step.resource].length_m
                    speed = lane_len / step.seconds if self.physical_feedback else min(agent.vehicle.speed_mps, 1.0)
                    w, h = self._scenario_bounds_m
                    obstacles = []
                    if self.physical_feedback:
                        max_distance, obs_r = 12.0, 0.4
                        shield_config = ShieldConfig(0.50, 0.0, 0, 0.52, 0.20, 15, 0.14, 1.2, 0.8, 2.5, 2.0, 0.1, 0.1)
                    else:
                        max_distance, obs_r = 25.0, 0.35
                        shield_config = ShieldConfig(0.35, 0.0, 0, 0.1, 0.1, 6, 0.1, 1.8, 1.5, 2.0, 2.0, 0.05, 0.05)
                    for other in self.agents:
                        if other.id == agent.id:
                            continue
                        ores = other.resource
                        ovx, ovy = 0.0, 0.0
                        if ores.startswith('node:'):
                            onid = ores.removeprefix('node:')
                            if onid in self.topology.nodes:
                                on = self.topology.nodes[onid]
                                ox, oy = on.x, on.y
                            else:
                                continue
                        elif other.index >= 0 and other.steps:
                            oprev = self._lane_source_node(other)
                            if oprev in self.topology.nodes:
                                on = self.topology.nodes[oprev]
                                ox, oy = on.x, on.y
                            else:
                                continue
                            if ores.startswith('lane:'):
                                otgt = self._arc_endpoints.get((ores, oprev))
                                if otgt in self.topology.nodes:
                                    target = self.topology.nodes[otgt]
                                    if self.physical_feedback:
                                        elapsed = self.now - self._lane_started_s.get(other.id, self.now)
                                        frac = min(1.0, max(0.0, elapsed / max(1, other.steps[other.index].seconds)))
                                        ox = on.x + frac * (target.x - on.x)
                                        oy = on.y + frac * (target.y - on.y)
                                    oyaw = atan2(target.y - on.y, target.x - on.x)
                                    if self.physical_feedback:
                                        arc = self._traffic_arc_index[oprev, otgt, ores]
                                        ospeed = arc.length_m / other.steps[other.index].seconds
                                    else:
                                        ospeed = min(other.vehicle.speed_mps, 1.0)
                                    ovx, ovy = ospeed * cos(oyaw), ospeed * sin(oyaw)
                        else:
                            continue
                        d = dist((src_n.x, src_n.y), (ox, oy))
                        if self.physical_feedback:
                            # Retain all forward or closing obstacles within sensor range; skip only
                            # colocated idle berth mates or rear diverging vehicles already moving away.
                            if other.resource == agent.resource and other.job is None:
                                continue
                            if 1e-6 < d <= max_distance:
                                dx, dy = ox - src_n.x, oy - src_n.y
                                fwd = dx * cos(yaw) + dy * sin(yaw)
                                lat = abs(-dx * sin(yaw) + dy * cos(yaw))
                                # Relative closing speed along line-of-sight (>0 means approaching).
                                ego_vx, ego_vy = speed * cos(yaw), speed * sin(yaw)
                                closing = -((dx * (ovx - ego_vx) + dy * (ovy - ego_vy)) / d)
                                if fwd <= 1e-6 and closing <= 0.0:
                                    continue
                                ox_eff, oy_eff = ox, oy
                                ovx_eff, ovy_eff = ovx, ovy
                                if self.f2_disturbance_profile == 'perturbed':
                                    if 1.3 < fwd <= 6.5 and lat <= 1.2:
                                        shift = min(1.5, max(0.0, fwd - 1.35))
                                        ox_eff = ox - shift * cos(yaw)
                                        oy_eff = oy - shift * sin(yaw)
                                        ovx_eff, ovy_eff = 0.0, 0.0
                                obstacles.append(Circle(ox_eff, oy_eff, ovx_eff, ovy_eff, obs_r))
                        elif 1.2 < d <= max_distance:
                            obstacles.append(Circle(ox, oy, ovx, ovy, obs_r))
                    if self.physical_feedback and self._physical_hazards:
                        for h_start, h_end, h_circle in self._physical_hazards:
                            if h_start <= self.now < h_end and dist((src_n.x, src_n.y), (h_circle.x, h_circle.y)) <= max_distance:
                                obstacles.append(h_circle)
                    planar_state = {
                        'bounds': (-30.0, -30.0, max(320.0, w + 30.0), max(240.0, h + 30.0)),
                        'config': shield_config,
                        'pose': (src_n.x, src_n.y, yaw),
                        'velocity': (
                            speed * (1.15 if self.f2_disturbance_profile == 'perturbed' else 1.0),
                            0.0,
                        ),
                        'command': (speed, 0.0),
                        'obstacles': tuple(obstacles),
                    }
            expected_planar = None
            if planar_state is not None:
                expected_planar = {
                    'bounds': tuple(planar_state['bounds']),
                    'config': planar_state['config'],
                    'pose': tuple(planar_state['pose']),
                    'velocity': tuple(planar_state['velocity']),
                    'command': tuple(planar_state['command']),
                    'obstacles': tuple(planar_state.get('obstacles', ())),
                    'boxes': tuple(planar_state.get('boxes', ())),
                }
            audit = getattr(self._headway, '_audit', {})
            audit.pop('_last_decision', None)
            audit.pop('_last_native_evaluation', None)
            if self._planar_headway is not self._headway:
                self._planar_headway = self._headway
                self._supports_planar_cbf = self._accepts_planar_state(self._headway)
            physical_road = self.physical_feedback and road_motion
            if physical_road and not self._supports_planar_cbf:
                raise RuntimeError('Physical road motion requires a planar-capable headway policy')
            before = audit.get('native_calls', 0)
            if expected_planar is not None and self._supports_planar_cbf:
                allowed = self._headway.allows(agent.id, self.now, states, planar_state=dict(expected_planar))
            else:
                allowed = self._headway.allows(agent.id, self.now, states)
            decision = getattr(self._headway, 'last_decision', None)
            evaluated = audit.get('native_calls', 0) - before
            if physical_road:
                checked_state, native_decision = audit.pop('_last_native_evaluation', (None, None))
                if (evaluated != 1 or decision is None or allowed != decision.allowed
                        or decision is not native_decision or checked_state != expected_planar):
                    self.headway_violations += 1
                    raise RuntimeError(f'Physical road motion requires a fresh native planar decision for {step.resource}')
                self.cbf_evaluations += 1
            elif expected_planar is not None:
                self.cbf_evaluations += evaluated

            if not allowed and not (physical_road and decision.infeasible):
                self.headway_violations += 1
                raise AssertionError(f'Headway gate denied guarded entry to {step.resource}')
            if physical_road and (decision.infeasible or decision.intervened):
                rem = tuple(agent.steps[agent.index + 1:])
                eff_v = decision.filtered_v
                omega = decision.filtered_omega
                slowed = None
                if (not decision.infeasible and eff_v is not None and isfinite(eff_v) and eff_v > 1e-6
                        and omega is not None and isfinite(omega) and omega == 0.0):
                    slowed_s = max(step.seconds + 1, ceil(lane_len / eff_v))
                    v_exec = lane_len / slowed_s
                    recheck = HeadwayCBF(metric_shield=shield).evaluate(
                        agent.id, self.now, states, planar_state={**expected_planar, 'command': (v_exec, 0.0)},
                    )
                    self.cbf_recheck_evaluations += 1
                    if recheck.allowed and not recheck.intervened and not recheck.infeasible:
                        slowed = Step(step.resource, slowed_s, step.milestone)
                        try:
                            proceed_now, new_step, wait_added = self._cbf_rebook_tail(
                                agent, src_id, (slowed, *rem[1:]),
                            )
                        except RuntimeError:
                            slowed = None
                if slowed is None:
                    try:
                        proceed_now, new_step, wait_added = self._cbf_rebook_tail(agent, src_id, rem, min_hold_s=2)
                    except RuntimeError as error:
                        self.headway_violations += 1
                        self._cbf_unapplied_interventions += 1
                        self.event_log.append((self.now, 'CBFUnappliedViolation', agent.job.id, agent.id, step.resource))
                        raise AssertionError(f'Unapplied CBF safe-stop at {agent.resource} t={self.now}') from error
                    self._cbf_safe_stops += 1
                    self.event_log.append((self.now, 'CBFSafeStop', agent.job.id, agent.id, step.resource))
                    added = wait_added
                else:
                    self._cbf_speed_interventions += 1
                    self.event_log.append((self.now, 'CBFIntervention', agent.job.id, agent.id, step.resource, round(v_exec, 3)))
                    added = slowed.seconds - step.seconds + wait_added
                self._cbf_added_delay_s += added
                if self._traffic_audit:
                    self._traffic_observations.append((self.now, src_id, float(added)))
                    if self._meso:
                        self._meso.observe(self.now, step.resource, float(added))
                if not proceed_now:
                    return
                if slowed is None or new_step != slowed:
                    return self._begin_step(agent, new_step)
                step = new_step
            for state in states:
                if state.allow_following:
                    self._follow_active[state.resource].append((agent.id, state.direction, self.now))
                    self._follow_corridor_entries += 1
                    self._peak_follow_concurrency = max(self._peak_follow_concurrency, len(self._follow_active[state.resource]))
                else:
                    self._active_resources.setdefault(state.resource, set()).add(agent.id)
            self.event_log.append((self.now, 'MotionGrant', agent.job.id, agent.id, step.resource))
        if step.resource.startswith('lane:'):
            job = agent.job
            self._lane_travel_s[int(job.picked_s is not None and job.delivered_s is None)] += min(
                step.seconds, max(0., self.config.horizon_s - self.now))
            self._lane_started_s[agent.id] = self.now
            if self._fixed_layout_contract:
                self._fixed_layout_lane_use[step.resource] = self.now, agent.id
        if step.milestone == WAIT:
            agent.visited.discard(step.resource)
        super()._begin_step(agent, step)
        if self._smart_dispatch and step.milestone == WAIT:
            pocket = self._smart_dispatch.approaches.get(agent.id)
            if pocket and step.resource == node_resource(pocket[0]) and agent.job.id == pocket[1]:
                self._smart_dispatch.approaches.pop(agent.id)
                self._smart_dispatch.register(agent, pocket[0], self.now + step.seconds)
                self.dirty = True

    def _exit(self, agent):
        if agent.index >= 0 and agent.steps and agent.steps[agent.index].seconds:
            for resource, _ in self.calendar.resources(agent.resource):
                if resource in self._follow_meta:
                    entries = self._follow_active.get(resource, [])
                    idx = next((i for i, (aid, _, _) in enumerate(entries) if aid == agent.id), None)
                    if idx is None:
                        raise RuntimeError(f'Missing follow occupancy for {agent.id} on {resource}')
                    entries.pop(idx)
                    if not entries:
                        self._follow_active.pop(resource, None)
                    self._entry_history[resource] = self.now, agent.id
                else:
                    occ = self._active_resources.get(resource)
                    if not occ or agent.id not in occ:
                        raise RuntimeError(f'Missing active occupancy for {agent.id} on {resource}')
                    occ.remove(agent.id)
                    if not occ:
                        self._active_resources.pop(resource, None)
                    self._entry_history[resource] = self.now, agent.id
        super()._exit(agent)

    def _create_job(self, component, origin, destination, phase, wagon=None):
        super()._create_job(component, origin, destination, phase, wagon)
        if wagon is not None and self.integrated_config.class_enabled:
            self.jobs[-1].due_s = self._wagon_due(wagon)
        if wagon is not None and self._on_subline_event is not None:
            self._on_subline_event('transport_released', self.jobs[-1], wagon, None, None, self.now)
        # Strictly exogenous demand ingress only (exclude internal returns, nested returns, ASRS, and saturated refills).
        if (phase in {'outbound', 'background', 'urgent'}
                and self._traffic_treatment is not None
                and getattr(self._traffic_treatment, 'sgm_memir', None) is not None):
            self._traffic_treatment.sgm_memir.observe_release(self.now, origin)

    def _complete_delivery(self, agent, job):
        agent.visited.clear()
        agent.repeated = False
        job.delivered_s = self.now
        if self._dynamic_recovery is not None:
            self._dynamic_recovery.on_delivery(self, job)
        if job.phase.startswith('asrs_'):
            if self._on_asrs_event is not None:
                self._on_asrs_event('delivered', job, agent, self._asrs_job_meta.get(job.id, {}), self.now)
            return
        if job.wagon is not None:
            wagon = self.wagons[job.wagon]
            if job.phase in {'outbound', 'nested_outbound', 'return', 'nested_return'}:
                canonical = ('bogie' if job.phase == 'nested_return' else
                             'assembly' if job.phase == 'return' else PIN_GROUP.get(job.component, job.component))
                key = job.wagon, canonical
                self._station_pins.setdefault(key, job.destination)
                if job.destination != self._station_pins[key]:
                    raise ValueError('Delivery destination differs from committed station')
                self._online_station_assignments[key] = job.destination
            if self._couple_wheelset_line and job.component == 'wheelset' and job.phase in {'outbound', 'nested_outbound'}:
                branch = wagon.branches['wheelset']
                branch.outbound_arrival_s = self.now
                branch.service_start_s = self.now
                self._coupled_wheelsets[wagon.spec.id] = (wagon, job.destination, self.now)
                if self._core_sched_joint and self._core_sched_joint.config.enable_slack_station_v2:
                    self._joint_station_entered[job.wagon, 'wheelset'] = self.now
                if self._on_wheelset_outbound_delivered is not None:
                    self._on_wheelset_outbound_delivered(wagon, job, agent, self.now)
            elif job.phase == 'outbound' and job.component == 'bogie' and self.process_topology_mode == 'nested_blocks':
                wagon.branches['bogie'].outbound_arrival_s = self.now
                self._enqueue_process(wagon, 'bogie_disassemble', facility=job.destination)
            elif job.phase in {'outbound', 'nested_outbound'}:
                wagon.branches[job.component].outbound_arrival_s = self.now
                self._enqueue_process(wagon, job.component, facility=job.destination)
            elif job.phase == 'nested_return' and job.component == 'wheelset':
                wagon.branches['wheelset'].returned_s = self.now
                self._nested_wheelset_returned.add(wagon.spec.id)
                done = self._bogie_phase_done.setdefault(wagon.spec.id, set())
                done.add('wheelset_returned')
                if 'core_done' in done:
                    self._enqueue_process(wagon, 'bogie_reassemble', facility=job.destination)
            else:
                wagon.branches[job.component].returned_s = self.now
                if wagon.joined_s() is not None:
                    self._enqueue_process(wagon, 'assembly', facility=job.destination)

    def _finish_step(self, agent, step):
        if (self._r3 is not None and step is not None
                and self._frozen_carrier_steps.get(agent.id) is not step):
            self._r3.record_completed_step(agent, step, engine=self)
        if step is not None and self._frozen_carrier_steps.get(agent.id) is step:
            # R2 P0.4: stale superclass callback for a carrier frozen at its pose.
            return
        if self._smart_dispatch and step.milestone == WAIT:
            if not agent.steps or agent.index < 0 or agent.steps[agent.index] is not step:
                return  # obsolete dwell expiry after accepting a chain
            self._smart_dispatch.evict(agent)
        if step.milestone:
            self.event_log.append((self.now, step.milestone, agent.job.id, agent.id))
            job = agent.job
            if step.milestone == 'picked':
                self._custody_pickup_receipts.add(job.id)
            if job.phase.startswith('asrs_') and step.milestone in {'picked', 'delivered'}:
                if step.milestone == 'picked':
                    job.picked_s = self.now
                if self._on_asrs_event is not None:
                    self._on_asrs_event(step.milestone, job, agent, self._asrs_job_meta.get(job.id, {}), self.now)
                if step.milestone == 'delivered':
                    job.delivered_s = self.now
                    agent.visited.clear()
                    agent.repeated = False
                    if not self.dispatch_chaining:
                        self._guarded_next(agent)
                        return
            if (self._couple_wheelset_line and job.component == 'wheelset' and job.wagon is not None
                    and step.milestone in {'picked', 'delivered'} and self._on_wheelset_transport_event is not None):
                self._on_wheelset_transport_event(step.milestone, job, agent, self.now)
            if job.wagon is not None and step.milestone in {'picked', 'delivered'} and self._on_subline_event is not None:
                self._on_subline_event(f'transport_{step.milestone}', job, agent, None, None, self.now)
            if step.milestone == 'delivered' and job.id in self._material_priority_jobs:
                self._material_priority_jobs.remove(job.id)
                self._pdg.counts['escapes'] += 1
                self._pdg.counts['material_inheritance_completions'] += 1
            if step.milestone == 'delivered' and self.dispatch_chaining:
                if not job.phase.startswith('asrs_'):
                    self._complete_delivery(agent, job)
                if self._smart_dispatch or self._convoy:
                    if self._try_guarded_chain(agent, job.destination):
                        return
                    if self._smart_dispatch and self._hold_fixed_layout_dwell(agent, job.destination):
                        return
                    self._guarded_next(agent)
                    return
                candidates = sorted(
                    (c for c in self.pending.values()
                     if agent.vehicle.permits(c.component, c.payload)
                     and self._route(agent, c, start_node=job.destination) is not None),
                    key=lambda c: (0 if c.origin == job.destination else 1, c.released_s, c.due_s, c.id),
                )
                if self.hj_coopt is not None:
                    candidates = self.hj_coopt.chain_candidates(self, agent, candidates)
                if agent.id in self._fleet_unavailable:
                    candidates = ()
                if candidates:
                    saved = self.calendar.release_tail(str(job.id), int(ceil(self.now)))
                    for cand in candidates[:8]:
                        new_steps = self._route(agent, cand, start_node=job.destination,
                                                home=self._berth_pending.get(agent.id))
                        epoch = self.calendar.epoch
                        depart, conflict, claims = self._plan_contiguous(
                            new_steps, self.now, str(cand.id), start_node=job.destination, footprint=agent.vehicle.footprint,
                            **({'latest_departure': self.now} if self.traffic_planner_mode != T0 else {}),
                        )
                        if depart != self.now:
                            continue
                        selected = TourProposal(new_steps, depart, conflict, claims)
                        if self._dispatch_withheld(agent, cand):
                            break
                        try:
                            self._commit_trajectory(agent, cand, selected,
                                                    epoch, start_node=job.destination)
                        except TrajectoryRejected:
                            continue
                        self._exit(agent)
                        self._install_assignment(agent, cand, selected, start_node=job.destination)
                        self._chained_dispatches += 1
                        self.event_log.append((self.now, 'chained_dispatch', job.id, cand.id, agent.id))
                        if cand.phase.startswith('asrs_') and self._on_asrs_event is not None:
                            self._on_asrs_event('assigned', cand, agent, self._asrs_job_meta.get(cand.id, {}), self.now)
                        if (self._couple_wheelset_line and cand.component == 'wheelset' and cand.wagon is not None
                                and self._on_wheelset_transport_event is not None):
                            self._on_wheelset_transport_event('assigned', cand, agent, self.now)
                        if cand.wagon is not None and self._on_subline_event is not None:
                            self._on_subline_event('transport_assigned', cand, agent, None, None, self.now)
                        self.guarded_moves.append(agent)
                        return
                    self.calendar.restore_tail(str(job.id), saved)
                self._guarded_next(agent)
                return
            if (not self.dispatch_chaining and step.milestone == 'delivered' and job.wagon is not None
                    and ((self._couple_wheelset_line and job.component == 'wheelset' and job.phase in {'outbound', 'nested_outbound'})
                         or self.process_topology_mode == 'nested_blocks')):
                self._complete_delivery(agent, job)
                self._guarded_next(agent)
                return
        super()._finish_step(agent, step)

    def _convoy_admit(self, agent, job, plan, source, *, retry_dispatch=True):
        convoy = self._convoy
        gate = convoy.gate(plan.steps, source)
        allowed = convoy.admit(gate, plan.steps, source, self.calendar, self.now, plan.depart_s,
                               job.id, agent.vehicle.footprint, self.occupants, agent.id, ready=ceil(self.now))
        if not allowed and retry_dispatch:
            retry = min(self.config.horizon_s, ceil(self.now) + 15)
            if retry > self.now and retry not in self._escrow_retry_at:
                self._escrow_retry_at.add(retry)
                self._at(retry, self._retry_escrow_dispatch)
        return allowed

    def _mix_chain_proposal(self, agent, job, steps, source, home, return_tail, home_ready):
        """Compare an executable dock continuation to the same job via the committed home berth."""
        owner = str(job.id)
        depart, conflict, claims = self._plan_contiguous(
            steps, self.now, owner, start_node=source, footprint=agent.vehicle.footprint,
            latest_departure=self.now)
        if claims is None and self.now == ceil(self.now):
            self._traffic_counts['mix_chain_sipp_probes'] += 1
            result = self._plan_sipp_tail(owner, source, steps, ceil(self.now), agent.vehicle.footprint,
                                          max_expansions=240)
            if result is not None:
                _, steps, claims = result
                depart = ceil(self.now)
        if claims is None or depart != self.now:
            return None
        selected = TourProposal(steps, depart, conflict, claims)
        if not self._smart_dispatch.saves_home_roundtrip(self, agent, job, selected, home, return_tail, home_ready):
            self._traffic_counts['mix_chain_savings_rejections'] += 1
            return None
        return selected

    def _try_guarded_chain(self, agent, source, *, from_dwell=False):
        if agent.id in self._fleet_unavailable or agent.id in self._joint_guidance.paused_carriers:
            return False
        job, smart, convoy = agent.job, self._smart_dispatch, self._convoy
        home = self._berth_pending.get(agent.id, agent.home)
        candidates = [(c, steps) for c in self.pending.values() if agent.vehicle.permits(c.component, c.payload)
                      and (steps := self._route(agent, c, start_node=source, home=home)) is not None]
        if not candidates:
            return False
        if self._mix_guarded_chaining:
            deficits = HJCoOpt.mix_deficits(self, [c for c, _ in candidates])
            if max(deficits.values()) > 0.:
                balanced = [(c, steps) for c, steps in candidates if deficits[c.id] > 0.]
                self._traffic_counts['mix_chain_balance_rejections'] += len(candidates) - len(balanced)
                candidates = balanced
            return_tail = agent.steps[agent.index + 1:]
            tail_start = smart.dwells[agent.id][1] if from_dwell else self.now
            home_ready = tail_start + sum(step.seconds for step in return_tail)
        scores = {}
        earliest = min((c.due_s for c, _ in candidates if c.wagon is not None and isfinite(c.due_s)), default=0.)

        def rank(row):
            cand, steps = row
            gate = convoy.gate(steps, source) if convoy else None
            wave = convoy.preference(gate, self.calendar, self.now, agent.vehicle.footprint,
                                     self.occupants, agent.id) if convoy else 0.
            if smart:
                score = smart.chain_score(self, agent, cand, source, home, earliest, scores)
                if self._traffic_feedback and not self.wagons:
                    score -= self.hj_coopt.urgency(self, cand)
                return score + wave, cand.due_s, cand.released_s, cand.id
            return (cand.origin != source), cand.released_s + wave, cand.due_s, cand.id

        candidates.sort(key=rank)
        owner, cut = str(job.id), ceil(self.now)
        if smart:
            saved = self.calendar.release_future(owner, cut, trim_node=node_resource(source) if from_dwell else None)
        else:
            saved = self.calendar.release_tail(owner, cut)
        installed = False
        try:
            for cand, steps in candidates[:8]:
                epoch = self.calendar.epoch
                if self._mix_guarded_chaining:
                    selected = self._mix_chain_proposal(agent, cand, steps, source, home, return_tail, home_ready)
                    if selected is None:
                        continue
                else:
                    depart, conflict, claims = self._plan_contiguous(
                        steps, self.now, str(cand.id), start_node=source, footprint=agent.vehicle.footprint,
                        latest_departure=self.now)
                    selected = TourProposal(steps, depart, conflict, claims)
                if convoy and selected.claims is not None and not self._convoy_admit(
                        agent, cand, selected, source, retry_dispatch=False):
                    continue
                if selected.claims is None or selected.depart_s != self.now:
                    continue
                if self._dispatch_withheld(agent, cand):
                    return False
                try:
                    self._commit_trajectory(agent, cand, selected, epoch, start_node=source)
                except TrajectoryRejected:
                    continue
                installed = True
                self._exit(agent)
                self._install_assignment(agent, cand, selected, start_node=source)
                if smart:
                    smart.chained(self, agent, source, cand)
                if convoy:
                    convoy.committed(convoy.gate(steps, source), selected, self.calendar,
                                     now=self.now, source=source, jid=cand.id)
                    convoy.forget(self.pending)
                self._chained_dispatches += 1
                if self._mix_guarded_chaining:
                    self._traffic_counts['mix_chain_verified'] += 1
                    self._traffic_counts['mix_chain_retimed'] += any(step.milestone == WAIT for step in selected.steps)
                self.event_log.append((self.now, 'chained_dispatch', job.id, cand.id, agent.id))
                self._notify_assignment(agent, cand)
                if from_dwell:
                    self._at(self.now, self._begin_step, agent, selected.steps[0])
                else:
                    self.guarded_moves.append(agent)
                return True
        finally:
            if not installed:
                self.calendar.restore_tail(owner, saved)
        return False

    def _hold_fixed_layout_dwell(self, agent, node):
        smart = self._smart_dispatch
        if self._forecasting or self.now != ceil(self.now) or agent.id in self._fleet_unavailable:
            return False
        home = self._berth_pending.get(agent.id, agent.home)
        cache = {}
        back, _, locks = smart.empty_leg(self, agent, node, home, cache)
        candidates = []
        for pocket in smart.safe_nodes:
            if not smart.eligible_dwell(self, agent, pocket):
                continue
            distance, _, crossings = smart.empty_leg(self, agent, node, pocket, cache)
            if isfinite(distance) and (crossings < locks or distance < back):
                candidates.append((crossings, distance, pocket))
        if not candidates:
            return False
        owner, now = str(agent.job.id), ceil(self.now)
        saved = self.calendar.release_future(owner, now)
        installed = False
        try:
            for _, _, pocket in sorted(candidates):
                vehicle = agent.vehicle
                inbound = self.router.path(vehicle, node, pocket)
                outbound = self.router.path(vehicle, pocket, home)
                if inbound is None or not outbound:
                    continue
                approach = tuple(s for arc in inbound for s in
                                 (Step(arc.resource, self.router.arc_time(vehicle, arc)),
                                  Step(node_resource(arc.target), 1)))
                escape = tuple(s for arc in outbound for s in (
                    Step(arc.resource, self.router.arc_time(vehicle, arc)),
                    Step(node_resource(arc.target), 0, 'home') if arc.target == home else
                    Step(node_resource(arc.target), 1)))
                tail = (Step(node_resource(pocket), 5, WAIT), *escape)
                steps = (*approach, *tail)
                epoch = self.calendar.epoch
                depart, _, claims = self._plan_contiguous(steps, now, owner, start_node=node,
                                                           latest_departure=now, footprint=vehicle.footprint)
                if claims is None or depart != now:
                    continue
                # Verify pocket as an endpoint, not a traffic through-node.
                options = dict(owner=owner, ready=now, vehicle=vehicle, planned_epoch=epoch, router=self.router,
                               arc_index=self._traffic_arc_index)
                try:
                    if approach:
                        verify_guarded_trajectory(self.calendar, self.topology, approach, depart=now,
                                                  start_node=node, end_node=pocket, **options)
                    verify_guarded_trajectory(self.calendar, self.topology, tail,
                                              depart=now + sum(s.seconds for s in approach),
                                              start_node=pocket, end_node=home, **options)
                except TrajectoryRejected:
                    continue
                self.calendar.commit(claims)
                installed = True
                smart.approaches[agent.id] = pocket, agent.job.id
                agent.steps = (*agent.steps[:agent.index + 1], *steps)
                self._guarded_next(agent)
                return True
        finally:
            if not installed:
                self.calendar.restore_tail(owner, saved)
        return False

    @property
    def smart_chaining_audit(self):
        return self._smart_dispatch.audit() if self._smart_dispatch else {}

    @property
    def exclusive_violations(self):
        return self.calendar.exclusive_violations

    @property
    def convoy_audit(self):
        return dict(self._convoy.audit(), exclusive_violations=self.calendar.exclusive_violations) if self._convoy else {}

    @property
    def traffic_org_a1_audit(self):
        return self._traffic_organization.telemetry() if self._traffic_organization else {}

    @staticmethod
    def _accepts_planar_state(headway):
        if isinstance(headway, HeadwayCBF) and type(headway).allows is HeadwayCBF.allows:
            return True
        try:
            return any(p.kind == Parameter.VAR_KEYWORD or (p.name == 'planar_state' and p.kind in {
                Parameter.KEYWORD_ONLY, Parameter.POSITIONAL_OR_KEYWORD})
                for p in signature(headway.allows).parameters.values())
        except (AttributeError, TypeError, ValueError):
            return False

    def _serial_hold_or_rework_s(self, wagon, stage: str, *, nominal=False):
        short = self.config.horizon_s < 7200
        if self.integrated_config.class_enabled and (stage in NESTED_WORK_S
                or self.integrated_config.enable_all_subline_rework
                or stage in (self.integrated_config.rework_probability_override or {})):
            return 0. if nominal else self._observable_rework_s(wagon.spec.id, stage)
        return self._legacy_serial_hold_s(wagon.spec.id, stage, self.config.seed, short)

    def _observable_rework_s(self, wagon_id, component):
        key = wagon_id, component
        extra = rework_seconds(component, self.config.horizon_s < 7200, self._coupled_wheelset_work_s is not None,
                               config=self.integrated_config)
        if self._causal_rework and (key not in self._rework_revealed or key in self._forecast_unrevealed_rework):
            return extra * rework_probability(self._repair_classes[wagon_id], component, self.integrated_config)
        return extra if self.has_class_rework(wagon_id, component) else 0.

    def reveal_rework(self, wagon_id, component):
        self._rework_revealed.add((wagon_id, component))
        if self._dynamic_recovery is not None:
            self._dynamic_recovery.on_rework_entry(self, wagon_id, component)

    def has_class_rework(self, wagon_id, component):
        key = wagon_id, component
        return (self.integrated_config.class_enabled
                and (not self._causal_rework or key in self._rework_revealed)
                and self._rework.get(key, False))

    def wheelset_device_time(self, wagon_id, nominal_s, *, magnetic=False):
        profile = self._repair_classes[wagon_id]
        scale = self.machine_work_scale
        if self.process_topology_mode == 'nested_blocks' and self._coupled_wheelset_work_s:
            nominal_s *= 1 + NESTED_WORK_S['wheelset'] / self._coupled_wheelset_work_s
        work = nominal_s * stage_multiplier(profile, 'wheelset')
        if magnetic:
            work += self._observable_rework_s(wagon_id, 'wheelset')
        return work * scale

    def _legacy_serial_hold_s(self, wagon_id, stage, seed, short):
        if stage not in BRANCHES:
            return 0
        serial_sublines, _ = subline_kitting_policy(self.kitting_mode)
        if stage not in serial_sublines:
            return 0
        idx = BRANCHES.index(stage)
        token = wagon_id * 31 + idx * 17 + seed
        if token % 8 == 0:
            return (90 if short else 420) if stage == 'wheelset' else (60 if short else 300)
        if stage in ('coupler', 'brake_valve') and ((wagon_id * 13 + idx * 7 + seed) % 5 == 0):
            return 45 if short else 180
        return 0

    def _duration(self, wagon, stage, *, nominal=False):
        if self.integrated_config.class_enabled:
            branch = 'bogie' if stage in BOGIE_BLOCKS else stage
            if branch in BRANCHES:
                base = wagon.spec.service_s[BRANCHES.index(branch)]
                if branch == 'wheelset' and self._coupled_wheelset_work_s is not None:
                    base = self._coupled_wheelset_work_s
                if self.process_topology_mode == 'nested_blocks':
                    base += NESTED_WORK_S.get(branch, 0.)
            else:
                base = getattr(wagon.spec, stage + '_s')
            work = (base * stage_multiplier(self._repair_classes[wagon.spec.id], branch)
                    + self._serial_hold_or_rework_s(wagon, branch, nominal=nominal)) * self.machine_work_scale
            if stage in BOGIE_BLOCKS:
                work *= BOGIE_FRACTIONS[BOGIE_BLOCKS.index(stage)]
            return work
        if stage in {'bogie_disassemble', 'bogie_core', 'bogie_reassemble'}:
            total = (wagon.spec.service_s[BRANCHES.index('bogie')]
                     + self._serial_hold_or_rework_s(wagon, 'bogie', nominal=nominal))
            dis = max(120, round(0.30 * total))
            core = max(120, round(0.30 * total))
            if stage == 'bogie_disassemble':
                return dis
            if stage == 'bogie_core':
                return core
            return max(180, total - dis - core)
        if stage in BRANCHES:
            base = wagon.spec.service_s[BRANCHES.index(stage)]
            if stage == 'wheelset' and self._coupled_wheelset_work_s is not None:
                base = self._coupled_wheelset_work_s
            return base + self._serial_hold_or_rework_s(wagon, stage, nominal=nominal)
        return getattr(wagon.spec, stage + '_s')

    def _dag_durations(self, wagon):
        durations = {stage: self._duration(wagon, stage) for stage in STAGES}
        for branch in BRANCHES:
            durations[f'{branch}.service'] = durations.pop(branch)
            for phase, origin, target in (('outbound', 'disassembly', branch), ('return', branch, 'assembly')):
                a, b = self._wagon_facility(origin, wagon), self._wagon_facility(target, wagon)
                options = [distance + 2 * c.dock_s for c in self._planning_classes
                           if c.permits(branch, PAYLOAD_UNITS[branch])
                           and (distance := self.router.distance(c, a, b)) is not None]
                durations[f'{branch}.{phase}'] = min(options, default=float('inf'))
        return durations

    def _carrier_view(self, agent):
        """Publish the occupied node or the endpoints of the active road segment."""
        node_id = agent.resource.removeprefix('node:')
        view = dict(id=f'rf-agv-{agent.id}', vehicle_class=agent.vehicle.name, resource=agent.resource,
                    transport_id=agent.job.id if agent.job else None)
        if agent.resource.startswith('node:'):
            node = self.topology.nodes[node_id]
            return dict(view, node_id=node.id, xy=(node.x, node.y))
        previous = self._lane_source_node(agent)
        target = self._arc_endpoints[agent.resource, previous]
        return dict(view, source_node_id=previous, target_node_id=target)

    def _v400_joint_audit(self):
        audit = self._core_sched_joint.audit()
        if self._v400_enabled:
            audit.pop('max_search_ms', None)
            audit['m4_telemetry'].pop('eval_latencies_ms', None)
        return audit

    def research_kpis(self):
        """Committed finite-horizon outcomes; unfinished offered wagons remain in scope."""
        arrivals = {i: t for i, t in self._exogenous_arrivals.items() if t <= self.now}
        started = [w for w in self.wagons.values() if w.disassembly_start_s is not None]
        disassembly_turns = [w.completed_s - w.disassembly_start_s for w in started if w.completed_s is not None]
        completions = {i: w.completed_s for i, w in self.wagons.items() if w.completed_s is not None}
        return dict(
            within_3h_from_disassembly_ratio=(sum(t <= TURNAROUND_TARGET_S for t in disassembly_turns) / len(started)
                                               if started else None),
            mean_turnaround_from_disassembly_s=(sum(disassembly_turns) / len(disassembly_turns)
                                                if disassembly_turns else None),
            within_3h_from_arrival_ratio=(sum(i in completions and completions[i] - t <= TURNAROUND_TARGET_S
                                              for i, t in arrivals.items()) / len(arrivals) if arrivals else None),
            restricted_turnaround_from_arrival_s=(sum(completions.get(i, self.now) - t for i, t in arrivals.items())
                                                  / len(arrivals) if arrivals else None),
            active_concurrent_agvs=self.moving, peak_concurrent_agvs=self.peak_moving,
            effective_transport_ratio=(self.lane_agv_seconds / (len(self.agents) * self.now) if self.now else 0.0),
            commitment_audit=self.commitment_guard.snapshot(),
            event_time_accounting=self.event_time_accounting(),
            **({'online_crc_lns_audit': self.online_crc_lns_audit} if self._online_crc_lns is not None else {}),
            **({'core_sched_joint_audit': self._v400_joint_audit()} if self._core_sched_joint is not None else {}),
            **({'dynamic_recovery_audit': self.dynamic_recovery_audit} if self._dynamic_recovery is not None else {}),
            **({'smart_chaining_audit': self.smart_chaining_audit} if self._smart_dispatch else {}),
            **({'convoy_audit': self.convoy_audit} if self._convoy else {}),
            **({'traffic_org_a1_audit': self.traffic_org_a1_audit} if self._traffic_organization else {}),
            pdg_audit=self._pdg.snapshot(),
            cvcr_audit=self._cvcr.telemetry() if self._cvcr else None,
        )

    def snapshot(self):
        """Build a detached immutable observation of the current engine frontier."""
        self._refresh_bottleneck_predictor()
        now = self.now
        stations = []
        slack = []
        snapshot_intervals = list(self.process_intervals)
        for wagon, facility, start_s in self._coupled_wheelsets.values():
            snapshot_intervals.append((wagon.spec.id, 'wheelset', facility, start_s,
                                       max(now + 60.0, start_s + self._duration(wagon, 'wheelset'))))
        pipeline_live = []
        for (stage, bay), state in self._pipelines.items():
            for item in state['positions']:
                if item is not None:
                    pipeline_live.append((item['wagon'].spec.id, stage, bay, item['entry_s'], now))
        active = {}
        active_wagons = defaultdict(list)
        for wid, stage, bay, start, end in snapshot_intervals:
            if start <= now < end:
                active[stage, bay] = max(active.get((stage, bay), now), end)
                active_wagons[stage, bay].append(wid)
        for (stage, bay), state in self._pipelines.items():
            for item in state['positions']:
                if item is not None:
                    active_wagons[stage, bay].append(item['wagon'].spec.id)
                    active[stage, bay] = max(active.get((stage, bay), now), item['finish_s'])
        paths = {w.spec.id: self._dag_durations(w) for w in self.wagons.values() if w.spec.release_s <= now}
        critical = {w: critical_path(KITTING_PREDECESSORS, d) for w, d in paths.items()
                    if all(isfinite(value) for value in d.values())}
        for stage in STAGES:
            blocks = BOGIE_BLOCKS if stage == 'bogie' and self.process_topology_mode == 'nested_blocks' else (stage,)
            for bay in self.topology.facilities[stage]:
                queue = [w for block in blocks for w in self.facility_queues.get((block, bay), ())]
                busy_until = max((active[block, bay] for block in blocks if (block, bay) in active), default=None)
                stations.append(dict(id=bay, stage=stage, queue=tuple(w.spec.id for w in queue),
                                     busy_until_s=busy_until,
                                     active_wagons=tuple(sorted({wid for block in blocks for wid in active_wagons[block, bay]})),
                                     slot_capacity=self._bay_capacity_for(stage, bay)))
                for block in blocks:
                    queued = 0
                    for wagon in self.facility_queues.get((block, bay), ()):
                        durations = paths[wagon.spec.id]
                        if stage == 'disassembly':
                            downstream = critical[wagon.spec.id].lower_bound_s - durations[stage] if wagon.spec.id in critical else None
                        elif stage == 'assembly':
                            downstream = 0
                        else:
                            downstream = durations[f'{stage}.return'] + durations['assembly']
                        work = self._duration(wagon, block)
                        if downstream is not None and isfinite(downstream):
                            slack.append(wagon_slack(self.shift_calendar, str(wagon.spec.id), block,
                                                    due_s=self._wagon_due(wagon), arrival_s=now,
                                                    bays=(BayQueue(bay, active.get((block, bay), now), queued),),
                                                    service_s=work, downstream_s=downstream, now_s=now))
                        queued += work
        delivered = {branch: sum(job.component == branch and job.delivered_s is not None for job in self.jobs)
                     for branch in BRANCHES}
        # Coupled wheelset intervals include WholeLine queue/transport dwell, not RF
        # service. Nested bogie stages own separate slot pools at each bogie facility.
        shift_stages = set(STAGES)
        if self._couple_wheelset_line:
            shift_stages.remove('wheelset')
        if self.process_topology_mode == 'nested_blocks':
            shift_stages.remove('bogie')
            shift_stages.update(BOGIE_BLOCKS)
        shift = calendar_kpis(self.wagons.values(), self.shift_calendar, 0, now,
                              busy_intervals=((max(0.0, a), min(now, b))
                                              for _, stage, _, a, b in self.process_intervals + pipeline_live
                                              if stage in shift_stages and max(0.0, a) < min(now, b)),
                              capacity=sum(self._bay_capacity_for(st, bay) for st in shift_stages
                                           for bay in self.topology.facilities[PIN_GROUP.get(st, st)]))
        unfinished = [job.id for job in self.pending.values()
                      if not any(self._cost(agent, job, {}) is not None for agent in self.agents)]
        waits = sorted(self._guard_waits_s)
        if waits:
            p50 = waits[len(waits) // 2]
            p95 = waits[min(len(waits) - 1, int(0.95 * (len(waits) - 1)))]
            wmax = waits[-1]
        else:
            p50 = p95 = wmax = 0.0
        deta_audit = (
            self._dispatch_policy.audit_summary(now, self.pending.values())
            if hasattr(self._dispatch_policy, 'audit_summary') else None
        )
        traffic_audit = dict(
            traffic_mode=self.traffic_mode,
            kitting_mode=self.kitting_mode,
            enforce_clearance=self.enforce_clearance,
            conflict_lock_mode=self.conflict_lock_mode,
            bay_capacity_mode=self.bay_capacity_mode,
            fleet_model=self.fleet_model,
            dispatch_chaining=self.dispatch_chaining,
            chained_dispatches=self._chained_dispatches,
            admission_control_mode=self.admission_control_mode,
            admission_deferred=self._admission_deferred,
            physical_feedback=self.physical_feedback,
            process_topology_mode=self.process_topology_mode,
            wms_inventory_mode=self.wms_inventory_mode,
            asrs_physical_dispatch=self.asrs_physical_dispatch,
            f2_disturbance_profile=self.f2_disturbance_profile,
            release_policy=self.release_policy,
            wip_cap=self.wip_cap,
            material_holds_active=len(self._material_held_wagons),
            background_asrs_audit={
                'deferred_polls': self._bg_asrs_deferred_count,
                'pending_bg_asrs': sum(
                    1 for j in self.pending.values() if j.phase in {'asrs_consumable', 'asrs_fixture_return'}
                ),
            },
            **(dict(cbf_evaluations=self.cbf_evaluations,
                    cbf_recheck_evaluations=self.cbf_recheck_evaluations,
                    eligible_planar_motion_steps=self.eligible_planar_motion_steps) if self.physical_feedback else {}),
            cbf_added_delay_s=self._cbf_added_delay_s,
            cbf_safe_stops=self._cbf_safe_stops,
            cbf_speed_interventions=self._cbf_speed_interventions,
            servo_dock_audit=dict(calls=self._servo_dock_calls, approach_steps=self._servo_dock_steps),
            guard_wait_s_p50=p50,
            guard_wait_s_p95=p95,
            guard_wait_s_max=wmax,
            guard_delayed_count=self.guard_delayed,
            follow_corridor_entries=self._follow_corridor_entries,
            peak_follow_concurrency=self._peak_follow_concurrency,
            headway_corridor_count=self._headway_corridor_count,
            exclusive_lock_count=self._exclusive_lock_count,
            exclusive_violations=self.exclusive_violations, authority_scope=self.authority_scope,
            clearance_audit=dict(self._clearance_audit, stalled_route_count=len(unfinished)),
            parking_capacity_audit=self._parking_audit,
            deta_audit=deta_audit,
            det_audit=(dict(deta_audit, admission_control_mode=self.admission_control_mode,
                            admission_deferred=self._admission_deferred) if deta_audit is not None else None),
            ca_sg_ladp_audit=(
                self._rolling_policy.audit_summary()
                if hasattr(self._rolling_policy, 'audit_summary') else None
            ),
            headway_cbf_audit=(
                self._headway.audit_summary()
                if hasattr(self._headway, 'audit_summary') else None
            ),
            sgm_memir_diagnostics=(
                self._traffic_treatment.sgm_memir.diagnostics()
                if self._traffic_treatment is not None and getattr(self._traffic_treatment, 'sgm_memir', None) is not None
                else None
            ),
        )
        return freeze(dict(
            sim_time_s=now, next_event_s=self.next_event_s, fleet_size=len(self.agents),
            bottleneck_forecast=(
                self._bottleneck_predictor.predict().to_dict()
                if self._bottleneck_predictor is not None else {}
            ),
            safety=dict(conflicting_occupancy=self.collisions, headway_violations=self.headway_violations,
                        **({'exclusive_violations': self.exclusive_violations} if self._fixed_layout_contract else {})),
            liveness=dict(unresolved_internal_deadlocks=len(self.monitor.closed),
                          stalled_routes=unfinished, pending_transports=len(self.pending),
                          active_tours=len(self.agents) - len(self.idle)),
            traffic_audit=traffic_audit, **self.research_kpis(),
            lines=tuple(dict(id=branch, delivered=delivered[branch],
                             queued=sum(j.component == branch for j in self.pending.values())) for branch in BRANCHES),
            carriers=tuple(self._carrier_view(a) for a in self.agents),
            **({'v400_metrics': dict(self._v400_metrics),
                'v400_flags': self.v400_flags.as_record()} if self._v400_enabled else {}),

            stations=stations, wagons=[dict(asdict(w), admitted_s=self._wagon_admitted_s.get(w.spec.id, w.spec.release_s))
                                       for w in self.wagons.values() if w.spec.release_s <= now],
            transports=[dict(asdict(j), granted_s=self.job_granted_s.get(j.id),
                             departed_s=self.tour_departures.get(j.id),
                             returned_home_s=self.tour_returns.get(j.id)) for j in self.jobs],
            process_intervals=snapshot_intervals, events=self.event_log,
            reservations={key: [e for e in values if e[1] > now] for key, values in self.calendar.bookings.items()
                          if any(e[1] > now for e in values)},
            shift=asdict(shift), shift_calendar=asdict(self.shift_calendar),
            critical_paths={str(key): asdict(value) for key, value in critical.items()},
            queue_slack=[asdict(s) for s in slack],
            minimum_slack=asdict(min(slack, key=lambda s: (s.slack_s, s.wagon_id, s.station_id))) if slack else None,
        ))
