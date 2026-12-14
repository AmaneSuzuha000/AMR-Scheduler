# -*- coding: utf-8 -*-
"""R3 P2 —— 多工装对接公差模型（``tooling_tolerance``）回归测试。

覆盖点：容差边界（正好等于容差算接受）、接触力放宽、偏航角耦合拒绝、
工装不匹配、NaN/无穷拒绝、``select_best`` 的确定性与空结果。
"""

from __future__ import annotations

import json
from math import isfinite

import pytest

from amr_sched.integration.tooling_tolerance import (
    MAX_MAGNITUDE,
    REASON_INVALID_POSE,
    REASON_LATERAL,
    REASON_OK,
    REASON_TOOL_MISMATCH,
    REASON_YAW,
    REASONS,
    DockingPose,
    DockingReport,
    DockingToleranceModel,
    ToolingInterface,
    select_best,
)

MODEL = DockingToleranceModel()


def _interface(tool_id: str = 'tl-1', *, nominal: float = 1.0, tolerance: float = 0.5,
               compliance: float = 0.0) -> ToolingInterface:
    return ToolingInterface(tool_id, nominal, tolerance, compliance)


def test_pose_inside_tolerance_is_accepted_with_record():
    report = MODEL.evaluate(DockingPose('tl-1', 0.1, 1.2, 0.2, 10.0), _interface())
    assert report.accepted is True
    assert report.reason == REASON_OK
    assert report.tool_id == 'tl-1'
    assert report.residual_mm == pytest.approx(0.2236, abs=1e-3)
    assert report.residual_yaw_mrad == pytest.approx(0.2)


def test_residual_exactly_at_tolerance_is_accepted():
    # hypot(0, 1.5 - 1.0) == 0.5 == tolerance，边界必须算接受。
    report = MODEL.evaluate(DockingPose('tl-1', 0.0, 1.5, 0.0, 0.0), _interface())
    assert report.accepted is True
    assert report.residual_mm == pytest.approx(0.5)
    assert report.residual_mm <= 0.5


def test_residual_beyond_tolerance_is_rejected():
    report = MODEL.evaluate(DockingPose('tl-1', 0.0, 1.5001, 0.0, 0.0), _interface())
    assert report.accepted is False
    assert report.reason == REASON_LATERAL
    assert report.residual_mm > 0.5


def test_contact_force_widens_the_allowed_offset():
    interface = _interface(tolerance=0.2, compliance=0.05)
    pose_free = DockingPose('tl-1', 0.0, 2.0, 0.0, 0.0)
    assert MODEL.evaluate(pose_free, interface).reason == REASON_LATERAL
    loosened = MODEL.evaluate(DockingPose('tl-1', 0.0, 2.0, 0.0, 40.0), interface)
    assert loosened.accepted is True
    assert loosened.residual_mm == pytest.approx(1.0)
    # 负接触力按 0 处理（clip），与无接触力完全一致。
    assert (MODEL.evaluate(DockingPose('tl-1', 0.0, 2.0, 0.0, -50.0), interface)
            == MODEL.evaluate(pose_free, interface))


def test_yaw_is_rejected_beyond_the_coupled_limit():
    interface = _interface(tolerance=1.0)  # allowed 1.0 mm → yaw 上界 2.0 mrad
    at_limit = MODEL.evaluate(DockingPose('tl-1', 0.0, 1.0, 2.0, 0.0), interface)
    assert at_limit.accepted is True
    beyond = MODEL.evaluate(DockingPose('tl-1', 0.0, 1.0, -2.5, 0.0), interface)
    assert beyond.accepted is False
    assert beyond.reason == REASON_YAW
    assert beyond.residual_yaw_mrad == pytest.approx(2.5)
    # 角度上界随可用余量一起放宽。
    loose = MODEL.evaluate(DockingPose('tl-1', 0.0, 1.0, -2.5, 0.0), _interface(tolerance=2.0))
    assert loose.accepted is True


def test_tool_mismatch_is_reported_before_geometry():
    report = MODEL.evaluate(DockingPose('tl-9', 0.0, 1.0, 0.0, 0.0), _interface('tl-1'))
    assert report.accepted is False
    assert report.reason == REASON_TOOL_MISMATCH
    assert report.tool_id == 'tl-9'


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), float('-inf')])
def test_non_finite_pose_values_are_rejected(bad):
    report = MODEL.evaluate(DockingPose('tl-1', bad, 1.0, 0.0, 0.0), _interface())
    assert report.accepted is False
    assert report.reason == REASON_INVALID_POSE
    assert isfinite(report.residual_mm) and isfinite(report.residual_yaw_mrad)
    json.dumps(report.as_record())


def test_huge_offset_is_clipped_and_never_returns_infinity():
    report = MODEL.evaluate(DockingPose('tl-1', 1e308, 1e308, 1e308, 1e308), _interface())
    assert report.accepted is False
    assert isfinite(report.residual_mm)
    assert report.residual_mm <= MAX_MAGNITUDE
    assert report.reason in REASONS


def test_interface_validation_errors():
    with pytest.raises(ValueError):
        ToolingInterface('tl-1', 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        ToolingInterface('tl-1', 0.0, -0.5, 0.0)
    with pytest.raises(ValueError):
        ToolingInterface('tl-1', 0.0, 0.5, -0.1)
    with pytest.raises(ValueError):
        ToolingInterface('', 0.0, 0.5, 0.0)
    with pytest.raises(ValueError):
        ToolingInterface('tl-1', float('nan'), 0.5, 0.0)
    with pytest.raises(ValueError):
        ToolingInterface('tl-1', 0.0, float('nan'), 0.0)


def test_select_best_picks_smallest_accepted_residual_deterministically():
    interfaces = {
        'tl-a': _interface('tl-a', tolerance=1.0),
        'tl-b': _interface('tl-b', tolerance=1.0),
        'tl-c': _interface('tl-c', tolerance=1.0),
    }
    poses = {
        'tl-a': DockingPose('tl-a', 0.3, 1.0, 0.0, 0.0),   # residual 0.3
        'tl-b': DockingPose('tl-b', 0.1, 1.0, 0.0, 0.0),   # residual 0.1 → 最优
        'tl-c': DockingPose('tl-c', 5.0, 1.0, 0.0, 0.0),   # 超差
    }
    best = select_best(poses, interfaces)
    assert best is not None and best.tool_id == 'tl-b'
    reversed_poses = dict(reversed(list(poses.items())))
    assert select_best(reversed_poses, interfaces) == best
    assert select_best(poses, {'tl-a': interfaces['tl-a']}) == MODEL.evaluate(
        poses['tl-a'], interfaces['tl-a'])
    assert select_best({}, interfaces) is None
    assert select_best({'tl-zzz': DockingPose('tl-zzz', 0.0, 1.0, 0.0, 0.0)}, interfaces) is None
    assert select_best(poses, {'tl-c': interfaces['tl-c']}) is None


def test_select_best_breaks_ties_by_tool_id():
    interfaces = {name: _interface(name, tolerance=5.0) for name in ('tl-b', 'tl-a')}
    poses = {name: DockingPose(name, 0.2, 1.0, 0.0, 0.0) for name in ('tl-b', 'tl-a')}
    best = select_best(poses, interfaces)
    assert best is not None and best.tool_id == 'tl-a'
    assert best.residual_mm == pytest.approx(0.2)


def test_report_record_is_json_safe_and_reason_vocabulary_is_closed():
    report = DockingReport('tl-1', False, REASON_YAW, 0.25, 3.5)
    assert json.loads(json.dumps(report.as_record())) == {
        'tool_id': 'tl-1',
        'accepted': False,
        'reason': REASON_YAW,
        'residual_mm': 0.25,
        'residual_yaw_mrad': 3.5,
    }
    assert set(REASONS) == {REASON_OK, REASON_LATERAL, REASON_YAW, REASON_TOOL_MISMATCH,
                            REASON_INVALID_POSE}
    assert MODEL.evaluate(DockingPose('tl-1', 0.0, 1.0, 0.0, 0.0),
                          _interface()) == MODEL.evaluate(DockingPose('tl-1', 0.0, 1.0, 0.0, 0.0),
                                                          _interface())
