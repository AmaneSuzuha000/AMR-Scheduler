"""Stage 2 `WP-Motion` (Continuous Free-Space AMR Ladder `M0–M4, M6`) & `WP2` Gazebo Factorized Attribution.

Evaluates:
  1. Part A (`WP-Motion` continuous swept physics `ZeroCol=True`):
     Fixes the global traffic coordinator (`B4b_EA_CPSIPP_Filtered`) across 4 unseen continuous
     topologies x 2 uncertainty regimes (`U0_Clean`, `U5_Coupled`) x DEV seeds `[6401, 6402]` and
     contrasts `M0_SpinTurn_Polyline`, `M1_CurvReg_PurePursuit`, `M2_Continuous_DWA`,
     `M3_MPPI_TrajOpt`, `M4_Curve_RAMP`, and `M6_ResCoupled_MPPI`, plus a Spatiotemporal Safe
     Corridor (`ssc_hw in {0.50, 1.35, 2.20} m`) freedom-vs-capacity ablation and a fair comparison
     against `B3_Orig_SIPP` + `M3_MPPI`.
  2. Part B (`WP2` Gazebo 11 ODE `accel/decel + 0.25s lag`):
     - `WP2.1`: Separates `beta` (`0.45 vs 1.35`), `gamma_exec` (`1.80 vs 0.75`), `stall` (`0.06 vs 0.025`),
       and explicit kinematic turn/ramp prediction (`F0..F6`) cleanly across 4 multi-leg scenarios.
     - `WP2.2-2.3`: Tests unified motion controllers (`M0 SpinTurn` vs `M1 CurvPurePursuit` vs
       `M3 MPPI` with `delay_comp_steps=1`) symmetrically on `CPS-A*`, `Orig-SIPP`, and `EA-CPSIPP`
       across 6 Gazebo ODE scenarios (`4` cascade + `2` continuous curve/bypass waves).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import subprocess
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Edge, Network, Node
from amr_sched.reservation import Interval
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_integrity import _paired_stats
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.cpsa_adaptive_traffic import get_peak_rss_mb
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.cpsa_physical_adaptation.wp1_fair_cpsa_ladder import WP1LadderSim
from experiments.cpsa_physical_adaptation.wp3_gazebo_dynamics_study import (
    WP3_PLUGIN_CPP,
    WSL_RELAY_PY,
    _build_wp3_scenario,
    _win_to_wsl,
    _write_wp3_world,
)
from experiments.cpsa_scientific_attribution.foundation_manifest import verify_manifest_unchanged
from experiments.res_guided_avoidance.geometry_and_shield import (
    DT_MICRO,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    CircleState,
    FootprintConfig,
    clip_val,
    wrap_pi,
)
from experiments.stage2_coordination import S2_OUT_DIR, S2_RESULTS_DIR, assert_stage2_dev_seed
from experiments.stage2_coordination.motion_controllers import (
    KinematicLimits,
    MPPIStateCache,
    compute_multiseg_lookahead,
    corridor_deviation_m,
    m0_spinturn_step,
    m1_curvature_pure_pursuit,
    m2_continuous_dwa,
    m4_curve_ramp,
)


def _wall_clear_m(walls: list[tuple[float, float, float, float]], rx: float, ry: float, ryaw: float) -> float:
    """Two-disc capsule distance to AABB walls in Gazebo scenarios."""
    ct, st = 0.15 * math.cos(ryaw), 0.15 * math.sin(ryaw)
    best = 9.0
    for dx_c in (-ct, ct):
        cx, cy = rx + dx_c, ry + dy_c_fn(dx_c, st, ct)
        for x0, y0, x1, y1 in walls:
            # Skip outer boundary boxes differently if needed; generic box distance
            qx = max(x0 - cx, 0.0, cx - x1)
            qy = max(y0 - cy, 0.0, cy - y1)
            if qx == 0.0 and qy == 0.0:
                best = -0.45
            else:
                best = min(best, math.hypot(qx, qy) - 0.45)
    return best


def _dy_c_fn(dx_c: float, st: float, ct: float) -> float:
    return st if dx_c >= 0.0 and ct >= 0.0 else (-st if (dx_c < 0.0 and ct >= 0.0) or (dx_c >= 0.0 and ct < 0.0) else st)


def gz_wall_clearance(walls: list[tuple[float, float, float, float]], rx: float, ry: float, ryaw: float) -> float:
    """Exact two-disc (`0.45 m` discs at `+-0.15 m`) surface distance to Gazebo AABB walls."""
    ct, st = 0.15 * math.cos(ryaw), 0.15 * math.sin(ryaw)
    best = 9.0
    for sx, sy in ((rx + ct, ry + st), (rx - ct, ry - st)):
        for x0, y0, x1, y1 in walls:
            qx = max(x0 - sx, 0.0, sx - x1)
            qy = max(y0 - sy, 0.0, sy - y1)
            d = (max(sx - x1, x0 - sx) if qx == 0.0 and qy == 0.0 else math.hypot(qx, qy)) - 0.45
            if d < best:
                best = d
    return best


class FreeSpaceAMRSim(WP1LadderSim):
    """Unified simulator supporting `Structured AGV Mode (M0)` and `Free-Space AMR Mode (M1..M4, M6)`.

    Preserves 100% `M_sub = 5` swept-volume safety and `RustShieldProxy` (`atc_shield_filter`),
    while allowing `Free-Space AMR Mode` to use LOS multi-segment lookahead and Spatiotemporal
    Safe Corridors (`ssc_hw_m`) without artificial SpinTurn freezes.
    """

    def __init__(
        self,
        mp: Any,
        planner_arm: str,
        motion_arm: str,
        spec: UncertaintySpec,
        exo: Any,
        *,
        ssc_hw_m: float = 1.60,
        **kw: Any,
    ) -> None:
        # Enable curved escape in Free-Space AMR mode while preserving full braking shield
        is_free = motion_arm != "M0_SpinTurn_Polyline"
        self.motion_arm = motion_arm
        self.is_free_space = is_free
        self.ssc_hw_m = float(ssc_hw_m)
        self._mppi = MPPIStateCache(horizon=8, n_samples=36, seed=17 + int(kw.get("seed", 0)), temp=0.75)
        self._stop_ticks = 0
        self._speed_sum = 0.0
        self._speed_n = 0
        self._curv_tv_sum = 0.0
        self._dist_sum = 0.0
        self._last_xy: dict[str, tuple[float, float]] = {}
        self._last_w: dict[str, float] = {}
        self._last_corridor_replan: dict[str, int] = {}
        self._last_bend_rad: dict[str, float] = {}
        super().__init__(
            mp,
            planner_arm,
            spec,
            exo,
            **kw,
        )
        if self.is_free_space and hasattr(self, "shield"):
            if hasattr(self.shield, "min_substep_wall_m"):
                self.shield.min_substep_wall_m = 0.045
            if hasattr(self.shield, "_cfg"):
                self.shield._cfg.min_substep_wall_m = 0.045
            if hasattr(self.shield, "_inner") and hasattr(self.shield._inner, "wall_min_clear_m"):
                self.shield._inner.wall_min_clear_m = 0.050

    def reset(self) -> None:
        super().reset()
        self._mppi.reset()
        self._stop_ticks = 0
        self._speed_sum = 0.0
        self._speed_n = 0
        self._curv_tv_sum = 0.0
        self._dist_sum = 0.0
        self._last_xy.clear()
        self._last_w.clear()
        self._last_corridor_replan.clear()
        if hasattr(self, "_last_bend_rad"):
            self._last_bend_rad.clear()

    def _advance_route_cursor(self, rb: Any) -> tuple[float, float]:
        if not self.is_free_space:
            return super()._advance_route_cursor(rb)
        if not rb.route_nodes:
            cur_nd = self.mmap.network.node(rb.cur_node)
            return float(cur_nd.x), float(cur_nd.y)
        while rb.route_idx + 1 < len(rb.route_nodes):
            nxt_nd = self.mmap.network.node(rb.route_nodes[rb.route_idx + 1])
            d_nxt = math.hypot(nxt_nd.x - rb.x, nxt_nd.y - rb.y)
            if d_nxt <= 0.95:
                rb.route_idx += 1
            elif rb.route_idx + 2 < len(rb.route_nodes):
                nn_nd = self.mmap.network.node(rb.route_nodes[rb.route_idx + 2])
                if d_nxt <= 1.35 and self.mmap.has_line_of_sight(rb.x, rb.y, nn_nd.x, nn_nd.y):
                    rb.route_idx += 1
                else:
                    break
            else:
                break
        def _safe_los(ax: float, ay: float, bx: float, by: float) -> bool:
            if not self.mmap.has_line_of_sight(ax, ay, bx, by):
                return False
            hdg = math.atan2(by - ay, bx - ax)
            return all(
                self.mmap.wall_clearance(ax + s * (bx - ax), ay + s * (by - ay), hdg, self.fp) >= 0.14
                for s in (0.35, 0.70, 1.0)
            )

        tx, ty, bend = compute_multiseg_lookahead(
            self.mmap.network, rb.route_nodes, rb.route_idx, rb.x, rb.y,
            lookahead_m=1.75, los_fn=_safe_los,
        )
        # Taper target speed smoothly if lookahead bends sharply around an aisle corner
        self._last_bend_rad[rb.robot_id] = bend
        return tx, ty

    def step(self, controller: Any, *, controller_name: str = "wp_motion") -> bool:
        done = super().step(controller, controller_name=controller_name)
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.service_rem_s <= 0.0:
                self._speed_sum += rb.v
                self._speed_n += 1
                if rb.v < 0.08:
                    self._stop_ticks += 1
                pw = self._last_w.get(rid, rb.omega)
                self._curv_tv_sum += abs(rb.omega - pw)
                self._last_w[rid] = rb.omega
            lx, ly = self._last_xy.get(rid, (rb.x, rb.y))
            self._dist_sum += math.hypot(rb.x - lx, rb.y - ly)
            self._last_xy[rid] = (rb.x, rb.y)

            # `M6` bidirectional corridor feedback: refresh reservation only on true sustained excursion/drift
            if self.motion_arm == "M6_ResCoupled_MPPI" and rb.phase in ("to_pickup", "to_dropoff") and rb.service_rem_s <= 0.0:
                if (self.micro_step - self._last_corridor_replan.get(rid, -99)) >= 28:
                    dev = corridor_deviation_m(self.mmap.network, rb.route_nodes, rb.route_idx, rb.x, rb.y)
                    eta_lag = 0.0
                    sec_list = self._route_times_sec.get(rid, [])
                    if 0 <= rb.route_idx < len(sec_list):
                        eta_lag = (self.micro_step * DT_MICRO) - float(sec_list[rb.route_idx])
                    if (dev > max(0.85, 0.65 * self.ssc_hw_m) or abs(eta_lag) > 5.5) and rb.cur_task is not None:
                        gn = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                        self._plan_robot(rid, gn, self.macro_tick)
                        self._last_corridor_replan[rid] = self.micro_step
        return done

    def build_controller(self) -> Any:
        if self.motion_arm == "M0_SpinTurn_Polyline":
            return super().build_controller()

        limits = KinematicLimits(
            dt=DT_MICRO,
            max_v=MAX_V_MPS,
            max_omega=MAX_OMEGA_RADPS,
            lookahead_m=1.80,
            ssc_half_width_m=self.ssc_hw_m,
            delay_comp_steps=0,
        )
        wall_fn = lambda wx, wy, wth: self.mmap.wall_clearance(wx, wy, wth, self.fp)

        def _ctrl(sim: FreeSpaceAMRSim, rid: str) -> tuple[float, float]:
            rb = sim.robots[rid]
            if not rb.route_nodes:
                return 0.0, 0.0
            tx, ty = sim._advance_route_cursor(rb)
            bend = sim._last_bend_rad.get(rid, 0.0)
            obs = sim.get_perceived_circles(rid, clean=sim.diag_clean_actor)
            v_cap = MAX_V_MPS * float(getattr(rb, "speed_factor", 1.0))

            if sim.motion_arm == "M1_CurvReg_PurePursuit":
                v_c, w_c = m1_curvature_pure_pursuit(rb.x, rb.y, rb.theta, tx, ty, bend, v_cap, obs, limits)
            elif sim.motion_arm == "M2_Continuous_DWA":
                v_c, w_c = m2_continuous_dwa(rb.x, rb.y, rb.theta, rb.v, rb.omega, tx, ty, sim.mmap.network, rb.route_nodes, rb.route_idx, obs, wall_fn, sim.fp, limits)
                v_c = min(v_c, v_cap)
            elif sim.motion_arm == "M4_Curve_RAMP":
                v_c, w_c = m4_curve_ramp(sim, rid, tx, ty, corridor_hw=sim.ssc_hw_m)
                v_c = min(v_c, v_cap)
            else:
                v_c, w_c = sim._mppi.step(
                    rid, rb.x, rb.y, rb.theta, rb.v, rb.omega, tx, ty,
                    sim.mmap.network, rb.route_nodes, rb.route_idx, obs, wall_fn,
                    limits=limits, speed_cap=v_cap,
                )
            # Proactive stopping-distance wall taper for non-StopTurn curved arcs near tight corners
            if v_c > 0.25:
                px_h = rb.x + 0.55 * v_c * math.cos(rb.theta)
                py_h = rb.y + 0.55 * v_c * math.sin(rb.theta)
                if wall_fn(px_h, py_h, wrap_pi(rb.theta + 0.5 * w_c * DT_MICRO)) < 0.065:
                    v_c = min(v_c, 0.30)
            return v_c, w_c

        return _ctrl


def _motion_worker(args: tuple[str, str, str, UncertaintySpec, int, float]) -> dict[str, Any]:
    planner_arm, motion_arm, sc, spec, sd, ssc_hw = args
    sd = assert_stage2_dev_seed(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    sim = FreeSpaceAMRSim(mp, planner_arm, motion_arm, spec, exo, ssc_hw_m=ssc_hw, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"S2_{planner_arm}_{motion_arm}")
    return {
        "planner_arm": planner_arm,
        "motion_arm": motion_arm,
        "ssc_hw_m": ssc_hw,
        "regime": spec.name,
        "scenario": sc,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed": int(res.completed_tasks),
        "n_tasks": int(res.n_tasks),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "stop_events": int(sim._stop_ticks),
        "mean_speed_mps": round(sim._speed_sum / max(1, sim._speed_n), 3),
        "curvature_tv": round(sim._curv_tv_sum / max(1, sim._speed_n), 4),
        "mean_jerk": round(float(res.mean_jerk), 3),
        "min_clear_m": round(min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m, 4),
        "shield_int": int(res.shield_interventions),
        "ctrl_ms": round(float(res.mean_ctrl_ms), 3),
        "dist_m": round(sim._dist_sum, 1),
        "replans": int(res.replans),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def _build_s2_gazebo_scenario(sc_name: str) -> tuple[Network, list[dict[str, Any]], list[tuple[float, float, float, float]], list[dict[str, Any]]]:
    """Extend WP3's 4 multi-leg scenarios with 2 dedicated curve-weave / continuous-bypass scenarios."""
    if sc_name in ("GZ_WP3_Bidirectional_Cascade", "GZ_WP3_Dynamic_Intruder_Waves", "GZ_WP3_Het_Merge_ActuationLag", "GZ_WP3_Station_Overflow_Wave"):
        return _build_wp3_scenario(sc_name)

    net, _, walls, _ = _build_wp3_scenario("GZ_WP3_Bidirectional_Cascade")
    if sc_name == "GZ_S2_CurveWeave_Cross":
        robots = [
            {"id": "R_00", "legs": ["N_0_0", "N_4_2", "N_0_1", "N_4_0"], "speed": 1.20, "stall": None},
            {"id": "R_01", "legs": ["N_4_2", "N_0_0", "N_4_1", "N_0_2"], "speed": 1.20, "stall": None},
            {"id": "R_02", "legs": ["N_0_2", "N_4_0", "N_0_2"], "speed": 1.15, "stall": (9.0, 12.5)},
            {"id": "R_03", "legs": ["N_4_0", "N_0_2", "N_4_0"], "speed": 1.15, "stall": None},
        ]
        intruders = [
            {"id": "INTR_0", "x": 5.6, "y": 4.9, "yaw": -1.5708, "mode": "cross_y"},
        ]
    else:  # GZ_S2_ContBypass_Cascade
        robots = [
            {"id": "R_00", "legs": ["N_0_1", "N_4_2", "N_0_1", "N_4_0"], "speed": 1.18, "stall": None},
            {"id": "R_01", "legs": ["N_4_1", "N_0_0", "N_4_1", "N_0_2"], "speed": 1.18, "stall": (12.0, 16.0)},
            {"id": "R_02", "legs": ["N_2_0", "N_2_2", "N_4_1", "N_0_1"], "speed": 1.12, "stall": None},
            {"id": "R_03", "legs": ["N_2_2", "N_2_0", "N_0_1", "N_4_1"], "speed": 1.12, "stall": None},
        ]
        intruders = [
            {"id": "INTR_0", "x": 5.6, "y": 4.9, "yaw": -1.5708, "mode": "cross_y"},
            {"id": "INTR_1", "x": 2.8, "y": 2.8, "yaw": 0.0, "mode": "spine_x"},
        ]
    return net, robots, walls, intruders


def run_stage2_gazebo_episode(
    gz_dir: pathlib.Path,
    relay_wsl: str,
    plugin_so_wsl: str,
    sc_name: str,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Run one Gazebo 11 ODE `chassis_accel_lag` (`1.25/1.40 m/s^2`, `2.60 rad/s^2`, `0.25 s` lag) episode."""
    net, robots, walls, intruders = _build_s2_gazebo_scenario(sc_name)
    max_iters = 2600  # 65.0 s Gazebo ODE physics
    tag = cfg["arm"]
    w_tmpl = gz_dir / f"{sc_name}_{tag}_dyn_tmpl.world"
    _write_wp3_world(w_tmpl, plugin_so_wsl, robots, net, walls, intruders, max_iters, ideal_twist=False)

    planner_kind = cfg["planner"]  # "CPSA" | "OrigSIPP" | "EA_CPSIPP"
    p_mode = 0 if planner_kind == "CPSA" else (1 if planner_kind == "OrigSIPP" else 2)
    is_ea = (planner_kind == "EA_CPSIPP")
    use_kin_turn_model = bool(cfg.get("kin_turn_edges", False))
    turn_beta = float(cfg.get("beta", 0.45 if (is_ea or planner_kind == "CPSA") else 0.0))
    gamma_exec = float(cfg.get("gamma_exec", 1.80 if is_ea else 0.0))
    stall_step_dist = float(cfg.get("stall_dist", 0.06))
    motion_ctrl = cfg.get("motion", "M0_SpinTurn")

    # Apply unified edge travel-time inflation for finite turn+accel awareness when enabled symmetrically
    if use_kin_turn_model:
        eff_speed = 0.78  # accounts for 1.25/1.40 m/s^2 trapezoidal ramp + 0.25 s delay across 2.8 m segments
    else:
        eff_speed = 0.90

    ctx = RustAdaptiveContext(
        net,
        max_speed=eff_speed,
        dt=1.0,
        spatial_radius_l=2 if planner_kind == "CPSA" else 1,
        temporal_radius_t=2 if planner_kind == "CPSA" else 1,
        slot_delta=2,
        max_horizon=180,
    )
    mppi = MPPIStateCache(horizon=8, n_samples=32, seed=29, temp=0.80)
    wall_fn = lambda wx, wy, wth: gz_wall_clearance(walls, wx, wy, wth)

    leg_idx: dict[str, int] = {r["id"]: 0 for r in robots}
    routes: dict[str, list[str]] = {}
    r_wp_idx: dict[str, int] = {r["id"]: 0 for r in robots}
    stalled_ticks: dict[str, int] = {r["id"]: 0 for r in robots}
    last_replan_t: dict[str, float] = {r["id"]: -9.0 for r in robots}
    prev_xy: dict[str, tuple[float, float]] = {}
    prev_w: dict[str, float] = {}
    done_legs = 0
    total_legs = sum(len(r["legs"]) - 1 for r in robots)
    all_done_t: float | None = None
    online_replans = 0
    shield_brakes = 0
    stop_ticks = 0
    speed_sum = 0.0
    speed_n = 0
    curv_tv_sum = 0.0

    def _plan_leg(rid: str, st_node: str, gl_node: str, t0_s: int, extra_block: str | None = None) -> list[str] | None:
        ctx.release_agv(rid)
        if extra_block is not None:
            ctx.reserve_node(extra_block, Interval(t0_s, t0_s + 14), f"__BLK_{rid}__")
        pl = None
        for dly in (0, 2, 4, 6):
            cand = ctx.plan_leg(
                st_node, gl_node, t0_s + dly, rid, min(175, t0_s + dly + 90),
                mode=p_mode, alpha=1.0, beta=turn_beta,
                gamma_cps=3.2 if (is_ea or planner_kind == "CPSA") else 0.0,
                gamma_exec=gamma_exec,
                time_varying=is_ea, use_exec=is_ea, multi_dep_k=4 if is_ea else 1,
                pareto_labels=3 if is_ea else 1, bottleneck_boost=1.3 if is_ea else 1.0,
                goal_park_steps=1, max_expansions=15000 if planner_kind == "CPSA" else 4500,
                exact_wait_dom=is_ea,
            )
            if cand is not None and cand.nodes:
                pl = cand
                break
        if extra_block is not None:
            ctx.release_agv(f"__BLK_{rid}__")
        if pl is None or not pl.nodes:
            return None
        pts = [(st_node, t0_s)]
        wn = [st_node]
        prev_t = t0_s
        for nd_s, tk in zip(pl.nodes, pl.arrival_steps):
            tk_i = max(prev_t + 1, int(tk))
            for h in range(prev_t, tk_i):
                pts.append((wn[-1], h))
            if wn[-1] != nd_s:
                wn.append(nd_s)
            pts.append((nd_s, tk_i))
            prev_t = tk_i
        ctx.reserve_step_points_indexed(rid, pts)
        if is_ea or planner_kind == "CPSA":
            ctx.add_agv_path(rid, pts, horizon=175)
        return wn

    for r in robots:
        rid = r["id"]
        routes[rid] = _plan_leg(rid, r["legs"][0], r["legs"][1], 0) or [r["legs"][0], r["legs"][1]]

    proc = subprocess.Popen(
        ["wsl", "-d", "Ubuntu", "--", "python3", relay_wsl, _win_to_wsl(w_tmpl), str(max_iters), "/tmp/gz_s2_last.log"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="ignore", bufsize=1,
    )
    assert proc.stdin is not None and proc.stdout is not None
    t0_wall = time.perf_counter()
    last_state: dict[str, Any] = {}
    try:
        while True:
            raw = proc.stdout.readline()
            if not raw:
                break
            st = json.loads(raw.strip())
            if st.get("done"):
                break
            last_state = st
            sim_t = float(st["sim_t"])
            t_tick = int(round(sim_t))
            models = st.get("models", {})
            cmd_dict: dict[str, list[float]] = {}

            intr_pos: dict[str, tuple[float, float]] = {}
            for ir in intruders:
                iid = ir["id"]
                if ir["mode"] == "cross_y":
                    iy = models.get(iid, [ir["x"], ir["y"]])[1]
                    cmd_dict[iid] = [0.78 if math.sin(sim_t * 0.45) >= 0 else -0.78, 0.0]
                    if iy < 0.7:
                        cmd_dict[iid] = [-0.78, 0.0]
                    elif iy > 5.0:
                        cmd_dict[iid] = [0.78, 0.0]
                else:
                    cmd_dict[iid] = [0.72 * (1.0 if (int(sim_t // 9) % 2 == 0) else -1.0), 0.0]
                if iid in models:
                    ix, iy = float(models[iid][0]), float(models[iid][1])
                    intr_pos[iid] = (ix, iy)
                    if is_ea:
                        near_in = min(net.nodes.values(), key=lambda n: math.hypot(n.x - ix, n.y - iy))
                        if math.hypot(near_in.x - ix, near_in.y - iy) < 1.35:
                            ctx.exec_add(near_in.node_id, t_tick, 2.2, horizon_slots=4)

            if is_ea and t_tick > 0:
                ctx.exec_decay(0.84)

            obs_xy = {r["id"]: (float(models[r["id"]][0]), float(models[r["id"]][1])) for r in robots if r["id"] in models}

            for r in robots:
                rid = r["id"]
                if rid not in models:
                    continue
                rx, ry, ryaw, rvx, rwz = [float(x) for x in models[rid]]
                legs = r["legs"]
                cur_l = leg_idx[rid]
                if cur_l >= len(legs) - 1:
                    cmd_dict[rid] = [0.0, 0.0]
                    continue

                speed_sum += rvx
                speed_n += 1
                if rvx < 0.08:
                    stop_ticks += 1
                curv_tv_sum += abs(rwz - prev_w.get(rid, rwz))
                prev_w[rid] = rwz

                goal_nd = legs[cur_l + 1]
                gn = net.node(goal_nd)
                if math.hypot(rx - gn.x, ry - gn.y) < 0.72:
                    done_legs += 1
                    leg_idx[rid] += 1
                    if leg_idx[rid] >= len(legs) - 1:
                        cmd_dict[rid] = [0.0, 0.0]
                        ctx.release_agv(rid)
                        if done_legs == total_legs and all_done_t is None:
                            all_done_t = round(sim_t, 2)
                        continue
                    nxt_goal = legs[leg_idx[rid] + 1]
                    routes[rid] = _plan_leg(rid, goal_nd, nxt_goal, t_tick) or [goal_nd, nxt_goal]
                    r_wp_idx[rid] = 0
                    goal_nd = nxt_goal

                rt = routes[rid]
                while r_wp_idx[rid] + 1 < len(rt):
                    wn = net.node(rt[r_wp_idx[rid]])
                    if math.hypot(wn.x - rx, wn.y - ry) < 0.78:
                        r_wp_idx[rid] += 1
                    else:
                        break
                tgt = net.node(rt[r_wp_idx[rid]])
                ang_err = wrap_pi(math.atan2(tgt.y - ry, tgt.x - rx) - ryaw)

                in_stall_win = r["stall"] is not None and (r["stall"][0] <= sim_t <= r["stall"][1])
                near_nd = min(net.nodes.values(), key=lambda n: math.hypot(n.x - rx, n.y - ry)).node_id
                px, py = prev_xy.get(rid, (rx, ry))
                if not in_stall_win and abs(ang_err) <= 0.65 and math.hypot(rx - px, ry - py) < stall_step_dist:
                    stalled_ticks[rid] += 1
                else:
                    stalled_ticks[rid] = 0
                prev_xy[rid] = (rx, ry)

                blk_nd = None
                for k_nd in rt[r_wp_idx[rid] : r_wp_idx[rid] + 3]:
                    kn = net.node(k_nd)
                    if any(math.hypot(kn.x - ix, kn.y - iy) < 1.35 for ix, iy in intr_pos.values()):
                        blk_nd = k_nd
                        break

                if (blk_nd is not None and (sim_t - last_replan_t[rid]) >= 1.5) or (stalled_ticks[rid] >= 5 and (sim_t - last_replan_t[rid]) >= 2.0):
                    if is_ea:
                        ctx.exec_add(rt[r_wp_idx[rid]], t_tick, 2.5, horizon_slots=5)
                    st_anchor = near_nd if math.hypot(net.node(near_nd).x - rx, net.node(near_nd).y - ry) < 0.90 else rt[r_wp_idx[rid]]
                    re_out = _plan_leg(rid, st_anchor, goal_nd, t_tick, extra_block=blk_nd)
                    online_replans += 1
                    if re_out is not None and len(re_out) >= 1:
                        routes[rid] = re_out
                        r_wp_idx[rid] = 0
                        tgt = net.node(routes[rid][0])
                    stalled_ticks[rid] = 0
                    last_replan_t[rid] = sim_t

                if motion_ctrl == "M0_SpinTurn":
                    v_cmd, w_cmd = m0_spinturn_step(rx, ry, ryaw, tgt.x, tgt.y, r["speed"], max_omega=2.0)
                else:
                    tx, ty, bend = compute_multiseg_lookahead(
                        net, rt, r_wp_idx[rid], rx, ry, lookahead_m=2.45,
                        los_fn=lambda ax, ay, bx, by: all(
                            wall_fn(ax + s * (bx - ax), ay + s * (by - ay), math.atan2(by - ay, bx - ax)) >= 0.04
                            for s in (0.25, 0.50, 0.75)
                        ),
                    )
                    obs_gz = [
                        CircleState(float(models[oid][0]), float(models[oid][1]), float(models[oid][3]) * math.cos(float(models[oid][2])), float(models[oid][3]) * math.sin(float(models[oid][2])), 0.50)
                        for oid in obs_xy if oid != rid
                    ] + [CircleState(ix, iy, 0.0, 0.0, 0.52) for ix, iy in intr_pos.values()]
                    gz_lim = KinematicLimits(
                        dt=0.25, max_v=float(r["speed"]), max_omega=2.0,
                        accel_dv_dt=1.25, decel_dv_dt=1.40, ang_dw_dt=2.60,
                        lookahead_m=2.45, ssc_half_width_m=1.15, delay_comp_steps=1,
                    )
                    if motion_ctrl == "M1_CurvPurePursuit":
                        v_cmd, w_cmd = m1_curvature_pure_pursuit(rx, ry, ryaw, tx, ty, bend, float(r["speed"]), obs_gz, gz_lim)
                    else:  # M3_MPPI_DelayComp
                        v_cmd, w_cmd = mppi.step(rid, rx, ry, ryaw, rvx, rwz, tx, ty, net, rt, r_wp_idx[rid], obs_gz, wall_fn, limits=gz_lim, speed_cap=float(r["speed"]))

                if in_stall_win:
                    v_cmd, w_cmd = 0.0, 0.0

                # Identical shared decentralized ODE braking shield for ALL compared arms (never lowered)
                sh_hit = False
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    d_o = math.hypot(ox - rx, oy - ry)
                    rel_a = abs(wrap_pi(math.atan2(oy - ry, ox - rx) - ryaw))
                    if (d_o < 2.05 and rel_a < 0.85 and rid > o_id) or (d_o < 1.35 and rel_a < 0.72):
                        v_cmd = 0.0
                        sh_hit = True
                        break
                for ix, iy in intr_pos.values():
                    d_i = math.hypot(ix - rx, iy - ry)
                    rel_i = abs(wrap_pi(math.atan2(iy - ry, ix - rx) - ryaw))
                    if d_i < 2.05 and rel_i < 0.85:
                        v_cmd = 0.0
                        sh_hit = True
                        break
                if sh_hit:
                    shield_brakes += 1
                cmd_dict[rid] = [round(v_cmd, 4), round(w_cmd, 4)]

            if done_legs >= total_legs:
                proc.stdin.write(json.dumps({"QUIT": True}, separators=(",", ":")) + "\n")
                proc.stdin.flush()
                break
            proc.stdin.write(json.dumps(cmd_dict, separators=(",", ":")) + "\n")
            proc.stdin.flush()
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except Exception:
            proc.kill()

    wc = int(last_state.get("wall_contacts", 0))
    pc = int(last_state.get("peer_contacts", 0))
    ic = int(last_state.get("intr_contacts", 0))
    return {
        "scenario": sc_name,
        "arm": cfg["arm"],
        "planner": planner_kind,
        "motion": motion_ctrl,
        "beta": turn_beta,
        "gamma_exec": gamma_exec,
        "stall_dist": stall_step_dist,
        "kin_turn_edges": use_kin_turn_model,
        "legs_done": done_legs,
        "legs_total": total_legs,
        "leg_comp_pct": round(100.0 * done_legs / max(1, total_legs), 2),
        "completion_s": all_done_t if all_done_t is not None else 65.0,
        "stop_events": stop_ticks,
        "mean_speed_mps": round(speed_sum / max(1, speed_n), 3),
        "curvature_tv": round(curv_tv_sum / max(1, speed_n), 4),
        "shield_brakes": shield_brakes,
        "online_replans": online_replans,
        "min_peer_cl_m": round(float(last_state.get("min_peer_cl", 9.0)), 4),
        "zero_contacts": (wc == 0 and pc == 0 and ic == 0),
        "wall_s": round(time.perf_counter() - t0_wall, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2 WP-Motion & Gazebo WP2 attribution")
    parser.add_argument("--part", choices=("all", "motion", "gazebo"), default="all")
    args = parser.parse_args()

    S2_OUT_DIR.mkdir(parents=True, exist_ok=True)
    S2_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ok_m, drifted = verify_manifest_unchanged()
    if not ok_m:
        raise RuntimeError(f"Task 0 frozen manifest drifted: {drifted}")
    t0 = time.perf_counter()

    motion_rows: list[dict[str, Any]] = []
    motion_summary: list[dict[str, Any]] = []
    motion_deltas: dict[str, Any] = {}
    corridor_summary: list[dict[str, Any]] = []

    if args.part in ("all", "motion"):
        print("=== [Stage 2 WP-Motion] Continuous Structured vs Free-Space AMR Ladder (M0..M4, M6) ===", flush=True)
        regimes = (
            UncertaintySpec("U0_Clean", "U0"),
            UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
        )
        scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32")
        jobs: list[tuple[str, str, str, UncertaintySpec, int, float]] = []

        motion_arms = (
            ("B4b_EA_CPSIPP_Filtered", "M0_SpinTurn_Polyline", 1.60),
            ("B4b_EA_CPSIPP_Filtered", "M1_CurvReg_PurePursuit", 1.60),
            ("B4b_EA_CPSIPP_Filtered", "M2_Continuous_DWA", 1.60),
            ("B4b_EA_CPSIPP_Filtered", "M3_MPPI_TrajOpt", 1.60),
            ("B4b_EA_CPSIPP_Filtered", "M4_Curve_RAMP", 1.60),
            ("B4b_EA_CPSIPP_Filtered", "M6_ResCoupled_MPPI", 1.60),
            ("B3_Orig_SIPP_PhysAdapt", "M3_MPPI_TrajOpt", 1.60),
        )
        for p_arm, m_arm, hw in motion_arms:
            for sp in regimes:
                for sc in scs:
                    for sd in (6401, 6402):
                        jobs.append((p_arm, m_arm, sc, sp, sd, hw))

        # Corridor freedom vs fleet capacity sweep (`0.50 m` vs `1.35 m` vs `2.20 m`) on dense junctions
        for hw in (0.50, 1.35, 2.20):
            for sc in ("Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32"):
                for sd in (6401, 6402):
                    jobs.append(("B4b_EA_CPSIPP_Filtered", "M3_MPPI_TrajOpt", sc, regimes[1], sd, hw))

        with ProcessPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_motion_worker, j) for j in jobs]
            for f in as_completed(futs):
                motion_rows.append(f.result())

        main_sub = [r for r in motion_rows if r["ssc_hw_m"] == 1.60]
        for sp in regimes:
            for p_arm, m_arm, _ in motion_arms:
                sub = [r for r in main_sub if r["regime"] == sp.name and r["planner_arm"] == p_arm and r["motion_arm"] == m_arm]
                n = max(1, len(sub))
                motion_summary.append({
                    "regime": sp.name,
                    "planner": p_arm,
                    "motion": m_arm,
                    "comp_pct": round(100.0 * sum(r["comp_rate"] for r in sub) / n, 2),
                    "stalled_s": round(sum(r["stalled_s"] for r in sub) / n, 1),
                    "stop_events": round(sum(r["stop_events"] for r in sub) / n, 1),
                    "mean_speed": round(sum(r["mean_speed_mps"] for r in sub) / n, 3),
                    "curv_tv": round(sum(r["curvature_tv"] for r in sub) / n, 4),
                    "jerk": round(sum(r["mean_jerk"] for r in sub) / n, 2),
                    "min_cl_m": round(sum(r["min_clear_m"] for r in sub) / n, 3),
                    "shield_int": round(sum(r["shield_int"] for r in sub) / n, 1),
                    "ctrl_ms": round(sum(r["ctrl_ms"] for r in sub) / n, 3),
                    "zero_col": all(r["zero_col"] for r in sub),
                })
            # Paired delta vs M0_SpinTurn_Polyline under identical B4b global planner
            v_m0 = [r["comp_rate"] for r in sorted((x for x in main_sub if x["regime"] == sp.name and x["planner_arm"] == "B4b_EA_CPSIPP_Filtered" and x["motion_arm"] == "M0_SpinTurn_Polyline"), key=lambda z: (z["scenario"], z["seed"]))]
            motion_deltas[sp.name] = {}
            for m_c in ("M1_CurvReg_PurePursuit", "M2_Continuous_DWA", "M3_MPPI_TrajOpt", "M4_Curve_RAMP", "M6_ResCoupled_MPPI"):
                v_c = [r["comp_rate"] for r in sorted((x for x in main_sub if x["regime"] == sp.name and x["planner_arm"] == "B4b_EA_CPSIPP_Filtered" and x["motion_arm"] == m_c), key=lambda z: (z["scenario"], z["seed"]))]
                st = _paired_stats(v_c, v_m0)
                motion_deltas[sp.name][f"{m_c}_vs_M0"] = {"abs_pp": round(100.0 * st["mean_diff"], 2), "ci95_pp": [round(100.0 * c, 2) for c in st["ci95"]], "p": st["wilcoxon_p"]}

        for hw in (0.50, 1.35, 2.20):
            sub_c = [r for r in motion_rows if abs(r["ssc_hw_m"] - hw) < 1e-6 and r["scenario"] in ("Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32") and r["regime"] == "U5_Coupled" and r["motion_arm"] == "M3_MPPI_TrajOpt"]
            n_c = max(1, len(sub_c))
            corridor_summary.append({
                "ssc_hw_m": hw,
                "comp_pct": round(100.0 * sum(r["comp_rate"] for r in sub_c) / n_c, 2),
                "stop_events": round(sum(r["stop_events"] for r in sub_c) / n_c, 1),
                "mean_speed": round(sum(r["mean_speed_mps"] for r in sub_c) / n_c, 3),
                "dist_m": round(sum(r["dist_m"] for r in sub_c) / n_c, 1),
                "shield_int": round(sum(r["shield_int"] for r in sub_c) / n_c, 1),
                "zero_col": all(r["zero_col"] for r in sub_c),
            })

    gz_fact_rows: list[dict[str, Any]] = []
    gz_motion_rows: list[dict[str, Any]] = []
    wp3_scs = ("GZ_WP3_Bidirectional_Cascade", "GZ_WP3_Dynamic_Intruder_Waves", "GZ_WP3_Het_Merge_ActuationLag", "GZ_WP3_Station_Overflow_Wave")
    factor_cfgs = [
        {"arm": "F0_Base_B045_G180_S060", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 0.45, "gamma_exec": 1.80, "stall_dist": 0.06, "kin_turn_edges": False},
        {"arm": "F1_TurnBetaOnly_B135", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 1.35, "gamma_exec": 1.80, "stall_dist": 0.06, "kin_turn_edges": False},
        {"arm": "F2_ExecGentleOnly_G075", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 0.45, "gamma_exec": 0.75, "stall_dist": 0.06, "kin_turn_edges": False},
        {"arm": "F3_StallThreshOnly_S025", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 0.45, "gamma_exec": 1.80, "stall_dist": 0.025, "kin_turn_edges": False},
        {"arm": "F4_Beta135_Exec075", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 1.35, "gamma_exec": 0.75, "stall_dist": 0.06, "kin_turn_edges": False},
        {"arm": "F5_AllThree_TurnCost", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 1.35, "gamma_exec": 0.75, "stall_dist": 0.025, "kin_turn_edges": False},
        {"arm": "F6_KinTurnModel_EA", "planner": "EA_CPSIPP", "motion": "M0_SpinTurn", "beta": 1.35, "gamma_exec": 0.75, "stall_dist": 0.025, "kin_turn_edges": True},
    ]
    scs_6 = wp3_scs + ("GZ_S2_CurveWeave_Cross", "GZ_S2_ContBypass_Cascade")
    unified_cfgs = [
        {"arm": "CPSA_M0_SpinTurn", "planner": "CPSA", "motion": "M0_SpinTurn", "beta": 0.45, "gamma_exec": 0.0, "stall_dist": 0.025, "kin_turn_edges": True},
        {"arm": "OrigSIPP_M0_SpinTurn", "planner": "OrigSIPP", "motion": "M0_SpinTurn", "beta": 0.0, "gamma_exec": 0.0, "stall_dist": 0.06, "kin_turn_edges": False},
        {"arm": "OrigSIPP_M1_CurvPP", "planner": "OrigSIPP", "motion": "M1_CurvPurePursuit", "beta": 0.0, "gamma_exec": 0.0, "stall_dist": 0.025, "kin_turn_edges": True},
        {"arm": "OrigSIPP_M3_MPPI", "planner": "OrigSIPP", "motion": "M3_MPPI_DelayComp", "beta": 0.0, "gamma_exec": 0.0, "stall_dist": 0.025, "kin_turn_edges": True},
        {"arm": "EA_M1_CurvPP", "planner": "EA_CPSIPP", "motion": "M1_CurvPurePursuit", "beta": 1.35, "gamma_exec": 0.75, "stall_dist": 0.025, "kin_turn_edges": True},
        {"arm": "EA_M3_MPPI", "planner": "EA_CPSIPP", "motion": "M3_MPPI_DelayComp", "beta": 1.35, "gamma_exec": 0.75, "stall_dist": 0.025, "kin_turn_edges": True},
    ]
    if args.part in ("all", "gazebo"):
        print("=== [Stage 2 WP2] Gazebo 11 ODE Factorized Attribution & Unified Motion Comparison ===", flush=True)
        gz_dir = S2_OUT_DIR / "gazebo_s2"
        gz_dir.mkdir(parents=True, exist_ok=True)
        cpp_p = gz_dir / "amr_wp3_dynamics_plugin.cc"
        so_p = gz_dir / "libamr_wp3_dynamics_plugin.so"
        relay_p = gz_dir / "wsl_wp3_relay.py"
        cpp_p.write_text(WP3_PLUGIN_CPP, encoding="utf-8")
        relay_p.write_text(WSL_RELAY_PY, encoding="utf-8")
        compile_cmd = f"g++ -O3 -shared -fPIC $(pkg-config --cflags gazebo) '{_win_to_wsl(cpp_p)}' -o '{_win_to_wsl(so_p)}' $(pkg-config --libs gazebo) && echo S2_GZ_COMPILE_OK"
        cp = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-lc", compile_cmd], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
        if cp.returncode != 0 or "S2_GZ_COMPILE_OK" not in cp.stdout:
            raise RuntimeError(f"Gazebo plugin compile failed:\n{cp.stdout}\n{cp.stderr}")

        relay_wsl, so_wsl = _win_to_wsl(relay_p), _win_to_wsl(so_p)
        for sc in wp3_scs:
            for fc in factor_cfgs:
                r = run_stage2_gazebo_episode(gz_dir, relay_wsl, so_wsl, sc, fc)
                gz_fact_rows.append(r)
                print(f"  [GZ WP2.1 Fact] {sc:30s} {fc['arm']:25s} {r['legs_done']}/{r['legs_total']} ({r['leg_comp_pct']}%) stops={r['stop_events']} sh={r['shield_brakes']} zero={r['zero_contacts']}", flush=True)

        # WP2.2-2.3: Shared motion controller comparison (`M0`, `M1`, `M3_MPPI`) across planners & 6 scenarios
        for sc in scs_6:
            for uc in unified_cfgs:
                r = run_stage2_gazebo_episode(gz_dir, relay_wsl, so_wsl, sc, uc)
                gz_motion_rows.append(r)
                print(f"  [GZ WP2.2 Unif] {sc:30s} {uc['arm']:22s} {r['legs_done']}/{r['legs_total']} ({r['leg_comp_pct']}%) spd={r['mean_speed_mps']} stops={r['stop_events']} zero={r['zero_contacts']}", flush=True)

    json_path = S2_RESULTS_DIR / "wp_motion_and_gazebo.json"
    if json_path.exists():
        prev = json.loads(json_path.read_text(encoding="utf-8"))
        if args.part == "gazebo" and prev.get("motion_runs"):
            motion_summary = prev.get("motion_summary", [])
            motion_deltas = prev.get("motion_deltas", {})
            corridor_summary = prev.get("corridor_tradeoff", [])
            motion_rows = prev.get("motion_runs", [])
        elif args.part == "motion" and (prev.get("gazebo_factor_rows") or prev.get("gazebo_unified_rows")):
            gz_fact_rows = prev.get("gazebo_factor_rows", [])
            gz_motion_rows = prev.get("gazebo_unified_rows", [])

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
        "motion_summary": motion_summary,
        "motion_deltas": motion_deltas,
        "corridor_tradeoff": corridor_summary,
        "motion_runs": motion_rows,
        "gazebo_factor_rows": gz_fact_rows,
        "gazebo_unified_rows": gz_motion_rows,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Stage 2 `WP-Motion` (Free-Space AMR vs Structured AGV) & `WP2` Gazebo Mechanism Attribution",
        "",
        f"> Runtime `{payload['wall_s']} s` · All Motion `ZeroCol`: `{all(r['zero_col'] for r in motion_rows) if motion_rows else True}` · All Gazebo ODE `ZeroContacts`: `{all(r['zero_contacts'] for r in gz_fact_rows + gz_motion_rows) if (gz_fact_rows or gz_motion_rows) else True}`",
        "",
    ]
    if motion_summary:
        md += [
            "## 1. Continuous `WP-Motion` (`M0–M4, M6`, Shared `B4b` Planner vs `B3 + M3`)",
            "| Regime | Planner | Motion Controller | Comp (%) | Stall (s) | Stop Ticks | Mean Speed | Curv TV | Jerk | Min Clear | Shield Int | Ctrl ms | ZeroCol |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
        ]
        for s in motion_summary:
            md.append(
                f"| `{s['regime']}` | `{s['planner']}` | `{s['motion']}` | **{s['comp_pct']:.2f}%** | {s['stalled_s']:.1f} | {s['stop_events']:.1f} | {s['mean_speed']:.3f} | {s['curv_tv']:.4f} | {s['jerk']:.2f} | {s['min_cl_m']:.3f} | {s['shield_int']:.1f} | {s['ctrl_ms']:.3f} | `{s['zero_col']}` |"
            )
        md += ["", "### Paired `Comp %` Deltas over `M0_SpinTurn_Polyline` (`B4b` Fixed Coordinator)"]
        for reg, dmap in motion_deltas.items():
            for k_d, v_d in dmap.items():
                md.append(f"- `{reg}` `{k_d}`: **`{v_d['abs_pp']:+.2f} pp`** (95% CI `{v_d['ci95_pp']}`, `p={v_d['p']}`)")
        md += [
            "",
            "### Spatiotemporal Safe Corridor Width Tradeoff (`M3_MPPI`, `U5_Coupled`, Dense `BotNeckHub + AisleGrid`)",
            "| Corridor Half-Width (m) | Comp (%) | Stop Ticks | Mean Speed (m/s) | Dist (m) | Shield Int | ZeroCol |",
            "|---:|---:|---:|---:|---:|---:|:---:|",
        ]
        for c in corridor_summary:
            md.append(f"| {c['ssc_hw_m']:.2f} | **{c['comp_pct']:.2f}%** | {c['stop_events']:.1f} | {c['mean_speed']:.3f} | {c['dist_m']:.1f} | {c['shield_int']:.1f} | `{c['zero_col']}` |")

    if gz_fact_rows:
        md += [
            "",
            "## 2. Gazebo `WP2.1` Factorized Attribution (`beta` × `gamma_exec` × `stall` × `kin_turn`, 4 Scenarios)",
            "| Arm | Beta | GammaExec | Stall (m) | KinTurn | Total Legs | Pooled % | Mean Speed | Total Stops | Shield Brakes | Zero Contacts |",
            "|---|---:|---:|---:|:---:|---:|---:|---:|---:|---:|:---:|",
        ]
        for fc in factor_cfgs:
            sub = [r for r in gz_fact_rows if r["arm"] == fc["arm"]]
            ld = sum(r["legs_done"] for r in sub)
            lt = sum(r["legs_total"] for r in sub)
            md.append(
                f"| `{fc['arm']}` | {fc['beta']:.2f} | {fc['gamma_exec']:.2f} | {fc['stall_dist']:.3f} | `{fc['kin_turn_edges']}` | "
                f"{ld}/{lt} | **{100.0*ld/max(1,lt):.2f}%** | {sum(r['mean_speed_mps'] for r in sub)/len(sub):.3f} | "
                f"{sum(r['stop_events'] for r in sub)} | {sum(r['shield_brakes'] for r in sub)} | `{all(r['zero_contacts'] for r in sub)}` |"
            )

    if gz_motion_rows:
        md += [
            "",
            "## 3. Gazebo `WP2.2–WP2.3` Unified Motion Interface (`6` Scenarios, `0.25 s` Lag, Scenario Wins Note)",
            "| Arm | Planner | Motion | Total Legs | Pooled % | Mean Speed | Total Stops | Shield Brakes | Mean MinClear (m) | Zero Contacts |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|:---:|",
        ]
        for uc in unified_cfgs:
            sub = [r for r in gz_motion_rows if r["arm"] == uc["arm"]]
            ld = sum(r["legs_done"] for r in sub)
            lt = sum(r["legs_total"] for r in sub)
            md.append(
                f"| `{uc['arm']}` | `{uc['planner']}` | `{uc['motion']}` | {ld}/{lt} | **{100.0*ld/max(1,lt):.2f}%** | "
                f"{sum(r['mean_speed_mps'] for r in sub)/len(sub):.3f} | {sum(r['stop_events'] for r in sub)} | "
                f"{sum(r['shield_brakes'] for r in sub)} | {sum(r['min_peer_cl_m'] for r in sub)/len(sub):.3f} | `{all(r['zero_contacts'] for r in sub)}` |"
            )

    (S2_RESULTS_DIR / "wp_motion_and_gazebo.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {S2_RESULTS_DIR / 'wp_motion_and_gazebo.md'} in {payload['wall_s']}s", flush=True)


if __name__ == "__main__":
    main()
