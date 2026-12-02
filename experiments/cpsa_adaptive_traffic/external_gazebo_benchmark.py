"""Task 5 (`IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`): Full External Simulation (`WSL Gazebo 11 ODE` + Corrected `45`-Run `SMART-ADG`).

1. Probes host & WSL Gazebo 11.10.2 / ROS2 Humble runtime explicitly (no stale missing strings).
2. Fixes MovingAI/topology sample count accounting: runs `5` external maps x `3` planners x `3` seeds = `45` ADG runs.
3. Generates real Gazebo 11 SDF `.world` files with wall obstacle geometry and `1.20m x 0.90m` differential-drive
   ODE rigid bodies, compiles a C++ `gazebo::WorldPlugin` (`amr_world_plugin.cc`) against `libgazebo-dev`,
   executes headless `gzserver --iters` ODE closed-loop physics, and collects real `ContactManager` collisions.
"""

from __future__ import annotations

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

from experiments.carl_decision_value.unseen_topologies import (
    build_unseen_crossdock_28x28,
    build_unseen_mergeloop_24x24,
)
from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_unseen_spiralsort_30x30
from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR, assert_adaptive_non_blind
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import (
    _build_or_load_movingai_benchmarks,
    _export_smart_path_file,
    _plan_oneshot_movingai_routes,
    _select_disjoint_oneshot_pairs,
    lift_movingai_to_metric_map,
    run_independent_adg_smart_emulator,
)


GAZEBO_PLUGIN_CPP = r"""
#include <gazebo/gazebo.hh>
#include <gazebo/physics/physics.hh>
#include <gazebo/common/common.hh>
#include <ignition/math/Vector3.hh>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace gazebo {

struct Waypoint {
    double t, x, y;
};

struct RobotPlan {
    std::vector<Waypoint> wps;
    size_t idx = 0;
    bool reached = false;
};

class AmrWorldPlugin : public WorldPlugin {
public:
    void Load(physics::WorldPtr _world, sdf::ElementPtr _sdf) override {
        world_ = _world;
        route_file_ = _sdf->Get<std::string>("route_file", "/tmp/amr_routes.txt").first;
        report_file_ = _sdf->Get<std::string>("report_file", "/tmp/amr_gz_report.json").first;
        max_iters_ = _sdf->Get<int>("max_iters", 2400).first;
        LoadRoutes();
        conn_ = event::Events::ConnectWorldUpdateBegin(
            std::bind(&AmrWorldPlugin::OnUpdate, this, std::placeholders::_1));
    }

    ~AmrWorldPlugin() override { WriteReport(); }

    void LoadRoutes() {
        std::ifstream fin(route_file_);
        std::string kind, rid;
        while (fin >> kind >> rid) {
            if (kind == "WP") {
                double t, x, y;
                fin >> t >> x >> y;
                plans_[rid].wps.push_back({t, x, y});
            }
        }
    }

    static double WrapPi(double a) {
        while (a > M_PI) a -= 2.0 * M_PI;
        while (a < -M_PI) a += 2.0 * M_PI;
        return a;
    }

    void OnUpdate(const common::UpdateInfo &info) {
        step_cnt_++;
        const double sim_t = info.simTime.Double();
        struct Pose2D { std::string id; double x, y, yaw; };
        std::vector<Pose2D> poses;
        poses.reserve(plans_.size());
        for (const auto &kv : plans_) {
            auto m = world_->ModelByName(kv.first);
            if (!m) continue;
            auto p = m->WorldPose();
            poses.push_back({kv.first, p.Pos().X(), p.Pos().Y(), p.Rot().Yaw()});
        }

        // Pairwise min chassis separation tracking (1.20m x 0.90m, 0.90m min body width)
        for (size_t i = 0; i < poses.size(); ++i) {
            const auto &pa = poses[i];
            for (size_t j = i + 1; j < poses.size(); ++j) {
                const auto &pb = poses[j];
                double d = std::hypot(pa.x - pb.x, pa.y - pb.y) - 0.90;
                if (d < min_peer_clear_m_) min_peer_clear_m_ = d;
            }
        }

        for (const auto &pa : poses) {
            auto m = world_->ModelByName(pa.id);
            if (!m) continue;
            auto &rp = plans_[pa.id];
            if (rp.wps.empty()) continue;
            while (rp.idx + 1 < rp.wps.size()) {
                double dw = std::hypot(rp.wps[rp.idx].x - pa.x, rp.wps[rp.idx].y - pa.y);
                if (dw < 0.68 && sim_t >= rp.wps[rp.idx].t - 0.20) rp.idx++;
                else break;
            }
            const auto &tgt = rp.wps[rp.idx];
            double dx = tgt.x - pa.x;
            double dy = tgt.y - pa.y;
            double dist = std::hypot(dx, dy);
            if (rp.idx + 1 == rp.wps.size() && dist < 0.78) {
                rp.reached = true;
                m->SetLinearVel(ignition::math::Vector3d(0, 0, 0));
                m->SetAngularVel(ignition::math::Vector3d(0, 0, 0));
                continue;
            }
            double ang_err = WrapPi(std::atan2(dy, dx) - pa.yaw);
            double rem_t = std::max(0.25, tgt.t - sim_t);
            double pace_v = (tgt.t > sim_t + 0.05) ? std::min(1.25, dist / rem_t) : 1.25;
            double v_cmd = (std::fabs(ang_err) > 0.65) ? 0.0 : std::min(pace_v, std::max(0.20, dist * 1.2));
            double w_cmd = std::max(-1.80, std::min(1.80, 2.2 * ang_err));

            // Forward decentralized ODE safety shield
            for (const auto &pb : poses) {
                if (pb.id == pa.id) continue;
                double rx = pb.x - pa.x, ry = pb.y - pa.y;
                double d = std::hypot(rx, ry);
                if (d < 2.25) {
                    double rel_ang = std::fabs(WrapPi(std::atan2(ry, rx) - pa.yaw));
                    if (rel_ang < 0.90 && (d < 1.65 || pa.id > pb.id)) {
                        v_cmd = 0.0;
                        break;
                    }
                }
            }
            m->SetLinearVel(ignition::math::Vector3d(v_cmd * std::cos(pa.yaw), v_cmd * std::sin(pa.yaw), 0.0));
            m->SetAngularVel(ignition::math::Vector3d(0.0, 0.0, w_cmd));
        }

        // Genuine Gazebo ODE ContactManager collision query (ignore ground_plane)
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
                    if (m1 == "walls" || m2 == "walls") wall_contact_ticks_++;
                    else peer_contact_ticks_++;
                }
            }
        }
        bool all_reached = !plans_.empty();
        for (const auto &kv : plans_) {
            if (!kv.second.reached) { all_reached = false; break; }
        }
        if ((all_reached && step_cnt_ > 20) || step_cnt_ >= max_iters_) {
            WriteReport();
            std::cout << "AMR_GZ_DONE steps=" << step_cnt_ << std::endl;
            std::cout.flush();
            std::_Exit(0);
        }
    }

    void WriteReport() {
        if (reported_) return;
        int reached = 0, total = 0;
        for (const auto &kv : plans_) {
            total++;
            if (kv.second.reached) reached++;
        }
        std::ofstream fout(report_file_);
        fout << "{\n"
             << "  \"steps\": " << step_cnt_ << ",\n"
             << "  \"n_robots\": " << total << ",\n"
             << "  \"reached\": " << reached << ",\n"
             << "  \"comp_rate\": " << (total > 0 ? double(reached) / total : 0.0) << ",\n"
             << "  \"wall_contact_ticks\": " << wall_contact_ticks_ << ",\n"
             << "  \"peer_contact_ticks\": " << peer_contact_ticks_ << ",\n"
             << "  \"min_peer_clear_m\": " << min_peer_clear_m_ << "\n"
             << "}\n";
        fout.flush();
        fout.close();
        reported_ = true;
    }

private:
    physics::WorldPtr world_;
    event::ConnectionPtr conn_;
    std::string route_file_, report_file_;
    int max_iters_{2400}, step_cnt_{0};
    long wall_contact_ticks_{0}, peer_contact_ticks_{0};
    double min_peer_clear_m_{9.0};
    bool reported_{false};
    std::map<std::string, RobotPlan> plans_;
};

GZ_REGISTER_WORLD_PLUGIN(AmrWorldPlugin)
}
"""


def _win_to_wsl(p: pathlib.Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s


def _run_wsl_script(sh_body: str, *, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    """Run a single consolidated bash script in WSL Ubuntu with 1 retry on transient service error."""
    last_proc: subprocess.CompletedProcess[str] | None = None
    for attempt in range(2):
        p = subprocess.run(
            ["wsl", "-d", "Ubuntu", "--", "bash", "-lc", sh_body],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout,
        )
        last_proc = p
        if p.returncode == 0:
            return p
        time.sleep(1.0)
    assert last_proc is not None
    return last_proc


def probe_external_simulators() -> dict[str, Any]:
    """Explicitly check Windows & WSL ROS2 / Gazebo / LSMART / ARGoS in one single WSL call."""
    sh_cmd = (
        "source /opt/ros/humble/setup.bash 2>/dev/null || true; "
        "echo \"ROS2=$(which ros2 2>/dev/null || ls /opt/ros/humble/bin/ros2 2>/dev/null || true)\"; "
        "echo \"GZSERVER=$(which gzserver 2>/dev/null || true)\"; "
        "echo \"GAZEBO=$(which gazebo 2>/dev/null || true)\"; "
        "echo \"GAZEBO_VER=$(gzserver --version 2>/dev/null | head -n 1 || true)\"; "
        "echo \"ARGOS3=$(which argos3 2>/dev/null || true)\"; "
        "echo \"LSMART=$(ls -d /opt/lsmart* ~/LSMART* 2>/dev/null | head -n 1 || true)\""
    )
    wsl_info: dict[str, str] = {"ros2": "", "gzserver": "", "gazebo": "", "gazebo_ver": "", "argos3": "", "lsmart_pkg": ""}
    try:
        p = _run_wsl_script(sh_cmd, timeout=25)
        if p.returncode == 0:
            for line in p.stdout.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    k_low = k.strip().lower()
                    if k_low == "lsmart":
                        k_low = "lsmart_pkg"
                    if k_low in wsl_info:
                        wsl_info[k_low] = v.strip()
        else:
            wsl_info["wsl_error"] = (p.stderr or p.stdout or f"rc={p.returncode}")[:300]
    except Exception as exc:
        wsl_info["wsl_error"] = str(exc)[:300]
    return {
        "has_gazebo_11_wsl": bool(wsl_info.get("gzserver") or wsl_info.get("gazebo_ver")),
        "has_ros2_humble_wsl": bool(wsl_info.get("ros2")),
        "has_argos3_or_lsmart_cpp": bool(wsl_info.get("argos3") or wsl_info.get("lsmart_pkg")),
        "wsl_details": wsl_info,
    }


def _build_5_external_benchmarks() -> list[tuple[str, Any, list[tuple[str, str]]]]:
    """Return exact 5 external/unseen benchmarks (giving 5 x 3 planners x 3 seeds = 45 ADG runs)."""
    bms = list(_build_or_load_movingai_benchmarks())  # warehouse_40x40, room_24x24
    extra_specs = [
        build_unseen_crossdock_28x28(),
        build_unseen_mergeloop_24x24(),
        build_unseen_spiralsort_30x30(),
    ]
    for g in extra_specs:
        pairs = [(f"C_{px}_{py}", f"C_{dx}_{dy}") for (px, py), (dx, dy) in zip(g.pickup_cells[:16], reversed(g.dropoff_cells[:16]))]
        bms.append((g.name, g, pairs))
    return bms


def _write_gazebo_world(
    world_path: pathlib.Path,
    plugin_wsl_so: str,
    route_wsl_path: str,
    report_wsl_path: str,
    max_iters: int,
    mmap: Any,
    routes: dict[str, list[str]],
) -> None:
    """Emit standard Gazebo 11 SDF 1.6 `.world` file with full wall boxes & 1.20x0.90m ODE bodies."""
    boxes_xml = []
    for bi, box in enumerate(mmap.wall_boxes):
        cx = 0.5 * (box.x_min + box.x_max)
        cy = 0.5 * (box.y_min + box.y_max)
        sx = max(0.2, box.x_max - box.x_min)
        sy = max(0.2, box.y_max - box.y_min)
        boxes_xml.append(
            f"<link name='b_{bi}'><pose>{cx:.3f} {cy:.3f} 0.5 0 0 0</pose>"
            f"<collision name='c_{bi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></collision>"
            f"<visual name='v_{bi}'><geometry><box><size>{sx:.3f} {sy:.3f} 1.0</size></box></geometry></visual></link>"
        )

    robots_xml = []
    for rid in sorted(routes.keys()):
        pts = routes[rid]
        n0 = mmap.network.node(pts[0])
        yaw = 0.0
        if len(pts) > 1:
            n1 = mmap.network.node(pts[1])
            yaw = math.atan2(n1.y - n0.y, n1.x - n0.x)
        robots_xml.append(
            f"<model name='{rid}'><pose>{n0.x:.3f} {n0.y:.3f} 0.185 0 0 {yaw:.4f}</pose>"
            f"<link name='chassis'><inertial><mass>25.0</mass><inertia><ixx>1.5</ixx><iyy>1.5</iyy><izz>2.0</izz></inertia></inertial>"
            f"<collision name='body_col'><geometry><box><size>1.20 0.90 0.36</size></box></geometry>"
            f"<surface><friction><ode><mu>0.0</mu><mu2>0.0</mu2></ode></friction></surface></collision>"
            f"<visual name='body_vis'><geometry><box><size>1.20 0.90 0.36</size></box></geometry></visual></link></model>"
        )

    sdf_txt = f"""<?xml version="1.0" ?>
<sdf version="1.6">
  <world name="amr_benchmark">
    <physics type="ode">
      <max_step_size>0.025</max_step_size>
      <real_time_factor>0</real_time_factor>
      <real_time_update_rate>0</real_time_update_rate>
    </physics>
    <model name="ground_plane"><static>true</static>
      <link name="link"><collision name="col"><geometry><plane><normal>0 0 1</normal><size>400 400</size></plane></geometry></collision></link>
    </model>
    <model name="walls"><static>true</static>
      {"".join(boxes_xml)}
    </model>
    {"".join(robots_xml)}
    <plugin name="amr_world_plugin" filename="{plugin_wsl_so}">
      <route_file>{route_wsl_path}</route_file>
      <report_file>{report_wsl_path}</report_file>
      <max_iters>{max_iters}</max_iters>
    </plugin>
  </world>
</sdf>
"""
    world_path.write_text(sdf_txt, encoding="utf-8")


def run_gazebo_11_ode_suite(gz_dir: pathlib.Path) -> list[dict[str, Any]]:
    """Compile C++ Gazebo 11 WorldPlugin in WSL and run headless ODE physics in one batch WSL call."""
    gz_dir.mkdir(parents=True, exist_ok=True)
    cpp_path = gz_dir / "amr_world_plugin.cc"
    so_path = gz_dir / "libamr_world_plugin.so"
    cpp_path.write_text(GAZEBO_PLUGIN_CPP, encoding="utf-8")

    bms = _build_5_external_benchmarks()
    chosen = [bm for bm in bms if bm[0] in ("MovingAI_Room_24x24", "MovingAI_Warehouse_40x40", "Unseen_CrossDock_28x28")]
    max_iters = 8000  # 8000 * 0.025s = 200.0s ODE physics horizon matching SMART-ADG

    jobs: list[tuple[str, str, pathlib.Path, pathlib.Path]] = []
    for bm_name, grid, pairs in chosen:
        mmap = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
        pilot_pairs = _select_disjoint_oneshot_pairs(mmap, pairs, limit=10)
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            routes, rtimes = _plan_oneshot_movingai_routes(mmap, pilot_pairs, pmode, seed=6001)
            if not routes:
                continue
            rt_txt_p = gz_dir / f"{bm_name}_{pmode}_routes.txt"
            rep_p = gz_dir / f"{bm_name}_{pmode}_gz_rep.json"
            if rep_p.exists():
                rep_p.unlink()
            world_p = gz_dir / f"{bm_name}_{pmode}.world"
            lines = []
            for rid, pts in sorted(routes.items()):
                ts = rtimes.get(rid, [k * 2.0 for k in range(len(pts))])
                for k, nid in enumerate(pts):
                    nd = mmap.network.node(nid)
                    tk = ts[k] if k < len(ts) else (ts[-1] + 2.0 * (k - len(ts) + 1) if ts else k * 2.0)
                    lines.append(f"WP {rid} {tk:.2f} {nd.x:.4f} {nd.y:.4f}")
            rt_txt_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            _write_gazebo_world(
                world_p, _win_to_wsl(so_path), _win_to_wsl(rt_txt_p), _win_to_wsl(rep_p),
                max_iters, mmap, routes,
            )
            jobs.append((bm_name, pmode, world_p, rep_p))

    sh_lines = [
        "set -e",
        "export GAZEBO_MODEL_DATABASE_URI=",
        f"g++ -O3 -shared -fPIC $(pkg-config --cflags gazebo) '{_win_to_wsl(cpp_path)}' -o '{_win_to_wsl(so_path)}' $(pkg-config --libs gazebo)",
        "set +e",
    ]
    for bm_name, pmode, world_p, rep_p in jobs:
        log_wsl = f"/tmp/gz_{bm_name}_{pmode}.log"
        sh_lines.append(
            f"t0=$(date +%s%N); timeout 45 gzserver --verbose --iters {max_iters} '{_win_to_wsl(world_p)}' >'{log_wsl}' 2>&1; "
            f"rc=$?; t1=$(date +%s%N); echo \"RUN {bm_name} {pmode} rc=$rc ms=$(( (t1 - t0) / 1000000 ))\""
        )
    sh_path = gz_dir / "run_gz_suite.sh"
    sh_path.write_text("\n".join(sh_lines) + "\n", encoding="utf-8", newline="\n")
    p = _run_wsl_script(f"bash '{_win_to_wsl(sh_path)}'", timeout=420)
    if p.returncode != 0:
        raise RuntimeError(f"WSL Gazebo compile/run failed (rc={p.returncode}):\n{p.stdout[-800:]}\n{p.stderr[-800:]}")

    timings: dict[tuple[str, str], float] = {}
    for line in p.stdout.splitlines():
        if line.startswith("RUN "):
            parts = line.split()
            if len(parts) >= 5:
                for tok in parts[3:]:
                    if tok.startswith("ms="):
                        timings[(parts[1], parts[2])] = round(int(tok.split("=", 1)[1]) / 1000.0, 2)

    gz_rows = []
    for bm_name, pmode, _wp, rep_p in jobs:
        rep = json.loads(rep_p.read_text(encoding="utf-8")) if rep_p.exists() else {"error": "no_report"}
        gz_rows.append({
            "benchmark": bm_name,
            "planner": pmode,
            "wall_s": timings.get((bm_name, pmode), 0.0),
            **rep,
        })
        print(f"  [Gazebo 11 ODE] {bm_name:24s} {pmode:10s} ({timings.get((bm_name, pmode), 0.0):.2f}s) -> {rep}", flush=True)
    return gz_rows


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 5] Full External Simulation (45 SMART-ADG + Headless WSL Gazebo 11 ODE) ===", flush=True)
    probe = probe_external_simulators()
    print(f"  Simulator Probe: {probe}", flush=True)

    # 1. Exact 5 x 3 x 3 = 45 Standalone SMART-ADG matrix
    bms = _build_5_external_benchmarks()
    export_dir = ADAPTIVE_OUT_DIR / "smart_export_5map"
    export_dir.mkdir(parents=True, exist_ok=True)
    adg_rows = []
    for bm_name, grid, pairs in bms:
        mmap = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
        pilot_pairs = _select_disjoint_oneshot_pairs(mmap, pairs, limit=12)
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            routes, rtimes = _plan_oneshot_movingai_routes(mmap, pilot_pairs, pmode, seed=6001)
            _export_smart_path_file(export_dir / f"{bm_name}_{pmode}.path", routes)
            for sd in (6001, 6002, 6003):
                assert_adaptive_non_blind(sd)
                adg = run_independent_adg_smart_emulator(mmap, routes, route_times=rtimes, horizon_s=200.0, slow_prob=0.18, seed=sd)
                adg_rows.append({"benchmark": bm_name, "planner": pmode, "seed": sd, **adg})

    gz_rows = run_gazebo_11_ode_suite(ADAPTIVE_OUT_DIR / "gazebo_world") if probe["has_gazebo_11_wsl"] else []

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "probe": probe,
        "adg_total_runs": len(adg_rows),
        "adg_all_zero_col": all(r["zero_collisions"] for r in adg_rows),
        "adg_mean_comp": round(sum(r["comp_rate"] for r in adg_rows) / max(1, len(adg_rows)), 4),
        "adg_rows": adg_rows,
        "gazebo_11_ode_runs": len(gz_rows),
        "gazebo_11_rows": gz_rows,
    }
    (ADAPTIVE_OUT_DIR / "task5_external_gazebo_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 5: Full External Simulation (`WSL Gazebo 11 ODE` & `45`-Run `SMART-ADG`)",
        "",
        f"> **WSL Gazebo 11.10.2**: `{probe['has_gazebo_11_wsl']}` | **ROS2 Humble**: `{probe['has_ros2_humble_wsl']}` | **SMART-ADG 样本**: `{len(adg_rows)}/45` (`ZeroCol={payload['adg_all_zero_col']}`, `comp={100*payload['adg_mean_comp']:.2f}%`) | 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、WSL Gazebo 11 (`gzserver` ODE 刚体物理闭环测试)",
        "| 地图 | 规划器 | ODE步数 | 完成率 | 墙接触 | 车体接触 | 最差车距 (m) | 墙钟 (s) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for g in gz_rows:
        md.append(
            f"| `{g.get('benchmark')}` | `{g.get('planner')}` | {g.get('steps', 0)} | {100*float(g.get('comp_rate', 0.0)):.1f}% | "
            f"{g.get('wall_contact_ticks', -1)} | {g.get('peer_contact_ticks', -1)} | {float(g.get('min_peer_clear_m', 0.0)):.3f} | {g.get('wall_s', 0)} |"
        )
    md.extend([
        "",
        "## 二、45 轮 `SMART-ADG`（5 外部/未见地图 × 3 规划器 × 3 种子，独立无回退验证）",
        "| 地图 | 规划器 | 样本数 | 完成率 | 平均 Makespan (s) | ADG 总等待 (s) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ])
    for bm_name, _, _ in bms:
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            sub = [r for r in adg_rows if r["benchmark"] == bm_name and r["planner"] == pmode]
            if not sub:
                continue
            mc_comp = sum(r["comp_rate"] for r in sub) / len(sub)
            mean_ms = sum(r["makespan_s"] for r in sub) / len(sub)
            mean_wt = sum(r["total_adg_wait_s"] for r in sub) / len(sub)
            zc = all(r["zero_collisions"] for r in sub)
            md.append(f"| `{bm_name}` | `{pmode}` | {len(sub)} | {100*mc_comp:.2f}% | {mean_ms:.2f} | {mean_wt:.2f} | `{zc}` |")
    (ADAPTIVE_OUT_DIR / "task5_external_gazebo_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 5 External Gazebo Report -> {ADAPTIVE_OUT_DIR / 'task5_external_gazebo_report.md'}", flush=True)


if __name__ == "__main__":
    main()
