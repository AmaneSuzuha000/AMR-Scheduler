"""Bounded online critical-path ruin and repair for mutable RF-MARS decisions."""
from collections import Counter
from dataclasses import dataclass
from itertools import islice
from math import isfinite
from time import perf_counter


@dataclass(frozen=True)
class OnlineCRCLNSConfig:
    replan_interval_s: int = 120
    max_iters: int = 32
    max_items: int = 24
    budget_ms: float = 150.
    priority_step_s: float = 35.

    def __post_init__(self):
        if (self.replan_interval_s < 1 or not 1 <= self.max_iters <= 128 or not 1 <= self.max_items <= 32
                or not 0 < self.budget_ms <= 150 or not isfinite(self.priority_step_s) or self.priority_step_s <= 0):
            raise ValueError('Invalid online CRC-LNS limits')


@dataclass(frozen=True)
class StationChoice:
    station: str
    live_eta_s: float
    available_in_s: float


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

    @staticmethod
    def _score(items, order, stations, deadline_s):
        dispatch = 0.
        bay_free, joins = {}, {}
        score = 0.
        for index in order:
            if perf_counter() >= deadline_s:
                raise TimeoutError('Online CRC-LNS scoring deadline reached')
            item = items[index]
            choice = item.stations[stations[index]] if item.stations else None
            finish = item.live_eta_s
            if item.job_id is not None:
                finish += dispatch
                dispatch += min(150., max(20., item.live_eta_s * 0.12))
            if choice is not None:
                key = item.stage, choice.station
                finish += choice.live_eta_s - item.live_eta_s
                finish = max(finish, bay_free.get(key, choice.available_in_s)) + item.operation_s
                bay_free[key] = finish
            if item.wagon_id is not None:
                # Model the assembly join by charging the largest branch penalty.
                penalty = item.weight * (finish + 3. * max(0., finish - item.slack_s))
                joins[item.wagon_id] = max(joins.get(item.wagon_id, 0.), penalty)
                score += .15 * penalty
            else:
                score += item.weight * (finish + 3. * max(0., finish - item.slack_s))
        return score + sum(joins.values())

    def improving_repair(self, items, deadline_s):
        """Return an improving ordered repair without changing coordinator guidance.

        Reuse the critical-join and transport-headway scorer. Move one early
        critical item while optionally changing its bay. Charge station and
        release ordering for cumulative work ahead in their decision queues.
        """
        order = tuple(range(len(items)))
        stations = (0,) * len(items)
        critical = sorted(order, key=lambda i: (items[i].slack_s, items[i].live_eta_s, i))
        evaluations = {}

        def score(sequence, bays):
            key = sequence, bays
            if key not in evaluations:
                total = self._score(items, sequence, bays, deadline_s)
                queue_work = Counter()
                for i in sequence:
                    item = items[i]
                    if item.job_id is None:
                        delay = queue_work[item.stage]
                        total += .2 * delay + max(0., delay - max(0., item.slack_s))
                        queue_work[item.stage] += item.live_eta_s
                evaluations[key] = total
            return evaluations[key]

        original = best = score(order, stations)
        for iteration, i in enumerate(critical[:self.config.max_iters]):
            if perf_counter() >= deadline_s:
                raise TimeoutError('Online CRC-LNS repair deadline reached')
            remaining = tuple(j for j in order if i != j)
            position = min(iteration % 3, len(remaining))
            moved = (*remaining[:position], i, *remaining[position:])
            for bay in range(max(1, len(items[i].stations))):
                choices = (*stations[:i], bay, *stations[i + 1:])
                value = score(moved, choices)
                if value < best - 1e-6:
                    best, order, stations = value, moved, choices
        return (order, stations) if best < original else None

    def replan(self, now, snapshot, *, queue_size=0, force=False):
        if not force and now < self._last_review + self.config.replan_interval_s and queue_size < self._last_queue + 4:
            return False
        self._last_review, self._last_queue = now, queue_size
        started = perf_counter()
        deadline_s = started + self.config.budget_ms / 1000.
        items = ()
        expired = False
        try:
            items = tuple(islice(snapshot(deadline_s=deadline_s), self.config.max_items))
            order = tuple(range(len(items)))
            stations = (0,) * len(items)
            best = self._score(items, order, stations, deadline_s)
            critical = sorted(order, key=lambda i: (items[i].slack_s - items[i].live_eta_s, i))
            for iteration in range(self.config.max_iters if items else 0):
                if perf_counter() >= deadline_s:
                    raise TimeoutError('Online CRC-LNS search deadline reached')
                first = critical[iteration % len(items)]
                # Remove one critical component and, on alternating passes, its
                # same-wagon sibling. Both orders and bay assignments can change.
                siblings = [i for i in order if items[first].wagon_id is not None
                            and items[i].wagon_id == items[first].wagon_id and i != first]
                block = (first, siblings[0]) if siblings and iteration % 2 else (first,)
                remainder = tuple(i for i in order if i not in block)
                position = (iteration // max(1, len(items)) + iteration) % (len(remainder) + 1)
                trial_order = (*remainder[:position], *block, *remainder[position:])
                trial_stations = list(stations)
                for index in block:
                    if len(items[index].stations) > 1:
                        trial_stations[index] = (stations[index] + 1) % len(items[index].stations)
                # Evaluate sequence-only, assignment-only and coupled repairs.
                for candidate_order, candidate_stations in ((trial_order, stations), (order, trial_stations),
                                                             (trial_order, trial_stations)):
                    score = self._score(items, candidate_order, candidate_stations, deadline_s)
                    if score < best:
                        best, order, stations = score, candidate_order, tuple(candidate_stations)
        except TimeoutError:
            expired = True
        elapsed = (perf_counter() - started) * 1000.
        if items or expired:
            self.counts['replans'] += 1
            self._total_ms += elapsed
            self._max_ms = max(self._max_ms, elapsed)
            self.counts['eta_feedback_samples'] += sum(item.job_id is not None for item in items)
        if expired or elapsed >= self.config.budget_ms:
            self.counts['over_budget_replans'] += 1
            if items:
                self.prune_guidance(
                    active_wagons={item.wagon_id for item in items if item.wagon_id is not None},
                    active_jobs={item.job_id for item in items if item.job_id is not None},
                )
            if self.wagon_priority_boost or self.transport_urgency_bonus or self.preferred_station_map:
                self.counts['retained_guidance_on_timeout'] += 1
            return False
        self.clear_guidance()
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
        return dict(enabled=True, budget_mode="cooperative_wall_clock", replans=self.counts['replans'],
                    mean_replan_ms=self._total_ms / max(1, self.counts['replans']), max_replan_ms=self._max_ms,
                    **{key: self.counts[key] for key in ('decisions_applied', 'priority_reorders',
                       'eta_feedback_samples', 'commitment_rejections', 'over_budget_replans',
                       'retained_guidance_on_timeout')})
