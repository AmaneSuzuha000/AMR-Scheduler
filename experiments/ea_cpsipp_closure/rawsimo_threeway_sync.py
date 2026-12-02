"""Phase II (`IF-EA-CPSIPP-FINAL-CONFIRMATION-AND-RAWSIMO-01`): 3-Way Live Loop (`Python/Rust <-> Gazebo 11 ODE -> RAWSim-O WPF`).

Connects:
  1. End 1 (`Python / Rust Brain`): `EA-CPSIPP` (`H4b` / `PartialCone` / `PhysicalPDG` / `AdaptiveTrafficShieldProxy`)
     + frozen PyTorch `IDEA_A_SeqPPO` & `IDEA_E_SafeSpeedGate_PPO` (directly gating wheel speeds `v_cmd`).
  2. End 2 (`WSL Gazebo 11.10.2 ODE`): `AmrClosedLoopPlugin` pure `SetLinearVel`/`SetAngularVel` (`0 SetWorldPose`).
  3. End 3 (`RAWSim-O WPF Console` over TCP `8770`): Real-time JSONL `hello` / `frame` (`PoseSource.GAZEBO`,
     `"frame_id": "network"`, full `adaptive_telemetry` with PDG edges, PartialCone scopes, RL decisions,
     shield interventions, and online replans) + live Win32 `PrintWindow` WPF screenshots & frame logs.
"""

from __future__ import annotations

import json
import math
import os
import pathlib
import pickle
import socket
import subprocess
import sys
import threading
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.reservation import Interval
from amr_sched.stream import SCHEMA_VERSION, PoseSource
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR, get_peak_rss_mb
from experiments.ea_cpsipp_closure.gazebo_closed_loop_l3b import (
    GAZEBO_CLOSED_LOOP_CPP,
    WSL_RELAY_PY,
    _build_l3b_graph_and_scenario,
    _win_to_wsl,
    _write_l3b_world_template,
)
from experiments.ea_cpsipp_closure.genuine_rl_discovery import _np_mlp_forward
from experiments.res_guided_avoidance.geometry_and_shield import wrap_pi
from tools.live_bridge.capture_wpf_window import capture_hwnd, find_main_hwnd
from tools.scene_to_rawsimo import render_control, render_settings

P0_OUT_DIR: pathlib.Path = ROOT / "out" / "rawsimo_p0_threeway"


def export_l3b_rawsimo_instance(out_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path]:
    """Generate matching `.xinst/.xsett/.xconf` for the L3b metric warehouse so WPF draws aligned topology."""
    net, _, _, _ = _build_l3b_graph_and_scenario("GZ_Corridor_HeadOn")
    wp_id = {nid: i + 1 for i, nid in enumerate(sorted(net.nodes.keys()))}
    out_dir.mkdir(parents=True, exist_ok=True)
    inst_p = out_dir / "l3b_warehouse.xinst"
    sett_p = out_dir / "l3b_warehouse.xsett"
    conf_p = out_dir / "l3b_warehouse.xconf"

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<Instance xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" Name="l3b_warehouse">',
        "  <Bots>",
        '    <Bot ID="0" PodTransferTime="3" MaxAcceleration="0.5" MaxDeceleration="0.5" MaxVelocity="1.2" TurnSpeed="5.5" CollisionPenaltyTime="0.5" X="0" Y="2.8" Radius="0.45" Orientation="0" Tier="0" />',
        "  </Bots>",
        "  <Pods>",
        "  </Pods>",
        "  <Elevators />",
        "  <InputStations>",
        '    <InputStation ID="0" X="0" Y="2.8" Radius="0.3" Tier="0" Capacity="100" ItemBundleTransferTime="2"><Queues /></InputStation>',
        "  </InputStations>",
        "  <OutputStations>",
        '    <OutputStation ID="0" X="11.2" Y="2.8" Radius="0.3" Tier="0" Capacity="20" ItemTransferTime="2"><Queues /></OutputStation>',
        "  </OutputStations>",
        "  <Tiers>",
        '    <Tier ID="0" Length="12.6" Width="7.0" RelativePositionX="0" RelativePositionY="0" RelativePositionZ="0" />',
        "  </Tiers>",
        "  <Waypoints>",
    ]
    for nid in sorted(net.nodes.keys()):
        nd = net.node(nid)
        in_idx = 0 if nid == "N_0_1" else -1
        out_idx = 0 if nid == "N_4_1" else -1
        rest = "true" if nid in ("N_0_0", "N_4_0", "N_0_2", "N_4_2") else "false"
        lines.append(
            f'    <Waypoint ID="{wp_id[nid]}" X="{nd.x:.3f}" Y="{nd.y:.3f}" Tier="0" OutputStation="{out_idx}" '
            f'InputStation="{in_idx}" Elevator="-1" Pod="-1" PodStorageLocation="{rest}" IsQueueWaypoint="false">'
        )
        lines.append("      <Paths>")
        for oe in net.out_edges(nid):
            lines.append(f"        <Waypoint>{wp_id[oe.dst]}</Waypoint>")
        lines.append("      </Paths>")
        lines.append("    </Waypoint>")
    lines.extend(["  </Waypoints>", "  <Semaphores />", "</Instance>"])
    inst_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    sett_p.write_text(render_settings("l3b_warehouse"), encoding="utf-8")
    conf_p.write_text(render_control("l3b_warehouse"), encoding="utf-8")
    xgenc = ROOT / "Material" / "Resources" / "ItemGenMinimalistic.xgenc"
    if xgenc.exists():
        import shutil
        shutil.copy2(xgenc, out_dir / "ItemGenMinimalistic.xgenc")
    return inst_p, sett_p, conf_p


class _LiveFleetTcpBroadcaster:
    """Minimal TCP JSONL server speaking exact port 8770 schema (`hello` -> `frame*` -> `done`)."""

    def __init__(self, hello_obj: dict[str, Any], log_jsonl: pathlib.Path) -> None:
        self.hello_obj = hello_obj
        self.log_jsonl = log_jsonl
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(4)
        self._srv.settimeout(0.25)
        self.port = int(self._srv.getsockname()[1])
        self._clients: list[socket.socket] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.accepted_clients = 0
        self.sent_frames = 0
        self._log_fh = log_jsonl.open("w", encoding="utf-8")
        self._hello_line = (json.dumps(hello_obj, separators=(",", ":")) + "\n").encode("utf-8")
        self._log_fh.write(self._hello_line.decode("utf-8"))
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
                conn.sendall(self._hello_line)
                with self._lock:
                    self._clients.append(conn)
                    self.accepted_clients += 1
            except socket.timeout:
                continue
            except OSError:
                break

    def wait_for_client(self, timeout_s: float = 12.0) -> bool:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout_s:
            with self._lock:
                if self._clients:
                    return True
            time.sleep(0.05)
        return False

    def publish(self, obj: dict[str, Any]) -> None:
        line = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
        self._log_fh.write(line.decode("utf-8"))
        self._log_fh.flush()
        with self._lock:
            alive = []
            for c in self._clients:
                try:
                    c.sendall(line)
                    alive.append(c)
                except OSError:
                    try:
                        c.close()
                    except Exception:
                        pass
            self._clients = alive
        if obj.get("type") == "frame":
            self.sent_frames += 1

    def close(self) -> None:
        self._stop.set()
        try:
            self._srv.close()
        except Exception:
            pass
        with self._lock:
            for c in self._clients:
                try:
                    c.close()
                except Exception:
                    pass
            self._clients.clear()
        self._log_fh.close()


def run_threeway_episode(
    gz_dir: pathlib.Path,
    relay_wsl: str,
    plugin_so_wsl: str,
    sc_name: str,
    arm: str,
    rl_bundle: dict[str, Any] | None,
    *,
    stream_dir: pathlib.Path | None = None,
    launch_wpf: bool = False,
    wpf_assets: tuple[pathlib.Path, pathlib.Path, pathlib.Path] | None = None,
) -> dict[str, Any]:
    """Run live 3-way loop: Gazebo ODE physics <-> EA-CPSIPP+RL+Shield -> port 8770 -> RAWSim-O WPF."""
    net, robot_specs, walls, has_intr = _build_l3b_graph_and_scenario(sc_name)
    max_iters = 2000
    w_tmpl = gz_dir / f"{sc_name}_{arm}_tmpl.world"
    _write_l3b_world_template(w_tmpl, plugin_so_wsl, robot_specs, net, walls, has_intr, max_iters)

    ctx = RustAdaptiveContext(net, max_speed=0.95, dt=1.0, spatial_radius_l=1, temporal_radius_t=1, slot_delta=2, max_horizon=120)
    routes: dict[str, list[str]] = {}
    route_pts: dict[str, list[tuple[str, int]]] = {}
    r_idx: dict[str, int] = {r[0]: 0 for r in robot_specs}
    goal_of: dict[str, str] = {r[0]: r[2] for r in robot_specs}
    spd_cap: dict[str, float] = {r[0]: r[3] for r in robot_specs}
    reached: dict[str, bool] = {r[0]: False for r in robot_specs}
    reach_t: dict[str, float] = {}
    stalled_ticks: dict[str, int] = {r[0]: 0 for r in robot_specs}
    last_replan_t: dict[str, float] = {r[0]: -9.0 for r in robot_specs}
    prev_xy: dict[str, tuple[float, float]] = {}
    pose_hist: dict[str, list[tuple[float, float, float]]] = {}
    trails: dict[str, list[list[float]]] = {r[0]: [] for r in robot_specs}
    online_replans = 0
    rl_a_calls = 0
    rl_e_calls = 0
    rl_e_hist = {0: 0, 1: 0, 2: 0}
    last_rl_actions: dict[str, dict[str, Any]] = {}

    def _plan_for(rid: str, start_n: str, t_tick: int, exec_block_node: str | None = None, rx: float | None = None, ry: float | None = None) -> tuple[list[str], int] | None:
        nonlocal online_replans, rl_a_calls
        old_pts = route_pts.get(rid)
        ctx.release_agv(rid)
        ctx.reserve_node(start_n, Interval(t_tick, t_tick + 2), rid)
        temp_blk = f"__BLK_{rid}__"
        ctx.release_agv(temp_blk)
        if exec_block_node and exec_block_node != start_n and exec_block_node != goal_of[rid]:
            ctx.exec_add(exec_block_node, t_tick, 8.0, horizon_slots=8)
            ctx.reserve_node(exec_block_node, Interval(t_tick, t_tick + 12), temp_blk)
        mode_c = 1 if arm == "Orig_SIPP" else 2
        tv = arm != "Orig_SIPP"
        use_ex = arm in ("EA_CPSIPP_Det", "EA_CPSIPP_RL")
        if arm == "EA_CPSIPP_RL" and rl_bundle and "actor_a" in rl_bundle:
            st_f = np.asarray([1.0, ctx.slot_phi(start_n, t_tick), 0.5, 0.2, 0.1, spd_cap[rid], 1.0 if has_intr else 0.0, 0.5, 0.5], dtype=float)
            act_a = int(np.argmax(_np_mlp_forward(rl_bundle["actor_a"], st_f)))
            rl_a_calls += 1
            pareto_l = 1 if act_a == 0 else (2 if act_a == 1 else 3)
            last_rl_actions[rid] = {"policy": "IDEA_A_PPO", "action": act_a, "label": f"ModeK{pareto_l}", "speed_mult": None}
        else:
            pareto_l = 1 if arm == "Orig_SIPP" else 3
        pl = ctx.plan_leg(start_n, goal_of[rid], t_tick, rid, min(119, t_tick + 80), mode=mode_c, alpha=1.0, beta=0.5 if tv else 0.0, gamma_cps=3.0, gamma_exec=2.5 if use_ex else 0.0, time_varying=tv, use_exec=use_ex, multi_dep_k=3 if tv else 1, pareto_labels=pareto_l, bottleneck_boost=1.4 if tv else 1.0, goal_park_steps=1, max_expansions=3000, exact_wait_dom=True)
        ctx.release_agv(temp_blk)
        if pl is not None and pl.nodes:
            online_replans += 1
            pts = [(start_n, t_tick)] + [(n, int(s)) for n, s in zip(pl.nodes, pl.arrival_steps)]
            route_pts[rid] = pts
            ctx.reserve_step_points_indexed(rid, pts, park_until=119)
            ctx.add_agv_path(rid, pts, horizon=120)
            w_n = [start_n]
            for nd_i in pl.nodes:
                if w_n[-1] != nd_i:
                    w_n.append(nd_i)
            init_idx = 0
            if rx is not None and ry is not None and len(w_n) >= 2:
                n0, n1 = net.node(w_n[0]), net.node(w_n[1])
                dx, dy = n1.x - n0.x, n1.y - n0.y
                seg2 = dx * dx + dy * dy
                if seg2 > 1e-6 and ((rx - n0.x) * dx + (ry - n0.y) * dy) / seg2 > 0.15:
                    init_idx = 1
            return w_n, init_idx
        if old_pts:
            ctx.reserve_step_points_indexed(rid, old_pts, park_until=119)
            return None
        return [start_n], 0

    for rid, st_n, _gl_n, _ in robot_specs:
        res_init = _plan_for(rid, st_n, 0)
        routes[rid], r_idx[rid] = res_init if res_init is not None else ([st_n], 0)
        online_replans = 0

    broadcaster: _LiveFleetTcpBroadcaster | None = None
    wpf_proc: subprocess.Popen[str] | None = None
    wpf_imgs: list[str] = []
    if stream_dir is not None:
        stream_dir.mkdir(parents=True, exist_ok=True)
        hello_obj = {
            "type": "hello",
            "schema": SCHEMA_VERSION,
            "source": "rawsimo_p0_threeway",
            "network": {
                "nodes": [{"id": n.node_id, "kind": "intersection", "capacity": 1, "x": n.x, "y": n.y} for n in net.nodes.values()],
                "edges": [{"u": u, "v": v, "src": u, "dst": v, "w": e.length, "length": e.length, "capacity": 1} for (u, v), e in net.edges.items()],
            },
            "meta": {"n_tasks": len(robot_specs), "n_agvs": len(robot_specs), "dt": 0.25, "agv_ids": [r[0] for r in robot_specs], "scenario": sc_name, "arm": arm},
        }
        broadcaster = _LiveFleetTcpBroadcaster(hello_obj, stream_dir / f"{sc_name}_{arm}_stream.jsonl")
        if launch_wpf and wpf_assets is not None:
            viz_dll = ROOT / "RAWSimO.Visualization" / "bin" / "Release" / "net6.0-windows" / "RAWSimO.Visualization.dll"
            dn_exe = pathlib.Path(os.environ.get("USERPROFILE", "")) / ".dotnet" / "dotnet.exe"
            if viz_dll.exists() and dn_exe.exists():
                env_w = os.environ.copy()
                env_w["AMR_WPF_SOFTWARE"] = "1"
                env_w["DOTNET_ROOT"] = str(dn_exe.parent)
                cmd_w = [
                    str(dn_exe), str(viz_dll),
                    "--map", str(wpf_assets[0].resolve()),
                    "--setting", str(wpf_assets[1].resolve()),
                    "--control", str(wpf_assets[2].resolve()),
                    "--schedule", f"127.0.0.1:{broadcaster.port}",
                ]
                wpf_proc = subprocess.Popen(cmd_w, cwd=str(viz_dll.parent), env=env_w)
                broadcaster.wait_for_client(timeout_s=15.0)
                time.sleep(0.8)

    log_wsl = _win_to_wsl(gz_dir / f"p0_3way_{sc_name}_{arm}.log")
    proc = subprocess.Popen(
        ["wsl", "-d", "Ubuntu", "--", "python3", relay_wsl, _win_to_wsl(w_tmpl), str(max_iters), log_wsl],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1,
    )
    t0 = time.perf_counter()
    last_state: dict[str, Any] = {}
    wpf_hwnd: int | None = None
    step_num = 0
    try:
        assert proc.stdout is not None and proc.stdin is not None
        for _ in range(250):
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if not line.startswith("{"):
                continue
            msg = json.loads(line)
            if msg.get("done"):
                break
            last_state = msg
            step_num += 1
            sim_t = float(msg["sim_t"])
            t_tick = int(round(sim_t))
            models = msg.get("models", {})
            intr_xy = tuple(models["INTR_0"][:2]) if ("INTR_0" in models) else None

            delay_steps = 2 if sc_name in ("GZ_Intersection_Cross", "GZ_Delay_Service_Cascade") else 0
            obs_xy: dict[str, tuple[float, float]] = {}
            for rid, _, _, _ in robot_specs:
                if rid not in models:
                    continue
                rx, ry, ryaw = float(models[rid][0]), float(models[rid][1]), float(models[rid][2])
                hist = pose_hist.setdefault(rid, [])
                hist.append((rx, ry, ryaw))
                obs_xy[rid] = hist[max(0, len(hist) - 1 - delay_steps)][:2]
                trails[rid].append([round(rx, 4), round(ry, 4)])
                if len(trails[rid]) > 240:
                    trails[rid] = trails[rid][-240:]

            cmd_dict: dict[str, list[float]] = {}
            if has_intr and intr_xy is not None:
                if sim_t < 4.5 and intr_xy[1] > 2.85:
                    cmd_dict["INTR_0"] = [0.65, 0.0]
                elif sim_t >= 38.0 and intr_xy[1] < 4.3:
                    cmd_dict["INTR_0"] = [-0.65, 0.0]
                else:
                    cmd_dict["INTR_0"] = [0.0, 0.0]
                if arm != "Orig_SIPP":
                    ctx.release_agv("__INTR__")
                    intr_nd = min(net.nodes.values(), key=lambda n: math.hypot(n.x - intr_xy[0], n.y - intr_xy[1]))
                    if math.hypot(intr_nd.x - intr_xy[0], intr_nd.y - intr_xy[1]) < 1.30:
                        ctx.reserve_node(intr_nd.node_id, Interval(t_tick, t_tick + 16), "__INTR__")
                        ctx.exec_add(intr_nd.node_id, t_tick, 8.0, horizon_slots=8)

            pdg_edges: list[dict[str, Any]] = []
            partial_cones: dict[str, list[str]] = {}
            shield_ints: dict[str, str] = {}
            step_replans: list[dict[str, Any]] = []
            agvs_frame: list[dict[str, Any]] = []
            holds_map: dict[str, list[str]] = {}

            for rid, _, _, _ in robot_specs:
                if rid not in models:
                    continue
                rx, ry, ryaw, rvx, rwz = [float(x) for x in models[rid]]
                gn = net.node(goal_of[rid])
                near_nd = min(net.nodes.values(), key=lambda n: math.hypot(n.x - rx, n.y - ry)).node_id
                holds_map.setdefault(near_nd, []).append(rid)

                if reached[rid] or math.hypot(rx - gn.x, ry - gn.y) < 0.72:
                    if not reached[rid]:
                        reached[rid] = True
                        reach_t[rid] = round(sim_t, 2)
                        ctx.reserve_node(goal_of[rid], Interval(t_tick, 120), rid)
                    cmd_dict[rid] = [0.0, 0.0]
                    agvs_frame.append({
                        "agv_id": rid,
                        "pose": {"agv_id": rid, "node": goal_of[rid], "progress": 0.0, "source": PoseSource.GAZEBO.value, "timestamp": round(sim_t, 2), "x": rx, "y": ry, "yaw": ryaw, "available": True, "frame_id": "network"},
                        "state": "idle", "task_id": f"T_{rid}", "path": [goal_of[rid]],
                    })
                    continue

                rt = routes[rid]
                while r_idx[rid] + 1 < len(rt):
                    wn = net.node(rt[r_idx[rid]])
                    if math.hypot(wn.x - rx, wn.y - ry) < 0.75:
                        r_idx[rid] += 1
                    else:
                        break
                tgt = net.node(rt[r_idx[rid]])
                ang_err = wrap_pi(math.atan2(tgt.y - ry, tgt.x - rx) - ryaw)
                is_service_pause = (sc_name == "GZ_Delay_Service_Cascade" and rid == "R_00" and 3.0 <= sim_t <= 6.5)

                blk_node = None
                if intr_xy is not None and arm != "Orig_SIPP":
                    for k_nd in rt[r_idx[rid]:r_idx[rid] + 3]:
                        kn = net.node(k_nd)
                        if math.hypot(kn.x - intr_xy[0], kn.y - intr_xy[1]) < 1.30:
                            blk_node = k_nd
                            pdg_edges.append({"blocker": "INTR_0", "blocked": rid, "node": k_nd})
                            break

                px, py = prev_xy.get(rid, (rx, ry))
                if abs(ang_err) <= 0.65 and not is_service_pause and math.hypot(rx - px, ry - py) < 0.05:
                    stalled_ticks[rid] += 1
                else:
                    stalled_ticks[rid] = 0
                prev_xy[rid] = (rx, ry)

                if arm != "Orig_SIPP" and ((blk_node is not None and (sim_t - last_replan_t[rid]) >= 1.5) or (stalled_ticks[rid] >= 5 and (sim_t - last_replan_t[rid]) >= 2.0)):
                    st_anchor = near_nd if math.hypot(net.node(near_nd).x - rx, net.node(near_nd).y - ry) < 0.90 else rt[r_idx[rid]]
                    if blk_node is None and rt[r_idx[rid]] != near_nd and rt[r_idx[rid]] != goal_of[rid]:
                        ctx.exec_add(rt[r_idx[rid]], t_tick, 6.0, horizon_slots=6)
                    re_out = _plan_for(rid, st_anchor, t_tick, exec_block_node=blk_node, rx=rx, ry=ry)
                    partial_cones[rid] = [o_id for o_id in obs_xy if o_id != rid and math.hypot(obs_xy[o_id][0] - rx, obs_xy[o_id][1] - ry) < 4.5]
                    step_replans.append({"agv_id": rid, "reason": "intruder" if blk_node else "stall", "anchor_node": st_anchor, "path_len": len(re_out[0]) if re_out else 0, "success": re_out is not None})
                    if re_out is not None:
                        routes[rid], r_idx[rid] = re_out
                        rt = routes[rid]
                        tgt = net.node(rt[r_idx[rid]])
                        ang_err = wrap_pi(math.atan2(tgt.y - ry, tgt.x - rx) - ryaw)
                    stalled_ticks[rid] = 0
                    last_replan_t[rid] = sim_t

                dist = math.hypot(tgt.x - rx, tgt.y - ry)
                v_cmd = 0.0 if abs(ang_err) > 0.65 else min(spd_cap[rid], max(0.28, dist * 1.15))
                w_cmd = max(-2.2, min(2.2, 2.4 * ang_err))

                # Layer 2 IDEA_E SafeSpeedGate_PPO actually gating v_cmd sent to Gazebo ODE
                d_front = 6.0
                rel_vx = 0.0
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    dx, dy = ox - rx, oy - ry
                    proj = dx * math.cos(ryaw) + dy * math.sin(ryaw)
                    if proj > 0.0 and math.hypot(dx, dy) < d_front:
                        d_front = math.hypot(dx, dy)
                        rel_vx = -rvx
                if intr_xy is not None:
                    dxi, dyi = intr_xy[0] - rx, intr_xy[1] - ry
                    if (dxi * math.cos(ryaw) + dyi * math.sin(ryaw)) > 0.0 and math.hypot(dxi, dyi) < d_front:
                        d_front = math.hypot(dxi, dyi)
                if arm == "EA_CPSIPP_RL" and rl_bundle and "actor_e" in rl_bundle and v_cmd > 0.05 and (d_front < 4.2 or stalled_ticks[rid] >= 3):
                    out_deg = float(len(net.out_edges(near_nd)))
                    phi_loc = ctx.slot_phi(near_nd, t_tick)
                    xe = np.asarray([1.0, d_front / 5.0, rel_vx, phi_loc, rvx, float(stalled_ticks[rid]) / 10.0, out_deg / 4.0], dtype=float)
                    act_e = int(np.argmax(_np_mlp_forward(rl_bundle["actor_e"], xe)))
                    rl_e_calls += 1
                    rl_e_hist[act_e] = rl_e_hist.get(act_e, 0) + 1
                    mult = (0.0, 0.55, 1.0)[act_e]
                    v_cmd *= mult
                    last_rl_actions[rid] = {"policy": "IDEA_E_PPO", "action": act_e, "label": ("YieldHold", "SlowPace", "NominalGo")[act_e], "speed_mult": mult}

                if is_service_pause:
                    v_cmd, w_cmd = 0.0, 0.0
                    shield_ints[rid] = "service_pause"
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    d_o = math.hypot(ox - rx, oy - ry)
                    rel_a = abs(wrap_pi(math.atan2(oy - ry, ox - rx) - ryaw))
                    if (d_o < 2.05 and rel_a < 0.85 and rid > o_id) or (d_o < 1.25 and rel_a < 0.72):
                        v_cmd = 0.0
                        pdg_edges.append({"blocker": o_id, "blocked": rid, "node": near_nd})
                        shield_ints[rid] = f"peer_yield:{o_id}"
                        break
                if intr_xy is not None:
                    d_i = math.hypot(intr_xy[0] - rx, intr_xy[1] - ry)
                    rel_i = abs(wrap_pi(math.atan2(intr_xy[1] - ry, intr_xy[0] - rx) - ryaw))
                    if d_i < 1.75 and rel_i < 0.85:
                        v_cmd = 0.0
                        pdg_edges.append({"blocker": "INTR_0", "blocked": rid, "node": near_nd})
                        shield_ints[rid] = "intruder_brake"
                cmd_dict[rid] = [round(v_cmd, 4), round(w_cmd, 4)]

                agvs_frame.append({
                    "agv_id": rid,
                    "pose": {"agv_id": rid, "node": near_nd, "progress": 0.0, "source": PoseSource.GAZEBO.value, "timestamp": round(sim_t, 2), "x": rx, "y": ry, "yaw": ryaw, "available": True, "frame_id": "network"},
                    "state": "blocked" if rid in shield_ints else "to_dropoff",
                    "task_id": f"T_{rid}",
                    "path": list(rt[r_idx[rid]:]),
                })

            if broadcaster is not None and agvs_frame:
                phys_obj = {"id": "INTR_0", "source": PoseSource.GAZEBO.value, "pose": [intr_xy[0], intr_xy[1], -1.5708], "trail": []} if intr_xy is not None else None
                frame_obj = {
                    "type": "frame",
                    "schema": SCHEMA_VERSION,
                    "step": step_num,
                    "t": round(sim_t, 2),
                    "agvs": agvs_frame,
                    "task_counts": {"completed": sum(1 for v in reached.values() if v), "assigned": sum(1 for v in reached.values() if not v)},
                    "n_blocked": len(shield_ints),
                    "holds": holds_map,
                    "congestion": {nd: {"claims": len(ags), "capacity": 1, "agvs": ags, "blocked": sum(1 for a in ags if a in shield_ints), "steps": 1} for nd, ags in holds_map.items() if len(ags) > 1},
                    "trails": {rid: trails[rid] for rid, _, _, _ in robot_specs if trails.get(rid)},
                    "trail_source": PoseSource.GAZEBO.value,
                    "trail_sources": {r[0]: PoseSource.GAZEBO.value for r in robot_specs},
                    **({"physical": phys_obj} if phys_obj is not None else {}),
                    "adaptive_telemetry": {
                        "planner_mode": f"{arm}+L3bODE",
                        "slot_phi_max": round(max((ctx.slot_phi(n, t_tick) for n in net.nodes.keys()), default=0.0), 3),
                        "exec_phi_max": 1.0 if shield_ints else 0.0,
                        "pdg_edges": pdg_edges,
                        "partial_cones": partial_cones,
                        "rl_actions": last_rl_actions if last_rl_actions else None,
                        "shield_interventions": shield_ints if shield_ints else None,
                        "online_replans": step_replans if step_replans else None,
                        "velocities": {r[0]: cmd_dict.get(r[0], [0.0, 0.0]) for r in robot_specs},
                    },
                }
                broadcaster.publish(frame_obj)
                if launch_wpf and wpf_proc is not None and step_num % 10 == 1:
                    time.sleep(0.12)
                    if wpf_hwnd is None:
                        wpf_hwnd = find_main_hwnd(wpf_proc.pid)
                    if wpf_hwnd is not None and stream_dir is not None:
                        img = capture_hwnd(wpf_hwnd)
                        if img is not None:
                            img_p = stream_dir / f"wpf_{sc_name}_{arm}_step{step_num:03d}.png"
                            img.save(img_p)
                            wpf_imgs.append(str(img_p.relative_to(ROOT)).replace("\\", "/"))

            if all(reached.values()):
                proc.stdin.write(json.dumps({"QUIT": True}, separators=(",", ":")) + "\n")
                proc.stdin.flush()
                break
            proc.stdin.write(json.dumps(cmd_dict, separators=(",", ":")) + "\n")
            proc.stdin.flush()

        if broadcaster is not None:
            broadcaster.publish({"type": "done", "step": step_num, "summary": {"completed": sum(1 for v in reached.values() if v), "total": len(robot_specs)}})
            if launch_wpf and wpf_proc is not None:
                time.sleep(0.8)
                if wpf_hwnd is None:
                    wpf_hwnd = find_main_hwnd(wpf_proc.pid)
                if wpf_hwnd is not None and stream_dir is not None:
                    img = capture_hwnd(wpf_hwnd)
                    if img is not None:
                        img_p = stream_dir / f"wpf_{sc_name}_{arm}_final.png"
                        img.save(img_p)
                        wpf_imgs.append(str(img_p.relative_to(ROOT)).replace("\\", "/"))
    finally:
        if broadcaster is not None:
            broadcaster.close()
        if wpf_proc is not None and wpf_proc.poll() is None:
            wpf_proc.terminate()
            try:
                wpf_proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                wpf_proc.kill()
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except Exception:
            proc.kill()

    n_r = len(robot_specs)
    n_reach = sum(1 for v in reached.values() if v)
    wc = int(last_state.get("wall_contacts", 0))
    pc = int(last_state.get("peer_contacts", 0))
    ic = int(last_state.get("intr_contacts", 0))
    mean_reach = round(sum(reach_t.values()) / len(reach_t), 2) if reach_t else 50.0
    return {
        "scenario": sc_name, "arm": arm, "n_robots": n_r, "reached": n_reach,
        "comp_rate": round(n_reach / max(1, n_r), 4), "mean_reach_s": mean_reach,
        "wall_contacts": wc, "peer_contacts": pc, "intr_contacts": ic,
        "zero_contacts": (wc == 0 and pc == 0 and ic == 0),
        "min_peer_cl_m": round(float(last_state.get("min_peer_cl", 9.0)), 4),
        "online_replans": online_replans,
        "rl_a_calls": rl_a_calls, "rl_e_calls": rl_e_calls, "rl_e_hist": rl_e_hist,
        "wpf_connected_clients": broadcaster.accepted_clients if broadcaster else 0,
        "frames_streamed": broadcaster.sent_frames if broadcaster else 0,
        "wpf_screenshots": wpf_imgs,
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def main() -> None:
    P0_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Phase II P0] 3-Way Closed Loop (Python/Rust + RL <-> Gazebo 11 ODE -> RAWSim-O WPF) ===", flush=True)
    gz_dir = CLOSURE_OUT_DIR / "gazebo_l3b"
    so_p = gz_dir / "libamr_closed_loop_plugin.so"
    relay_p = gz_dir / "wsl_gz_relay.py"
    if not so_p.exists():
        (gz_dir / "amr_closed_loop_plugin.cc").write_text(GAZEBO_CLOSED_LOOP_CPP, encoding="utf-8")
        relay_p.write_text(WSL_RELAY_PY, encoding="utf-8")
        cp = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-lc", f"g++ -O3 -shared -fPIC $(pkg-config --cflags gazebo) '{_win_to_wsl(gz_dir / 'amr_closed_loop_plugin.cc')}' -o '{_win_to_wsl(so_p)}' $(pkg-config --libs gazebo)"], capture_output=True, text=True)
        if cp.returncode != 0:
            raise RuntimeError(cp.stderr)

    wpf_assets = export_l3b_rawsimo_instance(P0_OUT_DIR)
    rl_p = CLOSURE_OUT_DIR / "models" / "genuine_closure_rl_bundle.pkl"
    rl_bundle = pickle.loads(rl_p.read_bytes())

    scs = ("GZ_Corridor_HeadOn", "GZ_Intersection_Cross", "GZ_Dynamic_Intruder", "GZ_Het_Speed_Merge", "GZ_Delay_Service_Cascade")
    arms = ("Orig_SIPP", "EA_CPSIPP_Det", "EA_CPSIPP_RL")
    rows = []
    for sc in scs:
        for arm in arms:
            launch_live_gui = (sc == "GZ_Dynamic_Intruder" and arm == "EA_CPSIPP_RL")
            res = run_threeway_episode(gz_dir, _win_to_wsl(relay_p), _win_to_wsl(so_p), sc, arm, rl_bundle, stream_dir=P0_OUT_DIR / "streams", launch_wpf=launch_live_gui, wpf_assets=wpf_assets)
            rows.append(res)
            print(f"  [3-Way] {sc:26s} {arm:14s} comp={100*res['comp_rate']:5.1f}% t={res['mean_reach_s']:5.2f}s cnt=({res['wall_contacts']}/{res['peer_contacts']}/{res['intr_contacts']}) rep={res['online_replans']:2d} rl_a={res['rl_a_calls']:2d} rl_e={res['rl_e_calls']:2d} frames={res['frames_streamed']:3d} wpf_cli={res['wpf_connected_clients']} shots={len(res['wpf_screenshots'])}", flush=True)

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "peak_rss_mb": get_peak_rss_mb(), "rows": rows}
    (P0_OUT_DIR / "threeway_p0_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md = [
        "# Phase II (`RAWSim-O P0`): Three-Way Closed Loop (`Python/Rust + RL <-> Gazebo 11 ODE -> RAWSim-O WPF`)",
        "",
        f"> **Real Physical Channel**: `SetLinearVel`/`SetAngularVel` (`0 SetWorldPose`) + `IDEA_A` & `IDEA_E SafeSpeedGate_PPO` Live Velocity Control + `8770` TCP JSONL (`PoseSource.GAZEBO` + `adaptive_telemetry`) + Live `RAWSimO.Visualization` WPF Rendering | **Wall**: `{payload['wall_s']} s`",
        "",
        "| 场景 | 控制模式 | 完成率 | 均到达(s) | 接触 | 重规划 | RL_A / RL_E(Hold/Slow/Go) | 流帧 | WPF连接/截图 |",
        "|---|---|---:|---:|---|---:|---|---:|---|",
    ]
    for r in rows:
        h = r["rl_e_hist"]
        md.append(f"| `{r['scenario']}` | `{r['arm']}` | **{100*r['comp_rate']:.1f}%** | {r['mean_reach_s']:.2f} | {r['wall_contacts']}/{r['peer_contacts']}/{r['intr_contacts']} | {r['online_replans']} | `{r['rl_a_calls']} / {r['rl_e_calls']} ({h.get(0,0)}/{h.get(1,0)}/{h.get(2,0)})` | {r['frames_streamed']} | {r['wpf_connected_clients']}/{len(r['wpf_screenshots'])} |")
    (P0_OUT_DIR / "threeway_p0_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Phase II P0 Three-Way Report -> {P0_OUT_DIR / 'threeway_p0_report.md'}", flush=True)


if __name__ == "__main__":
    main()
