# -*- coding: utf-8 -*-
"""可切换时序先序图（WinkTPG，Release 3 P1.3）。

面向 100 台 AGV 的高并发实时重排：任务之间的先后约束一部分是**永远成立**的
（充电前置、工位交接），另一部分只是**当前策略下成立**（某条支路的优先级、
某个工位的独占窗口）。把后一类约束表达为可切换边，就可以在不重建整张图、
不重新分配任务的前提下完成一次局部重排：

* ``enabled``   —— 常开边，任何时刻都参与拓扑约束；
* ``disabled``  —— 常闭边，只作为记录保留，不参与约束；
* ``switchable``—— 可切换边，默认开启，由 :meth:`WinkTPG.switch` 在线翻转。

安全边界：切换只有在**不引入环**时才被接受；会产生环的切换被拒绝并完整回滚，
图的边状态与已安装排序保持不变，返回 ``False``。拓扑序在同一层内按
``(priority, task_id)`` 升序挑选，因此相同输入必然给出逐字节相同的序列，
不依赖字典插入顺序或哈希顺序。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from heapq import heapify, heappop, heappush
from math import isfinite
from time import perf_counter_ns
from types import MappingProxyType
from typing import Callable

#: 常开边。
MODE_ENABLED = 'enabled'
#: 常闭边。
MODE_DISABLED = 'disabled'
#: 可切换边。
MODE_SWITCHABLE = 'switchable'
#: 合法边模式集合。
MODES = (MODE_ENABLED, MODE_DISABLED, MODE_SWITCHABLE)

#: 边的唯一键：``(before, after)``。
EdgeKey = tuple[str, str]


class CycleDetected(RuntimeError):
    """活跃边集合中存在有向环，无法给出拓扑序。"""


@dataclass(frozen=True)
class TpgTask:
    """时序先序图中的一个任务节点。

    ``priority`` 越小越先被挑选（同层内先出队），因此它只影响同一层内部的
    并列顺序，不会破坏任何既有的先后约束。
    """

    task_id: str
    duration_s: int
    priority: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id:
            raise ValueError('task_id must be a non-empty string')
        if type(self.duration_s) is not int or self.duration_s < 0:
            raise ValueError('duration_s must be a non-negative integer second')
        if type(self.priority) is not int:
            raise ValueError('priority must be an integer')

    def as_record(self) -> dict[str, object]:
        """返回 JSON 安全的字典表示。"""
        return {'task_id': self.task_id, 'duration_s': self.duration_s, 'priority': self.priority}


@dataclass
class TpgEdge:
    """一条先后约束边：``before`` 必须先于 ``after``。

    ``mode`` 记录声明时的模式，永远保持 ``'switchable'`` 不被改写；当前是否
    生效由 :class:`WinkTPG` 的开关状态决定，避免"切一次就退化"。
    """

    before: str
    after: str
    mode: str = MODE_ENABLED

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f'unknown edge mode: {self.mode!r}')

    @property
    def key(self) -> EdgeKey:
        """返回 ``(before, after)`` 键。"""
        return self.before, self.after


class WinkTPG:
    """可切换时序先序图；所有公开查询都返回排序后的不可变结果。"""

    def __init__(self) -> None:
        self._tasks: dict[str, TpgTask] = {}
        self._edges: dict[EdgeKey, TpgEdge] = {}
        self._switched_on: set[EdgeKey] = set()
        self._installed: tuple[str, ...] | None = None

    # ------------------------------------------------------------------ 构建

    def add_task(self, task: TpgTask) -> None:
        """加入任务节点；重复 ``task_id`` 抛 ``ValueError``。"""
        if not isinstance(task, TpgTask):
            raise ValueError('task must be a TpgTask')
        if task.task_id in self._tasks:
            raise ValueError(f'duplicate task: {task.task_id!r}')
        self._tasks[task.task_id] = task
        self._installed = None

    def add_edge(self, before: str, after: str, *, mode: str = MODE_ENABLED) -> None:
        """加入约束边；未知任务、自环、重复边与非法模式均抛 ``ValueError``。

        可切换边加入时默认**开启**，这样建图过程本身不会悄悄改变既有语义；
        需要关掉的边由调用方显式 ``switch(..., on=False)``。
        """
        if mode not in MODES:
            raise ValueError(f'unknown edge mode: {mode!r}')
        for endpoint in (before, after):
            if endpoint not in self._tasks:
                raise ValueError(f'unknown task in edge: {endpoint!r}')
        if before == after:
            raise ValueError(f'self loop is not allowed: {before!r}')
        key = (before, after)
        if key in self._edges:
            raise ValueError(f'duplicate edge: {key!r}')
        self._edges[key] = TpgEdge(before, after, mode)
        if mode == MODE_SWITCHABLE:
            self._switched_on.add(key)
        self._installed = None

    # ------------------------------------------------------------------ 查询

    def tasks(self) -> tuple[TpgTask, ...]:
        """按 ``task_id`` 升序返回任务节点。"""
        return tuple(self._tasks[task_id] for task_id in sorted(self._tasks))

    def edges(self) -> tuple[TpgEdge, ...]:
        """按 ``(before, after)`` 升序返回边（副本，外部修改不影响内部状态）。"""
        return tuple(TpgEdge(*key, self._edges[key].mode) for key in sorted(self._edges))

    def is_active(self, edge_key: object) -> bool:
        """该边当前是否参与拓扑约束。"""
        return self._key(edge_key) in self._active_keys()

    def switchable_keys(self) -> tuple[EdgeKey, ...]:
        """按 ``(before, after)`` 升序返回所有声明为可切换的边键。"""
        return tuple(sorted(key for key, edge in self._edges.items()
                            if edge.mode == MODE_SWITCHABLE))

    # ------------------------------------------------------------------ 切换

    def switch(self, edge_key: object, *, on: bool) -> bool:
        """翻转一条可切换边；拒绝会成环的翻转并回滚，返回是否生效。

        * 键不存在：``ValueError``（拼写错误不应该被静默忽略）；
        * 边不是 ``switchable``：返回 ``False``，状态不变；
        * 目标状态已经等于当前状态：返回 ``True``（幂等）；
        * 翻转后活跃子图成环：回滚到翻转前状态并返回 ``False``。
        """
        if not isinstance(on, bool):
            raise ValueError('on must be a bool')
        key = self._key(edge_key)
        edge = self._edges.get(key)
        if edge is None:
            raise ValueError(f'unknown edge: {key!r}')
        if edge.mode != MODE_SWITCHABLE:
            return False
        was_on = key in self._switched_on
        if on == was_on:
            return True
        if on:
            self._switched_on.add(key)
        else:
            self._switched_on.discard(key)
        if not self.is_acyclic():
            if on:
                self._switched_on.discard(key)
            else:
                self._switched_on.add(key)
            return False
        return True

    # ------------------------------------------------------------------ 拓扑

    def is_acyclic(self) -> bool:
        """活跃边子图是否无环。"""
        try:
            self._stable_order()
        except CycleDetected:
            return False
        return True

    def topological_order(self) -> tuple[str, ...]:
        """返回（可能已安装的）合法拓扑序；有环时抛 :class:`CycleDetected`。

        若存在由 :meth:`install` 装入且仍然合法的外部排序，则尊重它；否则按
        ``(priority, task_id)`` 的稳定规则现场重算。
        """
        installed = self._installed
        if installed is not None and self._order_is_valid(installed):
            return installed
        return self._stable_order()

    def installed_order(self) -> tuple[str, ...] | None:
        """返回当前安装的外部排序（无效时为 ``None``）。"""
        installed = self._installed
        return installed if installed is not None and self._order_is_valid(installed) else None

    def install(self, order: Sequence[str]) -> bool:
        """安装外部排序；非本图合法拓扑序时拒绝并保持原排序不变。"""
        candidate = tuple(order)
        if not self._order_is_valid(candidate):
            return False
        self._installed = candidate
        return True

    def reschedule(self) -> tuple[str, ...]:
        """确定性地重算并安装拓扑序（重排入口）。"""
        order = self._stable_order()
        self._installed = order
        return order

    def as_record(self) -> dict[str, object]:
        """JSON 安全的整图记录；有环时 ``order`` 为空列表而不是抛异常。"""
        acyclic = self.is_acyclic()
        return {
            'task_count': len(self._tasks),
            'edge_count': len(self._edges),
            'acyclic': acyclic,
            'tasks': [task.as_record() for task in self.tasks()],
            'edges': [self._edge_record(edge) for edge in self.edges()],
            'switchable_on': [list(key) for key in sorted(self._switched_on)],
            'order': list(self.topological_order()) if acyclic else [],
        }

    # ------------------------------------------------------------------ 内部

    def _edge_record(self, edge: TpgEdge) -> dict[str, object]:
        return {
            'before': edge.before,
            'after': edge.after,
            'mode': edge.mode,
            'active': edge.key in self._active_keys(),
        }

    def _key(self, edge_key: object) -> EdgeKey:
        """把边键规整为 ``(before, after)``；非法形状抛 ``ValueError``。"""
        if isinstance(edge_key, TpgEdge):
            return edge_key.key
        if isinstance(edge_key, Sequence) and not isinstance(edge_key, (str, bytes, bytearray)):
            values = tuple(edge_key)
            if len(values) == 2 and all(isinstance(value, str) for value in values):
                return values[0], values[1]
        raise ValueError(f'invalid edge key: {edge_key!r}')

    def _active_keys(self) -> frozenset[EdgeKey]:
        """当前生效的边键集合。"""
        active = set()
        for key, edge in self._edges.items():
            if edge.mode == MODE_ENABLED:
                active.add(key)
            elif edge.mode == MODE_SWITCHABLE and key in self._switched_on:
                active.add(key)
        return frozenset(active)

    def _active_edges(self) -> tuple[EdgeKey, ...]:
        return tuple(sorted(self._active_keys()))

    def _order_is_valid(self, order: tuple[str, ...]) -> bool:
        """``order`` 是否是活跃边子图的一个合法拓扑序（且恰好覆盖全部任务）。"""
        if len(order) != len(self._tasks) or len(set(order)) != len(order):
            return False
        if set(order) != set(self._tasks):
            return False
        position = {task_id: index for index, task_id in enumerate(order)}
        for before, after in self._active_edges():
            if position[before] >= position[after]:
                return False
        return True

    def _stable_order(self) -> tuple[str, ...]:
        """Kahn 拓扑排序，就绪集合按 ``(priority, task_id)`` 出堆，结果稳定。"""
        successors: dict[str, list[str]] = {task_id: [] for task_id in self._tasks}
        indegree = {task_id: 0 for task_id in self._tasks}
        for before, after in self._active_edges():
            successors[before].append(after)
            indegree[after] += 1
        heap = [(self._tasks[task_id].priority, task_id)
                for task_id, count in indegree.items() if count == 0]
        heapify(heap)
        order: list[str] = []
        while heap:
            _, task_id = heappop(heap)
            order.append(task_id)
            for successor in successors[task_id]:
                indegree[successor] -= 1
                if indegree[successor] == 0:
                    heappush(heap, (self._tasks[successor].priority, successor))
        if len(order) != len(self._tasks):
            remaining = sorted(task_id for task_id, count in indegree.items() if count > 0)
            raise CycleDetected(f'active precedence graph has a cycle among {remaining}')
        return tuple(order)


# Active execution is opt-in through coordinate(). The graph library above keeps
# its original construction, switching and installation behavior.


@dataclass(frozen=True, slots=True)
class ExecutionEvent:
    event_id: str
    agent_id: str
    earliest_s: float = 0.0
    issued: bool = False
    entered: bool = False
    clearance_acknowledged: bool = False
    certified_stop: bool = False
    actual_s: float | None = None

    def __post_init__(self):
        if (not isfinite(self.earliest_s)
                or (self.actual_s is not None and not isfinite(self.actual_s))):
            raise ValueError('invalid execution event time')


@dataclass(frozen=True, slots=True)
class ExecutionEdge:
    before: str
    after: str
    delay_s: float = 0.0
    edge_type: int = 1
    switchable: bool = False
    conflict_id: str = ''
    reverse_before: str | None = None
    reverse_after: str | None = None
    reverse_delay_s: float | None = None

    def __post_init__(self):
        if (self.edge_type not in (1, 2) or not isfinite(self.delay_s) or self.delay_s < 0
                or (self.reverse_delay_s is not None and
                    (not isfinite(self.reverse_delay_s) or self.reverse_delay_s < 0))
                or ((self.reverse_before is None) != (self.reverse_after is None))):
            raise ValueError('invalid execution dependency')

    @property
    def conflict_key(self):
        return self.conflict_id or '|'.join(sorted((self.before, self.after)))


@dataclass(frozen=True)
class ExecutionSnapshot:
    snapshot_version: int = 0
    events: Mapping[str, ExecutionEvent] = field(default_factory=dict)
    tpg_edges: tuple[ExecutionEdge, ...] = ()
    propagated_times: Mapping[str, float] = field(default_factory=dict)
    reversed_edges: frozenset[str] = frozenset()
    holds: Mapping[str, float] = field(default_factory=dict)
    repair_requested: bool = False
    expected_version: int | None = None
    validator: Callable | None = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        for name in ('events', 'propagated_times', 'holds'):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))
        object.__setattr__(self, 'tpg_edges', tuple(self.tpg_edges))
        object.__setattr__(self, 'reversed_edges', frozenset(self.reversed_edges))
        if any(key != event.event_id for key, event in self.events.items()):
            raise ValueError('execution event identity mismatch')


@dataclass(frozen=True)
class ExecutionPatch:
    expected_version: int
    tpg_edges: tuple[ExecutionEdge, ...]
    propagated_times: Mapping[str, float]
    reversed_edges: frozenset[str]
    holds: Mapping[str, float]
    repair_requested: bool
    hold_counts: Mapping[str, int] = field(default_factory=dict)
    last_repair_s: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, 'tpg_edges', tuple(self.tpg_edges))
        object.__setattr__(self, 'reversed_edges', frozenset(self.reversed_edges))
        for name in ('propagated_times', 'holds', 'hold_counts', 'last_repair_s'):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


def _propagate_execution(events, edges, deadline_ns, exhausted=None):
    exhausted = exhausted or (lambda: perf_counter_ns() > deadline_ns)
    successors = {v: [] for v in events}
    degrees = dict.fromkeys(events, 0)
    times = {v: (e.actual_s if e.clearance_acknowledged and e.actual_s is not None else e.earliest_s)
             for v, e in events.items()}
    for edge in edges:
        if edge.before not in events or edge.after not in events:
            return None
        successors[edge.before].append((edge.after, edge.delay_s))
        degrees[edge.after] += 1
    ready = sorted(v for v, degree in degrees.items() if not degree)
    visited = 0
    while ready:
        if exhausted():
            return None
        before = heappop(ready)
        visited += 1
        for after, delay in successors[before]:
            required = times[before] + delay
            if not isfinite(required):
                return None
            event = events[after]
            if event.clearance_acknowledged and event.actual_s is not None and required > event.actual_s:
                return None
            times[after] = max(times[after], required)
            degrees[after] -= 1
            if degrees[after] == 0:
                heappush(ready, after)
    return times if visited == len(events) and not exhausted() else None


def coordinate(snapshot, telemetry: ExecutionSnapshot, deadline_ns: int, *,
               hold_counts=None, last_repair_s=None, now_s=0.0,
               deterministic_budget: bool = False, max_steps: int = 16384) -> ExecutionPatch | None:
    """Propagate all physical dependencies before proposing a shield-validated reversal.

    The validator accepts (candidate_edges, propagated_times). Without a validator,
    coordination can propagate delays and request certified holds. Resource order
    changes require explicit lease/shield acceptance. Pass returned counters and
    reversal history into the next snapshot to preserve execution history.
    """
    if max_steps < 1:
        raise ValueError('max_steps must be positive')
    steps = iter(range(max_steps))
    exhausted = ((lambda: next(steps, None) is None) if deterministic_budget
                 else (lambda: perf_counter_ns() > deadline_ns))
    if exhausted():
        return None
    if isinstance(snapshot, WinkTPG):
        events = dict(telemetry.events)
        edges = tuple(ExecutionEdge(e.before, e.after,
                                    float(snapshot._tasks[e.before].duration_s),
                                    2 if e.mode == MODE_SWITCHABLE else 1,
                                    e.mode == MODE_SWITCHABLE)
                      for e in snapshot.edges() if snapshot.is_active(e.key))
        version = telemetry.snapshot_version
        history = set(telemetry.reversed_edges)
        validator = telemetry.validator
    else:
        events = dict(snapshot.events)
        # Issued/entered and acknowledged clearance are monotonic facts.
        for key, event in telemetry.events.items():
            old = events.get(key)
            if old is not None:
                event = replace(event, issued=old.issued or event.issued,
                                entered=old.entered or event.entered,
                                clearance_acknowledged=old.clearance_acknowledged or event.clearance_acknowledged,
                                actual_s=(old.actual_s if old.clearance_acknowledged else event.actual_s))
            events[key] = event
        edges = tuple(snapshot.tpg_edges)
        version = snapshot.snapshot_version
        if telemetry.snapshot_version != version:
            return None
        history = set(snapshot.reversed_edges | telemetry.reversed_edges)
        validator = snapshot.validator
    times = _propagate_execution(events, edges, deadline_ns, exhausted)
    if times is None:
        return None
    for index in sorted(range(len(edges)), key=lambda i: (edges[i].conflict_key, edges[i].before, edges[i].after)):
        if exhausted():
            return None
        edge = edges[index]
        if edge.edge_type != 2 or not edge.switchable or edge.conflict_key in history:
            continue
        endpoints = {edge.before, edge.after, edge.reverse_before or edge.after, edge.reverse_after or edge.before}
        if any(v not in events or events[v].issued or events[v].entered
               or events[v].clearance_acknowledged for v in endpoints):
            continue
        reversed_edge = replace(edge, before=edge.reverse_before or edge.after,
                                after=edge.reverse_after or edge.before,
                                delay_s=(edge.delay_s if edge.reverse_delay_s is None else edge.reverse_delay_s),
                                conflict_id=edge.conflict_key, switchable=False,
                                reverse_before=None, reverse_after=None)
        candidate = (*edges[:index], reversed_edge, *edges[index + 1:])
        predicted = _propagate_execution(events, candidate, deadline_ns, exhausted)
        if predicted is None:
            continue
        gain = sum(times.values()) - sum(predicted.values())
        if gain < 2.0 or validator is None:
            continue
        try:
            accepted = validator(candidate, MappingProxyType(predicted))
        except Exception:
            accepted = False
        if exhausted():
            return None
        if accepted:
            edges, times = candidate, predicted
            history.add(edge.conflict_key)
    holds = {}
    counts = {}
    repairs = dict(last_repair_s or {}) if isinstance(last_repair_s, Mapping) else {}
    if last_repair_s is not None and not isinstance(last_repair_s, Mapping):
        repairs = {e.agent_id: last_repair_s for e in events.values()}
    requested = False
    for key in sorted(events):
        if exhausted():
            return None
        event = events[key]
        if (event.certified_stop and not event.entered and not event.clearance_acknowledged
                and times[key] > max(now_s, event.earliest_s)):
            holds[event.agent_id] = max(holds.get(event.agent_id, 0.0),
                                        min(2.0, times[key] - max(now_s, event.earliest_s)))
    for agent in sorted(holds):
        counts[agent] = (hold_counts or {}).get(agent, 0) + 1
        if counts[agent] >= 3 and now_s - repairs.get(agent, float('-inf')) >= 10.0:
            requested = True
            repairs[agent] = now_s
    return ExecutionPatch(version, edges, times, frozenset(history), holds, requested, counts, repairs)
