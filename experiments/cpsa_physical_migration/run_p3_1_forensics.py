"""Task 1: E5/E6 Degradation Forensics & P0-P3 Frozen Evidence Capture.

Replays every degraded `P3_Unified_CPSA` episode (`E4 Workshop`, `E5 Map_A`,
`E5 Workshop`, `E6 Occluded_Jct`, `E6 Workshop`) step-by-step on DEV seeds
`6001-6003` (zero touching blind `8001-8010`), diagnosing exact progress stalls,
intruder/peer/shield/bay-lock blockers, alternate-path feasibility, and minimum
shortest-path travel time bounds.
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_physical_migration.unified_cpsa_executor import (
    UnifiedCPSAPhysicalSim,
    UnifiedP3Config,
)
from experiments.res_guided_avoidance.geometry_and_shield import DT_MICRO
from experiments.res_guided_avoidance.metric_world import (
    MetricMap,
    build_grid_metric_map,
    build_occluded_junction_map,
    build_workshop_metric_map,
)
from experiments.stp_research_reset.upper_planners import _rev_dijkstra_dist, plan_kinodynamic_spacetime_astar

OUT_DIR = ROOT / "out" / "cpsa_physical_migration"
DEV_SEEDS = (6001, 6002, 6003)


def capture_p0_p3_frozen_evidence() -> dict[str, Any]:
    """Snapshot SHA-256 digests and report summaries of verified P0-P3 artifacts."""
    files = [
        "experiments/cpsa_physical_migration/official_ref_adapter.py",
        "experiments/cpsa_physical_migration/run_p0_official_replication.py",
        "experiments/cpsa_physical_migration/run_p2_reachability_audit.py",
        "experiments/cpsa_physical_migration/unified_cpsa_executor.py",
        "experiments/cpsa_physical_migration/run_p1_p3_migration_ladder.py",
        "Tests/test_cpsa_physical_migration.py",
        "out/cpsa_physical_migration/p0_replication_report.json",
        "out/cpsa_physical_migration/p2_reachability_report.json",
        "out/cpsa_physical_migration/p1_p3_migration_report.json",
    ]
    hashes = {}
    for rel in files:
        p = ROOT / rel
        if p.exists():
            hashes[rel] = {
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
    manifest = {
        "snapshot_name": "P0_P3_FROZEN_BASELINE_BEFORE_P3_1",
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "blind_seeds_untouched": list(range(8001, 8011)),
        "files": hashes,
    }
    (OUT_DIR / "p0_p3_frozen_evidence.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _classify_robot_stall(
    sim: UnifiedCPSAPhysicalSim,
    rid: str,
) -> tuple[str, bool]:
    """Classify current blockage cause for stationary/slow active robot & check alt path."""
    rb = sim.robots[rid]
    if rb.cur_task is None or rb.phase == "idle":
        return "idle", False
    goal = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff

    # 1. Check nearby unmodeled dynamic intruder
    near_intr = any(
        math.hypot(intr.x - rb.x, intr.y - rb.y) < 3.4
        for intr in sim.intruders
    )
    if near_intr:
        # Check if blocked edge next hop also has alternative path if flagged temporarily
        alt_ok = _has_alternate_route_around_next_edge(sim, rid, goal)
        return "dynamic_intruder", alt_ok

    # 2. Check Bay-Spur lock or bay contention
    if sim._node_to_spur:
        goal_stem = sim._node_to_spur.get(goal)
        if goal_stem and sim._active_spur_occupants(goal_stem, exclude_rid=rid):
            return "bay_lock_or_spur_cap", False

    # 3. Check mutual / peer blocking
    near_peers = [
        oid for oid in sim.robot_ids
        if oid != rid and math.hypot(sim.robots[oid].x - rb.x, sim.robots[oid].y - rb.y) < 3.4
    ]
    if near_peers:
        mutual = any(sim.robots[p].v < 0.15 for p in near_peers)
        alt_ok = _has_alternate_route_around_next_edge(sim, rid, goal)
        return ("mutual_peer_wait" if mutual else "transient_peer_yield"), alt_ok

    return "stall_without_local_blocker", False


def _has_alternate_route_around_next_edge(sim: UnifiedCPSAPhysicalSim, rid: str, goal: str) -> bool:
    """Check whether avoiding immediate next hop `(u -> v)` admits another graph route to goal."""
    rb = sim.robots[rid]
    if rb.cur_node == goal or rb.route_idx + 1 >= len(rb.route_nodes):
        return False
    u = rb.cur_node
    v_blk = rb.route_nodes[rb.route_idx + 1]
    from collections import deque

    q = deque([u])
    seen = {u}
    while q:
        cur = q.popleft()
        if cur == goal:
            return True
        for e in sim.mmap.network.out_edges(cur):
            if cur == u and e.dst == v_blk:
                continue
            if e.dst not in seen:
                seen.add(e.dst)
                q.append(e.dst)
    return False


def analyze_episode(
    name: str,
    mmap: MetricMap,
    *,
    n_robots: int,
    n_tasks: int,
    horizon_s: float,
    seed: int,
    **sim_kw: Any,
) -> dict[str, Any]:
    """Run one `P3_Unified_CPSA` episode with fine-grained stall & min-time forensics."""
    sim = UnifiedCPSAPhysicalSim(
        mmap,
        UnifiedP3Config(),
        n_robots=n_robots,
        n_tasks=n_tasks,
        horizon_s=horizon_s,
        seed=seed,
        **sim_kw,
    )
    ctrl = sim.build_controller()

    # Lower bound transport distance of spawned tasks
    all_dists = []
    for tk in list(sim.pending) + list(sim.ready):
        dmap = _rev_dijkstra_dist(mmap.network, tk.dropoff)
        all_dists.append(dmap.get(tk.pickup, 0.0) + tk.service_s)
    mean_task_lb_s = sum(all_dists) / max(1, len(all_dists))

    # Track per-robot progress & contiguous stalls (no progress >= 0.35m over >= 4.0s)
    anchor_pos = {r: (sim.robots[r].x, sim.robots[r].y) for r in sim.robot_ids}
    stall_steps = {r: 0 for r in sim.robot_ids}
    max_stall_s = {r: 0.0 for r in sim.robot_ids}
    blocked_steps = {r: 0 for r in sim.robot_ids}
    cause_ticks: dict[str, int] = {}
    stall_episodes: list[dict[str, Any]] = []
    in_stall = {r: False for r in sim.robot_ids}
    alt_available_stalls = 0
    alt_unavailable_stalls = 0

    while True:
        done = sim.step(ctrl, controller_name="P3_Forensics")
        for r in sim.robot_ids:
            rb = sim.robots[r]
            if rb.phase == "idle" or rb.service_rem_s > 0.0:
                stall_steps[r] = 0
                anchor_pos[r] = (rb.x, rb.y)
                in_stall[r] = False
                continue
            moved = math.hypot(rb.x - anchor_pos[r][0], rb.y - anchor_pos[r][1])
            if moved >= 0.45:
                anchor_pos[r] = (rb.x, rb.y)
                stall_steps[r] = 0
                in_stall[r] = False
            else:
                stall_steps[r] += 1
                if rb.v < 0.15:
                    blocked_steps[r] += 1
                cur_s = stall_steps[r] * DT_MICRO
                if cur_s > max_stall_s[r]:
                    max_stall_s[r] = cur_s
                if stall_steps[r] == 16:  # 4.0s zero-progress onset
                    in_stall[r] = True
                    cause, has_alt = _classify_robot_stall(sim, r)
                    cause_ticks[cause] = cause_ticks.get(cause, 0) + 1
                    if has_alt:
                        alt_available_stalls += 1
                    else:
                        alt_unavailable_stalls += 1
                    stall_episodes.append({
                        "t_s": sim.t_s,
                        "robot": r,
                        "node": rb.cur_node,
                        "goal": rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff,
                        "cause": cause,
                        "has_alternate_route": has_alt,
                    })
                elif stall_steps[r] > 16 and stall_steps[r] % 16 == 0:
                    cause, _ = _classify_robot_stall(sim, r)
                    cause_ticks[cause] = cause_ticks.get(cause, 0) + 1
        if done:
            break

    unfin = []
    for r in sim.robot_ids:
        rb = sim.robots[r]
        if rb.phase != "idle" and rb.cur_task is not None:
            g = rb.cur_task.pickup if rb.phase == "to_pickup" else rb.cur_task.dropoff
            c_end, has_alt = _classify_robot_stall(sim, r)
            unfin.append({
                "robot": r,
                "phase": rb.phase,
                "node": rb.cur_node,
                "goal": g,
                "max_stall_s": round(max_stall_s[r], 1),
                "total_blocked_s": round(blocked_steps[r] * DT_MICRO, 1),
                "end_state": c_end if max_stall_s[r] >= 8.0 else "horizon_in_transit",
                "has_alt_route": has_alt,
            })

    total_blocked_s = sum(blocked_steps.values()) * DT_MICRO
    fleet_budget_s = n_robots * horizon_s
    return {
        "scenario": name,
        "seed": seed,
        "completed": sim.completed_tasks,
        "total_tasks": n_tasks,
        "horizon_s": horizon_s,
        "mean_loaded_task_lb_s": round(mean_task_lb_s, 1),
        "theoretical_max_tasks_at_1mps": round(fleet_budget_s / max(1.0, 2.0 * mean_task_lb_s), 1),
        "replans": sim.replans,
        "eta_drift_replans": sim.eta_drift_replans,
        "drift_absorbed": sim.drift_absorbed_count,
        "spur_gate_holds": sim.spur_gate_holds,
        "safe_hold_fallbacks": sim.safe_hold_fallbacks,
        "total_blocked_robot_s": round(total_blocked_s, 1),
        "max_single_stall_s": round(max(max_stall_s.values()), 1),
        "stall_4s_events": len(stall_episodes),
        "alt_route_available_stalls": alt_available_stalls,
        "alt_route_unavailable_stalls": alt_unavailable_stalls,
        "cause_counts": cause_ticks,
        "end_unfinished_robots": unfin,
        "zero_collisions": (sim.wall_collisions + sim.peer_collisions + sim.intruder_collisions) == 0,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    frozen = capture_p0_p3_frozen_evidence()
    print(f"Captured P0-P3 frozen evidence manifest ({len(frozen['files'])} files)", flush=True)

    ma = build_grid_metric_map("Map_A", cell_m=2.6)
    om = build_occluded_junction_map(cell_m=2.6)
    wm = build_workshop_metric_map()

    cases = [
        ("E4_Workshop_Clean", wm, 8, 16, 300.0, {}),
        ("E5_MapA_Perturbed", ma, 8, 16, 180.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("E5_Workshop_Perturbed", wm, 8, 16, 300.0, dict(disturb_slow_prob=0.18, obs_noise_pos_m=0.08, obs_noise_vel_mps=0.10, reservation_lag_s=0.5, reservation_dropout=0.10)),
        ("E6_OccludedJct_Intruders", om, 6, 12, 180.0, dict(n_intruders=2, occluded_los=True)),
        ("E6_Workshop_Intruders", wm, 8, 16, 300.0, dict(n_intruders=2, occluded_los=True, disturb_slow_prob=0.12)),
    ]

    rows: list[dict[str, Any]] = []
    for cname, mp, nr, nt, hz, kw in cases:
        for sd in DEV_SEEDS:
            r = analyze_episode(cname, mp, n_robots=nr, n_tasks=nt, horizon_s=hz, seed=sd, **kw)
            rows.append(r)
            print(
                f"  [{cname:25s} s={sd}] Comp={r['completed']:2d}/{nt} MaxStall={r['max_single_stall_s']:5.1f}s "
                f"Stalls={r['stall_4s_events']:2d} (AltYes={r['alt_route_available_stalls']}, No={r['alt_route_unavailable_stalls']}) "
                f"Causes={r['cause_counts']}",
                flush=True,
            )

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "episodes": rows,
    }
    (OUT_DIR / "e5_e6_failure_atlas.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 1: E4–E6 退化逐局故障图谱与物理阻塞归因 (`P3` 基线审计)",
        "",
        f"> 耗时: `{payload['wall_s']:.2f} s` · DEV 种子 `[6001, 6002, 6003]`（严禁仅以 `Drift=0` 宣称执行稳定）。",
        "",
        "| 场景 | Seed | 完工 | 最长单车停滞 (s) | 停滞事件 (>=4s) | 有绕行路径 vs 无备选 | 理论运输上限 (含空驶估计) | 主要阻塞原因统计 |",
        "|---|---:|---:|---:|---:|:---:|---:|---|",
    ]
    for r in rows:
        md.append(
            f"| `{r['scenario']}` | {r['seed']} | {r['completed']}/{r['total_tasks']} | "
            f"{r['max_single_stall_s']:.1f} | {r['stall_4s_events']} | "
            f"{r['alt_route_available_stalls']} / {r['alt_route_unavailable_stalls']} | "
            f"{r['theoretical_max_tasks_at_1mps']:.1f} (LB={r['mean_loaded_task_lb_s']:.0f}s) | "
            f"`{r['cause_counts']}` |"
        )
    (OUT_DIR / "e5_e6_failure_atlas.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved E5/E6 Failure Atlas -> {OUT_DIR / 'e5_e6_failure_atlas.md'}", flush=True)


if __name__ == "__main__":
    main()
