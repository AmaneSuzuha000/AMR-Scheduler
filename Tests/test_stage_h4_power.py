"""H4 raw-battery provenance, fail-closed acceptance, and recovery diagnostics."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from math import isclose

import pytest

from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.rf_mars.workshop_v2_100agv import workshop_100v2_charger_resources
from amr_sched.unified_runtime.battery_charging import BatterySpec
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _battery_acceptance,
    run_9part_physical_simulation,
)
from amr_sched.unified_runtime.r3_runtime import R3Config, R3Runtime
from amr_sched.unified_runtime.scenario_loader import load_scenario
from tools.benchmark_stage_h4_9part_pareto import _validate_physical_report


def require(condition: bool, message: str) -> None:
    """Keep every check active under ``python -O``."""
    if not condition:
        raise AssertionError(message)


@dataclass(frozen=True)
class _Arc:
    resource: str
    length_m: float


@dataclass(frozen=True)
class _Step:
    resource: str


@dataclass
class _Job:
    id: int = 41
    leg_key: str = "W00000:test-leg"
    phase: str = "outbound"
    origin: str = "origin"
    destination: str = "destination"
    released_s: float = 0.0
    due_s: float = 10_800.0
    picked_s: float | None = None
    delivered_s: float | None = None
    wagon: object = None


@dataclass
class _Agent:
    id: int
    resource: str = "lane:a"
    index: int = 0
    steps: tuple = (_Step("lane:a"),)
    job: object = field(default_factory=_Job)


@dataclass
class _Topology:
    arcs: tuple = (_Arc("lane:a", 20.0),)
    resources: dict = field(default_factory=lambda: {"lane:a": 1, "parking:a": 1})


@dataclass
class _Calendar:
    bookings: dict = field(default_factory=dict)


@dataclass
class _Engine:
    agents: list
    now: float = 0.0
    idle: set = field(default_factory=set)
    topology: _Topology = field(default_factory=_Topology)
    calendar: _Calendar = field(default_factory=_Calendar)
    _fleet_unavailable: set = field(default_factory=set)
    _frozen_carrier_steps: dict = field(default_factory=dict)


def _spec(**overrides) -> BatterySpec:
    values = {
        "capacity_kwh": 1.0,
        "drain_kwh_per_m": 0.001,
        "idle_drain_kw": 0.0,
        "charge_kw": 1.0,
        "reserve_soc": 0.20,
        "target_soc": 0.90,
    }
    values.update(overrides)
    return BatterySpec(**values)


def _runtime(engine: _Engine, *, initial_soc: float = 0.80, enabled: bool = True) -> R3Runtime:
    runtime = R3Runtime(R3Config(
        enabled=True,
        spec=_spec(),
        initial_soc=initial_soc,
        charger_resources=("parking:a",),
        h4_energy_audit=enabled,
    ))
    runtime.ensure(engine)
    return runtime


def _advance(runtime: R3Runtime, engine: _Engine, end_s: float) -> None:
    elapsed = end_s - engine.now
    engine.now = end_s
    runtime.advance(engine, elapsed)


def _audit(runtime: R3Runtime, engine: _Engine) -> dict:
    return runtime.battery_projection(engine)["h4_energy_audit"]


def test_disabled_absent_and_unadvanced_never_pass() -> None:
    agent = _Agent(0)
    engine = _Engine([agent])
    disabled = _runtime(engine, enabled=False)
    _advance(disabled, engine, 10.0)
    row = _audit(disabled, engine)
    require(row["enabled"] is False, "disabled audit reported enabled")
    require(row["accepted"] is False, "disabled audit certified")
    require(row["raw_reserve_breach_count"] is None, "disabled audit invented a raw count")
    require(row["trace_unavailable_reason"], "disabled audit lacks an unavailable reason")
    absent = _battery_acceptance(None)
    require(absent["accepted"] is False, "absent battery evidence certified")
    require(absent["reason"], "absent battery evidence lacks a reason")

    engine = _Engine([_Agent(0)])
    incomplete = _runtime(engine)
    row = _audit(incomplete, engine)
    require(row["accepted"] is False, "initial state alone certified a run")
    require(row["trace_complete"] is False, "missing clock trace reported complete")
    require("no engine clock advance" in row["trace_unavailable_reason"], "wrong incompleteness reason")


def test_normal_trace_has_initial_coverage_minima_and_stable_hash() -> None:
    engine = _Engine([_Agent(0)])
    runtime = _runtime(engine)
    _advance(runtime, engine, 10.0)
    first = _audit(runtime, engine)
    second = _audit(runtime, engine)
    require(first["accepted"] is True, f"normal trace rejected: {first['acceptance_rejected_reason']}")
    require(first["trace_complete"] is True, "normal trace incomplete")
    require(first["coverage"]["initial_state_count"] == 1, "initial fleet state not covered")
    require(first["event_count"] == first["ledger_event_count"] == 2, "ledger event lost")
    require(first["debit_event_count"] == 0, "zero-idle fixture invented a debit")
    require(first["per_agent"]["0"]["minimum_raw_energy_kwh"] == 0.8, "initial minimum omitted")
    require(first["trace_sha256"] == second["trace_sha256"], "projection changed the trace hash")
    json.dumps(first, allow_nan=False, sort_keys=True)

    engine.now = 11.0
    stale = _audit(runtime, engine)
    require(stale["accepted"] is False, "trace ending before engine time certified")
    require(stale["continuity"]["clock_error_count"] == 0, "prior contiguous ticks were erased")
    require(stale["trace_unavailable_reason"], "stale trace lacks a reason")


def test_forced_crossing_then_recovery_never_certifies_and_keeps_first_context() -> None:
    agent = _Agent(0)
    engine = _Engine([agent])
    runtime = _runtime(engine, initial_soc=0.21)
    _advance(runtime, engine, 1.0)
    runtime.record_completed_step(agent, agent.steps[0], engine=engine)
    require(isclose(runtime.ledger.energy_kwh(0), 0.19, abs_tol=1e-12), "forced crossing did not occur")

    agent.resource = "parking:a"
    agent.job = None
    engine.idle.add(0)
    _advance(runtime, engine, 361.0)
    require(runtime.ledger.energy_kwh(0) > 0.20, "fixture did not recover above reserve")
    row = _audit(runtime, engine)
    require(row["trace_complete"] is True, f"valid forced trace was called incomplete: {row['trace_unavailable_reason']}")
    require(row["accepted"] is False, "recharge erased a prior reserve breach")
    require(row["raw_reserve_breach_count"] >= 1, "raw reserve breach not counted")
    require(row["reserve_crossing_count"] == 1, "reserve crossing count differs")
    require(row["debit_event_count"] == 1, "not all debit transitions counted")
    require(row["recovery_event_count"] == 1, "not all recovery transitions counted")
    vehicle = row["per_agent"]["0"]
    require(isclose(vehicle["minimum_raw_energy_kwh"], 0.19, abs_tol=1e-12), "raw minimum clipped or lost")
    require(vehicle["final_raw_energy_kwh"] > vehicle["minimum_raw_energy_kwh"], "recovery not visible")

    first = row["first_crossing"]
    require(first["time_s"] == 1.0 and first["vehicle_id"] == 0, "first crossing identity/time lost")
    require(first["job_id"] == 41, "crossing job identity lost")
    require(first["commitment"]["leg_key"] == "W00000:test-leg", "job commitment lost")
    require(first["commitment"]["destination"] == "destination", "committed endpoint lost")
    require(isclose(first["expected_draw_kwh"], 0.02, abs_tol=1e-12), "expected draw missing")
    require(isclose(first["actual_draw_kwh"], 0.02, abs_tol=1e-12), "actual draw missing")
    berth = first["charger_status"]["berths"][0]
    require(berth["physical_occupancy"] == 0 and berth["available"] is True, "charger availability missing")
    require(first["agent_availability"]["fleet_unavailable"] is False, "agent availability missing")
    json.dumps(row, allow_nan=False, sort_keys=True)


def test_initial_below_reserve_remains_sticky_after_charge() -> None:
    agent = _Agent(0, resource="parking:a")
    engine = _Engine([agent], idle={0})
    runtime = _runtime(engine, initial_soc=0.10)
    _advance(runtime, engine, 360.0)
    row = _audit(runtime, engine)
    require(row["trace_complete"] is True, "initial-low trace unexpectedly incomplete")
    require(row["accepted"] is False, "initial reserve breach certified after charging")
    require(row["first_crossing"]["crossing_type"] == "initial_below_reserve", "initial breach not diagnosed")
    require(row["first_crossing"]["job_unavailable_reason"] is None, "initial job context missing")


def test_same_time_crossings_use_vehicle_id_tie_break() -> None:
    agents = [_Agent(1), _Agent(0)]
    engine = _Engine(agents)
    runtime = _runtime(engine, initial_soc=0.21)
    _advance(runtime, engine, 1.0)
    for agent in agents:
        runtime.record_completed_step(agent, agent.steps[0], engine=engine)
    row = _audit(runtime, engine)
    require(row["reserve_crossing_count"] == 2, "simultaneous crossings were dropped")
    require(row["first_crossing"]["vehicle_id"] == 0, "same-time tie did not use vehicle id")
    require(row["accepted"] is False, "simultaneous breaches certified")


def test_missing_late_initial_and_raw_discontinuity_fail_closed() -> None:
    engine = _Engine([_Agent(0)])
    runtime = _runtime(engine)
    _advance(runtime, engine, 10.0)
    late = _Agent(1)
    engine.agents.append(late)
    runtime.ensure(engine)
    row = _audit(runtime, engine)
    require(row["accepted"] is False, "late initial state certified")
    require(row["coverage"]["late_initial_agents"] == [1], "late initial coverage not identified")
    require(row["first_integrity_error"]["code"] == "late_initial_state", "late initial diagnostic lost")

    engine = _Engine([_Agent(0)])
    runtime = _runtime(engine)
    runtime.ledger.state(0).soc = 0.5
    _advance(runtime, engine, 10.0)
    row = _audit(runtime, engine)
    require(row["accepted"] is False, "raw-energy discontinuity certified")
    require(row["continuity"]["raw_energy_error_count"] == 1, "raw discontinuity not counted")
    require(row["first_integrity_error"]["code"] == "raw_energy_discontinuity", "wrong integrity diagnostic")


def test_nonfinite_transition_is_json_finite_and_rejected() -> None:
    engine = _Engine([_Agent(0)])
    runtime = R3Runtime(R3Config(
        enabled=True,
        spec=_spec(drain_kwh_per_m=1e308),
        charger_resources=("parking:a",),
        h4_energy_audit=True,
    ))
    runtime.ensure(engine)
    runtime.ledger.consume(0, distance_m=1e308, dt_s=0.0)
    row = _audit(runtime, engine)
    require(row["accepted"] is False, "non-finite energy certified")
    require(row["integrity_error_count"] >= 1, "non-finite energy was silently dropped")
    json.dumps(row, allow_nan=False, sort_keys=True)


@pytest.fixture(scope="module")
def tiny_h4_report():
    scenario = load_scenario("Workshop-F-100v2")
    chargers = workshop_100v2_charger_resources(scenario)
    return run_9part_physical_simulation(
        scenario,
        Workload((WagonSpec(0, 0, 600, (1600, 1350, 1050, 750), 720),)),
        Physical9PartConfig(
            fleet_size=20,
            horizon_s=14_400,
            enable_r3_charging=True,
            r3_config=R3Config(
                enabled=True,
                charger_resources=chargers,
                book_charger_trips=True,
                enforce_battery_availability=True,
                h4_energy_audit=True,
            ),
        ),
    )


def test_actual_tiny_h4_r3_trace_and_separate_acceptance(tiny_h4_report) -> None:
    report = tiny_h4_report
    require(report.wagons_completed == 1, "tiny real H4 wagon did not close")
    require(report.verified_agv_legs_count == 18, "tiny real H4 receipts incomplete")
    require(report.battery_acceptance["accepted"] is True, report.battery_acceptance["reason"])
    require(report.battery_acceptance["enabled"] is True, "H4 audit was not opted in")
    audit = report.battery_summary["h4_energy_audit"]
    require(audit["trace_complete"] is True, audit["trace_unavailable_reason"])
    require(audit["coverage"]["initial_state_count"] == 20, "real fleet initial coverage differs")
    require(audit["event_count"] == audit["ledger_event_count"], "real ledger events dropped")
    require(audit["debit_event_count"] > 0, "real H4 fixture has no observed debit")
    require(audit["raw_reserve_breach_count"] == 0, "real H4 fixture breached raw reserve")
    require(audit["observed_through_s"] == report.observed_end_s, "trace cutoff differs from physical cutoff")
    require(all(
        row["minimum_raw_energy_kwh"] >= row["reserve_energy_kwh"]
        for row in audit["per_agent"].values()
    ), "per-agent raw minimum contradicts zero breaches")
    require(report.battery_acceptance["trace_sha256"] == audit["trace_sha256"], "acceptance hash differs")
    json.dumps(report.to_dict(), allow_nan=False, sort_keys=True)
    _validate_physical_report(report, "single_part")


def test_benchmark_rejects_invalid_battery_even_with_valid_physical_receipts(tiny_h4_report) -> None:
    bad = copy.deepcopy(tiny_h4_report)
    bad.battery_acceptance["accepted"] = False
    bad.battery_acceptance["reason"] = "test-only forced battery rejection"
    with pytest.raises(RuntimeError, match="Battery acceptance failed"):
        _validate_physical_report(bad, "single_part")
