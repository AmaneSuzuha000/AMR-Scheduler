"""Reconcile pinned projections with committed production and transit events (G2/G10)."""

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.schema import BRANCHES
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import (
    DataSourceMode, RevisionMismatch, UnifiedSession, list_scenarios, load_scenario,
    project_capex_baseline, project_gantt, project_kitting, project_shift_takt, scenario_loader,
)
from tools.wheelset_scene.whole_line_runtime import FULL_STAGES, whole_line_places


def test_gantt_reconciles_committed_production_and_transport_with_stable_links():
    """Every bar maps to accepted events or an explicitly active elapsed interval."""
    session = UnifiedSession('gantt', workload=Workload((WagonSpec(0, 0, 3, (4, 5, 6, 7), 2),)),
                             config=RunConfig(horizon_s=2400), tick_s=120, couple_wheelset_line=False)
    session.admit_whole_line('piece', 0, observation=dict(entity='piece', xyz=whole_line_places()[0].target,
                                                         velocity=(0, 0, 0), omega=0, probe=0,
                                                         probe_velocity=0, time_s=0))
    early = session.step(0.25)
    active = project_gantt(early, early.state_revision).data['transport_bars']
    assert len(active) == 1 and active[0]['status'] == 'active' and active[0]['end_s'] == 0.25
    frame = session.run()
    data = project_gantt(frame, frame.state_revision).data
    assert data['time_unit'] == 's' and data['interval_s'] == (0, frame.sim_time_s)
    assert data['rf_mars_line_ids'] == BRANCHES
    assert data['whole_line_stage_ids'] == tuple(stage['id'] for stage in FULL_STAGES)
    rf, whole = frame.state['rf_mars'], frame.state['whole_line']
    production, transport = data['production_bars'], data['transport_bars']
    assert [(b['wagon_id'], b['stage_id'], b['bay_id'], b['start_s'], b['end_s'])
            for b in production if b['domain'] == 'rf_mars'] == list(rf['process_intervals'])
    assert {b['stage_id'] for b in production if b['domain'] == 'whole_line'} == set(data['whole_line_stage_ids'])
    for b in (*production, *transport):
        assert 0 <= b['start_s'] <= b['end_s'] <= frame.sim_time_s and b['status'] == 'completed'
        if b['domain'] == 'whole_line':
            issued, done = [event for event in whole['events']
                            if event.get('command_id') == b['id'] or event.get('command', {}).get('id') == b['id']]
            assert issued['time_s'] == b['start_s'] and done['time_s'] == b['end_s']
            assert b['job_id'] == 'piece'
    assert len({b['id'] for b in (*production, *transport)}) == len(production) + len(transport)
    for bar, job in zip((b for b in transport if b['domain'] == 'rf_mars'), rf['transports'], strict=True):
        assert bar['transport_id'] == job['id'] and bar['job_id'] == 'rf-wagon-0'
        assert bar['carrier_id'] == f"rf-agv-{job['agent']}"
        assert (bar['start_s'], bar['delivered_s'], bar['end_s']) == (
            job['departed_s'], job['delivered_s'], job['returned_home_s'])


def test_projection_pins_and_immutable_payloads_are_independent_of_writer_progress():
    """The four projections share the same source revision and never advance the session."""
    session = UnifiedSession('pinned', workload=Workload(()))
    frame, later = session.step(), session.step()
    pin = frame.state_revision
    functions = (project_gantt, project_kitting, project_shift_takt, project_capex_baseline)
    for project in functions:
        with pytest.raises(RevisionMismatch):
            project(later, pin)
        result = project(frame, pin)
        assert result.state_revision == pin and result.frame_seq == frame.frame_seq
        assert result.data_source is frame.data_source
        with pytest.raises(TypeError):
            result.data['available'] = False
        result.to_dict()['data']['available'] = False
        assert result.data['available'] and session.latest_frame is later
    kitting = project_kitting(frame, pin).data
    assert kitting['predecessors']['assembly'] == tuple(f'{b}.return' for b in BRANCHES)
    assert kitting['custody'] == frame.custody
    shift = project_shift_takt(frame, pin).data
    baseline = project_capex_baseline(frame, pin).data
    assert shift['kpis'] == frame.kpis['shift'] and shift['calendar']['intervals'] == ((0, 86_400),)
    assert baseline['shift'] == shift and baseline['fleet_size'] == 12 and baseline['stations']
    assert not baseline['estimates_available'] and baseline['estimates'] is None
    physical = UnifiedSession('physical', mode=DataSourceMode.PHYSICAL_F3_DEFERRED).step()
    assert all(not project(physical, physical.state_revision).data['available'] for project in functions)
    replay = UnifiedSession('replay', mode=DataSourceMode.OFFLINE_REPLAY, recording=(frame,)).step()
    assert project_shift_takt(replay, replay.state_revision).data == shift


def test_layout_catalog_uses_real_bounds_and_b7_or_deterministic_builtin(monkeypatch, tmp_path):
    """Discover the requested assets, and keep usable railway graphs without B7 output."""
    assert {'workshop', 'MAP01_v2', 'Workshop-F', 'wheelset_workshop_v2', 'MAP-02 v2', 'ring', 'grid', 'hub',
            'railway01', 'railway02', 'railway03_slp'} <= set(list_scenarios())
    archived_legacy_only = {'MAP01_v1', 'MAP01_v1_staging'}
    for name in list_scenarios():
        if name in archived_legacy_only:
            spec = load_scenario(name)
            assert spec.nodes and spec.edges and all(d > 0 for d in spec.bounds_m)
        else:
            assert UnifiedSession('layout', name, workload=Workload(())).step().sim_time_s == 1
    assert load_scenario('workshop').node_count == 62
    for name in ('MAP-02 v2', 'wheelset_workshop_v2'):
        assert load_scenario(name).bounds_m == (258, 72)
        assert UnifiedSession('map02', name, workload=Workload(())).step().mode is DataSourceMode.SIMULATION_LIVE
    exported = {name: load_scenario(name) for name in ('railway01', 'railway02', 'railway03_slp')}
    for name, asset in exported.items():
        assert all(d > 0 for d in asset.bounds_m) and asset.nodes and asset.edges
        assert asset.asset_origin == 'FORMAL_B7_PACK' and asset.asset_sha256
        assert {'G1', 'G2', 'G3', 'G4', 'G5', 'G6'} <= asset.runtime_bundle.keys()
    monkeypatch.setattr(scenario_loader, '_BENCHMARK_EXPORTS', tmp_path / 'missing_benchmarks')
    monkeypatch.setattr(scenario_loader, '_RAILWAY_EXPORTS', tmp_path / 'missing_legacy')
    for name, bounds in [('railway01', (140, 90)), ('railway02', (258, 72)), ('railway03_slp', (180, 110))]:
        with pytest.raises(FileNotFoundError):
            load_scenario(name)
        fallback = load_scenario(name, allow_synthetic_fallback=True)
        assert fallback.asset_origin == 'SYNTHETIC_FALLBACK'
        assert fallback.bounds_m == bounds and fallback.nodes and fallback.edges and not fallback.runtime_bundle
        assert UnifiedSession('fallback', fallback, workload=Workload(())).step().sim_time_s == 1
