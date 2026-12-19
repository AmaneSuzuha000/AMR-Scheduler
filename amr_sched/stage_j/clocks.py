"""Order-grain Stage J clocks with explicit censoring and closure semantics.

The functions in this module are pure.  They consume detached event values and
never derive an unfinished order's duration from the observation horizon.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from math import fsum, isfinite
from typing import Any

CLOCK_DEFINITION = 'stage_j_order_clocks_v1_P_Cass-Sdis_S_Cass-Aarr_F_Cput-Aarr'


def _finite_time(name: str, value: float | None, *, required: bool = False) -> float | None:
    if value is None:
        if required:
            raise ValueError(f'{name} is required')
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{name} must be a finite number or None') from exc
    if not isfinite(result):
        raise ValueError(f'{name} must be finite')
    if result < 0.0:
        raise ValueError(f'{name} must be nonnegative')
    return result


def _order_key(order_id: int | str) -> tuple[str, str]:
    return type(order_id).__name__, str(order_id)


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False)


@dataclass(frozen=True, slots=True)
class OrderClockInput:
    """Detached events for one exogenous order; unfinished endpoints are None."""

    order_id: int | str
    external_arrival_s: float
    disassembly_start_s: float | None = None
    assembly_completed_s: float | None = None
    putaway_receipt_s: float | None = None

    def __post_init__(self) -> None:
        if isinstance(self.order_id, bool) or not isinstance(self.order_id, (int, str)):
            raise ValueError('order_id must be an integer or string')
        if isinstance(self.order_id, str) and not self.order_id:
            raise ValueError('order_id must not be empty')
        arrival = _finite_time('external_arrival_s', self.external_arrival_s, required=True)
        disassembly = _finite_time('disassembly_start_s', self.disassembly_start_s)
        assembly = _finite_time('assembly_completed_s', self.assembly_completed_s)
        putaway = _finite_time('putaway_receipt_s', self.putaway_receipt_s)
        if assembly is not None and disassembly is None:
            raise ValueError(f'order {self.order_id!r}: assembly requires disassembly_start_s')
        if putaway is not None and assembly is None:
            raise ValueError(f'order {self.order_id!r}: putaway requires assembly_completed_s')
        events = (
            ('disassembly_start_s', disassembly),
            ('assembly_completed_s', assembly),
            ('putaway_receipt_s', putaway),
        )
        previous_name, previous = 'external_arrival_s', arrival
        for name, value in events:
            if value is not None and value < previous:
                raise ValueError(
                    f'order {self.order_id!r}: {name} precedes {previous_name}'
                )
            if value is not None:
                previous_name, previous = name, value
        object.__setattr__(self, 'external_arrival_s', arrival)
        object.__setattr__(self, 'disassembly_start_s', disassembly)
        object.__setattr__(self, 'assembly_completed_s', assembly)
        object.__setattr__(self, 'putaway_receipt_s', putaway)

    @classmethod
    def from_wagon_record(cls, record: dict[str, Any]) -> OrderClockInput:
        """Map the actual Physical9Part ``wagon_records`` fields without mutation."""
        return cls(
            order_id=record['wagon_id'],
            external_arrival_s=record['external_arrival_s'],
            disassembly_start_s=record.get('disassembly_start_s'),
            assembly_completed_s=record.get('assembly_completed_s'),
            putaway_receipt_s=record.get('putaway_receipt_s'),
        )

    def as_record(self) -> dict[str, Any]:
        return {
            'order_id': self.order_id,
            'external_arrival_s': self.external_arrival_s,
            'disassembly_start_s': self.disassembly_start_s,
            'assembly_completed_s': self.assembly_completed_s,
            'putaway_receipt_s': self.putaway_receipt_s,
        }

    def to_json(self) -> str:
        return _json(self.as_record())


@dataclass(frozen=True, slots=True)
class ClockWindow:
    """Observation window and the common three-hour process/service target."""

    horizon_s: float = 86400.0
    process_limit_s: float = 10800.0
    putaway_observed: bool = False

    def __post_init__(self) -> None:
        horizon = _finite_time('horizon_s', self.horizon_s, required=True)
        process_limit = _finite_time('process_limit_s', self.process_limit_s, required=True)
        if horizon <= 0.0:
            raise ValueError('horizon_s must be positive')
        if type(self.putaway_observed) is not bool:
            raise ValueError('putaway_observed must be bool')
        object.__setattr__(self, 'horizon_s', horizon)
        object.__setattr__(self, 'process_limit_s', process_limit)


@dataclass(frozen=True, slots=True)
class OrderClockResult:
    """Current-window clock values; None means not observed, never censored time."""

    order_id: int | str
    arrived: bool
    disassembly_started: bool
    assembled: bool
    putaway_completed: bool
    process_s: float | None
    service_s: float | None
    putaway_s: float | None
    wait_s: float | None
    process_on_time: bool
    service_on_time: bool

    @property
    def P(self) -> float | None:  # noqa: N802 - mathematical contract spelling
        return self.process_s

    @property
    def S(self) -> float | None:  # noqa: N802 - mathematical contract spelling
        return self.service_s

    @property
    def F(self) -> float | None:  # noqa: N802 - mathematical contract spelling
        return self.putaway_s

    @property
    def W(self) -> float | None:  # noqa: N802 - mathematical contract spelling
        return self.wait_s

    def as_record(self) -> dict[str, Any]:
        return {
            'order_id': self.order_id,
            'arrived': self.arrived,
            'disassembly_started': self.disassembly_started,
            'assembled': self.assembled,
            'putaway_completed': self.putaway_completed,
            'process_s': self.process_s,
            'service_s': self.service_s,
            'putaway_s': self.putaway_s,
            'wait_s': self.wait_s,
            'P_s': self.process_s,
            'S_s': self.service_s,
            'F_s': self.putaway_s,
            'W_s': self.wait_s,
            'process_on_time': self.process_on_time,
            'service_on_time': self.service_on_time,
        }

    def to_json(self) -> str:
        return _json(self.as_record())


def compute_order_clocks(order: OrderClockInput, window: ClockWindow) -> OrderClockResult:
    """Compute one order's clocks, excluding every event beyond the horizon."""
    if not isinstance(order, OrderClockInput):
        raise TypeError('order must be an OrderClockInput')
    if not isinstance(window, ClockWindow):
        raise TypeError('window must be a ClockWindow')
    horizon = window.horizon_s
    arrival = order.external_arrival_s
    arrived = arrival <= horizon
    started = (
        arrived and order.disassembly_start_s is not None
        and order.disassembly_start_s <= horizon
    )
    assembled = (
        arrived and order.assembly_completed_s is not None
        and order.assembly_completed_s <= horizon
    )
    putaway_completed = (
        window.putaway_observed and assembled and order.putaway_receipt_s is not None
        and order.putaway_receipt_s <= horizon
    )
    process = (
        order.assembly_completed_s - order.disassembly_start_s if assembled else None
    )
    service = order.assembly_completed_s - arrival if assembled else None
    putaway = order.putaway_receipt_s - arrival if putaway_completed else None
    wait = order.disassembly_start_s - arrival if started else None
    process_on_time = bool(assembled and process <= window.process_limit_s)
    service_on_time = bool(assembled and service <= window.process_limit_s)
    return OrderClockResult(
        order_id=order.order_id,
        arrived=arrived,
        disassembly_started=started,
        assembled=assembled,
        putaway_completed=putaway_completed,
        process_s=process,
        service_s=service,
        putaway_s=putaway,
        wait_s=wait,
        process_on_time=process_on_time,
        service_on_time=service_on_time,
    )


@dataclass(frozen=True, slots=True)
class ClockSummary:
    """Fixed-denominator counts plus explicitly conditional service metrics."""

    horizon_s: float
    process_limit_s: float
    putaway_observed: bool
    offered_orders: int
    N_A: int
    N_3: int
    N_S: int
    N_F: int | None
    completion_rate_fixed: float | None
    process_3h_rate_fixed: float | None
    service_3h_rate_fixed: float | None
    putaway_rate_fixed: float | None
    process_3h_rate_assembled: float | None
    service_3h_rate_assembled: float | None
    putaway_rate_assembled: float | None
    mean_process_s: float | None
    mean_service_s: float | None
    mean_putaway_s: float | None
    mean_wait_s: float | None
    orders: tuple[OrderClockResult, ...] = ()
    clock_definition: str = CLOCK_DEFINITION

    @property
    def fixed_denominator(self) -> int:
        return self.offered_orders

    @property
    def N_total(self) -> int:  # noqa: N802 - mathematical contract spelling
        return self.offered_orders

    def as_record(self) -> dict[str, Any]:
        return {
            'clock_definition': self.clock_definition,
            'horizon_s': self.horizon_s,
            'process_limit_s': self.process_limit_s,
            'putaway_observed': self.putaway_observed,
            'offered_orders': self.offered_orders,
            'fixed_denominator': self.offered_orders,
            'N_A': self.N_A,
            'N_3': self.N_3,
            'N_S': self.N_S,
            'N_F': self.N_F,
            'completion_rate_fixed': self.completion_rate_fixed,
            'process_3h_rate_fixed': self.process_3h_rate_fixed,
            'service_3h_rate_fixed': self.service_3h_rate_fixed,
            'putaway_rate_fixed': self.putaway_rate_fixed,
            'process_3h_rate_assembled': self.process_3h_rate_assembled,
            'service_3h_rate_assembled': self.service_3h_rate_assembled,
            'putaway_rate_assembled': self.putaway_rate_assembled,
            'mean_process_s': self.mean_process_s,
            'mean_service_s': self.mean_service_s,
            'mean_putaway_s': self.mean_putaway_s,
            'mean_wait_s': self.mean_wait_s,
            'orders': [row.as_record() for row in self.orders],
        }

    def to_json(self) -> str:
        return _json(self.as_record())


def _mean(values: list[float]) -> float | None:
    return fsum(values) / len(values) if values else None


def _ratio(numerator: int | None, denominator: int) -> float | None:
    if numerator is None or denominator == 0:
        return None
    return numerator / denominator


def summarize_order_clocks(
    orders: tuple[OrderClockInput, ...], window: ClockWindow
) -> ClockSummary:
    """Summarize all currently arrived orders without dropping right censoring."""
    if not isinstance(window, ClockWindow):
        raise TypeError('window must be a ClockWindow')
    rows = tuple(orders)
    if any(not isinstance(order, OrderClockInput) for order in rows):
        raise TypeError('orders must contain OrderClockInput records')
    ids = [order.order_id for order in rows]
    if len(set(ids)) != len(ids):
        raise ValueError('duplicate order_id in clock orders')
    results = tuple(sorted(
        (compute_order_clocks(order, window) for order in rows),
        key=lambda row: _order_key(row.order_id),
    ))
    current = tuple(row for row in results if row.arrived)
    assembled = tuple(row for row in current if row.assembled)
    denominator = len(current)
    n_a = len(assembled)
    n_3 = sum(row.process_on_time for row in assembled)
    n_s = sum(row.service_on_time for row in assembled)
    n_f = (
        sum(row.putaway_completed for row in assembled)
        if window.putaway_observed else None
    )
    return ClockSummary(
        horizon_s=window.horizon_s,
        process_limit_s=window.process_limit_s,
        putaway_observed=window.putaway_observed,
        offered_orders=denominator,
        N_A=n_a,
        N_3=n_3,
        N_S=n_s,
        N_F=n_f,
        completion_rate_fixed=_ratio(n_a, denominator),
        process_3h_rate_fixed=_ratio(n_3, denominator),
        service_3h_rate_fixed=_ratio(n_s, denominator),
        putaway_rate_fixed=_ratio(n_f, denominator),
        process_3h_rate_assembled=_ratio(n_3, n_a),
        service_3h_rate_assembled=_ratio(n_s, n_a),
        putaway_rate_assembled=_ratio(n_f, n_a),
        mean_process_s=_mean([row.process_s for row in assembled if row.process_s is not None]),
        mean_service_s=_mean([row.service_s for row in assembled if row.service_s is not None]),
        mean_putaway_s=_mean([
            row.putaway_s for row in assembled if row.putaway_s is not None
        ]),
        mean_wait_s=_mean([row.wait_s for row in current if row.wait_s is not None]),
        orders=results,
    )


def compute_closure_end_s(orders: tuple[OrderClockInput, ...], window: ClockWindow) -> float:
    """Return assembly/putaway closure, or the horizon for an open cohort."""
    summary = summarize_order_clocks(orders, window)
    if not orders:
        return 0.0
    current = tuple(row for row in summary.orders if row.arrived)
    if len(current) != len(summary.orders) or not current or not window.putaway_observed:
        return window.horizon_s
    if any(not row.assembled or not row.putaway_completed for row in current):
        return window.horizon_s
    by_id = {order.order_id: order for order in orders}
    endpoints = [
        max(by_id[row.order_id].assembly_completed_s, by_id[row.order_id].putaway_receipt_s)
        for row in current
    ]
    return min(window.horizon_s, max(0.0, max(endpoints)))


__all__ = [
    'CLOCK_DEFINITION',
    'ClockSummary',
    'ClockWindow',
    'OrderClockInput',
    'OrderClockResult',
    'compute_closure_end_s',
    'compute_order_clocks',
    'summarize_order_clocks',
]
