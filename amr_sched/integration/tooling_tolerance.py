# -*- coding: utf-8 -*-
"""多工装对接公差模型（Release 3 P2）。

AGV 上位机需要判断"这次对接是否可以在安全余量内完成"。工装不同、接触力不同，
可用位移余量也不同：标称偏移之外，允许的偏差由工装的几何公差加上接触力引起
的柔性补偿共同决定。本模块只做**一次性的静态判定**，不替代运动控制与力控，
也不读写任何运行时状态。

模型要点：

* ``allowed_mm = tolerance_mm + compliance_mm_per_n * max(0, contact_n)``：
  接触力越大，机械柔顺（浮动销、弹性缓冲）吸收的位移越多，可用余量随之放宽；
* ``residual_mm = hypot(lateral_mm, longitudinal_mm - nominal_offset_mm)``：
  横向与纵向偏差的欧氏合成，而不是两轴独立判定，避免把角点处的超差放过；
* 角度耦合 ``|yaw_mrad| <= 2 * allowed_mm`` 是**仿真近似**：毫米余量换算成
  毫弧度时按"每毫米允许 2 mrad"的经验比例处理，用于在缺少真实工装接触模型时
  给出量纲一致、可回归的上界，不代表实机标定结果；
* 全程数值 clip，NaN / 无穷输入一律拒绝（``reason='invalid_pose'``），
  绝不让异常浮点值外泄到日志或上层判定。
"""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite

#: 判定通过。
REASON_OK = 'ok'
#: 合成位移超出可用余量。
REASON_LATERAL = 'lateral_out_of_tolerance'
#: 偏航角超出角度耦合上界。
REASON_YAW = 'yaw_out_of_tolerance'
#: 位姿与工装不属于同一工装编号。
REASON_TOOL_MISMATCH = 'tool_mismatch'
#: 位姿含 NaN / 无穷，无法判定。
REASON_INVALID_POSE = 'invalid_pose'
#: 全部合法原因码。
REASONS = (REASON_OK, REASON_LATERAL, REASON_YAW, REASON_TOOL_MISMATCH, REASON_INVALID_POSE)

#: 数值 clip 上限（毫米/毫弧度）。超出即视为不可用，避免 inf 外泄。
MAX_MAGNITUDE = 1.0e6
#: 每毫米可用余量对应的角度上界（mrad/mm），仿真近似。
YAW_MRAD_PER_MM = 2.0


def _clip(value: float) -> float:
    """把浮点值限制在 ``[-MAX_MAGNITUDE, MAX_MAGNITUDE]`` 并消解 NaN。"""
    if value != value:  # NaN
        return 0.0
    if value > MAX_MAGNITUDE:
        return MAX_MAGNITUDE
    if value < -MAX_MAGNITUDE:
        return -MAX_MAGNITUDE
    return value


@dataclass(frozen=True)
class ToolingInterface:
    """一种工装的对接口几何参数。

    ``nominal_offset_mm`` 是标称纵向插入深度（可为负），``tolerance_mm`` 是几何
    公差半宽（必须为正），``compliance_mm_per_n`` 是每牛顿接触力的柔性补偿量。
    """

    tool_id: str
    nominal_offset_mm: float
    tolerance_mm: float
    compliance_mm_per_n: float

    def __post_init__(self) -> None:
        if not isinstance(self.tool_id, str) or not self.tool_id:
            raise ValueError('tool_id must be a non-empty string')
        for name, value in (('nominal_offset_mm', self.nominal_offset_mm),
                            ('tolerance_mm', self.tolerance_mm),
                            ('compliance_mm_per_n', self.compliance_mm_per_n)):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f'{name} must be a real number')
            if not isfinite(float(value)):
                raise ValueError(f'{name} must be finite')
        if float(self.tolerance_mm) <= 0.0:
            raise ValueError('tolerance_mm must be positive')
        if float(self.compliance_mm_per_n) < 0.0:
            raise ValueError('compliance_mm_per_n must be non-negative')


@dataclass(frozen=True)
class DockingPose:
    """一次对接动作的实测位姿（相对工装坐标系）。

    ``contact_n`` 为接触力（牛顿），负值在判定时被 clip 到 0。各字段允许为
    NaN / 无穷，由 :class:`DockingToleranceModel` 统一拒绝。
    """

    tool_id: str
    lateral_mm: float
    longitudinal_mm: float
    yaw_mrad: float
    contact_n: float


@dataclass(frozen=True)
class DockingReport:
    """一次对接判定的结果；``residual_*`` 均为非负幅值。"""

    tool_id: str
    accepted: bool
    reason: str
    residual_mm: float
    residual_yaw_mrad: float

    def as_record(self) -> dict[str, object]:
        """返回 JSON 安全的字典表示。"""
        return {
            'tool_id': self.tool_id,
            'accepted': self.accepted,
            'reason': self.reason,
            'residual_mm': float(self.residual_mm),
            'residual_yaw_mrad': float(self.residual_yaw_mrad),
        }


def _pose_is_finite(pose: DockingPose) -> bool:
    values = (pose.lateral_mm, pose.longitudinal_mm, pose.yaw_mrad, pose.contact_n)
    return all(isinstance(value, (int, float)) and not isinstance(value, bool)
               and isfinite(float(value)) for value in values)


class DockingToleranceModel:
    """把位姿与工装接口折算成可判定的 :class:`DockingReport`。"""

    def evaluate(self, pose: DockingPose, interface: ToolingInterface) -> DockingReport:
        """判定单次对接是否在容差内（确定性纯函数，无副作用）。"""
        if not _pose_is_finite(pose):
            return DockingReport(tool_id=str(pose.tool_id), accepted=False,
                                 reason=REASON_INVALID_POSE, residual_mm=0.0,
                                 residual_yaw_mrad=0.0)
        lateral = float(pose.lateral_mm)
        offset = min(MAX_MAGNITUDE, max(-MAX_MAGNITUDE, float(interface.nominal_offset_mm)))
        longitudinal = float(pose.longitudinal_mm)
        yaw = float(pose.yaw_mrad)
        contact = max(0.0, float(pose.contact_n))
        allowed_mm = _clip(float(interface.tolerance_mm) + float(interface.compliance_mm_per_n) * contact)
        residual_mm = _clip(hypot(lateral, longitudinal - offset))
        residual_yaw = _clip(abs(yaw))
        if pose.tool_id != interface.tool_id:
            return DockingReport(tool_id=str(pose.tool_id), accepted=False,
                                 reason=REASON_TOOL_MISMATCH, residual_mm=abs(residual_mm),
                                 residual_yaw_mrad=abs(residual_yaw))
        yaw_limit = _clip(allowed_mm * YAW_MRAD_PER_MM)
        if residual_mm > allowed_mm:
            return DockingReport(tool_id=interface.tool_id, accepted=False,
                                 reason=REASON_LATERAL, residual_mm=abs(residual_mm),
                                 residual_yaw_mrad=abs(residual_yaw))
        if residual_yaw > yaw_limit:
            return DockingReport(tool_id=interface.tool_id, accepted=False, reason=REASON_YAW,
                                 residual_mm=abs(residual_mm), residual_yaw_mrad=abs(residual_yaw))
        return DockingReport(tool_id=interface.tool_id, accepted=True, reason=REASON_OK,
                             residual_mm=abs(residual_mm), residual_yaw_mrad=abs(residual_yaw))


def select_best(pose_by_tool: dict[str, DockingPose],
                interfaces: dict[str, ToolingInterface]) -> DockingReport | None:
    """在多个候选工装中挑选合成位移最小的通过项；全部不通过返回 ``None``。

    遍历顺序固定为 ``tool_id`` 升序，并用 ``(residual_mm, tool_id)`` 作为最终
    排序键，因此相同输入必然给出同一份报告，不受字典插入顺序影响。
    """
    model = DockingToleranceModel()
    candidates: list[DockingReport] = []
    for tool_id in sorted(pose_by_tool):
        interface = interfaces.get(tool_id)
        pose = pose_by_tool[tool_id]
        if interface is None:
            continue
        report = model.evaluate(pose, interface)
        if report.accepted:
            candidates.append(report)
    if not candidates:
        return None
    return min(candidates, key=lambda report: (report.residual_mm, report.tool_id))
