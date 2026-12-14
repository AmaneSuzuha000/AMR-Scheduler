# -*- coding: utf-8 -*-
"""只读 MES/WMS 网关适配器接口（Release 3 P2）。

设计目标：把"从外部 MES / WMS 取一份数据"这件事收敛成一个**只能读**的窄接口，
让调度内核拿到的是不可回写的快照，而不是一个能动外部系统的句柄。

类型层面的只读契约：

* 本模块不定义任何变更通道（不改写、不提交、不推送、不发布、不回传）；
  :class:`ReadOnlyGateway` 的成员只有 ``name`` / ``available()`` / ``fetch()``；
* 本模块不发网络请求，取数动作完全由调用方注入的可调用对象承担，网关只负责
  快照化（深拷贝 + 规范摘要）；
* 因此"只读"不是运行期约定，而是接口形状本身没有第二个方向。

快照语义：``fetch`` 返回的 ``payload`` 是源数据的深拷贝，调用方修改它既不会
影响数据源，也不会影响已产出的摘要；``digest`` 基于排序后的规范 JSON 编码，
因此同一份数据在不同进程、不同字典插入顺序下摘要一致。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


class GatewayNotConfigured(RuntimeError):
    """网关没有配置数据源，或数据源在取数时失败。"""


class GatewayReadOnlyError(RuntimeError):
    """注入的取数对象不是只读可调用对象，只读契约被破坏。"""


def _json_fallback(value: object) -> str:
    """无法原生序列化的值退化为稳定的类型标记，保证摘要总能算出来。"""
    return f'<unsupported {type(value).__name__}>'


def snapshot_digest(payload: Mapping[str, Any]) -> str:
    """对载荷做规范 JSON 编码后取 sha256 摘要；跨进程稳定。"""
    canonical = json.dumps(dict(payload), sort_keys=True, separators=(',', ':'),
                           ensure_ascii=False, allow_nan=False, default=_json_fallback)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class GatewaySnapshot:
    """一次取数的不可回写结果。

    ``payload`` 为深拷贝后的普通字典，构造时不校验形状；形状校验发生在
    :class:`CallableGatewayAdapter` 取数路径上，避免快照层重复报错。
    """

    source: str
    captured_s: int
    payload: dict[str, Any]
    digest: str

    def as_record(self) -> dict[str, Any]:
        """返回 JSON 安全的字典表示（``payload`` 再深拷贝一次，互不牵连）。"""
        return {
            'source': self.source,
            'captured_s': self.captured_s,
            'digest': self.digest,
            'payload': deepcopy(self.payload),
        }


@runtime_checkable
class ReadOnlyGateway(Protocol):
    """只读网关形状：名字、可用性、一次取数。没有第二个方向。"""

    name: str

    def available(self) -> bool:
        """网关是否可以取数。"""
        ...

    def fetch(self, *, now_s: int) -> GatewaySnapshot:
        """在 ``now_s`` 时刻取一份快照。"""
        ...


#: 注入的取数函数形状：无参数、返回映射。
ReadSource = Callable[[], Mapping[str, Any]]


class CallableGatewayAdapter:
    """把注入的只读取值函数适配成 :class:`ReadOnlyGateway`。

    ``read`` 必须是无参可调用对象；传入可变容器（例如字典）会被拒绝——那等于
    允许外部绕过快照直接改动底层数据，与只读契约冲突。取数过程中抛出的任何
    异常都被包装成 :class:`GatewayNotConfigured`（保留原始 ``__cause__``），
    使调用方只需处理一种失败类型。
    """

    def __init__(self, name: str, read: ReadSource | None = None) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError('gateway name must be a non-empty string')
        if read is not None and not callable(read):
            raise GatewayReadOnlyError(
                f'gateway {name!r} needs a read-only callable source, '
                f'got {type(read).__name__}'
            )
        self._name = name
        self._read = read

    @property
    def name(self) -> str:
        """网关名字（在注册表中唯一）。"""
        return self._name

    def available(self) -> bool:
        """是否已注入数据源。"""
        return self._read is not None

    def fetch(self, *, now_s: int) -> GatewaySnapshot:
        """取一份深拷贝快照并附上摘要。"""
        if self._read is None:
            raise GatewayNotConfigured(f'gateway {self._name!r} has no read source')
        if type(now_s) is not int:
            raise ValueError('now_s must be an integer second')
        try:
            raw = self._read()
        except Exception as exc:  # 数据源侧的任意失败统一包装，保留 cause
            raise GatewayNotConfigured(
                f'gateway {self._name!r} source failed: {exc}'
            ) from exc
        if not isinstance(raw, Mapping):
            raise ValueError(
                f'gateway {self._name!r} source must return a mapping, got {type(raw).__name__}'
            )
        payload = deepcopy(dict(raw))
        return GatewaySnapshot(source=self._name, captured_s=now_s, payload=payload,
                              digest=snapshot_digest(payload))


class GatewayRegistry:
    """按名字登记只读网关，并按名字顺序收集快照。

    单个网关失败不会中断整批收集：失败项以 ``{'name', 'error'}`` 记录，成功项
    直接展开快照记录，输出按网关名字升序，便于逐行比对审计。
    """

    def __init__(self) -> None:
        self._gateways: dict[str, ReadOnlyGateway] = {}

    def register(self, gateway: ReadOnlyGateway) -> None:
        """登记一个网关；形状不合格或重名时抛 ``ValueError``。"""
        name = getattr(gateway, 'name', None)
        if not isinstance(name, str) or not name.strip():
            raise ValueError('gateway.name must be a non-empty string')
        if not callable(getattr(gateway, 'available', None)):
            raise ValueError(f'gateway {name!r} must provide available()')
        if not callable(getattr(gateway, 'fetch', None)):
            raise ValueError(f'gateway {name!r} must provide fetch()')
        if name in self._gateways:
            raise ValueError(f'gateway {name!r} already registered')
        self._gateways[name] = gateway

    def names(self) -> tuple[str, ...]:
        """已登记网关名字，升序。"""
        return tuple(sorted(self._gateways))

    def get(self, name: str) -> ReadOnlyGateway:
        """按名字取回网关；不存在抛 ``KeyError``。"""
        return self._gateways[name]

    def snapshot_all(self, *, now_s: int) -> tuple[dict[str, Any], ...]:
        """按名字升序收集全部快照，单个失败不中断其它。"""
        if type(now_s) is not int:
            raise ValueError('now_s must be an integer second')
        rows: list[dict[str, Any]] = []
        for name in sorted(self._gateways):
            gateway = self._gateways[name]
            try:
                if not gateway.available():
                    raise GatewayNotConfigured(f'gateway {name!r} is not available')
                snapshot = gateway.fetch(now_s=now_s)
            except Exception as exc:  # 批处理语义：失败即记录，不向外扩散
                rows.append({'name': name, 'error': str(exc) or type(exc).__name__})
            else:
                rows.append({'name': name, **snapshot.as_record()})
        return tuple(rows)
