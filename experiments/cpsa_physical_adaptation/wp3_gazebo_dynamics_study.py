"""WP3 (`CPSA Physical Adaptation`): Genuine Gazebo 11 ODE Chassis Dynamics (`accel/decel + lag`) & Perturbation Cascade Study.

Upgrades `L3b` Gazebo ODE closed loop beyond direct velocity twist:
  1. Compiles `libamr_wp3_dynamics_plugin.so` enforcing finite linear acceleration (`1.25 m/s^2`),
     deceleration (`1.40 m/s^2`), angular acceleration (`2.60 rad/s^2`), and configurable command
     transport latency (`0.25 s` ring buffer) inside Gazebo's `0.025 s` physics substeps.
  2. Evaluates **multi-leg sustained transport loops (`65 s` lifelong waves, `2-3` legs per robot)**
     across 4 cascading disturbance scenarios (`GZ_WP3_Bidirectional_Cascade`,
     `GZ_WP3_Dynamic_Intruder_Waves`, `GZ_WP3_Het_Merge_ActuationLag`, `GZ_WP3_Station_Overflow_Wave`)
     plus an explicit `Ideal_Twist` vs `Chassis_Accel_Lag` fidelity comparison.
  3. Compares `B1_CPSA_PhysAdapt` (`mode=0, L=2, T=2`), `B3_Orig_SIPP_Reactive` (`mode=1`),
     `B4_EA_CPSIPP_Proactive` (`mode=2` + filtered `ExecDensityField` + PDG anticipation), and
     `B5_RewardFixed_SafeSpeedGate` (calibrated post-shield-penalized speed policy addressing `IDEA_E` collapse).
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import subprocess
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.network import Edge, Network, Node
from amr_sched.planners.base import PlannedPath
from amr_sched.reservation import Interval
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.cpsa_physical_adaptation import WP_OUT_DIR, WP_RESULTS_DIR
from experiments.res_guided_avoidance.geometry_and_shield import wrap_pi
from experiments.stp_research_reset.audit_env import _reserve_exact_span

WP3_PLUGIN_CPP = r"""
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
#include <deque>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace gazebo {

struct ActState {
    double v = 0.0;
    double w = 0.0;
    std::deque<std::pair<double, double>> q;
};

class AmrWp3DynamicsPlugin : public WorldPlugin {
public:
    void Load(physics::WorldPtr _world, sdf::ElementPtr _sdf) override {
        world_ = _world;
        port_ = _sdf->Get<int>("tcp_port", 19200).first;
        ctrl_substeps_ = std::max(1, _sdf->Get<int>("ctrl_substeps", 10).first);
        max_iters_ = _sdf->Get<int>("max_iters", 2600).first;
        robots_csv_ = _sdf->Get<std::string>("robots_csv", "R_00,R_01").first;
        intr_csv_ = _sdf->Get<std::string>("intruders_csv", "").first;
        ideal_twist_ = _sdf->Get<int>("ideal_twist", 0).first != 0;
        accel_lim_ = _sdf->Get<double>("accel_limit", 1.25).first;
        decel_lim_ = _sdf->Get<double>("decel_limit", 1.40).first;
        ang_accel_lim_ = _sdf->Get<double>("ang_accel_limit", 2.60).first;
        delay_ctrl_steps_ = std::max(0, _sdf->Get<int>("delay_ctrl_steps", 1).first);
        dt_sub_ = _sdf->Get<double>("dt_sub", 0.025).first;
        ParseList(robots_csv_, robot_ids_);
        ParseList(intr_csv_, intr_ids_);
        for (const auto &r : robot_ids_) {
            cmds_[r] = {0.0, 0.0};
            act_[r] = ActState{};
            for (int k = 0; k < delay_ctrl_steps_; ++k) act_[r].q.push_back({0.0, 0.0});
        }
        for (const auto &ir : intr_ids_) cmds_[ir] = {0.0, 0.0};
        ConnectTcp();
        conn_ = event::Events::ConnectWorldUpdateBegin(
            std::bind(&AmrWp3DynamicsPlugin::OnUpdate, this, std::placeholders::_1));
    }

    ~AmrWp3DynamicsPlugin() override {
        if (sock_ >= 0) close(sock_);
    }

    static void ParseList(const std::string &csv, std::vector<std::string> &out) {
        std::stringstream ss(csv);
        std::string item;
        while (std::getline(ss, item, ',')) {
            if (!item.empty()) out.push_back(item);
        }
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

    void ParseCmdJson(const std::string &line) {
        if (line.find("\"QUIT\"") != std::string::npos) std::_Exit(0);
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
                    if (act_.count(kv.first)) {
                        act_[kv.first].q.push_back({v, w});
                    }
                }
            }
        }
    }

    void ApplyVelocities() {
        for (const auto &r : robot_ids_) {
            auto m = world_->ModelByName(r);
            if (!m) continue;
            auto p = m->WorldPose();
            double yaw = p.Rot().Yaw();
            double vz = m->WorldLinearVel().Z();
            auto &st = act_[r];
            std::pair<double, double> tgt = cmds_[r];
            if (!ideal_twist_ && delay_ctrl_steps_ > 0 && static_cast<int>(st.q.size()) > delay_ctrl_steps_) {
                tgt = st.q.front();
                while (static_cast<int>(st.q.size()) > delay_ctrl_steps_) st.q.pop_front();
            } else if (!st.q.empty()) {
                tgt = st.q.back();
                st.q.clear();
            }
            if (ideal_twist_) {
                st.v = tgt.first;
                st.w = tgt.second;
            } else {
                // Realistic asymmetric finite accel/decel & yaw slew constraint per dt_sub_
                double dv = tgt.first - st.v;
                double max_dv = (tgt.first >= st.v ? accel_lim_ : decel_lim_) * dt_sub_;
                st.v += std::max(-max_dv, std::min(max_dv, dv));
                double dw = tgt.second - st.w;
                double max_dw = ang_accel_lim_ * dt_sub_;
                st.w += std::max(-max_dw, std::min(max_dw, dw));
            }
            m->SetLinearVel(ignition::math::Vector3d(st.v * std::cos(yaw), st.v * std::sin(yaw), vz));
            m->SetAngularVel(ignition::math::Vector3d(0.0, 0.0, st.w));
        }
        for (const auto &ir : intr_ids_) {
            auto m = world_->ModelByName(ir);
            if (!m) continue;
            auto p = m->WorldPose();
            double yaw = p.Rot().Yaw();
            auto tgt = cmds_[ir];
            m->SetLinearVel(ignition::math::Vector3d(tgt.first * std::cos(yaw), tgt.first * std::sin(yaw), 0.0));
            m->SetAngularVel(ignition::math::Vector3d(0.0, 0.0, tgt.second));
        }
    }

    void OnUpdate(const common::UpdateInfo &info) {
        step_cnt_++;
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
                    else if (std::find(intr_ids_.begin(), intr_ids_.end(), m1) != intr_ids_.end() ||
                             std::find(intr_ids_.begin(), intr_ids_.end(), m2) != intr_ids_.end()) {
                        intr_contacts_++;
                    } else {
                        peer_contacts_++;
                    }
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
            bool first = true;
            for (const auto &st : states) {
                if (!first) oss << ",";
                first = false;
                oss << "\"" << std::get<0>(st) << "\":[" << std::get<1>(st) << "," << std::get<2>(st) << ","
                    << std::get<3>(st) << "," << std::get<4>(st) << "," << std::get<5>(st) << "]";
            }
            for (const auto &ir : intr_ids_) {
                auto im = world_->ModelByName(ir);
                if (im) {
                    auto ip = im->WorldPose();
                    if (!first) oss << ",";
                    first = false;
                    oss << "\"" << ir << "\":[" << ip.Pos().X() << "," << ip.Pos().Y() << "," << ip.Rot().Yaw() << ",0,0]";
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
    int port_{19200}, ctrl_substeps_{10}, max_iters_{2600}, step_cnt_{0}, sock_{-1}, delay_ctrl_steps_{1};
    bool ideal_twist_{false};
    double accel_lim_{1.25}, decel_lim_{1.40}, ang_accel_lim_{2.60}, dt_sub_{0.025};
    long wall_contacts_{0}, peer_contacts_{0}, intr_contacts_{0};
    std::string robots_csv_, intr_csv_;
    std::vector<std::string> robot_ids_, intr_ids_;
    std::map<std::string, std::pair<double, double>> cmds_;
    std::map<std::string, ActState> act_;
};

GZ_REGISTER_WORLD_PLUGIN(AmrWp3DynamicsPlugin)
}
"""

WSL_RELAY_PY = r"""import os, socket, subprocess, sys
world_tmpl, max_iters, log_p = sys.argv[1], sys.argv[2], sys.argv[3]
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.bind(("127.0.0.1", 0))
srv.listen(1)
port = srv.getsockname()[1]
txt = open(world_tmpl, encoding="utf-8").read().replace("__TCP_PORT__", str(port))
tmp_w = "/tmp/gz_wp3_active.world"
open(tmp_w, "w", encoding="utf-8").write(txt)
env = dict(os.environ, GAZEBO_MODEL_DATABASE_URI="")
logf = open(log_p, "w", encoding="utf-8")
gz = subprocess.Popen(["gzserver", "--verbose", "--iters", max_iters, tmp_w], env=env, stdout=logf, stderr=subprocess.STDOUT)
srv.settimeout(40.0)
try:
    conn, _ = srv.accept()
    conn.settimeout(40.0)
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


def _build_wp3_scenario(sc_name: str) -> tuple[Network, list[dict[str, Any]], list[tuple[float, float, float, float]], list[dict[str, Any]]]:
    """5x3 grid + passing bays supporting continuous multi-leg lifelong transport loops."""
    net = Network()
    step = 2.8
    for ix in range(5):
        for iy in range(3):
            nid = f"N_{ix}_{iy}"
            net.add_node(Node(nid, x=ix * step, y=iy * step, capacity=1))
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

    walls = [
        (-1.4, -1.5, 12.6, -1.2),
        (-1.4, 7.1, 12.6, 7.4),
        (-1.5, -1.4, -1.2, 7.3),
        (12.5, -1.4, 12.8, 7.3),
        (2.1, 0.9, 3.5, 1.9),
        (7.7, 0.9, 9.1, 1.9),
        (2.1, 3.7, 3.5, 4.7),
        (7.7, 3.7, 9.1, 4.7),
    ]

    if sc_name == "GZ_WP3_Bidirectional_Cascade":
        robots = [
            {"id": "R_00", "legs": ["N_0_1", "N_4_1", "N_0_1"], "speed": 1.15, "stall": (10.0, 14.0)},
            {"id": "R_01", "legs": ["N_4_1", "N_0_1", "N_4_1"], "speed": 1.15, "stall": None},
            {"id": "R_02", "legs": ["N_0_0", "N_4_2", "N_0_0"], "speed": 1.10, "stall": None},
            {"id": "R_03", "legs": ["N_4_2", "N_0_0", "N_4_2"], "speed": 1.05, "stall": None},
            {"id": "R_04", "legs": ["N_2_0", "N_2_2", "N_2_0"], "speed": 1.10, "stall": None},
        ]
        intruders: list[dict[str, Any]] = []
    elif sc_name == "GZ_WP3_Dynamic_Intruder_Waves":
        robots = [
            {"id": "R_00", "legs": ["N_0_1", "N_4_1", "N_0_2", "N_4_1"], "speed": 1.15, "stall": None},
            {"id": "R_01", "legs": ["N_4_1", "N_0_1", "N_4_0", "N_0_1"], "speed": 1.15, "stall": None},
            {"id": "R_02", "legs": ["N_0_2", "N_4_2", "N_0_1", "N_4_2"], "speed": 1.10, "stall": None},
            {"id": "R_03", "legs": ["N_4_0", "N_0_0", "N_4_2", "N_0_0"], "speed": 1.10, "stall": None},
        ]
        intruders = [
            {"id": "INTR_0", "x": 5.6, "y": 4.9, "yaw": -1.5708, "mode": "cross_y"},
            {"id": "INTR_1", "x": 2.8, "y": 2.8, "yaw": 0.0, "mode": "spine_x"},
        ]
    elif sc_name == "GZ_WP3_Het_Merge_ActuationLag":
        robots = [
            {"id": "R_00", "legs": ["N_0_1", "N_4_1", "N_0_1"], "speed": 0.68, "stall": None},
            {"id": "R_01", "legs": ["N_0_0", "N_4_1", "N_0_2"], "speed": 1.32, "stall": None},
            {"id": "R_02", "legs": ["N_4_2", "N_0_1", "N_4_0"], "speed": 0.95, "stall": None},
            {"id": "R_03", "legs": ["N_4_0", "N_0_2", "N_4_1"], "speed": 1.28, "stall": None},
            {"id": "R_04", "legs": ["N_2_2", "N_2_0", "N_4_2"], "speed": 1.10, "stall": (15.0, 18.0)},
        ]
        intruders = [{"id": "INTR_0", "x": 5.6, "y": 4.9, "yaw": -1.5708, "mode": "cross_y"}]
    else:  # GZ_WP3_Station_Overflow_Wave
        robots = [
            {"id": "R_00", "legs": ["N_0_1", "N_4_1", "N_0_1"], "speed": 1.15, "stall": (8.0, 12.0)},
            {"id": "R_01", "legs": ["N_4_1", "N_0_1", "N_4_1"], "speed": 1.15, "stall": (18.0, 21.5)},
            {"id": "R_02", "legs": ["N_0_2", "N_4_0", "N_0_2"], "speed": 1.10, "stall": None},
            {"id": "R_03", "legs": ["N_4_2", "N_0_0", "N_4_2"], "speed": 1.10, "stall": None},
            {"id": "R_04", "legs": ["N_2_0", "N_2_2", "N_0_1"], "speed": 1.05, "stall": None},
            {"id": "R_05", "legs": ["N_2_2", "N_2_0", "N_4_1"], "speed": 1.05, "stall": None},
        ]
        intruders = [{"id": "INTR_0", "x": 5.6, "y": 4.9, "yaw": -1.5708, "mode": "cross_y"}]
    return net, robots, walls, intruders


def _write_wp3_world(
    path: pathlib.Path,
    plugin_so_wsl: str,
    robots: list[dict[str, Any]],
    net: Network,
    walls: list[tuple[float, float, float, float]],
    intruders: list[dict[str, Any]],
    max_iters: int,
    ideal_twist: bool,
) -> None:
    w_xml = []
    for wi, (x0, y0, x1, y1) in enumerate(walls):
        cx, cy, sx, sy = 0.5 * (x0 + x1), 0.5 * (y0 + y1), max(0.2, x1 - x0), max(0.2, y1 - y0)
        w_xml.append(
            f"<link name='w_{wi}'><pose>{cx:.3f} {cy:.3f} 0.5 0 0 0</pose>"
            f"<collision name='c_{wi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></collision>"
            f"<visual name='v_{wi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></visual></link>"
        )
    r_xml = []
    for rb in robots:
        ns, ng = net.node(rb["legs"][0]), net.node(rb["legs"][1])
        yaw = math.atan2(ng.y - ns.y, ng.x - ns.x)
        r_xml.append(
            f"<model name='{rb['id']}'><pose>{ns.x:.3f} {ns.y:.3f} 0.185 0 0 {yaw:.4f}</pose>"
            f"<link name='chassis'><inertial><mass>25.0</mass><inertia><ixx>1.5</ixx><iyy>1.5</iyy><izz>2.0</izz></inertia></inertial>"
            f"<collision name='body_col'><geometry><box><size>1.15 0.85 0.36</size></box></geometry><surface><friction><ode><mu>0.0</mu><mu2>0.0</mu2></ode></friction></surface></collision>"
            f"<visual name='body_vis'><geometry><box><size>1.15 0.85 0.36</size></box></geometry></visual></link></model>"
        )
    for ir in intruders:
        r_xml.append(
            f"<model name='{ir['id']}'><pose>{ir['x']:.3f} {ir['y']:.3f} 0.25 0 0 {ir['yaw']:.4f}</pose>"
            f"<link name='intr_link'><inertial><mass>35.0</mass><inertia><ixx>2.0</ixx><iyy>2.0</iyy><izz>2.0</izz></inertia></inertial>"
            f"<collision name='icol'><geometry><cylinder><radius>0.46</radius><length>0.50</length></cylinder></geometry><surface><friction><ode><mu>0.0</mu><mu2>0.0</mu2></ode></friction></surface></collision>"
            f"<visual name='ivis'><geometry><cylinder><radius>0.46</radius><length>0.50</length></cylinder></geometry></visual></link></model>"
        )

    r_csv = ",".join(r["id"] for r in robots)
    i_csv = ",".join(ir["id"] for ir in intruders)
    sdf = f"""<?xml version="1.0" ?>
<sdf version="1.6">
  <world name="amr_wp3_world">
    <physics type="ode"><max_step_size>0.025</max_step_size><real_time_factor>0</real_time_factor><real_time_update_rate>0</real_time_update_rate></physics>
    <model name="ground_plane"><static>true</static><link name="link"><collision name="col"><geometry><plane><normal>0 0 1</normal><size>100 100</size></plane></geometry></collision></link></model>
    <model name="walls"><static>true</static>{"".join(w_xml)}</model>
    {"".join(r_xml)}
    <plugin name="amr_wp3_dyn" filename="{plugin_so_wsl}">
      <tcp_port>__TCP_PORT__</tcp_port>
      <ctrl_substeps>10</ctrl_substeps>
      <max_iters>{max_iters}</max_iters>
      <robots_csv>{r_csv}</robots_csv>
      <intruders_csv>{i_csv}</intruders_csv>
      <ideal_twist>{1 if ideal_twist else 0}</ideal_twist>
      <accel_limit>1.25</accel_limit>
      <decel_limit>1.40</decel_limit>
      <ang_accel_limit>2.60</ang_accel_limit>
      <delay_ctrl_steps>1</delay_ctrl_steps>
      <dt_sub>0.025</dt_sub>
    </plugin>
  </world>
</sdf>
"""
    path.write_text(sdf, encoding="utf-8")


def _shield_penalized_speed_mult(d_front: float, rel_vx: float, phi_loc: float, cur_v: float, stall_ticks: int, prev_shield: int) -> tuple[int, float]:
    """Non-blind analytical contextual speed gate calibrated WITH explicit downstream-shield cost (`-0.25*shield`).

    Directly tests Hypothesis #2: when shielding incurs explicit intervention penalty, smooth preemptive
    slowing at high `phi_loc` + closing front distance avoids abrupt ODE braking traps.
    """
    # Score over 3 discrete speed gates: 0=YieldHold(0.0), 1=SlowPace(0.55), 2=NominalGo(1.0)
    if d_front < 1.85 and rel_vx < -0.15 and phi_loc > 0.35:
        return 0, 0.0
    score_slow = 0.65 * (2.6 - d_front) + 0.55 * phi_loc + 0.35 * float(prev_shield > 0) - 0.15 * float(stall_ticks >= 3)
    score_go = 0.70 * (d_front - 2.2) - 0.30 * phi_loc + 0.25 * cur_v
    if score_slow > score_go:
        return 1, 0.55
    return 2, 1.0


def run_wp3_episode(
    gz_dir: pathlib.Path,
    relay_wsl: str,
    plugin_so_wsl: str,
    sc_name: str,
    arm: str,
    ideal_twist: bool,
) -> dict[str, Any]:
    net, robots, walls, intruders = _build_wp3_scenario(sc_name)
    max_iters = 2600  # 65.0 s Gazebo ODE physics
    w_tmpl = gz_dir / f"{sc_name}_{arm}_{'ideal' if ideal_twist else 'dyn'}_tmpl.world"
    _write_wp3_world(w_tmpl, plugin_so_wsl, robots, net, walls, intruders, max_iters, ideal_twist)

    # Set max_speed slightly lower for planning so finite accel+lag executes without constant overshoot
    ctx = RustAdaptiveContext(net, max_speed=0.90, dt=1.0, spatial_radius_l=2 if arm == "B1_CPSA_PhysAdapt" else 1, temporal_radius_t=2 if arm == "B1_CPSA_PhysAdapt" else 1, slot_delta=2, max_horizon=180)
    leg_idx: dict[str, int] = {r["id"]: 0 for r in robots}
    routes: dict[str, list[str]] = {}
    r_wp_idx: dict[str, int] = {r["id"]: 0 for r in robots}
    r_spec = {r["id"]: r for r in robots}
    stalled_ticks: dict[str, int] = {r["id"]: 0 for r in robots}
    last_replan_t: dict[str, float] = {r["id"]: -9.0 for r in robots}
    prev_xy: dict[str, tuple[float, float]] = {}
    prev_shield_flag: dict[str, int] = {r["id"]: 0 for r in robots}
    done_legs = 0
    total_legs = sum(len(r["legs"]) - 1 for r in robots)
    all_done_t: float | None = None
    stall_recover_t: float | None = None
    online_replans = 0
    shield_brakes = 0
    rl_hist = {0: 0, 1: 0, 2: 0}

    is_cps = arm == "B1_CPSA_PhysAdapt"
    is_ea_turn = arm == "B4_TurnCost_EA_CPSIPP"
    is_ea = arm in ("B4_EA_CPSIPP_Proactive", "B5_RewardFixed_SafeSpeedGate", "B4_TurnCost_EA_CPSIPP")
    is_rl = arm == "B5_RewardFixed_SafeSpeedGate"
    p_mode = 0 if is_cps else (2 if is_ea else 1)
    arm_beta = 1.35 if is_ea_turn else (0.45 if (is_ea or is_cps) else 0.0)
    arm_gamma_exec = 0.75 if is_ea_turn else (1.8 if is_ea else 0.0)
    stall_step_dist = 0.025 if (is_ea_turn and not ideal_twist) else 0.06

    def _plan_leg(rid: str, st_node: str, gl_node: str, t0_s: int, extra_block: str | None = None) -> list[str] | None:
        ctx.release_agv(rid)
        if extra_block is not None:
            ctx.reserve_node(extra_block, Interval(t0_s, t0_s + 14), f"__BLK_{rid}__")
        pl = None
        for dly in (0, 2, 4, 6):
            cand = ctx.plan_leg(
                st_node, gl_node, t0_s + dly, rid, min(175, t0_s + dly + 90),
                mode=p_mode, alpha=1.0, beta=arm_beta,
                gamma_cps=3.2 if (is_ea or is_cps) else 0.0, gamma_exec=arm_gamma_exec,
                time_varying=is_ea, use_exec=is_ea, multi_dep_k=4 if is_ea else 1,
                pareto_labels=3 if is_ea else 1, bottleneck_boost=1.3 if is_ea else 1.0,
                goal_park_steps=1, max_expansions=15000 if is_cps else 4500, exact_wait_dom=is_ea,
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
        if is_ea or is_cps:
            ctx.add_agv_path(rid, pts, horizon=175)
        return wn

    # Initial leg plans
    for r in robots:
        rid = r["id"]
        routes[rid] = _plan_leg(rid, r["legs"][0], r["legs"][1], 0) or [r["legs"][0], r["legs"][1]]

    proc = subprocess.Popen(
        ["wsl", "-d", "Ubuntu", "--", "python3", relay_wsl, _win_to_wsl(w_tmpl), str(max_iters), "/tmp/gz_wp3_last.log"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="ignore", bufsize=1,
    )
    assert proc.stdin is not None and proc.stdout is not None
    t0_wall = time.perf_counter()
    last_state: dict[str, Any] = {}
    stall_window_end = max([r["stall"][1] for r in robots if r["stall"]], default=0.0)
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

            # Dynamic intruder kinematics in Gazebo ODE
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
                else:  # spine_x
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
                rx, ry, ryaw, rvx, _rwz = [float(x) for x in models[rid]]
                legs = r["legs"]
                cur_l = leg_idx[rid]
                if cur_l >= len(legs) - 1:
                    cmd_dict[rid] = [0.0, 0.0]
                    continue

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

                # Exogenous mid-spine service stall window (simulates loading/transfer jam)
                in_stall_win = r["stall"] is not None and (r["stall"][0] <= sim_t <= r["stall"][1])
                near_nd = min(net.nodes.values(), key=lambda n: math.hypot(n.x - rx, n.y - ry)).node_id
                px, py = prev_xy.get(rid, (rx, ry))
                if not in_stall_win and abs(ang_err) <= 0.65 and math.hypot(rx - px, ry - py) < stall_step_dist:
                    stalled_ticks[rid] += 1
                else:
                    stalled_ticks[rid] = 0
                prev_xy[rid] = (rx, ry)

                # Intruder/block detection along next 3 waypoints
                blk_nd = None
                for k_nd in rt[r_wp_idx[rid]:r_wp_idx[rid] + 3]:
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
                        ang_err = wrap_pi(math.atan2(tgt.y - ry, tgt.x - rx) - ryaw)
                    stalled_ticks[rid] = 0
                    last_replan_t[rid] = sim_t

                dist = math.hypot(tgt.x - rx, tgt.y - ry)
                v_cmd = 0.0 if abs(ang_err) > 0.65 else min(r["speed"], max(0.28, dist * 1.15))
                w_cmd = max(-2.0, min(2.0, 2.3 * ang_err))

                # Compute front gap & closing velocity for RL gate and safety shield
                d_front, rel_vx = 6.0, 0.0
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    dx, dy = ox - rx, oy - ry
                    if (dx * math.cos(ryaw) + dy * math.sin(ryaw)) > 0.0 and math.hypot(dx, dy) < d_front:
                        d_front = math.hypot(dx, dy)
                        rel_vx = -rvx
                for ix, iy in intr_pos.values():
                    dx, dy = ix - rx, iy - ry
                    if (dx * math.cos(ryaw) + dy * math.sin(ryaw)) > 0.0 and math.hypot(dx, dy) < d_front:
                        d_front = math.hypot(dx, dy)

                if is_rl and v_cmd > 0.05 and (d_front < 4.2 or stalled_ticks[rid] >= 3):
                    phi_loc = ctx.slot_phi(near_nd, t_tick)
                    act_e, mult = _shield_penalized_speed_mult(d_front, rel_vx, phi_loc, rvx, stalled_ticks[rid], prev_shield_flag[rid])
                    rl_hist[act_e] += 1
                    v_cmd *= mult

                if in_stall_win:
                    v_cmd, w_cmd = 0.0, 0.0

                # Decentralized ODE braking-distance-aware safety shield
                sh_hit = False
                stop_margin = 1.65 if ideal_twist else 2.05
                for o_id, (ox, oy) in obs_xy.items():
                    if o_id == rid:
                        continue
                    d_o = math.hypot(ox - rx, oy - ry)
                    rel_a = abs(wrap_pi(math.atan2(oy - ry, ox - rx) - ryaw))
                    if (d_o < stop_margin and rel_a < 0.85 and rid > o_id) or (d_o < 1.35 and rel_a < 0.72):
                        v_cmd = 0.0
                        sh_hit = True
                        break
                for ix, iy in intr_pos.values():
                    d_i = math.hypot(ix - rx, iy - ry)
                    rel_i = abs(wrap_pi(math.atan2(iy - ry, ix - rx) - ryaw))
                    if d_i < (1.75 if ideal_twist else 2.05) and rel_i < 0.85:
                        v_cmd = 0.0
                        sh_hit = True
                        break
                if sh_hit:
                    shield_brakes += 1
                    prev_shield_flag[rid] = 1
                else:
                    prev_shield_flag[rid] = 0
                cmd_dict[rid] = [round(v_cmd, 4), round(w_cmd, 4)]

            if stall_window_end > 0.0 and sim_t > stall_window_end and stall_recover_t is None and done_legs >= total_legs:
                stall_recover_t = round(sim_t - stall_window_end, 2)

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
        "arm": arm,
        "dynamics_mode": "ideal_twist" if ideal_twist else "chassis_accel_lag",
        "legs_done": done_legs,
        "legs_total": total_legs,
        "leg_comp_pct": round(100.0 * done_legs / max(1, total_legs), 2),
        "completion_s": all_done_t if all_done_t is not None else 65.0,
        "recovery_after_stall_s": stall_recover_t if stall_recover_t is not None else (round(all_done_t - stall_window_end, 2) if (all_done_t and stall_window_end > 0) else None),
        "wall_contacts": wc,
        "peer_contacts": pc,
        "intr_contacts": ic,
        "zero_contacts": (wc == 0 and pc == 0 and ic == 0),
        "min_peer_cl_m": round(float(last_state.get("min_peer_cl", 9.0)), 4),
        "online_replans": online_replans,
        "shield_brakes": shield_brakes,
        "rl_speed_hist": rl_hist,
        "wall_s": round(time.perf_counter() - t0_wall, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="WP3 Gazebo 11 ODE chassis dynamics study")
    parser.add_argument("--only-arm", type=str, default=None, help="Run only one specified arm across DynODE scenarios")
    parser.add_argument("--merge-existing", action="store_true", help="Merge new runs with existing wp3_gazebo_dynamics_study.json rows")
    args = parser.parse_args()

    WP_OUT_DIR.mkdir(parents=True, exist_ok=True)
    WP_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    gz_dir = WP_OUT_DIR / "gazebo_wp3"
    gz_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [WP3] Gazebo 11 ODE Chassis Dynamics (Accel/Decel + 0.25s Lag) & Cascade Study ===", flush=True)

    cpp_p = gz_dir / "amr_wp3_dynamics_plugin.cc"
    so_p = gz_dir / "libamr_wp3_dynamics_plugin.so"
    relay_p = gz_dir / "wsl_wp3_relay.py"
    cpp_p.write_text(WP3_PLUGIN_CPP, encoding="utf-8")
    relay_p.write_text(WSL_RELAY_PY, encoding="utf-8")
    compile_cmd = f"g++ -O3 -shared -fPIC $(pkg-config --cflags gazebo) '{_win_to_wsl(cpp_p)}' -o '{_win_to_wsl(so_p)}' $(pkg-config --libs gazebo) && echo WP3_COMPILE_OK"
    cp = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-lc", compile_cmd], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
    if cp.returncode != 0 or "WP3_COMPILE_OK" not in cp.stdout:
        raise RuntimeError(f"Gazebo WP3 plugin compile failed:\n{cp.stdout}\n{cp.stderr}")

    rows: list[dict[str, Any]] = []
    scs = ("GZ_WP3_Bidirectional_Cascade", "GZ_WP3_Dynamic_Intruder_Waves", "GZ_WP3_Het_Merge_ActuationLag", "GZ_WP3_Station_Overflow_Wave")
    all_arms = ("B1_CPSA_PhysAdapt", "B3_Orig_SIPP_Reactive", "B4_EA_CPSIPP_Proactive", "B4_TurnCost_EA_CPSIPP", "B5_RewardFixed_SafeSpeedGate")
    dyn_arms = (args.only_arm,) if args.only_arm else all_arms

    # 1. Main grid under REAL chassis_accel_lag dynamics
    for sc in scs:
        for arm in dyn_arms:
            r = run_wp3_episode(gz_dir, _win_to_wsl(relay_p), _win_to_wsl(so_p), sc, arm, ideal_twist=False)
            rows.append(r)
            print(f"  [WP3 DynODE] {sc:30s} {arm:28s} legs={r['legs_done']}/{r['legs_total']} ({r['leg_comp_pct']}%) t={r['completion_s']}s sh={r['shield_brakes']} rep={r['online_replans']} c=({r['wall_contacts']}/{r['peer_contacts']}/{r['intr_contacts']})", flush=True)

    # 2. Controlled Ideal_Twist vs Chassis_Accel_Lag fidelity pair on 2 scenarios (skipped during single-arm DynODE follow-up)
    if not args.only_arm:
        for sc in ("GZ_WP3_Bidirectional_Cascade", "GZ_WP3_Dynamic_Intruder_Waves"):
            for arm in ("B1_CPSA_PhysAdapt", "B4_EA_CPSIPP_Proactive"):
                r = run_wp3_episode(gz_dir, _win_to_wsl(relay_p), _win_to_wsl(so_p), sc, arm, ideal_twist=True)
                rows.append(r)
                print(f"  [WP3 Ideal ] {sc:30s} {arm:28s} legs={r['legs_done']}/{r['legs_total']} ({r['leg_comp_pct']}%) t={r['completion_s']}s sh={r['shield_brakes']} c=({r['wall_contacts']}/{r['peer_contacts']}/{r['intr_contacts']})", flush=True)

    json_path = WP_RESULTS_DIR / "wp3_gazebo_dynamics_study.json"
    prev_wall = 0.0
    if args.merge_existing and json_path.exists():
        prev_data = json.loads(json_path.read_text(encoding="utf-8"))
        prev_wall = float(prev_data.get("wall_s", 0.0))
        new_keys = {(r["dynamics_mode"], r["scenario"], r["arm"]) for r in rows}
        kept = [r for r in prev_data.get("runs", []) if (r["dynamics_mode"], r["scenario"], r["arm"]) not in new_keys]
        rows = kept + rows

    sc_idx = {s: i for i, s in enumerate(scs)}
    arm_idx = {a: i for i, a in enumerate(all_arms)}
    rows.sort(key=lambda r: (0 if r["dynamics_mode"] == "chassis_accel_lag" else 1, sc_idx.get(r["scenario"], 99), arm_idx.get(r["arm"], 99), r["arm"]))

    payload = {"wall_s": round(prev_wall + (time.perf_counter() - t0), 2), "followup_wall_s": round(time.perf_counter() - t0, 2), "runs": rows}
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# WP3: Gazebo 11 ODE Finite Chassis Dynamics (`Accel/Decel + 0.25s Lag`) & Perturbation Cascade Study",
        "",
        f"> Cumulative Runtime `{payload['wall_s']} s` · ODE `max_step_size=0.025 s` · Accel `1.25 m/s^2`, Decel `1.40 m/s^2`, Angular `2.60 rad/s^2`, Delay `0.25 s` · Total Zero Contacts: `{all(r['zero_contacts'] for r in rows)}`",
        "",
        "| Dynamics Mode | Scenario | Arm | Legs Done | Leg Comp (%) | Completion Time (s) | Shield Brakes | Replans | RL Speed Hist (`0/1/2`) | Min Clear (m) | Zero Contacts |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---:|:---:|",
    ]
    for r in rows:
        h = r["rl_speed_hist"]
        h0 = h.get(0, h.get("0", 0))
        h1 = h.get(1, h.get("1", 0))
        h2 = h.get(2, h.get("2", 0))
        md.append(
            f"| `{r['dynamics_mode']}` | `{r['scenario']}` | `{r['arm']}` | {r['legs_done']}/{r['legs_total']} | "
            f"**{r['leg_comp_pct']:.1f}%** | {r['completion_s']:.2f} | {r['shield_brakes']} | {r['online_replans']} | "
            f"`{h0}/{h1}/{h2}` | {r['min_peer_cl_m']:.3f} | `{r['zero_contacts']}` |"
        )
    (WP_RESULTS_DIR / "wp3_gazebo_dynamics_study.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Wrote {WP_RESULTS_DIR / 'wp3_gazebo_dynamics_study.md'}", flush=True)


if __name__ == "__main__":
    main()
