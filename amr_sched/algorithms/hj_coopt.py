"""Guarded rolling-horizon production and carrier assignment policy."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from statistics import mean

from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS


@dataclass(frozen=True)
class HJCoOptConfig:
    enable_release_pacing: bool = True
    enable_adaptive_admission: bool = True
    enable_coupled_station_priority: bool = True
    enable_chain_agv_dispatch: bool = True
    static_wip: int = 16
    min_wip: int = 5
    review_s: int = 180
    lookahead_s: int = 3600
    urgency_scale: float = 0.18
    reserve_rework_slots: int = 2
    chain_candidates: int = 5
    enable_kit_3h_wip_control: bool = False
    enable_cvcr_preempt_gate: bool = False
    enable_pdg_recovery: bool = False
    enable_bottleneck_intervention: bool = False
    enable_traffic_production_feedback: bool = False
    enable_regime_gated_feedback: bool = False
    enable_kitting_balanced_dispatch: bool = False
    enable_mix_guarded_chaining: bool = False

    def __post_init__(self):
        if not 0 < self.min_wip <= self.static_wip or min(self.review_s, self.lookahead_s, self.chain_candidates) <= 0:
            raise ValueError('Invalid HJ-CoOpt bounds')
        if self.urgency_scale < 0 or not 0 <= self.reserve_rework_slots < self.min_wip:
            raise ValueError('Invalid HJ-CoOpt weights or reserve')


class HJCoOpt:
    """Score feasible choices, leaving the plant's capacity and reservation checks intact."""

    def __init__(self, config):
        self.config = config
        self.actions = Counter()
        self._pacing_clamp = False
        self._bottleneck = None
        self._last_forecast = -float('inf')

    def corridor_delay(self, engine):
        return min(900., mean(engine._guard_waits_s[-24:])) if engine._guard_waits_s else 0.

    def is_severe_regime(self, engine):
        """True iff a genuine structural shop disruption (bay outage or WMS material hold) is active."""
        return bool(engine._bay_outages or engine._material_held_wagons)

    def traffic_pressure(self, engine):
        """Seconds of recent guarded departure delay plus the live corridor price."""
        if not self.config.enable_traffic_production_feedback:
            return 0.
        engine._meso.update(engine.calendar, engine.now)
        return self.corridor_delay(engine) + 60. * engine._meso.diagnostics.get('max_price', 0.)

    def traffic_match_cost(self, engine, agent, job, cache):
        """Bounded causal ETA and spur demand on a compatible carrier-job pair."""
        key = agent.vehicle, agent.home, job.origin, job.destination, job.component
        if key not in cache:
            load = engine.router.distance(agent.vehicle, job.origin, job.destination)
            if load is None:
                return float('inf')
            window = min(self.config.lookahead_s, 900)
            spur_delay = 0.
            for node in (job.origin, job.destination):
                resource = f'node:{node}'
                for start, end, _ in engine.calendar.bookings.get(resource, ()):
                    if start >= engine.now + window:
                        break
                    spur_delay += max(0., min(end, engine.now + window) - max(start, engine.now))
            # The same cut supplies observed T4 delivery ETA and committed berth/spur work.
            eta = engine._traffic_etas.get(key, load)
            cache[key] = .18 * min(window, max(0., eta - load) + spur_delay)
        return cache[key]

    def recovery_score(self, engine, agent, job, cache):
        return (self.traffic_match_cost(engine, agent, job, cache)
                + engine._dispatch_slot_toll(agent, job, cache))

    def projection(self, engine, wagon, stage):
        remaining, queue_s, paths = engine._downstream_context(wagon, stage)
        idle = engine.idle - engine._fleet_unavailable
        component = stage if stage in PAYLOAD_UNITS else ('bogie' if stage.startswith('bogie_') else 'wheelset')
        compatible_idle = any(engine.agents[i].vehicle.permits(component, PAYLOAD_UNITS[component]) for i in idle)
        readiness = 0 if compatible_idle else 300
        slack = engine._wagon_due(wagon) - engine.now - remaining - queue_s - self.corridor_delay(engine) - readiness
        return slack, queue_s, max(paths.values(), default=0.), readiness

    def admission(self, engine):
        cfg = self.config
        recovery = getattr(engine, '_dynamic_recovery', None)
        cap = cfg.static_wip
        if cfg.enable_adaptive_admission:
            available = len(engine.agents) - len(engine._fleet_unavailable)
            idle = engine.idle - engine._fleet_unavailable
            frame_idle = sum(engine.agents[i].vehicle.name == 'Frame_AGV' for i in idle)
            pressure = self.corridor_delay(engine) // 300 + len(engine.pending) // max(4, available // 4)
            reserve = 0
            if recovery is None and engine.process_topology_mode == 'nested_blocks':
                reserve = min(cfg.reserve_rework_slots, sum(
                    engine.wagons[wid].completed_s is None and engine.has_class_rework(wid, 'wheelset')
                    and wid not in engine._nested_wheelset_returned for wid in engine._wagon_admitted_s))
            flow_divisor = 3 if recovery is not None and (recovery.recovering or recovery.surge
                                                          or engine._has_release_pressure()) else 4
            cap = max(cfg.min_wip, min(cap, max(cfg.min_wip + 1, available // flow_divisor))
                      - int(pressure) - int(frame_idle == 0) - reserve)
        if engine.active_wagons >= cap:
            self.actions['cap_defer'] += 1
            return None
        eligible = [i for i, wagon in enumerate(engine._release_hold_queue)
                    if recovery is None or not recovery.blocked(engine, wagon)]
        if recovery is not None:
            protected = [i for i in eligible if recovery.age_protected(engine, engine._release_hold_queue[i])]
            if protected:
                return min(protected, key=lambda i: (engine._exogenous_arrivals[engine._release_hold_queue[i].spec.id], i))
        if not cfg.enable_release_pacing:
            return eligible[0] if eligible else None
        ranked = []
        for i in eligible:
            wagon = engine._release_hold_queue[i]
            slack, queue_s, _, _ = self.projection(engine, wagon, 'disassembly')
            age = engine.now - engine._exogenous_arrivals[wagon.spec.id]
            if (not (recovery and (recovery.recovering or recovery.surge))
                    and not (cfg.enable_traffic_production_feedback and cfg.enable_bottleneck_intervention)
                    and engine.active_wagons >= cfg.min_wip and queue_s + self.corridor_delay(engine) > cfg.lookahead_s
                    and age < cfg.lookahead_s and slack > 0):
                continue
            duration = engine._duration(wagon, 'disassembly')
            boost = (engine._online_crc_lns.wagon_priority_boost.get(wagon.spec.id, 0.)
                     if getattr(engine, '_online_crc_lns', None) else 0.)
            work_cost = 0.
            age_weight = .25
            if recovery is not None:
                age_weight += .25 * min(1., age / recovery.admission_age_guard_s)
                remaining, _, _ = engine._downstream_context(wagon, 'disassembly')
                work_cost = recovery.admission_cost(engine, remaining)
            ranked.append((duration + .12 * max(-cfg.lookahead_s, slack) - age_weight * age - boost + work_cost, i))
        if not ranked:
            self.actions['pacing_defer'] += 1
            return None
        index = min(ranked)[1]
        self.actions['paced_selection'] += 1
        if cfg.enable_kit_3h_wip_control:
            index = self.protect_window(engine, ranked, index)
        if recovery is None and cfg.enable_bottleneck_intervention and self.preventive_pacing(engine, index):
            return None
        return index

    def protect_window(self, engine, ranked, baseline):
        # Use baseline ranking unless there is a feasible, near-window alternative.
        # Restrict edits to a small shortlist and leave the original external clock untouched.
        self.actions['kit_3h_reviews'] += 1
        if len(ranked) < 2 or engine._material_held_wagons:
            self.actions['kit_3h_baseline_fallback'] += 1
            return baseline
        best = []
        for _, index in sorted(ranked)[:3]:
            wagon = engine._release_hold_queue[index]
            remaining, queued, _ = engine._downstream_context(wagon, 'disassembly')
            travel_risk = self.corridor_delay(engine)
            age = engine.now - engine._exogenous_arrivals[wagon.spec.id]
            service_budget = 10800 - remaining - queued - travel_risk
            arrival_budget = service_budget - age
            if arrival_budget >= 0 and service_budget >= 0:
                best.append((arrival_budget, index))
        if not best:
            self.actions['kit_3h_baseline_fallback'] += 1
            return baseline
        slack, index = min(best)
        if index != baseline and slack < self.config.review_s:
            self.actions['kit_3h_protected'] += 1
            return index
        self.actions['kit_3h_baseline_fallback'] += 1
        return baseline

    def on_regime_recovery(self, engine) -> None:
        """Clear regime-gated pacing clamp immediately when the final bay outage or stockout resolves."""
        if self.config.enable_regime_gated_feedback and self.config.enable_traffic_production_feedback:
            if not self.is_severe_regime(engine):
                self._pacing_clamp = False

    def preventive_pacing(self, engine, index):
        if self.config.enable_regime_gated_feedback and self.config.enable_traffic_production_feedback:
            if not self.is_severe_regime(engine):
                self._pacing_clamp = False
                return False
        wagon = engine._release_hold_queue[index]
        # Forecast queued plus active machine work per parallel slot at the next review.
        if engine.now >= self._last_forecast + self.config.review_s:
            self._last_forecast = engine.now
            pressures = Counter()
            for (stage, bay), queue in engine.facility_queues.items():
                if stage not in {'disassembly', 'assembly'} and queue:
                    slots = engine._bay_capacities.get(stage, 1)
                    pressures[stage, bay] += sum(engine._duration(w, stage) for w in queue) / slots
            active_bottlenecks = {key for key, pressure in pressures.items() if pressure > 0}
            for _, stage, bay, _, end in engine.process_intervals:
                if end > engine.now and (stage, bay) in active_bottlenecks:
                    pressures[stage, bay] += (end - engine.now) / engine._bay_capacities.get(stage, 1)
            self._bottleneck = max(sorted(pressures), key=pressures.get) if pressures else None
            pressure = pressures.get(self._bottleneck, 0.) + self.traffic_pressure(engine)
            if self.config.enable_traffic_production_feedback:
                _, queue_s, _ = engine._downstream_context(wagon, 'disassembly')
                pressure += min(1200., queue_s)
                pressure += min(600., 60. * sum(job.phase == 'urgent' for job in engine.pending.values()))
                pressure += sum(min(300., max(0., end - engine.now)) for end in engine._bay_outages.values())
                pressure += min(900., 120. * len(engine._material_held_wagons))
            band = self.config.lookahead_s
            if self.config.enable_traffic_production_feedback:
                band = 900. if self.config.enable_regime_gated_feedback else 350.
            if self.config.enable_regime_gated_feedback and self.config.enable_traffic_production_feedback:
                # Only engage traffic-production pacing under genuine shock/severe-congestion regimes
                # so healthy steady-state production (e.g. R1) is never falsely throttled.
                severe_regime = self.is_severe_regime(engine)
                self._pacing_clamp = bool(severe_regime and pressure > band * (.85 if self._pacing_clamp else 1.15))
            else:
                self._pacing_clamp = pressure > band * (.8 if self._pacing_clamp else 1.2)
            self.actions['bottleneck_forecasts'] += 1
        # Keep a feasible-wagon fallback and avoid release starvation.
        remaining, _, _ = engine._downstream_context(wagon, 'disassembly')
        age = engine.now - engine._exogenous_arrivals[wagon.spec.id]
        defer = (self._pacing_clamp and engine.active_wagons >= self.config.min_wip + 1
                 and remaining + age > 10800 and age < self.config.lookahead_s)
        if self.config.enable_traffic_production_feedback:
            urgency = engine._wagon_due(wagon) - engine.now
            urgent = urgency <= min(remaining + self.config.review_s, 2700.)
            wip_floor = self.config.min_wip if self.config.enable_regime_gated_feedback else max(2, self.config.min_wip // 2)
            defer = (self._pacing_clamp and engine.active_wagons >= wip_floor
                     and (defer or not urgent) and age < min(self.config.lookahead_s, 900.))
        self.actions['preventive_deferrals'] += bool(defer)
        return defer

    def station_priority(self, engine, wagon, stage, duration):
        due = engine._wagon_due(wagon)
        if not self.config.enable_coupled_station_priority:
            return duration, due, wagon.spec.id
        from amr_sched.unified_runtime.integrated_model import PROFILES

        weight = PROFILES[engine._repair_classes[wagon.spec.id]].tardiness_weight
        slack, queued, critical, readiness = self.projection(engine, wagon, stage)
        window = self.config.lookahead_s
        marginal = weight * max(-window, min(window, -slack))
        score = duration - self.config.urgency_scale * (marginal + .30 * critical - .45 * queued - readiness)
        self.actions['coupled_station_score'] += 1
        return score, due, wagon.spec.id

    @staticmethod
    def mix_deficits(engine, jobs):
        """Relative shortfall at the current cut, including committed work."""
        groups = getattr(engine, 'od_groups', {})
        recipe = getattr(engine, 'demand', ())
        job_groups = {}
        deficits = dict.fromkeys((job.id for job in jobs), 0.)
        for job in jobs:
            od = job.component, job.origin, job.destination
            if job.wagon is None and (not groups or od in groups):
                job_groups[job.id] = groups.get(od, od)
        if job_groups:
            active = dict.fromkeys(job_groups.values(), 0.)
            weights = {i: d.weight for i, d in enumerate(recipe)}
            for job in engine.jobs:
                if job.wagon is not None or job.assigned_s is None or job.assigned_s > engine.now:
                    continue
                od = job.component, job.origin, job.destination
                group = groups.get(od, od)
                if group in active:
                    credit = 1. if job.delivered_s is not None and job.delivered_s <= engine.now else .75
                    active[group] += credit / weights.get(group, 1)
            target = sum(active.values()) / len(active)
            deficits.update((jid, max(0., target - active[key])) for jid, key in job_groups.items())

        committed_returns = {(a.job.wagon, a.job.component) for a in engine.agents
                             if a.job is not None and a.job.phase in {'return', 'nested_return'}
                             and a.job.delivered_s is None}
        wagon_progress = {}
        for job in jobs:
            if job.wagon is None:
                continue
            if job.wagon not in wagon_progress:
                wagon_progress[job.wagon] = {
                    component: (1. if branch.returned_s is not None else
                                .9 if (job.wagon, component) in committed_returns else
                                .7 if branch.service_end_s is not None else
                                .35 if branch.outbound_arrival_s is not None else 0.)
                    for component, branch in engine.wagons[job.wagon].branches.items()
                }
            progress = wagon_progress[job.wagon]
            deficits[job.id] = max(0., mean(progress.values()) - progress.get(job.component, 0.))
        return deficits

    @staticmethod
    def deficit_boost(deficit):
        return 120. * deficit / (1. + deficit)

    def dispatch_costs(self, engine, agents, jobs, costs):
        if self.config.enable_kitting_balanced_dispatch:
            by_job = {job.id: job for job in jobs}
            keys = {job.id: (job.component, job.payload) for job in jobs}
            feasible = {jid for _, jid in costs}
            deficits = self.mix_deficits(engine, [by_job[jid] for jid in sorted(feasible)])
            demand = Counter(keys[jid] for jid in feasible)
            supply = {key: sum(a.vehicle.permits(*key) for a in agents) for key in demand}
            scarcity = {key: n / supply[key] for key, n in demand.items() if 0 < supply[key] <= 4}
            urgency = {jid: self.urgency(engine, by_job[jid]) + self.deficit_boost(deficits[jid])
                       for jid in feasible}
            self.actions['kitting_balanced_dispatch_score'] += bool(costs)
            return {(aid, jid): estimate - urgency[jid] + min(45., 10. * sum(
                        pressure for key, pressure in scarcity.items()
                        if key != keys[jid] and engine.agents[aid].vehicle.permits(*key)))
                    for (aid, jid), estimate in costs.items()}
        if not self.config.enable_chain_agv_dispatch:
            return costs
        by_job = {job.id: job for job in jobs}
        demand = Counter((job.component, job.payload) for job in jobs)
        supply = {key: sum(a.vehicle.permits(*key) for a in agents) for key in demand}
        scarcity = {key: demand[key] / max(1, count) for key, count in supply.items() if count <= 4}
        outgoing = {}
        for job in jobs:
            outgoing.setdefault(job.origin, []).append(job)
        urgency = {job.id: self.urgency(engine, job) for job in jobs}
        corridor = self.corridor_delay(engine)

        @lru_cache(maxsize=None)
        def loaded(vehicle, origin, destination):
            return engine.router.distance(vehicle, origin, destination)

        result = {}
        for (aid, jid), estimate in costs.items():
            agent, job = engine.agents[aid], by_job[jid]
            load = loaded(agent.vehicle, job.origin, job.destination)
            competition = sum(pressure for key, pressure in scarcity.items()
                              if key[0] != job.component and agent.vehicle.permits(*key))
            continuation = any(peer.id != jid and agent.vehicle.permits(peer.component, peer.payload)
                               for peer in outgoing.get(job.destination, ()))
            result[aid, jid] = (estimate + .15 * load + corridor * .06 * estimate / 60
                                - urgency[jid] + 35 * competition - 20 * continuation)
        self.actions['chain_dispatch_score'] += bool(result)
        return result

    def match(self, jobs, agents, costs, blocked):
        from amr_sched.algorithms.deta import RouteRequest

        feasible = {job.id for job in jobs if job.id not in blocked}
        if self.config.enable_chain_agv_dispatch:
            pairs = sorted((cost, jid, aid) for (aid, jid), cost in costs.items() if jid in feasible)
        else:
            arrival = {job.id: job.released_s for job in jobs}
            pairs = sorted(((arrival[jid], jid, cost), jid, aid)
                           for (aid, jid), cost in costs.items() if jid in feasible)
        free = {agent.id for agent in agents}
        selected = []
        for _, jid, aid in pairs:
            if jid in feasible and aid in free:
                feasible.remove(jid)
                free.remove(aid)
                selected.append(RouteRequest(jid, aid))
        return selected

    def urgency(self, engine, job):
        age = max(0., engine.now - job.released_s)
        slack = job.due_s - engine.now
        return .18 * min(2400., age) + .10 * max(0., 1800 - max(-1800., slack))

    def chain_candidates(self, engine, agent, candidates):
        scored = []
        balanced = self.config.enable_kitting_balanced_dispatch
        compatible = [job for job in candidates if agent.vehicle.permits(job.component, job.payload)]
        deficits = self.mix_deficits(engine, compatible) if balanced else {}
        congestion = {}
        origin = agent.job.destination
        for job in compatible:
            dead = engine.router.distance(agent.vehicle, origin, job.origin)
            if dead is None:
                continue
            loaded = engine.router.distance(agent.vehicle, job.origin, job.destination)
            if loaded is None:
                continue
            predicted = dead + 1.15 * loaded
            if balanced:
                predicted += min(30., self.traffic_match_cost(engine, agent, job, congestion))
                predicted -= self.deficit_boost(deficits[job.id])
            else:
                predicted += self.corridor_delay(engine) * .06 * (dead + loaded) / 60
            scored.append((predicted - self.urgency(engine, job), job.id, job))
        self.actions['chain_candidate_score'] += bool(scored)
        return [row[2] for row in sorted(scored)[:self.config.chain_candidates]]


HJ_CoOpt = HJCoOpt
