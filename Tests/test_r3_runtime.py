# -*- coding: utf-8 -*-
"""R3 激活层（``r3_runtime``）回归测试。

覆盖四条能力在**运行时**的接线口径：

* 电量：按真实车道里程扣电、驻车位待机充电、充电上限、可选的可用性摘除。
* 占用：内部命名空间剔除、摘要稳定、截断与冲突对。
* 派工：确定性顺序、优先级并列规则、成环与非法输入的显式拒绝。
* 会话：``enable_r3_runtime`` 打开后有投影、关闭时完全惰性且不改动快照。

所有用例都不依赖墙钟与随机数；同一输入序列必须给出同一输出。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest

from amr_sched.unified_runtime.battery_charging import BatterySpec
from amr_sched.unified_runtime.r3_runtime import (
    DEFAULT_CHARGER_TOKENS,
    R3Config,
    R3Runtime,
    lane_lengths,
)

# --------------------------------------------------------------------------- 夹具

@dataclass
class _Arc:
    resource: str
    length_m: float


@dataclass
class _Topology:
    arcs: tuple = field(default_factory=tuple)
    resources: dict = field(default_factory=dict)
    name: str = 'r3-test'


@dataclass
class _Step:
    resource: str
    seconds: int = 10


@dataclass
class _Agent:
    id: int
    resource: str = 'lane:a'
    index: int = 0
    steps: tuple = ()
    idle_s: float | None = None


@dataclass
class _Calendar:
    bookings: dict = field(default_factory=dict)


@dataclass
class _Engine:
    agents: list
    idle: set
    now: int = 0
    topology: _Topology = None
    calendar: _Calendar = None
    pending: tuple = ()
    _fleet_unavailable: set = field(default_factory=set)
    _frozen_carrier_steps: dict = field(default_factory=dict)


def _spec(**overrides) -> BatterySpec:
    """1 kWh 电池、0.001 kWh/m、无待机耗电、1 kW 充电。"""
    base = dict(capacity_kwh=1.0, drain_kwh_per_m=0.001, idle_drain_kw=0.0,
                charge_kw=1.0, reserve_soc=0.2, target_soc=0.9)
    base.update(overrides)
    return BatterySpec(**base)


def _config(**overrides) -> R3Config:
    base = dict(enabled=True, spec=_spec(), initial_soc=1.0, charger_tokens=('parking',))
    base.update(overrides)
    return R3Config(**base)


def _topology(arcs=(), resources=None) -> _Topology:
    return _Topology(arcs=tuple(arcs), resources=dict(resources or {}))


def _engine(agents, *, arcs=(), resources=None, bookings=None) -> _Engine:
    return _Engine(list(agents), set(), 0, _topology(arcs, resources),
                   _Calendar(dict(bookings or {})))


def _lane_agent(agent_id: int = 0, steps=()) -> _Agent:
    return _Agent(agent_id, 'lane:a', 0, tuple(steps))


def _three_lane_topology() -> _Topology:
    return _topology(
        (_Arc('lane:a', 10.0), _Arc('lane:b', 20.0), _Arc('lane:c', 5.0)),
        {'lane:a': 1, 'lane:b': 1, 'lane:c': 1, 'rf-mars-parking-0': 1},
    )


# --------------------------------------------------------------------------- 配置

def test_config_defaults_are_off_and_json_safe():
    config = R3Config()
    assert config.enabled is False
    assert config.charger_tokens == DEFAULT_CHARGER_TOKENS
    json.dumps(config.as_record(), allow_nan=False)


@pytest.mark.parametrize('overrides', [
    {'tpg_mode': 'bogus'},
    {'spec': object()},
    {'min_idle_s': -1},
    {'max_claims': 0},
    {'max_conflicts': 100_001},
    {'max_charge_records': 0},
    {'charge_threshold_soc': 0.9, 'charge_target_soc': 0.2},
    {'charge_threshold_soc': -0.1},
])
def test_config_rejects_invalid_bounds(overrides):
    with pytest.raises((ValueError, TypeError)):
        _config(**overrides)


# --------------------------------------------------------------------------- 车道长度

def test_lane_lengths_keeps_max_and_skips_invalid():
    topology = _topology((
        _Arc('lane:a', 10.0), _Arc('lane:a', 40.0), _Arc('lane:b', 0.0),
        _Arc('lane:c', float('nan')), _Arc('', 5.0), _Arc('lane:d', 'bad'),
    ))
    assert lane_lengths(topology) == {'lane:a': 40.0}


def test_lane_lengths_without_arcs_is_empty():
    assert lane_lengths(object()) == {}
    assert lane_lengths(_topology()) == {}


# --------------------------------------------------------------------------- 装配

def test_disabled_runtime_is_inert():
    runtime = R3Runtime(R3Config(enabled=False))
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 10.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 600)
    assert runtime.ledger.registered() == ()
    assert runtime.projection(engine) == {'enabled': False, 'config': R3Config().as_record()}
    assert engine._fleet_unavailable == set()


def test_ensure_registers_once_and_discovers_chargers():
    runtime = R3Runtime(_config(charger_tokens=DEFAULT_CHARGER_TOKENS))
    engine = _engine([_lane_agent(1), _lane_agent(0)], resources={
        'rf-mars-parking-0': 1, 'charger-bay-1': 1, 'lane:a': 1,
    })
    runtime.ensure(engine)
    assert runtime.ledger.registered() == (0, 1)
    assert runtime.chargers == ('charger-bay-1', 'rf-mars-parking-0')
    snapshot = runtime.ledger.state(1)
    runtime.ensure(engine)
    assert runtime.ledger.registered() == (0, 1)
    assert runtime.ledger.state(1) is snapshot


def test_explicit_charger_resources_win_over_discovery():
    runtime = R3Runtime(_config(charger_resources=('bay-x', 'bay-a'), charger_tokens=('parking',)))
    runtime.ensure(_engine([_lane_agent()], resources={'rf-mars-parking-0': 1}))
    assert runtime.chargers == ('bay-a', 'bay-x')


# --------------------------------------------------------------------------- 里程与电量

def test_distance_accrues_from_traversed_lane_lengths():
    runtime = R3Runtime(_config())
    agent = _lane_agent(0, [_Step('lane:a'), _Step('lane:b'), _Step('lane:c')])
    engine = _engine([agent], arcs=[_Arc('lane:a', 10.0), _Arc('lane:b', 20.0), _Arc('lane:c', 5.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 10)
    assert runtime.ledger.state(0).distance_m == 0.0
    agent.index = 2
    runtime.advance(engine, 10)
    assert runtime.ledger.state(0).distance_m == 30.0
    assert runtime.ledger.soc(0) == pytest.approx(0.97)


def test_plan_replacement_resets_pose_without_charging_distance():
    runtime = R3Runtime(_config())
    agent = _lane_agent(0, [_Step('lane:a'), _Step('lane:b')])
    engine = _engine([agent], arcs=[_Arc('lane:a', 10.0), _Arc('lane:b', 20.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 10)
    agent.steps = (_Step('lane:c'), _Step('lane:d'))
    agent.index = 1
    runtime.advance(engine, 10)
    assert runtime.ledger.state(0).distance_m == 0.0


def test_completed_plan_counts_remaining_steps():
    runtime = R3Runtime(_config())
    agent = _lane_agent(0, [_Step('lane:a'), _Step('lane:b')])
    engine = _engine([agent], arcs=[_Arc('lane:a', 10.0), _Arc('lane:b', 20.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 10)
    agent.index = -1
    runtime.advance(engine, 10)
    assert runtime.ledger.state(0).distance_m == 30.0


def test_idle_drain_is_charged_while_waiting():
    runtime = R3Runtime(_config(spec=_spec(idle_drain_kw=0.1)))
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 10.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 1800)
    assert runtime.ledger.soc(0) == pytest.approx(0.95)


def test_charge_only_applies_at_charger_while_idle():
    runtime = R3Runtime(_config())
    agent = _lane_agent()
    engine = _engine([agent], resources={'rf-mars-parking-0': 1})
    runtime.ensure(engine)
    runtime.ledger.state(0).soc = 0.5
    runtime.advance(engine, 600)
    assert runtime.ledger.soc(0) == pytest.approx(0.5)
    agent.resource = 'rf-mars-parking-0'
    runtime.advance(engine, 600)
    assert runtime.ledger.soc(0) == pytest.approx(0.5)  # 未空闲，不充电
    engine.idle.add(0)
    runtime.advance(engine, 600)
    assert runtime.ledger.soc(0) == pytest.approx(0.5 + 600 / 3600)


def test_charge_clamps_at_target_soc():
    runtime = R3Runtime(_config())
    agent = _lane_agent(0, [_Step('rf-mars-parking-0')])
    agent.resource = 'rf-mars-parking-0'
    engine = _engine([agent], resources={'rf-mars-parking-0': 1})
    runtime.ensure(engine)
    runtime.ledger.state(0).soc = 0.5
    engine.idle.add(0)
    runtime.advance(engine, 3600)
    assert runtime.ledger.soc(0) == pytest.approx(0.9)


def test_battery_disabled_projection_hides_vehicles():
    runtime = R3Runtime(_config(battery=False))
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 10.0)])
    runtime.ensure(engine)
    runtime.advance(engine, 600)
    projection = runtime.battery_projection()
    assert projection['enabled'] is False
    assert projection['vehicles'] == []


# --------------------------------------------------------------------------- 可用性

def test_depleted_vehicle_is_not_removed_without_enforcement():
    runtime = R3Runtime(_config())
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 1.0)])
    runtime.ensure(engine)
    runtime.ledger.state(0).soc = 0.0
    runtime.advance(engine, 10)
    assert engine._fleet_unavailable == set()


def test_enforcement_adds_and_removes_only_own_marks():
    runtime = R3Runtime(_config(enforce_battery_availability=True))
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 1.0)])
    runtime.ensure(engine)
    runtime.ledger.state(0).soc = 0.0
    runtime.advance(engine, 10)
    assert engine._fleet_unavailable == {0}
    engine._fleet_unavailable.add(7)
    runtime.ledger.state(0).soc = 0.5
    runtime.advance(engine, 10)
    assert engine._fleet_unavailable == {7}


def test_enforcement_keeps_frozen_carrier_marks():
    runtime = R3Runtime(_config(enforce_battery_availability=True))
    engine = _engine([_lane_agent()], arcs=[_Arc('lane:a', 1.0)])
    engine._frozen_carrier_steps = {0: ('park:done',)}
    runtime.ensure(engine)
    runtime.ledger.state(0).soc = 0.0
    runtime.advance(engine, 10)
    runtime.ledger.state(0).soc = 0.5
    runtime.advance(engine, 10)
    assert 0 in engine._fleet_unavailable


# --------------------------------------------------------------------------- 充电指令

def test_directive_recomputes_stably_and_reserves_berths():
    runtime = R3Runtime(_config(
        charger_resources=('rf-mars-parking-0', 'rf-mars-parking-1'),
    ))
    first = _lane_agent(0, [_Step('lane:a'), _Step('lane:b')])
    second = _lane_agent(1, [_Step('lane:a')])
    engine = _engine([first, second], resources={
        'rf-mars-parking-0': 1, 'rf-mars-parking-1': 1,
    })
    runtime.ensure(engine)
    engine.idle.update({0, 1})
    runtime.ledger.state(0).soc = 0.1
    runtime.ledger.state(1).soc = 0.2
    runtime.advance(engine, 60)
    directives = runtime.battery_projection()['directives']
    assert [row['agent_id'] for row in directives] == [0, 1]
    assert [row['berth'] for row in directives] == ['rf-mars-parking-0', 'rf-mars-parking-1']
    runtime.advance(engine, 60)
    assert runtime.battery_projection()['directives'] == directives


def test_no_directive_when_soc_above_threshold():
    runtime = R3Runtime(_config(charger_resources=('rf-mars-parking-0',)))
    engine = _engine([_lane_agent()], resources={'rf-mars-parking-0': 1})
    runtime.ensure(engine)
    engine.idle.add(0)
    runtime.ledger.state(0).soc = 0.5
    runtime.advance(engine, 60)
    assert runtime.battery_projection()['directives'] == []


def test_charge_records_are_bounded():
    runtime = R3Runtime(_config(charger_resources=('rf-mars-parking-0',), max_charge_records=2))
    engine = _engine([_lane_agent()], resources={'rf-mars-parking-0': 1})
    runtime.ensure(engine)
    engine.idle.add(0)
    runtime.ledger.state(0).soc = 0.1
    for _ in range(5):
        runtime.advance(engine, 60)
    records = runtime.battery_projection()['charge_records']
    assert len(records) == 2
    assert [row['sequence'] for row in records] == [4, 5]


# --------------------------------------------------------------------------- 占用契约

def _booked_engine(now: int = 100) -> _Engine:
    engine = _engine([], bookings={
        'lane:a': [(0, 30, 0), (10, 40, 1), (50, 60, 0)],
        'lane:b': [(0, 10, 2)],
        'conflict:lane:a': [(0, 999, 'internal')],
        'follow_gate:lane:b': [(0, 999, 'internal')],
    })
    engine.now = now
    return engine


def test_occupancy_excludes_internal_namespaces():
    runtime = R3Runtime(_config())
    projection = runtime.occupancy_projection(_booked_engine())
    assert projection['claims_total'] == 4
    assert {row['resource'] for row in projection['claims']} == {'lane:a', 'lane:b'}
    assert projection['epoch'] == 100


def test_occupancy_digest_is_stable_across_instances():
    first = R3Runtime(_config()).occupancy_projection(_booked_engine())
    second = R3Runtime(_config()).occupancy_projection(_booked_engine())
    assert first['digest'] == second['digest']
    engine = _booked_engine()
    engine.calendar.bookings['lane:b'].append((11, 20, 3))
    assert R3Runtime(_config()).occupancy_projection(engine)['digest'] != first['digest']


def test_occupancy_reports_overlapping_pairs():
    projection = R3Runtime(_config()).occupancy_projection(_booked_engine())
    assert projection['conflict_count'] >= 1
    assert projection['conflicts'][0]['resource'] == 'lane:a'
    assert len(projection['conflicts']) <= 16


def test_occupancy_truncates_claims_and_flags_it():
    engine = _engine([], bookings={'lane:a': [(i, i + 5, i) for i in range(6)]})
    projection = R3Runtime(_config(max_claims=2)).occupancy_projection(engine)
    assert projection['claims_total'] == 6
    assert projection['claims_returned'] == 2
    assert projection['truncated'] is True
    assert [row['start_s'] for row in projection['claims']] == [0, 1]


def test_occupancy_disabled_returns_minimal_record():
    projection = R3Runtime(_config(occupancy=False)).occupancy_projection(_booked_engine())
    assert projection == {'enabled': False}


# --------------------------------------------------------------------------- 派工

def test_dispatch_order_chain_is_deterministic():
    runtime = R3Runtime(_config(tpg_mode='enabled'))
    tasks = [{'task_id': 'b'}, {'task_id': 'a'}, {'task_id': 'c'}]
    edges = [{'before': 'a', 'after': 'b'}, {'before': 'b', 'after': 'c'}]
    first = runtime.dispatch_order(tasks, edges)
    second = R3Runtime(_config(tpg_mode='enabled')).dispatch_order(tasks, edges)
    assert first['ok'] is True
    assert [row['task_id'] for row in first['order']] == ['a', 'b', 'c']
    assert first['digest'] == second['digest']
    assert first['edges'] == 2 and first['tasks'] == 3


def test_dispatch_order_breaks_ties_by_priority_then_id():
    runtime = R3Runtime(_config())
    result = runtime.dispatch_order([
        {'task_id': 'zeta', 'priority': 5},
        {'task_id': 'alpha', 'priority': 5},
        {'task_id': 'beta', 'priority': 1},
    ])
    assert [row['task_id'] for row in result['order']] == ['beta', 'alpha', 'zeta']


def test_dispatch_order_rejects_cycle_without_raising():
    runtime = R3Runtime(_config())
    result = runtime.dispatch_order(
        [{'task_id': 'a'}, {'task_id': 'b'}],
        [{'before': 'a', 'after': 'b'}, {'before': 'b', 'after': 'a'}],
    )
    assert result['ok'] is False
    assert result['error'] == 'CycleDetected'


@pytest.mark.parametrize('tasks,edges,error', [
    ([{'task_id': 'a'}], [{'before': 'a', 'after': 'zzz'}], 'ValueError'),
    ([{'task_id': 'a'}, {'task_id': 'a'}], [], 'ValueError'),
    ([{'task_id': 'a'}], [{'before': 'a', 'after': 'a'}], 'ValueError'),
    ([{'task_id': 'a'}, {'task_id': 'b'}],
     [{'before': 'a', 'after': 'b'}, {'before': 'a', 'after': 'b'}], 'ValueError'),
    ([{'task_id': 'a'}], [{'before': 'a', 'after': 'b', 'mode': 'bogus'}], 'ValueError'),
])
def test_dispatch_order_rejects_invalid_input(tasks, edges, error):
    result = R3Runtime(_config()).dispatch_order(tasks, edges)
    assert result['ok'] is False
    assert result['error'] == error


# --------------------------------------------------------------------------- 投影

def test_full_projection_is_json_safe_and_complete():
    runtime = R3Runtime(_config(tpg_mode='switchable'))
    engine = _booked_engine(now=42)
    runtime.ensure(engine)
    projection = runtime.projection(engine)
    assert projection['enabled'] is True
    assert projection['revision'] == 42
    assert set(projection) == {'enabled', 'revision', 'config', 'fleet', 'battery', 'occupancy',
                               'dispatch'}
    assert projection['dispatch']['mode'] == 'switchable'
    json.dumps(projection, allow_nan=False)
    record = runtime.as_record()
    assert record['registered'] == 0
    json.dumps(record, allow_nan=False)


def test_fleet_projection_normalizes_classes_and_counts():
    runtime = R3Runtime(_config())
    forklift = _lane_agent(0)
    forklift.vehicle_class = 'Forklift'
    tugger = _lane_agent(1)
    tugger.vehicle_class = 'tow tractor'
    plain = _lane_agent(2)
    engine = _engine([plain, tugger, forklift])
    runtime.ensure(engine)
    projection = runtime.fleet_projection(engine)
    assert projection['enabled'] is True
    assert [row['class'] for row in projection['vehicles']] == [
        'forklift', 'tugger', 'unregistered']
    assert projection['counts'] == {'forklift': 1, 'tugger': 1, 'unregistered': 1}
    assert projection['total'] == 3
    assert projection['truncated'] is False


def test_fleet_projection_is_independent_of_input_order():
    runtime = R3Runtime(_config())
    agents = []
    for agent_id, label in enumerate(('agv', 'forklift', 'heavy')):
        agent = _lane_agent(agent_id)
        agent.vehicle_class = label
        agents.append(agent)
    forward = runtime.fleet_projection(_engine(agents))
    backward = runtime.fleet_projection(_engine(list(reversed(agents))))
    assert forward == backward


def test_fleet_projection_truncates_and_flags_it():
    runtime = R3Runtime(_config(max_fleet_rows=2))
    engine = _engine([_lane_agent(agent_id) for agent_id in range(3)])
    projection = runtime.fleet_projection(engine)
    assert len(projection['vehicles']) == 2
    assert projection['total'] == 3
    assert projection['truncated'] is True


def test_fleet_projection_disabled_returns_minimal_record():
    runtime = R3Runtime(_config(fleet=False))
    engine = _engine([_lane_agent()])
    assert runtime.fleet_projection(engine) == {'enabled': False}


def test_config_rejects_non_mapping_fleet_classes():
    with pytest.raises(TypeError):
        R3Config(enabled=True, fleet_classes=('forklift',))


# --------------------------------------------------------------------------- 会话接线

def test_session_flag_off_never_attaches_runtime():
    from amr_sched.unified_runtime.session import UnifiedSession

    session = UnifiedSession('r3-off', 'MAP01_v2')
    projection = session.r3_projection()
    assert projection['enabled'] is False
    assert session._engine._r3 is None


def test_session_flag_on_exposes_projection_without_touching_snapshot():
    from amr_sched.unified_runtime.session import UnifiedSession

    off = UnifiedSession('r3-off', 'MAP01_v2')
    on = UnifiedSession('r3-on', 'MAP01_v2', enable_r3_runtime=True)
    for session in (off, on):
        session.step_to(120)
    projection = on.r3_projection()
    assert projection['enabled'] is True
    assert len(projection['battery']['vehicles']) >= 1
    json.dumps(projection, allow_nan=False)
    assert on._engine.snapshot() == off._engine.snapshot()
