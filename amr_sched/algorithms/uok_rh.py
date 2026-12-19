"""Causally isolated projection-consistent UOK rolling-horizon kernel.

The module deliberately depends only on the immutable :class:`CausalShopSnapshot`
contract.  It neither imports the engine nor applies decisions to a simulator.
All pseudo-randomness is entity keyed, so evaluating another candidate cannot
change a wagon/operation's random variate.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from hashlib import blake2b
from itertools import combinations
from math import exp, isfinite, lgamma, log, log1p, sqrt
from statistics import fmean
from time import perf_counter
from types import MappingProxyType
from typing import Any, Literal

from amr_sched.algorithms.unified_shop_model import (
    CausalBayOp,
    CausalShopSnapshot,
    CausalTransportLeg,
    first_unblocked_departure,
)
from amr_sched.cvcr.commitment import TIER_UNCOMMITTED
from amr_sched.rf_mars.hetero_fleet import PAYLOAD_UNITS
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.stage_j.term_registry import TERM_REGISTRY, TermSpec

_EPS = 1e-9
_DEFER_STEP_S = 30.0
_TERMINAL_HORIZON_S = 10800.0


def _frozen_map(value: Mapping[Any, Any] | None) -> Mapping[Any, Any]:
    return MappingProxyType(dict(value or {}))


@dataclass(frozen=True)
class PrefixAction:
    """An exact executable prefix; order is semantic and is never normalized."""

    ordered_pairs: tuple[tuple[int, int], ...]
    preferred_stations: Mapping[tuple[int, str], str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    bay_ranks: Mapping[tuple[int, str], int] = field(
        default_factory=lambda: MappingProxyType({})
    )
    deferred_jobs: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, 'ordered_pairs', tuple((int(a), int(j)) for a, j in self.ordered_pairs))
        object.__setattr__(self, 'preferred_stations', _frozen_map(self.preferred_stations))
        object.__setattr__(self, 'bay_ranks', _frozen_map(self.bay_ranks))
        object.__setattr__(self, 'deferred_jobs', frozenset(int(j) for j in self.deferred_jobs))


@dataclass(frozen=True)
class PrefixValidation:
    valid: bool
    reason_code: str
    conflicting_job_ids: tuple[int, ...] = ()
    conflicting_agent_ids: tuple[int, ...] = ()


def _failure(
    reason: str,
    *,
    jobs: Sequence[int] = (),
    agents: Sequence[int] = (),
) -> PrefixValidation:
    return PrefixValidation(False, reason, tuple(jobs), tuple(agents))


def _dispatchable_ids(snapshot: CausalShopSnapshot) -> set[int]:
    """Read an optional explicit frontier, or reconstruct the native Stage G one."""
    explicit = getattr(snapshot, 'dispatchable_agents', None)
    now = float(snapshot.now_s)
    if explicit is not None:
        ids = {int(getattr(a, 'id', a)) for a in explicit}
    else:
        ids = {int(a) for leg in snapshot.decision_transports for a in leg.eligible_agents}
        ids.update(int(a) for a in snapshot.agent_available_s)
    return {
        aid for aid in ids
        if aid in snapshot.agent_available_s
        and float(snapshot.agent_available_s[aid]) <= now + 1e-6
    }


def validate_prefix(snapshot: CausalShopSnapshot, action: PrefixAction) -> PrefixValidation:
    """Validate the complete prefix without repairing, truncating, or reordering it."""
    pairs = action.ordered_pairs
    seen_agents: set[int] = set()
    duplicate_agents: list[int] = []
    for aid, _ in pairs:
        if aid in seen_agents and aid not in duplicate_agents:
            duplicate_agents.append(aid)
        seen_agents.add(aid)
    if duplicate_agents:
        return _failure('DUPLICATE_CARRIER', agents=duplicate_agents)

    by_job = {leg.job_id: leg for leg in snapshot.decision_transports}
    seen_jobs: set[int] = set()
    duplicate_jobs: list[int] = []
    for _, jid in pairs:
        if jid in seen_jobs and jid not in duplicate_jobs:
            duplicate_jobs.append(jid)
        seen_jobs.add(jid)
    if duplicate_jobs:
        return _failure('DUPLICATE_JOB', jobs=duplicate_jobs)

    if not pairs and snapshot.decision_transports:
        required = frozenset(leg.job_id for leg in snapshot.decision_transports)
        if action.deferred_jobs != required:
            return _failure('EMPTY_WITHOUT_DEFER', jobs=tuple(sorted(required)))
        return PrefixValidation(True, 'OK')

    dispatchable = _dispatchable_ids(snapshot)
    for aid, jid in pairs:
        leg = by_job.get(jid)
        if leg is None:
            return _failure('UNAVAILABLE_JOB', jobs=(jid,))
        tier = getattr(leg, 'commitment_tier', TIER_UNCOMMITTED)
        if bool(getattr(leg, 'locked', False)) or tier != TIER_UNCOMMITTED:
            return _failure('UNCOMMITTED_VIOLATION', jobs=(jid,))
        if aid not in leg.eligible_agents:
            return _failure('INELIGIBLE_CARRIER', jobs=(jid,), agents=(aid,))
        if aid not in dispatchable:
            return _failure('BUSY_OR_UNAVAILABLE_CARRIER', jobs=(jid,), agents=(aid,))
    return PrefixValidation(True, 'OK')


class EntityKeyedCRN:
    """Stateless, dispatch-order-independent common random numbers."""

    __slots__ = (
        '_low', '_upper', 'antithetic_rework', 'duration_cv', 'key_namespace',
        'master_seed', 'rework_prob_default',
    )

    def __init__(
        self,
        master_seed: int,
        *,
        duration_cv: float = 0.12,
        rework_prob_default: float = 0.08,
        antithetic_rework: bool = False,
        key_namespace: str = '',
    ) -> None:
        cv = float(duration_cv)
        probability = float(rework_prob_default)
        if not isfinite(cv) or cv < 0.0:
            raise ValueError('duration_cv must be finite and non-negative')
        if not isfinite(probability) or not 0.0 <= probability <= 1.0:
            raise ValueError('rework_prob_default must lie in [0, 1]')
        self.master_seed = int(master_seed)
        self.duration_cv = cv
        self.rework_prob_default = probability
        self.antithetic_rework = bool(antithetic_rework)
        self.key_namespace = str(key_namespace)
        self._low = max(0.70, 1.0 - 2.0 * cv)
        self._upper = 1.0 + 2.5 * cv

    def uniform(
        self,
        scenario_idx: int,
        entity_key: str,
        op_id: str,
        occurrence_idx: int = 0,
        rv_kind: str = 'dur',
    ) -> float:
        scenario = int(scenario_idx)
        occurrence = int(occurrence_idx)
        if scenario < 0 or occurrence < 0:
            raise ValueError('scenario_idx and occurrence_idx must be non-negative')
        payload = (
            f'{self.master_seed}\x1f{scenario}\x1f{entity_key}\x1f{op_id}'
            f'\x1f{occurrence}\x1f{rv_kind}'
        )
        if self.key_namespace:
            payload = f'{self.key_namespace}\x1f{payload}'
        word = int.from_bytes(blake2b(payload.encode('utf-8'), digest_size=8).digest(), 'big')
        return (word + 0.5) / 18446744073709551616.0

    def duration_multiplier(self, scenario_idx: int, entity_key: str, op_id: str) -> float:
        scenario = int(scenario_idx)
        if scenario < 0:
            raise ValueError('scenario_idx must be non-negative')
        if scenario == 0 or self.duration_cv == 0.0:
            return 1.0
        pair_idx = (scenario - 1) // 2
        u = self.uniform(pair_idx, entity_key, op_id, rv_kind='dur')
        if scenario % 2 == 0:
            u = 1.0 - u
        low, upper = self._low, self._upper
        # A centered triangular law.  Choosing its mode as 3-L-U makes its
        # expectation exactly one whenever that centered mode is in support.
        mode = min(upper, max(low, 3.0 - low - upper))
        if mode <= low + _EPS:
            return low + (upper - low) * sqrt(u)
        if mode >= upper - _EPS:
            return upper - (upper - low) * sqrt(1.0 - u)
        split = (mode - low) / (upper - low)
        if u < split:
            value = low + sqrt(u * (upper - low) * (mode - low))
        else:
            value = upper - sqrt((1.0 - u) * (upper - low) * (upper - mode))
        return min(upper, max(low, value))

    def rework_triggered(
        self,
        scenario_idx: int,
        wagon_id: int,
        component: str,
        prob: float | None = None,
    ) -> bool:
        scenario = int(scenario_idx)
        if scenario < 0:
            raise ValueError('scenario_idx must be non-negative')
        if scenario == 0:
            return False
        probability = self.rework_prob_default if prob is None else float(prob)
        if not isfinite(probability) or not 0.0 <= probability <= 1.0:
            raise ValueError('rework probability must lie in [0, 1]')
        entity = f'wagon:{int(wagon_id)}'
        if self.antithetic_rework:
            pair_idx = (scenario - 1) // 2
            u = self.uniform(pair_idx, entity, str(component), rv_kind='rework')
            if scenario % 2 == 0:
                u = 1.0 - u
        else:
            u = self.uniform(scenario, entity, str(component), rv_kind='rework')
        return u < probability


def _components() -> tuple[str, ...]:
    return tuple(BRANCHES)


def _permits(vehicle: Any, component: str) -> bool:
    permits = getattr(vehicle, 'permits', None)
    if permits is not None:
        try:
            return bool(permits(component, PAYLOAD_UNITS.get(component, 1)))
        except (KeyError, TypeError):
            return bool(permits(component))
    capabilities = getattr(vehicle, 'components', getattr(vehicle, 'capabilities', ()))
    return component in capabilities


def _eligible(snapshot: CausalShopSnapshot, leg: CausalTransportLeg) -> frozenset[int]:
    if leg.eligible_agents:
        return frozenset(int(a) for a in leg.eligible_agents)
    return frozenset(
        int(aid) for aid, vehicle in snapshot.agent_classes.items()
        if _permits(vehicle, leg.component)
    )


def _future_transports(snapshot: CausalShopSnapshot) -> tuple[CausalTransportLeg, ...]:
    explicit = getattr(snapshot, 'future_transports', None)
    if explicit is not None:
        return tuple(explicit)
    # Native snapshots encode known downstream transport recourse as DAG nodes.
    # Convert only transport-shaped nodes; no unreleased simulator state is read.
    result: list[CausalTransportLeg] = []
    for index, op in enumerate(snapshot.bay_ops):
        if not op.is_future_recourse:
            continue
        stage = op.stage
        component = next((c for c in _components() if stage == c or stage.startswith(f'{c}_')), None)
        if component is None and stage.startswith('ws_'):
            component = 'wheelset'
        if component is None:
            continue
        phase = 'return' if stage.endswith(('_back', '_return')) else 'outbound'
        if stage.startswith('ws_'):
            phase = 'nested_return' if stage.endswith('_back') else 'nested_outbound'
        result.append(CausalTransportLeg(
            job_id=-(index + 1), wagon_id=op.wagon_id, component=component, phase=phase,
            origin='', destination='', released_s=max(float(snapshot.now_s), float(op.release_s)),
            due_s=max(float(snapshot.now_s), float(op.release_s)) + max(1.0, float(op.duration_s)),
        ))
    return tuple(result)


def _urgency(now: float, leg: CausalTransportLeg) -> float:
    slack = float(leg.due_s) - max(now, float(leg.released_s))
    return 1.0 + 2.0 / (1.0 + max(0.0, slack) / 300.0)


def compute_temporal_hall_opportunity_cost(
    snapshot: CausalShopSnapshot,
    action: PrefixAction,
    carrier_release_s: Mapping[int, float],
) -> float:
    """Price worst-case temporal Hall bottleneck deficit over the action window.

    Evaluates the unit-consistent Hall bottleneck (maximum over non-empty
    component cuts, never summing overlapping subsets) across demand arrival
    instants within a snapshot-invariant lookahead window. Each remaining job
    consumes one carrier slot; when demand exceeds remaining eligible carriers
    on a cut, the excess jobs forced to wait are weighted by their urgency.
    """
    now = float(snapshot.now_s)
    assigned_jobs = {jid for _, jid in action.ordered_pairs}
    assigned_agents = {int(aid) for aid, _ in action.ordered_pairs}
    pending = tuple(leg for leg in snapshot.decision_transports if leg.job_id not in assigned_jobs)
    future = _future_transports(snapshot)
    all_rem = (*pending, *future)
    if not all_rem:
        return 0.0

    snap_window = now
    for leg in snapshot.decision_transports:
        for aid in _eligible(snapshot, leg):
            avail = max(now, float(snapshot.agent_available_s.get(aid, now)))
            if avail <= now + _EPS:
                empty, loaded, dock = _physical(leg, aid)
                snap_window = max(snap_window, now + empty + loaded + 2.0 * dock)
    action_window = max(
        (max(now, float(carrier_release_s.get(aid, now))) for aid in assigned_agents),
        default=now,
    )
    horizon_end = max(snap_window, action_window)

    eff_avail: dict[int, float] = {}
    for other, raw_avail in snapshot.agent_available_s.items():
        aid = int(other)
        if aid in assigned_agents:
            eff_avail[aid] = max(now, float(carrier_release_s.get(aid, now)))
        else:
            eff_avail[aid] = max(now, float(raw_avail))

    instants = sorted({
        now,
        *(
            float(leg.released_s)
            for leg in future
            if now + _EPS < float(leg.released_s) < horizon_end - _EPS
        ),
    })

    components = _components()
    cuts = tuple(
        frozenset(cut)
        for size in range(1, len(components) + 1)
        for cut in combinations(components, size)
    )
    eligibility = {leg.job_id: _eligible(snapshot, leg) for leg in all_rem}
    urgencies = {leg.job_id: _urgency(now, leg) for leg in all_rem}

    worst_deficit = 0.0
    for instant in instants:
        visible = tuple(leg for leg in all_rem if float(leg.released_s) <= instant + _EPS)
        if not visible:
            continue
        free_agents = frozenset(aid for aid, avail in eff_avail.items() if avail <= instant + _EPS)
        for cut in cuts:
            cut_legs = [leg for leg in visible if leg.component in cut]
            if not cut_legs:
                continue
            supply = sum(
                1 for aid in free_agents
                if any(aid in eligibility[leg.job_id] for leg in cut_legs)
            )
            excess = len(cut_legs) - supply
            if excess <= 0:
                continue
            cut_urgencies = sorted((urgencies[leg.job_id] for leg in cut_legs), reverse=True)
            cut_deficit = sum(cut_urgencies[supply:])
            if cut_deficit > worst_deficit:
                worst_deficit = cut_deficit
    return max(0.0, float(worst_deficit))


@dataclass(frozen=True)
class RolloutOutcome:
    scenario_idx: int
    scalar_cost: float
    tardiness: float
    integrated_tardiness: float
    n_3h: int
    e_3h: float
    pre_tard_slack: float
    hall_opp_cost: float
    corridor_delay_sum: float
    self_cost_sum: float
    terminal_value: float
    join_residual: float
    capacity_terminal: float
    transport_terminal: float
    wagon_completion_s: Mapping[int, float]
    prefix_departures: Mapping[int, float]
    prefix_deliveries: Mapping[int, float]
    prefix_delays: Mapping[int, float]
    carrier_release_s: Mapping[int, float]

    def __post_init__(self) -> None:
        for name in (
            'wagon_completion_s', 'prefix_departures', 'prefix_deliveries',
            'prefix_delays', 'carrier_release_s',
        ):
            object.__setattr__(self, name, _frozen_map(getattr(self, name)))

    @property
    def N_3h(self) -> int:  # noqa: N802 - mathematical contract spelling
        return self.n_3h

    @property
    def E_3h(self) -> float:  # noqa: N802 - mathematical contract spelling
        return self.e_3h

    @property
    def T_w(self) -> float:  # noqa: N802 - mathematical contract spelling
        return self.tardiness


@dataclass(frozen=True)
class _ContinuationResult:
    delivery: Mapping[int, float]
    release: Mapping[int, float]
    corridor_delay: float
    self_cost: float


def _physical(leg: CausalTransportLeg, aid: int) -> tuple[float, float, float]:
    return (
        max(0.0, float(leg.empty_time_by_agent.get(aid, 0.0))),
        max(0.0, float(leg.loaded_time_by_agent.get(aid, 0.0))),
        max(0.0, float(leg.dock_time_by_agent.get(aid, 0.0))),
    )


def _pack_leg(
    leg: CausalTransportLeg,
    aid: int,
    available: float,
    bookings: dict[str, list[tuple[float, float]]],
) -> tuple[float, float, float, float]:
    empty, loaded, dock = _physical(leg, aid)
    visits = leg.route_intervals_by_agent.get(aid, ())
    depart = first_unblocked_departure(available, visits, bookings)
    for resource, start, end in visits:
        if end > start:
            bookings.setdefault(resource, []).append((depart + start, depart + end))
    delivery = depart + empty + loaded + dock
    release = depart + empty + loaded + 2.0 * dock
    return depart, delivery, release, depart - available


def _continuation(
    snapshot: CausalShopSnapshot,
    legs: Sequence[CausalTransportLeg],
    releases: dict[int, float],
    bookings: dict[str, list[tuple[float, float]]],
) -> _ContinuationResult:
    now = float(snapshot.now_s)
    remaining = list(legs)
    deliveries: dict[int, float] = {}
    corridor_delay = 0.0
    self_cost = 0.0
    while remaining:
        remaining.sort(key=lambda leg: (float(leg.due_s), float(leg.released_s), leg.job_id))
        leg = remaining.pop(0)
        best: tuple[tuple[float, float, int], int, tuple[float, float, float, float]] | None = None
        for aid in sorted(_eligible(snapshot, leg)):
            if aid not in releases:
                continue
            available = max(
                now + _DEFER_STEP_S,
                float(releases[aid]),
                float(leg.released_s),
            )
            packed = _pack_leg(leg, aid, available, bookings)
            # Packing above is only a trial, so remove its tentative reservations.
            for resource, start, end in leg.route_intervals_by_agent.get(aid, ()):
                if end > start:
                    bookings[resource].pop()
            hall = float(snapshot.hall_prices.get((aid, leg.component), 0.0))
            wait_delay = max(0.0, packed[0] - max(now, float(leg.released_s)))
            score = (packed[1] + 10.0 * hall + _urgency(now, leg) * wait_delay, packed[1], aid)
            if best is None or score < best[0]:
                best = (score, aid, packed)
        if best is None:
            # A causal recourse leg without an eligible carrier retains a finite
            # deterministic recourse estimate instead of leaking future assignments.
            fallback = max(now + _DEFER_STEP_S, float(leg.released_s)) + 60.0
            deliveries[leg.job_id] = fallback
            continue
        _, aid, _ = best
        available = max(now + _DEFER_STEP_S, float(releases[aid]), float(leg.released_s))
        depart, delivery, release, _ = _pack_leg(leg, aid, available, bookings)
        releases[aid] = release
        deliveries[leg.job_id] = delivery
        corridor_delay += max(0.0, depart - max(now, float(leg.released_s)))
        empty, loaded, dock = _physical(leg, aid)
        self_cost += empty + loaded + 2.0 * dock
    return _ContinuationResult(
        MappingProxyType(deliveries), MappingProxyType(releases), corridor_delay, self_cost
    )


def _earliest_slot(
    start: float,
    duration: float,
    bookings: Sequence[tuple[float, float]],
) -> float:
    if duration <= _EPS:
        return start
    candidate = start
    for left, right in sorted(bookings):
        if right <= candidate + _EPS:
            continue
        if left >= candidate + duration - _EPS:
            break
        candidate = right
    return candidate


def _critical_tails(
    ops: Mapping[str, CausalBayOp],
    predecessors: Mapping[str, tuple[str, ...]],
) -> dict[str, float]:
    children: dict[str, list[str]] = defaultdict(list)
    for key, preds in predecessors.items():
        for pred in preds:
            children[pred].append(key)
    memo: dict[str, float] = {}
    active: set[str] = set()

    def tail(key: str) -> float:
        if key in memo:
            return memo[key]
        if key in active:
            raise ValueError(f'Cycle in causal process DAG at {key}')
        active.add(key)
        op = ops.get(key)
        own = float(op.duration_s) if op is not None else 0.0
        value = own + max((tail(child) for child in children.get(key, ())), default=0.0)
        active.remove(key)
        memo[key] = value
        return value

    for key in ops:
        tail(key)
    return memo


def rollout_prefix_action(
    snapshot: CausalShopSnapshot,
    action: PrefixAction,
    *,
    crn: EntityKeyedCRN,
    scenario_idx: int,
    enable_hall_price: bool = True,
    horizon_s: float = 10800.0,
    gamma_hall: float = 120.0,
    delay_reg_w: float = 0.10,
    self_cost_reg_w: float = 0.05,
) -> RolloutOutcome:
    """Evaluate exact prefix reservations followed by a non-anticipative rollout."""
    validation = validate_prefix(snapshot, action)
    if not validation.valid:
        raise ValueError(f'Invalid prefix: {validation.reason_code}')
    scenario = int(scenario_idx)
    if scenario < 0:
        raise ValueError('scenario_idx must be non-negative')
    horizon = float(horizon_s)
    if not isfinite(horizon) or horizon <= 0.0:
        raise ValueError('horizon_s must be finite and positive')
    for name, value in (
        ('gamma_hall', gamma_hall), ('delay_reg_w', delay_reg_w), ('self_cost_reg_w', self_cost_reg_w)
    ):
        if not isfinite(float(value)) or float(value) < 0.0:
            raise ValueError(f'{name} must be finite and non-negative')

    now = float(snapshot.now_s)
    bookings: dict[str, list[tuple[float, float]]] = {
        str(key): list(intervals) for key, intervals in snapshot.calendar_bookings.items()
    }
    if not bookings:
        for key, end in snapshot.calendar_busy_until.items():
            if float(end) > now:
                bookings[str(key)] = [(now, float(end))]
    by_job = {leg.job_id: leg for leg in snapshot.decision_transports}
    releases = {
        int(aid): max(now, float(value)) for aid, value in snapshot.agent_available_s.items()
    }
    departures: dict[int, float] = {}
    deliveries: dict[int, float] = {}
    delays: dict[int, float] = {}
    transport_completion: dict[str, float] = {}
    corridor_delay = 0.0
    self_cost = 0.0

    for aid, jid in action.ordered_pairs:
        leg = by_job[jid]
        available = max(now, releases.get(aid, now), float(leg.released_s))
        depart, delivery, release, delay = _pack_leg(leg, aid, available, bookings)
        departures[jid] = depart
        deliveries[jid] = delivery
        delays[jid] = max(0.0, delay)
        releases[aid] = release
        transport_completion[f'tr:{jid}'] = delivery
        corridor_delay += max(0.0, delay)
        empty, loaded, dock = _physical(leg, aid)
        self_cost += empty + loaded + 2.0 * dock

    prefix_releases = dict(releases)
    assigned = {jid for _, jid in action.ordered_pairs}
    deferred = tuple(leg for leg in snapshot.decision_transports if leg.job_id not in assigned)
    continuation = _continuation(snapshot, deferred, releases, bookings)
    transport_completion.update({f'tr:{jid}': t for jid, t in continuation.delivery.items()})
    corridor_delay += continuation.corridor_delay
    self_cost += continuation.self_cost

    for leg in snapshot.locked_transports:
        transport_completion[f'tr_locked:{leg.job_id}'] = now + max(0.0, float(leg.remaining_delivery_s))
        transport_completion[f'tr:{leg.job_id}'] = now + max(0.0, float(leg.remaining_delivery_s))

    # Explicit future transports are supported by newer snapshot producers.  The
    # native producer represents the same causal recourse as process DAG nodes.
    explicit_future = getattr(snapshot, 'future_transports', None)
    if explicit_future:
        future_cont = _continuation(snapshot, tuple(explicit_future), releases, bookings)
        transport_completion.update({f'tr:{jid}': t for jid, t in future_cont.delivery.items()})
        corridor_delay += future_cont.corridor_delay
        self_cost += future_cont.self_cost

    ops = {op.op_key: op for op in getattr(snapshot, 'process_ops', snapshot.bay_ops)}
    known_transport = set(transport_completion)
    predecessors: dict[str, tuple[str, ...]] = {}
    for key, op in ops.items():
        # Physical adapters carry serial-exact job parents separately from DAG keys.
        # Legacy snapshots retain their historical predecessor-only behavior.
        transport_parents = []
        for job_id in op.transport_dependencies or ():
            for prefix in ('tr', 'tr_locked'):
                candidate = f'{prefix}:{job_id}'
                if candidate in known_transport:
                    transport_parents.append(candidate)
        predecessors[key] = tuple(dict.fromkeys(
            pred for pred in (*op.predecessors, *transport_parents)
            if pred in ops or pred in known_transport
        ))
    tails = _critical_tails(ops, predecessors)
    completion = dict(transport_completion)
    bay_reservations: dict[str, list[tuple[float, float]]] = {
        str(bay): [] for bay in snapshot.bay_frontier_s
    }
    # Existing calendar bookings on a bay are genuine timing constraints too.
    for bay in list(bay_reservations):
        bay_reservations[bay].extend(bookings.get(bay, ()))
    wagon_due = {wagon.wagon_id: float(wagon.due_s) for wagon in snapshot.wagons}
    unscheduled = set(ops)
    while unscheduled:
        ready = [key for key in unscheduled if all(pred in completion for pred in predecessors[key])]
        if not ready:
            raise ValueError(f'Causal process DAG has unresolved operations: {sorted(unscheduled)}')
        ready.sort(key=lambda key: (
            int(action.bay_ranks.get((ops[key].wagon_id, ops[key].op_key),
                action.bay_ranks.get((ops[key].wagon_id, ops[key].stage), 0))),
            wagon_due.get(ops[key].wagon_id, float('inf')) - tails.get(key, 0.0),
            wagon_due.get(ops[key].wagon_id, float('inf')),
            ops[key].wagon_id,
            key,
        ))
        key = ready[0]
        op = ops[key]
        pred_ready = max((completion[pred] for pred in predecessors[key]), default=now)
        release = max(now, float(op.release_s), pred_ready)
        nominal_duration = max(0.0, float(op.duration_s))
        duration = nominal_duration
        if not op.locked and not op.is_future_recourse:
            duration *= crn.duration_multiplier(scenario, f'wagon:{op.wagon_id}', op.op_key)
            if op.stage in {'bogie', 'wheelset'} and crn.rework_triggered(
                scenario, op.wagon_id, op.stage
            ):
                duration += 0.5 * nominal_duration
        if op.is_future_recourse:
            units = (f'recourse:{op.op_key}',)
        elif op.locked and op.locked_bay:
            units = (op.locked_bay,)
        else:
            preferred = action.preferred_stations.get(
                (op.wagon_id, op.op_key),
                action.preferred_stations.get((op.wagon_id, op.stage)),
            )
            units = ((preferred,) + tuple(u for u in op.compatible_bays if u != preferred)) \
                if preferred in op.compatible_bays else op.compatible_bays
        if not units:
            raise ValueError(f'Operation {key} has no compatible bay')
        best: tuple[float, float, str, float] | None = None
        for unit in units:
            reservations = bay_reservations.setdefault(unit, [])
            frontier = max(now, float(snapshot.bay_frontier_s.get(unit, now)))
            start = _earliest_slot(max(release, frontier), duration, reservations)
            candidate = (start + duration, start, unit, start)
            if best is None or candidate[:2] < best[:2]:
                best = candidate
        if best is None:
            raise ValueError(f'Operation {key} has no schedulable bay')
        end, start, unit, _ = best
        bay_reservations[unit].append((start, end))
        completion[key] = end
        unscheduled.remove(key)

    wagon_completion: dict[int, float] = {}
    tardiness = 0.0
    integrated = 0.0
    n_3h = 0
    e_3h = 0.0
    pre_tard = 0.0
    join_residual = 0.0
    horizon_end = now + horizon
    for wagon in snapshot.wagons:
        terminal = [completion[p] for p in wagon.terminal_predecessors if p in completion]
        if not terminal:
            terminal = [end for key, end in completion.items() if key in ops and ops[key].wagon_id == wagon.wagon_id]
        c_w = max(terminal, default=now)
        wagon_completion[wagon.wagon_id] = c_w
        weight = max(0.0, float(wagon.tardiness_weight))
        tardiness += weight * max(0.0, c_w - float(wagon.due_s))
        integrated_end = min(c_w, horizon_end)
        integrated += weight * max(0.0, integrated_end - max(now, float(wagon.due_s)))
        limit_end = float(wagon.exogenous_release_s) + float(wagon.turnaround_limit_s)
        excess = max(0.0, c_w - limit_end)
        n_3h += int(c_w > limit_end + _EPS)
        e_3h += excess
        slack = float(wagon.due_s) - c_w
        exposure = max(0.0, 1.0 - slack / 600.0)
        pre_tard += weight * 10.0 * exposure * exposure
        join_residual += weight * max(0.0, c_w - horizon_end)

    hall_cost = (
        compute_temporal_hall_opportunity_cost(snapshot, action, prefix_releases)
        if enable_hall_price else 0.0
    )
    capacity_terminal = hall_cost
    transport_terminal = corridor_delay + self_cost
    terminal_value = join_residual + capacity_terminal + transport_terminal
    scalar = (
        tardiness
        + integrated / max(1.0, horizon)
        + e_3h
        + pre_tard
        + join_residual
        + float(delay_reg_w) * corridor_delay
        + float(self_cost_reg_w) * self_cost
        + float(gamma_hall) * hall_cost
    )
    return RolloutOutcome(
        scenario_idx=scenario,
        scalar_cost=float(scalar),
        tardiness=float(tardiness),
        integrated_tardiness=float(integrated),
        n_3h=n_3h,
        e_3h=float(e_3h),
        pre_tard_slack=float(pre_tard),
        hall_opp_cost=float(hall_cost),
        corridor_delay_sum=float(corridor_delay),
        self_cost_sum=float(self_cost),
        terminal_value=float(terminal_value),
        join_residual=float(join_residual),
        capacity_terminal=float(capacity_terminal),
        transport_terminal=float(transport_terminal),
        wagon_completion_s=MappingProxyType(wagon_completion),
        prefix_departures=MappingProxyType(departures),
        prefix_deliveries=MappingProxyType(deliveries),
        prefix_delays=MappingProxyType(delays),
        carrier_release_s=MappingProxyType(releases),
    )


@dataclass(frozen=True)
class UokRhConfig:
    budget_ms: float = 20.0
    max_evals: int = 128
    deterministic_budget: bool = False
    n_search_scenarios: int = 4
    n_val_scenarios: int = 4
    use_crn: bool = True
    top_k_finalists: int = 6
    enable_hall_opportunity_price: bool = True
    enable_bay_guidance: bool = True
    enable_validation_gate: bool = True
    objective_variant: Literal['lex', 'value'] = 'value'
    min_advantage_margin_s: float = 5.0
    lcb_z: float = 1.0
    latency_penalty_per_s: float = 0.0
    seed: int = 20261217
    epoch_index: int = 0
    calibrated_validation: bool = False
    validation_confidence: float = 0.95

    def __post_init__(self) -> None:
        if not isfinite(self.budget_ms):
            raise ValueError('budget_ms must be finite')
        if self.max_evals < 0 or self.n_search_scenarios < 1 or self.n_val_scenarios < 0:
            raise ValueError('Evaluation/scenario counts are invalid')
        if self.top_k_finalists < 1:
            raise ValueError('top_k_finalists must be positive')
        if self.objective_variant not in {'lex', 'value'}:
            raise ValueError('objective_variant must be lex or value')
        if self.min_advantage_margin_s < 0.0 or self.lcb_z < 0.0 or self.latency_penalty_per_s < 0.0:
            raise ValueError('Gate margins and penalties must be non-negative')
        if not isfinite(self.validation_confidence) or not 0.0 < self.validation_confidence < 1.0:
            raise ValueError('validation_confidence must lie strictly between zero and one')


@dataclass(frozen=True)
class UokRhSolution:
    """Search result; calibrated fields remain defaults for legacy validation."""
    action: PrefixAction
    improved: bool
    incumbent_cost: float
    chosen_cost: float
    search_advantage: float
    val_advantage: float
    val_lcb: float
    evals_used: int
    candidates_screened: int
    candidates_rolled_out: int
    solve_ms: float
    stop_reason: str
    gate_reason: str
    val_n_blocks: int = 0
    val_evals_used: int = 0
    val_se: float = 0.0
    val_stop_reason: str = 'NOT_RUN'
    val_inference: str = 'NOT_RUN'
    val_ci_valid: bool = False
    val_block_means: tuple[float, ...] = ()
    val_evals_available: int = 0
    val_planned_blocks: int = 0
    val_scenario_scores: tuple[tuple[int, float, float], ...] = ()

    @property
    def prefix(self) -> PrefixAction:
        return self.action


def validate_calibrated_validation_config(cfg: UokRhConfig) -> None:
    """Fail closed when physical UOK-RH explicitly requests calibrated validation."""
    if not cfg.calibrated_validation:
        return
    if (
        not cfg.enable_validation_gate
        or cfg.n_val_scenarios < 4
        or cfg.n_val_scenarios % 2
    ):
        raise ValueError(
            'Physical calibrated_validation requires enabled validation and an even '
            'n_val_scenarios of at least 4'
        )
    if cfg.max_evals <= 0 or not isfinite(cfg.budget_ms) or cfg.budget_ms <= 0.0:
        raise ValueError(
            'Physical calibrated_validation requires positive evaluation and time budgets'
        )


SERVICE_CLOCK_NOTE = (
    'n_3h/e_3h use the SERVICE clock from exogenous_release_s to predicted '
    'assembly completion with wagon.turnaround_limit_s; they are not the '
    'official disassembly-start-to-assembly process 3h KPI'
)


@dataclass(frozen=True, slots=True)
class UokTermProvenance:
    """One detached local-rollout term; never a global accounting claim."""

    term_id: str
    value: float
    coefficient: float
    weighted_value: float
    spec: TermSpec


@dataclass(frozen=True, slots=True)
class UokProvenance:
    """Read-only scalar decomposition, scenario identity, and full configuration."""

    terms: Mapping[str, UokTermProvenance]
    scalar_cost: float
    reconstructed_scalar_cost: float
    scenario_idx: int
    scenario_source: str
    config: Mapping[str, Any]
    n_3h: int
    e_3h: float
    service_clock_note: str = SERVICE_CLOCK_NOTE

    def __post_init__(self) -> None:
        object.__setattr__(self, 'terms', MappingProxyType(dict(self.terms)))
        object.__setattr__(self, 'config', MappingProxyType(dict(self.config)))


def export_uok_provenance(
    outcome: RolloutOutcome,
    cfg: UokRhConfig,
    *,
    scenario_source: str | None = None,
    horizon_s: float = _TERMINAL_HORIZON_S,
    gamma_hall: float = 120.0,
    delay_reg_w: float = 0.10,
    self_cost_reg_w: float = 0.05,
) -> UokProvenance:
    """Export all eight local terms without invoking search or mutating a result.

    The coefficient arguments must be the same arguments supplied to
    :func:`rollout_prefix_action`; their defaults are the solver's actual
    defaults.  ``config`` is detached and read-only, and legacy solution/config
    serialization is unchanged because no result field is appended.
    """
    if not isinstance(outcome, RolloutOutcome) or not isinstance(cfg, UokRhConfig):
        raise TypeError('outcome and cfg must be RolloutOutcome and UokRhConfig')
    horizon = float(horizon_s)
    if not isfinite(horizon) or horizon <= 0.0:
        raise ValueError('horizon_s must be finite and positive')
    coefficients = {
        'tardiness': 1.0,
        'integrated': 1.0 / max(1.0, horizon),
        'e_3h': 1.0,
        'pre_tard': 1.0,
        'join_residual': 1.0,
        'corridor_delay': float(delay_reg_w),
        'self_cost': float(self_cost_reg_w),
        'hall_opp_cost': float(gamma_hall),
    }
    values = {
        'tardiness': outcome.tardiness,
        'integrated': outcome.integrated_tardiness,
        'e_3h': outcome.e_3h,
        'pre_tard': outcome.pre_tard_slack,
        'join_residual': outcome.join_residual,
        'corridor_delay': outcome.corridor_delay_sum,
        'self_cost': outcome.self_cost_sum,
        'hall_opp_cost': outcome.hall_opp_cost,
    }
    terms = {
        term_id: UokTermProvenance(
            term_id, float(values[term_id]), coefficients[term_id],
            float(values[term_id]) * coefficients[term_id], TERM_REGISTRY[term_id],
        )
        for term_id in TERM_REGISTRY
    }
    reconstructed = sum(row.weighted_value for row in terms.values())
    source = scenario_source or (
        f'EntityKeyedCRN master_seed={cfg.seed + 1000003 * cfg.epoch_index}; '
        f'scenario_idx={outcome.scenario_idx}; use_crn={cfg.use_crn}; '
        'scenario 0 is nominal; nonzero scenarios use entity-keyed draws'
    )
    return UokProvenance(
        terms=MappingProxyType(terms),
        scalar_cost=float(outcome.scalar_cost),
        reconstructed_scalar_cost=float(reconstructed),
        scenario_idx=outcome.scenario_idx,
        scenario_source=source,
        config=MappingProxyType(asdict(cfg)),
        n_3h=outcome.n_3h,
        e_3h=outcome.e_3h,
    )


def _action_key(action: PrefixAction) -> tuple[Any, ...]:
    return (
        action.ordered_pairs,
        tuple(sorted(action.preferred_stations.items())),
        tuple(sorted(action.bay_ranks.items())),
        tuple(sorted(action.deferred_jobs)),
    )


def _seed_for_action(seed: int, action: PrefixAction, scenario: int) -> int:
    digest = blake2b(repr((_action_key(action), scenario)).encode('utf-8'), digest_size=8).digest()
    return int(seed) ^ int.from_bytes(digest, 'big')


def _validation_stream_seed(seed: int, epoch_index: int) -> int:
    """Domain-separate validation keys from every possible search scenario."""
    payload = f'{int(seed)}\x1f{int(epoch_index)}\x1fcalibrated-validation-v1'.encode('utf-8')
    value = int.from_bytes(blake2b(payload, digest_size=8).digest(), 'big')
    search_seed = int(seed) + 1000003 * int(epoch_index)
    return value ^ 1 if value == search_seed else value


def _greedy_action(snapshot: CausalShopSnapshot, *, hall_guided: bool) -> PrefixAction:
    available = _dispatchable_ids(snapshot)
    used: set[int] = set()
    pairs: list[tuple[int, int]] = []
    wagon_due = {wagon.wagon_id: wagon.due_s for wagon in snapshot.wagons}
    legs = sorted(snapshot.decision_transports, key=lambda leg: (
        wagon_due.get(leg.wagon_id, leg.due_s), float(leg.due_s), float(leg.released_s), leg.job_id
    ))
    for leg in legs:
        choices = [aid for aid in leg.eligible_agents if aid in available and aid not in used]
        if not choices:
            continue
        scored: list[tuple[float, int]] = []
        for aid in choices:
            empty, loaded, dock = _physical(leg, aid)
            release = max(float(snapshot.now_s), float(snapshot.agent_available_s[aid])) + empty + loaded + 2 * dock
            score = empty + loaded + 2 * dock
            if hall_guided:
                trial = PrefixAction(((aid, leg.job_id),))
                score += 120.0 * compute_temporal_hall_opportunity_cost(
                    snapshot, trial, {aid: release}
                )
            else:
                score += 10.0 * float(snapshot.hall_prices.get((aid, leg.component), 0.0))
            scored.append((score, aid))
        if not scored:
            continue
        aid = min(scored)[1]
        pairs.append((aid, leg.job_id))
        used.add(aid)
    assigned = {jid for _, jid in pairs}
    return PrefixAction(
        tuple(pairs),
        deferred_jobs=frozenset(leg.job_id for leg in snapshot.decision_transports if leg.job_id not in assigned),
    )


def _candidate_key(outcome: RolloutOutcome, action: PrefixAction, variant: str) -> tuple[Any, ...]:
    if variant == 'lex':
        return (
            outcome.n_3h, outcome.e_3h, outcome.tardiness, outcome.scalar_cost,
            len(action.deferred_jobs), _action_key(action),
        )
    return (outcome.scalar_cost, outcome.n_3h, outcome.e_3h, len(action.deferred_jobs), _action_key(action))


def _mean_se(values: Sequence[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    mean = fmean(values)
    if len(values) < 2:
        return mean, 0.0
    variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
    return mean, sqrt(max(0.0, variance) / len(values))


def _beta_continued_fraction(x: float, a: float, b: float) -> float:
    """Continued fraction for the regularized incomplete beta function."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    result = d
    for iteration in range(1, 257):
        m2 = 2 * iteration
        term = iteration * (b - iteration) * x / ((qam + m2) * (a + m2))
        d = 1.0 + term * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + term / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        result *= d * c
        term = -(a + iteration) * (qab + iteration) * x / ((a + m2) * (qap + m2))
        d = 1.0 + term * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + term / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        result *= delta
        if abs(delta - 1.0) < 3e-14:
            return result
    raise ArithmeticError('Incomplete beta continued fraction did not converge')


def _regularized_beta(x: float, a: float, b: float) -> float:
    if not 0.0 <= x <= 1.0 or a <= 0.0 or b <= 0.0:
        raise ValueError('Incomplete beta arguments are outside their domain')
    if x == 0.0:
        return 0.0
    if x == 1.0:
        return 1.0
    front = exp(
        lgamma(a + b) - lgamma(a) - lgamma(b)
        + a * log(x) + b * log1p(-x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _beta_continued_fraction(x, a, b) / a
    return 1.0 - front * _beta_continued_fraction(1.0 - x, b, a) / b


def _student_t_quantile(probability: float, degrees_freedom: int) -> float:
    """Positive Student-t quantile using only the Python standard library."""
    df = int(degrees_freedom)
    p = float(probability)
    if df < 1 or not 0.5 < p < 1.0:
        raise ValueError('Student-t quantile requires df >= 1 and 0.5 < p < 1')

    def cdf(value: float) -> float:
        x = df / (df + value * value)
        return 1.0 - 0.5 * _regularized_beta(x, 0.5 * df, 0.5)

    upper = 1.0
    while cdf(upper) < p:
        upper *= 2.0
        if not isfinite(upper):
            raise ArithmeticError('Student-t quantile overflow')
    lower = 0.0
    for _ in range(96):
        midpoint = (lower + upper) / 2.0
        if cdf(midpoint) < p:
            lower = midpoint
        else:
            upper = midpoint
    return (lower + upper) / 2.0


def _solution(
    action: PrefixAction,
    *,
    improved: bool = False,
    incumbent_cost: float = 0.0,
    chosen_cost: float | None = None,
    search_advantage: float = 0.0,
    val_advantage: float = 0.0,
    val_lcb: float = 0.0,
    evals_used: int = 0,
    candidates_screened: int = 0,
    candidates_rolled_out: int = 0,
    val_n_blocks: int = 0,
    val_evals_used: int = 0,
    val_se: float = 0.0,
    val_stop_reason: str = 'NOT_RUN',
    val_inference: str = 'NOT_RUN',
    val_ci_valid: bool = False,
    val_block_means: Sequence[float] = (),
    val_evals_available: int = 0,
    val_planned_blocks: int = 0,
    val_scenario_scores: Sequence[tuple[int, float, float]] = (),
    started: float,
    stop_reason: str,
    gate_reason: str,
) -> UokRhSolution:
    return UokRhSolution(
        action=action,
        improved=improved,
        incumbent_cost=float(incumbent_cost),
        chosen_cost=float(incumbent_cost if chosen_cost is None else chosen_cost),
        search_advantage=float(search_advantage),
        val_advantage=float(val_advantage),
        val_lcb=float(val_lcb),
        evals_used=evals_used,
        candidates_screened=candidates_screened,
        candidates_rolled_out=candidates_rolled_out,
        solve_ms=(perf_counter() - started) * 1000.0,
        stop_reason=stop_reason,
        gate_reason=gate_reason,
        val_n_blocks=val_n_blocks,
        val_evals_used=val_evals_used,
        val_se=float(val_se),
        val_stop_reason=val_stop_reason,
        val_inference=val_inference,
        val_ci_valid=val_ci_valid,
        val_block_means=tuple(float(value) for value in val_block_means),
        val_evals_available=int(val_evals_available),
        val_planned_blocks=int(val_planned_blocks),
        val_scenario_scores=tuple(
            (int(scenario), float(base), float(candidate))
            for scenario, base, candidate in val_scenario_scores
        ),
    )


def solve_uok_rh(
    snap: CausalShopSnapshot,
    h7_incumbent: PrefixAction,
    cfg: UokRhConfig = UokRhConfig(),
) -> UokRhSolution:
    """Five-stage anytime structured search with paired CRN and an LCB gate."""
    started = perf_counter()
    validation = validate_prefix(snap, h7_incumbent)
    incumbent = h7_incumbent
    gate_reason = 'OK'
    if not validation.valid:
        incumbent = _greedy_action(snap, hall_guided=False)
        repaired = validate_prefix(snap, incumbent)
        if not repaired.valid:
            incumbent = PrefixAction((), deferred_jobs=frozenset(
                leg.job_id for leg in snap.decision_transports
            ))
        gate_reason = f'INVALID_INCUMBENT_REPAIRED:{validation.reason_code}'
    if cfg.budget_ms <= 0.5 and not cfg.deterministic_budget:
        return _solution(incumbent, started=started, stop_reason='FAST_EXIT', gate_reason=gate_reason)
    if not snap.decision_transports:
        return _solution(incumbent, started=started, stop_reason='NO_DECISIONS', gate_reason=gate_reason)
    if cfg.max_evals <= 0:
        return _solution(incumbent, started=started, stop_reason='MAX_EVALS', gate_reason=gate_reason)

    deadline = started + max(0.0, cfg.budget_ms) / 1000.0

    def expired() -> bool:
        return not cfg.deterministic_budget and perf_counter() >= deadline

    common_crn = EntityKeyedCRN(cfg.seed + 1000003 * cfg.epoch_index)
    cache: dict[tuple[int, tuple[Any, ...], int], RolloutOutcome] = {}

    def evaluate(action: PrefixAction, scenario: int) -> RolloutOutcome:
        key = (int(cfg.use_crn), _action_key(action), scenario)
        cached = cache.get(key)
        if cached is not None:
            return cached
        crn = common_crn if cfg.use_crn else EntityKeyedCRN(
            _seed_for_action(cfg.seed + 1000003 * cfg.epoch_index, action, scenario)
        )
        outcome = rollout_prefix_action(
            snap, action, crn=crn, scenario_idx=scenario,
            enable_hall_price=cfg.enable_hall_opportunity_price,
        )
        cache[key] = outcome
        return outcome

    base_nominal = evaluate(incumbent, 0)
    evals_used = 1
    candidates: list[PrefixAction] = []

    def add(action: PrefixAction) -> None:
        if _action_key(action) == _action_key(incumbent):
            return
        if validate_prefix(snap, action).valid:
            candidates.append(action)

    add(_greedy_action(snap, hall_guided=True))
    add(_greedy_action(snap, hall_guided=False))
    pairs = incumbent.ordered_pairs
    for index in range(len(pairs) - 1):
        changed = list(pairs)
        changed[index], changed[index + 1] = changed[index + 1], changed[index]
        add(PrefixAction(tuple(changed), incumbent.preferred_stations, incumbent.bay_ranks, incumbent.deferred_jobs))
    for left, right in combinations(range(len(pairs)), 2):
        changed = list(pairs)
        changed[left], changed[right] = changed[right], changed[left]
        add(PrefixAction(tuple(changed), incumbent.preferred_stations, incumbent.bay_ranks, incumbent.deferred_jobs))
    by_job = {leg.job_id: leg for leg in snap.decision_transports}
    used = {aid for aid, _ in pairs}
    idle = _dispatchable_ids(snap) - used
    for index, (_, jid) in enumerate(pairs):
        for aid in sorted(idle.intersection(by_job[jid].eligible_agents)):
            changed = list(pairs)
            changed[index] = (aid, jid)
            add(PrefixAction(tuple(changed), incumbent.preferred_stations, incumbent.bay_ranks, incumbent.deferred_jobs))
    for left, right in combinations(range(len(pairs)), 2):
        aid_l, jid_l = pairs[left]
        aid_r, jid_r = pairs[right]
        if aid_r in by_job[jid_l].eligible_agents and aid_l in by_job[jid_r].eligible_agents:
            changed = list(pairs)
            changed[left], changed[right] = (aid_r, jid_l), (aid_l, jid_r)
            add(PrefixAction(tuple(changed), incumbent.preferred_stations, incumbent.bay_ranks, incumbent.deferred_jobs))

    assigned = {jid for _, jid in pairs}
    now = float(snap.now_s)
    protected = {
        jid for _, jid in pairs
        if jid in snap.repair_cone_jobs or now - float(by_job[jid].released_s) >= 600.0
    }
    unassigned = [leg for leg in snap.decision_transports if leg.job_id not in assigned]
    for index, (aid, old_jid) in enumerate(pairs):
        if old_jid in protected:
            continue
        for leg in unassigned:
            if aid not in leg.eligible_agents:
                continue
            changed = list(pairs)
            changed[index] = (aid, leg.job_id)
            deferred = (incumbent.deferred_jobs | {old_jid}) - {leg.job_id}
            add(PrefixAction(tuple(changed), incumbent.preferred_stations, incumbent.bay_ranks, deferred))
        # Explicit single-job deferral (matching deletion) to preserve a scarce carrier.
        reduced = pairs[:index] + pairs[index + 1:]
        add(PrefixAction(
            reduced,
            incumbent.preferred_stations,
            incumbent.bay_ranks,
            incumbent.deferred_jobs | {old_jid},
        ))
    # Explicit matching insertion when both an unassigned job and idle eligible carrier exist.
    for leg in unassigned:
        for aid in sorted(idle.intersection(leg.eligible_agents)):
            add(PrefixAction(
                pairs + ((aid, leg.job_id),),
                incumbent.preferred_stations,
                incumbent.bay_ranks,
                incumbent.deferred_jobs - {leg.job_id},
            ))

    if cfg.enable_bay_guidance:
        for op in getattr(snap, 'process_ops', snap.bay_ops):
            if op.locked or op.is_future_recourse:
                continue
            for delta in (-1, 1):
                ranks = dict(incumbent.bay_ranks)
                key = (op.wagon_id, op.op_key)
                ranks[key] = int(ranks.get(key, 0)) + delta
                add(PrefixAction(pairs, incumbent.preferred_stations, ranks, incumbent.deferred_jobs))
            if len(op.compatible_bays) > 1:
                stations = dict(incumbent.preferred_stations)
                current = stations.get((op.wagon_id, op.op_key), op.compatible_bays[0])
                alternatives = [unit for unit in op.compatible_bays if unit != current]
                stations[(op.wagon_id, op.op_key)] = alternatives[0]
                add(PrefixAction(pairs, stations, incumbent.bay_ranks, incumbent.deferred_jobs))

    unique: dict[tuple[Any, ...], PrefixAction] = {}
    for candidate in candidates:
        unique.setdefault(_action_key(candidate), candidate)
    screened: list[tuple[tuple[Any, ...], PrefixAction, RolloutOutcome]] = []
    stop_reason = 'COMPLETED'
    for candidate in unique.values():
        if evals_used >= cfg.max_evals or expired():
            stop_reason = 'MAX_EVALS' if evals_used >= cfg.max_evals else 'BUDGET_EXHAUSTED'
            break
        outcome = evaluate(candidate, 0)
        evals_used += 1
        screened.append((_candidate_key(outcome, candidate, cfg.objective_variant), candidate, outcome))

    if not screened:
        return _solution(
            incumbent, incumbent_cost=base_nominal.scalar_cost, evals_used=evals_used,
            started=started, stop_reason=stop_reason if stop_reason != 'COMPLETED' else 'NO_NEIGHBORS',
            gate_reason=gate_reason if gate_reason != 'OK' else 'NO_CANDIDATES',
        )
    screened.sort(key=lambda row: row[0])
    finalists = screened[:min(cfg.top_k_finalists, len(screened))]
    candidates_screened = len(screened)

    base_search = [base_nominal]
    for scenario in range(1, cfg.n_search_scenarios):
        if evals_used >= cfg.max_evals or expired():
            stop_reason = 'MAX_EVALS' if evals_used >= cfg.max_evals else 'BUDGET_EXHAUSTED'
            break
        base_search.append(evaluate(incumbent, scenario))
        evals_used += 1

    best_action = incumbent
    best_nominal = base_nominal
    best_advantage = 0.0
    best_search_lcb = -float('inf')

    rolled_out = 0
    for _, candidate, nominal in finalists:
        if evals_used >= cfg.max_evals or expired():
            stop_reason = 'MAX_EVALS' if evals_used >= cfg.max_evals else 'BUDGET_EXHAUSTED'
            break
        outcomes = [nominal]
        for scenario in range(1, len(base_search)):
            if evals_used >= cfg.max_evals or expired():
                stop_reason = 'MAX_EVALS' if evals_used >= cfg.max_evals else 'BUDGET_EXHAUSTED'
                break
            outcomes.append(evaluate(candidate, scenario))
            evals_used += 1
        if len(outcomes) != len(base_search):
            break
        rolled_out += 1
        differences = [base.scalar_cost - outcome.scalar_cost for base, outcome in zip(base_search, outcomes)]
        advantage, se = _mean_se(differences)
        search_lcb = advantage - cfg.lcb_z * se
        rank = (search_lcb, advantage, -nominal.scalar_cost, -len(candidate.deferred_jobs))
        best_rank = (best_search_lcb, best_advantage, -best_nominal.scalar_cost, -len(best_action.deferred_jobs))
        if best_action is incumbent or rank > best_rank:
            best_action = candidate
            best_nominal = nominal
            best_advantage = advantage
            best_search_lcb = search_lcb


    if best_action is incumbent or best_advantage <= 0.0:
        return _solution(
            incumbent, incumbent_cost=base_nominal.scalar_cost,
            search_advantage=best_advantage, evals_used=evals_used,
            candidates_screened=candidates_screened, candidates_rolled_out=rolled_out,
            started=started, stop_reason=stop_reason,
            gate_reason=gate_reason if gate_reason != 'OK' else 'NO_SEARCH_IMPROVEMENT',
        )
    if cfg.objective_variant == 'lex' and (
        best_nominal.n_3h > base_nominal.n_3h
        or best_nominal.e_3h > base_nominal.e_3h + _EPS
    ):
        return _solution(
            incumbent, incumbent_cost=base_nominal.scalar_cost, search_advantage=best_advantage,
            evals_used=evals_used, candidates_screened=candidates_screened,
            candidates_rolled_out=rolled_out, started=started, stop_reason=stop_reason,
            gate_reason='LEX_REGRESSION',
        )

    val_advantage = 0.0
    val_lcb = 0.0
    accepted = best_search_lcb > cfg.min_advantage_margin_s
    final_gate = 'SEARCH_LCB'
    val_n_blocks = 0
    val_evals_used = 0
    val_se = 0.0
    val_stop_reason = 'NOT_RUN'
    val_inference = 'NOT_RUN'
    val_ci_valid = False
    val_block_means: list[float] = []
    val_evals_available = max(0, cfg.max_evals - evals_used) if cfg.calibrated_validation else 0
    val_planned_blocks = cfg.n_val_scenarios // 2 if cfg.calibrated_validation else 0
    val_scenario_scores: list[tuple[int, float, float]] = []
    if cfg.enable_validation_gate and cfg.n_val_scenarios > 0:
        accepted = False
        if cfg.calibrated_validation:
            final_gate = 'VALIDATION_CI'
            val_inference = 'STUDENT_T_CI'
            planned_blocks = cfg.n_val_scenarios // 2
            if cfg.n_val_scenarios % 2:
                final_gate = 'VALIDATION_ODD'
                val_stop_reason = 'ODD_SCENARIO_COUNT'
            elif planned_blocks < 2:
                final_gate = 'VALIDATION_INSUFFICIENT'
                val_stop_reason = 'INSUFFICIENT_BLOCKS'
            else:
                # Calibrated validation is paired even when search CRN is disabled.
                # Its key namespace is disjoint from search for arbitrarily large budgets.
                validation_crn = EntityKeyedCRN(
                    _validation_stream_seed(cfg.seed, cfg.epoch_index),
                    antithetic_rework=True,
                    key_namespace='uok-rh-calibrated-validation-v1',
                )

                def evaluate_validation(action: PrefixAction, scenario: int) -> RolloutOutcome:
                    return rollout_prefix_action(
                        snap, action, crn=validation_crn, scenario_idx=scenario,
                        enable_hall_price=cfg.enable_hall_opportunity_price,
                    )

                for block_idx in range(planned_blocks):
                    if evals_used + 4 > cfg.max_evals or expired():
                        stop_reason = (
                            'MAX_EVALS' if evals_used + 4 > cfg.max_evals
                            else 'BUDGET_EXHAUSTED'
                        )
                        val_stop_reason = stop_reason
                        break
                    differences: list[float] = []
                    for scenario in (2 * block_idx + 1, 2 * block_idx + 2):
                        base = evaluate_validation(incumbent, scenario)
                        candidate_outcome = evaluate_validation(best_action, scenario)
                        evals_used += 2
                        val_evals_used += 2
                        val_scenario_scores.append((
                            scenario, base.scalar_cost, candidate_outcome.scalar_cost,
                        ))
                        differences.append(base.scalar_cost - candidate_outcome.scalar_cost)
                    val_block_means.append(fmean(differences))
                    # Block accounting is atomic; its final rollout may cross the deadline.
                    if expired():
                        stop_reason = 'BUDGET_EXHAUSTED'
                        val_stop_reason = stop_reason
                        break
                val_n_blocks = len(val_block_means)
                val_advantage, val_se = _mean_se(val_block_means)
                if val_n_blocks == planned_blocks and val_stop_reason == 'NOT_RUN':
                    val_stop_reason = 'COMPLETED'
                    # Normal-theory two-sided CI; block keys are disjoint across blocks.
                    t_quantile = _student_t_quantile(
                        (1.0 + cfg.validation_confidence) / 2.0,
                        val_n_blocks - 1,
                    )
                    val_lcb = val_advantage - t_quantile * val_se
                    val_ci_valid = True
                    accepted = val_lcb > cfg.min_advantage_margin_s
                else:
                    final_gate = 'VALIDATION_INCOMPLETE'
        else:
            final_gate = 'VALIDATION_LCB'
            differences: list[float] = []
            for offset in range(cfg.n_val_scenarios):
                if evals_used + 2 > cfg.max_evals or expired():
                    stop_reason = 'MAX_EVALS' if evals_used + 2 > cfg.max_evals else 'BUDGET_EXHAUSTED'
                    break
                scenario = 1000 + offset
                base = evaluate(incumbent, scenario)
                candidate_outcome = evaluate(best_action, scenario)
                evals_used += 2
                differences.append(base.scalar_cost - candidate_outcome.scalar_cost)
            if len(differences) == cfg.n_val_scenarios:
                val_advantage, val_se = _mean_se(differences)
                val_lcb = val_advantage - cfg.lcb_z * val_se
                accepted = val_lcb > cfg.min_advantage_margin_s
            else:
                val_advantage, val_se = _mean_se(differences)
                val_lcb = val_advantage - cfg.lcb_z * val_se

    latency = cfg.latency_penalty_per_s * (perf_counter() - started)
    if accepted and cfg.calibrated_validation and expired():
        # CI/latency work also belongs to the wall budget.
        accepted = False
        stop_reason = 'BUDGET_EXHAUSTED'
        val_stop_reason = stop_reason
        val_ci_valid = False
        val_lcb = 0.0
        final_gate = 'VALIDATION_INCOMPLETE'
    if accepted:
        if cfg.enable_validation_gate and cfg.n_val_scenarios > 0:
            accepted = val_lcb - latency > cfg.min_advantage_margin_s
        else:
            accepted = best_search_lcb - latency > cfg.min_advantage_margin_s
    if accepted:
        return _solution(
            best_action, improved=True, incumbent_cost=base_nominal.scalar_cost,
            chosen_cost=best_nominal.scalar_cost, search_advantage=best_advantage,
            val_advantage=val_advantage, val_lcb=val_lcb, evals_used=evals_used,
            candidates_screened=candidates_screened, candidates_rolled_out=rolled_out,
            val_n_blocks=val_n_blocks, val_evals_used=val_evals_used, val_se=val_se,
            val_stop_reason=val_stop_reason, val_inference=val_inference,
            val_ci_valid=val_ci_valid, val_block_means=val_block_means,
            val_evals_available=val_evals_available, val_planned_blocks=val_planned_blocks,
            val_scenario_scores=val_scenario_scores,
            started=started, stop_reason=stop_reason,
            gate_reason='ACCEPTED' if gate_reason == 'OK' else f'{gate_reason};ACCEPTED',
        )
    return _solution(
        incumbent, incumbent_cost=base_nominal.scalar_cost, search_advantage=best_advantage,
        val_advantage=val_advantage, val_lcb=val_lcb, evals_used=evals_used,
        candidates_screened=candidates_screened, candidates_rolled_out=rolled_out,
        val_n_blocks=val_n_blocks, val_evals_used=val_evals_used, val_se=val_se,
        val_stop_reason=val_stop_reason, val_inference=val_inference,
        val_ci_valid=val_ci_valid, val_block_means=val_block_means,
            val_evals_available=val_evals_available, val_planned_blocks=val_planned_blocks,
            val_scenario_scores=val_scenario_scores,
        started=started, stop_reason=stop_reason,
        gate_reason=final_gate if gate_reason == 'OK' else f'{gate_reason};{final_gate}',
    )


__all__ = [
    'EntityKeyedCRN',
    'PrefixAction',
    'PrefixValidation',
    'RolloutOutcome',
    'UokRhConfig',
    'UokRhSolution',
    'SERVICE_CLOCK_NOTE',
    'UokProvenance',
    'UokTermProvenance',
    'compute_temporal_hall_opportunity_cost',
    'export_uok_provenance',
    'rollout_prefix_action',
    'solve_uok_rh',
    'validate_calibrated_validation_config',
    'validate_prefix',
]
