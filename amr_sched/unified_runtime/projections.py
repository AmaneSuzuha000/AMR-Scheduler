"""Read-only production, custody and sizing projections of one committed frame."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from amr_sched.algorithms.bottleneck_capex import SizingAssumptions
from amr_sched.rf_mars.kitting_dag import KITTING_PREDECESSORS
from amr_sched.rf_mars.schema import BRANCHES

from .algorithm_registry import sizing_for_recorded_provider
from .shift_takt import ShiftCalendar

from .models import DataSourceMode, FrameEnvelope, SessionId, freeze, plain


class RevisionMismatch(ValueError):
    """The supplied frame does not match the pinned revision."""


@dataclass(frozen=True, slots=True)
class Projection:
    """Immutable projection payload with the identity of its source commit."""

    kind: str
    session_id: SessionId
    state_revision: int
    frame_seq: int
    sim_time_s: float
    data_source: DataSourceMode
    data: Mapping[str, Any]

    def __post_init__(self):
        """Snapshot the projection payload recursively."""
        object.__setattr__(self, 'data', freeze(self.data))

    def to_dict(self):
        """Return a detached representation for API serialization."""
        return plain(self)


def _project(kind, frame, revision, build):
    """Validate the pin before deriving any projection data."""
    if type(revision) is not int or revision != frame.state_revision:
        raise RevisionMismatch(f'Expected revision {revision}, got {frame.state_revision}')
    return Projection(kind, frame.session_id, frame.state_revision, frame.frame_seq,
                      frame.sim_time_s, frame.data_source, build(frame))


def _rf_job(wagon, transport=None):
    """Link RF-MARS production and transport by a stable, namespaced job ID."""
    return f'rf-wagon-{wagon}' if wagon is not None else f'rf-background-{transport}'


def _bar(now, start, end, **fields):
    """Represent the elapsed interval; never report pending work as completed."""
    complete = end is not None and end <= now
    return dict(fields, start_s=start, end_s=end if complete else now,
                status='completed' if complete else 'active')


def _gantt(frame):
    """Join authoritative production intervals, command outcomes and transport milestones."""
    rf = frame.state.get('rf_mars', {})
    whole = frame.state.get('whole_line', {})
    now = frame.sim_time_s
    line_ids = tuple(line['id'] for line in rf.get('lines', ()))
    shared = tuple(dict(id=stage, label=stage) for stage in ('disassembly', 'assembly')) if rf else ()
    stages = whole.get('stages', ())
    production, transport = [], []
    for wagon, stage, bay, start, end in rf.get('process_intervals', ()):
        production.append(_bar(now, start, end, id=f'rf:{wagon}:{stage}', domain='rf_mars',
                               job_id=_rf_job(wagon), wagon_id=wagon, line_id=stage, stage_id=stage, bay_id=bay))
    for job in rf.get('transports', ()):
        if job['departed_s'] is None:
            continue
        transport.append(_bar(now, job['departed_s'], job['returned_home_s'],
                              id=f"rf:transport:{job['id']}", domain='rf_mars', transport_id=job['id'],
                              job_id=_rf_job(job['wagon'], job['id']), wagon_id=job['wagon'],
                              line_id=job['component'], carrier_id=f"rf-agv-{job['agent']}", phase=job['phase'],
                              source=job['origin'], target=job['destination'], picked_s=job['picked_s'],
                              delivered_s=job['delivered_s']))
    outcomes = {event['command_id']: event for event in whole.get('events', ())
                if event['event'] in ('ARRIVAL_CONFIRMED', 'DEVICE_COMPLETE', 'FAULT_LATCHED')}
    for token, command in whole.get('commands', {}).items():
        outcome = outcomes.get(token)
        bar = _bar(now, command['issued_at'], outcome['time_s'] if outcome else None,
                   id=token, domain='whole_line', job_id=command['job'], line_id=whole['line_id'],
                   stage_id=command['stage_id'], carrier_id=command['carrier_id'], bay_id=command['bay_id'])
        if outcome and outcome['event'] == 'FAULT_LATCHED':
            bar['status'] = 'failed'
        if command['kind'] == 'transfer':
            bar.update(source=command['source'], target=command['target'],
                       delivered_s=bar['end_s'] if bar['status'] == 'completed' else None)
            transport.append(bar)
        elif command['kind'] == 'device':
            production.append(bar)
    return dict(available=bool(rf or whole), time_unit='s', interval_s=(0, now),
                rf_mars_line_ids=line_ids, rf_mars_shared_lanes=shared, whole_line_stage_ids=stages,
                whole_line_id=whole.get('line_id'), production_bars=production, transport_bars=transport)


def project_gantt(frame: FrameEnvelope, revision: int) -> Projection:
    """Project production and AGV bars on one logical time axis."""
    return _project('gantt', frame, revision, _gantt)


def _kitting(frame):
    """Expose a four-way join, wagon branch state, coupled lineage, and accepted custody receipts."""
    rf = frame.state.get('rf_mars', {})
    return dict(available='rf_mars' in frame.state or 'whole_line' in frame.state,
                predecessors=KITTING_PREDECESSORS, wagons=rf.get('wagons', ()),
                critical_paths=rf.get('critical_paths', {}), custody=frame.custody,
                coupled_lineage=frame.state.get('coupled_lineage', {}),
                receipts=tuple(plain(receipt) for receipt in frame.receipts),
                subline_kitting=frame.state.get('subline_kitting'), mes_wms=frame.state.get('mes_wms'))


def project_kitting(frame: FrameEnvelope, revision: int) -> Projection:
    """Project the kitting DAG, branch progress, and workpiece custody evidence."""
    return _project('kitting', frame, revision, _kitting)


def _shift(frame):
    """Preserve explicit undefined values and the actual KPI interval and calendar."""
    rf = frame.state.get('rf_mars', {})
    return dict(available='shift' in rf, calendar=rf.get('shift_calendar'), kpis=rf.get('shift'),
                critical_paths=rf.get('critical_paths', {}), queue_slack=rf.get('queue_slack', ()),
                minimum_slack=rf.get('minimum_slack'))


def project_shift_takt(frame: FrameEnvelope, revision: int) -> Projection:
    """Project shift-overlap KPIs and queue-aware feasibility at the pinned revision."""
    return _project('shift_takt', frame, revision, _shift)


def _sizing_inputs(rf):
    """Aggregate elapsed bay occupancy and fully observed service samples."""
    start, end = rf['shift']['start_s'], rf['shift']['end_s']
    calendar = ShiftCalendar(**rf['shift_calendar'])
    by_bay = defaultdict(list)
    for _, stage, bay, started, ended in rf.get('process_intervals', ()):
        by_bay[stage, bay].append((started, ended))
    stations = []
    for station in rf['stations']:
        intervals = by_bay[station['stage'], station['id']]
        busy_s = sum(calendar.overlap(max(a, start), min(b, end)) for a, b in intervals
                     if max(a, start) < min(b, end))
        finished = tuple(calendar.overlap(a, b) for a, b in intervals if start <= a < b <= end)
        stations.append(dict(station, busy_s=busy_s, finished_service_s=finished))
    tours = defaultdict(dict)
    for job in rf.get('transports', ()):
        departure, returned = job.get('departed_s'), job.get('returned_home_s')
        if (job['wagon'] is not None and departure is not None and returned is not None
                and start <= departure < returned <= end):
            tours[job['wagon']][job['component'], job['phase']] = returned - departure
    required = {(branch, phase) for branch in BRANCHES for phase in ('outbound', 'return')}
    demand = [sum(wagon[key] for key in sorted(required)) for wagon in tours.values() if required <= wagon.keys()]
    return dict(stations=stations, fleet_size=rf['fleet_size'], fleet_work_s=demand,
                working_s=calendar.overlap(start, end), fleet_window_s=end - start)


def _baseline(frame, assumptions):
    """Resolve the recorded L5 policy against evidence in the pinned frame only."""
    rf = frame.state.get('rf_mars', {})
    selected = next((p for p in frame.algorithms if p.layer == 'L5'), None)
    sizing = dict(estimate_available=False, unavailable_reason='No compatible recorded L5 provider or RF-MARS evidence',
                  bays=(), saturated_bays=(), bottleneck=None, comparison=None)
    compare = sizing_for_recorded_provider(selected)
    if compare is not None and 'shift' in rf:
        sizing = compare(**_sizing_inputs(rf), assumptions=assumptions)
    forecast = plain(rf.get('bottleneck_forecast'))
    if forecast is not None:
        forecast['state_revision'] = frame.state_revision
    return dict(available='shift' in rf, forecast=forecast, estimates_available=sizing['estimate_available'],
                estimates=sizing['comparison'], reason=sizing['unavailable_reason'], algorithms=plain(frame.algorithms),
                assumptions=plain(assumptions), shift=_shift(frame), fleet_size=rf.get('fleet_size'),
                stations=rf.get('stations', ()),
                whole_line={key: frame.state.get('whole_line', {}).get(key, {})
                            for key in ('bay_occupants', 'bay_reservations')},
                traffic=rf.get('liveness'), safety=rf.get('safety'),
                subline_kitting=frame.state.get('subline_kitting'), mes_wms=frame.state.get('mes_wms'), **sizing)


def project_capex_baseline(frame: FrameEnvelope, revision: int, *, assumptions=SizingAssumptions()) -> Projection:
    """Compare independent sizing cases on a revision without access to the writer."""
    return _project('capex_baseline', frame, revision, lambda pinned: _baseline(pinned, assumptions))
