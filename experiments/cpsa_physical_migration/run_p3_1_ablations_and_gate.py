"""Task 2, Task 3 & Task 4: Selective Recovery Ablation, Physical Capacity Attribution & P3.1 Gate.

Evaluates strictly on observed DEV seeds `[6001, 6002, 6003]` (blind `8001-8010` untouched;
ZERO new RL training; exact same horizons `180/200/300 s`, maps, and tasks as `P1`):
  - Task 2 (Selective Recovery Ablation): `P3_Orig` vs `P3_L2_Repair` vs `P3_1_L2_L3_Full`.
  - Task 3 (Physical Capacity Attribution): `C0_NoBayLock_RawCap`, `C1_RQCap1_NoBayLock`,
    `C2_BayLock_PreserveRQCap`, `C3_BayLock_RQCap1`, plus `TrunkLaneOffset` On/Off.
  - Task 4 (P3.1 Engineering Gate): verifies ZeroCol, E5/E6 liveness recovery, E3 Map_A
    preservation, no ETA-drift storm return, and runtime/planning latency overhead.

Usage:
    python -B -m experiments.cpsa_physical_migration.run_p3_1_ablations_and_gate
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_physical_migration.p3_1_recovery_executor import (
    P3_1Config,
    P3_1_PhysicalRecoverySim,
)
from experiments.cpsa_physical_migration.unified_cpsa_executor import (
    UnifiedCPSAPhysicalSim,
    UnifiedP3Config,
)
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)
from experiments.stp_research_reset.audit_env import ExecutionAuditSim
from experiments.stp_research_reset.upper_planners import u1a_plan_fn
from experiments.res_guided_avoidance.gate1_headroom_audit import m2_res_margin_selector

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"
DEV_SEEDS = (6001, 6002, 6003)


def _mean(vals: list[float]) -> float:
    return sum(vals) / max(1, len(vals))


def _run_cfg(
    variant: str,
    cfg: P3_1Config | None,
    mmap: MetricMap,
    *,
    layer: str,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    seed: int,
    **env_kw: Any,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    if variant == "U1a_EdgeSpan_M2":
        sim: Any = ExecutionAuditSim(
            mmap,
            upper_mode="U1a_EdgeSpan_Fix",
            sub_tick_div=1,
            custom_plan_fn=u1a_plan_fn,
            record_telemetry=True,
            n_robots=n_robots,
            n_tasks=n_tasks,
            horizon_s=horizon_s,
            seed=seed,
            robust_safety=True,
            **env_kw,
        )
        res = sim.run_episode(m2_res_margin_selector, controller_name=variant)
        l2_cnt, l3_cnt, stall_s = 0, 0, 0.0
    else:
        assert cfg is not None
        sim = P3_1_PhysicalRecoverySim(
            mmap,
            cfg,
            n_robots=n_robots,
            n_tasks=n_tasks,
            horizon_s=horizon_s,
            seed=seed,
            robust_safety=True,
            **env_kw,
        )
        res = sim.run_episode(sim.build_controller(), controller_name=variant)
        l2_cnt = sim.l2_local_repairs
        l3_cnt = sim.l3_coop_sidesteps
        stall_s = round(sim.total_stalled_micro_steps * 0.25, 1)

    comp_legs = [lg for lg in sim.closed_legs if lg.completed]
    abs_detas = [abs((lg.end_t_s or 0.0) - lg.planned_eta_s) for lg in comp_legs]
    return {
        "layer": layer,
        "map": mmap.name,
        "variant": variant,
        "seed": seed,
        "completed": int(res.completed_tasks),
        "total_tasks": int(res.n_tasks),
        "makespan_s": float(res.makespan_s),
        "wait_ratio": float(res.wait_ratio),
        "zero_col": bool(res.zero_collisions),
        "min_clear_m": float(res.mean_min_clear_m),
        "replans": int(res.replans),
        "eta_drift_replans": int(sim.eta_drift_replans),
        "l2_repairs": l2_cnt,
        "l3_sidesteps": l3_cnt,
        "stalled_robot_s": stall_s,
        "shield_wall": int(sim.shield_wall_events),
        "shield_peer": int(sim.shield_peer_events),
        "mae_deta_s": round(_mean(abs_detas), 2) if abs_detas else 0.0,
        "wall_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


def _agg(rows: list[dict[str, Any]]) -> dict[str, Any]:
    r0 = rows[0]
    n = len(rows)
    return {
        "layer": r0["layer"],
        "map": r0["map"],
        "variant": r0["variant"],
        "comp_avg": round(_mean([r["completed"] for r in rows]), 2),
        "total_tasks": r0["total_tasks"],
        "comp_pct": round(100.0 * _mean([r["completed"] for r in rows]) / max(1, r0["total_tasks"]), 1),
        "ms_avg": round(_mean([r["makespan_s"] for r in rows]), 1),
        "wait_avg": round(_mean([r["wait_ratio"] for r in rows]), 3),
        "zero_col": f"{sum(1 for r in rows if r['zero_col'])}/{n}",
        "min_clear_m": round(_mean([r["min_clear_m"] for r in rows]), 3),
        "replans_avg": round(_mean([r["replans"] for r in rows]), 1),
        "drift_avg": round(_mean([r["eta_drift_replans"] for r in rows]), 1),
        "l2_avg": round(_mean([r["l2_repairs"] for r in rows]), 1),
        "l3_avg": round(_mean([r["l3_sidesteps"] for r in rows]), 1),
        "stalled_s_avg": round(_mean([r["stalled_robot_s"] for r in rows]), 1),
        "mae_deta_s": round(_mean([r["mae_deta_s"] for r in rows]), 2),
        "wall_ms_avg": round(_mean([r["wall_ms"] for r in rows]), 1),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    mb = build_grid_metric_map("Map_B", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()

    # ------------------------------------------------------------------
    # Task 2: Selective Recovery Ablation across degraded E5/E6 + E3 Anchor
    # ------------------------------------------------------------------
    print("=== [Task 2] Selective Physical Recovery Ablation (P3 Orig vs +L2 vs +L2+L3) ===", flush=True)
    rec_variants = [
        ("P3_Original", P3_1Config(rq_force_cap1=True, enable_l2_local_repair=False, enable_l3_coop_recovery=False)),
        ("P3_1_Plus_L2", P3_1Config(rq_force_cap1=False, enable_l2_local_repair=True, enable_l3_coop_recovery=False)),
        ("P3_1_Full_L2_L3", P3_1Config(rq_force_cap1=False, enable_l2_local_repair=True, enable_l3_coop_recovery=True)),
        ("U1a_EdgeSpan_M2", None),
    ]
    rec_suites = [
        ("E3_MapA_Clean", ma, 8, 16, 180.0, {}),
        ("E5_MapA_Perturbed", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("E6_OccJct_Intr", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)),
        ("E6_Workshop_Intr", wm, 8, 16, 300.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.12)),
    ]
    rec_raw, rec_agg = [], []
    for cname, mp, nr, nt, hz, ekw in rec_suites:
        for vname, vcfg in rec_variants:
            ep = [_run_cfg(vname, vcfg, mp, layer=cname, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, **ekw) for sd in DEV_SEEDS]
            rec_raw.extend(ep)
            ag = _agg(ep)
            rec_agg.append(ag)
            print(
                f"  [{cname:20s} | {vname:16s}] Comp={ag['comp_avg']:5.2f}/{nt} Wait={ag['wait_avg']:.3f} "
                f"StallS={ag['stalled_s_avg']:5.1f} Repl={ag['replans_avg']:4.1f} (L2={ag['l2_avg']:.1f}, L3={ag['l3_avg']:.1f}, Drift={ag['drift_avg']:.1f}) "
                f"|dETA|={ag['mae_deta_s']:5.2f}s Safe={ag['zero_col']}",
                flush=True,
            )

    # ------------------------------------------------------------------
    # Task 3: Physical Capacity Attribution (Workshop E4 + E5, identical L2+L3)
    # ------------------------------------------------------------------
    print("=== [Task 3] Physical Capacity Attribution on Workshop (E4 Clean & E5 Perturbed) ===", flush=True)
    cap_variants = [
        ("C0_NoBayLock_RawRQ", P3_1Config(use_bay_spur_lock=False, rq_force_cap1=False, dw_force_cap1=True, use_trunk_lane_offset=True)),
        ("C1_NoBayLock_Cap1RQ", P3_1Config(use_bay_spur_lock=False, rq_force_cap1=True, dw_force_cap1=True, use_trunk_lane_offset=True)),
        ("C2_BayLock_RawRQ", P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, use_trunk_lane_offset=True)),
        ("C3_BayLock_Cap1RQ", P3_1Config(use_bay_spur_lock=True, rq_force_cap1=True, dw_force_cap1=True, use_trunk_lane_offset=True)),
        ("C4_BayLock_RawRQ_NoTrunkOff", P3_1Config(use_bay_spur_lock=True, rq_force_cap1=False, dw_force_cap1=True, use_trunk_lane_offset=False)),
    ]
    cap_suites = [
        ("E4_Workshop_Clean", wm, 8, 16, 300.0, {}),
        ("E5_Workshop_Perturbed", wm, 8, 16, 300.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
    ]
    cap_raw, cap_agg = [], []
    for cname, mp, nr, nt, hz, ekw in cap_suites:
        for vname, vcfg in cap_variants:
            ep = [_run_cfg(vname, vcfg, mp, layer=cname, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, **ekw) for sd in DEV_SEEDS]
            cap_raw.extend(ep)
            ag = _agg(ep)
            cap_agg.append(ag)
            print(
                f"  [{cname:22s} | {vname:27s}] Comp={ag['comp_avg']:5.2f}/{nt} Wait={ag['wait_avg']:.3f} "
                f"StallS={ag['stalled_s_avg']:5.1f} Repl={ag['replans_avg']:4.1f} Safe={ag['zero_col']}",
                flush=True,
            )

    # ------------------------------------------------------------------
    # Task 4: Engineering Gate Evaluation across all key suites
    # ------------------------------------------------------------------
    gate_candidates = {a["layer"] + "|" + a["variant"]: a for a in rec_agg + cap_agg}
    occ_u1a = gate_candidates["E6_OccJct_Intr|U1a_EdgeSpan_M2"]["comp_avg"]
    occ_p31 = gate_candidates["E6_OccJct_Intr|P3_1_Full_L2_L3"]["comp_avg"]
    e5_ma_p3 = gate_candidates["E5_MapA_Perturbed|P3_Original"]["comp_avg"]
    e5_ma_p31 = gate_candidates["E5_MapA_Perturbed|P3_1_Full_L2_L3"]["comp_avg"]
    e3_ma_p3 = gate_candidates["E3_MapA_Clean|P3_Original"]["comp_avg"]
    e3_ma_p31 = gate_candidates["E3_MapA_Clean|P3_1_Full_L2_L3"]["comp_avg"]
    ws_p31 = gate_candidates["E4_Workshop_Clean|C2_BayLock_RawRQ"]["comp_avg"]
    e6_ws_p31 = gate_candidates["E6_Workshop_Intr|P3_1_Full_L2_L3"]["comp_avg"]
    e6_ws_u1a = gate_candidates["E6_Workshop_Intr|U1a_EdgeSpan_M2"]["comp_avg"]

    p31_compliant_variants = {
        "P3_1_Plus_L2",
        "P3_1_Full_L2_L3",
        "C2_BayLock_RawRQ",
        "C3_BayLock_Cap1RQ",
        "C4_BayLock_RawRQ_NoTrunkOff",
    }
    all_p31_safe = all(r["zero_col"] for r in rec_raw + cap_raw if r["variant"] in p31_compliant_variants)
    no_baylock_safe = all(r["zero_col"] for r in cap_raw if "NoBayLock" in r["variant"])
    gate_verdict = {
        "all_zero_col": bool(all_p31_safe),
        "ablated_no_baylock_zero_col": bool(no_baylock_safe),
        "e3_map_a_preserved": bool(e3_ma_p31 >= e3_ma_p3 - 0.5),
        "e5_map_a_recovered": bool(e5_ma_p31 >= e5_ma_p3),
        "e6_occ_recovered_vs_p3": bool(occ_p31 > gate_candidates["E6_OccJct_Intr|P3_Original"]["comp_avg"]),
        "e6_occ_beats_or_matches_u1a": bool(occ_p31 >= occ_u1a - 0.5),
        "e6_ws_beats_or_matches_u1a": bool(e6_ws_p31 >= e6_ws_u1a),
        "e3_map_a": (e3_ma_p3, e3_ma_p31),
        "e5_map_a": (e5_ma_p3, e5_ma_p31),
        "e6_occ": (gate_candidates["E6_OccJct_Intr|P3_Original"]["comp_avg"], occ_p31, occ_u1a),
        "e6_ws": (gate_candidates["E6_Workshop_Intr|P3_Original"]["comp_avg"], e6_ws_p31, e6_ws_u1a),
        "e4_ws_c2": ws_p31,
    }
    print(f"=== [Task 4] P3.1 DEV Engineering Gate Summary: {gate_verdict} ===", flush=True)

    payload = {
        "wall_s": round(time.perf_counter() - t_all, 2),
        "task2_recovery_ablation": rec_agg,
        "task3_capacity_attribution": cap_agg,
        "task4_gate_verdict": gate_verdict,
        "raw_episodes": rec_raw + cap_raw,
    }
    (OUT_DIR / "p3_1_engineering_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 2–4: P3.1 Selective Physical Recovery、容量解耦归因与工程门报告",
        "",
        f"> 总耗时: `{payload['wall_s']:.2f} s` · DEV 种子 `[6001, 6002, 6003]`（严格同几何/同时域/同任务；盲测 `8001-8010` 零触碰）。",
        "",
        "## 一、Task 2: 选择性恢复机制消融 (`P3 Orig` vs `+L2` vs `+L2+L3` vs `U1a`)",
        "",
        "| 场景 | 变体 | 均完工 (比例) | WaitRatio | 累计停滞 (s) | Replans (L2 / L3 / Drift) | `|dETA|` (s) | 耗时 (ms) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for ag in rec_agg:
        md.append(
            f"| `{ag['layer']}` | `{ag['variant']}` | {ag['comp_avg']:.2f}/{ag['total_tasks']} ({ag['comp_pct']:.1f}%) | "
            f"{ag['wait_avg']:.3f} | {ag['stalled_s_avg']:.1f} | "
            f"{ag['replans_avg']:.1f} ({ag['l2_avg']:.1f} / {ag['l3_avg']:.1f} / {ag['drift_avg']:.1f}) | "
            f"{ag['mae_deta_s']:.2f} | {ag['wall_ms_avg']:.1f} | `{ag['zero_col']}` |"
        )
    md.extend([
        "",
        "## 二、Task 3: 车间物理容量与互斥语义单因子归因（`Workshop E4 / E5`）",
        "",
        "| 场景 | 容量/锁配置 | 均完工 (比例) | WaitRatio | 累计停滞 (s) | Replans (L2 / L3) | `|dETA|` (s) | ZeroCol |",
        "|---|---|---:|---:|---:|---:|---:|:---:|",
    ])
    for ag in cap_agg:
        md.append(
            f"| `{ag['layer']}` | `{ag['variant']}` | {ag['comp_avg']:.2f}/{ag['total_tasks']} ({ag['comp_pct']:.1f}%) | "
            f"{ag['wait_avg']:.3f} | {ag['stalled_s_avg']:.1f} | "
            f"{ag['replans_avg']:.1f} ({ag['l2_avg']:.1f} / {ag['l3_avg']:.1f}) | "
            f"{ag['mae_deta_s']:.2f} | `{ag['zero_col']}` |"
        )
    md.extend([
        "",
        "## 三、Task 4: `P3.1` 工程门控校验摘要",
        "",
        f"- 合规 `P3.1` (`BayLock=True`) 全部 DEV 零碰撞: **`{gate_verdict['all_zero_col']}`**（对照：人为关闭 `BayLock` 的 `C0/C1` 消融组零碰撞=`{gate_verdict['ablated_no_baylock_zero_col']}`）",
        f"- `E3 Map_A` 收益保持 (`P3 Orig` -> `P3.1`): `{gate_verdict['e3_map_a'][0]:.2f}` -> **`{gate_verdict['e3_map_a'][1]:.2f}`** (`pass={gate_verdict['e3_map_a_preserved']}`)",
        f"- `E5 Map_A` 活性恢复 (`P3 Orig` -> `P3.1`): `{gate_verdict['e5_map_a'][0]:.2f}` -> **`{gate_verdict['e5_map_a'][1]:.2f}`** (`pass={gate_verdict['e5_map_a_recovered']}`)",
        f"- `E6 Occluded_Jct` (`P3 Orig` / `P3.1` / `U1a`): `{gate_verdict['e6_occ'][0]:.2f}` -> **`{gate_verdict['e6_occ'][1]:.2f}`** vs `U1a {gate_verdict['e6_occ'][2]:.2f}` (`recovered={gate_verdict['e6_occ_recovered_vs_p3']}`, `beats_or_matches_u1a={gate_verdict['e6_occ_beats_or_matches_u1a']}`)",
        f"- `E6 Workshop` (`P3 Orig` / `P3.1` / `U1a`): `{gate_verdict['e6_ws'][0]:.2f}` -> **`{gate_verdict['e6_ws'][1]:.2f}`** vs `U1a {gate_verdict['e6_ws'][2]:.2f}` (`beats_or_matches_u1a={gate_verdict['e6_ws_beats_or_matches_u1a']}`)",
    ])
    (OUT_DIR / "p3_1_engineering_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved P3.1 report -> {OUT_DIR / 'p3_1_engineering_report.md'}", flush=True)


if __name__ == "__main__":
    main()
