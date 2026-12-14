"""Cross-domain wait-for observation at the guarded RF-MARS writer frontier."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from hashlib import sha256

from amr_sched.cvcr.pdg_liveness import PersistentEscapeMemory, exit_free_components
from .commitment_guard import TIER_SOFT


@dataclass
class WaitGraph:
    edges: dict = field(default_factory=lambda: defaultdict(set))
    exits: set = field(default_factory=set)
    scarce_jobs: dict = field(default_factory=dict)

    def link(self, a, b):
        self.edges[a].add(b)
        self.edges.setdefault(b, set())

    def components(self):
        return exit_free_components(self.edges, self.exits)[1]


def build_wait_graph(engine, scarcity_s=180):
    """Only include actual dependencies. Timed service, repair and tour progress are exits."""
    graph = WaitGraph()
    agents = engine.agents
    active = {a.job.id: a for a in agents if a.job is not None}
    for jid, a in active.items():
        job, agv = f'TASK:{jid}', f'AGV:{a.id}'
        graph.link(job, agv)
        # A guarded tour has a booked departure and drain path, not a circular hold.
        graph.exits.add(agv)
        resource = engine._assignment_blocker.get(a.id)
        if resource and a.index < 0:
            lock = f'LOCK:{resource}'
            graph.link(agv, lock)
            for start, end, owner in engine.calendar.bookings.get(resource, ()):
                if start <= engine.now < end and owner != str(jid):
                    graph.link(lock, f'TASK:{owner}')
                    graph.exits.add(lock)  # lease expiry is an actual timed event/frontier
            for start, end, _, owner, *_ in engine.calendar.follow_bookings.get(resource, ()):
                if start <= engine.now < end and owner != str(jid):
                    graph.link(lock, f'TASK:{owner}')
                    graph.exits.add(lock)
    smart = getattr(engine, '_smart_dispatch', None)
    if smart is not None:
        for aid, (node, _) in smart.dwells.items():
            graph.link(f'DWELL:{node}', f'AGV:{aid}')
            graph.exits.add(f'AGV:{aid}')
    for jid, job in engine.pending.items():
        node = f'TASK:{jid}'
        graph.edges.setdefault(node, set())
        compatible = [a for a in agents if a.vehicle.permits(job.component, job.payload)]
        if any(a.id in engine.idle and a.id not in engine._fleet_unavailable for a in compatible):
            graph.exits.add(node)
            continue
        klass = f'SUPPLY:{job.component}'
        graph.link(node, klass)
        for a in compatible:
            carrier = f'AGV:{a.id}'
            graph.link(klass, carrier)
            if a.id in engine._fleet_unavailable and any(getattr(event[2], '__name__', '') == '_set_fleet_outage'
                and event[3][1] is False and a.id in event[3][0] for event in engine.events):
                graph.exits.add(carrier)
        if job.phase in {'nested_return', 'asrs_replenish'} and engine.now - job.released_s >= scarcity_s:
            soft = tuple(a.id for a in compatible if a.id not in engine._fleet_unavailable and a.job is not None
                         and engine.commitment_guard.job_tier(engine, a.job, a) == TIER_SOFT)
            if soft:
                graph.scarce_jobs[jid] = soft
    active_bays = defaultdict(list)
    for wid, stage, bay, _, end in engine.process_intervals:
        if engine.now < end:
            op = f'OP:{wid}:{stage}'
            active_bays[stage, bay].append(op)
            graph.exits.add(op)
    for (stage, bay), queue in engine.facility_queues.items():
        if not queue:
            continue
        key = f'BAY:{stage}:{bay}'
        for wagon in queue:
            graph.link(f'OP:{wagon.spec.id}:{stage}', key)
        for holder in active_bays[stage, bay]:
            graph.link(key, holder)
        if (stage, bay) in engine._bay_outages:
            graph.exits.add(key)
    for key, (stage, _, wagon) in engine._material_held_wagons.items():
        item = f'WMS:{key}'
        graph.link(f'OP:{wagon.spec.id}:{stage}', item)
        # Associate by actual hold SKU via the owning session, not merely component class.
        owner = getattr(engine._on_material_gate, '__self__', None)
        record = owner.mes_wms._stockout_holds.get(key, {}) if owner is not None else {}
        for jid, meta in engine._asrs_job_meta.items():
            if (record.get('sku') == meta.get('sku') and meta.get('kind') == 'asrs_replenish'
                    and engine.jobs[jid].delivered_s is None):
                graph.link(item, f'TASK:{jid}')
        if owner is not None and record.get('sku') in owner.mes_wms._inflight_replenishments:
            if not graph.edges.get(item) and not engine.asrs_physical_dispatch:
                graph.exits.add(item)
    for wid, phases in engine._bogie_phase_done.items():
        if 'core_done' in phases and 'wheelset_returned' not in phases:
            join, child = f'OP:{wid}:bogie_reassemble', f'OP:{wid}:wheelset'
            graph.link(join, child)
            if wid in engine._coupled_wheelsets:
                # A simulated WholeLine feedback event can complete a nested child.
                whole = getattr(getattr(engine._on_material_gate, '__self__', None), '_whole_line', None)
                if whole is not None and whole.runtime.in_flight:
                    graph.exits.add(child)
            for jid in sorted(set(active) | engine.pending.keys()):
                job = engine.jobs[jid]
                if job.wagon == wid and job.component == 'wheelset' and job.delivered_s is None:
                    graph.link(child, f'TASK:{jid}')
    return graph


class UnifiedPDG:
    def __init__(self, recover=False, *, escape_memory=None):
        self.recover = recover
        self.escape_memory = escape_memory
        self.memory = PersistentEscapeMemory()
        self.counts = Counter()
        self.last_signature = None
        self.last = None
        self._active = set()

    def nominate(self, engine):
        graph = build_wait_graph(engine)
        components = graph.components()
        for jid in sorted(graph.scarce_jobs, key=lambda i: (engine.jobs[i].due_s, i)):
            task = f'TASK:{jid}'
            blocked = tuple(sorted(node for node, links in graph.edges.items() if task in links and node.startswith(('WMS:', 'OP:'))))
            if blocked:
                return dict(lever='preempt_unpicked', job=jid, agents=graph.scarce_jobs[jid],
                            signature=blocked + (task, f'SUPPLY:{engine.jobs[jid].component}'),
                            expected='decrease_target_delivery_time', components=components)
        if components:
            return dict(lever='no_certified_recovery', signature=tuple(components[0]), expected='none', components=components)
        if engine._traffic_feedback or engine._observe_pdg:
            for key, links in sorted(graph.edges.items()):
                if not key.startswith('WMS:'):
                    continue
                for task in sorted(links):
                    # A held operation awaiting an in-flight replenishment is
                    # an actual cross-domain wait with a timed exit, not a deadlock.
                    if task.startswith('TASK:') and (graph.edges[task] or task in graph.exits):
                        return dict(lever='observe_timed_material_wait', signature=(key, task),
                                    expected='follow_committed_exit', components=components)
        return None

    def review(self, engine):
        self.counts['reviews'] += 1
        plan = self.nominate(engine)
        self.last = plan
        sig = tuple(plan['signature']) if plan else ()
        if sig != self.last_signature:
            if self.last_signature is not None:
                self.memory = PersistentEscapeMemory()
                self.counts['memory_resets'] += 1
            self.last_signature = sig
        self._active.intersection_update({sig} if sig else set())
        if not plan:
            return False
        if sig not in self._active:
            self.counts['cross_domain_stall_episodes'] += 1
            self._active.add(sig)
        if self.recover and engine._traffic_feedback and plan['lever'] == 'observe_timed_material_wait':
            job = engine.jobs[int(sig[1].split(':')[1])]
            if job.id in engine.pending and job.id not in engine._material_priority_jobs:
                engine._material_priority_jobs.add(job.id)
                engine.dirty = True
                self.counts['material_inheritance_activations'] += 1
            return False
        if not self.recover or plan['lever'] != 'preempt_unpicked':
            return False  # no mutation of hard/physical commitments
        state_sig = sha256(repr(sig).encode()).hexdigest()
        job = engine.jobs[plan['job']]
        candidates = [engine.agents[aid] for aid in plan['agents']]
        memory = self.escape_memory
        ordered = engine._traffic_recovery_order(candidates, job)
        if memory is not None:
            ordered = sorted(ordered, key=lambda a: (-memory.preference(
                (job.component, job.origin, job.destination, a.home), engine.now), a.id))
        for a in ordered:
            corridor = job.component, job.origin, job.destination, a.home
            if memory is not None and memory.cooling(corridor, engine.now):
                continue
            aid = a.id
            signature = f'{a.job.id}:{a.job.due_s}:{job.id}:{job.due_s}:{engine._departure_generation[aid]}'
            if signature in self.memory.failed_action_sigs(state_sig, state_sig):
                self.memory.duplicate_candidates_pruned += 1
                continue
            self.memory.record_attempt(state_sig, state_sig, 'starved_physical_leg', signature, int(engine.now))
            self.counts['attempts'] += 1
            ok = engine.try_preempt_unpicked(a, job, reason='pdg')
            self.memory.entries[-1].outcome = 'accepted' if ok else 'no_progress'
            if memory is not None:
                memory.record(corridor, engine.now, ok)
            if ok:
                self.counts['escapes'] += 1
                return True
        return False

    def snapshot(self):
        return dict(enabled=self.recover, reviews=self.counts['reviews'], escapes=self.counts['escapes'],
                    recurrent_cross_domain_stalls=self.counts['cross_domain_stall_episodes'],
                    counters=dict(self.counts), last_nomination=self.last,
                    duplicate_candidates_pruned=self.memory.duplicate_candidates_pruned)
