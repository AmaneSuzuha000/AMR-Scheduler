"""Task 1: 2x2 Factorial CPS-A* Attribution & Pluggable Planner Compatibility Audit.

Evaluates strictly on DEV+Validation seeds `[6001..6005]` (blind `8001-8010` untouched):
  1. Paired 2x2 Factorial:
     - A0: CA* (`gamma=0.0`) + Base Physical Execution (`L2/L3` Off)
     - A1: CPS-A* (`gamma=4.0`) + Base Physical Execution (`L2/L3` Off)
     - A2: CA* (`gamma=0.0`) + L2/L3 Selective Recovery (`L2/L3` On)
     - A3: CPS-A* (`gamma=4.0`) + L2/L3 Selective Recovery (`L2/L3` On)
     Reports Delta_CPS, Delta_Recovery, Delta_Interaction, paired 95% bootstrap CIs,
     Wilcoxon signed-rank statistics, and per-episode witnesses.
  2. Pluggable Planner Comparison (`CA*`, `CPS-A*`, `KinoSIPP`, `RustSipp` Compat):
     Verifies SIPP compatibility without turn-blind bias plus native RustSipp profiling.

Usage:
    python -B -m experiments.cpsa_scientific_attribution.run_task1_factorial_attribution
"""

from __future__ import annotations

import json
import math
import pathlib
import sys
import time
from typing import Any

import numpy as np
from scipy.stats import wilcoxon

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_scientific_attribution.foundation_manifest import (
    ATTRIBUTION_SEEDS,
    OUT_DIR,
    assert_seeds_isolated,
)
from experiments.cpsa_scientific_attribution.planners_pluggable import (
    AttributionConfig,
    AttributionExecutorSim,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)


def _mean(xs: list[float]) -> float:
    return float(sum(xs) / max(1, len(xs)))


def _paired_ci_wilcoxon(diffs: list[float], n_boot: int = 1000) -> dict[str, Any]:
    if not diffs:
        return {"mean": 0.0, "std": 0.0, "ci95": [0.0, 0.0], "wilcoxon_p": 1.0, "n": 0}
    arr = np.asarray(diffs, dtype=float)
    rng = np.random.default_rng(42)
    means = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = rng.integers(0, len(arr), size=len(arr))
        means[b] = float(np.mean(arr[idx]))
    lo, hi = np.percentile(means, [2.5, 97.5])
    if np.all(np.abs(arr) < 1e-12):
        p_val = 1.0
    else:
        try:
            _st, p_val = wilcoxon(arr)
            if not math.isfinite(float(p_val)):
                p_val = 1.0
        except Exception:
            p_val = 1.0
    return {
        "n": int(len(arr)),
        "mean": round(float(np.mean(arr)), 4),
        "std": round(float(np.std(arr)), 4),
        "ci95": [round(float(lo), 4), round(float(hi), 4)],
        "wilcoxon_p": round(float(p_val), 5),
    }


def _run_episode(
    arm_name: str,
    cfg: AttributionConfig,
    mmap: MetricMap,
    *,
    scenario: str,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    seed: int,
    env_kw: dict[str, Any],
) -> dict[str, Any]:
    assert_seeds_isolated([seed])
    t0 = time.perf_counter()
    sim = AttributionExecutorSim(
        mmap,
        cfg,
        n_robots=n_robots,
        n_tasks=n_tasks,
        horizon_s=horizon_s,
        seed=seed,
        robust_safety=True,
        **env_kw,
    )
    res = sim.run_episode(sim.build_controller(), controller_name=arm_name)
    comp_legs = [lg for lg in sim.closed_legs if lg.completed]
    abs_detas = [abs((lg.end_t_s or 0.0) - lg.planned_eta_s) for lg in comp_legs]
    comp_rate = float(res.completed_tasks) / max(1, int(res.n_tasks))
    return {
        "scenario": scenario,
        "map": mmap.name,
        "arm": arm_name,
        "planner_mode": cfg.planner_mode,
        "l2_on": cfg.enable_l2_local_repair,
        "l3_on": cfg.enable_l3_coop_recovery,
        "seed": seed,
        "completed": int(res.completed_tasks),
        "total_tasks": int(res.n_tasks),
        "comp_rate": round(comp_rate, 4),
        "makespan_s": float(res.makespan_s),
        "wait_ratio": float(res.wait_ratio),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "wall_col": int(res.wall_collisions),
        "peer_col": int(res.peer_collisions),
        "intr_col": int(res.intruder_collisions),
        "replans": int(res.replans),
        "l2_repairs": int(sim.l2_local_repairs),
        "l3_sidesteps": int(sim.l3_coop_sidesteps),
        "eta_drift_replans": int(sim.eta_drift_replans),
        "mae_deta_s": round(_mean(abs_detas), 2) if abs_detas else 0.0,
        "planner_calls": int(sim.planner_call_count),
        "planner_search_ms": round(sim.planner_search_ms, 2),
        "rust_sipp_nulls": int(sim.rust_sipp_fallback_nulls),
        "wall_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def _agg_arm(rows: list[dict[str, Any]]) -> dict[str, Any]:
    r0 = rows[0]
    n = len(rows)
    return {
        "scenario": r0["scenario"],
        "arm": r0["arm"],
        "comp_avg": round(_mean([r["completed"] for r in rows]), 2),
        "total_tasks": r0["total_tasks"],
        "comp_rate": round(_mean([r["comp_rate"] for r in rows]), 4),
        "makespan_avg": round(_mean([r["makespan_s"] for r in rows]), 1),
        "wait_avg": round(_mean([r["wait_ratio"] for r in rows]), 3),
        "stalled_s_avg": round(_mean([r["stalled_s"] for r in rows]), 1),
        "replans_avg": round(_mean([r["replans"] for r in rows]), 1),
        "l2_avg": round(_mean([r["l2_repairs"] for r in rows]), 1),
        "l3_avg": round(_mean([r["l3_sidesteps"] for r in rows]), 1),
        "mae_deta_s": round(_mean([r["mae_deta_s"] for r in rows]), 2),
        "planner_ms_avg": round(_mean([r["planner_search_ms"] for r in rows]), 1),
        "wall_ms_avg": round(_mean([r["wall_ms"] for r in rows]), 1),
        "zero_col": f"{sum(1 for r in rows if r['zero_col'])}/{n}",
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seeds = list(ATTRIBUTION_SEEDS)
    assert_seeds_isolated(seeds)
    t_all = time.perf_counter()

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    mb = build_grid_metric_map("Map_B", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()

    # ------------------------------------------------------------------
    # Part 1: 2x2 Factorial Design (A0, A1, A2, A3) across 5 regimes
    # ------------------------------------------------------------------
    arms = [
        ("A0_CA_Base", AttributionConfig(planner_mode="ca_star", enable_l2_local_repair=False, enable_l3_coop_recovery=False)),
        ("A1_CPSA_Base", AttributionConfig(planner_mode="cps_astar", enable_l2_local_repair=False, enable_l3_coop_recovery=False)),
        ("A2_CA_L2L3", AttributionConfig(planner_mode="ca_star", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
        ("A3_CPSA_L2L3", AttributionConfig(planner_mode="cps_astar", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
    ]
    suites = [
        ("Map_A_Clean", ma, 8, 16, 180.0, {}),
        ("Map_A_Perturbed", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("Map_B_Clean", mb, 8, 16, 200.0, {}),
        ("Occluded_Jct_Intr", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)),
        ("Workshop_Clean", wm, 8, 16, 300.0, {}),
    ]

    print("=== [Task 1.1] Running 2x2 Factorial Attribution (A0-A3 across 5 seeds) ===", flush=True)
    fac_raw: list[dict[str, Any]] = []
    fac_agg: list[dict[str, Any]] = []
    paired_idx: dict[tuple[str, int, str], dict[str, Any]] = {}
    for sc, mp, nr, nt, hz, ekw in suites:
        for arm_name, cfg in arms:
            ep_rows = [
                _run_episode(arm_name, cfg, mp, scenario=sc, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, env_kw=ekw)
                for sd in seeds
            ]
            fac_raw.extend(ep_rows)
            for r in ep_rows:
                paired_idx[(sc, r["seed"], arm_name)] = r
            ag = _agg_arm(ep_rows)
            fac_agg.append(ag)
            print(
                f"  [{sc:18s} | {arm_name:12s}] Comp={ag['comp_avg']:5.2f}/{nt} ({100*ag['comp_rate']:4.1f}%) "
                f"Wait={ag['wait_avg']:.3f} Stall={ag['stalled_s_avg']:5.1f}s PlanMs={ag['planner_ms_avg']:5.1f} Safe={ag['zero_col']}",
                flush=True,
            )

    def _compute_effects(sc_filter: list[str], metric: str) -> dict[str, Any]:
        dcps_rec, dcps_base, drec_cps, drec_ca, dinter = [], [], [], [], []
        for sc in sc_filter:
            for sd in seeds:
                q0 = float(paired_idx[(sc, sd, "A0_CA_Base")][metric])
                q1 = float(paired_idx[(sc, sd, "A1_CPSA_Base")][metric])
                q2 = float(paired_idx[(sc, sd, "A2_CA_L2L3")][metric])
                q3 = float(paired_idx[(sc, sd, "A3_CPSA_L2L3")][metric])
                dcps_rec.append(q3 - q2)
                dcps_base.append(q1 - q0)
                drec_cps.append(q3 - q1)
                drec_ca.append(q2 - q0)
                dinter.append((q3 - q2) - (q1 - q0))
        return {
            "delta_cps_with_rec (A3-A2)": _paired_ci_wilcoxon(dcps_rec),
            "delta_cps_base (A1-A0)": _paired_ci_wilcoxon(dcps_base),
            "delta_rec_with_cps (A3-A1)": _paired_ci_wilcoxon(drec_cps),
            "delta_rec_with_ca (A2-A0)": _paired_ci_wilcoxon(drec_ca),
            "delta_interaction ((A3-A2)-(A1-A0))": _paired_ci_wilcoxon(dinter),
        }

    all_sc = [s[0] for s in suites]
    non_ws_sc = [s[0] for s in suites if s[0] != "Workshop_Clean"]
    effects = {
        "all_5_regimes_comp_rate": _compute_effects(all_sc, "comp_rate"),
        "all_5_regimes_wait_ratio": _compute_effects(all_sc, "wait_ratio"),
        "non_workshop_comp_rate": _compute_effects(non_ws_sc, "comp_rate"),
        "by_scenario_comp_rate": {sc: _compute_effects([sc], "comp_rate") for sc in all_sc},
    }

    # ------------------------------------------------------------------
    # Part 2: Pluggable Planner Comparison (CA* vs CPS-A* vs KinoSIPP vs RustSipp)
    # ------------------------------------------------------------------
    print("=== [Task 1.2] Pluggable Planner Audit (CA* vs CPS-A* vs KinoSIPP vs RustSipp) ===", flush=True)
    plug_suites = suites[:3]  # Map_A_Clean, Map_A_Perturbed, Map_B_Clean (3 seeds DEV for fast clean benchmark)
    plug_seeds = seeds[:3]
    plug_planners = [
        ("CA_Star_L2L3", AttributionConfig(planner_mode="ca_star", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
        ("CPSA_Star_L2L3", AttributionConfig(planner_mode="cps_astar", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
        ("KinoSIPP_L2L3", AttributionConfig(planner_mode="kino_sipp", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
        ("RustSipp_L2L3", AttributionConfig(planner_mode="rust_sipp", enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
    ]
    plug_raw: list[dict[str, Any]] = []
    plug_agg: list[dict[str, Any]] = []
    for sc, mp, nr, nt, hz, ekw in plug_suites:
        for pname, pcfg in plug_planners:
            ep_rows = [
                _run_episode(pname, pcfg, mp, scenario=sc, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, env_kw=ekw)
                for sd in plug_seeds
            ]
            plug_raw.extend(ep_rows)
            ag = _agg_arm(ep_rows)
            plug_agg.append(ag)
            print(
                f"  [{sc:16s} | {pname:15s}] Comp={ag['comp_avg']:5.2f}/{nt} ({100*ag['comp_rate']:4.1f}%) "
                f"Wait={ag['wait_avg']:.3f} |dETA|={ag['mae_deta_s']:5.2f}s PlanMs={ag['planner_ms_avg']:5.1f} Safe={ag['zero_col']}",
                flush=True,
            )

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "seeds_factorial": seeds,
        "seeds_pluggable": plug_seeds,
        "factorial_agg": fac_agg,
        "factorial_effects": effects,
        "factorial_raw": fac_raw,
        "pluggable_agg": plug_agg,
        "pluggable_raw": plug_raw,
    }
    (OUT_DIR / "cpsa_factorial_attribution_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 1: CPS-A* 独立贡献 `2×2` 析因审计与可插拔规划器对照报告",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · 析因种子 `{seeds}`（DEV `6001-6003` + Validation `6004-6005`）；盲测 `8001-8010` 严格零触碰。",
        "",
        "## 一、`2×2` 析因各试验组汇总（固定车体几何、Shield、Polyline+SpinTurn、BayLock 与 L1）",
        "| 场景 | 试验组 | 均完工 (完工率) | Makespan (s) | WaitRatio | StallS (s) | Replans (L2/L3) | PlanMs | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for ag in fac_agg:
        md.append(
            f"| `{ag['scenario']}` | `{ag['arm']}` | {ag['comp_avg']:.2f}/{ag['total_tasks']} ({100*ag['comp_rate']:.1f}%) | "
            f"{ag['makespan_avg']:.1f} | {ag['wait_avg']:.3f} | {ag['stalled_s_avg']:.1f} | "
            f"{ag['replans_avg']:.1f} ({ag['l2_avg']:.1f}/{ag['l3_avg']:.1f}) | {ag['planner_ms_avg']:.1f} | `{ag['zero_col']}` |"
        )

    eff_all = effects["all_5_regimes_comp_rate"]
    eff_nws = effects["non_workshop_comp_rate"]
    md.extend([
        "",
        "## 二、配对主效应与交互效应分解（完工率 `comp_rate` 增量）",
        "| 范围 | 效应项 | Mean ± Std | 95% Bootstrap CI | Wilcoxon p |",
        "|---|---|---:|---:|---:|",
    ])
    for scope_lbl, eff_dict in (("全 5 场景 (`n=25`)", eff_all), ("非车间场景 (`n=20`)", eff_nws)):
        for k, v in eff_dict.items():
            md.append(f"| {scope_lbl} | `{k}` | {v['mean']:+.4f} ± {v['std']:.4f} | [{v['ci95'][0]:+.4f}, {v['ci95'][1]:+.4f}] | {v['wilcoxon_p']:.5f} |")

    md.extend([
        "",
        "## 三、可插拔规划器公平对照 (`CA*` vs `CPS-A*` vs `KinoSIPP` vs 原生 `RustSipp` 兼容探针)",
        "| 场景 | 规划器 | 均完工 (完工率) | WaitRatio | `|dETA|` (s) | PlanMs | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ])
    for ag in plug_agg:
        md.append(
            f"| `{ag['scenario']}` | `{ag['arm']}` | {ag['comp_avg']:.2f}/{ag['total_tasks']} ({100*ag['comp_rate']:.1f}%) | "
            f"{ag['wait_avg']:.3f} | {ag['mae_deta_s']:.2f} | {ag['planner_ms_avg']:.1f} | `{ag['zero_col']}` |"
        )
    (OUT_DIR / "cpsa_factorial_attribution_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 1 report -> {OUT_DIR / 'cpsa_factorial_attribution_report.md'}", flush=True)


if __name__ == "__main__":
    main()
