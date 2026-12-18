"""Strictly causal, bounded online bottleneck forecasts for committed engine state."""

from __future__ import annotations

from collections import defaultdict, deque
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from typing import Any

_HORIZONS = (900.0, 1800.0)
_WINDOW_S = 1800.0
_MIN_CLASSIFICATION_S = 60.0
_TOP_K = 6
_STATES = ('productive', 'blocked', 'starved', 'inactive')


def _number(value: Any, default: float = 0.0) -> float:
    """Return a finite numeric value, with malformed observations treated as zero."""
    return float(value) if isinstance(value, (int, float)) and isfinite(value) else default


def _rounded(value: float) -> float:
    return round(float(value), 4)


@dataclass(frozen=True, slots=True)
class BottleneckForecast:
    """Compact serializable forecast derived from one committed observation frontier."""

    observed_at_s: float
    state_revision: int
    active_bottleneck: str | None
    shifting_candidate: str | None
    lead_time_estimate_s: float | None
    confidence: float
    overall_risk: str
    horizon_900s: tuple[dict[str, Any], ...]
    horizon_1800s: tuple[dict[str, Any], ...]
    apm_stations: tuple[dict[str, Any], ...]
    corridor_hotspots: tuple[dict[str, Any], ...]
    reason_codes: tuple[str, ...]
    causal_contract: str = 'strict_known_at_now'

    def to_dict(self) -> dict[str, Any]:
        """Return a detached JSON-friendly forecast."""
        return {
            'observed_at_s': self.observed_at_s,
            'state_revision': self.state_revision,
            'active_bottleneck': self.active_bottleneck,
            'shifting_candidate': self.shifting_candidate,
            'lead_time_estimate_s': self.lead_time_estimate_s,
            'confidence': self.confidence,
            'overall_risk': self.overall_risk,
            'horizon_900s': [dict(row) for row in self.horizon_900s],
            'horizon_1800s': [dict(row) for row in self.horizon_1800s],
            'apm_stations': [dict(row) for row in self.apm_stations],
            'corridor_hotspots': [dict(row) for row in self.corridor_hotspots],
            'reason_codes': list(self.reason_codes),
            'causal_contract': self.causal_contract,
        }


class CausalBottleneckPredictor:
    """Build a reproducible rolling forecast without consulting unrevealed schedules."""

    def __init__(self) -> None:
        self._last_time_s: float | None = None
        self._state_revision = 0
        self._current_states: dict[str, str] = {}
        self._period_started: dict[str, float] = {}
        self._history: dict[str, deque[tuple[float, float, str]]] = defaultdict(deque)
        self._last_observation: dict[str, Any] = {'stations': [], 'corridors': []}
        self._observation_started_s: float | None = None
        self._topology_cache_id: int | None = None
        self._topology_station_keys: frozenset[tuple[str, str]] = frozenset()

    def __deepcopy__(self, memo: dict[int, Any]) -> 'CausalBottleneckPredictor':
        """Fast structural copy avoiding recursive deepcopy of immutable history tuples."""
        clone = CausalBottleneckPredictor.__new__(CausalBottleneckPredictor)
        memo[id(self)] = clone
        clone._last_time_s = self._last_time_s
        clone._state_revision = self._state_revision
        clone._current_states = self._current_states.copy()
        clone._period_started = self._period_started.copy()
        clone._history = defaultdict(deque, {k: deque(v) for k, v in self._history.items()})
        clone._last_observation = {
            'stations': [dict(s) for s in self._last_observation.get('stations', ())],
            'corridors': [dict(c) for c in self._last_observation.get('corridors', ())],
        }
        clone._observation_started_s = self._observation_started_s
        clone._topology_cache_id = self._topology_cache_id
        clone._topology_station_keys = self._topology_station_keys
        return clone

    def snapshot(self) -> dict[str, Any]:
        """Capture bounded predictor state for checkpointing."""
        return {
            'last_time_s': self._last_time_s,
            'state_revision': self._state_revision,
            'current_states': self._current_states.copy(),
            'period_started': self._period_started.copy(),
            'history': {k: list(v) for k, v in self._history.items()},
            'last_observation': {
                'stations': [dict(s) for s in self._last_observation.get('stations', ())],
                'corridors': [dict(c) for c in self._last_observation.get('corridors', ())],
            },
            'observation_started_s': self._observation_started_s,
        }

    def restore(self, state: dict[str, Any]) -> None:
        """Restore a prior state snapshot without retaining mutable caller data."""
        self._last_time_s = state['last_time_s']
        self._state_revision = int(state['state_revision'])
        self._current_states = deepcopy(state['current_states'])
        self._period_started = deepcopy(state['period_started'])
        self._history = defaultdict(
            deque,
            {k: deque(tuple(item) for item in v) for k, v in state['history'].items()},
        )
        self._last_observation = deepcopy(state['last_observation'])
        self._observation_started_s = state['observation_started_s']
        self._topology_cache_id = None
        self._topology_station_keys = frozenset()

    def reset(self) -> None:
        """Discard history when a caller rewinds without restoring a checkpoint."""
        self.__init__()

    def update_observation(self, observation: dict[str, Any]) -> None:
        """Integrate one timestamped, known-at-now observation."""
        now = _number(observation.get('observed_at_s'))
        if self._last_time_s is not None and now < self._last_time_s:
            self.reset()
        if self._last_time_s is not None and now > self._last_time_s:
            last_s = self._last_time_s
            cut = now - _WINDOW_S
            for resource, state in self._current_states.items():
                intervals = self._history[resource]
                if intervals and intervals[-1][2] == state and intervals[-1][1] == last_s:
                    intervals[-1] = (intervals[-1][0], now, state)
                else:
                    intervals.append((last_s, now, state))
            self._trim_history(cut)
        if self._observation_started_s is None:
            self._observation_started_s = now
        station_rows = [dict(row) for row in observation.get('stations', ())]
        current = {str(row['resource']): str(row.get('state', 'unknown'))
                   for row in station_rows if row.get('resource') is not None}
        for resource, state in current.items():
            previous = self._current_states.get(resource)
            if previous != state or resource not in self._period_started:
                self._period_started[resource] = now
        for resource in self._current_states.keys() - current.keys():
            self._period_started.pop(resource, None)
        if now != self._last_time_s or current != self._current_states or observation != self._last_observation:
            # The revision is the observed frontier **second**, never an observation counter:
            # identical physics driven by ``run()`` and ``step_to()`` samples the frontier at
            # different cadences, and a counter would make the two digests disagree.
            self._state_revision = max(self._state_revision, int(now))
        self._last_time_s = now
        self._current_states = current
        self._last_observation = {
            'observed_at_s': now,
            'stations': station_rows,
            'corridors': [dict(row) for row in observation.get('corridors', ())],
            'released_inbound_jobs': int(observation.get('released_inbound_jobs', 0)),
            'active_waiters': int(observation.get('active_waiters', 0)),
        }

    def update_from_engine(self, engine: Any) -> None:
        """Observe only active, released, and committed facts at ``engine.now``."""
        now = float(engine.now)
        topo_id = id(engine.topology)
        if self._topology_cache_id != topo_id:
            self._topology_station_keys = frozenset(
                (stage, bay) for stage, bays in engine.topology.facilities.items() for bay in bays
            )
            self._topology_cache_id = topo_id
        station_keys = set(self._topology_station_keys)
        station_keys.update(engine.facility_queues)
        station_keys.update((stage, bay) for stage, bay, _ in engine._busy_bay_slots)
        station_keys.update(engine._bay_outages)

        active_work: dict[tuple[str, str], float] = defaultdict(float)
        # Announced per-slot nominal finishes are the only work figures committed at
        # ``now`` without leaking pre-drawn rework; realized intervals are never read.
        for (stage, bay, _slot), end in engine._announced_slot_ends.items():
            if end > now:
                active_work[stage, bay] += max(0.0, float(end) - now)

        queue_work: dict[tuple[str, str], float] = defaultdict(float)
        queue_depth: dict[tuple[str, str], int] = defaultdict(int)
        for key, queue in engine.facility_queues.items():
            stage, bay = key
            for wagon in queue:
                queue_work[key] += max(0.0, float(engine._duration(wagon, stage, nominal=True)))
                queue_depth[key] += 1

        inbound_work: dict[tuple[str, str], float] = defaultdict(float)
        inbound_jobs: set[int] = set()
        released_inbound = 0
        outbound_phases = {'outbound', 'nested_outbound'}
        jobs = list(engine.pending.values())
        jobs.extend(agent.job for agent in engine.agents if agent.job is not None)
        for job in jobs:
            if job.id in inbound_jobs or job.released_s > now or job.phase not in outbound_phases or job.wagon is None:
                continue
            inbound_jobs.add(job.id)
            released_inbound += 1
            stage = ('bogie_disassemble' if job.component == 'bogie'
                     and engine.process_topology_mode == 'nested_blocks' else job.component)
            bay = job.destination
            wagon = engine.wagons.get(job.wagon)
            if wagon is not None:
                inbound_work[stage, bay] += max(0.0, float(engine._duration(wagon, stage, nominal=True)))

        held: dict[tuple[str, str], int] = defaultdict(int)
        for stage, bay, _wagon in engine._material_held_wagons.values():
            held[stage, bay] += 1

        ready_wip: dict[str, int] = defaultdict(int)
        for wagon in engine._release_hold_queue:
            ready_wip['disassembly'] += 1
        for job in jobs:
            if job.id in inbound_jobs:
                stage = ('bogie_disassemble' if job.component == 'bogie'
                         and engine.process_topology_mode == 'nested_blocks' else job.component)
                ready_wip[stage] += 1
        for wagon in engine.wagons.values():
            if engine._wagon_admitted_s.get(wagon.spec.id, wagon.spec.release_s) > now or wagon.completed_s is not None:
                continue
            if wagon.disassembly_end_s is not None and all(
                    branch.returned_s is not None for branch in wagon.branches.values()):
                ready_wip['assembly'] += 1

        outages = engine._bay_outages
        station_rows = []
        for stage, bay in sorted(station_keys):
            key = stage, bay
            active = active_work[key]
            queued = queue_work[key]
            inbound = inbound_work[key]
            held_count = held[key]
            upstream = ready_wip[stage]
            if key in outages or held_count:
                state = 'blocked'
            elif active > 0:
                state = 'productive'
            elif queue_depth[key] > 0:
                state = 'blocked'
            elif upstream > 0:
                state = 'starved'
            else:
                state = 'inactive'
            capacity = max(1, int(engine._bay_capacities.get(stage, 1)))
            station_rows.append({
                'resource': f'{stage}:{bay}', 'stage': stage, 'bay': bay,
                'state': state, 'active_work_s': active, 'queue_work_s': queued,
                'inbound_work_s': inbound, 'queue_depth': queue_depth[key],
                'upstream_wip': upstream, 'capacity': capacity,
                'outage_remaining_s': max(0.0, float(outages.get(key, now)) - now),
                'material_holds': held_count,
            })

        corridor_rows, active_waiters = self._corridor_observation(
            engine, now, _HORIZONS[-1], secondary_horizon=_HORIZONS[0],
        )
        self.update_observation({
            'observed_at_s': now,
            'stations': station_rows,
            'corridors': corridor_rows,
            'released_inbound_jobs': released_inbound,
            'active_waiters': active_waiters,
        })

    @staticmethod
    def _corridor_observation(
        engine: Any,
        now: float,
        horizon: float = _HORIZONS[-1],
        *,
        secondary_horizon: float | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Collapse calendar aliases into physical corridors and count active headway waits."""
        occupancy: dict[str, dict[tuple[float, float, str], None]] = defaultdict(dict)
        meta = engine.calendar.follow_meta
        for resource, entries in engine.calendar.bookings.items():
            if resource.startswith(('conflict:', 'group:', 'opposing:', 'follow_gate:', 'node:')):
                continue
            if resource.startswith('corridor:'):
                corridor = resource
            elif resource in meta:
                corridor = f"corridor:{meta[resource]['group_id']}"
            elif resource.startswith('lane:'):
                corridor = resource
            else:
                continue
            for start, end, owner, *_ in entries:
                if end > now:
                    occupancy[corridor][(float(start), float(end), str(owner))] = None
        for resource, entries in engine.calendar.follow_bookings.items():
            if resource.startswith('corridor:'):
                continue
            corridor = (f"corridor:{meta[resource]['group_id']}" if resource in meta else resource)
            if not corridor.startswith(('corridor:', 'lane:')):
                continue
            for start, end, _direction, owner, *_ in entries:
                if end > now:
                    occupancy[corridor][(float(start), float(end), str(owner))] = None

        wait_by_corridor: dict[str, int] = defaultdict(int)
        waiters = 0
        for agent in engine.agents:
            waiting = agent.job is not None and (agent.index < 0 or
                      (agent.steps and agent.steps[agent.index].milestone == 'reserved_wait'))
            if not waiting:
                continue
            waiters += 1
            resource = agent.resource
            corridor = (f"corridor:{meta[resource]['group_id']}" if resource in meta else resource)
            if corridor.startswith(('corridor:', 'lane:')):
                wait_by_corridor[corridor] += 1

        def _merged_occupied(
            intervals: list[tuple[float, float, str]], end_s: float,
        ) -> tuple[float, int]:
            clipped = [
                (now if start < now else start, end_s if end > end_s else end)
                for start, end, _owner in intervals
                if end > now and start < end_s
            ]
            if not clipped:
                return 0.0, 0
            total = 0.0
            cur_start, cur_end = clipped[0]
            for start, end in clipped[1:]:
                if start <= cur_end:
                    if end > cur_end:
                        cur_end = end
                else:
                    total += cur_end - cur_start
                    cur_start, cur_end = start, end
            total += cur_end - cur_start
            return total, len(clipped)

        rows = []
        primary_end = now + horizon
        secondary_end = None if secondary_horizon is None else now + secondary_horizon
        for corridor in sorted(set(occupancy) | set(wait_by_corridor)):
            intervals = sorted(occupancy.get(corridor, {}))
            occupied_s, reservation_count = _merged_occupied(intervals, primary_end)
            row = {
                'resource': corridor,
                'occupied_s': occupied_s,
                'active_waiters': wait_by_corridor[corridor],
                'reservation_count': reservation_count,
            }
            if secondary_end is not None:
                row['occupied_900s'] = _merged_occupied(intervals, secondary_end)[0]
            rows.append(row)
        return rows, waiters

    @classmethod
    def corridor_observation(
        cls, engine: Any, now: float, horizon: float = 1800.0,
        *, secondary_horizon: float | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Public bounded corridor occupancy and active-waiter snapshot."""
        return cls._corridor_observation(
            engine, now, horizon, secondary_horizon=secondary_horizon,
        )

    def _trim_history(self, cut: float) -> None:
        empty_keys: list[str] = []
        for resource, intervals in self._history.items():
            while intervals and intervals[0][1] <= cut:
                intervals.popleft()
            if intervals:
                start, end, state = intervals[0]
                if start < cut:
                    intervals[0] = (cut, end, state)
            else:
                empty_keys.append(resource)
        for resource in empty_keys:
            self._history.pop(resource, None)

    def _apm(self) -> tuple[dict[str, Any], ...]:
        now = self._last_time_s or 0.0
        by_stage: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in self._last_observation.get('stations', ()):
            resource = str(row['resource'])
            raw_state = self._current_states.get(resource, 'unknown')
            elapsed = max(0.0, now - self._period_started.get(resource, now))
            visible_state = raw_state if elapsed >= _MIN_CLASSIFICATION_S else 'unknown'
            history = list(self._history.get(resource, ()))
            window_start = max(0.0, now - _WINDOW_S)
            durations = defaultdict(float)
            for start, end, state in history:
                overlap = max(0.0, min(now, end) - max(window_start, start))
                durations[state] += overlap
            observed = sum(durations.values())
            shares = {state: _rounded(durations[state] / observed) if observed else 0.0 for state in _STATES}
            productive = sorted((start, end) for start, end, state in history if state == 'productive')
            longest = 0.0
            streak_start = streak_end = None
            for start, end in productive:
                if streak_end is not None and start <= streak_end:
                    streak_end = max(streak_end, end)
                else:
                    if streak_start is not None:
                        longest = max(longest, streak_end - streak_start)
                    streak_start, streak_end = start, end
            if streak_start is not None:
                longest = max(longest, streak_end - streak_start)
            if raw_state == 'productive':
                longest = max(longest, elapsed)
            by_stage[str(row.get('stage', resource.split(':', 1)[0]))].append({
                'resource': resource,
                'state': visible_state,
                'active_period_s': _rounded(elapsed if raw_state == 'productive' else longest),
                'productive_share': shares['productive'],
                'blocked_share': shares['blocked'],
                'starved_share': shares['starved'],
                'inactive_share': shares['inactive'],
                'unknown_share': _rounded(max(0.0, 1.0 - sum(shares.values()))),
                'observation_s': _rounded(observed),
            })
        result = []
        for stage, rows in by_stage.items():
            total = max(1.0, sum(row['observation_s'] for row in rows))
            result.append({
                'stage': stage,
                'state': max(rows, key=lambda row: (row['observation_s'], row['state']))['state'],
                'active_period_s': _rounded(max(row['active_period_s'] for row in rows)),
                **{name: _rounded(sum(row[name] * row['observation_s'] for row in rows) / total)
                   for name in ('productive_share', 'blocked_share', 'starved_share', 'inactive_share')},
            })
        result.sort(key=lambda row: (-(row['blocked_share'] + row['starved_share']), row['stage']))
        return tuple(result[:_TOP_K])

    def _ranked_resources(self, horizon: float, kind: str | None = None,
                          limit: int = _TOP_K) -> tuple[dict[str, Any], ...]:
        ranked = []
        for row in self._last_observation.get('stations', ()):
            capacity = max(1, int(row.get('capacity', 1)))
            work = sum(_number(row.get(name)) for name in ('active_work_s', 'queue_work_s', 'inbound_work_s'))
            outage = _number(row.get('outage_remaining_s'))
            risk = min(1.0, (work + outage) / (horizon * capacity))
            if row.get('state') == 'blocked' and row.get('material_holds', 0):
                risk = max(risk, min(1.0, _number(row.get('material_holds')) * 0.18))
            ranked.append({
                'resource': row['resource'], 'kind': 'station', 'stage': row.get('stage'),
                'risk': _rounded(risk), 'workload_s': _rounded(work + outage),
                'capacity': capacity, 'queue_depth': int(row.get('queue_depth', 0)),
            })
        for row in self._last_observation.get('corridors', ()):
            occupied = row.get('occupied_900s', row.get('occupied_s')) if horizon == 900 else row.get('occupied_s')
            occupancy = min(1.0, _number(occupied) / horizon)
            wait_pressure = min(1.0, _number(row.get('active_waiters')) * 0.15)
            risk = min(1.0, 0.65 * occupancy + 0.35 * wait_pressure)
            ranked.append({
                'resource': row['resource'], 'kind': 'corridor',
                'risk': _rounded(risk), 'workload_s': _rounded(_number(occupied)),
                'capacity': 1, 'queue_depth': int(row.get('active_waiters', 0)),
            })
        rows = [row for row in ranked if kind is None or row['kind'] == kind]
        return tuple(sorted(rows, key=lambda row: (-row['risk'], row['kind'], row['resource']))[:limit])

    def predict(self) -> BottleneckForecast:
        """Return a deterministic forecast from the latest observed frontier."""
        now = self._last_time_s or 0.0
        columns_900 = self._ranked_resources(_HORIZONS[0])
        columns_1800 = self._ranked_resources(_HORIZONS[1])
        ranked_stations = self._ranked_resources(_HORIZONS[1], kind='station')
        rows_900 = columns_900
        rows_1800 = columns_1800
        stations = list(ranked_stations)
        active = stations[0] if stations else None
        candidate = next((row for row in stations if row['risk'] > 0.0
                          and row['resource'] != (active or {}).get('resource')), None)
        max_risk = max((row['risk'] for row in columns_1800), default=0.0)
        overall = 'critical' if max_risk >= .9 else 'high' if max_risk >= .75 else 'elevated' if max_risk >= .5 else 'low'
        started = (
            self._observation_started_s
            if self._observation_started_s is not None else now
        )
        elapsed = max(0.0, now - started)
        confidence = min(1.0, elapsed / _WINDOW_S)
        reasons = set()
        if any(row.get('queue_depth', 0) for row in self._last_observation.get('stations', ())):
            reasons.add('station_queue_load')
        if any(row['kind'] == 'corridor' and row['risk'] >= .25 for row in rows_1800):
            reasons.add('corridor_reservation_pressure')
        if any(row.get('material_holds', 0) for row in self._last_observation.get('stations', ())):
            reasons.add('material_hold')
        if any(row.get('outage_remaining_s', 0) > 0 for row in self._last_observation.get('stations', ())):
            reasons.add('active_bay_outage')
        apm = self._apm()
        if any(row['starved_share'] >= .2 for row in apm):
            reasons.add('upstream_wip_starvation')
        lead = None
        if candidate is not None:
            lead = _rounded(max(0.0, 1800.0 * (.72 - candidate['risk'])))
        corridors = tuple(row for row in rows_1800 if row['kind'] == 'corridor')[:_TOP_K]
        return BottleneckForecast(
            observed_at_s=_rounded(now), state_revision=self._state_revision,
            active_bottleneck=active['resource'] if active else None,
            shifting_candidate=candidate['resource'] if candidate else None,
            lead_time_estimate_s=lead, confidence=_rounded(confidence), overall_risk=overall,
            horizon_900s=rows_900, horizon_1800s=rows_1800,
            apm_stations=apm, corridor_hotspots=corridors,
            reason_codes=tuple(sorted(reasons)),
        )

    def pressure_risk(self) -> float:
        """Return the strongest bounded 30-minute causal risk for the M1 admission gate."""
        return max((row['risk'] for row in self._ranked_resources(_HORIZONS[1])), default=0.0)


def observation_from_engine(engine: Any) -> dict[str, Any]:
    """Build a detached observation without scheduled arrivals or unrevealed outcomes."""
    predictor = CausalBottleneckPredictor()
    predictor.update_from_engine(engine)
    return predictor._last_observation
