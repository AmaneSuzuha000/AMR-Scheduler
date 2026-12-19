"""Stage J order clocks: targets, censoring, denominators, and closure."""
from __future__ import annotations

import json

import pytest

from amr_sched.stage_j.clocks import (
    ClockWindow,
    OrderClockInput,
    compute_closure_end_s,
    compute_order_clocks,
    summarize_order_clocks,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def order(
    order_id: int | str = 'A',
    arrival: float = 0.0,
    disassembly: float | None = 0.0,
    assembly: float | None = 100.0,
    putaway: float | None = 200.0,
) -> OrderClockInput:
    return OrderClockInput(order_id, arrival, disassembly, assembly, putaway)


def test_process_and_horizon_boundaries_and_distinct_clocks() -> None:
    window = ClockWindow()
    at_target = compute_order_clocks(order(assembly=10800.0, putaway=None), window)
    beyond_target = compute_order_clocks(order(assembly=10800.0 + 1e-6, putaway=None), window)
    require(at_target.process_on_time and at_target.service_on_time, '10800 must be inclusive')
    require(not beyond_target.process_on_time, '10800+eps must miss process target')
    at_horizon = compute_order_clocks(order(assembly=86400.0, putaway=None), window)
    beyond_horizon = compute_order_clocks(order(assembly=86400.0 + 1e-6, putaway=None), window)
    require(at_horizon.assembled and at_horizon.process_s == 86400.0, '86400 must complete')
    require(not beyond_horizon.assembled, '86400+eps must not complete')
    require(beyond_horizon.process_s is None and beyond_horizon.service_s is None,
            'right censoring must not fabricate a duration')

    distinct = compute_order_clocks(
        order(arrival=100, disassembly=400, assembly=1900, putaway=None), window,
    )
    require((distinct.W, distinct.P, distinct.S) == (300.0, 1500.0, 1800.0),
            'W/P/S clock formulas differ from the contract')
    require(distinct.S == distinct.W + distinct.P, 'S must equal W+P')


def test_fixed_50_denominator_and_conditional_process_rate() -> None:
    rows = tuple(
        order(i, assembly=100.0 if i < 15 else (10801.0 if i < 49 else None), putaway=None)
        for i in range(50)
    )
    summary = summarize_order_clocks(rows, ClockWindow())
    require((summary.offered_orders, summary.N_A, summary.N_3) == (50, 49, 15),
            'fixed cohort counts are wrong')
    require(summary.completion_rate_fixed == 49 / 50, 'unfinished order left fixed denominator')
    require(summary.process_3h_rate_fixed == 15 / 50, 'fixed 3h denominator is not 50')
    require(summary.process_3h_rate_assembled == 15 / 49, 'conditional denominator is not N_A')
    require(summary.mean_process_s == (15 * 100.0 + 34 * 10801.0) / 49,
            'censored horizon contaminated completed durations')


def test_putaway_unobserved_differs_from_observed_incomplete() -> None:
    rows = (order('done', putaway=250.0), order('open', putaway=None))
    unobserved = summarize_order_clocks(rows, ClockWindow(putaway_observed=False))
    observed = summarize_order_clocks(rows, ClockWindow(putaway_observed=True))
    require(unobserved.N_F is None and unobserved.putaway_rate_fixed is None,
            'unobserved putaway must be None')
    require(observed.N_F == 1 and observed.putaway_rate_fixed == 0.5,
            'observed incomplete putaway must count zero for that order')
    require(observed.putaway_rate_assembled == 0.5, 'assembled conditional putaway rate wrong')
    incomplete_only = summarize_order_clocks((order('open', putaway=None),),
                                             ClockWindow(putaway_observed=True))
    require(incomplete_only.N_F == 0, 'observed but incomplete cohort must have N_F=0')


def test_future_events_do_not_enter_current_counts_and_json_is_deterministic() -> None:
    rows = (
        order('now', assembly=100.0, putaway=None),
        order('future-completion', assembly=86400.0 + 1e-6, putaway=None),
        order('future-arrival', arrival=86401.0, disassembly=None, assembly=None, putaway=None),
    )
    window = ClockWindow()
    first = summarize_order_clocks(rows, window)
    second = summarize_order_clocks(tuple(reversed(rows)), window)
    require(first.offered_orders == 2 and first.N_A == 1, 'future events entered current counts')
    require(first.to_json() == second.to_json(), 'JSON depends on input order')
    require(json.loads(first.to_json())['N_A'] == 1, 'summary is not JSON serializable')
    empty = summarize_order_clocks((), window)
    require(empty.offered_orders == 0 and empty.completion_rate_fixed is None,
            'empty denominator must be None')


def test_closure_uses_last_putaway_82777_83084_counterexample() -> None:
    window = ClockWindow(putaway_observed=True)
    closed = (order('A', assembly=82777.0, putaway=83084.0),)
    require(compute_closure_end_s(closed, window) == 83084.0,
            'closure incorrectly stopped at legacy assembly end')
    require(compute_closure_end_s((order('A', assembly=82777.0, putaway=None),), window) == 86400.0,
            'missing receipt must leave closure at horizon')
    require(compute_closure_end_s(closed, ClockWindow(putaway_observed=False)) == 86400.0,
            'unobserved putaway cannot close')
    require(compute_closure_end_s((), window) == 0.0, 'empty closure must be zero')
    future = closed + (order('B', arrival=90000.0, disassembly=None, assembly=None, putaway=None),)
    require(compute_closure_end_s(future, window) == 86400.0,
            'future exogenous order cannot be silently dropped from closure')


def test_structural_validation_raises_even_under_optimized_python() -> None:
    with pytest.raises(ValueError, match='duplicate order_id'):
        summarize_order_clocks((order('A'), order('A')), ClockWindow())
    for bad in (float('nan'), float('inf'), float('-inf')):
        with pytest.raises(ValueError, match='finite'):
            order('bad', arrival=bad)
    with pytest.raises(ValueError, match='precedes'):
        order('reverse', arrival=10.0, disassembly=9.0, assembly=20.0)
    with pytest.raises(ValueError, match='assembly requires disassembly'):
        order('no-disassembly', disassembly=None, assembly=20.0, putaway=None)
    with pytest.raises(ValueError, match='putaway requires assembly'):
        order('no-assembly', disassembly=0.0, assembly=None, putaway=20.0)
    for kwargs in ({'horizon_s': 0.0}, {'horizon_s': float('nan')}, {'process_limit_s': -1.0}):
        with pytest.raises(ValueError):
            ClockWindow(**kwargs)
