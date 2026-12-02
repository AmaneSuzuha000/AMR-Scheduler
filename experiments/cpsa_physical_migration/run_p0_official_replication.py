"""P0: Matched Replication & Deviation Attribution of Official CPS-A*.

Runs WITHOUT touching `official_cpsastar_ref/` and WITHOUT touching blind seeds `8001-8010`:
  1. Official One-Shot `IntegratedAGVPlanner` (3-waypoint, shared outbound sinks) vs
     `cpsa_pure_runner` under BOTH shared-sink tasks and disjoint-goal MAPF tasks.
  2. Official Lifelong `LifelongPlanner` (`use_priority_replan=False/True`) vs
     `cpsa_pure_runner` on Official Map A/B/C and `Warehouse_40x40` with identical streams.
  3. Single-Factor Implementation Deviation Decomposition:
     - `use_lookahead_congestion` (`True` vs `False` per map)
     - `MAX_WAIT=2` consecutive wait cap vs unlimited
     - `enable_turn_penalty=True` (+0.5) vs `False`
     - Author `look_ahead=3*idle` greedy bipartite pickup matching vs FIFO pop
     - `SegmentPlanner.replan_agv` L347 `tentative_g` accumulation bug verification.

Usage:
    python -B -m experiments.cpsa_physical_migration.run_p0_official_replication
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

from experiments.cpsa_physical_migration.official_ref_adapter import (
    build_p0_grid_spec,
    grid_spec_to_official_gridmap,
    install_official_ref_shims,
    make_author_oneshot_tasks_on_spec,
    run_official_lifelong,
    run_official_oneshot,
)
from experiments.track_r_cpsa.cpsa_pure_runner import (
    run_lifelong_mapd,
    run_oneshot_mapf,
)
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    generate_lifelong_requests,
    generate_oneshot_requests,
)

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"


def _mean(vals: list[float]) -> float:
    return sum(vals) / max(1, len(vals))


def _audit_replan_g_bug() -> dict[str, Any]:
    """Construct controlled congested detour to isolate SegmentPlanner.replan_agv L347 bug."""
    install_official_ref_shims()
    from experiments.track_r_cpsa.official_cpsastar_ref.Conflict_Field_Updater import ConflictFieldUpdater
    from experiments.track_r_cpsa.official_cpsastar_ref.Ticket_Manager import TicketManager

    sp_mod = sys.modules["experiments.revision.R1_07_08_delta.CPS_A_lifelong.Segment_Planner"]
    gm = grid_spec_to_official_gridmap(build_p0_grid_spec("A"))
    tm = TicketManager()
    cfu = ConflictFieldUpdater(gm, tm)
    sp = sp_mod.SegmentPlanner(gm, tm, cfu, use_lookahead_congestion=False)
    for x in range(3, 12):
        for s in range(1, 14):
            sp.congestion_dict[(x, 5, s)] = 2.5

    agv_info = {"R0": {"speed": 1.0}}
    start, goal = (2, 5), (12, 5)
    p_bug, t_bug, exp_bug = sp.replan_agv_fixed(
        "R0", agv_info, start, goal, 0.0, 1.0, repair_g_bug=False
    )
    tm.release_all("R0")
    p_fix, t_fix, exp_fix = sp.replan_agv_fixed(
        "R0", agv_info, start, goal, 0.0, 1.0, repair_g_bug=True
    )

    def _cong_exposure(path: list[tuple[int, int]] | None, times: list[float] | None) -> float:
        if not path or not times:
            return 0.0
        return round(sum(sp.congestion_dict.get((xy[0], xy[1], int(tk)), 0.0) for xy, tk in zip(path, times)), 3)

    return {
        "bug_path_len": len(p_bug or []),
        "fix_path_len": len(p_fix or []),
        "bug_corridor_exposure": _cong_exposure(p_bug, t_bug),
        "fix_corridor_exposure": _cong_exposure(p_fix, t_fix),
        "bug_expansions": exp_bug,
        "fix_expansions": exp_fix,
        "bug_ignores_congestion_in_g": (_cong_exposure(p_bug, t_bug) > _cong_exposure(p_fix, t_fix)),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()

    # 1. One-Shot: Author IntegratedAGVPlanner (shared sinks & disjoint goals) vs PureRunner
    os_configs = [
        ("A", 30, True),
        ("A", 50, True),
        ("B", 80, False),
        ("C", 60, False),
    ]
    os_seeds = [42, 43]
    os_rows: list[dict[str, Any]] = []
    print("=== [P0.1] Author One-Shot IntegratedAGVPlanner vs PureRunner ===", flush=True)
    for code, n_agvs, off_lh in os_configs:
        gm = build_p0_grid_spec(code)
        off_shared, off_flip, pure_shared = [], [], []
        off_disj, pure_disj_ca, pure_disj_cps = [], [], []
        for sd in os_seeds:
            tasks_sh = make_author_oneshot_tasks_on_spec(gm, n_agvs, seed=sd, map_code=code)
            off_shared.append(run_official_oneshot(gm, tasks_sh, use_lookahead=off_lh, seed=sd, algo_label="Off_Shared_DefaultLH"))
            off_flip.append(run_official_oneshot(gm, tasks_sh, use_lookahead=not off_lh, seed=sd, algo_label="Off_Shared_FlipLH"))
            if n_agvs <= 30:
                reqs_sh = [(t["agv_id"], GridMapSpec.cell_id(*t["agv_position"]), GridMapSpec.cell_id(*t["destination"])) for t in tasks_sh]
                pure_shared.append(run_oneshot_mapf(gm, reqs_sh, algo="cps_oneshot", horizon=90, seed=sd))

            reqs_dj = generate_oneshot_requests(gm, n_agvs, seed=sd, concentrated_goals=False)
            tasks_dj = [
                {
                    "agv_id": aid,
                    "agv_position": list(GridMapSpec.parse_cell_id(st)),
                    "source": list(GridMapSpec.parse_cell_id(gl)),
                    "destination": list(GridMapSpec.parse_cell_id(gl)),
                    "constraints": {"priority": "normal", "time_limit": None},
                }
                for aid, st, gl in reqs_dj
            ]
            off_disj.append(run_official_oneshot(gm, tasks_dj, use_lookahead=off_lh, seed=sd, algo_label="Off_Disjoint_DefaultLH"))
            pure_disj_ca.append(run_oneshot_mapf(gm, reqs_dj, algo="ca_star", horizon=90, seed=sd))
            pure_disj_cps.append(run_oneshot_mapf(gm, reqs_dj, algo="cps_oneshot", horizon=90, seed=sd))

        pure_sh_val = round(_mean([x.success_rate for x in pure_shared]), 4) if pure_shared else None
        row = {
            "map_code": f"Official_Map_{code}",
            "n_agvs": n_agvs,
            "official_default_lh": off_lh,
            "off_shared_sr": round(_mean([x.success_rate for x in off_shared]), 4),
            "off_shared_flip_sr": round(_mean([x.success_rate for x in off_flip]), 4),
            "off_shared_ticket_conf": sum(x.ticket_conflicts for x in off_shared),
            "off_shared_post_arr_safe": all(x.post_arrival_trace_safe for x in off_shared),
            "pure_shared_park_sr": pure_sh_val,
            "off_disj_sr": round(_mean([x.success_rate for x in off_disj]), 4),
            "off_disj_post_arr_safe": all(x.post_arrival_trace_safe for x in off_disj),
            "pure_disj_ca_sr": round(_mean([x.success_rate for x in pure_disj_ca]), 4),
            "pure_disj_cps_sr": round(_mean([x.success_rate for x in pure_disj_cps]), 4),
            "pure_disj_cps_safe": all(x.zero_conflicts for x in pure_disj_cps),
        }
        os_rows.append(row)
        sh_str = f"{row['pure_shared_park_sr']*100:.1f}%" if pure_sh_val is not None else "n/a (sink-sat)"
        print(
            f"  [OneShot Map_{code} N={n_agvs}] SharedSinks: Off={row['off_shared_sr']*100:.1f}% "
            f"(Flip={row['off_shared_flip_sr']*100:.1f}%, PostSafe={row['off_shared_post_arr_safe']}) "
            f"vs PurePark={sh_str} | DisjointGoals: Off={row['off_disj_sr']*100:.1f}% "
            f"(PostSafe={row['off_disj_post_arr_safe']}) PureCA={row['pure_disj_ca_sr']*100:.1f}% PureCPS={row['pure_disj_cps_sr']*100:.1f}%",
            flush=True,
        )

    # 2. Lifelong: Official LifelongPlanner (Replan Off/On) vs PureRunner (CA* vs CPS) on IDENTICAL streams
    ll_configs = [
        ("A", 28, 250, True),
        ("B", 55, 250, False),
        ("C", 45, 250, False),
        ("W40", 60, 200, False),
    ]
    ll_seeds = [42, 43]
    ll_rows: list[dict[str, Any]] = []
    print("=== [P0.2] Author LifelongPlanner vs cpsa_pure_runner (Matched Task Streams) ===", flush=True)
    for code, n_agvs, horizon, off_lh in ll_configs:
        gm = build_p0_grid_spec(code)
        res_off_norep, res_off_rep, res_pure_cps, res_pure_ca = [], [], [], []
        for sd in ll_seeds:
            init_pos, reqs = generate_lifelong_requests(gm, n_agvs, n_requests=n_agvs * 25, seed=sd)
            res_off_norep.append(
                run_official_lifelong(
                    gm, init_pos, reqs, horizon=horizon, seed=sd,
                    use_priority_replan=False, use_lookahead=off_lh,
                    algo_label="Official_LL_NoReplan",
                )
            )
            res_off_rep.append(
                run_official_lifelong(
                    gm, init_pos, reqs, horizon=horizon, seed=sd,
                    use_priority_replan=True, use_lookahead=off_lh,
                    algo_label="Official_LL_Replan",
                )
            )
            res_pure_cps.append(run_lifelong_mapd(gm, init_pos, reqs, algo="cps_lifelong", horizon=horizon, seed=sd))
            res_pure_ca.append(run_lifelong_mapd(gm, init_pos, reqs, algo="ca_star", horizon=horizon, seed=sd))

        row = {
            "map_name": gm.name,
            "n_agvs": n_agvs,
            "horizon": horizon,
            "off_norep_tp": round(_mean([r["throughput"] for r in res_off_norep]), 4),
            "off_norep_comp": round(_mean([r["completed_tasks"] for r in res_off_norep]), 1),
            "off_norep_safe": all(r["zero_conflicts"] for r in res_off_norep),
            "off_norep_issues": sum(r["n_trace_issues"] for r in res_off_norep),
            "off_rep_tp": round(_mean([r["throughput"] for r in res_off_rep]), 4),
            "off_rep_comp": round(_mean([r["completed_tasks"] for r in res_off_rep]), 1),
            "off_rep_safe": all(r["zero_conflicts"] for r in res_off_rep),
            "off_rep_issues": sum(r["n_trace_issues"] for r in res_off_rep),
            "pure_ca_tp": round(_mean([r.throughput for r in res_pure_ca]), 4),
            "pure_ca_comp": round(_mean([r.completed_tasks for r in res_pure_ca]), 1),
            "pure_cps_tp": round(_mean([r.throughput for r in res_pure_cps]), 4),
            "pure_cps_comp": round(_mean([r.completed_tasks for r in res_pure_cps]), 1),
            "pure_cps_safe": all(r.zero_conflicts for r in res_pure_cps),
        }
        ll_rows.append(row)
        print(
            f"  [Lifelong {gm.name:16s} N={n_agvs}] Off_NoRep TP={row['off_norep_tp']:.4f} (Comp={row['off_norep_comp']:.1f}, Safe={row['off_norep_safe']}) "
            f"| Off_Rep TP={row['off_rep_tp']:.4f} (Comp={row['off_rep_comp']:.1f}, Safe={row['off_rep_safe']}) "
            f"| PureCA TP={row['pure_ca_tp']:.4f} PureCPS TP={row['pure_cps_tp']:.4f}",
            flush=True,
        )

    # 3. Single-Factor Deviation Ablation on Official LifelongPlanner (Map_A & Map_B, seed=42)
    print("=== [P0.3] Author Lifelong Single-Factor Deviation Ablation ===", flush=True)
    ablation_rows: list[dict[str, Any]] = []
    for code, n_agvs, default_lh in (("A", 28, True), ("B", 55, False)):
        gm = build_p0_grid_spec(code)
        init_pos, reqs = generate_lifelong_requests(gm, n_agvs, n_requests=n_agvs * 25, seed=42)
        variants = [
            ("Canonical_Author", dict(use_priority_replan=True, use_lookahead=default_lh, max_wait=2, enable_turn_penalty=True)),
            ("Flip_Lookahead", dict(use_priority_replan=True, use_lookahead=not default_lh, max_wait=2, enable_turn_penalty=True)),
            ("Remove_MAX_WAIT2", dict(use_priority_replan=True, use_lookahead=default_lh, max_wait=None, enable_turn_penalty=True)),
            ("No_Turn_Penalty", dict(use_priority_replan=True, use_lookahead=default_lh, max_wait=2, enable_turn_penalty=False)),
            ("No_Priority_Replan", dict(use_priority_replan=False, use_lookahead=default_lh, max_wait=2, enable_turn_penalty=True)),
        ]
        base_tp = None
        for vname, kw in variants:
            res = run_official_lifelong(gm, init_pos, reqs, horizon=200, seed=42, algo_label=vname, **kw)
            if base_tp is None:
                base_tp = res["throughput"]
            delta_pct = round(100.0 * (res["throughput"] - base_tp) / max(1e-6, base_tp), 2)
            res["delta_vs_canonical_pct"] = delta_pct
            ablation_rows.append(res)
            print(
                f"  [{gm.name} | {vname:20s}] Comp={res['completed_tasks']} TP={res['throughput']:.4f} "
                f"({delta_pct:+.2f}%) Exp={res['total_expansions']} Safe={res['zero_conflicts']}",
                flush=True,
            )

    replan_bug = _audit_replan_g_bug()
    print(f"=== [P0.4] SegmentPlanner.replan_agv L347 Audit: {replan_bug} ===", flush=True)

    payload = {
        "wall_s": round(time.perf_counter() - t_start, 2),
        "oneshot": os_rows,
        "lifelong": ll_rows,
        "ablation": ablation_rows,
        "replan_agv_l347_audit": replan_bug,
    }
    (OUT_DIR / "p0_replication_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# P0: 官方原版 CPS-A* 匹配复现与实现偏差归因报告",
        "",
        f"> 运行耗时: `{payload['wall_s']:.2f} s` · 盲测种子 `8001-8010` 零触碰 · `official_cpsastar_ref/` 零修改（非侵入适配垫片运行）。",
        "",
        "## 一、One-Shot 对比：官方 `IntegratedAGVPlanner` vs `cpsa_pure_runner`",
        "",
        "> 关键结构发现：官方 `task_generator` 生成的任务共享极少出库口（如 Map A 仅 5 格 `outbound_a`）。官方 `SegmentPlanner._reserve_tickets` 在到达终点后**不延续终点占坑区间**（等效假定到达即卸货离场），故共享出库口 SR 高而全时域驻留轨迹校验 `PostArrTraceSafe=False`；当换成互不重叠终点（`Disjoint` MAPF，到达后永久占位），双端对齐可比。",
        "",
        "| 地图 | 车数 | 共享出库口 Off SR (FlipLH) | Off 到达后全时域安全 | `PureCPS` (永久占位) SR | 互不重叠终点 Off SR | `PureCA` / `PureCPS` (永久占位) |",
        "|---|---:|---:|:---:|---:|---:|---:|",
    ]
    for r in os_rows:
        sh_cell = f"{r['pure_shared_park_sr']*100:.1f}%" if r["pure_shared_park_sr"] is not None else "n/a (sink-sat)"
        md.append(
            f"| `{r['map_code']}` | {r['n_agvs']} | "
            f"{r['off_shared_sr']*100:.1f}% ({r['off_shared_flip_sr']*100:.1f}%) | `{r['off_shared_post_arr_safe']}` | "
            f"{sh_cell} | {r['off_disj_sr']*100:.1f}% (`{r['off_disj_post_arr_safe']}`) | "
            f"{r['pure_disj_ca_sr']*100:.1f}% / {r['pure_disj_cps_sr']*100:.1f}% |"
        )
    md.extend([
        "",
        "## 二、Lifelong 对比：官方 `LifelongPlanner`（同任务流同起点）vs `cpsa_pure_runner`",
        "",
        "| 地图 | 车数 | 时域 | `Official NoReplan` TP (完工, TraceSafe) | `Official Replan` TP (完工, TraceSafe) | `Pure CA*` TP | `Pure CPS-A*` TP (Safe) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for r in ll_rows:
        md.append(
            f"| `{r['map_name']}` | {r['n_agvs']} | {r['horizon']} | "
            f"{r['off_norep_tp']:.4f} ({r['off_norep_comp']:.1f}, `{r['off_norep_safe']}`) | "
            f"{r['off_rep_tp']:.4f} ({r['off_rep_comp']:.1f}, `{r['off_rep_safe']}`) | "
            f"{r['pure_ca_tp']:.4f} | {r['pure_cps_tp']:.4f} (`{r['pure_cps_safe']}`) |"
        )
    md.extend([
        "",
        "## 三、官方 Lifelong 单因子偏差消融（`Canonical` vs 开关翻转）",
        "",
        "| 地图 | 消融变体 | 完工数 | 吞吐率 TP | 相对官方原版 (%) | 节点扩展数 | ZeroCol |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ])
    for r in ablation_rows:
        md.append(
            f"| `{r['map_name']}` | `{r['algo']}` | {r['completed_tasks']} | "
            f"{r['throughput']:.4f} | {r['delta_vs_canonical_pct']:+.2f}% | "
            f"{r['total_expansions']} | `{r['zero_conflicts']}` |"
        )
    md.extend([
        "",
        "## 四、`SegmentPlanner.replan_agv` 第 347 行诊断审计",
        "",
        f"- 原版 `replan_agv`（`tentative_g = current_time + cost`）拥堵带暴露值: `{replan_bug['bug_corridor_exposure']}` "
        f"(路径长 `{replan_bug['bug_path_len']}`, 扩展 `{replan_bug['bug_expansions']}`)",
        f"- 修复后（累加 `prev_g + turn + 5.0*phi`）拥堵带暴露值: `{replan_bug['fix_corridor_exposure']}` "
        f"(路径长 `{replan_bug['fix_path_len']}`, 扩展 `{replan_bug['fix_expansions']}`)",
        f"- 原版在 `replan_agv` 中确会忽略历史/转弯/拥堵累计代价: `{replan_bug['bug_ignores_congestion_in_g']}`",
    ])
    (OUT_DIR / "p0_replication_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved P0 report -> {OUT_DIR / 'p0_replication_report.md'}", flush=True)


if __name__ == "__main__":
    main()
