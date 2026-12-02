"""Stage 2 WP1: Symmetric `RAWSimO.Core` Closed-Loop Interface, `KinSync_v2`, & Multi-Load RMFS Benchmark.

Eliminates all 6 root-cause synchronization bugs identified between Python TCP planners
and compiled `RAWSimO.Core` while preserving a 100% symmetric `IPathFinder` contract
(no planner-specific `FAR` shortcuts):
  1. Removes double-counted turn delay + incorporates exact `Agent.OrientationAtNextNode`.
  2. Computes coalesced collinear straightaway `Physics.getTimeNeededToMove` checkpoint times.
  3. Emits true 1-action wait step `[(sn, wait_s)]` instead of popping `sn` via `[sn+wait, wn[1], ...]`.
  4. Consumes `Agent.ReadyTime` (`max(_waitUntil, BlockedUntil)`).
  5. Preserves destination locks cleanly (`only strip own origin`, no blind `active_terminals` erasure)
     and directs localized `exec_add` feedback to `ReservationFailed.BlockingNode`.
  6. Tracks non-queueing stationary active-task occupants via symmetric `OnStationaryOccupantsUpdated`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import heapq
import json
import math
import os
import pathlib
import socket
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Edge, Network, Node
from amr_sched.reservation import Interval
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.cpsa_physical_adaptation.wp2_rawsimo_traffic_lab import (
    FASTLANE_XLAYO,
    NATIVE_DLL,
    RESOURCES_DIR,
    _resolve_dotnet_exe,
    _trapezoidal_move_time,
)
from experiments.stage2_coordination import S2_OUT_DIR, S2_RESULTS_DIR

WP1_ARMS: tuple[str, ...] = (
    "FAR",
    "WHCAv",
    "Rust_CPSA_PhysAdapt",
    "Rust_Orig_SIPP_KinSync",
    "Rust_EA_CPSIPP_KinSync",
    "Rust_Orig_SIPP_NativeFeedback",
    "Rust_EA_CPSIPP_NativeFeedback",
)


def _wrap_angle_diff(a1: float, a2: float) -> float:
    return abs((a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi)


def _rawsimo_move_checkpoints(
    total_dist: float,
    checkpoints: list[float],
    max_v: float,
    accel: float,
    decel: float,
) -> tuple[float, list[float]]:
    """Exact replica of `Physics.getTimeNeededToMove(0, 0, total_dist, checkpoints)`."""
    if total_dist <= 1e-9:
        return 0.0, [0.0 for _ in checkpoints]

    t_acc_full = max_v / accel
    d_acc_full = 0.5 * accel * t_acc_full * t_acc_full
    t_dec_full = max_v / decel
    d_dec_full = 0.5 * decel * t_dec_full * t_dec_full

    if d_acc_full + d_dec_full <= total_dist:
        d_acc = d_acc_full
        t_acc = t_acc_full
        d_full = total_dist - d_acc_full - d_dec_full
        t_full = d_full / max_v
        d_dec = d_dec_full
        t_dec = t_dec_full
    else:
        t_acc = math.sqrt(total_dist / (0.5 * accel + (accel * accel) / (2.0 * decel)))
        d_acc = 0.5 * accel * t_acc * t_acc
        d_full = 0.0
        t_full = 0.0
        t_dec = math.sqrt(total_dist / (0.5 * decel + (decel * decel) / (2.0 * accel)))
        d_dec = total_dist - d_acc

    total_time = t_acc + t_full + t_dec
    out_times: list[float] = []
    for d in checkpoints:
        if d >= total_dist - 1e-9:
            out_times.append(total_time)
        elif d <= d_acc:
            out_times.append(math.sqrt(max(0.0, 2.0 * accel * d)) / accel)
        elif d <= d_acc + d_full:
            out_times.append(t_acc + (d - d_acc) / max_v)
        else:
            rem = max(0.0, d - d_acc - d_full)
            rad = max(0.0, max_v * max_v - 2.0 * decel * rem) if d_full > 0.0 else max(
                0.0, (accel * t_acc) ** 2 - 2.0 * decel * rem
            )
            v_peak = max_v if d_full > 0.0 else (accel * t_acc)
            out_times.append(t_acc + t_full + max(0.0, v_peak - math.sqrt(rad)) / decel)
    return total_time, out_times


def _coalesce_route_timings(
    wn: list[int],
    start_t: float,
    init_orient: float,
    node_xy: dict[int, tuple[float, float]],
    max_v: float,
    accel: float,
    decel: float,
    turn_spd: float,
    use_turn: bool,
) -> tuple[list[float], list[float], int]:
    """Compute exact arrival_times[0..L-1], turn_delays[0..L-1], and coalesced_runs along `wn`."""
    L = len(wn)
    arr_t = [start_t] * L
    turn_d = [0.0] * L
    if L <= 1:
        return arr_t, turn_d, 0

    # Decompose edges into maximal collinear runs
    headings: list[float] = []
    dists: list[float] = []
    for k in range(L - 1):
        x1, y1 = node_xy[wn[k]]
        x2, y2 = node_xy[wn[k + 1]]
        dx, dy = x2 - x1, y2 - y1
        dists.append(max(0.05, math.hypot(dx, dy)))
        headings.append(math.atan2(dy, dx))

    t_cur = start_t
    orient = init_orient
    idx = 0
    runs = 0
    while idx < L - 1:
        runs += 1
        h0 = headings[idx]
        if use_turn:
            da = _wrap_angle_diff(orient, h0)
            td = (da / (2.0 * math.pi)) * turn_spd if da > 0.05 else 0.0
        else:
            td = 0.0
        turn_d[idx] = td
        t_cur += td
        orient = h0

        run_end = idx + 1
        while run_end < L - 1 and _wrap_angle_diff(h0, headings[run_end]) <= 0.05:
            run_end += 1

        cum_dists: list[float] = []
        acc_d = 0.0
        for e_idx in range(idx, run_end):
            acc_d += dists[e_idx]
            cum_dists.append(acc_d)
        _, cp_times = _rawsimo_move_checkpoints(acc_d, cum_dists, max_v, accel, decel)
        for j, cp_t in enumerate(cp_times):
            arr_t[idx + 1 + j] = t_cur + cp_t
        t_cur += cp_times[-1]
        idx = run_end
    return arr_t, turn_d, runs


def make_wp1_configs(
    *,
    work_dir: pathlib.Path,
    regime: str,
    method: str,
    bot_count: int,
    seed: int = 101,
    duration_s: float,
    item_pick_time: int | None = None,
    ostn_cap: int | None = None,
    order_count: int | None = None,
    bundle_count: int | None = None,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    tag = f"wp1_{regime}_{method}_b{bot_count}_p{item_pick_time or 0}_o{order_count or 0}_s{seed}"
    cfg_dir = work_dir / tag
    cfg_dir.mkdir(parents=True, exist_ok=True)
    mu_src = RESOURCES_DIR / "Mu-1000.xgenc"
    mu_dst = cfg_dir / "Mu-1000.xgenc"
    if not mu_dst.exists():
        mu_dst.write_text(mu_src.read_text(encoding="utf-8"), encoding="utf-8")

    src_xlayo = (RESOURCES_DIR / "BasicInstance.xlayo") if regime.startswith("RMFS_2Stn") else FASTLANE_XLAYO
    lay_tree = ET.parse(src_xlayo)
    lay_root = lay_tree.getroot()
    lay_root.find("BotCount").text = str(int(bot_count))
    if item_pick_time is not None and lay_root.find("ItemPickTime") is not None:
        lay_root.find("ItemPickTime").text = str(int(item_pick_time))
    elif not regime.startswith("RMFS_2Stn") and lay_root.find("ItemPickTime") is not None:
        lay_root.find("ItemPickTime").text = "2"
    if ostn_cap is not None and lay_root.find("OStationCapacity") is not None:
        lay_root.find("OStationCapacity").text = str(int(ostn_cap))
    lay_path = cfg_dir / "instance.xlayo"
    lay_tree.write(lay_path, encoding="utf-8", xml_declaration=True)

    set_tree = ET.parse(RESOURCES_DIR / "BasicInstance.xsett")
    set_root = set_tree.getroot()
    set_root.find("SimulationDuration").text = str(int(round(duration_s)))
    set_root.find("UseAcceleration").text = "true"
    set_root.find("UseTurnDelay").text = "true"
    if order_count is not None:
        oc_el = set_root.find(".//DemandInventoryConfiguration/OrderCount")
        if oc_el is not None:
            oc_el.text = str(int(order_count))
    if bundle_count is not None:
        bc_el = set_root.find(".//DemandInventoryConfiguration/BundleCount")
        if bc_el is not None:
            bc_el.text = str(int(bundle_count))
    gen_el = set_root.find(".//SimpleItemConfiguration/GeneratorConfigFile")
    if gen_el is not None:
        gen_el.text = "Mu-1000.xgenc"
    set_path = cfg_dir / "instance.xsett"
    set_tree.write(set_path, encoding="utf-8", xml_declaration=True)

    xsi_ns = "http://www.w3.org/2001/XMLSchema-instance"
    ET.register_namespace("xsi", xsi_ns)
    ET.register_namespace("xsd", "http://www.w3.org/2001/XMLSchema")
    ctrl_tree = ET.parse(RESOURCES_DIR / "BasicInstance.xconf")
    ctrl_root = ctrl_tree.getroot()
    old_pp = ctrl_root.find("PathPlanningConfig")
    assert old_pp is not None

    pp_specs: dict[str, tuple[str, list[tuple[str, str]]]] = {
        "FAR": (
            "FARPathPlanningConfiguration",
            [
                ("MaximumNumberOfBreakingManeuverTries", "2"),
                ("evadingStrategy", "EvadeByRerouting"),
                ("NoBackEvading", "true"),
                ("UseDeadlockHandler", "true"),
            ],
        ),
        "WHCAv": (
            "WHCAvStarPathPlanningConfiguration",
            [
                ("LengthOfAWindow", "20"),
                ("AbortAtFirstConflict", "true"),
                ("UseDeadlockHandler", "true"),
            ],
        ),
    }
    if method in pp_specs:
        xsi_type, extra = pp_specs[method]
        new_pp = ET.Element("PathPlanningConfig")
        new_pp.set(f"{{{xsi_ns}}}type", xsi_type)
        base_tags = [
            ("Name", ""),
            ("AutoSetParameter", "false"),
            ("CanTunnel", "true"),
            ("LengthOfAWaitStep", "2"),
            ("RuntimeLimitPerAgent", "0.1"),
            ("RunTimeLimitOverall", "1"),
            ("Clocking", "1"),
        ]
        for k, v in base_tags + extra:
            child = ET.SubElement(new_pp, k)
            if v != "":
                child.text = v
        idx = list(ctrl_root).index(old_pp)
        ctrl_root.remove(old_pp)
        ctrl_root.insert(idx, new_pp)
    ctrl_path = cfg_dir / "instance.xconf"
    ctrl_tree.write(ctrl_path, encoding="utf-8", xml_declaration=True)
    return lay_path, set_path, ctrl_path


class WP1ClosedLoopPlannerServer:
    """Symmetric TCP planner supporting KinSync_v1 reference, KinSync_v2, and NativeFeedback."""

    def __init__(self, *, mode: str, duration_s: float = 400.0) -> None:
        self.mode = mode
        self.is_cps = "CPSA" in mode
        self.is_ea = "EA_CPSIPP" in mode
        self.is_kinsync_v1 = mode == "Rust_CPSA_PhysAdapt"
        self.is_kinsync_v2 = not self.is_kinsync_v1
        self.use_native_feedback = mode.endswith("_NativeFeedback")
        self.dt_s = 0.125
        self.slot_delta = 8
        self.duration_s = float(duration_s)
        self.max_horizon = int(math.ceil((duration_s + 220.0) / self.dt_s)) + 64
        self.ctx: RustAdaptiveContext | None = None
        self.adj: dict[int, list[tuple[int, float]]] = {}
        self.edge_steps: dict[tuple[int, int], int] = {}
        self.node_xy: dict[int, tuple[float, float]] = {}
        self.known_agvs: set[str] = set()
        self.prev_agent_state: dict[int, tuple[int, int, int]] = {}
        self.active_hops: dict[int, tuple[int, int, float]] = {}
        self.kin_params: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {
            "find_paths_calls": 0,
            "agent_plan_requests": 0,
            "sipp_successes": 0,
            "dijkstra_fallbacks": 0,
            "hold_fallbacks": 0,
            "expansions_total": 0,
            "exec_events_total": 0,
            "wait_steps_emitted": 0,
            "coalesced_runs": 0,
            "coalesced_edges": 0,
            "res_fail_events_total": 0,
            "res_fail_occupied": 0,
            "res_fail_pod_obstacle": 0,
            "stationary_reserved_total": 0,
            "pure_algo_wall_s": 0.0,
            "json_ipc_wall_s": 0.0,
        }

        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self.port = int(self._srv.getsockname()[1])
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve_loop, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _init_graph(self, req: dict[str, Any]) -> dict[str, Any]:
        max_v = max(0.2, float(req.get("max_velocity", 1.5)))
        accel = max(0.1, float(req.get("acceleration", 1.0)))
        decel = max(0.1, float(req.get("deceleration", 1.0)))
        turn_spd = max(0.1, float(req.get("turn_speed", 2.5)))
        use_acc = bool(req.get("use_acceleration", True))
        use_turn = bool(req.get("use_turn_delay", True))
        self.kin_params = {
            "v": max_v, "a": accel, "d": decel, "turn_spd": turn_spd,
            "use_acc": use_acc, "use_turn": use_turn,
        }

        net = Network()
        self.node_xy.clear()
        self.adj.clear()
        self.edge_steps.clear()
        for nd in req["nodes"]:
            nid = int(nd["id"])
            x, y = float(nd["x"]), float(nd["y"])
            self.node_xy[nid] = (x, y)
            self.adj[nid] = []
            net.add_node(Node(str(nid), x, y, capacity=1))

        for ed in req["edges"]:
            u, v = int(ed["u"]), int(ed["v"])
            dist = max(0.05, float(ed["distance"]))
            self.adj[u].append((v, dist))
            if self.is_kinsync_v2:
                # Realistic straight-run amortized velocity for search heuristic (eliminates 2.83s/edge over-blocking)
                eff_v = max_v * (0.88 if dist <= 1.25 else 0.94)
                t_sec = max(dist / eff_v, 0.45 * (dist / max_v) + 0.55 * _trapezoidal_move_time(dist, max_v, accel, decel))
            else:
                t_sec = 0.65 * (dist / max_v) + 0.35 * _trapezoidal_move_time(dist, max_v, accel, decel)
            steps = max(1, int(math.ceil(t_sec / self.dt_s - 1e-9)))
            self.edge_steps[(u, v)] = steps
            net.add_edge(Edge(str(u), str(v), dist, capacity=1))

        self.ctx = RustAdaptiveContext(
            net,
            max_speed=max_v,
            dt=self.dt_s,
            spatial_radius_l=2 if self.is_cps else 1,
            temporal_radius_t=2 if self.is_cps else 1,
            slot_delta=self.slot_delta,
            max_horizon=self.max_horizon,
        )
        return {"ok": True}

    def _dijkstra_static(self, start: int, goal: int, blocked: set[int]) -> list[int] | None:
        if start == goal:
            return [start]
        gx, gy = self.node_xy.get(goal, (0.0, 0.0))
        pq: list[tuple[float, float, int]] = [(0.0, 0.0, start)]
        dist_map: dict[int, float] = {start: 0.0}
        parent: dict[int, int] = {}
        while pq:
            _f, g, u = heapq.heappop(pq)
            if u == goal:
                out = [goal]
                cur = goal
                while cur in parent:
                    cur = parent[cur]
                    out.append(cur)
                out.reverse()
                return out
            if g > dist_map.get(u, float("inf")) + 1e-9:
                continue
            for v, d in self.adj.get(u, ()):
                if v != goal and v != start and v in blocked:
                    continue
                ng = g + d
                if ng + 1e-9 < dist_map.get(v, float("inf")):
                    dist_map[v] = ng
                    parent[v] = u
                    vx, vy = self.node_xy.get(v, (0.0, 0.0))
                    heapq.heappush(pq, (ng + math.hypot(vx - gx, vy - gy), ng, v))
        return None

    def _reserve_pts(self, agv_id: str, pts: list[tuple[str, int]]) -> None:
        assert self.ctx is not None
        if not pts:
            return
        self.known_agvs.add(agv_id)
        self.ctx.reserve_step_points_indexed(agv_id, pts)
        if self.is_ea or self.is_cps:
            self.ctx.add_agv_path(agv_id, pts, horizon=min(self.max_horizon, pts[-1][1] + 40))

    def _handle_plan(self, req: dict[str, Any]) -> dict[str, Any]:
        assert self.ctx is not None
        t_algo0 = time.perf_counter()
        self.metrics["find_paths_calls"] += 1
        cur_time = float(req.get("current_time", 0.0))
        now_step = max(0, int(round(cur_time / self.dt_s)))
        if self.metrics["find_paths_calls"] % 8 == 0:
            self.ctx.purge_before(max(0, now_step - 8))

        for agv in list(self.known_agvs):
            self.ctx.release_agv(agv)

        locked_raw: set[int] = {int(n) for n in req.get("locked_nodes", ())}
        obstacle_raw: set[int] = {int(n) for n in req.get("obstacle_nodes", ())}
        fixed_agents = list(req.get("fixed_agents", ()))
        movable_agents = list(req.get("movable_agents", ()))
        stationary_occ = list(req.get("stationary_occupants", ()))
        hop_events = list(req.get("hop_events", ()))
        reached_events = list(req.get("reached_events", ()))
        fail_events = list(req.get("fail_events", ()))

        # Symmetric closed-loop event tracking
        for he in hop_events:
            self.active_hops[int(he["agent_id"])] = (int(he["from_node"]), int(he["to_node"]), float(he["expected_arrival"]))
        for re_ev in reached_events:
            self.active_hops.pop(int(re_ev["agent_id"]), None)
        for fe in fail_events:
            self.metrics["res_fail_events_total"] += 1
            rsn = str(fe.get("reason", ""))
            if rsn == "OCCUPIED":
                self.metrics["res_fail_occupied"] += 1
            elif rsn == "POD_OBSTACLE":
                self.metrics["res_fail_pod_obstacle"] += 1

        # Fixed / idling agents
        fixed_nodes: set[int] = set()
        fixed_hold = 12 if self.is_kinsync_v2 else 16
        for fa in fixed_agents:
            fn = int(fa["next_node"])
            fixed_nodes.add(fn)
            fid = f"fixed_{int(fa['id'])}"
            self.known_agvs.add(fid)
            self.ctx.reserve_node(str(fn), Interval(now_step, min(self.max_horizon - 1, now_step + fixed_hold)), fid)

        # Bug 6 Fix (NativeFeedback only): non-queueing stationary active-task occupants bounded by ready_time
        stationary_nodes: set[int] = set()
        if self.use_native_feedback:
            for so in stationary_occ:
                sn_occ = int(so["node"])
                rt_occ = float(so.get("ready_time", cur_time + 0.5))
                hold_end = max(now_step + 4, int(math.ceil(max(cur_time, rt_occ) / self.dt_s)))
                stationary_nodes.add(sn_occ)
                sid = f"stat_{int(so['id'])}"
                self.known_agvs.add(sid)
                self.ctx.reserve_node(str(sn_occ), Interval(now_step, min(self.max_horizon - 1, hold_end + 2)), sid)
                self.metrics["stationary_reserved_total"] += 1

        # Bug 5 Fix: in KinSync_v2, only exclude movable agent current origin & pod destinations when checking static locks
        agent_origins = {int(ma["next_node"]) for ma in movable_agents}
        active_terminals = agent_origins | {int(ma["dest_node"]) for ma in movable_agents}
        lock_exclusions = agent_origins if self.is_kinsync_v2 else active_terminals
        for l_nd in (locked_raw - lock_exclusions):
            self.known_agvs.add("__LOCKED__")
            self.ctx.reserve_node(str(l_nd), Interval(now_step, min(self.max_horizon - 1, now_step + 240)), "__LOCKED__")

        # Reserve ongoing in-flight C# intervals
        for ma in movable_agents:
            bid = int(ma["id"])
            agv_id = f"bot_{bid}"
            self.known_agvs.add(agv_id)
            for iv in ma.get("res_nodes", ()):
                rn = int(iv["node"])
                rs = max(now_step, int(math.floor(float(iv["start"]) / self.dt_s)))
                re_ = max(rs + 1, int(math.ceil(float(iv["end"]) / self.dt_s - 1e-9)))
                self.ctx.reserve_node(str(rn), Interval(rs, min(self.max_horizon - 1, re_)), agv_id)

        # Stall + localized BlockingNode execution feedback
        stall_map: dict[int, int] = {}
        fail_blocked_agents: dict[int, tuple[int, str]] = {}
        for ma in movable_agents:
            bid = int(ma["id"])
            nn, dn = int(ma["next_node"]), int(ma["dest_node"])
            has_inflight = len(ma.get("res_nodes", ())) > 0
            p_nn, p_dn, p_cnt = self.prev_agent_state.get(bid, (-1, -1, 0))
            cnt = (p_cnt + 1) if (not has_inflight and nn == p_nn and dn == p_dn) else 0
            self.prev_agent_state[bid] = (nn, dn, cnt)
            stall_map[bid] = cnt
            lbn = int(ma.get("last_blocking_node", -1))
            if lbn >= 0:
                fail_blocked_agents[bid] = (lbn, str(ma.get("last_fail_reason", "")))

        if self.is_ea:
            self.ctx.exec_decay(0.80)
            if self.use_native_feedback:
                # Localized BlockingNode feedback directly from symmetric OnReservationFailed events
                seen_blk: dict[int, int] = {}
                for fe in fail_events:
                    bn = int(fe.get("blocking_node", -1))
                    if bn >= 0:
                        seen_blk[bn] = seen_blk.get(bn, 0) + 1
                for bn, cnt_f in seen_blk.items():
                    self.ctx.exec_add(str(bn), now_step, min(2.4, 0.75 * cnt_f), horizon_slots=6)
                    self.metrics["exec_events_total"] += 1
                for ma in movable_agents:
                    bid = int(ma["id"])
                    if stall_map[bid] >= 2:
                        self.ctx.exec_add(str(int(ma["next_node"])), now_step, 0.70, horizon_slots=4)
                        self.metrics["exec_events_total"] += 1
            else:
                for ma in movable_agents:
                    bid = int(ma["id"])
                    if stall_map[bid] >= 2:
                        self.ctx.exec_add(str(int(ma["next_node"])), now_step, 0.90, horizon_slots=4)
                        self.metrics["exec_events_total"] += 1

        def _heur_dist(a: dict[str, Any]) -> float:
            ax, ay = self.node_xy.get(int(a["next_node"]), (0.0, 0.0))
            dx, dy = self.node_xy.get(int(a["dest_node"]), (0.0, 0.0))
            return math.hypot(dx - ax, dy - ay)

        loaded_bots = [a for a in movable_agents if not bool(a["can_tunnel"])]
        empty_bots = [a for a in movable_agents if bool(a["can_tunnel"])]
        if self.is_ea:
            loaded_bots.sort(key=lambda a: (-stall_map[int(a["id"])], -(1 if int(a["id"]) in fail_blocked_agents else 0), -_heur_dist(a), int(a["id"])))
            empty_bots.sort(key=lambda a: (-stall_map[int(a["id"])], -(1 if int(a["id"]) in fail_blocked_agents else 0), -_heur_dist(a), int(a["id"])))
        elif self.is_cps:
            loaded_bots.sort(key=lambda a: (-_heur_dist(a), int(a["id"])))
            empty_bots.sort(key=lambda a: (-_heur_dist(a), int(a["id"])))
        else:
            loaded_bots.sort(key=lambda a: (-stall_map[int(a["id"])], int(a["id"])) if self.use_native_feedback else (0, int(a["id"])))
            empty_bots.sort(key=lambda a: (-stall_map[int(a["id"])], int(a["id"])) if self.use_native_feedback else (0, int(a["id"])))

        paths_out: dict[str, list[dict[str, Any]]] = {}
        h_look = 640
        horizon_limit = min(self.max_horizon - 2, now_step + h_look)
        max_v = self.kin_params["v"]
        accel = self.kin_params["a"]
        decel = self.kin_params["d"]
        turn_spd = self.kin_params["turn_spd"]
        use_turn = self.kin_params["use_turn"]

        def _plan_group(group: list[dict[str, Any]], avoid_pods: bool) -> None:
            if avoid_pods:
                pod_block = obstacle_raw - active_terminals
                self.known_agvs.add("__POD__")
                for p_nd in pod_block:
                    self.ctx.reserve_node(str(p_nd), Interval(now_step, horizon_limit), "__POD__")
            for a in group:
                bid = int(a["id"])
                agv_id = f"bot_{bid}"
                sn, dn = int(a["next_node"]), int(a["dest_node"])
                # Bug 4 Fix: incorporate symmetric Agent.ReadyTime when KinSync_v2
                arr_t = float(a.get("arrival_time", cur_time))
                ready_t = float(a.get("ready_time", cur_time)) if self.is_kinsync_v2 else cur_time
                start_t_sec = max(cur_time, arr_t, ready_t)
                s_step = max(now_step, int(math.ceil(start_t_sec / self.dt_s - 1e-9)))
                orient_sn = float(a.get("orientation", 0.0))
                self.metrics["agent_plan_requests"] += 1

                # Bug 1 Fix: NO arbitrary +0.25s blanket turn_off in KinSync_v2
                turn_off = int(round(0.25 / self.dt_s)) if (self.is_kinsync_v1 and use_turn and sn != dn) else 0

                pl = None
                dep_used = s_step
                delays = (0, 2, 4, 8, 12)
                p_mode = 0 if self.is_cps else (2 if self.is_ea else 1)
                max_exp = 16000 if self.is_cps else 4500
                for dly in delays:
                    dep_try = min(horizon_limit - 12, s_step + turn_off + dly)
                    cand = self.ctx.plan_leg(
                        str(sn), str(dn), dep_try, agv_id, min(horizon_limit, dep_try + h_look - 12),
                        mode=p_mode,
                        alpha=1.0,
                        beta=0.45 if (self.is_ea or self.is_cps) else 0.0,
                        gamma_cps=3.5 if self.is_cps else (2.6 if self.is_ea else 0.0),
                        gamma_exec=1.4 if self.is_ea else 0.0,
                        time_varying=self.is_ea,
                        use_exec=self.is_ea,
                        multi_dep_k=4 if self.is_ea else 1,
                        pareto_labels=3 if self.is_ea else 1,
                        bottleneck_boost=1.25 if self.is_ea else 1.0,
                        goal_park_steps=1,
                        max_expansions=max_exp,
                        exact_wait_dom=self.is_ea,
                        event_driven_dep=True,
                        adaptive_k=False,
                    )
                    self.metrics["expansions_total"] += int(self.ctx.last_expansions)
                    if cand is not None and cand.nodes:
                        pl = cand
                        dep_used = dep_try
                        break

                if pl is not None and pl.nodes:
                    self.metrics["sipp_successes"] += 1
                    wn: list[int] = [sn]
                    ws: list[int] = [dep_used]
                    for n_str, st in zip(pl.nodes, pl.arrival_steps):
                        ni = int(n_str)
                        if wn[-1] != ni:
                            wn.append(ni)
                            ws.append(int(st))

                    if self.is_kinsync_v2 and len(wn) >= 2:
                        # Check exact waiting at origin sn due to delayed safe interval OR blocked first hop
                        dly_wait_s = max(0.0, float(dep_used - s_step) * self.dt_s)
                        if len(ws) >= 2:
                            e0_st = self.edge_steps.get((wn[0], wn[1]), 1)
                            dly_wait_s = max(dly_wait_s, float(max(0, ws[1] - e0_st - s_step)) * self.dt_s)

                        if dly_wait_s >= 0.20:
                            # Bug 3 Fix: Emit clean 1-action wait step [(sn, wait_s)] matching FARMethod.waitStep
                            # so BotMove sleeps cleanly instead of popping sn and failing RegisterNextWaypoint(wn[1])!
                            w_emit = min(2.0, max(0.25, dly_wait_s))
                            w_steps = max(1, int(math.ceil(w_emit / self.dt_s)))
                            pts = [(str(sn), tk) for tk in range(s_step, min(self.max_horizon - 1, s_step + w_steps + 1))]
                            self._reserve_pts(agv_id, pts)
                            paths_out[str(bid)] = [{"node": sn, "wait_s": round(w_emit, 3)}]
                            self.metrics["wait_steps_emitted"] += 1
                            continue

                        # Bugs 1+2 Fix: Coalesced straightaway Physics timing + exact OrientationAtNextNode
                        coal_t, turn_delays, n_runs = _coalesce_route_timings(
                            wn,
                            start_t_sec,
                            orient_sn,
                            self.node_xy,
                            max_v,
                            accel,
                            decel,
                            turn_spd,
                            use_turn,
                        )
                        self.metrics["coalesced_runs"] += n_runs
                        self.metrics["coalesced_edges"] += max(0, len(wn) - 1)
                        coal_steps = [max(s_step, int(math.ceil(t_val / self.dt_s - 1e-9))) for t_val in coal_t]
                        pts = []
                        for k in range(len(wn) - 1):
                            u_nd, v_nd = wn[k], wn[k + 1]
                            t_a = coal_steps[k]
                            t_b = max(t_a + 1, coal_steps[k + 1])
                            for tk in range(t_a, min(self.max_horizon - 1, t_b)):
                                pts.append((str(u_nd), tk))
                        pts.append((str(wn[-1]), min(self.max_horizon - 1, coal_steps[-1])))
                        self._reserve_pts(agv_id, pts)

                        # Emit nodes WITHOUT extra wait_s padding at bends (BotNormal adds turn time natively!)
                        paths_out[str(bid)] = [{"node": int(nd_i), "wait_s": 0.0} for nd_i in wn]
                    else:
                        # KinSync_v1 legacy emissions for direct baseline comparison
                        pts = []
                        for k in range(len(wn) - 1):
                            u_nd, v_nd = wn[k], wn[k + 1]
                            t_arr_u = ws[k] if k > 0 else s_step
                            e_st = self.edge_steps.get((u_nd, v_nd), 1)
                            if use_turn and k > 0 and k + 1 < len(wn):
                                p_u, c_u, n_u = self.node_xy[wn[k - 1]], self.node_xy[u_nd], self.node_xy[v_nd]
                                a1 = math.atan2(c_u[1] - p_u[1], c_u[0] - p_u[0])
                                a2 = math.atan2(n_u[1] - c_u[1], n_u[0] - c_u[0])
                                da = _wrap_angle_diff(a1, a2)
                                if da > 0.35:
                                    extra_t = int(round((da / (2.0 * math.pi) * turn_spd) / self.dt_s))
                                    for j in range(k + 1, len(ws)):
                                        ws[j] += extra_t
                            t_dep_u = max(t_arr_u, ws[k + 1] - e_st)
                            for tk in range(t_arr_u, min(self.max_horizon - 1, t_dep_u + 1)):
                                pts.append((str(u_nd), tk))
                        pts.append((str(wn[-1]), min(self.max_horizon - 1, ws[-1])))
                        self._reserve_pts(agv_id, pts)

                        actions = []
                        for k in range(len(wn) - 1):
                            t_arr_u = ws[k] if k > 0 else s_step
                            e_st = self.edge_steps.get((wn[k], wn[k + 1]), 1)
                            t_dep_u = max(t_arr_u, ws[k + 1] - e_st)
                            wait_s = max(0.0, float(t_dep_u - t_arr_u) * self.dt_s)
                            actions.append({"node": wn[k], "wait_s": round(wait_s, 3)})
                        actions.append({"node": wn[-1], "wait_s": 0.0})
                        paths_out[str(bid)] = actions
                else:
                    # Fallback static routing (block stationary & failed blocking_node if NativeFeedback)
                    blk_extra = set(stationary_nodes) if self.use_native_feedback else set()
                    if self.use_native_feedback and bid in fail_blocked_agents:
                        blk_bn, _ = fail_blocked_agents[bid]
                        if blk_bn != dn and blk_bn != sn:
                            blk_extra.add(blk_bn)
                    static_blk = (set(locked_raw) - lock_exclusions) | fixed_nodes | blk_extra
                    if avoid_pods:
                        static_blk |= (obstacle_raw - active_terminals)
                    spath = self._dijkstra_static(sn, dn, static_blk)
                    if spath is None:
                        blk2 = (set(locked_raw) - lock_exclusions) | (obstacle_raw - active_terminals if avoid_pods else set())
                        spath = self._dijkstra_static(sn, dn, blk2)
                    if spath is not None and len(spath) >= 2 and (
                        not self.is_kinsync_v2 or stall_map[bid] >= 1 or bid not in fail_blocked_agents
                    ):
                        self.metrics["dijkstra_fallbacks"] += 1
                        if self.is_kinsync_v2:
                            coal_t, _, n_runs = _coalesce_route_timings(
                                spath, start_t_sec, orient_sn, self.node_xy, max_v, accel, decel, turn_spd, use_turn
                            )
                            self.metrics["coalesced_runs"] += n_runs
                            self.metrics["coalesced_edges"] += len(spath) - 1
                            coal_steps = [max(s_step, int(math.ceil(t_val / self.dt_s - 1e-9))) for t_val in coal_t]
                            pts = [(str(spath[k]), tk) for k in range(len(spath) - 1) for tk in range(coal_steps[k], min(self.max_horizon - 1, max(coal_steps[k] + 1, coal_steps[k + 1])))]
                            pts.append((str(spath[-1]), min(self.max_horizon - 1, coal_steps[-1])))
                            self._reserve_pts(agv_id, pts)
                            paths_out[str(bid)] = [{"node": int(nd_i), "wait_s": 0.0} for nd_i in spath]
                        else:
                            cur_s = s_step + 3
                            pts = [(str(sn), tk) for tk in range(s_step, min(self.max_horizon - 1, cur_s + 1))]
                            for k in range(len(spath) - 1):
                                cur_s += self.edge_steps.get((spath[k], spath[k + 1]), 1)
                                pts.append((str(spath[k + 1]), min(self.max_horizon - 1, cur_s)))
                            self._reserve_pts(agv_id, pts)
                            actions = [{"node": spath[0], "wait_s": round(3 * self.dt_s, 3)}] + [{"node": int(nd_i), "wait_s": 0.0} for nd_i in spath[1:]]
                            paths_out[str(bid)] = actions
                    else:
                        self.metrics["hold_fallbacks"] += 1
                        self.metrics["wait_steps_emitted"] += 1
                        pts = [(str(sn), tk) for tk in range(s_step, min(self.max_horizon - 1, s_step + 5))]
                        self._reserve_pts(agv_id, pts)
                        paths_out[str(bid)] = [{"node": sn, "wait_s": 0.5}]

            if avoid_pods:
                self.ctx.release_agv("__POD__")

        _plan_group(loaded_bots, avoid_pods=True)
        _plan_group(empty_bots, avoid_pods=False)
        self.metrics["pure_algo_wall_s"] += time.perf_counter() - t_algo0
        return {
            "paths": paths_out,
            "plan_calls": len(movable_agents),
            "expansions": self.metrics["expansions_total"],
            "exec_events": self.metrics["exec_events_total"],
        }

    def _serve_client(self, conn: socket.socket) -> None:
        with conn, conn.makefile("r", encoding="utf-8") as reader, conn.makefile("w", encoding="utf-8") as writer:
            for line in reader:
                s = line.strip()
                if not s:
                    continue
                tj0 = time.perf_counter()
                req = json.loads(s)
                tj1 = time.perf_counter()
                cmd = req.get("cmd")
                if cmd == "init_graph":
                    resp = self._init_graph(req)
                elif cmd == "plan":
                    resp = self._handle_plan(req)
                elif cmd == "shutdown":
                    resp = {"ok": True}
                    writer.write(json.dumps(resp) + "\n")
                    writer.flush()
                    break
                else:
                    resp = {"error": f"unknown cmd {cmd}"}
                tj2 = time.perf_counter()
                writer.write(json.dumps(resp) + "\n")
                writer.flush()
                tj3 = time.perf_counter()
                self.metrics["json_ipc_wall_s"] += (tj1 - tj0) + (tj3 - tj2)

    def _serve_loop(self) -> None:
        self._srv.settimeout(0.25)
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self._serve_client(conn)


def run_wp1_episode(
    *,
    regime: str,
    stress_tag: str,
    method: str,
    bot_count: int,
    seed: int,
    duration_s: float,
    work_dir: pathlib.Path,
    item_pick_time: int | None = None,
    ostn_cap: int | None = None,
    order_count: int | None = None,
    bundle_count: int | None = None,
) -> dict[str, Any]:
    lay, xsett, xconf = make_wp1_configs(
        work_dir=work_dir,
        regime=regime,
        method=method,
        bot_count=bot_count,
        seed=seed,
        duration_s=duration_s,
        item_pick_time=item_pick_time,
        ostn_cap=ostn_cap,
        order_count=order_count,
        bundle_count=bundle_count,
    )
    stats_dir = work_dir / f"stats_{regime}_{stress_tag}_{method}_b{bot_count}_s{seed}"
    stats_dir.mkdir(parents=True, exist_ok=True)
    dotnet_cli = _resolve_dotnet_exe()
    env = os.environ.copy()
    env["DOTNET_ROLL_FORWARD"] = "Major"
    env.setdefault("DOTNET_ROOT", str(pathlib.Path(dotnet_cli).parent))

    is_rust = method.startswith("Rust_")
    srv = WP1ClosedLoopPlannerServer(mode=method, duration_s=duration_s) if is_rust else None
    t0 = time.perf_counter()
    try:
        cmd = [
            dotnet_cli, str(NATIVE_DLL),
            "--layout", str(lay), "--setting", str(xsett), "--control", str(xconf),
            "--method", method, "--seed", str(seed), "--stats-dir", str(stats_dir),
        ]
        if srv is not None:
            cmd.extend(["--planner-host", "127.0.0.1", "--planner-port", str(srv.port)])
        proc = subprocess.run(cmd, cwd=str(NATIVE_DLL.parent), capture_output=True, text=True, timeout=200, env=env)
        if proc.returncode != 0:
            raise RuntimeError(f"RAWSimO failed {regime}/{stress_tag}/{method}/b{bot_count}/s{seed}: {proc.stderr[-500:]}")
        line = next(ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("NATIVE_RESULT_JSON:"))
        res = json.loads(line[len("NATIVE_RESULT_JSON:"):])
    finally:
        srv_metrics = dict(srv.metrics) if srv is not None else {}
        if srv is not None:
            srv.close()

    res.update({
        "regime": regime,
        "stress": stress_tag,
        "method": method,
        "bot_count": bot_count,
        "seed": seed,
        "duration_s": duration_s,
        "wall_s": round(time.perf_counter() - t0, 2),
        "pure_algo_wall_s": round(float(srv_metrics.get("pure_algo_wall_s", res["path_planning_overall_s"])), 4),
        "json_ipc_wall_s": round(float(srv_metrics.get("json_ipc_wall_s", 0.0)), 4),
        "sipp_successes": int(srv_metrics.get("sipp_successes", 0)),
        "dijkstra_fallbacks": int(srv_metrics.get("dijkstra_fallbacks", 0)),
        "hold_fallbacks": int(srv_metrics.get("hold_fallbacks", 0)),
        "wait_steps_emitted": int(srv_metrics.get("wait_steps_emitted", 0)),
        "res_fail_events": int(srv_metrics.get("res_fail_events_total", res["failed_reservations"])),
        "stationary_reserved": int(srv_metrics.get("stationary_reserved_total", 0)),
        "exec_events": int(srv_metrics.get("exec_events_total", 0)),
    })
    return res


def run_wp1_suite(*, seeds: tuple[int, ...] = (101, 102), max_workers: int = 3) -> dict[str, Any]:
    S2_OUT_DIR.mkdir(parents=True, exist_ok=True)
    S2_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    work_dir = S2_OUT_DIR / "wp1_runs"
    work_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    print("=== [Stage 2 WP1] Symmetric RAWSimO.Core Closed-Loop & Multi-Load RMFS Benchmark ===", flush=True)

    jobs: list[dict[str, Any]] = []
    # Regime A: 2-station BasicInstance @ 28 bots
    for m in WP1_ARMS:
        for sd in seeds:
            jobs.append({"regime": "RMFS_2Stn_AccelTurn", "stress_tag": "Normal", "method": m, "bot_count": 28, "seed": sd, "duration_s": 400.0})

    # Regime B: 4-station FastLane Normal across 16/32/48/64 bots
    for bcnt in (16, 32, 48, 64):
        for m in WP1_ARMS:
            for sd in seeds:
                jobs.append({"regime": "RMFS_4Stn_FastLane", "stress_tag": "Normal", "method": m, "bot_count": bcnt, "seed": sd, "duration_s": 400.0})

    # Regime C: Station-capacity & order arrival stress variations (Low vs HighArrival)
    stress_specs = (
        ("LowArrival", 32, 4, 12, 80, 80),
        ("HighArrival_Cap8", 32, 1, 8, 320, 320),
        ("HighArrival_Cap8", 64, 1, 8, 320, 320),
    )
    for stag, bcnt, pk, ocap, oc, bc in stress_specs:
        for m in WP1_ARMS:
            for sd in seeds:
                jobs.append({
                    "regime": "RMFS_4Stn_Stress", "stress_tag": stag, "method": m, "bot_count": bcnt,
                    "seed": sd, "duration_s": 400.0, "item_pick_time": pk, "ostn_cap": ocap,
                    "order_count": oc, "bundle_count": bc,
                })

    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {pool.submit(run_wp1_episode, work_dir=work_dir, **jb): jb for jb in jobs}
        done_n = 0
        for fut in as_completed(futs):
            r = fut.result()
            rows.append(r)
            done_n += 1
            print(
                f"  [{done_n:3d}/{len(jobs)}] {r['regime']:18s} {r['stress']:16s} b={r['bot_count']:2d} s={r['seed']} "
                f"{r['method']:29s} ord={r['orders_handled']:3d} fail={r['failed_reservations']:4d} col={r['collisions']} alg={r['pure_algo_wall_s']:.2f}s",
                flush=True,
            )

    rows.sort(key=lambda r: (r["regime"], r["stress"], r["bot_count"], WP1_ARMS.index(r["method"]), r["seed"]))

    csv_p = S2_RESULTS_DIR / "wp1_rawsimo_closed_loop_episodes.csv"
    with csv_p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    keys_seen = sorted(
        {(r["regime"], r["stress"], r["bot_count"], r["method"]) for r in rows},
        key=lambda x: (x[0], x[1], x[2], WP1_ARMS.index(x[3])),
    )
    summary: list[dict[str, Any]] = []
    for reg, st, bcnt, m in keys_seen:
        sub = [r for r in rows if r["regime"] == reg and r["stress"] == st and r["bot_count"] == bcnt and r["method"] == m]
        n = len(sub)
        summary.append({
            "regime": reg,
            "stress": st,
            "bots": bcnt,
            "method": m,
            "orders": round(sum(r["orders_handled"] for r in sub) / n, 2),
            "items": round(sum(r["items_handled"] for r in sub) / n, 2),
            "turnover_s": round(sum(r["order_turnover_avg_s"] for r in sub) / n, 1),
            "dist_m": round(sum(r["distance_traveled_m"] for r in sub) / n, 1),
            "failed_res": round(sum(r["failed_reservations"] for r in sub) / n, 1),
            "collisions": sum(r["collisions"] for r in sub),
            "pure_algo_s": round(sum(r["pure_algo_wall_s"] for r in sub) / n, 4),
            "wait_steps": round(sum(r["wait_steps_emitted"] for r in sub) / n, 1),
            "dijkstra_fb": round(sum(r["dijkstra_fallbacks"] for r in sub) / n, 1),
            "exec_events": round(sum(r["exec_events"] for r in sub) / n, 1),
        })

    # Causal attribution summary across all 4-station Normal scales
    by_rm: dict[tuple[str, str, int, str], dict[str, Any]] = {(g["regime"], g["stress"], g["bots"], g["method"]): g for g in summary}
    md = [
        "# Stage 2 `WP1`: Symmetric `RAWSimO.Core` Closed-Loop Interface & Multi-Load RMFS Benchmark",
        "",
        f"> Total Episodes: `{len(rows)}` (`UseAcceleration=true, UseTurnDelay=true`) · Wall `{time.perf_counter() - t0:.2f} s` · Zero Collisions Total: `{all(r['collisions'] == 0 for r in rows)}`",
        "",
        "## 1. Summary Table Across All Regimes, Fleet Loads & Arrival Stress",
        "| Regime | Stress | Bots | Method | Orders | Items | Turnover (s) | Dist (m) | Failed Res | Col | Pure Algo (s) | Wait Steps | Dijkstra FB | Exec Ev |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for g in summary:
        md.append(
            f"| `{g['regime']}` | `{g['stress']}` | {g['bots']} | `{g['method']}` | {g['orders']:.2f} | {g['items']:.2f} | "
            f"{g['turnover_s']:.1f} | {g['dist_m']:.1f} | {g['failed_res']:.1f} | {g['collisions']} | "
            f"{g['pure_algo_s']:.3f} | {g['wait_steps']:.1f} | {g['dijkstra_fb']:.1f} | {g['exec_events']:.1f} |"
        )

    md.extend(["", "## 2. Symmetric Causal Attribution (`KinSync_v2` & `NativeFeedback` Deltas vs `FAR` & `OrigSIPP`)"])
    for bcnt in (16, 32, 48, 64):
        far = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "FAR")]
        whc = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "WHCAv")]
        cps = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "Rust_CPSA_PhysAdapt")]
        os_k = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "Rust_Orig_SIPP_KinSync")]
        ea_k = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "Rust_EA_CPSIPP_KinSync")]
        os_n = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "Rust_Orig_SIPP_NativeFeedback")]
        ea_n = by_rm[("RMFS_4Stn_FastLane", "Normal", bcnt, "Rust_EA_CPSIPP_NativeFeedback")]
        md.append(
            f"- `4Stn Normal b={bcnt}`: `FAR={far['orders']:.1f} ({far['failed_res']:.0f} fail)` · `WHCAv={whc['orders']:.1f} ({whc['failed_res']:.0f})` · "
            f"`CPSA={cps['orders']:.1f} ({cps['failed_res']:.0f})` · `OrigSIPP_KinSync={os_k['orders']:.1f} ({os_k['failed_res']:.0f})` · "
            f"`EA_KinSync={ea_k['orders']:.1f} ({ea_k['failed_res']:.0f})` · `OrigSIPP_NativeFB={os_n['orders']:.1f} ({os_n['failed_res']:.0f})` · "
            f"**`EA_NativeFB={ea_n['orders']:.1f} ({ea_n['failed_res']:.0f} fail)`**"
        )

    out_json = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "episodes": len(rows),
        "zero_collisions_all": all(r["collisions"] == 0 for r in rows),
        "summary": summary,
        "rows": rows,
    }
    (S2_RESULTS_DIR / "wp1_rawsimo_closed_loop.json").write_text(json.dumps(out_json, indent=2), encoding="utf-8")
    (S2_RESULTS_DIR / "wp1_rawsimo_closed_loop.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {S2_RESULTS_DIR / 'wp1_rawsimo_closed_loop.md'}", flush=True)
    return out_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2 WP1 Symmetric RAWSimO Closed-Loop Lab")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    run_wp1_suite(max_workers=args.workers)


if __name__ == "__main__":
    main()
