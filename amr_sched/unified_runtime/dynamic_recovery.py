"""Selective admission and commitment-safe recovery at the live execution frontier."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite

from .commitment_guard import TIER_SOFT, TIER_UNCOMMITTED


@dataclass(frozen=True)
class DynamicRecoveryConfig:
    review_s: int = 120
    shock_recovery_s: int = 3600
    rework_wip_threshold: int = 3
    protected_wips: int = 5
    min_gain_s: int = 420
    cooldown_s: int = 180
    max_cooldown_s: int = 1800
    priority_s: float = 1800.
    remaining_work_penalty_cap_s: float = 2400.
    shock_work_penalty_cap_s: float = 18000.
    admission_age_guard_s: int = 18000
    shock_admission_age_guard_s: int = 14400
    rework_priority_s: float = 2700.
    rework_surge_components: tuple[str, ...] = ('wheelset',)

    def __post_init__(self):
        if (not self.rework_surge_components or len(set(self.rework_surge_components)) != len(self.rework_surge_components)
                or set(self.rework_surge_components) - {"bogie", "wheelset", "coupler", "brake_valve"}):
            raise ValueError("Invalid rework surge components")
        if (min(self.review_s, self.shock_recovery_s, self.rework_wip_threshold,
                self.protected_wips, self.min_gain_s, self.cooldown_s, self.admission_age_guard_s,
                self.shock_admission_age_guard_s) < 1
                or not all(isfinite(weight) and weight > 0
                           for weight in (self.remaining_work_penalty_cap_s, self.shock_work_penalty_cap_s, self.rework_priority_s))
                or self.max_cooldown_s < self.cooldown_s or not isfinite(self.priority_s) or self.priority_s <= 0):
            raise ValueError('Invalid dynamic recovery limits')


class PersistentEscapeMemory:
    """V20.1-style cooldown and outcome memory across changing wait signatures."""

    def __init__(self, cooldown_s=180, max_cooldown_s=1800):
        self.cooldown_s, self.max_cooldown_s = cooldown_s, max_cooldown_s
        self.failures = {}
        self.productive = {}
        self.hits = 0

    def cooling(self, key, now):
        entry = self.failures.get(key)
        active = entry is not None and now < entry[1]
        self.hits += active
        return active

    def record(self, key, now, success):
        if success:
            self.failures.pop(key, None)
            self.productive[key] = now
        else:
            count, _, last = self.failures.get(key, (0, 0, now))
            count = max(0, count - int((now - last) // self.max_cooldown_s)) + 1
            delay = min(self.max_cooldown_s, self.cooldown_s * 2 ** min(8, count - 1))
            self.failures[key] = count, now + delay, now
        for entries in (self.failures, self.productive):
            if len(entries) > 512:
                entries.pop(next(iter(entries)))

    def preference(self, key, now):
        return 2 ** (-(now - self.productive[key]) / self.max_cooldown_s) if key in self.productive else 0.


@dataclass(frozen=True)
class RepairCone:
    wagons: frozenset[int]
    critical_jobs: frozenset[int]
    depleted_skus: frozenset[str]
    closed_resources: frozenset[str]


class CausalRepairConePlanner:
    """Trace material and rework blockers through transport to the assembly join."""

    @staticmethod
    def build(engine, rework, depleted):
        closed = frozenset({resource for resource, count in engine.active_closures.items() if count}
                           | {resource for record in getattr(engine, '_carrier_obstructions', {}).values()
                              for resource in record.get('blocked_resources', ())})
        wagons = set(rework)
        wagons.update(w.spec.id for _, _, w in engine._material_held_wagons.values())
        jobs = set()
        for job in engine.pending.values():
            if engine.commitment_guard.job_tier(engine, job) != TIER_UNCOMMITTED:
                continue
            material = engine._asrs_job_meta.get(job.id, {})
            if ((job.phase in {'asrs_replenish', 'asrs_consumable'}
                 and (material.get('sku') in depleted or material.get('hold_keys')
                      or material.get('wagon_id') in wagons))
                    or (job.wagon in wagons and job.phase in {'outbound', 'nested_outbound', 'nested_return', 'return'})):
                jobs.add(job.id)
        return RepairCone(frozenset(wagons), frozenset(jobs), frozenset(depleted), closed)


class SelectiveDynamicRecoveryController:
    def __init__(self, config=None):
        self.config = config or DynamicRecoveryConfig()
        self.memory = PersistentEscapeMemory(self.config.cooldown_s, self.config.max_cooldown_s)
        self.planner = CausalRepairConePlanner()
        self.cone = RepairCone(frozenset(), frozenset(), frozenset(), frozenset())
        self.counts = Counter()
        self._rework = set()
        self._component_rework = {c: set() for c in self.config.rework_surge_components}
        self.component_surges = set()
        self._depleted = set()
        self._boosted = set()
        self._deferrals = set()
        self._last_review = self._last_shock = -float('inf')
        self._fixed_layout_shocks = []
        self._shock_deferral_deadline = -float('inf')
        self._shock_deferred_jobs = {}
        self.recovering = False
        self.surge = False

    def observe_fixed_layout_shock(self, trace):
        self._fixed_layout_shocks.append(trace)
        self._shock_deferral_deadline = max(self._shock_deferral_deadline,
            trace['onset_s'] + trace['duration_s'] + self.config.shock_recovery_s)

    def defer_fixed_layout_dispatch(self, engine, job):
        # Leave one short dispatch slot for shock repair without touching
        # committed tours or delaying the urgent transport itself.
        if engine._forecasting or job.phase == 'urgent':
            return False
        if engine.now < self._shock_deferred_jobs.get(job.id, -float('inf')):
            return True
        if engine.now >= self._shock_deferral_deadline or engine.now + 15 >= engine.config.horizon_s:
            return False
        self._shock_deferral_deadline = -float('inf')
        retry = engine.now + 15
        self._shock_deferred_jobs[job.id] = retry
        engine._at(retry, engine._retry_escrow_dispatch)
        self.counts['shock_dispatch_deferrals'] += 1
        return True

    def _shock_priorities(self, engine):
        self._fixed_layout_shocks = [event for event in self._fixed_layout_shocks
                                     if engine.now < event['onset_s'] + event['duration_s']]
        urgent = set()
        for event in self._fixed_layout_shocks:
            if event['kind'] == 'rush_order_insertion':
                urgent.update(j.id for j in engine.pending.values() if j.phase == 'urgent')
                continue
            carriers = [a for a in engine.agents if a.id not in engine._fleet_unavailable]
            affected = [engine.agents[aid] for aid in event['affected_carriers']]
            for job in sorted(engine.pending.values(), key=lambda j: (j.due_s, j.id)):
                if not any(a.vehicle.permits(job.component, job.payload) for a in affected):
                    continue
                blocked = event['target'] if event['kind'] == 'corridor_blockage' else None
                if any(a.vehicle.permits(job.component, job.payload) and
                       engine.router.path(a.vehicle, job.origin, job.destination, blocked, state='loaded') is not None
                       for a in carriers):
                    # Keep one compatible transport moving while the affected flow drains.
                    urgent.add(job.id)
                    break
        return frozenset(urgent)

    def _has_rework(self, engine, wagon_id):
        return any(engine.has_class_rework(wagon_id, c) for c in self.config.rework_surge_components)

    def on_rework_entry(self, engine, wagon_id, component='wheelset'):
        if component in self._component_rework and engine.has_class_rework(wagon_id, component):
            self._component_rework[component].add(wagon_id)
            self._rework.add(wagon_id)
            self._refresh_surge(engine)
            engine.dirty = True

    def _refresh_surge(self, engine):
        pressure = engine._has_release_pressure() and not self.recovering
        surges = {c for c, wagons in self._component_rework.items()
                  if len(wagons) >= self.config.rework_wip_threshold and pressure}
        for component in sorted(surges - self.component_surges):
            self.counts[f'{component}_rework_surge_activations'] += 1
        active = bool(surges)
        self.counts['rework_surge_activations'] += active and not self.surge
        self.component_surges = surges
        self.surge = active

    def on_delivery(self, engine, job):
        if job.phase in {'nested_return', 'return'} and job.component in self._component_rework:
            self._component_rework[job.component].discard(job.wagon)
            if not any(job.wagon in wagons for wagons in self._component_rework.values()):
                self._rework.discard(job.wagon)
            self._refresh_surge(engine)
        if job.phase == 'asrs_replenish':
            self._depleted.discard(engine._asrs_job_meta.get(job.id, {}).get('sku'))

    def blocked(self, engine, wagon):
        missing = frozenset(engine._on_material_admission(wagon, engine.now)) if engine._on_material_admission else frozenset()
        self._depleted.update(missing)
        stages = ('disassembly', 'bogie_disassemble', 'bogie_core', 'bogie_reassemble',
                  'wheelset', 'coupler', 'brake_valve', 'assembly')
        if engine.process_topology_mode != 'nested_blocks':
            stages = ('disassembly', 'bogie', 'wheelset', 'coupler', 'brake_valve', 'assembly')
        unavailable = False
        if engine._bay_outages:
            unavailable = any((stage, engine._wagon_facility(stage, wagon)) in engine._bay_outages
                              for stage in stages)
        affected = bool(missing or unavailable)
        fresh_slack = engine._exogenous_arrivals[wagon.spec.id] + 10800 - engine.now
        throttle = (self.surge and engine.active_wagons >= self.config.protected_wips
                    and fresh_slack > 7200 and not self._has_rework(engine, wagon.spec.id))
        throttle = throttle and not self.age_protected(engine, wagon)
        reason = 'material_or_branch' if affected else 'surge' if throttle else None
        if reason and (wagon.spec.id, reason) not in self._deferrals:
            self._deferrals.add((wagon.spec.id, reason))
            self.counts['selective_deferrals'] += 1
            self.counts[f'{reason}_deferrals'] += 1
        return reason is not None

    @property
    def admission_age_guard_s(self):
        return self.config.shock_admission_age_guard_s if self.recovering else self.config.admission_age_guard_s

    def age_protected(self, engine, wagon):
        return engine.now - engine._exogenous_arrivals[wagon.spec.id] >= self.admission_age_guard_s

    def admission_cost(self, engine, remaining):
        # Favor wagons that can clear the assembly join and free a WIP slot.
        if engine.active_wagons < 3 or not (self.recovering or engine._has_release_pressure()):
            return 0.
        cap = self.config.shock_work_penalty_cap_s if self.recovering else self.config.remaining_work_penalty_cap_s
        return min(cap, (1.6 if self.recovering else 1.25) * remaining)

    def on_admission(self, engine, wagon):
        if self._depleted or engine._bay_outages or engine._material_held_wagons:
            self.counts['healthy_bypasses'] += 1

    def review(self, engine):
        if (self._depleted or engine._has_dispatch_shock()
                or (self.recovering and engine._has_aged_release_queue())):
            self._last_shock = engine.now
        recovering = engine.now < self._last_shock + self.config.shock_recovery_s
        self.counts['shock_recovery_activations'] += recovering and not self.recovering
        self.recovering = recovering
        self._refresh_surge(engine)
        rework = self._rework if self.surge else ()
        cone = self.planner.build(engine, rework, self._depleted)
        if self._fixed_layout_shocks:
            cone = RepairCone(cone.wagons, cone.critical_jobs | self._shock_priorities(engine),
                              cone.depleted_skus, cone.closed_resources)
        if cone != self.cone and (cone.critical_jobs or cone.wagons):
            self.counts['causal_cone_repairs'] += 1
        self.cone = cone
        if engine.now < self._last_review + self.config.review_s or not cone.critical_jobs:
            return
        self._last_review = engine.now
        for job in sorted((engine.pending[jid] for jid in cone.critical_jobs), key=lambda j: (j.due_s, j.id))[:3]:
            if engine._has_compatible_idle(job):
                continue
            candidates = sorted((agent for agent in engine.agents if agent.job is not None
                                 and agent.vehicle.permits(job.component, job.payload)
                                 and engine.commitment_guard.job_tier(engine, agent.job, agent) == TIER_SOFT
                                 and engine.commitment_guard.urgency_gain_s(agent.job, job) >= self.config.min_gain_s),
                                key=lambda agent: (-agent.job.due_s, agent.id))
            for agent in candidates[:2]:
                key = job.component, job.origin, job.destination, agent.home
                if self.memory.cooling(key, engine.now):
                    continue
                accepted = engine.try_preempt_unpicked(agent, job, reason='causal_repair_cone')
                self.memory.record(key, engine.now, accepted)
                if accepted:
                    return

    def transport_bonus(self, engine, job):
        if job.id in self.cone.critical_jobs:
            return self.config.priority_s + (self.config.rework_priority_s
                    if job.wagon is not None and self._has_rework(engine, job.wagon) else 0.)
        if not (self.recovering or self.surge or engine._has_release_pressure()):
            return 0.
        if job.phase == 'urgent':
            return self.config.priority_s * .75
        if job.wagon is not None and job.phase in {'nested_return', 'return'}:
            wagon = engine.wagons[job.wagon]
            missing = sum(branch.returned_s is None for branch in wagon.branches.values())
            rework = self.config.rework_priority_s if self._has_rework(engine, job.wagon) else 0.
            return rework + self.config.priority_s * (.45 if missing <= 1 else .18)
        return 0.

    def station_bonus(self, engine, wagon, stage):
        wagon_id = wagon.spec.id
        if not (self.recovering or self.surge or engine._has_release_pressure()):
            return 0.
        age = engine.now - engine._exogenous_arrivals[wagon_id]
        aging = max(0., age - self.admission_age_guard_s) * .5
        protect = stage in {'bogie_core', 'bogie_reassemble', 'assembly',
                              *(c for c in self.config.rework_surge_components if c != 'wheelset')} and self._has_rework(engine, wagon_id)
        protection = self.config.rework_priority_s if protect else 0.
        return aging + protection

    def on_assignment(self, engine, job):
        if (job.id in self.cone.critical_jobs and job.phase in {'asrs_replenish', 'asrs_consumable'}
                and job.id not in self._boosted):
            self._boosted.add(job.id)
            self.counts['sku_replenishment_boosts'] += 1

    def audit(self, engine):
        return dict(enabled=True, **{key: self.counts[key] for key in (
            'selective_deferrals', 'material_or_branch_deferrals', 'surge_deferrals', 'healthy_bypasses',
            'sku_replenishment_boosts', 'shock_recovery_activations', 'rework_surge_activations',
            'causal_cone_repairs', 'applied_dispatch_repairs', 'shock_dispatch_deferrals')},
            applied_decisions=(self.counts['selective_deferrals'] + self.counts['applied_dispatch_repairs']
                               + self.counts['shock_dispatch_deferrals']
                               + engine.commitment_guard.audit.preempt_accepted + engine._pdg.counts['escapes']),
            cvcr_preempt_accepts=engine.commitment_guard.audit.preempt_accepted,
            pdg_escapes=engine._pdg.counts['escapes'], persistent_memory_hits=self.memory.hits,
            commitment_violations=engine.commitment_guard.audit.hard_tier_preempt_violations,
            component_surges=sorted(self.component_surges),
            component_surge_activations={c: self.counts[f'{c}_rework_surge_activations']
                                         for c in self.config.rework_surge_components})
