# -*- coding: utf-8 -*-
"""R3 P1.3 —— 可切换时序先序图（``wink_tpg``）回归测试。

覆盖点：线性链、菱形并列、成环切换被拒且状态不变、确定性、``install`` 拒绝
非法序、``as_record`` 的 JSON 安全性，以及 200 task / 400 edge 的实测耗时。
"""

from __future__ import annotations

import json
from time import perf_counter

import pytest

from amr_sched.algorithms.wink_tpg import (
    MODE_DISABLED,
    MODE_ENABLED,
    MODE_SWITCHABLE,
    CycleDetected,
    TpgEdge,
    TpgTask,
    WinkTPG,
)


def _chain(names: tuple[str, ...] = ('t0', 't1', 't2', 't3')) -> WinkTPG:
    tpg = WinkTPG()
    for index, name in enumerate(names):
        tpg.add_task(TpgTask(name, 1 + index))
    for before, after in zip(names, names[1:]):
        tpg.add_edge(before, after)
    return tpg


def _diamond() -> WinkTPG:
    tpg = WinkTPG()
    for name in ('a', 'b', 'c', 'd'):
        tpg.add_task(TpgTask(name, 2))
    tpg.add_edge('a', 'b')
    tpg.add_edge('a', 'c')
    tpg.add_edge('b', 'd')
    tpg.add_edge('c', 'd')
    return tpg


def test_linear_chain_order_and_edge_listing():
    tpg = _chain()
    assert tpg.tasks() == (TpgTask('t0', 1), TpgTask('t1', 2), TpgTask('t2', 3), TpgTask('t3', 4))
    assert tpg.edges() == (
        TpgEdge('t0', 't1'), TpgEdge('t1', 't2'), TpgEdge('t2', 't3'),
    )
    assert tpg.is_acyclic() is True
    assert tpg.topological_order() == ('t0', 't1', 't2', 't3')
    assert tpg.reschedule() == ('t0', 't1', 't2', 't3')
    assert tpg.installed_order() == ('t0', 't1', 't2', 't3')


def test_diamond_order_is_stable_and_priority_breaks_ties():
    tpg = _diamond()
    assert tpg.topological_order() == ('a', 'b', 'c', 'd')
    tpg.add_task(TpgTask('e', 1, priority=-1))
    tpg.add_task(TpgTask('f', 1, priority=-1))
    assert tpg.topological_order() == ('e', 'f', 'a', 'b', 'c', 'd')
    # 立即可出队的节点按 (priority, task_id) 升序，不依赖插入顺序。
    other = WinkTPG()
    for name in ('f', 'e', 'a', 'b', 'c', 'd'):
        other.add_task(TpgTask(name, 1, priority=-1 if name in ('e', 'f') else 0))
    for before, after in (('a', 'b'), ('a', 'c'), ('b', 'd'), ('c', 'd')):
        other.add_edge(before, after)
    assert other.topological_order() == tpg.topological_order()


def test_switch_that_would_create_a_cycle_is_refused_and_rolled_back():
    tpg = _chain(('a', 'b', 'c'))
    tpg.add_edge('c', 'a', mode=MODE_SWITCHABLE)
    # 可切换边默认开启，此时 c->a 与 a->b->c 构成环。
    assert tpg.is_acyclic() is False
    with pytest.raises(CycleDetected):
        tpg.topological_order()
    assert tpg.switch(('c', 'a'), on=False) is True
    assert tpg.is_acyclic() is True
    assert tpg.topological_order() == ('a', 'b', 'c')
    record_before = tpg.as_record()
    assert tpg.switch(('c', 'a'), on=True) is False  # 重新打开会成环 → 拒绝并回滚
    assert tpg.as_record() == record_before
    assert tpg.is_active(('c', 'a')) is False
    assert tpg.topological_order() == ('a', 'b', 'c')
    # 幂等：重复关闭仍是成功，且状态不变。
    assert tpg.switch(('c', 'a'), on=False) is True
    assert tpg.as_record() == record_before


def test_only_switchable_edges_can_be_switched():
    tpg = _chain()
    assert tpg.switch(('t0', 't1'), on=False) is False
    assert tpg.topological_order() == ('t0', 't1', 't2', 't3')
    tpg.add_edge('t3', 't2', mode=MODE_DISABLED)
    assert tpg.switch(('t3', 't2'), on=True) is False
    assert tpg.is_active(('t3', 't2')) is False
    assert tpg.topological_order() == ('t0', 't1', 't2', 't3')
    with pytest.raises(ValueError):
        tpg.switch(('t0', 't9'), on=False)
    with pytest.raises(ValueError):
        tpg.switch(('t0',), on=False)
    with pytest.raises(ValueError):
        tpg.switch(('t3', 't2'), on='yes')


def test_determinism_across_two_independent_runs():
    def build(order: tuple[str, ...]) -> WinkTPG:
        tpg = WinkTPG()
        for name in order:
            tpg.add_task(TpgTask(name, len(name), priority=len(name) % 3))
        tpg.add_edge('alpha', 'beta')
        tpg.add_edge('beta', 'delta')
        tpg.add_edge('alpha', 'gamma', mode=MODE_SWITCHABLE)
        tpg.add_edge('gamma', 'delta')
        tpg.add_edge('delta', 'epsilon', mode=MODE_DISABLED)
        return tpg

    names = ('alpha', 'beta', 'gamma', 'delta', 'epsilon')
    first, second = build(names), build(names[::2] + names[1::2])
    assert first.topological_order() == second.topological_order()
    assert first.reschedule() == second.reschedule()
    assert first.as_record() == second.as_record()


def test_install_rejects_illegal_order_and_keeps_previous():
    tpg = _diamond()
    assert tpg.install(('a', 'b', 'c', 'd')) is True
    assert tpg.install(('a', 'c', 'b', 'd')) is True
    assert tpg.topological_order() == ('a', 'c', 'b', 'd')  # 尊重外部排序
    assert tpg.install(('b', 'a', 'c', 'd')) is False
    assert tpg.install(('a', 'b', 'c')) is False
    assert tpg.install(('a', 'b', 'c', 'd', 'd')) is False
    assert tpg.topological_order() == ('a', 'c', 'b', 'd')
    # 新增约束使已安装排序失效后，自动回退到确定性重算。
    tpg.add_edge('d', 'a')
    assert tpg.installed_order() is None
    assert tpg.is_acyclic() is False


def test_reschedule_recomputes_and_installs_the_stable_order():
    tpg = _chain(('x', 'y', 'z'))
    assert tpg.reschedule() == ('x', 'y', 'z')
    assert tpg.installed_order() == ('x', 'y', 'z')
    tpg.add_task(TpgTask('w', 1, priority=-5))
    assert tpg.installed_order() is None
    assert tpg.reschedule() == ('w', 'x', 'y', 'z')
    assert tpg.installed_order() == ('w', 'x', 'y', 'z')


def test_enabled_cycle_is_reported_without_raising_on_record():
    tpg = WinkTPG()
    for name in ('a', 'b', 'c'):
        tpg.add_task(TpgTask(name, 1))
    tpg.add_edge('a', 'b')
    tpg.add_edge('b', 'c')
    tpg.add_edge('c', 'a')
    assert tpg.is_acyclic() is False
    with pytest.raises(CycleDetected) as info:
        tpg.topological_order()
    assert 'cycle' in str(info.value)
    record = tpg.as_record()
    assert record['acyclic'] is False
    assert record['order'] == []
    json.dumps(record)


def test_builder_validation_errors():
    tpg = _chain(('a', 'b'))
    with pytest.raises(ValueError):
        tpg.add_task(TpgTask('a', 1))
    with pytest.raises(ValueError):
        tpg.add_task('not-a-task')
    with pytest.raises(ValueError):
        tpg.add_edge('a', 'zzz')
    with pytest.raises(ValueError):
        tpg.add_edge('a', 'a')
    with pytest.raises(ValueError):
        tpg.add_edge('a', 'b')
    with pytest.raises(ValueError):
        tpg.add_edge('a', 'b', mode='maybe')
    with pytest.raises(ValueError):
        TpgTask('', 1)
    with pytest.raises(ValueError):
        TpgTask('x', -1)
    with pytest.raises(ValueError):
        TpgTask('x', 1.5)
    with pytest.raises(ValueError):
        TpgEdge('a', 'b', 'maybe')


def test_record_is_json_safe_and_complete():
    tpg = _chain(('a', 'b'))
    tpg.add_edge('b', 'a', mode=MODE_SWITCHABLE)
    assert tpg.switch(('b', 'a'), on=False) is True
    record = json.loads(json.dumps(tpg.as_record()))
    assert record['task_count'] == 2
    assert record['edge_count'] == 2
    assert record['acyclic'] is True
    assert record['order'] == ['a', 'b']
    assert record['switchable_on'] == []
    assert record['edges'] == [
        {'before': 'a', 'after': 'b', 'mode': MODE_ENABLED, 'active': True},
        {'before': 'b', 'after': 'a', 'mode': MODE_SWITCHABLE, 'active': False},
    ]
    assert record['tasks'][0] == {'task_id': 'a', 'duration_s': 1, 'priority': 0}


def _large_graph() -> tuple[WinkTPG, int]:
    """构造 200 task / 400 edge 的无环图（每点后接两步 + 3 条跨度边）。"""
    tpg = WinkTPG()
    count, edges = 200, 0
    for index in range(count):
        tpg.add_task(TpgTask(f'task-{index:03d}', index % 17, priority=index % 5))
    for index in range(count):
        for step in (1, 2):
            if index + step < count:
                tpg.add_edge(f'task-{index:03d}', f'task-{index + step:03d}')
                edges += 1
    for index in (0, 60, 120):
        tpg.add_edge(f'task-{index:03d}', f'task-{index + 7:03d}')
        edges += 1
    return tpg, edges


def test_200_tasks_400_edges_topological_order_under_20ms():
    tpg, edges = _large_graph()
    assert len(tpg.tasks()) == 200
    assert edges == 400
    assert len(tpg.edges()) == 400
    order = tpg.topological_order()
    assert len(order) == 200
    assert len(set(order)) == 200
    timings = []
    for _ in range(5):
        probe, _edges = _large_graph()
        start = perf_counter()
        probe.topological_order()
        timings.append(perf_counter() - start)
    best_ms = min(timings) * 1000.0
    print(f'WinkTPG 200 task / 400 edge topological_order: best={best_ms:.3f} ms')
    assert best_ms < 20.0, f'topological_order too slow: {best_ms:.3f} ms'
