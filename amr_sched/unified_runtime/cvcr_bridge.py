"""Live CVCR: immutable observation and isolated, reservation-exact counterfactuals."""
import json
from collections import Counter, namedtuple
from copy import copy, deepcopy
from dataclasses import dataclass, fields, replace
from functools import partial
from hashlib import sha256
from heapq import heapify
from itertools import count
from math import ceil
from threading import Lock, RLock
from time import perf_counter
from types import MappingProxyType

from amr_sched.cvcr.commitment import TIER_EXECUTING_HARD, TIER_IRREVOCABLE
from amr_sched.cvcr.evaluator import ReservationSequenceDiff
from amr_sched.cvcr.snapshot import (
    NativeSnapshot,
    OperationSnapshot,
    ReservationSnapshot,
    RobotSnapshot,
    TaskSnapshot,
)
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES, STAGES

_Operation = namedtuple('_Operation', [f.name for f in fields(OperationSnapshot)])


@dataclass(frozen=True)
class UnifiedJointProposal:
    """Replace supplied guidance channels at the observed reservation frontier.

    Orders are highest priority first. A station choice is keyed by wagon and
    operation. Unspecified channels retain their previous guidance.
    """

    snapshot_epoch: int
    snapshot_tick: float
    station_sequence: tuple[tuple[int, str], ...] | None = None
    carrier_priority: tuple[int, ...] | None = None
    release_order: tuple[int, ...] | None = None
    preferred_stations: tuple[tuple[tuple[int, str], str], ...] | None = None
    paused_carriers: frozenset[int] | None = None
    execution_frontier_digest: str | None = None
    compute_ms: float = 0.
    budget_exhausted: bool = False
    source: str = 'm4'


@dataclass(frozen=True)
class JointCommitReceipt:
    """Report whether the single-writer transaction published its guidance."""

    accepted: bool
    reason: str


def _pause_demands(engine):
    """Return current payload requirements and remaining branches of admitted wagons."""
    demands = {(job.component, job.payload) for job in engine.pending.values() if job.released_s <= engine.now}
    for wid in engine._wagon_admitted_s:
        wagon = engine.wagons[wid]
        if wagon.completed_s is None:
            demands.update((name, PAYLOAD_UNITS[name]) for name, branch in wagon.branches.items()
                           if branch.returned_s is None)
    return demands


def _pause_coverage(engine, paused, demands):
    active = [agent.vehicle for agent in engine.agents if agent.id not in paused | engine._fleet_unavailable]
    installed = [agent.vehicle for agent in engine.agents if agent.id not in engine._fleet_unavailable]
    return all(any(v.permits(*demand) for v in active) or not any(v.permits(*demand) for v in installed)
               for demand in demands)


def _home_parked(engine, aid):
    if aid not in engine.idle or aid in engine._fleet_unavailable:
        return False
    agent = engine.agents[aid]
    return (agent.job is None and agent.home in engine.topology.staging and agent.resource == f'node:{agent.home}'
            and engine._berth_pending.get(aid, agent.home) == agent.home)


def execution_frontier_digest(engine) -> str:
    """Hash executing operation identities, committed tours and carrier custody."""
    completed = {(wid, stage) for wid, stage, _, _, end in engine.process_intervals if end <= engine.now}
    operations = tuple(sorted((wid, stage, start) for (wid, stage), start in engine._op_start_s.items()
                              if (wid, stage) not in completed))
    coupled = tuple(sorted(wid for wid in engine._coupled_wheelsets
                           if (wid, 'wheelset') not in completed))
    jobs = tuple((j.id, j.agent, j.loading_started_s, j.picked_s,
                  engine.tour_departures.get(j.id), j.id in engine._custody_pickup_receipts)
                 for j in engine.jobs if j.delivered_s is None
                 and engine.commitment_guard.job_tier(engine, j) in {TIER_EXECUTING_HARD, TIER_IRREVOCABLE})
    custody = tuple((a.id, a.job.id, a.job.picked_s) for a in engine.agents
                    if a.job is not None and a.job.delivered_s is None
                    and engine.commitment_guard.job_tier(engine, a.job, a) == TIER_EXECUTING_HARD)
    occupied = tuple(sorted(engine._busy_bay_slots))
    return sha256(repr((operations, occupied, coupled, jobs, custody)).encode()).hexdigest()


def prune_joint_guidance(engine):
    """Retain prior guidance while dropping completed and newly hard-locked keys."""
    current = engine._joint_guidance
    hard = {TIER_EXECUTING_HARD, TIER_IRREVOCABLE}
    def mutable(op):
        wid, stage = op
        return (wid in engine.wagons and engine.wagons[wid].completed_s is None
                and engine.commitment_guard.operation_tier(engine, wid, stage) not in hard)
    held = {w.spec.id for w in engine._release_hold_queue}
    committed_destinations = {(j.wagon, j.component) for j in engine.jobs
                              if j.phase in {'outbound', 'nested_outbound'}
                              and engine.commitment_guard.job_tier(engine, j) in hard}
    engine._joint_guidance = replace(current,
        station_sequence=tuple(op for op in current.station_sequence or () if mutable(op)),
        preferred_stations=tuple((op, bay) for op, bay in current.preferred_stations or ()
                                 if mutable(op) and (op[0], engine._bogie_bay_aliases.get(op[1], op[1]))
                                 not in committed_destinations),
        carrier_priority=tuple(jid for jid in current.carrier_priority or ()
                               if 0 <= jid < len(engine.jobs)
                               and engine.commitment_guard.job_tier(engine, engine.jobs[jid]) not in hard),
        release_order=tuple(wid for wid in current.release_order or () if wid in held and mutable((wid, 'disassembly'))))


def _joint_receipt(engine, accepted, reason, *, source='m4', decision_changed=False, record_telemetry=True):
    counts = getattr(engine, '_joint_proposal_counts', None)
    if counts is None:
        counts = engine._joint_proposal_counts = Counter()
    if record_telemetry:
        if accepted:
            if source == 'governor':
                counts['governor_commits'] += 1
            else:
                counts['accepted_proposals'] += 1
                if source == 'm4':
                    telemetry = getattr(engine, '_m4_telemetry_counts', None)
                    if telemetry is None:
                        telemetry = engine._m4_telemetry_counts = Counter()
                    telemetry['candidates_committed'] += 1
                    if decision_changed:
                        telemetry['candidates_decision_changed'] += 1
        else:
            counts[f'rejected_{reason}'] += 1
            if reason == 'frontier_drift':
                prune_joint_guidance(engine)
    return JointCommitReceipt(accepted, reason)


def m4_telemetry(engine):
    counts = getattr(engine, '_joint_proposal_counts', Counter())
    telemetry = getattr(engine, '_m4_telemetry_counts', Counter())
    return {
        'N_G': telemetry.get('candidates_generated', 0),
        'N_V': telemetry.get('candidates_valid', 0),
        'N_C': telemetry.get('candidates_committed', 0),
        'N_D': telemetry.get('candidates_decision_changed', 0),
        'N_gov': counts.get('governor_commits', 0),
        'candidates_generated': telemetry.get('candidates_generated', 0),
        'candidates_valid': telemetry.get('candidates_valid', 0),
        'candidates_committed': telemetry.get('candidates_committed', 0),
        'candidates_decision_changed': telemetry.get('candidates_decision_changed', 0),
        'governor_commits': counts.get('governor_commits', 0),
        'rejection_reasons': {key.removeprefix('rejected_'): value for key, value in counts.items()
                              if key.startswith('rejected_')},
        'eval_latencies_ms': list(getattr(engine, '_m4_eval_latencies_ms', ())),
        'last_predicted_delta': getattr(engine, '_m4_last_predicted_delta', None),
        'last_counterfactual_delta': getattr(engine, '_m4_last_counterfactual_delta', None),
    }


def validate_and_commit_joint_proposal(engine, proposal: UnifiedJointProposal, *, deadline_s=None, _record_telemetry=True) -> JointCommitReceipt:
    """Validate a delta and publish it atomically on the engine's single writer.

    The optional deadline is in absolute ``perf_counter`` seconds. Only guidance
    changes at publication. The guarded executor still checks each actual move.
    """
    counts = getattr(engine, '_joint_proposal_counts', None)
    if counts is None:
        counts = engine._joint_proposal_counts = Counter()
    telemetry = getattr(engine, '_m4_telemetry_counts', None)
    if telemetry is None:
        telemetry = engine._m4_telemetry_counts = Counter()
    source = getattr(proposal, 'source', 'm4') if proposal is not None else 'm4'
    if _record_telemetry and proposal is not None and source == 'm4':
        telemetry['candidates_generated'] += 1
    if not isinstance(proposal, UnifiedJointProposal):
        return _joint_receipt(engine, False, 'malformed_proposal', source=source, record_telemetry=_record_telemetry)
    if proposal.snapshot_epoch != engine.calendar.epoch:
        return _joint_receipt(engine, False, 'stale_epoch', source=source, record_telemetry=_record_telemetry)
    if proposal.snapshot_tick != engine.now:
        return _joint_receipt(engine, False, 'stale_tick', source=source, record_telemetry=_record_telemetry)
    if proposal.execution_frontier_digest is not None and proposal.execution_frontier_digest != execution_frontier_digest(engine):
        return _joint_receipt(engine, False, 'frontier_drift', source=source, record_telemetry=_record_telemetry)
    if proposal.budget_exhausted:
        return _joint_receipt(engine, False, 'budget_exhausted', source=source, record_telemetry=_record_telemetry)
    if deadline_s is not None and perf_counter() >= deadline_s:
        reason = 'budget_exhausted' if proposal.execution_frontier_digest is not None else 'deadline_exceeded'
        return _joint_receipt(engine, False, reason, source=source, record_telemetry=_record_telemetry)
    guard = engine.commitment_guard
    hard = {TIER_EXECUTING_HARD, TIER_IRREVOCABLE}
    stages = set(STAGES) | (set(engine._bogie_bay_aliases) if engine.process_topology_mode == 'nested_blocks' else set())
    arrived = engine._exogenous_arrivals
    operations = set(proposal.station_sequence or ()) | {op for op, _ in proposal.preferred_stations or ()}
    operations.update((wid, 'disassembly') for wid in proposal.release_order or ())
    for wid, stage in sorted(operations):
        if (stage not in stages or wid not in engine.wagons or arrived[wid] > engine.now
                or guard.operation_tier(engine, wid, stage) in hard):
            return _joint_receipt(engine, False, 'hard_tier_violation', source=source, record_telemetry=_record_telemetry)
    held = {w.spec.id for w in engine._release_hold_queue}
    if any(wid not in held for wid in proposal.release_order or ()):
        return _joint_receipt(engine, False, 'hard_tier_violation', source=source, record_telemetry=_record_telemetry)
    for jid in proposal.carrier_priority or ():
        if (not 0 <= jid < len(engine.jobs) or engine.jobs[jid].released_s > engine.now
                or guard.job_tier(engine, engine.jobs[jid]) in hard):
            return _joint_receipt(engine, False, 'hard_tier_violation', source=source, record_telemetry=_record_telemetry)
    for (wid, stage), station in proposal.preferred_stations or ():
        if stage not in {'disassembly', 'assembly'}:
            return _joint_receipt(engine, False, 'unsupported_station_preference', source=source, record_telemetry=_record_telemetry)
        canonical = engine._bogie_bay_aliases.get(stage, stage)
        if station not in engine.topology.facilities.get(canonical, ()) or (stage, station) in engine._bay_outages:
            return _joint_receipt(engine, False, 'invalid_station', source=source, record_telemetry=_record_telemetry)
        if (canonical in BRANCHES and any(j.wagon == wid and j.component == canonical
                and j.phase in {'outbound', 'nested_outbound'} and guard.job_tier(engine, j) in hard
                for j in engine.jobs)):
            return _joint_receipt(engine, False, 'hard_tier_violation', source=source, record_telemetry=_record_telemetry)
        if (any(w.spec.id == wid for (op, _), queue in engine.facility_queues.items() if op == stage for w in queue)
                or any(op == stage and w.spec.id == wid for op, _, w in engine._material_held_wagons.values())):
            return _joint_receipt(engine, False, 'invalid_station', source=source, record_telemetry=_record_telemetry)
    paused = proposal.paused_carriers
    if paused is not None and (not all(_home_parked(engine, aid) for aid in paused)
                               or not _pause_coverage(engine, paused, _pause_demands(engine))):
        return _joint_receipt(engine, False, 'unsafe_carrier_pause', source=source, record_telemetry=_record_telemetry)
    current = engine._joint_guidance
    if _record_telemetry and proposal.source == 'm4':
        telemetry['candidates_valid'] += 1
    updates = {name: getattr(proposal, name) for name in ('station_sequence', 'carrier_priority', 'release_order',
               'preferred_stations', 'paused_carriers') if getattr(proposal, name) is not None}
    guidance = replace(current, snapshot_epoch=proposal.snapshot_epoch, snapshot_tick=proposal.snapshot_tick,
                       execution_frontier_digest=proposal.execution_frontier_digest,
                       compute_ms=proposal.compute_ms, budget_exhausted=False, **updates)
    if deadline_s is not None and perf_counter() >= deadline_s:
        reason = 'budget_exhausted' if proposal.execution_frontier_digest is not None else 'deadline_exceeded'
        return _joint_receipt(engine, False, reason, source=source, record_telemetry=_record_telemetry)
    engine._joint_guidance = guidance
    return _joint_receipt(engine, True, 'accepted', source=proposal.source, record_telemetry=_record_telemetry)


def _decision_state(engine):
    admitted = frozenset(getattr(engine, '_wagon_admitted_s', {}))
    dispatched = frozenset((job.agent, job.id, job.destination) for job in engine.jobs
                           if getattr(job, 'agent', None) is not None and job.delivered_s is None)
    started = set()
    for (wid, stage), start in getattr(engine, '_op_start_s', {}).items():
        if start <= engine.now:
            canonical = getattr(engine, '_bogie_bay_aliases', {}).get(stage, stage)
            station = None
            for row in getattr(engine, 'process_intervals', ()):
                if row[0] == wid and row[1] == stage and row[3] <= engine.now <= row[4]:
                    station = row[2]
                    break
            started.add((wid, stage, station or canonical))
    paused = frozenset(getattr(getattr(engine, '_joint_guidance', None), 'paused_carriers', ()) or ())
    return admitted, dispatched, frozenset(started), paused


def extract_canonical_decision(engine_before, engine_after):
    """Return executable changes at the current dispatch frontier."""
    before = _decision_state(engine_before)
    after = _decision_state(engine_after)
    return (
        tuple(sorted(after[0] - before[0])),
        tuple(sorted(after[1] - before[1])),
        tuple(sorted(after[2] - before[2])),
        after[3],
    )


def _wagon_remaining_work(engine, wagon):
    total = 0.
    for stage in ('disassembly', *BRANCHES, 'assembly'):
        try:
            if stage == 'disassembly' and wagon.disassembly_end_s is not None:
                continue
            if stage == 'assembly' and wagon.completed_s is not None:
                continue
            branch = wagon.branches.get(stage) if hasattr(wagon, 'branches') else None
            if branch is not None and branch.returned_s is not None:
                continue
            total += float(engine._duration(wagon, stage, nominal=True))
        except (AttributeError, KeyError, TypeError):
            continue
    return total


def counterfactual_lex_objective(engine, *, start_s, horizon_end_s):
    """Compute the finite-horizon completion, flow, and remaining-work objective."""
    cohort = [wagon for wid, wagon in engine.wagons.items()
              if getattr(engine, '_exogenous_arrivals', {}).get(wid, getattr(wagon, 'release_s', 0.)) <= start_s]
    completed = [w for w in cohort if w.completed_s is not None and w.completed_s <= horizon_end_s]
    flow = sum(min(w.completed_s if w.completed_s is not None else horizon_end_s, horizon_end_s)
               - max(start_s, getattr(w, 'release_s', getattr(engine, '_exogenous_arrivals', {}).get(w.spec.id, 0.)))
               for w in cohort)
    remaining = sum(_wagon_remaining_work(engine, w) for w in cohort
                    if w.completed_s is None or w.completed_s > horizon_end_s)
    return (-len(completed), round(flow, 3), round(remaining, 3))


def clone_for_counterfactual(engine):
    """Clone the writer graph at the current frontier for isolated evaluation."""
    other, _ = _fork(engine, None)
    return other


def _apply_proposal_without_live_side_effect(engine, proposal):
    before = engine._joint_guidance
    receipt = validate_and_commit_joint_proposal(engine, proposal, _record_telemetry=False)
    guidance = engine._joint_guidance
    engine._joint_guidance = before
    return receipt, guidance


def validate_and_commit_m4_counterfactual(engine, proposal, *, horizon_s=1800.0, deadline_s=None):
    """Validate, compare and atomically publish a non-vacuous M4 candidate."""
    started = perf_counter()
    counts = getattr(engine, '_joint_proposal_counts', None)
    if counts is None:
        counts = engine._joint_proposal_counts = Counter()
    telemetry = getattr(engine, '_m4_telemetry_counts', None)
    if telemetry is None:
        telemetry = engine._m4_telemetry_counts = Counter()
    telemetry['candidates_generated'] += 1
    if not isinstance(proposal, UnifiedJointProposal):
        return _joint_receipt(engine, False, 'malformed_proposal')
    if proposal.snapshot_epoch != engine.calendar.epoch:
        return _joint_receipt(engine, False, 'stale_epoch')
    if proposal.snapshot_tick != engine.now:
        return _joint_receipt(engine, False, 'stale_tick')
    receipt, candidate_guidance = _apply_proposal_without_live_side_effect(engine, proposal)
    if not receipt.accepted:
        return _joint_receipt(engine, False, receipt.reason)
    telemetry['candidates_valid'] += 1
    current = engine._joint_guidance
    decision_fields = ('station_sequence', 'carrier_priority', 'release_order',
                       'preferred_stations', 'paused_carriers')
    # Forecast replan is disabled. The governor reads only paused guidance and
    # pre-dispatch demand, so equal paused sets produce identical governor actions.
    if (all(getattr(candidate_guidance, name) == getattr(current, name) for name in decision_fields)
            or (candidate_guidance.paused_carriers == current.paused_carriers
                and (not engine._release_hold_queue or candidate_guidance.release_order == current.release_order)
                and (not engine.idle or not engine.pending or
                     (candidate_guidance.carrier_priority == current.carrier_priority
                      and candidate_guidance.preferred_stations == current.preferred_stations))
                and (candidate_guidance.station_sequence == current.station_sequence
                     or not any(len(q) > 1 for q in engine.facility_queues.values())))):
        telemetry['precheck_skipped_noop'] += 1
        return _joint_receipt(engine, False, 'no_executable_decision_change')
    try:
        before_state = _decision_state(engine)
        branch0 = clone_for_counterfactual(engine)
        branch1 = clone_for_counterfactual(engine)
        applied = validate_and_commit_joint_proposal(branch1, proposal, _record_telemetry=False)
        if not applied.accepted:
            return _joint_receipt(engine, False, applied.reason)
        for branch in (branch0, branch1):
            branch._dispatch()
            for (stage, fac), queue in list(branch.facility_queues.items()):
                if queue:
                    branch._start_process(stage, fac)
        after0 = _decision_state(branch0)
        after1 = _decision_state(branch1)
        d0 = (tuple(sorted(after0[0] - before_state[0])), tuple(sorted(after0[1] - before_state[1])),
              tuple(sorted(after0[2] - before_state[2])), after0[3])
        d1 = (tuple(sorted(after1[0] - before_state[0])), tuple(sorted(after1[1] - before_state[1])),
              tuple(sorted(after1[2] - before_state[2])), after1[3])
        if d1 == d0:
            return _joint_receipt(engine, False, 'no_executable_decision_change')
        if deadline_s is not None and perf_counter() >= deadline_s:
            return _joint_receipt(engine, False, 'budget_exhausted')
        horizon_end = min(engine.config.horizon_s, engine.now + horizon_s)
        branch0.step_to(horizon_end)
        branch1.step_to(horizon_end)
        f0 = counterfactual_lex_objective(branch0, start_s=engine.now, horizon_end_s=horizon_end)
        f1 = counterfactual_lex_objective(branch1, start_s=engine.now, horizon_end_s=horizon_end)
        if not f1 < f0:
            return _joint_receipt(engine, False, 'counterfactual_no_improvement')
        if proposal.snapshot_epoch != engine.calendar.epoch:
            return _joint_receipt(engine, False, 'stale_epoch')
        if proposal.snapshot_tick != engine.now:
            return _joint_receipt(engine, False, 'stale_tick')
        committed = validate_and_commit_joint_proposal(engine, proposal, _record_telemetry=False)
        if committed.accepted:
            engine._m4_last_counterfactual_delta = (f0, f1)
            engine._m4_last_predicted_delta = (d0, d1)
            return _joint_receipt(engine, True, 'accepted', source=proposal.source, decision_changed=True)
        return _joint_receipt(engine, False, committed.reason, source=proposal.source)
    finally:
        latencies = getattr(engine, '_m4_eval_latencies_ms', None)
        if latencies is None:
            latencies = engine._m4_eval_latencies_ms = []
        latencies.append((perf_counter() - started) * 1000.)


class UnifiedNativeSnapshot(NativeSnapshot):
    """NativeSnapshot shape with immutable nested records and RF-specific evidence."""
    def __init__(self, *, details, execution_frontier_digest=None, **kwargs):
        super().__init__(**kwargs)
        self.details = details
        self.execution_frontier_digest = execution_frontier_digest
        self._sealed = True

    def __setattr__(self, key, value):
        if getattr(self, '_sealed', False):
            raise AttributeError('Native observation is immutable')
        super().__setattr__(key, value)

    def __delattr__(self, key):
        raise AttributeError('Native observation is immutable')

    def compute_digest(self):
        # NativeSnapshot's base digest expects a JSON-serializable version mapping.
        base = NativeSnapshot(self.schema, self.tick, dict(self.version), self.world_fingerprint,
                              self.robots, self.tasks, self.operations, self.reservations, 0)
        return sha256(json.dumps((base.compute_digest(), self.details), separators=(',', ':')).encode()).hexdigest()


def _cached_reservations(engine):
    cal = engine.calendar
    epoch = cal.epoch
    cache = getattr(cal, '_native_snapshot_res_cache', None)
    if cache is None or cache[0] != epoch:
        all_res = tuple(
            ReservationSnapshot(kind, key, row[0], row[1], row[2 if kind == 'exclusive' else 3])
            for kind, table in (('exclusive', cal.bookings), ('follow', cal.follow_bookings))
            for key, rows in sorted(table.items())
            for row in rows
        )
        cal._native_snapshot_res_cache = (epoch, all_res)
    else:
        all_res = cache[1]
    now = engine.now
    return tuple(r for r in all_res if r.end_step > now)


def _cached_world_fingerprint(engine):
    topo = engine.topology
    cache = getattr(engine, '_native_snapshot_world_cache', None)
    topo_id = id(topo)
    if cache is not None and cache[0] == topo_id:
        return cache[1]
    world = sha256(repr((topo.name, tuple(sorted(topo.nodes)),
                         tuple(engine._arc_endpoints.items()))).encode()).hexdigest()
    engine._native_snapshot_world_cache = (topo_id, world)
    return world


def export_native_snapshot(engine) -> NativeSnapshot:
    now = engine.now
    active = {a.job.id: a for a in engine.agents if a.job is not None}
    jobs = [engine.jobs[k] for k in sorted(set(engine.pending) | active.keys())]
    guard = engine.commitment_guard
    tasks = tuple(TaskSnapshot(str(j.id), j.origin, j.destination, j.released_s, j.due_s,
                               'completed' if j.delivered_s is not None else 'picked' if j.picked_s is not None
                               else 'assigned' if j.id in active else 'pending',
                               str(j.agent) if j.agent is not None else None,
                               pickup_step=j.picked_s, complete_step=j.delivered_s) for j in jobs)
    unavailable = engine._fleet_unavailable
    robots = tuple(RobotSnapshot(str(a.id), a.resource, 'faulted' if a.id in unavailable
                                 else 'idle' if a.job is None else 'blocked' if a.index < 0 else 'moving',
                                 str(a.job.id) if a.job else None,
                                 str(a.job.id) if a.job and a.job.picked_s is not None and a.job.delivered_s is None else None,
                                 route=tuple(step.resource for step in a.steps[max(0, a.index):]),
                                 in_transit=a.resource.startswith('lane:')) for a in engine.agents)
    res = _cached_reservations(engine)
    intervals = {(wid, stage): (start, end) for wid, stage, _, start, end in engine.process_intervals}
    wagon_ids = {wid for wid in engine._wagon_admitted_s if engine.wagons[wid].completed_s is None}
    wagon_ids.update(w.spec.id for w in engine._release_hold_queue)
    nested = engine.process_topology_mode == 'nested_blocks'
    stages = (('disassembly', 'wheelset', 'coupler', 'brake_valve', 'assembly',
               'bogie_disassemble', 'bogie_core', 'bogie_reassemble')
              if nested else ('disassembly', 'wheelset', 'coupler', 'brake_valve', 'assembly', 'bogie'))
    # O(J) pre-index of job IDs per (wagon, stage) replacing nested O(W * S * J) scans.
    kits_by_op: dict[tuple[int, str], list[str]] = {}
    for j in jobs:
        wid_j = j.wagon
        if wid_j is None:
            continue
        jid_str = str(j.id)
        phase = j.phase
        if phase == 'return':
            kits_by_op.setdefault((wid_j, 'assembly'), []).append(jid_str)
        elif phase == 'nested_return':
            kits_by_op.setdefault((wid_j, 'bogie_reassemble'), []).append(jid_str)
        elif phase == 'outbound' or phase == 'nested_outbound':
            kits_by_op.setdefault((wid_j, j.component), []).append(jid_str)
            if nested and j.component == 'bogie' and phase == 'outbound':
                kits_by_op.setdefault((wid_j, 'bogie_disassemble'), []).append(jid_str)

    ops, op_tiers = [], []
    wagons = engine.wagons
    for wid in sorted(wagon_ids):
        wagon = wagons[wid]
        wagon_due = engine._wagon_due(wagon)
        for stage in stages:
            key = f'{wid}:{stage}'
            start, end = intervals.get((wid, stage), (None, None))
            if nested:
                if stage == 'bogie_core' or stage == 'wheelset':
                    parents = (f'{wid}:bogie_disassemble',)
                elif stage == 'bogie_reassemble':
                    parents = (f'{wid}:bogie_core', f'{wid}:wheelset')
                else:
                    parents = ()
            else:
                parents = ()
            kits = tuple(kits_by_op.get((wid, stage), ()))
            ops.append(_Operation(
                key, kits, engine._wagon_facility(stage, wagon), 0, 0,
                engine._duration(wagon, stage), wagon_due, None, parents,
                start is not None, start, end, False, (), (), (), (),
            ))
            op_tiers.append((key, guard.operation_tier(engine, wid, stage)))
    holds = tuple(sorted((key, stage, bay, w.spec.id) for key, (stage, bay, w) in engine._material_held_wagons.items()))
    arrived = tuple(sorted((wid, at) for wid, at in engine._exogenous_arrivals.items() if at <= now))
    details = (('clock', now, engine.clock.next_sequence, engine._event_sequence),
               ('job_tiers', tuple((j.id, guard.job_tier(engine, j, active.get(j.id))) for j in jobs)),
               ('operation_tiers', tuple(op_tiers)), ('stockout_holds', holds), ('arrivals', arrived))
    world = _cached_world_fingerprint(engine)
    return UnifiedNativeSnapshot(schema='amr-unified.native.v1', tick=now,
        version=MappingProxyType({'reservation': engine.calendar.epoch}), world_fingerprint=world,
        robots=robots, tasks=tasks, operations=tuple(ops), reservations=res, now_monotonic=0, details=details,
        execution_frontier_digest=execution_frontier_digest(engine))


def _fork(engine, cache):
    """Fork the writer graph, including custody, clock and session-bound hooks."""
    from amr_sched.algorithms.headway_cbf import HeadwayCBF
    hooks = [getattr(engine, k) for k in engine._shared_state() if k.startswith('_on_') or k == '_has_pickup_receipt']
    owners = {getattr(h, '__self__', None) for h in hooks if h is not None}
    if None in owners or len(owners) > 1:
        raise ValueError('Unmanaged forecast callback')
    session = next(iter(owners), None)
    other = copy(engine)
    cal = engine.calendar
    copy_cal = type(cal)(engine.closures, cal.locks, cal.table_type, cal.follow_meta, cal.follow_directions)
    copy_cal.restore(cal.bookings, cal.follow_bookings)
    copy_cal.epoch = cal.epoch
    memo = {id(engine): other, id(cal): copy_cal, id(engine.topology): engine.topology,
            id(engine.router): engine.router, id(engine.sequence): count()}
    if getattr(engine, 'scenario', None) is not None:
        memo[id(engine.scenario)] = engine.scenario
    if getattr(engine, '_fixed_layout_spec', None) is not None:
        memo[id(engine._fixed_layout_spec)] = engine._fixed_layout_spec
    if engine._cvcr is not None:
        memo[id(engine._cvcr)] = None
    if getattr(engine, '_bottleneck_predictor', None) is not None:
        memo[id(engine._bottleneck_predictor)] = None
    if getattr(engine, '_v400_state', None) is not None:
        memo[id(engine._v400_state)] = engine._v400_state
    if getattr(engine, '_v400_forecast', None) is not None:
        memo[id(engine._v400_forecast)] = engine._v400_forecast
    if getattr(engine, 'v400_flags', None) is not None:
        memo[id(engine.v400_flags)] = engine.v400_flags
    if getattr(engine, '_dual_price_field', None) is not None:
        memo[id(engine._dual_price_field)] = engine._dual_price_field
    if getattr(engine, '_unified_coord_cfg', None) is not None:
        memo[id(engine._unified_coord_cfg)] = engine._unified_coord_cfg
    if engine._traffic_treatment is not None:
        treatment = copy(engine._traffic_treatment)
        treatment.paths = treatment.paths.copy()
        if treatment.sipp is not None:
            sipp = copy(treatment.sipp)
            # ctypes contexts own mutable Rust buffers. A fork receives its own
            # contexts while retaining immutable road graph and lower bounds.
            sipp.native_contexts = {}
            sipp.telemetry = sipp.telemetry.copy()
            sipp.lower_bounds = sipp.lower_bounds.copy()
            sipp.incoming = sipp.incoming.copy()
            treatment.sipp = sipp
        if getattr(treatment, 'sgm_memir', None) is not None:
            treatment.sgm_memir = treatment.sgm_memir.clone()
        memo[id(engine._traffic_treatment)] = treatment
    if type(engine._headway) is HeadwayCBF:
        memo[id(engine._headway)] = replace(engine._headway, _audit=deepcopy(engine._headway._audit))
    # Future callbacks must be endogenous or already announced at the frontier.
    endogenous = {'_retry_hj_release', '_retry_escrow_dispatch', '_start_process',
                  '_end_process', '_finish_rework_inspection', '_finish_step', '_guarded_next',
                  '_depart', '_deliver_replenishment'}
    announced_closures = set()

    def observable(row):
        at, sequence, callback, args = row
        if at <= engine.now or sequence in engine._announced_events or getattr(callback, 'announced', False):
            if args and getattr(callback, '__name__', '') == '_closure':
                announced_closures.add(args[0])
            return True
        name = getattr(callback, '__name__', '')
        if name == '_closure':
            return args[1] < 0 and args[0].start_s <= engine.now
        if name == '_end_bay_outage':
            return engine._bay_outages.get(tuple(args)) == at
        if name == '_set_fleet_outage':
            return len(args) == 3 and args[2] <= engine.now and args[0] <= engine._fleet_unavailable
        if name == '_enqueue_process':
            return args[1] != 'disassembly' or engine._exogenous_arrivals[args[0].spec.id] <= engine.now
        return name in endogenous

    events = [row for row in engine.events if observable(row)]
    offered_closures = tuple(closure for closure in engine.closures
                             if closure.start_s <= engine.now or closure in announced_closures)
    copy_cal.closures.clear()
    for closure in offered_closures:
        copy_cal.closures[closure.resource].append((closure.start_s, closure.end_s))
    memo[id(engine.events)] = events_copy = []
    for _, _, callback, _ in events:
        target = callback.func if isinstance(callback, partial) else callback
        if getattr(target, '__self__', None) not in (engine, session) or getattr(target, '__self__', None) is None:
            raise ValueError('Unmanaged scheduled callback')
    if session is not None:
        shadow = copy(session)
        memo[id(session)] = shadow
        for value in (session._scenario, session._latest, session._algorithms, session._recording):
            memo[id(value)] = value
        memo[id(session._frames)] = []
        for lock, factory in ((session._writer, RLock), (session._whole_line._lock, RLock),
                              (session._mes_wms._lock, RLock), (session._custody._lock, Lock),
                              (session._whole_line.runtime.supply.lock, RLock)):
            memo[id(lock)] = factory()
        for event in engine.clock._pending:
            memo[id(event)] = event
        vars(shadow).update(deepcopy(vars(session), memo))
    else:
        shadow = None
    vars(other).update(deepcopy(vars(engine), memo))
    other._forecasting = True
    other._pdg.recover = False
    if cache is not None:
        original = copy_cal.plan
        def cached_plan(steps, ready, owner, *, start_node=None, footprint=3, preserve_legacy_fifo=False, **options):
            if options:
                return original(steps, ready, owner, start_node=start_node, footprint=footprint,
                                preserve_legacy_fifo=preserve_legacy_fifo, **options)
            return cache.plan(copy_cal, original, steps, ready, owner, start_node, footprint=footprint,
                              preserve_legacy_fifo=preserve_legacy_fifo)
        copy_cal.plan = cached_plan
    events_copy.extend(deepcopy(events, memo))
    heapify(other.events)
    other.closures = offered_closures
    other._physical_hazards = [hazard for hazard in other._physical_hazards if hazard[0] <= engine.now]
    unarrived = {wid for wid, arrival in engine._exogenous_arrivals.items() if arrival > engine.now}
    other._exogenous_arrivals = {wid: value for wid, value in other._exogenous_arrivals.items()
                                  if wid not in unarrived}
    other.wagons = {wid: value for wid, value in other.wagons.items() if wid not in unarrived}
    other._repair_classes = {wid: value for wid, value in other._repair_classes.items() if wid not in unarrived}
    other._rework = {key: value for key, value in other._rework.items() if key[0] not in unarrived}
    if engine._causal_rework and engine.integrated_config.class_enabled:
        other._forecast_unrevealed_rework = frozenset(other._rework.keys() - other._rework_revealed)
        for key in other._forecast_unrevealed_rework:
            del other._rework[key]
    return other, shadow


@dataclass(frozen=True)
class Forecast:
    objective: float
    restricted_turnaround_s: float
    jobs: tuple
    wagons: tuple
    reservations: tuple
    custody: tuple


@dataclass(frozen=True)
class SwapDecision:
    accepted: bool
    net_gain: float
    restricted_turnaround_delta_s: float
    reason: str


def executor_replay(engine, swap=None, cache=None, horizon=None):
    fork, session = _fork(engine, cache)
    if swap is not None and not fork.try_preempt_unpicked(fork.agents[swap[0]], fork.jobs[swap[1]], reason='forecast'):
        return None
    end = fork.config.horizon_s if horizon is None else horizon
    if session is not None:
        session._advance(end)
    else:
        fork._advance_to(end)
    cohort = [(wid, min(fork.wagons[wid].completed_s if wid in fork.wagons and fork.wagons[wid].completed_s is not None
                       else end, end), arrival) for wid, arrival in sorted(fork._exogenous_arrivals.items()) if arrival <= engine.now]
    turn = sum(done - arrival for _, done, arrival in cohort) / max(1, len(cohort))
    # All realized cohort legs, including new return/replenishment work; censored at the same frontier.
    objective = sum(max(0, (j.delivered_s if j.delivered_s is not None else end) - j.due_s) for j in fork.jobs)
    objective += sum(max(0, done - fork._wagon_due(fork.wagons[wid])) for wid, done, _ in cohort if wid in fork.wagons)
    jobs = tuple((j.id, j.agent, j.picked_s, j.delivered_s) for j in fork.jobs)
    reservations = tuple((label, key, tuple(values)) for label, table in (
        ('exclusive', fork.calendar.bookings), ('follow', fork.calendar.follow_bookings)) for key, values in sorted(table.items()) if values)
    custody = () if session is None else tuple((x['tx_type'], x['sku'], x['qty_actual']) for x in session.mes_wms.list_transactions())
    if fork.collisions or fork.monitor.deadlocks or fork.headway_violations:
        return None
    return Forecast(objective, turn, jobs, tuple(cohort), reservations, custody)


class UnifiedCVCREvaluator:
    def __init__(self, lookahead_s=None):
        self.lookahead_s = lookahead_s
        self.calls = self.cache_hits = self.fallbacks = self.checks = self.mismatches = 0
        self.gate_accepted = self.gate_rejected = 0
        self.latencies = []
        self.decisions = Counter()

    def telemetry(self):
        values = sorted(self.latencies)
        return dict(seq_diff_calls=self.calls, seq_diff_cache_hits=self.cache_hits, seq_diff_fallbacks=self.fallbacks,
                    eval_latency_ms_p99=values[ceil(.99 * len(values)) - 1] if values else 0.,
                    shadow_parity_checks=self.checks, shadow_parity_mismatches=self.mismatches,
                    gate_accepted=self.gate_accepted, gate_rejected=self.gate_rejected, decisions=dict(self.decisions))

    def predict(self, engine, swap=None, *, horizon=None, cache=None, verify=False):
        start = perf_counter()
        cache = cache if cache is not None else ReservationSequenceDiff()
        hits = cache.hits
        self.calls += 1
        try:
            forecast = executor_replay(engine, swap, cache, horizon)
        except (ValueError, TypeError, AssertionError, RuntimeError, AttributeError):
            self.fallbacks += 1
            forecast = executor_replay(engine, swap, None, horizon)
        self.cache_hits += cache.hits - hits
        if verify:
            self.checks += 1
            if forecast != executor_replay(engine, swap, None, horizon):
                self.mismatches += 1
                return None
        self.latencies.append((perf_counter() - start) * 1000)
        return forecast

    def evaluate_preempt_swap(self, engine, agent, old_job, new_job):
        if agent.job is not old_job or self.mismatches:
            return SwapDecision(False, 0., 0., 'unqualified_frontier')
        cache = ReservationSequenceDiff()
        horizon = min(engine.config.horizon_s, engine.now + self.lookahead_s) if self.lookahead_s else None
        try:
            no = self.predict(engine, cache=cache, horizon=horizon)
            yes = self.predict(engine, (agent.id, new_job.id), cache=cache, horizon=horizon)
            if yes is not None and no is not None:
                delta = yes.restricted_turnaround_s - no.restricted_turnaround_s
                gain = no.objective - yes.objective - engine.commitment_guard.config.lambda_change_s
                if gain > 0 and delta <= 0:
                    self.checks += 1
                    if (yes, no) == (executor_replay(engine, (agent.id, new_job.id), horizon=horizon),
                                     executor_replay(engine, horizon=horizon)):
                        self.gate_accepted += 1
                        self.decisions['verified_improvement'] += 1
                        return SwapDecision(True, gain, delta, 'verified_improvement')
                    self.mismatches += 1
                self.gate_rejected += 1
                self.decisions['turnaround_increase' if delta > 0 else 'insufficient_gain'] += 1
                return SwapDecision(False, gain, delta, 'objective_or_turnaround_or_parity')
        except (ValueError, TypeError, RuntimeError, AssertionError, AttributeError):
            pass
        self.gate_rejected += 1
        self.decisions['forecast_unavailable'] += 1
        return SwapDecision(False, 0., 0., 'forecast_unavailable')


def evaluate_preempt_swap(engine, agent, old_job, new_job):
    return (engine._cvcr or UnifiedCVCREvaluator()).evaluate_preempt_swap(engine, agent, old_job, new_job)
