"""Reveal shocks at the live frontier and record their actual application."""

from dataclasses import dataclass
from math import ceil, isfinite


KINDS = {'rush_order_insertion', 'corridor_blockage', 'vehicle_delay'}
RECOVERY_ACTIONS = ('selective_deferrals', 'causal_cone_repairs', 'cvcr_preempt_accepts', 'pdg_escapes', 'applied_decisions')


@dataclass(frozen=True, slots=True)
class FixedLayoutDisturbance:
    kind: str
    at_s: int
    duration_s: int = 180
    target: str | None = None


def recovery_counts(engine):
    audit = engine.dynamic_recovery_audit
    return {key: audit.get(key, 0) for key in RECOVERY_ACTIONS}


def install_fixed_layout_disturbances(runtime, events):
    """Queue exogenous callbacks without publishing future shocks to the planner."""
    engine = getattr(runtime, '_engine', runtime)
    events = tuple(events)
    for event in events:
        if (event.kind not in KINDS or not isfinite(event.at_s) or not isfinite(event.duration_s)
                or not 0 < event.duration_s <= 600
                or not engine.now <= event.at_s < engine.config.horizon_s - 600):
            raise ValueError(f'Invalid fixed-layout disturbance {event!r}')
    for event in events:
        engine._at(event.at_s, engine._reveal_fixed_layout_disturbance, event)
    return events


def _corridor(engine, event, earliest, latest):
    lanes = {a.resource for a in engine.topology.arcs
             if a.source not in engine.topology.staging and a.target not in engine.topology.staging}
    used = [(lane, seen, carrier) for lane, (seen, carrier) in engine._fixed_layout_lane_use.items()
            if lane in lanes and (event.target is None or event.target == lane)]
    candidates = [(lane, seen, carrier) for lane, seen, carrier in used
                  if engine._lane_closure_window(lane, earliest, event.duration_s) <= latest]
    if not candidates:
        return None
    lane, _, carrier = min(candidates, key=lambda row: (-row[1], row[0]))
    affected = {carrier}
    affected.update(a.id for a in engine.agents if a.job is not None and
                    any(s.resource == lane for s in a.steps[max(0, a.index):]))
    return lane, sorted(affected)


def _record_effect(engine, trace, event, urgent_route):
    kind, target = trace['kind'], trace['target']
    before = recovery_counts(engine)
    if engine._dynamic_recovery is not None:
        engine._dynamic_recovery.observe_fixed_layout_shock(trace)
    if kind == 'rush_order_insertion':
        a, b = urgent_route
        result = engine.inject_urgent(a, b, due_slack_s=event.duration_s,
                                      allow_preempt_unpicked=engine.commitment_guard.config.enable_preempt_unpicked)
        trace['job_id'] = result['job_id']
    elif kind == 'vehicle_delay':
        ids = frozenset(trace['affected_carriers'])
        engine._set_fleet_outage(ids, True)
        engine._at(engine.now + trace['duration_s'], engine._set_fleet_outage, ids, False, engine.now, announced=True)
    elif not engine.active_closures[target]:
        raise RuntimeError(f'Corridor closure did not take effect on {target}')
    engine.event_log.append((engine.now, 'fixed_layout_disturbance', kind, trace))
    engine._at(engine.now + trace['duration_s'], _record_recovery, engine, trace, before, announced=True)
    engine.dirty = True


def _record_recovery(engine, trace, before):
    trace['recovery_actions'] = {k: v - before[k] for k, v in recovery_counts(engine).items()}


def withhold_dispatch(engine, agent, job):
    """Start the delay on the first otherwise eligible carrier dispatch."""
    if engine._forecasting:
        return False
    for index, (event, reveal) in enumerate(engine._pending_vehicle_delays):
        if (not ceil(reveal + 1) <= engine.now <= engine.config.horizon_s - 600
                or (event.target is not None and event.target != str(agent.id))):
            continue
        engine._pending_vehicle_delays.pop(index)
        trace = dict(kind=event.kind, reveal_s=reveal, onset_s=engine.now, duration_s=event.duration_s,
                     target=str(agent.id), affected_carriers=[agent.id], recovery_actions={},
                     withheld_dispatches=1, withheld_job_id=job.id)
        _record_effect(engine, trace, event, None)
        return True
    return False


def reveal_fixed_layout_disturbance(engine, event):
    reveal = engine.now
    if event.kind == 'vehicle_delay':
        # Let the live dispatch order select the first ready compatible carrier.
        # In-flight commitments drain before the next assignment can be withheld.
        engine._pending_vehicle_delays.append((event, reveal))
        return
    earliest, latest = ceil(reveal + 1), engine.config.horizon_s - 600
    active = sorted((a for a in engine.agents if a.job is not None and a.id not in engine._fleet_unavailable),
                    key=lambda a: a.id)
    onset, urgent_route = earliest, None
    if event.kind == 'corridor_blockage':
        choice = _corridor(engine, event, earliest, latest)
        if choice is not None:
            target, affected = choice
            result = engine.inject_fault('lane_closure', target=target, duration_s=event.duration_s,
                                         earliest_s=earliest, latest_s=latest)
            onset = result['start_s']
    else:
        a = engine.topology.facilities['disassembly'][0]
        b = engine.topology.facilities['brake_valve'][0]
        choice = [c.id for c in active if c.vehicle.permits('brake_valve', 1)
                  and engine.router.path(c.vehicle, a, b, state='loaded') is not None]
        if choice:
            target, affected = f'{a}->{b}', choice
            urgent_route = a, b
    if not choice:
        if earliest >= latest:
            raise RuntimeError(f'No live target for {event.kind} before {latest}')
        engine._at(min(reveal + 10, latest - 1), engine._reveal_fixed_layout_disturbance, event)
        return
    trace = dict(kind=event.kind, reveal_s=reveal, onset_s=onset, duration_s=event.duration_s,
                 target=target, affected_carriers=affected, recovery_actions={})
    engine._at(onset, _record_effect, engine, trace, event, urgent_route, announced=True)
