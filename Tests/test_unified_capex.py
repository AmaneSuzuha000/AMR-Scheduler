"""Verify pinned, read-only CAPEX projections for constrained and missing evidence."""

from dataclasses import replace

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.unified_runtime import (
    AlgorithmRegistry, DataSourceMode, RevisionMismatch, SizingAssumptions, UnifiedSession, project_capex_baseline,
)


def _saturated_frame():
    """Construct a measured fixture with one fully busy bay and spare fleet capacity."""
    session = UnifiedSession('capex', workload=Workload(()), algorithm_registry=AlgorithmRegistry(force_fallback=True))
    frame = session.step_to(100)
    state = frame.to_dict()['state']
    state['rf_mars'].update(
        fleet_size=4,
        stations=[dict(id='assembly-1', stage='assembly', queue=(2, 3)), dict(id='wheel-1', stage='wheelset', queue=())],
        process_intervals=[(0, 'assembly', 'assembly-1', 0, 100), (0, 'wheelset', 'wheel-1', 0, 10)],
        transports=[dict(wagon=0, component=branch, phase=phase, departed_s=0, returned_home_s=5)
                    for branch in BRANCHES for phase in ('outbound', 'return')],
    )
    return session, replace(frame, state=state)


def test_bay_addition_and_fleet_only_deltas_and_pinned_replay():
    """Confirm expected capacity and cost while the session and recording stay intact."""
    session, frame = _saturated_frame()
    status = session.status()
    before = session.latest_frame, session.frames
    assumptions = SizingAssumptions(bay_unit_cost=120, carrier_unit_cost=80)
    result = project_capex_baseline(frame, frame.state_revision, assumptions=assumptions)
    data = result.data
    assert data['estimate_available'] and data['bottleneck'] == 'assembly'
    assert [(bay['id'], bay['utilization']) for bay in data['saturated_bays']] == [('assembly-1', 1)]
    options = data['comparison']
    assert options['baseline_capacity'] == 1
    assert (options['bay_addition']['delta'], options['bay_addition']['cost']) == (1, 120)
    assert (options['fleet_only']['delta'], options['fleet_only']['cost']) == (0, 80)
    assert data['algorithms'][-1]['provider_id'] == 'Bottleneck-CAPEX'
    assert (session.latest_frame, session.frames) == before and session.status() == status
    replay = UnifiedSession('offline-capex', mode=DataSourceMode.OFFLINE_REPLAY, recording=(frame,)).step()
    pinned = project_capex_baseline(replay, replay.state_revision, assumptions=assumptions)
    assert pinned.data == result.data and pinned.data_source is DataSourceMode.OFFLINE_REPLAY
    with pytest.raises(RevisionMismatch):
        project_capex_baseline(frame, frame.state_revision + 1)


def test_completed_live_wagon_supplies_a_read_only_estimate():
    """Derive service and fleet demand from actual committed tours and station intervals."""
    workload = Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),))
    session = UnifiedSession('capex-live', workload=workload, config=RunConfig(horizon_s=2400), tick_s=120)
    frame = session.run()
    assert frame.state['rf_mars']['wagons'][0]['completed_s'] is not None
    data = project_capex_baseline(frame, frame.state_revision).data
    assert data['estimate_available']
    assert data['comparison']['baseline_capacity'] > 0
    assert session.latest_frame is frame


def test_insufficient_evidence_and_missing_price_are_explicit():
    """Keep sizing availability separate from availability of price assumptions."""
    session, frame = _saturated_frame()
    empty = session.latest_frame
    unavailable = project_capex_baseline(empty, empty.state_revision).data
    assert unavailable['available'] and not unavailable['estimate_available']
    assert unavailable['unavailable_reason'] and unavailable['comparison'] is None
    no_price = project_capex_baseline(frame, frame.state_revision).data
    assert no_price['estimate_available']
    assert no_price['comparison']['bay_addition']['cost'] is None
    deferred = UnifiedSession('physical', mode=DataSourceMode.PHYSICAL_F3_DEFERRED).latest_frame
    unsupported = project_capex_baseline(deferred, deferred.state_revision).data
    assert not unsupported['available'] and not unsupported['estimate_available']
    assert unsupported['unavailable_reason']
