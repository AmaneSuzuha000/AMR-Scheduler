# -*- coding: utf-8 -*-
"""R3 P1.1：统一异构车队的只读类型学（默认关闭的纯增量模块）。

车间里并存的底盘口径不止一种：牵引车（tugger）、叉车（forklift）、通用 AMR、
重型运输（heavy_transport）、巡检（inspection）。本模块把它们归一化成一套
**只读登记表**，供报表、审计和将来的准入检查复用：

* ``normalize_vehicle_class`` 只做字符串归一化（去空白、小写、``-``/空格 → ``_``），
  不认识的名字返回 ``None`` 而不是抛错，因此可以作为"是否认识这类车"的安全探针；
* ``capabilities_of`` 从既有 ``VehicleClass``（``amr_sched.rf_mars.hetero_fleet``）
  实例按只读方式投影出 ``ChassisCapabilities`` 视图，**不修改**任何既有字段；
* ``evaluate`` / ``FleetTaxonomy.compatible`` 把能力视图与任务需求比对，返回
  ``(ok, reason_code)``，reason_code 见 ``REASON_CODES``；
* ``FleetTaxonomy.describe`` 输出 JSON 安全、顺序稳定的车队清单。

设计边界
--------
既有 ``VehicleClass`` 只有 ``name/speed_mps/accel_mps2/capacity/footprint/dock_s/
compatible`` 七个字段，没有转弯半径、没有倒车能力、没有停靠公差，也没有"kg"口径的
载重。因此本模块把 ``capacity`` 当作 ``payload_kg`` 的**未校准代理量**（1:1 直读），
其余未声明字段使用保守默认值（见 ``capabilities_of`` 的文档字符串）。这些默认值只
出现在本模块的视图里，绝不回写既有类。

任何数值都会裁剪到物理合法区间，``NaN``/``inf`` 一律替换成安全默认值，避免外泄到
JSON 报表；所有集合/字典遍历先 ``sorted``，同输入两次调用结果逐字段相同。
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Iterable, Mapping

__all__ = [
    'ALIASES',
    'CANONICAL_CLASSES',
    'REASON_CODES',
    'UNREGISTERED_REASON',
    'ChassisCapabilities',
    'ChassisRequirement',
    'FleetTaxonomy',
    'RailwayChassisProfile',
    'check_physical_payload_fit',
    'capabilities_of',
    'evaluate',
    'normalize_railway_class',
    'normalize_vehicle_class',
    'railway_capabilities_of',
    'railway_profile_of',
    'RAILWAY_AMBIGUOUS_NAMES',
    'RAILWAY_CANONICAL_CLASSES',
    'RAILWAY_CHASSIS_PROFILES',
    'RAILWAY_CLASS_ALIASES',
    'RAILWAY_SCHEMES',
    'RAILWAY_SCHEME_ALIASES',
]

CANONICAL_CLASSES: tuple[str, ...] = (
    'amr',
    'forklift',
    'heavy_transport',
    'inspection',
    'tugger',
)

# 归一化别名表：键是"小写 + 单下划线"形式的归一键，值是 canonical 类名。
# 既有 rf_mars 的 'Heavy' / 'Medium' / 'Light' 三档按口径近似归一（未校准）：
# heavy → heavy_transport，medium/light → 通用 amr。
ALIASES: dict[str, str] = {
    'agv': 'amr',
    'agv_': 'amr',
    'agvs': 'amr',
    'amr': 'amr',
    'amr_': 'amr',
    'amrs': 'amr',
    'autonomous_mobile_robot': 'amr',
    'flt': 'forklift',
    'fork_lift': 'forklift',
    'fork_lifts': 'forklift',
    'forklift': 'forklift',
    'forklift_truck': 'forklift',
    'heavy': 'heavy_transport',
    'heavy_transport': 'heavy_transport',
    'heavy_transports': 'heavy_transport',
    'ht': 'heavy_transport',
    'insp': 'inspection',
    'inspect': 'inspection',
    'inspecting': 'inspection',
    'inspection': 'inspection',
    'inspector': 'inspection',
    'light': 'amr',
    'medium': 'amr',
    'tow_tractor': 'tugger',
    'tractor': 'tugger',
    'tug': 'tugger',
    'tug_': 'tugger',
    'tugger': 'tugger',
    'tuggers': 'tugger',
}

REASON_CODES: tuple[str, ...] = (
    'ok',
    'payload_short',
    'footprint_exceeds',
    'reverse_unsupported',
    'dock_tolerance_insufficient',
)
UNREGISTERED_REASON = 'unregistered_class'
UNREGISTERED_CLASS_LABEL = 'unregistered'

# 能力区间上限（物理合法区间；越界输入按上限裁剪，非有限输入回落默认值）。
_PAYLOAD_CEILING_KG = 1.0e6
_MAX_SPEED_CEILING_MPS = 10.0
_MIN_TURN_RADIUS_CEILING_M = 60.0
_DOCK_TOLERANCE_CEILING_MM = 1.0e4
_FOOTPRINT_CEILING_UNITS = 64
_DEFAULT_FOOTPRINT_UNITS = 1
# 既有 VehicleClass 没有停靠公差字段：未声明即视为"没有已知约束"，取 1000 mm。
_UNKNOWN_DOCK_TOLERANCE_MM = 1000.0
_EPS = 1e-9


def _finite_float(value: Any, default: float) -> float:
    """把任意输入转成有限浮点数；不可转换或非有限时返回 ``default``。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if isfinite(number) else default


def _clip(value: Any, low: float, high: float, default: float) -> float:
    """把输入裁剪到 ``[low, high]``；非有限输入先回落 ``default`` 再裁剪。"""
    return min(max(_finite_float(value, default), low), high)


def _clip_int(value: Any, low: int, high: int, default: int) -> int:
    """把输入四舍五入成整数并裁剪到 ``[low, high]``；非有限输入回落 ``default``。"""
    return int(round(_clip(value, float(low), float(high), float(default))))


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


def _read_float(source: Any, names: tuple[str, ...], default: float) -> float:
    """读取一个浮点能力字段；缺失或非有限时用 ``default``。"""
    raw = _read_raw(source, names)
    return default if raw is None else _finite_float(raw, default)


def _read_units(source: Any, names: tuple[str, ...], default: int) -> int:
    """读取 footprint 单位数；缺失时按规格用 ``default``（通常为 1）。"""
    raw = _read_raw(source, names)
    return default if raw is None else _clip_int(raw, 1, _FOOTPRINT_CEILING_UNITS, default)


def _read_flag(source: Any, names: tuple[str, ...], default: bool) -> bool:
    """读取一个布尔能力字段；缺失时用 ``default``。"""
    raw = _read_raw(source, names)
    return default if raw is None else bool(raw)


@dataclass(frozen=True)
class ChassisCapabilities:
    """一个底盘类的能力快照；构造时把每个量裁剪到物理合法区间。"""

    footprint_units: int
    max_speed_mps: float
    min_turn_radius_m: float
    payload_kg: float
    can_reverse: bool
    dock_tolerance_mm: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            'footprint_units',
            _clip_int(self.footprint_units, 1, _FOOTPRINT_CEILING_UNITS, _DEFAULT_FOOTPRINT_UNITS),
        )
        object.__setattr__(
            self,
            'max_speed_mps',
            _clip(self.max_speed_mps, 0.0, _MAX_SPEED_CEILING_MPS, 0.0),
        )
        object.__setattr__(
            self,
            'min_turn_radius_m',
            _clip(self.min_turn_radius_m, 0.0, _MIN_TURN_RADIUS_CEILING_M, 0.0),
        )
        object.__setattr__(
            self,
            'payload_kg',
            _clip(self.payload_kg, 0.0, _PAYLOAD_CEILING_KG, 0.0),
        )
        object.__setattr__(self, 'can_reverse', bool(self.can_reverse))
        object.__setattr__(
            self,
            'dock_tolerance_mm',
            _clip(self.dock_tolerance_mm, 0.0, _DOCK_TOLERANCE_CEILING_MM, _UNKNOWN_DOCK_TOLERANCE_MM),
        )

    def as_record(self) -> dict[str, Any]:
        """输出 JSON 安全的字典；浮点保留 6 位小数，绝不含 NaN/inf。"""
        return {
            'footprint_units': self.footprint_units,
            'max_speed_mps': round(self.max_speed_mps, 6),
            'min_turn_radius_m': round(self.min_turn_radius_m, 6),
            'payload_kg': round(self.payload_kg, 6),
            'can_reverse': self.can_reverse,
            'dock_tolerance_mm': round(self.dock_tolerance_mm, 6),
        }


def normalize_vehicle_class(value: str) -> str | None:
    """把类型名归一化到 canonical 类名；未知别名或非字符串返回 ``None``。

    归一化步骤固定为：去首尾空白 → 小写 → ``-``/空格 变 ``_`` → 查 ``ALIASES``。
    该函数是纯函数，不修改入参，也不抛异常。
    """
    if not isinstance(value, str):
        return None
    key = value.strip().lower().replace('-', '_')
    key = '_'.join(key.split())
    return ALIASES.get(key)


@dataclass(frozen=True)
class ChassisRequirement:
    """一次任务对底盘的最低要求；``None`` 表示该项无约束。"""

    min_payload_kg: float = 0.0
    max_footprint_units: int | None = None
    requires_reverse: bool = False
    min_dock_tolerance_mm: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            'min_payload_kg',
            _clip(self.min_payload_kg, 0.0, _PAYLOAD_CEILING_KG, 0.0),
        )
        object.__setattr__(self, 'requires_reverse', bool(self.requires_reverse))
        if self.max_footprint_units is not None:
            object.__setattr__(
                self,
                'max_footprint_units',
                _clip_int(self.max_footprint_units, 1, _FOOTPRINT_CEILING_UNITS, _DEFAULT_FOOTPRINT_UNITS),
            )
        if self.min_dock_tolerance_mm is not None:
            object.__setattr__(
                self,
                'min_dock_tolerance_mm',
                _clip(self.min_dock_tolerance_mm, 0.0, _DOCK_TOLERANCE_CEILING_MM, 0.0),
            )


def capabilities_of(vehicle: Any) -> ChassisCapabilities:
    """从既有 ``VehicleClass``（或映射）只读投影出能力视图。

    字段映射（全部只读，绝不回写底层对象）：

    * ``footprint_units`` ← ``footprint``（缺失时按规格取 ``1``）
    * ``max_speed_mps`` ← ``speed_mps``
    * ``payload_kg`` ← ``capacity``（未校准代理量，1:1 直读）
    * ``min_turn_radius_m`` ← 未声明，取 ``0.0``（保守：不额外排除任何转弯需求）
    * ``can_reverse`` ← 未声明，取 ``True``（保守：不额外排除任何倒车需求）
    * ``dock_tolerance_mm`` ← 未声明，取 ``1000.0``（视为没有已知约束）
    """
    return ChassisCapabilities(
        footprint_units=_read_units(vehicle, ('footprint_units', 'footprint'), _DEFAULT_FOOTPRINT_UNITS),
        max_speed_mps=_read_float(vehicle, ('max_speed_mps', 'speed_mps'), 0.0),
        min_turn_radius_m=_read_float(vehicle, ('min_turn_radius_m',), 0.0),
        payload_kg=_read_float(vehicle, ('payload_kg', 'capacity'), 0.0),
        can_reverse=_read_flag(vehicle, ('can_reverse',), True),
        dock_tolerance_mm=_read_float(vehicle, ('dock_tolerance_mm',), _UNKNOWN_DOCK_TOLERANCE_MM),
    )


def _evaluate_capabilities(
    capabilities: ChassisCapabilities,
    requirement: ChassisRequirement,
) -> tuple[bool, str]:
    """按固定优先级（载重 → footprint → 倒车 → 停靠公差）比对能力与需求。"""
    if capabilities.payload_kg + _EPS < requirement.min_payload_kg:
        return False, 'payload_short'
    limit = requirement.max_footprint_units
    if limit is not None and capabilities.footprint_units > limit:
        return False, 'footprint_exceeds'
    if requirement.requires_reverse and not capabilities.can_reverse:
        return False, 'reverse_unsupported'
    tolerance = requirement.min_dock_tolerance_mm
    if tolerance is not None and capabilities.dock_tolerance_mm + _EPS < tolerance:
        return False, 'dock_tolerance_insufficient'
    return True, 'ok'


def evaluate(vehicle: Any, requirement: ChassisRequirement) -> tuple[bool, str]:
    """比对单个载体与需求，返回 ``(ok, reason_code)``。

    能力从载体自身字段读取（见 ``capabilities_of``），因此对既有 ``VehicleClass``
    实例可直接使用；未声明的字段按保守默认值处理，不会被误判为不满足。
    """
    if not isinstance(requirement, ChassisRequirement):
        raise TypeError('requirement 必须是 ChassisRequirement')
    return _evaluate_capabilities(capabilities_of(vehicle), requirement)


def _coerce_record(record: Any, canonical: str) -> ChassisCapabilities:
    """把字典登记项摊平成 ``ChassisCapabilities``；未知键忽略，缺失键用默认值。"""
    if not isinstance(record, Mapping):
        raise TypeError(f'类型 {canonical!r} 的登记项必须是 ChassisCapabilities 或字典')
    return ChassisCapabilities(
        footprint_units=record.get('footprint_units', _DEFAULT_FOOTPRINT_UNITS),
        max_speed_mps=record.get('max_speed_mps', 0.0),
        min_turn_radius_m=record.get('min_turn_radius_m', 0.0),
        payload_kg=record.get('payload_kg', 0.0),
        can_reverse=record.get('can_reverse', True),
        dock_tolerance_mm=record.get('dock_tolerance_mm', _UNKNOWN_DOCK_TOLERANCE_MM),
    )


def _identity_key(vehicle: Any) -> str:
    """内容派生的载体标识（无 id 时退回 ``name``），保证排序不依赖输入顺序。"""
    raw = _read_raw(vehicle, ('agent_id', 'vehicle_id', 'id', 'name'))
    return '' if raw is None else str(raw)


class FleetTaxonomy:
    """归一化类型学登记表：canonical 类名 → 能力快照。

    注册表是**只读**的：``capabilities`` / ``class_of`` / ``compatible`` / ``describe``
    都不修改入参，同一输入两次调用结果逐字段相同。``compatible`` 的权威顺序是：

    1. 该类已登记 → 以**类级登记能力**为准（登记表定义了这个类队的准入口径）；
    2. 该类未登记 → 退化为按载具自身能力判定，reason 标成 ``unregistered_class``；
       若判定不通过仍返回真实失败原因，便于排障。

    ``describe`` 是**盘点视图**，始终报告载具自报的能力（``capabilities_of``），只把类名
    取自归一化结果，因此不会被类级登记值掩盖单车差异。
    """

    def __init__(self, entries: Mapping[str, ChassisCapabilities] | None = None) -> None:
        self._entries: dict[str, ChassisCapabilities] = {}
        if entries:
            for name in sorted(entries):
                if name not in CANONICAL_CLASSES:
                    raise ValueError(f'非 canonical 类名: {name!r}')
                self._entries[name] = entries[name]

    @classmethod
    def from_mapping(
        cls,
        mapping: Mapping[str, ChassisCapabilities | Mapping[str, Any]],
    ) -> 'FleetTaxonomy':
        """从 ``{类名: 能力}`` 构造登记表；键先归一化，未知类名抛 ``ValueError``。"""
        entries: dict[str, ChassisCapabilities] = {}
        for raw_name in sorted(mapping):
            canonical = normalize_vehicle_class(raw_name)
            if canonical is None:
                raise ValueError(f'未知车队类型名: {raw_name!r}')
            value = mapping[raw_name]
            if isinstance(value, ChassisCapabilities):
                entries[canonical] = value
            else:
                entries[canonical] = _coerce_record(value, canonical)
        return cls(entries)

    def registered_classes(self) -> tuple[str, ...]:
        """已登记的类型名，按字母序。"""
        return tuple(sorted(self._entries))

    def capabilities(self, name: str) -> ChassisCapabilities | None:
        """先归一化再查登记表；不认识的名字返回 ``None``。"""
        canonical = normalize_vehicle_class(name)
        if canonical is None:
            return None
        return self._entries.get(canonical)

    def class_of(self, vehicle: Any) -> str | None:
        """读取载体自身的类型名并归一化；不认识就返回 ``None``（只读）。"""
        raw = _read_raw(vehicle, ('vehicle_class', 'class_name', 'class', 'name', 'kind'))
        return normalize_vehicle_class(raw) if isinstance(raw, str) else None

    def compatible(self, vehicle: Any, requirement: ChassisRequirement) -> tuple[bool, str]:
        """比对载体与需求；未登记类退化为 ``evaluate`` 并以 ``unregistered_class`` 标注。"""
        if not isinstance(requirement, ChassisRequirement):
            raise TypeError('requirement 必须是 ChassisRequirement')
        canonical = self.class_of(vehicle)
        registered = self._entries.get(canonical) if canonical is not None else None
        if registered is not None:
            return _evaluate_capabilities(registered, requirement)
        ok, reason = evaluate(vehicle, requirement)
        if not ok:
            return False, reason
        return True, UNREGISTERED_REASON

    def describe(self, vehicles: Iterable[Any]) -> tuple[dict[str, Any], ...]:
        """输出 JSON 安全的车队清单，按（类型名, 载体标识, footprint, 速度）升序。

        每行的能力值来自载具自报字段（见 ``capabilities_of``），类名来自归一化；排序键
        全部由内容派生（输入位置只作为完全同质行的兜底 tie-break），因此把同一组载具
        换个输入顺序，输出仍然一致。
        """
        rows: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        for vehicle in vehicles:
            label = self.class_of(vehicle) or UNREGISTERED_CLASS_LABEL
            capabilities = capabilities_of(vehicle)
            speed = round(capabilities.max_speed_mps, 6)
            row = {
                'class': label,
                'footprint_units': capabilities.footprint_units,
                'max_speed_mps': speed,
                'can_reverse': capabilities.can_reverse,
            }
            key = (label, _identity_key(vehicle), capabilities.footprint_units, speed, capabilities.can_reverse)
            rows.append((key, row))
        rows.sort(key=lambda item: item[0])
        return tuple(row for _, row in rows)


# ===========================================================================
# W2 (GPT-6.3 Astra): unified 5-class railway overhaul chassis registry
# ===========================================================================
# The legacy ``CANONICAL_CLASSES`` above is the *intralogistics* vocabulary and
# stays byte-for-byte untouched for backward compatibility.  The railway
# overhaul domain needs a second, physically calibrated registry on top of it:
# five chassis classes with real mass / payload / speed / turn-radius / docking
# numbers, plus an alias table that bridges every legacy naming scheme that
# already exists across the code base (Workshop-F, ``bmf_fj`` /
# ``railway03_slp`` six-graph bundles, ``AdaptiveServoDock`` and the
# ``hetero_fleet`` Heavy/Medium/Light tiers).
#
# Everything in this section is read-only and purely additive: no existing
# symbol changes meaning, and every lookup returns ``None`` instead of raising
# for empty / unknown / ambiguous names.

#: Five canonical railway overhaul chassis classes, ordered from heaviest to
#: lightest (the ladder order *is* the physical ordering contract).
RAILWAY_CANONICAL_CLASSES: tuple[str, ...] = (
    'bogie_heavy',
    'wheelset_heavy',
    'coupler_medium',
    'valve_light',
    'asrs_amr',
)

#: Known legacy naming schemes, sorted for determinism.
RAILWAY_SCHEMES: tuple[str, ...] = (
    'adaptive_servo_dock',
    'bmf_fj',
    'hetero_fleet',
    'railway03_slp',
    'workshop_f',
)

#: Physical ceiling for chassis mass (kg); out-of-range input is clipped.
_MASS_CEILING_KG = 1.0e6

#: Branches served by the four-branch overhaul line plus the ASRS warehouse.
_ASRS_BRANCH = 'asrs_warehouse'

_RAILWAY_IDENTITY: dict[str, str] = {name: name for name in RAILWAY_CANONICAL_CLASSES}

#: Workshop-F scheme (``scenes``/workshop floor naming).
_WORKSHOP_F_ALIASES: dict[str, str] = {
    'Universal_Heavy_AGV': 'bogie_heavy',
    'Wheelset_AGV': 'wheelset_heavy',
    'Flex_Medium_AGV': 'coupler_medium',
    'Light': 'valve_light',
}

#: ``bmf_fj`` and ``railway03_slp`` six-graph bundle naming (same vocabulary).
_BMF_FJ_ALIASES: dict[str, str] = {
    'Bogie_AGV': 'bogie_heavy',
    'bogie_agv': 'bogie_heavy',
    'Heavy_Bogie': 'bogie_heavy',
    'Wheelset_AGV': 'wheelset_heavy',
    'wheelset_agv': 'wheelset_heavy',
    'Coupler_AGV': 'coupler_medium',
    'coupler_agv': 'coupler_medium',
    'Medium': 'coupler_medium',
    'Valve_AGV': 'valve_light',
    'brake_valve_agv': 'valve_light',
    'Light': 'valve_light',
    'ASRS_AGV': 'asrs_amr',
    'asrs_amr': 'asrs_amr',
    'asrs_light': 'asrs_amr',
}

#: ``AdaptiveServoDock`` tonnage-tag naming.
_ADAPTIVE_SERVO_DOCK_ALIASES: dict[str, str] = {
    'bogie_12t': 'bogie_heavy',
    'wheelset_2.7t': 'wheelset_heavy',
    'coupler_1.5t': 'coupler_medium',
    'valve_0.5t': 'valve_light',
    'asrs_light': 'asrs_amr',
}

#: ``hetero_fleet`` three-tier naming.
_HETERO_FLEET_ALIASES: dict[str, str] = {
    'Heavy': 'bogie_heavy',
    'Medium': 'coupler_medium',
    'Light': 'valve_light',
}

#: Per-scheme alias table: canonical self-mappings are always present, so a
#: canonical class name resolves under *every* scheme.
RAILWAY_SCHEME_ALIASES: dict[str, dict[str, str]] = {
    'adaptive_servo_dock': {**_RAILWAY_IDENTITY, **_ADAPTIVE_SERVO_DOCK_ALIASES},
    'bmf_fj': {**_RAILWAY_IDENTITY, **_BMF_FJ_ALIASES},
    'hetero_fleet': {**_RAILWAY_IDENTITY, **_HETERO_FLEET_ALIASES},
    'railway03_slp': {**_RAILWAY_IDENTITY, **_BMF_FJ_ALIASES},
    'workshop_f': {**_RAILWAY_IDENTITY, **_WORKSHOP_F_ALIASES},
}

#: Flat alias table bridging *all five* legacy naming schemes at once.  Keys are
#: the authored spellings; lookups fold case and separators before matching.
RAILWAY_CLASS_ALIASES: dict[str, str] = {}
for _scheme in RAILWAY_SCHEMES:
    for _raw_name, _canonical in RAILWAY_SCHEME_ALIASES[_scheme].items():
        RAILWAY_CLASS_ALIASES.setdefault(_raw_name, _canonical)
del _scheme, _raw_name, _canonical


def _railway_key(value: str) -> str:
    """Fold a raw class name to a comparable key (case/space/dash insensitive)."""
    key = value.strip().lower().replace('-', '_')
    return '_'.join(key.split())


def _railway_ambiguity() -> frozenset[str]:
    """Return folded names that map to more than one canonical class.

    A self-check so that a future alias addition can never silently shadow an
    existing meaning: ambiguous names are resolved to ``None`` (never guessed).
    """
    buckets: dict[str, set[str]] = {}
    for raw_name, canonical in RAILWAY_CLASS_ALIASES.items():
        buckets.setdefault(_railway_key(raw_name), set()).add(canonical)
    return frozenset(name for name, values in buckets.items() if len(values) > 1)


#: Folded alias names that are ambiguous across schemes (empty for the shipped
#: table; kept as an explicit contract for future edits).
RAILWAY_AMBIGUOUS_NAMES: frozenset[str] = _railway_ambiguity()

_RAILWAY_GLOBAL_ALIASES = {
    _railway_key(raw_name): canonical
    for raw_name, canonical in RAILWAY_CLASS_ALIASES.items()
    if _railway_key(raw_name) not in RAILWAY_AMBIGUOUS_NAMES
}


@dataclass(frozen=True)
class RailwayChassisProfile:
    """Physically calibrated chassis profile of one canonical railway class.

    Numbers are clipped to physical ranges on construction (same defensive
    policy as :class:`ChassisCapabilities`), so a hand-built profile can never
    leak ``NaN``/``inf`` into a JSON report.
    """

    canonical_class: str
    legacy_family: str
    base_mass_kg: float
    payload_kg: float
    max_speed_mps: float
    min_turn_radius_m: float
    dock_tolerance_mm: float
    footprint_units: int
    can_reverse: bool
    eligible_branches: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.canonical_class not in RAILWAY_CANONICAL_CLASSES:
            raise ValueError(f'non-canonical railway class: {self.canonical_class!r}')
        object.__setattr__(self, 'legacy_family', str(self.legacy_family).strip())
        object.__setattr__(
            self, 'base_mass_kg', _clip(self.base_mass_kg, 0.0, _MASS_CEILING_KG, 0.0))
        object.__setattr__(
            self, 'payload_kg', _clip(self.payload_kg, 0.0, _PAYLOAD_CEILING_KG, 0.0))
        object.__setattr__(
            self, 'max_speed_mps', _clip(self.max_speed_mps, 0.0, _MAX_SPEED_CEILING_MPS, 0.0))
        object.__setattr__(
            self, 'min_turn_radius_m',
            _clip(self.min_turn_radius_m, 0.0, _MIN_TURN_RADIUS_CEILING_M, 0.0))
        object.__setattr__(
            self, 'dock_tolerance_mm',
            _clip(self.dock_tolerance_mm, 0.0, _DOCK_TOLERANCE_CEILING_MM, 0.0))
        object.__setattr__(
            self, 'footprint_units',
            _clip_int(self.footprint_units, 1, _FOOTPRINT_CEILING_UNITS, _DEFAULT_FOOTPRINT_UNITS))
        object.__setattr__(self, 'can_reverse', bool(self.can_reverse))
        branches: list[str] = []
        for branch in self.eligible_branches or ():
            name = str(branch).strip()
            if name and name not in branches:
                branches.append(name)
        object.__setattr__(self, 'eligible_branches', tuple(branches))

    @property
    def total_mass_kg(self) -> float:
        """Curb mass plus rated payload (kg)."""
        return self.base_mass_kg + self.payload_kg

    def serves(self, branch: str) -> bool:
        """True when this chassis may serve the given overhaul branch."""
        return str(branch).strip() in self.eligible_branches

    def as_record(self) -> dict[str, Any]:
        """JSON-safe dictionary report (floats rounded to 6 decimals)."""
        return {
            'canonical_class': self.canonical_class,
            'legacy_family': self.legacy_family,
            'base_mass_kg': round(self.base_mass_kg, 6),
            'payload_kg': round(self.payload_kg, 6),
            'max_speed_mps': round(self.max_speed_mps, 6),
            'min_turn_radius_m': round(self.min_turn_radius_m, 6),
            'dock_tolerance_mm': round(self.dock_tolerance_mm, 6),
            'footprint_units': self.footprint_units,
            'can_reverse': self.can_reverse,
            'eligible_branches': list(self.eligible_branches),
        }


#: Physical registry for the five canonical railway classes.  Mass ladder is
#: 12 t / 2.7 t / 1.5 t / 0.5 t / 0.8 t as fixed by the W2 contract.
RAILWAY_CHASSIS_PROFILES: dict[str, RailwayChassisProfile] = {
    'bogie_heavy': RailwayChassisProfile(
        canonical_class='bogie_heavy',
        legacy_family='Universal_Heavy_AGV',
        base_mass_kg=12000.0,
        payload_kg=10000.0,
        max_speed_mps=0.6,
        min_turn_radius_m=3.6,
        dock_tolerance_mm=8.0,
        footprint_units=3,
        can_reverse=True,
        eligible_branches=('bogie', 'wheelset', 'coupler', 'brake_valve'),
    ),
    'wheelset_heavy': RailwayChassisProfile(
        canonical_class='wheelset_heavy',
        legacy_family='Wheelset_AGV',
        base_mass_kg=2700.0,
        payload_kg=6000.0,
        max_speed_mps=0.9,
        min_turn_radius_m=2.6,
        dock_tolerance_mm=10.0,
        footprint_units=2,
        can_reverse=True,
        eligible_branches=('wheelset', 'coupler', 'brake_valve'),
    ),
    'coupler_medium': RailwayChassisProfile(
        canonical_class='coupler_medium',
        legacy_family='Flex_Medium_AGV',
        base_mass_kg=1500.0,
        payload_kg=5000.0,
        max_speed_mps=1.0,
        min_turn_radius_m=2.2,
        dock_tolerance_mm=15.0,
        footprint_units=2,
        can_reverse=True,
        eligible_branches=('wheelset', 'coupler', 'brake_valve'),
    ),
    'valve_light': RailwayChassisProfile(
        canonical_class='valve_light',
        legacy_family='Light',
        base_mass_kg=500.0,
        payload_kg=1000.0,
        max_speed_mps=1.5,
        min_turn_radius_m=1.4,
        dock_tolerance_mm=25.0,
        footprint_units=1,
        can_reverse=True,
        eligible_branches=('brake_valve',),
    ),
    'asrs_amr': RailwayChassisProfile(
        canonical_class='asrs_amr',
        legacy_family='ASRS_AGV',
        base_mass_kg=800.0,
        payload_kg=800.0,
        max_speed_mps=1.2,
        min_turn_radius_m=1.1,
        dock_tolerance_mm=5.0,
        footprint_units=1,
        can_reverse=False,
        eligible_branches=(_ASRS_BRANCH,),
    ),
}


def normalize_railway_class(name: str, *, scheme: str | None = None) -> str | None:
    """Normalize one legacy railway class name to a canonical railway class.

    ``scheme`` pins the lookup to one legacy naming scheme (see
    :data:`RAILWAY_SCHEMES`); without it, every scheme is consulted at once and
    a name that means different classes in different schemes resolves to
    ``None`` instead of being guessed.  Non-strings, empty names, unknown names
    and unknown-in-scheme names all return ``None``; an *unknown scheme* is a
    configuration error and raises ``ValueError``.
    """
    if not isinstance(name, str):
        return None
    key = _railway_key(name)
    if not key:
        return None
    if scheme is not None:
        table = RAILWAY_SCHEME_ALIASES.get(str(scheme).strip())
        if table is None:
            raise ValueError(f'unknown railway naming scheme: {scheme!r}')
        for raw_name, canonical in table.items():
            if _railway_key(raw_name) == key:
                return canonical
        return None
    if key in RAILWAY_AMBIGUOUS_NAMES:
        return None
    return _RAILWAY_GLOBAL_ALIASES.get(key)


_RAILWAY_NAME_FIELDS: tuple[str, ...] = (
    'canonical_class',
    'railway_class',
    'vehicle_class',
    'class_name',
    'class',
    'kind',
    'name',
)


def _railway_name_candidates(source: Any) -> tuple[str, ...]:
    """Collect candidate class labels from a mapping/object in fixed order."""
    names: list[str] = []

    def _collect(target: Any) -> None:
        for field in _RAILWAY_NAME_FIELDS:
            raw = _read_raw(target, (field,))
            if isinstance(raw, str) and raw.strip():
                names.append(raw)

    _collect(source)
    nested = _read_raw(source, ('vehicle', 'chassis'))
    if nested is not None and nested is not source:
        _collect(nested)
    return tuple(names)


def railway_profile_of(source: Any, *, scheme: str | None = None) -> RailwayChassisProfile | None:
    """Resolve a profile from a class name, a mapping or any vehicle-like object.

    Accepted inputs: a :class:`RailwayChassisProfile` (returned as-is), a raw
    class string, or any object/mapping exposing ``canonical_class`` /
    ``vehicle_class`` / ``class_name`` / ``class`` / ``kind`` / ``name`` (or a
    nested ``vehicle``/``chassis`` object with those fields).  Unresolvable
    input returns ``None``; nothing is mutated.
    """
    if isinstance(source, RailwayChassisProfile):
        return RAILWAY_CHASSIS_PROFILES.get(source.canonical_class, source)
    if isinstance(source, str):
        canonical = normalize_railway_class(source, scheme=scheme)
        return None if canonical is None else RAILWAY_CHASSIS_PROFILES.get(canonical)
    if source is None:
        return None
    for candidate in _railway_name_candidates(source):
        canonical = normalize_railway_class(candidate, scheme=scheme)
        if canonical is not None:
            return RAILWAY_CHASSIS_PROFILES.get(canonical)
    return None


def check_physical_payload_fit(vehicle_or_profile, component: str,
                               mass_kg: float) -> tuple[bool, str]:
    """Check branch eligibility and an explicit sourced mass against payload rating.

    Callers must supply an explicit positive finite ``mass_kg`` with known domain
    or site provenance; unsourced default component weights are deliberately not
    hardcoded in the runtime registry.
    """
    profile = (vehicle_or_profile if isinstance(vehicle_or_profile, RailwayChassisProfile)
               else railway_profile_of(vehicle_or_profile))
    if profile is None:
        return False, 'unresolved railway chassis profile'
    if not profile.serves(component):
        return False, f'profile {profile.canonical_class} does not serve {component}'
    if isinstance(mass_kg, bool) or not isinstance(mass_kg, (int, float)) or not isfinite(mass_kg) or mass_kg <= 0:
        return False, 'mass_kg must be a finite positive number'
    if float(mass_kg) > profile.payload_kg:
        return False, f'mass {float(mass_kg)} kg exceeds payload {profile.payload_kg} kg'
    return True, 'ok'


def railway_capabilities_of(source: Any, *,
                            scheme: str | None = None) -> ChassisCapabilities | None:
    """Project a railway profile onto the legacy :class:`ChassisCapabilities` view.

    The railway profile already carries every capability field, so the read-only
    projection is a direct field-by-field pass-through; unresolvable input
    returns ``None``.
    """
    profile = railway_profile_of(source, scheme=scheme)
    if profile is None:
        return None
    return capabilities_of(profile)
