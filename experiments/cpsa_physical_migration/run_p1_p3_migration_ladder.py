"""P1 & P3: E0 -> E6 Progressive Layer-by-Layer Physical Migration Benchmark.

Fixed controlled seeds (DEV 6001-6003, NEVER blind seeds 8001-8010; ZERO new RL training):
  - E0: Ideal unit-discrete Lifelong MAPD (`CA*` vs `Official CPS-A*` vs `Pure CPS-A*`)
  - E1: Multi-tick metric corridor isolation (`arr_i - 1` vs `EdgeSpan`) + Workshop discrete
  - E2: Single-robot unobstructed finite unicycle kinematics (`|dETA|` MAE/Bias across U0 vs U1a vs P3)
  - E3: Multi-robot 1.20x0.90 capsule + BrakingInvariantShield + ROW on Clean Grids (`Map_A`, `Map_B`)
  - E4: Restricted `2.2 m` Bay-Spurs (`Workshop_v1` Clean) + P3 Ablation (`NoBayLock` vs `Full P3`)
  - E5: Execution disturbances + State/Reservation noise & comm lag (`Map_A` & `Workshop`)
  - E6: Dynamic intruders + Occluded line-of-sight (`Occluded_Jct` & `Workshop`)

Usage:
    python -B -m experiments.cpsa_physical_migration.run_p1_p3_migration_ladder
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.planners.rust_spacetime_astar import RustCPSAStarGraphPlanner
from experiments.cps_astar_routing.cps_astar_graph import CPSAStarConfig
from experiments.cpsa_physical_migration.official_ref_adapter import run_official_lifelong
from experiments.cpsa_physical_migration.unified_cpsa_executor import (
    UnifiedCPSAPhysicalSim,
    UnifiedP3Config,
)
from experiments.foundation_audit.execution_interface import (
    DiscreteBackendAdapter,
    UnifiedRobotSpec,
    UnifiedTaskSpec,
)
from experiments.foundation_audit.f0_reservation_semantics_audit import (
    _find_workshop_corridors,
    run_executable_corridor_checks,
)
from experiments.res_guided_avoidance.gate1_headroom_audit import m2_res_margin_selector
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)
from experiments.stp_research_reset.audit_env import ExecutionAuditSim
from experiments.stp_research_reset.upper_planners import u1a_plan_fn
from experiments.track_r_cpsa.cpsa_pure_runner import run_lifelong_mapd
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    build_map_a,
    build_map_b,
    generate_lifelong_requests,
)

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"
DEV_SEEDS = (6001, 6002, 6003)


def _mean(vals: list[float]) -> float:
    return sum(vals) / max(1, len(vals))


def _network_to_grid_spec(name: str, mmap: MetricMap) -> GridMapSpec:
    """Wrap any regular metric grid (`Map_A`, `Map_B`, `Occluded_Jct`) as unit GridMapSpec for E0."""
    xs = sorted({round(nd.x) for nd in mmap.network.nodes.values()})
    cell_m = float(xs[1] - xs[0]) if len(xs) >= 2 else 2.6
    # Infer integer grid coords from `C_x_y` ids
    trav = tuple(sorted(GridMapSpec.parse_cell_id(nid) for nid in mmap.network.nodes))
    w = max(x for x, _ in trav) + 1
    h = max(y for _, y in trav) + 1
    trav_set = set(trav)
    obs = frozenset((x, y) for y in range(h) for x in range(w) if (x, y) not in trav_set)
    pu = tuple(GridMapSpec.parse_cell_id(nid) for nid in (mmap.pickup_nodes or mmap.network.nodes.keys()))
    do = tuple(GridMapSpec.parse_cell_id(nid) for nid in (mmap.dropoff_nodes or mmap.network.nodes.keys()))
    from experiments.track_r_cpsa.maps_and_workloads import _grid_to_network

    net, trav_sorted = _grid_to_network(w, h, set(obs))
    del cell_m
    return GridMapSpec(name=name, width=w, height=h, obstacles=obs, traversable=trav_sorted, pickup_cells=pu, dropoff_cells=do, network=net)


def run_e0_ideal_discrete() -> list[dict[str, Any]]:
    """E0: Unit-step discrete MAPD comparison on Map_A, Map_B, and Occluded_Jct."""
    print("=== [E0] Ideal Unit-Discrete MAPD (CA* vs Official CPS-A* vs Pure CPS-A*) ===", flush=True)
    specs = [
        ("Map_A_grid", build_map_a(), 12, 200, True),
        ("Map_B_grid", build_map_b(), 16, 200, False),
        ("Occluded_grid", _network_to_grid_spec("Occluded_7x7", build_occluded_junction_map()), 6, 200, False),
    ]
    rows: list[dict[str, Any]] = []
    for gname, gm, n_agvs, horizon, use_lh in specs:
        ca_tp, off_tp, pure_tp = [], [], []
        ca_safe, off_safe, pure_safe = [], [], []
        for sd in DEV_SEEDS:
            init_pos, reqs = generate_lifelong_requests(gm, n_agvs, n_requests=n_agvs * 20, seed=sd)
            r_ca = run_lifelong_mapd(gm, init_pos, reqs, algo="ca_star", horizon=horizon, seed=sd)
            r_pure = run_lifelong_mapd(gm, init_pos, reqs, algo="cps_lifelong", horizon=horizon, seed=sd)
            r_off = run_official_lifelong(
                gm, init_pos, reqs, horizon=horizon, seed=sd,
                use_priority_replan=True, use_lookahead=use_lh,
            )
            ca_tp.append(r_ca.throughput); ca_safe.append(r_ca.zero_conflicts)
            pure_tp.append(r_pure.throughput); pure_safe.append(r_pure.zero_conflicts)
            off_tp.append(r_off["throughput"]); off_safe.append(r_off["zero_conflicts"])
        row = {
            "layer": "E0_IdealDiscrete",
            "map": gname,
            "n_agvs": n_agvs,
            "ca_tp": round(_mean(ca_tp), 4),
            "pure_cps_tp": round(_mean(pure_tp), 4),
            "official_cps_tp": round(_mean(off_tp), 4),
            "cps_vs_ca_pct": round(100.0 * (_mean(pure_tp) - _mean(ca_tp)) / max(1e-6, _mean(ca_tp)), 2),
            "all_safe": bool(all(ca_safe) and all(off_safe) and all(pure_safe)),
        }
        rows.append(row)
        print(
            f"  [E0 {gname:14s}] CA={row['ca_tp']:.4f} PureCPS={row['pure_cps_tp']:.4f} ({row['cps_vs_ca_pct']:+.1f}%) "
            f"OffCPS={row['official_cps_tp']:.4f} Safe={row['all_safe']}",
            flush=True,
        )
    return rows


def run_e1_multi_tick_isolation() -> dict[str, Any]:
    """E1: Verify multi-tick edge span reservation (`30 m` Workshop lane + `point_execution` discrete)."""
    print("=== [E1] Multi-Tick Metric Edge Span & Workshop Discrete Isolation ===", flush=True)
    ws = _find_workshop_corridors()
    chk = run_executable_corridor_checks(ws)

    # Also test discrete Simulator on Full Workshop across capacity=1 (`point_execution=True`) vs `raw_capacity`
    wm = build_workshop_metric_map()
    tasks = [
        UnifiedTaskSpec(f"T_{k:02d}", pu, do, release_s=0.0, service_s=2.0)
        for k, (pu, do) in enumerate(wm.task_pairs[:8])
    ]
    robots = [UnifiedRobotSpec(f"R_{i:02d}", wm.start_pool[i % len(wm.start_pool)], load_s=2.0) for i in range(6)]
    d_ad = DiscreteBackendAdapter()
    r_point = d_ad.run("E1_Workshop_Point", wm.network, tasks, robots, policy="fifo+greedy", horizon_s=300.0, seed=6001, point_execution=True)
    r_raw = d_ad.run("E1_Workshop_RawCap", wm.network, tasks, robots, policy="fifo+greedy", horizon_s=300.0, seed=6001, point_execution=False)

    out = {
        "corridor_30m_buggy_blind_ticks": chk["track_a_expand_bug_repro"]["blind_spot_ticks"],
        "corridor_30m_buggy_r2_arr": chk["track_a_expand_bug_repro"]["buggy_r2_arr_u"],
        "corridor_30m_fixed_r2_arr": chk["track_a_expand_bug_repro"]["fixed_r2_arr_u"],
        "disc_workshop_point_comp": f"{r_point.completed_tasks}/{r_point.total_tasks}",
        "disc_workshop_point_ms_s": r_point.makespan_s,
        "disc_workshop_raw_comp": f"{r_raw.completed_tasks}/{r_raw.total_tasks}",
        "disc_workshop_raw_ms_s": r_raw.makespan_s,
        "disc_safe": bool(r_point.zero_collisions and r_raw.zero_collisions),
    }
    print(
        f"  [E1] 30m corridor blind={out['corridor_30m_buggy_blind_ticks']}/15 ticks | "
        f"Workshop Disc point={out['disc_workshop_point_comp']} ({out['disc_workshop_point_ms_s']}s) vs "
        f"raw={out['disc_workshop_raw_comp']} ({out['disc_workshop_raw_ms_s']}s)",
        flush=True,
    )
    return out


def _eval_sim_stack(
    mmap: MetricMap,
    stack: str,
    *,
    layer: str,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    seed: int,
    disturb_slow_prob: float = 0.0,
    obs_noise_pos_m: float = 0.0,
    obs_noise_vel_mps: float = 0.0,
    reservation_lag_s: float = 0.0,
    reservation_dropout: float = 0.0,
    n_intruders: int = 0,
    occluded_los: bool = False,
) -> dict[str, Any]:
    """Run one controlled stack (`CA_Star_M2`, `U0_Orig_CPSA_M2`, `U1a_EdgeSpan_M2`, `P3_NoBayLock`, `P3_Unified_CPSA`)."""
    t0 = time.perf_counter()
    if stack in ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2"):
        upper_m = "U1a_EdgeSpan_Fix" if stack == "U1a_EdgeSpan_M2" else "U0_Orig_CPSA"
        cfn = u1a_plan_fn if stack == "U1a_EdgeSpan_M2" else None
        sim: ExecutionAuditSim = ExecutionAuditSim(
            mmap,
            upper_mode=upper_m,
            sub_tick_div=1,
            custom_plan_fn=cfn,
            record_telemetry=True,
            n_robots=n_robots,
            n_tasks=n_tasks,
            horizon_s=horizon_s,
            seed=seed,
            n_intruders=n_intruders,
            obs_noise_pos_m=obs_noise_pos_m,
            obs_noise_vel_mps=obs_noise_vel_mps,
            reservation_lag_s=reservation_lag_s,
            reservation_dropout=reservation_dropout,
            disturb_slow_prob=disturb_slow_prob,
            occluded_los=occluded_los,
            robust_safety=True,
        )
        if stack == "CA_Star_M2":
            sim.cfg = CPSAStarConfig(mode="lifelong", beta=0.0, gamma=0.0)
            sim.planner = RustCPSAStarGraphPlanner(
                mmap.network, sim.cfg, max_speed=0.85, dt=mmap.macro_step_s
            )
            sim.field = sim.planner.create_field()
        res = sim.run_episode(m2_res_margin_selector, controller_name=stack)
    elif stack in ("P3_NoBayLock", "P3_Unified_CPSA"):
        cfg = UnifiedP3Config(
            use_polyline_tracking=True,
            use_spinturn_controller=True,
            use_kinodynamic_planner=True,
            use_edge_span=True,
            forbid_empty_rt_fallback=True,
            use_bay_spur_lock=(stack == "P3_Unified_CPSA"),
            drift_thresh_ticks=6,
            use_slack_gated_replan=True,
            sub_tick_div=2,
        )
        sim = UnifiedCPSAPhysicalSim(
            mmap,
            cfg,
            n_robots=n_robots,
            n_tasks=n_tasks,
            horizon_s=horizon_s,
            seed=seed,
            n_intruders=n_intruders,
            obs_noise_pos_m=obs_noise_pos_m,
            obs_noise_vel_mps=obs_noise_vel_mps,
            reservation_lag_s=reservation_lag_s,
            reservation_dropout=reservation_dropout,
            disturb_slow_prob=disturb_slow_prob,
            occluded_los=occluded_los,
            robust_safety=True,
        )
        res = sim.run_p3_episode()
    else:
        raise ValueError(stack)

    comp_legs = [lg for lg in sim.closed_legs if lg.completed]
    abs_detas = [abs((lg.end_t_s or 0.0) - lg.planned_eta_s) for lg in comp_legs]
    detas = [((lg.end_t_s or 0.0) - lg.planned_eta_s) for lg in comp_legs]
    return {
        "layer": layer,
        "map": mmap.name,
        "stack": stack,
        "seed": seed,
        "completed": int(res.completed_tasks),
        "total_tasks": int(res.n_tasks),
        "makespan_s": float(res.makespan_s),
        "wait_ratio": float(res.wait_ratio),
        "zero_col": bool(res.zero_collisions),
        "wall_cols": int(res.wall_collisions),
        "peer_cols": int(res.peer_collisions),
        "intr_cols": int(res.intruder_collisions),
        "replans": int(res.replans),
        "eta_drift_replans": int(sim.eta_drift_replans),
        "shield_hits": int(res.shield_interventions),
        "shield_wall": int(sim.shield_wall_events),
        "shield_peer": int(sim.shield_peer_events),
        "mae_deta_s": round(_mean(abs_detas), 3) if abs_detas else 0.0,
        "bias_deta_s": round(_mean(detas), 3) if detas else 0.0,
        "wall_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def _agg_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    r0 = rows[0]
    n = len(rows)
    return {
        "layer": r0["layer"],
        "map": r0["map"],
        "stack": r0["stack"],
        "n_episodes": n,
        "completed_avg": round(_mean([r["completed"] for r in rows]), 2),
        "total_tasks": r0["total_tasks"],
        "comp_pct": round(100.0 * _mean([r["completed"] for r in rows]) / max(1, r0["total_tasks"]), 1),
        "makespan_avg_s": round(_mean([r["makespan_s"] for r in rows]), 1),
        "wait_ratio_avg": round(_mean([r["wait_ratio"] for r in rows]), 3),
        "zero_col_cnt": f"{sum(1 for r in rows if r['zero_col'])}/{n}",
        "mae_deta_s": round(_mean([r["mae_deta_s"] for r in rows]), 2),
        "bias_deta_s": round(_mean([r["bias_deta_s"] for r in rows]), 2),
        "replans_avg": round(_mean([r["replans"] for r in rows]), 1),
        "drift_avg": round(_mean([r["eta_drift_replans"] for r in rows]), 1),
        "shield_avg": round(_mean([r["shield_hits"] for r in rows]), 1),
        "shield_wall_avg": round(_mean([r["shield_wall"] for r in rows]), 1),
        "shield_peer_avg": round(_mean([r["shield_peer"] for r in rows]), 1),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    mb = build_grid_metric_map("Map_B", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()

    e0_rows = run_e0_ideal_discrete()
    e1_info = run_e1_multi_tick_isolation()

    ladder_specs = [
        # E2: Unobstructed single-robot finite kinematics isolation (1R)
        ("E2_Kinematics_1R", ma, 1, 8, 180.0, {}, ("U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        ("E2_Kinematics_1R", wm, 1, 4, 300.0, {}, ("U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        # E3: Clean Multi-Robot Grids + Shield + ROW
        ("E3_CleanGrids_MultiR", ma, 8, 16, 180.0, {}, ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        ("E3_CleanGrids_MultiR", mb, 10, 20, 200.0, {}, ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        # E4: Restricted 2.2m Workshop Bay Spurs Clean (including NoBayLock ablation)
        ("E4_WorkshopBaySpurs", wm, 8, 16, 300.0, {}, ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_NoBayLock", "P3_Unified_CPSA")),
        # E5: Disturbances + Sensor Noise + Reservation Lag/Dropout
        ("E5_Perturbed_Lag", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10), ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        ("E5_Perturbed_Lag", wm, 8, 16, 300.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10), ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        # E6: Dynamic Intruders + Occluded LOS
        ("E6_Intruders_OccludedLOS", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True), ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
        ("E6_Intruders_OccludedLOS", wm, 8, 16, 300.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.12), ("CA_Star_M2", "U0_Orig_CPSA_M2", "U1a_EdgeSpan_M2", "P3_Unified_CPSA")),
    ]

    raw_rows: list[dict[str, Any]] = []
    agg_rows: list[dict[str, Any]] = []
    print("=== [P1 & P3] E2 -> E6 Progressive Physical Migration Ladder ===", flush=True)
    for layer, mmap, nr, nt, hz, env_kw, stacks in ladder_specs:
        for st in stacks:
            ep_rows = [
                _eval_sim_stack(mmap, st, layer=layer, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, **env_kw)
                for sd in DEV_SEEDS
            ]
            raw_rows.extend(ep_rows)
            ag = _agg_rows(ep_rows)
            agg_rows.append(ag)
            print(
                f"  [{layer:24s} | {mmap.name:18s} | {st:16s}] "
                f"Comp={ag['completed_avg']:5.2f}/{ag['total_tasks']} ({ag['comp_pct']:5.1f}%) "
                f"Wait={ag['wait_ratio_avg']:.3f} |dETA|={ag['mae_deta_s']:5.2f}s "
                f"Repl={ag['replans_avg']:5.1f} Sh={ag['shield_avg']:5.1f}(W={ag['shield_wall_avg']:.0f},P={ag['shield_peer_avg']:.0f}) Safe={ag['zero_col_cnt']}",
                flush=True,
            )

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "dev_seeds": list(DEV_SEEDS),
        "e0_ideal_discrete": e0_rows,
        "e1_multi_tick_isolation": e1_info,
        "e2_e6_aggregated": agg_rows,
        "e2_e6_raw": raw_rows,
    }
    (OUT_DIR / "p1_p3_migration_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# P1 & P3: CPS-A* E0–E6 逐层物理迁移与统一预约执行报告",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · DEV 种子 `{list(DEV_SEEDS)}` (盲测 `8001-8010` 零触碰 · 零新 RL 训练 · 严格确定性对比)。",
        "",
        "## 一、`E0`: 理想离散网格基线（`CA*` vs `Pure CPS-A*` vs `Official CPS-A*`）",
        "",
        "| 地图 | 车数 | `CA*` TP | `Pure CPS-A*` TP | `CPS vs CA*` | `Official CPS-A*` TP | 全安全 |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for r in e0_rows:
        md.append(
            f"| `{r['map']}` | {r['n_agvs']} | {r['ca_tp']:.4f} | {r['pure_cps_tp']:.4f} | "
            f"{r['cps_vs_ca_pct']:+.2f}% | {r['official_cps_tp']:.4f} | `{r['all_safe']}` |"
        )
    md.extend([
        "",
        "## 二、`E1`: 多步长边跨越与离散 Workshop 容量语义隔离",
        "",
        f"- 30 m 走廊 (`macro_step=2s`) `arr_i - 1` 盲区丢帧: **`{e1_info['corridor_30m_buggy_blind_ticks']}/15`** ticks；反向车到达步 `{e1_info['corridor_30m_buggy_r2_arr']}` -> `{e1_info['corridor_30m_fixed_r2_arr']}`。",
        f"- 离散 `Workshop` (6 AGVs, 8 tasks): `point_execution(cap=1)` = `{e1_info['disc_workshop_point_comp']}` (`{e1_info['disc_workshop_point_ms_s']}s`) vs `raw_capacity` = `{e1_info['disc_workshop_raw_comp']}` (`{e1_info['disc_workshop_raw_ms_s']}s`), ZeroCol=`{e1_info['disc_safe']}`。",
        "",
        "## 三、`E2–E6`: 连续物理迁移矩阵与 P3 统一执行升级对比",
        "",
        "| 层级 | 场景 | 算法栈 | 均完工 (比例) | Makespan (s) | WaitRatio | `|dETA|` (s) | Replans (Drift) | Shield (Wall/Peer) | ZeroCol |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|:---:|",
    ])
    for ag in agg_rows:
        md.append(
            f"| `{ag['layer']}` | `{ag['map']}` | `{ag['stack']}` | "
            f"{ag['completed_avg']:.2f}/{ag['total_tasks']} ({ag['comp_pct']:.1f}%) | "
            f"{ag['makespan_avg_s']:.1f} | {ag['wait_ratio_avg']:.3f} | {ag['mae_deta_s']:.2f} | "
            f"{ag['replans_avg']:.1f} ({ag['drift_avg']:.1f}) | "
            f"{ag['shield_avg']:.1f} ({ag['shield_wall_avg']:.0f}/{ag['shield_peer_avg']:.0f}) | `{ag['zero_col_cnt']}` |"
        )
    (OUT_DIR / "p1_p3_migration_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved P1+P3 report -> {OUT_DIR / 'p1_p3_migration_report.md'}", flush=True)


if __name__ == "__main__":
    main()
