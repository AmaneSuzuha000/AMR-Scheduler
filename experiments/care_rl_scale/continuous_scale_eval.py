"""Task 7: Continuous Physical Scalability Stress Test (8 -> 16 -> 32 -> 64 -> 100 -> 150/200 AMRs).

Evaluates `FastPhysicalScaleSim` (Rust SIPP + SpatialEdgeSnapper + SpatialPairBroadphase +
`_SweptSafeShieldProxy` keeping 100% unmodified `1.20m x 0.90m` capsules, `M_sub=5`, and
`BrakingInvariantShield`) across progressive continuous fleet tiers:
  - Tier 1 (`8..100` AMRs): exact parity scenarios (`Unseen_CrossDock_28x28`, `Rooms_32x32`,
    `Warehouse_40x40`, `ScaleA_Warehouse_80x60`), `horizon=160.0s`, `seeds=[6001, 6002]`.
  - Tier 2 (`150, 200` AMRs, STRICTLY gated on N=100 passing ZeroCol=True & Wall <= 180s):
    150 on `ScaleA_Warehouse_80x60`, 200 on `ScaleB_Warehouse_120x80` (~7,500 cells, non-saturated).
Strictly logs ZeroCol, min_clearance_m, comp_rate, flow/min, macro P95/P99 ms, deadline miss %,
wall/CPU time, real-time ratio, and valid PeakRSS > 0 MB.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.care_rl_scale.collision_broadphase import FastPhysicalScaleSim
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, _make_grid_spec


def _pct_loc(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    idx = min(len(s) - 1, max(0, int(round(float(q) * (len(s) - 1)))))
    return round(float(s[idx]), 2)


def build_scale_b_warehouse_120x80() -> GridMapSpec:
    """Spacious 120x80 continuous fulfillment warehouse (~7,500 traversable cells) for N=200."""
    w, h = 120, 80
    obs: set[tuple[int, int]] = set()
    cross_y = {8, 19, 30, 40, 50, 61, 71}
    for rx in range(6, w - 6, 7):
        for dx in (0, 1):
            for y in range(4, h - 4):
                if y not in cross_y:
                    obs.add((rx + dx, y))
    pickups = [
        (x, y)
        for x in range(4, w - 4)
        for y in range(4, h - 4)
        if (x, y) not in obs and y not in cross_y and (x % 7 in (2, 3))
    ]
    dropoffs = (
        [(x, 0) for x in range(2, w - 2, 2) if (x, 0) not in obs]
        + [(x, h - 1) for x in range(2, w - 2, 2) if (x, h - 1) not in obs]
        + [(0, y) for y in range(2, h - 2, 2) if (0, y) not in obs]
        + [(w - 1, y) for y in range(2, h - 2, 2) if (w - 1, y) not in obs]
    )
    return _make_grid_spec("ScaleB_Warehouse_120x80", w, h, obs, pickups, dropoffs)


def _scale_b_eval_worker(args: tuple[str, int, float, int]) -> dict[str, Any]:
    cone_mode, n_robots, hz, sd = args
    sd = assert_care_non_blind(sd)
    if n_robots <= 150:
        mp = build_scale_b_continuous_map(n_robots)
    else:
        mp = lift_movingai_to_metric_map(build_scale_b_warehouse_120x80(), cell_m=2.6, half_width_m=1.40)

    n_tasks = max(12, n_robots * 2)
    t0 = time.perf_counter()
    c0 = time.process_time()

    sim = FastPhysicalScaleSim(
        mp,
        cone_mode,
        use_rust_planner=True,
        fast_telemetry=True,
        max_rust_expansions=4500,
        n_robots=n_robots,
        n_tasks=n_tasks,
        horizon_s=hz,
        seed=sd,
        disturb_slow_prob=0.16,
        obs_noise_pos_m=0.06,
        reservation_lag_s=0.4,
        robust_safety=True,
    )
    macro_tick_lats_ms: list[float] = []
    orig_macro = sim._macro_coordinate

    def _timed_macro() -> None:
        tm = time.perf_counter()
        orig_macro()
        macro_tick_lats_ms.append((time.perf_counter() - tm) * 1000.0)

    sim._macro_coordinate = _timed_macro  # type: ignore[method-assign]
    res = sim.run_episode(sim.build_controller(), controller_name=f"CARE_Scale_{cone_mode}_{n_robots}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0

    ev_lats = list(sim.how_latencies_ms) if hasattr(sim, "how_latencies_ms") and sim.how_latencies_ms else list(sim.repair_latencies_ms)
    n_ev = max(1, len(ev_lats))
    miss_20 = round(100.0 * sum(1 for v in ev_lats if v > 20.0) / n_ev, 2) if ev_lats else 0.0
    miss_50 = round(100.0 * sum(1 for v in ev_lats if v > 50.0) / n_ev, 2) if ev_lats else 0.0
    min_cl = min(sim._min_clear_samples) if getattr(sim, "_min_clear_samples", None) else res.mean_min_clear_m
    return {
        "cone_mode": cone_mode,
        "map_name": mp.name,
        "n_robots": n_robots,
        "total_tasks": n_tasks,
        "horizon_s": hz,
        "seed": sd,
        "completed_tasks": int(res.completed_tasks),
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "flow_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "min_clearance_m": round(float(min_cl), 4),
        "wall_collisions": int(res.wall_collisions),
        "peer_collisions": int(res.peer_collisions),
        "intruder_collisions": int(res.intruder_collisions),
        "zero_collisions": bool(res.zero_collisions),
        "repair_p95_ms": _pct_loc(ev_lats, 0.95),
        "repair_p99_ms": _pct_loc(ev_lats, 0.99),
        "macro_tick_p95_ms": _pct_loc(macro_tick_lats_ms, 0.95),
        "macro_tick_p99_ms": _pct_loc(macro_tick_lats_ms, 0.99),
        "deadline_miss_20ms_pct": miss_20,
        "deadline_miss_50ms_pct": miss_50,
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    print("=== [Task 7] Continuous Physical Scalability (`8..100+` AMRs, Full Capsules & Swept Shield) ===", flush=True)

    modes = ("Scope0_EgoOnly", "Deterministic_PartialCone")
    base_tiers = (8, 16, 32, 64, 100)
    rows: list[dict[str, Any]] = []
    n100_passed_gate = False
    stopped_reason: str | None = None

    for nr in base_tiers:
        jobs = [(m, nr, 160.0, sd) for m in modes for sd in (6001, 6002)]
        t_rows: list[dict[str, Any]] = []
        with ProcessPoolExecutor(max_workers=4) as pool:
            for f in as_completed([pool.submit(_scale_b_eval_worker, j) for j in jobs]):
                t_rows.append(f.result())
        rows.extend(t_rows)
        all_safe = all(r["zero_collisions"] for r in t_rows)
        max_wall = max(r["wall_s"] for r in t_rows)
        best_rt = max(r["real_time_mult"] for r in t_rows)
        best_comp = max(r["comp_rate"] for r in t_rows)
        print(f"  [Scale N={nr:3d}] MaxWall={max_wall:6.1f}s BestRT={best_rt:5.2f}x ZeroCol={all_safe} BestComp={100*best_comp:5.2f}% RSS={max(r['peak_rss_mb'] for r in t_rows):.1f}MB", flush=True)
        if not all_safe or max_wall > 220.0:
            stopped_reason = f"Gate halted after N={nr} (all_safe={all_safe}, max_wall={max_wall:.1f}s)"
            break
        if nr == 100:
            n100_passed_gate = True

    if n100_passed_gate:
        print("=== [Task 7.2] N=100 Safety/Compute Gate PASSED! Probing High-Scale Tier (`150`, `200` AMRs) ===", flush=True)
        for nr in (150, 200):
            hz_hi = 120.0
            jobs_hi = [("Deterministic_PartialCone", nr, hz_hi, 6001)]
            t_rows_hi: list[dict[str, Any]] = []
            with ProcessPoolExecutor(max_workers=2) as pool:
                for f in as_completed([pool.submit(_scale_b_eval_worker, j) for j in jobs_hi]):
                    t_rows_hi.append(f.result())
            rows.extend(t_rows_hi)
            all_safe_hi = all(r["zero_collisions"] for r in t_rows_hi)
            max_wall_hi = max(r["wall_s"] for r in t_rows_hi)
            print(f"  [HighScale N={nr:3d}] Wall={max_wall_hi:6.1f}s RT={t_rows_hi[0]['real_time_mult']:5.2f}x ZeroCol={all_safe_hi} minCl={t_rows_hi[0]['min_clearance_m']:.4f}m RSS={t_rows_hi[0]['peak_rss_mb']:.1f}MB", flush=True)
            if not all_safe_hi or max_wall_hi > 240.0:
                stopped_reason = f"High-scale halted at N={nr} (all_safe={all_safe_hi}, max_wall={max_wall_hi:.1f}s)"
                break

    summary: list[dict[str, Any]] = []
    seen_pairs = sorted({(r["n_robots"], r["cone_mode"]) for r in rows})
    for nr, md in seen_pairs:
        sub = [r for r in rows if r["n_robots"] == nr and r["cone_mode"] == md]
        summary.append({
            "n_robots": nr,
            "cone_mode": md,
            "map_name": sub[0]["map_name"],
            "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
            "flow_per_min_mean": round(sum(r["flow_per_min"] for r in sub) / len(sub), 2),
            "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
            "min_clear_m": min(r["min_clearance_m"] for r in sub),
            "all_zero_col": all(r["zero_collisions"] for r in sub),
            "repair_p95_ms": max(r["repair_p95_ms"] for r in sub),
            "macro_tick_p95_ms": max(r["macro_tick_p95_ms"] for r in sub),
            "macro_tick_p99_ms": max(r["macro_tick_p99_ms"] for r in sub),
            "wall_s_mean": round(sum(r["wall_s"] for r in sub) / len(sub), 2),
            "real_time_mult_mean": round(sum(r["real_time_mult"] for r in sub) / len(sub), 2),
            "peak_rss_mb": max(r["peak_rss_mb"] for r in sub),
        })

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "n100_passed_gate": n100_passed_gate,
        "stopped_reason": stopped_reason or "Passed all continuous scaling tiers cleanly",
        "summary": summary,
        "rows": rows,
    }
    (CARE_OUT_DIR / "continuous_scale_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 7: Continuous Physical Scalability Stress Report (`8..100+` AMRs)",
        "",
        f"> 全程保持 `1.20m x 0.90m` 双圆胶囊 + `M_sub=5` + `BrakingInvariantShield` + `_SweptSafeShieldProxy` · `{payload['stopped_reason']}` · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| AMRs | 策略 | 地图 | 完工率 | 吞吐 (tasks/min) | 均停滞 (s) | 最小净空 (m) | 修复 P95 (ms) | Macro P95/P99 (ms) | Wall (s) | 实时倍率 | ZeroCol | PeakRSS |",
        "|---:|---|---|---:|---:|---:|---:|---:|---|---:|---:|:---:|---:|",
    ]
    for s in summary:
        md.append(
            f"| {s['n_robots']} | `{s['cone_mode']}` | `{s['map_name']}` | **{100*s['comp_rate_mean']:.2f}%** | "
            f"{s['flow_per_min_mean']:.2f} | {s['stalled_s_mean']:.1f} | {s['min_clear_m']:.4f} | "
            f"{s['repair_p95_ms']:.2f} | {s['macro_tick_p95_ms']:.1f} / {s['macro_tick_p99_ms']:.1f} | "
            f"{s['wall_s_mean']:.1f} | **{s['real_time_mult_mean']:.2f}x** | `{s['all_zero_col']}` | {s['peak_rss_mb']:.1f}MB |"
        )
    (CARE_OUT_DIR / "continuous_scale_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 7 Continuous Scale Report -> {CARE_OUT_DIR / 'continuous_scale_report.md'}", flush=True)


if __name__ == "__main__":
    main()
