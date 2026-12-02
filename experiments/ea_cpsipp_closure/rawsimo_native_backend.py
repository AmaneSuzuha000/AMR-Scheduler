"""Phase III.2 (`IF-EA-CPSIPP-FINAL-CONFIRMATION-AND-RAWSIMO-01`): Genuine RAWSim-O Native RMFS Backend + Baseline Benchmark.

Runs genuine end-to-end RMFS pod-picking simulations inside `RAWSimO.Core` (`SimulationExecutor.Execute`) across:
  - Native C# planners (`Dummy`, `FAR`, `WHCAv`, `PAS`, `CBS`) instantiated directly from XML configs.
  - External Python/Rust planners (`Rust_Orig_SIPP`, `Rust_EA_CPSIPP`) plugging into
    `RAWSimO.Core.Control.PathManager.PathFinder` via `TcpBridgePathFinder : PathFinder` over localhost TCP.

Uses `Tests/RAWSimO.Core.Tests/Resources/BasicInstance.{xlayo,xsett,xconf}` plus a higher-density
28-bot RMFS congestion scenario, multi-seed evaluation, and writes verified metrics to
`out/rawsimo_p1_native/rawsimo_native_backend_report.{md,json}`.
"""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import heapq
import json
import math
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Edge, Network, Node
from amr_sched.reservation import Interval
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext


def _resolve_dotnet_exe() -> pathlib.Path:
    """Resolve `dotnet` executable from `AMR_DOTNET_EXE`, user install (`~/.dotnet`), or `PATH`."""
    env_p = os.environ.get("AMR_DOTNET_EXE", "").strip()
    if env_p and pathlib.Path(env_p).exists():
        return pathlib.Path(env_p)
    home_dn = pathlib.Path.home() / ".dotnet" / ("dotnet.exe" if sys.platform == "win32" else "dotnet")
    if home_dn.exists():
        return home_dn
    found = shutil.which("dotnet")
    if found:
        return pathlib.Path(found)
    return pathlib.Path("dotnet")


DOTNET_EXE = _resolve_dotnet_exe()
RESOURCES_DIR = ROOT / "Tests" / "RAWSimO.Core.Tests" / "Resources"
NATIVE_CSPROJ = ROOT / "tools" / "rawsimo_native_backend" / "RAWSimONativeBackend.csproj"
NATIVE_DLL = ROOT / "tools" / "rawsimo_native_backend" / "bin" / "Release" / "net6.0" / "RAWSimONativeBackend.dll"
NATIVE_OUT_DIR = ROOT / "out" / "rawsimo_p1_native"

BASELINE_METHODS = ["Dummy", "FAR", "WHCAv", "PAS", "CBS", "Rust_Orig_SIPP", "Rust_EA_CPSIPP"]


def _build_native_backend() -> pathlib.Path:
    cmd = [
        str(DOTNET_EXE),
        "build",
        str(NATIVE_CSPROJ),
        "-c",
        "Release",
        "--nologo",
        "-v",
        "minimal",
    ]
    res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Failed building RAWSimONativeBackend:\n{res.stdout}\n{res.stderr}")
    if not NATIVE_DLL.exists():
        raise FileNotFoundError(f"Missing compiled backend assembly: {NATIVE_DLL}")
    return NATIVE_DLL


def _make_variant_configs(
    *,
    work_dir: pathlib.Path,
    method: str,
    bot_count: int,
    duration_s: float,
) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    cfg_dir = work_dir / f"cfg_{method}_b{bot_count}"
    cfg_dir.mkdir(parents=True, exist_ok=True)

    # Copy Mu-1000.xgenc so relative generator lookup in BasicInstance.xsett resolves cleanly
    mu_src = RESOURCES_DIR / "Mu-1000.xgenc"
    mu_dst = cfg_dir / "Mu-1000.xgenc"
    if not mu_dst.exists():
        mu_dst.write_text(mu_src.read_text(encoding="utf-8"), encoding="utf-8")

    # 1. Layout (.xlayo) with exact bot count
    lay_tree = ET.parse(RESOURCES_DIR / "BasicInstance.xlayo")
    lay_root = lay_tree.getroot()
    bc_el = lay_root.find("BotCount")
    assert bc_el is not None
    bc_el.text = str(int(bot_count))
    lay_path = cfg_dir / "instance.xlayo"
    lay_tree.write(lay_path, encoding="utf-8", xml_declaration=True)

    # 2. Setting (.xsett) with matched simulation duration & real-time determinism
    set_tree = ET.parse(RESOURCES_DIR / "BasicInstance.xsett")
    set_root = set_tree.getroot()
    dur_el = set_root.find("SimulationDuration")
    assert dur_el is not None
    dur_el.text = str(int(round(duration_s)))
    # Ensure Mu-1000.xgenc points inside cfg_dir cleanly
    gen_el = set_root.find(".//SimpleItemConfiguration/GeneratorConfigFile")
    if gen_el is not None:
        gen_el.text = "Mu-1000.xgenc"
    set_path = cfg_dir / "instance.xsett"
    set_tree.write(set_path, encoding="utf-8", xml_declaration=True)

    # 3. Control (.xconf) matching RAWSimO.Core native XMLSerializer classes
    xsi_ns = "http://www.w3.org/2001/XMLSchema-instance"
    ET.register_namespace("xsi", xsi_ns)
    ET.register_namespace("xsd", "http://www.w3.org/2001/XMLSchema")
    ctrl_tree = ET.parse(RESOURCES_DIR / "BasicInstance.xconf")
    ctrl_root = ctrl_tree.getroot()
    old_pp = ctrl_root.find("PathPlanningConfig")
    assert old_pp is not None

    pp_specs: dict[str, tuple[str, list[tuple[str, str]]]] = {
        "Dummy": (
            "DummyPathPlanningConfiguration",
            [],
        ),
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
        "PAS": (
            "PASPathPlanningConfiguration",
            [
                ("MaxPriorities", "2"),
                ("LengthOfAWindow", "30"),
                ("UseDeadlockHandler", "true"),
            ],
        ),
        "CBS": (
            "CBSPathPlanningConfiguration",
            [
                ("SearchMethod", "BestFirst"),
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
    # Rust_Orig_SIPP & Rust_EA_CPSIPP use BasicInstance.xconf as base (and swap PathFinder in Program.cs)

    ctrl_path = cfg_dir / "instance.xconf"
    ctrl_tree.write(ctrl_path, encoding="utf-8", xml_declaration=True)
    return lay_path, set_path, ctrl_path


class RustRawsimoPlannerServer:
    """In-process TCP planner server backed by Rust `RustAdaptiveContext` (`S0` or `H4b`)."""

    def __init__(self, *, mode: str, duration_s: float = 600.0, dt_s: float = 0.25) -> None:
        self.mode = mode  # "Rust_Orig_SIPP" or "Rust_EA_CPSIPP"
        self.is_ea = mode == "Rust_EA_CPSIPP"
        self.duration_s = float(duration_s)
        self.dt_s = float(dt_s)
        self.max_horizon = int(math.ceil((duration_s + 150.0) / self.dt_s)) + 64
        self.ctx: RustAdaptiveContext | None = None
        self.adj: dict[int, list[tuple[int, float]]] = {}
        self.edge_steps: dict[tuple[int, int], int] = {}
        self.edge_dist: dict[tuple[int, int], float] = {}
        self.node_xy: dict[int, tuple[float, float]] = {}
        self.known_agvs: set[str] = set()
        self.prev_agent_state: dict[int, tuple[int, int, int]] = {}  # id -> (next_node, dest_node, stall_cnt)
        self.prev_failed_res = 0
        self.metrics: dict[str, Any] = {
            "find_paths_calls": 0,
            "agent_plan_requests": 0,
            "sipp_successes": 0,
            "dijkstra_fallbacks": 0,
            "hold_fallbacks": 0,
            "expansions_total": 0,
            "exec_events_total": 0,
            "planner_wall_s": 0.0,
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
        net = Network()
        self.node_xy.clear()
        self.adj.clear()
        self.edge_dist.clear()
        self.edge_steps.clear()
        for nd in req["nodes"]:
            nid = int(nd["id"])
            x = float(nd["x"])
            y = float(nd["y"])
            self.node_xy[nid] = (x, y)
            self.adj[nid] = []
            net.add_node(Node(str(nid), x, y, capacity=1))
        for ed in req["edges"]:
            u = int(ed["u"])
            v = int(ed["v"])
            dist = max(0.05, float(ed["distance"]))
            self.adj[u].append((v, dist))
            self.edge_dist[(u, v)] = dist
            steps = max(1, int(math.ceil((dist / max_v) / self.dt_s - 1e-9)))
            self.edge_steps[(u, v)] = steps
            net.add_edge(Edge(str(u), str(v), dist, capacity=1))
        self.ctx = RustAdaptiveContext(
            net,
            max_speed=max_v,
            dt=self.dt_s,
            spatial_radius_l=1,
            temporal_radius_t=1,
            slot_delta=4,
            max_horizon=self.max_horizon,
        )
        return {"ok": True, "nodes": len(req["nodes"]), "edges": len(req["edges"])}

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
                    h = math.hypot(vx - gx, vy - gy)
                    heapq.heappush(pq, (ng + h, ng, v))
        return None

    def _reserve_rawsimo_pts(self, agv_id: str, pts: list[tuple[str, int]]) -> None:
        assert self.ctx is not None
        if not pts:
            return
        self.known_agvs.add(agv_id)
        self.ctx.reserve_step_points_indexed(agv_id, pts)
        if self.is_ea:
            self.ctx.add_agv_path(agv_id, pts, horizon=min(self.max_horizon, pts[-1][1] + 40))

    def _handle_plan(self, req: dict[str, Any]) -> dict[str, Any]:
        assert self.ctx is not None
        t0 = time.perf_counter()
        self.metrics["find_paths_calls"] += 1
        cur_time = float(req.get("current_time", 0.0))
        now_step = max(0, int(round(cur_time / self.dt_s)))
        if self.metrics["find_paths_calls"] % 8 == 0:
            self.ctx.purge_before(max(0, now_step - 4))

        # Preserve ExecDensityField across calls by releasing specific AGVs rather than ctx.clear()
        for agv in list(self.known_agvs):
            self.ctx.release_agv(agv)

        locked_raw: set[int] = {int(n) for n in req.get("locked_nodes", ())}
        obstacle_raw: set[int] = {int(n) for n in req.get("obstacle_nodes", ())}
        fixed_agents = list(req.get("fixed_agents", ()))
        movable_agents = list(req.get("movable_agents", ()))

        # Keep fixed bots reserved cleanly (do not block destinations of incoming bots if already handled)
        fixed_nodes: set[int] = set()
        for fa in fixed_agents:
            f_node = int(fa["next_node"])
            fixed_nodes.add(f_node)
            fid = f"fixed_{int(fa['id'])}"
            self.known_agvs.add(fid)
            self.ctx.reserve_node(str(f_node), Interval(now_step, now_step + 12), fid)

        active_terminals: set[int] = set()
        for ma in movable_agents:
            active_terminals.add(int(ma["next_node"]))
            active_terminals.add(int(ma["dest_node"]))

        locked_for_plan = locked_raw - active_terminals
        for l_nd in locked_for_plan:
            self.known_agvs.add("__LOCKED__")
            self.ctx.reserve_node(str(l_nd), Interval(now_step, now_step + 320), "__LOCKED__")

        # Reserve ongoing committed in-flight transitions under each bot's OWN agv_id
        for ma in movable_agents:
            bid = int(ma["id"])
            agv_id = f"bot_{bid}"
            self.known_agvs.add(agv_id)
            for iv in ma.get("res_nodes", ()):
                rn = int(iv["node"])
                rs = max(now_step, int(math.floor(float(iv["start"]) / self.dt_s)))
                re_ = max(rs + 1, int(math.ceil(float(iv["end"]) / self.dt_s - 1e-9)))
                self.ctx.reserve_node(str(rn), Interval(rs, re_), agv_id)

        # Execution-aware persistence signal (EA_CPSIPP only): stall persistence & failed reservations
        failed_total = int(req.get("failed_reservations", 0))
        failed_delta = max(0, failed_total - self.prev_failed_res)
        self.prev_failed_res = failed_total
        stall_map: dict[int, int] = {}
        waiting_bots: list[int] = []
        for ma in movable_agents:
            bid = int(ma["id"])
            nn = int(ma["next_node"])
            dn = int(ma["dest_node"])
            has_inflight = len(ma.get("res_nodes", ())) > 0
            p_nn, p_dn, p_cnt = self.prev_agent_state.get(bid, (-1, -1, 0))
            if not has_inflight and nn == p_nn and dn == p_dn:
                cnt = p_cnt + 1
            else:
                cnt = 0
            self.prev_agent_state[bid] = (nn, dn, cnt)
            stall_map[bid] = cnt
            if not has_inflight:
                waiting_bots.append(nn)

        if self.is_ea:
            self.ctx.exec_decay(0.82)
            for ma in movable_agents:
                bid = int(ma["id"])
                nn = int(ma["next_node"])
                if stall_map[bid] >= 2:
                    self.ctx.exec_add(str(nn), now_step, 0.85, horizon_slots=3)
                    self.metrics["exec_events_total"] += 1
            if failed_delta > 0 and waiting_bots:
                for wn in set(waiting_bots):
                    self.ctx.exec_add(str(wn), now_step, min(1.8, 0.45 * failed_delta), horizon_slots=3)
                    self.metrics["exec_events_total"] += 1

        def _heur_dist(a: dict[str, Any]) -> float:
            ax, ay = self.node_xy.get(int(a["next_node"]), (0.0, 0.0))
            dx, dy = self.node_xy.get(int(a["dest_node"]), (0.0, 0.0))
            return math.hypot(dx - ax, dy - ay)

        loaded_bots = [a for a in movable_agents if not bool(a["can_tunnel"])]
        empty_bots = [a for a in movable_agents if bool(a["can_tunnel"])]

        if self.is_ea:
            loaded_bots.sort(key=lambda a: (-stall_map[int(a["id"])], -_heur_dist(a), int(a["id"])))
            empty_bots.sort(key=lambda a: (-stall_map[int(a["id"])], -_heur_dist(a), int(a["id"])))
        else:
            loaded_bots.sort(key=lambda a: int(a["id"]))
            empty_bots.sort(key=lambda a: int(a["id"]))

        paths_out: dict[str, list[dict[str, Any]]] = {}
        horizon_limit = min(self.max_horizon - 2, now_step + 480)

        def _plan_group(group: list[dict[str, Any]], avoid_pods: bool) -> None:
            if avoid_pods:
                pod_block = obstacle_raw - active_terminals
                self.known_agvs.add("__POD__")
                for p_nd in pod_block:
                    self.ctx.reserve_node(str(p_nd), Interval(now_step, now_step + 320), "__POD__")
            for a in group:
                bid = int(a["id"])
                agv_id = f"bot_{bid}"
                sn = int(a["next_node"])
                dn = int(a["dest_node"])
                arr_t = float(a.get("arrival_time", cur_time))
                s_step = max(now_step, int(math.ceil(arr_t / self.dt_s - 1e-9)))
                self.metrics["agent_plan_requests"] += 1

                # Releasing only future steps while preserving ongoing move? Plan starts AT (sn, s_step)
                pl = None
                dep_used = s_step
                delays = (0, 2, 4) if self.is_ea else (0, 2)
                for dly in delays:
                    dep_try = min(horizon_limit - 8, s_step + dly)
                    cand = self.ctx.plan_leg(
                        str(sn),
                        str(dn),
                        dep_try,
                        agv_id,
                        min(horizon_limit, dep_try + 320),
                        mode=2 if self.is_ea else 1,
                        alpha=1.0,
                        beta=0.45 if self.is_ea else 0.0,
                        gamma_cps=2.6 if self.is_ea else 0.0,
                        gamma_exec=1.4 if self.is_ea else 0.0,
                        time_varying=self.is_ea,
                        use_exec=self.is_ea,
                        multi_dep_k=4 if self.is_ea else 1,
                        pareto_labels=3 if self.is_ea else 1,
                        bottleneck_boost=1.25 if self.is_ea else 1.0,
                        goal_park_steps=1,
                        max_expansions=4500,
                        exact_wait_dom=self.is_ea,
                        event_driven_dep=True,
                        adaptive_k=False,
                        deadline_us=0,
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
                    # Reserve into Rust reservation table + congestion field
                    pts: list[tuple[str, int]] = []
                    for k in range(len(wn) - 1):
                        u_nd, v_nd = wn[k], wn[k + 1]
                        t_arr_u = ws[k] if k > 0 else s_step
                        e_st = self.edge_steps.get((u_nd, v_nd), 1)
                        t_dep_u = max(t_arr_u, ws[k + 1] - e_st)
                        for tk in range(t_arr_u, t_dep_u + 1):
                            pts.append((str(u_nd), tk))
                    pts.append((str(wn[-1]), ws[-1]))
                    self._reserve_rawsimo_pts(agv_id, pts)

                    actions: list[dict[str, Any]] = []
                    for k in range(len(wn) - 1):
                        u_nd, v_nd = wn[k], wn[k + 1]
                        t_arr_u = ws[k] if k > 0 else s_step
                        e_st = self.edge_steps.get((u_nd, v_nd), 1)
                        t_dep_u = max(t_arr_u, ws[k + 1] - e_st)
                        wait_s = max(0.0, float(t_dep_u - t_arr_u) * self.dt_s)
                        actions.append({"node": u_nd, "wait_s": round(wait_s, 3)})
                    actions.append({"node": wn[-1], "wait_s": 0.0})
                    paths_out[str(bid)] = actions
                else:
                    # Static Dijkstra fallback respecting locks + pods + fixed stops
                    static_blk = set(locked_for_plan) | fixed_nodes
                    if avoid_pods:
                        static_blk |= (obstacle_raw - active_terminals)
                    spath = self._dijkstra_static(sn, dn, static_blk)
                    if spath is None and fixed_nodes:
                        # Relax fixed_nodes if temporarily blocking a chokepoint; never unblock locked/pods unless forced
                        blk2 = set(locked_for_plan) | (obstacle_raw - active_terminals if avoid_pods else set())
                        spath = self._dijkstra_static(sn, dn, blk2)
                    if spath is not None and len(spath) >= 1:
                        self.metrics["dijkstra_fallbacks"] += 1
                        cur_s = s_step + 1
                        pts = [(str(sn), s_step), (str(sn), cur_s)]
                        for k in range(len(spath) - 1):
                            cur_s += self.edge_steps.get((spath[k], spath[k + 1]), 1)
                            pts.append((str(spath[k + 1]), cur_s))
                        self._reserve_rawsimo_pts(agv_id, pts)
                        actions = [{"node": spath[0], "wait_s": round(self.dt_s, 3)}]
                        for nd_i in spath[1:]:
                            actions.append({"node": int(nd_i), "wait_s": 0.0})
                        paths_out[str(bid)] = actions
                    else:
                        self.metrics["hold_fallbacks"] += 1
                        paths_out[str(bid)] = [{"node": sn, "wait_s": 0.5}]

            if avoid_pods:
                self.ctx.release_agv("__POD__")

        _plan_group(loaded_bots, avoid_pods=True)
        _plan_group(empty_bots, avoid_pods=False)

        self.metrics["planner_wall_s"] += time.perf_counter() - t0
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
                req = json.loads(s)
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
                writer.write(json.dumps(resp) + "\n")
                writer.flush()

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


def run_single_native_episode(
    *,
    method: str,
    scenario: str,
    bot_count: int,
    seed: int,
    duration_s: float = 600.0,
    work_dir: pathlib.Path,
) -> dict[str, Any]:
    lay, xsett, xconf = _make_variant_configs(
        work_dir=work_dir, method=method, bot_count=bot_count, duration_s=duration_s
    )
    stats_dir = work_dir / f"stats_{scenario}_{method}_s{seed}"
    stats_dir.mkdir(parents=True, exist_ok=True)

    server: RustRawsimoPlannerServer | None = None
    if method.startswith("Rust_"):
        server = RustRawsimoPlannerServer(mode=method, duration_s=duration_s, dt_s=0.25)

    try:
        cmd = [
            str(DOTNET_EXE),
            "exec",
            str(NATIVE_DLL),
            "--layout",
            str(lay),
            "--setting",
            str(xsett),
            "--control",
            str(xconf),
            "--method",
            method,
            "--seed",
            str(int(seed)),
            "--stats-dir",
            str(stats_dir),
        ]
        if server is not None:
            cmd.extend(["--planner-host", "127.0.0.1", "--planner-port", str(server.port)])

        t0 = time.perf_counter()
        proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, check=False, timeout=180)
        wall_s = time.perf_counter() - t0
        if proc.returncode != 0:
            raise RuntimeError(
                f"RAWSimONativeBackend failed ({scenario}, {method}, seed={seed}, rc={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout[-1200:]}\nSTDERR:\n{proc.stderr[-1200:]}"
            )

        payload: dict[str, Any] | None = None
        for ln in proc.stdout.splitlines():
            if ln.startswith("NATIVE_RESULT_JSON:"):
                payload = json.loads(ln[len("NATIVE_RESULT_JSON:") :].strip())
                break
        if payload is None:
            raise RuntimeError(f"Missing NATIVE_RESULT_JSON in stdout:\n{proc.stdout[-1200:]}")

        row = {
            "scenario": scenario,
            "method": method,
            "bot_count": int(bot_count),
            "seed": int(seed),
            "duration_s": float(duration_s),
            "wall_s": round(wall_s, 4),
            **payload,
        }
        if server is not None:
            row["rust_bridge_metrics"] = dict(server.metrics)
        return row
    finally:
        if server is not None:
            server.close()


def run_benchmark(seeds: list[int] | None = None, duration_s: float = 600.0) -> dict[str, Any]:
    NATIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    _build_native_backend()
    seeds = seeds or [101, 102, 103]
    scenarios = [
        ("RMFS_Basic_16Bots", 16),
        ("RMFS_Dense_28Bots", 28),
    ]

    records: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="rawsimo_native_") as tmp:
        work_dir = pathlib.Path(tmp)
        for scen_name, n_bots in scenarios:
            for method in BASELINE_METHODS:
                for sd in seeds:
                    rec = run_single_native_episode(
                        method=method,
                        scenario=scen_name,
                        bot_count=n_bots,
                        seed=sd,
                        duration_s=duration_s,
                        work_dir=work_dir,
                    )
                    records.append(rec)
                    print(
                        f"[{scen_name}] {method:15s} s={sd} | bundles={rec['bundles_handled']:3d} "
                        f"items={rec['items_handled']:3d} col={rec['collisions']:2d} "
                        f"fail_res={rec['failed_reservations']:4d} dist={rec['distance_traveled_m']:.1f}m "
                        f"pp={rec['path_planning_overall_s']:.3f}s wall={rec['wall_s']:.2f}s",
                        flush=True,
                    )

    summary_rows: list[dict[str, Any]] = []
    for scen_name, n_bots in scenarios:
        for method in BASELINE_METHODS:
            sub = [r for r in records if r["scenario"] == scen_name and r["method"] == method]
            n = max(1, len(sub))
            avg_bundles = sum(r["bundles_handled"] for r in sub) / n
            avg_items = sum(r["items_handled"] for r in sub) / n
            avg_orders = sum(r["orders_handled"] for r in sub) / n
            total_col = sum(r["collisions"] for r in sub)
            avg_fail_res = sum(r["failed_reservations"] for r in sub) / n
            avg_dist = sum(r["distance_traveled_m"] for r in sub) / n
            avg_pp_s = sum(r["path_planning_overall_s"] for r in sub) / n
            avg_wall_s = sum(r["wall_s"] for r in sub) / n
            sipp_rate = None
            bridge_subs = [r["rust_bridge_metrics"] for r in sub if "rust_bridge_metrics" in r]
            if bridge_subs:
                reqs = sum(m["agent_plan_requests"] for m in bridge_subs)
                succs = sum(m["sipp_successes"] for m in bridge_subs)
                sipp_rate = round(succs / max(1, reqs), 4)
            summary_rows.append(
                {
                    "scenario": scen_name,
                    "bot_count": n_bots,
                    "method": method,
                    "n_seeds": len(sub),
                    "avg_bundles_handled": round(avg_bundles, 2),
                    "avg_items_handled": round(avg_items, 2),
                    "avg_orders_handled": round(avg_orders, 2),
                    "total_collisions": int(total_col),
                    "avg_failed_reservations": round(avg_fail_res, 2),
                    "avg_distance_traveled_m": round(avg_dist, 2),
                    "avg_path_planning_s": round(avg_pp_s, 4),
                    "avg_wall_s": round(avg_wall_s, 3),
                    "rust_sipp_success_rate": sipp_rate,
                }
            )

    report = {
        "benchmark": "RAWSimO.Core Native RMFS Pod-Picking Benchmark",
        "resource_base": str(RESOURCES_DIR / "BasicInstance.{xlayo,xsett,xconf}"),
        "seeds": seeds,
        "duration_s": float(duration_s),
        "native_dll_sha256": hashlib.sha256(NATIVE_DLL.read_bytes()).hexdigest(),
        "summary": summary_rows,
        "episodes": records,
    }
    json_path = NATIVE_OUT_DIR / "rawsimo_native_backend_report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# Phase III.2: Genuine RAWSim-O Native RMFS Backend Comparison",
        "",
        f"- **Engine**: `RAWSimO.Core.Control.SimulationExecutor.Execute` (real RMFS pods, orders, replenishment, pick stations, reservation table)",
        f"- **Base Layout/Setting**: `Tests/RAWSimO.Core.Tests/Resources/BasicInstance.{{xlayo,xsett,xconf}}` (`duration={int(duration_s)}s`, `seeds={seeds}`)",
        f"- **External Adapter**: `TcpBridgePathFinder : PathFinder` (`PathManager.PathFinder` plugin driving native Rust `RustAdaptiveContext`)",
        "",
        "| Scenario | Method | Bundles | Items | Orders | Collisions (Total) | Failed Res (Avg) | Dist (m) | PlanTime (s) | Wall (s) | SIPP Succ |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary_rows:
        ss = "-" if r["rust_sipp_success_rate"] is None else f"{r['rust_sipp_success_rate']*100:.1f}%"
        md_lines.append(
            f"| {r['scenario']} | `{r['method']}` | {r['avg_bundles_handled']:.2f} | {r['avg_items_handled']:.2f} | "
            f"{r['avg_orders_handled']:.2f} | {r['total_collisions']} | {r['avg_failed_reservations']:.1f} | "
            f"{r['avg_distance_traveled_m']:.1f} | {r['avg_path_planning_s']:.4f} | {r['avg_wall_s']:.2f} | {ss} |"
        )
    md_path = NATIVE_OUT_DIR / "rawsimo_native_backend_report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RAWSim-O native RMFS benchmark + Rust EA-CPSIPP adapter.")
    parser.add_argument("--seeds", type=str, default="101,102,103")
    parser.add_argument("--duration", type=float, default=600.0)
    args = parser.parse_args()
    seeds = [int(x.strip()) for x in args.seeds.split(",") if x.strip()]
    rep = run_benchmark(seeds=seeds, duration_s=float(args.duration))
    print(f"Wrote {NATIVE_OUT_DIR / 'rawsimo_native_backend_report.md'} ({len(rep['episodes'])} episodes).")


if __name__ == "__main__":
    main()
