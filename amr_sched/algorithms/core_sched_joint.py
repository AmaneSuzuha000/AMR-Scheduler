"""Causal joint control of wagon admission, station queues and guarded transport."""

from collections import Counter, deque
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from math import inf, isfinite
from time import perf_counter

from amr_sched.algorithms.bmf_fj import _hall_prices
from amr_sched.algorithms.online_crc_lns import (
    OnlineCRCLNSConfig,
    OnlineCRCLNSCoordinator,
    RollingItem,
    StationChoice,
)
from amr_sched.cvcr.commitment import TIER_UNCOMMITTED
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.unified_runtime.cvcr_bridge import (
    UnifiedJointProposal,
    _home_parked,
    _pause_coverage,
    _pause_demands,
    export_native_snapshot,
    validate_and_commit_joint_proposal,
    validate_and_commit_m4_counterfactual,
    m4_telemetry,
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
    enable_online_m4: bool | None = None
    enable_proactive_bottleneck_governor: bool = False
    proactive_risk_enter: float = .72
    proactive_risk_exit: float = .55
    proactive_min_dwell_s: float = 180.0

    m4_eval_mode: str = 'rcpsp'
    enable_m4_independent_deta_priority: bool = False
    enable_m4_binding_queue_priority: bool = False
    enable_m4_counterfactual_gate: bool = False
    m4_counterfactual_horizon_s: float = 1800.0
    m4_counterfactual_budget_ms: float = 120.0

    def __post_init__(self):
        """Check that hysteresis and controller budgets have valid ranges."""
        if not 0 <= self.recall_wait_threshold < self.park_wait_threshold <= 1:
            raise ValueError('Invalid congestion hysteresis band')
        if not 0 <= self.proactive_risk_exit < self.proactive_risk_enter <= 1:
            raise ValueError('Invalid proactive bottleneck hysteresis band')
        if not isfinite(self.proactive_min_dwell_s) or self.proactive_min_dwell_s <= 0:
            raise ValueError('Proactive bottleneck minimum dwell must be positive')
        if min(self.congestion_window_s, self.min_dwell_s, self.single_trunk_fleet_knee,
               self.single_trunk_active_limit, self.congested_active_limit, self.congested_departure_wait_s,
               self.congestion_trigger_busy, self.congestion_confirm_s, self.congested_wip_limit,
               self.max_bypass_age_s, self.arrival_deadline_s) <= 0:
            raise ValueError('CoRe-Sched time and concurrency limits must be positive')
        if min(self.noncritical_slack_threshold_s, self.noncritical_departure_wait_s) < 0 or self.noncritical_trunk_busy_cap < 1:
            raise ValueError('Invalid noncritical dispatch limits')
        OnlineCRCLNSConfig(replan_interval_s=self.replan_interval_s, budget_ms=self.budget_ms,
                          max_iters=self.search_iterations, max_items=self.search_items)


class ProductiveCalendar:
    """Invert a finite set of productive wall-clock intervals in logarithmic time."""

    def __init__(self, working_intervals: tuple[tuple[float, float], ...], rate: float = 1.0):
        if not isfinite(rate) or rate <= 0:
            raise ValueError('rate must be positive and finite')
        normalized = sorted((float(start), float(end)) for start, end in working_intervals if end > start)
        for previous, current in zip(normalized, normalized[1:]):
            if current[0] < previous[1]:
                raise ValueError('working intervals must be disjoint')
        self.working_intervals = tuple(normalized)
        self.rate = float(rate)
        self._starts = tuple(start for start, _ in normalized)
        self._ends = tuple(end for _, end in normalized)
        self._prefix = [0.]
        for start, end in normalized:
            self._prefix.append(self._prefix[-1] + (end - start) * self.rate)

    def _productive_to(self, value: float) -> float:
        if not self._starts:
            return 0.
        index = bisect_right(self._starts, value) - 1
        if index < 0:
            return 0.
        if value >= self._ends[index]:
            return self._prefix[index + 1]
        return self._prefix[index] + max(0., value - self._starts[index]) * self.rate

    def productive_elapsed(self, start_s: float, end_s: float) -> float:
        if end_s <= start_s:
            return 0.
        return max(0., self._productive_to(float(end_s)) - self._productive_to(float(start_s)))

    def completion_time(self, start_s: float, remaining_work: float) -> float:
        if remaining_work <= 0:
            return float(start_s)
        target = self._productive_to(float(start_s)) + float(remaining_work)
        if not self._prefix or target > self._prefix[-1]:
            return float('inf')
        index = bisect_left(self._prefix, target, lo=1) - 1
        return self._starts[index] + (target - self._prefix[index]) / self.rate


def productive_completion(intervals, start, work):
    """Invert productive work over sorted disjoint working intervals."""
    return ProductiveCalendar(tuple(intervals)).completion_time(start, work)


def resolve_operation_spec(engine, wagon, stage):
    """Resolve a live operation through the canonical RF-MARS branch schema."""
    aliases = getattr(engine, '_bogie_bay_aliases', {})
    canonical = aliases.get(stage, stage)
    productive = set(BRANCHES) | {'disassembly', 'assembly'} | set(aliases)
    if canonical not in BRANCHES and canonical not in {'disassembly', 'assembly'}:
        raise ValueError(f'Unknown productive stage: {stage}')
    op_id = f'{wagon.spec.id}:{stage}'
    bays = tuple(engine.topology.facilities.get(canonical, ()))
    capacity = max(1, int(getattr(engine, '_bay_capacities', {}).get(canonical, 1)))
    remaining = engine._duration(wagon, stage)
    predecessors = ()
    if stage in {'bogie_core', 'wheelset'}:
        predecessors = (f'{wagon.spec.id}:bogie_disassemble',)
    elif stage == 'bogie_reassemble':
        predecessors = (f'{wagon.spec.id}:bogie_core', f'{wagon.spec.id}:wheelset')
    return op_id, canonical, bays, remaining, predecessors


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
        self._proactive_active = False
        self._proactive_changed_at = -float('inf')
        self._last_replan = -float('inf')
        self._max_search_ms = 0.
        self.proposal_latencies_ms = []
        self._search = OnlineCRCLNSCoordinator(OnlineCRCLNSConfig(
            replan_interval_s=cfg.replan_interval_s, budget_ms=cfg.budget_ms,
            max_iters=cfg.search_iterations, max_items=cfg.search_items, m4_eval_mode=cfg.m4_eval_mode))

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
        self._engine = engine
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
            engine.calendar.epoch, engine.now, paused_carriers=frozenset(paused), source='governor'))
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
        if started is None:
            return work
        counters = getattr(engine, '_productive_work_done', {})
        done = counters.get((wagon.spec.id, stage)) if hasattr(counters, 'get') else None
        if done is not None:
            return max(0., work - float(done))
        calendar_work = getattr(engine, '_productive_work_since', None)
        if callable(calendar_work):
            return max(0., work - float(calendar_work(wagon.spec.id, stage, started, engine.now)))
        calendar = getattr(engine, 'shift_calendar', None)
        if calendar is not None and hasattr(calendar, 'windows'):
            intervals = tuple(calendar.windows(started, engine.now))
            if intervals:
                productive = ProductiveCalendar(intervals)
                return max(0., work - productive.productive_elapsed(started, engine.now))
        return max(0., work - (engine.now - started))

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

    def _proactive_admission_pressure(self, engine):
        """Apply causal forecast pressure through the existing release admission actuator."""
        cfg = self.config
        if not cfg.enable_proactive_bottleneck_governor or getattr(engine, '_forecasting', False):
            return False, 0.0
        predictor = getattr(engine, '_bottleneck_predictor', None)
        if predictor is None:
            return False, 0.0
        refresh = getattr(engine, '_refresh_bottleneck_predictor', None)
        if refresh is not None:
            refresh()
        risk = predictor.pressure_risk()
        if not isfinite(risk):
            return False, 0.0
        risk = max(0.0, min(1.0, risk))
        now = engine.now
        dwell_met = now - self._proactive_changed_at >= cfg.proactive_min_dwell_s
        if self._proactive_active:
            if risk <= cfg.proactive_risk_exit and dwell_met:
                self._proactive_active = False
                self._proactive_changed_at = now
        elif risk >= cfg.proactive_risk_enter and dwell_met:
            self._proactive_active = True
            self._proactive_changed_at = now
            self._counts['proactive_m1_activations'] += 1
        if not self._proactive_active:
            return False, risk
        oldest_age = max((now - engine._exogenous_arrivals.get(wagon.spec.id, now)
                          for wagon in engine._release_hold_queue), default=0.0)
        if oldest_age >= cfg.max_bypass_age_s:
            self._counts['proactive_m1_age_protected'] += 1
            return False, risk
        forecast = predictor.predict().to_dict()
        if engine._release_hold_queue and any(row['starved_share'] >= .25
                                             for row in forecast['apm_stations']):
            self._counts['proactive_m1_suppressed_starvation'] += 1
            return False, risk
        return True, risk

    def admission(self, engine):
        self._engine = engine
        """Release promptly below the knee and rank the arrived hold queue under pressure."""
        self.observe_load(engine)
        proactive_pressure, proactive_risk = self._proactive_admission_pressure(engine)
        queue = engine._release_hold_queue
        cfg = self.config
        held_by_guard = (engine.now <= self._burst_until and
                         engine.now - self._last_reservation_deferral <= cfg.congestion_window_s)
        if not self.congested and not held_by_guard and not proactive_pressure:
            return 0
        admission_limit = cfg.congested_wip_limit
        if proactive_pressure:
            admission_limit = min(admission_limit, max(1, int(cfg.congested_wip_limit *
                                                               (1.0 - .35 * proactive_risk))))
        if engine.active_wagons >= admission_limit:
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
            if self.config.enable_m4_binding_queue_priority and (wid, stage) in order:
                return 1, 0, order[wid, stage], baseline
            if (wid, stage) in order:
                bonus += 25. / (1 + order[wid, stage])
            return 1, 1, baseline[0] - bonus, baseline
        return min(range(len(queue)), key=rank)

    def transport_priorities(self, engine, jobs, agents, costs):
        """Return DETA-compatible lexicographic ranks for ready transport legs."""
        rank = {jid: i for i, jid in enumerate(engine._joint_guidance.carrier_priority)}
        independent = self.config.enable_m4_independent_deta_priority and bool(rank)
        if not self.config.enable_branch_dispatch_v2 and not independent:
            return {}
        if self.config.enable_branch_dispatch_v2 and not independent:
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
        ranks = {}
        for job in jobs:
            age = engine.now - job.released_s
            aged = age >= self.config.max_bypass_age_s
            if aged:
                ranks[job.id] = (0, job.released_s, job.id)
            elif job.id in rank:
                ranks[job.id] = (1, rank[job.id], job.released_s, job.id)
            else:
                ranks[job.id] = (2, job.released_s, job.id)
            if job.id in rank:
                eta_weight = 1.0 + 0.15 / (1 + rank[job.id])
                for agent in agents:
                    pair = agent.id, job.id
                    if pair in costs:
                        costs[pair] *= eta_weight
        return ranks

    def _items(self, engine, snapshot, deadline):
        pending = {str(jid): j for jid, j in engine.pending.items()}
        operations = dict(next(row[1] for row in snapshot.details if row[0] == 'operation_tiers'))
        slots = self.config.search_items
        items = []
        for task in snapshot.tasks:
            if perf_counter() >= deadline:
                raise TimeoutError
            job = pending.get(task.task_id)
            if (job is None or job.wagon is None or job.released_s > engine.now
                    or engine._exogenous_arrivals[job.wagon] > engine.now
                    or engine.commitment_guard.job_tier(engine, job) != TIER_UNCOMMITTED):
                continue
            wagon = engine.wagons[job.wagon]
            stage = ('bogie_disassemble' if job.component == 'bogie' and engine.process_topology_mode == 'nested_blocks'
                     else job.component)
            slack = engine._exogenous_arrivals[job.wagon] + self.config.arrival_deadline_s - engine.now
            slack -= self.remaining_lower_bound(engine, wagon)
            canonical = engine._bogie_bay_aliases.get(stage, stage)
            outbound = (job.phase in {'outbound', 'nested_outbound'} and canonical in BRANCHES
                        and not (engine._couple_wheelset_line and job.component == 'wheelset'
                                 and len(engine.topology.facilities.get('wheelset', ())) <= 1)
                         and (job.wagon, canonical) not in engine._station_pins)
            bays = (job.destination, *[b for b in engine.topology.facilities.get(canonical, ())
                                      if outbound and b != job.destination and (stage, b) not in engine._bay_outages])
            choices = []
            for bay in bays[:4]:
                eta = min((d for v in engine._planning_classes if v.permits(job.component, job.payload)
                           and (d := engine.router.distance(v, job.origin, bay, state='loaded')) is not None), default=None)
                if eta is not None:
                    delay = max((end - engine.now for _, op, b, _, end in engine.process_intervals
                                 if op == stage and b == bay and end > engine.now), default=0.)
                    capacity = engine._bay_capacity_for(stage, bay)
                    slot_available = tuple(end - engine.now for _, op, b, _, end in engine.process_intervals
                                          if op == stage and b == bay and end > engine.now)
                    choices.append(StationChoice(bay, eta * (1. + self.wait_share), delay,
                                                 capacity=capacity, slot_available_in_s=slot_available))
            if choices:
                items.append(RollingItem(job.wagon, stage, job.id, slack, choices[0].live_eta_s,
                                         self._work(engine, wagon, stage) if outbound else 0.,
                                         tuple(choices) if outbound else ()))
            if len(items) >= max(1, slots // 2):
                break
        for (stage, bay), queue in engine.facility_queues.items():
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
                delay = max((end - engine.now for _, op, b, _, end in engine.process_intervals
                             if op == stage and b == bay and end > engine.now), default=0.)
                canonical_q = engine._bogie_bay_aliases.get(stage, stage)
                cap_q = engine._bay_capacity_for(stage, bay)
                slots_q = tuple(end - engine.now for _, op, b, _, end in engine.process_intervals
                                if op == stage and b == bay and end > engine.now)
                items.append(RollingItem(wid, stage, None, slack, 0., self._work(engine, wagon, stage),
                                         (StationChoice(bay, 0., delay, capacity=cap_q, slot_available_in_s=slots_q),)))
        release = {w.spec.id for w in engine._release_hold_queue[:max(0, slots - len(items))]}
        for wid in sorted(release):
            remaining = self.remaining_lower_bound(engine, engine.wagons[wid])
            slack = engine._exogenous_arrivals[wid] + self.config.arrival_deadline_s - engine.now - remaining
            items.append(RollingItem(wid, 'disassembly', None, slack, remaining))
        return tuple(items), release

    def replan(self, engine):
        self._engine = engine
        """Search a fixed neighborhood and include validation in the cooperative deadline."""
        cfg = self.config
        enabled = cfg.enable_joint_cvcr_search if cfg.enable_online_m4 is None else cfg.enable_online_m4
        if (not enabled or engine._forecasting or
                engine.now < self._last_replan + cfg.replan_interval_s or not
                (engine.pending or engine._release_hold_queue or any(engine.facility_queues.values()))):
            return
        self._last_replan = engine.now
        start = perf_counter()
        det_budget = bool(getattr(engine, '_deterministic_v400_budget', False))
        deadline = float('inf') if det_budget else (start + cfg.budget_ms / 1000.)
        m4_deadline = None if det_budget else (start + cfg.m4_counterfactual_budget_ms / 1000.)
        self._counts['replans'] += 1
        reason = 'no_improvement'
        snapshot = None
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
                        if stations[index] and item.stage in {'disassembly', 'assembly'}:
                            bays.append(((item.wagon_id, item.stage), item.stations[stations[index]].station))
                proposal = UnifiedJointProposal(snapshot.version['reservation'], snapshot.tick, tuple(operations),
                                                tuple(jobs), tuple(releases), tuple(bays),
                                                execution_frontier_digest=snapshot.execution_frontier_digest,
                                                compute_ms=(perf_counter() - start) * 1000.,
                                                budget_exhausted=(False if det_budget else perf_counter() >= deadline))
                receipt = (validate_and_commit_m4_counterfactual(
                    engine, proposal, horizon_s=cfg.m4_counterfactual_horizon_s,
                    deadline_s=m4_deadline)
                    if cfg.enable_m4_counterfactual_gate else
                    validate_and_commit_joint_proposal(engine, proposal, deadline_s=(None if det_budget else deadline)))
                reason = receipt.reason
            if reason == 'no_improvement' and not det_budget and perf_counter() >= deadline:
                raise TimeoutError('Online M4 review deadline reached')
        except TimeoutError:
            reason = 'deadline_exceeded'
            if snapshot is not None:
                expired = UnifiedJointProposal(snapshot.version['reservation'], snapshot.tick,
                    execution_frontier_digest=snapshot.execution_frontier_digest,
                    compute_ms=(perf_counter() - start) * 1000., budget_exhausted=True)
                reason = validate_and_commit_joint_proposal(engine, expired).reason
        self._counts[reason] += 1
        elapsed = (perf_counter() - start) * 1000.
        self.proposal_latencies_ms.append(elapsed)
        self._max_search_ms = max(self._max_search_ms, elapsed)

    def audit(self):
        """Return observed action and search counts, including stale and expired proposals."""
        keys = ('parks', 'recalls', 'demand_recalls', 'peak_paused', 'peak_corridor_users', 'pacer_deferrals',
                'paced_admissions', 'home_dispatch_deferrals', 'replans', 'accepted', 'no_improvement', 'deadline_exceeded', 'stale_epoch',
                'stale_tick', 'hard_tier_violation', 'invalid_station', 'unsafe_carrier_pause')
        if self.config.enable_residual_scarcity_v2:
            keys += ('scarcity_guards',)
        if self.config.enable_two_tier_trunk_v2:
            keys += ('noncritical_trunk_deferrals',)
        proactive = ({key: self._counts[key] for key in (
            'proactive_m1_activations', 'proactive_m1_suppressed_starvation', 'proactive_m1_age_protected')}
                     if self.config.enable_proactive_bottleneck_governor else {})
        return {**{key: self._counts[key] for key in keys}, **proactive,
                'accepted_proposals': self._counts['accepted'],
                **{f'rejected_{key}': self._counts[key] for key in ('stale_epoch', 'stale_tick', 'frontier_drift', 'budget_exhausted')},
                'makespan_est': self._search.makespan_est, 'tardiness_est': self._search.tardiness_est,
                'objective_delta': self._search.objective_delta, 'dirty_ratio': self._search.dirty_ratio,
                'max_search_ms': self._max_search_ms,
                'rolling_wait_share': self.wait_share, 'congested': self.congested,
                 'm4_telemetry': m4_telemetry(getattr(self, '_engine', None)) if getattr(self, '_engine', None) is not None else {}}
