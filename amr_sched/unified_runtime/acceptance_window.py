"""Release-cohort accounting for an exact half-open acceptance window."""
from __future__ import annotations

from math import isfinite

CROSS_LINE = frozenset(('outbound', 'nested_outbound', 'return', 'nested_return'))
_FLOW_CLASSES = ('on_time', 'late', 'overdue_open', 'censored')
_TRANSFER_CLASSES = (
    'window_agv_delivered',
    'window_unverified_delivery',
    'followup_agv_delivered',
    'followup_unverified_delivery',
    'outstanding',
)


def _percentage(numerator: int, denominator: int) -> float | None:
    """Return a percentage only when its denominator is observed."""
    if denominator == 0:
        return None
    return 100.0 * numerator / denominator


def audit_window(wagons, jobs, start, end, horizon, agent_ids) -> dict:
    """Audit WIP, right-censored 3h flow, and cross-line AGV attribution.

    The release window is ``[start, end)``.  Completion at ``end`` therefore
    remains in end-boundary WIP, while release at ``end`` is not yet WIP and
    is not part of the release cohort.  A completion after ``horizon`` is
    unobserved for the compliance bounds.
    """
    if not (0 <= start < end <= horizon and isfinite(horizon)):
        raise ValueError('Invalid acceptance window')

    wagons = tuple(wagons)
    jobs = tuple(jobs)
    agent_ids = frozenset(agent_ids)

    def wip_left_limit(t) -> int:
        return sum(
            w.spec.release_s < t and (w.completed_s is None or w.completed_s >= t)
            for w in wagons
        )

    w0 = wip_left_limit(start)
    w1 = wip_left_limit(end)
    cohort = [w for w in wagons if start <= w.spec.release_s < end]
    completed = sum(
        w.completed_s is not None and start <= w.completed_s < end
        for w in wagons
    )
    if w0 + len(cohort) - completed != w1:
        raise ValueError('WIP conservation failed')

    flow_counts = dict.fromkeys(_FLOW_CLASSES, 0)
    for wagon in cohort:
        deadline = wagon.spec.release_s + 10800
        completed_s = wagon.completed_s
        if completed_s is not None and completed_s <= horizon:
            classification = 'on_time' if completed_s <= deadline else 'late'
        elif horizon > deadline:
            classification = 'overdue_open'
        else:
            classification = 'censored'
        flow_counts[classification] += 1

    # Validate the complete cross-line stream before applying window filters.
    cross_line_jobs = [j for j in jobs if j.phase in CROSS_LINE]
    seen_job_ids = set()
    for job in cross_line_jobs:
        if job.id in seen_job_ids:
            raise ValueError('Duplicate cross-line job id')
        seen_job_ids.add(job.id)
        released_s = job.released_s
        delivered_s = job.delivered_s
        try:
            released_is_finite = isfinite(released_s)
            delivered_is_finite = delivered_s is None or isfinite(delivered_s)
        except (TypeError, ValueError) as exc:
            raise ValueError('Non-finite cross-line job timestamp') from exc
        if not released_is_finite or not delivered_is_finite:
            raise ValueError('Non-finite cross-line job timestamp')
        if delivered_s is not None and delivered_s < released_s:
            raise ValueError('Cross-line delivery precedes release')

    released_jobs = [j for j in cross_line_jobs if start <= j.released_s < end]
    transfer_counts = dict.fromkeys(_TRANSFER_CLASSES, 0)
    released_sublines = set()
    window_delivered_sublines = set()
    followup_delivered_sublines = set()
    for job in released_jobs:
        released_sublines.add(job.component)
        delivered_s = job.delivered_s
        if delivered_s is None or delivered_s > horizon:
            transfer_counts['outstanding'] += 1
            continue
        verified_agv = (
            job.agent in agent_ids
            and job.assigned_s is not None
            and job.released_s <= job.assigned_s <= delivered_s
        )
        scope = 'window' if start <= delivered_s < end else 'followup'
        if verified_agv:
            transfer_counts[f'{scope}_agv_delivered'] += 1
            if scope == 'window':
                window_delivered_sublines.add(job.component)
            else:
                followup_delivered_sublines.add(job.component)
        else:
            transfer_counts[f'{scope}_unverified_delivery'] += 1

    release_cohort = len(cohort)
    cross_line_created = len(released_jobs)
    agv_delivered = (
        transfer_counts['window_agv_delivered']
        + transfer_counts['followup_agv_delivered']
    )
    return {
        'wip_window_start': w0,
        'wip_window_end': w1,
        'backlog_growth': w1 - w0,
        'release_cohort': release_cohort,
        'flow_3h_counts': flow_counts,
        'flow_3h_lower_pct': _percentage(flow_counts['on_time'], release_cohort),
        'flow_3h_upper_pct': _percentage(
            flow_counts['on_time'] + flow_counts['censored'], release_cohort
        ),
        'cross_line_created': cross_line_created,
        'cross_line_released_in_window': cross_line_created,
        'cross_line_counts': transfer_counts,
        'simulated_agv_delivery_pct': _percentage(agv_delivered, cross_line_created),
        'simulated_agv_window_delivery_pct': _percentage(
            transfer_counts['window_agv_delivered'], cross_line_created
        ),
        'released_sublines': sorted(released_sublines),
        'delivered_only_sublines': sorted(window_delivered_sublines),
        'followup_delivered_sublines': sorted(followup_delivered_sublines),
        'delivered_sublines': sorted(
            window_delivered_sublines | followup_delivered_sublines
        ),
    }
