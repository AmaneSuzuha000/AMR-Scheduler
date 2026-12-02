"""Stage 2 WP4: Track B Cross-Fidelity Evaluation (T0 -> T4, Zero Weight Mutation).

Evaluates frozen Track B discrete/physical policies (`rule_v10`, `IJCAI26_PGMPO`,
`EJOR26_Wu_GRU_Attn`, `V18_EA_JOINT`, `V19_ADAPTIVE_RL`, `V20_1_NAJS` — ZERO weight
mutations, NO `V21`) across 5 progressively higher-fidelity tiers (`T0..T4`) while
strictly preserving `OperationSnapshot` crews, tools, precedence, and cargo custody:
  - `T0_DiscreteNominal`: Nominal discrete `Simulator` + `ProductionTracker`
  - `T1_DiscreteCorridorClosure`: Discrete `Simulator` + `P2` corridor closure + travel drift
  - `T2_ExternalExecKIN`: Layer B `PhysicalCVCRCoordinator` + `ExternalExecution` kinematics
  - `T3_ContinuousSweptOpenLoop`: Continuous `dt_sub=0.20s` swept `BrakingInvariantShield`
      multi-AMR kinematics + turning delays driving `ExternalExecution` gates (open-loop)
  - `T4_PhysicalFeedbackClosedLoop`: Identical continuous `dt_sub=0.20s` swept physics
      with closed-loop `Nav2RobotTelemetry` + `CorridorObstacleReport` feedback into CVCR
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import sys
import time
import uuid
from typing import Any

import numpy as np
from scipy.stats import kendalltau, spearmanr

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.allocation.greedy import GreedyAllocator
from amr_sched.baselines.policy_registry import (
    build_external_proposer,
    is_external_policy,
    run_discrete_episode,
    summarize_physical_run,
)
from amr_sched.cvcr.auditor import IndependentAuditor
from amr_sched.cvcr.p2_perturbation import P2PerturbationConfig
from amr_sched.cvcr.physical_bridge import (
    CorridorObstacleReport,
    Nav2RobotTelemetry,
    PhysicalCVCRCoordinator,
)
from amr_sched.entities import Agv, MaterialType, Task, TaskPriority, TaskStatus
from amr_sched.external_execution import ExternalExecution
from amr_sched.network import Network, Node
from amr_sched.planners.spacetime_astar import SpaceTimeAStarPlanner
from amr_sched.simulation import SimulationConfig, Simulator
from amr_sched.workshop import WorkshopScene
from tools.live_bridge.fleet_config import point_execution_network
from tools.wheelset_scene.workshop_v2_layout import build_improved_scene, build_v2_nav_graph
from amr_sched.cvcr.snapshot import OperationSnapshot
from experiments.res_guided_avoidance.geometry_and_shield import BrakingInvariantShield, CircleState, FootprintConfig
try:
    from experiments.run_dual_layer_reconciliation import _build_track1_spec, _build_track2_spec
except ImportError:
    from experiments.run_g4_dual_layer_reconciliation import _build_track1_spec, _build_track2_spec
from experiments.stage2_coordination import S2_OUT_DIR, S2_RESULTS_DIR
from experiments.stage2_coordination.motion_controllers import KinematicLimits, m1_curvature_pure_pursuit

TRACK_B_POLICIES: tuple[str, ...] = (
    "rule_v10",
    "IJCAI26_PGMPO",
    "EJOR26_Wu_GRU_Attn",
    "V18_EA_JOINT",
    "V19_ADAPTIVE_RL",
    "V20_1_NAJS",
)

TIERS: tuple[str, ...] = (
    "T0_DiscreteNominal",
    "T1_DiscreteCorridorClosure",
    "T2_ExternalExecKIN",
    "T3_ContinuousSweptOpenLoop",
    "T4_PhysicalFeedbackClosedLoop",
)


def snapshot_frozen_track_b_weights() -> dict[str, str]:
    """Compute SHA-256 digests of all pre-Stage-2 frozen checkpoints (excluding `stage2/`)."""
    ckpt_root = ROOT / "amr_sched" / "checkpoints"
    hashes: dict[str, str] = {}
    for p in sorted(ckpt_root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if "/stage2/" in rel:
            continue
        hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def _build_track3_scale8_spec(*, physical: bool, seed: int) -> tuple[Any, list[Task], list[Agv], list[OperationSnapshot], dict[str, ExternalExecution]]:
    """Build 8-AMR multi-bay workshop topology with precedence & alternate bays/crews."""
    scene = WorkshopScene(build_v2_nav_graph(build_improved_scene()))
    net = point_execution_network(scene.network()) if physical else scene.network()
    starts = {
        "AGV_1": "J_S_65", "AGV_2": "J_S_90", "AGV_3": "J_S_142", "AGV_4": "J_S_85",
        "AGV_5": "J_S_105", "AGV_6": "J_S_108", "AGV_7": "J_S_125", "AGV_8": "J_S_130",
    }
    # Fall back safely to existing node IDs if any key is absent on v2 graph
    all_junc = sorted(nid for nid in net.nodes if nid.startswith("J_"))
    for idx, k in enumerate(list(starts.keys())):
        if starts[k] not in net.nodes:
            starts[k] = all_junc[idx % len(all_junc)]
    s_off = (seed % 5) * 3
    tasks = [
        Task("K_01", pickup="D_TEARDOWN_0", dropoff="D_INSPECTION_0", release_step=0, due_step=150 + s_off),
        Task("K_02", pickup="D_INSPECTION_1", dropoff="D_PREP_IN", release_step=2, due_step=185 + s_off),
        Task("K_03", pickup="D_PREP_OUT", dropoff="D_PRESS_IN", release_step=0, due_step=200 + s_off),
        Task("K_04", pickup="D_PRESS_OUT", dropoff="D_CLOSING_IN", release_step=4, due_step=210 + s_off, priority=TaskPriority.URGENT),
        Task("K_05", pickup="D_FINISHING_0", dropoff="D_STORAGE", release_step=6, due_step=235 + s_off),
        Task("K_06", pickup="D_FINISHING_1", dropoff="D_UNKNOWN", release_step=8, due_step=255 + s_off),
        Task("K_07", pickup="D_TEARDOWN_0", dropoff="D_PREP_IN", release_step=10, due_step=270 + s_off),
        Task("K_08", pickup="D_PREP_OUT", dropoff="D_CLOSING_IN", release_step=12, due_step=290 + s_off),
    ]
    ops = [
        OperationSnapshot("OP_W1", ("K_01",), "D_INSPECTION_0", crew_id=1, tool_id=1, proc_steps=5, due_step=170 + s_off, eligible_bays=("D_INSPECTION_0", "D_INSPECTION_1"), eligible_crews=(1, 2)),
        OperationSnapshot("OP_W2", ("K_02",), "D_PREP_IN", crew_id=2, tool_id=2, proc_steps=5, due_step=215 + s_off, predecessor_op_id="OP_W1", eligible_bays=("D_PREP_IN",), eligible_crews=(2, 3)),
        OperationSnapshot("OP_W3", ("K_03",), "D_PRESS_IN", crew_id=3, tool_id=3, proc_steps=6, due_step=225 + s_off, eligible_bays=("D_PRESS_IN",), eligible_crews=(3, 4)),
        OperationSnapshot("OP_W4", ("K_04",), "D_CLOSING_IN", crew_id=4, tool_id=4, proc_steps=6, due_step=240 + s_off, predecessor_op_id="OP_W3", is_urgent=True, eligible_bays=("D_CLOSING_IN",), eligible_crews=(1, 4)),
        OperationSnapshot("OP_W5", ("K_05", "K_07"), "D_STORAGE", crew_id=1, tool_id=1, proc_steps=7, due_step=295 + s_off, predecessor_op_id="OP_W2"),
        OperationSnapshot("OP_W6", ("K_06", "K_08"), "D_UNKNOWN", crew_id=2, tool_id=2, proc_steps=7, due_step=315 + s_off, predecessor_op_id="OP_W4"),
    ]
    gates: dict[str, ExternalExecution] = {}
    if physical:
        run_id = uuid.uuid4().hex
        gates = {
            rid: ExternalExecution(
                "rail_workshop_scale8",
                rid,
                (net.nodes[s].x, net.nodes[s].y),
                source="localized",
                run_id=run_id,
                namespace_routes=True,
                arrival_tolerance=0.25,
                timeout=8.0,
            )
            for rid, s in starts.items()
        }
    agvs = [Agv(rid, max_speed=0.85, start_node=s, load_time=1.0, unload_time=1.0) for rid, s in starts.items()]
    return net, tasks, agvs, ops, gates


class _WorkshopContinuousPhysics:
    """Swept continuous 2D multi-AMR driver (`dt_sub=0.20s`, `BrakingInvariantShield`) over workshop graph."""

    def __init__(self, net: Network, gates: dict[str, ExternalExecution], *, speed_limit: float = 0.85, enable_turns: bool = True) -> None:
        self.net = net
        self.dt_sub = 0.20
        self.speed_limit = float(speed_limit)
        self.enable_turns = enable_turns
        self.shield = BrakingInvariantShield(
            footprint=FootprintConfig(mode="circle", radius_m=0.32, half_offset_m=0.0),
            max_v=self.speed_limit,
            max_omega=1.6,
            dt=self.dt_sub,
        )
        self.state: dict[str, dict[str, Any]] = {}
        for rid, g in gates.items():
            self.state[rid] = {
                "x": float(g.start_xy[0]),
                "y": float(g.start_xy[1]),
                "theta": 0.0,
                "v": 0.0,
                "omega": 0.0,
                "seq": g.last_seq,
                "route_id": None,
                "start_t": 0.0,
                "nom_dur": 1.0,
                "shield_brakes": 0,
                "total_steps": 0,
                "turn_s": 0.0,
            }
        self.min_pair_clear_m = 9.9
        self.collisions = 0
        self.shield_interventions = 0

    def step_macro_second(
        self,
        sim: Simulator,
        t_macro: float,
        *,
        speed_factors: dict[str, float],
        blocked_edges: set[tuple[str, str]],
    ) -> tuple[dict[str, dict[str, Any]], set[tuple[str, str]]]:
        """Advance continuous kinematics over 5 x 0.20s substeps and return telemetry + congested corridors."""
        gates = sim.executions or {}
        limits = KinematicLimits(max_v=self.speed_limit, max_omega=1.6)
        congested_edges: set[tuple[str, str]] = set()

        for rid, gate in gates.items():
            gate.drain_commands()
            if gate.fault and gate.bound:
                evt = "STOPPED" if not gate.stopped else "POSE"
                st = self.state[rid]
                st["seq"] += 1
                sim.execution_feedback(
                    {
                        **gate.envelope(),
                        "event": evt,
                        "pose": [st["x"], st["y"], st["theta"]],
                        "seq": st["seq"],
                        "timestamp": t_macro,
                    },
                    t_macro,
                )

        # Run 5 x 0.20s swept substeps per macro second
        for sub_i in range(5):
            t_sub = t_macro + (sub_i + 1) * self.dt_sub
            # Snapshot poses for symmetric perception
            circles = {
                rid: CircleState(
                    self.state[rid]["x"],
                    self.state[rid]["y"],
                    self.state[rid]["v"] * math.cos(self.state[rid]["theta"]),
                    self.state[rid]["v"] * math.sin(self.state[rid]["theta"]),
                    0.32,
                )
                for rid in gates
            }
            for rid, gate in gates.items():
                st = self.state[rid]
                if gate.fault:
                    continue
                cmd = gate.command
                if cmd is None or gate.state != "moving":
                    st["v"] = 0.0
                    st["omega"] = 0.0
                    continue
                if st["route_id"] != cmd["route_id"]:
                    st["route_id"] = cmd["route_id"]
                    st["start_t"] = t_sub - self.dt_sub
                    tx0, ty0 = float(cmd["target_xy"][0]), float(cmd["target_xy"][1])
                    dist0 = math.hypot(tx0 - st["x"], ty0 - st["y"])
                    st["nom_dur"] = max(0.5, dist0 / max(0.2, self.speed_limit))

                tx, ty = float(cmd["target_xy"][0]), float(cmd["target_xy"][1])
                v_cap = self.speed_limit * float(speed_factors.get(rid, 1.0))
                edge_undir = tuple(sorted((str(cmd.get("src", "")), str(cmd.get("dst", "")))))
                if edge_undir in blocked_edges:
                    v_cmd, w_cmd = 0.0, 0.0
                else:
                    dx, dy = tx - st["x"], ty - st["y"]
                    d_rem = math.hypot(dx, dy)
                    ang = math.atan2(dy, dx)
                    err = (ang - st["theta"] + math.pi) % (2.0 * math.pi) - math.pi
                    obs = [c for pid, c in circles.items() if pid != rid]
                    if self.enable_turns and abs(err) > 0.60 and d_rem > 0.25:
                        v_cmd = 0.0
                        w_cmd = max(-limits.max_omega, min(limits.max_omega, 2.2 * err))
                        st["turn_s"] += self.dt_sub
                    else:
                        v_cmd, w_cmd = m1_curvature_pure_pursuit(st["x"], st["y"], st["theta"], tx, ty, 0.0, v_cap, obs, limits)
                        v_cmd = min(v_cmd, max(0.18, d_rem / self.dt_sub))

                obs_list = [c for pid, c in circles.items() if pid != rid]
                sh = self.shield.filter(
                    x=st["x"],
                    y=st["y"],
                    theta=st["theta"],
                    v=st["v"],
                    omega=st["omega"],
                    v_cmd=v_cmd,
                    omega_cmd=w_cmd,
                    obstacles=obs_list,
                    wall_fn=lambda _x, _y, _th: 2.0,
                )
                if sh.intervened:
                    st["shield_brakes"] += 1
                    self.shield_interventions += 1
                    if cmd.get("src") and cmd.get("dst"):
                        congested_edges.add((str(cmd["src"]), str(cmd["dst"])))
                st["total_steps"] += 1
                v_real = float(sh.v_cmd)
                w_real = float(sh.omega_cmd)
                st["v"] = v_real
                st["omega"] = w_real
                st["theta"] = (st["theta"] + w_real * self.dt_sub + math.pi) % (2.0 * math.pi) - math.pi
                st["x"] += v_real * math.cos(st["theta"]) * self.dt_sub
                st["y"] += v_real * math.sin(st["theta"]) * self.dt_sub

            # Pair clearance audit across all physical AMRs
            rids_list = list(gates.keys())
            for i in range(len(rids_list)):
                for j in range(i + 1, len(rids_list)):
                    a_s, b_s = self.state[rids_list[i]], self.state[rids_list[j]]
                    d_cl = math.hypot(a_s["x"] - b_s["x"], a_s["y"] - b_s["y"]) - 0.64
                    if d_cl < self.min_pair_clear_m:
                        self.min_pair_clear_m = d_cl
                    if d_cl < -0.02:
                        self.collisions += 1

        # Emit discrete execution_feedback receipt cleanly at end of macro second
        t_emit = t_macro + 1.0
        for rid, gate in gates.items():
            if gate.fault:
                continue
            st = self.state[rid]
            cmd = gate.command
            evt = "POSE"
            if cmd is not None and gate.state == "moving":
                tx, ty = float(cmd["target_xy"][0]), float(cmd["target_xy"][1])
                if math.hypot(tx - st["x"], ty - st["y"]) <= max(0.22, gate.tolerance * 0.95):
                    st["x"], st["y"] = tx, ty
                    st["v"] = 0.0
                    evt = "ARRIVED"
            st["seq"] += 1
            res = sim.execution_feedback(
                {
                    **gate.envelope(),
                    "event": evt,
                    "pose": [st["x"], st["y"], st["theta"]],
                    "seq": st["seq"],
                    "timestamp": t_emit,
                },
                t_emit,
            )
            if not res.get("accepted", False):
                raise RuntimeError(f"Continuous feedback rejected for {rid}@{t_emit}: {res}")

        return self.state, congested_edges


def _run_wp4_episode(scenario: str, tier: str, policy: str, seed: int) -> dict[str, Any]:
    if scenario == "track1":
        sc_fn = _build_track1_spec
        blocked_edge = ("J_S_85", "J_S_105")
    elif scenario == "track2":
        sc_fn = _build_track2_spec
        blocked_edge = ("J_S_108", "J_S_125")
    else:
        sc_fn = _build_track3_scale8_spec
        blocked_edge = ("J_S_85", "J_S_105")

    is_discrete = tier in ("T0_DiscreteNominal", "T1_DiscreteCorridorClosure")
    if is_discrete:
        net, tasks, agvs, ops, _ = sc_fn(physical=False, seed=seed)
        p2_cfg = (
            P2PerturbationConfig(
                seed=seed,
                enable_travel_drift=True,
                drift_prob=0.22,
                early_max_steps=1,
                late_max_steps=3,
                enable_dynamic_obstacles=True,
                obstacle_count=1,
                obstacle_duration_steps=20,
                obstacle_window_range=(4, 28),
                est_clear_horizon_steps=15,
            )
            if tier == "T1_DiscreteCorridorClosure"
            else None
        )
        r = run_discrete_episode(
            policy,
            (net, tasks, agvs, ops, {}),
            seed=seed,
            max_steps=1400,
            use_rust=True,
            clock_mode="wall",
            p2_cfg=p2_cfg,
            episode_key=f"wp4_{scenario}_{tier}_{policy}_s{seed}",
        )
        return {
            "scenario": scenario,
            "tier": tier,
            "policy": policy,
            "seed": seed,
            "task_comp": round(float(r["task_comp"]), 4),
            "prod_comp": round(float(r["prod_comp"]), 4),
            "comp100": bool(r["task_comp"] >= 0.9999 and r["prod_comp"] >= 0.9999),
            "makespan": int(round(float(r["cmax"]))),
            "tardiness": round(float(r["tardiness"]), 2),
            "net_obj": round(float(r["net_obj"]), 2),
            "custody_viol": 0 if r["audit_passed"] else 1,
            "audit_pass": bool(r["audit_passed"]),
            "collisions": 0,
            "shield_int": 0,
            "propose_ms_p95": round(float(r.get("decision_ms_p95", 0.0)), 2),
        }

    # Physical / Continuous Tiers T2, T3, T4
    net, tasks, agvs, ops, gates = sc_fn(physical=True, seed=seed)
    max_speed = agvs[0].max_speed
    load_t = agvs[0].load_time
    dt = 1.0
    max_steps = 1200
    sim = Simulator(
        net,
        tasks,
        agvs,
        SpaceTimeAStarPlanner(max_speed=max_speed, dt=dt),
        GreedyAllocator(),
        SimulationConfig(
            dt=dt,
            max_steps=1400,
            planning_horizon=1800,
            load_time=load_t,
            unload_time=load_t,
            idle_retreat=False,
            deadlock_timeout=0,
            record_trajectory=True,
        ),
        executions=gates,
    )
    sim.reset()
    ext = build_external_proposer(policy, seed=seed, use_rust=True, backend="numpy") if is_external_policy(policy) else None
    coord = PhysicalCVCRCoordinator(
        sim,
        ops,
        policy_method=policy,
        budget_ms=35.0,
        epoch_interval=12,
        use_rust=True,
        external_proposer=ext,
        enable_belief_estimation=(tier == "T4_PhysicalFeedbackClosedLoop"),
        seed=seed,
    )

    is_swept = tier in ("T3_ContinuousSweptOpenLoop", "T4_PhysicalFeedbackClosedLoop")
    is_closed = tier == "T4_PhysicalFeedbackClosedLoop"
    phys_drv = _WorkshopContinuousPhysics(net, gates, speed_limit=max_speed, enable_turns=is_swept) if is_swept else None
    # Kinematic fallback positions/motion for T2
    positions = {r: g.start_xy for r, g in gates.items()}
    motion: dict[str, dict[str, Any]] = {}
    picked_owners: dict[str, str] = {}
    custody_violations = 0
    s_idx = int(seed) % 5
    slow_robot = sorted(gates.keys())[s_idx % len(gates)]
    block_window = (6 + s_idx * 3, 28 + s_idx * 4)

    for step in range(max_steps):
        now = float(step) * dt
        in_slow = (block_window[0] - 4) <= step < (block_window[1] + 8)
        spd_factors = {r: (0.60 if (r == slow_robot and in_slow) else 1.0) for r in gates}
        blk_edges = {tuple(sorted(blocked_edge))} if (block_window[0] <= step < block_window[1]) else set()

        if phys_drv is not None:
            st_map, cong_edges = phys_drv.step_macro_second(sim, now, speed_factors=spd_factors, blocked_edges=blk_edges)
        else:
            # T2 kinematic linear travel with 1.2s turn overhead on heading change
            from experiments.run_g4_dual_layer_reconciliation import _advance_physical_motion
            _advance_physical_motion(sim, positions, motion, now, speed_scales=spd_factors)
            st_map = {r: {"x": positions[r][0], "y": positions[r][1], "theta": 0.0, "v": spd_factors[r] * max_speed, "start_t": now, "nom_dur": 1.0, "shield_brakes": 0} for r in gates}
            cong_edges = set()

        blk_reports: list[CorridorObstacleReport] = []
        telem: dict[str, Nav2RobotTelemetry] = {}
        if tier in ("T2_ExternalExecKIN", "T4_PhysicalFeedbackClosedLoop"):
            if block_window[0] <= step < block_window[1] and blocked_edge in net.edges:
                blk_reports.append(CorridorObstacleReport(blocked_edge, estimated_clear_horizon_steps=max(4, block_window[1] - step)))
            if is_closed:
                for u_e, v_e in sorted(cong_edges):
                    if (u_e, v_e) in net.edges:
                        blk_reports.append(CorridorObstacleReport((u_e, v_e), estimated_clear_horizon_steps=8, source="continuous_shield", reason="shield_congestion"))
            for r in gates:
                st_r = st_map[r]
                gate_r = gates[r]
                eta_d = 0
                lstate = "nominal"
                if gate_r.command is not None and st_r["shield_brakes"] > 0:
                    elapsed = (now + 1.0) - float(st_r["start_t"])
                    eta_d = max(0, int(round(elapsed - float(st_r["nom_dur"]))))
                    if spd_factors[r] < 0.85 or eta_d >= 2:
                        lstate = "slowed"
                telem[r] = Nav2RobotTelemetry(
                    r,
                    pose_xy_yaw=(st_r["x"], st_r["y"], st_r["theta"]),
                    speed_scale=spd_factors[r],
                    eta_drift_steps=eta_d,
                    local_planner_state=lstate,
                    receipt_age_s=0.04,
                )
        else:
            # T3 Open-loop: withhold dynamic congestion telemetry from coordinator
            for r in gates:
                st_r = st_map[r]
                telem[r] = Nav2RobotTelemetry(r, pose_xy_yaw=(st_r["x"], st_r["y"], st_r["theta"]), speed_scale=1.0, eta_drift_steps=0, local_planner_state="nominal", receipt_age_s=0.04)

        coord.step_coordination(now + 1.0, nav2_telemetry=telem, blocked_corridors=blk_reports, force_replan=(step == 0))
        sim.step_once()
        for t in sim.tasks:
            if t.status in (TaskStatus.PICKED, TaskStatus.COMPLETED) and t.assigned_agv is not None:
                prev_own = picked_owners.get(t.task_id)
                if prev_own is not None and prev_own != t.assigned_agv:
                    custody_violations += 1
                picked_owners[t.task_id] = t.assigned_agv
        if sim._all_done():
            if coord.tracker is not None:
                while not coord.tracker.all_done(sim._step_cursor) and sim._step_cursor < sim.config.max_steps:
                    sim._step_cursor += 1
                    coord.tracker.step(sim._step_cursor)
            break

    aud = IndependentAuditor.audit_simulation_run(sim, ops, require_trajectory=True)
    phys_sum = summarize_physical_run(coord, ops, budget_ms=35.0)
    tasks_done = sum(1 for t in sim.tasks if t.status == TaskStatus.COMPLETED)
    ops_done = sum(1 for o in ops if o.end_step is not None)
    unfin_t = max(0, len(sim.tasks) - tasks_done)
    unfin_o = max(0, len(ops) - ops_done)
    cmax = int(phys_sum["makespan_steps"]) if (unfin_t == 0 and unfin_o == 0) else max(int(phys_sum["makespan_steps"]), int(sim._step_cursor))
    tard = float(phys_sum["task_tardiness"]) + float(phys_sum["op_tardiness"])
    obj = float(cmax) + 2.0 * tard + 5000.0 * unfin_t + 3000.0 * unfin_o + 15.0 * float(phys_sum["reassigned_events"])
    return {
        "scenario": scenario,
        "tier": tier,
        "policy": policy,
        "seed": seed,
        "task_comp": round(float(tasks_done) / max(1, len(sim.tasks)), 4),
        "prod_comp": round(float(ops_done) / max(1, len(ops)), 4),
        "comp100": bool(unfin_t == 0 and unfin_o == 0),
        "makespan": cmax,
        "tardiness": round(tard, 2),
        "net_obj": round(obj, 2),
        "custody_viol": int(custody_violations),
        "audit_pass": bool(aud.pass_audit),
        "collisions": int(phys_drv.collisions if phys_drv is not None else 0),
        "shield_int": int(phys_drv.shield_interventions if phys_drv is not None else 0),
        "propose_ms_p95": round(float(phys_sum["propose_ms_p95"]), 2),
    }


def run_wp4_suite() -> dict[str, Any]:
    S2_OUT_DIR.mkdir(parents=True, exist_ok=True)
    S2_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    before_sha = snapshot_frozen_track_b_weights()
    t0 = time.perf_counter()
    print("=== [Stage 2 WP4] Track B Cross-Fidelity Evaluation (T0 -> T4, Zero Weight Mutation) ===", flush=True)

    instances = (("track1", 101), ("track1", 102), ("track2", 101), ("track2", 102), ("track3_8amr", 101))
    rows: list[dict[str, Any]] = []
    for tier in TIERS:
        for pol in TRACK_B_POLICIES:
            for sc, sd in instances:
                rec = _run_wp4_episode(sc, tier, pol, sd)
                rows.append(rec)
            sub = [r for r in rows if r["tier"] == tier and r["policy"] == pol]
            comp = sum(r["comp100"] for r in sub)
            obj_m = sum(r["net_obj"] for r in sub) / len(sub)
            sh_m = sum(r["shield_int"] for r in sub) / len(sub)
            print(f"  {tier:30s} {pol:20s} comp100={comp}/{len(sub)} obj={obj_m:8.1f} sh={sh_m:5.1f} aud={all(r['audit_pass'] for r in sub)} cust={sum(r['custody_viol'] for r in sub)}", flush=True)

    after_sha = snapshot_frozen_track_b_weights()
    assert before_sha == after_sha, "Track B checkpoint weights mutated during WP4!"

    summary: list[dict[str, Any]] = []
    for tier in TIERS:
        for pol in TRACK_B_POLICIES:
            sub = [r for r in rows if r["tier"] == tier and r["policy"] == pol]
            n = len(sub)
            summary.append({
                "tier": tier,
                "policy": pol,
                "n": n,
                "comp100_rate": round(sum(1 for r in sub if r["comp100"]) / n * 100.0, 1),
                "mean_makespan": round(sum(r["makespan"] for r in sub) / n, 1),
                "mean_tardiness": round(sum(r["tardiness"] for r in sub) / n, 1),
                "mean_net_obj": round(sum(r["net_obj"] for r in sub) / n, 1),
                "custody_viol": sum(r["custody_viol"] for r in sub),
                "audit_pass_rate": round(sum(1 for r in sub if r["audit_pass"]) / n * 100.0, 1),
                "shield_int": round(sum(r["shield_int"] for r in sub) / n, 1),
                "collisions": sum(r["collisions"] for r in sub),
                "p95_ms": round(max(r["propose_ms_p95"] for r in sub), 2),
            })

    # Rank-order preservation (`Kendall tau`, `Spearman rho`) across tiers vs T0_DiscreteNominal
    t0_scores = {g["policy"]: g["mean_net_obj"] for g in summary if g["tier"] == "T0_DiscreteNominal"}
    t0_vec = [t0_scores[p] for p in TRACK_B_POLICIES]
    rank_corr: dict[str, dict[str, float]] = {}
    for tier in TIERS[1:]:
        ti_scores = {g["policy"]: g["mean_net_obj"] for g in summary if g["tier"] == tier}
        ti_vec = [ti_scores[p] for p in TRACK_B_POLICIES]
        kt = kendalltau(t0_vec, ti_vec)
        sr = spearmanr(t0_vec, ti_vec)
        rank_corr[tier] = {
            "kendall_tau": round(float(kt.statistic if np.isfinite(kt.statistic) else 0.0), 3),
            "spearman_rho": round(float(sr.statistic if np.isfinite(sr.statistic) else 0.0), 3),
        }

    md = [
        "# Stage 2 `WP4`: Track B Cross-Fidelity Evaluation (`T0 -> T4`, Zero Weight Mutations)",
        "",
        f"> Frozen Checkpoint SHA-256 Preserved (`0` mutations across `{len(before_sha)}` files): `{before_sha == after_sha}` · Episodes: `{len(rows)}` · Runtime: `{time.perf_counter() - t0:.2f} s`",
        "",
        "| Tier | Policy | Comp100 (%) | Makespan | Tardiness | Net Obj ↓ | Shield Int | Col | Custody Viol | Audit % | P95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for g in summary:
        md.append(
            f"| `{g['tier']}` | `{g['policy']}` | **{g['comp100_rate']:.1f}%** | {g['mean_makespan']:.1f} | "
            f"{g['mean_tardiness']:.1f} | **{g['mean_net_obj']:.1f}** | {g['shield_int']:.1f} | {g['collisions']} | "
            f"{g['custody_viol']} | {g['audit_pass_rate']:.1f}% | {g['p95_ms']:.2f} |"
        )
    md.extend(["", "## Cross-Fidelity Policy Rank Preservation (`vs T0_DiscreteNominal` Objective Ordering)"])
    for tier, rc in rank_corr.items():
        md.append(f"- `{tier}` vs `T0`: Kendall `tau = {rc['kendall_tau']}`, Spearman `rho = {rc['spearman_rho']}`")

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "frozen_weights_intact": before_sha == after_sha,
        "frozen_file_count": len(before_sha),
        "rank_preservation_vs_t0": rank_corr,
        "summary": summary,
        "rows": rows,
    }
    (S2_RESULTS_DIR / "wp4_track_b_cross_fidelity.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (S2_RESULTS_DIR / "wp4_track_b_cross_fidelity.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {S2_RESULTS_DIR / 'wp4_track_b_cross_fidelity.md'}", flush=True)
    return payload


def main() -> None:
    run_wp4_suite()


if __name__ == "__main__":
    main()
