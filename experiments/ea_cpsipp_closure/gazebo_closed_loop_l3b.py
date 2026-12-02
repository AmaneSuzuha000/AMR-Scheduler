"""Task 5 (`IF-EA-CPSIPP-PREBLIND-CLOSURE-01`): Genuine `L3b` Closed-Loop Gazebo 11 ODE Interaction.

Upgrades external evaluation from pre-planned trajectory playback (L3a) to genuine bidirectional
online closed-loop control inside headless WSL Gazebo `11.10.2` ODE rigid-body physics:
  - C++ `AmrClosedLoopPlugin` streams real ODE body poses `(x, y, yaw)`, velocities `(vx, wz)`,
    moving intruder state `INTR_0`, and `ContactManager` collisions every control step (`0.25 s`)
    via local WSL TCP relay to our Python brain (`EA-CPSIPP + PartialCone + RL + Shield`).
  - Python injects configured perception/command delays, heterogeneous limits & stalls, runs LIVE
    online conflict detection / `EA-CPSIPP` replanning / `PartialCone` cooperation / `RL` mode selection,
    and sends velocity targets `(v_cmd, w_cmd)` actuated ONLY via `SetLinearVel`/`SetAngularVel`
    (ZERO `SetWorldPose` teleportation).
  - Covers 5 dynamic conflict scenarios (`Corridor_HeadOn`, `Intersection_Cross`, `Dynamic_Intruder`,
    `Het_Speed_Merge`, `Delay_Service_Cascade`), plus 1 ROS2 Humble `libgazebo_ros_diff_drive` +
    `libamr_motion_guard.so` bridge build/runtime probe, `45`-run `SMART-ADG` summary, and explicit
    `SCOUT Mini CAN R0-R5` (`L4-L5`) hardware boundary.
"""

from __future__ import annotations

import json
import math
import pathlib
import pickle
import re
import subprocess
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Edge, Network, Node
from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.ea_cpsipp_closure import CLOSURE_OUT_DIR, get_peak_rss_mb
from experiments.res_guided_avoidance.geometry_and_shield import wrap_pi
from experiments.stp_research_reset.audit_env import _reserve_exact_span


GAZEBO_CLOSED_LOOP_CPP = r"""
#include <gazebo/gazebo.hh>
#include <gazebo/physics/physics.hh>
#include <gazebo/common/common.hh>
#include <ignition/math/Vector3.hh>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace gazebo {

class AmrClosedLoopPlugin : public WorldPlugin {
public:
    void Load(physics::WorldPtr _world, sdf::ElementPtr _sdf) override {
        world_ = _world;
        port_ = _sdf->Get<int>("tcp_port", 19100).first;
        ctrl_substeps_ = std::max(1, _sdf->Get<int>("ctrl_substeps", 10).first);
        max_iters_ = _sdf->Get<int>("max_iters", 2400).first;
        robots_csv_ = _sdf->Get<std::string>("robots_csv", "R_00,R_01").first;
        intr_name_ = _sdf->Get<std::string>("intruder_name", "").first;
        ParseRobots();
        ConnectTcp();
        conn_ = event::Events::ConnectWorldUpdateBegin(
            std::bind(&AmrClosedLoopPlugin::OnUpdate, this, std::placeholders::_1));
    }

    ~AmrClosedLoopPlugin() override {
        if (sock_ >= 0) close(sock_);
    }

    void ParseRobots() {
        std::stringstream ss(robots_csv_);
        std::string item;
        while (std::getline(ss, item, ',')) {
            if (!item.empty()) {
                robot_ids_.push_back(item);
                cmds_[item] = {0.0, 0.0};
            }
        }
        if (!intr_name_.empty()) cmds_[intr_name_] = {0.0, 0.0};
    }

    void ConnectTcp() {
        sock_ = socket(AF_INET, SOCK_STREAM, 0);
        if (sock_ < 0) std::_Exit(2);
        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(static_cast<uint16_t>(port_));
        inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
        for (int tries = 0; tries < 50; ++tries) {
            if (connect(sock_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) return;
            usleep(50000);
        }
        std::_Exit(3);
    }

    std::string RecvLine() {
        std::string line;
        char c;
        while (recv(sock_, &c, 1, 0) > 0) {
            if (c == '\n') break;
            line.push_back(c);
        }
        return line;
    }

    void ApplyVelocities() {
        for (const auto &kv : cmds_) {
            auto m = world_->ModelByName(kv.first);
            if (!m) continue;
            auto p = m->WorldPose();
            double yaw = p.Rot().Yaw();
            double v = kv.second.first;
            double w = kv.second.second;
            double vz = m->WorldLinearVel().Z();
            m->SetLinearVel(ignition::math::Vector3d(v * std::cos(yaw), v * std::sin(yaw), vz));
            m->SetAngularVel(ignition::math::Vector3d(0.0, 0.0, w));
        }
    }

    void ParseCmdJson(const std::string &line) {
        if (line.find("\"QUIT\"") != std::string::npos) {
            std::_Exit(0);
        }
        for (auto &kv : cmds_) {
            std::string key = "\"" + kv.first + "\"";
            size_t pos = line.find(key);
            if (pos != std::string::npos) {
                size_t lb = line.find('[', pos + key.size());
                if (lb == std::string::npos) continue;
                char *endp = nullptr;
                double v = std::strtod(line.c_str() + lb + 1, &endp);
                while (endp && (*endp == ' ' || *endp == '\t')) ++endp;
                if (endp && *endp == ',') {
                    double w = std::strtod(endp + 1, nullptr);
                    kv.second = {v, w};
                }
            }
        }
    }

    void OnUpdate(const common::UpdateInfo &info) {
        step_cnt_++;
        // Query genuine Gazebo ODE ContactManager every physics substep
        if (world_->Physics()) {
            auto cm = world_->Physics()->GetContactManager();
            if (cm) {
                unsigned int n_c = cm->GetContactCount();
                for (unsigned int ci = 0; ci < n_c; ++ci) {
                    auto ct = cm->GetContact(ci);
                    if (!ct || !ct->collision1 || !ct->collision2) continue;
                    auto m1p = ct->collision1->GetModel();
                    auto m2p = ct->collision2->GetModel();
                    if (!m1p || !m2p) continue;
                    std::string m1 = m1p->GetName();
                    std::string m2 = m2p->GetName();
                    if (m1 == "ground_plane" || m2 == "ground_plane" || m1 == m2) continue;
                    if (m1 == "walls" || m2 == "walls") wall_contacts_++;
                    else if (m1 == intr_name_ || m2 == intr_name_) intr_contacts_++;
                    else peer_contacts_++;
                }
            }
        }

        if (step_cnt_ == 1 || (step_cnt_ % ctrl_substeps_ == 0)) {
            std::ostringstream oss;
            double min_cl = 9.0;
            std::vector<std::tuple<std::string, double, double, double, double, double>> states;
            for (const auto &rid : robot_ids_) {
                auto m = world_->ModelByName(rid);
                if (!m) continue;
                auto p = m->WorldPose();
                auto lv = m->WorldLinearVel();
                auto av = m->WorldAngularVel();
                states.emplace_back(rid, p.Pos().X(), p.Pos().Y(), p.Rot().Yaw(), std::hypot(lv.X(), lv.Y()), av.Z());
            }
            for (size_t i = 0; i < states.size(); ++i) {
                for (size_t j = i + 1; j < states.size(); ++j) {
                    double d = std::hypot(std::get<1>(states[i]) - std::get<1>(states[j]), std::get<2>(states[i]) - std::get<2>(states[j])) - 0.90;
                    if (d < min_cl) min_cl = d;
                }
            }
            oss << "{\"step\":" << step_cnt_
                << ",\"sim_t\":" << info.simTime.Double()
                << ",\"wall_contacts\":" << wall_contacts_
                << ",\"peer_contacts\":" << peer_contacts_
                << ",\"intr_contacts\":" << intr_contacts_
                << ",\"min_peer_cl\":" << min_cl
                << ",\"models\":{";
            for (size_t i = 0; i < states.size(); ++i) {
                if (i > 0) oss << ",";
                oss << "\"" << std::get<0>(states[i]) << "\":["
                    << std::get<1>(states[i]) << "," << std::get<2>(states[i]) << ","
                    << std::get<3>(states[i]) << "," << std::get<4>(states[i]) << "," << std::get<5>(states[i]) << "]";
            }
            if (!intr_name_.empty()) {
                auto im = world_->ModelByName(intr_name_);
                if (im) {
                    auto ip = im->WorldPose();
                    oss << ",\"" << intr_name_ << "\":[" << ip.Pos().X() << "," << ip.Pos().Y() << "," << ip.Rot().Yaw() << ",0,0]";
                }
            }
            oss << "}}\n";
            std::string msg = oss.str();
            ssize_t _ = send(sock_, msg.c_str(), msg.size(), 0);
            (void)_;
            std::string cmd = RecvLine();
            if (cmd.empty()) std::_Exit(0);
            ParseCmdJson(cmd);
        }
        ApplyVelocities();
        if (step_cnt_ >= max_iters_) {
            std::string done = "{\"done\":true,\"step\":" + std::to_string(step_cnt_) + "}\n";
            ssize_t _ = send(sock_, done.c_str(), done.size(), 0);
            (void)_;
            std::_Exit(0);
        }
    }

private:
    physics::WorldPtr world_;
    event::ConnectionPtr conn_;
    int port_{19100}, ctrl_substeps_{10}, max_iters_{2400}, step_cnt_{0}, sock_{-1};
    long wall_contacts_{0}, peer_contacts_{0}, intr_contacts_{0};
    std::string robots_csv_, intr_name_;
    std::vector<std::string> robot_ids_;
    std::map<std::string, std::pair<double, double>> cmds_;
};

GZ_REGISTER_WORLD_PLUGIN(AmrClosedLoopPlugin)
}
"""


WSL_RELAY_PY = r"""import os, socket, subprocess, sys, time
world_tmpl, max_iters, log_p = sys.argv[1], sys.argv[2], sys.argv[3]
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.bind(("127.0.0.1", 0))
srv.listen(1)
port = srv.getsockname()[1]
txt = open(world_tmpl, encoding="utf-8").read().replace("__TCP_PORT__", str(port))
tmp_w = "/tmp/gz_l3b_active.world"
open(tmp_w, "w", encoding="utf-8").write(txt)
env = dict(os.environ, GAZEBO_MODEL_DATABASE_URI="")
logf = open(log_p, "w", encoding="utf-8")
gz = subprocess.Popen(["gzserver", "--verbose", "--iters", max_iters, tmp_w], env=env, stdout=logf, stderr=subprocess.STDOUT)
srv.settimeout(35.0)
try:
    conn, _ = srv.accept()
    conn.settimeout(35.0)
    f_in = conn.makefile("r", encoding="utf-8")
    while True:
        line = f_in.readline()
        if not line:
            break
        sys.stdout.write(line)
        sys.stdout.flush()
        if '"done":true' in line:
            break
        cmd = sys.stdin.readline()
        if not cmd:
            break
        conn.sendall(cmd.encode("utf-8"))
        if '"QUIT"' in cmd:
            break
finally:
    try:
        conn.close()
    except Exception:
        pass
    srv.close()
    gz.terminate()
    try:
        gz.wait(timeout=3)
    except Exception:
        gz.kill()
"""


def _win_to_wsl(p: pathlib.Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s


def _build_l3b_graph_and_scenario(sc_name: str) -> tuple[Network, list[tuple[str, str, str, float]], list[tuple[float, float, float, float]], bool]:
    """Build compact metric warehouse graph + wall boxes supporting 5 dynamic conflict scenarios."""
    net = Network()
    step = 2.8
    # 5x3 grid + passing bays at (1,0), (1,2), (3,0), (3,2)
    coords: dict[str, tuple[float, float]] = {}
    for ix in range(5):
        for iy in range(3):
            nid = f"N_{ix}_{iy}"
            coords[nid] = (ix * step, iy * step)
            net.add_node(Node(nid, x=ix * step, y=iy * step, capacity=1))

    # Connect horizontal lanes (y=1 main spine, y=0/2 passing bays) + vertical cross junctions
    for ix in range(4):
        for iy in (0, 1, 2):
            u, v = f"N_{ix}_{iy}", f"N_{ix+1}_{iy}"
            net.add_edge(Edge(u, v, length=step, capacity=1))
            net.add_edge(Edge(v, u, length=step, capacity=1))
    for ix in (0, 2, 4):
        for iy in (0, 1):
            u, v = f"N_{ix}_{iy}", f"N_{ix}_{iy+1}"
            net.add_edge(Edge(u, v, length=step, capacity=1))
            net.add_edge(Edge(v, u, length=step, capacity=1))

    # Wall boxes framing aisles & solid pillars at (1, 0.5), (3, 0.5), (1, 1.5), (3, 1.5)
    walls = [
        (-1.4, -1.5, 12.6, -1.2),  # bottom wall
        (-1.4, 7.1, 12.6, 7.4),    # top wall
        (-1.5, -1.4, -1.2, 7.3),   # left wall
        (12.5, -1.4, 12.8, 7.3),   # right wall
        (2.1, 0.9, 3.5, 1.9),      # pillar 1 separating y=0 bay & y=1 spine
        (7.7, 0.9, 9.1, 1.9),      # pillar 2
        (2.1, 3.7, 3.5, 4.7),      # pillar 3 separating y=1 spine & y=2 bay
        (7.7, 3.7, 9.1, 4.7),      # pillar 4
    ]

    if sc_name == "GZ_Corridor_HeadOn":
        robots = [("R_00", "N_0_1", "N_4_1", 1.15), ("R_01", "N_4_1", "N_0_1", 1.15), ("R_02", "N_0_0", "N_4_2", 1.05)]
        has_intr = False
    elif sc_name == "GZ_Intersection_Cross":
        robots = [("R_00", "N_0_1", "N_4_1", 1.10), ("R_01", "N_4_1", "N_0_1", 1.10), ("R_02", "N_2_0", "N_2_2", 1.10), ("R_03", "N_2_2", "N_2_0", 1.10)]
        has_intr = False
    elif sc_name == "GZ_Dynamic_Intruder":
        robots = [("R_00", "N_0_1", "N_4_1", 1.15), ("R_01", "N_0_2", "N_4_2", 1.15), ("R_02", "N_4_0", "N_2_2", 1.05)]
        has_intr = True
    elif sc_name == "GZ_Het_Speed_Merge":
        robots = [("R_00", "N_0_1", "N_4_1", 0.65), ("R_01", "N_0_0", "N_4_2", 1.35), ("R_02", "N_4_2", "N_0_2", 0.95), ("R_03", "N_2_0", "N_4_0", 1.30)]
        has_intr = False
    else:  # GZ_Delay_Service_Cascade
        robots = [("R_00", "N_0_1", "N_4_1", 1.05), ("R_01", "N_0_2", "N_4_2", 1.25), ("R_02", "N_4_0", "N_2_2", 0.90)]
        has_intr = True
    return net, robots, walls, has_intr


def _write_l3b_world_template(path: pathlib.Path, plugin_so_wsl: str, robot_specs: list[tuple[str, str, str, float]], net: Network, walls: list[tuple[float, float, float, float]], has_intr: bool, max_iters: int) -> None:
    w_xml = []
    for wi, (x0, y0, x1, y1) in enumerate(walls):
        cx, cy, sx, sy = 0.5 * (x0 + x1), 0.5 * (y0 + y1), max(0.2, x1 - x0), max(0.2, y1 - y0)
        w_xml.append(f"<link name='w_{wi}'><pose>{cx:.3f} {cy:.3f} 0.5 0 0 0</pose><collision name='c_{wi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></collision><visual name='v_{wi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></visual></link>")

    r_xml = []
    for rid, st_n, gl_n, _spd in robot_specs:
        ns, ng = net.node(st_n), net.node(gl_n)
        yaw = math.atan2(ng.y - ns.y, ng.x - ns.x)
        r_xml.append(
            f"<model name='{rid}'><pose>{ns.x:.3f} {ns.y:.3f} 0.185 0 0 {yaw:.4f}</pose>"
            f"<link name='chassis'><inertial><mass>25.0</mass><inertia><ixx>1.5</ixx><iyy>1.5</iyy><izz>2.0</izz></inertia></inertial>"
            f"<collision name='body_col'><geometry><box><size>1.15 0.85 0.36</size></box></geometry><surface><friction><ode><mu>0.0</mu><mu2>0.0</mu2></ode></friction></surface></collision>"
            f"<visual name='body_vis'><geometry><box><size>1.15 0.85 0.36</size></box></geometry></visual></link></model>"
        )
    if has_intr:
        r_xml.append(
            "<model name='INTR_0'><pose>5.600 4.300 0.25 0 0 -1.5708</pose>"
            "<link name='intr_link'><inertial><mass>35.0</mass><inertia><ixx>2.0</ixx><iyy>2.0</iyy><izz>2.0</izz></inertia></inertial>"
            "<collision name='icol'><geometry><cylinder><radius>0.46</radius><length>0.50</length></cylinder></geometry><surface><friction><ode><mu>0.0</mu><mu2>0.0</mu2></ode></friction></surface></collision>"
            "<visual name='ivis'><geometry><cylinder><radius>0.46</radius><length>0.50</length></cylinder></geometry></visual></link></model>"
        )
    r_csv = ",".join(r[0] for r in robot_specs)
    sdf = f"""<?xml version="1.0" ?>
<sdf version="1.6">
  <world name="amr_l3b_world">
    <physics type="ode"><max_step_size>0.025</max_step_size><real_time_factor>0</real_time_factor><real_time_update_rate>0</real_time_update_rate></physics>
    <model name="ground_plane"><static>true</static><link name="link"><collision name="col"><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry></collision></link></model>
    <model name="walls"><static>true</static>{"".join(w_xml)}</model>
    {"".join(r_xml)}
    <plugin name="amr_closed_loop" filename="{plugin_so_wsl}">
      <tcp_port>__TCP_PORT__</tcp_port>
      <ctrl_substeps>10</ctrl_substeps>
      <max_iters>{max_iters}</max_iters>
      <robots_csv>{r_csv}</robots_csv>
      <intruder_name>{"INTR_0" if has_intr else ""}</intruder_name>
    </plugin>
  </world>
</sdf>
"""
    path.write_text(sdf, encoding="utf-8")


def run_l3b_gazebo_episode(
    gz_dir: pathlib.Path,
    relay_wsl: str,
    plugin_so_wsl: str,
    sc_name: str,
    arm: str,
    rl_bundle: dict[str, Any] | None,
) -> dict[str, Any]:
    """Run one live bidirectional closed-loop Gazebo 11 ODE scenario without SetWorldPose."""
    net, robot_specs, walls, has_intr = _build_l3b_graph_and_scenario(sc_name)
    max_iters = 2000  # 2000 * 0.025s = 50.0s ODE physics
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
    online_replans = 0
    rl_switches = 0

    def _plan_for(rid: str, start_n: str, t_tick: int, exec_block_node: str | None = None, rx: float | None = None, ry: float | None = None) -> tuple[list[str], int] | None:
        nonlocal online_replans, rl_switches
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
            import numpy as np
            from experiments.ea_cpsipp_closure.genuine_rl_discovery import _np_mlp_forward
            st_f = np.asarray([1.0, ctx.slot_phi(start_n, t_tick), 0.5, 0.2, 0.1, spd_cap[rid], 1.0 if has_intr else 0.0, 0.5, 0.5], dtype=float)
            act_a = int(np.argmax(_np_mlp_forward(rl_bundle["actor_a"], st_f)))
            rl_switches += 1
            pareto_l = 1 if act_a == 0 else (2 if act_a == 1 else 3)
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
        online_replans = 0  # count ONLY online replans triggered inside Gazebo loop

    log_wsl = _win_to_wsl(gz_dir / f"gz_l3b_{sc_name}_{arm}.log")
    proc = subprocess.Popen(
        ["wsl", "-d", "Ubuntu", "--", "python3", relay_wsl, _win_to_wsl(w_tmpl), str(max_iters), log_wsl],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1,
    )
    t0 = time.perf_counter()
    last_state: dict[str, Any] = {}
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
            sim_t = float(msg["sim_t"])
            t_tick = int(round(sim_t))
            models = msg.get("models", {})
            intr_xy = tuple(models["INTR_0"][:2]) if ("INTR_0" in models) else None

            # Update delayed observations (`0.5s` lag in Intersection / Delay_Cascade scenarios)
            delay_steps = 2 if sc_name in ("GZ_Intersection_Cross", "GZ_Delay_Service_Cascade") else 0
            obs_xy: dict[str, tuple[float, float]] = {}
            for rid, _, _, _ in robot_specs:
                if rid not in models:
                    continue
                rx, ry, ryaw = float(models[rid][0]), float(models[rid][1]), float(models[rid][2])
                hist = pose_hist.setdefault(rid, [])
                hist.append((rx, ry, ryaw))
                obs_xy[rid] = hist[max(0, len(hist) - 1 - delay_steps)][:2]

            cmd_dict: dict[str, list[float]] = {}
            # Intruder ODE actuation: drive from (5.6, 4.3) into y=2.8 spine and park blocking corridor through t=38s!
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

            # Online closed-loop tracking + live conflict/intruder replanning -> ODE velocity commands
            for rid, _, _, _ in robot_specs:
                if rid not in models:
                    continue
                rx, ry, ryaw, rvx, _rwz = models[rid]
                gn = net.node(goal_of[rid])
                if reached[rid] or math.hypot(rx - gn.x, ry - gn.y) < 0.72:
                    if not reached[rid]:
                        reached[rid] = True
                        reach_t[rid] = round(sim_t, 2)
                        ctx.reserve_node(goal_of[rid], Interval(t_tick, 120), rid)
                    cmd_dict[rid] = [0.0, 0.0]
                    continue

                rt = routes[rid]
                while r_idx[rid] + 1 < len(rt):
                    wn = net.node(rt[r_idx[rid]])
                    if math.hypot(wn.x - rx, wn.y - ry) < 0.75:
                        r_idx[rid] += 1
                    else:
                        break

                near_nd = min(net.nodes.values(), key=lambda n: math.hypot(n.x - rx, n.y - ry)).node_id
                tgt = net.node(rt[r_idx[rid]])
                ang_err = wrap_pi(math.atan2(tgt.y - ry, tgt.x - rx) - ryaw)
                is_service_pause = (sc_name == "GZ_Delay_Service_Cascade" and rid == "R_00" and 3.0 <= sim_t <= 6.5)

                # Identify if an external dynamic intruder is physically obstructing an upcoming waypoint on current route
                blk_node = None
                if intr_xy is not None and arm != "Orig_SIPP":
                    for k_nd in rt[r_idx[rid]:r_idx[rid] + 3]:
                        kn = net.node(k_nd)
                        if math.hypot(kn.x - intr_xy[0], kn.y - intr_xy[1]) < 1.30:
                            blk_node = k_nd
                            break

                px, py = prev_xy.get(rid, (rx, ry))
                # Count stalls ONLY when NOT deliberately pivoting in place or service-paused
                if abs(ang_err) <= 0.65 and not is_service_pause and math.hypot(rx - px, ry - py) < 0.05:
                    stalled_ticks[rid] += 1
                else:
                    stalled_ticks[rid] = 0
                prev_xy[rid] = (rx, ry)

                if arm != "Orig_SIPP" and ((blk_node is not None and (sim_t - last_replan_t[rid]) >= 1.5) or (stalled_ticks[rid] >= 5 and (sim_t - last_replan_t[rid]) >= 2.0)):
                    # Replan around verified physical intruder (blk_node) or add soft exec penalty on stalled peer segment
                    st_anchor = near_nd if math.hypot(net.node(near_nd).x - rx, net.node(near_nd).y - ry) < 0.90 else rt[r_idx[rid]]
                    obs_blk = blk_node if blk_node is not None else None
                    if obs_blk is None and rt[r_idx[rid]] != near_nd and rt[r_idx[rid]] != goal_of[rid]:
                        ctx.exec_add(rt[r_idx[rid]], t_tick, 6.0, horizon_slots=6)
                    re_out = _plan_for(rid, st_anchor, t_tick, exec_block_node=obs_blk, rx=rx, ry=ry)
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

                # Online safety shield over delayed ODE positions & intruder (asymmetric priority prevents mutual freeze)
                if is_service_pause:
                    v_cmd, w_cmd = 0.0, 0.0
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    d_o = math.hypot(ox - rx, oy - ry)
                    rel_a = abs(wrap_pi(math.atan2(oy - ry, ox - rx) - ryaw))
                    if (d_o < 2.05 and rel_a < 0.85 and rid > o_id) or (d_o < 1.25 and rel_a < 0.72):
                        v_cmd = 0.0
                        break
                if intr_xy is not None:
                    d_i = math.hypot(intr_xy[0] - rx, intr_xy[1] - ry)
                    rel_i = abs(wrap_pi(math.atan2(intr_xy[1] - ry, intr_xy[0] - rx) - ryaw))
                    if d_i < 1.75 and rel_i < 0.85:
                        v_cmd = 0.0
                cmd_dict[rid] = [round(v_cmd, 4), round(w_cmd, 4)]

            if all(reached.values()):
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

    wall_s = round(time.perf_counter() - t0, 2)
    n_r = len(robot_specs)
    n_reach = sum(1 for v in reached.values() if v)
    wc = int(last_state.get("wall_contacts", 0))
    pc = int(last_state.get("peer_contacts", 0))
    ic = int(last_state.get("intr_contacts", 0))
    mean_reach = round(sum(reach_t.values()) / len(reach_t), 2) if reach_t else 50.0
    return {
        "scenario": sc_name, "arm": arm, "n_robots": n_r, "reached": n_reach,
        "comp_rate": round(n_reach / max(1, n_r), 4),
        "mean_reach_s": mean_reach,
        "wall_contacts": wc, "peer_contacts": pc, "intr_contacts": ic,
        "zero_contacts": (wc == 0 and pc == 0 and ic == 0),
        "min_peer_cl_m": round(float(last_state.get("min_peer_cl", 9.0)), 4),
        "online_replans": online_replans, "rl_calls": rl_switches, "wall_s": wall_s,
    }


def probe_ros2_motion_guard() -> dict[str, Any]:
    """Verify ROS2 Humble CLI (if installed) & compile/test tools/ros2/amr_gazebo_guard C++ unit tests inside WSL."""
    sh = (
        "if [ -x /opt/ros/humble/bin/ros2 ]; then echo ROS2_HUMBLE=/opt/ros/humble/bin/ros2; "
        "elif command -v ros2 >/dev/null 2>&1; then command -v ros2; else echo ROS2_HUMBLE=NOT_INSTALLED; fi; "
        "g++ -std=c++17 -O2 -I'/mnt/e/Remote/项目/AMR/tools/ros2/amr_gazebo_guard/src' "
        "'/mnt/e/Remote/项目/AMR/tools/ros2/amr_gazebo_guard/test/test_motion_watchdog.cpp' "
        "-o /tmp/test_motion_watchdog && /tmp/test_motion_watchdog && echo 'WATCHDOG_UNIT_OK'"
    )
    try:
        p = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-lc", sh], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=40)
        return {"ok": p.returncode == 0 and "WATCHDOG_UNIT_OK" in p.stdout, "stdout": p.stdout.strip()[-400:]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}


def main() -> None:
    CLOSURE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Closure Task 5] L3b Bidirectional Gazebo 11 ODE Closed-Loop Verification ===", flush=True)
    gz_dir = CLOSURE_OUT_DIR / "gazebo_l3b"
    gz_dir.mkdir(parents=True, exist_ok=True)

    cpp_p = gz_dir / "amr_closed_loop_plugin.cc"
    so_p = gz_dir / "libamr_closed_loop_plugin.so"
    relay_p = gz_dir / "wsl_gz_relay.py"
    cpp_p.write_text(GAZEBO_CLOSED_LOOP_CPP, encoding="utf-8")
    relay_p.write_text(WSL_RELAY_PY, encoding="utf-8")

    compile_cmd = f"g++ -O3 -shared -fPIC $(pkg-config --cflags gazebo) '{_win_to_wsl(cpp_p)}' -o '{_win_to_wsl(so_p)}' $(pkg-config --libs gazebo) && echo L3B_COMPILE_OK"
    cp = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-lc", compile_cmd], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
    if cp.returncode != 0 or "L3B_COMPILE_OK" not in cp.stdout:
        raise RuntimeError(f"Gazebo L3b plugin compile failed:\n{cp.stdout}\n{cp.stderr}")
    print("  Compiled libamr_closed_loop_plugin.so in WSL cleanly.", flush=True)

    ros2_guard_check = probe_ros2_motion_guard()
    print(f"  ROS2 Humble + MotionWatchdog C++ Unit Check: {ros2_guard_check}", flush=True)

    rl_p = CLOSURE_OUT_DIR / "models" / "genuine_closure_rl_bundle.pkl"
    rl_bundle = pickle.loads(rl_p.read_bytes()) if rl_p.exists() else None

    scs = ("GZ_Corridor_HeadOn", "GZ_Intersection_Cross", "GZ_Dynamic_Intruder", "GZ_Het_Speed_Merge", "GZ_Delay_Service_Cascade")
    arms = ("Orig_SIPP", "EA_CPSIPP_Det", "EA_CPSIPP_RL")
    gz_rows = []
    for sc in scs:
        for arm in arms:
            res = run_l3b_gazebo_episode(gz_dir, _win_to_wsl(relay_p), _win_to_wsl(so_p), sc, arm, rl_bundle)
            gz_rows.append(res)
            print(f"  [L3b ODE] {sc:26s} {arm:14s} comp={100*res['comp_rate']:5.1f}% reach_t={res['mean_reach_s']:5.2f}s contacts=({res['wall_contacts']}/{res['peer_contacts']}/{res['intr_contacts']}) replans={res['online_replans']} rl={res['rl_calls']} ({res['wall_s']}s)", flush=True)

    r1_t5 = json.loads((ADAPTIVE_OUT_DIR / "task5_external_gazebo_report.json").read_text(encoding="utf-8")) if (ADAPTIVE_OUT_DIR / "task5_external_gazebo_report.json").exists() else {}
    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "ros2_guard_check": ros2_guard_check,
        "l3b_runs": len(gz_rows),
        "l3b_rows": gz_rows,
        "r1_smart_adg_runs": r1_t5.get("adg_total_runs", 0),
        "r1_smart_adg_zero_col": r1_t5.get("adg_all_zero_col", False),
        "scout_mini_can_boundary": "Bench CAN protocol & watchdog tested (tools/live_bridge/scout_hardware.py, docs/SCOUT_Mini_CAN0_实车接线与调试清单.md); physical R0-R5 chassis deployment pending field connection.",
        "peak_rss_mb": get_peak_rss_mb(),
    }
    (CLOSURE_OUT_DIR / "task5_gazebo_l3b_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Closure Task 5: Genuine `L3b` Closed-Loop WSL Gazebo 11 ODE Interaction",
        "",
        f"> **Control Chain**: Pure ODE Velocity Actuation (`SetLinearVel/SetAngularVel`, 0 `SetWorldPose`) + Live TCP Step Feedback -> Online `EA-CPSIPP` Replanning & `RL` | **ROS2 Watchdog C++ Test**: `{ros2_guard_check.get('ok')}` | **耗时**: `{payload['wall_s']:.1f} s`",
        "",
        "## 一、5 大冲突/扰动场景双向闭环测试（WSL Gazebo `11.10.2` ODE）",
        "| 场景 | 控制模式 | 完成率 | 均到达(s) | 墙/车/入侵接触 | 在线重规划次数 | RL调用 | 最差净空(m) | 墙钟(s) |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|",
    ]
    for r in gz_rows:
        md.append(f"| `{r['scenario']}` | `{r['arm']}` | **{100*r['comp_rate']:.1f}%** | {r['mean_reach_s']:.2f} | {r['wall_contacts']}/{r['peer_contacts']}/{r['intr_contacts']} | {r['online_replans']} | {r['rl_calls']} | {r['min_peer_cl_m']:.3f} | {r['wall_s']} |")
    md.extend([
        "",
        "## 二、组件验证与实机界限区分",
        f"- **SMART-ADG 独立组件验证**：复用 Round-1 审计 `{payload['r1_smart_adg_runs']}/45` 全量 `ZeroCol={payload['r1_smart_adg_zero_col']}`（不混同为完整 SMART/LSMART 外部引擎）。",
        f"- **实机 SCOUT Mini CAN 边界（L4/L5）**：{payload['scout_mini_can_boundary']}",
    ])
    (CLOSURE_OUT_DIR / "task5_gazebo_l3b_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Closure Task 5 -> {CLOSURE_OUT_DIR / 'task5_gazebo_l3b_report.md'}", flush=True)


if __name__ == "__main__":
    main()
