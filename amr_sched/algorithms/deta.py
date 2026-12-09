"""L3 DETA admission with aging promotion, bounded head deferral, and wait/censoring audits."""

from __future__ import annotations

import ctypes as ct
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from . import EXPERIMENTS, probe_cpp

SOURCE = EXPERIMENTS / 'l3_pristine_adaptive' / 'live_v9.cpp'


@dataclass(frozen=True, slots=True)
class RouteRequest:
    """An uncommitted job and carrier match for route planning."""

    job_id: int | str
    carrier_id: int | str


def _default_deta_audit() -> dict[str, Any]:
    return {
        'calls': 0,
        'aged_promotions': 0,
        'head_deferrals': 0,
        'max_head_deferral_observed': 0,
        'escrow_grants': 0,
        'max_observed_wait_s': 0.0,
        'max_production_wait_s': 0.0,
        'max_background_wait_s': 0.0,
        'censored_waits': 0,
        'assumption_breaches': 0,
        'unique_breach_job_ids': set(),
        'premise_satisfied_job_ids': set(),
        'premise_unsatisfied_job_ids': set(),
        'bound_violated_among_assumed_ids': set(),
        '_attributed_waits': set(),
        'wait_attribution_counts': {
            'traffic_reservation': 0,
            'carrier_scarcity_or_compat': 0,
            'background_policy_hold': 0,
            'material_gate': 0,
        },
        '_material_held_keys': set(),
    }


@dataclass(frozen=True, slots=True)
class DETA:
    """Maximize useful admissions with aging, bounded head deferral (<=3), and online audits."""

    waiting_s: int = 120
    max_head_deferrals: int = 3
    escrow_window_s: int = 60
    _audit: dict[str, Any] = field(default_factory=_default_deta_audit, repr=False, compare=False)

    def _record_wait_cause(self, job_id: Any, cause: str) -> None:
        attr_seen = self._audit.setdefault('_attributed_waits', set())
        key = (job_id, cause)
        if key not in attr_seen:
            attr_seen.add(key)
            counts = self._audit.setdefault('wait_attribution_counts', {})
            counts[cause] = int(counts.get(cause, 0)) + 1

    def propose(
        self,
        now_s,
        jobs,
        carriers,
        costs,
        *,
        blocked_jobs=(),
        deferrals=None,
        prefer_costs=False,
        background_jobs=(),
        material_held_keys=(),
        job_priority=None,
    ):
        """Match aged releases first, optionally ordering fresh jobs by provider scores."""
        self._audit['calls'] += 1
        held_seen = self._audit.setdefault('_material_held_keys', set())
        for hkey in material_held_keys or ():
            if hkey not in held_seen:
                held_seen.add(hkey)
                counts = self._audit.setdefault('wait_attribution_counts', {})
                counts['material_gate'] = int(counts.get('material_gate', 0)) + 1

        eligible_jobs = [job for job in jobs if job.released_s <= now_s]
        for job in eligible_jobs:
            wait = float(max(0.0, now_s - job.released_s))
            if wait > self._audit['max_observed_wait_s']:
                self._audit['max_observed_wait_s'] = wait
            if wait > self._audit.get('max_production_wait_s', 0.0):
                self._audit['max_production_wait_s'] = wait
            has_compat_carrier = any((c.id, job.id) in costs for c in carriers)
            if has_compat_carrier:
                self._audit.setdefault('premise_satisfied_job_ids', set()).add(job.id)
            else:
                self._audit.setdefault('premise_unsatisfied_job_ids', set()).add(job.id)
            if wait >= 3.0 * self.waiting_s:
                self._audit['assumption_breaches'] += 1
                self._audit.setdefault('unique_breach_job_ids', set()).add(job.id)
                if has_compat_carrier:
                    self._audit.setdefault('bound_violated_among_assumed_ids', set()).add(job.id)
                    self._record_wait_cause(job.id, 'traffic_reservation')
                else:
                    self._record_wait_cause(job.id, 'carrier_scarcity_or_compat')

        for bg_job in background_jobs or ():
            if bg_job.released_s <= now_s:
                bg_wait = float(max(0.0, now_s - bg_job.released_s))
                if bg_wait > self._audit.get('max_background_wait_s', 0.0):
                    self._audit['max_background_wait_s'] = bg_wait
                if bg_wait >= 3.0 * self.waiting_s:
                    self._record_wait_cause(bg_job.id, 'background_policy_hold')

        blocked = set(blocked_jobs)
        deferred_ids: set[Any] = set()
        aged = sorted((job for job in eligible_jobs if now_s - job.released_s >= self.waiting_s),
                      key=lambda job: (job.released_s, job.due_s, job.id))
        if job_priority is not None:
            aged = sorted((job for job in eligible_jobs if job_priority[job.id][0] == 0),
                          key=lambda job: job_priority[job.id])
        if aged:
            self._audit['aged_promotions'] += len(aged)
            head = aged[0]
            if head.id in blocked:
                count = int(deferrals.get(head.id, 0)) if deferrals is not None else 0
                if count < self.max_head_deferrals:
                    if deferrals is not None:
                        deferrals[head.id] = count + 1
                    self._audit['head_deferrals'] += 1
                    self._audit['max_head_deferral_observed'] = max(
                        self._audit['max_head_deferral_observed'], count + 1
                    )
                    deferred_ids.add(head.id)
                else:
                    self._audit['escrow_grants'] += 1

        ordered_jobs = sorted(
            (job for job in eligible_jobs if job.id not in deferred_ids),
            key=(lambda job: job_priority[job.id]) if job_priority is not None else lambda job: (
                (0, job.released_s, job.due_s, job.id) if now_s - job.released_s >= self.waiting_s
                else (1, job.due_s, job.released_s, job.id)
            ),
        )
        ordered_carriers = sorted(carriers, key=lambda carrier: carrier.id)
        candidates = [(i, j, costs[carrier.id, job.id])
                      for i, carrier in enumerate(ordered_carriers) for j, job in enumerate(ordered_jobs)
                      if (carrier.id, job.id) in costs]
        if not candidates:
            self._audit['censored_waits'] = len(eligible_jobs)
            return ()
        rows_count, columns_count = len(ordered_carriers), len(ordered_jobs)
        age_unit = (1 + max(cost for _, _, cost in candidates)) * (rows_count + 1)
        unassigned = age_unit * (columns_count + 1) * (rows_count + 1)
        matrix = np.full((rows_count, columns_count + rows_count), 2 * unassigned, dtype=np.int64)
        matrix[:, columns_count:] = unassigned
        first_unaged = len(aged) - len(deferred_ids)
        for i, j, cost in candidates:
            rank = min(j, first_unaged) if prefer_costs and job_priority is None else j
            matrix[i, j] = rank * age_unit + cost
        rows, columns = linear_sum_assignment(matrix)
        matches = [(j, i) for j, i in zip(columns, rows) if matrix[i, j] < unassigned]
        matches.sort(key=lambda pair: (matrix[pair[1], pair[0]], *pair) if prefer_costs else pair)
        chosen = tuple(RouteRequest(ordered_jobs[j].id, ordered_carriers[i].id) for j, i in matches)
        assigned_jobs = {req.job_id for req in chosen}
        self._audit['censored_waits'] = sum(1 for job in eligible_jobs if job.id not in assigned_jobs)
        return chosen

    def audit_summary(self, now_s=None, pending_jobs=()):
        """Expose live wait-bound, premise satisfaction, and per-job attribution statistics."""
        pending_aged = 0
        if now_s is not None:
            pending_aged = sum(
                1 for job in pending_jobs
                if job.released_s <= now_s and now_s - job.released_s >= self.waiting_s
                and getattr(job, 'phase', '') not in {'asrs_consumable', 'asrs_fixture_return'}
            )
        summary = {
            k: (dict(v) if isinstance(v, dict) else v)
            for k, v in self._audit.items()
            if not isinstance(v, set) and not str(k).startswith('_')
        }
        summary.update(
            unique_breach_job_count=len(self._audit.get('unique_breach_job_ids', ())),
            premise_satisfied_jobs=len(self._audit.get('premise_satisfied_job_ids', ())),
            premise_unsatisfied_jobs=len(self._audit.get('premise_unsatisfied_job_ids', ())),
            bound_violated_among_assumed=len(self._audit.get('bound_violated_among_assumed_ids', ())),
            waiting_threshold_s=self.waiting_s,
            max_head_deferrals_bound=self.max_head_deferrals,
            pending_aged_count=pending_aged,
        )
        return summary


def _native_check(dll):
    """Run the native experiment's embedded DETA checks."""
    checks = dll.live_v9_checks
    checks.argtypes, checks.restype = [], ct.c_int
    return checks() > 0


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Probe the seeded tape ABI and run its exported self-checks when built."""
    return probe_cpp(SOURCE, ('live_v9', 'live_stat_count', 'live_v9_checks'), build=build, check=_native_check)
