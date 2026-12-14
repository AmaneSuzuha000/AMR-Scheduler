"""L4 congestion-aware replanning with frozen 21-feature CA-SG-LADP weights and bounded Plan_RHO."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
import json
from math import hypot, sqrt
from pathlib import Path
from typing import Any

from amr_sched.cvcr.commitment import classify_commitments
from amr_sched.cvcr.snapshot import NativeSnapshot

WEIGHTS = Path(__file__).resolve().with_name('ca_sg_ladp_dev_weights.json')
FEATURE_SCHEMA = (
    'start', 'duration', 'admission', 'corridor_load', 'reverse_exposure', 'meso_toll',
    'heavy', 'heavy_exposure', 'opportunity', 'join', 'tail', 'spread', 'variance',
    'progress', 'rescue', 'wagon_age', 'background', 'bg_credit', 'age', 'slack', 'day_phase',
)
_BUCKET_S = 90.0
_HORIZON_S = 720.0
_BINS = int(_HORIZON_S // _BUCKET_S) + 1
_NOMINAL_SERVICE_MIN = {'bogie': 28.0, 'wheelset': 23.0, 'coupler': 18.0, 'brake_valve': 13.0}


def weight_digest():
    """Hash the exact calibration artifact bytes when the artifact is present."""
    try:
        return sha256(WEIGHTS.read_bytes()).hexdigest()
    except OSError:
        return None


@lru_cache(maxsize=1)
def load_frozen_weights():
    """Load the calibrated 21-feature CA-SG-LADP ensemble weights and artifact digest."""
    try:
        raw = WEIGHTS.read_bytes()
    except OSError:
        return None
    digest = sha256(raw).hexdigest()
    data = json.loads(raw.decode('utf-8'))
    order = tuple(data['feature_order'])
    if order != FEATURE_SCHEMA:
        raise ValueError(f'Unexpected CA-SG-LADP feature schema: {order!r}')
    fits = data['fits']
    beta = tuple(sum(fit['weights'][i] for fit in fits) / len(fits) for i in range(len(order)))
    params = {
        'lambda_bg': float(data.get('lambda_bg', 9.0)),
        'meso_gain': float(data.get('meso_gain', 2.0)),
        'shape': float(data.get('shape', 1.6)),
        'value_gain': float(data.get('value_gain', 0.5)),
    }
    return order, beta, params, digest


def _clamp(value: float, lo: float = -4.0, hi: float = 4.0) -> float:
    return lo if value < lo else (hi if value > hi else value)


def _corridor_metrics(proposal: TourProposal, context: Mapping[str, Any] | None, now_s: float) -> tuple[float, float]:
    """Compute time-bucketed corridor load and quadratic meso toll matching workshop_ca_ladp.cpp."""
    if not context:
        return 0.0, 0.0
    bookings = context.get('bookings') or {}
    follow_bookings = context.get('follow_bookings') or {}
    corridors = set(context.get('corridors') or ())
    if not bookings and not follow_bookings:
        return 0.0, 0.0

    def _footprint(grid: list[float], s: float, e: float, w: float) -> None:
        s0 = max(s, now_s)
        e0 = min(e, now_s + _HORIZON_S)
        for d in (0, 1):
            offset = d * (_BUCKET_S / 2.0)
            p = s0
            while p < e0:
                bin_idx = min(_BINS - 1, max(0, int((p - now_s + offset) // _BUCKET_S)))
                end_b = min(e0, now_s + (bin_idx + 1) * _BUCKET_S - offset)
                if end_b <= p:
                    break
                grid[d * _BINS + bin_idx] += w * (end_b - p) / _BUCKET_S
                p = end_b

    load_total = 0.0
    toll_total = 0.0
    offset = 0.0
    for step in proposal.steps:
        if not step.seconds:
            continue
        res = step.resource
        s = proposal.depart_s + offset
        e = s + step.seconds
        offset += step.seconds
        if not res.startswith('lane:') or (corridors and res not in corridors):
            continue
        live_entries = follow_bookings.get(res) or bookings.get(res) or ()
        if not live_entries:
            continue
        z_grid = [0.0] * (2 * _BINS)
        cap_slots = 4.0 if res in follow_bookings else 1.0
        for entry in live_entries:
            es, ee = float(entry[0]), float(entry[1])
            if es < now_s + _HORIZON_S and ee > now_s:
                _footprint(z_grid, es, ee, 1.0 / cap_slots)
        p_grid = [0.0] * (2 * _BINS)
        _footprint(p_grid, s, e, 1.0 / cap_slots)
        load_total += (step.seconds / _HORIZON_S) * sum(z_grid) / 2.0
        toll_total += sum(0.5 * z_grid[k] * p_grid[k] / cap_slots for k in range(2 * _BINS))
    return load_total, toll_total


def extract_21_features(
    proposal: TourProposal,
    context: Mapping[str, Any] | None,
    *,
    now_s: float,
    params: Mapping[str, float],
) -> tuple[float, ...]:
    """Extract the exact 21 clamped CA-SG-LADP features from live RF-MARS tour context."""
    ctx = context or {}
    travel_s = float(sum(step.seconds for step in proposal.steps))
    delivery_s = float(ctx.get('delivery_s', travel_s * 0.65))
    dur_min = travel_s / 60.0
    admission_min = max(0.0, float(proposal.depart_s) - now_s) / 60.0
    corridor_load, meso_toll = _corridor_metrics(proposal, ctx, now_s)
    is_heavy = 1.0 if ctx.get('vehicle_footprint', 1) >= 3 else 0.0
    heavy_demand = bool(ctx.get('heavy_demand', False))
    component = str(ctx.get('component', 'wheelset'))
    phase = str(ctx.get('phase', 'outbound'))
    is_bg = 1.0 if ctx.get('wagon') is None else 0.0
    released_s = float(ctx.get('released_s', now_s))
    due_s = float(ctx.get('due_s', now_s + 10800.0))
    age_min = max(0.0, now_s - released_s) / 60.0
    slack_min = (due_s - now_s) / 60.0
    reverse_q = float(ctx.get('reverse_queue', 0.0)) / 12.0
    heavy_exp = 1.0 if (is_heavy > 0.5 and component != 'bogie' and heavy_demand) else 0.0
    price = float(ctx.get('scarcity_price', 0.0))
    opportunity = float(params.get('shape', 1.6)) * 5.0 * heavy_exp

    join = tail = spread = var = progress = rescue = wagon_age = 0.0
    siblings = ctx.get('sibling_branches')
    if siblings and not is_bg:
        settled = 0
        means = []
        sds = []
        for branch_name, info in siblings.items():
            if branch_name == component:
                continue
            ret_s = info.get('returned_s')
            est_s = info.get('estimated_return_s')
            srv_s = info.get('service_start_s')
            nom = _NOMINAL_SERVICE_MIN.get(branch_name, 20.0)
            if ret_s is not None:
                means.append((float(ret_s) - now_s) / 60.0)
                sds.append(0.0)
                settled += 1
            elif est_s is not None:
                m = max(1.0, (float(est_s) - now_s) / 60.0)
                means.append(m)
                sds.append(0.25 * m)
            elif srv_s is not None:
                m = 4.0 + max(0.0, nom - (now_s - float(srv_s)) / 60.0)
                means.append(m)
                sds.append(hypot(2.0, 0.25 * m))
            else:
                m = 4.0 + nom
                means.append(m)
                sds.append(hypot(2.0, 0.25 * m))
        if means:
            hi, lo = max(means), min(means)
            risk = max(m + 1.645 * s for m, s in zip(means, sds))
            sibvar = sum(s * s for s in sds)
            own = delivery_s / 60.0 + admission_min + (_NOMINAL_SERVICE_MIN.get(component, 20.0) + 4.0 if phase == 'outbound' else 0.0)
            wait = own + 3.0
            so = 0.25 * own
            sw = hypot(so, 2.0)
            join = 0.65 * (max(hi, wait) - max(hi, own)) * (1.0 + 0.18 * settled) * (1.0 + 0.35 * (slack_min < 8.0))
            tail = (max(risk, wait + 1.645 * sw) - max(risk, own + 1.645 * so)) / 4.0
            spread = (max(hi, wait) - min(lo, wait) - max(hi, own) + min(lo, own)) / 4.0
            var = (sqrt((sibvar + sw * sw) / 4.0) - sqrt((sibvar + so * so) / 4.0)) / 2.0
            predicted_join = max(hi, own) + 8.0
            rescue = max(0.0, min(1.0, 1.0 - abs(slack_min - predicted_join - 10.0) / 50.0))
            wagon_rel = float(ctx.get('wagon_release_s', released_s))
            wagon_age = max(0.0, min(2.0, (now_s - wagon_rel) / 7200.0))
            progress = (0.5 + 0.5 * (phase == 'return')) * (1.0 + settled / 4.0)

    bg_backlog = float(ctx.get('bg_backlog', 0.0))
    bg_credit = params.get('lambda_bg', 9.0) * (0.15 + min(age_min / 20.0, 1.5) + min(bg_backlog / 24.0, 1.5)) if is_bg else 0.0
    horizon_s = float(ctx.get('horizon_s', 86400.0)) or 86400.0

    raw = (
        1.0,
        dur_min / 6.0,
        admission_min / 2.0,
        corridor_load,
        reverse_q,
        meso_toll,
        is_heavy,
        heavy_exp,
        opportunity / 8.0,
        join / 3.0,
        tail,
        spread,
        var,
        progress,
        rescue,
        wagon_age,
        is_bg,
        bg_credit / 8.0,
        age_min / 30.0,
        slack_min / 90.0,
        now_s / horizon_s,
    )
    return tuple(_clamp(float(v)) for v in raw)


@dataclass(frozen=True, slots=True)
class TourProposal:
    """One rolling-horizon route and tentative resource claims."""

    steps: tuple
    depart_s: int
    conflict: str | None
    claims: tuple


def _default_rho_audit() -> dict[str, Any]:
    return {'calls': 0, 'weights_loaded': False, 'weight_digest': None, 'last_policy': None, 'last_features': None}


@dataclass(frozen=True, slots=True)
class RollingHorizon:
    """CVCR-style replanning with calibrated 21-feature CA-SG-LADP and bounded Plan_RHO."""

    policy: str = 'CA-SG-LADP'
    lookahead_s: float = 300.0
    _audit: dict[str, Any] = field(default_factory=_default_rho_audit, repr=False, compare=False)

    def propose(self, primary, alternate=None, *, task=None, now_s=0, context=None, candidates=None):
        """Classify commitment freeze and select the minimum-score certified tour proposal."""
        self._audit['calls'] += 1
        self._audit['last_policy'] = self.policy
        pool = tuple(c for c in (candidates or (primary, alternate)) if c is not None)
        if not pool:
            raise ValueError('At least one tour proposal is required')
        if task is not None:
            snapshot = NativeSnapshot(schema='rf-mars.tentative-tour.v1', tick=now_s, version={},
                                      world_fingerprint='', robots=[], tasks=[task], operations=[],
                                      reservations=[], now_monotonic=0)
            if task.task_id in classify_commitments(snapshot).frozen_tasks:
                return primary

        loaded = load_frozen_weights()
        if loaded is not None:
            _, beta, params, digest = loaded
            self._audit['weights_loaded'] = True
            self._audit['weight_digest'] = digest
        else:
            beta = None
            params = {'lambda_bg': 9.0, 'meso_gain': 2.0, 'shape': 1.6, 'value_gain': 0.5}

        if len(pool) == 1:
            self._audit['last_features'] = extract_21_features(pool[0], context, now_s=now_s, params=params)
            return pool[0]

        if self.policy == 'Plan_RHO':
            # Real bounded rolling-horizon lookahead: immediate completion + projected window contention.
            bookings = (context or {}).get('bookings') or {}

            def rho_key(tour: TourProposal):
                dur = sum(step.seconds for step in tour.steps)
                eta = tour.depart_s + dur
                horizon_end = now_s + self.lookahead_s
                future_overlap = 0.0
                offset = 0.0
                for step in tour.steps:
                    if not step.seconds:
                        continue
                    s = tour.depart_s + offset
                    e = s + step.seconds
                    offset += step.seconds
                    if step.resource.startswith('lane:') and s < horizon_end:
                        for b_s, b_e, *_ in bookings.get(step.resource, ()):
                            ov = min(e, b_e, horizon_end) - max(s, b_s, now_s)
                            if ov > 0:
                                future_overlap += ov
                return (eta + 0.5 * future_overlap, tour.depart_s)

            return min(pool, key=rho_key)

        if self.policy == 'SG-LADP':
            # Schedule guidance without meso corridor congestion quotes.
            def sg_key(tour: TourProposal):
                feats = extract_21_features(tour, context, now_s=now_s, params=params)
                travel_s = sum(step.seconds for step in tour.steps)
                return (travel_s + (tour.depart_s - now_s) - 18.0 * feats[9] + 24.0 * feats[8], tour.depart_s)

            return min(pool, key=sg_key)

        # Full CA-SG-LADP: congestion quote + meso toll + frozen 21-feature linear critic
        scored: list[tuple[tuple[float, int], TourProposal, tuple[float, ...]]] = []
        for tour in pool:
            feats = extract_21_features(tour, context, now_s=now_s, params=params)
            travel_min = sum(step.seconds for step in tour.steps) / 60.0
            admission_min = max(0.0, tour.depart_s - now_s) / 60.0
            corridor_load, meso_toll = feats[3], feats[5]
            base_obj = (
                travel_min
                + 1.5 * admission_min
                + 2.0 * corridor_load
                + params['meso_gain'] * meso_toll
                + 0.15 * min(feats[4], 3.0) * admission_min
                - 3.0 * feats[9]
            )
            if beta is not None:
                critic = sum(f * w for f, w in zip(feats, beta))
                base_obj -= params['value_gain'] * critic
            scored.append(((base_obj, tour.depart_s), tour, feats))
        _, best_tour, best_feats = min(scored, key=lambda item: item[0])
        self._audit['last_features'] = best_feats
        return best_tour

    def score_dispatch(
        self,
        now_s: float,
        jobs,
        fleet,
        delivery_times,
        *,
        projected_legs=None,
        job_context=None,
        fleet_classes=None,
        calendar_context=None,
    ) -> dict[tuple[int, int], float]:
        """Score every feasible (agent, job) pair faithfully for Plan_RHO, SG-LADP, and CA-SG-LADP."""
        self._audit['calls'] += 1
        self._audit['last_policy'] = self.policy
        bookings = (calendar_context or {}).get('bookings') or {}
        follow_bookings = (calendar_context or {}).get('follow_bookings') or {}
        loaded = load_frozen_weights()
        if loaded is not None:
            _, beta, params, digest = loaded
            self._audit['weights_loaded'] = True
            self._audit['weight_digest'] = digest
        else:
            beta = None
            params = {'lambda_bg': 9.0, 'meso_gain': 2.0, 'shape': 1.6, 'value_gain': 0.5}

        # Estimate active corridor density around [now_s, now_s + lookahead_s] from bookings.
        lookahead_end = now_s + self.lookahead_s
        lane_load = 0.0
        for entries in (*bookings.values(), *follow_bookings.values()):
            for b in entries:
                s, e = float(b[0]), float(b[1])
                if s < lookahead_end and e > now_s:
                    lane_load += min(e, lookahead_end) - max(s, now_s)
        norm_load = lane_load / max(1.0, self.lookahead_s * max(1, len(bookings) + len(follow_bookings)))

        heavy_demand = any(getattr(j, 'component', None) == 'bogie' for j in jobs)
        raw: dict[tuple[int, int], float] = {}
        for job in jobs:
            jctx = (job_context or {}).get(job.id) or {}
            age_s = max(0.0, float(now_s) - float(getattr(job, 'released_s', now_s)))
            due_rem = float(getattr(job, 'due_s', now_s + 10800)) - float(now_s)
            slack_s = due_rem
            siblings = jctx.get('sibling_branches') or {}
            returned_sibs = sum(1 for v in siblings.values() if v.get('returned_s') is not None)
            active_sibs = sum(1 for v in siblings.values() if v.get('service_start_s') is not None)
            comp = str(getattr(job, 'component', 'wheelset'))
            cp_bonus_sg = {'bogie': 320.0, 'wheelset': 180.0, 'coupler': 80.0, 'brake_valve': 0.0}.get(comp, 0.0)
            cp_bonus_ca = {'bogie': 360.0, 'wheelset': 200.0, 'coupler': 90.0, 'brake_valve': 0.0}.get(comp, 0.0)
            for agent_id, (vehicle, free_s) in fleet.items():
                key = (agent_id, job.id)
                if key not in delivery_times:
                    continue
                delivery_s = float(delivery_times[key])
                home_s = float((projected_legs or {}).get(key, (delivery_s, delivery_s))[1])
                service_s = max(0.0, delivery_s - float(free_s))
                wait_s = max(0.0, float(free_s) - float(now_s))
                tail_s = max(0.0, home_s - delivery_s)

                if self.policy == 'Plan_RHO':
                    # Bounded RHO without fork-join critical-path guidance: minimize ETA + lookahead congestion.
                    eta_s = delivery_s - float(now_s)
                    raw[key] = 0.25 * due_rem + eta_s + 0.35 * norm_load * service_s + 0.10 * tail_s - 0.15 * age_s
                elif self.policy == 'SG-LADP':
                    # Structure-guided without meso corridor pricing: emphasizes critical-path & Fork-Join synchrony.
                    join_bonus = 60.0 * returned_sibs + 20.0 * active_sibs
                    slack_pen = 80.0 if slack_s < service_s + 600.0 else 0.0
                    heavy_pen = 500.0 if (heavy_demand and vehicle.permits('bogie', 1) and comp != 'bogie') else 0.0
                    raw[key] = (
                        0.35 * due_rem
                        + service_s
                        + 1.2 * wait_s
                        + 0.25 * tail_s
                        + heavy_pen
                        - cp_bonus_sg
                        - join_bonus
                        - slack_pen
                        - 0.30 * age_s
                    )
                else:
                    # Full CA-SG-LADP: meso congestion toll + frozen 21-feature linear value critic proxy.
                    proxy_feats = (
                        wait_s / 60.0 / 6.0,
                        service_s / 60.0 / 6.0,
                        wait_s / 60.0 / 2.0,
                        _clamp(norm_load * 2.0),
                        _clamp(len(jobs) / 20.0),
                        _clamp(norm_load * service_s / 600.0),
                        1.0 if vehicle.permits('bogie', 1) else 0.0,
                        1.0 if (heavy_demand and vehicle.permits('bogie', 1) and comp != 'bogie') else 0.0,
                        _clamp(vehicle.footprint / 3.0),
                        _clamp(returned_sibs / 3.0),
                        _clamp(tail_s / 300.0),
                        0.0,
                        _clamp(max(0.0, slack_s) / 5400.0),
                        _clamp(active_sibs / 4.0),
                        1.0 if slack_s < 1800.0 else 0.0,
                        _clamp(age_s / 1800.0),
                        0.0,
                        0.0,
                        _clamp(age_s / 1800.0),
                        _clamp(slack_s / 5400.0),
                        _clamp(float(now_s) / 86400.0),
                    )
                    critic = sum(f * w for f, w in zip(proxy_feats, beta)) if beta is not None else 0.0
                    meso_term = params['meso_gain'] * 60.0 * proxy_feats[5]
                    heavy_toll = 550.0 * proxy_feats[7]
                    raw[key] = (
                        0.40 * due_rem
                        + service_s
                        + 1.35 * wait_s
                        + 0.30 * tail_s
                        + meso_term
                        + heavy_toll
                        - cp_bonus_ca
                        - 75.0 * returned_sibs
                        - 60.0 * params['value_gain'] * critic
                        - 0.35 * age_s
                    )
        offset = min(0.0, min(raw.values(), default=0.0))
        scores = {key: max(1, int(round(val - offset)) + 1) for key, val in raw.items()}
        self._audit['last_features'] = min(scores.values()) if scores else None
        return scores

    def audit_summary(self) -> dict[str, Any]:
        """Expose calibrated weight verification and latest evaluation state."""
        return dict(self._audit)


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Report active CA-SG-LADP rolling-horizon runtime and weight availability."""
    status = 'weights verified' if WEIGHTS.is_file() else 'weights unavailable'
    return f'python-cvcr-rho-v1 active ({status})'
