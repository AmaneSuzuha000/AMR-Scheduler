# -*- coding: utf-8 -*-
"""R3 P1.2 测试：SoC 账本裁剪、机会充电确定性、以及默认关闭时的零副作用。"""

from __future__ import annotations

import json

import pytest

from amr_sched.rf_mars.hetero_fleet import HEAVY
from amr_sched.unified_runtime.battery_charging import (
    CHARGE_REASON_BELOW_THRESHOLD,
    CHARGE_REASON_TOP_UP,
    UNKNOWN_AGENT_ID,
    BatteryChargingMonitor,
    BatteryLedger,
    BatterySpec,
    ChargeDirective,
    OpportunityChargingPolicy,
)


def _spec(**overrides) -> BatterySpec:
    """默认口径：10 kWh 电池、0.01 kWh/m、无待机耗电、5 kW 充电。"""
    base: dict[str, float] = {
        'capacity_kwh': 10.0,
        'drain_kwh_per_m': 0.01,
        'idle_drain_kw': 0.0,
        'charge_kw': 5.0,
        'reserve_soc': 0.20,
        'target_soc': 0.90,
    }
    base.update(overrides)
    return BatterySpec(**base)


@pytest.mark.parametrize('overrides', [
    {'capacity_kwh': 0.0},
    {'capacity_kwh': -1.0},
    {'drain_kwh_per_m': 0.0},
    {'charge_kw': 0.0},
    {'idle_drain_kw': -0.5},
    {'reserve_soc': 0.5, 'target_soc': 0.4},
    {'target_soc': 1.5},
    {'capacity_kwh': float('nan')},
    {'charge_kw': float('inf')},
])
def test_battery_spec_rejects_invalid_values(overrides):
    """非正数、非有限值或颠倒的 SoC 阈值都在构造期抛 ValueError。"""
    with pytest.raises(ValueError):
        _spec(**overrides)


def test_register_clips_initial_soc_and_reports_unknown_agents():
    """initial_soc 被裁剪到 [0, 1]；未登记的 agent 查询抛 KeyError。"""
    ledger = BatteryLedger()
    with pytest.raises(KeyError):
        ledger.soc(7)
    ledger.register(7, _spec(), initial_soc=2.0)
    assert ledger.soc(7) == 1.0
    assert ledger.registered() == (7,)
    ledger.register(7, _spec(), initial_soc=-0.4)
    assert ledger.soc(7) == 0.0
    with pytest.raises(TypeError):
        ledger.register(7, {'capacity_kwh': 1.0})


def test_consume_clips_soc_at_zero_and_accumulates_distance():
    """扣电结果不会为负，里程与时间戳按输入累加。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec(drain_kwh_per_m=0.5))
    assert ledger.consume(1, distance_m=4.0, dt_s=10) == pytest.approx(0.8)
    assert ledger.consume(1, distance_m=1000.0, dt_s=0) == 0.0
    row = ledger.snapshot()[0]
    assert row['distance_m'] == pytest.approx(1004.0)
    assert row['last_update_s'] == 10
    assert row['soc'] == 0.0


def test_consume_rejects_negative_inputs_without_touching_state():
    """负数 dt_s / distance_m 抛 ValueError，且不改变账本。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec())
    with pytest.raises(ValueError):
        ledger.consume(1, distance_m=1.0, dt_s=-1)
    with pytest.raises(ValueError):
        ledger.consume(1, distance_m=-1.0, dt_s=1)
    assert ledger.soc(1) == 1.0
    assert ledger.snapshot()[0]['distance_m'] == 0.0


def test_idle_drain_is_charged_per_simulated_hour():
    """待机耗电按 3600 秒/小时折算，与行程耗电叠加。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec(idle_drain_kw=3.6))
    assert ledger.consume(1, distance_m=0.0, dt_s=3600) == pytest.approx(0.64)
    assert ledger.consume(1, distance_m=0.0, dt_s=0) == pytest.approx(0.64)


def test_charge_stops_at_target_soc_and_never_discharges():
    """充电只到 target_soc 为止；已高于目标的电池不会被反向放电。"""
    ledger = BatteryLedger()
    ledger.register(3, _spec(), initial_soc=0.2)
    assert ledger.charge(3, dt_s=7200) == pytest.approx(0.9)
    assert ledger.charge(3, dt_s=7200) == pytest.approx(0.9)
    assert ledger.snapshot()[0]['charged_kwh'] == pytest.approx(7.0)
    ledger.register(4, _spec(), initial_soc=1.0)
    assert ledger.charge(4, dt_s=600) == 1.0
    assert ledger.snapshot()[1]['charged_kwh'] == 0.0
    with pytest.raises(ValueError):
        ledger.charge(3, dt_s=-1)


def test_snapshot_is_sorted_json_safe_and_repeatable():
    """快照按 agent_id 升序、浮点有限、可 json.dumps 且两次调用完全一致。"""
    ledger = BatteryLedger()
    for agent_id in (5, 1, 3):
        ledger.register(agent_id, _spec(), initial_soc=0.5)
    ledger.consume(3, distance_m=2.0, dt_s=5)
    rows = ledger.snapshot()
    assert [row['agent_id'] for row in rows] == [1, 3, 5]
    assert ledger.snapshot() == rows
    assert set(rows[0]) == {
        'agent_id', 'soc', 'distance_m', 'charged_kwh', 'last_update_s', 'reserve_soc', 'target_soc',
    }
    json.dumps(rows, sort_keys=True, allow_nan=False)


def test_shortfalls_tracks_reserve_and_exhausted_agents():
    """reserve=True 报低于预留 SoC 的载体，reserve=False 只报耗尽者，均升序。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec(), initial_soc=0.10)
    ledger.register(2, _spec(), initial_soc=0.25)
    ledger.register(3, _spec(drain_kwh_per_m=1.0), initial_soc=0.05)
    ledger.consume(3, distance_m=10.0, dt_s=0)
    assert ledger.shortfalls() == (1, 3)
    assert ledger.shortfalls(reserve=False) == (3,)


def test_policy_threshold_target_and_validation():
    """should_charge 严格低于阈值；阈值高于目标视为非法配置。"""
    policy = OpportunityChargingPolicy(('b1', 'b2'), threshold_soc=0.25, target_soc=0.9, min_idle_s=30)
    assert policy.should_charge(1, 0.24) is True
    assert policy.should_charge(1, 0.25) is False
    assert policy.chargers == ('b1', 'b2')
    with pytest.raises(ValueError):
        OpportunityChargingPolicy(('b1',), threshold_soc=0.8, target_soc=0.5)


def test_policy_selects_first_free_berth_in_name_order():
    """充电位先去重再按名字升序；占用位跳过，结果可重复。"""
    policy = OpportunityChargingPolicy(('b2', 'b1', 'b1', '  '))
    first = policy.select({'agent_id': 4}, 0.10, now_s=100, occupancy={}, reserved=set())
    assert first == ChargeDirective(
        agent_id=4,
        berth='b1',
        reason=CHARGE_REASON_BELOW_THRESHOLD,
        soc=0.10,
    )
    assert policy.select({'agent_id': 4}, 0.10, now_s=100, occupancy={}, reserved=set()) == first
    assert policy.select({'agent_id': 4}, 0.10, now_s=100, occupancy={'b1': 1}, reserved=set()).berth == 'b2'
    assert policy.select({'agent_id': 4}, 0.10, now_s=100, occupancy={'b1': 1, 'b2': 2}, reserved=()) is None


def test_policy_returns_none_without_any_free_berth():
    """全被预留 / 全被占用 / 没有充电位时一律返回 None（无 reason 可言）。"""
    policy = OpportunityChargingPolicy(('b1', 'b2'))
    assert policy.select({'agent_id': 2}, 0.1, now_s=0, occupancy={}, reserved={'b1'}).berth == 'b2'
    assert policy.select({'agent_id': 2}, 0.1, now_s=0, occupancy={}, reserved={'b1', 'b2'}) is None
    assert policy.select({'agent_id': 2}, 0.1, now_s=0, occupancy={'b1': 1, 'b2': 3}, reserved=()) is None
    assert OpportunityChargingPolicy(()).select({'agent_id': 2}, 0.1, now_s=0, occupancy={},
                                               reserved=()) is None


def test_policy_skips_batteries_at_target_and_marks_top_up():
    """SOC 已达 target_soc 不再占位；未到目标但高于阈值记为 top_up。"""
    policy = OpportunityChargingPolicy(('b1',), threshold_soc=0.25, target_soc=0.9)
    assert policy.select({'agent_id': 1}, 0.9, now_s=0, occupancy={}, reserved=()) is None
    directive = policy.select({'agent_id': 1}, 1.5, now_s=0, occupancy={}, reserved=())
    assert directive is None
    top_up = policy.select({'agent_id': 1}, 0.5, now_s=0, occupancy={}, reserved=())
    assert top_up is not None
    assert top_up.reason == CHARGE_REASON_TOP_UP
    assert top_up.soc == 0.5


def test_policy_respects_the_minimum_idle_window():
    """空闲时长来自载体的 idle_s 或 idle_since_s；完全没有空闲信息时不构成限制。"""
    policy = OpportunityChargingPolicy(('b1',), min_idle_s=30)
    assert policy.select({'agent_id': 1, 'idle_s': 10}, 0.1, now_s=50, occupancy={}, reserved=()) is None
    assert policy.select({'agent_id': 1, 'idle_s': 45}, 0.1, now_s=50, occupancy={},
                         reserved=()) is not None
    assert policy.select({'agent_id': 1, 'idle_since_s': 10}, 0.1, now_s=50, occupancy={},
                         reserved=()) is not None
    assert policy.select({'agent_id': 1, 'last_active_s': 40}, 0.1, now_s=50, occupancy={},
                         reserved=()) is None
    assert policy.select({'agent_id': 1}, 0.1, now_s=0, occupancy={}, reserved=()) is not None


def test_policy_accepts_a_real_vehicle_class_as_the_agent():
    """真实 VehicleClass 没有 agent_id，指令使用哨兵 UNKNOWN_AGENT_ID 而不猜身份。"""
    policy = OpportunityChargingPolicy(('berth-1',))
    directive = policy.select(HEAVY, 0.1, now_s=0, occupancy={}, reserved=())
    assert directive is not None
    assert directive.agent_id == UNKNOWN_AGENT_ID
    assert directive.berth == 'berth-1'


def test_monitor_disabled_has_zero_side_effects():
    """默认关闭：observe 返回 None，不记录、不改账本。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec(), initial_soc=0.3)
    before = ledger.snapshot()
    directive = OpportunityChargingPolicy(('b1',)).select({'agent_id': 1}, 0.3, now_s=0,
                                                          occupancy={}, reserved=())
    assert directive is not None
    monitor = BatteryChargingMonitor()
    assert monitor.enabled is False
    assert monitor.observe(ledger, directive) is None
    assert monitor.observe(ledger, directive) is None
    assert monitor.observe(ledger, None) is None
    assert monitor.records() == ()
    assert ledger.snapshot() == before


def test_monitor_records_are_sorted_json_safe_and_copied():
    """开启后按（序号, agent_id）排序输出，可 JSON 序列化，返回副本不可反向篡改内部状态。"""
    ledger = BatteryLedger()
    ledger.register(1, _spec(), initial_soc=0.2)
    monitor = BatteryChargingMonitor(enabled=True)
    first = monitor.observe(ledger, ChargeDirective(1, 'b1', CHARGE_REASON_BELOW_THRESHOLD, 0.2))
    second = monitor.observe(ledger, ChargeDirective(2, 'b2', CHARGE_REASON_TOP_UP, 0.6))
    assert first is not None and second is not None
    assert first['sequence'] == 1 and second['sequence'] == 2
    assert first['ledger_soc'] == pytest.approx(0.2)
    assert second['ledger_soc'] is None
    rows = monitor.records()
    assert [row['sequence'] for row in rows] == [1, 2]
    json.dumps(rows, sort_keys=True, allow_nan=False)
    rows[0]['berth'] = 'tampered'
    assert monitor.records()[0]['berth'] == 'b1'


def test_charge_directive_clips_soc_and_normalizes_text_fields():
    """指令裁剪 SoC、去空白，并拒绝非整数 agent_id。"""
    directive = ChargeDirective('7', '  b1  ', ' top_up ', 1.5)
    assert directive.agent_id == 7
    assert directive.berth == 'b1'
    assert directive.reason == CHARGE_REASON_TOP_UP
    assert directive.soc == 1.0
    json.dumps(directive.as_record(), sort_keys=True, allow_nan=False)
    with pytest.raises(TypeError):
        ChargeDirective('carrier-1', 'b1', CHARGE_REASON_TOP_UP, 0.5)
