# -*- coding: utf-8 -*-
"""R3 P1.1 测试：统一异构车队类型学的归一化、能力投影与确定性。

既有 ``VehicleClass``（``amr_sched.rf_mars.hetero_fleet``）没有倒车能力与停靠公差
字段，相关分支用手工 stub 补齐；其余断言一律跑在真实类实例上。
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from amr_sched.rf_mars.hetero_fleet import CLASSES, HEAVY, LIGHT, MEDIUM, VehicleClass
from amr_sched.unified_runtime.fleet_taxonomy import (
    ALIASES,
    CANONICAL_CLASSES,
    UNREGISTERED_REASON,
    ChassisCapabilities,
    ChassisRequirement,
    FleetTaxonomy,
    capabilities_of,
    evaluate,
    normalize_vehicle_class,
)


@dataclasses.dataclass(frozen=True)
class _ChassisStub:
    """既有 VehicleClass 缺少的字段（倒车/停靠公差）用手工 stub 表达。"""

    name: str
    footprint: int
    speed_mps: float
    capacity: int
    can_reverse: bool
    dock_tolerance_mm: float


TUGGER = VehicleClass('Tugger', 1.0, 0.5, 5, 2, 30, frozenset({'brake_valve'}))
RIGID = _ChassisStub('inspection', 2, 1.1, 30, False, 8.0)


def test_canonical_classes_and_aliases_are_consistent():
    """canonical 类型名按字母序，别名表只指向 canonical 名，且自身可归一化。"""
    assert CANONICAL_CLASSES == tuple(sorted(CANONICAL_CLASSES))
    assert CANONICAL_CLASSES == ('amr', 'forklift', 'heavy_transport', 'inspection', 'tugger')
    assert set(ALIASES.values()) <= set(CANONICAL_CLASSES)
    for canonical in CANONICAL_CLASSES:
        assert normalize_vehicle_class(canonical) == canonical


def test_normalize_vehicle_class_ignores_case_and_separators():
    """空白、大小写、连字符与空格都被折叠，缩写别名按表归一。"""
    assert normalize_vehicle_class('  AMR  ') == 'amr'
    assert normalize_vehicle_class('amr-') == 'amr'
    assert normalize_vehicle_class('Tugger') == 'tugger'
    assert normalize_vehicle_class('AGV') == 'amr'
    assert normalize_vehicle_class('Fork-Lift') == 'forklift'
    assert normalize_vehicle_class('Heavy') == 'heavy_transport'
    assert normalize_vehicle_class('tow tractor') == 'tugger'


def test_normalize_vehicle_class_returns_none_instead_of_raising():
    """未知别名与非法输入返回 None，调用方无需 try/except。"""
    assert normalize_vehicle_class('hovercraft') is None
    assert normalize_vehicle_class('') is None
    assert normalize_vehicle_class('   ') is None
    assert normalize_vehicle_class(None) is None


def test_capabilities_record_clips_and_stays_json_safe():
    """越界/非有限输入被裁剪到合法区间，as_record 可直接 JSON 序列化。"""
    caps = ChassisCapabilities(
        footprint_units=0,
        max_speed_mps=float('nan'),
        min_turn_radius_m=-3.0,
        payload_kg=float('inf'),
        can_reverse=0,
        dock_tolerance_mm=-5.0,
    )
    assert caps.footprint_units == 1
    assert caps.max_speed_mps == 0.0
    assert caps.min_turn_radius_m == 0.0
    assert caps.payload_kg == 0.0
    assert caps.can_reverse is False
    assert caps.dock_tolerance_mm == 0.0
    record = caps.as_record()
    assert set(record) == {
        'footprint_units', 'max_speed_mps', 'min_turn_radius_m', 'payload_kg', 'can_reverse',
        'dock_tolerance_mm',
    }
    json.dumps(record, sort_keys=True, allow_nan=False)
    # 合法输入不被篡改。
    assert ChassisCapabilities(3, 0.6, 2.0, 1200.0, True, 25.0).as_record()['payload_kg'] == 1200.0


def test_capabilities_of_projects_real_vehicle_class_read_only():
    """能力视图从真实 VehicleClass 字段读取，且绝不回写既有实例。"""
    before = dataclasses.asdict(HEAVY)
    caps = capabilities_of(HEAVY)
    assert caps.footprint_units == HEAVY.footprint == 3
    assert caps.max_speed_mps == HEAVY.speed_mps
    assert caps.payload_kg == float(HEAVY.capacity)
    assert caps.min_turn_radius_m == 0.0
    assert caps.can_reverse is True
    assert caps.dock_tolerance_mm == 1000.0
    assert dataclasses.asdict(HEAVY) == before
    assert capabilities_of(HEAVY).as_record() == caps.as_record()


def test_evaluate_reports_payload_and_footprint_reasons_on_real_classes():
    """载重与 footprint 判定跑在真实 Heavy/Medium/Light 三档上。"""
    assert [vehicle.name for vehicle in CLASSES] == ['Heavy', 'Medium', 'Light']
    assert evaluate(MEDIUM, ChassisRequirement(min_payload_kg=5.0)) == (True, 'ok')
    assert evaluate(MEDIUM, ChassisRequirement(min_payload_kg=6.0)) == (False, 'payload_short')
    assert evaluate(LIGHT, ChassisRequirement(max_footprint_units=1)) == (True, 'ok')
    assert evaluate(HEAVY, ChassisRequirement(max_footprint_units=2)) == (False, 'footprint_exceeds')


def test_evaluate_reports_reverse_and_dock_tolerance_on_declared_attributes():
    """倒车与停靠公差使用 stub 声明值判定；未声明的真实类按保守默认放行。"""
    assert evaluate(RIGID, ChassisRequirement(requires_reverse=True)) == (False, 'reverse_unsupported')
    assert evaluate(RIGID, ChassisRequirement(min_dock_tolerance_mm=20.0)) == (
        False,
        'dock_tolerance_insufficient',
    )
    assert evaluate(RIGID, ChassisRequirement(requires_reverse=False, min_dock_tolerance_mm=8.0)) == (
        True,
        'ok',
    )
    assert evaluate(HEAVY, ChassisRequirement(requires_reverse=True)) == (True, 'ok')


def test_evaluate_is_repeatable_and_never_mutates_the_vehicle():
    """同输入两次调用逐字段相同，且不修改传入对象。"""
    requirement = ChassisRequirement(
        min_payload_kg=1.0,
        max_footprint_units=3,
        requires_reverse=False,
        min_dock_tolerance_mm=5.0,
    )
    stub_before = dataclasses.asdict(RIGID)
    assert evaluate(RIGID, requirement) == (True, 'ok')
    assert evaluate(RIGID, requirement) == evaluate(RIGID, requirement)
    assert dataclasses.asdict(RIGID) == stub_before
    assert evaluate(HEAVY, requirement) == evaluate(HEAVY, requirement) == (True, 'ok')


def test_from_mapping_normalizes_keys_and_coerces_records():
    """登记键先归一化；字典登记项摊平成能力快照，未知字段被忽略。"""
    taxonomy = FleetTaxonomy.from_mapping({
        'AGV': {
            'footprint_units': 2,
            'max_speed_mps': 1.2,
            'min_turn_radius_m': 1.5,
            'payload_kg': 300.0,
            'can_reverse': False,
            'dock_tolerance_mm': 15.0,
            'note': 'ignored',
        },
        'fork-lift': ChassisCapabilities(3, 0.9, 2.0, 800.0, True, 30.0),
    })
    assert taxonomy.registered_classes() == ('amr', 'forklift')
    assert taxonomy.capabilities('AMR') == ChassisCapabilities(2, 1.2, 1.5, 300.0, False, 15.0)
    assert taxonomy.capabilities('forklift') == ChassisCapabilities(3, 0.9, 2.0, 800.0, True, 30.0)
    assert taxonomy.capabilities('hovercraft') is None
    with pytest.raises(ValueError):
        FleetTaxonomy.from_mapping({'hovercraft': {}})


def test_compatible_marks_unregistered_class_but_keeps_the_verdict():
    """未登记类：ok 仍按真实能力判定，reason 标成 unregistered_class（失败时保留原因）。"""
    taxonomy = FleetTaxonomy.from_mapping({'tugger': ChassisCapabilities(2, 1.0, 1.5, 500.0, True, 20.0)})
    assert taxonomy.class_of(TUGGER) == 'tugger'
    assert taxonomy.class_of(MEDIUM) == 'amr'
    assert taxonomy.compatible(MEDIUM, ChassisRequirement(min_payload_kg=5.0)) == (True, UNREGISTERED_REASON)
    assert taxonomy.compatible(MEDIUM, ChassisRequirement(min_payload_kg=6.0)) == (False, 'payload_short')
    assert taxonomy.compatible(MEDIUM, ChassisRequirement(max_footprint_units=1)) == (
        False,
        'footprint_exceeds',
    )


def test_compatible_prefers_registered_class_capabilities():
    """已登记类以登记表为权威：载重按 500 kg 判定，而不是 vehicle.capacity=5。"""
    taxonomy = FleetTaxonomy.from_mapping({'tugger': ChassisCapabilities(2, 1.0, 1.5, 500.0, False, 25.0)})
    assert taxonomy.compatible(TUGGER, ChassisRequirement(min_payload_kg=400.0)) == (True, 'ok')
    assert taxonomy.compatible(TUGGER, ChassisRequirement(requires_reverse=True)) == (
        False,
        'reverse_unsupported',
    )
    assert taxonomy.compatible(TUGGER, ChassisRequirement(min_dock_tolerance_mm=30.0)) == (
        False,
        'dock_tolerance_insufficient',
    )


def test_describe_is_sorted_json_safe_and_order_independent():
    """describe 输出按内容排序，与输入顺序无关，且每行 JSON 安全。"""
    taxonomy = FleetTaxonomy()
    forward = taxonomy.describe([HEAVY, MEDIUM, LIGHT])
    backward = taxonomy.describe([LIGHT, MEDIUM, HEAVY])
    assert forward == backward
    assert len(forward) == 3
    for row in forward:
        assert set(row) == {'class', 'footprint_units', 'max_speed_mps', 'can_reverse'}
        json.dumps(row, sort_keys=True, allow_nan=False)
    labels = [row['class'] for row in forward]
    assert labels == sorted(labels)
    assert forward == taxonomy.describe([HEAVY, MEDIUM, LIGHT])


def test_describe_reports_vehicle_values_and_labels_unknown_classes():
    """describe 是盘点视图：报告载具自报值，未登记类只标 unregistered 而不猜测。"""
    taxonomy = FleetTaxonomy.from_mapping({
        'heavy_transport': ChassisCapabilities(4, 0.7, 2.5, 2000.0, True, 40.0),
    })
    assert taxonomy.describe([HEAVY]) == ({
        'class': 'heavy_transport',
        'footprint_units': 3,
        'max_speed_mps': 0.6,
        'can_reverse': True,
    },)
    unknown = _ChassisStub('hovercraft', 1, 0.5, 10, True, 12.0)
    assert taxonomy.describe([unknown])[0]['class'] == 'unregistered'
