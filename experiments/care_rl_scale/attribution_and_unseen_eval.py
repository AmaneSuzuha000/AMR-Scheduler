"""Task 6: Multi-Topology Learning & PartialCone Attribution (`U0`, `U3`, `U5`, 5 Unseen Maps).

Cleanly separates the 3 independent scientific drivers on genuinely unseen topologies
(never touching Train/Val seeds or sealed blind seeds `8001-8010`):
  1. Proactivity (`Causal_Proactive_P31_Det` vs reactive `P3_1_Default`)
  2. Local Incremental Repair Scope (`Physical_PartialCone_Det` vs ego-only `Causal_Proactive_P31_Det`)
  3. Learning Augmentation (`ActionWindow_DFL_Policy`, `SMDP_DDQN_V2_CF010`, `CARE_WhenWhoHow` vs det controls)

Evaluates across 5 unseen continuous topologies (`Unseen_CrossDock_28x28`, `Unseen_MergeLoop_24x24`,
`Unseen_Chicane_18x18`, plus 2 new dense maps `Unseen_BotNeckHub_32x28` & `Unseen_AisleGrid_36x32`)
under Clean, `U3` (stochastic service), and `U5` (coupled heterogeneous + lag + service shift).
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import pathlib
import pickle
import random
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.care_rl_scale import CARE_OUT_DIR, assert_care_non_blind, get_peak_rss_mb
from experiments.care_rl_scale.expanded_rl_pilots import CAREWhenWhoHowSim
from experiments.carl_decision_value.minimal_recovery_learning import Task3RecoverySim
from experiments.carl_decision_value.uncertainty_suite import HET_CLASSES, UncertaintySpec
from experiments.carl_decision_value.unseen_topologies import build_unseen_carl_scenario
from experiments.cpsa_scientific_attribution.external_benchmark_pilot import lift_movingai_to_metric_map
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.track_r_cpsa.maps_and_workloads import GridMapSpec, _make_grid_spec


def build_unseen_botneck_hub_32x28() -> GridMapSpec:
    """New dense unseen 32x28 bottleneck-hub warehouse with twin orthogonal transfer trunks."""
    w, h = 32, 28
    obs: set[tuple[int, int]] = set()
    # Two interior barrier walls with narrow twin gates + central diamond islands
    for gx in (9, 22):
        for y in range(2, h - 2):
            if y not in (6, 13, 14, 21):
                obs.add((gx, y))
    for cx, cy in ((15, 7), (16, 7), (15, 19), (16, 19), (4, 13), (27, 13)):
        obs.add((cx, cy))
    pickups = [(x, y) for x in range(1, w - 1, 3) for y in (2, 3, h - 4, h - 3) if (x, y) not in obs]
    dropoffs = [(x, y) for x in (13, 14, 17, 18) for y in range(4, h - 4, 3) if (x, y) not in obs]
    return _make_grid_spec("Unseen_BotNeckHub_32x28", w, h, obs, pickups, dropoffs)


def build_unseen_aislegrid_36x32() -> GridMapSpec:
    """New dense unseen 36x32 high-turnover sorting aisle grid with occluded blind turns."""
    w, h = 36, 32
    obs: set[tuple[int, int]] = set()
    cross_y = {6, 15, 16, 25}
    for rx in range(4, w - 4, 5):
        for y in range(2, h - 2):
            if y not in cross_y:
                obs.add((rx, y))
    pickups = [(x, y) for x in range(2, w - 2) for y in range(3, h - 3, 2) if (x, y) not in obs and (x % 5 in (1, 2))]
    dropoffs = [(x, 0) for x in range(2, w - 2, 3)] + [(x, h - 1) for x in range(2, w - 2, 3)]
    return _make_grid_spec("Unseen_AisleGrid_36x32", w, h, obs, pickups, dropoffs)


def build_task6_scenario(sc: str) -> tuple[Any, int, int, float, dict[str, Any]]:
    if sc == "Unseen_BotNeckHub_32x28":
        mp = lift_movingai_to_metric_map(build_unseen_botneck_hub_32x28(), cell_m=2.6, half_width_m=1.40)
        return mp, 14, 28, 220.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.18, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    if sc == "Unseen_AisleGrid_36x32":
        mp = lift_movingai_to_metric_map(build_unseen_aislegrid_36x32(), cell_m=2.6, half_width_m=1.40)
        return mp, 16, 32, 220.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.16, obs_noise_pos_m=0.06, reservation_lag_s=0.4)
    return build_unseen_carl_scenario(sc)


class _UncertaintyMixin:
    """Shared lightweight U1/U3/U5 perturbation injector without altering safety locks."""

    def _init_unc(self, spec: UncertaintySpec, seed: int) -> None:
        self.spec = spec
        self._het_speed_mult: dict[str, float] = {}
        self._prev_srv_rem: dict[str, float] = {}
        self._unc_rng = random.Random((int(seed) * 7919 + hash(spec.name)) & 0x7FFFFFFF)

    def _sample_srv(self) -> float:
        m = max(0.5, float(self.spec.service_mean_s))
        cv = max(0.0, float(self.spec.service_cv))
        if cv <= 1e-6:
            return round(round(m / DT_MICRO) * DT_MICRO, 2)
        s2 = math.log(1.0 + cv * cv)
        mu = math.log(m) - 0.5 * s2
        v = max(DT_MICRO, min(m * 4.5, self._unc_rng.lognormvariate(mu, math.sqrt(s2))))
        return round(round(v / DT_MICRO) * DT_MICRO, 2)


class _UncTask3Sim(_UncertaintyMixin, Task3RecoverySim):
    def __init__(self, mp: Any, policy_name: str, spec: UncertaintySpec, bundle: Any = None, **kw: Any) -> None:
        self._init_unc(spec, int(kw.get("seed", 6301)))
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, policy_name, bundle=bundle, **kw)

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


class _UncCARESim(_UncertaintyMixin, CAREWhenWhoHowSim):
    def __init__(self, mp: Any, pilot_pol: str, spec: UncertaintySpec, bundle: Any = None, **kw: Any) -> None:
        self._init_unc(spec, int(kw.get("seed", 6301)))
        kw["reservation_lag_s"] = max(float(kw.get("reservation_lag_s", 0.0)), spec.info_delay_s)
        super().__init__(mp, pilot_pol, bundle=bundle, **kw)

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

    def step(self, controller: Any, *, controller_name: str = "unc_care") -> bool:
        done = super().step(controller, controller_name=controller_name)
        if self.spec.service_cv > 1e-6:
            for rid in self.robot_ids:
                rb = self.robots[rid]
                if self._prev_srv_rem.get(rid, 0.0) <= 1e-6 and rb.service_rem_s > 1e-6:
                    rb.service_rem_s = self._sample_srv()
                self._prev_srv_rem[rid] = rb.service_rem_s
        return done


def _task6_worker(args: tuple[str, str, UncertaintySpec, int, str | None, str | None]) -> dict[str, Any]:
    sc, pol, spec, sd, b5_p, b3_p = args
    sd = assert_care_non_blind(sd)
    mp, nr, nt, hz, ekw = build_task6_scenario(sc)
    if pol in ("Det_Physical_PartialCone", "SMDP_DDQN_PureTD_CF000", "CARE_WhenWhoHow"):
        b5 = None
        if b5_p is not None:
            with pathlib.Path(b5_p).open("rb") as f:
                b5 = pickle.load(f)
        sim = _UncCARESim(mp, pol, spec, bundle=b5, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    else:
        b3 = None
        if b3_p is not None and pol in ("ActionWindow_DFL_Policy", "L4_DFL_Policy"):
            with pathlib.Path(b3_p).open("rb") as f:
                b3 = pickle.load(f)
        sim = _UncTask3Sim(mp, pol, spec, bundle=b3, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, robust_safety=True, **ekw)
    res = sim.run_episode(sim.build_controller(), controller_name=f"T6_{spec.name}_{pol}")
    min_cl = min(sim._min_clear_samples) if getattr(sim, "_min_clear_samples", None) else res.mean_min_clear_m
    return {
        "regime": spec.name,
        "scenario": sc,
        "policy": pol,
        "seed": sd,
        "comp_rate": round(res.completed_tasks / max(1, res.n_tasks), 4),
        "stalled_s": round(sim.total_stalled_micro_steps * DT_MICRO, 1),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": round(float(min_cl), 4),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    CARE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 6] Unseen Multi-Topology Factorial Attribution (Clean, U3, U5) ===", flush=True)

    b5_p = CARE_OUT_DIR / "models" / "task5_rl_bundle.pkl"
    b3_p = ROOT / "out" / "carl_decision_value" / "models" / "task3_eval_numpy_bundle.pkl"
    b5_str = str(b5_p) if b5_p.exists() else None
    b3_str = str(b3_p) if b3_p.exists() else None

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
    )
    pols = (
        "P3_1_Default",
        "Causal_Proactive_P31_Det",
        "Det_Physical_PartialCone",
        "ActionWindow_DFL_Policy",
        "SMDP_DDQN_PureTD_CF000",
        "CARE_WhenWhoHow",
    )
    jobs = [(sc, p, sp, sd, b5_str, b3_str) for sp in regimes for sc in scs for p in pols for sd in (6301, 6302, 6303)]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_task6_worker, j) for j in jobs]):
            rows.append(f.result())

    from experiments.carl_decision_value.causal_integrity import _paired_stats

    mat: dict[str, dict[str, Any]] = {}
    paired_attr: dict[str, Any] = {}
    for sp in regimes:
        mat[sp.name] = {}
        for p in pols:
            sub = [r for r in rows if r["regime"] == sp.name and r["policy"] == p]
            mat[sp.name][p] = {
                "comp_rate_mean": round(sum(r["comp_rate"] for r in sub) / len(sub), 4),
                "stalled_s_mean": round(sum(r["stalled_s"] for r in sub) / len(sub), 1),
                "all_zero_col": all(r["zero_col"] for r in sub),
            }
        # Attribution pairs aligned by (scenario, seed)
        def _aligned(pa: str, pb: str) -> dict[str, Any]:
            va = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["policy"] == pa), key=lambda z: (z["scenario"], z["seed"]))]
            vb = [r["comp_rate"] for r in sorted((x for x in rows if x["regime"] == sp.name and x["policy"] == pb), key=lambda z: (z["scenario"], z["seed"]))]
            return _paired_stats(va, vb)

        paired_attr[sp.name] = {
            "proactivity_gain": _aligned("Causal_Proactive_P31_Det", "P3_1_Default"),
            "partial_cone_gain": _aligned("Det_Physical_PartialCone", "Causal_Proactive_P31_Det"),
            "learning_over_cone": _aligned("CARE_WhenWhoHow", "Det_Physical_PartialCone"),
            "dfl_over_det_ego": _aligned("ActionWindow_DFL_Policy", "Causal_Proactive_P31_Det"),
        }

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "matrix": mat, "paired_attribution": paired_attr, "rows": rows}
    (CARE_OUT_DIR / "attribution_and_unseen_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 6: 5-Topology Unseen Learning vs `PartialCone` vs Proactivity Attribution",
        "",
        f"> 5 张真正未见拓扑（含新增 `Unseen_BotNeckHub_32x28`, `Unseen_AisleGrid_36x32`）· `[6301..6303]` · 盲测 `8001–8010` 严格隔离 · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| 工况 | `P3_1_Default` | `Proactive_EgoDet` | `PartialCone_Det` | `ActionWindow_DFL` | `SMDP_DDQN_PureTD` | `CARE_WhenWhoHow` | ZeroCol |",
        "|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for sp in regimes:
        m = mat[sp.name]
        zc = all(m[p]["all_zero_col"] for p in pols)
        md.append(
            f"| `{sp.name}` | {100*m['P3_1_Default']['comp_rate_mean']:.2f}% | "
            f"{100*m['Causal_Proactive_P31_Det']['comp_rate_mean']:.2f}% | "
            f"**{100*m['Det_Physical_PartialCone']['comp_rate_mean']:.2f}%** | "
            f"{100*m['ActionWindow_DFL_Policy']['comp_rate_mean']:.2f}% | "
            f"{100*m['SMDP_DDQN_PureTD_CF000']['comp_rate_mean']:.2f}% | "
            f"**{100*m['CARE_WhenWhoHow']['comp_rate_mean']:.2f}%** | `{zc}` |"
        )
    md.extend([
        "",
        "## 配对效应归因 (`CI 95%`, n=15 场景×种子/工况)",
        "| 工况 | Proactivity (Pro-Det vs P3.1) | `PartialCone` (Cone vs Ego) | Learning over `PartialCone` | DFL over Ego Det |",
        "|---|---|---|---|---|",
    ])
    for sp in regimes:
        pa = paired_attr[sp.name]
        md.append(
            f"| `{sp.name}` | {pa['proactivity_gain']['mean_diff']:+.4f} `{pa['proactivity_gain']['ci95']}` | "
            f"{pa['partial_cone_gain']['mean_diff']:+.4f} `{pa['partial_cone_gain']['ci95']}` | "
            f"{pa['learning_over_cone']['mean_diff']:+.4f} `{pa['learning_over_cone']['ci95']}` | "
            f"{pa['dfl_over_det_ego']['mean_diff']:+.4f} `{pa['dfl_over_det_ego']['ci95']}` |"
        )
    (CARE_OUT_DIR / "attribution_and_unseen_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 6 Attribution Report -> {CARE_OUT_DIR / 'attribution_and_unseen_report.md'}", flush=True)


if __name__ == "__main__":
    main()
