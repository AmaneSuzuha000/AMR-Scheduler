"""Frozen selector fixtures from the pre-slim CVCR controllers at abb8b2d3."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.cvcr import LGCVCRPolicy, PhysicalCVCRCoordinator
from amr_sched.cvcr.clock import virtual_clock_scope
from amr_sched.cvcr.observations import (
    compute_expert_action_mask,
    compute_expert_v7_state,
    compute_expert_v9_state,
)
from amr_sched.cvcr.policy_helpers import load_internal_cvcr_policy
from amr_sched.cvcr.snapshot import OperationSnapshot
from amr_sched.cvcr.v15_ea_joint import V15AdaptiveController
from amr_sched.cvcr.v16_frontier import V16AdaptiveController, V16FrontierPolicy, extract_v16_context
from amr_sched.cvcr.v17_window_protection import V17AdaptiveController
from amr_sched.cvcr.v18_frontier_synthesis import V18AdaptiveController
from amr_sched.entities import Agv, Task, TaskPriority, TaskStatus
from amr_sched.external_execution import ExternalExecution
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.reschedule import ReschedulePolicy
from amr_sched.simulation import SimulationConfig, Simulator
from Tests.test_ros2_nav2_cvcr_loop import _build_physical_bypass_network


def _frozen_v12() -> np.ndarray:
    obs = np.zeros(44, dtype=np.float32)
    obs[[3, 4, 7, 9, 14, 34, 41]] = [0.7, 0.65, 0.25, 0.03, 0.65, 0.75, 0.25]
    return obs


def _controller_sim():
    net, _ = _build_physical_bypass_network()
    tasks = [
        Task("T0", "S0", "W0", due_step=80),
        Task("T1", "S1", "W1", release_step=40, due_step=120, priority=TaskPriority.URGENT),
    ]
    operation = OperationSnapshot(
        "OP0", ("T0",), "W0", crew_id=1, tool_id=1, proc_steps=4, due_step=90,
    )
    return SimpleNamespace(
        network=net,
        tasks=tasks,
        agvs=[Agv("r0", max_speed=0.5, start_node="S0"), Agv("r1", max_speed=0.5, start_node="S1")],
        config=SimpleNamespace(max_steps=100),
        _step_cursor=0,
        _task_by_id={task.task_id: task for task in tasks},
        _prod_tracker=SimpleNamespace(operations=[operation]),
        _env_last_replan_tick=-1,
    )


def _physical_sim() -> tuple[Simulator, list[OperationSnapshot]]:
    net, coords = _build_physical_bypass_network()
    robots = {"r0": "S0", "r1": "S1"}
    gates = {
        robot: ExternalExecution(
            "sc", robot, coords[start], run_id="retained_cvcr", source="localized", namespace_routes=True,
        )
        for robot, start in robots.items()
    }
    sim = Simulator(
        net,
        [Task("T0", "J0", "W0", due_step=250), Task("T1", "S1", "W1", due_step=250)],
        [Agv(robot, max_speed=0.5, start_node=start) for robot, start in robots.items()],
        SpaceTimeAStarPlanner(max_speed=0.5, dt=0.5),
        GreedyAllocator(),
        SimulationConfig(
            dt=0.5, max_steps=1200, load_time=0.5, unload_time=0.5, idle_retreat=False,
            deadlock_timeout=0, reschedule_policy=ReschedulePolicy.NONE,
        ),
        executions=gates,
    )
    sim.reset()
    for gate in gates.values():
        receipt = sim.execution_feedback(
            {**gate.envelope(), "event": "POSE", "pose": [*gate.start_xy, 0.0], "seq": 1, "timestamp": 0.0},
            0.0,
        )
        assert receipt["accepted"], receipt
    ops = [
        OperationSnapshot("OP0", ("T0",), "W0", crew_id=1, tool_id=1, proc_steps=4, due_step=280),
        OperationSnapshot("OP1", ("T1",), "W1", crew_id=1, tool_id=1, proc_steps=4, due_step=280),
    ]
    return sim, ops


def _selector_state(controller):
    return (
        controller.locked_mode,
        controller.policy.active_subscope,
        controller.last_dec,
        controller.v7_last_dec,
        controller.v10_last_dec,
    )


@pytest.mark.parametrize(
    "tick,last_dec,feature,value,expected",
    [
        pytest.param(9, 8, 18, 1.0, (3, 9, (True, False)), id="rising-fault"),
        pytest.param(45, 10, 9, 0.03, (0, 10, (False, False)), id="calm-low-leverage"),
        pytest.param(23, 8, 30, 0.67, (3, 23, (False, False)), id="rcdr-before-epoch"),
    ],
)
def test_v15_frozen_rcdr_actions(tick, last_dec, feature, value, expected):
    controller = V15AdaptiveController()
    controller.last_dec = last_dec
    obs = _frozen_v12()
    obs[feature] = value
    action = controller.select_action(obs, {"action_mask": np.ones(9, dtype=np.int8), "step": tick})
    assert (action, controller.last_dec, controller.prev_emerg) == expected


@pytest.mark.parametrize(
    "version,controller_type,profile,close_step,tick,feature,expected",
    [
        pytest.param("v16", V16AdaptiveController, "calm", 26, 10, None,
                     (5, None, None, 10, -999, -999), id="v16-imminent-window-overrides-calm"),
        pytest.param("v16", V16AdaptiveController, "quality", 80, 24, 8,
                     (3, None, None, 24, 24, -999), id="v16-windowed-restraint"),
        pytest.param("v16", V16AdaptiveController, "quality", None, 0, None,
                     (5, "V15_SOFT", None, 0, -999, -999), id="v16-learned-unwindowed"),
        pytest.param("v16", V16AdaptiveController, "calm", None, 0, 18,
                     (2, "V7_CALM", "V7_E1_FAST_RESCUE", -999, 0, -999), id="v16-calm-rescue"),
        pytest.param(None, V16AdaptiveController, "quality", None, 0, None,
                     (5, "V10_GUIDED", "V10_E6_BALANCE_KM_LRHO", -999, -999, 0), id="v16-structural-fallback"),
        pytest.param("v17", V17AdaptiveController, "quality", None, 0, None,
                     (5, "V10_GUIDED", "V10_E6_BALANCE_KM_LRHO", -999, -999, 0), id="v17-inherits-v16"),
        pytest.param("v18", V18AdaptiveController, "quality", None, 0, None,
                     (5, "V10_GUIDED", None, -999, -999, 0), id="v18-clears-subscope"),
    ],
)
def test_frozen_portfolio_actions(version, controller_type, profile, close_step, tick, feature, expected):
    sim = _controller_sim()
    sim._step_cursor = tick
    if close_step is not None:
        sim._prod_tracker.operations[0].resource_windows = ((8, close_step),)
    controller = controller_type(
        policy=load_internal_cvcr_policy(version) if version else V16FrontierPolicy(),
        profile=profile,
    )
    if tick:
        controller.last_dec = 8
    obs = _frozen_v12()
    if feature is not None:
        obs[feature] = 0.5 if feature == 8 else 1.0
    action = controller.select_action(obs, {"action_mask": np.ones(9, dtype=np.int8), "step": tick}, sim)
    assert (action, *_selector_state(controller)) == expected


def test_v16_latches_calm_on_execution_drift():
    sim = _controller_sim()
    controller = V16AdaptiveController(policy=load_internal_cvcr_policy("v16"))
    mask = np.ones(9, dtype=np.int8)
    obs = _frozen_v12()
    assert controller.select_action(obs, {"action_mask": mask, "step": 0}, sim) == 5
    assert controller.locked_mode == "V15_SOFT"

    sim._step_cursor = 1
    sim._execution_feedback = SimpleNamespace(is_empty=lambda: False)
    obs[18] = 1.0
    assert controller.select_action(obs, {"action_mask": mask, "step": 1}, sim) == 2
    assert controller.locked_mode == "V7_CALM"
    assert controller.policy.active_subscope == "V7_E1_FAST_RESCUE"

    sim._step_cursor = 2
    sim._execution_feedback = None
    assert controller.select_action(obs, {"action_mask": mask, "step": 2}, sim) == 0
    assert controller.locked_mode == "V7_CALM"
    assert controller.v7_last_dec == 1


def test_frozen_observations_and_masks():
    sim = _controller_sim()
    sim._step_cursor = 28
    sim._blocked_since = {"r0": 24}
    sim._traffic_weights_q3 = {("J0", "M_FAST"): 24}
    sim.tasks[0].status = TaskStatus.ASSIGNED
    sim.tasks[0].assigned_agv = "r0"
    sim._faulted_agvs = {"r0"}
    tracker = sim._prod_tracker
    obs = _frozen_v12()
    options = dict(
        last_replan_tick=8, recent_conflict_ticks=3,
        decision_logs=[{"predicted_makespan": 26}, {"predicted_makespan": 40, "improved_delta": 20, "step_churn": 1}],
    )
    v7 = compute_expert_v7_state(sim, tracker, obs[:22], **options)
    v9 = compute_expert_v9_state(sim, tracker, **options)
    # V16 supplies the archived 22-feature prefix directly on the V7 path.
    np.testing.assert_array_equal(v7, np.array([
        0, 0, 0, 0.7, 0.65, 0, 0, 0.25, 0, 0.03, 0, 0, 0, 0, 0.65, 0, 0, 0, 0, 0, 0, 0,
        1, 0, 0.1, 1/6, 0, 1/6, 1, 0, 0.6, 0, 0.1125, 0, 0, 1/6, 2/3, 10/27, 0, 1/6,
    ], dtype=np.float32))
    np.testing.assert_array_equal(v9, np.array([
        0, 0, 0, 1, 1, 1, 0, 0.2, 2, 0.15, 0.3, 0.28,
        1, 0, 0.1, 1/6, 0, 1/6, 1, 0, 0.6, 0, 0.1125, 0, 0, 1/6, 2/3, 10/27, 0, 1/6,
        0.25, 0.5775, 0, 0.2, 0, 2/24, 1, 0,
    ], dtype=np.float32))
    np.testing.assert_array_equal(extract_v16_context(sim, tracker, obs, v7, tick=28), np.array([
        0, 0, 0.25, 0.25, 0, 0, 0, 0.125, 0.03, 0.25, 0, 0.14, 0.46051702, 5/9, 1, 0.5, 2/3, 5/9, 1, 0.29,
    ], dtype=np.float32))
    np.testing.assert_array_equal(compute_expert_action_mask(sim, last_replan_tick=8), [1] * 9)
    np.testing.assert_array_equal(compute_expert_action_mask(sim, last_replan_tick=28), [1] + [0] * 8)
    sim.tasks[0].status = TaskStatus.COMPLETED
    np.testing.assert_array_equal(compute_expert_action_mask(sim, last_replan_tick=8), [1] + [0] * 8)


@pytest.mark.parametrize("version,missing", [("v16", "V16"), ("v17", "V17"), ("v18", "V17"), ("v18", "PGMPO")])
def test_internal_policy_requires_packaged_checkpoints(version, missing, tmp_path, monkeypatch):
    from amr_sched.cvcr import v16_frontier, v17_window_protection, v18_frontier_synthesis

    checkpoint = tmp_path / "missing.npz"
    if missing == "V16":
        monkeypatch.setattr(v16_frontier, "DEFAULT_V16_CKPT", checkpoint)
    elif missing == "V17":
        monkeypatch.setattr(v17_window_protection, "DEFAULT_V17_CKPT", checkpoint)
    else:
        monkeypatch.setattr(v18_frontier_synthesis, "_PGMPO_NPZ_PATH", checkpoint)
        monkeypatch.setattr(v18_frontier_synthesis, "_PGMPO_PT_PATH", checkpoint.with_suffix(".pt"))

    message = f"Required {missing} checkpoint not found" if missing != "PGMPO" else "Checkpoint file not found"
    with pytest.raises(FileNotFoundError, match=message):
        load_internal_cvcr_policy(version)


@pytest.mark.parametrize("version", ["v16", "v17", "v18", "V16_CALM_FAST", "V17_BALANCED", "V18_FRONTIER_SYNTHESIS"])
def test_physical_coordinator_reuses_loaded_policy(version, monkeypatch):
    sim, ops = _physical_sim()
    coordinator = PhysicalCVCRCoordinator(sim, ops, policy_method=version, budget_ms=50, use_rust=False)
    assert isinstance(coordinator._cached_v_policy, V16FrontierPolicy)
    models = []
    propose = LGCVCRPolicy.propose

    def observe_proposal(self, snapshot, *, budget_ms):
        result = propose(self, snapshot, budget_ms=budget_ms)
        assert self._last_kitting_decision["policy_version"] == coordinator.policy_method
        models.append(self.v15_policy)
        return result

    monkeypatch.setattr(LGCVCRPolicy, "propose", observe_proposal)
    with virtual_clock_scope():
        for tick, objective in [(0, 114.0), (1, 117.5)]:
            report = coordinator.step_coordination(now_wall=0.5 * tick, force_replan=True)
            assert report.tick == tick
            assert report.triggered and report.receipt_accepted, report.receipt_reasons
            assert report.eval_objective == objective
            sim.step_once()
    assert len(models) == 2
    assert models[0] is models[1] is coordinator._cached_v_policy
