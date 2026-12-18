"""R3 激活层：把 v3.2 的四个抽象模块接到实时运行时与只读投影上。

四个能力各自的归属：

* **电量与机会充电**（``battery_charging``）：每一步按**实际车道里程**扣电、在驻车
  位待机时充电，并给出确定性的充电指令；可选地把耗尽车辆从可用车队中摘除。
* **时间-占用契约**（``occupancy_contract``）：把引擎日历里的真实租约折算成
  ``TimeOccupancyContract``，提供稳定摘要与冲突对，用于跨系统比对。
* **可切换时序先序图**（``wink_tpg``）：按调用方给出的任务与先序边给出确定的
  派工顺序；有环时显式拒绝而不是静默降级。
* **只读集成网关**（``integration``）：批量收集 MES/WMS 快照，单个失败不影响其它。

设计约束（与 v3.0.0/v3.1.0 的发版契约一致）：

* 默认关闭：``R3Config.enabled`` 为 ``False`` 时本模块不读取也不修改引擎状态。
* **不进入实时线缆帧**：投影只经修订钉定的 HTTP 端点提供，``snapshot()`` 形状不变，
  因此 55,000 B 的 WS 预算与 flag 关闭时的逐字节等价性都不受影响。
* 纯标准库、无全局状态；同一输入序列必然给出同一输出（无随机、无墙钟依赖）。

术语说明：``charger`` 指充电位。默认把资源名里含 ``charg`` 或 ``parking`` 的驻车
位当作可充电待车位；生产环境应显式传入 ``charger_resources`` 覆盖这一假设。
"""
from __future__ import annotations

import math
from bisect import insort
from dataclasses import dataclass, field, replace
from hashlib import sha256
from json import dumps
from math import isfinite
from typing import Any, Iterable, Mapping

from ..algorithms.wink_tpg import (
    MODE_DISABLED,
    MODE_ENABLED,
    MODE_SWITCHABLE,
    TpgTask,
    WinkTPG,
)
from .battery_charging import (
    BatteryChargingMonitor,
    BatteryLedger,
    BatterySpec,
    ChargeDirective,
    H4EnergyAudit,
    OpportunityChargingPolicy,
    battery_spec_for_class,
)
from .fleet_taxonomy import FleetTaxonomy, railway_profile_of
from .occupancy_contract import TimeOccupancyContract, conflicting_pairs

__all__ = [
    'DEFAULT_CHARGER_TOKENS',
    'INTERNAL_RESOURCE_PREFIXES',
    'R3Config',
    'R3Runtime',
    'lane_lengths',
]

#: 资源名包含这些小写片段即视为可充电待车位（无显式清单时的默认口径）。
DEFAULT_CHARGER_TOKENS = ('charg', 'parking')

#: 引擎日历里的内部命名空间：表示约束/门控，不是物理占用，不进入占用契约。
INTERNAL_RESOURCE_PREFIXES = ('conflict:', 'group:', 'opposing:', 'follow_gate:')

_TPG_MODES = (MODE_DISABLED, MODE_ENABLED, MODE_SWITCHABLE)

#: Resource prefix of an exclusive booked charger-bay lease.  Deliberately a
#: dedicated namespace: it can never collide with the engine's own
#: ``lane:``/``node:``/``conflict:``/``follow_gate:`` leases.
CHARGER_BOOKING_PREFIX = 'charger:'

#: Minimum / maximum length of one booked charge session (seconds).  Short
#: top-up sessions keep bays circulating; long ones are re-booked on expiry.
MIN_CHARGE_SESSION_S = 60
MAX_CHARGE_SESSION_S = 1800

#: Floor of the proactive return margin (SoC units).  It covers the deadhead
#: approach plus one idle tick, and never lets the threshold collapse to the
#: raw reserve: a vehicle must turn back *before* it touches ``reserve_soc``.
MIN_TRIP_SOC_MARGIN = 0.02

_SECONDS_PER_HOUR = 3600.0
_EPS = 1e-9


def lane_lengths(topology: Any) -> dict[str, float]:
    """从拓扑的静态弧表建立 ``资源名 -> 长度(米)`` 查表。

    同一资源若出现在多条弧里取**最大**长度（确定性，且不会低估里程）。缺少
    ``arcs`` 属性时返回空表，此时里程统计退化为 0（不猜测）。
    """
    table: dict[str, float] = {}
    for arc in getattr(topology, 'arcs', ()) or ():
        resource = getattr(arc, 'resource', None)
        length = getattr(arc, 'length_m', None)
        if not isinstance(resource, str) or not resource:
            continue
        try:
            value = float(length)
        except (TypeError, ValueError):
            continue
        if value <= 0.0 or not isfinite(value):
            continue
        table[resource] = max(table.get(resource, 0.0), value)
    return table


def _is_loaded(agent: Any) -> bool:
    """True while the carrier hauls a component (loaded drain applies)."""
    return getattr(agent, 'job', None) is not None


def _idle_seconds(agent: Any, now_s: int) -> float | None:
    """Read a carrier's idle age; ``None`` when the field is not declared."""
    explicit = getattr(agent, 'idle_s', None)
    if isinstance(explicit, (int, float)) and not isinstance(explicit, bool):
        return max(0.0, float(explicit))
    since = getattr(agent, 'waiting_since', None)
    if isinstance(since, (int, float)) and not isinstance(since, bool):
        return max(0.0, float(now_s) - float(since))
    return None


@dataclass(frozen=True)
class R3Config:
    """R3 激活层的开关与口径；全部字段都有安全默认值。"""

    enabled: bool = False
    battery: bool = True
    enforce_battery_availability: bool = False
    occupancy: bool = True
    charging: bool = True
    fleet: bool = True
    tpg_mode: str = MODE_DISABLED
    spec: BatterySpec = field(
        default_factory=lambda: BatterySpec(
            capacity_kwh=12.0,
            drain_kwh_per_m=0.00035,
            idle_drain_kw=0.08,
            charge_kw=6.0,
            reserve_soc=0.15,
            target_soc=0.90,
        )
    )
    initial_soc: float = 1.0
    charger_tokens: tuple[str, ...] = DEFAULT_CHARGER_TOKENS
    charger_resources: tuple[str, ...] = ()
    charge_threshold_soc: float = 0.25
    charge_target_soc: float = 0.90
    min_idle_s: int = 30
    max_claims: int = 400
    max_conflicts: int = 16
    max_charge_records: int = 64
    max_fleet_rows: int = 400
    fleet_classes: Mapping[str, Any] | None = None
    # ---- W2 opt-in fields (all default off, so every existing R3Config call
    # ---- site keeps its exact historical behaviour).
    #: Register each engine agent with its own physically calibrated pack
    #: (``battery_spec_for_class``) instead of the homogeneous ``spec``.
    per_class_battery: bool = False
    #: Physically book deadhead approach + exclusive charger-bay time lease
    #: ``[a, b)`` into ``engine.calendar.bookings`` and charge inside the lease.
    book_charger_trips: bool = False
    #: Fallback deadhead distance (metres) to a charger when the topology has no
    #: explicit shortest path to that berth.
    charger_approach_distance_m: float = 45.0
    #: Explicit proactive return margin (SoC units).  ``None`` derives it from
    #: the approach deadhead plus one idle tick, floored at
    #: :data:`MIN_TRIP_SOC_MARGIN`.
    trip_soc_margin: float | None = None
    #: Optional discretionary deferral signal ``f(agent_id, soc, mandatory_soc)
    #: -> bool``.  ``True`` defers a *discretionary* top-up; hard-reserve
    #: vehicles are never deferred.
    deferral_signal: Any = None
    #: Stream pre-clamp energy provenance and a separate fail-closed H4 verdict.
    h4_energy_audit: bool = False

    def __post_init__(self) -> None:
        if self.tpg_mode not in _TPG_MODES:
            raise ValueError(f'未知的 tpg_mode: {self.tpg_mode!r}')
        if not isinstance(self.spec, BatterySpec):
            raise TypeError('spec 必须是 BatterySpec')
        if (
            isinstance(self.initial_soc, bool)
            or not isinstance(self.initial_soc, (int, float))
            or not math.isfinite(self.initial_soc)
            or not 0.0 <= float(self.initial_soc) <= 1.0
        ):
            raise ValueError('initial_soc 必须为 [0, 1] 内的有限数值')
        if isinstance(self.min_idle_s, bool) or type(self.min_idle_s) is not int or self.min_idle_s < 0:
            raise ValueError('min_idle_s 必须为非负整数')
        for name in ('max_claims', 'max_conflicts', 'max_charge_records', 'max_fleet_rows'):
            val = getattr(self, name)
            if isinstance(val, bool) or type(val) is not int or not 0 < val <= 100_000:
                raise ValueError(f'{name} 必须为 (0, 100000] 内的整数')
        if self.fleet_classes is not None and not isinstance(self.fleet_classes, Mapping):
            raise TypeError('fleet_classes 必须是映射或 None')
        for name in ('per_class_battery', 'book_charger_trips', 'h4_energy_audit'):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f'{name} 必须是布尔值')
        if (
            isinstance(self.charger_approach_distance_m, bool)
            or not isinstance(self.charger_approach_distance_m, (int, float))
            or not math.isfinite(self.charger_approach_distance_m)
            or self.charger_approach_distance_m < 0
        ):
            raise ValueError('charger_approach_distance_m 必须为非负有限数值')
        if self.trip_soc_margin is not None and (
            isinstance(self.trip_soc_margin, bool)
            or not isinstance(self.trip_soc_margin, (int, float))
            or not math.isfinite(self.trip_soc_margin)
            or not 0.0 <= float(self.trip_soc_margin) < 1.0
        ):
            raise ValueError('trip_soc_margin 必须为 [0, 1) 内的有限数值或 None')
        if self.deferral_signal is not None and not callable(self.deferral_signal):
            raise TypeError('deferral_signal 必须是可调用对象或 None')
        if (
            isinstance(self.charge_threshold_soc, bool)
            or isinstance(self.charge_target_soc, bool)
            or not math.isfinite(self.charge_threshold_soc)
            or not math.isfinite(self.charge_target_soc)
            or not 0.0 <= self.charge_threshold_soc <= self.charge_target_soc <= 1.0
        ):
            raise ValueError('充电阈值必须满足 0 <= threshold <= target <= 1 的有限数值')

    def as_record(self) -> dict[str, Any]:
        """JSON 安全的口径快照（用于 ``effective_config`` 与审计）。"""
        return {
            'enabled': self.enabled,
            'battery': self.battery,
            'enforce_battery_availability': self.enforce_battery_availability,
            'occupancy': self.occupancy,
            'charging': self.charging,
            'fleet': self.fleet,
            'tpg_mode': self.tpg_mode,
            'spec': self.spec.as_record(),
            'initial_soc': round(float(self.initial_soc), 6),
            'charger_tokens': list(self.charger_tokens),
            'charger_resources': list(self.charger_resources),
            'charge_threshold_soc': round(float(self.charge_threshold_soc), 6),
            'charge_target_soc': round(float(self.charge_target_soc), 6),
            'min_idle_s': int(self.min_idle_s),
            'max_claims': self.max_claims,
            'max_conflicts': self.max_conflicts,
            'max_charge_records': self.max_charge_records,
            'max_fleet_rows': self.max_fleet_rows,
            'fleet_classes': sorted(self.fleet_classes) if self.fleet_classes else [],
            'per_class_battery': self.per_class_battery,
            'book_charger_trips': self.book_charger_trips,
            'charger_approach_distance_m': round(float(self.charger_approach_distance_m), 6),
            'trip_soc_margin': (
                None if self.trip_soc_margin is None else round(float(self.trip_soc_margin), 6)
            ),
            'deferral_signal': self.deferral_signal is not None,
            'h4_energy_audit': self.h4_energy_audit,
        }


class R3Runtime:
    """一个会话内唯一的 R3 运行时；只在 ``enabled`` 时采数。

    调用顺序固定为 ``ensure(engine)`` → 每个时钟推进一次 ``advance(engine, dt)``
    → 读投影时 ``projection(engine)``。``ensure`` 是幂等的：新出现的载体按初次
    见到的顺序补登记，已登记载体不会被重置。
    """

    def __init__(self, config: R3Config | None = None) -> None:
        self.config = config or R3Config()
        self.ledger = BatteryLedger()
        self.monitor = BatteryChargingMonitor(enabled=self.config.enabled)
        self.h4_energy_audit: H4EnergyAudit | None = (
            H4EnergyAudit()
            if self.config.enabled and self.config.battery and self.config.h4_energy_audit
            else None
        )
        self._audit_context: dict[str, Any] | None = None
        self._audit_diagnostic: Any = None
        if self.h4_energy_audit is not None:
            self.ledger.set_energy_observer(self._observe_energy_event)
        self.policy: OpportunityChargingPolicy | None = None
        self.chargers: tuple[str, ...] = tuple(sorted(set(self.config.charger_resources)))
        self._registered: list[int] = []
        self._poses: dict[int, tuple[int, int, str]] = {}
        self._plans: dict[int, Any] = {}
        self.plan_generation = 0
        self._distance_m: dict[int, float] = {}
        self._directives: dict[int, ChargeDirective] = {}
        self._battery_blocked: set[int] = set()
        self._lane_lengths: dict[str, float] = {}
        self._topology_key: int | None = None
        self._advance_calls = 0
        # ---- W2 charge-booking state.  Plain data only: checkpoints deep-copy
        # ---- this runtime, so no engine object may ever be stored here.
        self.charger_trip_count = 0
        self.charger_deadhead_m = 0.0
        self.hard_reserve_enforcements = 0
        self.charger_booking_failures = 0
        self.deferral_count = 0
        self._last_tick_s = 0.0
        self._bookable: tuple[str, ...] = ()
        self._leases: dict[int, dict[str, Any]] = {}
        self._lease_log: list[dict[str, Any]] = []
        self._mandatory_holds: set[int] = set()
        #: Carriers this layer pulled out of the dispatch pool because they own
        #: an active ``charger:`` lease (off-duty until that window closes).
        self._lease_holds: set[int] = set()
        self._fifo_seq: dict[int, int] = {}
        self._agent_class: dict[int, str] = {}
        self._class_specs: dict[str, dict[str, Any]] = {}
        self._canonical_fleet: tuple[str, ...] = ()
        self._approach_cache: dict[tuple[int, str, str], tuple[float, int]] = {}
        self.taxonomy = (
            FleetTaxonomy.from_mapping(self.config.fleet_classes)
            if self.config.fleet_classes else FleetTaxonomy()
        )

    # ------------------------------------------------------------------ 装配

    def _observe_energy_event(self, event: Mapping[str, Any]) -> None:
        if self.h4_energy_audit is None:
            return
        context = self._audit_context or {
            'time_s': None,
            'source': 'unscoped_ledger_call',
            'job_id': None,
            'job_unavailable_reason': 'runtime transition context unavailable',
            'commitment': None,
            'commitment_unavailable_reason': 'runtime transition context unavailable',
            'charger_status': None,
            'charger_status_unavailable_reason': 'runtime transition context unavailable',
            'agent_availability': None,
            'missing_signals': ['runtime transition context'],
        }
        after = event.get('raw_after_kwh')
        reserve = event.get('reserve_energy_kwh')
        if (
            callable(self._audit_diagnostic)
            and isinstance(after, (int, float)) and isinstance(reserve, (int, float))
            and isfinite(float(after)) and after + _EPS < reserve
        ):
            context = self._audit_diagnostic()
        self.h4_energy_audit.observe({**event, 'context': context})

    def _energy_call(self, engine: Any, agent: Any, source: str, operation: Any) -> Any:
        """Run one unchanged ledger operation with transient H4 provenance."""
        if self.h4_energy_audit is None:
            return operation()
        self._audit_context = self._make_audit_context(
            engine, agent, source, detailed_charger=False,
        )
        self._audit_diagnostic = lambda: self._make_audit_context(
            engine, agent, source, detailed_charger=True,
        )
        try:
            return operation()
        finally:
            self._audit_context = None
            self._audit_diagnostic = None

    def _make_audit_context(
        self,
        engine: Any,
        agent: Any,
        source: str,
        *,
        detailed_charger: bool,
        _tick_env: tuple[Any, Any, Any, list[str]] | None = None,
    ) -> dict[str, Any]:
        """Capture bounded job and charger signals; never retain the engine."""
        agent_id = int(agent.id)
        if _tick_env is None:
            now = getattr(engine, 'now', None)
            missing: list[str] = []
            if not isinstance(now, (int, float)) or isinstance(now, bool) or not isfinite(float(now)):
                missing.append('engine.now')
                now = None
            idle = getattr(engine, 'idle', None)
            unavailable = getattr(engine, '_fleet_unavailable', None)
            if not isinstance(idle, (set, frozenset)):
                missing.append('engine.idle')
            if not isinstance(unavailable, (set, frozenset)):
                missing.append('engine._fleet_unavailable')
            sorted_missing = sorted(set(missing)) if missing else []
        else:
            now, idle, unavailable, sorted_missing = _tick_env
            missing = list(sorted_missing) if detailed_charger else sorted_missing
        job = getattr(agent, 'job', None)
        if job is None:
            job_id = None
            job_reason = 'agent has no current job'
            commitment = None
            commitment_reason = 'no current job commitment'
        else:
            raw_job_id = getattr(job, 'id', None)
            job_id = int(raw_job_id) if isinstance(raw_job_id, int) else None
            job_reason = None if job_id is not None else 'current job has no integer id'
            wagon = getattr(job, 'wagon', None)
            commitment = {
                'job_id': job_id,
                'leg_key': getattr(job, 'leg_key', None),
                'phase': getattr(job, 'phase', None),
                'origin': getattr(job, 'origin', None),
                'destination': getattr(job, 'destination', None),
                'released_s': getattr(job, 'released_s', None),
                'due_s': getattr(job, 'due_s', None),
                'picked_s': getattr(job, 'picked_s', None),
                'delivered_s': getattr(job, 'delivered_s', None),
                'wagon_id': getattr(wagon, 'id', None),
                'remaining_plan_distance_m': self._remaining_plan_distance(agent),
                'plan_index': getattr(agent, 'index', None),
                'plan_step_count': len(getattr(agent, 'steps', None) or ()),
            }
            commitment_reason = None
        lease = self._leases.get(agent_id)
        availability = {
            'idle': agent_id in idle if isinstance(idle, (set, frozenset)) else None,
            'fleet_unavailable': (
                agent_id in unavailable if isinstance(unavailable, (set, frozenset)) else None
            ),
            'mandatory_hold': agent_id in self._mandatory_holds,
            'lease_hold': agent_id in self._lease_holds,
            'active_lease': None if lease is None else {
                key: lease.get(key) for key in ('berth', 'resource', 'start_s', 'end_s', 'owner')
            },
        }
        if not detailed_charger:
            return {
                'time_s': now,
                'source': source,
                'resource': str(getattr(agent, 'resource', '')),
                'job_id': job_id,
                'job_unavailable_reason': job_reason,
                'commitment': commitment,
                'commitment_unavailable_reason': commitment_reason,
                'charger_status': None,
                'charger_status_unavailable_reason': 'not a below-reserve diagnostic event',
                'agent_availability': availability,
                'missing_signals': sorted_missing,
            }
        agents = getattr(engine, 'agents', None)
        bookings = getattr(getattr(engine, 'calendar', None), 'bookings', None)
        if agents is None:
            missing.append('engine.agents')
        if not isinstance(bookings, Mapping):
            missing.append('engine.calendar.bookings')
        berth_rows = []
        charger_signals_complete = True
        for berth in self.chargers:
            occupancy = None
            if agents is not None:
                try:
                    occupancy = sum(str(getattr(item, 'resource', '')) == berth for item in agents)
                except TypeError:
                    charger_signals_complete = False
            booked = 0
            malformed = 0
            if isinstance(bookings, Mapping):
                for resource in (berth, f'{CHARGER_BOOKING_PREFIX}{berth}'):
                    for entry in bookings.get(resource, ()) or ():
                        try:
                            start, end = float(entry[0]), float(entry[1])
                        except (TypeError, ValueError, IndexError):
                            malformed += 1
                            continue
                        if now is not None and start <= float(now) < end:
                            booked += 1
            if malformed:
                charger_signals_complete = False
            available = (
                occupancy == 0 and booked == 0
                if occupancy is not None and isinstance(bookings, Mapping) and now is not None
                else None
            )
            berth_rows.append({
                'berth': berth,
                'physical_occupancy': occupancy,
                'active_bookings': booked if isinstance(bookings, Mapping) else None,
                'available': available,
                'malformed_booking_count': malformed,
            })
        if not self.chargers:
            missing.append('configured charger resources')
            charger_signals_complete = False
        if agents is None or not isinstance(bookings, Mapping) or now is None:
            charger_signals_complete = False
        charger_status = {
            'configured_charger_count': len(self.chargers),
            'current_resource_is_charger': str(getattr(agent, 'resource', '')) in self.chargers,
            'berths': berth_rows,
        }
        return {
            'time_s': now,
            'source': source,
            'resource': str(getattr(agent, 'resource', '')),
            'job_id': job_id,
            'job_unavailable_reason': job_reason,
            'commitment': commitment,
            'commitment_unavailable_reason': commitment_reason,
            'charger_status': charger_status,
            'charger_status_unavailable_reason': (
                None if charger_signals_complete
                else 'one or more charger occupancy/availability signals unavailable'
            ),
            'agent_availability': availability,
            'missing_signals': sorted(set(missing)),
        }

    def ensure(self, engine: Any) -> None:
        """按引擎当前拓扑与车队补登记电池；幂等且不重置既有状态。"""
        if not self.config.enabled:
            return
        key = id(getattr(engine, 'topology', None))
        if self._topology_key != key:
            self._topology_key = key
            self._lane_lengths = lane_lengths(getattr(engine, 'topology', None))
            if self.config.charging:
                tokens = tuple(token.lower() for token in self.config.charger_tokens if token)
                discovered = {
                    resource
                    for resource in getattr(getattr(engine, 'topology', None), 'resources', {}) or {}
                    if any(token in str(resource).lower() for token in tokens)
                }
                self.chargers = tuple(sorted(set(self.config.charger_resources) or discovered))
            if self.config.charging:
                self.policy = OpportunityChargingPolicy(
                    self.chargers,
                    threshold_soc=self.config.charge_threshold_soc,
                    target_soc=self.config.charge_target_soc,
                    min_idle_s=self.config.min_idle_s,
                )
        if self.config.book_charger_trips:
            self._bookable = self._bookable_berths(engine)
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            if not isinstance(agent_id, int) or agent_id in self._registered:
                continue
            spec = self._spec_for(agent)
            self._energy_call(
                engine, agent, 'initial_register',
                lambda: self.ledger.register(
                    agent_id, spec, initial_soc=self.config.initial_soc,
                ),
            )
            self._registered.append(agent_id)
            self._distance_m[agent_id] = 0.0
            steps = getattr(agent, 'steps', None) or ()
            index = getattr(agent, 'index', -1)
            self.plan_generation += 1
            self._plans[agent_id] = steps
            self._poses[agent_id] = (self.plan_generation, int(index), str(getattr(agent, 'resource', '')))
        self._refresh_canonical_fleet(engine)

    # ------------------------------------------------------------------ 推进

    def advance(self, engine: Any, elapsed_s: float) -> None:
        """按 ``elapsed_s`` 推进电量账本；关闭时立即返回且不触碰引擎。"""
        if not self.config.enabled or not self.config.battery or elapsed_s <= 0:
            return
        self.ensure(engine)
        seconds = float(elapsed_s)
        if self.h4_energy_audit is not None:
            now = float(getattr(engine, 'now', float('nan')))
            self.h4_energy_audit.advance(now - seconds, now)
        self._last_tick_s = seconds
        idle = getattr(engine, 'idle', set())
        book = bool(self.config.book_charger_trips)
        has_audit = self.h4_energy_audit is not None
        step_accounting = bool(getattr(engine, '_r3_step_accounting', False))
        now_raw = getattr(engine, 'now', None)
        now_f = float(now_raw) if isinstance(now_raw, (int, float)) and not isinstance(now_raw, bool) else 0.0
        tick_env = None
        if has_audit:
            base_missing_list: list[str] = []
            audit_now = now_raw
            if not isinstance(audit_now, (int, float)) or isinstance(audit_now, bool) or not isfinite(float(audit_now)):
                base_missing_list.append('engine.now')
                audit_now = None
            audit_idle = getattr(engine, 'idle', None)
            audit_unavail = getattr(engine, '_fleet_unavailable', None)
            if not isinstance(audit_idle, (set, frozenset)):
                base_missing_list.append('engine.idle')
            if not isinstance(audit_unavail, (set, frozenset)):
                base_missing_list.append('engine._fleet_unavailable')
            tick_env = (audit_now, audit_idle, audit_unavail, sorted(set(base_missing_list)))
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            if agent_id not in self._distance_m:
                continue
            distance = 0.0 if step_accounting else self._observe_distance(agent)
            charge_overlap_s = 0.0
            if book:
                lease = self._leases.get(agent_id)
                if lease is not None and self._parked(agent, engine):
                    lo = max(float(lease.get('start_s', 0)), now_f - seconds)
                    hi = min(float(lease.get('end_s', 0)), now_f)
                    if hi > lo:
                        charge_overlap_s = hi - lo
            unplugged_s = max(0.0, seconds - charge_overlap_s)
            if distance > 0.0 or unplugged_s > 0.0:
                if has_audit:
                    self._audit_context = self._make_audit_context(
                        engine, agent, 'tick_consume',
                        detailed_charger=False, _tick_env=tick_env,
                    )
                    self._audit_diagnostic = lambda _a=agent: self._make_audit_context(
                        engine, _a, 'tick_consume',
                        detailed_charger=True, _tick_env=tick_env,
                    )
                    try:
                        self.ledger.consume(
                            agent_id, distance_m=distance, dt_s=unplugged_s,
                            loaded=_is_loaded(agent),
                        )
                    finally:
                        self._audit_context = None
                        self._audit_diagnostic = None
                else:
                    self.ledger.consume(
                        agent_id, distance_m=distance, dt_s=unplugged_s,
                        loaded=_is_loaded(agent),
                    )
            if charge_overlap_s > 0.0:
                spec = self.ledger.spec(agent_id)
                net_scale = max(0.0, (spec.charge_kw - spec.idle_drain_kw) / spec.charge_kw)
                self._energy_call(
                    engine, agent, 'booked_charge_overlap',
                    lambda: self.ledger.charge(
                        agent_id, dt_s=charge_overlap_s * net_scale, count_elapsed=False,
                    ),
                )
                lease = self._leases.get(agent_id)
                if lease is not None:
                    lease['charged_s'] = round(float(lease.get('charged_s', 0.0)) + charge_overlap_s, 6)
            # With booked trips the pack only takes energy inside an exclusive
            # lease: home-berth trickle charging is replaced, not duplicated.
            if (not book and self.config.charging
                    and str(getattr(agent, 'resource', '')) in self.chargers and agent_id in idle):
                self._energy_call(
                    engine, agent, 'parked_charge',
                    lambda: self.ledger.charge(agent_id, dt_s=seconds, count_elapsed=False),
                )
        if self.config.enforce_battery_availability or book:
            self._apply_availability(engine)
        if self.config.charging:
            self._refresh_directives(engine)
        if book:
            self._book_charge_trips(engine, seconds)
            self._apply_availability(engine)
        self._advance_calls += 1

    def _observe_distance(self, agent: Any) -> float:
        """把（计划标识, 步序号, 资源）的变化折算成已驶过的车道里程。"""
        agent_id = int(agent.id)
        steps = getattr(agent, 'steps', None) or ()
        index = int(getattr(agent, 'index', -1))
        resource = str(getattr(agent, 'resource', ''))
        previous = self._poses.get(agent_id)
        if self._plans.get(agent_id) is not steps:
            self.plan_generation += 1
            self._plans[agent_id] = steps
            previous = None
        generation = self.plan_generation if previous is None else previous[0]
        self._poses[agent_id] = (generation, index, resource)
        if previous is None:
            return 0.0
        start, finish = previous[1], index
        if finish < 0:
            finish = len(steps)
        if finish <= start or start < 0:
            return 0.0
        distance = 0.0
        for position in range(start, min(finish, len(steps))):
            distance += self._lane_lengths.get(str(getattr(steps[position], 'resource', '')), 0.0)
        self._distance_m[agent_id] = round(self._distance_m.get(agent_id, 0.0) + distance, 6)
        return distance

    def record_completed_step(self, agent: Any, step: Any, *, engine: Any = None) -> None:
        """Account a finished lane step before terminal plans are cleared."""
        if not self.config.enabled or not self.config.battery:
            return
        agent_id = int(agent.id)
        if agent_id not in self._distance_m:
            return
        steps = getattr(agent, 'steps', None) or ()
        if self._plans.get(agent_id) is not steps:
            self.plan_generation += 1
            self._plans[agent_id] = steps
        generation = self._poses.get(agent_id, (self.plan_generation, -1, ''))[0]
        resource = str(getattr(step, 'resource', ''))
        distance = self._lane_lengths.get(resource, 0.0)
        if distance:
            self._energy_call(
                engine, agent, 'completed_step_consume',
                lambda: self.ledger.consume(
                    agent_id, distance_m=distance, dt_s=0.0, loaded=_is_loaded(agent),
                ),
            )
            self._distance_m[agent_id] = round(self._distance_m.get(agent_id, 0.0) + distance, 6)
        self._poses[agent_id] = (generation, int(getattr(agent, 'index', -1)) + 1,
                                 str(getattr(agent, 'resource', '')))

    def _apply_availability(self, engine: Any) -> None:
        """把耗尽车辆摘出可用车队；SoC 回到正数后只撤销**本层**加的标记。"""
        unavailable = getattr(engine, '_fleet_unavailable', None)
        if not isinstance(unavailable, set):
            return
        frozen = getattr(engine, '_frozen_carrier_steps', {}) or {}
        for agent_id in self._registered:
            try:
                soc = self.ledger.soc(agent_id)
            except KeyError:
                continue
            if soc <= 0.0:
                unavailable.add(agent_id)
                self._battery_blocked.add(agent_id)
            elif agent_id in self._battery_blocked:
                self._battery_blocked.discard(agent_id)
                if agent_id not in frozen:
                    unavailable.discard(agent_id)
        if not self.config.book_charger_trips:
            return
        # W2 hard-reserve holds: a vehicle at (or below) its proactive return
        # threshold parks off-lane at its home berth and keeps the bay free for
        # the main lanes instead of deadlocking them.
        now = int(getattr(engine, 'now', 0))
        mandatory_cache: dict[BatterySpec, float] = {}
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            if not isinstance(agent_id, int) or agent_id not in self._distance_m:
                continue
            try:
                spec = self.ledger.spec(agent_id)
                soc = self.ledger.soc(agent_id)
            except KeyError:
                continue
            lease = self._leases.get(agent_id)
            held_by_lease = bool(lease is not None and int(lease.get('end_s', 0)) > now)
            base_threshold = mandatory_cache.get(spec)
            if base_threshold is None:
                base_threshold = self.mandatory_soc(spec)
                mandatory_cache[spec] = base_threshold
            ceiling = max(spec.reserve_soc, spec.target_soc - 1e-6)
            steps = getattr(agent, 'steps', None)
            index = getattr(agent, 'index', -1)
            if steps and isinstance(index, int) and index >= 0:
                remaining = self._remaining_plan_distance(agent)
                threshold = min(
                    ceiling,
                    base_threshold + (remaining * spec.effective_drain_kwh_per_m(True) / spec.capacity_kwh),
                ) if remaining > 0.0 else min(ceiling, base_threshold)
            else:
                threshold = min(ceiling, base_threshold)
            low_soc = soc <= threshold + _EPS
            if low_soc or held_by_lease:
                unavailable.add(agent_id)
                if low_soc:
                    self._mandatory_holds.add(agent_id)
                if held_by_lease:
                    self._lease_holds.add(agent_id)
                else:
                    self._lease_holds.discard(agent_id)
                continue
            released = agent_id in self._mandatory_holds or agent_id in self._lease_holds
            self._mandatory_holds.discard(agent_id)
            self._lease_holds.discard(agent_id)
            if released and agent_id not in frozen and agent_id not in self._battery_blocked:
                unavailable.discard(agent_id)

    def set_charge_deferral_callback(self, callback) -> None:
        """Install (or clear) the V400 discretionary charge deferral signal."""
        if callback is not None and not callable(callback):
            raise TypeError('charge deferral callback must be callable or None')
        self.config = replace(self.config, deferral_signal=callback)

    def _refresh_directives(self, engine: Any) -> None:
        """为低于阈值的空闲车辆重算充电位建议（按名字升序，确定性）。"""
        policy = self.policy
        if policy is None or not self.chargers:
            return
        # 每轮从头重算：指令是"当前建议"，不是需要保留的租约。若沿用上一轮的建议
        # 再计入占用，车辆会把自己挡住，导致建议在相邻两拍之间来回抖动。
        self._directives.clear()
        occupancy = {berth: 0 for berth in self.chargers}
        idle = getattr(engine, 'idle', set())
        now = int(getattr(engine, 'now', 0))
        reserved: set[str] = set()
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            if agent_id not in self._distance_m:
                continue
            if agent_id not in idle or getattr(agent, 'resource', '') in self.chargers:
                self._directives.pop(agent_id, None)
                continue
            try:
                soc = self.ledger.soc(agent_id)
            except KeyError:
                continue
            if not policy.should_charge(agent_id, soc):
                self._directives.pop(agent_id, None)
                continue
            directive = policy.select(agent, soc, now_s=now, occupancy=occupancy, reserved=reserved)
            if directive is None:
                self._directives.pop(agent_id, None)
                continue
            self._directives[agent_id] = directive
            reserved.add(directive.berth)
            occupancy[directive.berth] = occupancy.get(directive.berth, 0) + 1
            self.monitor.observe(self.ledger, directive)

    # -------------------------------------------------------- W2 充电行程物理预留

    def trip_soc_margin(self, spec: BatterySpec) -> float:
        """Proactive return margin (SoC units) covering deadhead + one idle tick.

        An explicit ``trip_soc_margin`` wins; otherwise the margin is the
        approach deadhead energy plus one tick of idle drain, floored at
        :data:`MIN_TRIP_SOC_MARGIN` so the threshold never collapses onto
        ``reserve_soc``.
        """
        if self.config.trip_soc_margin is not None:
            return float(self.config.trip_soc_margin)
        approach_m = max(float(self.config.charger_approach_distance_m), 220.0)
        deadhead = (approach_m
                    * spec.effective_drain_kwh_per_m(False) / spec.capacity_kwh)
        tick = max(float(self._last_tick_s), 300.0)
        # Cover approach deadhead + travel idle (~600 s) + one scheduling tick idle
        idle = spec.idle_drain_kw * (tick + 600.0) / _SECONDS_PER_HOUR / spec.capacity_kwh
        return max(deadhead + idle, MIN_TRIP_SOC_MARGIN)

    def mandatory_soc(self, spec: BatterySpec) -> float:
        """Proactive mandatory-return SoC: ``reserve_soc + trip_soc_margin``."""
        ceiling = max(spec.reserve_soc, spec.target_soc - 1e-6)
        return min(ceiling, spec.reserve_soc + self.trip_soc_margin(spec))

    @staticmethod
    def _parked(agent: Any, engine: Any) -> bool:
        """True while the carrier stands still off the transport lanes.

        A carrier is parked when the engine has it in ``idle`` (no job, no plan)
        or when it holds no job and is not sitting on a ``lane:`` arc.  A carrier
        that is still mid-trip on a productive leg is *not* parked: it cannot
        reach a bay yet, so booking one for it would only waste the window.
        """
        if getattr(agent, 'id', None) in getattr(engine, 'idle', set()):
            return True
        if getattr(agent, 'job', None) is not None:
            return False
        return not str(getattr(agent, 'resource', '') or '').startswith('lane:')

    def _remaining_plan_distance(self, agent: Any) -> float:
        """Lane metres still committed ahead of the carrier (0 when parked)."""
        steps = getattr(agent, 'steps', None) or ()
        try:
            index = int(getattr(agent, 'index', -1))
        except (TypeError, ValueError):
            index = -1
        if not steps or index < 0:
            return 0.0
        total = 0.0
        for step in steps[index:]:
            total += self._lane_lengths.get(str(getattr(step, 'resource', '')), 0.0)
        return total

    def _mandatory_soc_for(self, agent: Any, spec: BatterySpec) -> float:
        """Per-carrier hard-reserve threshold (SoC units).

        The class threshold (:meth:`mandatory_soc`) covers the deadhead approach
        plus one idle tick.  On top of that, a carrier that still has a committed
        plan must also be able to *finish* it, so the remaining lane metres of
        that plan are converted into energy at the loaded (worst-case) drain.
        The result never exceeds the return ceiling
        ``max(reserve_soc, target_soc - eps)``.
        """
        ceiling = max(spec.reserve_soc, spec.target_soc - 1e-6)
        threshold = self.mandatory_soc(spec)
        remaining = self._remaining_plan_distance(agent)
        if remaining > 0.0:
            threshold += (remaining * spec.effective_drain_kwh_per_m(True)
                          / spec.capacity_kwh)
        return min(ceiling, threshold)

    def charge_leases(self) -> tuple[dict[str, Any], ...]:
        """Active (pending or running) charger leases, sorted by ``agent_id``."""
        rows: list[dict[str, Any]] = []
        now = float(self._last_tick_s)
        for agent_id in sorted(self._leases):
            lease = self._leases[agent_id]
            if float(lease.get('end_s', 0)) <= now:
                continue
            rows.append({
                'agent_id': agent_id,
                'berth': str(lease.get('berth', '')),
                'resource': str(lease.get('resource', '')),
                'start_s': int(lease.get('start_s', 0)),
                'end_s': int(lease.get('end_s', 0)),
                'deadhead_m': round(float(lease.get('deadhead_m', 0.0)), 6),
                'mandatory': bool(lease.get('mandatory', False)),
                'reason': str(lease.get('reason', '')),
                'owner': str(lease.get('owner', '')),
            })
        return tuple(rows)

    def lease_log(self) -> tuple[dict[str, Any], ...]:
        """Every charger lease ever booked (bounded ring, oldest first)."""
        return tuple(dict(row) for row in self._lease_log)

    def _spec_for(self, agent: Any) -> BatterySpec:
        """Resolve the pack of one agent (per class when enabled, else ``spec``)."""
        profile = railway_profile_of(agent)
        canonical = None if profile is None else profile.canonical_class
        agent_id = getattr(agent, 'id', None)
        if canonical is not None and isinstance(agent_id, int):
            self._agent_class[agent_id] = canonical
        if not self.config.per_class_battery:
            return self.config.spec
        spec = battery_spec_for_class(canonical, fallback=self.config.spec)
        if canonical is not None and spec is not self.config.spec:
            self._class_specs[canonical] = spec.as_record()
        return spec

    def _refresh_canonical_fleet(self, engine: Any) -> None:
        """Cache the canonical railway classes present in the engine fleet."""
        found: set[str] = set()
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            canonical = self._agent_class.get(agent_id) if isinstance(agent_id, int) else None
            if canonical is None:
                profile = railway_profile_of(agent)
                canonical = None if profile is None else profile.canonical_class
            if canonical is not None:
                found.add(canonical)
        self._canonical_fleet = tuple(sorted(found))

    def _berth_tier(self, berth: str) -> int:
        """Physical priority tier of one berth (lower wins, never distance first).

        ``0`` explicit ``charger_resources`` -> ``1`` real charging bay
        (``*charg*`` that is not an apron ``*approach*`` waypoint) -> ``2``
        ``rf-mars-parking-*`` -> ``3`` other ``parking*`` -> ``4``
        ``row_*__tile_*`` -> ``5`` ``access_*`` -> ``6`` any other declared
        berth -> ``7`` apron approach nodes, which are corridor waypoints rather
        than bays and therefore only ever a last resort.
        """
        name = str(berth).strip()
        lowered = name.lower()
        if name in self.config.charger_resources:
            return 0
        if 'approach' in lowered:
            return 7
        if 'charg' in lowered:
            return 1
        if 'rf-mars-parking-' in lowered:
            return 2
        if 'parking' in lowered:
            return 3
        if 'row_' in lowered and '__tile_' in lowered:
            return 4
        if 'access_' in lowered:
            return 5
        return 6

    def _bookable_berths(self, engine: Any) -> tuple[str, ...]:
        """Charger berths that can physically hold a lease (never lane arcs)."""
        resources = getattr(getattr(engine, 'topology', None), 'resources', {}) or {}
        candidates: list[str] = []
        for berth in self.chargers:
            name = str(berth).strip()
            if not name or name.startswith('lane:') or name.startswith(INTERNAL_RESOURCE_PREFIXES):
                continue
            capacity = resources.get(name)
            units = getattr(capacity, 'units', None)
            if units is not None:
                try:
                    if int(units) < 1:
                        continue
                except (TypeError, ValueError):
                    continue
            if name not in candidates:
                candidates.append(name)
        candidates.sort(key=lambda item: (self._berth_tier(item), item))
        return tuple(candidates)

    @staticmethod
    def _node_id(resource: Any) -> str | None:
        """Return the node id of a ``node:`` resource, else ``None``."""
        name = str(resource or '').strip()
        if name.startswith('node:'):
            return name[len('node:'):]
        return None

    @staticmethod
    def _travel_seconds(vehicle: Any, distance_m: float) -> int:
        """Deadhead travel time from the chassis speed (never zero)."""
        speed = getattr(vehicle, 'speed_mps', 0.0)
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            speed = 0.0
        if not math.isfinite(speed) or speed <= 0.0:
            speed = 0.1
        return max(1, int(math.ceil(max(0.0, float(distance_m)) / speed)))

    def _approach(self, engine: Any, agent: Any, berth: str) -> tuple[float, int] | None:
        """Deadhead ``(metres, seconds)`` from the carrier to a charger berth.

        The real topology shortest path is preferred (summing arc lengths of
        ``engine.router.path``); ``charger_approach_distance_m`` is only the
        fallback when the graph has no such path.
        """
        agent_id = getattr(agent, 'id', -1)
        source = self._node_id(getattr(agent, 'resource', ''))
        target = self._node_id(berth)
        cache_key = (int(agent_id) if isinstance(agent_id, int) else -1, str(source or ''),
                     str(berth))
        cached = self._approach_cache.get(cache_key)
        if cached is not None:
            return cached
        vehicle = getattr(agent, 'vehicle', None)
        result: tuple[float, int] | None = None
        router = getattr(engine, 'router', None)
        if router is not None and vehicle is not None and source and target and source != target:
            try:
                path = router.path(vehicle, source, target)
            except Exception:
                path = None
            if path:
                distance = 0.0
                for arc in path:
                    try:
                        distance += max(0.0, float(getattr(arc, 'length_m', 0.0)))
                    except (TypeError, ValueError):
                        continue
                if distance > 0.0:
                    seconds = None
                    try:
                        seconds = router.distance(vehicle, source, target)
                    except Exception:
                        seconds = None
                    travel = int(seconds) if isinstance(seconds, int) and seconds > 0 else                         self._travel_seconds(vehicle, distance)
                    result = (distance, max(1, travel))
        if result is None:
            fallback = float(self.config.charger_approach_distance_m)
            if fallback <= 0.0:
                return None
            result = (fallback, self._travel_seconds(vehicle, fallback))
        if len(self._approach_cache) > 4096:
            self._approach_cache.clear()
        self._approach_cache[cache_key] = result
        return result

    @staticmethod
    def _window_free(engine: Any, resource: str, start: int, end: int) -> bool:
        """Exact interval check: no existing lease may overlap ``[start, end)``."""
        if end <= start:
            return False
        bookings = getattr(getattr(engine, 'calendar', None), 'bookings', None)
        if bookings is None:
            return True
        for entry in bookings.get(resource, ()) or ():
            try:
                other_start, other_end = int(entry[0]), int(entry[1])
            except (TypeError, ValueError, IndexError):
                continue
            if other_start < end and start < other_end:
                return False
        return True

    @staticmethod
    def _insert_booking(engine: Any, resource: str, start: int, end: int, owner: str) -> None:
        """Insert one sorted ``(start, end, owner)`` lease into the engine calendar."""
        bookings = getattr(getattr(engine, 'calendar', None), 'bookings', None)
        if bookings is None:
            return
        entries = bookings.get(resource)
        if entries is None:
            entries = []
            try:
                bookings[resource] = entries
            except TypeError:
                return
        insort(entries, (int(start), int(end), str(owner)))

    def _fifo_index(self, agent_id: int) -> int:
        """Stable per-carrier FIFO index used as the second ordering key."""
        if agent_id not in self._fifo_seq:
            self._fifo_seq[agent_id] = len(self._fifo_seq)
        return self._fifo_seq[agent_id]

    def _latest_safe_departure(self, agent: Any, spec: BatterySpec, soc: float,
                               mandatory_soc: float, now: int) -> int:
        """Earliest ``latest safe departure`` timestamp of one pending request.

        Estimates how long the pack may keep working (idle drain plus travel
        drain at chassis speed) before it reaches the mandatory threshold.
        """
        headroom = (float(soc) - float(mandatory_soc)) * spec.capacity_kwh
        if headroom <= 0.0:
            return int(now)
        vehicle = getattr(agent, 'vehicle', None)
        speed = getattr(vehicle, 'speed_mps', 0.0)
        try:
            speed = float(speed)
        except (TypeError, ValueError):
            speed = 0.0
        if not math.isfinite(speed) or speed <= 0.0:
            speed = 0.1
        power = spec.idle_drain_kw + spec.drain_kwh_per_m * speed * _SECONDS_PER_HOUR
        if power <= 0.0:
            return int(now) + 86400
        seconds = min(headroom / power * _SECONDS_PER_HOUR, 86400.0)
        return int(now) + int(max(0.0, seconds))

    def _deferral_wants_defer(self, agent_id: int, soc: float, mandatory_soc: float) -> bool:
        """Ask the external L1 signal whether a *discretionary* top-up may wait."""
        signal = self.config.deferral_signal
        if not callable(signal):
            return False
        if float(soc) <= float(mandatory_soc) + _EPS:
            return False  # hard reserve is never deferrable
        try:
            return bool(signal(int(agent_id), round(float(soc), 6),
                               round(float(mandatory_soc), 6)))
        except Exception:
            return False  # a broken signal must never block a return trip

    def _reserve_lease(self, engine: Any, agent: Any, agent_id: int, spec: BatterySpec,
                       soc: float, mandatory: bool, now: int) -> bool:
        """Atomically reserve one conflict-free charger window for one carrier."""
        current = str(getattr(agent, 'resource', ''))
        lowest: tuple[int, float, str, int, int, str] | None = None
        for berth in self._bookable:
            if berth == current:
                continue  # no deadhead to the berth you already occupy
            approach = self._approach(engine, agent, berth)
            if approach is None:
                continue
            distance, travel_s = approach
            start = int(now) + max(1, int(travel_s))
            arrival_energy = max(0.0, float(soc) * spec.capacity_kwh
                                 - float(distance) * spec.effective_drain_kwh_per_m(False)
                                 - spec.idle_drain_kw * float(travel_s) / _SECONDS_PER_HOUR)
            needed_kwh = max(0.0, spec.target_soc * spec.capacity_kwh - arrival_energy)
            net_charge_kw = max(0.01, spec.charge_kw - spec.idle_drain_kw)
            if needed_kwh > 0.0:
                session_s = int(math.ceil(needed_kwh / net_charge_kw * _SECONDS_PER_HOUR))
            else:
                session_s = 0
            session_s = min(max(session_s, MIN_CHARGE_SESSION_S), MAX_CHARGE_SESSION_S)
            end = start + session_s
            resource = f'{CHARGER_BOOKING_PREFIX}{berth}'
            if not self._window_free(engine, resource, start, end):
                continue
            # Priority is physical: a real bay in a higher tier always wins over
            # a nearer apron waypoint, and distance only breaks ties inside the
            # same tier, so a deadhead is never a cosmetic 0 m hop.
            candidate = (self._berth_tier(berth), float(distance), str(berth),
                         start, end, resource)
            if lowest is None or candidate[:3] < lowest[:3]:
                lowest = candidate
        if lowest is None:
            return False
        _tier, distance, berth, start, end, resource = lowest
        owner = f'r3-charge-{int(agent_id)}-{self.charger_trip_count + 1}'
        self._insert_booking(engine, resource, int(start), int(end), owner)
        self._leases[int(agent_id)] = {
            'berth': berth,
            'resource': resource,
            'start_s': int(start),
            'end_s': int(end),
            'deadhead_m': float(distance),
            'mandatory': bool(mandatory),
            'reason': 'hard_reserve' if mandatory else 'top_up',
            'owner': owner,
            'charged_s': 0.0,
        }
        # A carrier that owns a bay is off-duty: take it out of the dispatch pool
        # right away so the engine cannot hand it a new tour inside its window.
        unavailable = getattr(engine, '_fleet_unavailable', None)
        if isinstance(unavailable, set):
            self._lease_holds.add(int(agent_id))
            unavailable.add(int(agent_id))
        self.charger_trip_count += 1
        self.charger_deadhead_m = round(self.charger_deadhead_m + float(distance), 6)
        if distance > 0.0:
            self._energy_call(
                engine, agent, 'charger_deadhead_consume',
                lambda: self.ledger.consume(int(agent_id), distance_m=float(distance), dt_s=0.0),
            )
        self._lease_log.append({
            'agent_id': int(agent_id),
            'berth': berth,
            'resource': resource,
            'start_s': int(start),
            'end_s': int(end),
            'deadhead_m': round(float(distance), 6),
            'mandatory': bool(mandatory),
        })
        if len(self._lease_log) > 512:
            del self._lease_log[:len(self._lease_log) - 512]
        return True

    def _book_charge_trips(self, engine: Any, seconds: float) -> None:
        """Book proactive (mandatory) and discretionary charger trips.

        Every registered carrier is considered -- not only ``engine.idle``.  A
        carrier the hard reserve already pulled out of the dispatch pool sits in
        ``_mandatory_holds`` / ``_fleet_unavailable`` and is *still* entitled to
        the bay it needs; the only carrier that is skipped is one still mid-trip
        on a productive leg, because it cannot reach a bay yet.

        Pending requests are ordered mandatory-first and then by
        ``(earliest_latest_safe_departure, fifo_order, agent_id)``; a request
        that cannot find a free berth stays parked off-lane at its home berth
        and is retried on the next tick (never blocking a main lane).  When a
        session expires the carrier is re-booked as long as it is still below
        ``target_soc`` (or has dropped back under the mandatory threshold), so a
        multi-shift run keeps booking real, non-overlapping charging cycles.
        """
        if not self._bookable or not self.config.charging:
            return
        now = int(getattr(engine, 'now', 0))
        idle = getattr(engine, 'idle', set())
        unavailable = getattr(engine, '_fleet_unavailable', set())
        agents: dict[int, Any] = {}
        requests: list[tuple[int, int, int, int, bool]] = []
        for agent in getattr(engine, 'agents', ()) or ():
            agent_id = getattr(agent, 'id', None)
            if not isinstance(agent_id, int):
                continue
            agents[agent_id] = agent
            if agent_id not in self._distance_m:
                continue
            lease = self._leases.get(agent_id)
            if lease is not None:
                if int(lease.get('end_s', 0)) > now:
                    continue  # a running lease already owns this carrier
                self._leases.pop(agent_id, None)
                self._lease_holds.discard(agent_id)
            if not self._parked(agent, engine):
                continue  # mid-trip on a productive leg: no bay can be reached
            held = agent_id in self._mandatory_holds or agent_id in unavailable
            if agent_id not in idle and not held:
                continue  # only a carrier the dispatcher may park takes a bay
            try:
                spec = self.ledger.spec(agent_id)
                soc = self.ledger.soc(agent_id)
            except KeyError:
                continue
            mandatory_soc = self._mandatory_soc_for(agent, spec)
            mandatory = soc <= mandatory_soc + _EPS
            if not mandatory:
                discretionary_threshold = max(float(self.config.charge_threshold_soc), mandatory_soc + 0.05)
                if soc >= min(spec.target_soc - _EPS, discretionary_threshold):
                    continue  # above discretionary threshold: keep working
                idle_s = _idle_seconds(agent, now)
                if idle_s is not None and idle_s < self.config.min_idle_s:
                    continue
                # Discretionary top-ups only: a hard-reserve carrier is never
                # deferred, so the signal is not even consulted for it.
                if self._deferral_wants_defer(agent_id, soc, mandatory_soc):
                    self.deferral_count += 1
                    continue
            latest = self._latest_safe_departure(agent, spec, soc, mandatory_soc, now)
            requests.append((0 if mandatory else 1, latest,
                             self._fifo_index(agent_id), agent_id, mandatory))
        requests.sort()
        for _tier, _latest, _fifo, agent_id, mandatory in requests:
            agent = agents.get(agent_id)
            if agent is None:
                continue
            try:
                spec = self.ledger.spec(agent_id)
                soc = self.ledger.soc(agent_id)
            except KeyError:
                continue
            if not self._reserve_lease(engine, agent, agent_id, spec, soc, mandatory, now):
                self.charger_booking_failures += 1
                continue
            if mandatory:
                self.hard_reserve_enforcements += 1

    # ------------------------------------------------------------------ 投影

    def fleet_projection(self, engine: Any) -> dict[str, Any]:
        """车队类型学盘点：归一化类名 + 自报能力，按内容排序且可截断。"""
        if not (self.config.enabled and self.config.fleet):
            return {'enabled': False}
        agents = getattr(engine, 'agents', ()) or ()
        vehicles = (getattr(agent, 'vehicle', agent) for agent in agents)
        rows = list(self.taxonomy.describe(vehicles))
        counts: dict[str, int] = {}
        for row in rows:
            counts[row['class']] = counts.get(row['class'], 0) + 1
        return {
            'enabled': True,
            'classes': list(self.taxonomy.registered_classes()),
            'counts': {name: counts[name] for name in sorted(counts)},
            'vehicles': rows[:self.config.max_fleet_rows],
            'total': len(rows),
            'truncated': len(rows) > self.config.max_fleet_rows,
        }

    def _h4_audit_projection(self, engine: Any = None) -> dict[str, Any]:
        if self.h4_energy_audit is None:
            reason = (
                'H4 energy audit disabled by R3Config.h4_energy_audit'
                if not self.config.h4_energy_audit
                else 'H4 energy audit requires enabled R3 battery accounting'
            )
            return {
                'enabled': False,
                'accepted': False,
                'trace_complete': False,
                'raw_reserve_breach_count': None,
                'trace_unavailable_reason': reason,
            }
        agents = getattr(engine, 'agents', None) if engine is not None else None
        expected = self._registered if agents is None else [
            agent.id for agent in agents if isinstance(getattr(agent, 'id', None), int)
        ]
        now = getattr(engine, 'now', None) if engine is not None else None
        return self.h4_energy_audit.report(
            engine_now_s=now,
            expected_agents=expected,
            ledger_event_count=self.ledger.energy_event_count,
        )

    def battery_projection(self, engine: Any = None) -> dict[str, Any]:
        """电量账本的只读投影（JSON 安全，浮点留 6 位）。"""
        active = bool(self.config.enabled and self.config.battery)
        records = self.monitor.records() if active else ()
        return {
            'enabled': active,
            'spec': self.config.spec.as_record(),
            'chargers': list(self.chargers),
            'vehicles': list(self.ledger.snapshot()) if active else [],
            'below_reserve': list(self.ledger.shortfalls()) if active else [],
            'depleted': list(self.ledger.shortfalls(reserve=False)) if active else [],
            'blocked': sorted(self._battery_blocked) if active else [],
            'directives': (
                [self._directives[aid].as_record() for aid in sorted(self._directives)]
                if active else []
            ),
            'charge_records': [dict(row) for row in records[-self.config.max_charge_records:]],
            'advance_calls': self._advance_calls,
            'plan_generation': self.plan_generation,
            # ---- W2 telemetry (additive keys, existing keys untouched).
            'charger_trip_count': int(self.charger_trip_count) if active else 0,
            'charger_deadhead_m': round(float(self.charger_deadhead_m), 6) if active else 0.0,
            'hard_reserve_enforcements': (
                int(self.hard_reserve_enforcements) if active else 0),
            'charger_booking_failures': (
                int(self.charger_booking_failures) if active else 0),
            'deferral_count': int(self.deferral_count) if active else 0,
            'soc_floor_breaches': int(self.ledger.soc_floor_breaches) if active else 0,
            'h4_energy_audit': self._h4_audit_projection(engine),
            'per_class_specs_active': bool(
                active and self.config.per_class_battery and self._class_specs),
            'canonical_railway_fleet': list(self._canonical_fleet) if active else [],
            'per_class_specs': (
                {name: dict(record) for name, record in sorted(self._class_specs.items())}
                if active else {}
            ),
            'charge_leases': (
                list(self.charge_leases()[:self.config.max_charge_records]) if active else []),
            'mandatory_holds': sorted(self._mandatory_holds) if active else [],
        }

    def occupancy_projection(self, engine: Any) -> dict[str, Any]:
        """把引擎日历的真实租约折算成占用契约 + 冲突对。"""
        if not (self.config.enabled and self.config.occupancy):
            return {'enabled': False}
        claims: list[dict[str, Any]] = []
        bookings = getattr(getattr(engine, 'calendar', None), 'bookings', {}) or {}
        for resource in sorted(bookings):
            name = str(resource)
            if name.startswith(INTERNAL_RESOURCE_PREFIXES):
                continue
            for entry in bookings[resource]:
                try:
                    start, end, owner = entry
                except (TypeError, ValueError):
                    continue
                if int(end) <= 0:
                    continue
                claims.append({
                    'resource': name,
                    'start_s': int(start),
                    'end_s': int(end),
                    'owner': str(owner),
                })
        follow_bookings = getattr(getattr(engine, 'calendar', None), 'follow_bookings', {}) or {}
        for resource in sorted(follow_bookings):
            name = str(resource)
            if name.startswith(INTERNAL_RESOURCE_PREFIXES):
                continue
            for entry in follow_bookings[resource]:
                try:
                    start, end, _direction, owner, *_ = entry
                except (TypeError, ValueError):
                    continue
                claims.append({'resource': name, 'start_s': int(start), 'end_s': int(end),
                               'owner': str(owner)})
        normalized = TimeOccupancyContract.from_claims(claims, epoch=int(getattr(engine, 'now', 0)))
        kept = normalized.claims[:self.config.max_claims]
        contract = TimeOccupancyContract.from_claims(kept, epoch=normalized.epoch)
        all_pairs = conflicting_pairs(contract.claims)
        pairs = all_pairs[:self.config.max_conflicts]
        return {
            'enabled': True,
            'epoch': contract.epoch,
            'digest': contract.digest,
            'claims_total': len(normalized.claims),
            'claims_returned': len(contract.claims),
            'truncated': len(normalized.claims) > self.config.max_claims,
            'claims': [claim.as_record() for claim in contract.claims],
            'conflict_count': len(all_pairs),
            'conflicts': [
                {'resource': first.resource, 'first': first.as_record(), 'second': second.as_record()}
                for first, second in pairs
            ],
        }

    def projection(self, engine: Any) -> dict[str, Any]:
        """一次取全四块投影；``enabled=False`` 时只回一行状态。"""
        if not self.config.enabled:
            return {'enabled': False, 'config': self.config.as_record()}
        self.ensure(engine)
        return {
            'enabled': True,
            'revision': int(getattr(engine, 'now', 0)),
            'config': self.config.as_record(),
            'fleet': self.fleet_projection(engine),
            'battery': self.battery_projection(engine),
            'occupancy': self.occupancy_projection(engine),
            'dispatch': {'mode': self.config.tpg_mode, 'pending': len(getattr(engine, 'pending', ()) or ())},
        }

    # ------------------------------------------------------------------ 派工

    def dispatch_order(self, tasks: Iterable[Mapping[str, Any]],
                       edges: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        """按任务与先序边给出确定派工顺序；有环/非法输入以 ``ok=False`` 显式返回。"""
        graph = WinkTPG()
        normalized: dict[str, TpgTask] = {}
        try:
            for row in tasks:
                task = TpgTask(
                    task_id=str(row['task_id']),
                    duration_s=int(row.get('duration_s', 0)),
                    priority=int(row.get('priority', 0)),
                )
                if task.task_id in normalized:
                    raise ValueError(f'duplicate task: {task.task_id!r}')
                normalized[task.task_id] = task
                graph.add_task(task)
            for row in edges:
                graph.add_edge(str(row['before']), str(row['after']),
                               mode=str(row.get('mode', MODE_ENABLED)))
            order = graph.topological_order()
        except Exception as exc:  # 输入非法与有环都走同一条显式失败通道
            return {'ok': False, 'error': type(exc).__name__, 'detail': str(exc),
                    'tasks': len(normalized), 'mode': self.config.tpg_mode}
        return {
            'ok': True,
            'mode': self.config.tpg_mode,
            'digest': sha256(dumps({'order': list(order), 'tasks': {task_id: task.as_record() for task_id, task in normalized.items()}}, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
            'tasks': len(normalized),
            'edges': len(graph.edges()),
            'order': [normalized[task_id].as_record() for task_id in order],
        }

    # ------------------------------------------------------------------ 诊断

    def as_record(self) -> dict[str, Any]:
        """紧凑诊断行（不含逐车细节），供日志与审计引用。"""
        return {
            'enabled': self.config.enabled,
            'registered': len(self._registered),
            'chargers': len(self.chargers),
            'advance_calls': self._advance_calls,
            'blocked': sorted(self._battery_blocked),
            'below_reserve': list(self.ledger.shortfalls()) if self.config.enabled else [],
            'charger_trip_count': int(self.charger_trip_count),
            'charger_deadhead_m': round(float(self.charger_deadhead_m), 6),
            'hard_reserve_enforcements': int(self.hard_reserve_enforcements),
            'deferral_count': int(self.deferral_count),
            'soc_floor_breaches': int(self.ledger.soc_floor_breaches),
            'canonical_railway_fleet': list(self._canonical_fleet),
        }
