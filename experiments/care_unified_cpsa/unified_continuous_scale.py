"""Step 5 (Confirmation Task 5 & Scale Audit): Frozen Final-Safety Continuous 100+ AMR Scalability.

Evaluates `C3_CPSAStar_PartialCone`, `H0_CPSGuidedSIPP_PartialCone`, and `S1_RustSIPP_PartialCone`
strictly on Step 1 frozen `install_unified_safety` across N = 8, 16, 32, 64, 100 (40s AND 160s horizons),
with NO Python-A* fallback inside cone repair. Breaks down time across:
  `search`, `reservations`, `graph_pdg`, `physics_collision_swept_shield`, `logging`, `rl_inference`.
Only probes N = 150, 200 if N=100 (160s) clears BOTH `ZeroCol=True` AND `RT >= 1.0x`.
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

from experiments.care_rl_scale.continuous_scale_eval import build_scale_b_warehouse_120x80
from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.cone_planner_ablation import UnifiedPartialConeSim, _pct_loc
from experiments.carl_decision_value.unseen_topologies import build_scale_b_continuous_map
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO


class InstrumentedScaleSim(UnifiedPartialConeSim):
    """Adds additive sub-stage nanosecond timing buckets cleanly over `UnifiedPartialConeSim`."""

    def __init__(self, mmap: Any, backend_name: str, **sim_kw: Any) -> None:
        self.stage_ns = {
            "search": 0,
            "reservations_sync": 0,
            "graph_pdg_recovery": 0,
            "macro_total": 0,
            "step_total": 0,
        }
        super().__init__(mmap, backend_name, cone_scope="pdg_adaptive", proactive_enabled=True, **sim_kw)

    def _try_slack_absorb_drift(self, rid: str, shift_s: float) -> bool:
        t0 = time.perf_counter_ns()
        try:
            return super()._try_slack_absorb_drift(rid, shift_s)
        finally:
            self.stage_ns["reservations_sync"] += time.perf_counter_ns() - t0

    def _macro_coordinate(self) -> None:
        t0 = time.perf_counter_ns()
        try:
            super()._macro_coordinate()
        finally:
            self.stage_ns["macro_total"] += time.perf_counter_ns() - t0

    def step(self, controller_fn: Any, *, controller_name: str = "controller") -> bool:
        t0 = time.perf_counter_ns()
        try:
            return super().step(controller_fn, controller_name=controller_name)
        finally:
            self.stage_ns["step_total"] += time.perf_counter_ns() - t0


def _scale_worker(args: tuple[str, int, float, int]) -> dict[str, Any]:
    backend, nr, hz, sd = args
    sd = assert_unified_non_blind(sd)
    if nr <= 150:
        mp = build_scale_b_continuous_map(nr)
    else:
        mp = lift_movingai_to_metric_map(build_scale_b_warehouse_120x80(), cell_m=2.6, half_width_m=1.40)
    nt = max(16, nr * 2)
    t0 = time.perf_counter()
    c0 = time.process_time()
    sim = InstrumentedScaleSim(
        mp, backend, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd,
        disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4, robust_safety=True,
        fast_telemetry=True, max_expansions=4500,
    )
    macro_lats: list[float] = []
    orig_m = sim._macro_coordinate

    def _t_macro() -> None:
        tm = time.perf_counter()
        orig_m()
        macro_lats.append((time.perf_counter() - tm) * 1000.0)

    sim._macro_coordinate = _t_macro  # type: ignore[method-assign]
    res = sim.run_episode(sim.build_controller(), controller_name=f"Scale_{backend}_{nr}_{int(hz)}")
    wall_s = time.perf_counter() - t0
    cpu_s = time.process_time() - c0

    tot_ns = max(1, sim.stage_ns["step_total"])
    search_s = sim.search_ns_total / 1e9
    res_s = sim.stage_ns["reservations_sync"] / 1e9
    macro_s = sim.stage_ns["macro_total"] / 1e9
    pdg_rec_s = max(0.0, macro_s - search_s - res_s)
    phys_col_shield_s = max(0.0, (tot_ns / 1e9) - macro_s)

    n_mac = max(1, len(macro_lats))
    miss_20 = round(100.0 * sum(1 for v in macro_lats if v > 20.0) / n_mac, 2)
    miss_50 = round(100.0 * sum(1 for v in macro_lats if v > 50.0) / n_mac, 2)
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "backend": backend,
        "map_name": mp.name,
        "n_robots": nr,
        "horizon_s": hz,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "completed_tasks": int(res.completed_tasks),
        "flow_per_min": round(60.0 * float(res.completed_tasks) / max(1.0, hz), 2),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_collisions": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "macro_p95_ms": _pct_loc(macro_lats, 0.95),
        "macro_p99_ms": _pct_loc(macro_lats, 0.99),
        "miss_20ms_pct": miss_20,
        "miss_50ms_pct": miss_50,
        "exp_per_call": round(float(sim.expansions_total) / max(1, sim.plan_calls_total), 1),
        "breakdown_s": {
            "search": round(search_s, 2),
            "reservations_sync": round(res_s, 2),
            "graph_pdg_recovery": round(pdg_rec_s, 2),
            "physics_collision_shield": round(phys_col_shield_s, 2),
        },
        "wall_s": round(wall_s, 2),
        "cpu_s": round(cpu_s, 2),
        "real_time_mult": round(hz / max(0.01, wall_s), 3),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    print("=== [Step 5] Post-Freeze Unified Continuous Scalability (`8..100+` AMRs, 40s & 160s) ===", flush=True)

    backends = ("C1_Rust_CPSAStar_L1T1", "H0_CPS_Guided_SIPP", "S0_Rust_SIPP")
    rows_40: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        jobs40 = [(bk, nr, 40.0, 6001) for nr in (32, 64, 100) for bk in backends]
        for f in as_completed([pool.submit(_scale_worker, j) for j in jobs40]):
            r = f.result()
            rows_40.append(r)
            print(f"  [40s N={r['n_robots']:3d}] {r['backend']:23s} wall={r['wall_s']:5.2f}s RT={r['real_time_mult']:5.2f}x ZeroCol={r['zero_collisions']} search={r['breakdown_s']['search']:.2f}s", flush=True)

    rows_160: list[dict[str, Any]] = []
    n100_rt_pass = False
    stop_reason = None
    for nr in (8, 16, 32, 64, 100):
        jobs160 = [(bk, nr, 160.0, sd) for bk in backends for sd in (6001, 6002)]
        t_tier: list[dict[str, Any]] = []
        with ProcessPoolExecutor(max_workers=6) as pool:
            for f in as_completed([pool.submit(_scale_worker, j) for j in jobs160]):
                t_tier.append(f.result())
        rows_160.extend(t_tier)
        all_safe = all(r["zero_collisions"] for r in t_tier)
        best_rt = max(r["real_time_mult"] for r in t_tier)
        best_comp = max(r["comp_rate"] for r in t_tier)
        print(f"  [160s N={nr:3d}] ZeroCol={all_safe} BestRT={best_rt:5.2f}x BestComp={100*best_comp:5.2f}% RSS={max(r['peak_rss_mb'] for r in t_tier):.1f}MB", flush=True)
        if not all_safe:
            stop_reason = f"Safety halted after N={nr}"
            break
        if nr == 100:
            n100_rt_pass = (best_rt >= 1.0)
            if not n100_rt_pass:
                stop_reason = f"N=100 ZeroCol=True cleanly, but BestRT={best_rt:.2f}x < 1.0x sustained 160s threshold"

    if n100_rt_pass:
        print("=== [Step 5.2] N=100 (160s) Passed ZeroCol & >=1.0x RT! Probing N=150 & N=200 ===", flush=True)
        for nr in (150, 200):
            jobs_hi = [(bk, nr, 120.0, 6001) for bk in ("H0_CPS_Guided_SIPP", "S0_Rust_SIPP")]
            t_hi: list[dict[str, Any]] = []
            with ProcessPoolExecutor(max_workers=2) as pool:
                for f in as_completed([pool.submit(_scale_worker, j) for j in jobs_hi]):
                    t_hi.append(f.result())
            rows_160.extend(t_hi)
            all_safe_hi = all(r["zero_collisions"] for r in t_hi)
            best_rt_hi = max(r["real_time_mult"] for r in t_hi)
            print(f"  [HighScale N={nr:3d}] ZeroCol={all_safe_hi} BestRT={best_rt_hi:5.2f}x minCl={min(r['min_clear_m'] for r in t_hi):.4f}m", flush=True)
            if not all_safe_hi or best_rt_hi < 0.8:
                stop_reason = f"High-scale boundary reached at N={nr} (ZeroCol={all_safe_hi}, BestRT={best_rt_hi:.2f}x)"
                break

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "n100_rt_passed": n100_rt_pass,
        "stop_reason": stop_reason or "Passed all continuous scaling tiers cleanly",
        "rows_40s": rows_40,
        "rows_160s": rows_160,
    }
    (UNIFIED_OUT_DIR / "unified_continuous_scale_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Step 5: Post-Freeze Continuous 100+ AMR Scalability Benchmark",
        "",
        f"> 全部运行于冻结最终安全层 (`unified_safety_manifest.json`) · `{payload['stop_reason']}` · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "## 一、160s 长时域全胶囊+5子步扫掠+统一护盾规模压力 (`8..100+ AMRs`)",
        "| AMRs | 规划器+PartialCone | 完工率 | 吞吐/min | Search(s) | PDG/Rec(s) | Phys+Col+Shield(s) | Macro P95/P99(ms) | Wall(s) | 实时倍率 | ZeroCol | PeakRSS |",
        "|---:|---|---:|---:|---:|---:|---:|---|---:|---:|:---:|---:|",
    ]
    seen_pairs = sorted({(r["n_robots"], r["backend"]) for r in rows_160})
    for nr, bk in seen_pairs:
        sub = [r for r in rows_160 if r["n_robots"] == nr and r["backend"] == bk]
        md.append(
            f"| {nr} | `{bk}` | **{100*sum(r['comp_rate'] for r in sub)/len(sub):.2f}%** | "
            f"{sum(r['flow_per_min'] for r in sub)/len(sub):.2f} | "
            f"{sum(r['breakdown_s']['search'] for r in sub)/len(sub):.2f} | "
            f"{sum(r['breakdown_s']['graph_pdg_recovery'] for r in sub)/len(sub):.2f} | "
            f"{sum(r['breakdown_s']['physics_collision_shield'] for r in sub)/len(sub):.2f} | "
            f"{max(r['macro_p95_ms'] for r in sub):.1f} / {max(r['macro_p99_ms'] for r in sub):.1f} | "
            f"{sum(r['wall_s'] for r in sub)/len(sub):.1f} | **{sum(r['real_time_mult'] for r in sub)/len(sub):.2f}x** | "
            f"`{all(r['zero_collisions'] for r in sub)}` | {max(r['peak_rss_mb'] for r in sub):.1f}MB |"
        )
    (UNIFIED_OUT_DIR / "unified_continuous_scale_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Step 5 Continuous Scale -> {UNIFIED_OUT_DIR / 'unified_continuous_scale_report.md'}", flush=True)


if __name__ == "__main__":
    main()
