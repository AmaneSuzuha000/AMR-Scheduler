"""Deterministic dirty-subgraph replay of a disjunctive shop scheduling DAG.

Resource queues add ingress arcs to the authored precedence graph. Trials retain
only changed arcs and their descendants and are published transactionally.
Incremental evaluation updates scalar objectives in O(|dirty|) and makespan via
a lazy max-heap in O(|dirty| log n) amortized without mutating the incumbent.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from heapq import heappop, heappush
from math import fsum, isfinite
from types import MappingProxyType


@dataclass(frozen=True)
class ShopOperation:
    """An observed operation, compatible resources and immutable causal parents.

    A finite ``due`` marks a completion contributing weighted tardiness.
    Optional ``release_origin`` (immutable exogenous arrival time ``S_w``) and
    ``turnaround_limit_s`` (e.g. 10800.0 for 3h engineering compliance) track
    turnaround violation count ``N_3h`` and total excess ``E_3h`` separately
    from contractual tardiness. Locked slots keep their queue ingress, position
    and exact execution times throughout every trial.
    """

    key: str
    duration: float
    units: tuple[str, ...]
    predecessors: tuple[str, ...] = ()
    release: float = 0.
    due: float | None = None
    weight: float = 1.
    locked: bool = False
    release_origin: float | None = None
    turnaround_limit_s: float | None = None


@dataclass(frozen=True)
class ShopSlot:
    """Earliest feasible start and finish on one resource."""

    start: float
    end: float
    unit: str

    @property
    def finish(self) -> float:
        return self.end


@dataclass(frozen=True)
class ShopInstance:
    """Public shop facts, objective weights and resource-specific travel/work.

    ``deadhead`` maps (operation, resource, preceding operation or None) to empty
    travel time, including the resource's home ingress. Missing entries cost zero.
    ``durations`` optionally overrides loaded work by (operation, resource).
    """

    operations: tuple[ShopOperation, ...]
    weights: tuple[float, float, float] = (1., 3., .1)
    deadhead: Mapping[tuple[str, str, str | None], float] = field(default_factory=dict)
    durations: Mapping[tuple[str, str], float] = field(default_factory=dict)
    unit_available: Mapping[str, float] = field(default_factory=dict)


Arc = tuple[str, str | None, float, float]
LexObjective = tuple[int, float, float, float, float, float]


@dataclass(frozen=True)
class ShopTrial:
    """Immutable evaluator-owned delta tied to a single incumbent generation."""

    queues: Mapping[str, tuple[str, ...]]
    arcs: Mapping[str, Arc]
    slots: Mapping[str, ShopSlot]
    makespan: float
    tardiness: float
    deadhead: float
    objective: float
    dirty_count: int
    generation: int
    owner: object = field(repr=False, compare=False)
    turnaround_violations: int = 0
    turnaround_excess: float = 0.0
    total_flow: float = 0.0
    lex_objective: LexObjective = (0, 0.0, 0.0, 0.0, 0.0, 0.0)
    release_overrides: Mapping[str, float] = field(default_factory=dict)


def _op_tardiness(op: ShopOperation, end: float) -> float:
    if op.due is None:
        return 0.0
    late = end - op.due
    return op.weight * late if late > 0.0 else 0.0


def _op_flow(op: ShopOperation, end: float) -> float:
    if op.release_origin is None:
        return 0.0
    return op.weight * max(0.0, end - op.release_origin)


def _op_turnaround(op: ShopOperation, end: float) -> tuple[int, float]:
    if op.release_origin is None or op.turnaround_limit_s is None:
        return 0, 0.0
    excess = (end - op.release_origin) - op.turnaround_limit_s
    if excess > 1e-12:
        return 1, excess
    return 0, 0.0


class IncrementalShopEvaluator:
    """Replay changed ingress descendants without mutating the incumbent.

    Queue replacements must preserve every operation on the affected resources.
    Malformed or locked moves raise ValueError. Cyclic trials return None.
    """

    def __init__(self, instance: ShopInstance, queues: Mapping[str, Sequence[str]],
                 schedule: Mapping[str, ShopSlot] | None = None):
        self.jobs = {op.key: op for op in instance.operations}
        if len(self.jobs) != len(instance.operations):
            raise ValueError('Duplicate operation key')
        for op in self.jobs.values():
            if (not op.units or len(set(op.units)) != len(op.units)
                    or len(set(op.predecessors)) != len(op.predecessors)
                    or any(p not in self.jobs or p == op.key for p in op.predecessors)
                    or any(not isfinite(v) or v < 0 for v in (op.duration, op.release, op.weight))
                    or (op.due is not None and not isfinite(op.due))
                    or (op.release_origin is not None and not isfinite(op.release_origin))
                    or (op.turnaround_limit_s is not None and (not isfinite(op.turnaround_limit_s) or op.turnaround_limit_s <= 0))):
                raise ValueError('Invalid operation or predecessors')
        if len(instance.weights) != 3 or any(not isfinite(v) or v < 0 for v in instance.weights):
            raise ValueError('Invalid objective weights')
        units = {u for op in self.jobs.values() for u in op.units}
        if (any(k not in units for k in instance.unit_available)
                or any(k not in self.jobs or u not in self.jobs[k].units
                       for k, u in instance.durations)
                or any(k not in self.jobs or u not in self.jobs[k].units
                       or (p is not None and p not in self.jobs) for k, u, p in instance.deadhead)
                or any(not isfinite(v) or v < 0 for table in
                       (instance.deadhead, instance.durations, instance.unit_available) for v in table.values())):
            raise ValueError('Invalid resource work or travel')
        self.instance = ShopInstance(tuple(instance.operations), tuple(instance.weights),
                                     MappingProxyType(dict(instance.deadhead)),
                                     MappingProxyType(dict(instance.durations)),
                                     MappingProxyType(dict(instance.unit_available)))
        self.children = {key: [] for key in self.jobs}
        for key, op in self.jobs.items():
            for parent in op.predecessors:
                self.children[parent].append(key)
        self._owner = object()
        self._generation = 0
        self.queues = {u: () for u in sorted(units)}
        self.arcs: dict[str, Arc] = {}
        self.slots: dict[str, ShopSlot] = {}
        self.next: dict[str, str] = {}
        self._release_overrides: dict[str, float] = {}
        self._fixed = {k: slot for k, slot in (schedule or {}).items() if k in self.jobs and self.jobs[k].locked}
        if schedule is not None and set(schedule) != set(self.jobs):
            raise ValueError('Schedule must contain every operation')
        replacements = self._validate(queues, initial=True)
        self.queues.update(replacements)
        self.arcs = {key: self._arc(key, unit, prev) for unit, queue in self.queues.items()
                     for prev, key in zip((None, *queue), queue)}
        trial = self._full(self.queues)
        if trial is None:
            raise ValueError('Initial queues contain a cycle')
        self.slots = dict(trial.slots)
        self._fixed = {k: self.slots[k] for k, op in self.jobs.items() if op.locked}
        self._op_tard: dict[str, float] = {}
        self._op_dead: dict[str, float] = {}
        self._op_n3h: dict[str, int] = {}
        self._op_e3h: dict[str, float] = {}
        self._op_flow: dict[str, float] = {}
        self._end_heap: list[tuple[float, str]] = []
        self._rebuild_caches()
        self._publish_metrics(trial)
        self.next = {arc[1]: k for k, arc in self.arcs.items() if arc[1] is not None}

    def _rebuild_caches(self) -> None:
        self._op_tard = {k: _op_tardiness(op, self.slots[k].end) for k, op in self.jobs.items()}
        self._op_dead = {k: self.arcs[k][2] for k in self.jobs}
        self._op_n3h = {}
        self._op_e3h = {}
        self._op_flow = {}
        for k, op in self.jobs.items():
            end = self.slots[k].end
            v, e = _op_turnaround(op, end)
            self._op_n3h[k] = v
            self._op_e3h[k] = e
            self._op_flow[k] = _op_flow(op, end)
        self._cached_tardiness = fsum(self._op_tard.values())
        self._cached_deadhead = fsum(self._op_dead.values())
        self._cached_n3h = sum(self._op_n3h.values())
        self._cached_e3h = fsum(self._op_e3h.values())
        self._cached_flow = fsum(self._op_flow.values())
        self._end_heap = [(-slot.end, k) for k, slot in self.slots.items()]
        # Heapify in O(n) via heapq
        from heapq import heapify
        heapify(self._end_heap)

    def _arc(self, key: str, unit: str, prev: str | None) -> Arc:
        return (unit, prev, self.instance.deadhead.get((key, unit, prev), 0.),
                self.instance.durations.get((key, unit), self.jobs[key].duration))

    def _validate(self, queues: Mapping[str, Sequence[str]], *, initial: bool = False
                  ) -> dict[str, tuple[str, ...]]:
        if set(queues) - self.queues.keys():
            raise ValueError('Unknown resource')
        prior = set(self.jobs) if initial else {k for u in queues for k in self.queues[u]}
        updated: set[str] = set()
        result = {u: tuple(q) for u, q in queues.items()}
        for unit, queue in result.items():
            for i, key in enumerate(queue):
                if key in updated or key not in prior or unit not in self.jobs[key].units:
                    raise ValueError('Duplicate key, missing job or incompatible resource')
                updated.add(key)
                if not initial and self.jobs[key].locked:
                    old = self.queues[unit]
                    if (self.slots[key].unit != unit or i >= len(old) or old[i] != key
                            or (queue[i - 1] if i else None) != self.arcs[key][1]):
                        raise ValueError('Cannot move or reorder a locked operation')
        if updated != prior:
            raise ValueError('Queue replacements must preserve all jobs')
        return result

    def relocate(self, key: str, unit: str, before: str | None = None) -> dict[str, list[str]]:
        if key not in self.jobs or self.jobs[key].locked:
            raise ValueError('Unknown or locked operation')
        if unit not in self.jobs[key].units or (before is not None and before not in self.queues[unit]):
            raise ValueError('Incompatible resource or insertion key')
        source = self.slots[key].unit
        queues = {u: list(self.queues[u]) for u in (source, unit)}
        if before != key:
            queues[source].remove(key)
            target = queues[unit]
            target.insert(len(target) if before is None else target.index(before), key)
        self._validate(queues)
        return queues

    def swap(self, left: str, right: str) -> dict[str, list[str]]:
        if any(k not in self.jobs or self.jobs[k].locked for k in (left, right)):
            raise ValueError('Unknown or locked operation')
        a, b = self.slots[left].unit, self.slots[right].unit
        queues = {u: list(self.queues[u]) for u in (a, b)}
        i, j = queues[a].index(left), queues[b].index(right)
        queues[a][i], queues[b][j] = right, left
        self._validate(queues)
        return queues

    def evaluate(
        self,
        queues: Mapping[str, Sequence[str]],
        *,
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopTrial | None:
        replacements = self._validate(queues)
        arcs = {key: self._arc(key, unit, prev) for unit, queue in replacements.items()
                for prev, key in zip((None, *queue), queue)
                if (unit, prev) != self.arcs[key][:2]}
        eff_rel = self._release_overrides if release_overrides is None else release_overrides
        rel_changed: set[str] = set()
        if release_overrides is not None:
            for k in set(self._release_overrides.keys()) | set(release_overrides.keys()):
                if k not in self.jobs:
                    raise ValueError(f'Unknown operation in release_overrides: {k}')
                old_r = self._release_overrides.get(k, self.jobs[k].release)
                new_r = float(release_overrides.get(k, self.jobs[k].release))
                if not isfinite(new_r) or new_r < 0.0:
                    raise ValueError(f'Invalid release override for {k}: {new_r}')
                if new_r != old_r:
                    rel_changed.add(k)
        successor = {self.arcs[k][1]: None for k in arcs}
        successor.update({arc[1]: k for k, arc in arcs.items() if arc[1] is not None})
        dirty = dict.fromkeys((*arcs.keys(), *sorted(rel_changed)))
        work = list(dirty)
        for key in work:
            child = successor.get(key, self.next.get(key))
            for peer in (*self.children[key], child):
                if peer is not None and peer not in dirty:
                    dirty[peer] = None
                    work.append(peer)
        unmet, ready = {}, []
        for key in work:
            prev = arcs.get(key, self.arcs[key])[1]
            parents = self.jobs[key].predecessors
            unmet[key] = sum(p in dirty for p in parents) + (prev in dirty and prev not in parents)
            if not unmet[key]:
                ready.append(key)
        slots: dict[str, ShopSlot] = {}
        for key in ready:
            slot = self._slot(key, arcs.get(key, self.arcs[key]), slots, eff_rel)
            slots[key] = slot
            peers = list(self.children[key])
            child = successor.get(key, self.next.get(key))
            if child is not None and key not in self.jobs[child].predecessors:
                peers.append(child)
            for peer in peers:
                unmet[peer] -= 1
                if not unmet[peer]:
                    ready.append(peer)
        if len(slots) != len(work):
            return None
        return self._trial_incremental(replacements, arcs, slots, release_overrides=eff_rel)

    def _slot(
        self,
        key: str,
        arc: Arc,
        slots: Mapping[str, ShopSlot],
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopSlot:
        unit, prev, travel, duration = arc
        op = self.jobs[key]
        base_rel = float(release_overrides[key]) if (release_overrides and key in release_overrides) else op.release
        at = max(base_rel, (slots.get(prev) or self.slots[prev]).end + travel if prev is not None
                 else self.instance.unit_available.get(unit, 0.) + travel)
        for parent in op.predecessors:
            at = max(at, (slots.get(parent) or self.slots[parent]).end)
        fixed = self._fixed.get(key)
        if fixed is not None:
            if fixed.unit != unit or fixed.start < at or fixed.end != fixed.start + duration:
                raise ValueError('Trial changes locked execution times')
            return fixed
        return ShopSlot(at, at + duration, unit)

    def _clean_makespan(self, dirty_keys: Mapping[str, ShopSlot]) -> float:
        """Find max end among clean (non-dirty) operations without losing heap items."""
        if not self._end_heap:
            return 0.0
        popped_live: list[tuple[float, str]] = []
        clean_max = 0.0
        heap = self._end_heap
        incumbent_slots = self.slots
        while heap:
            neg_end, k = heappop(heap)
            end = -neg_end
            # Discard permanently stale entries (superseded by earlier commits).
            cur = incumbent_slots.get(k)
            if cur is None or cur.end != end:
                continue
            popped_live.append((neg_end, k))
            if k not in dirty_keys:
                clean_max = end
                break
        for item in popped_live:
            heappush(heap, item)
        return clean_max

    def _trial_incremental(
        self,
        queues: Mapping[str, Sequence[str]],
        arcs: Mapping[str, Arc],
        slots: Mapping[str, ShopSlot],
        *,
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopTrial:
        dirty_max = 0.0
        tard_deltas: list[float] = []
        e3h_deltas: list[float] = []
        flow_deltas: list[float] = []
        n3h_delta = 0
        for k, slot in slots.items():
            end = slot.end
            if end > dirty_max:
                dirty_max = end
            op = self.jobs[k]
            if op.due is not None:
                new_t = _op_tardiness(op, end)
                old_t = self._op_tard[k]
                if new_t != old_t:
                    tard_deltas.append(new_t - old_t)
            if op.release_origin is not None:
                new_f = _op_flow(op, end)
                old_f = self._op_flow[k]
                if new_f != old_f:
                    flow_deltas.append(new_f - old_f)
                if op.turnaround_limit_s is not None:
                    new_v, new_e = _op_turnaround(op, end)
                    old_v = self._op_n3h[k]
                    old_e = self._op_e3h[k]
                    if new_v != old_v:
                        n3h_delta += (new_v - old_v)
                    if new_e != old_e:
                        e3h_deltas.append(new_e - old_e)
        dead_deltas: list[float] = []
        for k, arc in arcs.items():
            new_d = arc[2]
            old_d = self._op_dead[k]
            if new_d != old_d:
                dead_deltas.append(new_d - old_d)

        clean_max = self._clean_makespan(slots)
        span = dirty_max if dirty_max >= clean_max else clean_max
        tardiness = max(0.0, fsum((self._cached_tardiness, *tard_deltas))) if tard_deltas else self._cached_tardiness
        deadhead = max(0.0, fsum((self._cached_deadhead, *dead_deltas))) if dead_deltas else self._cached_deadhead
        n3h = self._cached_n3h + n3h_delta
        e3h = max(0.0, fsum((self._cached_e3h, *e3h_deltas))) if e3h_deltas else self._cached_e3h
        total_flow = max(0.0, fsum((self._cached_flow, *flow_deltas))) if flow_deltas else self._cached_flow
        a, b, c = self.instance.weights
        lex: LexObjective = (n3h, e3h, tardiness, total_flow, span, deadhead)
        return ShopTrial(
            MappingProxyType({u: tuple(q) for u, q in queues.items()}),
            MappingProxyType(dict(arcs)),
            MappingProxyType(dict(slots)),
            span,
            tardiness,
            deadhead,
            a * span + b * tardiness + c * deadhead,
            len(slots),
            self._generation,
            self._owner,
            turnaround_violations=n3h,
            turnaround_excess=e3h,
            total_flow=total_flow,
            lex_objective=lex,
            release_overrides=MappingProxyType(dict(release_overrides or {})),
        )

    def _trial_full(
        self,
        queues: Mapping[str, Sequence[str]],
        arcs: Mapping[str, Arc],
        slots: Mapping[str, ShopSlot],
        *,
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopTrial:
        ends = {k: (slots.get(k) or self.slots[k]).end for k in self.jobs}
        span = max(ends.values(), default=0.)
        tardiness = fsum(_op_tardiness(op, ends[k]) for k, op in self.jobs.items() if op.due is not None)
        deadhead = fsum(arcs.get(k, self.arcs.get(k))[2] for k in self.jobs)
        n3h = 0
        e3h_terms: list[float] = []
        flow_terms: list[float] = []
        for k, op in self.jobs.items():
            v, e = _op_turnaround(op, ends[k])
            if v:
                n3h += v
                e3h_terms.append(e)
            if op.release_origin is not None:
                flow_terms.append(_op_flow(op, ends[k]))
        e3h = fsum(e3h_terms) if e3h_terms else 0.0
        total_flow = fsum(flow_terms) if flow_terms else 0.0
        a, b, c = self.instance.weights
        lex: LexObjective = (n3h, e3h, tardiness, total_flow, span, deadhead)
        return ShopTrial(
            MappingProxyType({u: tuple(q) for u, q in queues.items()}),
            MappingProxyType(dict(arcs)),
            MappingProxyType(dict(slots)),
            span,
            tardiness,
            deadhead,
            a * span + b * tardiness + c * deadhead,
            len(slots),
            self._generation,
            self._owner,
            turnaround_violations=n3h,
            turnaround_excess=e3h,
            total_flow=total_flow,
            lex_objective=lex,
            release_overrides=MappingProxyType(dict(release_overrides or {})),
        )

    def _full(
        self,
        queues: Mapping[str, Sequence[str]],
        *,
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopTrial | None:
        arcs = {key: self._arc(key, unit, prev) for unit, queue in queues.items()
                for prev, key in zip((None, *queue), queue)}
        # Build all DAG edges independently of the dirty-ingress traversal.
        children = {k: [] for k in self.jobs}
        unmet = {}
        for key, op in self.jobs.items():
            parents = set(op.predecessors)
            if arcs[key][1] is not None:
                parents.add(arcs[key][1])
            unmet[key] = len(parents)
            for parent in parents:
                children[parent].append(key)
        ready = [k for k in self.jobs if not unmet[k]]
        slots = {}
        eff_rel = self._release_overrides if release_overrides is None else release_overrides
        for key in ready:
            slots[key] = self._slot(key, arcs[key], slots, eff_rel)
            for child in children[key]:
                unmet[child] -= 1
                if not unmet[child]:
                    ready.append(child)
        if len(slots) != len(self.jobs):
            return None
        return self._trial_full(queues, arcs, slots, release_overrides=eff_rel)

    def full_recompute_reference(
        self,
        queues: Mapping[str, Sequence[str]],
        *,
        release_overrides: Mapping[str, float] | None = None,
    ) -> ShopTrial | None:
        """Independently construct and topologically evaluate the entire trial DAG."""
        replacements = self._validate(queues)
        return self._full(self.queues | replacements, release_overrides=release_overrides)

    def _publish_metrics(self, trial: ShopTrial) -> None:
        self.makespan, self.tardiness, self.deadhead = trial.makespan, trial.tardiness, trial.deadhead
        self.turnaround_violations = trial.turnaround_violations
        self.turnaround_excess = trial.turnaround_excess
        self.total_flow = trial.total_flow
        self.lex_objective = trial.lex_objective
        self.objective = self.value = trial.objective
        self.dirty_count = trial.dirty_count

    def commit(self, trial: ShopTrial) -> None:
        """Publish one current-generation trial, rejecting stale or foreign trials."""
        if not isinstance(trial, ShopTrial) or trial.owner is not self._owner or trial.generation != self._generation:
            raise ValueError('Stale or foreign trial')
        for key in trial.arcs:
            self.next.pop(self.arcs[key][1], None)
        self.next.update({arc[1]: k for k, arc in trial.arcs.items() if arc[1] is not None})
        self.queues.update(trial.queues)
        self.arcs.update(trial.arcs)
        self.slots.update(trial.slots)
        for k, slot in trial.slots.items():
            op = self.jobs[k]
            self._op_tard[k] = _op_tardiness(op, slot.end)
            v, e = _op_turnaround(op, slot.end)
            self._op_n3h[k] = v
            self._op_e3h[k] = e
            self._op_flow[k] = _op_flow(op, slot.end)
            heappush(self._end_heap, (-slot.end, k))
        for k, arc in trial.arcs.items():
            self._op_dead[k] = arc[2]
        self._cached_tardiness = trial.tardiness
        self._cached_deadhead = trial.deadhead
        self._cached_n3h = trial.turnaround_violations
        self._cached_e3h = trial.turnaround_excess
        self._cached_flow = trial.total_flow
        self._release_overrides = dict(trial.release_overrides)
        self._publish_metrics(trial)
        self._generation += 1
        # Periodic exact cache resync prevents long-horizon float drift and bounds heap size.
        if (self._generation & 255) == 0 or len(self._end_heap) > max(64, 4 * len(self.jobs)):
            self._rebuild_caches()

    def schedule(self, trial: ShopTrial | None = None) -> dict[str, ShopSlot]:
        if trial is not None and (trial.owner is not self._owner or trial.generation != self._generation):
            raise ValueError('Stale or foreign trial')
        return self.slots.copy() if trial is None else self.slots | dict(trial.slots)
