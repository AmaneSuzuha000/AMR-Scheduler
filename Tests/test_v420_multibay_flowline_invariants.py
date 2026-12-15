"""T1–T11 multibay, finite-position flowline and causal material invariants."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import subprocess
import sys

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, WagonState, Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime import UnifiedSession
from amr_sched.unified_runtime.integrated_model import BOGIE_BLOCKS, IntegratedScheduleConfig
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.models import AssignedUnit, WorkpieceId, plain
from amr_sched.unified_runtime.rf_mars_engine import PIN_GROUP, RFMarsEngine, _scenario_topology
from amr_sched.unified_runtime.scenario_loader import load_scenario
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from tools.wheelset_scene.finishing_flow import FiniteStorage, STORED_JOB, STORAGE
from tools.wheelset_scene.whole_line_runtime import WholeLineRuntime


def empty_engine(name='Workshop-F', **kwargs):
    return RFMarsEngine(load_scenario(name), Workload(()), RunConfig(fleet_size=8, horizon_s=7200), **kwargs)


def add_wagon(engine, wid):
    wagon = WagonState(WagonSpec(wid, 0, 40, (40, 40, 40, 40), 40))
    engine.wagons[wid] = wagon
    engine.wagon_index[wid] = wid
    return wagon


def assert_conservation(engine):
    shift = engine.snapshot()['shift']
    assert 0 <= shift['busy_bay_hours'] <= shift['available_bay_hours'] + 1e-6


def pipeline_engine(*, rework=False, closure=False, count=3):
    calendar = ShiftCalendar(((0, 25), (35, 86400))) if closure else ShiftCalendar.preset(24)
    engine = empty_engine('railway03_slp', shift_calendar=calendar, stage_pipeline_specs={
        'coupler': {'positions': 3, 'entry_headway_s': 20, 'position_service_s': (10, 20, 10)},
    })
    bay = engine.topology.facilities['coupler'][0]
    # Isolate the recurrence from transport handoff, retaining the real event clock.
    engine._end_process = lambda *args: None
    for wid in range(count):
        engine._enqueue_process(add_wagon(engine, wid), 'coupler', facility=bay)
    if rework:
        engine._at(15, engine.extend_pipeline_rework, 'coupler', bay, 1, 15)
    return engine, bay


def test_t1_frozen_assets_and_default_railway_preset():
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, str(root / 'tools/verify_benchmark_assets.py'), '--strict'],
                   check=True, capture_output=True, stdin=subprocess.DEVNULL)
    session = UnifiedSession.from_preset('t1', scenario='railway03_slp', preset='M2-Std',
                                         config=RunConfig(fleet_size=8, horizon_s=900), tick_s=300, wall_clock=lambda: 0)
    state = session.run().state['rf_mars']
    assert session._engine.collisions == state['liveness']['unresolved_internal_deadlocks'] == 0


@pytest.mark.parametrize(('name', 'count'), [('Workshop-F', 12), ('MAP01_v2', 4)])
def test_t2_physical_capacity_and_multibay_dispatch(name, count):
    engine = empty_engine(name, physical_feedback=True)
    for stage in engine.topology.facilities:
        bays = engine.topology.facilities[stage]
        assert len(bays) == count
        assert all(engine._bay_capacity_for(stage, bay) == 1 for bay in bays)
        assert sum(engine._bay_capacity_for(stage, bay) for bay in bays) == count
    # Queue enough work to force genuine station admission across every bay.
    for wid in range(count * 2):
        engine._enqueue_process(add_wagon(engine, wid), 'disassembly')
    assert len({row[4] for row in engine.event_log if row[1] == 'process_start'}) == count


def test_t2_custom_stage_map_keeps_all_authored_bays():
    spec = load_scenario('Workshop-F')
    bundle = plain(spec.runtime_bundle)
    stage_map = {st: list(bays[:2]) for st, bays in bundle['G4']['stage_bay_groups'].items() if st != 'asrs'}
    bundle['stage_map'] = stage_map
    engine = RFMarsEngine(replace(spec, asset_origin='CUSTOM_UPLOAD', runtime_bundle=bundle), Workload(()),
                          RunConfig(fleet_size=8, horizon_s=100), physical_feedback=True)
    for stage, bays in stage_map.items():
        assert engine.topology.facilities[stage] == tuple(bays)


@pytest.mark.parametrize(('rework', 'closure', 'count', 'expected'), [
    (False, False, 4, (40, 60, 80, 100)),
    (True, False, 3, (55, 75, 95)),
    (True, True, 3, (65, 85, 105)),
])
def test_t3_exact_blocking_after_service_recurrence(rework, closure, count, expected):
    engine, _ = pipeline_engine(rework=rework, closure=closure, count=count)
    engine._advance_to(150)
    assert tuple(row[4] for row in engine.process_intervals) == expected
    assert_conservation(engine)


@pytest.mark.parametrize('nested', [False, True])
def test_t4_calendar_conservation_multibay_and_nested(nested):
    engine = empty_engine(process_topology_mode='nested_blocks' if nested else 'flat_4branch', physical_feedback=True)
    for wid in range(12):
        wagon = add_wagon(engine, wid)
        engine._enqueue_process(wagon, 'bogie_core' if nested else 'coupler')
    engine._advance_to(10)
    assert_conservation(engine)
    engine._advance_to(30)
    assert_conservation(engine)


def test_t5_immutable_join_and_nested_bogie_pins_under_outage():
    engine = empty_engine(physical_feedback=True)
    wagon = add_wagon(engine, 0)
    disassembly = engine._commit_station_pin('disassembly', wagon)
    engine._end_process(wagon, 'disassembly', disassembly, 0)
    assembly = engine._station_pins[0, 'assembly']
    engine._bay_outages['assembly', assembly] = 500
    for component in ('bogie', 'wheelset', 'coupler', 'brake_valve'):
        bay = engine._commit_station_pin(component, wagon)
        engine._end_process(wagon, component, bay, 0)
    returns = [job for job in engine.jobs if job.phase == 'return']
    assert len(returns) == 4
    assert {job.destination for job in returns} == {assembly}
    before = dict(engine._station_pins)
    assert engine._wagon_facility('assembly', wagon) == assembly
    assert engine._station_pins == before
    nested = empty_engine(physical_feedback=True, process_topology_mode='nested_blocks')
    wagon = add_wagon(nested, 0)
    bay = nested._commit_station_pin('bogie', wagon)
    assert {nested._commit_station_pin(stage, wagon) for stage in BOGIE_BLOCKS} == {bay}
    nested._end_process(wagon, 'bogie_disassemble', bay, 0)
    nested._end_process(wagon, 'wheelset', nested._commit_station_pin('wheelset', wagon), 0)
    assert next(j for j in nested.jobs if j.phase == 'nested_return').destination == bay


def test_t5_delivery_uses_pinned_destination_during_outage():
    engine = empty_engine(physical_feedback=True)
    wagon = add_wagon(engine, 0)
    bay = engine._commit_station_pin('coupler', wagon)
    engine._bay_outages['coupler', bay] = 100
    engine._create_job('coupler', engine.topology.facilities['disassembly'][0], bay, 'outbound', wagon)
    engine.agents[0].visited = set()
    engine._complete_delivery(engine.agents[0], engine.jobs[-1])
    assert list(engine.facility_queues['coupler', bay]) == [wagon]
    assert engine._station_pins[0, 'coupler'] == bay
    assert not any(q for (stage, other), q in engine.facility_queues.items() if stage == 'coupler' and other != bay)


def test_t6_legacy_storage_and_whole_line_defaults():
    assert FiniteStorage('r').snapshot() == {
        'capacity': 1, 'occupant': STORED_JOB, 'reserved': None, 'release_token': None,
    }
    runtime = WholeLineRuntime('r', bin_capacity=2)
    assert runtime.bin_capacity == 2 and runtime.storage.occupant == STORED_JOB


def test_t6_multi_slot_storage_has_independent_reservations_and_no_prior_clones():
    storage = FiniteStorage('r', capacity=3)
    assert all(slot['occupant'] is None for slot in storage.slots)
    for idx in range(3):
        job, token = f'job{idx}', f'cmd{idx}'
        assert storage.reserve(job, token, idx)
        assert storage.committed(job, token, idx, dict(time_s=idx, xyz=STORAGE, velocity=(0, 0, 0), omega=0))
    assert len({slot['occupant'] for slot in storage.slots}) == 3
    assert not storage.reserve('overflow', 'overflow', 3)


@pytest.mark.parametrize('mode', ['SERIAL_MATCHED', 'HYBRID_KITTING', 'INTERCHANGEABLE_POOL'])
def test_t7_multiport_return_causality_and_session_checkpoint(mode):
    session = UnifiedSession('t7', kitting_mode=mode, workload=Workload(()),
                             config=RunConfig(fleet_size=8, horizon_s=300), wall_clock=lambda: 0)
    engine = session._engine
    first, second = engine.topology.facilities['wheelset'][:2]
    engine._stage_out_ports['wheelset', first] = first
    engine._stage_out_ports['wheelset', second] = second
    recipient = add_wagon(engine, 1)
    engine._coupled_wheelsets[1] = (recipient, first, 0)
    source = WorkpieceId('WS-W0' if mode == 'INTERCHANGEABLE_POOL' else 'WS-W1')
    session._coupled_in_bays[str(source)] = second
    job = engine.complete_coupled_wheelset(1, 10, source_in_bay=session._coupled_in_bays[str(source)])
    assert job.origin == second
    assert job.destination == engine._commit_station_pin('assembly', recipient)
    checkpoint = session.checkpoint()
    session._coupled_in_bays.clear()
    session.restore(checkpoint)
    assert session._coupled_in_bays[str(source)] == second
    if mode == 'INTERCHANGEABLE_POOL':
        assert str(source) != f'WS-W{job.wagon}'


@pytest.mark.parametrize('pairs', [lambda a, b: (a, b), lambda a, b: {'in': a, 'out': b},
                                 lambda a, b: [(a, b), (b, a)]])
def test_t7_legacy_and_multiple_port_pair_formats(pairs):
    engine = empty_engine()
    a, b = engine.topology.facilities['wheelset'][:2]
    engine._configure_stage_out_ports({'wheelset': pairs(a, b)})
    assert engine._stage_out_port('wheelset', a) == b


def test_t8_normalized_reverse_directions_and_conflicting_metadata():
    shared = load_scenario('wheelset_workshop_v2')
    by_pair_shared = defaultdict(list)
    for edge in shared.edges:
        by_pair_shared[tuple(sorted((edge['source'], edge['target'])))].append(edge)
    assert any(len(edges) == 2 for edges in by_pair_shared.values())
    for edges in by_pair_shared.values():
        if len(edges) == 2:
            assert edges[0]['physical_path_id'] == edges[1]['physical_path_id']
            assert edges[0]['forward'] != edges[1]['forward']
    divided = load_scenario('Workshop-F')
    by_pair_div = defaultdict(list)
    for edge in divided.edges:
        by_pair_div[tuple(sorted((edge['source'], edge['target'])))].append(edge)
    for edges in by_pair_div.values():
        if len(edges) == 2:
            assert edges[0]['forward'] != edges[1]['forward']
            assert edges[0]['physical_path_id'] != edges[1]['physical_path_id']
    edge = divided.edges[0]
    malformed = replace(divided, edges=(*divided.edges, dict(edge, forward=not edge['forward'])))
    with pytest.raises(ValueError, match='Conflicting forward metadata'):
        _scenario_topology(malformed, 8)


def test_t9_following_paths_never_overlap_exclusive_paths():
    for name in ('Workshop-F', 'MAP01_v2'):
        spec = load_scenario(name)
        g3 = spec.runtime_bundle['G3']
        exclusive = {p for group in g3['exclusive_lock'] for p in group['physical_path_ids']}
        following = {p for group in g3['headway_following'] for p in group['physical_path_ids']}
        assert exclusive.isdisjoint(following)


@pytest.mark.parametrize(('quantities', 'lot'), [([3, 3, 2], 4), ([5, 1, 2], 2)])
def test_t10_partial_replenishment_drains_fifo_without_new_arrivals(quantities, lot):
    store = MesWmsStore(initial_inventory={'bearing': 0}, reorder_qty={'bearing': lot})
    request = None
    for idx, qty in enumerate(quantities):
        ok, new = store.reserve_or_hold('bearing', qty, subline='wheelset', hold_key=f'hold{idx}', time_s=idx)
        assert not ok
        request = new or request
    released = []
    receipts = 0
    while request is not None:
        receipts += 1
        assert receipts <= 10
        rows = store.complete_replenishment(request['replenish_id'], 'bearing', lot, time_s=receipts + 3)
        released.extend(row['hold_key'] for row in rows)
        before = store.snapshot()
        assert store.complete_replenishment(request['replenish_id'], 'bearing', lot, time_s=receipts + 3) == []
        assert store.snapshot() == before
        checkpoint = store.snapshot()
        restored = MesWmsStore()
        restored.restore(checkpoint)
        assert restored.snapshot() == checkpoint
        followups = store.pop_followup_replenishments()
        request = followups[0] if followups else None
    assert released == ['hold0', 'hold1', 'hold2']
    assert store.inventory_conservation_audit()['ok']


def test_t11_checkpoint_restores_pins_and_pipeline_event_generations():
    engine, bay = pipeline_engine(rework=True, closure=True)
    engine._advance_to(23)
    engine._station_pins[0, 'assembly'] = engine.topology.facilities['assembly'][0]
    checkpoint = engine.checkpoint()
    engine._advance_to(150)
    expected = deepcopy((engine.process_intervals, engine._pipelines, engine._station_pins))
    engine.restore(checkpoint)
    engine._advance_to(150)
    assert (engine.process_intervals, engine._pipelines, engine._station_pins) == expected
    assert tuple(row[4] for row in engine.process_intervals) == (65, 85, 105)


def test_t11_multislot_storage_session_checkpoint():
    session = UnifiedSession.from_preset('t11', scenario='MAP01_v2', preset='M2-Std', workload=Workload(()),
                                         config=RunConfig(fleet_size=8, horizon_s=300), wall_clock=lambda: 0)
    runtime = session._whole_line.runtime
    assert runtime.storage.capacity == 4
    assert runtime.bin_capacity >= 2 * session._wl_active_cap
    assert runtime.storage.reserve('job', 'command', 0)
    checkpoint = session.checkpoint()
    expected = runtime.storage.snapshot()
    runtime.storage.slots[0]['reserved'] = None
    session.restore(checkpoint)
    assert session._whole_line.runtime.storage.snapshot() == expected


def test_mode_c_multislot_storage_concurrent_reserve_commit_and_out_of_order_unload():
    """H1/H2: multi-slot storage pairs reservations and unload tokens atomically per job."""
    from amr_sched.unified_runtime.whole_line_adapter import WholeLineAdapter
    from tools.wheelset_scene.finishing_flow import STORAGE, STORAGE_UNLOAD

    runtime = WholeLineRuntime('mode-c-storage', capacity=2, storage_capacity=2, bin_capacity=8)
    adapter = WholeLineAdapter(runtime, simulate_devices=True)
    obs0 = lambda ent, xyz, t: dict(entity=ent, xyz=xyz, velocity=(0, 0, 0), omega=0, probe=0, probe_velocity=0, time_s=t)
    t0 = 0.0
    for j in ('job-a', 'job-b'):
        assert adapter.admit(j, t0, observation=obs0(j, runtime.places[0].target, t0))

    # Reserve both slots concurrently via FiniteStorage and commit out-of-order
    assert runtime.storage.reserve('job-a', 'tok-a', 1.0)
    assert runtime.storage.reserve('job-b', 'tok-b', 1.0)
    assert runtime.storage.free_slots() == 0
    assert runtime.storage.reserved_token_for('job-a') == 'tok-a'
    assert runtime.storage.reserved_token_for('job-b') == 'tok-b'
    # Commit slot 1 (job-b) before slot 0 (job-a)
    assert runtime.storage.committed('job-b', 'tok-b', 2.0, obs0('job-b', STORAGE, 2.0))
    assert runtime.storage.committed('job-a', 'tok-a', 2.0, obs0('job-a', STORAGE, 2.0))

    # Move both jobs to final storage place ready+device_done so runtime allows unload
    last_idx = len(runtime.places) - 1
    last_id = runtime.places[last_idx].id
    for j in ('job-a', 'job-b'):
        old_place = runtime.places[runtime.jobs[j]['index']].id
        runtime.stock[old_place].discard(j)
        old_bay = runtime.jobs[j]['bay_id']
        if runtime.bay_occupants.get(old_bay) == j:
            del runtime.bay_occupants[old_bay]
        free_bay = next(b for b in runtime.bays[last_id] if b not in runtime.bay_occupants)
        runtime.bay_occupants[free_bay] = j
        runtime.stock[last_id].add(j)
        runtime.jobs[j].update(index=last_idx, state='ready', device_done=True, bay_id=free_bay)

    cmd_a = adapter.begin_unload(3.0)
    cmd_b = adapter.begin_unload(3.0)
    assert cmd_a is not None and cmd_b is not None
    assert cmd_a['job'] == 'job-a' and cmd_b['job'] == 'job-b'
    assert cmd_a['id'] != cmd_b['id']
    # Out-of-order unload: complete job-b (slot 1) while job-a (slot 0) is still unloading!
    assert runtime.complete_unload(cmd_b['id'], 4.0, obs0('job-b', STORAGE_UNLOAD, 4.0))
    assert runtime.storage.occupant_for_token(cmd_a['id']) == 'job-a'
    assert runtime.storage.occupant_for_token(cmd_b['id']) is None
    assert runtime.complete_unload(cmd_a['id'], 5.0, obs0('job-a', STORAGE_UNLOAD, 5.0))
    assert runtime.storage.free_slots() == 2


def test_mode_c_engine_defensive_invariants():
    """M3/M5/M6/L2: unknown stages, bad rework indices, pin mismatch, and atomic coupled completion."""
    engine = empty_engine('Workshop-F', physical_feedback=True)
    # M3: unknown/non-facility stage never raises KeyError
    assert engine._bay_capacity_for('wheelset_ndt') == 1
    assert engine._bay_capacity_for('asrs') == 1

    # L2: extend_pipeline_rework rejects unknown pipeline and out-of-range / negative indices
    with pytest.raises(ValueError, match='Unknown pipeline'):
        engine.extend_pipeline_rework('coupler', 'missing-bay', 0, 10)
    pe, pbay = pipeline_engine(rework=False, closure=False, count=1)
    with pytest.raises(ValueError, match='out of range'):
        pe.extend_pipeline_rework('coupler', pbay, -1, 10)
    with pytest.raises(ValueError, match='out of range'):
        pe.extend_pipeline_rework('coupler', pbay, 99, 10)

    # M5: pin mismatch raises ValueError (not bare assert)
    w = add_wagon(engine, 7)
    bay0, bay1 = engine.topology.facilities['assembly'][:2]
    engine._station_pins[7, 'assembly'] = bay0
    fake_job = type('Job', (), dict(
        id='j-bad', wagon=7, component='coupler', phase='return',
        destination=bay1, delivered_s=None,
    ))()
    fake_agent = type('Agent', (), dict(visited=set(), repeated=False))()
    with pytest.raises(ValueError, match='committed station'):
        engine._complete_delivery(fake_agent, fake_job)

    # M6: complete_coupled_wheelset preserves _coupled_wheelsets if _create_job fails
    w2 = add_wagon(engine, 8)
    ws_bay = engine.topology.facilities['wheelset'][0]
    engine._coupled_wheelsets[8] = (w2, ws_bay, 0.0)
    orig_create = engine._create_job
    engine._create_job = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('injected'))
    with pytest.raises(RuntimeError, match='injected'):
        engine.complete_coupled_wheelset(8, 100.0)
    assert 8 in engine._coupled_wheelsets
    engine._create_job = orig_create
