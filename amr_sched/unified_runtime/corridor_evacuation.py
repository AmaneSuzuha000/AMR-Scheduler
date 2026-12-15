# -*- coding: utf-8 -*-
"""R2 P0.4 — atomic corridor evacuation (forward bypass / controlled reverse retreat).

When ``immobilize_carrier`` seals a whole corridor group, every carrier that is
already in flight inside (or committed to) that group is stranded: the runtime
admits nothing into a closed resource, so its pending ``_finish_step`` would
eventually raise ``Admission during closure``.

This module plans a **transactional escape tail** for each trapped carrier:

* **forward bypass first** — the tail leaves the sealed group over an open side
  spur / cross corridor.  This always wins when an open route exists, so the
  baseline behaviour of a carrier that merely *committed* to the corridor is
  unchanged;
* **controlled reverse retreat second** — when (and only when) no forward
  escape exists, the carrier backs out of the sealed segment over the arcs it
  just traversed, rear car first, at ``REVERSE_SPEED_FACTOR`` times the
  nominal lane time.  The sealed lanes/corridor are marked
  ``evacuation_reverse`` per step and are exempted from the obstruction closure
  for exactly that carrier (``calendar.closure_exempt`` during planning,
  ``engine._evacuation_exempt`` during execution);
* every step is G3-verified by ``verify_guarded_trajectory`` before the leases
  are committed (``_verify_and_commit_cbf_tail``), so a carrier either fully
  takes its escape tail or is left untouched — a failed attempt rolls the
  calendar back to the pre-attempt snapshot;
* the refuge is always a staging berth, which mechanically becomes the
  carrier's new home (``_berth_pending`` + terminal ``home`` milestone).

Nothing here runs unless ``RFMarsEngine(enable_corridor_evacuation=True)``.

Design notes
------------
* Trapped cohort = in-flight agents (``index >= 0``) whose remaining steps touch
  a blocked key.  Idle/``index < 0`` carriers are already rolled back by
  ``immobilize_carrier`` itself.
* Loaded carriers are reported infeasible rather than teleported: a wagon cannot
  be handed to another carrier, and re-planning a loaded tour from a refuge is a
  separate (later) contract.
* Reverse retreat is only attempted along the carrier's **own** traversed path,
  so it never invents lane directions the planner never drove.
* A reverse step re-enters a lane the carrier has just left in the opposite
  direction.  Its own past leases on those lanes would look like an
  opposing-direction FOLLOW conflict, so they are dropped for that owner (the
  segment is sealed to everyone else, so only custody bookkeeping is affected).
* Only the rear-most carrier of a queue can retreat first; later carriers in the
  same sealed segment are attempted afterwards and, if the already-committed
  tail blocks them, reported with an explicit reason code instead of being
  driven into it (``_GuardedCalendar`` serialises them by construction).
"""

from __future__ import annotations

import heapq
from copy import copy
from dataclasses import dataclass, field
from math import ceil
from types import MethodType

from amr_sched.rf_mars.schema import node_resource
from amr_sched.rf_mars.traffic import Step

from .cohort_evacuation import begin_cohort_replace, commit_cohort_replace, rollback_cohort_replace
from .spatiotemporal_planner import WAIT

# --- explicit reason codes (never raise out of the planner) -----------------
NO_BYPASS_PATH = 'no_bypass_path'
BERTH_CAPACITY = 'berth_capacity'
INITIAL_HOLD_REQUIRED = 'initial_hold_required'
TRAJECTORY_REJECTED = 'trajectory_rejected'
LOADED_CARRIER_UNSUPPORTED = 'loaded_carrier_unsupported'
INSUFFICIENT_REFUGES = 'insufficient_refuges'
REVERSE_CUSTODY_CONFLICT = 'reverse_custody_conflict'

EVACUATION_INFEASIBLE = 'evacuation_infeasible'

MAX_SEARCH_EXPANSIONS = 4_000
#: A controlled reverse retreat crawls: never faster than the nominal lane time.
REVERSE_SPEED_FACTOR = 1.5
#: Hard cap on how far a carrier may back out of a sealed segment.
MAX_REVERSE_HOPS = 12


@dataclass(frozen=True)
class EvacuationOutcome:
    """Audit record for one ``immobilize_carrier`` evacuation sweep."""

    carrier_id: int
    blocked_resources: tuple[str, ...]
    evacuated: tuple[tuple[int, str, int, int], ...] = ()      # (agent_id, berth, hops, depart_s)
    infeasible: tuple[tuple[int, str], ...] = ()               # (agent_id, reason_code)
    lanes: frozenset[str] = frozenset()
    corridors: frozenset[str] = frozenset()
    reverse: tuple[tuple[int, int], ...] = ()                  # (agent_id, reverse_hops)
    hall_agents: tuple[int, ...] = ()
    hall_refuges: tuple[str, ...] = ()

    @property
    def applied(self) -> bool:
        return bool(self.evacuated)

    def record(self) -> dict:
        """JSON-safe projection stored on the obstruction record."""
        return dict(
            carrier_id=self.carrier_id,
            evacuated=tuple(tuple(row) for row in self.evacuated),
            infeasible=tuple((int(aid), str(reason)) for aid, reason in self.infeasible),
            lanes=tuple(sorted(self.lanes)),
            corridors=tuple(sorted(self.corridors)),
            reverse=tuple((int(aid), int(hops)) for aid, hops in self.reverse),
            applied=self.applied,
            hall_agents=self.hall_agents,
            hall_refuges=self.hall_refuges,
        )


@dataclass
class _Search:
    """Deterministic, capacity-aware Dijkstra over open arcs towards a berth."""

    engine: object
    blocked: frozenset
    vehicle: object
    _cache: dict = field(default_factory=dict)

    def _arc_usable(self, arc) -> bool:
        eng = self.engine
        if arc.resource in self.blocked:
            return False
        if eng.active_closures.get(arc.resource, 0) > 0:
            return False
        if arc.max_vehicle_units < self.vehicle.footprint:
            return False
        if not arc.capacity.fits(1, self.vehicle.footprint):
            return False
        node = eng.topology.nodes[arc.target]
        if node_resource(arc.target) in self.blocked:
            return False
        if not node.capacity.fits(1, self.vehicle.footprint):
            return False
        if eng.active_closures.get(node_resource(arc.target), 0) > 0:
            return False
        filt = getattr(eng.router, 'arc_filter', None)
        if filt is not None and not filt(self.vehicle, arc, 'empty'):
            return False
        return True

    def routes(self, src: str) -> tuple[tuple[int, str, tuple], ...]:
        """Return ``(cost, berth, arcs)`` for every reachable free staging berth."""
        key = (src, self.vehicle.footprint)
        if key in self._cache:
            return self._cache[key]
        eng = self.engine
        staging = set(eng.topology.staging)
        best: dict[str, tuple[int, tuple]] = {}
        heap = [(0, src, ())]
        seen: dict[str, int] = {src: 0}
        expansions = 0
        while heap and expansions < MAX_SEARCH_EXPANSIONS:
            cost, node, path = heapq.heappop(heap)
            if cost != seen.get(node):
                continue
            expansions += 1
            if node in staging and node != src:
                best.setdefault(node, (cost, path))
                continue  # berths are terminals, never transit buffers
            for arc in eng.topology.outgoing.get(node, ()):
                if not self._arc_usable(arc):
                    continue
                step_cost = cost + eng.router.arc_time(self.vehicle, arc) + 1
                if step_cost < seen.get(arc.target, 1 << 60):
                    seen[arc.target] = step_cost
                    heapq.heappush(heap, (step_cost, arc.target, (*path, arc)))
        routes = tuple(sorted(((c, b, p) for b, (c, p) in best.items()), key=lambda r: (r[0], r[1])))
        self._cache[key] = routes
        return routes

    def berth_free(self, berth: str, taken: set[str], skip_agent_id: int) -> bool:
        if berth in taken:
            return False
        eng = self.engine
        resource = node_resource(berth)
        occupants = eng.occupants.get(resource, {})
        units = list(occupants.values())
        for agent in eng.agents:
            if agent.id == skip_agent_id or agent.id in occupants:
                continue
            pending = eng._berth_pending.get(agent.id)
            home = pending if pending is not None else agent.home
            if home == berth and (pending is not None or agent.resource != resource):
                units.append(agent.vehicle.footprint)
        return eng.topology.nodes[berth].capacity.fits(len(units) + 1, sum(units) + self.vehicle.footprint)


def _pending_step_end(engine, agent) -> int:
    """Earliest pending automatic continuation for ``agent`` (finish/depart/guarded)."""
    best = None
    for entry in engine.events:
        t, _seq, callback, args = entry
        if not args or args[0] is not agent:
            continue
        if callback in (engine._finish_step, engine._guarded_next, engine._depart):
            ti = int(t)
            if best is None or ti < best:
                best = ti
    return int(engine.now) if best is None else best


def _origin(engine, agent):
    """Resolve ``(src_node, ready_s, mid_lane)`` for a trapped carrier."""
    resource = agent.resource
    if resource.startswith('lane:'):
        source = engine._lane_source_node(agent)
        target = engine._arc_endpoints.get((resource, source))
        if target is None:
            return None, 0, True
        return target, _pending_step_end(engine, agent), True
    if resource.startswith('node:'):
        return resource.split(':', 1)[1], _pending_step_end(engine, agent), False
    return None, 0, False


def _path_triples(engine, agent) -> tuple[tuple[str, str, str], ...]:
    """``(lane, from_node, to_node)`` for every traversed step up to ``agent.index``."""
    cur = getattr(engine, '_chained_start_nodes', {}).get(agent.id, agent.home)
    out = []
    for i in range(0, agent.index + 1):
        step = agent.steps[i]
        resource = step.resource
        if resource.startswith('node:'):
            cur = resource.split(':', 1)[1]
        elif resource.startswith('lane:'):
            nxt = engine._arc_endpoints.get((resource, cur))
            if nxt is None:
                break
            out.append((resource, cur, nxt))
            cur = nxt
    return tuple(out)


def _retreat_chain(engine, agent) -> tuple:
    """Arcs a carrier would drive *backwards* over, nearest first.

    Only the carrier's own traversed path is used, so the retreat never invents a
    lane direction the planner never drove.
    """
    index = {(arc.source, arc.resource): arc for arc in engine.topology.arcs}
    chain = []
    for lane, frm, to in reversed(_path_triples(engine, agent)):
        arc = index.get((to, lane))
        if arc is None or arc.target != frm:
            break
        chain.append(arc)
        if len(chain) >= MAX_REVERSE_HOPS:
            break
    return tuple(chain)


def _sealed_hops(engine, agent, lanes: frozenset) -> int:
    """How many reverse hops are needed just to back out of the sealed lanes."""
    hops = 0
    for arc in _retreat_chain(engine, agent):
        if arc.resource not in lanes:
            break
        hops += 1
    return hops


def _tail_steps(engine, vehicle, arcs, berth: str, *, transit_wait: bool = False,
                reverse_hops: int = 0) -> tuple:
    """Build the tail; ``transit_wait`` prepends the 1 s node transition the agent
    would otherwise be missing when it is caught mid-lane (the runtime begins a
    lane only from a node resource, and only a marked WAIT may open a verified tail).

    The first ``reverse_hops`` arcs are marked ``evacuation_reverse`` and run at
    ``REVERSE_SPEED_FACTOR`` times the nominal lane time.
    """
    if not arcs:
        return (Step(f'node:{berth}', 0, 'home'),)
    steps = [Step(f'node:{arcs[0].source}', 1, WAIT)] if transit_wait else []
    directions = engine.calendar.follow_directions
    for index, arc in enumerate(arcs):
        reverse = index < reverse_hops
        nominal = engine.router.arc_time(vehicle, arc)
        seconds = int(ceil(nominal * REVERSE_SPEED_FACTOR)) if reverse else nominal
        direction = directions.get((arc.resource, arc.source, arc.target), 1) if reverse else 0
        steps.append(Step(arc.resource, seconds, '', evacuation_reverse=reverse, direction=direction))
        if index + 1 < len(arcs):
            steps.append(Step(f'node:{arc.target}', 1))
        else:
            steps.append(Step(f'node:{berth}', 0, 'home'))
    return tuple(steps)


def _touches(engine, agent, blocked: frozenset) -> bool:
    for step in agent.steps[max(0, agent.index):]:
        if step.resource in blocked:
            return True
        if any(key in blocked for key, _gap in engine.calendar.resources(step.resource)):
            return True
    return False


def _snapshot(calendar) -> tuple[dict, dict]:
    """Deep-enough copy of the canonical lease records for a transactional rollback."""
    return ({key: list(rows) for key, rows in calendar.bookings.items()},
            {key: list(rows) for key, rows in calendar.follow_bookings.items()})


def _evac_keys(engine, prefix, corridors: frozenset) -> set:
    """Resources whose *own* leases must be dropped before a reverse retreat."""
    keys = {arc.resource for arc in prefix}
    keys |= {f'corridor:{group}' for group in corridors}
    for arc in prefix:
        keys.add(node_resource(arc.source))
        keys.add(node_resource(arc.target))
    return keys


def _purge_owner_keys(calendar, owner: str, keys: set) -> None:
    """Drop ``owner``'s leases on ``keys`` (a carrier re-entering its own lane)."""
    bookings = {res: [row for row in rows if row[2] == owner and res not in keys]
                for res, rows in calendar.bookings.items()}
    follow = {res: [row for row in rows if row[3] == owner and res not in keys]
              for res, rows in calendar.follow_bookings.items()}
    calendar.restore_tail(owner, ({k: v for k, v in bookings.items() if v},
                                  {k: v for k, v in follow.items() if v}), purge_empty=True)


def _open_refuge(engine, berth: str, blocked: frozenset) -> bool:
    """A refuge is only usable when neither this seal nor any other closure owns it."""
    resource = node_resource(berth)
    if resource in blocked:
        return False
    return engine.active_closures.get(resource, 0) == 0


def _candidates(engine, agent, search: _Search, src: str) -> tuple:
    """Ranked escape candidates ``(reverse_hops, cost, berth, prefix_arcs, arcs)``.

    Forward bypass candidates (``reverse_hops == 0``) always rank first, so the
    baseline behaviour is untouched whenever an open route exists.  Reverse
    candidates are generated for every retreat depth up to ``MAX_REVERSE_HOPS``
    but sorted by depth, so the rear car backs out as little as possible; a
    deeper retreat is only used when the shallower refuges are all taken.
    """
    out = [(0, cost, berth, (), arcs) for cost, berth, arcs in search.routes(src)]
    reverse: list = []
    node = src
    prefix: list = []
    staging = engine.topology.staging
    for hops, arc in enumerate(_retreat_chain(engine, agent), 1):
        if arc.source != node:
            break
        if arc.resource not in search.blocked and not search._arc_usable(arc):
            # Beyond the seal the retreat must follow genuinely open lanes; never
            # invent a reverse hop through somebody else's closure.
            break
        prefix.append(arc)
        node = arc.target
        if node in staging and _open_refuge(engine, node, search.blocked):
            reverse.append((hops, 0, node, tuple(prefix), ()))
        for cost, berth, arcs in search.routes(node):
            reverse.append((hops, cost, berth, tuple(prefix), arcs))
    out.extend(reverse)
    return tuple(sorted(out, key=lambda row: (row[0], row[1], row[2])))


def plan_corridor_evacuation(engine, carrier_id: int, blocked_resources) -> EvacuationOutcome:
    """Plan and commit escape tails for every carrier trapped by one closure.

    The planner never raises for a *logical* infeasibility; it returns the reason
    code per agent.  Engine-level invariant violations (calendar epoch races) still
    propagate, because silently continuing would corrupt the custody ledger.

    Every candidate is verified on a shadow calendar. Successful tails, carrier
    state, berth claims, and exemptions publish after the complete sweep passes.
    An exception discards the entire shadow. Logical route rejections restore
    the shadow's per-attempt snapshot before trying another candidate.
    """
    from .spatiotemporal_planner import TrajectoryRejected

    blocked = frozenset(blocked_resources)
    corridors = frozenset(key.split(':', 1)[1] for key in blocked if key.startswith('corridor:'))
    lanes = frozenset(key for key in blocked if key.startswith('lane:'))

    cohort = []
    for agent in engine.agents:
        if agent.id == carrier_id or agent.job is None or agent.index < 0:
            continue
        if agent.id in engine._fleet_unavailable:
            continue
        if _touches(engine, agent, blocked):
            cohort.append(agent)
    # Rear car first: fewest sealed lanes to back out of.
    cohort.sort(key=lambda a: (_sealed_hops(engine, a, lanes), a.id))

    evacuated: list[tuple[int, str, int, int]] = []
    infeasible: list[tuple[int, str]] = []
    reverse: list[tuple[int, int]] = []
    taken: set[str] = set()
    audit_events = []

    def _report(agent, reason: str) -> None:
        infeasible.append((agent.id, reason))
        audit_events.append((engine.now, 'corridor_evacuation_infeasible',
                                 agent.job.id if agent.job is not None else -1, agent.id, reason))

    origins = {}
    evacuable = []
    for agent in cohort:
        if agent.job.picked_s is not None and agent.job.delivered_s is None:
            _report(agent, LOADED_CARRIER_UNSUPPORTED)
            continue
        origin = _origin(engine, agent)
        src, _ready, mid_lane = origin
        parked = src == agent.home or src == engine._berth_pending.get(agent.id)
        if src is None or (parked and not mid_lane):
            _report(agent, NO_BYPASS_PATH)
            continue
        origins[agent.id] = origin
        evacuable.append(agent)
    cohort = evacuable
    refuges = [berth for berth in sorted(engine.topology.staging)
               if _open_refuge(engine, berth, blocked)]
    compatibility = {}
    routes_by_agent = {}
    for agent in cohort:
        search = _Search(engine, blocked, agent.vehicle)
        candidates = _candidates(engine, agent, search, origins[agent.id][0])
        routes_by_agent[agent.id] = candidates
        reachable = dict.fromkeys(row[2] for row in candidates)
        compatibility[agent.id] = [berth for berth in reachable if berth in refuges
                                   and search.berth_free(berth, set(), agent.id)]
    # An origin with no geometric escape retains the route-level diagnosis.
    movable = []
    for agent in cohort:
        if not routes_by_agent[agent.id]:
            _report(agent, NO_BYPASS_PATH)
        else:
            movable.append(agent)
    cohort = movable
    # Augmenting paths expose Hall deficiencies even when total capacity suffices.
    by_refuge = {}

    def augment(aid, seen):
        for berth in compatibility[aid]:
            if berth in seen:
                continue
            seen.add(berth)
            previous = by_refuge.get(berth)
            if previous is None or augment(previous, seen):
                by_refuge[berth] = aid
                return True
        return False

    for agent in reversed(cohort):
        augment(agent.id, set())
    assigned = {aid: berth for berth, aid in by_refuge.items()}
    if cohort and len(assigned) < len(cohort):
        deficient = {agent.id for agent in cohort if agent.id not in assigned}
        neighbors = set()
        frontier = list(deficient)
        while frontier:
            aid = frontier.pop()
            for berth in compatibility[aid]:
                neighbors.add(berth)
                matched = by_refuge.get(berth)
                if matched is not None and matched not in deficient:
                    deficient.add(matched)
                    frontier.append(matched)
        infeasible.extend((agent.id, INSUFFICIENT_REFUGES) for agent in cohort)
        searches_by_vehicle = {}
        for agent in cohort:
            vkey = id(agent.vehicle)
            if vkey not in searches_by_vehicle:
                searches_by_vehicle[vkey] = _Search(engine, blocked, agent.vehicle)
        free_refuges = sum(
            any(searches_by_vehicle[id(agent.vehicle)].berth_free(berth, set(), agent.id)
                for agent in cohort)
            for berth in refuges
        )
        engine.event_log.extend(audit_events)
        engine.event_log.append((engine.now, EVACUATION_INFEASIBLE, carrier_id,
                                 dict(trapped=tuple(a.id for a in cohort),
                                      available_refuges=free_refuges,
                                      reason=INSUFFICIENT_REFUGES)))
        return EvacuationOutcome(
            carrier_id=carrier_id, blocked_resources=tuple(sorted(blocked)),
            infeasible=tuple(infeasible), lanes=lanes, corridors=corridors,
            hall_agents=tuple(sorted(deficient)), hall_refuges=tuple(sorted(neighbors)),
        )
    if not cohort:
        engine.event_log.extend(audit_events)
        return EvacuationOutcome(carrier_id, tuple(sorted(blocked)), infeasible=tuple(infeasible),
                                 lanes=lanes, corridors=corridors)

    live = engine
    token = begin_cohort_replace(live.calendar, (str(a.job.id) for a in cohort), int(live.now))
    # Preserve each in-progress traversal until its actual ready time. Per-agent
    # attempts release their old tail on the shadow at that frontier.
    token.staged.restore(*_snapshot(live.calendar))
    engine = copy(live)
    engine.calendar = token.staged
    engine.agents = [copy(agent) for agent in live.agents]
    for agent in engine.agents:
        agent.visited = copy(agent.visited)
    for name in ('_berth_pending', '_evacuation_exempt', '_evacuation_returns', '_servo_dock_cache'):
        if hasattr(live, name):
            setattr(engine, name, getattr(live, name).copy())
    engine.event_log = list(live.event_log)
    # Preserve instance-installed engine hooks while binding them to staged state.
    for name, value in vars(live).items():
        if isinstance(value, MethodType) and value.__self__ is live:
            setattr(engine, name, MethodType(value.__func__, engine))
    staged_agents = {agent.id: agent for agent in engine.agents}
    cohort = [staged_agents[agent.id] for agent in cohort]
    engine.calendar.closure_exempt = blocked
    try:
        for agent in cohort:
            job = agent.job
            src, ready, mid_lane = origins[agent.id]

            search = _Search(engine, blocked, agent.vehicle)
            candidates = routes_by_agent[agent.id]
            # Keep each remaining carrier's matched refuge available. Rank routes
            # within that refuge using the existing bypass/reverse preference.
            reserved = {berth for aid, berth in assigned.items() if aid != agent.id}
            candidates = tuple(row for row in candidates
                               if row[2] not in reserved and row[2] in compatibility[agent.id])
            if not candidates:
                _report(agent, NO_BYPASS_PATH)
                continue

            owner = str(job.id)
            footprint = agent.vehicle.footprint
            attempt_state = _snapshot(engine.calendar)
            committed = None
            reason = BERTH_CAPACITY
            for hops, cost, berth, prefix, arcs in candidates:
                if berth in taken or not search.berth_free(berth, taken, agent.id):
                    continue
                engine.calendar.restore(*attempt_state)
                if prefix:
                    _purge_owner_keys(engine.calendar, owner, _evac_keys(engine, prefix, corridors))
                engine.calendar.release_tail(owner, ready)
                reason = TRAJECTORY_REJECTED
                steps = _tail_steps(engine, agent.vehicle, (*prefix, *arcs), berth,
                                    transit_wait=mid_lane, reverse_hops=hops)
                plan = engine._plan_sipp_tail(
                    owner, src, steps, ready, footprint,
                    min_hold_s=0, home_start=False, allow_initial_cbf_stop=True,
                    reverse_hold=hops > 0,
                )
                if plan is None:
                    continue
                wait0, built, bundle = plan
                if wait0 != 0:
                    # The carrier is already occupying its origin resource; a hold
                    # would re-enter it.  Refuse rather than corrupt occupancy.
                    reason = INITIAL_HOLD_REQUIRED
                    continue
                try:
                    engine._verify_and_commit_cbf_tail(
                        agent, src, ready, wait0, built, bundle,
                        home_start=False, allow_initial_cbf_stop=True, new_home=berth,
                        evacuation_reverse=bool(prefix), evacuation_lanes=lanes,
                        evacuation_corridors=corridors,
                    )
                except TrajectoryRejected:
                    if prefix:
                        reason = REVERSE_CUSTODY_CONFLICT
                    continue
                committed = (hops, berth, len(prefix) + len(arcs), ready, prefix)
                break

            if committed is None:
                engine.calendar.restore(*attempt_state)
                _report(agent, reason)
                continue

            hops, berth, used, depart, prefix = committed
            taken.add(berth)
            agent.visited.clear()
            agent.repeated = False
            if prefix:
                # Runtime admission: only this carrier, only on the lanes it is backing out of.
                engine._evacuation_exempt[agent.id] = frozenset(arc.resource for arc in prefix)
            if job.picked_s is None and job.delivered_s is None:
                engine._evacuation_returns[agent.id] = job
            evacuated.append((agent.id, berth, used, depart))
            reverse.append((agent.id, hops))
            engine.event_log.append((engine.now, 'corridor_evacuation_planned', job.id, agent.id,
                                     berth, depart))
            engine.dirty = True
        if evacuated:
            evacuated_ids = {row[0] for row in evacuated}
            agent_updates = [
                (agent, staged_agents[agent.id].steps, staged_agents[agent.id].visited,
                 staged_agents[agent.id].repeated)
                for agent in live.agents if agent.id in evacuated_ids
            ]
            map_updates = [
                (getattr(live, name), dict(getattr(engine, name)))
                for name in ('_berth_pending', '_evacuation_exempt', '_evacuation_returns')
            ]
            engine.calendar.closure_exempt = live.calendar.closure_exempt
            commit_cohort_replace(live.calendar, token)
            for agent, steps, visited, repeated in agent_updates:
                agent.steps = steps
                agent.visited = visited
                agent.repeated = repeated
            for target, values in map_updates:
                target.clear()
                target.update(values)
            live.dirty = engine.dirty
        else:
            rollback_cohort_replace(live.calendar, token)
        live.event_log.extend(engine.event_log[len(live.event_log):])
        live.event_log.extend(audit_events)
    except BaseException:
        rollback_cohort_replace(live.calendar, token)
        raise

    return EvacuationOutcome(
        carrier_id=carrier_id,
        blocked_resources=tuple(sorted(blocked)),
        evacuated=tuple(evacuated),
        infeasible=tuple(infeasible),
        lanes=frozenset(lanes),
        corridors=frozenset(corridors),
        reverse=tuple(reverse),
    )
