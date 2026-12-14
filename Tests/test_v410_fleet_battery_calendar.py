# -*- coding: utf-8 -*-
"""v4.1.0 W2 verification: unified 5-class fleet taxonomy & physical calendar-booked charging."""
from __future__ import annotations

import math

import pytest

from amr_sched.rf_mars.kitting_dag import make_workload
from amr_sched.rf_mars.simulator import RunConfig
from amr_sched.unified_runtime.battery_charging import (
    DEFAULT_BATTERY_SPEC,
    RAILWAY_BATTERY_SPECS,
    BatteryLedger,
    BatterySpec,
    battery_spec_for_class,
)
from amr_sched.unified_runtime.fleet_taxonomy import (
    CANONICAL_CLASSES,
    RAILWAY_CANONICAL_CLASSES,
    normalize_railway_class,
    normalize_vehicle_class,
    railway_capabilities_of,
    railway_profile_of,
)
from amr_sched.unified_runtime.r3_runtime import R3Config, R3Runtime
from amr_sched.unified_runtime.rf_mars_engine import RFMarsEngine


def test_five_legacy_schemes_map_unambiguously_to_canonical_railway_classes():
    assert RAILWAY_CANONICAL_CLASSES == (
        'bogie_heavy',
        'wheelset_heavy',
        'coupler_medium',
        'valve_light',
        'asrs_amr',
    )
    # Legacy taxonomy stays intact
    assert CANONICAL_CLASSES == ('amr', 'forklift', 'heavy_transport', 'inspection', 'tugger')
    assert normalize_vehicle_class('Heavy') == 'heavy_transport'

    expected = {
        # Workshop-F
        'Universal_Heavy_AGV': 'bogie_heavy',
        'Wheelset_AGV': 'wheelset_heavy',
        'Flex_Medium_AGV': 'coupler_medium',
        'Light': 'valve_light',
        # bmf_fj / railway03_slp
        'Bogie_AGV': 'bogie_heavy',
        'Heavy_Bogie': 'bogie_heavy',
        'wheelset_agv': 'wheelset_heavy',
        'Coupler_AGV': 'coupler_medium',
        'Valve_AGV': 'valve_light',
        'brake_valve_agv': 'valve_light',
        'ASRS_AGV': 'asrs_amr',
        # AdaptiveServoDock
        'bogie_12t': 'bogie_heavy',
        'wheelset_2.7t': 'wheelset_heavy',
        'coupler_1.5t': 'coupler_medium',
        'valve_0.5t': 'valve_light',
        'asrs_light': 'asrs_amr',
        # hetero_fleet
        'Heavy': 'bogie_heavy',
        'Medium': 'coupler_medium',
    }
    for alias, canonical in expected.items():
        assert normalize_railway_class(alias) == canonical
        profile = railway_profile_of(alias)
        assert profile is not None
        assert profile.canonical_class == canonical
        caps = railway_capabilities_of(alias)
        assert caps is not None
        assert caps.payload_kg > 0 and caps.max_speed_mps > 0

    assert normalize_railway_class('') is None
    assert normalize_railway_class('unknown_hovercraft') is None
    with pytest.raises(ValueError):
        normalize_railway_class('bogie_12t', scheme='invalid_scheme')


def test_pack_side_energy_equation_and_unclamped_floor_breach_accounting():
    assert set(RAILWAY_BATTERY_SPECS.keys()) == set(RAILWAY_CANONICAL_CLASSES)
    bogie = RAILWAY_BATTERY_SPECS['bogie_heavy']
    assert bogie.capacity_kwh == 48.0
    assert bogie.drain_kwh_per_m == 0.00065
    assert bogie.loaded_drain_kwh_per_m == 0.00125
    assert bogie.charge_kw == 24.0
    assert bogie.idle_drain_kw == 0.35
    assert bogie.reserve_soc == 0.20

    # Exact equation: B' = min(C, B - d*k + (z*Pc - Pi)*dt/3600)
    b_next = bogie.next_energy_kwh(30.0, distance_m=1000.0, dt_s=360.0, loaded=True, charging=False)
    expected_b = 30.0 - 1000.0 * 0.00125 - 0.35 * 360.0 / 3600.0
    assert math.isclose(b_next, expected_b, rel_tol=0.0, abs_tol=1e-9)

    b_charge = bogie.next_energy_kwh(20.0, distance_m=0.0, dt_s=1800.0, loaded=False, charging=True)
    expected_c = min(48.0, 20.0 + (24.0 - 0.35) * 1800.0 / 3600.0)
    assert math.isclose(b_charge, expected_c, rel_tol=0.0, abs_tol=1e-9)

    # Raw energy is NOT clamped upward on deep discharge; breach counter increments accurately
    ledger = BatteryLedger()
    ledger.register(0, bogie, initial_soc=1.0)
    assert ledger.soc_floor_breaches == 0
    ledger.consume(0, distance_m=1000.0, dt_s=0.0, loaded=True)
    assert ledger.soc_floor_breaches == 0
    assert math.isclose(ledger.energy_kwh(0), 46.75, abs_tol=1e-9)

    soc_after = ledger.consume(0, distance_m=50_000.0, dt_s=0.0, loaded=True)
    assert soc_after == 0.0
    assert ledger.energy_kwh(0) < 0.0
    assert ledger.soc_floor_breaches == 1
    assert 0 in ledger.floor_breach_agents()

    assert battery_spec_for_class('bogie_12t').capacity_kwh == 48.0
    assert battery_spec_for_class(None) == DEFAULT_BATTERY_SPEC


def _assert_zero_charger_overlaps(engine: RFMarsEngine, r3: R3Runtime | None = None) -> int:
    by_resource: dict[str, list[tuple[int, int]]] = {}
    for resource, entries in engine.calendar.bookings.items():
        if not str(resource).startswith('charger:'):
            continue
        by_resource.setdefault(str(resource), []).extend((int(s), int(e)) for s, e, _ in entries)
    if r3 is not None:
        for row in r3.lease_log():
            res = str(row['resource'])
            span = (int(row['start_s']), int(row['end_s']))
            bucket = by_resource.setdefault(res, [])
            if span not in bucket:
                bucket.append(span)
    total = 0
    for resource, spans in by_resource.items():
        ordered = sorted(spans)
        total += len(ordered)
        for idx in range(1, len(ordered)):
            prev_s, prev_e = ordered[idx - 1]
            cur_s, cur_e = ordered[idx]
            assert prev_e <= cur_s, f'Overlap on {resource}: {(prev_s, prev_e)} vs {(cur_s, cur_e)}'
    return total


def test_r3_calendar_booked_per_class_charging_zero_overlaps_and_zero_floor_breaches():
    horizon_s = 12 * 3600
    workload = make_workload(seed=2026, waves=6, wagons_per_wave=3, wave_period_s=6000)
    engine = RFMarsEngine(
        'railway03_slp',
        workload,
        RunConfig(fleet_size=12, horizon_s=horizon_s, seed=2026, record_trace=False),
        conflict_lock_mode='boundary',
        bay_capacity_mode='g4_parallel_bays',
        fleet_model='non_nested_5class',
        dispatch_chaining=True,
        admission_control_mode='escrow_gated',
        physical_feedback=True,
        kitting_mode='hybrid_kitting',
        process_topology_mode='nested_blocks',
        wms_inventory_mode='strict_causal',
        asrs_physical_dispatch=True,
    )
    cfg = R3Config(
        enabled=True,
        per_class_battery=True,
        enforce_battery_availability=True,
        book_charger_trips=True,
        initial_soc=0.35,
        charge_threshold_soc=0.36,
    )
    r3 = R3Runtime(cfg)
    r3.ensure(engine)

    step_s = 300
    for target in range(step_s, horizon_s + 1, step_s):
        engine.run(target)
        r3.advance(engine, step_s)

    proj = r3.projection(engine)['battery']
    assert proj['per_class_specs_active'] is True
    assert len(proj['canonical_railway_fleet']) >= 3
    assert proj['charger_trip_count'] > 0
    assert proj['charger_deadhead_m'] > 0.0
    assert proj['soc_floor_breaches'] == 0
    booked = _assert_zero_charger_overlaps(engine, r3)
    assert booked == proj['charger_trip_count']


def test_low_soc_mandatory_charging_never_deferred_and_zero_floor_breaches():
    horizon_s = 6 * 3600
    workload = make_workload(seed=7, waves=3, wagons_per_wave=3, wave_period_s=5400)
    engine = RFMarsEngine(
        'railway03_slp',
        workload,
        RunConfig(fleet_size=10, horizon_s=horizon_s, seed=7, record_trace=False),
        conflict_lock_mode='boundary',
        bay_capacity_mode='g4_parallel_bays',
        fleet_model='non_nested_5class',
    )
    cfg = R3Config(
        enabled=True,
        per_class_battery=True,
        enforce_battery_availability=True,
        book_charger_trips=True,
        initial_soc=0.26,
        charge_threshold_soc=0.45,
        deferral_signal=lambda _aid, _soc, _mand: True,
    )
    r3 = R3Runtime(cfg)
    r3.ensure(engine)

    step_s = 300
    for target in range(step_s, horizon_s + 1, step_s):
        engine.run(target)
        r3.advance(engine, step_s)

    proj = r3.projection(engine)['battery']
    assert proj['hard_reserve_enforcements'] > 0
    assert proj['charger_trip_count'] >= proj['hard_reserve_enforcements']
    assert proj['deferral_count'] > 0
    assert proj['soc_floor_breaches'] == 0
    _assert_zero_charger_overlaps(engine, r3)
