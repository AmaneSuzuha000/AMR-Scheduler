"""WP1 (`CPSA Physical Adaptation`): Fair `CPS-A* PhysAdapt` Ladder (`B0–B5`) & Causal Gain Decomposition.

Evaluates on strictly non-blind DEV benchmarks (`seeds 6301–6304` across 4 continuous topologies
and `6001–6002` discrete MAPF; blind seeds `8001–8010` are strictly asserted untouched):
  - `B0_CPSA_Default4500`: Legacy `C1_CPSAStar_L1T1` (`mode=0, L=1, T=1, max_exp=4500, dt=0.2s`).
  - `B1a_CPSA_Budget30k`: Same `mode=0` CPS-A*, raising `max_expansions=30000` (expansion starvation delta).
  - `B1b_CPSA_PhysAdapt_Sync`: Fair `mode=0` (`L=2, T=2, max_exp=30000`, extended delay retries `0..8s`).
  - `B1c_CPSA_Macro1s_Adapt`: `CPS-A*` (`mode=0, L=2, T=2`) at native 1.0s coarse grid lifted onto continuous shield.
  - `B2_CPSA_ExecAware`: `B1b` + persistence-filtered `ExecDensityField` injected via `set_traffic_weights_indexed`.
  - `B3_Orig_SIPP_PhysAdapt`: `S0_Orig_SIPP` (`mode=1`, interval compression delta).
  - `B4a_TV_SIPP_Pareto`: Frozen `H3` (`mode=2`, TV cumulative integral + wait-aware Pareto).
  - `B4b_EA_CPSIPP_Filtered`: Frozen `H4b_FilteredExec`.
  - `B4c_EA_CPSIPP_NoCone`: Frozen `H4b_NoCone`.
  - `B5_LazyCPBS_ContSIPP`: Lazy Continuous-Time Priority-Based Search (`arXiv:2611.30874` spirit) over SIPP.
"""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import os
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
from experiments.carl_decision_value.causal_integrity import _paired_stats
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_a_warehouse_80x60
from experiments.cpsa_adaptive_traffic import assert_adaptive_non_blind, get_peak_rss_mb
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.cpsa_physical_adaptation import WP_OUT_DIR, WP_RESULTS_DIR
from experiments.ea_cpsipp_closure.ea_cpsipp_attribution import CLOSURE_MECHS, ClosureAttrSim
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.stp_research_reset.audit_env import _reserve_exact_span
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, build_official_trc_map, generate_lifelong_requests
from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade


WP1_SPECS: dict[str, dict[str, Any]] = {
    "B0_CPSA_Default4500": {**CLOSURE_MECHS["C1_CPSAStar_L1T1"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B1a_CPSA_Budget12k": {**CLOSURE_MECHS["C1_CPSAStar_L1T1"], "max_exp": 12000, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B1b_CPSA_PhysAdapt_Sync": {"mode": 0, "L": 2, "T": 2, "beta": 0.5, "gamma": 4.0, "gamma_exec": 0.0, "tv": False, "exec": False, "filtered_exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True, "exact_wait": False, "max_exp": 12000, "delay_mults": (0, 2, 4, 6), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B1c_CPSA_Macro1s_Adapt": {"mode": 0, "L": 2, "T": 2, "beta": 0.5, "gamma": 4.0, "gamma_exec": 0.0, "tv": False, "exec": False, "filtered_exec": False, "k": 1, "pareto": 1, "static_ltm": False, "cone": True, "exact_wait": False, "max_exp": 10000, "delay_mults": (0, 1, 2, 4, 6), "weight_exec": False, "macro_1s": True, "lazy_cpbs": False},
    "B2_CPSA_ExecAware": {"mode": 0, "L": 2, "T": 2, "beta": 0.5, "gamma": 4.0, "gamma_exec": 1.6, "tv": False, "exec": True, "filtered_exec": True, "k": 1, "pareto": 1, "static_ltm": False, "cone": True, "exact_wait": False, "max_exp": 12000, "delay_mults": (0, 2, 4, 6), "weight_exec": True, "macro_1s": False, "lazy_cpbs": False},
    "B3_Orig_SIPP_PhysAdapt": {**CLOSURE_MECHS["S0_Orig_SIPP"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B4a_TV_SIPP_Pareto": {**CLOSURE_MECHS["H3_TV_SIPP_Pareto"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B4b_EA_CPSIPP_Filtered": {**CLOSURE_MECHS["H4b_FilteredExec"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B4c_EA_CPSIPP_NoCone": {**CLOSURE_MECHS["H4b_NoCone"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": False},
    "B5_LazyCPBS_ContSIPP": {**CLOSURE_MECHS["S0_Orig_SIPP"], "max_exp": 4500, "delay_mults": (0, 2, 4), "weight_exec": False, "macro_1s": False, "lazy_cpbs": True},
}


class WP1LadderSim(ClosureAttrSim):
    """Instrumented DEV simulator isolating `CPS-A*` adaptation, macro-sync, exec-weights & Lazy-CPBS."""

    def __init__(self, mp: Any, arm_name: str, spec: UncertaintySpec, exo: Any, **kw: Any) -> None:
        wspec = dict(WP1_SPECS[arm_name])
        # Map cleanly onto known parent ClosureAttrSim key before overriding mspec
        base_map = "H4b_FilteredExec" if wspec["cone"] else "H4b_NoCone"
        super().__init__(mp, base_map, spec, exo, max_expansions=int(wspec["max_exp"]), **kw)
        self.wp1_arm = arm_name
        self.wspec = wspec
        self.mspec = dict(wspec)
        self.max_expansions_b = int(wspec["max_exp"])
        self.anytime_cut_calls = 0
        self.macro_ctx: RustAdaptiveContext | None = None
        if self.wspec["macro_1s"]:
            self._init_macro_ctx()

    def _init_macro_ctx(self) -> None:
        h_macro = int(self.plan_horizon_ticks) + 80
        self.macro_ctx = RustAdaptiveContext(
            self.mmap.network,
            max_speed=0.85,
            dt=float(self.mmap.macro_step_s),
            spatial_radius_l=int(self.mspec["L"]),
            temporal_radius_t=int(self.mspec["T"]),
            slot_delta=1,
            max_horizon=h_macro,
        )

    def reset(self) -> None:
        super().reset()
        self.anytime_cut_calls = 0
        if hasattr(self, "wspec") and self.wspec["macro_1s"]:
            self._init_macro_ctx()

    def _sync_exec_and_static_weights(self, t_sub: int) -> None:
        assert self._atc_ctx is not None
        super()._sync_exec_and_static_weights(t_sub)
        if self.wspec.get("weight_exec"):
            # Map persistence-filtered stall (>=6 micro ticks) + intruder pressure directly onto mode=0 edge weights
            node_pressure: dict[str, float] = {}
            for r_id in self.robot_ids:
                rb = self.robots[r_id]
                if rb.phase != "idle" and rb.service_rem_s <= 0.0 and self._stall_ticks.get(r_id, 0) >= 6:
                    nd_id = rb.cur_node or self._nearest_node(rb.x, rb.y)
                    node_pressure[nd_id] = node_pressure.get(nd_id, 0.0) + 1.2
            for intr in self.intruders:
                ind = self._nearest_node(intr.x, intr.y)
                node_pressure[ind] = node_pressure.get(ind, 0.0) + 2.5
            w_list: list[tuple[str, str, int]] = []
            for u, v in self.mmap.network.edges:
                ep = node_pressure.get(v, 0.0) + 0.35 * self._atc_ctx.slot_phi(v, t_sub + 4)
                if ep > 0.15:
                    w_list.append((u, v, min(48, int(round(8.0 * float(self.mspec.get("gamma_exec", 1.5)) * ep)))))
            self._atc_ctx.set_traffic_weights_indexed(w_list, cutoff_step=t_sub + 24)

    def _sync_macro_reservations(self, exclude_rid: str, div: int) -> None:
        assert self.macro_ctx is not None
        h_m = int(self.plan_horizon_ticks) + 60
        for aid in self.robot_ids:
            self.macro_ctx.release_agv(aid)
        self.macro_ctx.release_agv("__LOCKED__")
        for aid, pts in self._active_pts.items():
            if aid == exclude_rid or not pts:
                continue
            m_pts: list[tuple[str, int]] = []
            seen: set[tuple[str, int]] = set()
            for nd, tk in pts:
                mt = max(0, int(tk) // div)
                mt2 = max(0, (int(tk) + div - 1) // div)
                for mtk in (mt, mt2):
                    if mtk < h_macro_limit(h_m) and (nd, mtk) not in seen:
                        seen.add((nd, mtk))
                        m_pts.append((nd, mtk))
            if m_pts:
                self.macro_ctx.reserve_step_points_indexed(aid, m_pts)
                self.macro_ctx.add_agv_path(aid, m_pts, horizon=h_m)

    def _plan_robot(self, rid: str, goal_node: str, t_tick: int) -> bool:
        if self.wspec["macro_1s"]:
            return self._plan_robot_macro_1s(rid, goal_node, t_tick)
        if self.wspec["lazy_cpbs"]:
            return self._plan_robot_lazy_cpbs(rid, goal_node, t_tick)

        assert self._atc_ctx is not None
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        t_plan_tick = (
            self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
            if (div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0)
            else int(t_tick) * div
        )

        plan_rt.release_all(rid)
        self._atc_ctx.release_agv(rid)
        self.field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)

        lock_len = 2 * div
        iv_lock = Interval(t_plan_tick, t_plan_tick + lock_len)
        plan_rt.reserve_node(start_node, iv_lock, rid)
        self._atc_ctx.reserve_node(start_node, iv_lock, rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + lock_len)

        self._sync_exec_and_static_weights(t_plan_tick)
        goal_stem = self._node_to_spur.get(goal_node)
        delay_mults = tuple(int(m) for m in self.wspec["delay_mults"])
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            if self._active_spur_occupants(goal_stem, exclude_rid=rid):
                delay_mults = tuple(max(d, 0) for d in (0, 3, 6, 9))
        delay_candidates = [m * div for m in delay_mults]

        pl: PlannedPath | None = None
        dep_used = t_plan_tick
        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)
        ts0 = time.perf_counter_ns()
        for delay_ticks in delay_candidates:
            dep_t = t_plan_tick + delay_ticks
            pl = self._atc_ctx.plan_leg(
                start_node, goal_node, dep_t, rid, min(h_limit, dep_t + 160 * div),
                mode=int(self.mspec["mode"]), alpha=1.0, beta=float(self.mspec["beta"]),
                gamma_cps=float(self.mspec["gamma"]), gamma_exec=float(self.mspec["gamma_exec"]),
                time_varying=bool(self.mspec["tv"]), use_exec=bool(self.mspec["exec"]),
                multi_dep_k=int(self.mspec["k"]), pareto_labels=int(self.mspec["pareto"]),
                bottleneck_boost=1.25 if self.mspec["tv"] else 1.0,
                goal_park_steps=1, max_expansions=self.max_expansions_b,
                exact_wait_dom=bool(self.mspec.get("exact_wait", False)),
                event_driven_dep=True, adaptive_k=False,
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += self._atc_ctx.last_expansions
            if self._atc_ctx.last_anytime_cut:
                self.anytime_cut_calls += 1
            if pl is not None and pl.nodes:
                dep_used = dep_t
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        if pl is None or not pl.nodes:
            return self._apply_safe_hold_fallback(rid, start_node, t_tick, t_plan_tick, div, plan_rt)

        self._commit_wp1_path(rid, start_node, dep_used, pl, div, h_limit, plan_rt)
        return True

    def _plan_robot_macro_1s(self, rid: str, goal_node: str, t_tick: int) -> bool:
        assert self._atc_ctx is not None and self.macro_ctx is not None
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        t_plan_tick = (
            self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
            if (div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0)
            else int(t_tick) * div
        )
        t_m_start = max(0, (t_plan_tick + div - 1) // div)

        plan_rt.release_all(rid)
        self._atc_ctx.release_agv(rid)
        self.field.remove_agv(rid)
        self._active_pts.pop(rid, None)
        self._active_leg_plans.pop(rid, None)

        iv_lock = Interval(t_plan_tick, t_plan_tick + 2 * div)
        plan_rt.reserve_node(start_node, iv_lock, rid)
        self._atc_ctx.reserve_node(start_node, iv_lock, rid)
        if div > 1:
            self._sub_phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + 2 * div)
        else:
            self._phys_locks[rid] = (start_node, t_plan_tick, t_plan_tick + 2 * div)

        self._sync_macro_reservations(rid, div)
        iv_m_lock = Interval(t_m_start, t_m_start + 2)
        self.macro_ctx.reserve_node(start_node, iv_m_lock, rid)

        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)
        h_m_limit = min(int(self.plan_horizon_ticks) + 60, t_m_start + 160)
        pl_m: PlannedPath | None = None
        dep_m_used = t_m_start
        ts0 = time.perf_counter_ns()
        for dm in self.wspec["delay_mults"]:
            dep_m = t_m_start + int(dm)
            cand = self.macro_ctx.plan_leg(
                start_node, goal_node, dep_m, rid, min(h_m_limit, dep_m + 140),
                mode=0, alpha=1.0, beta=0.5, gamma_cps=4.0, gamma_exec=0.0,
                time_varying=False, use_exec=False, multi_dep_k=1, pareto_labels=1,
                bottleneck_boost=1.0, goal_park_steps=1, max_expansions=self.max_expansions_b,
            )
            self.replans += 1
            self.plan_calls_total += 1
            self.expansions_total += self.macro_ctx.last_expansions
            if self.macro_ctx.last_anytime_cut:
                self.anytime_cut_calls += 1
            if cand is not None and cand.nodes:
                pl_m = cand
                dep_m_used = dep_m
                break
        self.search_ns_total += time.perf_counter_ns() - ts0

        if pl_m is None or not pl_m.nodes:
            return self._apply_safe_hold_fallback(rid, start_node, t_tick, t_plan_tick, div, plan_rt)

        # Lift macro 1.0s path cleanly into sub-tick intervals
        lifted_nodes = list(pl_m.nodes)
        lifted_arrs = [int(a) * div for a in pl_m.arrival_steps]
        # Ensure traversal steps satisfy minimum physical sub-tick duration between consecutive waypoints
        prev_n, prev_s = start_node, dep_m_used * div
        for idx_n in range(len(lifted_nodes)):
            cur_n = lifted_nodes[idx_n]
            if cur_n != prev_n:
                e_len = self.mmap.network.get_edge(prev_n, cur_n).length_m if hasattr(self.mmap.network, "get_edge") else 2.2
                min_sub = max(1, int(math.ceil((float(e_len) / 0.85) / self.plan_dt_s - 1e-9)))
                lifted_arrs[idx_n] = max(lifted_arrs[idx_n], prev_s + min_sub)
            else:
                lifted_arrs[idx_n] = max(lifted_arrs[idx_n], prev_s + 1)
            prev_n, prev_s = cur_n, lifted_arrs[idx_n]
        pl = PlannedPath(nodes=lifted_nodes, arrival_steps=lifted_arrs, wait_steps=int(pl_m.wait_steps) * div)
        self._commit_wp1_path(rid, start_node, dep_m_used * div, pl, div, h_limit, plan_rt)
        return True

    def _plan_robot_lazy_cpbs(self, rid: str, goal_node: str, t_tick: int) -> bool:
        """Lazy Continuous-Time Priority-Based Search (`arXiv:2611.30874` spirit) over `Orig_SIPP`."""
        assert self._atc_ctx is not None
        rb = self.robots[rid]
        start_node = self._nearest_node(rb.x, rb.y)
        rb.cur_node = start_node
        div = self._sub_tick_div
        plan_rt = self.active_res_table
        t_plan_tick = (
            self.macro_tick * div + int(math.ceil(rb.service_rem_s / self.plan_dt_s - 1e-9))
            if (div > 1 and t_tick > self.macro_tick and rb.service_rem_s > 0.0)
            else int(t_tick) * div
        )
        h_limit = max(self.plan_horizon_ticks * div, t_plan_tick + 180 * div)

        # Find at most 2 nearby non-locked, non-servicing peers whose paths are active -> tiny conflict cluster
        def _active_goal(arb_s: Any) -> str:
            if arb_s.cur_task is not None:
                return str(arb_s.cur_task.pickup if arb_s.phase == "to_pickup" else arb_s.cur_task.dropoff)
            return str(arb_s.route_nodes[-1]) if arb_s.route_nodes else ""

        peers = []
        for aid in self.robot_ids:
            if aid == rid:
                continue
            arb = self.robots[aid]
            ag_g = _active_goal(arb)
            if arb.phase in ("to_pickup", "to_dropoff") and arb.service_rem_s <= 0.0 and ag_g and arb.route_nodes:
                if math.hypot(arb.x - rb.x, arb.y - rb.y) < 8.5:
                    peers.append(aid)
        peers = sorted(peers, key=lambda a: math.hypot(self.robots[a].x - rb.x, self.robots[a].y - rb.y))[:2]
        cluster = [rid] + peers

        snap: dict[str, dict[str, Any]] = {}
        goals: dict[str, str] = {rid: goal_node}
        starts: dict[str, tuple[str, int]] = {rid: (start_node, t_plan_tick)}
        for aid in cluster:
            arb = self.robots[aid]
            snap[aid] = {
                "pts": list(self._active_pts.get(aid, [])),
                "leg": self._active_leg_plans.get(aid),
                "route_nodes": list(arb.route_nodes),
                "route_times": list(arb.route_times),
                "route_idx": arb.route_idx,
                "sec": list(self._route_times_sec.get(aid, [])),
            }
            if aid != rid:
                goals[aid] = _active_goal(arb)
                starts[aid] = (self._nearest_node(arb.x, arb.y), t_plan_tick)

        def _topo_eval(constraints: list[tuple[str, str]]) -> tuple[float, dict[str, tuple[int, PlannedPath]]] | None:
            # Topological order consistent with constraints (higher priority plans first against fixed env)
            rem = list(cluster)
            order: list[str] = []
            while rem:
                picked = None
                for cand in rem:
                    if not any(hi in rem and lo == cand for hi, lo in constraints):
                        picked = cand
                        break
                if picked is None:
                    return None  # Cycle
                order.append(picked)
                rem.remove(picked)

            for aid in cluster:
                plan_rt.release_all(aid)
                self._atc_ctx.release_agv(aid)
                sn, st_t = starts[aid]
                self._atc_ctx.reserve_node(sn, Interval(st_t, st_t + 2 * div), aid)

            sol: dict[str, tuple[int, PlannedPath]] = {}
            tot_cost = 0.0
            for aid in order:
                sn, st_t = starts[aid]
                gn = goals[aid]
                pl_a = None
                dep_a = st_t
                for d_m in (0, 2, 4):
                    dep_try = st_t + d_m * div
                    cand = self._atc_ctx.plan_leg(
                        sn, gn, dep_try, aid, min(h_limit, dep_try + 160 * div),
                        mode=1, alpha=1.0, beta=0.0, gamma_cps=2.5, gamma_exec=0.0,
                        time_varying=False, use_exec=False, multi_dep_k=1, pareto_labels=1,
                        bottleneck_boost=1.0, goal_park_steps=1, max_expansions=4500,
                    )
                    self.plan_calls_total += 1
                    self.expansions_total += self._atc_ctx.last_expansions
                    if self._atc_ctx.last_anytime_cut:
                        self.anytime_cut_calls += 1
                    if cand is not None and cand.nodes:
                        pl_a = cand
                        dep_a = dep_try
                        break
                if pl_a is None or not pl_a.nodes:
                    return None
                pts_a = _reserve_exact_span(plan_rt, self.mmap, aid, sn, dep_a, pl_a, buffer_ticks=0, sub_tick_div=div, park_until=None)
                self._atc_ctx.reserve_step_points_indexed(aid, pts_a)
                sol[aid] = (dep_a, pl_a)
                tot_cost += float(pl_a.arrival_steps[-1] - st_t)
            return tot_cost, sol

        ts0 = time.perf_counter_ns()
        best_cost = float("inf")
        best_sol: dict[str, tuple[int, PlannedPath]] | None = None
        # Lazy PBS over candidate pairwise orders involving ego `rid` (<= 7 nodes: root + pairwise branches)
        cand_trees: list[list[tuple[str, str]]] = [[]]
        for p in peers:
            cand_trees.append([(rid, p)])
            cand_trees.append([(p, rid)])
        for cset in cand_trees:
            out = _topo_eval(cset)
            self.replans += 1
            if out is not None:
                c_val, s_dict = out
                if c_val < best_cost:
                    best_cost = c_val
                    best_sol = s_dict
        self.search_ns_total += time.perf_counter_ns() - ts0

        # Restore everything cleanly before committing winning cluster solution (or fallback)
        for aid in cluster:
            plan_rt.release_all(aid)
            self._atc_ctx.release_agv(aid)
            self.field.remove_agv(aid)

        if best_sol is not None and rid in best_sol:
            for aid, (dep_a, pl_a) in best_sol.items():
                sn, _ = starts[aid]
                self._commit_wp1_path(aid, sn, dep_a, pl_a, div, h_limit, plan_rt)
            return True

        # Restore peers cleanly if cluster PBS couldn't find full solution, then plan ego alone with S0
        for aid in peers:
            s_info = snap[aid]
            if s_info["leg"] is not None:
                l_sn, l_dep, l_pl, _ = s_info["leg"]
                _reserve_exact_span(plan_rt, self.mmap, aid, l_sn, l_dep, l_pl, buffer_ticks=0, sub_tick_div=div, park_until=None)
            if s_info["pts"]:
                self._atc_ctx.reserve_step_points_indexed(aid, s_info["pts"])
                self._atc_ctx.add_agv_path(aid, s_info["pts"], horizon=h_limit)
                self.field.add_agv_path(aid, s_info["pts"])
            arb = self.robots[aid]
            arb.route_nodes, arb.route_times, arb.route_idx = s_info["route_nodes"], s_info["route_times"], s_info["route_idx"]
            self._route_times_sec[aid] = s_info["sec"]
            self._active_pts[aid] = s_info["pts"]
            self._active_leg_plans[aid] = s_info["leg"]

        self._atc_ctx.reserve_node(start_node, Interval(t_plan_tick, t_plan_tick + 2 * div), rid)
        pl_s0 = self._atc_ctx.plan_leg(
            start_node, goal_node, t_plan_tick, rid, min(h_limit, t_plan_tick + 160 * div),
            mode=1, alpha=1.0, beta=0.0, gamma_cps=2.5, gamma_exec=0.0,
            time_varying=False, use_exec=False, multi_dep_k=1, pareto_labels=1,
            bottleneck_boost=1.0, goal_park_steps=1, max_expansions=4500,
        )
        self.plan_calls_total += 1
        self.expansions_total += self._atc_ctx.last_expansions
        if pl_s0 is None or not pl_s0.nodes:
            return self._apply_safe_hold_fallback(rid, start_node, t_tick, t_plan_tick, div, plan_rt)
        self._commit_wp1_path(rid, start_node, t_plan_tick, pl_s0, div, h_limit, plan_rt)
        return True

    def _commit_wp1_path(self, rid: str, start_node: str, dep_used: int, pl: PlannedPath, div: int, h_limit: int, plan_rt: Any) -> None:
        assert self._atc_ctx is not None
        rb = self.robots[rid]
        goal_node = pl.nodes[-1]
        goal_stem = self._node_to_spur.get(goal_node)
        pts = _reserve_exact_span(plan_rt, self.mmap, rid, start_node, dep_used, pl, buffer_ticks=0, sub_tick_div=div, park_until=None)
        self._atc_ctx.reserve_step_points_indexed(rid, pts)
        if self.p3_cfg.use_bay_spur_lock and goal_stem is not None and start_node not in self._spur_nodes[goal_stem]:
            r_stem_node = f"R_{goal_stem}"
            enter_t = next((t_s for n_s, t_s in pts if n_s == r_stem_node), None)
            if enter_t is not None:
                arr_end = int(pl.arrival_steps[-1])
                hold_exit_sub = int(math.ceil(14.0 / self.plan_dt_s))
                iv_sp = Interval(enter_t, arr_end + hold_exit_sub)
                plan_rt.reserve_node(r_stem_node, iv_sp, rid)
                self._atc_ctx.reserve_node(r_stem_node, iv_sp, rid)
        self.field.add_agv_path(rid, pts)
        self._atc_ctx.add_agv_path(rid, pts, horizon=h_limit)
        self._active_pts[rid] = list(pts)
        self._active_leg_plans[rid] = (start_node, dep_used, pl, 0)
        self._active_buf_s[rid] = 0.0

        w_n, w_s = [start_node], [dep_used]
        for nd_id, step_t in zip(pl.nodes, pl.arrival_steps):
            if w_n[-1] != nd_id:
                w_n.append(nd_id)
                w_s.append(int(step_t))
        sec_e = [float(tk) * self.plan_dt_s for tk in w_s]
        rb.route_nodes = w_n
        rb.route_times = [int(math.ceil(s / self.mmap.macro_step_s - 1e-9)) for s in sec_e]
        rb.route_idx = 0
        rb.prev_rem_dist_m = self.remaining_route_dist_m(rb)
        self._route_times_sec[rid] = sec_e
        self._poly_cache.pop(rid, None)

    def _apply_safe_hold_fallback(self, rid: str, start_node: str, t_tick: int, t_plan_tick: int, div: int, plan_rt: Any) -> bool:
        assert self._atc_ctx is not None
        rb = self.robots[rid]
        self.safe_hold_fallbacks += 1
        iv_fb = Interval(t_plan_tick, t_plan_tick + 3 * div)
        plan_rt.reserve_node(start_node, iv_fb, rid)
        self._atc_ctx.reserve_node(start_node, iv_fb, rid)
        rb.route_nodes = [start_node]
        rb.route_times = [t_tick]
        rb.route_idx = 0
        rb.last_plan_fail_tick = t_tick
        rb.prev_rem_dist_m = 0.0
        self._route_times_sec[rid] = [float(t_plan_tick) * self.plan_dt_s]
        self._active_buf_s[rid] = 0.0
        self.init_plan_failures += 1
        return False


def h_macro_limit(h_m: int) -> int:
    return int(h_m)


def _wp1_cont_worker(args: tuple[str, str, UncertaintySpec, int]) -> dict[str, Any]:
    arm, sc, spec, sd = args
    sd = assert_adaptive_non_blind(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    exo = build_exogenous_trajectory(sc, spec, sd, nr, nt, hz, ekw.get("disturb_slow_prob", 0.16))
    t0 = time.perf_counter()
    sim = WP1LadderSim(mp, arm, spec, exo, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"WP1_{arm}_{sc}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    calls = max(1, int(sim.plan_calls_total))
    return {
        "regime": spec.name,
        "scenario": sc,
        "arm": arm,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed": int(res.completed_tasks),
        "n_tasks": int(res.n_tasks),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "search_ms": round(sim.search_ns_total / 1e6, 2),
        "exp_per_call": round(float(sim.expansions_total) / calls, 1),
        "plan_calls": int(sim.plan_calls_total),
        "anytime_cut_pct": round(100.0 * float(sim.anytime_cut_calls) / calls, 2),
        "hold_fallback_calls": int(sim.safe_hold_fallbacks),
        "shield_interventions": int(res.shield_interventions),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def _wp1_disc_worker(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    arm, map_name, n_agvs, horizon, sd = args
    sd = assert_adaptive_non_blind(sd)
    sp = WP1_SPECS[arm]
    grid = build_official_trc_map("B") if map_name == "Official_Map_B" else build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(600, n_agvs * 8), seed=sd)
    t0 = time.perf_counter()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)
    plan_h = int(horizon) + 220
    ctx = RustAdaptiveContext(grid.network, max_speed=1.0, dt=1.0, spatial_radius_l=int(sp["L"]), temporal_radius_t=int(sp["T"]), slot_delta=3, max_horizon=plan_h + 10)
    from amr_sched.rust_reservation import RustReservationTable
    res_mirror = RustReservationTable.fast()
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        iv0 = Interval(0, plan_h)
        ctx.reserve_node(pos[aid], iv0, aid)
        res_mirror.reserve_node(pos[aid], iv0, aid)

    completed, total_exp, plan_calls, cuts = 0, 0, 0, 0
    for t in range(horizon):
        if t > 0 and (t % 25 == 0):
            ctx.purge_before(t)
            res_mirror.purge_before(t)
        if t > 0:
            for aid in agv_ids:
                nxt = plan_steps[aid].get(t, pos[aid])
                pos[aid] = nxt
                traces[aid][t] = nxt
                req = cur_req[aid]
                if req is not None:
                    if phase[aid] == "to_pickup" and nxt == req[1] and t >= plan_end_t[aid]:
                        phase[aid] = "need_dropoff"
                    elif phase[aid] == "to_dropoff" and nxt == req[2] and t >= plan_end_t[aid]:
                        completed += 1
                        phase[aid] = "idle"
                        cur_req[aid] = None
        need_plan: list[tuple[str, str]] = []
        for aid in agv_ids:
            if phase[aid] == "need_dropoff" and cur_req[aid] is not None:
                need_plan.append((aid, cur_req[aid][2]))
                phase[aid] = "to_dropoff"
            elif phase[aid] in ("to_pickup", "to_dropoff") and cur_req[aid] is not None and t >= plan_end_t[aid]:
                need_plan.append((aid, cur_req[aid][1] if phase[aid] == "to_pickup" else cur_req[aid][2]))
            elif phase[aid] == "idle" and task_q:
                rq_id, pu, do = task_q.popleft()
                cur_req[aid] = (rq_id, pu, do, t)
                if pos[aid] == pu:
                    phase[aid] = "to_dropoff"
                    need_plan.append((aid, do))
                else:
                    phase[aid] = "to_pickup"
                    need_plan.append((aid, pu))
        if need_plan:
            for aid, _ in need_plan:
                ctx.release_agv(aid)
                res_mirror.release_all(aid)
                iv_h = Interval(t, min(plan_h, t + 1))
                ctx.reserve_node(pos[aid], iv_h, aid)
                res_mirror.reserve_node(pos[aid], iv_h, aid)
            goal_map = dict(need_plan)
            order = sorted(goal_map.keys(), key=lambda a: (abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0]) + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1]) - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0) - 4.0 * ctx.slot_phi(pos[a], t), a))
            for aid in order:
                p1 = ctx.plan_leg(pos[aid], goal_map[aid], t, aid, min(plan_h, t + 180), mode=int(sp["mode"]), alpha=1.0, beta=float(sp["beta"]), gamma_cps=float(sp["gamma"]), gamma_exec=0.0, time_varying=bool(sp["tv"]), use_exec=False, multi_dep_k=int(sp["k"]), pareto_labels=int(sp["pareto"]), bottleneck_boost=1.0, goal_park_steps=2, max_expansions=min(8000, int(sp["max_exp"])), exact_wait_dom=bool(sp.get("exact_wait", False)), event_driven_dep=True, adaptive_k=False)
                plan_calls += 1
                total_exp += ctx.last_expansions
                if ctx.last_anytime_cut:
                    cuts += 1
                if p1 is not None:
                    pts1 = expand_planned_to_step_positions(pos[aid], t, p1)
                    pe1 = min(plan_h, pts1[-1][1] + 2)
                    ctx.reserve_step_points_indexed(aid, pts1, park_until=pe1)
                    ctx.add_agv_path(aid, pts1, horizon=plan_h)
                    for i_p in range(len(pts1)):
                        nd, tk = pts1[i_p]
                        ek = pe1 if i_p + 1 == len(pts1) else (pts1[i_p + 1][1] + 1 if pts1[i_p + 1][0] == nd else tk + 1)
                        res_mirror.reserve_node(nd, Interval(tk, ek), aid)
                        if i_p + 1 < len(pts1) and pts1[i_p + 1][0] != nd:
                            res_mirror.reserve_edge(nd, pts1[i_p + 1][0], Interval(tk, pts1[i_p + 1][1]), aid)
                    for ns, ss in pts1:
                        plan_steps[aid][ss] = ns
                    plan_end_t[aid] = pts1[-1][1]
                else:
                    _rust_hold_or_evade(aid, pos[aid], t, plan_h, res_mirror, grid.network, plan_steps, plan_end_t)
                    ctx.reserve_node(pos[aid], Interval(t, min(plan_h, t + 2)), aid)
        if t + 1 < horizon:
            enforce_step_mutex_and_sync(agv_ids, pos, grid.network, res_mirror, plan_steps, plan_end_t, t, plan_h)

    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {
        "map_name": map_name,
        "n_agvs": n_agvs,
        "arm": arm,
        "seed": sd,
        "completed": completed,
        "zero_conflicts": bool(safe_ok),
        "exp_per_call": round(float(total_exp) / max(1, plan_calls), 1),
        "anytime_cut_pct": round(100.0 * cuts / max(1, plan_calls), 2),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def main() -> None:
    WP_OUT_DIR.mkdir(parents=True, exist_ok=True)
    WP_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [WP1] Fair CPS-A* PhysAdapt Ladder (B0-B5) & Causal Gain Decomposition (Non-Blind DEV) ===", flush=True)

    disc_arms = ("B0_CPSA_Default4500", "B1b_CPSA_PhysAdapt_Sync", "B3_Orig_SIPP_PhysAdapt", "B4a_TV_SIPP_Pareto")
    disc_jobs = [(a, "Official_Map_B", 80, 300, sd) for a in disc_arms for sd in (6001, 6002)] + [
        (a, "ScaleA_Warehouse_80x60", 400, 300, 6001) for a in disc_arms
    ]

    cont_arms = tuple(WP1_SPECS.keys())
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    scs = ("Unseen_CrossDock_28x28", "Unseen_MergeLoop_24x24", "Unseen_BotNeckHub_32x28", "Unseen_AisleGrid_36x32")
    cont_jobs = [(a, sc, sp, sd) for sp in regimes for sc in scs for a in cont_arms for sd in (6301, 6302, 6303)]

    disc_rows, cont_rows = [], []
    n_workers = 6
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        fd = {pool.submit(_wp1_disc_worker, j): "d" for j in disc_jobs}
        fc = {pool.submit(_wp1_cont_worker, j): "c" for j in cont_jobs}
        for f in as_completed(list(fd.keys()) + list(fc.keys())):
            (disc_rows if f in fd else cont_rows).append(f.result())

    # Persist raw rows immediately so aggregation edits never lose completed simulation compute
    (WP_RESULTS_DIR / "wp1_raw_cache.json").write_text(
        json.dumps({"discrete": disc_rows, "continuous": cont_rows}, indent=2), encoding="utf-8"
    )

    summary: dict[str, dict[str, Any]] = {}
    paired: dict[str, dict[str, Any]] = {}
    for sp in regimes:
        summary[sp.name] = {}
        for a in cont_arms:
            sub = [r for r in cont_rows if r["regime"] == sp.name and r["arm"] == a]
            n = len(sub)
            summary[sp.name][a] = {
                "comp_pct": round(100.0 * sum(r["comp_rate"] for r in sub) / n, 2),
                "stalled_s": round(sum(r["stalled_s"] for r in sub) / n, 1),
                "search_ms": round(sum(r["search_ms"] for r in sub) / n, 1),
                "exp_per_call": round(sum(r["exp_per_call"] for r in sub) / n, 1),
                "anytime_cut_pct": round(sum(r["anytime_cut_pct"] for r in sub) / n, 2),
                "hold_fallbacks": round(sum(r["hold_fallback_calls"] for r in sub) / n, 1),
                "shield_int": round(sum(r["shield_interventions"] for r in sub) / n, 1),
                "zero_col": all(r["zero_col"] for r in sub),
            }
        def _pv(a1: str, a0: str) -> dict[str, Any]:
            v1 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["arm"] == a1), key=lambda z: (z["scenario"], z["seed"]))]
            v0 = [r["comp_rate"] for r in sorted((x for x in cont_rows if x["regime"] == sp.name and x["arm"] == a0), key=lambda z: (z["scenario"], z["seed"]))]
            st = _paired_stats(v1, v0)
            return {
                "abs_pp": round(st["mean_diff"] * 100.0, 2),
                "ci95_pp": [round(st["ci95"][0] * 100.0, 2), round(st["ci95"][1] * 100.0, 2)],
                "p": round(float(st.get("wilcoxon_p", st.get("p_value", 1.0))), 5),
            }
        paired[sp.name] = {
            "Delta_Budget_B1a_vs_B0": _pv("B1a_CPSA_Budget12k", "B0_CPSA_Default4500"),
            "Delta_PhysAdapt_B1b_vs_B0": _pv("B1b_CPSA_PhysAdapt_Sync", "B0_CPSA_Default4500"),
            "Delta_Macro1s_B1c_vs_B0": _pv("B1c_CPSA_Macro1s_Adapt", "B0_CPSA_Default4500"),
            "Delta_ExecOnCPSA_B2_vs_B1b": _pv("B2_CPSA_ExecAware", "B1b_CPSA_PhysAdapt_Sync"),
            "Delta_SIPPRepr_B3_vs_B1b": _pv("B3_Orig_SIPP_PhysAdapt", "B1b_CPSA_PhysAdapt_Sync"),
            "Delta_TVPareto_B4a_vs_B3": _pv("B4a_TV_SIPP_Pareto", "B3_Orig_SIPP_PhysAdapt"),
            "Delta_EACPSIPP_B4b_vs_B1b": _pv("B4b_EA_CPSIPP_Filtered", "B1b_CPSA_PhysAdapt_Sync"),
            "Delta_EACPSIPP_B4b_vs_B2": _pv("B4b_EA_CPSIPP_Filtered", "B2_CPSA_ExecAware"),
            "Delta_EACPSIPP_B4b_vs_LazyCPBS": _pv("B4b_EA_CPSIPP_Filtered", "B5_LazyCPBS_ContSIPP"),
        }

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
        "dev_seeds_only": "6301..6303 / 6001..6002 (8001..8010 untouched)",
        "discrete": disc_rows,
        "summary": summary,
        "paired_deltas": paired,
        "continuous": cont_rows,
    }
    (WP_RESULTS_DIR / "wp1_fair_cpsa_ladder.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# WP1: Fair `CPS-A* PhysAdapt` Ladder (`B0–B5`) & Causal Gain Decomposition",
        "",
        f"> Wall `{payload['wall_s']} s` · Non-blind DEV splits (`4` topologies × `2` regimes × `3` seeds `[6301..6303]` = `24` paired conditions/arm, `8001–8010` untouched) · All Continuous `ZeroCol`: `{all(r['zero_col'] for r in cont_rows)}`",
        "",
        "## 1. Discrete MAPF Sanity (`Official_Map_B` 80 AGVs / `ScaleA_Warehouse_80x60` 400 AGVs)",
        "| Map | Arm | Completed | Exp/Call | Anytime Cut (%) | CPU/Wall (s) | ZeroConf |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ]
    for mp_n in ("Official_Map_B", "ScaleA_Warehouse_80x60"):
        for a in disc_arms:
            sub = [r for r in disc_rows if r["map_name"] == mp_n and r["arm"] == a]
            md.append(
                f"| `{mp_n}` | `{a}` | **{sum(r['completed'] for r in sub)/len(sub):.1f}** | "
                f"{sum(r['exp_per_call'] for r in sub)/len(sub):.1f} | {sum(r['anytime_cut_pct'] for r in sub)/len(sub):.2f}% | "
                f"{sum(r['wall_s'] for r in sub)/len(sub):.2f}s | `{all(r['zero_conflicts'] for r in sub)}` |"
            )

    md.extend([
        "",
        "## 2. Continuous DEV Ladder (`B0`..`B5`: Adaptation vs Representation vs Algorithmic Gain)",
        "| Regime | Arm | Comp (%) | Stall (s) | Search (ms) | Exp/Call | Anytime Cut (%) | Hold Fallbacks | Shield Intv | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for sp in regimes:
        for a in cont_arms:
            s = summary[sp.name][a]
            md.append(
                f"| `{sp.name}` | `{a}` | **{s['comp_pct']:.2f}%** | {s['stalled_s']:.1f} | {s['search_ms']:.1f} | "
                f"{s['exp_per_call']:.1f} | {s['anytime_cut_pct']:.2f}% | {s['hold_fallbacks']:.1f} | {s['shield_int']:.1f} | `{s['zero_col']}` |"
            )

    md.extend([
        "",
        "## 3. Causal Gain Decomposition (`Delta_total = Delta_adaptation + Delta_repr + Delta_algo`)",
    ])
    for sp in regimes:
        md.append(f"### `{sp.name}`")
        for k, v in paired[sp.name].items():
            md.append(f"- **`{k}`**: **`{v['abs_pp']:+.2f} pp`** (95% paired CI `{v['ci95_pp']} pp`, `p={v['p']:.5f}`)")

    (WP_RESULTS_DIR / "wp1_fair_cpsa_ladder.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {WP_RESULTS_DIR / 'wp1_fair_cpsa_ladder.md'} in {payload['wall_s']}s", flush=True)


if __name__ == "__main__":
    main()
