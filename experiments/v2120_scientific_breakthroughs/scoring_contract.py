"""Frozen Plan v21 scoring contract shared by WP2, WP3 and WP4."""
from collections import Counter
from math import isfinite
from statistics import mean

CONTRACT_VERSION = 'v2120.dual_track.v2'
L2_CLOSED_FORMULA = 'uniform_od_legacy_v211'
PRIMARY_HORIZON_S = 14_400
COMPATIBILITY_HORIZON_S = 3_600
DEADLINE_S = 10_800
RAW_DELIVERY_NI_MARGIN = -.03
ARRIVAL_COMPLIANCE_NI_MARGIN = -.015


def _validate_milestones(times, cut, record):
    previous = 0
    missing = False
    for at in times:
        if at is None:
            missing = True
            continue
        if not isfinite(at) or not 0 <= at <= cut:
            raise ValueError(f'{record}: non-finite timestamp or timestamp outside the observation cut')
        if missing or at < previous:
            raise ValueError(f'{record}: missing or inconsistent milestone timestamps')
        previous = at
    if times[0] is None:
        raise ValueError(f'{record}: missing initial timestamp')


def score_saturated_run(jobs, od_by_job, ratios, event_log, horizon_s, *, reservation_wait_s, deadhead_s):
    """Score mapped physical jobs at an inclusive cut using cumulative motion accounting at that cut.

    OD keys may be integers or strings. Backlog is unassigned work, WIP is
    assigned undelivered work, and maximum wait ends at assignment or the cut.
    The v2.11 comparator deliberately uses its original uniform closed recipe.
    """
    if not isfinite(horizon_s) or horizon_s <= 0:
        raise ValueError('Saturated scoring requires a positive finite horizon')
    if not ratios or any(type(r) is not int or r <= 0 for r in ratios.values()):
        raise ValueError('The saturated recipe requires positive integer ratios')
    generated, delivered, closed, wip = (dict.fromkeys(ratios, 0) for _ in range(4))
    wait = dict.fromkeys(ratios, 0.)
    seen, eligible, delivered_ids, assigned_ids = {}, {}, set(), set()
    for job in jobs:
        milestones = (job.released_s, job.assigned_s, job.picked_s, job.delivered_s)
        _validate_milestones(milestones, horizon_s, f'Job {job.id}')
        evidence = (*milestones, job.origin, job.destination, job.component,
                    getattr(job, 'agent', None), getattr(job, 'payload', None), getattr(job, 'wagon', None))
        if job.id in seen:
            if seen[job.id] != evidence:
                raise ValueError(f'Conflicting duplicate job ID {job.id}')
            continue
        seen[job.id] = evidence
        if job.id not in od_by_job:
            continue
        group = od_by_job[job.id]
        if group not in ratios:
            raise ValueError(f'Undeclared OD group for job {job.id}')
        eligible[job.id] = group
        generated[group] += 1
        assigned = job.assigned_s is not None
        wait[group] = max(wait[group], (job.assigned_s if assigned else horizon_s) - job.released_s)
        if assigned:
            assigned_ids.add(job.id)
        if job.delivered_s is not None:
            delivered_ids.add(job.id)
    for jid in delivered_ids:
        delivered[eligible[jid]] += 1
    for jid in assigned_ids - delivered_ids:
        wip[eligible[jid]] += 1

    predecessors, homes = {}, []
    chains_count = 0
    for at, milestone, jid, *detail in event_log:
        _validate_milestones((at,), horizon_s, f'Event {milestone} for job {jid}')
        if milestone == 'chained_dispatch':
            predecessors[detail[0]] = jid
            chains_count += 1
        elif milestone == 'home':
            homes.append(jid)
    visited = set()
    for jid in homes:
        while jid is not None and jid not in visited:
            visited.add(jid)
            if jid in delivered_ids:
                closed[eligible[jid]] += 1
            jid = predecessors.get(jid)

    progress = [delivered[g] / r for g, r in ratios.items()]
    batches = min(delivered[g] // r for g, r in ratios.items())
    return dict(horizon_s=horizon_s, l2_kit_jph=(3600 / horizon_s) * sum(ratios.values()) * batches,
                l2_closed_formula=L2_CLOSED_FORMULA, l2_closed_jph=min(closed.values()) * len(ratios) * 3600 / horizon_s,
                generated_by_od=generated, delivered_by_od=delivered, closed_by_od=closed,
                backlog_by_od={g: generated[g] - delivered[g] - wip[g] for g in ratios},
                wip_by_od=wip, max_wait_s_by_od=wait,
                starvation_ratio=max(progress) / max(1e-9, min(progress)),
                total_unique_deliveries=len(delivered_ids), chains_count=chains_count, home_returns_count=len(homes),
                reservation_wait_s=reservation_wait_s, deadhead_s=deadhead_s)


def score_production_run(wagons, exogenous_arrivals, admissions, rework_ids, *,
                         window_end_s, observed_through_s, window_start_s=0):
    """Score an arrival cohort of wagon-keyed assembly completions.

    The arrival window is half-open. Completion counts and admission waits use
    the production cut. Arrival compliance and restricted turnaround use all
    eligible arrival deadlines, with unfinished turnaround capped at 3 hours.
    Disassembly compliance uses cohort wagons starting disassembly by the cut.
    """
    if not (0 <= window_start_s < window_end_s <= observed_through_s < float('inf')):
        raise ValueError('Invalid production window or observation cut')
    if (set(wagons) | set(admissions)) - exogenous_arrivals.keys():
        raise ValueError('Production records require an exogenous arrival')
    groups = {'rework': Counter(), 'non_rework': Counter()}
    arrival_hits = disassembly_starts = disassembly_hits = 0
    turnaround, records = [], []
    for wid, arrival in sorted(exogenous_arrivals.items()):
        wagon = wagons.get(wid)
        done = wagon.completed_s if wagon is not None else None
        start = wagon.disassembly_start_s if wagon is not None else None
        admitted = admissions.get(wid)
        _validate_milestones((arrival, admitted, start, done), observed_through_s, f'Wagon {wid}')
        if not window_start_s <= arrival < window_end_s:
            continue
        deadline = arrival + DEADLINE_S
        if observed_through_s < deadline:
            raise ValueError(f'Arrival deadline unobserved for {wid}')
        hit = done is not None and done <= deadline
        arrival_hits += hit
        turnaround.append(done - arrival if hit else DEADLINE_S)
        if start is not None and start <= window_end_s:
            if observed_through_s < start + DEADLINE_S:
                raise ValueError(f'Disassembly deadline unobserved for {wid}')
            disassembly_starts += 1
            disassembly_hits += done is not None and done <= start + DEADLINE_S
        rework = wid in rework_ids
        group = groups['rework' if rework else 'non_rework']
        group['offered'] += 1
        group['completed'] += done is not None and done <= window_end_s
        group['within_3h_from_arrival'] += hit
        if admitted is not None and admitted <= window_end_s:
            group['admitted'] += 1
            group['admission_wait_sum_s'] += admitted - arrival
        records.append(dict(wagon_id=wid, arrival_s=arrival, deadline_s=deadline,
                            admitted_s=admitted, disassembly_start_s=start, completed_s=done, rework=rework))

    def rate(a, b):
        return a / b if b else None

    def breakdown(group):
        return dict(offered=group['offered'], completed=group['completed'], admitted=group['admitted'],
                    completion_rate=rate(group['completed'], group['offered']),
                    within_3h_from_arrival_rate=rate(group['within_3h_from_arrival'], group['offered']),
                    admission_wait_s=rate(group['admission_wait_sum_s'], group['admitted']))

    return dict(window_start_s=window_start_s, window_end_s=window_end_s, observed_through_s=observed_through_s,
                eligible_wagons=len(records), completed_wagons=sum(group['completed'] for group in groups.values()),
                within_3h_from_arrival_count=arrival_hits, within_3h_from_arrival_rate=rate(arrival_hits, len(records)),
                disassembly_starts=disassembly_starts, within_3h_from_disassembly_count=disassembly_hits,
                within_3h_from_disassembly_rate=rate(disassembly_hits, disassembly_starts),
                restricted_turnaround_from_arrival_s=mean(turnaround) if turnaround else None,
                wagon_outcomes=records, **{key: breakdown(group) for key, group in groups.items()})
