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

    def corridor_delay(self, engine):
        return min(900., mean(engine._guard_waits_s[-24:])) if engine._guard_waits_s else 0.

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
        cap = cfg.static_wip
        if cfg.enable_adaptive_admission:
            available = len(engine.agents) - len(engine._fleet_unavailable)
            idle = engine.idle - engine._fleet_unavailable
            frame_idle = sum(engine.agents[i].vehicle.name == 'Frame_AGV' for i in idle)
            pressure = self.corridor_delay(engine) // 300 + len(engine.pending) // max(4, available // 4)
            reserve = 0
            if engine.process_topology_mode == 'nested_blocks':
                reserve = min(cfg.reserve_rework_slots, sum(
                    engine.wagons[wid].completed_s is None and engine.has_class_rework(wid, 'wheelset')
                    and wid not in engine._nested_wheelset_returned for wid in engine._wagon_admitted_s))
            cap = max(cfg.min_wip, min(cap, max(cfg.min_wip + 1, available // 4))
                      - int(pressure) - int(frame_idle == 0) - reserve)
        if engine.active_wagons >= cap:
            self.actions['cap_defer'] += 1
            return None
        if not cfg.enable_release_pacing:
            return 0
        ranked = []
        for i, wagon in enumerate(engine._release_hold_queue):
            slack, queue_s, _, _ = self.projection(engine, wagon, 'disassembly')
            age = engine.now - engine._exogenous_arrivals[wagon.spec.id]
            if (engine.active_wagons >= cfg.min_wip and queue_s + self.corridor_delay(engine) > cfg.lookahead_s
                    and age < cfg.lookahead_s and slack > 0):
                continue
            duration = engine._duration(wagon, 'disassembly')
            ranked.append((duration + .12 * max(-cfg.lookahead_s, slack) - .25 * age, i))
        if not ranked:
            self.actions['pacing_defer'] += 1
            return None
        index = min(ranked)[1]
        self.actions['paced_selection'] += 1
        return index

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

    def dispatch_costs(self, engine, agents, jobs, costs):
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
        origin = agent.job.destination
        for job in candidates:
            if not agent.vehicle.permits(job.component, job.payload):
                continue
            dead = engine.router.distance(agent.vehicle, origin, job.origin)
            if dead is None:
                continue
            loaded = engine.router.distance(agent.vehicle, job.origin, job.destination)
            if loaded is None:
                continue
            predicted = dead + 1.15 * loaded + self.corridor_delay(engine) * .06 * (dead + loaded) / 60
            scored.append((predicted - self.urgency(engine, job), job.id, job))
        self.actions['chain_candidate_score'] += bool(scored)
        return [row[2] for row in sorted(scored)[:self.config.chain_candidates]]


HJ_CoOpt = HJCoOpt
