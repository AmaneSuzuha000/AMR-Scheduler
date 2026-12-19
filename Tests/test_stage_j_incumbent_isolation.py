"""Real-frontier isolation audit for the UOK H7 incumbent solve."""
from __future__ import annotations

import random
from copy import deepcopy

import numpy as np
import pytest

from amr_sched.algorithms.uok_rh import UokRhConfig
from amr_sched.rf_mars.kitting_dag import WagonSpec, Workload
from amr_sched.unified_runtime.physical_9part_runtime import (
    Physical9PartConfig,
    _Physical9PartDriver,
)
from amr_sched.unified_runtime.scenario_loader import load_scenario


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class _AuditStop(Exception):
    pass


def _driver() -> _Physical9PartDriver:
    return _Physical9PartDriver(
        load_scenario('Workshop-F-100v2'),
        Workload((WagonSpec(0, 0, 20, (40, 40, 30, 20), 20),)),
        Physical9PartConfig(
            timing_profile='F1_default', fleet_size=4, horizon_s=15000,
            physical_policy='uok_rh',
            uok_rh_config=UokRhConfig(
                deterministic_budget=True, max_evals=16, enable_bay_guidance=False,
            ),
        ),
    )


def _snapshot(engine) -> dict:
    # Deliberately enumerate authoritative and cache state instead of deepcopying
    # the engine or indiscriminately clearing caches.
    names = (
        '_unified_coord_metrics', '_unified_tx_stats', '_pending_tx_batch',
        '_v400_latencies_ms', '_uok_metrics', '_latency_metrics',
        'jobs', 'pending', 'agents', 'wagons', 'events', 'event_log',
        '_event_sequence', 'job_granted_s', '_job_deferrals', '_station_pins',
        '_online_station_assignments', '_path_steps_cache', '_tour_steps_cache',
        '_probe_cache', '_probe_epoch', '_servo_dock_cache', '_station_eta_cache',
        '_dual_price_field', '_unified_last_price_tick', '_traffic_counts',
        '_assignment_blocker', '_departure_generation', '_chained_start_nodes',
        '_material_held_wagons', '_asrs_dispatch_acks', '_rework_revealed',
    )
    result = {name: deepcopy(getattr(engine, name)) for name in names}
    result.update(
        mode=engine.unified_coord_mode,
        calendar=(
            deepcopy(engine.calendar.bookings),
            deepcopy(engine.calendar.follow_bookings), engine.calendar.epoch,
        ),
        calendar_caches=(
            deepcopy(engine.calendar._plan_cache),
            deepcopy(engine.calendar._range_cache),
            deepcopy(engine.calendar._can_depart_cache),
            deepcopy(engine.calendar._steps_prep_cache),
            deepcopy(engine.calendar._resources_cache),
        ),
        guard=deepcopy(engine.commitment_guard.audit),
        dispatch_audit=deepcopy(engine._dispatch_policy._audit),
        rolling_audit=deepcopy(engine._rolling_policy._audit),
        python_rng=random.getstate(),
        numpy_rng=np.random.get_state(),
    )
    return result


def _differences(before: dict, after: dict) -> list[str]:
    return [key for key in before if repr(before[key]) != repr(after[key])]


def _run_audit(*, twice: bool, inject_exception: bool) -> tuple[list[str], list[str], bool]:
    driver = _driver()
    engine = driver.engine
    incumbent = engine._h7_m0_bnb_incumbent
    if inject_exception:
        def broken(*args):
            raise RuntimeError('audit-injected')
        engine._unified_coord_dispatch = broken
    observed = {'first': [], 'second': [], 'same': False}

    def probe(*args):
        before = _snapshot(engine)
        if inject_exception:
            with pytest.raises(RuntimeError, match='audit-injected'):
                incumbent(*args)
            observed['first'] = _differences(before, _snapshot(engine))
            raise _AuditStop()
        one = incumbent(*args)
        observed['first'] = _differences(before, _snapshot(engine))
        if twice:
            two = incumbent(*args)
            observed['second'] = _differences(before, _snapshot(engine))
            observed['same'] = one == two
        raise _AuditStop()

    engine._h7_m0_bnb_incumbent = probe
    with pytest.raises(_AuditStop):
        engine._advance_to(20)
    return observed['first'], observed['second'], observed['same']


def test_real_frontier_normal_return_and_consecutive_calls_are_isolated() -> None:
    first, second, same = _run_audit(twice=True, inject_exception=False)
    require(not first, f'first H7 incumbent leaked fields: {first}')
    require(not second, f'second consecutive H7 incumbent leaked fields: {second}')
    require(same, 'two isolated H7 calls returned different incumbent requests')


def test_real_frontier_exception_restores_all_audited_state() -> None:
    first, _, _ = _run_audit(twice=False, inject_exception=True)
    require(not first, f'exceptional H7 incumbent leaked fields: {first}')


def test_extra_incumbent_call_does_not_change_next_real_dispatch_action() -> None:
    control = _driver()
    control.engine._advance_to(20)

    duplicated = _driver()
    engine = duplicated.engine
    incumbent = engine._h7_m0_bnb_incumbent
    returns = []

    def call_twice(*args):
        first = incumbent(*args)
        second = incumbent(*args)
        returns.append((first, second))
        return second

    engine._h7_m0_bnb_incumbent = call_twice
    engine._advance_to(20)
    require(returns and all(one == two for one, two in returns), 'duplicate call changed its own result')
    require(control.engine.event_log == engine.event_log, 'next real dispatch/event actions diverged')
    require(control.engine.research_kpis() == engine.research_kpis(), 'next real dispatch KPIs diverged')
    require(control.engine._uok_metrics == engine._uok_metrics, 'UOK metrics leaked across incumbent call')
    require(control.engine._unified_coord_metrics == engine._unified_coord_metrics,
            'coordination metrics leaked across incumbent call')
    require(control.engine._unified_tx_stats == engine._unified_tx_stats, 'tx stats leaked')
    require(control.engine.calendar.bookings == engine.calendar.bookings, 'reservations leaked')
    require(repr(control.engine.commitment_guard.audit) == repr(engine.commitment_guard.audit),
            'commitment state leaked')
