"""Step 6 (Confirmation Tasks 6-7): 6-Topology Unseen Statistical Confirmation & External SMART-ADG Parity.

Evaluates final frozen candidates across 6 genuinely unseen continuous topologies (adding
`Unseen_SpiralSort_30x30`) on dev seeds `[6301..6304]` under Clean, `U3`, and `U5`:
  - Episode-level AND topology-clustered paired bootstrap 95% CIs + Wilcoxon
  - External standalone `SMART-ADG` parity with clean UTF-8/ignore subprocess probing
  - Blind holdout `8001-8010` strictly untouched.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import pickle
import random
import shutil
import subprocess
import sys
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale.attribution_and_unseen_eval import (
    _UncertaintyMixin,
    build_task6_scenario,
)
from experiments.care_unified_cpsa import UNIFIED_OUT_DIR, assert_unified_non_blind, get_peak_rss_mb
from experiments.care_unified_cpsa.cone_planner_ablation import UnifiedPartialConeSim
from experiments.care_unified_cpsa.exec_aware_cpsa_and_rl import UnifiedExecAwareRLSim
from experiments.carl_decision_value.uncertainty_suite import HET_CLASSES, UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_unseen_crossdock_28x28
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import (
    _build_or_load_movingai_benchmarks,
    _export_smart_path_file,
    _plan_oneshot_movingai_routes,
    _select_disjoint_oneshot_pairs,
    lift_movingai_to_metric_map,
    run_independent_adg_smart_emulator,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, _make_grid_spec


def build_unseen_spiralsort_30x30() -> GridMapSpec:
    """Brand-new unseen 30x30 dense sortation loop forcing bidirectional corner & merge arbitration."""
    w, h = 30, 30
    obs: set[tuple[int, int]] = set()
    for ring in (5, 10):
        x0, x1 = ring, w - 1 - ring
        y0, y1 = ring, h - 1 - ring
        for x in range(x0, x1 + 1):
            if x not in (8, 15, 21):
                obs.add((x, y0))
                obs.add((x, y1))
        for y in range(y0 + 1, y1):
            if y not in (8, 15, 21):
                obs.add((x0, y))
                obs.add((x1, y))
    for cx in range(13, 17):
        for cy in range(13, 17):
            if not (cx == 15 and cy in (13, 16)):
                obs.add((cx, cy))
    pickups = [(x, 2) for x in range(3, w - 3, 3) if (x, 2) not in obs] + [(2, y) for y in range(4, h - 4, 4) if (2, y) not in obs]
    dropoffs = [(x, h - 3) for x in range(3, w - 3, 3) if (x, h - 3) not in obs] + [(w - 3, y) for y in range(4, h - 4, 4) if (w - 3, y) not in obs]
    return _make_grid_spec("Unseen_SpiralSort_30x30", w, h, obs, pickups, dropoffs)


def build_step6_scenario(sc: str) -> tuple[Any, int, int, float, dict[str, Any]]:
    if sc == "Unseen_SpiralSort_30x30":
        mp = lift_movingai_to_metric_map(build_unseen_spiralsort_30x30(), cell_m=2.6, half_width_m=1.40)
        return mp, 14, 28, 220.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    return build_task6_scenario(sc)


class _UncUnifiedPartialCone(_UncertaintyMixin, UnifiedPartialConeSim):
    def __init__(self, mp: Any, backend: str, cscope: str, pro_flag: bool, spec: UncertaintySpec, **kw: Any) -> None:
        self._init_unc(spec, int(kw.get("seed", 6301)))
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, backend, cone_scope=cscope, proactive_enabled=pro_flag, **kw)

    def reset(self) -> None:
        super().reset()
        if hasattr(self, "spec"):
            self._unc_rng = random.Random((self.seed * 7919 + hash(self.spec.name)) & 0x7FFFFFFF)
            for i, rid in enumerate(self.robot_ids):
                self._het_speed_mult[rid] = HET_CLASSES[i % 3][1] if self.spec.heterogeneous else 1.0
                self._prev_srv_rem[rid] = 0.0
            for tk in list(self.pending) + list(self.ready):
                tk.service_s = self._sample_srv()

    def _macro_coordinate(self) -> None:
        super()._macro_coordinate()
        if self.spec.heterogeneous:
            for rid in self.robot_ids:
                self.robots[rid].speed_factor *= self._het_speed_mult[rid]

    def step(self, controller: Any, *, controller_name: str = "unc") -> bool:
        done = super().step(controller, controller_name=controller_name)
        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6:
                    rb.service_rem_s = self._sample_srv()
                self._prev_srv_rem[rid] = rb.service_rem_s
        return done


class _UncUnifiedRL(_UncertaintyMixin, UnifiedExecAwareRLSim):
    def __init__(self, mp: Any, mode_name: str, spec: UncertaintySpec, bundle: Any = None, **kw: Any) -> None:
        self._init_unc(spec, int(kw.get("seed", 6301)))
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, mode_name, bundle=bundle, **kw)

    def reset(self) -> None:
        super().reset()
        if hasattr(self, "spec"):
            self._unc_rng = random.Random((self.seed * 7919 + hash(self.spec.name)) & 0x7FFFFFFF)
            for i, rid in enumerate(self.robot_ids):
                self._het_speed_mult[rid] = HET_CLASSES[i % 3][1] if self.spec.heterogeneous else 1.0
                self._prev_srv_rem[rid] = 0.0
            for tk in list(self.pending) + list(self.ready):
                tk.service_s = self._sample_srv()

    def _macro_coordinate(self) -> None:
        super()._macro_coordinate()
        if self.spec.heterogeneous:
            for rid in self.robot_ids:
                self.robots[rid].speed_factor *= self._het_speed_mult[rid]

    def step(self, controller: Any, *, controller_name: str = "unc_rl") -> bool:
        done = super().step(controller, controller_name=controller_name)
        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6:
                    rb.service_rem_s = self._sample_srv()
                self._prev_srv_rem[rid] = rb.service_rem_s
        return done


def _step6_worker(args: tuple[str, str, UncertaintySpec, int, str]) -> dict[str, Any]:
    sc, arm, spec, sd, bpath = args
    sd = assert_unified_non_blind(sd)
    mp, nr, nt, hz, ekw = build_step6_scenario(sc)
    t0 = time.perf_counter()
    if arm == "C0_CAStar":
        sim = _UncUnifiedPartialCone(mp, "C0_Rust_CAStar", "none", False, spec, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "C1_CPSAStar":
        sim = _UncUnifiedPartialCone(mp, "C1_Rust_CPSAStar_L1T1", "none", False, spec, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "C3_CPSAStar_PartialCone":
        sim = _UncUnifiedPartialCone(mp, "C1_Rust_CPSAStar_L1T1", "pdg_adaptive", True, spec, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "S1_SIPP_PartialCone":
        sim = _UncUnifiedPartialCone(mp, "S0_Rust_SIPP", "pdg_adaptive", True, spec, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    elif arm == "H0_CPSGuidedSIPP_Cone":
        sim = _UncUnifiedPartialCone(mp, "H0_CPS_Guided_SIPP", "pdg_adaptive", True, spec, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    else:
        with pathlib.Path(bpath).open("rb") as f:
            b = pickle.load(f)
        sim = _UncUnifiedRL(mp, arm, spec, bundle=b, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)

    res = sim.run_episode(sim.build_controller(), controller_name=f"Step6_{arm}_{sc}")
    min_cl = min(sim._min_clear_samples) if sim._min_clear_samples else res.mean_min_clear_m
    return {
        "regime": spec.name,
        "scenario": sc,
        "arm": arm,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def run_clean_external_adg_check() -> dict[str, Any]:
    """Host simulator availability check (encoding-safe) + standalone SMART-ADG check."""
    win = {t: shutil.which(t) is not None for t in ("ros2", "gz", "gazebo", "ign", "argos3")}
    wsl: dict[str, str] = {}
    if shutil.which("wsl") is not None:
        for t in ("ros2", "gz", "gazebo", "argos3"):
            try:
                p = subprocess.run(["wsl", "which", t], capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=4)
                wsl[t] = p.stdout.strip()
            except Exception:
                wsl[t] = ""
    export_dir = UNIFIED_OUT_DIR / "smart_export"
    export_dir.mkdir(parents=True, exist_ok=True)
    bms = list(_build_or_load_movingai_benchmarks())
    sp_g = build_unseen_spiralsort_30x30()
    sp_pairs = [(f"C_{px}_{py}", f"C_{dx}_{dy}") for (px, py), (dx, dy) in zip(sp_g.pickup_cells[:14], reversed(sp_g.dropoff_cells[:14]))]
    bms.append(("Unseen_SpiralSort_30x30", sp_g, sp_pairs))

    adg_rows = []
    for bm_name, grid, pairs in bms:
        mmap = lift_movingai_to_metric_map(grid, cell_m=2.6, half_width_m=1.40)
        pilot_pairs = _select_disjoint_oneshot_pairs(mmap, pairs, limit=12)
        for pmode in ("ca_star", "cps_astar", "kino_sipp"):
            routes, rtimes = _plan_oneshot_movingai_routes(mmap, pilot_pairs, pmode, seed=6001)
            _export_smart_path_file(export_dir / f"{bm_name}_{pmode}.path", routes)
            for sd in (6001, 6002, 6003):
                assert_unified_non_blind(sd)
                adg_res = run_independent_adg_smart_emulator(mmap, routes, route_times=rtimes, horizon_s=200.0, slow_prob=0.18, seed=sd)
                adg_rows.append({"benchmark": bm_name, "planner": pmode, "seed": sd, **adg_res})
    return {
        "has_full_gazebo_or_ros2": any(win.values()) or any(bool(v) for v in wsl.values()),
        "windows": win,
        "wsl": wsl,
        "adg_total": len(adg_rows),
        "adg_zero_col": all(r["zero_collisions"] for r in adg_rows),
        "adg_mean_comp": round(sum(r["comp_rate"] for r in adg_rows) / max(1, len(adg_rows)), 4),
    }


def _clustered_paired_ci(diffs: list[float], n_boot: int = 2000, seed: int = 2026) -> dict[str, Any]:
    arr = np.asarray(diffs, dtype=float)
    rng = np.random.default_rng(seed)
    means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_boot)]
    means.sort()
    return {
        "n_clusters": int(len(arr)),
        "mean_diff": round(float(np.mean(arr)), 4),
        "ci95": [round(means[int(0.025 * n_boot)], 4), round(means[int(0.975 * n_boot)], 4)],
    }


def main() -> None:
    UNIFIED_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    bpath = str(UNIFIED_OUT_DIR / "models" / "unified_rl_bundle.pkl")

    print("=== [Step 6.1] 6-Topology Unseen Statistical Confirmation (Clean, U3, U5 x 4 seeds) ===", flush=True)
    regimes = (
        UncertaintySpec("U0_Clean", "U0"),
        UncertaintySpec("U3_ServiceCV0.8", "U3", service_mean_s=3.0, service_cv=0.8),
        UncertaintySpec("U5_Coupled", "U5", heterogeneous=True, info_delay_s=0.8, cmd_delay_s=0.4, service_mean_s=2.8, service_cv=0.6),
    )
    scs = (
        "Unseen_CrossDock_28x28",
        "Unseen_MergeLoop_24x24",
        "Unseen_Chicane_18x18",
        "Unseen_BotNeckHub_32x28",
        "Unseen_AisleGrid_36x32",
        "Unseen_SpiralSort_30x30",
    )
    arms = (
        "C0_CAStar",
        "C1_CPSAStar",
        "C3_CPSAStar_PartialCone",
        "S1_SIPP_PartialCone",
        "H0_CPSGuidedSIPP_Cone",
        "C4_ExecAware_CPSA_Cone",
        "SMDP_DDQN_PureTD_CPSA",
        "SMDP_DDQN_PureTD_GuidedSIPP",
    )
    jobs = [(sc, a, sp, sd, bpath) for sp in regimes for sc in scs for a in arms for sd in (6301, 6302, 6303, 6304)]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_step6_worker, j) for j in jobs]):
            rows.append(f.result())

    from experiments.carl_decision_value.causal_integrity import _paired_stats

    mat: dict[str, dict[str, Any]] = {}
    stats_out: dict[str, Any] = {}
    for sp in regimes:
        mat[sp.name] = {}
        for a in arms:
            sub = [r for r in rows if r["regime"] == sp.name and r["arm"] == a]
            mat[sp.name][a] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
                "min_clear_m": min(r["min_clear_m"] for r in sub),
            }

        def _ep_paired(a1: str, a0: str) -> dict[str, Any]:
            v1 = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["arm"] == a1), key=lambda z: (z["scenario"], z["seed"]))]
            v0 = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["arm"] == a0), key=lambda z: (z["scenario"], z["seed"]))]
            return _paired_stats(v1, v0)

        def _map_clustered(a1: str, a0: str) -> dict[str, Any]:
            mdiffs = []
            for sc in scs:
                m1 = sum(r["comp_rate"] for r in rows if r["regime"] == sp.name and r["scenario"] == sc and r["arm"] == a1) / 4.0
                m0 = sum(r["comp_rate"] for r in rows if r["regime"] == sp.name and r["scenario"] == sc and r["arm"] == a0) / 4.0
                mdiffs.append(m1 - m0)
            return _clustered_paired_ci(mdiffs)

        stats_out[sp.name] = {
            "C3_vs_C1_PartialCone_CPSA_ep": _ep_paired("C3_CPSAStar_PartialCone", "C1_CPSAStar"),
            "C3_vs_C1_map_cluster": _map_clustered("C3_CPSAStar_PartialCone", "C1_CPSAStar"),
            "H0_vs_S1_CPSGuide_ep": _ep_paired("H0_CPSGuidedSIPP_Cone", "S1_SIPP_PartialCone"),
            "RL_CPSA_vs_C3_ep": _ep_paired("SMDP_DDQN_PureTD_CPSA", "C3_CPSAStar_PartialCone"),
            "RL_Guided_vs_H0_ep": _ep_paired("SMDP_DDQN_PureTD_GuidedSIPP", "H0_CPSGuidedSIPP_Cone"),
        }

    ext = run_clean_external_adg_check()
    all_zero = all(r["zero_col"] for r in rows)
    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "all_zero_collisions": all_zero,
        "matrix": mat,
        "paired_stats": stats_out,
        "external_adg": ext,
        "rows": rows,
    }
    (UNIFIED_OUT_DIR / "unseen_statistical_confirmation_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Step 6: 6-Topology Unseen Statistical Confirmation & External `SMART-ADG` Parity",
        "",
        f"> 统一冻结护盾全域零碰撞 (`all_zero_collisions={all_zero}`, 共 {len(rows)} 局未见拓扑) · `6` 拓扑 × `4` 种子 `[6301..6304]` · 盲测 `8001–8010` 零触碰 · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| 工况 | `C0 CA*` | `C1 CPS-A*` | `C3 CPS-A*+Cone` | `S1 SIPP+Cone` | `H0 CPSGuided+Cone` | `C4 ExecAware` | `RL+CPSA` | `RL+GuidedSIPP` | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for sp in regimes:
        m = mat[sp.name]
        zc = all(m[a]["all_zero_col"] for a in arms)
        md.append(
            f"| `{sp.name}` | {100*m['C0_CAStar']['comp_rate_mean']:.2f}% | {100*m['C1_CPSAStar']['comp_rate_mean']:.2f}% | "
            f"**{100*m['C3_CPSAStar_PartialCone']['comp_rate_mean']:.2f}%** | {100*m['S1_SIPP_PartialCone']['comp_rate_mean']:.2f}% | "
            f"**{100*m['H0_CPSGuidedSIPP_Cone']['comp_rate_mean']:.2f}%** | {100*m['C4_ExecAware_CPSA_Cone']['comp_rate_mean']:.2f}% | "
            f"{100*m['SMDP_DDQN_PureTD_CPSA']['comp_rate_mean']:.2f}% | {100*m['SMDP_DDQN_PureTD_GuidedSIPP']['comp_rate_mean']:.2f}% | `{zc}` |"
        )
    md.extend([
        "",
        "## 配对统计与外部边界 (`has_full_gazebo_or_ros2={}` , ADG ZeroCol=`{}`)".format(ext["has_full_gazebo_or_ros2"], ext["adg_zero_col"]),
        "| 工况 | `PartialCone (C3 vs C1)` Ep CI | Map-Cluster CI | `CPSGuide (H0 vs S1)` Ep CI | `RL vs Det (CPSA)` Ep CI | `RL vs Det (GuidedSIPP)` Ep CI |",
        "|---|---|---|---|---|---|",
    ])
    for sp in regimes:
        st = stats_out[sp.name]
        md.append(
            f"| `{sp.name}` | {st['C3_vs_C1_PartialCone_CPSA_ep']['mean_diff']:+.4f} `{st['C3_vs_C1_PartialCone_CPSA_ep']['ci95']}` | "
            f"{st['C3_vs_C1_map_cluster']['mean_diff']:+.4f} `{st['C3_vs_C1_map_cluster']['ci95']}` | "
            f"{st['H0_vs_S1_CPSGuide_ep']['mean_diff']:+.4f} `{st['H0_vs_S1_CPSGuide_ep']['ci95']}` | "
            f"{st['RL_CPSA_vs_C3_ep']['mean_diff']:+.4f} `{st['RL_CPSA_vs_C3_ep']['ci95']}` | "
            f"{st['RL_Guided_vs_H0_ep']['mean_diff']:+.4f} `{st['RL_Guided_vs_H0_ep']['ci95']}` |"
        )
    (UNIFIED_OUT_DIR / "unseen_statistical_confirmation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Step 6 Confirmation -> {UNIFIED_OUT_DIR / 'unseen_statistical_confirmation_report.md'}", flush=True)


if __name__ == "__main__":
    main()
