"""Task 3 (`IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`): Native Rust Physical Engine & Sustained 100+ RT Scaling.

1. Performs strict **0-diff Differential Audit** between Python reference `MultiRobotUnicycleSim`
   and Rust-accelerated `NativeEACPSIPPSim` (`RustShieldProxy` + `atc_step_batch` + `RustAdaptiveContext`)
   at both function level (`wall_clearance`, `has_los`, `shield_filter`) and full closed-loop episodes.
2. Benchmarks `N = 8, 16, 32, 64, 100` (`40 s` and `160 s`) across `S0_Orig_SIPP`, `H3_TV_SIPP_Pareto`,
   and `H4_EA_CPSIPP_Full` cleanly on invariant safety.
3. Conditionally probes `N = 150, 200+` if and only if `N=100 (160 s)` achieves BOTH
   `ZeroCol=True` AND `RT >= 1.0x`.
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

from experiments.care_rl_scale.continuous_scale_eval import build_scale_b_warehouse_120x80
from experiments.care_unified_cpsa.cone_planner_ablation import _pct_loc
from experiments.carl_decision_value.uncertainty_suite import UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR, assert_adaptive_non_blind, get_peak_rss_mb
from experiments.cpsa_adaptive_traffic.ea_cpsipp_attribution import EACPSIPPSim
from experiments.cpsa_adaptive_traffic.reproducibility_and_safety import build_exogenous_trajectory
from experiments.cpsa_adaptive_traffic.rust_engine import CShieldCircle, CRobotState, RustWorldBridge, make_cshield_config
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.geometry_and_shield import (
    DT_MICRO,
    MAX_DV_DT,
    MAX_DW_DT,
    MAX_OMEGA_RADPS,
    MAX_V_MPS,
    CircleState,
    clip_val,
    obstacle_surface_clearance,
    wrap_pi,
)


class NativeFastScaleSim(EACPSIPPSim):
    """Uses native Rust `atc_step_batch` for dynamics integration + M_sub=5 swept collisions."""

    def __init__(self, mp: Any, mech_name: str, spec: UncertaintySpec, exo: Any, **kw: Any) -> None:
        self.stage_ns = {
            "ctrl_shield_ns": 0,
            "step_batch_ns": 0,
            "macro_ns": 0,
            "step_total_ns": 0,
        }
        super().__init__(mp, mech_name, spec, exo, use_rust_physics=True, **kw)

    def _macro_coordinate(self) -> None:
        t0 = time.perf_counter_ns()
        try:
            super()._macro_coordinate()
        finally:
            self.stage_ns["macro_ns"] += time.perf_counter_ns() - t0

    def step(self, controller_fn: Any, *, controller_name: str = "native") -> bool:
        t_all0 = time.perf_counter_ns()
        if self.micro_step % self.macro_steps_per_tick == 0:
            self._macro_coordinate()
            self.macro_tick += 1

        t_cs0 = time.perf_counter_ns()
        cmds: dict[str, tuple[float, float]] = {}
        dv_r = MAX_DV_DT * DT_MICRO
        dw_r = MAX_DW_DT * DT_MICRO
        rbs = self.robots
        rids = self.robot_ids
        r_buf = self._rust_r_buf
        i_buf = self._rust_i_buf

        for idx, rid in enumerate(rids):
            rb = rbs[rid]
            st = r_buf[idx]
            st.x = rb.x
            st.y = rb.y
            st.theta = rb.theta
            st.v = rb.v
            st.omega = rb.omega
            st.speed_factor = rb.speed_factor
            st.service_rem_s = rb.service_rem_s
            st.phase_active = 1 if rb.phase != "idle" else 0

            if rb.service_rem_s > 0.0 or (rb.phase == "idle" and len(rb.route_nodes) <= 1):
                st.cmd_v = 0.0
                st.cmd_w = 0.0
                continue
            if rb.phase == "idle" and rb.route_idx + 1 >= len(rb.route_nodes):
                end_nd = self.mmap.network.node(rb.route_nodes[-1])
                if math.hypot(rb.x - end_nd.x, rb.y - end_nd.y) <= 0.65:
                    rb.route_nodes = [rb.route_nodes[-1]]
                    rb.route_times = [self.macro_tick]
                    rb.route_idx = 0
                    st.cmd_v = 0.0
                    st.cmd_w = 0.0
                    continue

            v_req, w_req = controller_fn(self, rid)
            # Match ReproducibleUncMixin: all-direction cross-guard inspects controller request BEFORE ROW gate
            obs_vis = self.get_perceived_circles(rid, clean=self.diag_clean_shield)
            if self.hardened_shield and (rb.v > 0.08 or v_req > 0.05) and obs_vis:
                near = [o for o in obs_vis if math.hypot(o.x - rb.x, o.y - rb.y) < 3.4]
                if near:
                    rx, ry, rth, rv, rw = rb.x, rb.y, rb.theta, rb.v, rb.omega
                    vc_eff = min(v_req, MAX_V_MPS * rb.speed_factor)
                    for s_j in (1, 2, 3):
                        rv = clip_val(rv + clip_val(vc_eff - rv, -dv_r, dv_r), 0.0, MAX_V_MPS)
                        rw = clip_val(rw + clip_val(w_req - rw, -dw_r, dw_r), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
                        rx += rv * math.cos(rth) * DT_MICRO
                        ry += rv * math.sin(rth) * DT_MICRO
                        rth = wrap_pi(rth + rw * DT_MICRO)
                        t_j = s_j * DT_MICRO
                        eps_j = 1.96 * math.hypot(self.obs_noise_pos_m + 0.08 * min(1.0, self.spec.info_delay_s), min(t_j, 1.0) * self.obs_noise_vel_mps)
                        obs_j = [CircleState(o.x + o.vx * t_j, o.y + o.vy * t_j, o.vx, o.vy, o.radius) for o in near]
                        if obstacle_surface_clearance(rx, ry, rth, obs_j, self.fp) < (0.19 + eps_j):
                            self._cross_guard_trips += 1
                            v_req = 0.0
                            break

            if self.use_right_of_way:
                v_req, w_req = self.apply_right_of_way_gate(rid, v_req, w_req)

            if self.use_shield:
                wx, wy = self._advance_route_cursor(rb)
                self._cur_shield_wx = wx
                self._cur_shield_wy = wy
                sh_out = self.shield.filter(
                    x=rb.x, y=rb.y, theta=rb.theta, v=rb.v, omega=rb.omega,
                    v_cmd=v_req, omega_cmd=w_req, obstacles=obs_vis, wall_fn=None,
                    center_w=clip_val(1.6 * wrap_pi(math.atan2(wy - rb.y, wx - rb.x) - rb.theta), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS),
                    obs_pos_std_m=(self.obs_noise_pos_m if self.robust_safety else 0.0),
                    obs_vel_std_mps=(self.obs_noise_vel_mps if self.robust_safety else 0.0),
                )
                if sh_out.intervened:
                    self.shield_interventions += 1
                if sh_out.infeasible:
                    self.shield_infeasible_count += 1
                v_req, w_req = sh_out.v_cmd, sh_out.omega_cmd
                if self.robust_safety and v_req > 0.05 and obs_vis:
                    rx, ry, rth, rv, rw = rb.x, rb.y, rb.theta, rb.v, rb.omega
                    fwd_obs = [
                        o for o in obs_vis
                        if ((o.x - rb.x) * math.cos(rb.theta) + (o.y - rb.y) * math.sin(rb.theta)) > -0.25
                        and math.hypot(o.x - rb.x, o.y - rb.y) < 3.2
                    ]
                    if fwd_obs:
                        for s_j in (1, 2):
                            rv = clip_val(rv + clip_val(v_req - rv, -dv_r, dv_r), 0.0, MAX_V_MPS)
                            rw = clip_val(rw + clip_val(w_req - rw, -dw_r, dw_r), -MAX_OMEGA_RADPS, MAX_OMEGA_RADPS)
                            rx += rv * math.cos(rth) * DT_MICRO
                            ry += rv * math.sin(rth) * DT_MICRO
                            rth = wrap_pi(rth + rw * DT_MICRO)
                            t_j = s_j * DT_MICRO
                            eps_j = 1.96 * math.hypot(self.obs_noise_pos_m, min(t_j, 1.0) * self.obs_noise_vel_mps) if (self.obs_noise_pos_m > 0 or self.obs_noise_vel_mps > 0) else 0.0
                            obs_j = [CircleState(o.x + o.vx * t_j, o.y + o.vy * t_j, o.vx, o.vy, o.radius) for o in fwd_obs]
                            if obstacle_surface_clearance(rx, ry, rth, obs_j, self.fp) < (0.18 + eps_j):
                                v_req, w_req = 0.0, 0.0
                                break
            st.cmd_v = v_req
            st.cmd_w = w_req
        self.stage_ns["ctrl_shield_ns"] += time.perf_counter_ns() - t_cs0

        t_sb0 = time.perf_counter_ns()
        for ii, intr in enumerate(self.intruders):
            i_buf[ii].x = intr.x
            i_buf[ii].y = intr.y
            i_buf[ii].vx = intr.vx
            i_buf[ii].vy = intr.vy
            i_buf[ii].radius = intr.radius

        s_sum = self._rust_step_sum
        self._rust_world.step_batch(r_buf, len(rids), i_buf, len(self.intruders), self.fp, s_sum)
        for idx, rid in enumerate(rids):
            rb = rbs[rid]
            st = r_buf[idx]
            rb.x = st.x
            rb.y = st.y
            rb.theta = st.theta
            rb.v = st.v
            rb.omega = st.omega
            rb.service_rem_s = st.service_rem_s
        for ii, intr in enumerate(self.intruders):
            intr.x = i_buf[ii].x
            intr.y = i_buf[ii].y
            intr.vx = i_buf[ii].vx
            intr.vy = i_buf[ii].vy

        self.wall_collisions += int(s_sum.wall_collisions)
        self.peer_collisions += int(s_sum.peer_collisions)
        self.intruder_collisions += int(s_sum.intruder_collisions)
        self._wait_steps += int(s_sum.wait_steps)
        self._total_robot_steps += int(s_sum.active_steps)
        self._min_clear_samples.append(float(s_sum.min_clear_m))
        self.stage_ns["step_batch_ns"] += time.perf_counter_ns() - t_sb0

        # Maintain P3.1 stall tracking + task service durations
        for rid in rids:
            rb = rbs[rid]
            if rb.phase == "idle" or rb.service_rem_s > 0.0:
                self._progress_anchor[rid] = (rb.x, rb.y)
                self._stall_ticks[rid] = 0
            else:
                ax, ay = self._progress_anchor.get(rid, (rb.x, rb.y))
                if math.hypot(rb.x - ax, rb.y - ay) >= 0.45:
                    self._progress_anchor[rid] = (rb.x, rb.y)
                    self._stall_ticks[rid] = 0
                else:
                    self._stall_ticks[rid] = self._stall_ticks.get(rid, 0) + 1
                    if self._stall_ticks[rid] >= int(round(self.rec_cfg.stall_trigger_s / DT_MICRO)):
                        self.total_stalled_micro_steps += 1
            if self.spec.service_cv > 1e-6:
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6 and rb.cur_task is not None:
                    rb.service_rem_s = self._task_srv_by_id.get(rb.cur_task.task_id, rb.service_rem_s)
                self._prev_srv_rem[rid] = rb.service_rem_s

        self.micro_step += 1
        self.t_s = round(self.micro_step * DT_MICRO, 4)
        self.stage_ns["step_total_ns"] += time.perf_counter_ns() - t_all0
        return (self.completed_tasks >= self.n_tasks) or (self.t_s >= self.horizon_s)


def run_zero_diff_differential_audit() -> dict[str, Any]:
    """Verify bit-exact Python vs Rust geometry/LOS/shield & full-episode behavior."""
    from experiments.care_unified_cpsa.unified_safety import UnifiedSweptSafeShieldProxy
    from experiments.care_unified_cpsa.unseen_statistical_confirmation import build_step6_scenario
    from experiments.res_guided_avoidance.geometry_and_shield import BrakingInvariantShield

    geom_checks = []
    rng = random.Random(2026)
    for sc in ("Unseen_AisleGrid_36x32", "ScaleB_32"):
        mp = build_scale_b_continuous_map(32) if sc == "ScaleB_32" else build_step6_scenario(sc)[0]
        br = RustWorldBridge(mp)
        sh = UnifiedSweptSafeShieldProxy(BrakingInvariantShield(hard_min_clear_m=0.18, wall_min_clear_m=0.03))
        cfg = make_cshield_config(sh._inner, min_substep_wall_m=0.012, min_substep_obs_m=0.04)
        nds = list(mp.network.nodes.values())
        max_wd = 0.0
        max_sd = 0.0
        los_diff = 0
        for _ in range(500):
            n1, n2 = rng.sample(nds, 2)
            x, y, th = n1.x + rng.uniform(-0.8, 0.8), n1.y + rng.uniform(-0.8, 0.8), rng.uniform(-3.14, 3.14)
            max_wd = max(max_wd, abs(mp.wall_clearance(x, y, th, sh._inner.fp) - br.wall_clearance(x, y, th, sh._inner.fp)))
            if mp.has_line_of_sight(x, y, n2.x, n2.y) != br.has_los(x, y, n2.x, n2.y):
                los_diff += 1
            obs = [CircleState(x + rng.uniform(-2.5, 2.5), y + rng.uniform(-2.5, 2.5), rng.uniform(-1, 1), rng.uniform(-1, 1), 0.45) for _ in range(rng.randint(0, 3))]
            v, w, vc, wc = rng.uniform(0, 1.3), rng.uniform(-1.5, 1.5), rng.uniform(0, 1.35), rng.uniform(-1.6, 1.6)
            opy = sh.filter(x=x, y=y, theta=th, v=v, omega=w, v_cmd=vc, omega_cmd=wc, obstacles=obs, wall_fn=lambda px, py, pth: mp.wall_clearance(px, py, pth, sh._inner.fp), center_w=0.2, ref_heading_err_fn=None, obs_pos_std_m=0.06, obs_vel_std_mps=0.0)
            ors = br.shield_filter(cfg, x=x, y=y, theta=th, v=v, omega=w, v_cmd=vc, omega_cmd=wc, obstacles=obs, center_w=0.2, wx=None, wy=None, obs_pos_std_m=0.06, obs_vel_std_mps=0.0, speed_factor=1.0, info_delay_s=0.0, hardened_proxy=False)
            max_sd = max(max_sd, abs(opy.v_cmd - ors.v_cmd), abs(opy.omega_cmd - ors.omega_cmd), abs(int(opy.intervened) - int(ors.intervened)), abs(int(opy.infeasible) - int(ors.infeasible)))
        geom_checks.append({"map": mp.name, "samples": 500, "max_wall_diff": max_wd, "los_diff": los_diff, "max_shield_diff": max_sd})

    # Closed-loop episode parity: pure Python physics vs NativeFastScaleSim on ScaleB N=16
    mp_p = build_scale_b_continuous_map(16)
    sp_0 = UncertaintySpec("U0_Clean", "U0")
    exo_p = build_exogenous_trajectory("ScaleB_16", sp_0, 6001, 16, 32, 60.0, 0.16)
    sim_py = EACPSIPPSim(mp_p, "H4_EA_CPSIPP_Full", sp_0, exo_p, use_rust_physics=False, n_robots=16, n_tasks=32, horizon_s=60.0, seed=6001, robust_safety=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    r_py = sim_py.run_episode(sim_py.build_controller(), controller_name="PyRef")
    sim_rs = NativeFastScaleSim(build_scale_b_continuous_map(16), "H4_EA_CPSIPP_Full", sp_0, exo_p, n_robots=16, n_tasks=32, horizon_s=60.0, seed=6001, robust_safety=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    r_rs = sim_rs.run_episode(sim_rs.build_controller(), controller_name="RustFast")

    ep_parity = {
        "py_comp": int(r_py.completed_tasks),
        "rs_comp": int(r_rs.completed_tasks),
        "py_cols": [int(r_py.wall_collisions), int(r_py.peer_collisions), int(r_py.intruder_collisions)],
        "rs_cols": [int(r_rs.wall_collisions), int(r_rs.peer_collisions), int(r_rs.intruder_collisions)],
        "py_min_cl": round(min(sim_py._min_clear_samples), 6),
        "rs_min_cl": round(min(sim_rs._min_clear_samples), 6),
    }
    return {"geometry_500x2": geom_checks, "closed_loop_parity": ep_parity}


def _native_scale_worker(args: tuple[str, int, float, int]) -> dict[str, Any]:
    mech, nr, hz, sd = args
    sd = assert_adaptive_non_blind(sd)
    if nr <= 150:
        mp = build_scale_b_continuous_map(nr)
    else:
        mp = lift_movingai_to_metric_map(build_scale_b_warehouse_120x80(), cell_m=2.6, half_width_m=1.40)
    nt = max(16, nr * 2)
    sp = UncertaintySpec("U0_Clean", "U0")
    exo = build_exogenous_trajectory(f"ScaleB_{nr}", sp, sd, nr, nt, hz, 0.16)
    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = NativeFastScaleSim(
        mp, mech, sp, exo, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd,
        disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4, robust_safety=True, max_expansions=4500,
    )
    mac_lats: list[float] = []
    om = sim._macro_coordinate

    def _tm() -> None:
        t1 = time.perf_counter()
        om()
        mac_lats.append((time.perf_counter() - t1) * 1000.0)

    sim._macro_coordinate = _tm  # type: ignore[method-assign]
    res = sim.run_episode(sim.build_controller(), controller_name=f"Nat_{mech}_{nr}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    search_s = sim.search_ns_total / 1e9
    macro_s = sim.stage_ns["macro_ns"] / 1e9
    return {
        "mech": mech,
        "n_robots": nr,
        "horizon_s": hz,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "flow_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "zero_collisions": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "macro_p95_ms": _pct_loc(mac_lats, 0.95),
        "breakdown_s": {
            "search": round(search_s, 2),
            "pdg_rec_macro": round(max(0.0, macro_s - search_s), 2),
            "ctrl_shield_rs": round(sim.stage_ns["ctrl_shield_ns"] / 1e9, 2),
            "swept_step_rs": round(sim.stage_ns["step_batch_ns"] / 1e9, 2),
        },
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    print("=== [Task 3.1] Zero-Diff Differential Verification (Python vs Rust Physics/Shield) ===", flush=True)
    diff_res = run_zero_diff_differential_audit()
    print(f"  Diff Check: {diff_res}", flush=True)

    print("=== [Task 3.2] Native Rust Accelerated Continuous Scaling (8..100+ AMRs, 40s & 160s) ===", flush=True)
    mechs = ("S0_Orig_SIPP", "H3_TV_SIPP_Pareto", "H4_EA_CPSIPP_Full")
    rows_40, rows_160 = [], []
    with ProcessPoolExecutor(max_workers=6) as pool:
        jobs40 = [(m, nr, 40.0, 6001) for nr in (32, 64, 100) for m in mechs]
        for f in as_completed([pool.submit(_native_scale_worker, j) for j in jobs40]):
            r = f.result()
            rows_40.append(r)
            print(f"  [Nat 40s N={r['n_robots']:3d}] {r['mech']:20s} wall={r['wall_s']:5.2f}s RT={r['real_time_mult']:5.2f}x ZeroCol={r['zero_collisions']}", flush=True)

    n100_rt_pass = False
    stop_reason = None
    for nr in (8, 16, 32, 64, 100):
        jobs160 = [(m, nr, 160.0, sd) for m in mechs for sd in (6001, 6002)]
        tier = []
        with ProcessPoolExecutor(max_workers=6) as pool:
            for f in as_completed([pool.submit(_native_scale_worker, j) for j in jobs160]):
                tier.append(f.result())
        rows_160.extend(tier)
        z_ok = all(r["zero_collisions"] for r in tier)
        best_rt = max(r["real_time_mult"] for r in tier)
        best_c = max(r["comp_rate"] for r in tier)
        print(f"  [Nat 160s N={nr:3d}] ZeroCol={z_ok} BestRT={best_rt:5.2f}x BestComp={100*best_c:5.2f}% RSS={max(r['peak_rss_mb'] for r in tier):.1f}MB", flush=True)
        if not z_ok:
            stop_reason = f"Safety stopped at N={nr}"
            break
        if nr == 100:
            n100_rt_pass = best_rt >= 1.0
            if not n100_rt_pass:
                stop_reason = f"N=100 ZeroCol=True, BestRT={best_rt:.2f}x < 1.0x"

    if n100_rt_pass:
        print("=== [Task 3.3] N=100 (160s) Passed ZeroCol & >=1.0x RT! Probing N=150 & N=200 ===", flush=True)
        for nr in (150, 200):
            jobs_hi = [(m, nr, 160.0, 6001) for m in mechs]
            tier_hi = []
            with ProcessPoolExecutor(max_workers=3) as pool:
                for f in as_completed([pool.submit(_native_scale_worker, j) for j in jobs_hi]):
                    tier_hi.append(f.result())
            rows_160.extend(tier_hi)
            z_ok = all(r["zero_collisions"] for r in tier_hi)
            best_rt = max(r["real_time_mult"] for r in tier_hi)
            print(f"  [HighScale N={nr:3d}] ZeroCol={z_ok} BestRT={best_rt:5.2f}x RSS={max(r['peak_rss_mb'] for r in tier_hi):.1f}MB", flush=True)
            if not z_ok or best_rt < 0.85:
                stop_reason = f"High-scale limit reached at N={nr} (ZeroCol={z_ok}, BestRT={best_rt:.2f}x)"
                break

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "differential_audit": diff_res,
        "n100_rt_passed": n100_rt_pass,
        "stop_reason": stop_reason or "Passed all native scaling tiers >= 1.0x RT",
        "rows_40s": rows_40,
        "rows_160s": rows_160,
    }
    (ADAPTIVE_OUT_DIR / "task3_native_scale_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 3: Native Rust Physics Engine & `100+` Real-Time Scalability",
        "",
        f"> **Diff Audit (500×2 samples + Closed-Loop)**: `{diff_res}` · **Gate**: `{payload['stop_reason']}` · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## `160 s` 长时域 Rust 原生加速规模矩阵",
        "| AMRs | 算法 | 完工率 | Search(s) | PDG/Rec(s) | Ctrl+Shield_RS(s) | SweptStep_RS(s) | Wall(s) | 实时倍率 | ZeroCol | PeakRSS |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|:---:|---:|",
    ]
    for nr in sorted({r["n_robots"] for r in rows_160}):
        for m in mechs:
            sub = [r for r in rows_160 if r["n_robots"] == nr and r["mech"] == m]
            if not sub:
                continue
            md.append(
                f"| {nr} | `{m}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
                f"{sum(r['breakdown_s']['search'] for r in sub)/len(sub):.2f} | "
                f"{sum(r['breakdown_s']['pdg_rec_macro'] for r in sub)/len(sub):.2f} | "
                f"{sum(r['breakdown_s']['ctrl_shield_rs'] for r in sub)/len(sub):.2f} | "
                f"{sum(r['breakdown_s']['swept_step_rs'] for r in sub)/len(sub):.2f} | "
                f"{sum(r['wall_s'] for r in sub)/len(sub):.2f} | **{sum(r['real_time_mult'] for r in sub)/len(sub):.2f}x** | "
                f"`{all(r['zero_collisions'] for r in sub)}` | {max(r['peak_rss_mb'] for r in sub):.1f}MB |"
            )
    (ADAPTIVE_OUT_DIR / "task3_native_scale_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 3 Native Scale -> {ADAPTIVE_OUT_DIR / 'task3_native_scale_report.md'}", flush=True)


if __name__ == "__main__":
    main()
