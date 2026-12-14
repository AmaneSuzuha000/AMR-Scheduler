# -*- coding: utf-8 -*-
"""统一时间-占用契约（Release 3 P1.3）。

“某资源在 ``[start_s, end_s)`` 内被某拥有者占用”这句话此前散落在预约日历、轨迹
验证器和外部对接层，各处的字段名、区间开闭约定与排序习惯都不一致。本模块把它
收敛成一个不可变规范形式，并给出跨进程稳定的摘要，供 TPG 重排、网关快照与审计
日志共享同一份口径。

职责边界（务必注意）：

* 本模块**只做资源级互斥检测**——同一 ``resource`` 上的半开区间重叠，以及同
  ``owner`` 豁免；不做容量、跟驰、方向、锁或安全停车判断。
* 容量与跟驰属于 G3 轨迹验证器的职责，见
  ``amr_sched.unified_runtime.spatiotemporal_planner`` 中的
  ``verify_guarded_trajectory``。本模块不复制其安全逻辑。
* 本模块不读写任何既有日历状态，纯粹是值对象与纯函数。

约定：

* 时间一律为整数秒、半开区间：``a.end_s == b.start_s`` 表示首尾相接但**不冲突**。
* 规范排序键固定为 ``(resource, start_s, end_s, owner)``；摘要基于该规范串，因此
  同一组声明在任何进程、任何 ``PYTHONHASHSEED`` 下摘要相同。
* 规范化幂等：``normalize_claims(normalize_claims(x)) == normalize_claims(x)``。
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

#: 摘要字段分隔符：普通文本中不会出现的控制字符，避免字段串联歧义。
FIELD_SEP = '\x1f'
#: 摘要行分隔符。
ROW_SEP = '\x1e'


class OccupancyContractError(RuntimeError):
    """占用契约相关错误的公共基类。"""


class StaleContract(OccupancyContractError):
    """两份契约的 ``epoch`` 不一致，说明其中一份已经过期。"""


class ContractConflict(OccupancyContractError):
    """两份契约在同一资源上存在互斥占用，无法合并。"""


@dataclass(frozen=True, order=True)
class OccupancyClaim:
    """一条资源占用声明：``resource`` 在 ``[start_s, end_s)`` 期间归 ``owner``。

    空区间（``start_s == end_s``）合法，表示一个瞬时接触或纯记账点；它不会与
    任何其它半开区间发生重叠。
    """

    resource: str
    start_s: int
    end_s: int
    owner: str

    def __post_init__(self) -> None:
        if not isinstance(self.resource, str) or not self.resource:
            raise ValueError('resource must be a non-empty string')
        if not isinstance(self.owner, str):
            raise ValueError('owner must be a string')
        if type(self.start_s) is not int or type(self.end_s) is not int:
            raise ValueError('start_s and end_s must be integer seconds')
        if self.end_s < 0:
            raise ValueError('end_s must be non-negative')
        if self.start_s > self.end_s:
            raise ValueError('start_s must not exceed end_s')

    def slot(self) -> tuple[str, int, int]:
        """返回 ``(resource, start_s, end_s)`` 三元组。"""
        return self.resource, self.start_s, self.end_s

    def as_record(self) -> dict[str, object]:
        """返回 JSON 安全的字典表示。"""
        return {
            'resource': self.resource,
            'start_s': self.start_s,
            'end_s': self.end_s,
            'owner': self.owner,
        }


def _attr(item: object, *names: str) -> Any:
    """按名字顺序读取第一个存在的属性，全部缺失时抛 ``ValueError``。"""
    for name in names:
        if hasattr(item, name):
            return getattr(item, name)
    raise ValueError(f'missing field: expected one of {names!r}')


def _coerce_claim(item: object) -> OccupancyClaim:
    """把 ``OccupancyClaim``、3/4 元组、dict 或鸭子类型行统一成声明对象。"""
    if isinstance(item, OccupancyClaim):
        return item
    if isinstance(item, Mapping):
        return OccupancyClaim(
            resource=str(_attr_values(item, 'resource')),
            start_s=_as_seconds(_attr_values(item, 'start_s', 'start'), 'start_s'),
            end_s=_as_seconds(_attr_values(item, 'end_s', 'end'), 'end_s'),
            owner=str(item.get('owner', '') or ''),
        )
    if isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
        values = list(item)
        if len(values) not in (3, 4):
            raise ValueError('a claim tuple must have 3 or 4 fields')
        owner = '' if len(values) == 3 else values[3]
        return OccupancyClaim(
            resource=str(values[0]),
            start_s=_as_seconds(values[1], 'start_s'),
            end_s=_as_seconds(values[2], 'end_s'),
            owner='' if owner is None else str(owner),
        )
    if not hasattr(item, 'resource'):
        raise ValueError(f'unsupported claim source: {type(item).__name__}')
    return OccupancyClaim(
        resource=str(getattr(item, 'resource')),
        start_s=_as_seconds(_attr(item, 'start_s', 'start'), 'start_s'),
        end_s=_as_seconds(_attr(item, 'end_s', 'end'), 'end_s'),
        owner=str(getattr(item, 'owner', '') or ''),
    )


def _attr_values(item: Mapping[str, Any], *names: str) -> Any:
    """从字典中按名字顺序读取第一个存在的键。"""
    for name in names:
        if name in item:
            return item[name]
    raise ValueError(f'missing field: expected one of {names!r}')


def _as_seconds(value: object, field: str) -> int:
    """把秒值规整为整数；``bool`` 与浮点一律视为非法，避免隐式截断。"""
    if type(value) is not int:
        raise ValueError(f'{field} must be an integer second')
    return value


def normalize_claims(claims: Iterable[object]) -> tuple[OccupancyClaim, ...]:
    """归一化占用声明：排序并按 ``(resource, owner)`` 合并相接或重叠区间。

    合并只在同一 ``resource``、同一 ``owner`` 内进行（``start_s <= 前一段 end_s``
    时合并，因此首尾相接的排他预约被折叠成一段连续占用）。返回值按
    ``(resource, start_s, end_s, owner)`` 升序，且本函数幂等。
    """
    coerced = [_coerce_claim(item) for item in claims]
    merged: list[OccupancyClaim] = []
    for claim in sorted(coerced,
                        key=lambda row: (row.resource, row.owner, row.start_s, row.end_s)):
        if merged:
            last = merged[-1]
            if (last.resource == claim.resource and last.owner == claim.owner
                    and last.start_s < last.end_s and claim.start_s < claim.end_s
                    and claim.start_s <= last.end_s):
                merged[-1] = OccupancyClaim(last.resource, last.start_s,
                                            max(last.end_s, claim.end_s), last.owner)
                continue
        merged.append(claim)
    return tuple(sorted(merged, key=lambda row: (row.resource, row.start_s, row.end_s, row.owner)))


def claims_overlap(a: OccupancyClaim, b: OccupancyClaim) -> bool:
    """半开区间重叠判定：非空区间且 ``a.start_s < b.end_s and b.start_s < a.end_s``。

    这是纯时间维度判定，**不比较资源**；资源维度的互斥由
    :func:`conflicting_pairs` 负责。空区间（``start_s == end_s``）与任何区间均不重叠。
    """
    return (
        a.start_s < a.end_s
        and b.start_s < b.end_s
        and a.start_s < b.end_s
        and b.start_s < a.end_s
    )


def _sorted_claims(claims: Iterable[object]) -> tuple[OccupancyClaim, ...]:
    """按 ``(resource, start_s, end_s, owner)`` 排序，但**不做**同 owner 合并。"""
    coerced = [_coerce_claim(item) for item in claims]
    return tuple(sorted(coerced, key=lambda row: (row.resource, row.start_s, row.end_s, row.owner)))


def conflicting_pairs(claims: Iterable[object], *,
                      same_owner_ok: bool = True) -> tuple[tuple[OccupancyClaim, OccupancyClaim], ...]:
    """返回同一资源上互斥的声明对，按确定性顺序排列。

    约定：

    * 只看 ``resource`` 相同且半开区间重叠的对；容量不足、跟驰净距、方向锁与
      安全停车全部属于 G3 轨迹验证器的职责，本函数**不判断**，以免在外部对接
      层制造一套与执行器不一致的安全语义。
    * 本函数**不合并**同 owner 的区间（合并是 :func:`normalize_claims` 的事），
      因此 ``same_owner_ok=False`` 时同一 owner 的重叠段同样会被报出来。
    * ``same_owner_ok=True``（默认）时同一 ``owner`` 的重叠段被豁免：同一台车
      连续占用同一资源的不同片段本就是一体。
    * 输出按 ``(resource, start_s, end_s, owner)`` 排序，与输入顺序无关。
    """
    rows = _sorted_claims(claims)
    by_resource: dict[str, list[OccupancyClaim]] = {}
    for claim in rows:
        if claim.start_s < claim.end_s:
            by_resource.setdefault(claim.resource, []).append(claim)
    pairs: list[tuple[OccupancyClaim, OccupancyClaim]] = []
    for resource in sorted(by_resource):
        group = by_resource[resource]
        for i, first in enumerate(group):
            for second in group[i + 1:]:
                if second.start_s >= first.end_s:
                    break
                if same_owner_ok and first.owner == second.owner:
                    continue
                pairs.append((first, second))
    return tuple(sorted(pairs))


def occupancy_digest(claims: Iterable[object]) -> str:
    """Hash a schema-versioned, length-prefixed canonical binary representation."""
    rows = normalize_claims(claims)
    canonical = bytearray(b'TOC\x01')
    canonical.extend(struct.pack('!Q', len(rows)))
    for claim in rows:
        resource = claim.resource.encode('utf-8')
        owner = claim.owner.encode('utf-8')
        canonical.extend(struct.pack('!Q', len(resource)))
        canonical.extend(resource)
        canonical.extend(struct.pack('!q', claim.start_s))
        canonical.extend(struct.pack('!q', claim.end_s))
        canonical.extend(struct.pack('!Q', len(owner)))
        canonical.extend(owner)
    return hashlib.sha256(canonical).hexdigest()


@dataclass(frozen=True)
class TimeOccupancyContract:
    """某一规划轮次（``epoch``）内的一组占用声明及其摘要。

    构造函数会校验 ``claims`` 已归一化且 ``digest`` 与之一致，因此外部导入的
    记录不会带着伪造摘要进入系统。请用 :meth:`from_claims` 生成契约。
    """

    epoch: int
    claims: tuple[OccupancyClaim, ...]
    digest: str

    def __post_init__(self) -> None:
        if type(self.epoch) is not int:
            raise ValueError('epoch must be an integer')
        claims = tuple(self.claims)
        object.__setattr__(self, 'claims', claims)
        normalized = normalize_claims(claims)
        if claims != normalized:
            raise ValueError('claims must be normalized before building a contract')
        if self.digest != occupancy_digest(normalized):
            raise ValueError('digest does not match the normalized claims')

    @staticmethod
    def from_claims(claims: Iterable[object], *, epoch: int = 0) -> TimeOccupancyContract:
        """由任意可接受的声明集合构造契约（自动归一化并计算摘要）。"""
        normalized = normalize_claims(claims)
        return TimeOccupancyContract(epoch=_as_seconds(epoch, 'epoch'), claims=normalized,
                                     digest=occupancy_digest(normalized))

    def extends(self, extra: Iterable[object], *, epoch: int | None = None) -> TimeOccupancyContract:
        """追加声明后返回新契约；若新声明与既有声明互斥则拒绝并保持原状。

        ``epoch`` 省略时沿用当前轮次（同一轮次内的增量），也可以显式推进轮次。
        本方法不修改 ``self``，失败时原契约逐字段不变。
        """
        merged = normalize_claims((*self.claims, *tuple(extra)))
        existing = frozenset(self.claims)
        for first, second in conflicting_pairs(merged):
            if first in existing and second in existing:
                continue
            raise ContractConflict(
                f'extension conflicts with existing claims on {first.resource!r}: '
                f'{first.slot()} owned by {first.owner!r} vs {second.slot()} '
                f'owned by {second.owner!r}'
            )
        return TimeOccupancyContract.from_claims(merged, epoch=self.epoch if epoch is None else epoch)

    def conflicts_with(self, other: TimeOccupancyContract) -> bool:
        """两份契约是否互斥：``epoch`` 不同或同资源占用冲突。"""
        if self.epoch != other.epoch:
            return True
        return bool(conflicting_pairs((*self.claims, *other.claims)))

    def assert_compatible_with(self, other: TimeOccupancyContract) -> None:
        """断言两份契约可共存；``epoch`` 不一致抛 :class:`StaleContract`。"""
        if self.epoch != other.epoch:
            raise StaleContract(f'contract epoch mismatch: {self.epoch} vs {other.epoch}')
        pairs = conflicting_pairs((*self.claims, *other.claims))
        if pairs:
            first, second = pairs[0]
            raise ContractConflict(
                f'occupancy conflict on {first.resource!r}: {first.slot()} owned by '
                f'{first.owner!r} vs {second.slot()} owned by {second.owner!r} '
                f'({len(pairs)} conflicting pair(s))'
            )

    def as_record(self) -> dict[str, object]:
        """返回 JSON 安全的字典表示（声明按规范顺序展开）。"""
        return {
            'epoch': self.epoch,
            'digest': self.digest,
            'claims': [claim.as_record() for claim in self.claims],
        }
