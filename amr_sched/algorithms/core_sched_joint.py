"""Causal joint control of wagon admission, station queues and guarded transport."""

from collections import Counter, deque
from dataclasses import dataclass
from math import inf
from time import perf_counter

from amr_sched.algorithms.bmf_fj import _hall_prices
from amr_sched.algorithms.online_crc_lns import OnlineCRCLNSConfig, OnlineCRCLNSCoordinator, RollingItem, StationChoice
from amr_sched.cvcr.commitment import TIER_UNCOMMITTED
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.unified_runtime.cvcr_bridge import (
    UnifiedJointProposal, _home_parked, _pause_coverage, _pause_demands, export_native_snapshot,
    validate_and_commit_joint_proposal,
)


@dataclass(frozen=True)
class CoReSchedJointConfig:
    """Enable mechanisms independently and set time, congestion and search limits."""

    enable_fleet_governor: bool = True
    enable_deadline_pacer: bool = True
    enable_kitting_critical_chain: bool = True
    enable_joint_cvcr_search: bool = True
    congestion_window_s: int = 720
    park_wait_threshold: float = .36
    recall_wait_threshold: float = .24
    min_dwell_s: int = 180
    single_trunk_fleet_knee: int = 20
    single_trunk_active_limit: int = 7
    congested_active_limit: int = 6
    congested_departure_wait_s: int = 120
    congestion_trigger_busy: int = 6
    congestion_confirm_s: int = 420
    congested_wip_limit: int = 8
    max_bypass_age_s: int = 5400
    arrival_deadline_s: int = 10800
    replan_interval_s: int = 120
    budget_ms: float = 150.
    search_items: int = 12
    search_iterations: int = 16

    enable_slack_station_v2: bool = False
    enable_branch_dispatch_v2: bool = False
    enable_residual_scarcity_v2: bool = False
    enable_two_tier_trunk_v2: bool = False
    noncritical_slack_threshold_s: int = 2700
    noncritical_departure_wait_s: int = 30
    noncritical_trunk_busy_cap: int = 4

    def __post_init__(self):
        """Check that hysteresis and controller budgets have valid ranges."""
        if not 0 <= self.recall_wait_threshold < self.park_wait_threshold <= 1:
            raise ValueError('Invalid congestion hysteresis band')
        if min(self.congestion_window_s, self.min_dwell_s, self.single_trunk_fleet_knee,
               self.single_trunk_active_limit, self.congested_active_limit, self.congested_departure_wait_s,
               self.congestion_trigger_busy, self.congestion_confirm_s, self.congested_wip_limit,
               self.max_bypass_age_s, self.arrival_deadline_s) <= 0:
            raise ValueError('CoRe-Sched time and concurrency limits must be positive')
        if min(self.noncritical_slack_threshold_s, self.noncritical_departure_wait_s) < 0 or self.noncritical_trunk_busy_cap < 1:
            raise ValueError('Invalid noncritical dispatch limits')
        OnlineCRCLNSConfig(replan_interval_s=self.replan_interval_s, budget_ms=self.budget_ms,
                          max_iters=self.search_iterations, max_items=self.search_items)


def _minimum_travel(engine, component, origin, target):
    """Allow independent bay and class choices to relax the loaded trip."""
    return min((distance for v in engine._planning_classes if v.permits(component, PAYLOAD_UNITS[component])
                for a in engine.topology.facilities[origin] for b in engine.topology.facilities[target]
                if (distance := engine.router.distance(v, a, b, state='loaded')) is not None), default=0.)


_CRITICAL = frozenset({'bogie', 'wheelset'})
_NONCRITICAL = frozenset({'coupler', 'brake_valve'})


def _matching_size(neighbors, excluded=None):
    """Find maximum cardinality by augmenting paths from each waiting job."""
    owner = {}

    def augment(job, seen):
        for carrier in neighbors[job]:
            if carrier == excluded or carrier in seen:
                continue
            seen.add(carrier)
            if carrier not in owner or augment(owner[carrier], seen):
                owner[carrier] = job
                return True
        return False

    return sum(augment(job, set()) for job in neighbors)


class CoReSchedJointController:
    """Observe committed, event-time evidence and propose only mutable guidance."""

    def __init__(self, config: CoReSchedJointConfig | None = None):
        """Initialize cloneable controller state without holding a writer reference."""
        self.config = config or CoReSchedJointConfig()
        cfg = self.config
        self._history = deque()
        self._wait_s = self._busy_s = 0.
        self.wait_share = 0.
        self.corridor_users = 0
        self.congested = False
        self._pressure_started = None
        self._last_wagon_offer = -float('inf')
        self._burst_until = -float('inf')
        self._last_reservation_deferral = -float('inf')
        self._parked_since = {}
        self._recalled_at = {}
        self._travel = {}
        self._counts = Counter()
        self._last_replan = -float('inf')
        self._max_search_ms = 0.
        self._search = OnlineCRCLNSCoordinator(OnlineCRCLNSConfig(
            replan_interval_s=cfg.replan_interval_s, budget_ms=cfg.budget_ms,
            max_iters=cfg.search_iterations, max_items=cfg.search_items))

    def account(self, start, end, *, waiting, busy):
        """Integrate elapsed carrier-seconds and trim the exact sliding window."""
        self._history.append((start, end, waiting, busy))
        self._wait_s += (end - start) * waiting
        self._busy_s += (end - start) * busy
        cut = end - self.config.congestion_window_s
        while self._history and self._history[0][0] < cut:
            left, right, wait, active = self._history.popleft()
            elapsed = min(cut, right) - left
            self._wait_s -= elapsed * wait
            self._busy_s -= elapsed * active
            if right > cut:
                self._history.appendleft((cut, right, wait, active))
        self.wait_share = self._wait_s / self._busy_s if self._busy_s > 1e-6 else 0.

    def observe_load(self, engine):
        """Update hysteresis from lagged wait share and current corridor activity."""
        busy = len(engine.agents) - len(engine.idle)
        self.corridor_users = sum(a.resource in engine._follow_meta or a.index < 0 or
                                  (a.steps and a.steps[a.index].milestone == 'reserved_wait')
                                  for a in engine.agents if a.job is not None)
        cfg = self.config
        pressure = (self.wait_share >= cfg.park_wait_threshold
                    and max(self.corridor_users, busy) >= cfg.congestion_trigger_busy)
        if pressure and self._pressure_started is None:
            self._pressure_started = engine.now
        elif not pressure:
            self._pressure_started = None
        if self.congested:
            self.congested = self.wait_share > cfg.recall_wait_threshold
        elif self._pressure_started is not None:
            self.congested = engine.now - self._pressure_started >= cfg.congestion_confirm_s
        self._counts['peak_corridor_users'] = max(self._counts['peak_corridor_users'], self.corridor_users)

    def _overinstalled(self, engine):
        return engine._headway_corridor_count == 1 and len(engine.agents) > self.config.single_trunk_fleet_knee

    def allows_home_dispatch(self, engine, agent, *, depart=None, job=None):
        """Leave excess tours uncommitted at home until the trunk can absorb them."""
        cfg = self.config
        trunk = engine._headway_corridor_count == 1
        if not cfg.enable_fleet_governor or not (trunk or self.congested) or not _home_parked(engine, agent.id):
            return True
        limit = (cfg.congested_active_limit if self.congested else
                 cfg.single_trunk_active_limit if self._overinstalled(engine) else len(engine.agents))
        busy = len(engine.agents) - len(engine.idle)
        reservation_delayed = depart is not None and depart - engine.now > cfg.congested_departure_wait_s
        if busy >= limit or reservation_delayed:
            self._last_reservation_deferral = engine.now
            self._counts['home_dispatch_deferrals'] += 1
            return False
        if cfg.enable_two_tier_trunk_v2 and job is not None:
            delayed = depart is not None and depart - engine.now > cfg.noncritical_departure_wait_s
            critical_pressure = busy >= cfg.noncritical_trunk_busy_cap and any(self._waiting_critical(engine))
            if (delayed or critical_pressure) and self._ample_noncritical(engine, job):
                self._counts['noncritical_trunk_deferrals'] += 1
                return False
        return True

    def govern(self, engine):
        """Hold legal home-parked carriers and recall cover for waiting demand."""
        cfg = self.config
        if not cfg.enable_fleet_governor:
            return
        original = engine._joint_guidance.paused_carriers
        paused = {aid for aid in original if _home_parked(engine, aid)}
        available = len(engine.agents) - len(engine._fleet_unavailable)
        limit = min(available, cfg.single_trunk_fleet_knee) if self._overinstalled(engine) else available
        if self.congested:
            limit = min(limit, cfg.congested_active_limit + len(PAYLOAD_UNITS))
        target = available - limit
        demands = _pause_demands(engine) if target or paused else ()
        idle = engine.idle - engine._fleet_unavailable
        immediate = set()
        for demand in sorted({(j.component, j.payload) for j in engine.pending.values() if j.released_s <= engine.now}):
            eligible = {i for i in idle if engine.agents[i].vehicle.permits(*demand)}
            if eligible and eligible <= paused:
                aid = min(eligible)
                paused.remove(aid)
                immediate.add(aid)
        if not _pause_coverage(engine, paused, demands):
            immediate.update(paused)
            paused.clear()
        for aid in sorted(paused):
            if len(paused) <= target:
                break
            if engine.now - self._parked_since.get(aid, engine.now) >= cfg.min_dwell_s:
                paused.remove(aid)
        for aid in sorted(idle - paused - immediate, reverse=True) if len(paused) < target else ():
            if len(paused) >= target:
                break
            if (engine.now - self._recalled_at.get(aid, -float('inf')) >= cfg.min_dwell_s
                    and _home_parked(engine, aid) and _pause_coverage(engine, paused | {aid}, demands)):
                paused.add(aid)
        if paused == original:
            return
        receipt = validate_and_commit_joint_proposal(engine, UnifiedJointProposal(
            engine.calendar.epoch, engine.now, paused_carriers=frozenset(paused)))
        if receipt.accepted:
            for aid in original - paused:
                self._parked_since.pop(aid, None)
                self._recalled_at[aid] = engine.now
            self._parked_since.update(dict.fromkeys(paused - original, engine.now))
            self._counts['parks'] += len(paused - original)
            self._counts['recalls'] += len(original - paused)
            self._counts['demand_recalls'] += len(immediate)
            self._counts['peak_paused'] = max(self._counts['peak_paused'], len(paused))
        else:
            self._counts[receipt.reason] += 1

    def _trip(self, engine, component, origin, target):
        key = component, origin, target
        if key not in self._travel:
            self._travel[key] = _minimum_travel(engine, *key)
        return self._travel[key]

    def _work(self, engine, wagon, stage, started=None):
        mandatory_only = (wagon.spec.id, engine._bogie_bay_aliases.get(stage, stage)) not in engine._rework_revealed
        work = engine._duration(wagon, stage, nominal=mandatory_only)
        return work if started is None else max(0., work - (engine.now - started))

    def _branch_path(self, engine, wagon, component, picked):
        branch = wagon.branches[component]
        nested_wheelset = component == 'wheelset' and engine.process_topology_mode == 'nested_blocks'
        upstream, downstream = ('bogie', 'bogie') if nested_wheelset else ('disassembly', 'assembly')
        out_phase, back_phase = ('nested_outbound', 'nested_return') if nested_wheelset else ('outbound', 'return')
        outbound = (self._trip(engine, component, upstream, component) if branch.outbound_arrival_s is None
                    and (component, out_phase) not in picked else 0.)
        back = self._trip(engine, component, component, downstream) if (component, back_phase) not in picked else 0.
        service = self._work(engine, wagon, component, branch.service_start_s) if branch.service_end_s is None else 0.
        return outbound + service + back

    def _remaining(self, engine, wagon):
        nested = engine.process_topology_mode == 'nested_blocks'
        wid = wagon.spec.id
        start_times = engine._op_start_s
        picked = {(a.job.component, a.job.phase) for a in engine.agents if a.job is not None
                  and a.job.wagon == wid and a.job.picked_s is not None}
        paths = {c: self._branch_path(engine, wagon, c, picked) for c in BRANCHES
                 if wagon.branches[c].returned_s is None
                 and not (nested and c == 'bogie' and wagon.branches[c].service_end_s is None)}
        wheel_path = paths.get('wheelset', 0.)
        if nested and wagon.branches['bogie'].service_end_s is None:
            done = engine._bogie_phase_done.get(wid, ())
            teardown = (self._work(engine, wagon, 'bogie_disassemble', start_times.get((wid, 'bogie_disassemble')))
                        if 'teardown_done' not in done else 0.)
            core = (self._work(engine, wagon, 'bogie_core', start_times.get((wid, 'bogie_core')))
                    if 'core_done' not in done else 0.)
            outbound = (self._trip(engine, 'bogie', 'disassembly', 'bogie')
                        if wagon.branches['bogie'].outbound_arrival_s is None and ('bogie', 'outbound') not in picked else 0.)
            reassembly = self._work(engine, wagon, 'bogie_reassemble', start_times.get((wid, 'bogie_reassemble')))
            paths['bogie'] = outbound + teardown + max(core, wheel_path) + reassembly + self._trip(engine, 'bogie', 'bogie', 'assembly')
        disassembly = (self._work(engine, wagon, 'disassembly', wagon.disassembly_start_s)
                       if wagon.disassembly_end_s is None else 0.)
        assembly = self._work(engine, wagon, 'assembly', wagon.assembly_start_s) if wagon.completed_s is None else 0.
        return disassembly + max(paths.values(), default=0.) + assembly, paths

    def remaining_lower_bound(self, engine, wagon):
        """Return an optimistic remaining critical-path duration for an arrived wagon."""
        if engine._exogenous_arrivals[wagon.spec.id] > engine.now:
            raise ValueError('Wagon has not reached the observation frontier')
        return self._remaining(engine, wagon)[0]

    def observe_arrival(self, now):
        """Remember a burst of arrivals after both offers have reached the writer."""
        if now - self._last_wagon_offer <= self.config.replan_interval_s:
            self._burst_until = now + self.config.arrival_deadline_s
        self._last_wagon_offer = now

    def admission(self, engine):
        """Release promptly below the knee and rank the arrived hold queue under pressure."""
        self.observe_load(engine)
        queue = engine._release_hold_queue
        cfg = self.config
        held_by_guard = (engine.now <= self._burst_until and
                         engine.now - self._last_reservation_deferral <= cfg.congestion_window_s)
        if not self.congested and not held_by_guard:
            return 0
        if engine.active_wagons >= cfg.congested_wip_limit:
            self._counts['pacer_deferrals'] += 1
            return None
        order = {wid: i for i, wid in enumerate(engine._joint_guidance.release_order)}
        def rank(i):
            wagon = queue[i]
            wid = wagon.spec.id
            age = engine.now - engine._exogenous_arrivals[wid]
            rem = self.remaining_lower_bound(engine, wagon)
            slack = cfg.arrival_deadline_s - age - rem
            if age >= cfg.max_bypass_age_s + cfg.arrival_deadline_s:
                return -1, -age, 0, wid
            return (0, slack, order.get(wid, len(order)), wid) if slack >= 0 else (1, rem, order.get(wid, len(order)), wid)
        self._counts['paced_admissions'] += 1
        return min(range(len(queue)), key=rank)

    def _urgency(self, engine, wagon, stage):
        remaining, paths = self._remaining(engine, wagon)
        arrival = engine._exogenous_arrivals[wagon.spec.id]
        slack = self.config.arrival_deadline_s - (engine.now - arrival) - remaining
        branch = engine._bogie_bay_aliases.get(stage, stage)
        seconds = paths.get(branch, 0.)
        siblings = [value for name, value in paths.items() if name != branch]
        if branch == 'wheelset' and engine.process_topology_mode == 'nested_blocks':
            siblings = [value for name, value in paths.items() if name not in {'wheelset', 'bogie'}]
        marginal = max(0., seconds - max(siblings, default=0.))
        downstream = 'bogie_reassemble' if branch == 'wheelset' and engine.process_topology_mode == 'nested_blocks' else 'assembly'
        bay = engine._wagon_facility(downstream, wagon)
        if (downstream, bay) in engine.facility_busy:
            marginal *= .25
        return .10 * min(900., marginal) + (.04 * max(0., 1800. - slack) if slack >= 0 else 0.)

    def branch_remaining_lb(self, engine, wagon, job, paths=None):
        """Return the observed downstream path of this leg through final assembly."""
        if paths is not None:
            work = paths.get(job.component, 0.)
        elif job.component in _NONCRITICAL:
            # A ready leg has no pickup yet. The earlier leg, if any, is
            # already reflected in the observed branch state.
            work = (self._branch_path(engine, wagon, job.component, ())
                    if wagon.branches[job.component].returned_s is None else 0.)
        else:
            work = self._remaining(engine, wagon)[1].get(job.component, 0.)
        if job.component == 'wheelset' and engine.process_topology_mode == 'nested_blocks':
            work += self._work(engine, wagon, 'bogie_reassemble') + self._trip(engine, 'bogie', 'bogie', 'assembly')
        return work + self._work(engine, wagon, 'assembly', wagon.assembly_start_s)

    def _branch_slack(self, engine, job, paths=None):
        arrived = engine._exogenous_arrivals.get(job.wagon, inf)
        if arrived > engine.now:
            return -inf, inf
        remaining = self.branch_remaining_lb(engine, engine.wagons[job.wagon], job, paths)
        return arrived + self.config.arrival_deadline_s - engine.now - remaining, remaining

    def _ample_noncritical(self, engine, job):
        return (job.component in _NONCRITICAL and job.released_s <= engine.now
                and engine.now - job.released_s < self.config.max_bypass_age_s
                and self._branch_slack(engine, job)[0] > self.config.noncritical_slack_threshold_s)

    def noncritical_bypass_s(self, engine, job):
        """First future time at which the current snapshot's protection could expire."""
        slack, _ = self._branch_slack(engine, job)
        cfg = self.config
        return min(job.released_s + cfg.max_bypass_age_s, engine.now + slack - cfg.noncritical_slack_threshold_s)

    @staticmethod
    def _waiting_critical(engine):
        return (job for job in engine.pending.values() if job.component in _CRITICAL
                and job.released_s <= engine.now)

    def scarcity_blocks(self, engine, jobs, agents, costs):
        """Return feasible pairs whose carrier is essential to current critical demand."""
        critical = tuple(self._waiting_critical(engine))
        if not critical:
            return set()
        ample = [job.id for job in jobs if self._ample_noncritical(engine, job)]
        if not ample:
            return set()
        neighbors = {job.id: tuple(a.id for a in agents if (a.id, job.id) in costs) for job in critical}
        full = _matching_size(neighbors)
        blocked = set()
        for aid in sorted({aid for eligible in neighbors.values() for aid in eligible}):
            pairs = {(aid, jid) for jid in ample if (aid, jid) in costs}
            if pairs and _matching_size(neighbors, aid) < full:
                blocked.update(pairs)
        self._counts['scarcity_guards'] += len(blocked)
        return blocked

    def _slack_station_index(self, engine, queue, stage):
        def rank(i):
            wagon = queue[i]
            wid = wagon.spec.id
            arrival = engine._exogenous_arrivals[wid]
            if arrival > engine.now:
                return 3, i
            entered = engine._joint_station_entered.get((wid, stage), arrival)
            spt = self._work(engine, wagon, stage), engine._wagon_due(wagon), wid
            if engine.now - entered >= self.config.max_bypass_age_s:
                return 0, entered, spt
            remaining = self.remaining_lower_bound(engine, wagon)
            slack = arrival + self.config.arrival_deadline_s - engine.now - remaining
            if slack < 0:
                return 2, spt
            baseline = (spt if engine.integrated_config.station_priority_mode == 'spt' and engine.hj_coopt is None
                        else engine._station_priority(wagon, stage))
            return 1, slack, remaining, baseline
        return min(range(len(queue)), key=rank)

    def station_priority(self, engine, queue, stage):
        """Choose the highest kitting priority within the station's aging bound."""
        if self.config.enable_slack_station_v2:
            return self._slack_station_index(engine, queue, stage)
        order = {op: i for i, op in enumerate(engine._joint_guidance.station_sequence)}
        def rank(i):
            wagon = queue[i]
            wid = wagon.spec.id
            entered = engine._joint_station_entered.get((wid, stage), engine._exogenous_arrivals[wid])
            baseline = engine._station_priority(wagon, stage)
            if self.config.enable_kitting_critical_chain and engine.now - entered >= self.config.max_bypass_age_s:
                return 0, entered, baseline
            bonus = self._urgency(engine, wagon, stage) if self.config.enable_kitting_critical_chain else 0.
            if (wid, stage) in order:
                bonus += 25. / (1 + order[wid, stage])
            return 1, baseline[0] - bonus, baseline
        return min(range(len(queue)), key=rank)

    def transport_priorities(self, engine, jobs, agents, costs):
        """Score ready legs and preserve scarce carriers for work they alone can cover."""
        if self.config.enable_branch_dispatch_v2:
            paths = {}
            ranks = {}
            for job in jobs:
                fifo = job.released_s, job.id
                arrival = engine._exogenous_arrivals.get(job.wagon, inf)
                if job.released_s > engine.now or (job.wagon in engine.wagons and arrival > engine.now):
                    ranks[job.id] = (3, *fifo)
                elif engine.now - job.released_s >= self.config.max_bypass_age_s:
                    ranks[job.id] = (0, *fifo)
                else:
                    if arrival <= engine.now and job.wagon not in paths:
                        paths[job.wagon] = self._remaining(engine, engine.wagons[job.wagon])[1]
                    slack, remaining = self._branch_slack(engine, job, paths.get(job.wagon))
                    ranks[job.id] = (1, slack, *fifo) if slack >= 0 else (2, remaining, *fifo)
            return ranks
        rank = {jid: i for i, jid in enumerate(engine._joint_guidance.carrier_priority)}
        if not self.config.enable_kitting_critical_chain and not rank:
            return {}
        job_ranks = {}
        prices = {}
        if self.config.enable_kitting_critical_chain and not self.config.enable_residual_scarcity_v2 and len(jobs) > 1:
            fleet = {a.id: (a.vehicle, engine.now) for a in agents}
            prices, _ = _hall_prices(engine.now, Counter(j.component for j in jobs), fleet)
        for job in jobs:
            wagon = engine.wagons.get(job.wagon)
            age = engine.now - job.released_s
            bonus = 25. / (1 + rank[job.id]) if job.id in rank else 0.
            if self.config.enable_kitting_critical_chain and wagon is not None:
                bonus += self._urgency(engine, wagon, job.component)
            aged = self.config.enable_kitting_critical_chain and age >= self.config.max_bypass_age_s
            job_ranks[job.id] = (0, job.released_s, job.id) if aged else (1, job.released_s - bonus, job.id)
            if prices and not aged:
                for agent in agents:
                    pair = agent.id, job.id
                    if pair in costs:
                        discount = 1. - min(.8, bonus / 180.)
                        costs[pair] += round(discount * min(24., 5. * prices.get((agent.id, job.component), 0.)))
        return job_ranks

    def _items(self, engine, snapshot, deadline):
        pending = {str(jid): j for jid, j in engine.pending.items()}
        operations = dict(next(row[1] for row in snapshot.details if row[0] == 'operation_tiers'))
        slots = self.config.search_items
        items = []
        for task in snapshot.tasks:
            if perf_counter() >= deadline:
                raise TimeoutError
            job = pending.get(task.task_id)
            if job is None or job.wagon is None or engine.commitment_guard.job_tier(engine, job) != TIER_UNCOMMITTED:
                continue
            wagon = engine.wagons[job.wagon]
            stage = ('bogie_disassemble' if job.component == 'bogie' and engine.process_topology_mode == 'nested_blocks'
                     else job.component)
            slack = engine._exogenous_arrivals[job.wagon] + self.config.arrival_deadline_s - engine.now
            slack -= self.remaining_lower_bound(engine, wagon)
            outbound = (job.phase in {'outbound', 'nested_outbound'} and stage in BRANCHES
                        and not (engine._couple_wheelset_line and job.component == 'wheelset'))
            bays = (job.destination, *[b for b in engine.topology.facilities.get(job.component, ())
                                      if outbound and b != job.destination and (stage, b) not in engine._bay_outages])
            choices = []
            for bay in bays[:4]:
                eta = min((d for v in engine._planning_classes if v.permits(job.component, job.payload)
                           and (d := engine.router.distance(v, job.origin, bay, state='loaded')) is not None), default=None)
                if eta is not None:
                    delay = sum(self._work(engine, w, stage) for w in engine.facility_queues.get((stage, bay), ())) if outbound else 0.
                    choices.append(StationChoice(bay, eta * (1. + self.wait_share), delay))
            if choices:
                items.append(RollingItem(job.wagon, stage, job.id, slack, choices[0].live_eta_s,
                                         self._work(engine, wagon, stage) if outbound else 0.,
                                         tuple(choices) if outbound else ()))
            if len(items) >= max(1, slots // 2):
                break
        for (stage, _), queue in engine.facility_queues.items():
            for wagon in queue:
                if perf_counter() >= deadline:
                    raise TimeoutError
                if len(items) >= slots - 2:
                    break
                wid = wagon.spec.id
                if operations.get(f'{wid}:{stage}') != TIER_UNCOMMITTED:
                    continue
                remaining = self.remaining_lower_bound(engine, wagon)
                slack = engine._exogenous_arrivals[wid] + self.config.arrival_deadline_s - engine.now - remaining
                items.append(RollingItem(wid, stage, None, slack, self._work(engine, wagon, stage)))
        release = {w.spec.id for w in engine._release_hold_queue[:max(0, slots - len(items))]}
        for wid in sorted(release):
            remaining = self.remaining_lower_bound(engine, engine.wagons[wid])
            slack = engine._exogenous_arrivals[wid] + self.config.arrival_deadline_s - engine.now - remaining
            items.append(RollingItem(wid, 'disassembly', None, slack, remaining))
        return tuple(items), release

    def replan(self, engine):
        """Search a fixed neighborhood and include validation in the cooperative deadline."""
        cfg = self.config
        if (not cfg.enable_joint_cvcr_search or engine._forecasting or
                engine.now < self._last_replan + cfg.replan_interval_s or not
                (engine.pending or engine._release_hold_queue or any(engine.facility_queues.values()))):
            return
        self._last_replan = engine.now
        start = perf_counter()
        deadline = start + cfg.budget_ms / 1000.
        self._counts['replans'] += 1
        reason = 'no_improvement'
        try:
            snapshot = export_native_snapshot(engine)
            items, release = self._items(engine, snapshot, deadline)
            candidate = self._search.improving_repair(items, deadline)
            if candidate is not None:
                order, stations = candidate
                operations, jobs, releases, bays = [], [], [], []
                for index in order:
                    item = items[index]
                    if item.job_id is None:
                        if item.wagon_id in release and item.stage == 'disassembly':
                            releases.append(item.wagon_id)
                        else:
                            operations.append((item.wagon_id, item.stage))
                    else:
                        jobs.append(item.job_id)
                        if stations[index]:
                            bays.append(((item.wagon_id, item.stage), item.stations[stations[index]].station))
                proposal = UnifiedJointProposal(snapshot.version['reservation'], snapshot.tick, tuple(operations),
                                                tuple(jobs), tuple(releases), tuple(bays))
                reason = validate_and_commit_joint_proposal(engine, proposal, deadline_s=deadline).reason
            if reason != 'accepted' and perf_counter() >= deadline:
                reason = 'deadline_exceeded'
        except TimeoutError:
            reason = 'deadline_exceeded'
        self._counts[reason] += 1
        self._max_search_ms = max(self._max_search_ms, (perf_counter() - start) * 1000.)

    def audit(self):
        """Return observed action and search counts, including stale and expired proposals."""
        keys = ('parks', 'recalls', 'demand_recalls', 'peak_paused', 'peak_corridor_users', 'pacer_deferrals',
                'paced_admissions', 'home_dispatch_deferrals', 'replans', 'accepted', 'no_improvement', 'deadline_exceeded', 'stale_epoch',
                'stale_tick', 'hard_tier_violation', 'invalid_station', 'unsafe_carrier_pause')
        if self.config.enable_residual_scarcity_v2:
            keys += ('scarcity_guards',)
        if self.config.enable_two_tier_trunk_v2:
            keys += ('noncritical_trunk_deferrals',)
        return {**{key: self._counts[key] for key in keys}, 'max_search_ms': self._max_search_ms,
                'rolling_wait_share': self.wait_share, 'congested': self.congested}
