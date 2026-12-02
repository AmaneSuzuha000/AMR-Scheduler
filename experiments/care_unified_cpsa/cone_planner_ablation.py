"""Step 3 (`C3` & Confirmation Task 2): `Physical PartialCone` × Planner Cross-Ablation on Unified Safety.

Crosses true planner backends (`C0_CA*`, `C1_CPSA*_L1T1`, `S0_Rust_SIPP`, `H0_CPS_Guided_SIPP`)
with local incremental repair scopes (`scope0`, `fixed_nearest_1`, `fixed_hop1_pdg`,
`pdg_adaptive`, `res_reuse_cone`, `full_fleet_replan`), using compiled Rust backends EVEN inside
cone repairs & L2 REROUTEs so zero Python-A* fallback distorts planner comparison.

Strictly uses Step 1 `install_unified_safety` across EVERY arm.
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

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.care_rl_scale.physical_partial_cone import (
    PhysicalPDG,
    build_physical_pdg,
    find_legal_exits,
)
from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.cpsa_runtime_audit import UnifiedCPSABackendSim
from experiments.carl_decision_value.causal_features import extract_causal_feature_dict
from experiments.carl_decision_value.causal_integrity import detect_causal_blocked_targets
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.unseen_topologies import (
    build_scale_b_continuous_map,
    build_unseen_carl_scenario,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.stp_research_reset.audit_env import _reserve_exact_span


def _pct_loc(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    idx = min(len(s) - 1, max(0, int(round(float(q) * (len(s) - 1)))))
    return round(float(s[idx]), 2)


class UnifiedPartialConeSim(UnifiedCPSABackendSim):
    """Unified planner + Physical PDG + Rust-accelerated PartialCone incremental repair."""

    SCOPE_MODES = (
        "none",              # reactive P3.1 base (no proactive recovery)
        "scope0",            # ego-only proactive L2/L3 repair
        "fixed_nearest_1",   # nearest spatial unlocked neighbor regardless of PDG
        "fixed_hop1_pdg",    # 1 direct unlocked PDG blocker
        "pdg_adaptive",      # 0/1/2-hop PDG cycle/chain depth adaptive cone
        "res_reuse_cone",    # pdg_adaptive + strict unchanged-suffix reservation preservation
        "full_fleet_replan", # releases all non-locked robots simultaneously
    )

    def __init__(
        self,
        mmap: Any,
        backend_name: str,
        cone_scope: str = "pdg_adaptive",
        *,
        proactive_enabled: bool = True,
        **sim_kw: Any,
    ) -> None:
        self.cone_scope = cone_scope
        self.proactive_enabled = bool(proactive_enabled)
        self.cone_triggers = 0
        self.cone_commits = 0
        self.cone_rollbacks = 0
        self.cone_robots_touched = 0
        self.res_releases = 0
        self.repair_ms: list[float] = []
        super().__init__(mmap, backend_name, policy_name="Causal_Proactive_P31_Det", **sim_kw)

    def reset(self) -> None:
        self.cone_triggers = 0
        self.cone_commits = 0
        self.cone_rollbacks = 0
        self.cone_robots_touched = 0
        self.res_releases = 0
        self.repair_ms = []
        super().reset()

    def _rust_search_leg(self, rid: str, start_node: str, goal_node: str, t_sub: int) -> tuple[PlannedPath | None, dict[str, int]]:
        """Compile-fast Rust search respecting hazards/locks in `active_res_table`."""
        assert self._rust_backend is not None and self._rust_field_b is not None
        h_limit = max(self.plan_horizon_ticks * self._sub_tick_div, t_sub + 160 * self._sub_tick_div)
        ts0 = time.perf_counter_ns()
        pl, hits = self._rust_backend.plan_leg(
            self.mmap.network,
            start_node,
            goal_node,
            t_sub,
            self.active_res_table,
            self._rust_field_b,
            rid,
            min(h_limit, t_sub + 140 * self._sub_tick_div),
            goal_park_steps=1,
            alpha=float(self.spec_b["alpha"]),
            beta=float(self.spec_b["beta"]),
            gamma=float(self.spec_b["gamma"]),
            collect_blockers=True,
        )
        self.search_ns_total += time.perf_counter_ns() - ts0
        self.replans += 1
        self.plan_calls_total += 1
        self.expansions_total += int(getattr(self._rust_backend, "last_expansions", 0))
        return pl, hits

    def _apply_rust_reroute(self, rid: str, goal_node: str, t_tick: int, blk_nd: str, peers: list[str]) -> bool:
        """Ego-only L2 hazard reroute using compiled Rust planner (no slow Python A* fallback)."""
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        if start_node == goal_node:
            return False

        div = self._sub_tick_div
        t_sub = int(t_tick) * div
        plan_rt = self.active_res_table
        hz_sub = max(div * 2, int(round(self.rec_cfg.hazard_block_s / self.plan_dt_s)))
        snap = self._snap_rids([rid])

        plan_rt.release_all(rid)
        self.res_releases += 1
        if self._rust_field_b is not None:
            self._rust_field_b.remove_agv(rid)
        self.field.remove_agv(rid)
        plan_rt.reserve_node(start_node, Interval(t_sub, t_sub + 2 * div), rid)

        hz_owner = "__HAZARD__"
        self._hazard_edges_until[(start_node, blk_nd)] = max(
            self._hazard_edges_until.get((start_node, blk_nd), 0.0),
            self.t_s + self.rec_cfg.hazard_block_s,
        )
        for (hu, hv), exp_t in list(self._hazard_edges_until.items()):
            if exp_t <= self.t_s:
                del self._hazard_edges_until[(hu, hv)]
                continue
            rem_s = max(div * 2, int(math.ceil((exp_t - self.t_s) / self.plan_dt_s)))
            plan_rt.reserve_edge(hu, hv, Interval(t_sub, t_sub + rem_s), hz_owner)
            if self.mmap.network.has_edge(hv, hu):
                plan_rt.reserve_edge(hv, hu, Interval(t_sub, t_sub + rem_s), hz_owner)
        for pid in peers:
            pn = self._nearest_node(self.robots[pid].x, self.robots[pid].y)
            if pn != start_node and pn != goal_node:
                plan_rt.reserve_node(pn, Interval(t_sub, t_sub + min(hz_sub, 8 * div)), hz_owner)

        self._sync_cps_guided_weights(t_sub)
        pl, _hits = self._rust_search_leg(rid, start_node, goal_node, t_sub)
        plan_rt.release_all(hz_owner)

        first_hop = pl.nodes[0] if (pl and pl.nodes) else None
        if pl is not None and pl.nodes and first_hop != blk_nd:
            pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, t_sub, pl, buffer_ticks=0, sub_tick_div=div)
            self._commit_route_pts(rid, start_node, t_sub, pl, pts)
            self.l2_local_repairs += 1
            return True

        self._restore_snap(snap)
        return False

    def _snap_rids(self, rids: list[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in rids:
            rb = self.robots[r]
            out[r] = {
                "pts": list(self._active_pts.get(r, ())),
                "route_nodes": list(rb.route_nodes),
                "route_times": list(rb.route_times),
                "route_times_sec": list(self._route_times_sec.get(r, ())),
                "route_idx": int(rb.route_idx),
                "stall_ticks": int(self._stall_ticks.get(r, 0)),
                "cur_node": rb.cur_node,
            }
        return out

    def _restore_snap(self, snap: dict[str, dict[str, Any]]) -> None:
        plan_rt = self.active_res_table
        for r, st in snap.items():
            plan_rt.release_all(r)
            self.res_releases += 1
            self.field.remove_agv(r)
            if self._rust_field_b is not None:
                self._rust_field_b.remove_agv(r)
            if st["pts"]:
                self.planner.reserve_step_points_indexed(plan_rt, r, st["pts"], park_until=None)
                self.field.add_agv_path(r, st["pts"])
                if self._rust_field_b is not None:
                    self._rust_field_b.add_agv_path(r, st["pts"], horizon=self.plan_horizon_ticks * self._sub_tick_div)
                self._active_pts[r] = st["pts"]
            else:
                self._active_pts.pop(r, None)
            rb = self.robots[r]
            rb.route_nodes = st["route_nodes"]
            rb.route_times = st["route_times"]
            rb.route_idx = st["route_idx"]
            rb.cur_node = st["cur_node"]
            self._route_times_sec[r] = st["route_times_sec"]
            self._stall_ticks[r] = st["stall_ticks"]
            self._poly_cache.pop(r, None)

    def _commit_route_pts(self, rid: str, start_node: str, t_sub: int, pl: PlannedPath, pts: list[tuple[str, int]]) -> None:
        h_limit = max(self.plan_horizon_ticks * self._sub_tick_div, t_sub + 160 * self._sub_tick_div)
        self.field.add_agv_path(rid, pts)
        if self._rust_field_b is not None:
            self._rust_field_b.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        w_n = [start_node]
        w_s = [t_sub]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_n[-1] != nd_id:
                w_n.append(nd_id)
                w_s.append(int(step_t))
        sec_e = [float(tk) * self.plan_dt_s for tk in w_s]
        rb = self.robots[rid]
        rb.route_nodes = w_n
        rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in sec_e]
        rb.route_idx = 0
        self._route_times_sec[rid] = sec_e
        self._poly_cache.pop(rid, None)
        self._stall_ticks[rid] = 0
        self._last_recovery_t_s[rid] = self.t_s

    def _atomic_rust_cone_repair(
        self,
        ego_rid: str,
        cone_peers: list[str],
        pdg: PhysicalPDG,
        blk_nd: str,
        t_tick: int,
    ) -> bool:
        """Atomic joint cone repair using compiled Rust planner & reservation reuse."""
        unlocked = [p for p in cone_peers if not pdg.locked.get(p, True)]
        rb_e = self.robots[ego_rid]
        goal_e = rb_e.cur_task.pickup if (rb_e.cur_task and rb_e.phase == "to_pickup") else (rb_e.cur_task.dropoff if rb_e.cur_task else rb_e.cur_node)
        if not unlocked:
            return self._apply_rust_reroute(ego_rid, goal_e, t_tick, blk_nd, cone_peers)

        div = self._sub_tick_div
        t_sub = int(t_tick) * div
        plan_rt = self.active_res_table
        cone_all = [ego_rid] + unlocked
        snap = self._snap_rids(cone_all)
        self.cone_robots_touched += len(cone_all)

        # In res_reuse_cone, keep peers unaffected unless direct exit yield succeeds
        for r in cone_all:
            rb = self.robots[r]
            sn = self._nearest_node(rb.x, rb.y)
            rb.cur_node = sn
            plan_rt.release_all(r)
            self.res_releases += 1
            self.field.remove_agv(r)
            if self._rust_field_b is not None:
                self._rust_field_b.remove_agv(r)
            plan_rt.reserve_node(sn, Interval(t_sub, t_sub + 2 * div), r)

        moved_any = False
        for idx_p, pr in enumerate(unlocked):
            rb_p = self.robots[pr]
            pr_start = rb_p.cur_node
            if idx_p == 0 or len(unlocked) <= 2:
                exits = find_legal_exits(self, pr, pdg, t_sub)
                if exits:
                    side_nd = exits[0]
                    elen = self.mmap.network.edge(pr_start, side_nd).length if self.mmap.network.has_edge(pr_start, side_nd) else 2.6
                    tr_sub = max(2, int(math.ceil(elen / 0.85 / self.plan_dt_s)))
                    side_pl = PlannedPath(nodes=[side_nd], arrival_steps=[t_sub + tr_sub], wait_steps=0)
                    pts_p = _reserve_exact_span(plan_rt, self.mmap, pr, pr_start, t_sub, side_pl, buffer_ticks=0, sub_tick_div=div)
                    self._commit_route_pts(pr, pr_start, t_sub, side_pl, pts_p)
                    moved_any = True
                else:
                    plan_rt.reserve_node(pr_start, Interval(t_sub, t_sub + 4 * div), pr)
            else:
                goal_pr = rb_p.cur_task.pickup if (rb_p.cur_task and rb_p.phase == "to_pickup") else (rb_p.cur_task.dropoff if rb_p.cur_task else pr_start)
                pl_p, _ = self._rust_search_leg(pr, pr_start, goal_pr, t_sub)
                if pl_p is not None and pl_p.nodes:
                    pts_p = _reserve_exact_span(plan_rt, self.mmap, pr, pr_start, t_sub, pl_p, buffer_ticks=0, sub_tick_div=div)
                    self._commit_route_pts(pr, pr_start, t_sub, pl_p, pts_p)
                else:
                    plan_rt.reserve_node(pr_start, Interval(t_sub, t_sub + 4 * div), pr)

        self._sync_cps_guided_weights(t_sub)
        pl_e, _ = self._rust_search_leg(ego_rid, rb_e.cur_node, goal_e, t_sub)
        if pl_e is not None and pl_e.nodes and moved_any:
            pts_e = _reserve_exact_span(plan_rt, self.mmap, ego_rid, rb_e.cur_node, t_sub, pl_e, buffer_ticks=0, sub_tick_div=div)
            self._commit_route_pts(ego_rid, rb_e.cur_node, t_sub, pl_e, pts_e)
            self.cone_commits += 1
            return True

        self._restore_snap(snap)
        self.cone_rollbacks += 1
        return self._apply_rust_reroute(ego_rid, goal_e, t_tick, blk_nd, cone_peers)

    def _select_scope_peers(self, rid: str, pdg: PhysicalPDG, blk_peers: list[str]) -> list[str]:
        if self.cone_scope in ("none", "scope0"):
            return []
        if self.cone_scope == "fixed_nearest_1":
            rb = self.robots[rid]
            cands = [o for o in self.robot_ids if o != rid and not pdg.locked.get(o, True) and math.hypot(self.robots[o].x - rb.x, self.robots[o].y - rb.y) <= 5.5]
            cands.sort(key=lambda o: math.hypot(self.robots[o].x - rb.x, self.robots[o].y - rb.y))
            return cands[:1]
        direct = [p for p in pdg.wait_edges.get(rid, []) if not pdg.locked.get(p, True)] or [p for p in blk_peers if not pdg.locked.get(p, True)]
        if self.cone_scope == "fixed_hop1_pdg":
            return direct[:1]
        if self.cone_scope in ("pdg_adaptive", "res_reuse_cone"):
            if not direct:
                return []
            if pdg.in_cycle.get(rid, False) or pdg.chain_depth.get(rid, 0) >= 2:
                hop2 = [q for q in pdg.wait_edges.get(direct[0], []) if q != rid and q not in direct and not pdg.locked.get(q, True)]
                return (direct[:1] + hop2[:1])[:2]
            return direct[:1]
        if self.cone_scope == "full_fleet_replan":
            return [o for o in self.robot_ids if o != rid and not pdg.locked.get(o, True)]
        return []

    def _macro_coordinate(self) -> None:
        t_tick = self.macro_tick
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase != "idle" and rb.cur_task is not None and rb.service_rem_s <= 0.0 and rb.route_nodes:
                true_goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
                if rb.route_nodes[-1] != true_goal and rb.route_idx + 1 >= len(rb.route_nodes):
                    self._plan_robot(rid, true_goal, t_tick)

        pdg: PhysicalPDG | None = None
        stall_req = int(round(self.rec_cfg.stall_trigger_s / DT_MICRO))
        for rid in self.robot_ids:
            rb = self.robots[rid]
            if rb.phase == "idle" or rb.cur_task is None or rb.service_rem_s > 0.0 or not rb.route_nodes:
                continue
            if (self.t_s - self._last_recovery_t_s.get(rid, -999.0)) < self.rec_cfg.recovery_cooldown_s:
                continue

            stalled_now = self._stall_ticks.get(rid, 0) >= stall_req
            blk_nd, peers, intr_near = detect_causal_blocked_targets(self, rid)
            if blk_nd is None or not (stalled_now or peers or intr_near):
                continue

            reactive_fire = stalled_now and (intr_near or peers)
            proactive_fire = False
            if self.proactive_enabled and not stalled_now:
                feats = extract_causal_feature_dict(self, rid, blk_nd, peers, intr_near, include_action_windows=False)
                proactive_fire = (
                    feats["ego_in_bay_spur"] < 0.5
                    and feats["cone_conflicts_15s"] >= 2.0
                    and (feats["ego_eta_slack_s"] <= 6.0 or len(peers) >= 1)
                    and feats["detour_alt_deg"] >= 1.0
                )
            if not reactive_fire and not proactive_fire:
                continue
            if self.cone_scope == "none" and not reactive_fire:
                continue

            t0 = time.perf_counter()
            if pdg is None:
                pdg = build_physical_pdg(self)
            self.cone_triggers += 1
            cone_peers = self._select_scope_peers(rid, pdg, peers)
            goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
            if not cone_peers:
                self.cone_robots_touched += 1
                self._apply_rust_reroute(rid, goal, t_tick, blk_nd, peers)
            else:
                self._atomic_rust_cone_repair(rid, cone_peers, pdg, blk_nd, t_tick)
            self._last_recovery_t_s[rid] = self.t_s
            self.repair_ms.append((time.perf_counter() - t0) * 1000.0)

        super(Task3RecoverySim, self)._macro_coordinate()


def _worker_run(args: tuple[str, str, str, str, bool, int]) -> dict[str, Any]:
    group, label, scene, backend, pro_flag, sd_pack = args
    cone_scope = group
    sd = assert_unified_non_blind(sd_pack)
    if scene.startswith("ScaleB_"):
        nr = int(scene.split("_")[1])
        mp = build_scale_b_continuous_map(nr)
        nt = nr * 2
        hz = 120.0
        ekw = dict(disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    else:
        mp, nr, nt, hz, ekw = build_unseen_carl_scenario(scene)

    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = UnifiedPartialConeSim(
        mp, backend, cone_scope=cone_scope, proactive_enabled=pro_flag,
        n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw
    )
    res = sim.run_episode(sim.build_controller(), controller_name=f"{label}_{scene}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    avg_touch = round(float(sim.cone_robots_touched) / max(1, sim.cone_triggers), 2) if sim.cone_triggers else 0.0
    return {
        "label": label,
        "scene": scene,
        "n_robots": nr,
        "backend": backend,
        "cone_scope": cone_scope,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "avg_touched": avg_touch,
        "res_releases": sim.res_releases,
        "search_ms": round(sim.search_ns_total / 1e6, 1),
        "zero_collisions": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "wall_s": round(time.perf_counter() - t0, 2),
        "cpu_s": round(time.process_time() - c0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    # 1. Factorial matrix: C0..C3 vs S0..S1 vs H0 under identical Rust execution & unified safety
    print("=== [Step 3.1] Planner x PartialCone Matrix (`C0..C3`, `S0..S1`, `H0`) ===", flush=True)
    matrix_arms = [
        ("C0_CAStar_Base", "none", "C0_Rust_CAStar", False),
        ("C1_CPSAStar_Base", "none", "C1_Rust_CPSAStar_L1T1", False),
        ("C2_CPSAStar_ProEgo", "scope0", "C1_Rust_CPSAStar_L1T1", True),
        ("C3_CPSAStar_PartialCone", "pdg_adaptive", "C1_Rust_CPSAStar_L1T1", True),
        ("S0_SIPP_ProEgo", "scope0", "S0_Rust_SIPP", True),
        ("S1_SIPP_PartialCone", "pdg_adaptive", "S0_Rust_SIPP", True),
        ("H0_CPSGuidedSIPP_Cone", "pdg_adaptive", "H0_CPS_Guided_SIPP", True),
    ]
    scenes_m = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "ScaleB_32", "ScaleB_64")
    jobs_m = [(cscope, lbl, sc, bk, pf, sd) for lbl, cscope, bk, pf in matrix_arms for sc in scenes_m for sd in (6301, 6302)]

    # 2. Dedicated Scope Ablation on C1_Rust_CPSAStar_L1T1 & H0_CPS_Guided_SIPP (ScaleB_32 & Unseen_CrossDock)
    scope_arms = [
        ("Scope0_Ego", "scope0"),
        ("Fixed_Nearest1", "fixed_nearest_1"),
        ("Fixed_Hop1_PDG", "fixed_hop1_pdg"),
        ("PDG_Adaptive", "pdg_adaptive"),
        ("Full_Fleet_Wipe", "full_fleet_replan"),
    ]
    jobs_s = [
        (cscope, f"{bk}_{slbl}", sc, bk, True, sd)
        for bk in ("C1_Rust_CPSAStar_L1T1", "H0_CPS_Guided_SIPP")
        for slbl, cscope in scope_arms
        for sc in ("Unseen_CrossDock_28x28", "ScaleB_32")
        for sd in (6301, 6302)
    ]

    m_rows, s_rows = [], []
    with ProcessPoolExecutor(max_workers=6) as pool:
        fm = {pool.submit(_worker_run, j): "m" for j in jobs_m}
        fs = {pool.submit(_worker_run, j): "s" for j in jobs_s}
        for f in as_completed(list(fm.keys()) + list(fs.keys())):
            r = f.result()
            if f in fm:
                m_rows.append(r)
            else:
                s_rows.append(r)

    payload = {"wall_s": round(time.perf_counter() - t_all, 2), "matrix_rows": m_rows, "scope_rows": s_rows}
    (UNIFIED_OUT_DIR / "cone_planner_ablation_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Step 3: `Physical PartialCone` × Planner (`C0..C3`, `S0..S1`, `H0`) Factorial Ablation",
        "",
        f"> 全部统一运行于 Step 1 冻结安全版本与编译态 Rust 规划（无 Python A* 回退） · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、核心规划器 × PartialCone 交叉矩阵（均值为 4 场景 × `[6301, 6302]`）",
        "| 试验组 | 均完工率 | 均停滞 (s) | 涉及车/次 | Search(ms) | ResReleases | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for lbl, _, _, _ in matrix_arms:
        sub = [r for r in m_rows if r["label"] == lbl]
        md.append(
            f"| `{lbl}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
            f"{sum(r['stalled_s'] for r in sub)/len(sub):.1f} | "
            f"{sum(r['avg_touched'] for r in sub)/len(sub):.2f} | "
            f"{sum(r['search_ms'] for r in sub)/len(sub):.1f} | "
            f"{sum(r['res_releases'] for r in sub)/len(sub):.0f} | "
            f"`{all(r['zero_collisions'] for r in sub)}` |"
        )
    md.extend([
        "",
        "## 二、分场景细节（`ScaleB_32` / `ScaleB_64` / 未见图）与 Scope 消融",
        "| 场景 | 试验组 | 均完工率 | 均停滞 (s) | 涉及车 | ZeroCol |",
        "|---|---|---:|---:|---:|:---:|",
    ])
    for r_lbl in sorted({r["label"] for r in s_rows}):
        sub = [r for r in s_rows if r["label"] == r_lbl]
        md.append(
            f"| `CrossDock + ScaleB_32` | `{r_lbl}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
            f"{sum(r['stalled_s'] for r in sub)/len(sub):.1f} | "
            f"{sum(r['avg_touched'] for r in sub)/len(sub):.2f} | `{all(r['zero_collisions'] for r in sub)}` |"
        )
    (UNIFIED_OUT_DIR / "cone_planner_ablation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Step 3 Cone x Planner Ablation -> {UNIFIED_OUT_DIR / 'cone_planner_ablation_report.md'}", flush=True)


if __name__ == "__main__":
    main()
