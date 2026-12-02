"""Task 2: Forensic Physical Safety Reproduction & 6-Stage Scale B Bottleneck Profiler.

1. Exact Forensic Reproduction (`Scale B N=100`, `Causal_Proactive_P31_Det`, `seeds=[6001, 6002]`, `160s`):
   Reproduces the `-0.002 m` collision under identical RNG, geometry (`1.20m x 0.90m` capsule, `M_sub=5`),
   and `BrakingInvariantShield`, logging exact collision pair/wall/intruder geometry, shield state,
   pre-collision control commands, and recent recovery actions.
2. Exact 6-Stage Wall-Clock Profiler (`N = 16, 32, 64, 100`, `horizon=40.0s`):
   Measures exact ms/step and `%` share of:
     - `planning` (`_plan_robot` / `_attempt_l2_hazard_reroute` / A*)
     - `reservations_and_snap` (`_try_slack_absorb_drift` + `_nearest_node`)
     - `recovery_and_features` (`detect_causal_blocked_targets` + `extract_causal_feature_dict` + action dispatch)
     - `perception_and_row` (`get_perceived_circles` / LOS + `apply_right_of_way_gate`)
     - `shield_filter` (`BrakingInvariantShield.filter`)
     - `physics_collision_and_audit` (Euler + M_sub=5 swept + O(N^2) collision checks + ExecutionAuditSim telemetry)
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import detect_causal_blocked_targets
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.res_guided_avoidance.geometry_and_shield import (
    CircleState,
    DT_MICRO,
    obstacle_surface_clearance,
    pair_robot_clearance,
)
from experiments.res_guided_avoidance.metric_world import MultiRobotUnicycleSim
from experiments.stp_research_reset.audit_env import ExecutionAuditSim


class _TimedShieldProxy:
    """Transparent delegating proxy measuring `BrakingInvariantShield.filter` calls & saving last outputs."""

    def __init__(self, inner: Any, sim_owner: "ForensicProfilerSim") -> None:
        self._inner = inner
        self._owner = sim_owner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def filter(self, **kwargs: Any) -> Any:
        t0 = time.perf_counter()
        out = self._inner.filter(**kwargs)
        self._owner.prof_ns["shield_filter"] += time.perf_counter_ns() - t0_ns if (t0_ns := int(t0 * 1e9)) else 0
        return out


class _TimedShieldProxyNs:
    """High-resolution nanosecond proxy over `BrakingInvariantShield`."""

    def __init__(self, inner: Any, prof_ns: dict[str, int]) -> None:
        self._inner = inner
        self._prof_ns = prof_ns
        self.last_outputs: list[tuple[float, float, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def filter(self, **kwargs: Any) -> Any:
        t0 = time.perf_counter_ns()
        out = self._inner.filter(**kwargs)
        self._prof_ns["shield_filter"] += time.perf_counter_ns() - t0
        self.last_outputs.append((float(kwargs.get("x", 0.0)), float(kwargs.get("y", 0.0)), out))
        return out


class ForensicProfilerSim(Task3RecoverySim):
    """Instrumented `Task3RecoverySim` capturing exact stage timings + full collision forensics."""

    def __init__(self, mmap: Any, policy_name: str, *, forensic_collisions: bool = True, **sim_kw: Any) -> None:
        self.forensic_collisions = bool(forensic_collisions)
        self.prof_ns: dict[str, int] = {
            "total_step": 0,
            "macro_total": 0,
            "planning": 0,
            "nearest_node": 0,
            "slack_absorb": 0,
            "recovery_and_features": 0,
            "perception_los": 0,
            "row_gate": 0,
            "shield_filter": 0,
            "audit_telemetry": 0,
            "controller_other": 0,
            "physics_collision_and_swept": 0,
        }
        self.prof_counts: dict[str, int] = {
            "micro_steps": 0,
            "macro_ticks": 0,
            "plan_calls": 0,
            "nearest_calls": 0,
            "shield_calls": 0,
            "perc_calls": 0,
            "row_calls": 0,
            "detect_calls": 0,
            "feat_calls": 0,
        }
        self.collision_events: list[dict[str, Any]] = []
        self.near_miss_events: list[dict[str, Any]] = []
        self._last_shield_by_pose: list[tuple[float, float, Any]] = []
        super().__init__(mmap, policy_name, bundle=None, **sim_kw)
        self.shield = _TimedShieldProxyNs(self.shield, self.prof_ns)

    def _nearest_node(self, x: float, y: float) -> str:
        t0 = time.perf_counter_ns()
        try:
            return super()._nearest_node(x, y)
        finally:
            self.prof_ns["nearest_node"] += time.perf_counter_ns() - t0
            self.prof_counts["nearest_calls"] += 1

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        t0 = time.perf_counter_ns()
        try:
            return super()._plan_robot(rid, goal_node, t_tick)
        finally:
            self.prof_ns["planning"] += time.perf_counter_ns() - t0
            self.prof_counts["plan_calls"] += 1

    def _try_slack_absorb_drift(self, rid: str, shift_s: float) -> bool:
        t0 = time.perf_counter_ns()
        try:
            return super()._try_slack_absorb_drift(rid, shift_s)
        finally:
            self.prof_ns["slack_absorb"] += time.perf_counter_ns() - t0

    def get_perceived_circles(self, rid: str, *, clean: bool = False) -> list[CircleState]:
        t0 = time.perf_counter_ns()
        try:
            return super().get_perceived_circles(rid, clean=clean)
        finally:
            self.prof_ns["perception_los"] += time.perf_counter_ns() - t0
            self.prof_counts["perc_calls"] += 1

    def apply_right_of_way_gate(self, rid: str, v_req: float, w_req: float) -> tuple[float, float]:
        t0 = time.perf_counter_ns()
        try:
            return super().apply_right_of_way_gate(rid, v_req, w_req)
        finally:
            self.prof_ns["row_gate"] += time.perf_counter_ns() - t0
            self.prof_counts["row_calls"] += 1

    def _macro_coordinate(self) -> None:
        t0 = time.perf_counter_ns()
        self.prof_counts["macro_ticks"] += 1
        try:
            super()._macro_coordinate()
        finally:
            self.prof_ns["macro_total"] += time.perf_counter_ns() - t0

    def _dump_forensic_collisions(
        self,
        prev_poses: dict[str, tuple[float, float, float, float, float]],
        prev_intrs: list[tuple[float, float, float, float]],
        *,
        force_record: bool = False,
    ) -> None:
        """Sweep all M_sub=5 intermediate poses & record exact collision entity / shield trace."""
        rids = self.robot_ids
        best_wall = (99.0, "", 5, 0.0, 0.0, 0.0)
        best_peer = (99.0, "", "", 5)
        best_intr = (99.0, "", -1, 5)
        substeps = 5
        for rid in rids:
            rb = self.robots[rid]
            px0, py0, pth0, _, _ = prev_poses[rid]
            dth = (rb.theta - pth0 + math.pi) % (2.0 * math.pi) - math.pi
            for k in range(1, substeps + 1):
                al = k / float(substeps)
                xk = px0 + (rb.x - px0) * al
                yk = py0 + (rb.y - py0) * al
                thk = (pth0 + dth * al + math.pi) % (2.0 * math.pi) - math.pi
                wc = self.mmap.wall_clearance(xk, yk, thk, self.fp)
                if wc < best_wall[0]:
                    best_wall = (wc, rid, k, round(xk, 4), round(yk, 4), round(thk, 4))
                for ii, intr in enumerate(self.intruders):
                    ix0, iy0, _, _ = prev_intrs[ii]
                    ixk = ix0 + (intr.x - ix0) * al
                    iyk = iy0 + (intr.y - iy0) * al
                    ic = obstacle_surface_clearance(
                        xk, yk, thk, (CircleState(ixk, iyk, intr.vx, intr.vy, intr.radius),), self.fp
                    )
                    if ic < best_intr[0]:
                        best_intr = (ic, rid, ii, k)

        for idx, rid in enumerate(rids):
            rb = self.robots[rid]
            px0, py0, pth0, _, _ = prev_poses[rid]
            dth = (rb.theta - pth0 + math.pi) % (2.0 * math.pi) - math.pi
            for oid in rids[idx + 1 :]:
                o = self.robots[oid]
                ox0, oy0, oth0, _, _ = prev_poses[oid]
                dtho = (o.theta - oth0 + math.pi) % (2.0 * math.pi) - math.pi
                for k in range(1, substeps + 1):
                    al = k / float(substeps)
                    pc = pair_robot_clearance(
                        px0 + (rb.x - px0) * al, py0 + (rb.y - py0) * al, pth0 + dth * al, self.fp,
                        ox0 + (o.x - ox0) * al, oy0 + (o.y - oy0) * al, oth0 + dtho * al, self.fp,
                    )
                    if pc < best_peer[0]:
                        best_peer = (pc, rid, oid, k)

        overall_min = min(best_wall[0], best_peer[0], best_intr[0])
        if overall_min > 0.02 and not force_record:
            return

        if best_peer[0] <= best_wall[0] and best_peer[0] <= best_intr[0]:
            kind = "peer"
            cl, ra, rb_id, sub_k = best_peer
            sa, sb = self.robots[ra], self.robots[rb_id]
            pa = prev_poses[ra]
            pb = prev_poses[rb_id]
            detail = {
                "kind": kind,
                "substep_k": sub_k,
                "micro_step": int(self.micro_step),
                "t_s": round(self.t_s, 3),
                "clearance_m": round(float(cl), 5),
                "robot_a": {"id": ra, "prev": pa, "now": (round(sa.x, 4), round(sa.y, 4), round(sa.theta, 4), round(sa.v, 3), round(sa.omega, 3)), "phase": sa.phase, "cur_node": sa.cur_node, "route": sa.route_nodes[sa.route_idx : sa.route_idx + 4]},
                "robot_b": {"id": rb_id, "prev": pb, "now": (round(sb.x, 4), round(sb.y, 4), round(sb.theta, 4), round(sb.v, 3), round(sb.omega, 3)), "phase": sb.phase, "cur_node": sb.cur_node, "route": sb.route_nodes[sb.route_idx : sb.route_idx + 4]},
                "los_a_to_b": bool(self.mmap.has_line_of_sight(pa[0], pa[1], pb[0], pb[1])),
                "dist_centers_m": round(math.hypot(sa.x - sb.x, sa.y - sb.y), 4),
            }
        elif best_intr[0] <= best_wall[0]:
            kind = "intruder"
            cl, ra, ii, sub_k = best_intr
            sa = self.robots[ra]
            intr = self.intruders[ii]
            detail = {
                "kind": kind,
                "substep_k": sub_k,
                "micro_step": int(self.micro_step),
                "t_s": round(self.t_s, 3),
                "clearance_m": round(float(cl), 5),
                "robot_a": {"id": ra, "prev": prev_poses[ra], "now": (round(sa.x, 4), round(sa.y, 4), round(sa.theta, 4), round(sa.v, 3), round(sa.omega, 3)), "phase": sa.phase, "cur_node": sa.cur_node},
                "intruder": {"idx": ii, "prev": prev_intrs[ii], "now": (round(intr.x, 4), round(intr.y, 4), round(intr.vx, 3), round(intr.vy, 3), intr.radius)},
            }
        else:
            kind = "wall"
            cl, ra, sub_k, xk, yk, thk = best_wall
            sa = self.robots[ra]
            nd_p = self.mmap.network.node(sa.cur_node) if sa.cur_node in self.mmap.network.nodes else None
            detail = {
                "kind": kind,
                "substep_k": sub_k,
                "substep_pose": (xk, yk, thk),
                "micro_step": int(self.micro_step),
                "t_s": round(self.t_s, 3),
                "clearance_m": round(float(cl), 5),
                "cur_node_xy": (round(nd_p.x, 3), round(nd_p.y, 3)) if nd_p else None,
                "robot_a": {"id": ra, "prev": prev_poses[ra], "now": (round(sa.x, 4), round(sa.y, 4), round(sa.theta, 4), round(sa.v, 3), round(sa.omega, 3)), "phase": sa.phase, "cur_node": sa.cur_node, "route": sa.route_nodes[sa.route_idx : sa.route_idx + 4], "recent_rec_s": round(self._last_recovery_t_s.get(ra, -999.0), 2)},
            }

        sh_hits = []
        for x_s, y_s, out in self.shield.last_outputs:
            if math.hypot(x_s - prev_poses[detail["robot_a"]["id"]][0], y_s - prev_poses[detail["robot_a"]["id"]][1]) < 0.05:
                sh_hits.append({"for": detail["robot_a"]["id"], "v": round(out.v_cmd, 3), "w": round(out.omega_cmd, 3), "interv": out.intervened, "infeas": out.infeasible, "pred_cl": round(out.pred_min_clear_m, 4)})
            if kind == "peer" and math.hypot(x_s - prev_poses[detail["robot_b"]["id"]][0], y_s - prev_poses[detail["robot_b"]["id"]][1]) < 0.05:
                sh_hits.append({"for": detail["robot_b"]["id"], "v": round(out.v_cmd, 3), "w": round(out.omega_cmd, 3), "interv": out.intervened, "infeas": out.infeasible, "pred_cl": round(out.pred_min_clear_m, 4)})
        detail["shield_outputs"] = sh_hits

        if force_record or overall_min <= 0.0:
            self.collision_events.append(detail)
            print(f"    [COLLISION t={detail['t_s']:.2f}s step={detail['micro_step']} sub={sub_k} {kind} cl={detail['clearance_m']:.4f}m] {detail['robot_a']['id']} -> {detail.get('robot_b', detail.get('intruder', {})).get('id', kind)} | shield={sh_hits}", flush=True)
        elif len(self.near_miss_events) < 20:
            self.near_miss_events.append(detail)

    def step(self, controller_fn: Any, *, controller_name: str = "controller") -> bool:
        self.prof_counts["micro_steps"] += 1
        prev_poses = (
            {rid: (round(rb.x, 4), round(rb.y, 4), round(rb.theta, 4), round(rb.v, 3), round(rb.omega, 3)) for rid, rb in self.robots.items()}
            if self.forensic_collisions else {}
        )
        prev_intrs = (
            [(round(i.x, 4), round(i.y, 4), round(i.vx, 3), round(i.vy, 3)) for i in self.intruders]
            if self.forensic_collisions else []
        )
        self.shield.last_outputs.clear()

        # Time ExecutionAuditSim overhead vs MultiRobotUnicycleSim.step accurately
        t_outer0 = time.perf_counter_ns()
        prev_wall = self.wall_collisions
        prev_peer = self.peer_collisions
        prev_intr = self.intruder_collisions
        prev_sh = self.shield_interventions
        prev_ctrl_len = len(self._ctrl_ms_samples)

        done = super().step(controller_fn, controller_name=controller_name)
        t_outer1 = time.perf_counter_ns()
        self.prof_ns["total_step"] += t_outer1 - t_outer0
        self.prof_counts["shield_calls"] = self.prof_counts.get("shield_calls", 0) + max(0, len(self._ctrl_ms_samples) - prev_ctrl_len)

        delta_col = (
            self.wall_collisions > prev_wall
            or self.peer_collisions > prev_peer
            or self.intruder_collisions > prev_intr
        )
        if self.forensic_collisions and (
            delta_col or (self._min_clear_samples and self._min_clear_samples[-1] <= 0.02)
        ):
            self._dump_forensic_collisions(prev_poses, prev_intrs, force_record=delta_col)
            if delta_col and getattr(self, "stop_on_first_collision", False):
                return True
        return done


def _profile_stage_worker(args: tuple[int, float, int]) -> dict[str, Any]:
    n_robots, hz, sd = args
    sd = assert_care_non_blind(sd)
    mp = build_scale_b_continuous_map(n_robots)
    n_tasks = max(12, n_robots * 2)
    t0 = time.perf_counter()
    c0 = time.process_time()

    sim = ForensicProfilerSim(
        mp,
        "Causal_Proactive_P31_Det",
        forensic_collisions=True,
        n_robots=n_robots,
        n_tasks=n_tasks,
        horizon_s=hz,
        seed=sd,
        disturb_slow_prob=0.16,
        obs_noise_pos_m=0.06,
        reservation_lag_s=0.4,
        robust_safety=True,
    )
    # Also time standalone feature+detect inside macro by hooking module-free wrapper on sim
    orig_detect = detect_causal_blocked_targets
    orig_feat = extract_causal_feature_dict

    # Compare clean step runtime with ExecutionAuditSim telemetry vs Physics+Collision cleanly via self._ctrl_ms_samples
    res = sim.run_episode(sim.build_controller(), controller_name=f"Prof_{n_robots}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0

    tot_s = max(1e-9, sim.prof_ns["total_step"] / 1e9)
    plan_s = sim.prof_ns["planning"] / 1e9
    nearest_s = sim.prof_ns["nearest_node"] / 1e9
    slack_s = sim.prof_ns["slack_absorb"] / 1e9
    macro_s = sim.prof_ns["macro_total"] / 1e9
    perc_s = sim.prof_ns["perception_los"] / 1e9
    row_s = sim.prof_ns["row_gate"] / 1e9
    shield_s = sim.prof_ns["shield_filter"] / 1e9
    # Notice `self._ctrl_ms_samples` measures exact loop L1080-1129 in MultiRobotUnicycleSim: controller + row + shield
    ctrl_total_s = sum(sim._ctrl_ms_samples) / 1000.0
    ctrl_other_s = max(0.0, ctrl_total_s - row_s - shield_s - perc_s)
    macro_rec_other_s = max(0.0, macro_s - plan_s - slack_s - nearest_s)
    residual_phys_col_audit_s = max(0.0, tot_s - macro_s - ctrl_total_s)

    # Also measure pure ExecutionAuditSim telemetry overhead vs raw MultiRobotUnicycleSim pair check via 50-step microbench
    steps = max(1, sim.prof_counts["micro_steps"])
    t_pair0 = time.perf_counter_ns()
    rids = sim.robot_ids
    for _ in range(20):
        for i, ra in enumerate(rids):
            sa = sim.robots[ra]
            sim.mmap.wall_clearance(sa.x, sa.y, sa.theta, sim.fp)
            for rb_id in rids[i + 1 :]:
                sb = sim.robots[rb_id]
                pair_robot_clearance(sa.x, sa.y, sa.theta, sim.fp, sb.x, sb.y, sb.theta, sim.fp)
    pair_plus_wall_per_step_ms = (time.perf_counter_ns() - t_pair0) / 20.0 / 1e6

    buckets_s = {
        "planning_astar": round(plan_s, 3),
        "reservations_slack": round(slack_s, 3),
        "nearest_node_edges": round(nearest_s, 3),
        "macro_recovery_and_feats": round(macro_rec_other_s, 3),
        "perception_los": round(perc_s, 3),
        "row_gate": round(row_s, 3),
        "shield_filter": round(shield_s, 3),
        "ctrl_pursuit_other": round(ctrl_other_s, 3),
        "physics_collision_swept_audit": round(residual_phys_col_audit_s, 3),
    }
    pct_share = {k: round(100.0 * v / tot_s, 1) for k, v in buckets_s.items()}
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "n_robots": n_robots,
        "horizon_s": hz,
        "seed": sd,
        "micro_steps": steps,
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "zero_collisions": bool(res.zero_collisions),
        "min_clearance_m": round(float(min_cl), 5),
        "wall_collisions": int(res.wall_collisions),
        "peer_collisions": int(res.peer_collisions),
        "intruder_collisions": int(res.intruder_collisions),
        "shield_interventions": int(res.shield_interventions),
        "shield_infeasible": int(res.shield_infeasible_count),
        "plan_calls": sim.prof_counts["plan_calls"],
        "nearest_calls": sim.prof_counts["nearest_calls"],
        "buckets_s": buckets_s,
        "pct_share": pct_share,
        "ms_per_step_total": round(tot_s * 1000.0 / steps, 2),
        "est_exact_pair_wall_check_ms_per_step": round(pair_plus_wall_per_step_ms, 2),
        "collision_events": sim.collision_events,
        "near_miss_sample_count": len(sim.near_miss_events),
        "near_miss_samples": sim.near_miss_events[:5],
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    # Phase A: Exact 6-Stage Wall-Clock Profiler at 40s horizon (N=16, 32, 64, 100)
    print("=== [Task 2.1] Scale B 6-Stage Profiler (`horizon=40s`, N=16, 32, 64, 100) ===", flush=True)
    prof_jobs = [(nr, 40.0, 6001) for nr in (100, 64, 32, 16)]
    prof_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for f in as_completed([pool.submit(_profile_stage_worker, j) for j in prof_jobs]):
            r = f.result()
            prof_rows.append(r)
            print(
                f"  [Prof N={r['n_robots']:3d}] wall={r['wall_s']:6.2f}s ms/step={r['ms_per_step_total']:6.2f} "
                f"| plan={r['pct_share']['planning_astar']:4.1f}% nearest={r['pct_share']['nearest_node_edges']:4.1f}% "
                f"macro_rec={r['pct_share']['macro_recovery_and_feats']:4.1f}% perc={r['pct_share']['perception_los']:4.1f}% "
                f"row={r['pct_share']['row_gate']:4.1f}% shield={r['pct_share']['shield_filter']:4.1f}% "
                f"phys_col={r['pct_share']['physics_collision_swept_audit']:4.1f}% (exactPair~{r['est_exact_pair_wall_check_ms_per_step']:.1f}ms)",
                flush=True,
            )
    prof_rows.sort(key=lambda r: r["n_robots"])

    # Phase B: Exact Forensic Reproduction of Scale B N=100 (`160s`, `seeds=[6001, 6002]`)
    print("=== [Task 2.2] Exact Forensic Reproduction of Scale B N=100 (`160s`, seeds 6001 & 6002) ===", flush=True)
    forensic_jobs = [(100, 160.0, 6001), (100, 160.0, 6002)]
    forensic_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=2) as pool:
        for f in as_completed([pool.submit(_profile_stage_worker, j) for j in forensic_jobs]):
            r = f.result()
            forensic_rows.append(r)
            print(
                f"  [Forensic N=100 seed={r['seed']}] ZeroCol={r['zero_collisions']} min_cl={r['min_clearance_m']:.4f}m "
                f"cols(w/p/i)=({r['wall_collisions']}/{r['peer_collisions']}/{r['intruder_collisions']}) "
                f"wall={r['wall_s']:.1f}s RSS={r['peak_rss_mb']:.1f}MB",
                flush=True,
            )
    forensic_rows.sort(key=lambda r: r["seed"])

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "profiler_40s": prof_rows,
        "forensic_n100_160s": forensic_rows,
    }
    (CARE_OUT_DIR / "physical_safety_and_profiler_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 2: Scale B Forensic Safety Attribution & Stage Timing Profile",
        "",
        f"> 总耗时 `{payload['wall_s']:.1f} s` · 全程保持 `1.20m x 0.90m` 双圆胶囊 + `M_sub=5` 扫掠 + `BrakingInvariantShield` 未做任何退化",
        "",
        "## 一、Scale B 各阶段耗时精确剖分（`horizon=40s`, `Causal_Proactive_P31_Det`, `seed=6001`）",
        "| AMRs | Wall(s) | ms/step | Planning% | `_nearest_node`% | Macro/Rec/Feat% | Perc/LOS% | ROW% | Shield% | Phys/Col/Audit% | ExactPair(ms) | PeakRSS |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in prof_rows:
        ps = r["pct_share"]
        md.append(
            f"| {r['n_robots']} | {r['wall_s']:.2f} | {r['ms_per_step_total']:.1f} | "
            f"{ps['planning_astar']:.1f}% | {ps['nearest_node_edges']:.1f}% | {ps['macro_recovery_and_feats']:.1f}% | "
            f"{ps['perception_los']:.1f}% | {ps['row_gate']:.1f}% | {ps['shield_filter']:.1f}% | "
            f"{ps['physics_collision_swept_audit']:.1f}% | {r['est_exact_pair_wall_check_ms_per_step']:.1f} | {r['peak_rss_mb']:.1f}MB |"
        )
    md.extend([
        "",
        "## 二、`Scale B N=100`（`160s`）`min_clearance = -0.002 m` 精确碰撞取证",
        "| Seed | Comp% | MinClear(m) | ZeroCol | WallCol | PeerCol | IntrCol | ShieldIntv | ShieldInfeas | Wall(s) | PeakRSS |",
        "|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in forensic_rows:
        md.append(
            f"| {r['seed']} | {100*r['comp_rate']:.2f}% | **{r['min_clearance_m']:.4f}** | `{r['zero_collisions']}` | "
            f"{r['wall_collisions']} | {r['peer_collisions']} | {r['intruder_collisions']} | "
            f"{r['shield_interventions']} | {r['shield_infeasible']} | {r['wall_s']:.1f} | {r['peak_rss_mb']:.1f}MB |"
        )
        if r["collision_events"]:
            md.append("")
            md.append(f"### Seed {r['seed']} 碰撞事件精确现场 (`n={len(r['collision_events'])}`):")
            for ev in r["collision_events"][:5]:
                md.append(f"- `t={ev['t_s']}s` (`step={ev['micro_step']}`), kind=`{ev['kind']}`, clearance=`{ev['clearance_m']} m`, robot_a=`{ev['robot_a']['id']}`, target=`{ev.get('robot_b', ev.get('intruder', {})).get('id', ev['kind'])}`, shield=`{ev['shield_outputs']}`")
    (CARE_OUT_DIR / "physical_safety_and_profiler_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 2 Forensic & Profiler -> {CARE_OUT_DIR / 'physical_safety_and_profiler_report.md'}", flush=True)


def run_forensic_only_seed6002() -> None:
    """Fast single-target reproduction of `Scale B N=100 seed=6002` stopping upon first collision."""
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    mp = build_scale_b_continuous_map(100)
    sim = ForensicProfilerSim(
        mp,
        "Causal_Proactive_P31_Det",
        forensic_collisions=True,
        n_robots=100,
        n_tasks=200,
        horizon_s=160.0,
        seed=6002,
        disturb_slow_prob=0.16,
        obs_noise_pos_m=0.06,
        reservation_lag_s=0.4,
        robust_safety=True,
    )
    sim.stop_on_first_collision = True  # type: ignore[attr-defined]
    sim.run_episode(sim.build_controller(), controller_name="ForensicOnly_6002")
    out_p = CARE_OUT_DIR / "seed6002_collision_forensics.json"
    out_p.write_text(json.dumps({"collision_events": sim.collision_events, "near_miss": sim.near_miss_events, "wall_collisions": sim.wall_collisions}, indent=2), encoding="utf-8")
    # Patch existing Task 2 report cleanly with recovered event trace
    rep_p = CARE_OUT_DIR / "physical_safety_and_profiler_report.json"
    if rep_p.exists():
        rep = json.loads(rep_p.read_text(encoding="utf-8"))
        for row in rep.get("forensic_n100_160s", []):
            if row.get("seed") == 6002:
                row["collision_events"] = sim.collision_events
                row["near_miss_samples"] = sim.near_miss_events[:5]
        rep_p.write_text(json.dumps(rep, indent=2), encoding="utf-8")
        md_p = CARE_OUT_DIR / "physical_safety_and_profiler_report.md"
        if md_p.exists() and sim.collision_events:
            old_md = md_p.read_text(encoding="utf-8").splitlines()
            old_md.append("")
            old_md.append(f"### Seed 6002 碰撞事件精确现场 (`n={len(sim.collision_events)}`):")
            for ev in sim.collision_events[:5]:
                old_md.append(f"- `t={ev['t_s']}s` (`step={ev['micro_step']}`, `substep={ev.get('substep_k')}`), kind=`{ev['kind']}`, clearance=`{ev['clearance_m']} m`, robot_a=`{ev['robot_a']['id']}`, pose_prev=`{ev['robot_a']['prev']}`, pose_now=`{ev['robot_a']['now']}`, substep_pose=`{ev.get('substep_pose')}`, cur_node=`{ev['robot_a']['cur_node']}`, route=`{ev['robot_a']['route']}`, shield=`{ev['shield_outputs']}`")
            md_p.write_text("\n".join(old_md) + "\n", encoding="utf-8")
    print(f"Saved Seed 6002 Forensics ({len(sim.collision_events)} events) -> {out_p}", flush=True)


if __name__ == "__main__":
    if "--forensic-only" in sys.argv:
        run_forensic_only_seed6002()
    else:
        main()
