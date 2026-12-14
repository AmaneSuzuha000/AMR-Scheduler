"""Deterministic dirty-subgraph replay of a disjunctive shop scheduling DAG.

Resource queues add ingress arcs to the authored precedence graph. Trials retain
only changed arcs and their descendants and are published transactionally.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import fsum, isfinite
from types import MappingProxyType


@dataclass(frozen=True)
class ShopOperation:
    """An observed operation, compatible resources and immutable causal parents.

    A finite ``due`` marks a completion contributing weighted tardiness. Release
    and duration use the same time unit. Locked slots keep their queue ingress,
    position and exact execution times throughout every trial.
    """

    key: str
    duration: float
    units: tuple[str, ...]
    predecessors: tuple[str, ...] = ()
    release: float = 0.
    due: float | None = None
    weight: float = 1.
    locked: bool = False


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
                    or (op.due is not None and not isfinite(op.due))):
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
        self._publish_metrics(trial)
        self.next = {arc[1]: k for k, arc in self.arcs.items() if arc[1] is not None}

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

    def evaluate(self, queues: Mapping[str, Sequence[str]]) -> ShopTrial | None:
        replacements = self._validate(queues)
        arcs = {key: self._arc(key, unit, prev) for unit, queue in replacements.items()
                for prev, key in zip((None, *queue), queue)
                if (unit, prev) != self.arcs[key][:2]}
        successor = {self.arcs[k][1]: None for k in arcs}
        successor.update({arc[1]: k for k, arc in arcs.items() if arc[1] is not None})
        dirty = dict.fromkeys(arcs)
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
            slot = self._slot(key, arcs.get(key, self.arcs[key]), slots)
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
        return self._trial(replacements, arcs, slots)

    def _slot(self, key: str, arc: Arc, slots: Mapping[str, ShopSlot]) -> ShopSlot:
        unit, prev, travel, duration = arc
        op = self.jobs[key]
        at = max(op.release, (slots.get(prev) or self.slots[prev]).end + travel if prev is not None
                 else self.instance.unit_available.get(unit, 0.) + travel)
        for parent in op.predecessors:
            at = max(at, (slots.get(parent) or self.slots[parent]).end)
        fixed = self._fixed.get(key)
        if fixed is not None:
            if fixed.unit != unit or fixed.start < at or fixed.end != fixed.start + duration:
                raise ValueError('Trial changes locked execution times')
            return fixed
        return ShopSlot(at, at + duration, unit)

    def _trial(self, queues: Mapping[str, Sequence[str]], arcs: Mapping[str, Arc],
               slots: Mapping[str, ShopSlot]) -> ShopTrial:
        ends = {k: (slots.get(k) or self.slots[k]).end for k in self.jobs}
        span = max(ends.values(), default=0.)
        tardiness = fsum(op.weight * max(0., ends[k] - op.due)
                         for k, op in self.jobs.items() if op.due is not None)
        deadhead = fsum(arcs.get(k, self.arcs.get(k))[2] for k in self.jobs)
        a, b, c = self.instance.weights
        return ShopTrial(MappingProxyType({u: tuple(q) for u, q in queues.items()}),
                         MappingProxyType(dict(arcs)), MappingProxyType(dict(slots)), span,
                         tardiness, deadhead, a * span + b * tardiness + c * deadhead,
                         len(slots), self._generation, self._owner)

    def _full(self, queues: Mapping[str, Sequence[str]]) -> ShopTrial | None:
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
        for key in ready:
            slots[key] = self._slot(key, arcs[key], slots)
            for child in children[key]:
                unmet[child] -= 1
                if not unmet[child]:
                    ready.append(child)
        if len(slots) != len(self.jobs):
            return None
        return self._trial(queues, arcs, slots)

    def full_recompute_reference(self, queues: Mapping[str, Sequence[str]]) -> ShopTrial | None:
        """Independently construct and topologically evaluate the entire trial DAG."""
        replacements = self._validate(queues)
        return self._full(self.queues | replacements)

    def _publish_metrics(self, trial: ShopTrial) -> None:
        self.makespan, self.tardiness, self.deadhead = trial.makespan, trial.tardiness, trial.deadhead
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
        self._publish_metrics(trial)
        self._generation += 1

    def schedule(self, trial: ShopTrial | None = None) -> dict[str, ShopSlot]:
        if trial is not None and (trial.owner is not self._owner or trial.generation != self._generation):
            raise ValueError('Stale or foreign trial')
        return self.slots.copy() if trial is None else self.slots | dict(trial.slots)
