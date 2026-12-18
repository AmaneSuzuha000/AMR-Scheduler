# -*- coding: utf-8 -*-
"""R3 P1.2：可选 SoC 账本与机会充电（默认关闭的纯增量模块）。

引擎基线（``RFMarsEngine``）没有电量概念，载体会一直跑到任务队列为空。本模块提供
一层**可选**的电量语义，任何既有代码都没有引用它，因此默认关闭时调度结果与基线
逐字段相同：

* ``BatterySpec`` 描述一块电池的能量口径（容量、每米耗电、待机功率、充电功率、
  预留/目标 SoC），构造时拒绝非正数与非有限值；
* ``BatteryLedger`` 是确定性 SoC 账本：``consume`` 按行程扣电，``charge`` 只充到
  ``target_soc`` 为止（绝不反向放电），``snapshot`` 按 ``agent_id`` 升序输出；
* ``OpportunityChargingPolicy`` 是机会充电决策器：按充电位名字升序挑第一个空闲位，
  已占用（``occupancy[berth] >= 1``）或落在 ``reserved`` 里的位子跳过；无位可用、
  SoC 已达目标或空闲时长不足时返回 ``None``；
* ``BatteryChargingMonitor`` 是给将来引擎接入用的观察外观：``enabled=False``（默认）
  时 ``observe`` 零副作用并返回 ``None``。

数值安全
--------
对外数值一律裁剪到 ``[0, 1]``（SoC）或非负区间，``NaN``/``inf`` 替换成安全值；
``snapshot`` / ``records`` 的输出可直接 ``json.dumps(..., sort_keys=True)``。
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from json import JSONEncoder
from math import isfinite
from typing import Any, Callable, Iterable, Mapping

from .fleet_taxonomy import normalize_railway_class, railway_profile_of

_AUDIT_JSON_ENCODER = JSONEncoder(sort_keys=True, separators=(',', ':'), allow_nan=False)

__all__ = [
    'CHARGE_REASON_BELOW_THRESHOLD',
    'CHARGE_REASON_TOP_UP',
    'DEFAULT_BATTERY_SPEC',
    'RAILWAY_BATTERY_SPECS',
    'UNKNOWN_AGENT_ID',
    'BatteryChargingMonitor',
    'H4EnergyAudit',
    'BatteryLedger',
    'BatterySpec',
    'BatteryState',
    'ChargeDirective',
    'OpportunityChargingPolicy',
    'battery_spec_for_class',
]

CHARGE_REASON_BELOW_THRESHOLD = 'soc_below_threshold'
CHARGE_REASON_TOP_UP = 'top_up'
UNKNOWN_AGENT_ID = -1

_SECONDS_PER_HOUR = 3600.0
_EPS = 1e-9


def _finite_float(value: Any, default: float) -> float:
    """把任意输入转成有限浮点数；不可转换或非有限时返回 ``default``。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if isfinite(number) else default


def _non_negative(value: Any) -> float:
    """裁剪到非负区间（非有限输入回落 0.0）。"""
    return max(0.0, _finite_float(value, 0.0))


def _clip_unit(value: Any) -> float:
    """把 SoC 之类的比值裁剪到 ``[0, 1]``（非有限输入回落 0.0）。"""
    return min(max(_finite_float(value, 0.0), 0.0), 1.0)


def _agent_key(value: Any) -> int:
    """把载体标识规整成整数；不可转换时抛 ``TypeError``。"""
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise TypeError(f'agent_id 必须是整数: {value!r}') from error


def _read_raw(source: Any, names: tuple[str, ...]) -> Any:
    """按名字顺序读取映射键或对象属性；都缺失时返回 ``None``（只读，不写入）。"""
    for name in names:
        if isinstance(source, Mapping):
            if name in source:
                return source[name]
            continue
        if hasattr(source, name):
            return getattr(source, name)
    return None


@dataclass(frozen=True)
class BatterySpec:
    """一块电池的能量口径；构造时拒绝非正数、非有限值与非法 SoC 阈值。"""

    capacity_kwh: float
    drain_kwh_per_m: float
    idle_drain_kw: float
    charge_kw: float
    reserve_soc: float = 0.20
    target_soc: float = 0.90
    #: W2 additive field: kWh per metre while hauling a loaded chassis.  `None`
    #: (the default) keeps the historical behaviour, i.e. loaded == empty.
    loaded_drain_kwh_per_m: float | None = None

    def __post_init__(self) -> None:
        for name in ('capacity_kwh', 'drain_kwh_per_m', 'idle_drain_kw', 'charge_kw', 'reserve_soc',
                     'target_soc'):
            if not isfinite(_finite_float(getattr(self, name), float('nan'))):
                raise ValueError(f'蓄电池参数 {name} 必须是有限数')
        if self.capacity_kwh <= 0.0:
            raise ValueError('capacity_kwh 必须为正数')
        if self.drain_kwh_per_m <= 0.0:
            raise ValueError('drain_kwh_per_m 必须为正数')
        if self.charge_kw <= 0.0:
            raise ValueError('charge_kw 必须为正数')
        if self.idle_drain_kw < 0.0:
            raise ValueError('idle_drain_kw 不得为负')
        if not 0.0 <= self.reserve_soc < self.target_soc <= 1.0:
            raise ValueError('SoC 阈值必须满足 0 <= reserve_soc < target_soc <= 1')
        loaded = self.loaded_drain_kwh_per_m
        if loaded is not None:
            try:
                value = float(loaded)
            except (TypeError, ValueError) as error:
                raise ValueError('loaded_drain_kwh_per_m 必须是有限数') from error
            if not isfinite(value):
                raise ValueError('loaded_drain_kwh_per_m 必须是有限数')
            if value < float(self.drain_kwh_per_m):
                raise ValueError('loaded_drain_kwh_per_m 不得小于 drain_kwh_per_m')
            object.__setattr__(self, 'loaded_drain_kwh_per_m', value)

    def effective_drain_kwh_per_m(self, loaded: bool = False) -> float:
        """Per-metre drain for the requested haulage state (kWh/m).

        ``loaded=True`` uses :attr:`loaded_drain_kwh_per_m` when it is declared
        and falls back to :attr:`drain_kwh_per_m` otherwise, so specs built
        without the additive field keep their historical behaviour.
        """
        if loaded and self.loaded_drain_kwh_per_m is not None:
            return float(self.loaded_drain_kwh_per_m)
        return float(self.drain_kwh_per_m)

    def drain_kwh(self, distance_m: float, dt_s: int, *, loaded: bool = False) -> float:
        """行程 + 待机造成的耗电（kWh）；输入越界时按非负裁剪。"""
        distance = _non_negative(distance_m)
        seconds = _non_negative(dt_s)
        return (distance * self.effective_drain_kwh_per_m(loaded)
                + self.idle_drain_kw * seconds / _SECONDS_PER_HOUR)

    def next_energy_kwh(self, energy_kwh: float, *, distance_m: float, dt_s: float,
                        loaded: bool = False, charging: bool = False) -> float:
        """One-tick transition ``B' = min(C, B - d*k + (z*Pc - Pi)*dt/3600)``.

        ``k`` is the loaded/empty per-metre drain, ``z`` is 1 while the pack is
        on a charger and 0 otherwise, and the result is capped at capacity only:
        a pack may be driven to a *negative* raw energy on purpose so floor
        breach accounting stays exact (only the reported SoC is clipped).
        """
        energy = _finite_float(energy_kwh, 0.0)
        distance = _non_negative(distance_m)
        seconds = _non_negative(dt_s)
        charge_kwh = self.charge_kw * seconds / _SECONDS_PER_HOUR if charging else 0.0
        idle_kwh = self.idle_drain_kw * seconds / _SECONDS_PER_HOUR
        return min(self.capacity_kwh,
                   energy - distance * self.effective_drain_kwh_per_m(loaded) + charge_kwh - idle_kwh)

    def charge_energy_kwh(self, dt_s: int) -> float:
        """充电 ``dt_s`` 秒可注入的电量（kWh）；实际上限由账本按目标 SoC 截断。"""
        return self.charge_kw * _non_negative(dt_s) / _SECONDS_PER_HOUR

    def as_record(self) -> dict[str, Any]:
        """输出 JSON 安全的字典（浮点保留 6 位小数）。"""
        return {
            'capacity_kwh': round(self.capacity_kwh, 6),
            'drain_kwh_per_m': round(self.drain_kwh_per_m, 6),
            'idle_drain_kw': round(self.idle_drain_kw, 6),
            'charge_kw': round(self.charge_kw, 6),
            'reserve_soc': round(_clip_unit(self.reserve_soc), 6),
            'target_soc': round(_clip_unit(self.target_soc), 6),
            'loaded_drain_kwh_per_m': (
                None if self.loaded_drain_kwh_per_m is None
                else round(float(self.loaded_drain_kwh_per_m), 6)
            ),
        }


@dataclass
class BatteryState:
    """一个载体的电量状态；``last_update_s`` 是累计推进的仿真秒数。"""

    agent_id: int
    soc: float
    distance_m: float = 0.0
    charged_kwh: float = 0.0
    last_update_s: float = 0.0
    #: Exact raw pack energy (kWh); may go negative when a vehicle is driven
    #: below the reserve floor.  ``None`` means "derive from ``soc``".
    energy_kwh: float | None = None
    consumed_kwh: float = 0.0


class BatteryLedger:
    """按 ``agent_id`` 记账的确定性 SoC 账本（纯标准库、无时钟依赖）。"""

    def __init__(self) -> None:
        self._specs: dict[int, BatterySpec] = {}
        self._states: dict[int, BatteryState] = {}
        #: Number of ``consume`` calls whose *raw* energy landed below
        #: ``reserve_soc * capacity_kwh`` (exact accounting, never clamped).
        self.soc_floor_breaches: int = 0
        self._floor_breaches_by_agent: dict[int, int] = {}
        # Optional streaming provenance hook.  It is inert unless H4 explicitly
        # attaches an observer; the historical ledger API and calculations stay intact.
        self.energy_event_count = 0
        self._energy_observer: Callable[[Mapping[str, Any]], None] | None = None

    def set_energy_observer(
        self, observer: Callable[[Mapping[str, Any]], None] | None,
    ) -> None:
        """Attach the single opt-in raw-energy observer used by the H4 audit."""
        if observer is not None and not callable(observer):
            raise TypeError('energy observer must be callable or None')
        self._energy_observer = observer

    def _emit_energy_event(self, kind: str, agent_id: int, spec: BatterySpec,
                           **fields: Any) -> None:
        self.energy_event_count += 1
        if self._energy_observer is None:
            return
        event = {
            'sequence': self.energy_event_count,
            'kind': kind,
            'agent_id': int(agent_id),
            'capacity_kwh': float(spec.capacity_kwh),
            'reserve_energy_kwh': float(spec.reserve_soc * spec.capacity_kwh),
            **fields,
        }
        self._energy_observer(event)

    def register(self, agent_id: int, spec: BatterySpec, *, initial_soc: float = 1.0) -> BatteryState:
        """登记（或重置）一个载体的电池；``initial_soc`` 被裁剪到 ``[0, 1]``。

        重复登记同一个 ``agent_id`` 等于重置该载体的里程、入账电量与时间戳。
        """
        if not isinstance(spec, BatterySpec):
            raise TypeError('spec 必须是 BatterySpec')
        key = _agent_key(agent_id)
        state = BatteryState(agent_id=key, soc=_clip_unit(initial_soc))
        state.energy_kwh = state.soc * spec.capacity_kwh
        self._specs[key] = spec
        self._states[key] = state
        self._floor_breaches_by_agent[key] = 0
        self._emit_energy_event(
            'initial', key, spec,
            raw_before_kwh=None,
            raw_after_kwh=state.energy_kwh,
            expected_delta_kwh=None,
            actual_delta_kwh=None,
        )
        return state

    def registered(self) -> tuple[int, ...]:
        """已登记的 ``agent_id``，升序。"""
        return tuple(sorted(self._states))

    def spec(self, agent_id: int) -> BatterySpec:
        """取该载体的电池口径；未登记抛 ``KeyError``。"""
        key = _agent_key(agent_id)
        if key not in self._specs:
            raise KeyError(f'未登记的 agent_id: {key}')
        return self._specs[key]

    def state(self, agent_id: int) -> BatteryState:
        """取该载体的状态对象（只读用途；外部修改不属本模块契约）；未登记抛 ``KeyError``。"""
        key = _agent_key(agent_id)
        if key not in self._states:
            raise KeyError(f'未登记的 agent_id: {key}')
        return self._states[key]

    def soc(self, agent_id: int) -> float:
        """返回当前 SoC（``[0, 1]``）；未登记抛 ``KeyError``。"""
        return self.state(agent_id).soc

    def consume(self, agent_id: int, *, distance_m: float, dt_s: float,
                loaded: bool = False) -> float:
        """按行程与待机时长扣电，返回扣减后的 SoC（clip 到 ``[0, 1]``）。

        ``loaded=True`` 时按 :attr:`BatterySpec.loaded_drain_kwh_per_m` 计费（载重
        运输），否则按空载 ``drain_kwh_per_m``。``dt_s`` 或 ``distance_m`` 为负抛
        ``ValueError``。真实能量 ``energy_kwh`` 保留精确值（可为负），只有在原始能量
        低于 ``reserve_soc * capacity_kwh`` 时累加 ``soc_floor_breaches``；对外
        汇报的 ``soc`` 仍然裁剪到 ``[0, 1]``，保证 JSON 安全。
        """
        if not isfinite(dt_s) or dt_s < 0:
            raise ValueError('dt_s 必须是非负有限数')
        if not isfinite(distance_m) or distance_m < 0:
            raise ValueError('distance_m 必须是非负有限数')
        state = self.state(agent_id)
        spec = self.spec(agent_id)
        drained = spec.drain_kwh(distance_m, dt_s, loaded=loaded)
        state.consumed_kwh = round(_non_negative(state.consumed_kwh) + drained, 6)
        base = self._base_energy(state, spec)
        raw = base - drained
        state.energy_kwh = raw
        if raw + _EPS < spec.reserve_soc * spec.capacity_kwh:
            self.soc_floor_breaches += 1
            self._floor_breaches_by_agent[state.agent_id] = (
                self._floor_breaches_by_agent.get(state.agent_id, 0) + 1)
        state.soc = _clip_unit(raw / spec.capacity_kwh)
        state.distance_m = round(_non_negative(state.distance_m) + _non_negative(distance_m), 6)
        state.last_update_s = round(state.last_update_s + float(dt_s), 9)
        self._emit_energy_event(
            'consume', state.agent_id, spec,
            raw_before_kwh=base,
            raw_after_kwh=raw,
            expected_delta_kwh=-drained,
            actual_delta_kwh=raw - base,
            distance_m=float(distance_m),
            dt_s=float(dt_s),
            loaded=bool(loaded),
        )
        return state.soc

    def charge(self, agent_id: int, *, dt_s: float, count_elapsed: bool = True) -> float:
        """充电 ``dt_s`` 秒（不超过 ``target_soc``），返回充电后的 SoC。

        ``dt_s`` 为负抛 ``ValueError``；已高于 ``target_soc`` 的电池不会被反向放电，
        ``charged_kwh`` 只累计真正注入的电量。
        """
        if not isfinite(dt_s) or dt_s < 0:
            raise ValueError('dt_s 必须是非负有限数')
        state = self.state(agent_id)
        spec = self.spec(agent_id)
        raw = self._base_energy(state, spec)
        ceiling = spec.target_soc * spec.capacity_kwh
        updated = max(raw, min(ceiling, raw + spec.charge_energy_kwh(dt_s)))
        stored = max(0.0, updated - raw)
        state.charged_kwh = round(_non_negative(state.charged_kwh) + stored, 6)
        state.energy_kwh = updated
        state.soc = _clip_unit(updated / spec.capacity_kwh)
        if count_elapsed:
            state.last_update_s = round(state.last_update_s + float(dt_s), 9)
        self._emit_energy_event(
            'charge', state.agent_id, spec,
            raw_before_kwh=raw,
            raw_after_kwh=updated,
            expected_delta_kwh=spec.charge_energy_kwh(dt_s),
            actual_delta_kwh=updated - raw,
            distance_m=0.0,
            dt_s=float(dt_s),
            loaded=False,
        )
        return state.soc

    def snapshot(self) -> tuple[dict[str, Any], ...]:
        """按 ``agent_id`` 升序输出 JSON 安全快照（浮点保留 6 位小数）。"""
        rows: list[dict[str, Any]] = []
        for key in sorted(self._states):
            state = self._states[key]
            spec = self._specs[key]
            rows.append({
                'agent_id': state.agent_id,
                'soc': round(_clip_unit(state.soc), 6),
                'distance_m': round(_non_negative(state.distance_m), 6),
                'charged_kwh': round(_non_negative(state.charged_kwh), 6),
                'last_update_s': round(state.last_update_s, 6),
                'reserve_soc': round(_clip_unit(spec.reserve_soc), 6),
                'target_soc': round(_clip_unit(spec.target_soc), 6),
            })
        return tuple(rows)

    def total_consumed_kwh(self) -> float:
        return round(sum(_non_negative(state.consumed_kwh) for state in self._states.values()), 6)

    def shortfalls(self, reserve: bool = True) -> tuple[int, ...]:
        """电量告警：``reserve=True`` 报低于预留 SoC 的载体，``False`` 只报已耗尽者（升序）。"""
        alerts: list[int] = []
        for key in sorted(self._states):
            state = self._states[key]
            if reserve:
                if state.soc + _EPS < _clip_unit(self._specs[key].reserve_soc):
                    alerts.append(key)
            elif state.soc <= 0.0:
                alerts.append(key)
        return tuple(alerts)

    # ----------------------------------------------------- W2 精确能量与行程估算

    @staticmethod
    def _base_energy(state: BatteryState, spec: BatterySpec) -> float:
        """Resolve the authoritative raw energy of one state (kWh).

        ``soc`` stays the public, clipped field, so a caller that assigns
        ``state.soc`` directly stays authoritative: whenever the stored raw
        energy no longer agrees with the clipped SoC, the SoC wins and the raw
        energy is re-derived from it.
        """
        energy = state.energy_kwh
        if energy is None:
            return _clip_unit(state.soc) * spec.capacity_kwh
        clipped = _clip_unit(energy / spec.capacity_kwh)
        if abs(clipped - _clip_unit(state.soc)) > _EPS:
            return _clip_unit(state.soc) * spec.capacity_kwh
        return energy

    @property
    def floor_breaches(self) -> int:
        """Alias of :attr:`soc_floor_breaches` (exact raw-energy floor breaks)."""
        return self.soc_floor_breaches

    def energy_kwh(self, agent_id: int) -> float:
        """Exact raw pack energy in kWh (negative once the pack is driven dry)."""
        key = _agent_key(agent_id)
        return self._base_energy(self.state(key), self.spec(key))

    def floor_breach_agents(self) -> tuple[int, ...]:
        """``agent_id`` values that ever dropped below their reserve floor (ascending)."""
        return tuple(sorted(key for key, count in self._floor_breaches_by_agent.items() if count))

    def estimated_trip_soc(self, agent_id: int, distance_m: float, *,
                           loaded: bool = False) -> float:
        """SoC after ``distance_m`` of haulage, without mutating the ledger.

        Uses the loaded or empty per-metre drain of the registered spec and
        clips the projection to ``[0, 1]`` (a projection, never an accounting
        entry: no floor-breach counter is touched).
        """
        state = self.state(agent_id)
        spec = self.spec(agent_id)
        energy = self._base_energy(state, spec)
        energy -= spec.effective_drain_kwh_per_m(loaded) * _non_negative(distance_m)
        return _clip_unit(energy / spec.capacity_kwh)


def _audit_json_value(value: Any) -> Any:
    """Convert transient audit data to deterministic, finite JSON values."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        return value if isfinite(value) else {'non_finite_float': str(value)}
    if isinstance(value, Mapping):
        return {str(key): _audit_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_audit_json_value(item) for item in value]
    return {'unavailable_type': type(value).__name__}


def _audit_number(value: Any) -> float | None:
    value_type = type(value)
    if value_type is float:
        return value if isfinite(value) else None
    if value_type is int:
        return float(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if isfinite(number) else None


def _below_reserve(energy: float | None, reserve: float | None) -> bool:
    return energy is not None and reserve is not None and energy + _EPS < reserve


class H4EnergyAudit:
    """Bounded, streaming raw-energy provenance for opt-in H4 acceptance.

    The reducer hashes every clock tick and ledger event, but retains only fleet
    summaries, the first integrity failure, and the first reserve crossing.
    Reserve history is sticky: charging after a dip cannot certify the run.
    """

    def __init__(self) -> None:
        self._digest = sha256()
        self._event_count = 0
        self._tick_count = 0
        self._last_sequence = 0
        self._observation_start_s: float | None = None
        self._last_tick_end_s: float | None = None
        self._agents: dict[int, dict[str, Any]] = {}
        self._late_initial: set[int] = set()
        self._duplicate_initial: set[int] = set()
        self._missing_initial: set[int] = set()
        self._integrity_errors = 0
        self._clock_errors = 0
        self._raw_continuity_errors = 0
        self._sequence_errors = 0
        self._first_integrity_error: dict[str, Any] | None = None
        self._breach_count = 0
        self._crossing_count = 0
        self._breach_agents: set[int] = set()
        self._first_crossing: dict[str, Any] | None = None
        self._first_crossing_key: tuple[float, int, int] | None = None
        self._debit_count = 0
        self._recovery_count = 0
        self._zero_delta_count = 0
        self._transition_seen = False

    def _hash(self, kind: str, payload: Mapping[str, Any]) -> None:
        try:
            encoded = _AUDIT_JSON_ENCODER.encode(
                {'stream_kind': kind, 'payload': payload},
            ).encode('utf-8')
        except (TypeError, ValueError):
            row = {'stream_kind': kind, 'payload': _audit_json_value(payload)}
            encoded = _AUDIT_JSON_ENCODER.encode(row).encode('utf-8')
        self._digest.update(len(encoded).to_bytes(8, 'big'))
        self._digest.update(encoded)

    def _error(self, code: str, **detail: Any) -> None:
        self._integrity_errors += 1
        if self._first_integrity_error is None:
            self._first_integrity_error = _audit_json_value({'code': code, **detail})

    @staticmethod
    def _new_agent(agent_id: int, event: Mapping[str, Any]) -> dict[str, Any]:
        return {
            'agent_id': agent_id,
            'capacity_kwh': _audit_number(event.get('capacity_kwh')),
            'reserve_energy_kwh': _audit_number(event.get('reserve_energy_kwh')),
            'initial_raw_energy_kwh': None,
            'minimum_raw_energy_kwh': None,
            'minimum_raw_soc': None,
            'minimum_time_s': None,
            'final_raw_energy_kwh': None,
            'debit_count': 0,
            'recovery_count': 0,
            'zero_delta_count': 0,
            'raw_reserve_breach_count': 0,
            'reserve_crossing_count': 0,
            '_last_raw_kwh': None,
        }

    def _update_minimum(self, row: dict[str, Any], raw: float | None,
                        time_s: float | None) -> None:
        if raw is None:
            return
        row['final_raw_energy_kwh'] = raw
        row['_last_raw_kwh'] = raw
        current = row['minimum_raw_energy_kwh']
        if current is None or raw < current:
            row['minimum_raw_energy_kwh'] = raw
            capacity = row['capacity_kwh']
            row['minimum_raw_soc'] = raw / capacity if capacity else None
            row['minimum_time_s'] = time_s

    def _record_crossing(self, event: Mapping[str, Any], crossing_type: str,
                         row: dict[str, Any]) -> None:
        agent_id = int(event['agent_id'])
        sequence = int(event['sequence'])
        context = event.get('context')
        context = context if isinstance(context, Mapping) else {}
        time_s = _audit_number(context.get('time_s'))
        expected = _audit_number(event.get('expected_delta_kwh'))
        actual = _audit_number(event.get('actual_delta_kwh'))
        detail = {
            'crossing_type': crossing_type,
            'trace_sequence': sequence,
            'time_s': time_s,
            'time_unavailable_reason': None if time_s is not None else 'engine time signal unavailable',
            'vehicle_id': agent_id,
            'source': context.get('source'),
            'resource': context.get('resource'),
            'job_id': context.get('job_id'),
            'job_unavailable_reason': context.get('job_unavailable_reason'),
            'commitment': context.get('commitment'),
            'commitment_unavailable_reason': context.get('commitment_unavailable_reason'),
            'raw_before_kwh': _audit_number(event.get('raw_before_kwh')),
            'raw_after_kwh': _audit_number(event.get('raw_after_kwh')),
            'reserve_energy_kwh': _audit_number(event.get('reserve_energy_kwh')),
            'expected_draw_kwh': -expected if expected is not None and expected < 0 else None,
            'actual_draw_kwh': -actual if actual is not None and actual < 0 else None,
            'expected_draw_unavailable_reason': (
                None if expected is not None and expected < 0 else 'not an observable debit event'
            ),
            'actual_draw_unavailable_reason': (
                None if actual is not None and actual < 0 else 'not an observable debit event'
            ),
            'charger_status': context.get('charger_status'),
            'charger_status_unavailable_reason': context.get('charger_status_unavailable_reason'),
            'agent_availability': context.get('agent_availability'),
            'missing_signals': list(context.get('missing_signals', ())),
        }
        key = (time_s if time_s is not None else float('inf'), agent_id, sequence)
        if self._first_crossing_key is None or key < self._first_crossing_key:
            self._first_crossing_key = key
            self._first_crossing = _audit_json_value(detail)
        row['raw_reserve_breach_count'] += 1
        if crossing_type != 'below_reserve_continuation':
            row['reserve_crossing_count'] += 1

    def observe(self, event: Mapping[str, Any]) -> None:
        """Consume one ledger event without retaining the event stream."""
        self._hash('energy', event)
        self._event_count += 1
        sequence = event.get('sequence')
        if type(sequence) is not int or sequence != self._last_sequence + 1:
            self._sequence_errors += 1
            self._error('energy_sequence_gap', expected=self._last_sequence + 1, actual=sequence)
        if type(sequence) is int:
            self._last_sequence = sequence
        agent_id = event.get('agent_id')
        if type(agent_id) is not int:
            self._error('invalid_agent_id', agent_id=agent_id)
            return
        kind = event.get('kind')
        context = event.get('context')
        context = context if isinstance(context, Mapping) else {}
        time_s = _audit_number(context.get('time_s'))
        before = _audit_number(event.get('raw_before_kwh'))
        after = _audit_number(event.get('raw_after_kwh'))
        if event.get('raw_after_kwh') is not None and after is None:
            self._error('non_finite_raw_energy', agent_id=agent_id, sequence=sequence)
        row = self._agents.get(agent_id)
        if kind == 'initial':
            if row is not None:
                self._duplicate_initial.add(agent_id)
                self._error('duplicate_initial_state', agent_id=agent_id)
            else:
                row = self._new_agent(agent_id, event)
                self._agents[agent_id] = row
                row['initial_raw_energy_kwh'] = after
            if self._tick_count or self._transition_seen:
                self._late_initial.add(agent_id)
                self._error('late_initial_state', agent_id=agent_id, time_s=time_s)
            if self._observation_start_s is None:
                self._observation_start_s = time_s
        else:
            self._transition_seen = True
            if row is None:
                self._missing_initial.add(agent_id)
                self._error('missing_initial_state', agent_id=agent_id, sequence=sequence)
                row = self._new_agent(agent_id, event)
                self._agents[agent_id] = row
            previous = row['_last_raw_kwh']
            if previous is not None and before is not None and abs(previous - before) > _EPS:
                self._raw_continuity_errors += 1
                self._error(
                    'raw_energy_discontinuity', agent_id=agent_id,
                    expected_before=previous, actual_before=before, sequence=sequence,
                )
        if row is None:  # defensive: a duplicate initial still has its original row
            row = self._agents[agent_id]
        self._update_minimum(row, after, time_s)
        actual = _audit_number(event.get('actual_delta_kwh'))
        if kind != 'initial':
            if actual is not None and actual < 0.0:
                self._debit_count += 1
                row['debit_count'] += 1
            elif actual is not None and actual > 0.0:
                self._recovery_count += 1
                row['recovery_count'] += 1
            else:
                self._zero_delta_count += 1
                row['zero_delta_count'] += 1
        reserve = _audit_number(event.get('reserve_energy_kwh'))
        if _below_reserve(after, reserve):
            self._breach_count += 1
            self._breach_agents.add(agent_id)
            if kind == 'initial':
                crossing_type = 'initial_below_reserve'
                self._crossing_count += 1
            elif not _below_reserve(before, reserve):
                crossing_type = 'downward_reserve_crossing'
                self._crossing_count += 1
            else:
                crossing_type = 'below_reserve_continuation'
            self._record_crossing(event, crossing_type, row)

    def advance(self, start_s: float, end_s: float) -> None:
        """Observe one contiguous engine clock interval, including empty ticks."""
        payload = {'start_s': start_s, 'end_s': end_s, 'tick': self._tick_count + 1}
        self._hash('clock', payload)
        self._tick_count += 1
        start = _audit_number(start_s)
        end = _audit_number(end_s)
        if start is None or end is None or end <= start:
            self._clock_errors += 1
            self._error('invalid_clock_interval', start_s=start_s, end_s=end_s)
            return
        if self._observation_start_s is None:
            self._observation_start_s = start
        expected = self._last_tick_end_s
        if expected is None:
            expected = self._observation_start_s
        if abs(start - expected) > _EPS:
            self._clock_errors += 1
            self._error('clock_continuity_gap', expected_start=expected, actual_start=start)
        self._last_tick_end_s = end

    def report(self, *, engine_now_s: float | None, expected_agents: Iterable[int],
               ledger_event_count: int) -> dict[str, Any]:
        """Return a finite JSON snapshot; incomplete evidence never accepts."""
        expected = sorted(set(expected_agents))
        expected_set = set(expected)
        initial_set = {
            agent_id for agent_id, row in self._agents.items()
            if row['initial_raw_energy_kwh'] is not None
        }
        missing = sorted(expected_set - initial_set)
        unexpected = sorted(initial_set - expected_set)
        now = _audit_number(engine_now_s)
        if now is None:
            now = self._last_tick_end_s
        final_clock_complete = bool(
            self._tick_count and now is not None and self._last_tick_end_s is not None
            and abs(self._last_tick_end_s - now) <= _EPS
        )
        coverage_complete = bool(
            expected and not missing and not unexpected and not self._late_initial
            and not self._duplicate_initial and not self._missing_initial
        )
        ledger_complete = type(ledger_event_count) is int and ledger_event_count == self._event_count
        trace_complete = bool(
            coverage_complete and ledger_complete and final_clock_complete
            and not self._integrity_errors
        )
        reasons = []
        if not expected:
            reasons.append('no expected fleet agents observed')
        if missing:
            reasons.append(f'missing initial state for agents {missing}')
        if unexpected:
            reasons.append(f'initial-state agents absent from final fleet {unexpected}')
        if self._late_initial:
            reasons.append(f'late initial state for agents {sorted(self._late_initial)}')
        if self._duplicate_initial:
            reasons.append(f'duplicate initial state for agents {sorted(self._duplicate_initial)}')
        if self._missing_initial:
            reasons.append(f'transitions without initial state for agents {sorted(self._missing_initial)}')
        if not ledger_complete:
            reasons.append('ledger and observed energy event counts differ')
        if self._integrity_errors:
            reasons.append(f'{self._integrity_errors} trace integrity errors')
        if not self._tick_count:
            reasons.append('no engine clock advance observed')
        elif not final_clock_complete:
            reasons.append('energy trace does not extend to the reported engine time')
        per_agent = {}
        for agent_id in sorted(self._agents):
            row = self._agents[agent_id]
            per_agent[str(agent_id)] = _audit_json_value({
                key: value for key, value in row.items() if not key.startswith('_')
            })
        accepted = trace_complete and self._breach_count == 0
        return {
            'enabled': True,
            'schema_version': 'h4-energy-audit/1',
            'accepted': accepted,
            'acceptance_unavailable_reason': None if trace_complete else '; '.join(reasons),
            'acceptance_rejected_reason': (
                None if accepted else 'raw reserve breach observed' if trace_complete
                else '; '.join(reasons)
            ),
            'trace_complete': trace_complete,
            'trace_unavailable_reason': None if trace_complete else '; '.join(reasons),
            'trace_sha256': self._digest.hexdigest(),
            'observation_start_s': self._observation_start_s,
            'observed_through_s': self._last_tick_end_s,
            'coverage': {
                'complete': coverage_complete,
                'expected_agent_count': len(expected),
                'initial_state_count': len(initial_set),
                'expected_agents': expected,
                'missing_initial_agents': missing,
                'unexpected_agents': unexpected,
                'late_initial_agents': sorted(self._late_initial),
                'duplicate_initial_agents': sorted(self._duplicate_initial),
                'transition_without_initial_agents': sorted(self._missing_initial),
            },
            'continuity': {
                'complete': final_clock_complete and not self._clock_errors,
                'clock_tick_count': self._tick_count,
                'clock_error_count': self._clock_errors,
                'raw_energy_error_count': self._raw_continuity_errors,
                'sequence_error_count': self._sequence_errors,
            },
            'event_count': self._event_count,
            'ledger_event_count': ledger_event_count,
            'debit_event_count': self._debit_count,
            'recovery_event_count': self._recovery_count,
            'zero_delta_event_count': self._zero_delta_count,
            'raw_reserve_breach_count': self._breach_count,
            'reserve_crossing_count': self._crossing_count,
            'reserve_breach_agents': sorted(self._breach_agents),
            'first_crossing': self._first_crossing,
            'first_crossing_unavailable_reason': (
                None if self._first_crossing is not None else 'no raw reserve crossing observed'
            ),
            'per_agent': per_agent,
            'integrity_error_count': self._integrity_errors,
            'first_integrity_error': self._first_integrity_error,
        }


@dataclass(frozen=True)
class ChargeDirective:
    """一次机会充电建议：哪个载体、去哪个充电位、为什么、当时 SoC 是多少。"""

    agent_id: int
    berth: str
    reason: str
    soc: float

    def __post_init__(self) -> None:
        object.__setattr__(self, 'agent_id', _agent_key(self.agent_id))
        object.__setattr__(self, 'berth', str(self.berth).strip())
        object.__setattr__(self, 'reason', str(self.reason).strip())
        object.__setattr__(self, 'soc', _clip_unit(self.soc))

    def as_record(self) -> dict[str, Any]:
        """输出 JSON 安全的字典（浮点保留 6 位小数）。"""
        return {
            'agent_id': self.agent_id,
            'berth': self.berth,
            'reason': self.reason,
            'soc': round(self.soc, 6),
        }


def _idle_seconds(agent: Any, now_s: int) -> float | None:
    """读取载体空闲时长；未声明空闲信息时返回 ``None``（视为不构成限制）。"""
    explicit = _read_raw(agent, ('idle_s', 'idle_seconds'))
    if explicit is not None:
        return _non_negative(explicit)
    since = _read_raw(agent, ('idle_since_s', 'last_active_s', 'free_since_s'))
    if since is not None:
        return max(0.0, _finite_float(now_s, 0.0) - _finite_float(since, 0.0))
    return None


def _directive_agent_id(agent: Any) -> int:
    """读取载体标识；没有 id 时返回哨兵 ``UNKNOWN_AGENT_ID``（不猜测）。"""
    raw = _read_raw(agent, ('agent_id', 'vehicle_id', 'id'))
    if raw is None:
        return UNKNOWN_AGENT_ID
    try:
        return int(raw)
    except (TypeError, ValueError):
        return UNKNOWN_AGENT_ID


def _occupancy_count(occupancy: Mapping[str, int], berth: str) -> int:
    """读取某个充电位的占用数；缺失或非法一律视为 0。"""
    try:
        return int(occupancy.get(berth, 0))
    except (TypeError, ValueError):
        return 0


class OpportunityChargingPolicy:
    """确定性的机会充电决策器：只挑选充电位，不修改任何状态。"""

    def __init__(
        self,
        chargers: tuple[str, ...],
        *,
        threshold_soc: float = 0.25,
        target_soc: float = 0.90,
        min_idle_s: int = 30,
    ) -> None:
        names = {str(berth).strip() for berth in chargers}
        self.chargers: tuple[str, ...] = tuple(sorted(name for name in names if name))
        self.threshold_soc = _clip_unit(threshold_soc)
        self.target_soc = _clip_unit(target_soc)
        if self.target_soc < self.threshold_soc:
            raise ValueError('target_soc 不得低于 threshold_soc')
        self.min_idle_s = max(0, int(min_idle_s))

    def should_charge(self, agent_id: int, soc: float) -> bool:
        """SoC 严格低于阈值就应充电；``agent_id`` 预留给将来的按车覆盖策略。"""
        return _clip_unit(soc) < self.threshold_soc

    def select(
        self,
        agent: Any,
        soc: float,
        *,
        now_s: int,
        occupancy: Mapping[str, int],
        reserved: set[str] | tuple[str, ...],
    ) -> ChargeDirective | None:
        """按充电位名字升序挑第一个空闲位；不可用时返回 ``None``。

        判断顺序固定：SoC 已达 ``target_soc`` → ``None``；空闲时长不足 ``min_idle_s``
        → ``None``；否则按名字升序找第一个既未占用（``occupancy[berth] >= 1``）也不在
        ``reserved`` 里的充电位。``reason`` 取 ``soc_below_threshold`` 或 ``top_up``。
        """
        current = _clip_unit(soc)
        if current >= self.target_soc:
            return None
        idle_s = _idle_seconds(agent, now_s)
        if idle_s is not None and idle_s < self.min_idle_s:
            return None
        blocked = {str(item).strip() for item in reserved}
        reason = CHARGE_REASON_BELOW_THRESHOLD if current < self.threshold_soc else CHARGE_REASON_TOP_UP
        for berth in self.chargers:
            if berth in blocked or _occupancy_count(occupancy, berth) >= 1:
                continue
            return ChargeDirective(
                agent_id=_directive_agent_id(agent),
                berth=berth,
                reason=reason,
                soc=current,
            )
        return None


class BatteryChargingMonitor:
    """充电观测外观：``enabled=False``（默认）时对账本与被观测对象都没有副作用。"""

    def __init__(self, *, enabled: bool = False) -> None:
        self.enabled = bool(enabled)
        self._records: list[dict[str, Any]] = []
        self._sequence = 0

    def observe(self, ledger: BatteryLedger, directive: ChargeDirective | None) -> dict[str, Any] | None:
        """记录一条充电观察；关闭或没有指令时返回 ``None``，且不读不写账本状态。"""
        if not self.enabled or directive is None:
            return None
        self._sequence += 1
        record = {
            'sequence': self._sequence,
            'agent_id': directive.agent_id,
            'berth': directive.berth,
            'reason': directive.reason,
            'soc': round(directive.soc, 6),
            'ledger_soc': self._ledger_soc(ledger, directive.agent_id),
        }
        self._records.append(record)
        return dict(record)

    def records(self) -> tuple[dict[str, Any], ...]:
        """按（观察序号, ``agent_id``）升序返回只读副本，JSON 安全。"""
        ordered = sorted(self._records, key=lambda row: (row['sequence'], row['agent_id']))
        return tuple(dict(row) for row in ordered)

    @staticmethod
    def _ledger_soc(ledger: BatteryLedger, agent_id: int) -> float | None:
        """读取账本内该载体的 SoC；未登记时返回 ``None``（只看不写）。"""
        try:
            return round(ledger.soc(agent_id), 6)
        except KeyError:
            return None
# ===========================================================================
# W2 (GPT-6.3 Astra): physically calibrated per-class railway battery packs
# ===========================================================================
# Astra pack-side calibration for the five canonical railway chassis classes
# (see ``fleet_taxonomy.RAILWAY_CHASSIS_PROFILES``).  Numbers are pack-side
# curves, not nameplate marketing values: a 12 t bogie hauler carries a 48 kWh
# pack and draws 1.25 Wh/m loaded vs 0.65 Wh/m empty, while the 0.5 t valve
# chassis runs a 6 kWh pack at 0.19/0.10 Wh/m.  Charge power is sized at C/2
# (2 h full pack) on every class so a mandatory bay visit fits inside a break.

DEFAULT_BATTERY_SPEC = BatterySpec(
    capacity_kwh=12.0,
    drain_kwh_per_m=0.00035,
    idle_drain_kw=0.08,
    charge_kw=6.0,
    reserve_soc=0.15,
    target_soc=0.90,
)

RAILWAY_BATTERY_SPECS: dict[str, BatterySpec] = {
    'bogie_heavy': BatterySpec(
        capacity_kwh=48.0,
        drain_kwh_per_m=0.00065,
        loaded_drain_kwh_per_m=0.00125,
        idle_drain_kw=0.35,
        charge_kw=24.0,
        reserve_soc=0.20,
        target_soc=0.90,
    ),
    'wheelset_heavy': BatterySpec(
        capacity_kwh=24.0,
        drain_kwh_per_m=0.00032,
        loaded_drain_kwh_per_m=0.00065,
        idle_drain_kw=0.20,
        charge_kw=12.0,
        reserve_soc=0.20,
        target_soc=0.90,
    ),
    'coupler_medium': BatterySpec(
        capacity_kwh=15.0,
        drain_kwh_per_m=0.00024,
        loaded_drain_kwh_per_m=0.00046,
        idle_drain_kw=0.14,
        charge_kw=7.5,
        reserve_soc=0.18,
        target_soc=0.90,
    ),
    'valve_light': BatterySpec(
        capacity_kwh=6.0,
        drain_kwh_per_m=0.00010,
        loaded_drain_kwh_per_m=0.00019,
        idle_drain_kw=0.07,
        charge_kw=3.0,
        reserve_soc=0.15,
        target_soc=0.90,
    ),
    'asrs_amr': BatterySpec(
        capacity_kwh=3.0,
        drain_kwh_per_m=0.00006,
        loaded_drain_kwh_per_m=0.00010,
        idle_drain_kw=0.05,
        charge_kw=1.5,
        reserve_soc=0.15,
        target_soc=0.90,
    ),
}


def battery_spec_for_class(vehicle_class: str | None,
                           fallback: BatterySpec | None = None) -> BatterySpec:
    """Return the calibrated pack of one railway class (never ``None``).

    Resolution order: canonical railway class name -> its pack in
    :data:`RAILWAY_BATTERY_SPECS`; otherwise ``fallback`` when the caller
    supplied one, otherwise :data:`DEFAULT_BATTERY_SPEC`.  Non-string inputs are
    resolved through :func:`fleet_taxonomy.railway_profile_of`, so a real
    ``VehicleClass`` instance (``Heavy``/``Medium``/``Light``) or an engine
    agent works too.  Unknown / empty names never raise.
    """
    if fallback is not None and not isinstance(fallback, BatterySpec):
        raise TypeError('fallback 必须是 BatterySpec')
    canonical: str | None = None
    if isinstance(vehicle_class, str):
        canonical = normalize_railway_class(vehicle_class)
    elif vehicle_class is not None:
        profile = railway_profile_of(vehicle_class)
        canonical = None if profile is None else profile.canonical_class
    if canonical is not None:
        spec = RAILWAY_BATTERY_SPECS.get(canonical)
        if spec is not None:
            return spec
    return fallback if fallback is not None else DEFAULT_BATTERY_SPEC
