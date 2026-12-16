"""Bounded online critical-path ruin and repair for mutable RF-MARS decisions."""
from collections import Counter
from dataclasses import dataclass
from itertools import islice
from math import isfinite
from time import perf_counter

from amr_sched.algorithms.incremental_shop_eval import (
    IncrementalShopEvaluator,
    ShopInstance,
    ShopOperation,
)


@dataclass(frozen=True)
class OnlineCRCLNSConfig:
    replan_interval_s: int = 120
    max_iters: int = 32
    max_items: int = 24
    budget_ms: float = 150.
    priority_step_s: float = 35.
    m4_eval_mode: str = "rcpsp"

    def __post_init__(self):
        if self.m4_eval_mode not in {'rcpsp', 'legacy'}:
            raise ValueError('m4_eval_mode must be rcpsp or legacy')
        if (self.replan_interval_s < 1 or not 1 <= self.max_iters <= 128 or not 1 <= self.max_items <= 32
                or not 0 < self.budget_ms <= 150 or not isfinite(self.priority_step_s) or self.priority_step_s <= 0):
            raise ValueError('Invalid online CRC-LNS limits')


@dataclass(frozen=True)
class StationChoice:
    station: str
    live_eta_s: float
    available_in_s: float
    capacity: int = 1
    slot_available_in_s: tuple[float, ...] = ()


@dataclass(frozen=True)
class RollingItem:
    wagon_id: int | None
    stage: str
    job_id: int | None
    slack_s: float
    live_eta_s: float
    operation_s: float = 0.
    stations: tuple[StationChoice, ...] = ()
    weight: float = 1.
    locked: bool = False


class OnlineCRCLNSCoordinator:
    """Ruin critical-path blocks, then jointly reinsert jobs and assign their bays.

    A deterministic evaluation limit controls search. A cooperative wall-clock deadline
    is checked between snapshot and scoring operations. Each operation must return
    before the next check. An expired search discards its guidance.
    """

    def __init__(self, config=None):
        self.config = config or OnlineCRCLNSConfig()
        self.clear_guidance()
        self.counts = Counter()
        self._last_review = -float('inf')
        self._last_queue = 0
        self._total_ms = self._max_ms = 0.

    def clear_guidance(self):
        self.wagon_priority_boost = {}
        self.transport_urgency_bonus = {}
        self.preferred_station_map = {}
        self.station_order = ()
        self.makespan_est = self.tardiness_est = self.objective_delta = self.dirty_ratio = 0.

    def prune_guidance(self, *, active_wagons=None, active_jobs=None) -> int:
        """Drop stale or completed keys while keeping still-valid prior-epoch guidance."""
        removed = 0
        if active_wagons is not None:
            active_w = set(active_wagons)
            for wid in [k for k in self.wagon_priority_boost if k not in active_w]:
                del self.wagon_priority_boost[wid]
                removed += 1
            for key in [k for k in self.preferred_station_map if k[0] not in active_w]:
                del self.preferred_station_map[key]
                removed += 1
        if active_jobs is not None:
            active_j = set(active_jobs)
            for jid in [k for k in self.transport_urgency_bonus if k not in active_j]:
                del self.transport_urgency_bonus[jid]
                removed += 1
        return removed

    def build_shop(self, items):
        """Distill the observed rolling queues and occupied bay times into a DAG.

        The input contains only released work and public duration/ETA estimates.
        Locked ingress nodes encode current bay occupancy. Observed same-wagon
        branches join at a completion node without sampling future operations.
        """
        operations, queues, durations, available, joins = [], {}, {}, {}, {}
        projected_load = {}
        has_parallel_bay = any(self.config.m4_eval_mode == 'rcpsp' and int(c.capacity) > 1
                               for item in items for c in item.stations)
        for i, item in enumerate(items):
            key = f'item:{i}'
            parents = ()
            if item.job_id is not None:
                dispatch = f'dispatch:{i}'
                operations.append(ShopOperation(dispatch, min(150., max(20., item.live_eta_s * .12)),
                                                ('dispatch',), locked=item.locked))
                queues.setdefault('dispatch', []).append(dispatch)
                parents = (dispatch,)
            choices = item.stations
            units = []
            unit_choices = []
            for choice in choices:
                capacity = max(1, int(choice.capacity))
                parallel = self.config.m4_eval_mode == 'rcpsp' and capacity > 1
                count = capacity if parallel else 1
                for slot in range(count):
                    unit = (f'bay:{item.stage}:{choice.station}#slot{slot}' if parallel
                            else f'bay:{item.stage}:{choice.station}')
                    units.append(unit)
                    unit_choices.append((unit, choice, slot))
            units = tuple(units) or (f'queue:{item.stage}',)
            duration = item.operation_s if choices else max(item.operation_s, item.live_eta_s)
            operations.append(ShopOperation(key, duration, units, parents, locked=item.locked))
            for unit, choice, slot in unit_choices:
                slot_frontier = choice.slot_available_in_s[slot] if slot < len(choice.slot_available_in_s) else (
                    choice.available_in_s if slot == 0 else 0.)
                available[unit] = max(available.get(unit, 0.), slot_frontier)
                projected_load.setdefault(unit, slot_frontier)
                durations[key, unit] = duration + (choice.live_eta_s if item.job_id is not None else 0.)
            if unit_choices:
                selected = (unit_choices[0][0] if not has_parallel_bay else
                            min((unit for unit, _, _ in unit_choices),
                                key=lambda unit: (projected_load[unit], unit)))
                queues.setdefault(selected, []).append(key)
                projected_load[selected] += duration
                for unit, _, _ in unit_choices:
                    queues.setdefault(unit, [])
            else:
                queues.setdefault(units[0], []).append(key)
                projected_load[units[0]] = projected_load.get(units[0], 0.) + duration
            group = ('wagon', item.wagon_id) if item.wagon_id is not None else ('job', i)
            joins.setdefault(group, []).append((key, item.slack_s, item.weight))
        # An occupied bay is an immutable predecessor on its resource queue.
        for unit, remaining in sorted(available.items()):
            if remaining > 0:
                key = f'frontier:{unit}'
                operations.append(ShopOperation(key, remaining, (unit,), locked=True))
                queues[unit].insert(0, key)
        for i, branches in enumerate(joins.values()):
            unit, key = f'join:{i}', f'completion:{i}'
            operations.append(ShopOperation(key, 0., (unit,), tuple(k for k, _, _ in branches),
                                            due=min(due for _, due, _ in branches),
                                            weight=max(weight for _, _, weight in branches)))
            queues[unit] = [key]
        return ShopInstance(tuple(operations), durations=durations), queues

    def improving_repair(self, items, deadline_s):
        """Search deterministic relocate and swap moves within both live budgets."""
        if perf_counter() >= deadline_s:
            raise TimeoutError('Online CRC-LNS snapshot deadline reached')
        instance, queues = self.build_shop(items)
        evaluator = IncrementalShopEvaluator(instance, queues)
        original = evaluator.objective
        keys = [op.key for op in instance.operations if not op.locked and not op.key.startswith('completion:')]
        critical = sorted(keys, key=lambda k: (evaluator.slots[k].start, k))
        dirty, evaluated = 0, 0
        for iteration in range(self.config.max_iters if critical else 0):
            if perf_counter() >= deadline_s:
                raise TimeoutError('Online CRC-LNS search deadline reached')
            key = critical[iteration % len(critical)]
            op = evaluator.jobs[key]
            unit = op.units[(iteration // max(1, len(critical)) + iteration) % len(op.units)]
            peers = [k for k in evaluator.queues[unit] if not evaluator.jobs[k].locked and k != key]
            before = peers[iteration % len(peers)] if peers else None
            try:
                edits = [evaluator.relocate(key, unit, before)]
                if before is not None and evaluator.slots[key].unit in evaluator.jobs[before].units:
                    edits.append(evaluator.swap(key, before))
            except ValueError:
                continue
            best = None
            for edit in edits:
                if perf_counter() >= deadline_s:
                    raise TimeoutError('Online CRC-LNS evaluation deadline reached')
                try:
                    trial = evaluator.evaluate(edit)
                except ValueError:
                    continue
                if trial is not None:
                    dirty += trial.dirty_count
                    evaluated += 1
                    if trial.objective < (best.objective if best else evaluator.objective):
                        best = trial
            if best is not None:
                evaluator.commit(best)
        self.makespan_est, self.tardiness_est = evaluator.makespan, evaluator.tardiness
        self.objective_delta = evaluator.objective - original
        self.dirty_ratio = dirty / max(1, evaluated * len(instance.operations))
        order = tuple(sorted(range(len(items)), key=lambda i: (evaluator.slots[f'item:{i}'].start, i)))
        def canonical_unit(unit):
            return unit.split('#slot', 1)[0] if '#slot' in unit else unit

        stations = tuple(next((j for j, c in enumerate(item.stations)
                               if canonical_unit(evaluator.slots[f'item:{i}'].unit) ==
                               f'bay:{item.stage}:{c.station}'), 0)
                         for i, item in enumerate(items))
        self.station_order = tuple((items[i].wagon_id, items[i].stage) for i in order)
        self._last_candidate = order, stations
        return (order, stations) if evaluator.objective < original else None

    def replan(self, now, snapshot, *, queue_size=0, force=False, deterministic_budget=False):
        if not force and now < self._last_review + self.config.replan_interval_s and queue_size < self._last_queue + 4:
            return False
        self._last_review, self._last_queue = now, queue_size
        started = perf_counter()
        deadline_s = float('inf') if deterministic_budget else (started + self.config.budget_ms / 1000.)
        items = ()
        expired = False
        try:
            items = tuple(islice(snapshot(deadline_s=deadline_s), self.config.max_items))
            self.improving_repair(items, deadline_s)
            order, stations = self._last_candidate
        except TimeoutError:
            expired = True
        elapsed = (perf_counter() - started) * 1000.
        if items or expired:
            self.counts['replans'] += 1
            self._total_ms += elapsed
            self._max_ms = max(self._max_ms, elapsed)
            self.counts['eta_feedback_samples'] += sum(item.job_id is not None for item in items)
        if expired or (not deterministic_budget and elapsed >= self.config.budget_ms):
            self.counts['over_budget_replans'] += 1
            if items:
                self.prune_guidance(
                    active_wagons={item.wagon_id for item in items if item.wagon_id is not None},
                    active_jobs={item.job_id for item in items if item.job_id is not None},
                )
            if self.wagon_priority_boost or self.transport_urgency_bonus or self.preferred_station_map:
                self.counts['retained_guidance_on_timeout'] += 1
            return False
        self.wagon_priority_boost.clear()
        self.transport_urgency_bonus.clear()
        self.preferred_station_map.clear()
        for rank, index in enumerate(order):
            item = items[index]
            urgency = min(8, max(0, index - rank)) * self.config.priority_step_s
            urgency += min(8., max(0., (1800. - item.slack_s + item.live_eta_s) / 600.)) * self.config.priority_step_s
            if item.wagon_id is not None:
                previous = self.wagon_priority_boost.get(item.wagon_id, 0.)
                self.wagon_priority_boost[item.wagon_id] = max(previous, urgency)
                if item.stations:
                    self.preferred_station_map[item.wagon_id, item.stage] = item.stations[stations[index]].station
            if item.job_id is not None and urgency:
                self.transport_urgency_bonus[item.job_id] = urgency
        return bool(items)

    def audit(self):
        return dict(enabled=True, makespan_est=self.makespan_est, tardiness_est=self.tardiness_est,
                    objective_delta=self.objective_delta, dirty_ratio=self.dirty_ratio, budget_mode="cooperative_wall_clock", replans=self.counts['replans'],
                    mean_replan_ms=self._total_ms / max(1, self.counts['replans']), max_replan_ms=self._max_ms,
                    **{key: self.counts[key] for key in ('decisions_applied', 'priority_reorders',
                       'eta_feedback_samples', 'commitment_rejections', 'over_budget_replans',
                       'retained_guidance_on_timeout')})
