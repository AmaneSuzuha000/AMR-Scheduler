"""Stage B+ mathematical, physical, causal and optimized-mode property gates."""
from __future__ import annotations

from dataclasses import replace
import math

import pytest

from amr_sched.algorithms.core_sched_joint import CoReSchedJointController
from amr_sched.algorithms.v400_control import V400Flags
from amr_sched.reservation import Interval, ReservationTable
from amr_sched.rf_mars.kitting_dag import Workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.battery_charging import RAILWAY_BATTERY_SPECS, BatteryLedger
from amr_sched.unified_runtime.custody import CustodyError, CustodyStore
from amr_sched.unified_runtime.cvcr_bridge import clone_for_counterfactual, counterfactual_lex_objective
from amr_sched.unified_runtime.fleet_taxonomy import (
    RAILWAY_CHASSIS_PROFILES,
    RailwayChassisProfile,
    check_physical_payload_fit,
)
from amr_sched.unified_runtime.mes_wms_adapter import MesWmsStore
from amr_sched.unified_runtime.models import (
    AssignedUnit,
    ContractStage,
    CustodyChange,
    KittingMode,
    Receipt,
)
from amr_sched.unified_runtime.objective_contract import (
    REQUIRED_CONSTRAINTS,
    ConstraintCheck,
    FeasibilityReport,
    GlobalObjectiveEvaluator,
    ObjectiveSnapshot,
    OrderObservation,
    StaleSnapshotError,
)
from amr_sched.unified_runtime.session import UnifiedSession
from amr_sched.unified_runtime.shift_takt import ShiftCalendar
from tools.benchmark_r2_m4_paired import RECIPES, build_variant_config, exogenous_tape


def check(condition: bool, message: str) -> None:
    """Assertion helper that still enforces checks under ``python -O``."""
    if not condition:
        raise AssertionError(message)


def test_future_information_noninterference():
    spec = RECIPES['R1_19']
    workload, overrides, _tape = exogenous_tape('R1_19', 11021)
    future_wagon = next(w for w in workload.wagons if w.release_s > 6000)
    altered = tuple(
        replace(w, release_s=w.release_s + 10000, disassembly_s=w.disassembly_s + 100,
                service_s=tuple(x + 100 for x in w.service_s), assembly_s=w.assembly_s + 100)
        if w.release_s > 6000 else w for w in workload.wagons
    )
    common = dict(
        preset='M2-Ext',
        config=RunConfig(fleet_size=spec['fleet'], seed=11021, horizon_s=4000),
        tick_s=3000,
        frame_retention=1,
        shift_calendar=ShiftCalendar.preset(spec['hours']),
        repair_class_mix=spec['mix'],
        station_priority_mode='spt',
        bay_capacities_override=spec['bays'],
        due_allowance_multiplier=spec['due'],
        fleet_model='non_nested_5class',
        physical_feedback=True,
        reservation_backend='native',
        causal_rework=True,
        enable_dynamic_recovery=True,
        enable_pdg_liveness=True,
        enable_core_sched_joint=True,
        core_sched_config=build_variant_config('V5'),
        v400_coupling='orthogonal',
        enable_v400=True,
        v400_flags=V400Flags.full_closed_loop(),
        traffic_planner_mode='T6_sgm_memir',
        enable_r3_runtime=True,
        deterministic_v400_budget=True,
    )
    left = UnifiedSession.from_preset('future-left', 'railway03_slp', workload=workload,
                                      **overrides, **common)
    # Perturb both unarrived future workload timing and unarrived future rework outcome.
    right_overrides = dict(overrides)
    right_forced = tuple(sorted({*right_overrides.get('forced_wheelset_rework', ()), future_wagon.id}))
    right_overrides['forced_wheelset_rework'] = right_forced
    right = UnifiedSession.from_preset('future-right', 'railway03_slp', workload=Workload(altered),
                                       **right_overrides, **common)
    left.run(3000)
    right.run(3000)
    for attr in ('event_log', '_station_pins', '_v400_metrics'):
        check(getattr(left._engine, attr) == getattr(right._engine, attr),
              f'{attr} differed before the future arrival frontier')

    clone = clone_for_counterfactual(left._engine)
    check(all(arrival <= left._engine.now for arrival in clone._exogenous_arrivals.values()),
          'counterfactual clone retained unarrived future wagons')
    check(any(arrival > left._engine.now for arrival in left._engine._exogenous_arrivals.values()),
          'live engine was mutated during counterfactual clone')
    before_ids = tuple(left._engine.wagons)
    score = counterfactual_lex_objective(clone, start_s=left._engine.now, horizon_end_s=left._engine.now + 1800)
    check(len(score) == 3 and tuple(left._engine.wagons) == before_ids,
          'counterfactual evaluation failed or mutated live engine')


def test_inventory_custody_four_state_handoff_and_conservation():
    sku = 'TEST-BEARING'
    wms = MesWmsStore(initial_inventory={sku: 0}, safety_stock={sku: 0}, reorder_qty={sku: 1})
    # State 1: stock = 0 -> process held, replenishment requested.
    ok, request = wms.reserve_or_hold(sku, 1, subline='wheelset', hold_key='hold-1', time_s=0)
    check(not ok and request is not None, 'zero stock must hold process start')
    check(wms.snapshot().inventory[sku] == 0, 'zero-stock hold must keep balance at 0')

    # State 2: replenishment in transit -> still unavailable; no duplicate reorder queued.
    ok_transit, dup_req = wms.reserve_or_hold(sku, 1, subline='wheelset', hold_key='hold-2', time_s=1)
    check(not ok_transit and dup_req is None, 'in-transit replenishment must keep stock unavailable')

    # State 3: arrived but unaccepted / unhanded physical receipt -> still held, balance unchanged.
    ignored = wms.apply_physical_receipt({
        'order_id': 'ORD-1', 'component': sku, 'wms_status': 'RECEIVED', 'qty': 1,
        'accepted': False, 'ts_monotonic': 2.0,
    })
    check(ignored is None and wms.snapshot().inventory[sku] == 0,
          'unaccepted arrival receipt must not credit inventory')
    ok_unhanded, _ = wms.reserve_or_hold(sku, 1, subline='wheelset', hold_key='hold-1', time_s=2)
    check(not ok_unhanded, 'arrived-but-unhanded stock must not release process')

    # State 4: committed handoff -> hold released and conservation ledger passes.
    released = wms.complete_replenishment(request['replenish_id'], sku, 1, time_s=3, subline='wheelset')
    check(len(released) == 1 and released[0]['hold_key'] == 'hold-1' and released[0]['released_s'] == 3.0,
          'committed replenishment handoff must release held process')
    audit = wms.inventory_conservation_audit()
    check(audit['ok'] is True, f'inventory conservation audit failed: {audit}')
    # Initial 0 + replenished 1 - consumed 1 (for released hold-1) == 0.
    check(wms.snapshot().inventory[sku] == 0, 'conservation balance mismatch after hold release')

    custody = CustodyStore()
    unit = AssignedUnit('unit-1', serial_no='SERIAL-1')
    custody.register_workpiece('piece', kitting_mode=KittingMode.SERIAL_MATCHED,
                               current_holder='bay-a', expected_serial='SERIAL-1', assigned_unit=unit)
    bad_receipt = Receipt(
        'r1', ContractStage.TASK_RELEASE, None, 'job-1', 'line-1', 'piece', None, 1, 1.0,
        custody_change=CustodyChange('bay-a', 'bay-b', AssignedUnit('unit-2', serial_no='WRONG')),
    )
    with pytest.raises(CustodyError):
        custody.record_receipt(bad_receipt)
    check(str(custody.get_workpiece('piece').current_holder) == 'bay-a',
          'rejected custody receipt mutated holder')


def test_soc_energy_conservation_and_hard_reserve_fail():
    spec = RAILWAY_BATTERY_SPECS['bogie_heavy']
    ledger = BatteryLedger()
    ledger.register(1, spec, initial_soc=0.8)
    initial = ledger.state(1).energy_kwh
    ledger.consume(1, distance_m=100, dt_s=0, loaded=False)
    after_empty = initial - 100 * spec.drain_kwh_per_m
    check(math.isclose(ledger.state(1).energy_kwh, after_empty, abs_tol=1e-12), 'empty-move energy mismatch')
    ledger.consume(1, distance_m=100, dt_s=0, loaded=True)
    after_loaded = after_empty - 100 * spec.loaded_drain_kwh_per_m
    check(math.isclose(ledger.state(1).energy_kwh, after_loaded, abs_tol=1e-12), 'loaded-move energy mismatch')
    ledger.consume(1, distance_m=0, dt_s=3600)
    after_idle = after_loaded - spec.idle_drain_kw
    check(math.isclose(ledger.state(1).energy_kwh, after_idle, abs_tol=1e-12), 'idle energy mismatch')
    ledger.charge(1, dt_s=3600)
    check(math.isclose(ledger.state(1).energy_kwh, spec.target_soc * spec.capacity_kwh, abs_tol=1e-9),
          'charge did not cap at target SOC')
    ledger.consume(1, distance_m=100000, dt_s=0, loaded=True)
    check(ledger.soc_floor_breaches >= 1, 'hard reserve breach was not counted')

    session = UnifiedSession.from_preset(
        'battery-ok', 'railway03_slp', preset='M2-Ext',
        config=RunConfig(fleet_size=24, horizon_s=600), tick_s=30,
        frame_retention=1, enable_r3_runtime=True,
    )
    session.step_to(30)
    normal = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(session))
    statuses = normal.feasibility.by_name
    check(statuses['battery_reserve'].status == 'PASS' and statuses['charging_capacity'].status == 'PASS',
          f'normal battery checks failed: {statuses}')
    runtime = session._engine._r3
    first_agent = sorted(runtime.ledger.registered())[0]
    runtime.ledger.consume(first_agent, distance_m=1_000_000, dt_s=0, loaded=True)
    failed = GlobalObjectiveEvaluator.evaluate(GlobalObjectiveEvaluator.capture_session(session))
    check(failed.feasibility.by_name['battery_reserve'].status == 'FAIL' and not failed.feasible,
          'induced reserve breach did not fail global feasibility')


def test_half_open_interval_touch_vs_clearance_dwell():
    table = ReservationTable()
    table.reserve_node('dock', Interval(10, 20), 'a')
    check(table.node_conflicts('dock', Interval(20, 30)) == [],
          'adjacent half-open intervals should not conflict without clearance dwell')
    dwell = ReservationTable()
    dwell.reserve_node('dock', Interval(10, 21), 'a')
    check(dwell.node_conflicts('dock', Interval(20, 31)) == ['a'],
          'clearance dwell overlap was missed')
    check(not dwell.is_node_free('dock', Interval(20, 31), 1),
          'conflicting clearance reservation was accepted')


def test_rework_branch_hidden_until_inspection_revelation():
    session = UnifiedSession.from_preset(
        'rework-hidden', 'railway03_slp', preset='M2-Ext',
        config=RunConfig(fleet_size=24, horizon_s=1200), tick_s=600,
        frame_retention=1, repair_class_mix='standard',
        forced_wheelset_rework=(0,), causal_rework=True,
    )
    engine = session._engine
    check(engine.has_class_rework(0, 'wheelset') is False, 'causal rework leaked before inspection')
    wagon = engine.wagons[0]
    nominal = GlobalObjectiveEvaluator._nominal_remaining_work(engine, wagon)
    clone = clone_for_counterfactual(engine)
    check((0, 'wheelset') not in clone._rework, 'counterfactual clone exposed unrevealed rework')
    engine.reveal_rework(0, 'wheelset')
    check(engine.has_class_rework(0, 'wheelset') is True, 'inspection revelation did not expose rework')
    revealed = GlobalObjectiveEvaluator._nominal_remaining_work(engine, wagon)
    check(revealed >= nominal, 'revealed rework should not shrink remaining work')


def test_same_state_cross_arm_evaluator_invariance():
    session = UnifiedSession.from_preset(
        'same-state', 'railway03_slp', preset='M2-Ext',
        config=RunConfig(fleet_size=24, horizon_s=1200), tick_s=600,
        frame_retention=1, enable_r3_runtime=True,
    )
    session.step_to(600)
    engine = session._engine
    baseline = GlobalObjectiveEvaluator.capture_engine(
        engine, revision=session.latest_frame.state_revision, horizon_s=600,
    )
    baseline_result = GlobalObjectiveEvaluator.evaluate(baseline)
    arms = [engine]
    detached_joint = clone_for_counterfactual(engine)
    detached_joint._core_sched_joint = CoReSchedJointController(build_variant_config('V5'))
    arms.append(detached_joint)
    detached_v400 = clone_for_counterfactual(engine)
    detached_v400.v400_flags = V400Flags.full_closed_loop()
    arms.append(detached_v400)
    for arm in arms:
        snap = GlobalObjectiveEvaluator.capture_engine(
            arm, revision=baseline.state_revision, horizon_s=600,
        )
        result = GlobalObjectiveEvaluator.evaluate(snap)
        check(tuple(o.residual_work_s for o in snap.orders) == tuple(o.residual_work_s for o in baseline.orders),
              'arm residual work differs on identical physical state')
        check(result.objective == baseline_result.objective
              and result.objective.rank_key == baseline_result.objective.rank_key,
              'same-state objective/rank differs across arms')


def test_offer_cutoff_payload_na_and_optimized_safety():
    snap = ObjectiveSnapshot(
        0, 100, 100,
        orders=(OrderObservation('A', 99.999, 200), OrderObservation('B', 100.0, 200)),
        offer_cutoff_s=100.0,
    )
    result = GlobalObjectiveEvaluator.evaluate(snap)
    check(result.offered_orders == 1 and result.diagnostics['offer_cutoff_rule'] == 'released_s < offer_cutoff_s',
          'offer cutoff boundary failed')

    light_bogie_test = RailwayChassisProfile(
        canonical_class='bogie_heavy', legacy_family='UnderRated_Test_2.7t',
        base_mass_kg=1800.0, payload_kg=2700.0, max_speed_mps=0.8,
        min_turn_radius_m=2.5, dock_tolerance_mm=10.0, footprint_units=2,
        can_reverse=True, eligible_branches=('bogie',),
    )
    check(not check_physical_payload_fit(light_bogie_test, 'bogie', 5200.0)[0],
          '2700 kg rated carrier must reject 5200 kg bogie')
    check(not check_physical_payload_fit(RAILWAY_CHASSIS_PROFILES['wheelset_heavy'], 'bogie', 5200.0)[0],
          'wheelset_heavy must reject bogie branch')
    check(check_physical_payload_fit(RAILWAY_CHASSIS_PROFILES['bogie_heavy'], 'bogie', 5200.0)[0],
          'bogie_heavy (10 t payload) must accept 5200 kg bogie')
    for bad_mass in (0, -10.0, float('nan'), True):
        check(not check_physical_payload_fit(RAILWAY_CHASSIS_PROFILES['bogie_heavy'], 'bogie', bad_mass)[0],
              f'invalid mass accepted: {bad_mass!r}')

    all_required_pass = tuple(
        ConstraintCheck(name, 'PASS', 'test', 0) for name in REQUIRED_CONSTRAINTS
    )
    good = FeasibilityReport(all_required_pass + (
        ConstraintCheck('site_plc_safety', 'NA', 'out_of_scope'),
    ))
    check(good.feasible is True and good.status == 'PASS' and not good.has_unknowns,
          'optional NA check prevented feasibility when all required constraints passed')
    missing_required = FeasibilityReport((
        ConstraintCheck('motion_safety', 'PASS', 'test', 0),
        ConstraintCheck('site_plc_safety', 'NA', 'out_of_scope'),
    ))
    check(missing_required.status == 'UNKNOWN' and missing_required.feasible is False
          and missing_required.has_unknowns is True,
          'missing required constraints must resolve UNKNOWN, never fail-open PASS')
    required_na = FeasibilityReport(tuple(
        ConstraintCheck(name, 'NA' if name == 'inventory_ledger' else 'PASS', 'test',
                        None if name == 'inventory_ledger' else 0)
        for name in REQUIRED_CONSTRAINTS
    ))
    check(required_na.status == 'UNKNOWN' and required_na.feasible is False
          and required_na.has_unknowns is True,
          'required NA did not resolve UNKNOWN')

    # Verify real production exceptions fire even under ``python -O``.
    with pytest.raises(StaleSnapshotError):
        GlobalObjectiveEvaluator.evaluate(snap, expected_revision=snap.state_revision + 1)
    with pytest.raises(ValueError):
        ObjectiveSnapshot(-1, 0, 0)
    custody = CustodyStore()
    unit = AssignedUnit('u1', serial_no='EXPECTED')
    custody.register_workpiece('p', kitting_mode=KittingMode.SERIAL_MATCHED, current_holder='a',
                               expected_serial='EXPECTED', assigned_unit=unit)
    bad = Receipt('bad', ContractStage.TASK_RELEASE, None, 'j', 'l', 'p', None, 1, 1.0,
                  custody_change=CustodyChange('a', 'b', AssignedUnit('u2', serial_no='WRONG')))
    with pytest.raises(CustodyError):
        custody.record_receipt(bad)
    check(str(custody.get_workpiece('p').current_holder) == 'a',
          'optimized-mode custody rejection mutated holder')
