"""L3 DETA admission with aging promotion, bounded head deferral, and wait/censoring audits."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import numpy as np

from amr_sched.allocation.rule_based import _maximum_cardinality_min_cost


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
        enforce_aging_floor: bool = True,
        aging_floor_s: float | None = None,
    ):
        """Match aged releases first, optionally ordering fresh jobs by provider scores."""
        self._audit['calls'] += 1
        held_seen = self._audit.setdefault('_material_held_keys', set())
        for hkey in material_held_keys or ():
            if hkey not in held_seen:
                held_seen.add(hkey)
                counts = self._audit.setdefault('wait_attribution_counts', {})
                counts['material_gate'] = int(counts.get('material_gate', 0)) + 1

        costs = {key: float(value) for key, value in costs.items()
                 if value is not None and np.isfinite(value)}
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
        floor_s = self.waiting_s if aging_floor_s is None else float(aging_floor_s)
        if job_priority is not None:
            if enforce_aging_floor:
                aged = sorted(
                    (job for job in eligible_jobs
                     if job_priority[job.id][0] == 0 or (now_s - job.released_s >= floor_s)),
                    key=lambda job: job_priority[job.id],
                )
            else:
                aged = sorted(
                    (job for job in eligible_jobs if job_priority[job.id][0] == 0),
                    key=lambda job: job_priority[job.id],
                )
        else:
            aged = sorted(
                (job for job in eligible_jobs if now_s - job.released_s >= self.waiting_s),
                key=lambda job: (job.released_s, job.due_s, job.id),
            )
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

        aged_id_set = {job.id for job in aged if job.id not in deferred_ids}
        stage1_jobs = [job for job in aged if job.id not in deferred_ids]
        stage2_jobs = sorted(
            (job for job in eligible_jobs if job.id not in deferred_ids and job.id not in aged_id_set),
            key=(lambda job: job_priority[job.id]) if job_priority is not None else lambda job: (
                job.due_s, job.released_s, job.id
            ),
        )
        ordered_carriers = sorted(carriers, key=lambda carrier: carrier.id)
        if not ordered_carriers or (not stage1_jobs and not stage2_jobs):
            self._audit['censored_waits'] = len(eligible_jobs)
            return ()

        def _solve_stage(stage_carriers, stage_jobs, *, use_rank: bool, sort_by_cost: bool):
            if not stage_carriers or not stage_jobs:
                return []
            # Filter to carriers/jobs with at least one compatible edge to shrink matrix dimensions.
            active_c_idx = []
            active_j_flags = [False] * len(stage_jobs)
            for ci, c in enumerate(stage_carriers):
                cid = c.id
                has_edge = False
                for ji, job in enumerate(stage_jobs):
                    if (cid, job.id) in costs:
                        has_edge = True
                        active_j_flags[ji] = True
                if has_edge:
                    active_c_idx.append(ci)
            if not active_c_idx:
                return []
            sub_carriers = [stage_carriers[ci] for ci in active_c_idx]
            sub_jobs = [job for ji, job in enumerate(stage_jobs) if active_j_flags[ji]]
            r_cnt, c_cnt = len(sub_carriers), len(sub_jobs)

            cand = []
            min_cost = float('inf')
            max_cost = float('-inf')
            for i, carrier in enumerate(sub_carriers):
                cid = carrier.id
                for j, job in enumerate(sub_jobs):
                    val = costs.get((cid, job.id))
                    if val is not None:
                        fval = float(val)
                        cand.append((i, j, fval))
                        if fval < min_cost:
                            min_cost = fval
                        if fval > max_cost:
                            max_cost = fval
            if not cand:
                return []

            matrix = np.full((r_cnt, c_cnt), np.inf, dtype=np.float64)
            for i, j, value in cand:
                matrix[i, j] = value
            if use_rank:
                span = max_cost - min_cost
                age_unit = (1.0 + span) * (r_cnt + 1)
                if np.isfinite(age_unit) and 2.0 * (c_cnt * age_unit + span + 1) < float(1 << 50):
                    for i, j, value in cand:
                        matrix[i, j] = j * age_unit + (value - min_cost)
                else:
                    # Bound costs before applying rank so extreme finite values
                    # retain the age objective without overflowing a big-M term.
                    scale = max(1.0, abs(min_cost), abs(max_cost))
                    minimum = min_cost / scale
                    span = max_cost / scale - minimum
                    for i, j, value in cand:
                        matrix[i, j] = j * (r_cnt + 1) + (
                            (value / scale - minimum) / span if span else 0.0
                        )
            else:
                scale = max(1.0, abs(min_cost), abs(max_cost))
                if scale > 1e150:
                    matrix = matrix / scale - min_cost / scale
                else:
                    matrix -= min_cost
            pairs = [(j, i, matrix[i, j]) for i, j in _maximum_cardinality_min_cost(matrix)]
            if sort_by_cost:
                pairs.sort(key=lambda item: (item[2], item[0], item[1]))
            else:
                pairs.sort(key=lambda item: (item[0], item[1]))
            return [(sub_jobs[j].id, sub_carriers[i].id) for j, i, _ in pairs]

        stage1_matches = _solve_stage(ordered_carriers, stage1_jobs, use_rank=True, sort_by_cost=bool(prefer_costs))
        used_cids = {cid for _, cid in stage1_matches}
        remaining_carriers = [c for c in ordered_carriers if c.id not in used_cids]
        stage2_use_rank = not (prefer_costs and job_priority is None)
        stage2_matches = _solve_stage(
            remaining_carriers, stage2_jobs, use_rank=stage2_use_rank, sort_by_cost=bool(prefer_costs)
        )
        matches = dict((*stage1_matches, *stage2_matches))
        admission_jobs = stage1_jobs + stage2_jobs
        if len(matches) < min(len(ordered_carriers), len(admission_jobs)):
            # Extend the two-stage result by alternating paths. Already admitted
            # aged jobs keep their admission while carriers can be reassigned.
            options = {job.id: sorted((costs[(c.id, job.id)], c.id) for c in ordered_carriers
                                      if (c.id, job.id) in costs) for job in admission_jobs}
            by_carrier = {cid: jid for jid, cid in matches.items()}
            for job in admission_jobs:
                if job.id in matches:
                    continue
                frontier = deque([job.id])
                seen_jobs = {job.id}
                parents = {}
                free = None
                while frontier and free is None:
                    jid = frontier.popleft()
                    for _, cid in options[jid]:
                        if cid in parents:
                            continue
                        parents[cid] = jid
                        if cid not in by_carrier:
                            free = cid
                            break
                        previous = by_carrier[cid]
                        if previous not in seen_jobs:
                            seen_jobs.add(previous)
                            frontier.append(previous)
                while free is not None:
                    jid = parents[free]
                    previous_carrier = matches.get(jid)
                    matches[jid] = free
                    by_carrier[free] = jid
                    free = previous_carrier
        chosen = tuple(RouteRequest(jid, cid) for jid, cid in matches.items())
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


@lru_cache(maxsize=2)
def probe_native(build=False):
    """Report active L3 DETA aging dispatch runtime status."""
    return 'python-aging-v1 active'
