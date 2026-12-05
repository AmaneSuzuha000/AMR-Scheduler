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
        'censored_waits': 0,
        'assumption_breaches': 0,
    }


@dataclass(frozen=True, slots=True)
class DETA:
    """Maximize useful admissions with aging, bounded head deferral (<=3), and online audits."""

    waiting_s: int = 120
    max_head_deferrals: int = 3
    escrow_window_s: int = 60
    _audit: dict[str, Any] = field(default_factory=_default_deta_audit, repr=False, compare=False)

    def propose(self, now_s, jobs, carriers, costs, *, blocked_jobs=(), deferrals=None, prefer_costs=False):
        """Match aged releases first, optionally ordering fresh jobs by provider scores."""
        self._audit['calls'] += 1
        eligible_jobs = [job for job in jobs if job.released_s <= now_s]
        for job in eligible_jobs:
            wait = float(max(0.0, now_s - job.released_s))
            if wait > self._audit['max_observed_wait_s']:
                self._audit['max_observed_wait_s'] = wait
            if wait >= 3.0 * self.waiting_s:
                self._audit['assumption_breaches'] += 1

        blocked = set(blocked_jobs)
        deferred_ids: set[Any] = set()
        aged = sorted((job for job in eligible_jobs if now_s - job.released_s >= self.waiting_s),
                      key=lambda job: (job.released_s, job.due_s, job.id))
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
            key=lambda job: (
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
            rank = min(j, first_unaged) if prefer_costs else j
            matrix[i, j] = rank * age_unit + cost
        rows, columns = linear_sum_assignment(matrix)
        matches = [(j, i) for j, i in zip(columns, rows) if matrix[i, j] < unassigned]
        matches.sort(key=lambda pair: (matrix[pair[1], pair[0]], *pair) if prefer_costs else pair)
        chosen = tuple(RouteRequest(ordered_jobs[j].id, ordered_carriers[i].id) for j, i in matches)
        assigned_jobs = {req.job_id for req in chosen}
        self._audit['censored_waits'] = sum(1 for job in eligible_jobs if job.id not in assigned_jobs)
        return chosen

    def audit_summary(self, now_s=None, pending_jobs=()):
        """Expose live wait-bound and censoring statistics for runtime verification."""
        pending_aged = 0
        if now_s is not None:
            pending_aged = sum(1 for job in pending_jobs if now_s - job.released_s >= self.waiting_s)
        return dict(
            self._audit,
            waiting_threshold_s=self.waiting_s,
            max_head_deferrals_bound=self.max_head_deferrals,
            pending_aged_count=pending_aged,
        )


def _native_check(dll):
    """Run the native experiment's embedded DETA checks."""
    checks = dll.live_v9_checks
    checks.argtypes, checks.restype = [], ct.c_int
    return checks() > 0


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Probe the seeded tape ABI and run its exported self-checks when built."""
    return probe_cpp(SOURCE, ('live_v9', 'live_stat_count', 'live_v9_checks'), build=build, check=_native_check)
