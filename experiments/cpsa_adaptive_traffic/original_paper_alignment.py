"""Task 6 (`IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`): Original Paper Discrete Alignment (`100..1000` AGVs & 6 Future Work)."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from amr_sched.reservation import Interval
from amr_sched.rust_reservation import RustReservationTable
from experiments.carl_decision_value.unseen_topologies import build_scale_a_warehouse_80x60
from experiments.cpsa_adaptive_traffic import ADAPTIVE_OUT_DIR, assert_adaptive_non_blind, get_peak_rss_mb
from experiments.cpsa_adaptive_traffic.rust_engine import RustAdaptiveContext
from experiments.track_r_cpsa.cpsa_pure_runner import (
    enforce_step_mutex_and_sync,
    expand_planned_to_step_positions,
    verify_mapf_trace_safety,
)
from experiments.track_r_cpsa.maps_and_workloads import (
    GridMapSpec,
    build_official_trc_map,
    generate_lifelong_requests,
)
from experiments.track_r_cpsa.rust_sipp_accel import _rust_hold_or_evade


def _run_scale_a_arm(args: tuple[str, str, int, int, int]) -> dict[str, Any]:
    arm, map_name, n_agvs, horizon, sd = args
    sd = assert_adaptive_non_blind(sd)
    grid = build_official_trc_map("B") if map_name == "Official_Map_B" else build_scale_a_warehouse_80x60()
    init_pos, reqs = generate_lifelong_requests(grid, n_agvs, n_requests=max(800, n_agvs * 8), seed=sd)

    t0 = time.perf_counter()
    c0 = time.process_time()
    agv_ids = sorted(init_pos.keys())
    pos = dict(init_pos)
    phase = {a: "idle" for a in agv_ids}
    cur_req: dict[str, tuple[str, str, str, int] | None] = {a: None for a in agv_ids}
    traces: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    task_q: deque[tuple[str, str, str]] = deque(reqs)

    plan_h = int(horizon) + 220
    is_cps_a = arm == "C1_CPSAStar_L1T1"
    is_tv = arm in ("H3_TV_SIPP_Pareto", "H3_PartialCone")
    ctx = RustAdaptiveContext(grid.network, max_speed=1.0, dt=1.0, spatial_radius_l=1, temporal_radius_t=1, slot_delta=3, max_horizon=plan_h + 10)
    res_mirror = RustReservationTable.fast()
    plan_steps: dict[str, dict[int, str]] = {a: {0: pos[a]} for a in agv_ids}
    plan_end_t: dict[str, int] = {a: 0 for a in agv_ids}
    for aid in agv_ids:
        iv0 = Interval(0, plan_h)
        ctx.reserve_node(pos[aid], iv0, aid)
        res_mirror.reserve_node(pos[aid], iv0, aid)

    completed = 0
    total_exp = 0
    calls = 0

    for t in range(horizon):
        if t > 0 and (t % 25 == 0):
            ctx.purge_before(t)
            res_mirror.purge_before(t)
        if t > 0:
            for aid in agv_ids:
                nxt = plan_steps[aid].get(t, pos[aid])
                pos[aid] = nxt
                traces[aid][t] = nxt
                req = cur_req[aid]
                if req is not None:
                    if phase[aid] == "to_pickup" and nxt == req[1] and t >= plan_end_t[aid]:
                        phase[aid] = "need_dropoff"
                    elif phase[aid] == "to_dropoff" and nxt == req[2] and t >= plan_end_t[aid]:
                        completed += 1
                        phase[aid] = "idle"
                        cur_req[aid] = None

        need_plan: list[tuple[str, str]] = []
        for aid in agv_ids:
            if phase[aid] == "need_dropoff" and cur_req[aid] is not None:
                need_plan.append((aid, cur_req[aid][2]))
                phase[aid] = "to_dropoff"
            elif phase[aid] in ("to_pickup", "to_dropoff") and cur_req[aid] is not None and t >= plan_end_t[aid]:
                need_plan.append((aid, cur_req[aid][1] if phase[aid] == "to_pickup" else cur_req[aid][2]))
            elif phase[aid] == "idle" and task_q:
                rq_id, pu, do = task_q.popleft()
                cur_req[aid] = (rq_id, pu, do, t)
                if pos[aid] == pu:
                    phase[aid] = "to_dropoff"
                    need_plan.append((aid, do))
                else:
                    phase[aid] = "to_pickup"
                    need_plan.append((aid, pu))

        if need_plan:
            # Localized 1-hop cone release for H3_PartialCone on blocked vehicles
            if arm == "H3_PartialCone" and len(need_plan) > 8:
                occ_rev = {pos[a]: a for a in agv_ids}
                extra = []
                for aid, gl in need_plan[:16]:
                    for e in grid.network.out_edges(pos[aid]):
                        blk = occ_rev.get(e.dst)
                        if blk and blk not in dict(need_plan) and cur_req.get(blk):
                            g_b = cur_req[blk][1] if phase[blk] == "to_pickup" else cur_req[blk][2]
                            extra.append((blk, g_b))
                            break
                need_plan.extend(extra[:8])

            for aid, _ in need_plan:
                ctx.release_agv(aid)
                res_mirror.release_all(aid)
                iv_h = Interval(t, min(plan_h, t + 1))
                ctx.reserve_node(pos[aid], iv_h, aid)
                res_mirror.reserve_node(pos[aid], iv_h, aid)

            goal_map = dict(need_plan)
            order = sorted(
                goal_map.keys(),
                key=lambda a: (
                    abs(GridMapSpec.parse_cell_id(pos[a])[0] - GridMapSpec.parse_cell_id(goal_map[a])[0])
                    + abs(GridMapSpec.parse_cell_id(pos[a])[1] - GridMapSpec.parse_cell_id(goal_map[a])[1])
                    - 0.25 * (t - cur_req[a][3] if cur_req[a] else 0)
                    - 4.0 * ctx.slot_phi(pos[a], t),
                    a,
                ),
            )
            for aid in order:
                gl = goal_map[aid]
                m_code = 0 if is_cps_a else (2 if is_tv else 1)
                p1 = ctx.plan_leg(
                    pos[aid], gl, t, aid, min(plan_h, t + 180),
                    mode=m_code, alpha=1.0, beta=0.5 if (is_cps_a or is_tv) else 0.0,
                    gamma_cps=4.0 if is_cps_a else (3.0 if is_tv else 2.5), gamma_exec=0.0,
                    time_varying=is_tv, use_exec=False,
                    multi_dep_k=3 if is_tv else 1, pareto_labels=2 if is_tv else 1,
                    bottleneck_boost=1.0, goal_park_steps=2, max_expansions=3500,
                )
                calls += 1
                total_exp += ctx.last_expansions
                if p1 is not None:
                    pts1 = expand_planned_to_step_positions(pos[aid], t, p1)
                    pe1 = min(plan_h, pts1[-1][1] + 2)
                    ctx.reserve_step_points_indexed(aid, pts1, park_until=pe1)
                    ctx.add_agv_path(aid, pts1, horizon=plan_h)
                    for i_p in range(len(pts1)):
                        nd, tk = pts1[i_p]
                        ek = pe1 if i_p + 1 == len(pts1) else (pts1[i_p + 1][1] + 1 if pts1[i_p + 1][0] == nd else tk + 1)
                        res_mirror.reserve_node(nd, Interval(tk, ek), aid)
                        if i_p + 1 < len(pts1) and pts1[i_p + 1][0] != nd:
                            res_mirror.reserve_edge(nd, pts1[i_p + 1][0], Interval(tk, pts1[i_p + 1][1]), aid)
                    for ns, ss in pts1:
                        plan_steps[aid][ss] = ns
                    plan_end_t[aid] = pts1[-1][1]
                else:
                    _rust_hold_or_evade(aid, pos[aid], t, plan_h, res_mirror, grid.network, plan_steps, plan_end_t)
                    ctx.reserve_node(pos[aid], Interval(t, min(plan_h, t + 2)), aid)

        if t + 1 < horizon:
            enforce_step_mutex_and_sync(agv_ids, pos, grid.network, res_mirror, plan_steps, plan_end_t, t, plan_h)

    safe_ok, _ = verify_mapf_trace_safety(grid.network, traces)
    return {
        "protocol": "Paper_Scale_Parity" if n_agvs >= 100 else "Paper_Protocol_Parity",
        "map_name": map_name,
        "n_agvs": n_agvs,
        "arm": arm,
        "completed_tasks": completed,
        "throughput_req_step": round(completed / float(horizon), 4),
        "exp_per_call": round(total_exp / max(1, calls), 1),
        "zero_conflicts": bool(safe_ok),
        "cpu_s": round(time.process_time() - c0, 2),
        "wall_s": round(time.perf_counter() - t0, 2),
        "peak_rss_mb": get_peak_rss_mb(),
    }


def main() -> None:
    ADAPTIVE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    print("=== [Task 6] Original Paper Discrete Scaling Alignment (100..1000 AGVs + Official Map B) ===", flush=True)
    arms = ("C1_CPSAStar_L1T1", "S0_Orig_SIPP", "H3_TV_SIPP_Pareto", "H3_PartialCone")
    jobs = [(a, "Official_Map_B", 80, 400, 6001) for a in arms] + [
        (a, "ScaleA_Warehouse_80x60", n_a, 400, 6001) for n_a in (100, 250, 500, 750, 1000) for a in arms
    ]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(_run_scale_a_arm, j) for j in jobs]):
            r = f.result()
            rows.append(r)
            print(f"  [{r['map_name']} N={r['n_agvs']:4d}] {r['arm']:20s} tasks={r['completed_tasks']:4d} exp={r['exp_per_call']:6.1f} cpu={r['cpu_s']:5.1f}s safe={r['zero_conflicts']}", flush=True)

    payload = {"wall_s": round(time.perf_counter() - t0, 2), "rows": rows}
    (ADAPTIVE_OUT_DIR / "task6_paper_alignment_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 6: Original Paper Discrete Scale Alignment (`Official Map B` & `100..1000` AGVs)",
        "",
        f"> 离散等预算 (`3500` exp) 与原协议对照 · 总耗时 `{payload['wall_s']:.1f} s`",
        "",
        "| 协议分类 | 地图 (AGVs) | 算法 | 完单数 | 吞吐 (req/step) | 扩展/次 | CPU (s) | ZeroConf |",
        "|---|---|---|---:|---:|---:|---:|:---:|",
    ]
    for r in sorted(rows, key=lambda x: (x["n_agvs"], x["arm"])):
        md.append(
            f"| `{r['protocol']}` | `{r['map_name']}` ({r['n_agvs']}) | `{r['arm']}` | **{r['completed_tasks']}** | "
            f"{r['throughput_req_step']:.4f} | {r['exp_per_call']:.1f} | {r['cpu_s']:.2f} | `{r['zero_conflicts']}` |"
        )
    (ADAPTIVE_OUT_DIR / "task6_paper_alignment_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 6 Report -> {ADAPTIVE_OUT_DIR / 'task6_paper_alignment_report.md'}", flush=True)


if __name__ == "__main__":
    main()
