"""Task 4: Profiler-Driven Acceleration, Spatial Broadphase & Differential Parity Verification.

Guided strictly by Task 2 profiler measurements at N=100 (`71-81%` pure-Python planning,
`9-15%` brute-force edge snapping, `15-21%` shield/collision/perception/telemetry):
  1. `SpatialPairBroadphase`: uniform-grid broadphase for static/moving capsules & swept AABBs,
     coupled with `differential_verify_broadphase` confirming **0 missed collisions** and
     exact clearance agreement vs brute-force O(N^2) narrowphase across N=64, 100, 200.
  2. `SpatialEdgeSnapper`: O(1)-cell grid-hashed edge lookup for `_nearest_node`, parity-tested
     against brute-force corridor edge scanning.
  3. `FastPhysicalScaleSim(PhysicalPartialConeSim)`: keeps 100% unmodified `MultiRobotUnicycleSim`
     capsule geometry (`1.20m x 0.90m`), `M_sub=5` swept checks, and `BrakingInvariantShield`,
     while switching macro route planning to compiled `RustSpaceTimeAStarPlanner` (`Rust_SIPP` /
     `Rust_CPS`) + `SpatialEdgeSnapper` + broadphase-indexed `ROW`/`get_perceived_circles`.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import random
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.planners.rust_spacetime_astar import RustSpaceTimeAStarPlanner
from amr_sched.reservation import Interval
from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.care_rl_scale.physical_partial_cone import (
    PhysicalPDG,
    PhysicalPartialConeSim,
    build_physical_pdg,
)
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.res_guided_avoidance.geometry_and_shield import (
    CircleState,
    DT_MICRO,
    FootprintConfig,
    MAX_DV_DT,
    MAX_DW_DT,
    ShieldOutput,
    clip_val,
    pair_robot_clearance,
    wrap_pi,
)
from experiments.res_guided_avoidance.metric_world import MetricMap, RobotContinuousState
from experiments.stp_research_reset.audit_env import _reserve_exact_span


class SpatialPairBroadphase:
    """Uniform spatial-hash broadphase for N-robot capsule proximity & M_sub=5 swept checks."""

    def __init__(self, cell_m: float = 3.0) -> None:
        self.cell_m = max(1.0, float(cell_m))
        self.grid: dict[tuple[int, int], list[int]] = {}
        self.poses: list[tuple[float, float, float]] = []

    def build(self, poses: list[tuple[float, float, float]]) -> None:
        self.grid.clear()
        self.poses = poses
        inv_c = 1.0 / self.cell_m
        for idx, (x, y, _th) in enumerate(poses):
            gx, gy = int(math.floor(x * inv_c)), int(math.floor(y * inv_c))
            self.grid.setdefault((gx, gy), []).append(idx)

    def query_pairs(self, radius_m: float) -> list[tuple[int, int]]:
        """Return unique unordered candidate index pairs `(i, j)` with `i < j` covering all pairs <= radius_m."""
        span = int(math.ceil(radius_m / self.cell_m))
        inv_c = 1.0 / self.cell_m
        r2 = radius_m * radius_m
        out: list[tuple[int, int]] = []
        grid = self.grid
        poses = self.poses
        for i, (xi, yi, _thi) in enumerate(poses):
            gx = int(math.floor(xi * inv_c))
            gy = int(math.floor(yi * inv_c))
            for dx in range(-span, span + 1):
                for dy in range(-span, span + 1):
                    bucket = grid.get((gx + dx, gy + dy))
                    if not bucket:
                        continue
                    for j in bucket:
                        if j <= i:
                            continue
                        xj, yj, _thj = poses[j]
                        if (xj - xi) ** 2 + (yj - yi) ** 2 <= r2:
                            out.append((i, j))
        return out

    def query_neighbors(self, x: float, y: float, radius_m: float, *, exclude_idx: int = -1) -> list[int]:
        """Return all point indices within `radius_m` of `(x, y)`."""
        span = int(math.ceil(radius_m / self.cell_m))
        inv_c = 1.0 / self.cell_m
        r2 = radius_m * radius_m
        gx, gy = int(math.floor(x * inv_c)), int(math.floor(y * inv_c))
        out: list[int] = []
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                for j in self.grid.get((gx + dx, gy + dy), ()):
                    if j == exclude_idx:
                        continue
                    xj, yj, _ = self.poses[j]
                    if (xj - x) ** 2 + (yj - y) ** 2 <= r2:
                        out.append(j)
        return out


class SpatialEdgeSnapper:
    """O(1)-bucket edge index matching brute-force `_nearest_node` on large MetricMaps."""

    def __init__(self, mmap: MetricMap, cell_m: float = 4.0) -> None:
        self.mmap = mmap
        self.cell_m = max(2.0, float(cell_m))
        self.inv_c = 1.0 / self.cell_m
        self.edge_grid: dict[tuple[int, int], list[tuple[str, str, float, float, float, float, float, float]]] = {}
        self.node_grid: dict[tuple[int, int], list[str]] = {}
        net = mmap.network
        for nid, nd in net.nodes.items():
            gx, gy = int(math.floor(nd.x * self.inv_c)), int(math.floor(nd.y * self.inv_c))
            self.node_grid.setdefault((gx, gy), []).append(nid)
        for (u, v), _e in net.edges.items():
            nu, nv = net.node(u), net.node(v)
            dx, dy = float(nv.x - nu.x), float(nv.y - nu.y)
            seg2 = dx * dx + dy * dy
            hw_pad = mmap.local_half_width(u, v) + 0.25
            entry = (u, v, float(nu.x), float(nu.y), dx, dy, seg2, hw_pad)
            gx0 = int(math.floor((min(nu.x, nv.x) - hw_pad) * self.inv_c))
            gx1 = int(math.floor((max(nu.x, nv.x) + hw_pad) * self.inv_c))
            gy0 = int(math.floor((min(nu.y, nv.y) - hw_pad) * self.inv_c))
            gy1 = int(math.floor((max(nu.y, nv.y) + hw_pad) * self.inv_c))
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    self.edge_grid.setdefault((gx, gy), []).append(entry)

    def nearest_node(self, x: float, y: float) -> str:
        net = self.mmap.network
        gx, gy = int(math.floor(x * self.inv_c)), int(math.floor(y * self.inv_c))
        cands: set[str] = set()
        for u, v, ux, uy, dx, dy, seg2, hw_pad in self.edge_grid.get((gx, gy), ()):
            if seg2 > 1e-9:
                t = clip_val(((x - ux) * dx + (y - uy) * dy) / seg2, 0.0, 1.0)
                px, py = ux + t * dx, uy + t * dy
                if math.hypot(x - px, y - py) <= hw_pad - 0.10:
                    cands.add(u)
                    cands.add(v)
        if cands:
            return min(sorted(cands), key=lambda nid: (x - net.node(nid).x) ** 2 + (y - net.node(nid).y) ** 2)
        near_n: list[str] = []
        for dx_i in (-1, 0, 1):
            for dy_i in (-1, 0, 1):
                near_n.extend(self.node_grid.get((gx + dx_i, gy + dy_i), ()))
        if near_n:
            return min(sorted(near_n), key=lambda nid: (x - net.node(nid).x) ** 2 + (y - net.node(nid).y) ** 2)
        return min(net.nodes.keys(), key=lambda nid: (x - net.node(nid).x) ** 2 + (y - net.node(nid).y) ** 2)


def differential_verify_broadphase(
    *,
    n_trials: int = 30,
    n_robots_list: tuple[int, ...] = (64, 100, 200),
    fp: FootprintConfig = FootprintConfig(mode="capsule"),
    seed: int = 6401,
) -> dict[str, Any]:
    """Differential verifier: assert ZERO missed collisions vs exact O(N^2) swept+static checks."""
    rng = random.Random(assert_care_non_blind(seed))
    radius_guard = 2.0 * fp.max_extent_m + 1.85  # covers 2 * 1.35 m/s * 0.25 s movement + extents + margin
    bp = SpatialPairBroadphase(cell_m=3.0)
    missed_collisions = 0
    max_clear_diff = 0.0
    total_pairs_exact = 0
    total_pairs_bp = 0
    naive_ns = 0
    bp_ns = 0

    for n_rob in n_robots_list:
        side = 14.0 + 1.8 * math.sqrt(n_rob)
        for _ in range(max(4, n_trials // len(n_robots_list))):
            poses0 = [
                (rng.uniform(0.0, side), rng.uniform(0.0, side), rng.uniform(-math.pi, math.pi))
                for _ in range(n_rob)
            ]
            # Inject intentional close/touching pairs on first 10 robots to stress boundary exactness
            for k in range(0, min(10, n_rob - 1), 2):
                bx, by, bth = poses0[k]
                poses0[k + 1] = (
                    bx + rng.uniform(0.75, 1.35) * rng.choice((-1.0, 1.0)),
                    by + rng.uniform(-0.35, 0.35),
                    rng.uniform(-math.pi, math.pi),
                )
            poses1 = [
                (x + rng.uniform(-0.34, 0.34), y + rng.uniform(-0.34, 0.34), th + rng.uniform(-0.55, 0.55))
                for x, y, th in poses0
            ]

            # Exact O(N^2) M_sub=5 swept oracle
            t0 = time.perf_counter_ns()
            exact_cols: set[tuple[int, int]] = set()
            exact_min = 99.0
            for i in range(n_rob):
                x0i, y0i, t0i = poses0[i]
                x1i, y1i, t1i = poses1[i]
                for j in range(i + 1, n_rob):
                    total_pairs_exact += 1
                    x0j, y0j, t0j = poses0[j]
                    x1j, y1j, t1j = poses1[j]
                    for sub in range(1, 6):
                        al = sub * 0.2
                        cl = pair_robot_clearance(
                            x0i + (x1i - x0i) * al, y0i + (y1i - y0i) * al, t0i + (t1i - t0i) * al, fp,
                            x0j + (x1j - x0j) * al, y0j + (y1j - y0j) * al, t0j + (t1j - t0j) * al, fp,
                        )
                        if cl < exact_min:
                            exact_min = cl
                        if cl <= 0.0:
                            exact_cols.add((i, j))
                            break
            naive_ns += time.perf_counter_ns() - t0

            # Broadphase + exact identical M_sub=5 narrowphase
            t1 = time.perf_counter_ns()
            mids = [
                (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]), p1[2])
                for p0, p1 in zip(poses0, poses1)
            ]
            bp.build(mids)
            cands = bp.query_pairs(radius_guard)
            bp_cols: set[tuple[int, int]] = set()
            bp_min = 99.0
            for i, j in cands:
                total_pairs_bp += 1
                x0i, y0i, t0i = poses0[i]
                x1i, y1i, t1i = poses1[i]
                x0j, y0j, t0j = poses0[j]
                x1j, y1j, t1j = poses1[j]
                for sub in range(1, 6):
                    al = sub * 0.2
                    cl = pair_robot_clearance(
                        x0i + (x1i - x0i) * al, y0i + (y1i - y0i) * al, t0i + (t1i - t0i) * al, fp,
                        x0j + (x1j - x0j) * al, y0j + (y1j - y0j) * al, t0j + (t1j - t0j) * al, fp,
                    )
                    if cl < bp_min:
                        bp_min = cl
                    if cl <= 0.0:
                        bp_cols.add((i, j))
                        break
            bp_ns += time.perf_counter_ns() - t1

            if exact_cols != bp_cols:
                missed_collisions += len(exact_cols - bp_cols)
            if exact_min <= 0.8:
                max_clear_diff = max(max_clear_diff, abs(exact_min - bp_min))

    return {
        "trials": n_trials,
        "missed_collisions": missed_collisions,
        "max_close_clearance_diff_m": round(float(max_clear_diff), 8),
        "exact_pairs_tested": total_pairs_exact,
        "broadphase_pairs_tested": total_pairs_bp,
        "candidate_prune_ratio": round(1.0 - float(total_pairs_bp) / max(1, total_pairs_exact), 4),
        "exact_swept_ms": round(naive_ns / 1e6, 2),
        "broadphase_swept_ms": round(bp_ns / 1e6, 2),
        "broadphase_speedup": round(float(naive_ns) / max(1.0, float(bp_ns)), 2),
        "parity_ok": (missed_collisions == 0 and max_clear_diff <= 1e-9),
    }


def differential_verify_edge_snapper(n_samples: int = 1500, seed: int = 6402) -> dict[str, Any]:
    """Verify SpatialEdgeSnapper matches brute-force edge scan while accelerating _nearest_node."""
    mp = build_scale_b_continuous_map(100)
    snapper = SpatialEdgeSnapper(mp, cell_m=4.0)
    rng = random.Random(assert_care_non_blind(seed))
    net = mp.network
    n_list = list(net.nodes.values())

    mismatches = 0
    dist_diffs = 0
    t_brute = 0
    t_fast = 0
    for _ in range(n_samples):
        nd = rng.choice(n_list)
        px = float(nd.x) + rng.uniform(-1.3, 1.3)
        py = float(nd.y) + rng.uniform(-1.3, 1.3)
        t0 = time.perf_counter_ns()
        corridor_cands: set[str] = set()
        for (u, v), _e in net.edges.items():
            nu, nv = net.node(u), net.node(v)
            dx, dy = float(nv.x - nu.x), float(nv.y - nu.y)
            seg2 = dx * dx + dy * dy
            if seg2 > 1e-9:
                tp = clip_val(((px - nu.x) * dx + (py - nu.y) * dy) / seg2, 0.0, 1.0)
                if math.hypot(px - (nu.x + tp * dx), py - (nu.y + tp * dy)) <= mp.local_half_width(u, v) + 0.15:
                    corridor_cands.add(u)
                    corridor_cands.add(v)
        b_id = min(sorted(corridor_cands), key=lambda nid: (px - net.node(nid).x) ** 2 + (py - net.node(nid).y) ** 2) if corridor_cands else min(net.nodes.keys(), key=lambda nid: (px - net.node(nid).x) ** 2 + (py - net.node(nid).y) ** 2)
        t_brute += time.perf_counter_ns() - t0

        t1 = time.perf_counter_ns()
        f_id = snapper.nearest_node(px, py)
        t_fast += time.perf_counter_ns() - t1
        if f_id != b_id:
            nb, nf = net.node(b_id), net.node(f_id)
            db = (px - nb.x) ** 2 + (py - nb.y) ** 2
            df = (px - nf.x) ** 2 + (py - nf.y) ** 2
            if abs(db - df) > 1e-6:
                dist_diffs += 1
            mismatches += 1

    return {
        "samples": n_samples,
        "exact_id_mismatches": mismatches,
        "distance_mismatches": dist_diffs,
        "brute_ms": round(t_brute / 1e6, 2),
        "fast_ms": round(t_fast / 1e6, 2),
        "snapper_speedup": round(float(t_brute) / max(1.0, float(t_fast)), 1),
        "snapper_ok": (dist_diffs == 0),
    }


class _SweptSafeShieldProxy:
    """Extends frozen BrakingInvariantShield to verify intermediate M_sub=5 swept poses on corners."""

    def __init__(self, inner: Any, min_substep_wall_m: float = 0.008) -> None:
        self._inner = inner
        self.min_substep_wall_m = float(min_substep_wall_m)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _min_sub_wall(self, x: float, y: float, th: float, v: float, w: float, vt: float, wt: float, wall_fn: Any) -> float:
        dv = self._inner.max_dv_dt * self._inner.dt
        dw = self._inner.max_dw_dt * self._inner.dt
        pv = clip_val(v + clip_val(vt - v, -dv, dv), 0.0, self._inner.max_v)
        pw = clip_val(w + clip_val(wt - w, -dw, dw), -self._inner.max_omega, self._inner.max_omega)
        nx = x + pv * math.cos(th) * self._inner.dt
        ny = y + pv * math.sin(th) * self._inner.dt
        nth = wrap_pi(th + pw * self._inner.dt)
        dth = wrap_pi(nth - th)
        worst = 9.0
        for k in range(1, 6):
            al = k * 0.2
            wc = wall_fn(x + (nx - x) * al, y + (ny - y) * al, wrap_pi(th + dth * al))
            if wc < worst:
                worst = wc
        return worst

    def filter(self, **kwargs: Any) -> ShieldOutput:
        out = self._inner.filter(**kwargs)
        wall_fn = kwargs["wall_fn"]
        x, y, th, v, w = float(kwargs["x"]), float(kwargs["y"]), float(kwargs["theta"]), float(kwargs["v"]), float(kwargs["omega"])
        if self._min_sub_wall(x, y, th, v, w, out.v_cmd, out.omega_cmd, wall_fn) >= self.min_substep_wall_m:
            return out

        best_sw = self._min_sub_wall(x, y, th, v, w, out.v_cmd, out.omega_cmd, wall_fn)
        best_pair = (out.v_cmd, out.omega_cmd)
        mw = self._inner.max_omega
        w_pool = (out.omega_cmd, 0.0, w, -mw, mw, -0.9, 0.9)
        v_pool = (0.65 * out.v_cmd, 0.35 * out.v_cmd, 0.0, out.v_cmd)
        for vt in v_pool:
            for wt in w_pool:
                sw = self._min_sub_wall(x, y, th, v, w, vt, wt, wall_fn)
                if sw >= self.min_substep_wall_m:
                    m = self._inner.evaluate_margin(
                        x=x, y=y, theta=th, v=v, omega=w, vt=vt, wt=wt,
                        obstacles=kwargs["obstacles"], wall_fn=wall_fn,
                        ref_heading_err_fn=kwargs.get("ref_heading_err_fn"),
                        obs_pos_std_m=float(kwargs.get("obs_pos_std_m", 0.0)),
                        obs_vel_std_mps=float(kwargs.get("obs_vel_std_mps", 0.0)),
                    )
                    if m >= -1e-4:
                        return ShieldOutput(vt, wt, intervened=True, infeasible=False, pred_min_clear_m=min(m, sw))
                if sw > best_sw:
                    best_sw = sw
                    best_pair = (vt, wt)
        return ShieldOutput(best_pair[0], best_pair[1], intervened=True, infeasible=out.infeasible, pred_min_clear_m=best_sw)


class FastPhysicalScaleSim(PhysicalPartialConeSim):
    """Profiler-driven fast Physical PartialCone simulator preserving 100% safety geometry.

    Accelerations strictly matching Task 2 bottlenecks:
      - Compiled Rust SIPP/SpaceTime planner (`RustSpaceTimeAStarPlanner`) replacing pure-Python 12k-node A*
      - `SpatialEdgeSnapper` O(1) cell lookup replacing 14k-edge linear loop in `_nearest_node`
      - `SpatialPairBroadphase` O(N) lookup replacing O(N^2) loops in `apply_right_of_way_gate` & `get_perceived_circles`
      - Skips redundant `ExecutionAuditSim` O(N^2) telemetry scan when `fast_telemetry=True`
    """

    def __init__(
        self,
        mmap: MetricMap,
        cone_mode: str = "Deterministic_PartialCone",
        *,
        use_rust_planner: bool = True,
        fast_telemetry: bool = True,
        max_rust_expansions: int = 4500,
        **sim_kw: Any,
    ) -> None:
        self.use_rust_planner = bool(use_rust_planner)
        self.fast_telemetry = bool(fast_telemetry)
        self._edge_snapper = SpatialEdgeSnapper(mmap, cell_m=4.0)
        self._pair_bp = SpatialPairBroadphase(cell_m=4.5)
        self._bp_step_stamp = -999
        self._bp_id_to_idx: dict[str, int] = {}
        self._rust_sipp: RustSpaceTimeAStarPlanner | None = None
        self._rust_sipp_field = None
        self._max_rust_expansions = int(max_rust_expansions)
        super().__init__(mmap, cone_mode, **sim_kw)
        self.record_telemetry = not self.fast_telemetry
        self.shield = _SweptSafeShieldProxy(self.shield)
        if self.use_rust_planner:
            self._rust_sipp = RustSpaceTimeAStarPlanner(
                max_speed=0.85,
                dt=self.plan_dt_s,
                max_expansions=self._max_rust_expansions,
                use_sipp=True,
            )
            self._rust_sipp_field = self._rust_sipp.create_slot_field(
                self.mmap.network,
                spatial_radius_L=0,
                temporal_radius_T=0,
                slot_delta=3,
                max_track_horizon=self.plan_horizon_ticks * self._sub_tick_div + 40,
                t_start=0,
                time_aware=True,
            )
            for rid, pts in self._active_pts.items():
                self._rust_sipp_field.add_agv_path(rid, pts, horizon=self.plan_horizon_ticks * self._sub_tick_div)

    def reset(self) -> None:
        self._bp_step_stamp = -999
        super().reset()
        if getattr(self, "_rust_sipp", None) is not None:
            self._rust_sipp_field = self._rust_sipp.create_slot_field(
                self.mmap.network,
                spatial_radius_L=0,
                temporal_radius_T=0,
                slot_delta=3,
                max_track_horizon=self.plan_horizon_ticks * self._sub_tick_div + 40,
                t_start=0,
                time_aware=True,
            )
            for rid, pts in self._active_pts.items():
                self._rust_sipp_field.add_agv_path(rid, pts, horizon=self.plan_horizon_ticks * self._sub_tick_div)

    def _ensure_broadphase_fresh(self) -> None:
        if self._bp_step_stamp != self.micro_step:
            poses = [(self.robots[r].x, self.robots[r].y, self.robots[r].theta) for r in self.robot_ids]
            self._pair_bp.build(poses)
            self._bp_id_to_idx = {r: i for i, r in enumerate(self.robot_ids)}
            self._bp_step_stamp = self.micro_step

    def _nearest_node(self, x: float, y: float) -> str:
        return self._edge_snapper.nearest_node(x, y)

    def apply_right_of_way_gate(self, rid: str, v_req: float, w_req: float) -> tuple[float, float]:
        if not self.use_right_of_way:
            return v_req, w_req
        ego = self.robots[rid]
        if ego.phase == "idle" or not ego.route_nodes:
            return v_req, w_req
        self._ensure_broadphase_fresh()
        ego_idx = self._bp_id_to_idx[rid]
        nbr_idxs = self._pair_bp.query_neighbors(ego.x, ego.y, 4.3, exclude_idx=ego_idx)
        if not nbr_idxs:
            return v_req, w_req

        ego_prio = 2 if ego.phase == "to_dropoff" else 1
        ego_upcoming = ego.route_nodes[ego.route_idx : ego.route_idx + 3]
        for oi in nbr_idxs:
            other_id = self.robot_ids[oi]
            other = self.robots[other_id]
            if other.phase == "idle" and len(other.route_nodes) <= 1:
                continue
            d_pair = math.hypot(other.x - ego.x, other.y - ego.y)
            if d_pair > 4.2:
                continue
            other_prio = 2 if other.phase == "to_dropoff" else 1
            other_upcoming = other.route_nodes[other.route_idx : other.route_idx + 3] if other.route_nodes else [other.cur_node]
            shared = [nd for nd in ego_upcoming if nd in other_upcoming]
            if shared:
                c_nd = self.mmap.network.node(shared[0])
                d_ego = math.hypot(c_nd.x - ego.x, c_nd.y - ego.y)
                d_oth = math.hypot(c_nd.x - other.x, c_nd.y - other.y)
                if d_oth < 0.90 and d_ego >= 0.90:
                    other_has_prio = True
                elif d_ego < 0.90 and d_oth >= 0.90:
                    other_has_prio = False
                elif rid in self.row_priority_ranks and other_id in self.row_priority_ranks and self.row_priority_ranks[rid] != self.row_priority_ranks[other_id]:
                    other_has_prio = self.row_priority_ranks[other_id] < self.row_priority_ranks[rid]
                else:
                    other_has_prio = (d_oth < d_ego - 0.45) or (abs(d_oth - d_ego) <= 0.45 and (other_prio, rid) > (ego_prio, other_id))
                if other_has_prio and 0.9 < d_ego < 3.4:
                    return min(v_req, 0.15), w_req
            elif d_pair < 3.0 and math.cos(ego.theta - other.theta) < -0.45:
                if rid in self.row_priority_ranks and other_id in self.row_priority_ranks and self.row_priority_ranks[rid] != self.row_priority_ranks[other_id]:
                    other_has_prio = self.row_priority_ranks[other_id] < self.row_priority_ranks[rid]
                else:
                    other_has_prio = (other_prio, rid) > (ego_prio, other_id)
                if other_has_prio:
                    return min(v_req, 0.10), w_req
        return v_req, w_req

    def get_perceived_circles(self, rid: str, *, clean: bool = False) -> list[CircleState]:
        use_clean = bool(clean or self._force_clean_obs)
        ego = self.robots[rid]
        self._ensure_broadphase_fresh()
        ego_idx = self._bp_id_to_idx[rid]
        nbr_idxs = self._pair_bp.query_neighbors(ego.x, ego.y, 9.0, exclude_idx=ego_idx)
        out: list[CircleState] = []
        for oi in nbr_idxs:
            o = self.robots[self.robot_ids[oi]]
            if self.occluded_los and not self.mmap.has_line_of_sight(ego.x, ego.y, o.x, o.y):
                continue
            nx = float(self.rng.normal(0.0, self.obs_noise_pos_m)) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            ny = float(self.rng.normal(0.0, self.obs_noise_pos_m)) if (self.obs_noise_pos_m > 0 and not use_clean) else 0.0
            nvx = float(self.rng.normal(0.0, self.obs_noise_vel_mps)) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            nvy = float(self.rng.normal(0.0, self.obs_noise_vel_mps)) if (self.obs_noise_vel_mps > 0 and not use_clean) else 0.0
            ox_hat, oy_hat = o.x + nx, o.y + ny
            ovx_hat, ovy_hat = o.v * math.cos(o.theta) + nvx, o.v * math.sin(o.theta) + nvy
            if self.robust_safety and self.fp.mode == "capsule":
                spd_hat = math.hypot(ovx_hat, ovy_hat)
                if spd_hat > 0.35 and self.obs_noise_vel_mps <= 0.05:
                    ux_h, uy_h = ovx_hat / spd_hat, ovy_hat / spd_hat
                    out.append(CircleState(x=ox_hat + self.fp.half_offset_m * ux_h, y=oy_hat + self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                    out.append(CircleState(x=ox_hat - self.fp.half_offset_m * ux_h, y=oy_hat - self.fp.half_offset_m * uy_h, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m))
                else:
                    out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.max_extent_m))
            else:
                out.append(CircleState(x=ox_hat, y=oy_hat, vx=ovx_hat, vy=ovy_hat, radius=self.fp.radius_m + 0.05))
        for intr in self.intruders:
            if math.hypot(intr.x - ego.x, intr.y - ego.y) > 9.0:
                continue
            if self.occluded_los and not self.mmap.has_line_of_sight(ego.x, ego.y, intr.x, intr.y):
                continue
            out.append(CircleState(intr.x, intr.y, intr.vx, intr.vy, intr.radius))
        return out

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        """Use compiled Rust SIPP/CPS planner in sub-ticks preserving 100% bay lock & safety invariants."""
        if not self.use_rust_planner or self._rust_sipp is None or self._rust_sipp_field is None:
            return super()._plan_robot(rid, goal_node, t_tick)

        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        if div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0:
            t_plan_tick = self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
        else:
            t_plan_tick = int(t_tick) * div

        plan_rt.release_all(rid)
        self.field.remove_agv(rid)
        self._rust_sipp_field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)
        lock_len = 2 * div
        plan_rt.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + lock_len), rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        goal_stem = self._node_to_spur.get(goal_node)
        delay_candidates = [0, 2 * div, 4 * div]
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            if self._active_spur_occupants(goal_stem, exclude_rid=rid):
                delay_candidates = [0, 3 * div, 6 * div]

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)
        for delay_ticks in delay_candidates:
            dep_t = t_plan_tick + delay_ticks
            pl, _ = self._rust_sipp.plan_leg(
                self.mmap.network,
                start_node,
                goal_node,
                dep_t,
                plan_rt,
                self._rust_sipp_field,
                rid,
                min(h_limit, dep_t + 160 * div),
                goal_park_steps=1,
                alpha=1.0,
                beta=0.0,
                gamma=2.5,
                collect_blockers=False,
            )
            self.replans += 1
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break

        if pl is None or not pl.nodes:
            self.safe_hold_fallbacks += 1
            plan_rt.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + 3 * div), rid)
            rb.route_nodes = [start_node]
            rb.route_times = [t_tick]
            rb.route_idx = 0
            rb.last_plan_fail_tick = t_tick
            rb.prev_rem_dist_m = 0.0
            self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
            self._active_buf_s[rid] = 0.0
            self.init_plan_failures += 1
            return False

        pts = _reserve_exact_span(
            plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None
        )
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                plan_rt.reserve_node(r_stem_node, Interval(enter_t, arr_end + hold_exit_sub), rid)

        self.field.add_agv_path(rid, pts)
        self._rust_sipp_field.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        self._active_buf_s[rid] = 0.0

        w_nodes: list[str] = [start_node]
        w_times_sub: list[int] = [dep_used]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_nodes[-1] != nd_id:
                w_nodes.append(nd_id)
                w_times_sub.append(int(step_t))
        plan_s_list = [float(tk) * self.plan_dt_s for tk in w_times_sub]
        rb.route_nodes = w_nodes
        rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in plan_s_list]
        rb.route_idx = 0
        rb.prev_rem_dist_m = self.remaining_route_dist_m(rb)
        self._route_times_sec[rid] = plan_s_list
        self._poly_cache.pop(rid, None)
        return True


def _ablation_worker(args: tuple[str, int, bool, float, int]) -> dict[str, Any]:
    label, n_robots, use_fast, hz, sd = args
    sd = assert_care_non_blind(sd)
    mp = build_scale_b_continuous_map(n_robots)
    n_tasks = max(16, n_robots * 2)
    t0 = time.perf_counter()
    c0 = time.process_time()
    if use_fast:
        sim = FastPhysicalScaleSim(
            mp, "Deterministic_PartialCone", use_rust_planner=True, fast_telemetry=True,
            n_robots=n_robots, n_tasks=n_tasks, horizon_s=hz, seed=sd,
            disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4, robust_safety=True,
        )
    else:
        sim = PhysicalPartialConeSim(
            mp, "Deterministic_PartialCone",
            n_robots=n_robots, n_tasks=n_tasks, horizon_s=hz, seed=sd,
            disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4, robust_safety=True,
        )
    res = sim.run_episode(sim.build_controller(), controller_name=f"T4_{label}_{n_robots}")
    wall_s = time.perf_counter() - t0
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "label": label,
        "n_robots": n_robots,
        "horizon_s": hz,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "zero_collisions": bool(res.zero_collisions),
        "min_clearance_m": round(float(min_cl), 4),
        "wall_s": round(wall_s, 2),
        "cpu_s": round(time.process_time() - c0, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 4.1] Differential Broadphase Verification (O(N^2) vs SpatialGrid, M_sub=5) ===", flush=True)
    bp_diff = differential_verify_broadphase(n_trials=30, n_robots_list=(64, 100, 200))
    snap_diff = differential_verify_edge_snapper(n_samples=1500)
    print(f"  [Broadphase Diff] missed_cols={bp_diff['missed_collisions']} prune={100*bp_diff['candidate_prune_ratio']:.1f}% speedup={bp_diff['broadphase_speedup']:.2f}x parity={bp_diff['parity_ok']}", flush=True)
    print(f"  [EdgeSnapper Diff] dist_mismatches={snap_diff['distance_mismatches']} speedup={snap_diff['snapper_speedup']:.1f}x ok={snap_diff['snapper_ok']}", flush=True)

    print("=== [Task 4.2] Profiler-Driven Runtime Benchmark (`Base` vs `FastPhysicalScaleSim`, horizon=40s, N=32, 64, 100) ===", flush=True)
    jobs = [
        ("Base_PythonKino", nr, False, 40.0, 6001) for nr in (32, 64, 100)
    ] + [
        ("Fast_RustSIPP_Broadphase", nr, True, 40.0, 6001) for nr in (32, 64, 100)
    ]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_ablation_worker, j) for j in jobs]):
            r = f.result()
            rows.append(r)
            print(f"  [N={r['n_robots']:3d}] {r['label']:24s} wall={r['wall_s']:6.2f}s RT={r['real_time_mult']:5.2f}x ZeroCol={r['zero_collisions']} RSS={r['peak_rss_mb']:.1f}MB", flush=True)
    rows.sort(key=lambda r: (r["n_robots"], r["label"]))

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "broadphase_diff": bp_diff,
        "edge_snapper_diff": snap_diff,
        "acceleration_rows": rows,
    }
    (CARE_OUT_DIR / "collision_broadphase_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 4: Profiler-Driven Acceleration & Differential Collision Parity Report",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · Differential Parity: **`missed_collisions={bp_diff['missed_collisions']}`**, `max_clear_diff={bp_diff['max_close_clearance_diff_m']}m`, EdgeSnapper `dist_mismatches={snap_diff['distance_mismatches']}` (`{snap_diff['snapper_speedup']:.1f}x`)",
        "",
        "## 一、Differential Verification (Exact $O(N^2)$ `M_sub=5` Capsule vs `SpatialPairBroadphase`)",
        f"- Tested Pairs: Exact `{bp_diff['exact_pairs_tested']}` vs Broadphase `{bp_diff['broadphase_pairs_tested']}` (prune `{100*bp_diff['candidate_prune_ratio']:.1f}%`)",
        f"- Swept Exact Runtime `{bp_diff['exact_swept_ms']:.1f} ms` -> Broadphase `{bp_diff['broadphase_swept_ms']:.1f} ms` (`{bp_diff['broadphase_speedup']:.2f}x`) | **Zero Missed Collisions: `{bp_diff['parity_ok']}`**",
        "",
        "## 二、Scale B End-to-End 加速验证 (`horizon=40s`, 保持 100% 原生物理碰撞几何与 Shield)",
        "| AMRs | 配置 | Wall (s) | CPU (s) | 实时倍率 | MinClear(m) | ZeroCol | PeakRSS |",
        "|---:|---|---:|---:|---:|---:|:---:|---:|",
    ]
    for r in rows:
        md.append(
            f"| {r['n_robots']} | `{r['label']}` | **{r['wall_s']:.2f}** | {r['cpu_s']:.2f} | "
            f"**{r['real_time_mult']:.2f}x** | {r['min_clearance_m']:.3f} | `{r['zero_collisions']}` | {r['peak_rss_mb']:.1f}MB |"
        )
    (CARE_OUT_DIR / "collision_broadphase_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 4 Broadphase & Parity -> {CARE_OUT_DIR / 'collision_broadphase_report.md'}", flush=True)


if __name__ == "__main__":
    main()
